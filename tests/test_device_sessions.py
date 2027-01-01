# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the same mobile and account middleware as production with synthetic identities."""
import asyncio
from contextlib import closing
import json
import os
import secrets
import sqlite3
import stat
import unittest
from unittest.mock import patch

from aiohttp import web
from multidict import MultiDict
import device_sessions
import mobile_routes
import native
if __package__:
    from . import test_admin_password as fixture
else:
    import test_admin_password as fixture


class DeviceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.f=fixture.AdminPassword()
        # Register SQLite connections and temporary paths with the running
        # test's cleanup stack rather than a second, inactive asyncio runner.
        self.f.addCleanup=self.addCleanup
        self.f.enterContext=self.enterContext
        self.f.setUp()
        self.f.db.execute("CREATE TABLE facet_count(tab TEXT,axis TEXT,value TEXT,n INTEGER)")
        self.device_db=self.f.config/'device_sessions.sqlite3'
        self.credentials=dict(username=self.f.user,password=self.f.old)

    async def login(self,**options):
        response=await self.f.request('/auth/login',dict(self.credentials,remember=True,**options))
        self.assertEqual(response.status,200)
        return json.loads(response.body)

    async def device(self,token,action='refresh',body=None,**options):
        options.setdefault('headers',MultiDict({'X-Xibao-Device':token}))
        return await self.f.request('/auth/'+action,{} if body is None else body,**options)

    async def access(self,auth,status,remote='::1'):
        params=MultiDict(u=auth['username'],t=auth['subsonicToken'],s=auth['subsonicSalt'])
        rest=await self.f.request('/rest/{method}.view',query=params,remote=remote,match_info={'method':'getUser'})
        self.assertEqual(rest.status,status)
        headers=MultiDict({'X-ND-Authorization':'Bearer '+auth['token']})
        result=await self.f.request('/studio/api/genres',headers=headers,remote=remote)
        self.assertEqual(result.status,status)

    async def test_opt_in_only_and_role_store_required(self):
        for extra in ({},{'remember':False},{'remember':1},{'remember':'true'}):
            ordinary=await self.f.request('/auth/login',dict(self.credentials,**extra))
            auth=json.loads(ordinary.body)
            self.assertNotIn('deviceToken',auth)
            self.assertNotIn('expiresIn',auth)
            await self.access(auth,200)
        app=web.Application()
        async def verify(*args):return True
        mobile_routes.attach(app,self.f.connect(True),verify,lambda:None,device_db=self.device_db)
        routes={route.resource.canonical:route.handler for route in app.router.routes()}
        self.assertNotIn('/auth/refresh',routes)
        self.assertNotIn('/auth/logout',routes)
        req=fixture.Request()
        req.payload=dict(self.credentials,remember=True)
        self.assertNotIn('deviceToken',json.loads((await routes['/auth/login'](req)).body))
        self.assertFalse(self.device_db.exists())

    async def test_restart_expiry_new_address_and_private_storage(self):
        auth=await self.login()
        device=auth['deviceToken']
        self.assertRegex(device,r'^[a-f0-9]{64}$')
        self.assertEqual(auth['expiresIn'],21600)
        if os.name=='posix':
            self.assertEqual(stat.S_IMODE(self.device_db.stat().st_mode),0o600)
        with closing(sqlite3.connect(self.device_db)) as db:
            row=db.execute('SELECT digest,user FROM grants').fetchone()
            self.assertEqual(row,(device_sessions.fingerprint(device),self.f.user))
        disk=self.device_db.read_bytes()
        for secret in (device,self.f.old,auth['token'],auth['subsonicToken'],auth['subsonicSalt']):
            self.assertNotIn(secret.encode(),disk)
        await self.access(auth,200)
        with patch.object(native,'_TTL',-1):
            expired=json.loads((await self.device(device)).body)
        await self.access(expired,401)
        self.f.start()
        await self.access(auth,401)
        response=await self.device(device,remote='fd00::2')
        self.assertEqual(response.status,200)
        updated=json.loads(response.body)
        self.assertEqual(set(updated),set(auth)-{'deviceToken'})
        self.assertNotEqual(auth['token'],updated['token'])
        self.assertNotEqual(auth['subsonicToken'],updated['subsonicToken'])
        self.assertEqual(auth['username'],updated['username'])
        await self.access(updated,200,remote='fd00::2')
        await self.access(updated,401)
        self.assertEqual((await self.device(device)).status,200)

    async def test_sign_out_revokes_only_one_device_and_all_its_access_pairs(self):
        first,other=await self.login(),await self.login()
        key=first['deviceToken']
        self.assertNotEqual(key,other['deviceToken'])
        second=json.loads((await self.device(key)).body)
        await self.access(first,200)
        await self.access(second,200)
        refresh,logout=await asyncio.gather(self.device(key),self.device(key,'logout'))
        self.assertEqual(logout.status,200)
        self.assertIn(refresh.status,(200,401))
        if refresh.status==200:await self.access(json.loads(refresh.body),401)
        self.assertEqual((await self.device(key,'logout')).status,200)
        await self.access(first,401)
        await self.access(second,401)
        await self.access(other,200)
        self.f.start()
        self.assertEqual((await self.device(key)).status,401)
        self.assertEqual((await self.device(other['deviceToken'])).status,200)

    async def test_password_and_account_state_revoke_access(self):
        cookie=await self.f.login()
        auth=await self.login()
        change=await self.f.request('/api/password',self.f.data,cookie)
        self.assertEqual(change.status,200)
        await self.access(auth,401)
        self.assertEqual((await self.device(auth['deviceToken'])).status,401)
        owner=await self.f.login(value=self.f.new)
        account=dict(username='listenerFixture',password=secrets.token_hex(12))
        self.assertEqual((await self.f.request('/api/users',dict(account,action='add'),owner)).status,200)
        listener=await self.login(**account)
        account['password']=secrets.token_hex(12)
        self.assertEqual((await self.f.request('/api/users',dict(account,action='reset'),owner)).status,200)
        await self.access(listener,401)
        self.assertEqual((await self.device(listener['deviceToken'])).status,401)
        listener=await self.login(**account)
        for action in ('disable','enable'):
            self.assertEqual((await self.f.request('/api/users',dict(account,action=action),owner)).status,200)
            await self.access(listener,401)
        self.f.start()
        self.assertEqual((await self.device(listener['deviceToken'])).status,401)
        replacement=await self.login(**account)
        with self.f.db:
            self.f.db.execute('UPDATE listeners SET admin=1 WHERE user=?',(account['username'],))
        self.f.start()
        self.assertEqual((await self.device(replacement['deviceToken'])).status,401)
        replacement=await self.login(**account)
        with self.f.db:
            self.f.db.execute('UPDATE listeners SET salt=? WHERE user=?',(secrets.token_hex(16),account['username']))
        self.f.start()
        self.assertEqual((await self.device(replacement['deviceToken'])).status,401)

    async def test_invalid_device_and_transient_errors(self):
        auth=await self.login()
        key=auth['deviceToken']
        for invalid in ('','a'*63,'A'*64,secrets.token_hex(32),auth['token'],auth['subsonicToken']):
            self.assertEqual((await self.device(invalid)).status,401)
        duplicate=MultiDict([('X-Xibao-Device',key)]*2)
        self.assertEqual((await self.device(key,headers=duplicate)).status,401)
        self.assertEqual((await self.device(key,query=MultiDict(token=key))).status,400)
        self.assertEqual((await self.device(key,body=self.credentials)).status,400)
        self.assertEqual((await self.device(key,content_type='text/plain')).status,415)
        self.assertEqual((await self.device(key,remote='2001:db8::1')).status,403)
        self.assertEqual((await self.device(key,host='wrong.invalid')).status,403)
        origin=MultiDict({'X-Xibao-Device':key,'Origin':'http://wrong.invalid'})
        self.assertEqual((await self.device(key,headers=origin)).status,403)
        with patch.object(device_sessions.DeviceSessions,'lookup',side_effect=sqlite3.OperationalError('busy')):
            self.assertEqual((await self.device(key)).status,503)
        with patch.object(device_sessions.DeviceSessions,'remove',side_effect=OSError('temporarily unavailable')):
            self.assertEqual((await self.device(key,'logout')).status,503)
        self.assertEqual((await self.device(key)).status,200)
        await self.access(auth,200)
