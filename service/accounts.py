# SPDX-License-Identifier: GPL-3.0-only
"""Username-only registration queue. Navidrome owns all user credentials."""
import asyncio
from collections import deque
from contextlib import closing, contextmanager
import json
import re
import sqlite3
import time

from aiohttp import ClientError, ClientTimeout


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

    async def review(self, req, backend, bearer):
        if req.method == 'GET':
            return {'requests': await asyncio.to_thread(self._list)}
        action = req.match_info['action']
        key = req.match_info['id']
        if len(key) > 18 or action not in ('approve', 'reject'):
            raise RegistrationError(400, '申请编号或操作无效')
        body = await _body(req, {'password'} if action == 'approve' else set())
        # Serialize decisions in this single-worker service without locking
        # SQLite during the HTTP request. Submissions and listing can continue.
        async with self.decisions:
            username = await asyncio.to_thread(self._lookup, int(key))
            if action == 'approve':
                await _create_user(req, backend, bearer, username, body['password'])
            await asyncio.to_thread(self._remove, int(key))
        return {'message': '普通账号已创建，请私下交付初始密码' if action == 'approve' else '已拒绝申请'}


async def _create_user(req, backend, bearer, username, password):
    # Navidrome treats this prefix as an automatically provisioned credential.
    if (not 12 <= len(password) <= 128 or password != password.strip()
            or not password.isprintable() or password.startswith('__NAVIDROME_AUTOGEN__')):
        raise RegistrationError(400, '请设置 12–128 位有效初始密码，首尾不能有空格')
    # Only POST a new account. Never send an existing user ID or assign libraries
    # explicitly. Navidrome applies its configured defaults to new listeners.
    payload = {'userName': username, 'name': username, 'password': password, 'isAdmin': False}
    headers = {bearer: req.headers[bearer], 'Accept-Encoding': 'identity'}
    try:
        async with req.app['session'].post(backend + '/api/user', json=payload, headers=headers,
                allow_redirects=False, timeout=ClientTimeout(total=10)) as resp:
            if resp.status in (401, 403):
                raise RegistrationError(resp.status, '请使用管理员账号重新登录')
            if resp.status in (400, 409, 422):
                raise RegistrationError(409, '无法建号，请核对用户名是否已存在。原有账号不会被修改')
            if resp.status in (200, 201):
                result = await resp.json()
                if isinstance(result, dict) and result.get('id'):
                    return
    except (ClientError, TimeoutError, ValueError):
        pass
    # Never pass upstream response bodies (which may contain credentials) on.
    raise RegistrationError(502, '未能确认建号结果，请先在用户管理中核实。申请已保留')
