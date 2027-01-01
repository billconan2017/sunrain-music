# SPDX-License-Identifier: GPL-3.0-only
"""Display and browse policy for listeners. Source metadata and files stay intact."""
from itertools import zip_longest
from pathlib import PurePosixPath
import re

# Editorial seeds, not a remote chart. Only exact local title/artist pairs can
# be featured. Alternate recordings remain accessible in the rest of the list.
_CLASSICS = """周杰伦|晴天|七里香|稻香
林俊杰|江南|一千年以后|她说
陈奕迅|十年|富士山下|K歌之王
王菲|红豆|我愿意|容易受伤的女人
吴克群|为你写诗|将军令|大舌头
张学友|吻别|一路上有你|她来听我的演唱会
五月天|倔强|温柔|突然好想你
孙燕姿|遇见|天黑黑|开始懂了
蔡依林|日不落|倒带|说爱你
王力宏|唯一|大城小爱|心中的日月
陶喆|普通朋友|爱很简单|小镇姑娘
梁静茹|勇气|可惜不是你|宁夏
张韶涵|隐形的翅膀|欧若拉|遗失的美好
S.H.E|Super Star|恋人未满|热带雨林
刘德华|忘情水|冰雨|练习
潘玮柏|反转地球|高手|路太弯
王心凌|爱你|睫毛弯弯|第一次爱的人
许嵩|有何不可|庐州月|断桥残雪
汪苏泷|不分手的恋爱|三国杀|小星星
张杰|明天过后|这，就是爱|最美的太阳
周笔畅|笔记|最美的期待|号码
张靓颖|画心|如果这就是爱情|终于等到你
李宇春|下个，路口，见|和你一样|蜀绣
薛之谦|演员|认真的雪|绅士
邓紫棋|泡沫|光年之外|来自天堂的魔鬼
杨丞琳|暧昧|雨爱|带我走
萧亚轩|最熟悉的陌生人|爱的主打歌|突然想起你
张惠妹|听海|我可以抱你吗|记得
刘若英|后来|成全|很爱很爱你
范玮琪|最初的梦想|一个像夏天一个像秋天|到不了
戴佩妮|怎样|你要的爱|街角的祝福
光良|童话|第一次|约定
品冠|我以为|门没锁|那些女孩教我的事
曹格|背叛|世界唯一的你|寂寞先生
林宥嘉|说谎|残酷月光|浪费
萧敬腾|王妃|收藏|原谅我
罗志祥|爱转角|灰色空间|精舞门
任贤齐|心太软|对面的女孩看过来|伤心太平洋
周华健|朋友|花心|让我欢喜让我忧
张信哲|爱如潮水|过火|信仰
伍佰|突然的自我|挪威的森林|Last Dance
飞儿乐团|我们的爱|Lydia|千年之恋
苏打绿|小情歌|无与伦比的美丽|我好想你
飞轮海|我有我的Young|夏雪|越来越爱
Beyond|海阔天空|光辉岁月|真的爱你
黎明|今夜你会不会来|我这样爱你|哪有一天不想你
郭富城|对你爱不完|我是不是该安静的走开|动起来
张国荣|追|当年情|风继续吹
梅艳芳|女人花|似是故人来|夕阳之歌
谢霆锋|因为爱所以爱|谢谢你的爱1999|黄种人
容祖儿|挥着翅膀的女孩|我的骄傲|心淡
杨千嬅|小城大事|少女的祈祷|可惜我是水瓶座
陈慧琳|记事本|花花宇宙|不如跳舞
陈小春|独家记忆|我爱的人|算你狠
古巨基|爱与诚|必杀技|劲歌金曲
Twins|下一站天后|恋爱大过天|莫斯科没有眼泪
刀郎|西海情歌|2002年的第一场雪|冲动的惩罚
莫文蔚|阴天|他不爱我|慢慢喜欢你
郑秀文|终身美丽|值得|眉飞色舞
朴树|平凡之路|那些花儿|生如夏花
许巍|蓝莲花|曾经的你|旅行
汪峰|春天里|北京北京|怒放的生命
孙楠|拯救|你快回来|不见不散
那英|征服|梦一场|默
韩红|天路|天亮了|美丽的神话
凤凰传奇|月亮之上|最炫民族风|荷塘月色
水木年华|一生有你|在他乡|完美世界
羽泉|最美|冷酷到底|深呼吸
胡彦斌|红颜|月光|男人KTV
邓丽君|月亮代表我的心|甜蜜蜜|小城故事
周深|大鱼|化身孤岛的鲸|愿得一心人
毛不易|消愁|像我这样的人|平凡的一天
李荣浩|年少有为|模特|老街
李宗盛|山丘|凡人歌|漂洋过海来看你
陈慧娴|千千阙歌|飘雪|人生何处不相逢
赵雷|成都|南方姑娘|我记得
庾澄庆|情非得已|让我一次爱个够|春泥
信乐团|海阔天空|死了都要爱|离歌
张震岳|再见|爱我别走|思念是一种病
张雨生|大海|我的未来不是梦|天天想你"""
_ALIASES = {
    'Beyond': ('BEYOND', 'beyond'), '邓紫棋': ('G.E.M.邓紫棋', 'G.E.M. 邓紫棋'),
    '伍佰': ('伍佰 & China Blue', '伍佰&China Blue'),
    '飞儿乐团': ('F.I.R.', 'F.I.R.飞儿乐团'), 'S.H.E': ('S.H.E.',),
}
_SEEDS = tuple(s.split('|') for s in _CLASSICS.splitlines())

# Only remove a track marker at the start. Never recursively consume the
# resulting text, which may itself begin with a year, a number or a time.
_NUMBER = re.compile(r"""(?ix)
    ^\s*(?:
        (?:track\s*|音轨\s*)?\d{1,3}\s*[.．、,，)）]\s*(?!\d)
      | (?:\[|【|[(（])\s*\d{1,3}\s*[\]】)）]\s*
      | (?:track|音轨)\s*\d{1,3}[\s._:：\-–—]+
      | \d{1,2}\s+[-–—]\s+
      | 0\d{1,2}[\s_\-–—]+
      | 0[1-9](?=[a-z\u3400-\u9fff])
      | [1-9]\d?(?:\s+|[-_])(?=[\u3400-\u9fff])
      | \d[-_](?=[A-Z][a-z]+(?:\s|$))
    )
""")
_UNITS = re.compile(r'^(岁|歲|年|月|天|日|点|點|时|時|分|秒|号|號|次|公里|个|個|只|種|种|度|首|周|倍|颗|顆|人行|人组|小時|小时)')
def _strip_number(raw):
    if not raw:return raw
    stripped=raw.lstrip()
    if not stripped.startswith(('(', '（', '[', '【','音轨','T','t')) and not stripped[:1].isdigit():
        return raw
    m=_NUMBER.match(raw)
    if not m:return raw
    title=raw[m.end():].strip()
    if (not title or not any(ch.isalpha() for ch in title) or title[0] in '（(['
            or (_UNITS.match(title) and not re.search(r'[.．、,，\]】)）]',m[0]))):
        return raw
    return title

_SPACE = re.compile(r'\s+')
_EDITION = re.compile(
    r'(?<=[^\W_])(?=[(（](?:[^()（）]{0,80}\b(?:remix|mix|version|edit|live|cover|'
    r'explicit|acoustic|instrumental|remaster(?:ed)?|bonus track|feat\.?|demo|ver\.?)\b'
    r'|[^()（）]{0,40}(?:现场版?|演唱会|伴奏|纯音乐|翻唱|混音|重制版|加速版|慢速版))'
    r'[^()（）]{0,60}[)）])', re.I)
_PREFIX = re.compile(r"^(?:\(bonus track\)\s*|[^\w]+)+",re.I)
_CORRECTIONS = {}

def display_title(raw):
    """Keep meaningful punctuation, real numbers, and distinct recording credits."""
    if not raw:return raw
    title=_strip_number(raw)
    if not title.isprintable() or '  ' in title or title!=title.strip():
        title=_SPACE.sub(' ',title).strip() or raw
    if '(' in title or '（' in title:
        title=_EDITION.sub(' ',title)
    return title

def search_alias(text):
    # A pasted display label must also match a compact, unedited catalog title.
    return re.sub(r'(?<=\w) (?=[(（])','',text)

def sort_title(title):
    shown=display_title(title) or ''
    return (_PREFIX.sub('',shown) or shown).casefold()

def recover_title(raw,artist,album,path):
    """Recover clipped tags only from a matching artist - song - artist - album stem."""
    if not (raw and artist and album and path and len(raw) in (29,30)):return
    stem=PurePosixPath(path).stem
    prefix=artist+' - '
    if not stem.startswith(prefix+raw):return
    name,sep,disc=stem[len(prefix):].rpartition(' - '+artist+' - ')
    if not (sep and disc and name and album.split('(')[0].split('（')[0].strip()==disc):return
    if (raw.startswith(name+' - ') or (name.startswith(raw) and raw.count('(')>raw.count(')')
                                        and name.count('(')==name.count(')'))):
        return name

def load_corrections(db):
    # Read just the short, suspicious tags via the title index. Do not open audio
    # files, change curator metadata, or invalidate a concurrent duplicate check.
    global _CORRECTIONS
    found={}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='files'").fetchone():
        for key,title,artist,album,path in db.execute("""
            SELECT s.id,s.title,s.artist,s.album,f.path FROM xb_song s
            INDEXED BY xb_av_identity CROSS JOIN files f ON f.id=s.id
            WHERE s.tab='audio' AND length(s.title) IN (29,30)
            AND (instr(s.title,' - ') OR instr(s.title,'('))"""):
            name=recover_title(title,artist,album,path)
            if name:found[key]=(title,artist,album,name)
    _CORRECTIONS=found

def display(track):
    if (track.get('kind')=='audio' and not track.get('review') and track.get('title')
            and 'title' not in (track.get('locks') or ())):
        title=track['title']
        fix=_CORRECTIONS.get(track.get('id'))
        if fix and fix[:3]==(title,track.get('artist'),track.get('album')):
            title=fix[3]
        cleaned=display_title(title)
        if cleaned!=track['title']:return dict(track,title=cleaned)
    return track

def featured(db):
    # One seek per pair on the existing (tab,title,artist) covering index.
    # Never sort full song documents or read the audio for a page request.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='xb_av_identity' AND type='index'").fetchone():
        # Old and small catalogues might not have the AV index yet.
        return []
    by_artist=[]
    seen=set()
    for artist,*titles in _SEEDS:
        matches=[]
        for title in titles:
            if title in seen:continue
            for name in (artist,*_ALIASES.get(artist,())):
                row=db.execute("""SELECT rowid FROM xb_song
                    WHERE tab='audio' AND title=? AND artist=? ORDER BY rowid LIMIT 1""",
                    (title,name)).fetchone()
                if row:
                    matches.append(row[0])
                    seen.add(title)
                    break
        if matches:by_artist.append(matches)
    return [rid for turn in zip_longest(*by_artist) for rid in turn if rid is not None]

def home_positions(db,start,count):
    """One order for both clients. Keep later pages stable, including duplicates."""
    head=featured(db)
    page=head[start:start+count]
    if len(page)<count:
        sql="SELECT rowid FROM xb_song WHERE tab='audio'"
        if head:sql+=' AND rowid NOT IN ('+','.join('?' for _ in head)+')'
        # Stable recording ids disperse titles starting with digits or punctuation.
        sql+=' ORDER BY id LIMIT ? OFFSET ?'
        page.extend(r[0] for r in db.execute(sql,(*head,count-len(page),max(0,start-len(head)))))
    return page
