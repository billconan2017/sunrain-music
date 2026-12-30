# SPDX-License-Identifier: GPL-3.0-only
"""No real media, provider calls, or live music directories."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mutagen.flac import FLAC
from mutagen.id3 import ID3

import inplace
import library
import tagcore
from batch import Batch
from test_batch import OPTIONS, answer, artwork


@unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux service')
class InPlace(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'SUNRAIN_INPLACE': 'true'}))
        self.enterContext(patch.object(library.shutil, 'disk_usage', return_value=SimpleNamespace(free=2**32)))
        self.provider = self.enterContext(patch.object(library, 'enrich', return_value=answer()))
        top = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root, self.out = top/'songs', top/'store'
        self.root.mkdir()
        self.out.mkdir()
        self.lib = library.Library({'测试': self.root}, self.out)
        self.addCleanup(self.lib.db.close)

    def song(self, suffix='.mp3'):
        path = self.root / ('示例' + suffix)
        if suffix == '.mp3':
            payload = (bytes.fromhex('ff fb 90 64') + bytes(413)) * 900
            path.write_bytes(payload)
        else:
            length = ((44100 << 44) | (1 << 41) | (15 << 36) | (44100 * 40)).to_bytes(8, 'big')
            header = b'fLaC\x80\0\0\x22\x10\0\x10\0' + bytes(6) + length + bytes(16)
            payload = b'\xff\xf8' + bytes(4096)
            path.write_bytes(header + payload)
        tagcore.write_tags(path, {'title': '曲名', 'artist': '歌手'})
        path.chmod(0o640)
        self.lib.refresh()
        return path, self.lib.listing()['tracks'][0]['id'], payload

    def test_mp3_round_trip_rekeys_tracks_and_fingerprints(self):
        path, key, payload = self.song()
        before = path.stat()
        db = library.audio_db(self.lib.cache/'fp.db')
        self.addCleanup(db.close)
        with db:
            db.execute('INSERT INTO chroma VALUES(?,?)', (key, b'sample'))
        self.assertTrue(self.lib.listing()['inplace'])
        art = artwork()
        self.assertEqual(self.lib.copy(key, {'year': '2025'}, art, 'line 1'), '测试/示例.mp3')
        after = path.stat()
        self.assertEqual((after.st_uid, after.st_gid, stat.S_IMODE(after.st_mode)),
                         (before.st_uid, before.st_gid, 0o640))
        self.assertGreater(after.st_mtime_ns, before.st_mtime_ns)
        self.assertTrue(path.read_bytes().endswith(payload))
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(list(self.lib.imports.iterdir()), [])
        self.assertEqual((self.lib.view/'测试'/path.name).resolve(), path)
        row = self.lib.listing()['tracks'][0]
        self.assertNotEqual(key, row['id'])
        self.assertFalse(row['imported'])
        self.assertEqual(row['bytes'], path.stat().st_size)
        self.assertEqual((row['year'], row['cover'], row['lyrics']), ('2025', True, True))
        self.assertEqual(db.execute('SELECT fp FROM chroma WHERE id=?', (row['id'],)).fetchone(), (b'sample',))
        with self.assertRaises(KeyError):
            self.lib.copy(key, {'title': '过期编辑'})
        self.lib.refresh()
        self.assertEqual(self.lib.listing()['tracks'][0]['id'], row['id'])
        self.lib.copy(row['id'], {'title': '二次编辑'})
        self.assertEqual(tagcore.read_tags(path)['title'], '二次编辑')
        saved = ID3(path)
        self.assertEqual(saved.getall('APIC')[0].data, art)
        self.assertEqual(saved.getall('USLT')[0].text, 'line 1')

    def test_lyrics_notify_the_display_directory_without_replacing_the_link(self):
        path, key, _ = self.song()
        link = self.lib.view / '测试' / path.name
        inode = link.lstat().st_ino
        os.utime(link.parent, (100, 100))
        self.lib.copy(key, {}, None, 'timed-text')
        self.assertGreater(link.parent.stat().st_mtime, 100)
        self.assertEqual(link.lstat().st_ino, inode)
        self.assertEqual(link.resolve(strict=True), path)
        self.assertEqual(list(link.parent.iterdir()), [link])
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(ID3(link).getall('USLT')[0].text, 'timed-text')

    def test_notification_does_not_follow_a_replaced_display_directory(self):
        path, key, _ = self.song()
        original = self.lib.view / '测试'
        original.rename(self.lib.view / 'moved')
        original.symlink_to(self.root, target_is_directory=True)
        with patch.object(library.tempfile, 'NamedTemporaryFile') as create:
            self.lib._notify_player(self.lib.items[key][0], path)
            create.assert_not_called()

    def test_flac_repeated_edits_keep_extras_and_adjacent_files(self):
        path, _, payload = self.song('.flac')
        flac = FLAC(path)
        flac['comment'] = ['保留', '第二条']
        flac.save()
        lrc = path.with_suffix('.lrc')
        lrc.write_text('sidecar')
        self.lib.refresh()
        key = next(iter(self.lib.items))
        # The external edit invalidates the previous approval.
        row = self.lib.listing()['tracks'][0]
        self.assertEqual(row['reviewStatus'], 'pending')
        self.lib.review(key, 'approve', row['reviewVersion'])
        self.lib.copy(key, {'track': '3/12'}, artwork())
        self.assertTrue(self.lib.listing()['tracks'][0]['lyrics'])
        self.lib.copy(next(iter(self.lib.items)), {'album': '专辑'})
        saved = FLAC(path)
        self.assertEqual(saved['comment'], ['保留', '第二条'])
        self.assertEqual(saved['tracknumber'], ['3/12'])
        self.assertTrue(saved.pictures)
        self.assertTrue(path.read_bytes().endswith(payload))
        self.assertEqual(set(self.root.iterdir()), {path, lrc})

    def test_no_changes_no_write_and_no_copy_mode_resume(self):
        path, key, _ = self.song()
        original = path.stat()
        self.assertIsNone(self.lib.copy(key, {'title': '曲名'}))
        self.assertEqual(original.st_ino, path.stat().st_ino)
        job = Batch(self.lib)
        job.update(status='running', dryRun=False)
        job.restart.write_text(json.dumps(OPTIONS), encoding='utf8')
        self.assertIsNone(Batch(self.lib).pending)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_restart_skips_verified_version_but_new_job_can_fill_more(self):
        path, key, _ = self.song()
        self.lib.copy(key, {'year': '2025'}, batch_id='first')
        self.lib.refresh()
        job = Batch(self.lib)
        job.update(status='running', dryRun=False)
        job.restart.write_text(json.dumps(OPTIONS | {'_inplaceJob': 'first'}), encoding='utf8')
        resumed = Batch(self.lib)
        resumed.resume()
        resumed.thread.join(10)
        self.assertEqual(resumed.get()['skipped'], 1)
        self.provider.assert_not_called()
        self.provider.return_value = answer({'album': '续补'})
        resumed.start(OPTIONS)
        resumed.thread.join(10)
        self.assertEqual(resumed.get()['imported'], 1, resumed.get())
        self.assertEqual(tagcore.read_tags(path)['album'], '续补')
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_hardlink_symlink_and_leftover_overlay_rejected(self):
        path, key, _ = self.song()
        other = path.with_name('another.mp3')
        os.link(path, other)
        with self.assertRaises(ValueError):
            self.lib.copy(key, {'title': '不应写入'})
        other.unlink()
        self.lib.tag_view.mkdir()
        overlay = self.lib.tag_view/(key + '.mp3')
        overlay.write_bytes(path.read_bytes())
        self.assertTrue(self.lib.listing()['tracks'][0]['readonly'])
        with self.assertRaises(ValueError):
            self.lib.copy(key, {'title': '不应写入'})
        overlay.unlink()
        path.rename(other)
        path.symlink_to(other)
        with self.assertRaises(ValueError):
            self.lib.copy(key, {'title': '不应写入'})
        self.assertEqual(tagcore.read_tags(other)['title'], '曲名')

    def test_busy_writer_and_changed_source_rejected(self):
        import fcntl
        path, key, _ = self.song()
        original = path.read_bytes()
        with path.open('rb') as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            with self.assertRaises(ValueError):
                self.lib.copy(key, {'title': '冲突'})
        with patch.object(inplace, 'write_extras', side_effect=lambda *_: path.write_bytes(original + b'!')):
            with self.assertRaises(ValueError):
                self.lib.copy(key, {'title': '冲突'})
        self.assertEqual(path.read_bytes(), original + b'!')
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_audio_tamper_bad_extras_and_replace_error_leave_no_temp(self):
        path, key, _ = self.song('.flac')
        original = path.read_bytes()

        def tamper(staged, *_):
            with staged.open('r+b') as out:
                out.seek(-1, os.SEEK_END)
                out.write(b'!')

        with patch.object(inplace, 'write_extras', side_effect=tamper):
            with self.assertRaisesRegex(ValueError, '音频内容'):
                self.lib.copy(key, {'album': '专辑'})
        with patch.object(inplace, 'write_extras'):
            with self.assertRaisesRegex(ValueError, '歌词'):
                self.lib.copy(key, {}, lyrics='未写入')
        with patch.object(os, 'replace', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.lib.copy(key, {'album': '专辑'})
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(next(iter(self.lib.items)), key)
