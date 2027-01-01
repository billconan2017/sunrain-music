# SPDX-License-Identifier: GPL-3.0-only
"""Local approval queue. A pending credential never grants library access."""
import asyncio
from collections import deque
from contextlib import closing, contextmanager
import json
import re
import secrets
import sqlite3
import time



USERNAME = re.compile(r'[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_.-]{2,31}')
MAX_BODY = 4096
MAX_PENDING = 100


def valid_new_password(value):
    """Policy for new credentials only. Existing logins keep their old limits."""
    return (isinstance(value, str) and 6 <= len(value) <= 128
            and value == value.strip() and value.isprintable())


class RegistrationError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


async def _body(req, fields):
    if req.content_type != 'application/json':
        raise RegistrationError(415, '请使用 JSON 提交')
    if req.query_string or req.headers.get('Content-Encoding'):
        raise RegistrationError(400, '请仅在请求正文中提交资料')
    data = bytearray()
    async for chunk in req.content.iter_chunked(MAX_BODY):
        data.extend(chunk)
        if len(data) > MAX_BODY:
            raise RegistrationError(413, '提交内容过长')
    try:
        body = json.loads(data.decode('utf-8'))
    except (ValueError, RecursionError):
        raise RegistrationError(400, '提交格式不正确') from None
    if not isinstance(body, dict) or body.keys() != fields or not all(isinstance(v, str) for v in body.values()):
        raise RegistrationError(400, '提交字段不正确')
    return body


class Registrations:
    def __init__(self, store):
        self.path = store / 'registrations.sqlite3'
        self.attempts = deque()
        self.decisions = asyncio.Lock()
        self.hashing = asyncio.Semaphore(1)

    @contextmanager
    def _db(self):
        if self.path.is_symlink():
            raise OSError('Invalid registration database')
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            # Never reuse a reviewed ID, even after the queue becomes empty.
            db.execute("""CREATE TABLE IF NOT EXISTS pending (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                createdAt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
                salt TEXT, digest TEXT
            )""")
            # Existing username-only requests retain their IDs and approval flow.
            # Recheck under the lock if two callers see the old table at once.
            fields = {'salt', 'digest'}
            if not fields <= {r[1] for r in db.execute('PRAGMA table_info(pending)')}:
                db.execute('BEGIN IMMEDIATE')
                if 'salt' not in {r[1] for r in db.execute('PRAGMA table_info(pending)')}:
                    db.execute('ALTER TABLE pending ADD COLUMN salt TEXT')
                if 'digest' not in {r[1] for r in db.execute('PRAGMA table_info(pending)')}:
                    db.execute('ALTER TABLE pending ADD COLUMN digest TEXT')
                db.commit()
            yield db

    def _insert(self, username, salt, digest):
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM pending').fetchone()[0] >= MAX_PENDING:
                raise RegistrationError(429, '待审申请已满，请稍后再试')
            inserted = db.execute("""INSERT INTO pending(username,salt,digest)
                                     VALUES(?,?,?) ON CONFLICT(username) DO NOTHING""",
                                  (username,salt,digest))
            if inserted.rowcount != 1:
                raise RegistrationError(409, '用户名已被使用或已提交申请')

    def _list(self):
        with self._db() as db:
            db.row_factory = sqlite3.Row
            return [dict(row, hasPassword=bool(row['hasPassword'])) for row in db.execute(
                """SELECT id, username, createdAt,
                   (salt IS NOT NULL AND digest IS NOT NULL) AS hasPassword FROM pending ORDER BY id""")]

    def _pending(self, key):
        with self._db() as db:
            row = db.execute('SELECT username,salt,digest FROM pending WHERE id=?', (key,)).fetchone()
            if row is None:
                raise RegistrationError(404, '申请不存在或已处理，请刷新列表')
            return row

    def _lookup(self, key):
        return self._pending(key)[0]

    def _remove(self, key):
        with self._db() as db:
            db.execute('DELETE FROM pending WHERE id=?', (key,))

    async def submit(self, req, derive, exists):
        if req.headers.get('Sec-Fetch-Site') == 'cross-site':
            raise RegistrationError(403, '请从本站登录页申请')
        # Count only direct peers. Forwarded headers can be supplied by the caller.
        now = time.monotonic()
        while self.attempts and self.attempts[0][0] <= now - 60:
            self.attempts.popleft()
        if len(self.attempts) >= 30 or sum(peer == req.remote for _, peer in self.attempts) >= 8:
            raise RegistrationError(429, '申请过于频繁，请一分钟后再试')
        self.attempts.append((now, req.remote))
        fields = await _body(req, {'username','password'})
        username = fields['username'].strip()
        if not USERNAME.fullmatch(username):
            raise RegistrationError(400, '用户名需为 3–32 个汉字、英文字母、数字或 _.-，首位请用汉字、字母或数字')
        if not valid_new_password(fields['password']):
            raise RegistrationError(400, '密码须为 6 至 128 个可打印字符，首尾不留空格。')
        salt = secrets.token_hex(16)
        async with self.hashing:
            digest = await asyncio.to_thread(derive,fields['password'],salt)
        async with self.decisions:
            if exists(username):
                raise RegistrationError(409, '用户名已被使用或已提交申请')
            await asyncio.to_thread(self._insert, username, salt, digest)
        return {'message': '申请已提交，管理员审核通过后即可使用刚设置的密码登录。'}
