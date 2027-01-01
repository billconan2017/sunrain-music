# SPDX-License-Identifier: GPL-3.0-only
"""Read legacy ID3 text without changing source bytes. Leave ambiguous names alone."""
import re
import unicodedata
from functools import lru_cache
from pathlib import PurePosixPath

from opencc import OpenCC

_simp = OpenCC('t2s')
_han = re.compile('[\u3400-\u9fff]')
_bad = re.compile(r'[\x00-\x1f\x7f-\x9f\ud800-\uf8ff\ufffd]')
_legacy = re.compile(r'[\x80-\xff\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u2010-\u2026\u20ac]{2}|[\x80-\xff].{1,2}[\x80-\xff]')
_placeholder = re.compile(r'^(?:曲目|音轨|track)\s*\d{1,4}$|www\.|https?://|音乐网|混音网|混音网站', re.I)


@lru_cache(maxsize=8192)
def _fold(s):
    return re.sub(r'[\W_]+', '', _simp.convert(unicodedata.normalize('NFKC', s)).casefold())


def _filename(path):
    stem = PurePosixPath(path.replace('\\', '/')).stem
    if _bad.search(stem) or re.search(r'www\.|https?:|\.com\b', stem, re.I):
        return '', ''
    stem = re.sub(r'^(?:mp3[_ ]?)?\d{1,4}[.、_ \-]+', '', stem, flags=re.I)
    parts = re.split(r'\s+[-－–—]\s+', stem, maxsplit=1)
    return (parts[0], parts[1]) if len(parts) == 2 else ('', stem)


@lru_cache(maxsize=8192)
def _decode(value, hint):
    for origin in ('latin1', 'cp1252'):
        try:
            raw = value.encode(origin)
            break
        except UnicodeError:
            continue
    else:
        return ''
    choices = {}
    for codec in ('utf-8', 'gb18030', 'big5'):
        try:
            s = raw.decode(codec)
            if s.encode(codec) != raw or _bad.search(s):
                continue
        except UnicodeError:
            continue
        count = len(_han.findall(s))
        if count or ('¡¢' in value and '、' in s) or ('¡­' in value and '…' in s) or re.fullmatch('[Ａ-Ｚ]{2,}', s):
            choices[codec] = s
    if not choices:
        return ''
    if hint:
        key = _fold(hint)
        for s in choices.values():
            if key and key == _fold(s):
                return hint if s != hint and _han.search(hint) else s
        for s in choices.values():
            if len(key) >= 2 and key in _fold(s):
                return s
    for codec, s in choices.items():
        if codec == 'utf-8' or codec == 'gb18030' and ('、' in s or '…' in s or re.fullmatch('[Ａ-Ｚ]{2,}', s)):
            return s
        if len(_han.findall(s)) >= 2 and (len(re.findall('[\x80-\xff]', value)) >= 4 or
                                         codec == 'big5' and 'gb18030' not in choices):
            return s
        if _han.search(s) and re.search(r'www\.|QQ\d{5,}|^\d{2,}[^\x00-\x7f]', value, re.I):
            return s
    return ''


def _mojibake(value):
    """latin-1 误解码的 GBK/Big5/UTF-8 标签：原串无汉字而转码得汉字即视为确定。"""
    if not isinstance(value, str) or not value or len(value) > 512 or _han.search(value):
        return ''
    if len(re.findall(r'[\x80-\xff]', value)) < 2:
        return ''
    try:
        raw = value.encode('latin-1')
    except UnicodeEncodeError:
        return ''
    for codec in ('gb18030', 'big5', 'utf-8'):
        try:
            text = raw.decode(codec)
        except UnicodeDecodeError:
            continue
        if _han.search(text) and not re.search(r'[\ufffd\x00-\x1f]', text):
            return text
    return ''


def repair(value, field='', path='', artist=''):
    """Return only a strict decoding, or a readable filename for a broken title."""
    if not isinstance(value, str) or not value or len(value) > 512:
        return value
    fixed = _mojibake(value)
    if fixed:
        return fixed
    broken = _bad.search(value)
    legacy = _legacy.search(value) and not _han.search(value)
    if not broken and not legacy:
        return value
    singer, track = _filename(path) if isinstance(path, str) and path else ('', '')
    hint = track if field == 'title' else singer if field in ('artist', 'albumArtist') else ''
    result = _decode(value, hint) if legacy else ''
    if field == 'title' and track and _han.search(track) and not _placeholder.search(track):
        if (broken or _placeholder.search(result) or
                not result and (len(re.findall('[\x80-\xff]', value)) >= 6 or '�' in value)):
            if singer and artist and _fold(artist) == _fold(track):
                return value
            return track
    if result:
        return result
    if broken and not re.search('[\x80-\xff]', value):
        clean = _bad.sub('', value).strip()
        if _han.search(clean):
            return clean
    return value
