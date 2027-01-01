"""Local-only metadata fixtures. No media, network or filesystem access."""
import unittest
from pathlib import PurePosixPath
from types import SimpleNamespace

from extract import _attachments, _embedded, _lyrics
from phase2_lyrics import resolve, sidecar_language


TITLE = '样本甲'
ARTIST = '测试员'
HEAD = '[ti:样本甲]\n[ar:测试员]\n'
TIMED = '[00:01.23]样本一\n[00:03.456]样本二'
STATIC = '样本一\n样本二'


def result(*sources, **kwargs):
    return resolve(TITLE, ARTIST, 90, list(sources), **kwargs)


def source(raw=TIMED, **kwargs):
    return dict(kind='lrc', raw=raw, **kwargs)


def metadata(lang=''):
    return dict(kind='audio', form='单曲', title=TITLE, artist=ARTIST, duration=90,
                tags=[], language=lang, review=False, album='')


class LocalLyrics(unittest.TestCase):
    def test_suffix_and_scope(self):
        for leaf, lang in [('X.LRC','und'), ('x.zh_CN.Lrc','zh-cn'),
                           ('x.zh-Hans-CN.lrc','zh-hans-cn'), ('x.ENG.lrc','en'),
                           ('x.dj.lrc',None), ('x.mix.lrc',None), ('x..lrc',None),
                           ('x.new.lrc',None), ('x.cut.lrc',None), ('x.zh-remix.lrc',None),
                           ('x.live.lrc',None), ('x2.lrc',None), ('a/x.lrc',None)]:
            self.assertEqual(sidecar_language('x', leaf), lang)
        self.assertEqual(sidecar_language('X.mix','x.mix.lrc'), 'und')
        self.assertEqual(sidecar_language('e\u0301','É.Eng.lrc'), 'en')

    def test_local_attachments(self):
        sources = []
        files = [('x.zh_CN.lrc', ('[lang:zh]\n'+TIMED).encode()),
                 ('x.en.lrc', b'[00:01]test1\n[00:02]test2'),
                 ('x.live.lrc',TIMED.encode()), ('y.lrc',TIMED.encode())]
        self.assertFalse(_attachments(PurePosixPath('X.flac'), files, 90, sources))
        self.assertEqual(len(sources), 2)
        self.assertEqual(_lyrics(metadata(), sources, 'v1')['reason'], 'language_ambiguous')
        doc = _lyrics(metadata('普通话'), sources, 'v1')
        self.assertEqual((doc['status'], doc['lang']), ('synced','zh-cn'))
        self.assertEqual(_lyrics(metadata('eng'), sources, 'v1')['lang'], 'en')
        self.assertFalse(_lyrics(metadata('粤语'), sources, 'v1')['lines'])
        self.assertNotIn('version_id', sources[0])

    def test_language_in_text(self):
        doc = result(source('[la:jpn]\n'+TIMED), lang='ja')
        self.assertEqual(doc['lang'], 'ja')
        self.assertFalse(result(source('[lang:en]\n'+TIMED, lang='zh'))['lines'])
        self.assertFalse(result(source('[lang:en]\n'+TIMED), track_language='zh')['lines'])
        self.assertFalse(result(source(TIMED,scope='translation',lang='zh'))['lines'])

    def test_legacy_and_bom(self):
        for encoding in ('gb18030','utf-8-sig','utf-16','utf-32'):
            doc = result(source((HEAD+TIMED).encode(encoding)))
            self.assertEqual(doc['status'], 'synced', encoding)
        for encoding, title, artist, body in (
            ('big5','測試甲','工作員','資料'),
            ('shift_jis','テスト甲','担当者','項目'),
            ('euc_kr','표본','담당자','항목')):
            text = f'[ti:{title}]\n[ar:{artist}]\n[00:01]{body}1\n[00:02]{body}2'
            doc = resolve(title, artist, 90, [source(text.encode(encoding))])
            self.assertEqual(doc['status'], 'synced', encoding)
        self.assertFalse(result(source(TIMED.encode('gb18030')))['lines'])

    def test_strict_timed_credit(self):
        for credit in ('样本甲 - 测试员','测试员 - 样本甲'):
            row = ('[00:00.00]' + credit + '\n' + TIMED).encode('gb18030')
            self.assertEqual(result(source(row))['status'],'synced')
        for credit in ('样本甲 - 测试员乙','样本甲 - 测试员&甲','样本甲现场版 - 测试员'):
            row = ('[00:00.00]' + credit + '\n' + TIMED).encode('gb18030')
            self.assertFalse(result(source(row))['lines'])

    def test_embedded(self):
        tags = {'USLT:': SimpleNamespace(text=STATIC,lang='chi'),
                'SYLT:': SimpleNamespace(format=2,type=1,lang='zho',
                                        text=[('样本一',1230),('样本二',3456)]),
                'SYLT:frames': SimpleNamespace(format=1,type=1,lang='zho',text=[])}
        sources, _ = _embedded(SimpleNamespace(tags=tags))
        self.assertEqual(len(sources), 2)
        doc = _lyrics(metadata(), sources, 'v1')
        self.assertEqual((doc['status'],doc['timing_index']), ('synced',1))
        for key in ('©lyr','LYRICS','SYNCED_LYRICS','WM/Lyrics'):
            raw = (HEAD+TIMED).encode('gb18030')
            values, _ = _embedded(SimpleNamespace(tags={key:[raw]}))
            self.assertEqual(result(*values)['status'], 'synced')

    def test_offsets_and_repetition(self):
        raw = ('[offset:+230]\n[00:00]\n[00:01.23][00:05.23]样本一\n'
               '[00:01.23]样本一\n[00:01.23]样本二\n[00:03.456]样本三')
        doc = result(source(raw))
        self.assertEqual([row['start_ms'] for row in doc['lines']], [1000,1000,3226,5000])
        self.assertEqual(doc['offset_ms'], 0)
        self.assertEqual(result(source('[offset:-200]\n'+TIMED))['lines'][0]['start_ms'],1430)
        self.assertEqual(len(result(source(STATIC+'\n样本二'))['lines']),3)

    def test_bad_metadata_and_clocks(self):
        for prefix in ('[offset:1]\n[offset:2]', '[offset:no]', '[offset:+17000]',
                       '[length:05:00]', '[length:00:60]', '[ar:测试员二]', '[ti:样本甲 Live]',
                       '[00:10]样本三', '[offset:2000]'):
            doc = result(source(prefix+'\n'+TIMED))
            self.assertEqual((doc['status'],doc['lines']), ('review',[]))
        self.assertFalse(result(source(TIMED+'\n[01:30]样本三'))['lines'])
        self.assertFalse(result(source(),source('[offset:-20]\n'+TIMED))['lines'])
        self.assertFalse(result(source(),dict(kind='embedded',raw='样本三\n样本四',lang='en'))['lines'])

    def test_version_boundaries(self):
        for key in ('version_id','timeline_revision'):
            old = source(**{key:'old'})
            self.assertFalse(_lyrics(metadata(), [old], 'current')['lines'])
            self.assertEqual(old[key], 'old')
        self.assertFalse(result(source(version_id='a'), source(version_id='b'))['lines'])
        self.assertFalse(result(source(recording_id='a'), recording_id='b')['lines'])
        self.assertFalse(result(source(unique=False))['lines'])
        self.assertFalse(resolve(TITLE+' Live',ARTIST,90,[source()])['lines'])
        self.assertEqual(result(source(STATIC))['status'], 'static')
        self.assertTrue(all(row['start_ms'] is None for row in
                            result(source(), allow_sync=False)['lines']))


if __name__ == '__main__':
    unittest.main()
