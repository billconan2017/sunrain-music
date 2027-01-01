# SPDX-License-Identifier: GPL-3.0-only
"""Select local lyrics for ONE recording, without I/O, persistence or logging.

The caller supplies tags from the approved audio and only its own embedded
frames / unique same-stem sidecars. Never pass a title-search result, another
encoding's attachments or a neighbour's text. Structural sync is not an
audible alignment guarantee. No result authorizes writes or publication.
"""
import codecs
import math
import re
import unicodedata

if __package__:
    from .review_core import _garbled, screen
else:
    from review_core import _garbled, screen

# Share the existing corruption checks without keeping lyric lines in the
# metadata LRU cache. The resolver retains no body after its caller releases it.
_bad_line = getattr(_garbled, "__wrapped__", _garbled)

try:
    from opencc import OpenCC
except ImportError:  # Minimal offline installs degrade to stricter matching.
    _TRADITIONAL = None
else:
    _TRADITIONAL = OpenCC("t2s")


_SIZE = 512 * 1024
_LINE = 4096
_COUNT = 10000
_BOMS = ((codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
         (codecs.BOM_UTF8, "utf-8-sig"),
         (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))
_CREDIT_SPLIT = re.compile(
    r"[,;/&、+×]|(?:\s+(?:x|and|feat(?:uring)?\.?|ft\.?)\s+)", re.I)
_SPECIAL = re.compile(
    r"现场|現場|演唱[会會]|混音|混搭|串[烧燒]|翻唱|伴奏|加速|减速|減速|慢速|升调|降调|"
    r"(?<![a-z])(?:live|remix|mashup|cover|instrumental|karaoke|spe(?:e)?d[ _-]*up|slowed)(?![a-z])", re.I)
_UNSAFE = re.compile(
    r"https?://|www\.|<[/!a-z]|data:|公众号|免费下载|加群|QQ\s*\d{5,}|"
    r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f-\x9f\ufffd\ud800-\udfff]|锟斤拷|ï¿½", re.I)
_MESSAGE = re.compile(
    r"暂无歌词|暂无可用歌词|纯音乐[，, ]*请欣赏|该歌曲.*无歌词|歌词下载|歌词搜索|"
    r"点击.*(?:查看|加载)歌词|歌词.*(?:客户端|专享)|lyrics (?:unavailable|not found)", re.I)
_TAG = re.compile(r"\[\s*([a-z_]{1,16})\s*:([^\]\r\n]*)\]\s*", re.I | re.ASCII)
_IGNORED = {"by", "au", "re", "ve", "id", "tool", "kana", "ver", "ml"}
_CLOCK = re.compile(r"([0-9]{1,5}):([0-5][0-9])(?:[.:]([0-9]{1,3}))?")
_STAMP = re.compile(r"\[" + _CLOCK.pattern + r"\]\s*")
_LANG = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,3}")
_LANG_ALIASES = {"chi": "zh", "zho": "zh", "jpn": "ja", "kor": "ko", "eng": "en",
                 "fra": "fr", "fre": "fr", "deu": "de", "ger": "de", "spa": "es",
                 "ita": "it", "por": "pt", "rus": "ru", "tha": "th", "vie": "vi",
                 "国语": "cmn", "普通话": "cmn", "粤语": "yue", "英语": "en",
                 "日语": "ja", "韩语": "ko"}
# Filenames need stricter checks than declared language tags. Accept common
# language/script/region suffixes without guessing that .mix or .new is a language.
_SIDECAR_CODES = set("""
    aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch
    co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga
    gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja
    jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv
    mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or
    os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr
    ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi
    vo wa wo xh yi yo za zh zu cmn yue wuu hak nan fil und
""".split())
_SIDECAR_SUFFIX = re.compile(
    r"([a-z]{2,3})(?:-(?:cmn|yue))?"
    r"(?:-(?:hans|hant|hani|latn|cyrl|arab|deva|jpan|kore|hang|hebr|thai|tibt|mong|grek))?"
    r"(?:-(?:[a-z]{2}|[0-9]{3}))?")
_USE_SUFFIX = re.compile(
    r"\((?:《[^《》()\r\n]{1,40}》电视剧主题曲(?:\s+and\s+片尾曲)?|"
    r"国庆(?:青春|公益)[\u3400-\u9fff]{0,4}主题曲)\)$")
_UNSAFE_SUFFIX = re.compile(r"[0-9]|年|版|翻|录|錄|改编|剪辑|特别|降|升|慢|快|"
                            r"重制|再制|声道|原唱|合唱|独唱|演出|舞台|限定|伴奏|说唱")
_ROLE = re.compile(
    r"^(词曲|作词|词|作曲|曲|编曲|编曲制作|制作人|制作统筹|音乐制作人|联合制作人|"
    r"录音|录音师|录音棚|录音室|配唱制作人|录音工程师|人声录音|和声|和声编写|"
    r"混音|混音师|混音室|混音工程师|母带|母带处理|母带工程师|吉他|电吉他|木吉他|"
    r"钢琴|贝斯|键盘|鼓|弦乐|弦乐编写|弦乐编曲|乐器|监制|总监制|出品人|出品|"
    r"大鼓|马头琴|和声设计|主唱录音师|主唱配唱制作人|主唱录音棚|童声/和声录音师|"
    r"乐器录音师|童声/乐器/和声录音棚|混音/母带|音乐制作公司|总出品|联合出品|"
    r"箱琴|琵琶|唢呐|笛箫|笛子|箫|音响总监|音乐混音|Program|合音编写|合音|乐队统筹|灯光设计|"
    r"音乐总监|音乐统筹|企划|统筹|策划|发行|音乐发行|版权|封面设计|封面|"
    r"producer|lyrics by|composed by|arranged by|mixed by|mastered by)"
    r"(?:\s+[a-z][a-z .&-]{0,30})?\s*:\s*"
    r"[\w\u3400-\u9fff][\w\u3400-\u9fff .·,、/&@+()'-]{0,71}$", re.I)


class _Reject(ValueError):
    """Messages are fixed reason codes only. Never include input values."""


def _label(text):
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKC", text).casefold()
    if _TRADITIONAL and re.search(r"[\u3400-\u9fff]", text):
        text = _TRADITIONAL.convert(text)
    return " ".join(text.split())


def _identity(key, value):
    value = _label(value)
    if key == "ar":
        # Preserve every performer and multiplicity. Never compare a substring,
        # a set with discarded duplicates, or just the first performer.
        names = [part.strip() for part in _CREDIT_SPLIT.split(value)]
        if any(not part for part in names):
            return (value,)
        return tuple(sorted(names))
    return value


def _usage_only(title, base):
    """Only an additional purpose credit on the LRC, never a version qualifier."""
    match = _USE_SUFFIX.search(title)
    if not match or title[:match.start()].rstrip() != base or _SPECIAL.search(title):
        return False
    return not _UNSAFE_SUFFIX.search(match[0])


def _opening_credits(rows):
    """Keep every unrecognised line, even inside a rapid credit burst."""
    run = []
    for index, (ms, body) in enumerate(rows):
        if ms is None or ms > 3000:
            break
        if not body:
            continue
        hit = _ROLE.fullmatch(unicodedata.normalize("NFKC", body))
        if hit:
            run.append((index, ms, hit[1].casefold()))
    if len(run) < 6 or len({role for _, _, role in run}) < 4:
        return rows, 0
    # Each omitted credit must occur in a window with at least six known
    # credits in two seconds. Only examine short windows, even for long tags.
    indices = set()
    for i in range(len(run) - 5):
        window = run[i:i + 6]
        if window[-1][1] - window[0][1] <= 2000 and len({p[2] for p in window}) >= 4:
            indices.update(p[0] for p in window)
    return [row for i, row in enumerate(rows) if i not in indices], len(indices)


def _language(value):
    if value is None or value == "":
        return "und"
    if not isinstance(value, str) or len(value) > 32:
        raise _Reject("bad_language")
    code = _label(value).replace("_", "-")
    code = _LANG_ALIASES.get(code, code)
    if not _LANG.fullmatch(code):
        raise _Reject("bad_language")
    base, sep, detail = code.partition("-")
    return _LANG_ALIASES.get(base, base) + sep + detail


def sidecar_language(audio_stem, leaf):
    """Match a single leaf in the same directory. Ownership is checked upstream."""
    if not all(isinstance(s, str) and s and "/" not in s and "\\" not in s
               for s in (audio_stem, leaf)):
        return None
    stem, name = (unicodedata.normalize("NFC", s.casefold()) for s in (audio_stem, leaf))
    if name == stem + ".lrc":
        return "und"
    if not name.startswith(stem + ".") or not name.endswith(".lrc"):
        return None
    suffix = name[len(stem)+1:-4].replace("_", "-")
    match = _SIDECAR_SUFFIX.fullmatch(suffix)
    if not match or _LANG_ALIASES.get(match[1], match[1]) not in _SIDECAR_CODES:
        return None
    return _language(suffix)


def _compatible(a, b):
    """A bare language is compatible with its regional subtag, not another dialect."""
    def parts(code):
        if code in ("zh-yue", "zh-cmn") or code.startswith(("zh-yue-", "zh-cmn-")):
            code = code[3:]
        base, _, detail = code.partition("-")
        return base, detail
    first, x = parts(a)
    second, y = parts(b)
    if first != second and {first, second} != {"zh", "cmn"}:
        return False
    return not x or not y or x == y


def _merge_language(a, b):
    if a == "und":
        return b
    if b == "und":
        return a
    if not _compatible(a, b):
        raise _Reject("language_conflict")
    return b if "-" in b and "-" not in a else a


def _clock(m):
    return (int(m[1]) * 60 + int(m[2])) * 1000 + int((m[3] or "").ljust(3, "0"))


def _size_ok(text):
    return len(text) <= _SIZE and text.count("\n") <= _COUNT and text.count("\r") <= _COUNT


def _tags(line):
    pos = 0
    for _ in range(32):
        tag = _TAG.match(line, pos)
        if not tag:
            return
        pos = tag.end()
        yield tag[1].lower(), tag[2].strip(), pos
    if _TAG.match(line, pos):
        raise _Reject("header_limit")


def _timed_credit(value, expected):
    parts = re.split(r"\s+[-–—－]\s+", value.strip())
    return len(parts)==2 and all(parts) and any(
        _identity("ti",t)==expected["ti"] and _identity("ar",a)==expected["ar"]
        for t,a in (parts,parts[::-1]))


def _decode(raw, expected):
    if not isinstance(raw, (str, bytes)) or len(raw) > _SIZE:
        raise _Reject("invalid_source")
    if isinstance(raw, str):
        return raw.lstrip("\ufeff"), "unicode"
    for bom, codec in _BOMS:
        if raw.startswith(bom):
            try:
                return raw[len(bom):].decode(codec), codec
            except UnicodeError:
                raise _Reject("invalid_bom") from None
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeError:
        pass
    # No first-success fallback: independent, complete metadata must separate
    # different legacy decodings. The same Unicode result is one candidate.
    choices = {}
    for codec in ("gb18030", "big5", "shift_jis", "euc_kr"):
        try:
            text = raw.decode(codec)
        except UnicodeError:
            continue
        if _size_ok(text) and not _UNSAFE.search(text):
            choices.setdefault(text, codec)
    if not choices:
        raise _Reject("invalid_encoding")
    if len(choices) == 1:
        return next(iter(choices.items()))
    matches = []
    for text, codec in choices.items():
        evidence = []
        for row in text.splitlines():
            if len(row) > _LINE:
                raise _Reject("line_limit")
            for key, value, _ in _tags(row.strip()):
                if expected.get(key) and value:
                    if len(value) > 512:
                        raise _Reject("header_limit")
                    item = _identity(key, value)
                    evidence.append(item == expected[key] or
                                    key == "ti" and _usage_only(item, expected[key]))
        if not evidence:
            first = next((row.strip() for row in text.splitlines() if row.strip()), "")
            stamp = re.fullmatch(r"\[0+:0{1,2}(?:[.:]0{1,3})?\](.*)",first)
            if stamp and _timed_credit(stamp[1],expected):
                evidence.append(True)
        if evidence and all(evidence):
            matches.append((text, codec))
    if len(matches) != 1:
        raise _Reject("ambiguous_encoding")
    return matches[0]


def _read_lrc(raw, expected):
    text, encoding = _decode(raw, expected)
    if not _size_ok(text) or _UNSAFE.search(text):
        raise _Reject("unsafe_text")
    headers = {}
    rows = []
    offsets, lengths = set(), set()
    timing_issue = ""
    previous_first = -1
    expanded = 0
    for number, row in enumerate(text.splitlines(), 1):
        if number > _COUNT or len(row) > _LINE:
            raise _Reject("line_limit")
        line = row.strip()
        pos = 0
        for key, value, pos in _tags(line):
            if key in _IGNORED:
                # Treat ver/ml as opaque metadata only, never as lyrics, an
                # alternative identity or instructions to fetch another file.
                continue
            if key in ("ti", "ar", "al"):
                if not value:
                    continue
                if len(value) > 512:
                    raise _Reject("header_limit")
                v = _identity(key, value)
                if key == "ti" and v != expected[key] and _usage_only(v, expected[key]):
                    headers["usage_only"] = True
                    v = expected[key]
                if ((expected.get(key) and v != expected[key])
                        or key in headers and v != headers[key]):
                    raise _Reject("header_" + key)
                if key == "al" and not expected.get("al") and _SPECIAL.search(value):
                    raise _Reject("unverified_album_version")
                headers[key] = v
            elif key in ("lang", "la", "language"):
                if value:
                    lang = _language(value)
                    headers["lang"] = _merge_language(headers.get("lang", "und"), lang)
            elif key == "offset":
                if not re.fullmatch(r"[+-]?[0-9]{1,9}", value) or abs(int(value)) > 15000:
                    timing_issue = "invalid_offset"
                else:
                    offsets.add(int(value))
            elif key == "length":
                clock = _CLOCK.fullmatch(value)
                if not clock:
                    timing_issue = "invalid_length"
                else:
                    lengths.add(_clock(clock))
            else:
                raise _Reject("unknown_header")
        if pos == len(line):
            continue
        stamps = []
        while True:
            stamp = _STAMP.match(line, pos)
            if not stamp:
                break
            ms = _clock(stamp)
            if stamps and ms < stamps[-1]:
                timing_issue = "timestamp_order"
            stamps.append(ms)
            pos = stamp.end()
        body = line[pos:].strip()
        if (re.search(r"\[\s*(?:[+-]?[0-9]+\s*:|[a-z_]{1,16}\s*:)", body, re.I)
                or re.fullmatch(r"\[[^]]*\]", body)):
            raise _Reject("malformed_marker")
        if stamps:
            if stamps[0] < previous_first:
                timing_issue = "timestamp_order"
            previous_first = stamps[0]
        expanded += len(body) * max(1, len(stamps))
        if expanded > _SIZE or len(rows) + max(1, len(stamps)) > _COUNT:
            raise _Reject("expanded_limit")
        rows.extend((ms, body) for ms in (stamps or [None]))
    if headers.get("usage_only") and headers.get("ar") != expected["ar"]:
        raise _Reject("usage_requires_full_artist")
    if len(offsets) > 1:
        timing_issue = "offset_conflict"
    if len(lengths) > 1:
        timing_issue = "length_conflict"
    offset = next(iter(offsets)) if len(offsets) == 1 else 0
    if len(lengths) == 1:
        headers["length_ms"] = next(iter(lengths))
    # Advance once on import for positive file offset. Never apply personal
    # and device delays here, and never forward the same offset a second time.
    rows = [(ms - offset if ms is not None else None, s) for ms, s in rows]
    return rows, headers, timing_issue, encoding


def _read_sylt(source):
    # Frame counts must be converted by the stream-aware reader BEFORE entry.
    raw = source.get("raw")
    if not isinstance(raw, (list, tuple)) or len(raw) > _COUNT:
        raise _Reject("invalid_sylt")
    if source.get("content_type", 1) != 1:
        raise _Reject("not_lyrics")
    rows = []
    size = 0
    prev = -1
    issue = "" if source.get("unit", "ms") in ("ms", 2) else "unverified_unit"
    for pair in raw:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise _Reject("invalid_sylt")
        ms, body = pair
        if not isinstance(body, str) or len(body) > _LINE:
            raise _Reject("invalid_sylt")
        size += len(body)
        if size > _SIZE or _UNSAFE.search(body):
            raise _Reject("unsafe_text")
        if type(ms) is not int or not 0 <= ms <= 0xFFFFFFFF:
            issue = "invalid_timestamp"
            ms = 0
        if ms < prev:
            issue = "timestamp_order"
        prev = ms
        rows.append((ms, body.strip()))
    return rows, {}, issue, "unicode"


def _candidate(index, source, expected, duration_ms, options):
    kind = source.get("kind")
    if kind not in ("embedded", "lrc", "sylt"):
        raise _Reject("source_type")
    for key in ("version_id", "recording_id"):
        if options.get(key) is not None and source.get(key) != options[key]:
            raise _Reject("version_mismatch")
    if source.get("version_verified") is False or source.get("unique") is False:
        raise _Reject("ambiguous_origin")
    if kind == "sylt":
        rows, headers, issue, encoding = _read_sylt(source)
    else:
        rows, headers, issue, encoding = _read_lrc(source.get("raw"), expected)
    lang = _merge_language(_language(source.get("lang")), headers.get("lang", "und"))
    if not any(s for _, s in rows):
        return None
    if (kind == "lrc" and _SPECIAL.search(expected["ti"])
            and not headers.get("ti") and source.get("version_verified") is not True):
        raise _Reject("unverified_version")
    if kind == "lrc" and encoding in ("gb18030", "big5", "shift_jis", "euc_kr"):
        if not (headers.get("ti") and headers.get("ar")) and source.get("version_verified") is not True:
            # Some local LRC producers put the exact artist and title at 00:00.
            # Both must agree, including all artists; never accept a substring.
            ms, opening = next(((ms, s) for ms, s in rows if s), (None, ""))
            if ms is None or not 0 <= ms <= 2000 or not _timed_credit(opening,expected):
                raise _Reject("legacy_credits_missing")
    # Invalid clocks, offsets and duration mismatches cannot be silently
    # published as plain text, nor supply the text for another candidate.
    if issue:
        raise _Reject(issue)
    if "length_ms" in headers and duration_ms and abs(headers["length_ms"] - duration_ms) > 3000:
        raise _Reject("length_discrepancy")
    if not duration_ms:
        issue = issue or "unknown_duration"
    if (source.get("timeline_ok", True) is not True or
            options.get("timeline_revision") is not None and
            source.get("timeline_revision") != options["timeline_revision"]):
        raise _Reject("timeline_unverified")
    if options.get("allow_sync", True) is not True:
        issue = issue or "sync_disabled"
    skipped = 0
    timed = any(ms is not None for ms, _ in rows)
    if timed:
        if any(ms is None and s for ms, s in rows):
            raise _Reject("mixed_format")
        rows = [(ms, unicodedata.normalize("NFC", s)) for ms, s in rows
                if ms is not None and not (ms < 0 and not s)]
        if any(ms < 0 or duration_ms and (ms > duration_ms or ms == duration_ms and s)
               for ms, s in rows):
            raise _Reject("out_of_bounds")
        # Same clock + same text only. Translations at a shared clock and
        # repeated performances at later clocks remain distinct, in file order.
        rows = sorted(dict.fromkeys(rows), key=lambda pair: pair[0])
        if kind != "sylt" and not issue:
            rows, skipped = _opening_credits(rows)
    body = tuple(unicodedata.normalize("NFC", s) for _, s in rows if s)
    if not any(c.isalnum() for s in body for c in s):
        raise _Reject("no_usable_text")
    if any(_MESSAGE.search(s) for s in body):
        raise _Reject("placeholder_text")
    if any(_bad_line(s.replace("\t", " ")) for s in body):
        raise _Reject("garbled_text")
    if len(body) == 1 and len(body[0]) < 64 and source.get("verified_text") is not True:
        raise _Reject("single_short_line")
    times = tuple(ms for ms, s in rows if s and ms is not None)
    if len(set(times)) < 2:
        issue = issue or ("insufficient_points" if times else "plain_text")
    return dict(index=index, lang=lang, kind=kind, encoding=encoding, body=body,
                skipped=skipped, usage_only=headers.get("usage_only", False),
                axis=() if issue else times, reason=issue, locked=source.get("locked") is True,
                priority=0 if kind != "lrc" else 1 if lang != "und" else 2)


def _empty(reason, status="review"):
    return dict(status=status, reason=reason, lines=[], lang="und", source_index=None,
                timing_index=None, offset_ms=0)


def resolve(title, artist, duration, sources, **kwargs):
    """Resolve approved local sources without changing the library.

    duration is seconds. Sources use kind=lrc/embedded (raw bytes or str)
    or kind=sylt (raw pairs of milliseconds and text). lang defaults to und.
    An optional explicit version_id/recording_id must match every selected
    source. A mismatched timeline_revision is rejected. track_language selects
    among local variants. scope defaults to original; lang selects a translation.
    A locked source controls both text and timing in this local resolver.
    'synced' carries start_ms (file offset already applied), 'static' uses
    start_ms=None, 'none' and 'review' intentionally return no lines.
    """
    if not isinstance(sources, (list, tuple)) or len(sources) > 32:
        return _empty("source_limit")
    if not sources:
        return _empty("no_sources", "none")
    album = kwargs.get("album") or ""
    if not all(isinstance(x, str) and len(x) <= 512 for x in (title, artist, album)):
        return _empty("invalid_identity")
    if screen(dict(title=title, artist=artist)):
        return _empty("invalid_identity")
    expected = {"ti": _identity("ti", title), "ar": _identity("ar", artist),
                "al": _identity("al", album)}
    duration_ms = (round(duration * 1000) if type(duration) in (int, float)
                   and 0 < duration < 10**7 and math.isfinite(duration) else None)
    scope = kwargs.get("scope", "original")
    try:
        lang = _language(kwargs.get("lang"))
        track = _language(kwargs.get("track_language")) if scope == "original" else "und"
        if track == "mul":
            track = "und"
    except _Reject as ex:
        return _empty(str(ex))
    if scope not in ("original", "translation") or scope == "translation" and lang == "und":
        return _empty("invalid_scope")
    issues, candidates = [], []
    for i, source in enumerate(sources):
        if not isinstance(source, dict):
            return _empty("invalid_source")
        if source.get("scope", "original") != scope:
            continue
        try:
            entry = _candidate(i, source, expected, duration_ms, kwargs)
            if entry and lang != "und" and entry["lang"] != lang:
                continue
            if entry and track != "und" and entry["lang"] != "und" and not _compatible(track, entry["lang"]):
                raise _Reject("language_conflict")
        except _Reject as ex:
            if source.get("locked") is True:
                return _empty("locked_source_unusable")
            issues.append(str(ex))
            continue
        if entry:
            candidates.append(entry)
        elif source.get("locked") is True:
            return _empty("locked_source_unusable")
    if not candidates:
        return _empty(issues[0]) if issues else _empty("no_body", "none")
    active = [c for c in candidates if c["locked"]] or candidates
    for key in ("version_id", "recording_id", "timeline_revision"):
        first = sources[active[0]["index"]].get(key)
        if any(sources[c["index"]].get(key) != first for c in active):
            return _empty("version_mismatch")
    known = {c["lang"] for c in active} - {"und"}
    if any(not _compatible(a, b) for a in known for b in known):
        return _empty("language_ambiguous")
    text = min(active, key=lambda c: c["priority"])
    if any(c["body"] != text["body"] for c in active):
        return _empty("body_conflict")
    timed = [c for c in active if c["axis"]]
    if len({c["axis"] for c in timed}) > 1:
        return _empty("axis_conflict")
    elif timed:
        timing, reason = min(timed, key=lambda c: c["priority"]), "timing_checked"
    else:
        timing, reason = None, text["reason"]
    lines = [dict(start_ms=timing["axis"][i] if timing else None, text=s)
             for i, s in enumerate(text["body"])]
    return dict(status="synced" if timing else "static", reason=reason, lines=lines,
                lang=max(sorted(known), key=len, default="und"), kind=text["kind"], encoding=text["encoding"],
                source_index=text["index"], timing_index=timing["index"] if timing else None,
                offset_ms=0, rejected=len(issues), usage_only=text["usage_only"],
                opening_credits_skipped=text["skipped"])
