"""Synthetic, local-only regression cases for browse hints and remote selection."""
import unittest,sqlite3,json
import remote_assets as remote
import mv_sections as mv
import archive_metadata as archive

class MVTest(unittest.TestCase):
    def test_identity(self):
        for name in ('013.测试作品-测试艺人','测试艺人-测试作品','4003.测试作品-测试艺人'):
            m=archive.seed('视频/新MV/2025更新/'+name+'.mp4','video','mp4',100)
            self.assertEqual((m['title'],m['artist']),('测试作品','测试艺人'))
            archive.enrich(m,'视频/新MV/2025更新/'+name+'.mp4')
            self.assertEqual((m['title'],m['artist']),('测试作品','测试艺人'))
        m=dict(kind='video',title='测试艺人',artist='测试作品',locks=['title'])
        archive.enrich(m,'视频/新MV/2025更新/021.测试作品-测试艺人.mp4')
        self.assertEqual(m['title'],'测试艺人')
    def test_sort(self):
        db=sqlite3.connect(':memory:')
        db.execute('CREATE TABLE xb_song(id,tab,title,artist,doc)')
        for id,title,lang in [('a','Blue Sky',''),('b','测试',''),('c','한글',''),('d','e540609a',''),('e','Golden','粤语'),('f','Return','')]:
            db.execute("INSERT INTO xb_song VALUES(?,'video',?,'sample',?)",(id,title,json.dumps({'language':lang})))
        db.execute("""INSERT INTO xb_song VALUES('m','audio','Return','sample','{"language":"韩语"}')""")
        mv.install(db)
        self.assertEqual([k for (k,) in db.execute("SELECT mv_lang(id) FROM xb_song WHERE tab='video' ORDER BY mv_sort(id)")],
                         ['zh','zh','en','other','other','unknown'])
        self.assertEqual(mv.infer('',{'zh','en'},'Blue Sky'),'unknown')
        db.close()

class NetworkSelectionTest(unittest.TestCase):
    def setUp(self):
        self.meta=dict(title='测试标题',artist='测试歌手',duration=150,album='测试专辑',language='中文',
                   metadata_source='local',kind='audio',form='单曲',tags=[],lyric_status='none',lyric_revision='a'*64)
    def test_precision(self):
        m=self.meta
        self.assertEqual(remote.compare(m,m['title'],m['artist'],m['album'],150),(False,0))
        self.assertIsNone(remote.compare(m,m['title'],m['artist'],'',156))
        self.assertIsNone(remote.compare(m,m['title'],'其他歌手','',150))
        self.assertTrue(remote.compare(m,m['title'],m['artist'],'',150)[0])
    def test_exclusions(self):
        self.assertTrue(remote.eligible(self.meta))
        for fields in (dict(title='https://example.test/x'),dict(title='c:\\mytag'),dict(title='测试 (Live)'),dict(tags=['纯音乐']),
                       dict(kind='video'),dict(form='连续串烧'),dict(form='伴奏'),dict(review=True),dict(metadata_source='filename')):
            self.assertFalse(remote.eligible(dict(self.meta,**fields)),fields)
