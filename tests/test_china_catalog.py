"""Offline public-catalog tests with synthetic API records and text markers."""
import base64
import unittest
from unittest.mock import Mock

import china_catalog as catalog
import remote_assets as remote


def kg_row(**kw):
    row = dict(MixSongID='333', Duration=150, SongName='样本标题', SingerName='样本歌手',
               AlbumName='样本曲集', Image='http://imge.kugou.com/stdmusic/{size}/20250102/123456789.jpg')
    row.update(kw)
    return row


def kw_row(**kw):
    row = dict(MUSICRID='MUSIC_9123', SONGNAME='样本标题', ARTIST='样本歌手', ALBUM='样本曲集',
               DURATION='150', web_albumpic_short='120/s4s22/34/123456.jpg')
    row.update(kw)
    return row


def markers():
    return [dict(time=str(t), lineLyric=f'文本校验编号第{i+1}行') for i, t in enumerate((4,16,35,51,66,88,100,127))]


def textdoc():
    body = '\n'.join('[%02d:%02d.00] %s' % (int(r['time'])//60,int(r['time'])%60,r['lineLyric'])
                      for r in markers())
    return dict(status=200, error_code=0, fmt='lrc', charset='utf8', id='112',
                content=base64.b64encode(body.encode()).decode())


def kwdoc():
    info = dict(id='9123', artist='样本歌手', songName='样本标题', album='样本曲集', duration='150')
    return dict(status=200, data=dict(songinfo=info, lrclist=markers()))


def kgtext():
    row = dict(id='112', duration=150000, singer='样本歌手', song='样本标题', accesskey='fixture_reference')
    return dict(status=200, errcode=200, candidates=[row])


class ChinaCatalogTests(unittest.TestCase):
    def setUp(self):
        self.m = dict(kind='audio',review=False,form='单曲',metadata_source='local',duration=150,
                      artist='样本歌手',title='样本标题',album='样本曲集',lyric_status='none',lyric_revision='r1')
        self.f = remote.Fetch(lambda:None)
        self.f.raw = Mock(return_value=b'fixture-pic')
        self.f.obj = Mock()

    def test_public_album_art_only(self):
        self.f.obj.return_value = dict(status=1, data=dict(lists=[kg_row()]))
        self.assertEqual(catalog.cover(self.f,self.m,'酷狗')['grade'],'exact')
        self.f.raw.assert_called_once_with('酷狗封面','https://imge.kugou.com/stdmusic/400/20250102/123456789.jpg',True)
        self.f.raw.reset_mock()
        self.f.obj.return_value = dict(abslist=[kw_row()])
        self.assertEqual(catalog.cover(self.f,self.m,'酷我')['grade'],'exact')
        self.f.raw.assert_called_once_with('酷我封面','https://img1.kuwo.cn/star/albumcover/500/s4s22/34/123456.jpg',True)

    def test_no_arbitrary_image_or_avatar(self):
        for url in ('http://singerimg.kugou.com/uploadpic/softhead/{size}/20240111/333333333.jpg',
                    'https://imge.kugou.com.example.org/stdmusic/{size}/20250102/123456789.jpg',
                    'http://imge.kugou.com/stdmusic/{size}/20250102/123456789.jpg#x'):
            self.f.obj.return_value = dict(status=1,data=dict(lists=[kg_row(Image=url)]))
            self.assertIsNone(catalog.cover(self.f,self.m,'酷狗'))
        self.f.obj.return_value = dict(abslist=[kw_row(web_albumpic_short='120/../../bad.jpg')])
        self.assertIsNone(catalog.cover(self.f,self.m,'酷我'))
        self.f.raw.assert_not_called()

    def test_ambiguous_versions_remain_review(self):
        self.f.obj.return_value = dict(abslist=[kw_row(),kw_row(MUSICRID='MUSIC_123')])
        self.assertEqual(catalog.cover(self.f,self.m,'酷我')['grade'],'review')
        self.f.obj.return_value = dict(abslist=[kw_row(SONGNAME='样本标题 (现场版)',NAME='样本标题'),
                                                kw_row(SUBTITLE='演唱会现场'),kw_row(DURATION='not a duration')])
        self.assertIsNone(catalog.cover(self.f,self.m,'酷我'))
        self.f.obj.return_value = dict(status=1,data=dict(lists=[kg_row(Singers=[dict(name='样本歌手'),None])]))
        self.assertIsNone(catalog.cover(self.f,self.m,'酷狗'))

    def test_kuwo_checked_time_and_identity(self):
        self.f.obj.side_effect = [dict(abslist=[kw_row()]),kwdoc()]
        result = catalog.lyrics(self.f,self.m,'酷我')
        self.assertEqual((result['grade'],result['status'],result['record_id']),('exact','synced',9123))
        self.assertEqual(result['lines'][-1]['start_ms'],127000)
        for issue in ('wrong_id','out_of_range','missing','no_text'):
            doc = kwdoc()
            if issue=='wrong_id': doc['data']['songinfo']['id']='123'
            if issue=='out_of_range': doc['data']['lrclist'][3]['time']='160'
            if issue=='missing': doc=dict(status=301,data=None)
            if issue=='no_text': doc['data']['lrclist']=None
            self.f.obj.side_effect=[dict(abslist=[kw_row()]),doc]
            self.assertIsNone(catalog.lyrics(self.f,self.m,'酷我'))

    def test_kg_text_no_manufactured_album_match(self):
        self.f.obj.side_effect=[kgtext(),textdoc()]
        result=catalog.lyrics(self.f,self.m,'酷狗')
        self.assertTrue(result['corroborate'])
        self.assertEqual((result['grade'],result['status'],result['record_id']),('review','synced',112))
        self.assertNotIn('fixture_reference',repr(result))
        for bad in (dict(id='65'),dict(status=403),dict(content='invalid'),dict(fmt='krc')):
            doc=textdoc()
            doc.update(bad)
            self.f.obj.side_effect=[kgtext(),doc]
            if bad.get('status')==403:
                with self.assertRaises(remote.Temporary):catalog.lyrics(self.f,self.m,'酷狗')
            else:self.assertIsNone(catalog.lyrics(self.f,self.m,'酷狗'))

    def test_kg_specific_headers_keep_duration_and_identity(self):
        for extra,valid in (('[total:150000]',True),('[total:0]',True),('[total:179000]',False),
                            ('[ar:其他艺人]',False),('[mystery:1]',False)):
            doc=textdoc()
            headers=('[id:catalog]\n[hash:test]\n[sign:]\n[qq:]\n'+extra+'\n').encode()
            doc['content']=base64.b64encode(headers+base64.b64decode(doc['content'])).decode()
            self.f.obj.side_effect=[kgtext(),doc]
            self.assertEqual(bool(catalog.lyrics(self.f,self.m,'酷狗')),valid)

    def test_lock_filters_and_pause(self):
        for site in catalog.SITES:
            for field in ({'locks':['lyrics','cover']},{'tags':['伴奏']},{'kind':'video'},
                          {'review':True},{'title':'网站 https://foo.invalid'}):
                self.assertIsNone(catalog.lyrics(self.f,dict(self.m,**field),site))
                self.assertIsNone(catalog.cover(self.f,dict(self.m,**field),site))
        self.f.obj.assert_not_called()
        self.f.obj.side_effect=remote.Paused()
        with self.assertRaises(remote.Paused):catalog.lyrics(self.f,self.m,'酷狗')
        with self.assertRaises(remote.Paused):catalog.cover(self.f,self.m,'酷我')
