# SPDX-License-Identifier: GPL-3.0-only
"""Verified, atomic replacement of a single indexed file on the Linux music mount."""
import hashlib
import os
import secrets
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from mutagen.flac import FLAC
from mutagen.mp3 import MP3

import indexer
import tagcore
from localtags import write_extras


def _payload(path, ext):
    """Hash every encoded byte, including the FLAC STREAMINFO or MPEG VBR header."""
    invalid = ValueError('音频格式或标签边界不明确')
    digest = hashlib.sha256()
    with path.open('rb') as f:
        end = os.fstat(f.fileno()).st_size
        if ext == '.flac':
            if f.read(4) != b'fLaC':
                raise invalid
            first = True
            while True:
                header = f.read(4)
                if len(header) != 4:
                    raise invalid
                kind = header[0] & 127
                length = int.from_bytes(header[1:], 'big')
                if first:
                    if kind != 0 or length != 34:
                        raise invalid
                    digest.update(f.read(length))
                    first = False
                elif kind == 0 or kind > 6:
                    raise invalid
                else:
                    f.seek(length, os.SEEK_CUR)
                if header[0] & 128:
                    break
            start = f.tell()
            if f.read(2) not in (b'\xff\xf8', b'\xff\xf9'):
                raise invalid
        elif ext == '.mp3':
            header = f.read(10)
            start = 0
            if header[:3] == b'ID3':
                if (len(header) != 10 or header[3] not in (2, 3, 4)
                        or header[5] & 0x10 or any(b & 128 for b in header[6:])):
                    raise invalid
                start = 10 + sum(b << (7 * (3 - i)) for i, b in enumerate(header[6:]))
            f.seek(start)
            sync = f.read(2)
            if len(sync) != 2 or sync[0] != 255 or sync[1] & 0xe6 != 0xe2:
                raise invalid
            f.seek(max(0, end - 128))
            if f.read(3) == b'TAG':
                end -= 128
        else:
            raise invalid
        f.seek(start)
        if start >= end:
            raise invalid
        while f.tell() < end:
            chunk = f.read(min(1024 ** 2, end - f.tell()))
            if not chunk:
                raise invalid
            digest.update(chunk)
    return end - start, digest.digest()


def _metadata(path, ext):
    """Keep the original pictures, lyrics (including sync data), and unrelated tags."""
    obj = tagcore.media(path)
    raw = {key: tagcore.raw_value(obj, key) for key in tagcore.SCHEMA}
    if ext == '.flac' and isinstance(obj, FLAC):
        skip = {field for field, _ in tagcore.SCHEMA.values()}
        comments = obj.tags or {}
        other = {k.lower(): list(v) for k, v in comments.items() if k.lower() not in skip}
        pictures = [pic.write() for pic in obj.pictures]
        return raw, other, pictures, [pic.data for pic in obj.pictures], comments.get('lyrics', [])
    if ext != '.mp3' or not isinstance(obj, MP3) or obj.info.layer != 3 or obj.info.sketchy:
        raise ValueError('音频格式不明确')
    tags = obj.tags
    if not tags:
        return raw, {}, [], [], []
    skip = {frame.__name__ for _, frame in tagcore.SCHEMA.values()}
    other = {k: repr(v) for k, v in tags.items() if k not in skip and not k.startswith('APIC:')}
    other['unknown_frames'] = tags.unknown_frames
    pictures = tags.getall('APIC')
    return raw, other, sorted((p.desc, p.mime, p.type, p.data) for p in pictures), [pic.data for pic in pictures], [
        frame.text for frame in tags.getall('USLT')]


def _verify(original, staged, item, fields, art, lyrics):
    ext = item['extension']
    if _payload(original, ext) != _payload(staged, ext):
        raise ValueError('音频内容复核失败')
    before = tagcore.read_tags(original)
    if any(before[k] != item[k] for k in (*tagcore.SCHEMA, 'duration')):
        raise ValueError('原曲标签已变化，请重新扫描')
    after = indexer.fields(staged)
    raw, other, pictures, _, _ = _metadata(original, ext)
    saved, extras, images, data, text = _metadata(staged, ext)
    if abs(before['duration'] - after['duration']) > 1 or after['duration'] < 10:
        raise ValueError('音频时长复核失败')
    for field in tagcore.SCHEMA:
        value = str(fields.get(field) or '').strip()
        if value:
            if field == 'track':
                total = value.partition('/')[2] or raw[field].partition('/')[2]
                if total and saved[field].partition('/')[2] != total:
                    raise ValueError('曲目总数复核失败')
                value = str(int(value.split('/')[0]))
            if after[field] != value:
                raise ValueError('标签复核失败：' + field)
        elif raw[field] != saved[field]:
            raise ValueError('原有标签复核失败：' + field)
    if (any(extras.get(k) != v for k, v in other.items())
            or (pictures and pictures != images)
            or any(before[k] and not after[k] for k in ('cover', 'lyrics'))
            or (art and not before['cover'] and art not in data)
            or (lyrics and not before['lyrics'] and lyrics not in text)):
        raise ValueError('原有标签、封面或歌词复核失败')
    return after


def _attrs(fd):
    return {key: os.getxattr(fd, key) for key in os.listxattr(fd)}


def _preserve(source, target, previous):
    current = os.fstat(target)
    mode = stat.S_IMODE(previous.st_mode)
    # DSM can report 000 for both files under inherited Synology ACLs.
    # chmod would discard that inheritance, even when the mode seems identical.
    if stat.S_IMODE(current.st_mode) != mode:
        if not mode:
            raise ValueError('新文件未继承原目录权限')
        os.fchmod(target, mode)
    attributes = _attrs(source)
    inherited = _attrs(target)
    for name, value in attributes.items():
        if inherited.get(name) != value:
            os.setxattr(target, name, value)
    # The player detects edits via a strictly increasing modification time.
    os.utime(target, ns=(previous.st_atime_ns, max(previous.st_mtime_ns + 1, time.time_ns())))
    if (previous.st_uid, previous.st_gid) != (current.st_uid, current.st_gid):
        os.fchown(target, previous.st_uid, previous.st_gid)
    saved = os.fstat(target)
    if ((previous.st_uid, previous.st_gid, previous.st_mode) !=
            (saved.st_uid, saved.st_gid, saved.st_mode) or _attrs(target) != attributes):
        raise ValueError('无法保留原有文件权限或扩展属性')
    os.fsync(target)
    return saved


def _version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


@contextmanager
def _open_fd(name, flags, parent=None):
    fd = os.open(name, flags | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def stage(src, root, item, fields, art, lyrics):
    """Yield verified metadata for cache preparation. Only publish on clean exit."""
    import fcntl

    ext = src.suffix.lower()
    if ext not in ('.mp3', '.flac') or item.get('readonly') or item['extension'] != ext:
        raise ValueError('仅支持可确认格式的 MP3 和 FLAC')
    if not indexer.plain(src, root):
        raise ValueError('源文件不能是链接')
    with _open_fd(src.parent, os.O_DIRECTORY | os.O_RDONLY) as folder, \
            _open_fd(src.name, os.O_RDONLY | os.O_NONBLOCK, folder) as source:
        try:
            fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('歌曲正在由其他任务处理') from exc
        before = os.fstat(source)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_mode & 0o7000
                or indexer.identity(item['path'], before) != item['id']):
            raise ValueError('原文件已变化或存在硬链接')
        if shutil.disk_usage(src.parent).free < before.st_size + 128 * 1024**2:
            raise ValueError('原曲目录空间不足')
        temp = '.sunrain-' + secrets.token_hex(16) + '.tmp'
        with _open_fd(temp, os.O_RDWR | os.O_CREAT | os.O_EXCL, folder) as target:
            published = False
            try:
                fcntl.flock(target, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # Mutagen needs a suffix. Private aliases pin both open inodes even
                # if another process replaces a name in the shared music folder.
                with tempfile.TemporaryDirectory() as aliases:
                    original = Path(aliases) / ('before' + ext)
                    staged = Path(aliases) / ('after' + ext)
                    original.symlink_to(f'/proc/self/fd/{source}')
                    staged.symlink_to(f'/proc/self/fd/{target}')
                    with original.open('rb') as inp, staged.open('wb') as out:
                        shutil.copyfileobj(inp, out, 1024 ** 2)
                    tagcore.write_tags(staged, fields)
                    write_extras(staged, art, lyrics)
                    version = _version(os.fstat(target))
                    tags = _verify(original, staged, item, fields, art, lyrics)
                    if _version(os.fstat(target)) != version:
                        raise ValueError('复核期间文件已变化')
                saved = _preserve(source, target, before)
                with _open_fd(temp, os.O_RDONLY | os.O_NONBLOCK, folder) as check:
                    if not os.path.samestat(os.fstat(check), saved):
                        raise ValueError('待写入文件已变化')
                yield tags, saved
                if (not indexer.plain(src, root)
                        or not os.path.samestat(os.fstat(folder), src.parent.stat())
                        or _version(src.lstat()) != _version(before)
                        or _version(os.stat(temp, dir_fd=folder, follow_symlinks=False)) != _version(saved)
                        or saved.st_nlink != 1):
                    raise ValueError('文件已变化，请刷新后重试')
                os.replace(temp, src.name, src_dir_fd=folder, dst_dir_fd=folder)
                published = True
                os.fsync(folder)
            finally:
                if not published:
                    try:
                        tmp = os.stat(temp, dir_fd=folder, follow_symlinks=False)
                        if os.path.samestat(tmp, os.fstat(target)):
                            os.unlink(temp, dir_fd=folder)
                    except FileNotFoundError:
                        pass
