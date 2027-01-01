"""Synthetic metadata and numbered lines only. Does not open media or contact providers."""
import json
import unittest
from unittest.mock import patch
if __package__:
    from . import test_online_queue as queue
    from . import test_domestic_lyrics as domestic
else:
    import test_online_queue as queue
    import test_domestic_lyrics as domestic
import remote_assets as remote
online=queue.online


def meta(**kw):
    data=dict(id='k',title='测试编号甲',artist='測試歌手甲',album='测试专辑甲',duration=150,kind='audio',
              tags=[],language='',metadata_source='local',form='单曲',lyric_status='none',lyric_revision='abc')
    return dict(data,**kw)


def parsed(m=None,unique=True,**kw):
    d=dict(trackName='测试编号甲',artistName='测试歌手甲',albumName='测试专辑甲',duration=150.3,
           syncedLyrics=domestic.LRC,instrumental=False,id=1)
    return remote.parse_text(m or meta(),dict(d,**kw),unique=unique)


class Rules(unittest.TestCase):
    def test_no_language_with_exact_credit(self):
        self.assertEqual(parsed()['grade'],'exact')
        self.assertEqual(parsed(meta(language='en'))['grade'],'review')
        self.assertEqual(parsed(unique=False)['grade'],'review')
        self.assertIsNone(parsed(artistName='测试歌手乙'))
        self.assertIsNone(parsed(meta(tags=['纯音乐'])))
        self.assertIsNone(parsed(meta(form='连续串烧')))
        self.assertIsNone(parsed(meta(tags=['伴奏'])))
        self.assertIsNone(parsed(meta(tags=['现场'])))
        self.assertIsNone(parsed(duration=156))

    def test_two_sources_with_no_album(self):
        a=parsed(meta(album=''))
        self.assertEqual(a['grade'],'review')
        self.assertEqual(remote.combine_sources(a,a)['grade'],'review')
        b=dict(a,provider='网易云音乐')
        self.assertEqual(remote.combine_sources(a,b)['grade'],'exact')
        b['lines']=[dict(x,start_ms=x['start_ms']+4000) for x in a['lines']]
        self.assertEqual(remote.combine_sources(a,b)['grade'],'review')

    def test_two_sources_for_reissued_recording_and_static_fallback(self):
        a=parsed(unique=False)
        self.assertEqual(a['grade'],'review')
        b=dict(a,provider='酷狗音乐')
        self.assertEqual(remote.combine_sources(a,b)['grade'],'exact')
        d=parsed(duration=152)
        self.assertEqual((d['status'],d['grade']),('static','exact'))
        self.assertTrue(all(r['start_ms'] is None for r in d['lines']))
        self.assertEqual(parsed(unique=False,duration=152)['grade'],'review')
        self.assertEqual(parsed(duration=152,albumName='未确定')['grade'],'review')
        self.assertEqual(parsed(duration=153)['grade'],'review')
        self.assertEqual(parsed(meta(language='en'),duration=152)['grade'],'review')
        self.assertEqual(remote.lookup_meta(meta(title='01.样本'))['title'],'样本')
        self.assertEqual(remote.lookup_meta(meta(title='01.样本',locks=['title']))['title'],'01.样本')


class Regrade(unittest.TestCase):
    def setUp(self):
        queue.QueueTest.setUp(self)
        queue.QueueTest.job(self,'k',status='candidate')

    def fixture(self,reason='no_sources',locks=None):
        state='none' if reason=='no_sources' else 'review'
        m=meta(candidate_revision='old',candidate_provider='LRCLIB',candidate_status='synced',lyric_status=state,locks=locks)
        prev=dict(id='k',provider='LRCLIB',reason='network',status='synced',revision='old',basis='abc',grade='review')
        doc=dict(status=state,reason=reason,lines=[])
        with self.c as c:
            c.execute("UPDATE xb_remote SET provider='LRCLIB'")
            c.execute("INSERT INTO files(id,stage,checked) VALUES('k',1,12)")
            c.execute("INSERT INTO tracks(id,tab,meta,lyric_status,has_candidate) VALUES('k','audio',?,?,1)",
                      (json.dumps(m),state))
            c.execute("INSERT INTO lyrics(id,doc,candidate) VALUES('k',?,?)",(json.dumps(doc),json.dumps(prev)))
        online.upgrade_lyrics(self.c)
        return self.c.execute(online.BASE,('k',)).fetchone()

    def save(self,r,d):
        with patch.object(online.reindex,'project'),self.c:
            online.save(self.c,'k','lyrics',r['meta'],d,r,True)
        return self.c.execute(online.BASE,('k',)).fetchone()

    def status(self):
        return self.c.execute("SELECT status FROM xb_remote WHERE id='k'").fetchone()[0]

    def test_prior_candidate_stays_on_failed_recheck(self):
        r=self.fixture()
        self.assertEqual(self.status(),'pending')
        self.assertEqual(self.save(r,None)['candidate'],r['candidate'])
        online.upgrade_lyrics(self.c)
        self.assertEqual(self.status(),'candidate')

    def test_no_credits_replaced_only_with_new_exact_match(self):
        r=self.fixture('legacy_credits_missing')
        self.assertEqual(self.status(),'pending')
        updated=self.save(r,parsed())
        self.assertEqual(self.status(),'applied')
        self.assertEqual((updated['has_candidate'],updated['candidate'],updated['lyric_status']),(0,None,'synced'))
        self.assertEqual(self.c.execute('SELECT prior_candidate FROM xb_lyric_audit').fetchone()[0],r['candidate'])
        self.assertEqual(self.c.execute('SELECT prior_doc FROM xb_online_log').fetchone()[0],r['doc'])

    def test_keep_conflicting_credit(self):
        r=self.fixture('header_ar')
        self.assertEqual(self.status(),'candidate')
        self.assertEqual(self.save(r,parsed())['doc'],r['doc'])

    def test_second_pass_requeues_only_once_and_keeps_old_evidence(self):
        r=self.fixture()
        with self.c:self.c.execute("UPDATE xb_remote SET status='candidate',provider='网易云音乐',ts=1")
        online.second_pass(self.c)
        self.assertEqual(self.status(),'pending')
        self.assertEqual(self.save(r,None)['candidate'],r['candidate'])
        online.second_pass(self.c)
        self.assertEqual(self.status(),'candidate')

    def test_locked(self):
        r=self.fixture(locks=['lyrics'])
        self.assertFalse(online.needed(r,json.loads(r['meta']),'lyrics'))
        self.assertEqual(self.status(),'candidate')

    def test_new_manual_decision(self):
        r=self.fixture()
        with self.c:
            self.c.execute("INSERT INTO studio_decision VALUES('k',1,'manual','','{}')")
        self.assertEqual(self.save(r,parsed())['doc'],r['doc'])
        self.assertNotEqual(self.status(),'applied')
