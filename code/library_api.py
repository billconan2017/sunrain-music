# SPDX-License-Identifier: GPL-3.0-only
"""One read model for the frozen Web library, its facets and playback queues.

Only examined rows participate. Global counts are maintained by reindex;
combined filters use per-snapshot posting lists with the same semantics.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import random
import re
import time
import unicodedata

from aiohttp import web
from artist_identity import credits, initial, is_placeholder


UNKNOWN = '__unknown__'
SCENES = {'daily': '日常听歌', 'car': '车载', 'instrumental': '轻音乐 / 纯音乐', 'youth': '青春校园'}
SCENES.update(red='经典红歌', military='军旅歌曲', running='跑步健身', synced='同步歌词',
              featured='封面与歌词', short='短曲', recent='新歌 / 新入库',
              classic='经典老歌', pop='流行精选', era70='70 年代', era80='80 年代',
              era90='90 年代', era00='00 年代', hokkien='闽南语', acg='ACG / 游戏原声',
              soundtrack='影视原声', kids='儿歌童谣', folk='民乐 / 古风',
              dance='电子 / DJ')
# 歌名与歌手驱动的细分频道（分类越细越好，全部由歌曲信息推断，不改动任何文件）
SCENES.update(era10='10 年代', era20='20 年代',
              love='情歌', sad='伤感 / 失恋', farewell='离别 / 送别',
              homesick='思乡 / 乡愁', family='亲情 / 父母', friendship='友情 / 兄弟',
              inspirational='励志 / 奋斗', memory='怀旧 / 回忆',
              rock='摇滚', folkpop='民谣', rap='说唱 / 嘻哈', opera='戏曲 / 戏腔',
              festival='节日 / 喜庆', square='广场舞', sleep='助眠 / 放松',
              study='学习 / 专注', jazz='爵士 / 蓝调',
              hktw='港台金曲', post90='90 后回忆', network='网络歌手',
              male='男声', female='女声', duet='合唱 / 对唱', anime='动漫歌曲')
GENERIC_CREDITS = frozenset('群星 华语群星 华人群星 众歌手 合辑 佚名 不详 未知 未知艺人 匿名 纯音乐 合唱 网络歌手 儿歌 军歌 军旅歌曲 军歌嘹亮 经典老歌 革命歌曲 总政战斗精神队列歌曲 中国 中华 unknown'.split())


def artist_visible(name):
    n = norm(name)
    return bool(n and not is_placeholder(name) and n not in GENERIC_CREDITS and n != 'various artists'
                and not re.fullmatch(r'[0-9]{1,3}\s*bpm', n))
LYRICS = {'synced': '同步歌词', 'static': '静态歌词', 'none': '暂无歌词',
          'review': '待核对', 'candidate': '候选歌词'}
LANGUAGES = {'zh': '中文', 'cmn': '普通话', 'yue': '粤语', 'ja': '日语', 'ko': '韩语',
             'en': '英语', 'fr': '法语', 'de': '德语', 'es': '西班牙语', 'zxx': '无语言内容'}
LANG_CODES = {'zh': 'zh', 'zho': 'zh', 'chi': 'zh', '中文': 'zh', '国语': 'cmn',
              '普通话': 'cmn', '粤语': 'yue', 'jpn': 'ja', '日语': 'ja', 'kor': 'ko',
              '韩语': 'ko', 'eng': 'en', '英语': 'en', '无语言内容': 'zxx',
              'fra': 'fr', 'deu': 'de', 'spa': 'es', 'und': '', 'unknown': ''}
FACETS = ('source', 'form', 'version', 'lang', 'decade', 'genre', 'tag', 'filter', 'scene')
SORTS = {'default', 'title', 'artist', 'album', 'year', 'duration', 'name', 'count', 'popular'}
PARAMS = set(FACETS) | {'compact','artist_type','mv_lang','ids','tab', 'q', 'artist', 'album', 'year_from', 'year_to', 'sort',
                        'order', 'favorite', 'page', 'limit', 'id', 'work_id', 'initial'}
ID = re.compile('[a-f0-9]{24}')
# No paths, internal processing logs, audit details, or raw scanner output.
DISPLAY = ('title', 'artist', 'album', 'albumArtist', 'album_source', 'year', 'year_span',
           'year_source', 'language',
           'duration', 'tags', 'format', 'version', 'artist_role', 'composer', 'composer_name',
           'bitrate', 'channels', 'sample_rate', 'bit_depth', 'lyric_revision', 'cover_source',
           'lyric_source', 'candidate_status', 'candidate_revision', 'candidate_provider',
           'bitrate_kbps', 'bitrate_estimated', 'topic', 'short_flag', 'inferred')
VERSIONS = ('常规版本', '伴奏', '翻唱', '现场', 'DJ 混音', '合唱', '器乐')
ROLE_LABELS = {'个人': '歌手', '团体': '团体', '作曲': '作曲', '演奏': '演奏'}


def norm(text):
    return ' '.join(unicodedata.normalize('NFKC', str(text)).casefold().split())


def lang_code(text):
    code = norm(text)
    return LANG_CODES.get(code, code)


def number(text, low, high):
    if not re.fullmatch('[0-9]{1,7}', text) or not low <= int(text) <= high:
        raise web.HTTPBadRequest()
    return int(text)


def scenes(form, tags, year, kind):
    if kind != 'audio' or form in ('伴奏', '非音乐音频', '待判定'):
        return ()
    result = []
    if form == '单曲' and not {'DJ', '车载', '变速变调', '伴奏'}.intersection(tags):
        result.append('daily')
    if form == '连续串烧' or {'车载', 'DJ'}.intersection(tags):
        result.append('car')
    if '纯音乐' in tags:
        result.append('instrumental')
    if 1990 <= year <= 2019 and {'校园', '青春', '青春回忆', '90 后青春'}.intersection(tags):
        result.append('youth')
    return tuple(result)


INSTRUMENTAL_RE = re.compile(
    r'(纯音乐|轻音乐|器乐|演奏版?|伴奏|背景音乐|bgm|instrumental|karaoke|钢琴(?:曲|独奏)?|'
    r'吉他(?:曲|独奏)?|古筝|二胡|琵琶|笛子?独奏|交响乐)', re.I)
SCENE_KEYWORDS = (
    ('running', ('跑步', '健身', '运动', '慢跑', '马拉松', 'workout', 'running', 'gym')),
    ('military', ('军歌', '军旅', '军人', '军营', '队列歌曲', '军号', '当兵', '士兵')),
    ('red', ('红歌', '红色经典', '革命歌曲', '建党', '建军', '爱国歌曲', '毛主席')),
    ('dance', ('dj', '车载', '舞曲', '电音', '电子音乐', '慢摇', '蹦迪', 'remix')),
    ('soundtrack', ('影视原声', '电影原声', '电视剧原声', '原声大碟', 'ost', '主题曲', '片尾曲', '插曲')),
    ('kids', ('儿歌', '儿童歌曲', '童谣', '少儿歌曲')),
    ('folk', ('民乐', '民歌', '古风', '古筝', '二胡', '琵琶', '唢呐', '笛子')),
    ('pop', ('华语流行', '欧美流行', '流行音乐', '流行金曲')),
    ('youth', ('90后', '80后', '00后', '青春回忆', '校园民谣')),
    # 主题维度：从歌名/专辑/歌词主题词推断
    ('love', ('情歌', '爱你', '喜欢你', '爱上', '心动', '表白', '甜蜜', 'honey', 'love song',
              '恋爱', '初恋', '暗恋', '心动时刻')),
    ('sad', ('伤感', '失恋', '伤心', '心碎', '泪', '分手', '孤单', '寂寞', '遗憾', '别说',
             '不值得', '痛', '哭', '离别以后', 'sad')),
    ('farewell', ('离别', '送别', '再见', '祝你一路顺风', '车站', '离别歌', 'farewell', 'goodbye')),
    ('homesick', ('思乡', '乡愁', '故乡', '回家', '老家', '归途', '月是故乡', '想家', '回乡')),
    ('family', ('父亲', '母亲', '爸妈', '爸爸妈妈', '爹娘', '妈妈', '爸爸', '亲情', '感恩的心',
                '母亲节', '父亲节', '爷爷奶奶', '外婆', '姥姥')),
    ('friendship', ('朋友', '兄弟', '闺蜜', '友情', '干杯', '同窗', '同桌的你', '老友')),
    ('inspirational', ('励志', '奋斗', '加油', '梦想', '坚持', '勇敢', '不放弃', '超越',
                       '相信自己', '向前', '光芒', '飞翔', '怒放的生命', '海阔天空', '追梦')),
    ('memory', ('怀旧', '回忆', '往事', '旧梦', '当年', '老照片', '从前', '时光', '岁月',
                '记忆', '青春纪念册')),
    ('rock', ('摇滚', 'rock', '乐队', '重金属', '朋克', 'metal', 'punk')),
    ('folkpop', ('民谣', '吉他弹唱', '校园民谣', 'folk', '赵雷', '宋冬野', '房东的猫')),
    ('rap', ('说唱', '嘻哈', 'rap', 'hiphop', 'hip-hop', 'freestyle', 'flow')),
    ('opera', ('戏曲', '京剧', '越剧', '黄梅戏', '豫剧', '评剧', '川剧', '昆曲', '戏腔', '秦腔')),
    ('festival', ('春节', '新年', '过年', '恭喜发财', '拜年', '中秋', '元宵', '端午', '圣诞',
                  'christmas', '贺岁', '喜庆', '喜洋洋', '好运来')),
    ('square', ('广场舞', '舞曲版', '健身操', '交谊舞', '三步踩', '恰恰', '迪斯科')),
    ('sleep', ('助眠', '催眠', '睡眠', '安眠', '放松', '冥想', '白噪音', '瑜伽', 'spa', 'relax')),
    ('study', ('专注', '学习', '读书', '自习', '书房', '工作背景', 'focus', 'study')),
    ('jazz', ('爵士', 'jazz', '蓝调', 'blues', 'bossa', 'swing', 'ragtime')),
    ('duet', ('对唱', '合唱', 'duet', 'feat.', 'ft.')),
)
# 歌手群体：港台、90 后回忆、网络歌手，全部按歌手名判断
ARTIST_RULES = (
    ('hktw', re.compile(r'张学友|刘德华|郭富城|黎明|张国荣|谭咏麟|梅艳芳|陈慧娴|叶倩文|林忆莲|'
                        r'王菲|郑秀文|陈奕迅|容祖儿|杨千嬅|谢霆锋|张敬轩|李克勤|黄耀明|Beyond|'
                        r'达明一派|草蜢|郑中基|许志安|苏永康|古巨基|Twins|周慧敏|关淑怡|彭羚|'
                        r'罗文|甄妮|徐小凤|汪明荃|陈百强|黄家驹|林忆莲|陈奕迅', re.I)),
    ('post90', re.compile(r'周杰伦|林俊杰|孙燕姿|蔡依林|潘玮柏|S\.?H\.?E|飞儿乐团|F\.?I\.?R|信乐团|'
                          r'范玮琪|梁静茹|萧亚轩|王心凌|张韶涵|杨丞琳|周传雄|许绍洋|5566|南拳妈妈|'
                          r'光良|品冠|戴佩妮|张智成|许慧欣|Tank|张栋梁|黄义达', re.I)),
    ('network', re.compile(r'许嵩|汪苏泷|徐良|本兮|单色凌|阿悄|回音哥|小贱|乔洋|渔圈|本兮|'
                           r'网络歌手|mc\s*[a-z]+', re.I)),
    ('taiwan', re.compile(r'张惠妹|费玉清|邓丽君|罗大佑|李宗盛|齐秦|童安格|庾澄庆|伍佰|张雨生|'
                          r'黄品源|任贤齐|动力火车|信乐团|五月天|苏打绿|田馥甄|hebe', re.I)),
    ('mainland', re.compile(r'那英|孙楠|毛阿敏|刘欢|韩红|汪峰|许巍|朴树|李健|赵雷|毛不易|薛之谦|'
                            r'张杰|李荣浩|华晨宇|周深|张碧晨|邓紫棋|杨坤|刀郎|凤凰传奇|龚琳娜|'
                            r'腾格尔|乌兰图雅', re.I)),
)

# Directory names are stronger collection evidence than individual song/album
# text. Keep these patterns narrow: Japanese/Korean *pressing editions* such as
# “日本版”“韩国银圈” must not become language/region channels.
PATH_RULES = (
    ('era70', re.compile(r'(?:^|[^0-9])70\s*年代|1970s', re.I)),
    ('era80', re.compile(r'(?:^|[^0-9])80\s*年代|1980s')),
    ('era90', re.compile(r'(?:^|[^0-9])90\s*年代|1990s')),
    ('era00', re.compile(r'(?:^|[^0-9])00\s*年代|2000s')),
    ('classic', re.compile(r'经典老歌|老歌精选|老歌合辑|怀旧经典|70\s*年代|80\s*年代|90\s*年代|00\s*年代')),
    ('running', re.compile(r'健身跑步|跑步健身|跑步专属|高速燃脂|增肌减脂|健身房|慢跑|马拉松|007[._\s-]*健身')),
    ('instrumental', re.compile(r'钢琴\s*古筝\s*纯音乐|纯音乐|轻音乐|器乐演奏|班得瑞|钢琴演奏|古筝|二胡|交响乐')),
    ('dance', re.compile(r'车载\s*dj|dj系列|老歌dj|新歌dj|电音系列|电子音乐|慢摇|夜店舞曲|remix', re.I)),
    ('soundtrack', re.compile(r'影视\s*游戏原声|影视原声|电影原声|电视剧原声|游戏原声带|原声大碟|\bost\b')),
    ('acg', re.compile(r'\bacg\b|动漫音乐|动画原声|游戏原声|游戏配乐|游戏原声带', re.I)),
    ('kids', re.compile(r'儿歌|儿童歌曲|童谣|少儿歌曲|宝宝儿歌')),
    ('folk', re.compile(r'古风系列|民谣|民歌|民乐|闽南歌曲|古筝|二胡|琵琶|唢呐')),
    ('hokkien', re.compile(r'闽南(?:语|歌曲|金曲)?|台语')),
    ('military', re.compile(r'军歌系列|军旅|军人|军营|队列歌曲|军号')),
    ('red', re.compile(r'红歌系列|经典红歌|红色经典|革命歌曲|爱国歌曲|建党|建军')),
    ('recent', re.compile(r'带歌词新歌|202[4-6]\s*更新|新歌速递')),
    ('pop', re.compile(r'华语流行|欧美流行|流行精选|流行金曲|流行音乐')),
    ('youth', re.compile(r'90\s*后|80\s*后|00\s*后|青春|校园民谣')),
)


def path_scenes(path):
    text = str(path or '').replace('\\', '/')
    if not text:
        return ()
    return tuple(key for key, rx in PATH_RULES if rx.search(text))


def infer_scenes(form, tags, year, kind, meta=None, path=''):
    """Build coarse browsable channels from tags, metadata and archive paths.

    Paths are used as classification evidence only; they are never returned by
    the public API and do not rename or move files.
    """
    result = list(scenes(form, tags, year, kind))
    if kind != 'audio':
        return tuple(dict.fromkeys(result))
    meta = meta or {}
    tag_text = ' '.join(tags)
    text = ' '.join([
        str(path or ''), str(meta.get('title') or ''), str(meta.get('album') or ''),
        str(meta.get('artist') or ''), str(meta.get('genre') or ''), tag_text,
        ' '.join(str(x) for x in (meta.get('tags') or [])),
    ])
    low = text.lower()

    explicit_instrumental = (
        '纯音乐' in tags or '轻音乐' in tags or '器乐' in tags or form == '伴奏'
        or '纯音乐' in str(meta.get('genre') or '') or '轻音乐' in str(meta.get('genre') or '')
        or bool(INSTRUMENTAL_RE.search(text))
    )
    if explicit_instrumental:
        result.append('instrumental')

    for scene, words in SCENE_KEYWORDS:
        if any(word.lower() in low for word in words):
            result.append(scene)

    # 歌手群体（港台/台湾/内地/90 后回忆/网络歌手）
    artist_text = str(meta.get('artist') or '') + ' ' + str(meta.get('albumArtist') or '')
    for scene, rx in ARTIST_RULES:
        if rx.search(artist_text):
            result.append(scene)

    # 年代：标签年份优先，其次目录名（era70…era20）
    try:
        year_value = int(meta.get('year') or 0)
    except (TypeError, ValueError):
        year_value = 0
    if 1970 <= year_value <= 2029:
        decade = (year_value // 10) * 10
        key = {1970: 'era70', 1980: 'era80', 1990: 'era90',
               2000: 'era00', 2010: 'era10', 2020: 'era20'}.get(decade)
        if key:
            result.append(key)

    # Folder/collection names win for decade and archive-series channels.
    result.extend(path_scenes(path))

    if meta.get('topic_key') in ('red', 'military', 'running'):
        result.append(meta['topic_key'])
    return tuple(dict.fromkeys(result))


def is_instrumental_track(meta, path=''):
    """Strong enough signal to avoid searching for sung lyrics."""
    tags = set(meta.get('tags') or ())
    if tags & {'纯音乐', '轻音乐', '器乐', '伴奏'} or meta.get('form') == '伴奏':
        return True
    if '纯音乐' in str(meta.get('genre') or '') or '轻音乐' in str(meta.get('genre') or ''):
        return True
    text = ' '.join([str(path or ''), str(meta.get('title') or ''),
                     str(meta.get('album') or ''), str(meta.get('genre') or '')])
    # Do not classify a normal song merely because its artist plays an instrument;
    # title/album/path hints are stronger than performer credits.
    return bool(re.search(
        r'(纯音乐|轻音乐|器乐|伴奏|背景音乐|\bbgm\b|instrumental|karaoke|'
        r'古筝|二胡|琵琶|笛子独奏|钢琴独奏|吉他独奏|交响乐)', text, re.I))


def genre_is_suspect(value, meta):
    # Legacy ID3v1 zero and export codes are pervasive in this particular
    # snapshot. A human confirmation takes precedence over this warning.
    return ('genre' not in (meta.get('locks') or ()) and
            (norm(value) == 'blues' or bool(re.fullmatch(r'[0-9]+(?:[_-][0-9]+)*', value))))


def version_key(t, meta, lang):
    """A pair of keys: immutable display identity and a *comparison* bucket.

    Untagged songs with matching complete credits can be compared, never
    silently coalesced. Only an explicit work reference plus language and
    unabridged performer identity can put two editions in a confirmed work.
    """
    title, credit = norm(t['title']), norm(t['artist'])
    key = t['id']
    if (t['kind'] != 'audio' or t['form'] != '单曲' or t['review'] or not title
            or not credit or credit in {'群星', '华语群星', 'various artists', '未知艺人'}):
        return key, key, False
    reference = meta.get('work_id')
    verified = bool(lang and isinstance(reference, str) and reference.strip())
    parts = ('verified', reference, credit, lang) if verified else ('candidate', title, credit, lang)
    bucket = sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]
    return bucket if verified else key, bucket, verified


@dataclass
class Entry:
    track: dict
    artists: tuple
    search: str
    year: int
    facets: dict
    bucket: str
    verified: bool


def entry(row):
    meta = json.loads(row['meta'])
    tab, key = row['tab'], row['id']
    if not ID.fullmatch(key) or meta.get('id') != key:
        return None
    if tab != 'review' and (meta.get('review') is not False or meta.get('kind') != tab):
        return None
    t = {k: meta[k] for k in DISPLAY if k in meta}
    for field in ('title', 'artist', 'album', 'language', 'year', 'format'):
        t[field] = str(t.get(field) or '').strip()
    year = int(t['year']) if re.fullmatch('[12][0-9]{3}', t['year']) else 0
    duration = t.get('duration')
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration < 0:
        t['duration'] = 0
    raw_genre = (meta.get('genre') or '').strip()
    uncertain = genre_is_suspect(raw_genre, meta)
    tags = tuple(dict.fromkeys(s.strip() for s in (t.get('tags') or ()) if isinstance(s, str) and s.strip()))
    path = row['path'] if 'path' in row.keys() else ''
    parts=path.split('/')
    t['source']=parts[1] if len(parts)>2 and parts[0] in ('音频','视频') else ''
    t['metadata_source']=meta.get('metadata_source','local')
    instrumental = is_instrumental_track(meta, path)
    t.update(id=key, version_id=key, form=row['form'], kind=meta.get('kind'), review=tab == 'review',
             genre='' if uncertain else raw_genre, genre_unverified=uncertain,
             lyric_status=row['lyric_status'], cover=bool(row['cover_key']), tags=list(tags),
             instrumental=instrumental)
    if tab == 'review':
        t['reason'] = meta.get('reason', '')
    lang = lang_code(t['language'])
    t['work_id'], bucket, verified = version_key(t, meta, lang)
    artists = tuple(name for _, name in credits(t['artist']))
    if not artists and t['artist'] and artist_visible(t['artist']):
        artists = (t['artist'],)
    lyric = (t['lyric_status'], 'candidate') if row['has_candidate'] else (t['lyric_status'],)
    scene = list(infer_scenes(t['form'], tags, year, t['kind'], meta, path))
    if t['kind']=='audio':
        if meta.get('short_flag'):
            scene.append('short')
        if meta.get('recent'):
            scene.append('recent')
        if t['lyric_status']=='synced':
            scene.append('synced')
            if t['cover']:
                scene.append('featured')
        scene = list(dict.fromkeys(scene))
    # A shelf label such as "1978-2000" belongs on several decade shelves at once.
    decades = tuple(str(d) for d in (meta.get('year_decades') or [])
                    if re.fullmatch('[12][0-9]{2}0', str(d)))
    if not decades:
        decades = (str(year // 10 * 10),) if year else (UNKNOWN,)
    values = dict(source=(t['source'] or UNKNOWN,),form=(t['form'],), lang=(lang or UNKNOWN,),
                  decade=decades,
                  genre=(t['genre'] or UNKNOWN,), tag=tags or (UNKNOWN,), filter=lyric,
                  version=tuple(dict.fromkeys(v for v in (t.get('version') or ['常规版本'])
                                              if v in VERSIONS)) or ('常规版本',),
                  scene=tuple(scene) or (UNKNOWN,))
    search = norm(' '.join([t[k] for k in ('title', 'artist', 'album', 'form', 'year', 'genre')]
                           + list(tags) + [str(t.get('composer') or ''),
                                           re.sub(r'[\\/_\-–—【】\[\]().]+', ' ', path)]))
    return Entry(t, artists, search, year, values, bucket, verified)


class Query:
    def __init__(self, req):
        q = req.query
        if set(q) - PARAMS or any(len(v) > (2500 if k=='ids' else 320) or '\0' in v for k,v in q.items()):
            raise web.HTTPBadRequest()
        for k in q:
            if len(q.getall(k)) > (24 if k in FACETS else 1):
                raise web.HTTPBadRequest()
        self.tab = q.get('tab', 'audio')
        self.mv_lang = q.get('mv_lang','')
        if self.mv_lang and (self.tab!='video' or self.mv_lang not in ('zh','en','other','unknown')):
            raise web.HTTPBadRequest()
        if self.tab == 'review' and not req.get('admin'):
            raise web.HTTPForbidden()
        self.q = norm(q.get('q', ''))
        self.initial = q.get('initial', '').upper()
        self.album = q.get('album', '')
        self.artist = q.get('artist', '')
        self.id, self.work = q.get('id', ''), q.get('work_id', '')
        self.sort = q.get('sort', 'default')
        self.order = q.get('order', '')
        self.favorite = q.get('favorite') == '1'
        self.page = number(q.get('page', '1'), 1, 1000000)
        self.limit = number(q.get('limit', '60'), 1, 100)
        self.start = (self.page - 1) * self.limit
        self.low = number(q['year_from'], 1000, 2999) if q.get('year_from') else 0
        self.high = number(q['year_to'], 1000, 2999) if q.get('year_to') else 2999
        self.year_filter = bool(q.get('year_from') or q.get('year_to'))
        if (self.tab not in ('audio', 'video', 'review') or len(self.q) > 180
                or self.sort not in SORTS or self.order not in ('', 'asc', 'desc')
                or self.low > self.high or q.get('favorite') not in (None, '', '0', '1')
                or (self.initial and not re.fullmatch('[A-Z#]', self.initial))
                or any(s and not ID.fullmatch(s) for s in (self.id, self.work))):
            raise web.HTTPBadRequest()
        self.filters = {}
        for k in FACETS:
            values = {x.strip() for x in q.getall(k, []) if x.strip()}
            if k == 'lang':
                values = {lang_code(x) or UNKNOWN for x in values}
            if k == 'filter' and values - set(LYRICS):
                raise web.HTTPBadRequest()
            if k == 'version' and values - set(VERSIONS):
                raise web.HTTPBadRequest()
            if k == 'scene' and values - set(SCENES) - {UNKNOWN}:
                raise web.HTTPBadRequest()
            if k == 'decade' and any(x != UNKNOWN and not re.fullmatch('[12][0-9]{2}0', x) for x in values):
                raise web.HTTPBadRequest()
            if values:
                self.filters[k] = values

    def includes(self, e, favorites, resource):
        t = e.track
        if self.favorite and t['id'] not in favorites:
            return False
        if self.q and resource != 'artists' and self.q not in e.search:
            return False
        if self.artist and self.artist != t['artist'] and self.artist not in e.artists:
            return False
        if self.album and self.album != (t['album'] or UNKNOWN):
            return False
        if self.year_filter and not self.low <= e.year <= self.high:
            return False
        if self.initial and not any(initial(a) == self.initial for a in e.artists):
            return False
        if self.id and resource != 'works' and self.id != t['id']:
            return False
        return not self.work or self.work == t['work_id']

    def page_of(self, rows):
        return rows[self.start:self.start+self.limit]


def facet_rows(name, counts):
    labels = {'lang': LANGUAGES, 'scene': SCENES, 'filter': LYRICS}.get(name, {})
    def label(key):
        if key == UNKNOWN:
            return '未核实' if name == 'genre' else '未知'
        if name == 'decade':
            return key + ' 年代'
        return labels.get(key, key)
    return [dict(value=k, label=label(k), count=counts[k])
            for k in sorted(counts, key=lambda x: (x == UNKNOWN, -counts[x], x))]


def groups(rows, query, resource):
    by_name = {}
    for e in rows:
        t = e.track
        for name in e.artists if resource == 'artists' else (t['album'],):
            if not name:
                continue
            if resource == 'artists':
                if not artist_visible(name):
                    continue
                if query.q and query.q not in norm(name):
                    continue
                if query.initial and initial(name) != query.initial:
                    continue
            item = by_name.setdefault(name, dict(name=name, count=0, initial=initial(name),
                                                 artist=name if resource == 'artists' else t['artist'],
                                                 role=(t.get('artist_role') or '个人') if resource == 'artists' else '',
                                                 cover_id=''))
            item['count'] += 1
            if resource == 'albums' and item['artist'] != t['artist']:
                item['artist'] = '群星'
            if resource == 'albums' and t.get('year'):
                item.setdefault('_years',set()).add(t['year'])
            if not item['cover_id'] and t['cover']:
                item['cover_id'] = t['id']
    if resource=='albums':
        for item in by_name.values():
            years = item.pop('_years', set())
            item['year'] = next(iter(years)) if len(years)==1 else ''
    result = sorted(by_name.values(), key=lambda x: (x['initial'] == '#', x['initial'], norm(x['name'])))
    if query.sort in ('default', 'count'):
        result.sort(key=lambda x: x['count'], reverse=query.order != 'asc')
    elif query.sort=='year' and resource=='albums':
        result.sort(key=lambda item: (not item['year'], int(item['year'] or 0) * (-1 if query.order=='desc' else 1)))
    elif query.order == 'desc':
        result.reverse()
    return result


class Catalog:
    def __init__(self, db):
        self.db = db
        self.revision = None

    def snapshot(self, tab):
        # total_changes covers this connection (including audit/undo), data_version
        # covers a different writer. The cache never contains per-user preferences.
        rev = (self.db.total_changes, self.db.execute('PRAGMA data_version').fetchone()[0])
        if rev != self.revision:
            self.tabs = {}
            self.postings = {}
            self.revision = rev
        if tab not in self.tabs:
            # Use precisely the same success / carrier checks as the stream
            # resolver. An unplayable record stays visible only to reviewers.
            if tab == 'review':
                sql = ('SELECT t.id,t.tab,t.meta,t.form,t.lyric_status,t.cover_key,t.has_candidate,'
                       "'' AS path FROM tracks t WHERE t.tab=? ")
            else:
                sql = ('SELECT t.id,t.tab,t.meta,t.form,t.lyric_status,t.cover_key,t.has_candidate,f.path '
                       'FROM tracks t JOIN files f ON f.id=t.id '
                       'AND f.stage=1 AND f.kind=t.tab WHERE t.tab=? ')
            sql += 'ORDER BY t.rowid'
            rows = [e for row in self.db.execute(sql, (tab,)) if (e := entry(row))]
            counts = Counter(e.bucket for e in rows)
            for e in rows:
                e.track.update(version_count=counts[e.bucket], versions_verified=e.verified)
            self.tabs[tab] = rows
        return self.tabs[tab]

    def facet_query(self, q, req):
        counts = {k: Counter() for k in FACETS}
        if not q.filters and self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='facet_count'").fetchone():
            for name,key,n in self.db.execute(
                    'SELECT axis,value,n FROM facet_count WHERE tab=? AND n>0',(q.tab,)):
                # Scene channels are inferred from paths and may gain new rules without
                # rebuilding the scanner's facet_count table. Always recompute this axis.
                if name != 'scene':
                    counts[name][key]=n
            total=sum(counts['form'].values())
            if q.tab == 'audio':
                for e in self.snapshot(q.tab):
                    counts['scene'].update(e.facets['scene'])
        else:
            rows=self.snapshot(q.tab)
            if q.tab not in self.postings:
                idx={k:defaultdict(set) for k in FACETS}
                for i,e in enumerate(rows):
                    for axis,keys in e.facets.items():
                        for key in keys:
                            idx[axis][key].add(i)
                self.postings[q.tab]=idx
            idx=self.postings[q.tab]
            active={k:set().union(*(idx[k].get(v,()) for v in wanted)) for k,wanted in q.filters.items()}
            all_rows=set(range(len(rows)))
            total=len(all_rows.intersection(*active.values()))
            for axis in FACETS:
                region=all_rows.intersection(*(s for k,s in active.items() if k!=axis))
                counts[axis].update({key:n for key,ids in idx[axis].items() if (n:=len(ids & region))})
        return dict(total=total, user=req['user'], page=q.page, limit=q.limit,
                    forms=sorted(counts['form']), scenes=dict(counts['scene']),
                    facets={k:facet_rows(k,counts[k]) for k in FACETS})

    def query(self, req, resource):
        q = Query(req)
        if q.tab == 'review' and resource not in ('tracks', 'facets'):
            raise web.HTTPForbidden()
        if resource not in ('artists', 'albums') and q.sort in ('name', 'count'):
            raise web.HTTPBadRequest()
        if resource=='facets' and not any((q.q,q.initial,q.album,q.artist,q.id,q.work,q.favorite,q.year_filter)):
            return self.facet_query(q,req)
        favorites = {x[0] for x in self.db.execute('SELECT id FROM favorites WHERE user=?', (req['user'],))}
        available = self.snapshot(q.tab)
        matches = []
        counts = {k: Counter() for k in FACETS}
        for e in available:
            if not q.includes(e, favorites, resource):
                continue
            # OR within a facet, AND across facets. When counting a facet, ignore
            # only its own selection so the next choice remains discoverable.
            missed = [k for k, wanted in q.filters.items() if wanted.isdisjoint(e.facets[k])]
            if resource == 'facets':
                if len(missed) <= 1:
                    for k in missed or FACETS:
                        counts[k].update(e.facets[k])
            elif not missed or missed == ['form']:
                counts['form'].update(e.facets['form'])
            if not missed:
                matches.append(e)
        response = dict(total=len(matches), user=req['user'], page=q.page, limit=q.limit,
                        forms=sorted(counts['form']))
        if resource == 'facets':
            response['scenes'] = dict(counts['scene'])
            response['facets'] = {k: facet_rows(k, counts[k]) for k in FACETS}
            return response
        if resource in ('artists', 'albums'):
            items = groups(matches, q, resource)
            response.update(total=len(items), **{resource: q.page_of(items)})
            return response

        if q.sort == 'default':
            if (q.order == 'desc') != (q.filters.get('scene') == {'recent'}):
                matches.reverse()
        elif q.sort == 'year':
            dated = sorted((e for e in matches if e.year), key=lambda e: e.year, reverse=q.order == 'desc')
            matches = dated + [e for e in matches if not e.year]
        else:
            matches.sort(key=lambda e: e.track['duration'] if q.sort == 'duration' else norm(e.track[q.sort]),
                         reverse=q.order == 'desc')

        def public(e):
            return dict(e.track, favorite=e.track['id'] in favorites)

        if resource == 'works':
            if q.id:
                selected = next((e for e in matches if e.track['id'] == q.id), None)
                if not selected:
                    raise web.HTTPNotFound()
                matches = [e for e in matches if e.bucket == selected.bucket]
                response.update(total=len(matches), work_id=selected.track['work_id'],
                                verified=selected.verified, tracks=[public(e) for e in matches])
            else:
                works = defaultdict(list)
                for e in matches:
                    works[e.track['work_id']].append(e)
                response.update(total=len(works), works=[dict(public(editions[0]), verified=editions[0].verified,
                                ids=[e.track['id'] for e in editions], count=len(editions))
                                for editions in q.page_of(list(works.values()))])
        elif resource == 'queue':
            response.update(ids=[e.track['id'] for e in matches], tracks=[public(e) for e in matches])
        else:
            response['tracks'] = [public(e) for e in q.page_of(matches)]
        return response


# ---- 0.9.0 分类浏览与歌手详情 ----
# 两个只读聚合接口，全部基于已有的 Catalog 快照，不新增表、不触发扫描。
EXPLORE_AXES = (('genre', '按风格'), ('decade', '按年代'), ('lang', '按语种'), ('scene', '按场景'))


def _public(track, favorites):
    return dict(track, favorite=track['id'] in favorites)


def artist_detail(catalog, req):
    name = (req.query.get('name') or '').strip()
    tab = req.query.get('tab', 'audio')
    if not name or len(name) > 120 or tab not in ('audio', 'video'):
        raise web.HTTPBadRequest()
    limit = number(req.query.get('limit', '60'), 1, 100)
    rows = [e for e in catalog.snapshot(tab) if name in e.artists]
    if not rows:
        raise web.HTTPNotFound()
    favorites = set()
    if req.get('user'):
        favorites = {x[0] for x in catalog.db.execute(
            'SELECT id FROM favorites WHERE user=?', (req['user'],))}
    albums, genres, decades, langs, roles = {}, Counter(), Counter(), Counter(), Counter()
    years, synced, covers, role = [], 0, 0, '个人'
    for e in rows:
        t = e.track
        if t['lyric_status'] == 'synced':
            synced += 1
        if t['cover']:
            covers += 1
        if e.year:
            years.append(e.year)
        for axis, counter in (('genre', genres), ('decade', decades), ('lang', langs)):
            for value in e.facets[axis]:
                counter[value] += 1
        roles[t.get('artist_role') or '个人'] += 1
        key = t['album'] or '未知专辑'
        item = albums.setdefault(key, dict(name=key, count=0, year=0, cover_id=''))
        item['count'] += 1
        if not item['year'] and e.year:
            item['year'] = e.year
        if not item['cover_id'] and t['cover']:
            item['cover_id'] = t['id']
    role = roles.most_common(1)[0][0]
    ordered = sorted(rows, key=lambda e: (not e.year, -e.year, norm(e.track['title']), e.track['id']))
    return dict(name=name, role=role, role_label=ROLE_LABELS.get(role, role),
                count=len(rows), album_count=len(albums), synced=synced, covers=covers,
                years=[min(years), max(years)] if years else [],
                genres=facet_rows('genre', genres), decades=facet_rows('decade', decades),
                langs=facet_rows('lang', langs),
                albums=sorted(albums.values(), key=lambda a: (not a['year'], -(a['year'] or 0), -a['count'], a['name'])),
                tracks=[_public(e.track, favorites) for e in ordered[:limit]],
                more=len(ordered) > limit)


def explore_board(catalog):
    rows = catalog.snapshot('audio')
    counters = {axis: Counter() for axis, _ in EXPLORE_AXES}
    cover = {axis: {} for axis, _ in EXPLORE_AXES}
    album_counts, artist_counts, album_cover, album_artist, album_year, artist_role = (
        Counter(), Counter(), {}, {}, {}, {})
    for e in rows:
        t = e.track
        for axis, _ in EXPLORE_AXES:
            for value in e.facets[axis]:
                counters[axis][value] += 1
                if t['cover']:
                    cover[axis].setdefault(value, t['id'])
        for name in e.artists:
            if not artist_visible(name):
                continue
            artist_counts[name] += 1
            artist_role.setdefault(name, t.get('artist_role') or '个人')
        album = t['album']
        if album:
            album_counts[album] += 1
            album_artist.setdefault(album, t['artist'])
            if t['cover']:
                album_cover.setdefault(album, t['id'])
            if e.year and not album_year.get(album):
                album_year[album] = e.year
    groups = []
    for axis, title in EXPLORE_AXES:
        items = facet_rows(axis, counters[axis])
        for item in items:
            item['cover_id'] = cover[axis].get(item['value'], '')
        if axis == 'decade':
            items.sort(key=lambda x: (x['value'] == UNKNOWN, x['value']))
        groups.append(dict(axis=axis, title=title, items=items))
    return dict(total=len(rows), groups=groups,
                albums=[dict(name=n, count=c, artist=album_artist.get(n, ''), year=album_year.get(n, 0),
                             cover_id=album_cover.get(n, ''))
                        for n, c in album_counts.most_common(12)],
                artists=[dict(name=n, count=c, role=artist_role.get(n, '个人'))
                         for n, c in artist_counts.most_common(12)])


# ---- 0.9.8 随享模式 / 统计 / 风格分类（对标 Fung-song Plus 的 enjoy、stats、categories）----
# 与它的随机抽样 + 打分不同，这里直接用已冻结的 Catalog 快照打分：不联网、不扫描、不建表。
def library_stats(catalog):
    rows = catalog.snapshot('audio')
    artists, albums = set(), set()
    synced = covers = 0
    seconds = 0
    for e in rows:
        t = e.track
        artists.update(e.artists)
        albums.add(t['album'] or '未知专辑')
        if t['lyric_status'] == 'synced':
            synced += 1
        if t['cover']:
            covers += 1
        if t['duration']:
            seconds += t['duration']
    return dict(total_songs=len(rows), total_artists=len(artists), total_albums=len(albums),
                synced_lyrics=synced, with_cover=covers, total_hours=round(seconds / 3600, 1))


def enjoy_queue(catalog, req):
    count = number(req.query.get('count', '36'), 1, 100)
    seed = (req.query.get('seed') or '').strip()[:64]
    exclude = {x for x in (req.query.get('exclude') or '').split(',') if x}
    genre = (req.query.get('genre') or '').strip()[:60]
    rnd = random.Random(seed or str(int(time.time() // 3600)))
    rows = catalog.snapshot('audio')
    pool = [e for e in rows if e.track['id'] not in exclude and e.track['kind'] == 'audio']
    if genre in ('__unknown__',):
        pool = [e for e in pool if UNKNOWN in e.facets['genre']]
    elif genre:
        pool = [e for e in pool if genre in e.facets['genre']]
    if not pool:
        return dict(items=[], total=0, seed=seed or 'hourly',
                    mode='genre' if genre else 'daily_mix', message='这个条件下暂时没有可推荐的歌')
    rnd.shuffle(pool)
    scored = []
    for e in pool[:max(count * 8, 80)]:
        t = e.track
        dur = t['duration'] or 0
        if dur and dur < 45:  # 片头曲、报幕、十几秒的片段不进随享
            continue
        score = rnd.random()
        if t['cover']:
            score += 0.18
        if t['artist'] and t['album']:
            score += 0.14
        if 120 <= dur <= 360:
            score += 0.2
        if t['genre']:
            score += 0.08
        if t['lyric_status'] == 'synced':
            score += 0.12  # 比它多一条：有同步歌词的优先，点开大屏就能跟着唱
        scored.append((score, t['id'], t))
    scored.sort(key=lambda x: (-x[0], x[1]))
    favorites = set()
    if req.get('user'):
        favorites = {x[0] for x in catalog.db.execute(
            'SELECT id FROM favorites WHERE user=?', (req['user'],))}
    items = [dict(t, favorite=t['id'] in favorites) for _, _, t in scored[:count]]
    return dict(items=items, total=len(items), seed=seed or 'hourly',
                mode='genre' if genre else 'daily_mix',
                message='已为你准备 %d 首随享歌曲' % len(items))


def genre_categories(catalog):
    rows = catalog.snapshot('audio')
    counts, albums = Counter(), defaultdict(set)
    for e in rows:
        for value in e.facets['genre']:
            counts[value] += 1
            albums[value].add(e.track['album'] or '未知专辑')
    out = [dict(value=k, label='未核实' if k == UNKNOWN else k, name=k,
                song_count=n, album_count=len(albums[k]))
           for k, n in counts.items() if n > 0]
    return sorted(out, key=lambda x: -x['song_count'])


def attach(app, db, guard=None):
    catalog = Catalog(db)

    def endpoint(resource):
        async def get(req):
            if guard is not None:
                guard()
            return web.json_response(catalog.query(req, resource))
        return get

    for resource in ('tracks', 'artists', 'albums', 'works', 'facets', 'queue'):
        app.router.add_get('/api/' + resource, endpoint(resource))

    def guarded(build):
        async def get(req):
            if guard is not None:
                guard()
            return web.json_response(build(req))
        return get

    app.router.add_get('/api/artist', guarded(lambda req: artist_detail(catalog, req)))
    app.router.add_get('/api/explore', guarded(lambda req: explore_board(catalog)))
    app.router.add_get('/api/stats', guarded(lambda req: library_stats(catalog)))
    app.router.add_get('/api/enjoy', guarded(lambda req: enjoy_queue(catalog, req)))
    app.router.add_get('/api/genres', guarded(lambda req: genre_categories(catalog)))
