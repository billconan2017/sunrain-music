"""Deterministic night scheduling, no NAS, wall-clock sleeps or network calls."""
import asyncio
from concurrent.futures import Future
import json
import time
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import test_online_queue as fixtures
else:
    import test_online_queue as fixtures

online = fixtures.online
# Simulate the worker's local clock, independent of the developer's time zone.
MIDNIGHT = 20000 * 86400
IDLE = dict(host_memory=80, host_cpu=24, host_iowait=1, scan_pressure=0)


class NightLookups(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.QueueTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.net, self.db, self.job = fixture.net, fixture.c, fixture.job
        self.now = MIDNIGHT
        clock = Mock(localtime=time.gmtime, time=lambda: self.now, monotonic=lambda: self.now)
        timer = patch.object(online, 'time', clock)
        timer.start()
        self.addCleanup(timer.stop)
        self.update(**IDLE, heartbeat=self.now, stream_until=self.now-7200,
                    lyrics_v2=1, assets_v3=1)

    def update(self, **fields):
        with self.db:
            online.put(self.db, **fields)

    def slots(self, now, **fields):
        self.now = now
        fields.setdefault('heartbeat', now)
        self.update(**fields)
        return self.net.slots(now)

    def idle(self, start=MIDNIGHT, **fields):
        self.update(**dict(IDLE, **fields))
        return [self.slots(t) for t in range(start, start+121)]

    def test_local_clock_and_two_full_minutes_required(self):
        start = MIDNIGHT-3600
        self.assertEqual(self.slots(start-1), 2)  # 22:59:59
        self.assertEqual(self.net.mode, '常速')
        self.assertEqual(self.idle(start), [2]*120+[3])
        self.assertEqual(online.state(self.db, 'night_mode'), '夜间加速')
        self.assertEqual(self.slots(start+120), 3)  # same-second poll
        self.assertEqual(len(self.net.quiet), 121)
        end = MIDNIGHT+7*3600
        self.assertEqual(self.idle(end-121)[-1], 3)  # 06:59:59
        self.assertEqual(self.slots(end), 2)
        self.assertEqual(self.net.mode, '常速')
        self.assertFalse(self.net.quiet)

    def test_sparse_polls_can_still_measure_two_full_minutes(self):
        observations=[self.slots(t) for t in range(MIDNIGHT,MIDNIGHT+127,7)]
        self.assertEqual(observations[-2:],[2,3])

    def test_missing_stale_or_future_signals_prevent_boost(self):
        for key in ('heartbeat', 'stream_until'):
            with self.subTest(missing=key):
                self.assertEqual(self.idle()[-1], 3)
                with self.db:
                    self.db.execute("DELETE FROM state WHERE k=?", (key,))
                self.assertLessEqual(self.net.slots(self.now), 2)
                self.assertFalse(self.net.quiet)
                self.update(stream_until=MIDNIGHT-1)
        for drift in (-8, 1):
            with self.subTest(drift=drift):
                self.assertEqual(self.idle()[-1], 3)
                self.assertEqual(self.slots(self.now, heartbeat=self.now+drift), 2)
                self.assertFalse(self.net.quiet)
        self.assertEqual(self.idle()[-1], 3)
        self.assertEqual(self.slots(self.now+9), 2)
        self.assertEqual(len(self.net.quiet), 1)

    def test_resource_gates_clear_previous_idle_credit(self):
        for fields, expected in [
            ({'host_cpu':62}, 1), ({'host_memory':87}, 1), ({'host_iowait':15}, 1),
            ({'scan_pressure':2}, 1), ({'host_cpu':''}, 1),
            ({'host_memory':86}, 2), ({'host_iowait':10}, 2),
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(self.idle()[-1], 3)
                self.assertEqual(self.slots(self.now+1, **fields), expected)
                self.assertFalse(self.net.quiet)
        self.assertEqual(self.idle(host_cpu=50)[-1], 2)
        self.assertEqual(self.idle(host_iowait=6)[-1], 2)
        self.assertEqual(self.idle(host_cpu=49.9, host_iowait=5.9)[-1], 3)

    def test_urgent_and_local_work_have_priority(self):
        self.assertEqual(self.idle()[-1], 3)
        self.job('urgent', priority=90)
        self.assertEqual(self.slots(self.now+1), 2)
        self.assertFalse(self.net.quiet)
        with self.db:
            self.db.execute("UPDATE xb_remote SET status='missing'")
            self.db.execute("INSERT INTO xb_todo VALUES('local',1)")
        self.assertEqual(self.slots(self.now+1), 1)
        self.assertEqual(self.net.mode, '负载保护')

    def test_player_buffers_whole_track_and_never_shrinks_window(self):
        self.assertEqual(self.idle()[-1], 3)
        marker = online.PlaybackWindow()
        writes = []

        async def simulate():
            for duration in (0, 'bad', 360, 60, 99999):
                marker.touch(duration)
                await marker.task

        async def in_process(fn, arg):
            writes.append(arg)
            self.update(stream_until=arg)

        with patch.object(online.asyncio, 'to_thread', in_process):
            asyncio.run(simulate())
        self.assertEqual(writes, [self.now+300, self.now+420, self.now+14460])
        self.assertEqual(self.slots(self.now+1), 1)
        self.assertEqual(self.net.mode, '播放优先')
        self.assertEqual(self.idle(writes[-1]), [2]*120+[3])

    def prepare_jobs(self, names):
        for key in names:
            self.job(key, 'cover')
            self.job(key, 'lyrics')
            meta=dict(kind='audio', title='样本', artist='样本歌手', duration=182, form='单曲',
                      lyric_revision='original', metadata_source='local')
            with self.db:
                self.db.execute('INSERT INTO files(id,stage,checked) VALUES(?,1,12)', (key,))
                self.db.execute("INSERT INTO tracks(id,tab,meta,lyric_status) VALUES(?,'audio',?,'none')",
                                (key,json.dumps(meta)))
                self.db.execute("INSERT INTO lyrics(id,doc) VALUES(?,'{}')", (key,))

    def step(self, **fields):
        self.now += 1
        self.update(heartbeat=self.now, **fields)
        self.net.tick()

    def test_three_distinct_tracks_third_prefers_lyrics_and_returns_first(self):
        self.prepare_jobs(('first', 'second', 'third', 'fourth'))
        first, second, third = Future(), Future(), Future()
        self.net.pool.submit = Mock(side_effect=[first, second, third])
        self.assertEqual(self.idle()[-1], 3)
        for _ in range(5):
            self.step()
        self.assertEqual(self.net.pool.submit.call_count, 3)
        self.assertEqual(self.net.job[:2], ('first', 'cover'))
        self.assertEqual(self.net.extra[1][:2], ('second', 'cover'))
        self.assertEqual(self.net.third[1][:2], ('third', 'lyrics'))
        sql = "SELECT id,kind FROM xb_remote WHERE status='missing' ORDER BY id"
        third.set_result(None)
        self.assertTrue(self.net.wakeup.is_set())
        self.assertFalse(self.db.execute(sql).fetchall())  # callback never writes
        self.step(stream_until=self.now+300)
        self.assertEqual([tuple(r) for r in self.db.execute(sql)], [('third','lyrics')])
        self.assertIs(self.net.future, first)
        self.assertIs(self.net.extra[0], second)
        second.set_result(None)
        self.step()
        self.assertIs(self.net.future, first)
        self.assertEqual([r[0] for r in self.db.execute(sql)], ['second','third'])
        self.assertEqual(self.net.pool.submit.call_count, 3)  # no refill during playback

    def test_two_tracks_never_occupy_three_slots_and_pause_blocks_writes(self):
        self.prepare_jobs(('first', 'second'))
        first, second = Future(), Future()
        self.net.pool.submit = Mock(side_effect=[first, second])
        self.assertEqual(self.idle()[-1], 3)
        for _ in range(4):
            self.step()
        self.assertEqual(self.net.pool.submit.call_count, 2)
        first.set_result(None)
        self.step(paused='memory')
        self.assertFalse(self.net.quiet)
        self.assertEqual(self.db.execute("SELECT count(*) FROM xb_remote WHERE status='pending'").fetchone()[0],4)
        self.step(paused='', host_memory=88)
        self.assertEqual(self.db.execute("SELECT count(*) FROM xb_remote WHERE status='missing'").fetchone()[0],1)
        self.assertEqual(self.net.pool.submit.call_count, 2)

    def test_eta_counts_untried_lyrics_not_artwork_matches_or_retries(self):
        with self.db:
            self.db.executemany("""INSERT INTO xb_remote(id,kind,status,priority)
                VALUES(?,'lyrics','pending',20)""", [(str(i),) for i in range(130)])
        self.job('art','cover')
        self.job('retry',status='retry')
        self.job('old')
        with self.db:
            self.db.execute("UPDATE xb_remote SET attempts=2 WHERE id='old'")
        self.net.sample(self.now)
        self.assertEqual(online.pace(self.db,self.now)['untried'],130)
        for i in range(1,6):
            self.now += 120
            with self.db:
                self.db.execute("""UPDATE xb_remote SET status='missing',attempts=1
                    WHERE rowid IN (SELECT rowid FROM xb_remote WHERE kind='lyrics'
                    AND status='pending' AND attempts=0 ORDER BY rowid LIMIT 6)""")
            self.net.sample(self.now)
            if i<5:
                self.assertIsNone(online.pace(self.db,self.now)['per_hour'])
        self.update(heartbeat=self.now)
        summary=online.status(self.db)
        self.assertEqual(summary['lyrics'],0)
        self.assertEqual(summary['speed'],dict(untried=100,per_hour=180,window=600,hours=0.6))
        self.assertEqual(online.pace(self.db,self.now+181),{})
        self.update(heartbeat=self.now-15)
        self.assertEqual(online.status(self.db)['speed'],{})
        self.update(heartbeat=self.now,paused='manual')
        self.assertEqual(online.status(self.db)['speed'],{})
        self.job('new')
        self.net.sample(self.now+120)
        self.assertIsNone(online.pace(self.db,self.now+120)['per_hour'])

    def test_eta_suppressed_for_small_or_interrupted_samples(self):
        self.update(lyric_pace=json.dumps([[self.now-600,20],[self.now,1]]))
        self.assertIsNone(online.pace(self.db,self.now)['per_hour'])
        self.net.sample(self.now+241)
        self.assertEqual(online.pace(self.db,self.now+241)['window'],0)
        self.update(lyric_pace='bad')
        self.assertEqual(online.pace(self.db,self.now),{})


if __name__=='__main__':
    unittest.main()
