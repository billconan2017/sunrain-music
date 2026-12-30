# SPDX-License-Identifier: GPL-3.0-only
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import displaytags


NAME = '落雨'
BAD = NAME.encode('gbk').decode('latin1')


def subsonic(**fields):
    return json.dumps({'subsonic-response': {'status': 'ok', **fields}}).encode()


class Stream:
    def __init__(self, *parts):
        self.parts = iter(parts)

    async def iter_chunked(self, size):
        for chunk in self.parts:
            yield chunk


class DisplayTags(unittest.IsolatedAsyncioTestCase):
    async def proxy(self, path, *chunks, method='GET', **overrides):
        req = SimpleNamespace(method=method, path=path)
        upstream = SimpleNamespace(status=200, content_type='application/json',
                                   content_length=None, headers={}, content=Stream(*chunks))
        vars(upstream).update(overrides)
        headers = {'Etag': 'old', 'X-ND-Authorization': 'unchanged', **upstream.headers}
        prefix = await displaytags.display_prefix(req, upstream, headers)
        return prefix, headers, b''.join(upstream.content.parts)

    async def test_android_and_web(self):
        song = {'id': '1', 'title': BAD, 'artist': BAD, 'album': BAD, 'displayArtist': BAD,
                'albumArtists': [{'id': 'a', 'name': BAD}], 'genres': [{'name': BAD}],
                'name': BAD, 'lyrics': BAD, 'path': 'music/file.mp3', 'coverArt': BAD}
        raw = subsonic(searchResult3={'song': [song], 'artist': [{'id': 'a', 'name': BAD}],
                                      'album': [{'id': 'b', 'name': BAD}]})
        for method, path in [('GET', '/rest/search3.view'), ('POST', '/rest/search3')]:
            out, headers, tail = await self.proxy(path, raw[:10], raw[10:], method=method,
                                                 headers={'Content-Length': str(len(raw))})
            self.assertFalse(tail)
            self.assertEqual(headers, {'X-ND-Authorization': 'unchanged', 'Content-Length': str(len(out))})
            result = json.loads(out)['subsonic-response']['searchResult3']
            self.assertEqual(result['artist'][0]['name'], NAME)
            self.assertEqual(result['album'][0]['name'], NAME)
            self.assertEqual(result['song'][0], dict(song, title=NAME, artist=NAME, album=NAME,
                                                     displayArtist=NAME, albumArtists=[{'id': 'a', 'name': NAME}]))

    async def test_native_and_playlist(self):
        song = {'id': 's', 'artist': BAD, 'title': '�', 'path': 'dir/落雨 - 昨夜.mp3',
                'participants': {'artist': [{'id': 'a', 'name': BAD}]}}
        for path in ('/api/song', '/api/playlist/x/tracks/'):
            out, _, _ = await self.proxy(path, json.dumps([song]).encode())
            row = json.loads(out)[0]
            self.assertEqual((row['artist'], row['title']), (NAME, '昨夜'))
            self.assertEqual(row['participants']['artist'][0]['name'], NAME)
        for path in ('/api/artist/x', '/api/album/x/'):
            out, _, _ = await self.proxy(path, json.dumps({'id': 'x', 'name': BAD}).encode())
            self.assertEqual(json.loads(out)['name'], NAME)
        raw = subsonic(playlist={'id': 'p', 'name': BAD, 'owner': BAD,
                                 'entry': [{'id': 's', 'title': BAD}]})
        out, _, _ = await self.proxy('/rest/getPlaylist', raw, method='POST')
        playlist = json.loads(out)['subsonic-response']['playlist']
        self.assertEqual(playlist, dict(id='p', name=BAD, owner=BAD, entry=[dict(id='s', title=NAME)]))

    async def test_no_read(self):
        for path in ('/auth/login', '/api/user', '/api/playlist/x', '/api/song/x/playlists',
                     '/rest/getPlaylists', '/rest/getLyricsBySongId', '/rest/getCoverArt.view',
                     '/rest/stream', '/rest/getUser.view', '/rest/download'):
            self.assertEqual((await self.proxy(path, b'raw'))[2], b'raw')
        for override in (dict(method='HEAD'), dict(method='PUT'), dict(status=401), dict(status=206),
                         dict(content_type='application/xml'), dict(headers={'Content-Encoding': 'gzip'}),
                         dict(content_length=displaytags.MAX_JSON + 1)):
            self.assertEqual((await self.proxy('/api/song', b'raw', **override))[2], b'raw')

    async def test_preserve_bytes_and_headers(self):
        for raw in (b'not json', b' { "subsonic-response": {"status":"ok"} } ',
                    subsonic(status='failed', song={'id': 's', 'title': BAD}),
                    subsonic(song={'id': 's', 'title': 'https://example.org/' + BAD})):
            out, headers, tail = await self.proxy('/rest/getSong.view', raw)
            self.assertEqual(out, raw)
            self.assertEqual(headers['Etag'], 'old')
            self.assertFalse(tail)
        with patch.object(displaytags, 'MAX_JSON', 4):
            prefix, headers, tail = await self.proxy('/api/song', b'123', b'456', b'789')
            self.assertEqual(prefix, b'123456')
            self.assertEqual(tail, b'789')
            self.assertEqual(headers['Etag'], 'old')
