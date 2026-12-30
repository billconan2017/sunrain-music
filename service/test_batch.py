# SPDX-License-Identifier: GPL-3.0-only
"""Offline integration tests. Only temporary, synthetic files and in-memory fingerprints."""
import io
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mutagen.flac import FLAC
from PIL import Image

import identify
from extended import whole_song
import library
import localtags
import tagcore
from batch import Batch


OPTIONS = dict(scope='全部', tags=True, cover=True, lyrics=True, onlyMissing=True, dryRun=False)
FP = struct.pack('<200I', *range(200))


def answer(fields=None, cover=None, lyrics=''):
    result = dict(fields=fields or {}, cover=cover, lyrics=lyrics, notes=[])
    result['sources'] = {k: '测试来源' for k, v in result.items() if v}
    return result


def artwork():
    data = io.BytesIO()
    Image.new('RGB', (96, 96), 'blue').save(data, 'JPEG')
    return data.getvalue()


class Curation(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.inbox, self.ready, self.out = base / 'inbox', base / 'ready', base / 'out'
        for folder in (self.inbox, self.ready, self.out):
            folder.mkdir()
        self.lib = library.Library({'未刮削': self.inbox, '已刮削': self.ready}, self.out)
        self.addCleanup(self.lib.db.close)
        self.addCleanup(localtags.embedded.cache_clear)
        self.job = Batch(self.lib)
        self.provider = self.enterContext(patch.object(library, 'enrich', autospec=True, return_value=answer()))
        self.fp = self.enterContext(patch.object(identify, 'fp_job', side_effect=lambda pair: (pair[0], FP)))
        self.enterContext(patch.object(library.shutil, 'disk_usage', return_value=SimpleNamespace(free=1 << 32)))

    def song(self, name, seconds, *, ready=False, artist='示例歌手', album='示例专辑', complete=False):
        # FLAC STREAMINFO with synthetic duration and no encoded audio frames.
        path = (self.ready if ready else self.inbox) / (name + '.flac')
        stream = ((44100 << 44) | (1 << 41) | (15 << 36) | (44100 * seconds)).to_bytes(8, 'big')
        path.write_bytes(b'fLaC\x80\0\0\x22\x10\0\x10\0' + bytes(6) + stream + bytes(16))
        obj = FLAC(path)
        obj['title'] = name
        if artist:
            obj['artist'] = artist
        if album:
            obj['album'] = album
        if complete:
            obj['albumartist'] = artist
            obj['date'] = '2022'
            obj['tracknumber'] = '2'
        obj.save()
        return path

    def finish(self):
        self.job.thread.join(timeout=10)
        self.assertFalse(self.job.thread.is_alive(), '后台线程未退出')
        return self.job.get()

    def execute(self, **values):
        self.job.start(OPTIONS | values)
        state = self.finish()
        self.assertEqual(state['status'], 'done', state)
        self.assertEqual(state['errors'], 0, state)
        return state

    def test_status_exposes_only_safe_switches_and_keeps_counts_separate(self):
        self.lib.refresh()
        self.job.start({**OPTIONS, 'dryRun':True, 'cover':False, 'private':'unused'})
        self.job.thread.join(3)
        state = self.job.get()
        self.assertEqual(state['options'], dict(onlyMissing=True, tags=True, cover=False, lyrics=True))
        self.assertNotIn('private', state)
        self.assertNotIn('_inplaceJob', state)
        self.assertEqual(state['lyrics'], 0)
        self.assertEqual(Batch(self.lib).get()['options'], state['options'])

    def test_preview_filters_scope_and_never_writes_or_queries(self):
        candidate = self.song('待整理', 30)
        self.song('已完整', 40, complete=True)
        self.song('缺歌手', 50, artist='')
        self.song('其他目录', 60, ready=True)
        original = candidate.read_bytes()
        self.lib.refresh()
        with patch.object(self.lib, 'copy') as copy, patch.object(self.lib, 'resolve') as resolve:
            state = self.execute(dryRun=True, scope='未刮削', cover=False, lyrics=False)
        self.assertEqual((state['total'], state['processed'], state['eligible'], state['skipped']), (2, 2, 1, 1))
        self.assertEqual(self.lib.listing()['reviewPending'], 1)
        self.assertEqual(state['bytes'], len(original))
        self.assertEqual(candidate.read_bytes(), original)
        self.assertFalse(list(self.lib.imports.iterdir()))
        copy.assert_not_called()
        resolve.assert_not_called()
        self.provider.assert_not_called()
        self.fp.assert_not_called()

    def test_mock_enrichment_publishes_one_verified_copy_and_survives_refresh(self):
        source = self.song('待补全', 35, album='')
        before = source.read_bytes()
        self.lib.refresh()
        link = self.lib.view / '未刮削' / source.name
        self.assertEqual(link.resolve(strict=True), source)
        fields = dict(album='测试专辑', year='2023', track='3', albumArtist='示例歌手')
        self.provider.return_value = answer(fields, artwork(), 'mock-text')
        state = self.execute()
        self.assertEqual([state[k] for k in ('imported', 'tags', 'covers', 'lyrics')], [1, 1, 1, 1])
        files = list(self.lib.imports.rglob('*.flac'))
        self.assertEqual(len(files), 1)
        saved = tagcore.read_tags(files[0])
        self.assertEqual({k: saved[k] for k in fields}, fields)
        self.assertTrue(saved['cover'] and saved['lyrics'])
        self.assertEqual(source.read_bytes(), before)
        self.lib.refresh()
        self.assertEqual(link.resolve(strict=True), files[0])
        self.assertTrue(self.lib.listing()['tracks'][0]['imported'])
        again = self.execute()
        self.assertEqual((again['imported'], again['skipped']), (0, 1))
        self.provider.assert_called_once()

    def overlay(self, key, base, **fields):
        root = self.lib.imports / '.tag-view'
        root.mkdir(exist_ok=True)
        version = self.lib.identity(self.lib.items[key][0]['path'], base.stat())
        path = root / (version + base.suffix.lower())
        path.write_bytes(base.read_bytes())
        tagcore.write_tags(path, fields)
        return path

    def test_source_overlay_preserves_identity_credits_and_explicit_edits(self):
        original = self.song('旧标题', 48)
        raw = original.read_bytes()
        self.lib.refresh()
        key = self.lib.listing()['tracks'][0]['id']
        fixed = self.overlay(key, original, title='校正标题', artist='校正歌手')
        localtags.write_extras(fixed, artwork(), 'mock-text')
        before = fixed.read_bytes()
        self.lib.refresh()
        link = self.lib.view / '未刮削' / original.name
        self.assertEqual(link.resolve(strict=True), fixed)
        row = self.lib.listing()['tracks'][0]
        self.assertEqual((row['id'], row['title'], row['artist'], row['imported']),
                         (key, '校正标题', '校正歌手', False))
        self.assertEqual(self.lib.items[key][0]['title'], '旧标题')
        self.assertFalse(self.lib.db.execute('SELECT id FROM copies').fetchall())
        self.assertEqual(self.lib.lookup(key)[0]['title'], '校正标题')
        self.lib.resolve(key, {}, False, False, True)
        self.assertEqual(self.provider.call_args.args[0]['title'], '校正标题')
        dest = self.lib.imports / self.lib.copy(key, dict(title='人工标题', year='2024'))
        saved = tagcore.read_tags(dest)
        self.assertEqual((saved['title'], saved['artist'], saved['year']), ('人工标题', '校正歌手', '2024'))
        self.assertTrue(saved['cover'] and saved['lyrics'])
        self.assertEqual(link.resolve(strict=True), dest)
        self.assertEqual(original.read_bytes(), raw)
        self.assertEqual(fixed.read_bytes(), before)
        self.assertEqual(self.lib.db.execute('SELECT count(*) FROM copies').fetchone()[0], 1)

    def test_imported_overlay_is_bound_to_import_not_original(self):
        original = self.song('原始标题', 51)
        self.lib.refresh()
        key = self.lib.listing()['tracks'][0]['id']
        dest = self.lib.imports / self.lib.copy(key, dict(title='已整理标题', album='人工专辑'))
        self.overlay(key, original, title='过期的原曲修复')
        link = self.lib.view / '未刮削' / original.name
        self.lib.refresh()
        self.assertEqual(link.resolve(strict=True), dest)
        self.assertEqual(self.lib.listing()['tracks'][0]['title'], '已整理标题')
        fixed = self.overlay(key, dest, title='副本修复标题')
        self.lib.refresh()
        self.assertEqual(link.resolve(strict=True), fixed)
        row = self.lib.listing()['tracks'][0]
        self.assertTrue(row['imported'])
        self.assertEqual((row['title'], row['album']), ('副本修复标题', '人工专辑'))
        self.assertEqual(self.lib.lookup(key)[0]['title'], '副本修复标题')
        self.lib.resolve(key, {}, False, False, True)
        self.assertEqual(self.provider.call_args.args[0]['title'], '副本修复标题')
        with self.assertRaises(FileExistsError):
            self.lib.copy(key, dict(year='2024'))
        # A replacement invalidates both the correction and the approval.
        replacement = self.lib.tmp / 'replacement.flac'
        replacement.write_bytes(dest.read_bytes())
        replacement.replace(dest)
        self.lib.refresh()
        self.assertFalse(link.is_symlink())
        self.assertEqual(self.lib.listing()['reviewPending'], 1)
        self.assertEqual(self.lib.listing()['tracks'][0]['title'], '已整理标题')

    def test_overlay_cache_tracks_atomic_replacement_and_rejects_symlinks(self):
        original = self.song('原始标题', 47)
        self.lib.refresh()
        key = self.lib.listing()['tracks'][0]['id']
        fixed = self.overlay(key, original, title='修复一')
        replacement = self.lib.tmp / 'replacement.flac'
        replacement.write_bytes(original.read_bytes())
        tagcore.write_tags(replacement, dict(title='修复二'))
        with patch.object(tagcore, 'read_tags', wraps=tagcore.read_tags) as read:
            self.assertEqual(self.lib.listing()['tracks'][0]['title'], '修复一')
            self.assertEqual(self.lib.lookup(key)[0]['title'], '修复一')
            self.assertEqual(read.call_count, 1)
            replacement.replace(fixed)
            self.assertEqual(self.lib.lookup(key)[0]['title'], '修复二')
            self.assertEqual(read.call_count, 2)
        fixed.replace(replacement)
        fixed.symlink_to(replacement)
        self.lib.refresh()
        self.assertEqual(self.lib.lookup(key)[1], original)
        self.assertEqual(self.lib.listing()['tracks'][0]['title'], '原始标题')
        self.assertEqual((self.lib.view / '未刮削' / original.name).resolve(strict=True), original)

    def test_overlay_never_bypasses_source_identity_check(self):
        source = self.song('旧文件', 50)
        self.lib.refresh()
        key = self.lib.listing()['tracks'][0]['id']
        self.overlay(key, source, title='过期修复')
        source.write_bytes(source.read_bytes() + bytes(1))
        with self.assertRaises(ValueError):
            self.lib.copy(key, {})
        self.assertFalse(self.lib.db.execute('SELECT id FROM copies').fetchall())
        self.assertNotEqual(self.lib.listing()['tracks'][0]['title'], '过期修复')

    def test_mp3_overlay_only_changes_its_own_display_link(self):
        source = self.inbox / '样本.mp3'
        # Synthetic MPEG frame headers and zero-filled payloads.
        source.write_bytes((bytes.fromhex('ff fb 90 64') + bytes(413)) * 1000)
        tagcore.write_tags(source, dict(title='旧标题', artist='示例歌手'))
        untouched = self.song('无需修正', 90)
        self.lib.refresh()
        self.assertFalse(self.lib.tag_view.exists())
        key = next(k for k, (_, path, _) in self.lib.items.items() if path == source)
        fixed = self.overlay(key, source, title='更正标题')
        self.lib.refresh()
        folder = self.lib.view / '未刮削'
        self.assertEqual((folder / source.name).resolve(strict=True), fixed)
        self.assertEqual((folder / untouched.name).resolve(strict=True), untouched)
        self.assertEqual(self.lib.lookup(key)[0]['title'], '更正标题')
        self.assertEqual(tagcore.read_tags(source)['title'], '旧标题')
        self.assertEqual(list(self.lib.tag_view.iterdir()), [fixed])

    def test_missing_data_and_unmatched_songs_do_not_create_empty_copies(self):
        self.song('没有匹配', 38)
        self.lib.refresh()
        state = self.execute()
        self.assertEqual((state['skipped'], state['imported']), (1, 0))
        self.assertFalse(list(self.lib.imports.iterdir()))
        self.assertEqual(self.lib.db.execute('select count(*) from copies').fetchone()[0], 0)

    def test_only_missing_album_artist_and_multi_artist_credit(self):
        source = self.song('合作曲', 33, artist='甲 / 乙', complete=True)
        obj = FLAC(source)
        del obj['albumartist']
        obj.save()
        self.lib.refresh()
        self.provider.return_value = answer(dict(albumArtist='甲'))
        state = self.execute(cover=False, lyrics=False)
        self.assertEqual((state['eligible'], state['imported']), (1, 1))
        self.assertEqual(self.provider.call_args.args[0]['artist'], '甲 / 乙')
        self.assertEqual(tagcore.read_tags(source)['albumArtist'], '')

    def test_same_destination_does_not_replace_the_first_copy(self):
        self.song('同名', 60)
        self.song('同名', 110, ready=True)
        self.lib.refresh()
        self.provider.return_value = answer(dict(year='2023'))
        state = self.execute()
        self.assertEqual((state['imported'], state['skipped']), (1, 1))
        self.assertEqual(self.lib.db.execute('select count(*) from copies').fetchone()[0], 1)
        self.assertEqual(len(list(self.lib.imports.rglob('*.flac'))), 1)

    def test_local_cover_requires_both_album_and_artist(self):
        donor = self.song('本地封面', 50, album='示例專輯', ready=True)
        localtags.write_extras(donor, artwork(), '')
        self.song('同专辑', 45)
        self.song('另一歌手', 60, artist='其他歌手')
        self.song('另一专辑', 65, album='其他专辑')
        self.lib.refresh()
        keys = {t['title']: t['id'] for t in self.lib.listing()['tracks']}
        # Return a fresh response for each lookup. Local artwork augments it in-place.
        self.provider.side_effect = lambda *args, **kwargs: answer()
        out = self.lib.resolve(keys['同专辑'], {}, True, False, False)
        self.assertTrue(out['cover'].startswith(b'\xff\xd8'))
        self.assertIn('本地', out['sources']['cover'])
        self.assertFalse(any(c.kwargs.get('want_cover') for c in self.provider.call_args_list))
        for name in ('另一专辑', '另一歌手'):
            self.assertIsNone(self.lib.resolve(keys[name], {}, True, False, False)['cover'])

    def test_failed_verification_and_stale_index_leave_no_output(self):
        source = self.song('待复核', 60)
        self.lib.refresh()
        key = self.lib.listing()['tracks'][0]['id']
        before = source.read_bytes()
        with patch.object(library, 'write_extras'), self.assertRaises(ValueError):
            self.lib.copy(key, {}, lyrics='mock-text')
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual((self.lib.view / '未刮削' / source.name).resolve(strict=True), source)
        source.write_bytes(before + b'\0')
        with self.assertRaises(ValueError):
            self.lib.copy(key, {})
        self.assertFalse(list(self.lib.imports.rglob('*.flac')))
        self.assertFalse(list(self.lib.tmp.iterdir()))
        self.assertFalse(self.lib.db.execute('select * from copies').fetchall())

    def test_duplicate_check_blocks_real_batch_then_retires_only_display_link(self):
        first = self.song('不同的文件名', 90)
        second = self.song('优先展示', 90, ready=True)
        localtags.write_extras(second, artwork(), '')
        self.lib.refresh()
        self.assertEqual(self.lib.listing()['dedupPending'], 2)
        with self.assertRaises(ValueError):
            self.job.start(OPTIONS)
        self.assertTrue(self.execute(dryRun=True)['dryRun'])
        self.lib.refresh(compute=True)
        rows = self.lib.listing()
        self.assertEqual((rows['originals'], rows['duplicates'], rows['dedupPending']), (2, 1, 0))
        self.assertEqual([t['title'] for t in rows['tracks']], ['优先展示'])
        self.assertFalse((self.lib.view / '未刮削' / first.name).is_symlink())
        self.assertEqual((self.lib.view / '原曲库' / second.name).resolve(strict=True), second)
        self.assertTrue(first.is_file() and second.is_file())
        self.provider.assert_not_called()

    def test_cancel_during_lookup_preserves_completed_work(self):
        for i in range(3):
            self.song(f'样本{i}', 45 + 10 * i)
        self.lib.refresh()
        entered, release = threading.Event(), threading.Event()

        def resolve(*args, **kwargs):
            if self.provider.call_count == 2:
                entered.set()
                if not release.wait(timeout=10):
                    raise TimeoutError()
            return answer(dict(year='2021'))

        self.provider.side_effect = resolve
        self.job.start(OPTIONS)
        try:
            self.assertTrue(entered.wait(timeout=5), self.job.get())
            with self.assertRaises(ValueError):
                self.job.start(OPTIONS)
            self.assertEqual(self.job.cancel()['status'], 'cancelling')
        finally:
            release.set()
            state = self.finish()
        self.assertEqual(state['status'], 'cancelled')
        self.assertEqual((state['imported'], state['errors'], self.provider.call_count), (1, 0, 2))
        self.assertEqual(len(list(self.lib.imports.rglob('*.flac'))), 1)
        self.assertEqual(Batch(self.lib).get()['status'], 'cancelled')
        self.provider.side_effect = None
        self.provider.return_value = answer(dict(year='2021'))
        resumed = self.execute()
        self.assertEqual((resumed['skipped'], resumed['imported']), (1, 2))

    def test_candidate_credit_requires_admin_approval_before_batch(self):
        p=self.song('02.示例曲--甲乙',90,artist='')
        tags=FLAC(p)
        del tags['title']
        tags.save()
        self.lib.refresh()
        self.assertEqual(self.execute()['imported'],0)
        self.provider.return_value=answer(fields={'year':'2023'})
        self.assertEqual(self.execute()['imported'],0)
        self.provider.assert_not_called()
        row=self.lib.listing()['tracks'][0]
        self.assertEqual(row['reviewStatus'],'pending')
        proposed=self.lib.review_input(row['id'])
        self.assertEqual((proposed['artist'],proposed['title']),('甲乙','示例曲'))
        result=self.lib.review(row['id'],'approve',row['reviewVersion'],
                               {k:proposed[k] for k in ('title','artist')})
        self.assertTrue(result['published'])
        obj=FLAC(next(self.lib.imports.rglob('*.flac')))
        self.assertEqual((obj['artist'][0],obj['title'][0]),('甲乙','示例曲'))

    def test_display_sidecars_but_ignore_external_links(self):
        p=self.song('示例曲',48)
        p.with_suffix('.lrc').write_text('test',encoding='utf8')
        p.with_name('folder.jpg').symlink_to(p)
        self.lib.refresh()
        self.assertTrue((self.lib.view/'未刮削'/'示例曲.lrc').is_file())
        self.assertFalse((self.lib.view/'未刮削'/'folder.jpg').is_symlink())

    def test_multiple_lookups_and_restart(self):
        import os,json
        self.song('重启测试',83)
        self.song('并发测试',140)
        self.provider.side_effect=lambda *args,**kwargs:answer(dict(year='2021'))
        self.lib.refresh()
        self.job.update(status='running',dryRun=False)
        self.job.restart.write_text(json.dumps(OPTIONS),encoding='utf8')
        with patch.dict(os.environ,{'SUNRAIN_LOOKUPS':'4'}):
            self.job=Batch(self.lib)
            self.job.resume()
            self.assertEqual(self.finish()['imported'],2)
            self.assertFalse(self.job.restart.exists())
            self.assertTrue(all(t['year']=='2021' for t in self.lib.listing()['tracks']))

    def test_options_and_abandoned_job(self):
        self.lib.refresh()
        for invalid in (dict(scope='其他'), dict(dryRun=1), dict(tags=False, cover=False, lyrics=False)):
            with self.assertRaises(ValueError):
                self.job.start(OPTIONS | invalid)
        self.job.update(status='running', current='中断的任务', imported=2)
        state = Batch(self.lib).get()
        self.assertEqual((state['status'], state['current'], state['imported']), ('cancelled', '', 2))
        self.provider.assert_not_called()


class DuplicateSelection(unittest.TestCase):
    def test_exact_content_matches_without_fingerprint(self):
        db = identify.audio_db(':memory:')
        self.addCleanup(db.close)
        db.executemany('insert into content_hash values (?,?)', [('a', '1' * 64), ('b', '1' * 64), ('c', '2' * 64)])
        items = {key: (dict(path=f'未刮削/{key}.mp3', duration=200, kbps=rate), None, None)
                 for key, rate in [('a', 128), ('b', 320), ('c', 320)]}
        self.assertEqual(identify.choose(items, db)[0], {'a': 'b'})

    def test_lossless_then_bitrate_then_completeness_and_source(self):
        base = dict(duration=180, extension='.mp3', channels=2, kbps=192, rate=44100,
                    title='样本', artist='示例', path='未刮削/样本.mp3', cover=False, lyrics=False)
        cases = [(dict(extension='.flac'), dict(kbps=320, cover=True)),
                 (dict(kbps=320), dict(kbps=128, cover=True)),
                 (dict(lyrics=True), {}),
                 (dict(path='已刮削/样本.mp3'), {})]
        db = identify.audio_db(':memory:')
        self.addCleanup(db.close)
        db.executemany('insert into chroma values (?,?)', [('better', FP), ('other', FP)])
        for better, other in cases:
            with self.subTest(better=better, other=other):
                items = {'other': (base | other, None, None), 'better': (base | better, None, None)}
                hidden, work = identify.choose(items, db)
                self.assertEqual(hidden, {'other': 'better'})
                self.assertEqual(work, [])

    def test_entire_recording_alignment(self):
        import random
        sample=random.Random(43).randbytes(5600)
        self.assertTrue(whole_song(sample,b'prox'*16+sample))
        self.assertFalse(whole_song(sample,sample[:4200]+bytes(1400)))
        self.assertFalse(whole_song(sample,b''))

    def test_same_name_or_duration_alone_does_not_hide_another_track(self):
        db = identify.audio_db(':memory:')
        self.addCleanup(db.close)
        db.executemany('insert into chroma values (?,?)',
                       [('a', FP), ('b', bytes(x ^ 255 for x in FP)), ('c', FP), ('d', b'')])
        items = {key: (dict(path=f'未刮削/{key}.mp3', title='同名曲', artist='示例', duration=duration),
                       None, None) for key, duration in [('a', 170), ('b', 170), ('c', 173), ('d', 170)]}
        self.assertEqual(identify.choose(items, db)[0], {})
