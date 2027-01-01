# SPDX-License-Identifier: GPL-3.0-only
"""Playback hints use an isolated queue connection, with no worker or media."""
import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web

import local_jobs


class Request(dict):
    def __init__(self, key):
        super().__init__(user='listener')
        self.match_info = {'key': key}


class PlaybackPriority(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'test queue.sqlite'
        self.config = SimpleNamespace(DB=path)
        modules = patch.dict(sys.modules, libdb=self.config)
        modules.start()
        self.addCleanup(modules.stop)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE xb_song(id TEXT PRIMARY KEY, tab TEXT, doc TEXT, verified INTEGER, bucket TEXT);
            CREATE TABLE xb_todo(id TEXT PRIMARY KEY, priority INTEGER);
            CREATE TABLE xb_failed(id TEXT PRIMARY KEY);
            CREATE TABLE favorites(user TEXT, id TEXT);
            CREATE TABLE xb_remote(id TEXT, kind TEXT, status TEXT, priority INTEGER,
                                   PRIMARY KEY(id,kind));
        """)

    def song(self, number, kind='audio', review=False):
        key = f'{number:024x}'
        doc = dict(id=key, kind=kind, review=review, artist='测试', title='01.测试曲目')
        self.db.execute('INSERT INTO xb_song VALUES(?,?,?,1,?)',
                        (key, kind, json.dumps(doc), key))
        return key

    def queue(self, key, kind, status='pending', priority=20):
        self.db.execute('INSERT INTO xb_remote VALUES(?,?,?,?)', (key, kind, status, priority))

    async def boost(self, key):
        return await asyncio.to_thread(local_jobs.boost_played, key)

    async def test_only_pending_assets_for_this_song(self):
        key = self.song(1)
        self.queue(key, 'lyrics')
        self.queue(key, 'cover')
        self.queue(key, 'local')
        self.queue(self.song(2), 'lyrics')
        self.assertEqual(await self.boost(key), 2)
        self.assertEqual(await self.boost(key), 0)
        rows = self.db.execute('SELECT id,kind FROM xb_remote WHERE priority=100')
        self.assertEqual(set(rows), {(key, 'lyrics'), (key, 'cover')})

    async def test_no_requeue_or_unrelated_updates(self):
        keys = [self.song(1, 'video'), self.song(2, review=True),
                self.song(3), self.song(4), 'f' * 24]
        self.db.execute('INSERT INTO xb_failed VALUES(?)', (keys[2],))
        self.db.execute('INSERT INTO xb_todo VALUES(?,5)', (keys[3],))
        for key in keys:
            self.queue(key, 'cover')
        key = self.song(5)
        self.queue(key, 'lyrics', 'retry')
        self.queue(key, 'cover', priority=150)
        empty = self.song(6)
        before = list(self.db.iterdump())
        for item in keys + [key, empty, None, 'bad-id']:
            self.assertEqual(await self.boost(item), 0)
        self.assertEqual(list(self.db.iterdump()), before)

    async def test_writer_busy_or_service_missing(self):
        key = self.song(1)
        self.queue(key, 'lyrics')
        self.db.execute('BEGIN IMMEDIATE')
        self.assertEqual(await asyncio.wait_for(self.boost(key), timeout=1), 0)
        self.db.rollback()
        self.assertEqual(await self.boost(key), 1)
        self.db.execute('DROP TABLE xb_remote')
        self.assertEqual(await self.boost(key), 0)
        self.config.DB = self.config.DB.with_name('absent.sqlite')
        self.assertEqual(await self.boost(key), 0)
        self.assertFalse(self.config.DB.exists())

    async def test_prepare_normalizes_public_audio_titles_only(self):
        app = web.Application()
        local_jobs.attach_actions(app, self.db)
        prepare = next(route.handler for route in app.router.routes()
                       if route.resource.canonical == '/api/prepare/{key}')
        for number, kind, expected in [(1, 'audio', '测试曲目'), (2, 'video', '01.测试曲目')]:
            key = self.song(number, kind)
            response = await prepare(Request(key))
            self.assertEqual(json.loads(response.body)['track']['title'], expected)
            doc, = self.db.execute('SELECT doc FROM xb_song WHERE id=?', (key,)).fetchone()
            self.assertEqual(json.loads(doc)['title'], '01.测试曲目')
        with self.assertRaises(web.HTTPNotFound):
            await prepare(Request(self.song(3, review=True)))
