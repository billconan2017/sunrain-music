"""Synthetic ISO BMFF headers and a disposable in-memory catalog only."""
from contextlib import ExitStack, nullcontext
import hashlib
import io
import json
import os
import sqlite3
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with ExitStack() as imports:
    if os.name == 'nt':
        imports.enter_context(patch.dict(sys.modules, fcntl=object()))
        for name in ('O_NOATIME', 'O_NOFOLLOW', 'O_DIRECTORY', 'O_CLOEXEC'):
            if not hasattr(os, name):
                imports.enter_context(patch.object(os, name, 0, create=True))
    import import_mv
    import libdb
    import worker


def u32(n):
    return n.to_bytes(4, 'big')


def box(name, data):
    return u32(len(data) + 8) + name + data


def track(kind, codec):
    hdlr = box(b'hdlr', bytes(8) + kind)
    stsd = box(b'stsd', bytes(4) + u32(1) + box(codec, bytes(16)))
    return box(b'trak', box(b'mdia', hdlr + box(b'minf', box(b'stbl', stsd))))


MOVIE = (box(b'ftyp', b'isom') + box(b'mdat', bytes(63)) +
         box(b'moov', box(b'mvhd', bytes(12) + u32(1000) + u32(333200))
             + track(b'vide', b'avc1') + track(b'soun', b'mp4a')))


class ImportMV(unittest.TestCase):
    def setUp(self):
        c = self.c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        worker.setup(c)
        worker.studio.setup(c)
        for sql in worker.reindex.SCHEMA:
            c.execute(sql)
        worker.projected.setup(c)
        with c:
            libdb.put(c, total=8, classified=6, deep_done=3, seed_video=5)
        self.spec = dict(path='视频/兼容版MV/艺人 - 样本.mp4', size=len(MOVIE),
                         title='样本', artist='艺人', source_id='a' * 24, duration=333.2)
        self.st = SimpleNamespace(st_mode=stat.S_IFREG, st_size=len(MOVIE), st_ino=29,
                                  st_dev=1, st_mtime_ns=2, st_ctime_ns=3, st_atime_ns=4)
        self.key = libdb.digest([self.spec['path'], libdb.signature(self.st)[:5]])[:24]
        for mock in (patch.object(import_mv, 'os', SimpleNamespace(stat=lambda *a, **kw: self.st)),
                     patch.object(libdb, 'access', self.access)):
            mock.start()
            self.addCleanup(mock.stop)

    def access(self, path, sig=None, folder=False):
        self.assertFalse(self.c.in_transaction)
        return nullcontext(50) if folder else io.BytesIO(MOVIE)

    def counts(self):
        return tuple(int(libdb.state(self.c, k))
                     for k in ('total', 'classified', 'deep_done', 'seed_video'))

    def test_insert_and_safe_retry(self):
        self.spec.update(sha256=hashlib.sha256(MOVIE).hexdigest())
        self.assertEqual(import_mv.register(self.c, self.spec), self.key)
        self.assertEqual(self.counts(), (9, 7, 4, 5))
        row = self.c.execute('SELECT * FROM files').fetchone()
        self.assertEqual(row['ver'], libdb.digest([self.key, []]))
        self.assertTrue(row['checked'] and row['stage'] == 1)
        self.assertEqual(json.loads(self.c.execute('SELECT meta FROM tracks').fetchone()[0])['source_id'], 'a' * 24)
        self.assertFalse(self.c.execute('SELECT 1 FROM xb_todo').fetchone())
        writes = self.c.total_changes
        self.st.st_atime_ns += 1
        self.assertEqual(import_mv.register(self.c, self.spec), self.key)
        self.assertEqual(writes, self.c.total_changes)
        with self.assertRaises(ValueError):
            import_mv.register(self.c, dict(self.spec, source_id='b' * 24))
        self.st.st_ino += 1
        with self.assertRaises(ValueError):
            import_mv.register(self.c, self.spec)
        self.assertEqual(self.counts(), (9, 7, 4, 5))

    def test_missing_credit_for_mix_only(self):
        spec = dict(self.spec, path='视频/兼容版MV/车载DJ串烧-0d46a07e.mp4', title='车载DJ串烧', artist='')
        import_mv.register(self.c, spec)
        self.assertEqual(self.c.execute('SELECT artist FROM xb_song').fetchone()[0], '')

    def test_rejections(self):
        for changes in (dict(path='视频/兼容版MV/../x.mp4'), dict(path='音频/x.mp4'),
                        dict(path='视频/兼容版MV/a.mkv'), dict(path='视频/兼容版MV/a\b.mp4'),
                        dict(size=1), dict(sig=[1, 2]), dict(sha256='0' * 64),
                        dict(duration=325), dict(duration=float('nan')), dict(title=''),
                        dict(artist=''), dict(source_id=self.key), dict(source_id='not_an_id')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                import_mv.register(self.c, dict(self.spec, **changes))
        for blob in (MOVIE[:-1], MOVIE.replace(b'avc1', b'hvc1'), MOVIE.replace(b'vide', b'data')):
            with self.assertRaises(ValueError):
                import_mv._movie(io.BytesIO(blob), len(blob))
        self.assertEqual(self.counts(), (8, 6, 3, 5))

    def test_rollback_and_orphan_protection(self):
        with patch.object(worker.reindex, 'project', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            import_mv.register(self.c, self.spec)
        self.assertFalse(self.c.in_transaction)
        for table in ('files', 'tracks', 'lyrics', 'studio_flags', 'class_index'):
            self.assertFalse(self.c.execute(f'SELECT 1 FROM {table}').fetchone())
        with self.c:
            self.c.execute("INSERT INTO lyrics VALUES(?, 'previous', NULL)", (self.key,))
        with self.assertRaises(ValueError):
            import_mv.register(self.c, self.spec)
        self.assertEqual(self.c.execute('SELECT doc FROM lyrics').fetchone()[0], 'previous')
        self.assertEqual(self.counts(), (8, 6, 3, 5))
