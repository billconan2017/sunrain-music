# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests. All requests are captured before the network layer."""
import io
import json
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from PIL import Image

import enrichment as e

RID = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
GID = '11111111-2222-3333-4444-555555555555'
IMAGE = f'https://archive.org/download/mbid-{RID}/mbid-{RID}-1234-500.jpg'
TAGS = dict(title='测试乐曲', artist='王光良 / 乙', duration=219.8)
CREDITS = [{'name': '乙', 'joinphrase': ' & '}, {'artist': {'name': '光良'}}]
RELEASE = {'id': RID, 'title': '試驗專輯', 'date': '2020-01-01', 'status': 'Official',
           'release-group': {'id': GID}, 'media': [{'track': [{'number': '03', 'length': 220400}]}]}
RECORD = {'title': '測試樂曲', 'artist-credit': CREDITS, 'releases': [RELEASE]}
APPLE = dict(kind='song', trackName='測試樂曲', artistName='光良 & 乙', collectionName='試驗專輯',
             collectionArtistName='光良', releaseDate='2020-01-01', trackNumber=3, trackTimeMillis=220000,
             previewUrl='https://invalid.example/audio', artworkUrl100='https://invalid.example/art')
LRC = dict(trackName='測試樂曲', artistName='光良, 乙', albumName='試驗專輯', duration=220,
           syncedLyrics='[00:01.00]mock-sync', plainLyrics='mock-text')


def response(body, mime='application/json'):
    result = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
    result.headers = Message()
    result.headers['Content-Type'] = mime
    result.status = 200
    return result


def http_error(code, location=''):
    return HTTPError('https://invalid.example', code, 'mock', {'Location': location, 'Retry-After': '3'}, io.BytesIO())


def artwork():
    data = io.BytesIO()
    Image.new('RGB', (100, 100), 'blue').save(data, 'JPEG')
    return response(data.getvalue(), 'image/jpeg')


class Enrichment(unittest.TestCase):
    def setUp(self):
        self.open = self.enterContext(patch.object(e, 'build_opener')).return_value.open
        self.sleep = self.enterContext(patch.object(e.time, 'sleep'))
        self.enterContext(patch.object(e, '_NEXT', dict.fromkeys(e._INTERVAL, 0.)))
        for fn in (e._lyrics, e._recordings, e._store, e._album_group, e._front, e._audio_db):
            fn.cache_clear()
            self.addCleanup(fn.cache_clear)

    def test_end_to_end_and_cache(self):
        self.open.side_effect = [response({'recordings': [RECORD]}), http_error(307, IMAGE),
                                 artwork(), response(LRC)]
        tags = TAGS | dict(path='private', year='2020', album='试验专辑')
        result = e.enrich(tags)
        self.assertEqual(result['fields'], dict(track='3', albumArtist='乙 & 光良'))
        self.assertEqual(result['sources'], dict(cover='Cover Art Archive', lyrics='LRCLIB', fields='MusicBrainz'))
        self.assertTrue(result['cover'].startswith(b'\xff\xd8'))
        self.assertEqual(result['lyrics'], LRC['syncedLyrics'])
        self.assertEqual(result['notes'], [])
        self.assertEqual(e.enrich(tags), result)
        self.assertEqual(self.open.call_count, 4)
        urls = [call.args[0].full_url for call in self.open.call_args_list]
        self.assertNotIn('private', ''.join(urls))
        self.assertEqual(urls[1], e._CAA + 'release/' + RID + '/front-500')
        self.assertEqual(urls[2], IMAGE)
        self.assertEqual(parse_qs(urlsplit(urls[3]).query)['duration'], ['220'])
        self.assertNotIn('track', tags)

    def test_skip_existing_and_invalid(self):
        self.assertFalse(e.enrich(TAGS | dict(cover=True, lyrics=True), want_tags=False)['sources'])
        for invalid in [dict(artist=''), dict(artist='群星'), dict(title=''), dict(duration=float('nan')),
                        dict(duration=0), dict(title='a' * 161), dict(album='\x00')]:
            self.assertTrue(e.enrich(TAGS | invalid)['notes'])
        self.open.assert_not_called()

    def test_only_text_from_itunes_if_primary_fails(self):
        self.open.side_effect = [TimeoutError(), response({'results': [APPLE]}, 'text/javascript')]
        result = e.enrich(TAGS, want_lyrics=False, want_cover=False)
        self.assertEqual(result['sources'], dict(fields='iTunes'))
        self.assertEqual(result['fields'], dict(album='試驗專輯', albumArtist='光良', year='2020', track='3'))
        self.assertEqual(self.open.call_count, 2)
        self.assertIn('country=HK', self.open.call_args.args[0].full_url)

    def test_other_versions(self):
        variations = [dict(trackName='测试乐曲 (Live)'), dict(artistName='光良'), dict(artistName='甲、光良'),
                      dict(trackTimeMillis=222001), dict(collectionName='演唱會'), dict(kind='music-video')]
        self.open.side_effect = [response({'recordings': []}), response({'results': [APPLE | v for v in variations]})]
        self.assertFalse(e.enrich(TAGS, want_lyrics=False)['sources'])
        self.assertEqual(self.open.call_count, 2)

    def test_ambiguous_albums_do_not_fall_back_to_first_store_hit(self):
        self.open.side_effect = [response({'recordings': [RECORD | {'releases': [
            RELEASE, RELEASE | {'title': '其他專輯'}]}]}),
            response({'results': [APPLE]})]
        self.assertFalse(e.enrich(TAGS)['sources'])
        self.assertEqual(self.open.call_count, 1)

    def test_no_replacement_and_only_consensus_across_reissues(self):
        other = RELEASE | {'id': GID, 'date': '2021', 'media': [{'track': [{'number': '1', 'length': 220100}]}]}
        self.open.side_effect = [response({'recordings': [RECORD | {'releases': [RELEASE, other]}]}), artwork()]
        result = e.enrich(TAGS | dict(album='试验专辑'), want_lyrics=False)
        self.assertEqual(result['fields'], dict(albumArtist='乙 & 光良'))
        self.assertIn('release-group/' + GID, self.open.call_args.args[0].full_url)

    def test_group_fallback(self):
        self.open.side_effect = [response({'recordings': []}), response({'results': []}),
                                 response({'release-groups': [{'title': '試驗專輯', 'artist-credit': CREDITS,
                                                               'id': GID}]}), artwork()]
        result = e.enrich(TAGS | dict(album='试验专辑'), want_tags=False, want_lyrics=False)
        self.assertEqual(result['sources'], dict(cover='Cover Art Archive'))

    def test_release_without_art(self):
        self.open.side_effect = [response({'recordings': [RECORD]}), http_error(404), artwork()]
        self.assertTrue(e.enrich(TAGS, want_lyrics=False)['cover'])
        self.assertIn('release-group/' + GID, self.open.call_args.args[0].full_url)

    def test_lyrics_validation(self):
        invalid = [dict(artistName='光良'), dict(trackName='測試樂曲 Remix'), dict(duration=240),
                   dict(instrumental=True), dict(albumName='其他'), dict(plainLyrics='a' * 65537, syncedLyrics=None),
                   dict(plainLyrics='<script>', syncedLyrics='[99:12]test')]
        self.open.side_effect = [response(LRC | changes) for changes in invalid] + [
            response(LRC | dict(syncedLyrics='[80:00]test'))]
        for i in range(len(invalid)):
            self.assertFalse(e._lyrics('测试乐曲', '王光良 & 乙', '试验专辑', 220, i))
        self.assertEqual(e._lyrics('测试乐曲', '王光良 & 乙', '试验专辑', 220, 100), LRC['plainLyrics'])

    def test_untrusted_redirects_not_followed(self):
        self.assertTrue(e._archive_redirect(IMAGE.replace('-500.jpg','_thumb500.jpg')))
        for url in [IMAGE.replace('https:', 'http:'), IMAGE.replace('archive.org', 'archive.org.invalid'),
                    IMAGE.replace('archive.org', 'a@archive.org'), IMAGE + '?test', IMAGE.replace('.jpg', '.mp3'),
                    'file:///test.jpg', 'https://127.0.0.1/image.jpg']:
            self.open.side_effect = [http_error(307, url)]
            with self.assertRaises(HTTPError):
                e._front('release', RID, 1)

    def test_verified_backup_album(self):
        meta={'strArtist':'乙 & 光良','strAlbum':'試驗專輯',
              'strAlbumThumb':'https://r2.theaudiodb.com/images/media/album/thumb/example.jpg'}
        self.open.side_effect=[response({'album':[meta]}),artwork()]
        self.assertTrue(e._audio_db('王光良、乙','试验专辑',1).startswith(b'\xff\xd8'))
        self.open.side_effect=[response({'album':[meta | {'strAlbumThumb':'https://example.org/1.jpg'}]})]
        self.assertIsNone(e._audio_db('光良、乙','試驗專輯',2))
        self.open.side_effect = [http_error(302, IMAGE)]
        with self.assertRaises(HTTPError):
            e._fetch('mb', e._MB)

    def test_lyric_backup_checks_recording(self):
        self.open.side_effect=[response([LRC | dict(duration=242), LRC]),
                               response([LRC, LRC | dict(syncedLyrics='[00:02.00]different')])]
        self.assertTrue(e._lyric_search('测试乐曲','王光良 & 乙','试验专辑',220,10))
        self.assertFalse(e._lyric_search('测试乐曲','王光良 & 乙','试验专辑',220,11))

    def test_bad_content_and_limits(self):
        for value in [response(b'test', 'image/jpeg'), response(b'wrong type', 'text/html'),
                      response(bytes(2048 * 1024 + 1), 'image/jpeg')]:
            self.open.side_effect = [value]
            with self.assertRaises((OSError, ValueError)):
                e._front('release', RID, 2)
        self.open.side_effect = [response(bytes(768 * 1024 + 1))]
        with self.assertRaises(ValueError):
            e._fetch('mb', e._MB)

    def test_rate_limit_waits_and_retries(self):
        self.open.side_effect = [http_error(429), response(LRC)]
        result = e.enrich(TAGS, want_cover=False, want_tags=False)
        self.assertEqual(result['sources'], dict(lyrics='LRCLIB'))
        self.assertGreater(self.sleep.call_args.args[0], 2.8)
        self.assertEqual(self.open.call_count, 2)
