# SPDX-License-Identifier: GPL-3.0-only
"""Offline review/publication integration tests with temporary synthetic media."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import identify
import library
import tagcore
from batch import Batch
from test_batch import FP, OPTIONS


class ReviewLibrary(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.music, self.store = root/'songs', root/'store'
        self.music.mkdir()
        self.store.mkdir()
        self.enterContext(patch.dict(os.environ, {'SUNRAIN_INPLACE':'true'}))
        self.enterContext(patch.object(library.shutil,'disk_usage',return_value=SimpleNamespace(free=2**32)))
        self.provider = self.enterContext(patch.object(library,'enrich',side_effect=AssertionError('offline')))
        self.fp = self.enterContext(patch.object(identify,'fp_job',side_effect=lambda pair: (pair[0], FP)))
        self.open_library()

    def open_library(self):
        self.lib = library.Library({'歌曲':self.music}, self.store)
        self.addCleanup(self.lib.db.close)
        self.view = self.lib.view/'歌曲'

    def song(self, name='one.mp3', **tags):
        path = self.music/name
        if path.suffix == '.mp3':
            path.write_bytes((bytes.fromhex('ff fb 90 64') + bytes(413)) * 900)
        else:
            seconds = 23.46
            length = ((44100<<44) | (1<<41) | (15<<36) | round(44100*seconds)).to_bytes(8,'big')
            path.write_bytes(b'fLaC\x80\0\0\x22\x10\0\x10\0' + bytes(6) + length + bytes(16) +
                             b'\xff\xf8' + bytes(4096))
        tagcore.write_tags(path, tags)
        return path

    def row(self, name='one.mp3'):
        return next(t for t in self.lib.listing()['tracks'] if t['path']=='歌曲/'+name)

    def test_confirmed_pending_job_publishes_after_safe_write(self):
        path=self.song(title='云下灯塔')
        self.lib.refresh(True)
        job=Batch(self.lib)
        with patch('auto_batch.Matcher.propose',return_value=({'artist':'纸舟甲'},'credits')), \
                patch('auto_batch._extras',return_value=None):
            job.start(OPTIONS | dict(pendingAuto=True,inplace=True))
            job.thread.join(15)
        self.assertEqual(job.get()['status'],'done',job.get())
        self.assertEqual(job.get()['recognized'],1)
        self.assertTrue(self.row()['published'])
        self.assertEqual(tagcore.read_tags(path)['artist'],'纸舟甲')
        self.assertEqual(list(self.music.iterdir()),[path])
        before,after=self.lib.db.execute('SELECT before_id,after_id FROM recognition_log').fetchone()
        self.assertTrue(after and before!=after)

    def test_supplement_needs_unique_album_and_matching_credits(self):
        from auto_batch import _extras
        row=dict(path='test.mp3',title='晴空',artist='甲乙',duration=205,album='')
        lib=SimpleNamespace(cache=self.store,lookup=lambda k:(row,None),
                            resolve=lambda k,fields,*args:dict(fields=dict(fields)))
        result=dict(row,album='甲')
        with patch('auto_batch.lookup',return_value=[result,dict(result,artist='丙',album='乙')]):
            self.assertEqual(_extras(lib,'a')['fields'],{'album':'甲'})
        with patch('auto_batch.lookup',return_value=[result,dict(result,album='乙')]):
            self.assertEqual(_extras(lib,'a')['fields'],{})

    def test_missing_identity_kept_out_of_view_candidates_and_batch(self):
        path = self.song('甲乙 - 候选曲名.mp3', title='候选曲名')
        path.with_suffix('.lrc').write_text('test')
        original = path.read_bytes()
        self.lib.refresh()
        row = self.row(path.name)
        self.assertEqual(row['reviewIssues']['artist'], 'missing')
        self.assertFalse(row['published'])
        self.assertTrue(row['predictedArtist'])
        self.assertFalse(list(self.lib.view.rglob('*')))
        for dry in (True, False):
            job = Batch(self.lib)
            job.start(OPTIONS | dict(dryRun=dry))
            job.thread.join(10)
            self.assertEqual((job.get()['status'], job.get()['total']), ('done', 0))
        self.provider.assert_not_called()
        with self.assertRaises(ValueError):
            self.lib.copy(row['id'], {'artist':'绕过审核'})
        with self.assertRaises(ValueError):
            self.lib.review(row['id'], 'approve', row['reviewVersion'])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.view/path.name).is_symlink())

    def test_automatic_pass_does_not_require_optional_credits_or_lyrics(self):
        path = self.song(title='0007', artist='Ćwiczenie', album='未分类专辑')
        self.lib.refresh()
        row = self.row()
        self.assertEqual(row['reviewStatus'], 'approved')
        self.assertEqual(row['reviewIssues']['album'], 'placeholder')
        self.assertEqual(row['reviewIssues']['composer'], 'missing')
        self.assertFalse(row['lyrics'])
        self.assertEqual((self.view/path.name).resolve(), path)
        json.dumps(self.lib.listing())

    @unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux in-place writes')
    def test_broken_optional_credits_are_reviewed_and_can_be_corrected(self):
        path = self.song(title='样本',artist='歌手',album='锟斤拷',albumArtist='甲\u200b乙',composer='�')
        self.lib.refresh()
        row = self.row()
        self.assertFalse(row['published'])
        for field in ('album','albumArtist','composer'):
            self.assertEqual(row['reviewIssues'][field], 'garbled')
        job = Batch(self.lib)
        job.start(OPTIONS | dict(onlyMissing=False))
        job.thread.join(10)
        self.assertEqual((job.get()['status'],job.get()['total']), ('done',0))
        self.provider.assert_not_called()
        with self.assertRaises(ValueError):
            self.lib.review(row['id'],'approve',row['reviewVersion'],{'album':'修复专辑'})
        self.lib.review(row['id'],'reject',row['reviewVersion'],reason='核对署名')
        corrections = {'album':'修复专辑','albumArtist':'甲乙','composer':'丙'}
        self.lib.review(row['id'],'resubmit',self.row()['reviewVersion'],corrections)
        result = self.lib.review(row['id'],'approve',self.row()['reviewVersion'])
        self.assertTrue(result['published'])
        actual = tagcore.read_tags(path)
        self.assertEqual({key:actual[key] for key in corrections},corrections)

    @unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux in-place writes')
    def test_reject_resubmit_restart_and_approve_verified_inplace(self):
        path = self.song(title='Track 01', artist='歌手')
        before = path.read_bytes()
        self.lib.refresh()
        first = self.row()
        key = first['id']
        with self.assertRaises(ValueError):
            self.lib.review(key, 'reject', first['reviewVersion'], reason='  ')
        self.lib.review(key, 'reject', first['reviewVersion'], reason='请核对标题')
        self.open_library()
        self.lib.refresh()
        manual = self.row()
        self.assertEqual(manual['reviewReason'], '请核对标题')
        self.assertEqual(self.lib.listing()['reviewManual'], 1)
        self.assertEqual(self.lib.lookup(key)[1], path)
        with self.assertRaises(ValueError):
            self.lib.review_input(key)
        with self.assertRaises(ValueError):
            self.lib.review(key, 'approve', manual['reviewVersion'], {'title':'跳过手填'})
        with self.assertRaises(ValueError):
            self.lib.review(key, 'resubmit', manual['reviewVersion'], {'album':'不含身份'})
        fields = {'title':'新标题', 'composer':'署名'}
        self.lib.review(key, 'resubmit', manual['reviewVersion'], fields)
        self.open_library()
        self.lib.refresh()
        pending = self.row()
        self.assertEqual(pending['reviewStatus'], 'pending')
        self.assertEqual(pending['reviewOriginal']['title'], 'Track 01')
        self.assertEqual(self.lib.review_input(key)['title'], fields['title'])
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.lib.review(key, 'approve', first['reviewVersion'])
        result = self.lib.review(key, 'approve', pending['reviewVersion'])
        self.assertTrue(result['published'])
        self.assertNotEqual(result['id'], key)
        self.assertEqual((self.view/path.name).resolve(), path)
        self.assertEqual(tagcore.read_tags(path)['composer'], '署名')
        self.assertEqual(list(self.music.iterdir()), [path])
        self.open_library()
        self.lib.refresh()
        self.assertEqual((self.row()['title'],self.row()['reviewStatus']), ('新标题','approved'))

    def test_same_path_replacement_does_not_inherit_approval(self):
        path = self.song(title='第一首', artist='歌手')
        self.lib.refresh()
        first = self.row()
        other = self.song('two.mp3', title='第二首', artist='歌手')
        other.replace(path)
        with self.assertRaises(ValueError):
            self.lib.review(first['id'], 'reject', first['reviewVersion'], reason='过期')
        self.lib.refresh()
        second = self.row()
        self.assertNotEqual(second['id'], first['id'])
        self.assertEqual(second['reviewStatus'], 'pending')
        self.assertFalse((self.view/path.name).is_symlink())
        with self.assertRaises(ValueError):
            self.lib.review(second['id'], 'approve', first['reviewVersion'])
        self.lib.review(second['id'], 'approve', second['reviewVersion'])
        self.assertTrue((self.view/path.name).is_symlink())

    @unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux service')
    def test_copy_mode_review_and_rejection_never_edit_original_or_make_another_copy(self):
        with patch.dict(os.environ, {'SUNRAIN_INPLACE':'false'}):
            self.open_library()
        path = self.song(title='样本')
        before = path.read_bytes()
        self.lib.refresh()
        key = self.row()['id']
        self.lib.review(key,'approve',self.row()['reviewVersion'],{'artist':'甲'})
        managed = (self.view/path.name).resolve(strict=True)
        self.assertTrue(managed.is_relative_to(self.lib.imports))
        self.lib.review(key,'reject',self.row()['reviewVersion'],reason='署名需修正')
        self.assertFalse((self.view/path.name).is_symlink())
        self.lib.review(key,'resubmit',self.row()['reviewVersion'],{'artist':'乙'})
        result = self.lib.review(key,'approve',self.row()['reviewVersion'])
        self.assertTrue(result['published'])
        self.lib.refresh()
        self.assertEqual(self.row()['artist'],'乙')
        self.assertEqual(list(self.lib.imports.rglob('*.mp3')), [managed])
        self.assertEqual(path.read_bytes(),before)

    def test_same_inode_size_and_restored_mtime_still_invalidates(self):
        path = self.song(title='第一首', artist='歌手')
        self.lib.refresh()
        first = self.row()
        old = path.stat()
        with path.open('r+b') as stream:
            stream.seek(-1,os.SEEK_END)
            stream.write(b'!')
        os.utime(path, ns=(old.st_atime_ns,old.st_mtime_ns))
        if path.stat().st_ctime_ns == old.st_ctime_ns:
            self.skipTest('filesystem lacks subsecond ctime')
        with self.assertRaises(ValueError):
            self.lib.lookup(first['id'])
        self.assertFalse((self.view/path.name).is_symlink())
        self.lib.refresh()
        current = self.row()
        self.assertEqual(current['id'], first['id'])
        self.assertNotEqual(current['reviewVersion'], first['reviewVersion'])
        self.assertFalse(current['published'])
        self.assertFalse((self.view/path.name).is_symlink())

    @unittest.skipUnless(Path('/proc/self/fd').is_dir(), 'Linux in-place writes')
    def test_pending_lossless_cannot_hide_approved_mp3_then_reselect_on_decision(self):
        first = self.song(title='示例曲',artist='歌手')
        second = self.song('two.flac',title='示例曲')
        self.lib.refresh(compute=True)
        self.fp.assert_not_called()
        self.assertEqual((self.view/first.name).resolve(), first)
        self.assertFalse((self.view/second.name).is_symlink())
        row = self.row(second.name)
        self.lib.review(row['id'], 'approve', row['reviewVersion'], {'artist':'歌手'})
        self.assertEqual(self.lib.listing()['duplicates'], 1)
        self.assertFalse((self.view/first.name).is_symlink())
        self.assertEqual((self.view/second.name).resolve(), second)
        row = self.row(second.name)
        self.lib.review(row['id'], 'reject', row['reviewVersion'], reason='版本需复核')
        self.assertEqual((self.view/first.name).resolve(), first)
        self.assertFalse((self.view/second.name).is_symlink())
        self.assertTrue(first.is_file() and second.is_file())
