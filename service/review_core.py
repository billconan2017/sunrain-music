# SPDX-License-Identifier: GPL-3.0-only
"""Pure review rules. No storage, provider calls, or file operations.

Create Review(track_id, audio_version, tags) from the current local recording.
The caller supplies an opaque, nonempty version identifying that exact audio,
and passes the observed version to each action. Keep the returned immutable
review. A different recording starts a new Review, even at the same path.

suggest -> approve, or suggest -> reject -> edit -> suggest/approve.
Only an explicit approval may assign a confirmed recording group. Pass current
index rows with id and audio_version to publication() to obtain approved views.
"""
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from types import MappingProxyType
from typing import Mapping


FIELDS = ('title', 'artist', 'album', 'albumArtist', 'composer', 'track', 'year')
REQUIRED = ('title', 'artist')
_PLACEHOLDER = re.compile(
    r'(?:unknown(?: artist| album| title| track| composer)?|untitled|'
    r'未知(?:歌手|艺术家|专辑|曲目|歌曲|作曲家?|歌名)?|未分类专辑|未命名|无标题|'
    r'(?:track|曲目|音轨)[\s_.-]*[0-9]+|[?？]{2,}|n/a|null|未知唱片集(?:\s*\(.+\))?)', re.I)
_HAN = re.compile(r'[\u3400-\u9fff]')
_ADVERTISEMENT = re.compile(
    r'https?://|www\.|\.(?:com|net|cn|org)\b|公众号|免费下载|加群|微信|QQ\s*\d+|音乐网|混音网', re.I)


@lru_cache(maxsize=32768)
def _garbled(text):
    # Some players concatenate a valid Chinese artist and a second, damaged
    # credit. A whole-field roundtrip cannot recover these mixed strings.
    if _HAN.search(text) and re.search(r'[\u00c0-\u00ff]{6}',text):
        return True
    if (re.search(r'�|锟斤拷|ï¿½|烫{3,}|屯{3,}', text)
            or any(unicodedata.category(c) in {'Cc', 'Cs', 'Co', 'Cf'} for c in text)):
        return True
    # Require evidence of a reversible misreading. Non-ASCII alone is valid.
    # A whole Chinese name stored as Latin-1 can consist entirely of accented
    # letters. For a two-byte title also require a non-letter, to protect names.
    if (re.fullmatch(r'[\xa1-\xff]+', text) and
            (len(text) >= 4 or (len(text) == 2 and not text.isalpha()))):
        try:
            if re.fullmatch(r'[\u3400-\u9fff]+', text.encode('latin1').decode('gbk')):
                return True
        except UnicodeError:
            pass
    for encoding in ('latin1', 'cp1252', 'gbk'):
        try:
            raw = text.encode(encoding)
            # Typical GBK bytes misread as Latin text. Require a telltale
            # sequence as well as two Han characters to protect foreign names.
            if encoding != 'gbk' and re.search(r'Äã|ÖÐ|ÎÄ|Ê¾|[¡-¿].*[À-ÿ]', text):
                try:
                    if len(_HAN.findall(raw.decode('gbk'))) >= 2:
                        return True
                except UnicodeError:
                    pass
            decoded = raw.decode('utf8')
        except UnicodeError:
            continue
        if decoded != text and (_HAN.search(decoded) or re.search(r'Ã.|Â.|â€|ðŸ', text)):
            return True
    return False


def screen(tags):
    """Return field -> issue. Only title and artist are required. Never infer approval."""
    issues = {}
    for key in FIELDS:
        raw = tags.get(key)
        if raw is None or isinstance(raw, str) and not raw.strip():
            if key in REQUIRED:
                issues[key] = 'missing'
            continue
        if not isinstance(raw, str):
            issues[key] = 'invalid'
            continue
        text = unicodedata.normalize('NFKC', raw).strip()
        if _PLACEHOLDER.fullmatch(text.strip('[]【】 ')) or all(
                unicodedata.category(c)[0] in ('P', 'Z') or c in '=+~' for c in text):
            issues[key] = 'placeholder'
        elif '???' in text or _garbled(raw):
            issues[key] = 'garbled'
        elif not any(c.isalnum() for c in text):
            issues[key] = 'invalid'
        elif key in REQUIRED and ('\\' in text or len(text) >= 180):
            issues[key] = 'invalid'
        elif (key == 'artist' and text.casefold() in ('群星', 'various artists')
              or _ADVERTISEMENT.search(text)):
            issues[key] = 'placeholder'
    title,artist=tags.get('title'),tags.get('artist')
    if isinstance(title,str) and title==artist and len(title)>14 and re.search(r'环绕|魔锯|试听|串烧|请收藏|下载|音乐论坛|特效', title):
        issues['artist']='placeholder'
    return issues


def blocking(tags):
    """Missing optional credits are harmless. Actual encoding corruption needs review."""
    return {key: issue for key, issue in screen(tags).items()
            if key in REQUIRED or (key in ('album','albumArtist','composer') and
                (issue == 'garbled' or (issue == 'placeholder' and _ADVERTISEMENT.search(
                    unicodedata.normalize('NFKC', tags[key])))))}


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError('Expected a nonempty identifier')
    return value


def _changes(fields):
    if not fields or set(fields) - set(FIELDS) or any(not isinstance(v, str) for v in fields.values()):
        raise ValueError('Expected one or more text tags')
    return dict(fields)


@dataclass(frozen=True)
class Review:
    """Use only the first three arguments for a newly indexed recording."""
    track_id: str
    audio_version: str
    tags: Mapping[str, str]
    status: str = 'pending'
    candidate: Mapping[str, str] = field(default_factory=dict)
    confirmed_recording_id: str | None = None
    approved_version: str | None = None

    def __post_init__(self):
        _identifier(self.track_id)
        _identifier(self.audio_version)
        if self.status not in ('pending', 'candidate', 'manual', 'approved'):
            raise ValueError('Invalid review status')
        if bool(self.candidate) != (self.status == 'candidate'):
            raise ValueError('Candidate and review status disagree')
        if self.status == 'approved':
            if self.approved_version != self.audio_version or blocking(self.tags):
                raise ValueError('Approval requires clean tags for this exact audio')
            if self.confirmed_recording_id is not None:
                _identifier(self.confirmed_recording_id)
        elif self.approved_version is not None or self.confirmed_recording_id is not None:
            raise ValueError('Only approvals can confirm recordings')
        object.__setattr__(self, 'tags', MappingProxyType({k: self.tags[k] for k in FIELDS if k in self.tags}))
        object.__setattr__(self, 'candidate', MappingProxyType(_changes(self.candidate) if self.candidate else {}))

    def _check(self, version, *states):
        if version != self.audio_version or self.status not in states:
            raise ValueError('Stale audio version or invalid review action')

    def suggest(self, version, fields):
        """Store proposed changes separately. They cannot be published."""
        self._check(version, 'pending')
        return replace(self, status='candidate', candidate=_changes(fields))

    def reject(self, version):
        """Discard the candidate and wait for manual input."""
        self._check(version, 'candidate')
        return replace(self, status='manual', candidate={})

    def edit(self, version, fields):
        """Return a fresh pending review, invalidating any prior approval."""
        self._check(version, 'manual', 'pending', 'approved')
        return Review(self.track_id, version, {**self.tags, **_changes(fields)})

    def approve(self, version, *, confirmed_recording_id=None):
        """Confirm the displayed values. Group only explicitly verified recordings."""
        self._check(version, 'pending', 'candidate')
        return replace(self, tags={**self.tags, **self.candidate}, candidate={},
                       status='approved', approved_version=version,
                       confirmed_recording_id=confirmed_recording_id)


def _quality(row):
    def number(name):
        n = row.get(name)
        return n if type(n) is int and n > 0 else 0
    return (str(row.get('extension', '')).lower() in {'.flac', '.ape', '.wav'},
            min(number('channels'), 2), number('kbps'), number('rate'),
            int(bool(row.get('cover'))) + int(bool(row.get('lyrics'))))


def publication(rows, reviews):
    """Return a tuple of approved Reviews. Never mutate the index or delete files.

    rows contains current index dictionaries, reviews maps track IDs to Reviews.
    Equal quality is resolved by stable ID. Duplicate index IDs are ambiguous.
    Titles, artists, durations and provisional match IDs never establish a group.
    """
    seen, winners = set(), {}
    for row in rows:
        key = _identifier(row.get('id'))
        if key in seen:
            raise ValueError('Duplicate track ID')
        seen.add(key)
        review = reviews.get(key)
        if (review is None or review.track_id != key or review.status != 'approved'
                or review.approved_version != row.get('audio_version')):
            continue
        group = (('recording', review.confirmed_recording_id) if review.confirmed_recording_id
                 else ('track', key))
        rank = (_quality(row), key)
        if group not in winners or rank > winners[group][0]:
            winners[group] = (rank, review)
    return tuple(sorted((review for _, review in winners.values()), key=lambda item: item.track_id))
