# SPDX-License-Identifier: GPL-3.0-only
"""Read-only review of already supplied lyrics. No fetching, guessing or persistence."""
import re

_STAMP = re.compile(r'\[([0-9]{1,4}):([0-5][0-9])(?:[.:]([0-9]{1,3}))?\]\s*')
_OFFSET = re.compile(r'\[offset\s*:\s*([+-]?[0-9]{1,9})\s*\]', re.I)
_META = re.compile(r'\[(?:ar|ti|al|au|by|re|ve|length|id):[^\]]*\]', re.I)
_BROKEN = re.compile(r'\[\s*(?:[0-9]+\s*:|offset\b)', re.I)


def _result(status, *issues, lines=None):
    return {'status': status, 'read_only': True, 'issues': list(issues), 'lines': lines or []}


def _identifier(value):
    return (isinstance(value, str) and bool(value.strip())) or type(value) is int


def review_lyrics(text, *, recording_id, version, source_recording_id, source_version,
                  duration_ms, instrumental=False, request_id=None, active_request_id=None):
    """Return JSON-ready status, issues and lines for the current recording only.

    IDs/versions are opaque nonblank strings or integers. If using asynchronous
    requests pass both request IDs. LRC start_ms is already offset-adjusted;
    plain text has start_ms=None. Never render lines from a rejected response.
    Instrumental status must be supplied explicitly by the caller.
    """
    if request_id is not None or active_request_id is not None:
        if not _identifier(request_id) or not _identifier(active_request_id) or request_id != active_request_id:
            return _result('stale', 'request_changed')
    if not all(map(_identifier, (recording_id, source_recording_id, version, source_version))):
        return _result('review', 'missing_identity')
    if recording_id != source_recording_id:
        return _result('mismatch', 'recording_mismatch')
    if version != source_version:
        return _result('mismatch', 'version_mismatch')
    if instrumental is True:
        return _result('instrumental')
    if text is None:
        return _result('missing')
    if not isinstance(text, str):
        return _result('review', 'invalid_text')
    if len(text) > 512_000:
        return _result('review', 'too_large')
    if any(c in text for c in ('\x00', '\ufffd')) or any(0xd800 <= ord(c) <= 0xdfff for c in text):
        return _result('review', 'invalid_encoding')

    offset = None
    timed, plain = [], []
    previous_first = -1
    expanded = 0
    for raw in text.lstrip('\ufeff').splitlines():
        line = raw.strip()
        if not line or _META.fullmatch(line):
            continue
        tag = _OFFSET.fullmatch(line)
        if tag:
            value = int(tag[1])
            if offset is not None and offset != value:
                return _result('review', 'conflicting_offsets')
            offset = value
            continue
        stamps = []
        pos = 0
        while (stamp := _STAMP.match(line, pos)):
            ms = (int(stamp[1]) * 60 + int(stamp[2])) * 1000 + int((stamp[3] or '').ljust(3, '0'))
            if stamps and ms < stamps[-1]:
                return _result('review', 'non_monotonic')
            stamps.append(ms)
            pos = stamp.end()
        if _BROKEN.match(line, pos):
            return _result('review', 'invalid_timestamp')
        if len(plain) + len(timed) + max(1, len(stamps)) > 10_000:
            return _result('review', 'too_large')
        if not stamps:
            plain.append(line)
            continue
        # Repeated lines may interleave, e.g. [00:01][00:03] followed by
        # [00:02][00:04]. Validate the source order before expanding repeats.
        if stamps[0] < previous_first:
            return _result('review', 'non_monotonic')
        previous_first = stamps[0]
        body = line[pos:]
        expanded += len(body) * len(stamps)
        if expanded > 512_000:
            return _result('review', 'too_large')
        timed.extend((ms, body) for ms in stamps)

    if plain and timed:
        return _result('review', 'mixed_format')
    if plain:
        return _result('plain', lines=[{'start_ms': None, 'text': line} for line in plain])
    if not any(body for _, body in timed):
        return _result('missing')
    if type(duration_ms) is not int or duration_ms <= 0:
        return _result('review', 'invalid_duration')
    lines = []
    for ms, body in sorted(timed, key=lambda row: row[0]):
        start = ms - (offset or 0)
        if not 0 <= start < duration_ms:
            return _result('review', 'out_of_bounds')
        lines.append({'start_ms': start, 'text': body})
    return _result('synced', lines=lines)
