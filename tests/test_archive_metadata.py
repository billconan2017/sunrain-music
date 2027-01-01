# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic rows only. No media, deployment, or private archive dependencies."""
import json
import sqlite3
import unittest

from archive_metadata import seed
from artist_identity import credits
from reindex import classify, project, SCHEMA


def track(path, **overrides):
    kind = 'video' if '视频/' in path else 'audio'
    m = seed(path, kind, path.split('.')[-1], 1000)
    m.update(overrides)
    classify(m, path, 1000, None, {}, False)
    return m


class ArchiveTest(unittest.TestCase):
    def test_disc_and_reversed_credit(self):
        m = track('/library/音频/01 华语歌手/歌手甲/歌手甲-2008 夏天[FLAC]/CD2/02. 花园 - 歌手甲.flac')
        self.assertEqual((m['artist'], m['album'], m['title'], m['year']),
                         ('歌手甲', '夏天', '花园', '2008'))
        self.assertEqual(m['year_decades'], ['2000'])
        self.assertEqual(m['duration'], 0)
        self.assertEqual(m['genre'], '')

    def test_numbered_and_hyphenated(self):
        for leaf in ('01 - 花园', '04 花园', '.02.花园', 'A-Lin-花园'):
            m = track('音频/01 华语歌手/A-Lin/单曲 · MP3/' + leaf + '.mp3')
            self.assertEqual((m['artist'], m['title'], m['album']), ('A-Lin', '花园', ''))
        m = track('音频/02 海外歌手/Example(示例)/2012-Music/01 - Song (Live).flac')
        self.assertEqual((m['artist'], m['album'], m['title']), ('Example', 'Music', 'Song (Live)'))
        self.assertEqual(m['version'], ['现场'])

    def test_shelves(self):
        m = track('音频/03 车载与DJ/车载/歌手甲-花园.mp3')
        self.assertEqual((m['form'], m['tags'], m['version']), ('单曲', ['车载'], ['常规版本']))
        m = track('音频/03 车载与DJ/车载/歌手甲-花园（DJ小甲版）.mp3')
        self.assertEqual((m['form'], m['version']), ('单曲', ['DJ 混音']))
        m = track('音频/04 连续串烧/精选/某歌手-花园.mp3')
        self.assertEqual(m['form'], '连续串烧')
        m = track('音频/06 经典老歌/80年代_经典老歌/合辑/歌手-花园.mp3')
        self.assertEqual((m['year_span'], m['year_decades']), ('80年代', ['1980']))
        m = track('音频/05 新歌合集/2026更新/2025年2月更新/歌手甲-2002年的冬天.mp3')
        self.assertEqual((m['album'], m['year'], m['language']), ('', '', ''))
        m = track('音频/08 器乐与纯音乐/钢琴/花园.flac')
        self.assertEqual((m['genre'], m['version'], m['language']), ('纯音乐', ['器乐'], ''))
        m = track('音频/13 闽南歌曲/闽南歌曲/歌手甲-花园.mp3')
        self.assertEqual(m['language'], '闽南语')

    def test_unknowns_and_bad_text(self):
        for name in ('123', '180 BPM', '未知歌手', '合辑', '华语群星', 'DJ舞曲', 'CD 1'):
            self.assertEqual(credits(name), ())
        self.assertEqual([v for _,v in credits('AC/DC & 群星 & U2')], ['AC/DC', 'U2'])
        for leaf in ('歌手甲-�.mp3', '歌手甲-www.example.com.mp3', 'Track 01.mp3'):
            self.assertTrue(track('音频/05 新歌合集/精选/' + leaf)['review'])
        self.assertFalse(track('音频/05 新歌合集/精选/花园.mp3')['review'])

    def test_video(self):
        for leaf, form in [('花园', 'MV'), ('花园 (Live)', '现场视频'), ('花园 歌词视频', '歌词视频')]:
            m = track('视频/新MV/2026更新/歌手甲-' + leaf + '.mp4')
            self.assertEqual((m['kind'], m['form'], m['year']), ('video', form, ''))

    def test_locks(self):
        fields = dict(artist='', album='', title='人工曲名', form='单曲', tags=[],
                      genre='摇滚', year='2003', language='英语')
        m = track('音频/04 连续串烧/DJ系列/歌手甲-花园.mp3', locks=list(fields), **fields)
        self.assertEqual({k:m[k] for k in fields}, fields)
        self.assertFalse(set(fields).intersection(m['inferred']))

    def test_reindex_stable_and_form_matches(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE tracks(id, tab, form, meta, lyric_status, cover_key, has_candidate, search);
            CREATE TABLE files(id, path, size, kind, stage);
            CREATE TABLE lyrics(id, doc);
        """)
        for sql in SCHEMA:
            db.execute(sql)
        key = 'a' * 24
        path = '音频/04 连续串烧/DJ系列/歌手甲-花园.mp3'
        raw = dict(id=key, kind='audio', form='单曲', review=False, title='', artist='',
                   genre='', tags=[], duration=3600)
        db.execute("INSERT INTO tracks VALUES(?,'audio','单曲',?,'none','',0,'')", (key,json.dumps(raw)))
        db.execute("INSERT INTO files VALUES(?,?,1000,'audio',1)", (key,path))
        project(db,key)
        before = db.total_changes
        project(db,key)
        self.assertEqual(db.total_changes, before)
        row = db.execute("SELECT form,meta FROM tracks").fetchone()
        self.assertEqual(row[0], '连续串烧')
        self.assertEqual(row[0], json.loads(row[1])['form'])
        self.assertEqual(db.execute("SELECT value FROM facet_member WHERE axis='form'").fetchone()[0], row[0])
        self.assertEqual(json.loads(db.execute("SELECT original FROM class_index").fetchone()[0]), raw)


if __name__ == '__main__':
    unittest.main()
