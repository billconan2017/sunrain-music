"""Read-only browsing hints. Never write language guesses into track metadata."""
from collections import defaultdict
import re,unicodedata
from library_api import lang_code

GROUPS=('zh','en','other','unknown')
def explicit(raw):
    code=lang_code(raw or '')
    if code in ('zh','zh-cn','zh-tw','zho','chi','cmn','yue','nan','中文','国语','粤语','闽南语','客家话','汉语'):return 'zh'
    if code in ('en','eng','en-us','en-gb','英文','英语'):return 'en'
    if code in ('','und','mul','zxx','未知','不详','无语言内容','多语种'):return None
    return 'other' if re.fullmatch('[a-z]{2,3}|.{1,6}语',code) else None

def infer(raw,matched,title):
    if explicit(raw):return explicit(raw)
    if matched and len(matched)>1:return 'unknown'
    if matched:return next(iter(matched))
    if lang_code(raw or '') in ('zxx','mul','无语言内容','多语种'):return 'unknown'
    name=unicodedata.normalize('NFKC',title or '').strip()
    name=re.sub(r'\s*[\(\[].*?[\)\]]','',name).strip()
    if not name or re.fullmatch(r'[\da-f]{6,32}|(?:dj|mv|mix|remix|live|unknown|en|mp4|bpm)',name,re.I):return 'unknown'
    if re.search(r'[\u3040-\u30ff\uac00-\ud7af\u0400-\u052f\u0e00-\u0e7f\u0600-\u06ff]',name):return 'other'
    if re.search(r'[\u3400-\u9fff]',name):return 'zh'
    if re.search('[a-zA-Z]{3,}',name):
        if re.search('[À-ÖØ-öø-ÿĀ-ž]',name):return 'other'
        return 'en'
    return 'unknown'

def install(db):
    # A bounded scan of published MV rows and an indexed lookup into the audio catalogue.
    matching=defaultdict(set)
    for key,raw in db.execute("""SELECT v.id,json_extract(a.doc,'$.language')
            FROM xb_song v CROSS JOIN xb_song a ON a.tab='audio' AND a.title=v.title AND a.artist=v.artist
            WHERE v.tab='video' AND v.title<>'' AND v.artist<>''"""):
        code=explicit(raw)
        if code:matching[key].add(code)
    byid={}
    for key,title,lang in db.execute("SELECT id,title,json_extract(doc,'$.language') FROM xb_song WHERE tab='video'"):
        group=infer(lang,matching.get(key),title)
        name=unicodedata.normalize('NFKC',title or '').strip().casefold()
        byid[key]=(group,bytes([GROUPS.index(group)])+name.encode('gb18030','replace'))
    db.create_function('mv_lang',1,lambda k:byid.get(k,('unknown',None))[0],deterministic=True)
    db.create_function('mv_sort',1,lambda k:byid.get(k,('unknown',b'\xff'))[1],deterministic=True)
