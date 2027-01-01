# SPDX-License-Identifier: GPL-3.0-only
import json
import unittest
from unittest.mock import patch
from multidict import MultiDict
import native
import listen_order
if __package__:
    from . import test_artist_aliases as samples
else:
    import test_artist_aliases as samples


class ListenerOrderTests(unittest.TestCase):
    def setUp(self):
        self.case=samples.ArtistAliasTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.db=self.case.db
        self.db.execute("CREATE INDEX xb_av_identity ON xb_song(tab,title,artist)")
        self.enterContext(patch.dict('sys.modules',fast_api=samples.fast_api))
        with self.db:
            for n,(a,t) in enumerate([('周杰伦','晴天'),('周杰伦','晴天'),('周杰伦','稻香'),
                                      ('林俊杰','江南'),('王菲','红豆'),('费玉清','01.情深往事'),
                                      ('周杰伦','晴天 (Live)'),('其他','江南'),('甲','001'),
                                      ('刀郎','2002年的第一场雪')],20):
                self.case.add(n,a,title=t)

    def test_numbers_are_not_always_track_markers(self):
        for text in ('9420','2002年的第一场雪','17岁','7 Years','101','0.5英里',
                     '21 Guns','3-7-20-1','12:03分手','2001 太空漫游','01','01.','100 Days',
                     '22 (Live)','1 TO 10','1+1等于全世界','12月24日','1,2 Step'):
            with self.subTest(title=text):
                self.assertEqual(text,listen_order.display_title(text))
        for raw,clean in [('01.情深往事','情深往事'),('12,丁香花','丁香花'),
                          ('[04] 狂潮','狂潮'),('04跟我說愛我','跟我說愛我'),
                          ('02-花心','花心'),('01 2002年的第一场雪','2002年的第一场雪'),
                          ('15 - Mr.Mr. (Japanese Version)','Mr.Mr. (Japanese Version)'),
                          ('3、晴天 (Live)','晴天 (Live)'),('10 一瞬','一瞬')]:
            with self.subTest(title=raw):
                self.assertEqual(clean,listen_order.display_title(raw))

    def test_offset_stays_stable_and_later_versions_remain_reachable(self):
        def page(pos,n):
            return native._song_page(self.db,pos,n,studio=True)
        all_rows=page(0,200)
        self.assertEqual([r['title'] for r in all_rows[:3]],['晴天','江南','红豆'])
        self.assertEqual([x for i in range(0,24,3) for x in page(i,3)],all_rows)
        self.assertEqual(len(all_rows),17)
        self.assertEqual(len({r['id'] for r in all_rows}),17)
        self.assertEqual(sum(r['title']=='晴天' for r in all_rows),2)
        self.assertIn('晴天 (Live)',{r['title'] for r in all_rows})
        self.assertEqual(page(500,30),[])
        self.db.execute('UPDATE files SET stage=0 WHERE id=?',(f'{20:024x}',))
        self.assertNotIn(f'{20:024x}',{r['id'] for r in page(0,200)})

    def test_web_queue_and_tv_share_order_but_not_admin_edits(self):
        req=samples.Request(user='listener',admin=False)
        req.query=MultiDict({'tab':'audio','page':'1','limit':'60'})
        before=self.db.total_changes
        tv=native._song_page(self.db,0,60,studio=True)
        for kind in ('tracks','queue'):
            web=samples.fast_api.library(self.db,req,kind)['tracks']
            self.assertEqual([(r['id'],r['title']) for r in web],[(r['id'],r['title']) for r in tv])
        filtered=native._song_page(self.db,0,60,artist='费玉清',studio=True)
        self.assertEqual([r['title'] for r in filtered],['情深往事'])
        self.assertEqual(json.loads(self.db.execute('SELECT meta FROM tracks WHERE id=?',(f'{25:024x}',)).fetchone()[0])['title'],'01.情深往事')
        self.assertEqual(before,self.db.total_changes)
        for track in (dict(kind='video',title='01.测试'),dict(kind='audio',title='01.测试',review=True)):
            self.assertIs(track,listen_order.display(track))

    def test_old_schema_without_pair_index(self):
        self.db.execute('DROP INDEX xb_av_identity')
        ids=listen_order.home_positions(self.db,0,1000)
        self.assertEqual(len(set(ids)),17)
        self.assertEqual(ids,listen_order.home_positions(self.db,0,5)+listen_order.home_positions(self.db,5,60))
