# SPDX-License-Identifier: GPL-3.0-only
"""Navidrome retains missing media for history. Respect withdrawals on old URLs."""
import asyncio
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs

from aiohttp import web

DATABASE = 'file:/player-index/navidrome.db?mode=ro'
VIEW = Path('/store/view')
DIRECT = {'stream', 'download', 'getsong', 'getlyricsbysongid', 'getcoverart'}


def covered_albums(ids, db=DATABASE):
    """An album art identifier alone can point at the player's stock graphic."""
    keys = tuple(ids)
    if not keys:
        return set()
    result = set()
    with closing(sqlite3.connect(db, uri=True, timeout=2)) as con:
        for offset in range(0, len(keys), 400):
            subset = keys[offset:offset + 400]
            marks = ','.join('?' for _ in subset)
            result.update(key for key, in con.execute(
                'SELECT DISTINCT m.album_id FROM media_file m '
                'LEFT JOIN folder f ON f.id=m.folder_id '
                f'WHERE m.album_id IN ({marks}) AND m.missing=0 '
                'AND (m.has_cover_art=1 OR length(f.image_files)>2)', subset))
    return result


def requested_ids(path, query, body):
    native = re.fullmatch(r'/api/song/([^/]+)/?', path)
    if native:
        return {native[1]}
    if not path.startswith('/rest/'):
        return set()
    op = path[6:].rstrip('/').casefold().removesuffix('.view')
    if op not in DIRECT:
        return set()
    ids = query.getall('id', [])
    if body:
        ids.extend(parse_qs(body.decode('utf-8'), max_num_fields=128).get('id', []))
    if op == 'getcoverart':
        return {s[3:].split('_', 1)[0] for s in ids if s.startswith('mf-')}
    return set(ids)


def withdrawn(ids, db=DATABASE, view=VIEW):
    # Unknown IDs (e.g. album downloads) are handled by the playback service.
    # Do not follow a link target. Its path is private to the scanner.
    ids = tuple(ids)
    if not ids:
        return set()
    denied = set()
    with closing(sqlite3.connect(db, uri=True, timeout=2)) as con:
        for offset in range(0, len(ids), 400):
            subset = ids[offset:offset + 400]
            marks = ','.join('?' for _ in subset)
            for key, name, missing in con.execute(
                    f'SELECT id,path,missing FROM media_file WHERE id IN ({marks})', subset):
                rel = Path(name)
                if (missing or rel.is_absolute() or '..' in rel.parts or
                        not (view / rel).is_symlink()):
                    denied.add(key)
    return denied


async def guard_request(req, body):
    try:
        ids = requested_ids(req.path, req.query, body)
        if len(ids) > 128:
            raise ValueError
        if ids and await asyncio.to_thread(withdrawn, ids):
            raise web.HTTPNotFound(headers={'Cache-Control': 'no-store'})
    except ValueError:
        raise web.HTTPBadRequest()
    except (OSError, sqlite3.Error):
        raise web.HTTPServiceUnavailable(text='Playback index unavailable')
