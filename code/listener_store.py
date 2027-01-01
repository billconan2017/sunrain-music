# SPDX-License-Identifier: GPL-3.0-only
"""Private library identities and personal collections, isolated from the Navidrome account DB."""
import asyncio
from collections import deque
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from aiohttp import web
from accounts import USERNAME, Registrations, RegistrationError, valid_new_password


def error(status, message):
    return web.json_response({'error': message}, status=status)


def require_admin(req):
    if not req['admin']:
        raise web.HTTPForbidden()


def derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 400000).hex()


class ListenerStore:
    def __init__(self, db, config, store):
        self.db = db
        self.registrations = Registrations(store)
        self.roles = {}
        self.password_attempts = {}
        db.executescript("""
          CREATE TABLE IF NOT EXISTS listeners(
            user TEXT PRIMARY KEY COLLATE NOCASE, salt TEXT NOT NULL, digest TEXT NOT NULL,
            admin INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
            revision INTEGER NOT NULL DEFAULT 1);
          CREATE TABLE IF NOT EXISTS favorites(user TEXT,id TEXT,PRIMARY KEY(user,id));
          CREATE TABLE IF NOT EXISTS history(user TEXT,id TEXT,at INTEGER,PRIMARY KEY(user,id));
          CREATE TABLE IF NOT EXISTS lists(
            list_id INTEGER PRIMARY KEY, owner TEXT,name TEXT, UNIQUE(owner,name));
          CREATE TABLE IF NOT EXISTS list_tracks(
            list_id INTEGER,track TEXT,PRIMARY KEY(list_id,track));
        """)
        with db:
            auth = json.loads((config/'owner.json').read_text('utf8'))
            user = auth['username']
            if not USERNAME.fullmatch(user):
                raise RuntimeError('Malformed administrator name')
            row = db.execute("SELECT user FROM listeners WHERE admin=1").fetchone()
            if row and row[0] != user:
                raise RuntimeError('Administrator does not belong to this database')
            if not row:
                db.execute("INSERT INTO listeners(user,salt,digest,admin) VALUES(?,?,?,1)",
                           (user, auth['salt'], auth['digest']))
        self.refresh_accounts()

    def refresh_accounts(self):
        self.roles = {r['user']: (bool(r['admin']), r['revision']) for r in self.db.execute(
            'SELECT * FROM listeners WHERE enabled=1')}

    async def verify(self, username, password):
        if not isinstance(username,str) or not USERNAME.fullmatch(username):
            raise web.HTTPUnauthorized()
        row = self.db.execute('SELECT * FROM listeners WHERE user=? COLLATE BINARY',(username,)).fetchone()
        digest = await asyncio.to_thread(derive, password, row['salt'] if row else '00'*16)
        if not (row and hmac.compare_digest(digest, row['digest']) and row['enabled']
                and self.roles.get(username) == (bool(row['admin']),row['revision'])):
            raise web.HTTPUnauthorized()

    async def change_password(self, req):
        """Re-authenticate the current administrator. Never accept a target account."""
        require_admin(req)
        user, body = req['user'], req['body']
        role = self.roles.get(user)
        if not role or not role[0]:
            raise web.HTTPForbidden()
        if set(body) != {'current_password', 'new_password'}:
            return error(400, '请填写当前密码和新密码。')
        current, new = body['current_password'], body['new_password']
        if (not isinstance(current, str) or not 1 <= len(current) <= 160
                or any(0xd800 <= ord(ch) <= 0xdfff for ch in current)):
            return error(400, '请填写当前密码。')
        if not valid_new_password(new):
            return error(400, '新密码须为 6 至 128 个可打印字符，首尾不留空格。')
        if new == current:
            return error(400, '新密码不能与当前密码相同。')
        attempts = self.password_attempts.setdefault(user, deque())
        now = time.monotonic()
        while attempts and now - attempts[0] >= 60:
            attempts.popleft()
        if len(attempts) >= 5:
            return error(429, '操作过于频繁，请稍后再试。')
        attempts.append(now)
        async with self.registrations.decisions:
            if self.roles.get(user) != role:
                raise web.HTTPUnauthorized()
            try:
                await self.verify(user, current)
            except web.HTTPUnauthorized:
                return error(400, '当前密码不正确。')
            salt = secrets.token_hex(16)
            digest = await asyncio.to_thread(derive, new, salt)
            with self.db:
                changed = self.db.execute(
                    """UPDATE listeners SET salt=?,digest=?,revision=revision+1
                       WHERE user=? COLLATE BINARY AND admin=1 AND enabled=1 AND revision=?""",
                    (salt, digest, user, role[1]))
                if changed.rowcount != 1:
                    raise web.HTTPUnauthorized()
                self.db.execute("INSERT INTO audit(ts,event,info) VALUES(?,?,?)",
                                (int(time.time()), 'user_password_changed', json.dumps([user])))
            # Both cookie sessions and native access tokens check the role revision.
            self.refresh_accounts()
            attempts.clear()
        return web.json_response({'ok': True})

    async def users(self, req):
        require_admin(req)
        pending = await asyncio.to_thread(self.registrations._list)
        users = [dict(r) for r in self.db.execute(
            'SELECT user,admin,enabled FROM listeners ORDER BY admin DESC,user')]
        return web.json_response(dict(users=users,pending=pending))

    async def register(self, req):
        def exists(name):
            return self.db.execute('SELECT 1 FROM listeners WHERE user=?',(name,)).fetchone()
        try:
            return web.json_response(await self.registrations.submit(req,derive,exists))
        except RegistrationError as exc:
            return error(exc.status,str(exc))

    async def account(self, req):
        require_admin(req)
        body = req['body']
        action, name = body.get('action'), body.get('username')
        if not isinstance(name,str) or not USERNAME.fullmatch(name):
            return error(400, '用户名应为 3 至 32 位汉字、字母或数字，首位以外可用 _.-')
        key = body.get('request')
        salt = value = None
        async with self.registrations.decisions:
            if key is not None:
                if type(key) is not int or key<=0 or key>10**18 or action not in ('reject','add'):
                    raise web.HTTPBadRequest()
                try:
                    requested,salt,value = await asyncio.to_thread(self.registrations._pending,key)
                    if name != requested:
                        raise web.HTTPConflict()
                except RegistrationError as exc:
                    return error(exc.status,str(exc))
            if action=='add' and (salt is not None or value is not None):
                if not (salt and value):
                    raise web.HTTPConflict()
                if 'password' in body:
                    return error(400,'申请人已设置密码，请直接审核。')
            elif action in ('add','reset'):
                password = body.get('password')
                if not valid_new_password(password):
                    return error(400,'密码须为 6 至 128 个可打印字符，首尾不留空格。')
                salt = secrets.token_hex(16)
                value = await asyncio.to_thread(derive,password,salt)
            db = self.db
            try:
                with db:
                    if action=='add':
                        db.execute('INSERT INTO listeners(user,salt,digest) VALUES (?,?,?)',(name,salt,value))
                    elif action in ('disable','enable','reset'):
                        row=db.execute('SELECT user FROM listeners WHERE user=? AND admin=0',(name,)).fetchone()
                        if not row:
                            return error(403,'请选择普通用户账号。')
                        if action=='reset':
                            db.execute('UPDATE listeners SET salt=?,digest=?,revision=revision+1 WHERE user=?',
                                       (salt,value,name))
                        else:
                            db.execute('UPDATE listeners SET enabled=?,revision=revision+1 WHERE user=?',
                                       (int(action=='enable'),name))
                    elif action!='reject' or key is None:
                        raise web.HTTPBadRequest()
                    db.execute('INSERT INTO audit(ts,event,info) VALUES(?,?,?)',
                               (int(time.time()),'user_'+action,json.dumps([req['user'],name])))
            except sqlite3.IntegrityError:
                return error(409,'这个用户名已被使用')
            self.refresh_accounts()
            if key is not None:
                await asyncio.to_thread(self.registrations._remove,key)
        return web.json_response(dict(ok=True))

    async def mine(self, req):
        user, db = req['user'],self.db
        if req.method=='POST':
            body=req['body']
            action, key, target = body.get('action'), body.get('id'), body.get('list')
            with db:
                if action=='new':
                    name=body.get('name')
                    if not isinstance(name,str) or not 1<=len(name.strip())<=48:
                        return error(400,'歌单名需为 1 至 48 个字')
                    db.execute('INSERT OR IGNORE INTO lists(owner,name) VALUES(?,?)',(user,name.strip()))
                    target=db.execute('SELECT list_id FROM lists WHERE owner=? AND name=?',(user,name.strip())).fetchone()[0]
                if action!='new' or key is not None:
                    if not isinstance(key,str) or not db.execute(
                        "SELECT 1 FROM tracks WHERE id=? AND tab='audio'",(key,)).fetchone():
                        raise web.HTTPNotFound()
                    if action=='played':
                        db.execute('INSERT OR REPLACE INTO history VALUES(?,?,?)',(user,key,time.time_ns()))
                        return web.json_response(dict(ok=True))
                    elif action=='favorite' and type(body.get('enabled')) is bool:
                        db.execute('INSERT OR IGNORE INTO favorites VALUES(?,?)' if body['enabled']
                                   else 'DELETE FROM favorites WHERE user=? AND id=?',(user,key))
                    elif action in ('new','add','remove'):
                        if type(target) is not int or not 0<target<10**18 or not db.execute(
                          'SELECT 1 FROM lists WHERE owner=? AND list_id=?',(user,target)).fetchone():
                            raise web.HTTPNotFound()
                        db.execute('DELETE FROM list_tracks WHERE list_id=? AND track=?' if action=='remove'
                                   else 'INSERT OR IGNORE INTO list_tracks VALUES(?,?)',(target,key))
                    else:
                        raise web.HTTPBadRequest()
            if req.get('native_ack'):
                return web.json_response(dict(ok=True))
        fav=[r[0] for r in db.execute('SELECT id FROM favorites WHERE user=? ORDER BY rowid DESC',(user,))]
        recent=[r[0] for r in db.execute('SELECT id FROM history WHERE user=? ORDER BY at DESC,rowid DESC LIMIT 200',(user,))]
        lists=[dict(id=n,name=name,ids=[r[0] for r in db.execute(
               'SELECT track FROM list_tracks WHERE list_id=? ORDER BY rowid',(n,))])
               for n,name in db.execute('SELECT list_id,name FROM lists WHERE owner=? ORDER BY list_id',(user,))]
        return web.json_response(dict(favorites=fav,recent=recent,lists=lists))

    def attach(self, app):
        app.router.add_get('/api/users', self.users)
        app.router.add_post('/api/users', self.account)
        app.router.add_post('/api/register', self.register)
        app.router.add_get('/api/mine', self.mine)
        app.router.add_post('/api/mine', self.mine)
