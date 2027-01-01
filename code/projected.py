"""Small SQL projections keep the HTTP process independent of library size."""
import json
import artist_sections
from artist_identity import for_listener,initial
def setup(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS xb_song(
        id TEXT PRIMARY KEY,tab TEXT,title TEXT,artist TEXT,album TEXT,year INTEGER,
        duration REAL,genre TEXT,cover INTEGER,lyric TEXT,role TEXT,work TEXT,
        bucket TEXT,verified INTEGER,search TEXT,doc TEXT);
    CREATE INDEX IF NOT EXISTS xb_tab ON xb_song(tab);
    CREATE INDEX IF NOT EXISTS xb_summary ON xb_song(tab,id,cover,lyric);
    CREATE INDEX IF NOT EXISTS xb_covers ON xb_song(tab,cover,id);
    CREATE INDEX IF NOT EXISTS xb_album ON xb_song(tab,album);
    CREATE INDEX IF NOT EXISTS xb_work ON xb_song(tab,work);
    CREATE INDEX IF NOT EXISTS xb_bucket ON xb_song(tab,bucket);
    CREATE INDEX IF NOT EXISTS xb_filter ON facet_member(tab,axis,value,id);
    CREATE TABLE IF NOT EXISTS xb_credits(id TEXT,name TEXT,abbr TEXT,PRIMARY KEY(id,name));
    CREATE INDEX IF NOT EXISTS xb_names ON xb_credits(name,id);
    CREATE INDEX IF NOT EXISTS xb_abbr ON xb_credits(abbr,id);
    CREATE TABLE IF NOT EXISTS artists(name text,id text,PRIMARY KEY(name,id));
    CREATE INDEX IF NOT EXISTS artists_id ON artists(id);
    CREATE TABLE IF NOT EXISTS xb_todo(id TEXT PRIMARY KEY,priority INTEGER NOT NULL DEFAULT 1);
    CREATE INDEX IF NOT EXISTS xb_priority ON xb_todo(priority);
    CREATE TABLE IF NOT EXISTS xb_failed(id TEXT PRIMARY KEY,error TEXT);
    """)
    artist_sections.setup(db)
def write_index(db,key,tab,e):
    from library_api import artist_visible
    if not db.execute("select 1 from sqlite_master where type='table' and name='xb_song'").fetchone():return
    db.execute('delete from xb_credits where id=?',(key,))
    db.execute('delete from artists where id=?',(key,))
    if not e:
        artist_sections.update(db,key,tab,None,())
        db.execute('delete from xb_song where id=?',(key,));return
    t=e.track
    shown=for_listener(t) if tab in ('audio','video') else t
    db.execute("""insert into xb_song values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        on conflict(id) do update set tab=excluded.tab,title=excluded.title,artist=excluded.artist,
        album=excluded.album,year=excluded.year,duration=excluded.duration,genre=excluded.genre,
        cover=excluded.cover,lyric=excluded.lyric,role=excluded.role,work=excluded.work,
        bucket=excluded.bucket,verified=excluded.verified,search=excluded.search,doc=excluded.doc""",
        (key,tab,shown['title'],shown['artist'],
        t['album'],e.year,t['duration'],t['genre'],int(t['cover']),
        t['lyric_status'],t.get('artist_role') or '个人',t['work_id'],e.bucket,int(e.verified),e.search,
        json.dumps(t,ensure_ascii=False,separators=(',',':'))))
    people=[n for n in e.artists if artist_visible(n)]
    db.executemany('insert or ignore into xb_credits values(?,?,?)',[(key,n,initial(n)) for n in people])
    if tab=='audio':db.executemany('insert or ignore into artists values(?,?)',[(n,key) for n in people])
    artist_sections.update(db,key,tab,t,people)
