# SPDX-License-Identifier: GPL-3.0-only
"""Prioritize existing asset jobs without opening the media files."""
import json
import sqlite3
from contextlib import closing

from aiohttp import web

import listen_order
from artist_identity import for_listener
from library_api import DISPLAY, ID


PUBLIC_FIELDS = frozenset(DISPLAY).union({
    'id', 'kind', 'review', 'version_id', 'work_id', 'form', 'genre',
    'genre_unverified', 'cover', 'lyric_status', 'instrumental', 'source',
    'metadata_source',
})


def boost_played(key: str) -> int:
    """Best effort from a playback thread. Never create jobs or reschedule retries."""
    if not isinstance(key, str) or not ID.fullmatch(key):
        return 0
    from libdb import DB

    pending = """id=:key AND kind IN ('cover','lyrics')
                 AND status='pending' AND priority<100"""
    params = {'key': key}
    try:
        # Keep the shared writer off this thread. A busy or offline queue must
        # never delay playback. Avoid taking a write lock on ordinary replays.
        uri = DB.resolve().as_uri() + '?mode=rw'
        with closing(sqlite3.connect(uri, uri=True, timeout=0.05, isolation_level=None)) as db:
            if not db.execute(f'SELECT 1 FROM xb_remote WHERE {pending} LIMIT 1', params).fetchone():
                return 0
            return db.execute(f"""
                UPDATE xb_remote SET priority=100 WHERE {pending}
                  AND EXISTS (SELECT 1 FROM xb_song s WHERE s.id=:key AND s.tab='audio'
                              AND json_extract(s.doc,'$.id')=s.id
                              AND json_extract(s.doc,'$.kind')='audio'
                              AND json_type(s.doc,'$.review')='false')
                  AND NOT EXISTS (SELECT 1 FROM xb_todo WHERE id=:key)
                  AND NOT EXISTS (SELECT 1 FROM xb_failed WHERE id=:key)
            """, params).rowcount
    except (sqlite3.Error, OSError):
        return 0


def attach_actions(app, writer):
    """Register after the fullserver session and JSON middleware is installed."""
    writer.execute('CREATE TABLE IF NOT EXISTS xb_manual(id TEXT PRIMARY KEY)')

    def listener(req):
        user = req.get('user')
        if not user:
            raise web.HTTPUnauthorized()
        return user

    def admin(req):
        listener(req)
        if not req.get('admin'):
            raise web.HTTPForbidden()

    async def prepare(req):
        user = listener(req)
        key = req.match_info['key']
        if not ID.fullmatch(key):
            raise web.HTTPNotFound()
        row = writer.execute("""
            SELECT s.tab, s.doc, s.verified, t.priority, f.id,
                   EXISTS(SELECT 1 FROM favorites WHERE user=? AND id=s.id),
                   (SELECT count(*) FROM xb_song v WHERE v.tab=s.tab AND v.bucket=s.bucket)
            FROM xb_song s
            LEFT JOIN xb_todo t ON t.id=s.id
            LEFT JOIN xb_failed f ON f.id=s.id
            WHERE s.id=? AND s.tab IN ('audio','video')
        """, (user, key)).fetchone()
        if row is None:
            raise web.HTTPNotFound()
        tab, doc, verified, priority, failure, favorite, versions = row
        try:
            track = json.loads(doc)
        except (TypeError, ValueError):
            raise web.HTTPNotFound() from None
        if (not isinstance(track, dict) or track.get('id') != key
                or track.get('kind') != tab or track.get('review') is not False):
            raise web.HTTPNotFound()
        if priority is not None and priority < 100:
            with writer:
                writer.execute('UPDATE xb_todo SET priority=100 WHERE id=? AND priority<100', (key,))
        if priority is None and failure is None and writer.execute("SELECT 1 FROM sqlite_master WHERE name='xb_remote'").fetchone():
            if writer.execute("SELECT 1 FROM xb_remote WHERE id=? AND status='pending' AND priority<100",(key,)).fetchone():
                with writer:writer.execute("UPDATE xb_remote SET priority=100 WHERE id=? AND status='pending'",(key,))
        public = listen_order.display(for_listener({k: v for k, v in track.items() if k in PUBLIC_FIELDS}))
        public.update(favorite=bool(favorite), version_count=max(1, versions),
                      versions_verified=bool(verified))
        return web.json_response(dict(ready=priority is None and failure is None,
                                      failed=priority is None and failure is not None,
                                      track=public))

    def status():
        total, remaining, failed = writer.execute("""
            SELECT count(*), count(t.id),
                   count(CASE WHEN t.id IS NULL THEN f.id END)
            FROM xb_manual m
            LEFT JOIN xb_todo t ON t.id=m.id
            LEFT JOIN xb_failed f ON f.id=m.id
        """).fetchone()
        processed = total - remaining
        applied = processed - failed
        if remaining:
            message = f'正在进行本地刮削，已处理 {processed}/{total} 首'
        elif total:
            message = f'本地刮削完成，成功 {applied} 首，失败 {failed} 首'
        else:
            message = '暂无待刮削的音频'
        return dict(running=bool(remaining), processed=processed, total=total,
                    remaining=remaining, applied=applied, failed=failed,
                    mode='local', message=message)

    async def start(req):
        admin(req)
        limit = req['body'].get('limit', 500)
        if type(limit) is not int or limit < 1:
            raise web.HTTPBadRequest()
        # Serialize starts against each other and the separate worker process.
        # No await occurs while this shared connection holds the transaction.
        with writer:
            writer.execute('BEGIN IMMEDIATE')
            current = status()
            if current['running']:
                return web.json_response(current, status=409)
            writer.execute('DELETE FROM xb_manual')
            # Drive from the ordered pending queue and stop at LIMIT. Starting
            # with xb_song would parse and sort the full audio catalog.
            writer.execute("""
                INSERT INTO xb_manual(id)
                SELECT t.id FROM xb_todo t CROSS JOIN xb_song s ON s.id=t.id
                WHERE s.tab='audio' AND json_extract(s.doc,'$.review')=0
                  AND json_extract(s.doc,'$.kind')='audio'
                  AND json_extract(s.doc,'$.id')=s.id
                ORDER BY t.priority DESC, t.rowid DESC LIMIT ?
            """, (min(limit, 500),))
            writer.execute("""
                UPDATE xb_todo SET priority=40
                WHERE priority<40 AND id IN (SELECT id FROM xb_manual)
            """)
            current = status()
        return web.json_response(current, status=202 if current['running'] else 200)

    async def job(req):
        admin(req)
        return web.json_response(status())

    app.router.add_post('/api/prepare/{key}', prepare)
    app.router.add_post('/api/admin/automatch/start', start)
    app.router.add_post('/api/admin/automatch', start)
    app.router.add_get('/api/admin/automatch/job', job)
