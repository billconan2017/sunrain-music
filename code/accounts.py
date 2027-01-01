# SPDX-License-Identifier: GPL-3.0-only
"""Username-only registration queue. The service stores credentials in the local listener database."""
import asyncio
from collections import deque
from contextlib import closing, contextmanager
import json
import re
import sqlite3
import time



USERNAME = re.compile(r'[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_.-]{2,31}')
MAX_BODY = 4096
MAX_PENDING = 100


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
                createdAt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
            )""")
            yield db

    def _insert(self, username):
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM pending').fetchone()[0] >= MAX_PENDING:
                raise RegistrationError(429, '待审申请已满，请稍后再试')
            db.execute('INSERT INTO pending (username) VALUES (?) ON CONFLICT(username) DO NOTHING', (username,))

    def _list(self):
        with self._db() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute('SELECT id, username, createdAt FROM pending ORDER BY id')]

    def _lookup(self, key):
        with self._db() as db:
            row = db.execute('SELECT username FROM pending WHERE id=?', (key,)).fetchone()
            if row is None:
                raise RegistrationError(404, '申请不存在或已处理，请刷新列表')
            return row[0]

    def _remove(self, key):
        with self._db() as db:
            db.execute('DELETE FROM pending WHERE id=?', (key,))

    async def submit(self, req):
        if req.headers.get('Sec-Fetch-Site') == 'cross-site':
            raise RegistrationError(403, '请从本站登录页申请')
        # Count only direct peers. Forwarded headers can be supplied by the caller.
        now = time.monotonic()
        while self.attempts and self.attempts[0][0] <= now - 60:
            self.attempts.popleft()
        if len(self.attempts) >= 30 or sum(peer == req.remote for _, peer in self.attempts) >= 8:
            raise RegistrationError(429, '申请过于频繁，请一分钟后再试')
        self.attempts.append((now, req.remote))
        username = (await _body(req, {'username'}))['username'].strip()
        if not USERNAME.fullmatch(username):
            raise RegistrationError(400, '用户名需为 3–32 个汉字、英文字母、数字或 _.-，首位请用汉字、字母或数字')
        await asyncio.to_thread(self._insert, username)
        return {'message': '申请已提交，请联系管理员核实身份并领取初始密码'}
