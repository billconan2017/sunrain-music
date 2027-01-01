"""Register one previously validated transcode. CLI: python -B -m import_mv < spec.json

The upstream converter owns source provenance and full decode checks. This
module only reads the published MP4 on the protected media mount. It never
opens an original or starts inventory, extraction, or networking.
"""
from contextlib import closing
import hashlib
import json
import math
import os
import re
import stat
import sys
import time

import archive_metadata
import libdb
import worker


ROOT = '视频/兼容版MV/'


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _movie(fp, size):
    """Read only bounded ISO BMFF headers, including faststart and 64-bit boxes."""
    remaining = 4096

    def read(pos, count):
        fp.seek(pos)
        data = fp.read(count)
        _require(len(data) == count, 'short MP4')
        return data

    def number(pos, count):
        return int.from_bytes(read(pos, count), 'big')

    def boxes(pos, end):
        nonlocal remaining
        while pos < end:
            remaining -= 1
            _require(remaining >= 0 and end - pos >= 8, 'invalid box list')
            length, kind = number(pos, 4), read(pos + 4, 4)
            header = 8
            if length == 1:
                header, length = 16, number(pos + 8, 8)
            elif length == 0:
                length = end - pos
            _require(header <= length <= end - pos, 'invalid MP4 box')
            yield kind, pos + header, pos + length
            pos += length

    def child(bounds, name):
        matches = [(p, end) for typ, p, end in boxes(*bounds) if typ == name]
        _require(len(matches) == 1, 'missing or duplicate MP4 box')
        return matches[0]

    root = list(boxes(0, size))
    _require(root and root[0][0] == b'ftyp' and any(
        typ == b'mdat' and end > p for typ, p, end in root), 'not an MP4 with media')
    moov = child((0, size), b'moov')
    p, end = child(moov, b'mvhd')
    version = number(p, 1)
    _require(version in (0, 1) and end - p >= (32 if version else 20), 'bad movie header')
    offset = p + (20 if version else 12)
    scale, ticks = number(offset, 4), number(offset + 4, 8 if version else 4)
    _require(scale and ticks, 'invalid MP4 duration')
    codecs = {}
    for typ, p, end in boxes(*moov):
        if typ != b'trak':
            continue
        media = child((p, end), b'mdia')
        h, tail = child(media, b'hdlr')
        _require(tail - h >= 12, 'bad track handler')
        handler = read(h + 8, 4)
        if handler not in (b'vide', b'soun'):
            continue
        stbl = child(child(media, b'minf'), b'stbl')
        p, end = child(stbl, b'stsd')
        _require(end - p >= 16 and number(p + 4, 4) == 1, 'bad sample description')
        samples = list(boxes(p + 8, end))
        _require(len(samples) == 1 and handler not in codecs, 'ambiguous track')
        codecs[handler] = samples[0][0]
    _require(codecs.get(b'vide') in (b'avc1', b'avc3') and
             codecs.get(b'soun') == b'mp4a', 'expected AVC video and MP4 audio')
    return ticks / scale


def _hash(fp, size):
    fp.seek(0)
    sha = hashlib.sha256()
    start = time.monotonic()
    done = 0
    while done < size:
        chunk = fp.read(min(size - done, 1024 * 1024))
        _require(chunk, 'short media read')
        sha.update(chunk)
        done += len(chunk)
        delay = done / (16 * 1024 * 1024) - (time.monotonic() - start)
        if delay > 0:
            time.sleep(delay)
    return sha.hexdigest()


def _inspect(path, spec):
    parent, name = path.rsplit('/', 1)
    with libdb.access(parent, folder=True) as folder:
        st = os.stat(name, dir_fd=folder, follow_symlinks=False)
    _require(stat.S_ISREG(st.st_mode) and st.st_size == spec['size'], 'not a regular file or size mismatch')
    sig = libdb.signature(st)
    if 'sig' in spec:
        _require(list(spec['sig'][:5]) == sig[:5], 'signature mismatch')
    with libdb.access(path, sig) as fp:
        duration = _movie(fp, st.st_size)
        _require(abs(duration - spec['duration']) <= .5, 'duration mismatch')
        if 'sha256' in spec:
            _require(_hash(fp, st.st_size) == spec['sha256'].lower(), 'SHA256 mismatch')
    return sig, duration


def _validate(spec):
    path = spec['path']
    _require(isinstance(path, str) and path.startswith(ROOT) and path.isprintable()
             and '\\' not in path and path.lower().endswith('.mp4')
             and all(part and not part.startswith(('.', '#', '@')) for part in path.split('/')),
             'outside compatibility MV directory')
    _require(re.fullmatch('[0-9a-f]{24}', spec['source_id']), 'invalid original ID')
    _require(type(spec['size']) is int and spec['size'] > 0, 'invalid size')
    duration = spec['duration']
    _require(type(duration) in (float, int) and math.isfinite(duration) and duration > 0,
             'invalid duration')
    if 'sha256' in spec:
        _require(re.fullmatch('[0-9a-fA-F]{64}', spec['sha256']), 'invalid SHA256')
    for field in ('title', 'artist'):
        value = spec[field]
        if field == 'artist' and value == '' and '串烧' in spec['title']:
            continue
        _require(isinstance(value, str) and value.isprintable() and value == value.strip()
                 and archive_metadata._valid(value, field), 'invalid ' + field)


def register(c, spec):
    """One transaction per new file. Retries do not modify an existing publication."""
    _require(not c.in_transaction, 'register requires its own transaction')
    _validate(spec)
    path, source = spec['path'], spec['source_id']
    sig, duration = _inspect(path, spec)
    key = libdb.digest([path, sig[:5]])[:24]
    _require(key != source, 'original ID collision')
    version = libdb.digest([key, []])
    meta = dict(title=spec['title'], artist=spec['artist'], kind='video', format='mp4',
                source_id=source, duration=duration, form='连续串烧视频' if '串烧' in spec['title'] else 'MV',
                album='', year='', language='', genre='', tags=[], review=False, reason='')
    if not spec['artist']:
        # An explicitly uncredited mix must not acquire a credit from a
        # filename suffix such as "车载DJ串烧-0d46a07e.mp4".
        meta['locks'] = ['artist']
    # Reopen after verification, before acquiring the writer lock. The context
    # checks the descriptor again on exit, before commit, even after waiting.
    with c, libdb.access(path, sig):
        c.execute('BEGIN IMMEDIATE')
        existing = c.execute("""SELECT f.id,f.sig,f.stage,f.checked,t.tab,t.meta
            FROM files f LEFT JOIN tracks t USING(id) WHERE f.path=?""", (path,)).fetchone()
        if existing:
            _require(existing[0] == key and json.loads(existing[1])[:5] == sig[:5]
                     and existing[2] == 1 and existing[3] and existing[4] == 'video'
                     and json.loads(existing[5]).get('source_id') == source,
                     'path already registered with different provenance or state')
            return key
        # Neither a manual decision nor an orphaned index may be overwritten
        # by the upserts in store/project. All lookups below use ID indexes.
        for table in ('files', 'tracks', 'lyrics', 'studio_decision', 'studio_flags',
                      'class_index', 'facet_member', 'xb_song', 'xb_credits', 'artists',
                      'xb_artist_members', 'xb_todo', 'xb_failed'):
            _require(not c.execute(f'SELECT 1 FROM {table} WHERE id=? LIMIT 1', (key,)).fetchone(),
                     'existing ID in ' + table)
        original = c.execute('SELECT kind FROM files WHERE id=?', (source,)).fetchone()
        _require(not original or original[0] == 'video', 'source is not a video')
        # Recycled originals are absent from files. Persist one source-to-output
        # mapping, preventing a renamed retry from creating a second output.
        c.execute('INSERT INTO state(k,v) VALUES(?,?)', ('compat_mv_' + source, key))
        c.execute("""INSERT INTO files(id,path,sig,attachments,ver,kind,ext,size,stage)
                     VALUES(?,?,?,'[]',?,'video','mp4',?,1)""",
                  (key, path, libdb.pack(sig), version, sig[2]))
        _require(worker.store(c, dict(id=key, ver=version), meta, dict(status='none', lines=[]),
                              None, deep=True), 'publication blocked')
        row = c.execute('SELECT tab,title,artist FROM xb_song WHERE id=?', (key,)).fetchone()
        _require(row and tuple(row) == ('video', spec['title'], spec['artist']), 'projection mismatch')
        for counter in ('total', 'classified', 'deep_done'):
            value = int(libdb.state(c, counter))
            _require(value >= 0, 'invalid catalog counter')
            c.execute('UPDATE state SET v=? WHERE k=?', (str(value + 1), counter))
        libdb.log(c, 'compat_mv', source + ' -> ' + key)
    return key


if __name__ == '__main__':
    libdb.low_priority()
    _require(libdb.DB.is_file(), 'missing catalog')
    with closing(libdb.connect()) as db:
        print(register(db, json.load(sys.stdin)), flush=True)
