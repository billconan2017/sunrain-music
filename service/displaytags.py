# SPDX-License-Identifier: GPL-3.0-only
"""Display-only fixes for the music records returned by Navidrome."""
import asyncio
import json
import re

from musictext import repair
from playback_guard import covered_albums

MAX_JSON = 2 * 1024 * 1024
_SLOTS = asyncio.Semaphore(2)

# Only follow these paths inside a successful Subsonic response. In particular,
# a playlist's name is user input, while its entries are ordinary song records.
_REST = {
    'getSong': ('song',),
    'getAlbum': ('album', 'album.song'),
    'getArtist': ('artist', 'artist.album'),
    'getArtists': ('artists.index.artist',),
    'getAlbumList': ('albumList.album',),
    'getAlbumList2': ('albumList2.album',),
    'getRandomSongs': ('randomSongs.song',),
    'getStarred': ('starred.artist', 'starred.album', 'starred.song'),
    'getStarred2': ('starred2.artist', 'starred2.album', 'starred2.song'),
    'search2': ('searchResult2.artist', 'searchResult2.album', 'searchResult2.song'),
    'search3': ('searchResult3.artist', 'searchResult3.album', 'searchResult3.song'),
    'getPlaylist': ('playlist.entry',),
    'getPlayQueue': ('playQueue.entry',),
    'getNowPlaying': ('nowPlaying.entry',),
    'getSongsByGenre': ('songsByGenre.song',),
    'getSimilarSongs': ('similarSongs.song',),
    'getSimilarSongs2': ('similarSongs2.song',),
    'getTopSongs': ('topSongs.song',),
}


def _route(method, path):
    if method == 'GET':
        resource = re.fullmatch(r'/api/(song|album|artist)(?:/[^/]+)?/?', path)
        if resource:
            return resource[1]
        if re.fullmatch(r'/api/playlist/[^/]+/tracks(?:/[^/]+)?/?', path):
            return 'song'
        if path.rstrip('/') == '/api/queue':
            return 'queue'
    if method in ('GET', 'POST') and path.startswith('/rest/'):
        command = path[6:].removesuffix('.view')
        if command in _REST:
            return command


def _rows(value, keys):
    for row in value if isinstance(value, list) else (value,):
        if isinstance(row, dict) and 'error' not in row:
            if keys:
                yield from _rows(row.get(keys[0]), keys[1:])
            elif 'id' in row:
                yield row


def _field(row, key, field, path='', artist=''):
    value = row.get(key)
    if not isinstance(value, str) or '://' in value:
        return False
    fixed = repair(value, field=field, path=path, artist=artist)
    if fixed == value:
        return False
    row[key] = fixed
    return True


def _record(row, kind):
    if kind == 'artist':
        return _field(row, 'name', 'artist')
    path = row.get('path')
    if not isinstance(path, str) or len(path) > 4096 or '://' in path:
        path = ''
    changed = False
    # The native UI links participant names, OpenSubsonic also exposes artist refs.
    for keys, field in ((('artists',), 'artist'), (('albumArtists',), 'albumArtist'),
                        (('participants', 'artist'), 'artist'),
                        (('participants', 'albumartist'), 'albumArtist')):
        for ref in _rows(row, keys):
            changed |= _field(ref, 'name', field, path)
    for key, field in (('artist', 'artist'), ('displayArtist', 'artist'),
                       ('albumArtist', 'albumArtist'), ('displayAlbumArtist', 'albumArtist'),
                       ('album', 'album')):
        changed |= _field(row, key, field, path)
    if kind == 'album':
        changed |= _field(row, 'name', 'album')
        changed |= _field(row, 'title', 'album')
    else:
        artist = row.get('artist')
        changed |= _field(row, 'title', 'title', path, artist if isinstance(artist, str) else '')
    return changed


def _rewrite(route, raw, withdrawn=None):
    data = json.loads(raw)
    if route in _REST:
        root = data.get('subsonic-response') if isinstance(data, dict) else None
        if not isinstance(root, dict) or root.get('status') != 'ok':
            return None
        targets = _REST[route]
    elif route == 'queue':
        root, targets = data, ('items',)
    else:
        root, targets = {route: data}, (route,)
    changed = False
    # History, playlists and play queues may hold references to withdrawn songs.
    if withdrawn:
        lists = []
        def collect(node, keys):
            if not keys:
                if isinstance(node, list):
                    lists.append(node)
            elif isinstance(node, list):
                for entry in node:
                    collect(entry, keys)
            elif isinstance(node, dict):
                collect(node.get(keys[0]), keys[1:])
        for target in targets:
            keys = target.split('.')
            if keys[-1] in ('song', 'entry', 'items'):
                collect(root, keys)
        def media_id(entry):
            if isinstance(entry, dict):
                return entry.get('mediaFileId') or entry.get('id')
        denied = withdrawn({media_id(r) for items in lists for r in items
                            if isinstance(media_id(r), str)})
        for items in lists:
            kept = [r for r in items if media_id(r) not in denied]
            if len(kept) != len(items):
                items[:] = kept
                changed = True
    albums = []
    for target in targets:
        keys = target.split('.')
        for row in _rows(root, keys):
            changed |= _record(row, keys[-1])
            if withdrawn and route=='song' and isinstance(row.get('albumId'),str):
                albums.append((row['albumId'],row))
            if (withdrawn and route in _REST and str(row.get('coverArt','')).startswith('al-')
                    and keys[-1] in ('album', 'song', 'entry')):
                key = row.get('id') if keys[-1]=='album' else row.get('albumId')
                if isinstance(key, str) and key:
                    albums.append((key, row))
    if albums:
        covered = covered_albums({key for key, _ in albums})
        for key, row in albums:
            if route == 'song' and key in covered and not row.get('hasCoverArt'):
                row['sunrainCoverArt'] = 'al-' + key
                changed = True
            elif route != 'song' and key not in covered:
                row.pop('coverArt', None)
                changed = True
    if changed:
        return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


async def display_prefix(req, upstream, headers, withdrawn=None):
    """Return bytes already consumed, leaving the remaining stream to the proxy."""
    route = _route(req.method, req.path)
    if (not route or upstream.status != 200 or upstream.content_type != 'application/json'
            or upstream.headers.get('Content-Encoding', 'identity').lower() != 'identity'
            or 'Content-Range' in upstream.headers or (upstream.content_length or 0) > MAX_JSON):
        return
    async with _SLOTS:
        raw = bytearray()
        async for chunk in upstream.content.iter_chunked(65536):
            raw.extend(chunk)
            if len(raw) > MAX_JSON:
                return raw
        try:
            fixed = await asyncio.to_thread(_rewrite, route, raw, withdrawn)
        except (ValueError, TypeError, OverflowError, RecursionError):
            return raw
        if fixed is None:
            return raw
        for key in list(headers):
            if key.lower() in ('content-length', 'etag', 'last-modified', 'content-md5',
                               'digest', 'content-digest', 'repr-digest'):
                del headers[key]
        headers['Content-Length'] = str(len(fixed))
        return fixed
