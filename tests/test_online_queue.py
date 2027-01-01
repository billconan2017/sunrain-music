"""Local fixtures only: no media opens, worker threads or network requests."""
from concurrent.futures import Future
from contextlib import ExitStack
from email.utils import formatdate
import json
import os
import sqlite3
import sys
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

with ExitStack() as imports:
    if os.name == 'nt':
        imports.enter_context(patch.dict(sys.modules, fcntl=object()))
        for name in ('O_NOATIME', 'O_NOFOLLOW', 'O_DIRECTORY', 'O_CLOEXEC'):
            if not hasattr(os, name):
                imports.enter_context(patch.object(os, name, 0, create=True))
    import online
    import remote_assets as remote
    import worker


class QueueTest(unittest.TestCase):
    def setUp(self):
        c = self.c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        worker.setup(c)
        worker.studio.setup(c)
        for sql in worker.reindex.SCHEMA:
            c.execute(sql)
        worker.projected.setup(c)
        self.net = online.Online(c)
        # These fixtures model the original two-source failover scenario.
        self.net.fetch.lyric_sites=self.net.fetch.cover_sites=()
        self.addCleanup(self.net.pool.shutdown)
        with c:
            worker.put(c, remote_migrated=1, online_enabled=1)
        mock = patch.object(online, 'DATA')
        mock.start().__truediv__.return_value.exists.return_value = False
        self.addCleanup(mock.stop)
        self.net.fetch.client = Mock()
        self.net.fetch.gate = Mock()
        self.net.pool.submit = Mock(side_effect=AssertionError('unexpected submission'))

    def job(self, key, kind='lyrics', status='pending', priority=20, due=0):
        with self.c:
            self.c.execute('INSERT INTO xb_remote(id,kind,status,priority,due) VALUES(?,?,?,?,?)',
                           (key, kind, status, priority, due))

    def test_continuous_urgent_demand_and_provider_filter(self):
        self.job('urgent', priority=100)
        self.job('ready', 'cover', 'retry')
        self.job('later', 'cover', 'retry', due=4102444800)
        self.assertEqual([self.net.next_job()[0] for _ in range(9)], ['urgent'] * 8 + ['ready'])
        self.assertEqual(self.net.next_job({'lyrics'})[0], 'ready')
        self.assertEqual(self.net.next_job({'cover'})[0], 'urgent')
        self.assertIsNone(self.net.next_job({'lyrics', 'cover'}))
        self.c.execute("DELETE FROM xb_remote WHERE id='ready'")
        self.assertIsNone(self.net.next_job({'lyrics'}))

    def test_second_opinion_backlog_cannot_starve_new_songs(self):
        self.job('old')
        self.job('ordinary')
        self.job('photo','cover')
        with self.c:
            self.c.execute("UPDATE xb_remote SET reason='second_opinion' WHERE id='old'")
        self.assertEqual([self.net.next_job()[0] for _ in range(5)], ['ordinary']*4+['old'])
        self.net.primary=4
        self.assertEqual(self.net.next_job(exclude='old')[0], 'ordinary')
        self.net.primary=4
        self.assertEqual(self.net.next_job({'lyrics'})[0],'photo')
        with self.c:
            self.c.execute("UPDATE xb_remote SET priority=100 WHERE id='old'")
        self.assertEqual(self.net.next_job()[0],'old')
        self.assertEqual(self.c.execute("SELECT priority FROM xb_remote WHERE id='old'").fetchone()[0],100)
        with self.c:
            self.c.execute("DELETE FROM xb_remote WHERE id!='old'")
            self.c.execute("UPDATE xb_remote SET priority=15 WHERE id='old'")
        self.assertEqual(self.net.next_job()[0],'old')

    def test_throttled_artwork_retries_use_fewer_slots(self):
        self.job('pending')
        self.job('art','cover','retry')
        with self.c:
            self.c.execute("UPDATE xb_remote SET reason='MusicBrainz HTTP 503' WHERE id='art'")
        self.assertEqual([self.net.next_job()[0] for _ in range(9)],['pending']*8+['art'])
        self.assertEqual(self.net.next_job({'lyrics'})[0],'art')

    def test_cover_warning_does_not_label_lyrics_as_failed(self):
        self.job('image','cover','retry')
        with self.c:
            self.c.execute("UPDATE xb_remote SET reason='MusicBrainz HTTP 503'")
        view=online.status(self.c)
        self.assertEqual(view['problems'],{'cover':'MusicBrainz HTTP 503'})
        self.assertTrue(view['last_error'].startswith('封面'))
        with self.c:
            self.c.execute("UPDATE xb_remote SET status='applied'")
        self.assertEqual(online.status(self.c)['last_error'],'')

    def test_real_limit_vs_deferred_lookup(self):
        fetch = self.net.fetch
        url = 'https://example.invalid/test'
        fetch.client.open.side_effect = HTTPError(url, 429, 'slow', {'Retry-After': '150'}, None)
        with self.assertRaises(remote.Temporary) as first:
            fetch.raw('LRCLIB', url)
        self.assertNotIsInstance(first.exception, remote.Cooling)
        self.assertEqual(fetch.blocked(), set())
        fetch.cooldown['网易云'] = time.monotonic()+100
        self.assertEqual(fetch.blocked(), {'lyrics'})
        with self.assertRaises(remote.Cooling) as later:
            fetch.raw('LRCLIB', url)
        fetch.client.open.assert_called_once()
        self.job('waiting')
        self.net.future = Future()
        self.net.future.set_exception(later.exception)
        self.net.job = 'waiting', 'lyrics', 0, None
        self.net.next = time.monotonic() + 1
        self.net.tick()
        row = self.c.execute('SELECT status,due,attempts FROM xb_remote').fetchone()
        self.assertEqual((row[0], row[2]), ('retry', 0))
        self.assertGreater(row[1], time.time() + 140)
        with patch.object(remote.time, 'time', return_value=100):
            self.assertEqual(remote.retry_seconds(formatdate(390, usegmt=True)), 290)
            self.assertEqual(remote.retry_seconds('unknown'), 180)

    def test_cover_alternate_route(self):
        fetch = self.net.fetch
        fetch.cooldown['网易云封面'] = time.monotonic() + 30
        fetch.netease = Mock(side_effect=AssertionError('route blocked'))
        fetch.brainz = Mock(return_value={'grade': 'exact'})
        self.assertEqual(fetch.cover({'title': '歌名', 'artist': '艺人'}), {'grade': 'exact'})
        fetch.cooldown['CAA'] = time.monotonic() + 90
        self.assertEqual(fetch.blocked(), {'cover'})
        with self.assertRaises(remote.Cooling):
            fetch.cover({'title': '歌名', 'artist': '艺人'})
        fetch.brainz.assert_called_once()

    def test_local_recheck_requeues_without_forgetting_locks(self):
        self.job('k', priority=100)
        c = self.c
        m = dict(kind='audio', title='样本', artist='艺人', duration=182, form='单曲',
                 lyric_revision='vv', metadata_source='local', locks=['cover'])
        with c:
            c.execute("INSERT INTO xb_todo VALUES('k',1)")
            c.execute("INSERT INTO files(id,stage,checked) VALUES('k',1,12)")
            c.execute("INSERT INTO tracks(id,tab,meta,lyric_status) VALUES('k','audio',?,'none')",
                      (json.dumps(m),))
            c.execute("INSERT INTO lyrics(id,doc) VALUES('k','{}')")
        self.net.tick()
        state = 'SELECT status,priority,attempts FROM xb_remote WHERE kind=?'
        self.assertEqual(tuple(c.execute(state, ('lyrics',)).fetchone()), ('retry', 100, 0))
        with c:
            c.execute("DELETE FROM xb_todo")
            online.enqueue(c, 'k')
        self.assertEqual(tuple(c.execute(state, ('lyrics',)).fetchone()), ('pending', 100, 0))
        self.assertEqual(c.execute(state, ('cover',)).fetchone()[0], 'skip')
        f = Future()
        self.net.pool.submit = Mock(return_value=f)
        self.net.next = 0
        self.net.tick()
        self.net.tick()
        self.net.pool.submit.assert_called_once()
        f.set_result(None)
        self.assertTrue(self.net.wakeup.is_set())
        self.net.tick()
        self.assertEqual(c.execute(state, ('lyrics',)).fetchone()[0], 'missing')

    def test_malformed_json_not_sticky(self):
        fetch = self.net.fetch
        url = 'https://example.invalid/lookup'
        fetch.cache['test', url] = b'bad'
        fetch.bytes = 3
        with self.assertRaises(remote.Temporary):
            fetch.obj('test', url)
        self.assertEqual((len(fetch.cache), fetch.bytes), (0, 0))

    def test_idle_second_slot_does_not_touch_the_same_track_or_write_out_of_order(self):
        c=self.c
        for key in ('one','two'):
            self.job(key)
            self.job(key,'cover')
            with c:
                m=dict(kind='audio',title='测试',artist='测试歌手',duration=167,form='单曲',
                       lyric_revision='r',metadata_source='local')
                c.execute('INSERT INTO files(id,stage,checked) VALUES(?,1,12)',(key,))
                c.execute("INSERT INTO tracks(id,tab,meta,lyric_status) VALUES(?,'audio',?,'none')",
                          (key,json.dumps(m)))
                c.execute("INSERT INTO lyrics(id,doc) VALUES(?,'{}')",(key,))
        def step(mem):
            with c:worker.put(c,host_memory=mem,host_cpu=42,host_iowait=5,scan_pressure=1)
            self.net.next=0
            self.net.tick()
        first,second=Future(),Future()
        self.net.pool.submit=Mock(side_effect=[first,second])
        step(89)
        step(89)
        self.assertEqual(self.net.pool.submit.call_count,1)
        step(82)
        self.assertEqual(self.net.job[0],'one')
        self.assertEqual(self.net.extra[1][0],'two')
        self.assertEqual(self.net.pool.submit.call_count,2)
        second.set_result(None)
        step(89)
        self.assertIs(self.net.future,first)
        self.assertEqual(list(c.execute("SELECT id FROM xb_remote WHERE status='missing'"))[0][0],'two')
        self.assertEqual(c.execute("SELECT count(*) FROM xb_remote WHERE status='pending'").fetchone()[0],3)

    def test_extra_routes_stay_available_during_provider_cooldowns(self):
        f=self.net.fetch
        f.cover_sites=f.lyric_sites=('酷狗','酷我')
        for s in ('LRCLIB','网易云','MusicBrainz','酷我'):f.cooldown[s]=time.monotonic()+60
        self.assertEqual(f.blocked(),set())
        f.cooldown['酷狗封面']=time.monotonic()+60
        self.assertEqual(f.blocked(),{'cover'})
        f.cooldown['酷狗']=time.monotonic()+60
        self.assertEqual(f.blocked(),{'cover','lyrics'})

    def test_local_snapshot_replaced_during_request(self):
        self.job('k')
        c = self.c
        m = dict(kind='audio', title='样本', artist='艺人', duration=182, form='单曲',
                 lyric_revision='new', metadata_source='local')
        with c:
            c.execute("INSERT INTO files(id,stage,checked) VALUES('k',1,12)")
            c.execute("INSERT INTO tracks(id,tab,meta,lyric_status) VALUES('k','audio',?,'none')",
                      (json.dumps(m),))
            c.execute("INSERT INTO lyrics(id,doc) VALUES('k','{}')")
            online.save(c, 'k', 'lyrics', '{"lyric_revision":"old"}', None, {}, True)
        row = c.execute('SELECT status,reason,attempts FROM xb_remote').fetchone()
        self.assertEqual(tuple(row), ('retry', 'local_check', 0))
        with c:
            c.execute("INSERT INTO studio_decision VALUES('k',1,'manual','','{}')")
            online.save(c, 'k', 'lyrics', '{"lyric_revision":"old"}', None, {}, True)
        self.assertEqual(c.execute('SELECT status FROM xb_remote').fetchone()[0], 'skip')
        self.assertEqual(c.execute('SELECT doc FROM lyrics').fetchone()[0], '{}')
