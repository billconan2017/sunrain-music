# SPDX-License-Identifier: GPL-3.0-only
"""Offline recognition checks. All names, provider rows and encoded frames are synthetic."""
import os
import random
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import recognition_catalog as catalog
import tagcore
from identify import audio_db
from library import Library
from recognize import Matcher, parts
from review_store import Decision


def track(key, filename, *, status='pending', reason='', draft=None, **fields):
    row = dict(id=key, path='样本/' + filename, extension=Path(filename).suffix,
               title='', artist='', album='', albumArtist='', composer='', year='',
               track='', duration=192.0, cover=False, lyrics=False,
               _review=Decision(status, 'version-' + key, reason, draft or {}))
    return row | fields


def reference(key='ref', **tags):
    return track(key, key + '.flac', status='approved',
                 **({'title':'云下灯塔', 'artist':'纸舟甲'} | tags))


def result(**changes):
    return dict(trackName='云下灯塔', artistName='纸舟甲', albumName='晨雾录',
                duration=192.2) | changes


class Recognition(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.fetch = self.enterContext(patch.object(catalog, '_fetch', return_value=[]))

    def matcher(self, *tracks, same_fp=False):
        if same_fp:
            fp = random.Random(117).randbytes(880)
            with closing(audio_db(self.cache/'fp.db')) as db, db:
                db.executemany('INSERT OR REPLACE INTO chroma VALUES(?,?)',
                               [(t['id'],fp) for t in tracks])
        items = {t['id']:(t, self.cache/t['path'], self.cache) for t in tracks}
        return Matcher(items, self.cache)

    def test_proposal_alone_never_writes_or_publishes_a_real_index_entry(self):
        self.enterContext(patch.dict(os.environ, {'SUNRAIN_INPLACE':'true'}))
        root, out = self.cache/'songs', self.cache/'store'
        root.mkdir()
        out.mkdir()
        frame = bytes.fromhex('ff fb 90 64') + bytes(413)
        ref, target = root/'远岸.mp3', root/'纸舟甲 - 云下灯塔.mp3'
        ref.write_bytes(frame * 3500)
        target.write_bytes(frame * 4400)
        tagcore.write_tags(ref, {'artist':'纸舟甲', 'title':'远岸'})
        tagcore.write_tags(target, {'title':'云下灯塔'})
        lib = Library({'样本':root}, out)
        self.addCleanup(lib.db.close)
        lib.refresh()
        pending = next(row for row in lib.listing()['tracks'] if not row['published'])
        item = lib.items[pending['id']][0]
        before = target.read_bytes()
        with patch.object(tagcore,'write_tags',side_effect=AssertionError('proposal must be read-only')):
            fields, _ = Matcher(lib.items, lib.cache).propose(item)
        self.assertEqual(fields, {'artist':'纸舟甲'})
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(item['artist'], '')
        self.assertEqual(next(r for r in lib.listing()['tracks'] if not r['published']), pending)
        self.assertFalse((lib.view/'样本'/target.name).is_symlink())
        self.assertFalse(list(lib.imports.iterdir()))
        self.fetch.assert_not_called()

    def test_known_artist_confirms_filename_direction_and_keeps_version(self):
        matcher = self.matcher(reference())
        for name, title in (
                ('07. 纸舟甲 - 夏日明信片_HQ.mp3','夏日明信片'),
                ('纸舟甲－夏日明信片.flac','夏日明信片'),
                ('夏日明信片--纸舟甲.mp3','夏日明信片'),
                ('夏日明信片（纸舟甲）.mp3','夏日明信片'),
                ('纸舟甲 - 夏日明信片 (Live).mp3','夏日明信片 (Live)')):
            with self.subTest(name=name):
                fields, _ = matcher.propose(track('p',name))
                self.assertEqual(fields, {'title':title, 'artist':'纸舟甲'})
        self.assertIsNone(matcher.propose(track('p','纸舟甲 - 夏日明信片.mp3',artist='帆影乙')))
        self.assertIsNone(matcher.propose(track('p','纸舟甲 - 夏日明信片.mp3',title='另一首作品')))
        self.fetch.assert_not_called()

    def test_numerals_are_only_track_numbers_with_a_separator(self):
        self.assertEqual(parts(track('p','12月来信--纸舟甲.mp3'))[1], '12月来信')
        self.assertEqual(catalog.simple_title(track('p','12月来信.mp3')), '12月来信')
        self.assertEqual(catalog.simple_title(track('p','03. 12月来信.mp3')), '12月来信')
        self.assertEqual(catalog.simple_title(track('p','123456.mp3')), '')
        matcher = self.matcher(reference())
        for fields in (dict(title='123'), dict(artist='123')):
            with self.subTest(fields=fields):
                self.assertIsNone(matcher.propose(track('p','纸舟甲 - 云下灯塔.mp3', **fields)))

    def test_unverified_directory_examples_cannot_train_unknown_credits(self):
        examples = [track(str(i), f'未证实{i} - 合成曲{i}.mp3', artist=f'未证实{i}')
                    for i in range(6)]
        target = track('p','陌生署名 - 未知作品.mp3')
        self.assertIsNone(self.matcher(*examples,target).propose(target))
        # Even an existing credit on both sides gives no direction by itself.
        target = track('p','纸舟甲 - 帆影乙.mp3')
        self.assertIsNone(self.matcher(reference(),reference('b',artist='帆影乙')).propose(target))

    def test_pending_only_no_manual_drafts_changed_sources_or_bad_text(self):
        matcher = self.matcher(reference())
        for kwargs in (dict(status='approved'), dict(status='manual'), dict(draft={'artist':'手填'}),
                       dict(reason='文件版本已变化，请重新核对'), dict(readonly=True),
                       dict(extension='.ape'), dict(duration=15), dict(artist='锟斤拷'),
                       dict(composer='甲\u200b乙'), dict(album='�')):
            with self.subTest(kwargs=kwargs):
                t = track('p','纸舟甲 - 云下灯塔.mp3', **kwargs)
                self.assertIsNone(matcher.propose(t,online=True))
        self.fetch.assert_not_called()

    def test_matching_recording_only_supplies_missing_consensus_fields(self):
        target = track('p','云下灯塔.mp3', title='云下灯塔', duration=192.55)
        ref = reference(album='晨雾录', year='2013', track='2', composer='合成署名甲')
        matcher = self.matcher(ref,target,same_fp=True)
        fields, _ = matcher.propose(target)
        self.assertEqual(fields['artist'], '纸舟甲')
        self.assertNotIn('title', fields)
        self.assertEqual(target['artist'], '')
        second = reference('second',album='重发专辑',year='2020',track='9',composer='合成署名乙')
        for pair in ((ref,second), (second,ref)):
            candidate = self.matcher(*pair,target,same_fp=True).propose(target)
            if candidate:
                self.assertEqual(candidate[0], {'artist':'纸舟甲'})
        self.fetch.assert_not_called()

    def test_conflicting_recordings_never_fall_through_to_name_or_provider(self):
        target = track('p','纸舟甲 - 云下灯塔.mp3')
        other = reference('other',artist='帆影乙')
        matcher = self.matcher(reference(),other,target,same_fp=True)
        self.assertIsNone(matcher.propose(target,online=True))
        for name in ('云下灯塔 (Live).mp3','云下灯塔Live版.mp3',
                     '云下灯塔（伴奏）.mp3','云下灯塔 Remix.mp3'):
            with self.subTest(name=name):
                target = track('p',name)
                matcher = self.matcher(reference(),target,same_fp=True)
                self.assertIsNone(matcher.propose(target,online=True))
        self.fetch.assert_not_called()

    def test_long_set_uses_explicit_dj_only_and_protects_existing_tags(self):
        matcher = self.matcher(reference())
        filename = 'DJ白鹭 - 星空漫游中文串烧B面.mp3'
        fields, _ = matcher.propose(track('p',filename,duration=3200),online=True)
        self.assertEqual(fields, {'artist':'DJ白鹭','title':'星空漫游中文串烧B面'})
        for tags in (dict(title='另一首作品'), dict(artist='帆影乙')):
            self.assertIsNone(matcher.propose(track('p',filename,duration=3200,**tags),online=True))
        self.assertIsNone(matcher.propose(track('p','纸舟甲 - 云下灯塔.mp3',duration=3200),online=True))
        self.fetch.assert_not_called()

    def test_catalogue_lookup_is_opt_in_title_only_and_cache_is_metadata_only(self):
        target = track('p','云下灯塔.mp3',title='云下灯塔')
        matcher = self.matcher(target)
        self.assertIsNone(matcher.propose(target))
        self.fetch.assert_not_called()
        self.fetch.return_value = [result(plainLyrics='discard',audio='discard',private='discard')]
        fields, _ = matcher.propose(target,online=True)
        self.assertEqual(fields['artist'], '纸舟甲')
        self.assertNotIn('title', fields)
        self.assertEqual(matcher.propose(target)[0], fields)
        self.fetch.assert_called_once()
        uri = self.fetch.call_args.args[1]
        self.assertEqual(parse_qs(urlsplit(uri).query), {'track_name':['云下灯塔']})
        cached = catalog.lookup(self.cache, target['title'])
        self.assertEqual(set(cached[0]), {'artist','title','duration','album'})

    def test_catalogue_requires_one_artist_close_duration_and_consistent_album(self):
        matcher = self.matcher(reference())
        target = track('p','云下灯塔.mp3',title='云下灯塔',album='晨雾录')
        row = dict(title='云下灯塔',artist='纸舟甲',album='晨雾录',duration=192.1)
        for rows in ([row,row | dict(artist='帆影乙',duration=194.4)],
                     [row | dict(duration=193.2)], [row | dict(album='不同专辑')]):
            with self.subTest(rows=rows), patch.object(catalog,'lookup',return_value=rows):
                self.assertIsNone(matcher.propose(target,online=True))
        self.fetch.assert_not_called()

    def test_same_artist_reissues_do_not_guess_release_from_row_order(self):
        matcher = self.matcher(reference())
        target = track('p','云下灯塔.mp3',title='云下灯塔')
        first = dict(title='云下灯塔',artist='纸舟甲',album='晨雾录',duration=192.1)
        other = first | dict(album='重发专辑')
        for rows in ([first,other], [other,first]):
            with patch.object(catalog,'lookup',return_value=rows):
                proposal = matcher.propose(target)
                if proposal is not None:
                    self.assertEqual(proposal[0], {'artist':'纸舟甲'})
        self.fetch.assert_not_called()

    def test_provider_errors_bad_records_and_non_song_filenames_are_safe_misses(self):
        matcher = self.matcher(reference())
        for name in ('01.Track 03.mp3','车载中文串烧.mp3','音乐网下载.mp3',
                     '云下灯塔 (Live).mp3','123456.mp3','www.example.invalid.mp3'):
            with self.subTest(name=name):
                self.assertIsNone(matcher.propose(track('p',name),online=True))
        self.fetch.assert_not_called()
        target = track('p','云下灯塔.mp3')
        self.fetch.side_effect = [TimeoutError(), [None, {}, result(trackName='另一首歌'),
                                 result(duration=True), result(albumName='演唱会'),
                                 result(artistName='未知歌手'), result(artistName='�')]]
        self.assertIsNone(matcher.propose(target,online=True))
        self.assertIsNone(matcher.propose(target,online=True))
        self.assertEqual(self.fetch.call_count, 2)
