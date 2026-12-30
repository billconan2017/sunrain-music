# SPDX-License-Identifier: GPL-3.0-only
"""Registration route tests with a temporary DB and a loopback-only fake player."""
import asyncio
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

import accounts
import server


REGISTER = '/studio/api/register'
REVIEW = '/studio/api/registrations'
ADMIN = {server.BEARER: 'Bearer test-admin'}


class RegistrationRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.password = secrets.token_urlsafe(24)
        self.created = []
        self.status = 200
        self.database = accounts.Registrations(Path(self.enterContext(tempfile.TemporaryDirectory())))

        async def library(req):
            token = req.headers.get(server.BEARER)
            if token == ADMIN[server.BEARER]:
                return web.json_response([], headers={server.BEARER: 'refreshed'})
            if token == 'Bearer listener':
                return web.json_response([], status=403)
            if token == 'Bearer invalid-role-response':
                return web.json_response({'isAdmin': True})
            return web.json_response({}, status=401)

        async def create_user(req):
            body = await req.json()
            self.created.append((req.headers.get(server.BEARER), body))
            # Even if the player echoes a sensitive body, the UI must never see it.
            return web.json_response({'id': 'test-id', **body}, status=self.status)

        player = web.Application()
        player.router.add_get('/api/library', library)
        player.router.add_post('/api/user', create_user)
        backend = await self.enterAsyncContext(TestServer(player))
        self.enterContext(patch.object(server, 'BACKEND', str(backend.make_url('/')).rstrip('/')))
        app = web.Application()
        app['session'] = await self.enterAsyncContext(ClientSession(trust_env=False))
        app['registrations'] = self.database
        server.registration_routes(app)
        self.client = await self.enterAsyncContext(TestClient(TestServer(app)))

    async def call(self, method, path, status, **kwargs):
        async with self.client.request(method, path, **kwargs) as response:
            self.assertEqual(response.status, status)
            self.assertIn('no-store', response.headers['Cache-Control'])
            self.assertNotIn(self.password, await response.text())
            if status == 200:
                self.assertEqual(response.headers[server.BEARER], 'refreshed')
            body = await response.json()
            if status >= 400:
                self.assertEqual(body['error'], body['message'])
            return body

    async def pending(self):
        return (await self.call('GET', REVIEW, 200, headers=ADMIN))['requests']

    async def test_public_is_username_only_and_case_insensitive(self):
        first = await self.call('POST', REGISTER, 202, json={'username': '  雨天.A-1  '})
        duplicate = await self.call('POST', REGISTER, 202, json={'username': '雨天.a-1'})
        self.assertEqual(first, duplicate)
        self.assertEqual(set(first), {'message'})
        rows = await self.pending()
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), {'id', 'username', 'createdAt'})
        self.assertEqual(rows[0]['username'], '雨天.A-1')
        self.assertTrue(rows[0]['createdAt'].endswith('Z'))
        self.assertEqual(self.created, [])

    async def test_bad_input_never_enqueued(self):
        for body in ({'username': 'someone', 'password': self.password},
                     {'username': 'someone', 'isAdmin': True}, {'username': '../name'},
                     {'username': 'x' * 33}, {'username': 1}, {'username': 'ab'}):
            await self.call('POST', REGISTER, 400, json=body)
        await self.call('POST', REGISTER, 415, data='invalid')
        await self.call('POST', REGISTER, 413, json={'username': 'x' * 5000})
        await self.call('POST', REGISTER, 403, headers={'Sec-Fetch-Site': 'cross-site'}, json={})
        self.assertEqual(await self.pending(), [])

    async def test_admin_check_for_all_decisions_and_listing(self):
        await self.call('POST', REGISTER, 202, json={'username': 'guest'})
        for headers, status in (({}, 401), ({server.BEARER: 'Bearer expired'}, 401),
                                ({server.BEARER: 'Bearer listener'}, 403),
                                ({server.BEARER: 'Bearer invalid-role-response'}, 403),
                                ({**ADMIN, 'Sec-Fetch-Site': 'cross-site'}, 403)):
            await self.call('GET', REVIEW, status, headers=headers)
            await self.call('POST', REVIEW + '/1/approve', status, headers=headers, json={'password': self.password})
            await self.call('POST', REVIEW + '/1/reject', status, headers=headers, json={})
        self.assertEqual(len(await self.pending()), 1)
        self.assertEqual(self.created, [])

    async def test_approve_creates_one_listener_and_never_stores_password(self):
        await self.call('POST', REGISTER, 202, json={'username': 'listener'})
        path = REVIEW + '/1/approve'
        for invalid in ({'password': 'short'}, {'password': self.password, 'isAdmin': True},
                        {'password': self.password, 'id': 'other'}, {'password': '__NAVIDROME_AUTOGEN__foo'}):
            await self.call('POST', path, 400, headers=ADMIN, json=invalid)
        self.assertEqual(self.created, [])
        responses = await asyncio.gather(*(
            self.client.post(path, headers=ADMIN, json={'password': self.password}) for _ in range(2)))
        self.assertEqual(sorted(res.status for res in responses), [200, 404])
        for res in responses:
            self.assertNotIn(self.password, await res.text())
        self.assertEqual(self.created, [(ADMIN[server.BEARER], {
            'userName': 'listener', 'name': 'listener', 'password': self.password, 'isAdmin': False})])
        self.assertEqual(await self.pending(), [])
        self.assertNotIn(self.password.encode(), self.database.path.read_bytes())

    async def test_rejection_cannot_affect_a_new_request(self):
        await self.call('POST', REGISTER, 202, json={'username': 'guest'})
        await self.call('POST', REVIEW + '/1/reject', 200, headers=ADMIN, json={})
        await self.call('POST', REGISTER, 202, json={'username': 'guest'})
        await self.call('POST', REVIEW + '/1/approve', 404, headers=ADMIN, json={'password': self.password})
        self.assertEqual((await self.pending())[0]['id'], 2)
        self.assertEqual(self.created, [])

    async def test_failures_preserve_pending_request(self):
        await self.call('POST', REGISTER, 202, json={'username': 'guest'})
        for self.status, expected in ((400, 409), (403, 403), (503, 502)):
            await self.call('POST', REVIEW + '/1/approve', expected, headers=ADMIN, json={'password': self.password})
            self.assertEqual(len(await self.pending()), 1)
        self.assertNotIn(self.password.encode(), self.database.path.read_bytes())

    async def test_cap_and_rate_limit(self):
        with patch.object(accounts, 'MAX_PENDING', 1):
            await self.call('POST', REGISTER, 202, json={'username': 'first'})
            await self.call('POST', REGISTER, 429, json={'username': 'second'})
        for _ in range(6):
            await self.call('POST', REGISTER, 202, json={'username': 'first'})
        await self.call('POST', REGISTER, 429, headers={'X-Forwarded-For': '203.0.113.9'}, json={'username': 'other'})
        self.assertEqual(len(await self.pending()), 1)
