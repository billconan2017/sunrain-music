"""Offline tests only. Dummy provider responses contain synthetic markers."""
import unittest
from unittest.mock import Mock, patch

import domestic_lyrics as source
import remote_assets as remote


def track(key=45, **kw):
    result = dict(id=key, name='测试编号甲', duration=150000,
                  artists=[dict(name='测试歌手甲')], album=dict(name='测试专辑甲'))
    result.update(kw)
    return result


def directory(*rows):
    return dict(code=200, result=dict(songs=list(rows)))


LRC = '\n'.join('[%02d:%02d.00] 文本验证样本第%d行' % (i//60, i%60, n+1)
                for n, i in enumerate((5, 18, 37, 55, 84, 104, 122, 134)))
DOCUMENT = dict(code=200, lrc=dict(lyric=LRC))


class DomesticTest(unittest.TestCase):
    def setUp(self):
        self.meta = dict(title='测试编号甲', artist='测试歌手甲', album='测试专辑甲',
                         duration=150, kind='audio', tags=[], language='中文',
                         metadata_source='local', form='单曲', lyric_status='none',
                         lyric_revision='z'*64)
        self.fetch = Mock()

    def test_transport_and_real_parser(self):
        self.fetch.obj.side_effect = [directory(track()), DOCUMENT]
        data = source.netease(self.fetch, self.meta)
        self.assertEqual((data['record_id'], data['provider'], data['status']),
                         (45, '网易云音乐', 'synced'))
        self.assertEqual(data['lines'][-1]['start_ms'], 134000)
        self.assertEqual(self.fetch.obj.call_args_list[0].args, ('网易云', source.SEARCH))
        self.assertEqual(self.fetch.obj.call_args_list[0].kwargs, dict(s='测试编号甲 测试歌手甲', type=1, limit=12))
        self.assertEqual(self.fetch.obj.call_args_list[1].args, ('网易云', source.LYRIC))
        self.assertEqual(self.fetch.obj.call_args_list[1].kwargs, dict(id=45, lv=-1, kv=-1, tv=-1))
        self.assertEqual(self.meta['lyric_status'], 'none')

    def test_no_requests_when_locked_or_ineligible(self):
        for change in (dict(locks=['lyrics']), dict(lyric_status='static'), dict(tags=['纯音乐']),
                       dict(form='伴奏'), dict(kind='video'), dict(title='文件 (Live)'),
                       dict(artist='http://example.invalid'), dict(lyric_revision=None)):
            self.assertIsNone(source.netease(self.fetch, dict(self.meta, **change)))
        self.fetch.obj.assert_not_called()

    def test_identity_before_lyrics(self):
        self.fetch.obj.return_value = directory(
            track(name='其他名称'), track(id=True), track(duration=True), track(duration=153100),
            track(duration=float('nan')), track(alias=['演唱会现场']), track(artists=[]),
            track(artists=[dict(name='测试歌手甲'), None]),
            track(artists=[dict(name='测试歌手甲'), dict(name='测试歌手乙')]))
        self.assertIsNone(source.netease(self.fetch, self.meta))
        self.assertEqual(self.fetch.obj.call_count, 1)

    def test_denied_empty_mismatched_or_translation_only(self):
        for doc in (dict(DOCUMENT, nolyric=True), dict(DOCUMENT, uncollected=True),
                    dict(DOCUMENT, songId=100), dict(code=404), dict(code=200, tlyric=DOCUMENT['lrc']),
                    dict(code=200, lrc=dict(lyric='[ti:不匹配标题]\n'+LRC)),
                    dict(code=200, lrc=dict(lyric=LRC+'\n[09:00.00] 文件结束标识'))):
            self.fetch.obj.side_effect = [directory(track()), doc]
            self.assertIsNone(source.netease(self.fetch, self.meta))

    def test_retry_and_pause_preserved(self):
        self.fetch.obj.return_value = dict(code=503)
        with self.assertRaises(remote.Temporary):
            source.netease(self.fetch, self.meta)
        self.fetch.obj.side_effect = [directory(track()), remote.Paused()]
        with self.assertRaises(remote.Paused):
            source.netease(self.fetch, self.meta)

    def test_album_and_unique_recording(self):
        scenarios = [
            ((track(), track()), 45, True),
            ((track(), track(55)), 45, False),
            ((track(duration=151500), track(55, album={})), 45, True),
            ((track(album={}), track(55, album={}, duration=151000)), 45, False),
            ((track(album={}), track(55, album={}, duration=151200)), 45, True),
            ((track(album={}, duration=151500),), 45, False),
        ]
        for rows, key, unique in scenarios:
            self.fetch.obj.side_effect = [directory(*rows), DOCUMENT]
            with patch.object(remote, 'parse_text', return_value={'status':'synced'}) as parse:
                self.assertEqual(source.netease(self.fetch, self.meta)['record_id'], key)
                self.assertEqual(parse.call_args.kwargs['unique'], unique)

    def test_never_promote_second_choice_after_first_was_unavailable(self):
        self.fetch.obj.side_effect = [directory(track(), track(55)), dict(code=200, uncollected=True), DOCUMENT]
        with patch.object(remote, 'parse_text', return_value={'status':'static'}) as parse:
            self.assertEqual(source.netease(self.fetch, self.meta)['record_id'], 55)
            self.assertFalse(parse.call_args.kwargs['unique'])
