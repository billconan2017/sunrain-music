# SPDX-License-Identifier: GPL-3.0-only
import unittest
from localtags import hints
from musictext import repair


def legacy(value, codec='gb18030'):
    return value.encode(codec).decode('latin1')


class MusicTextTests(unittest.TestCase):
    def test_strict_text(self):
        for codec in ('utf8', 'gb18030'):
            self.assertEqual(repair(legacy('夜晚的车站', codec)), '夜晚的车站')
        self.assertEqual(repair('今夜'.encode('utf8').decode('cp1252')), '今夜')
        self.assertEqual(repair(legacy('歌手甲、歌手乙')), '歌手甲、歌手乙')
        self.assertEqual(repair(legacy('A、B')), 'A、B')

    def test_disambiguate_by_filename(self):
        for s in ('慢慢', '流年'):
            p = 'library/演唱人 - ' + s + '.mp3'
            self.assertEqual(repair(legacy(s, 'big5'), 'title', p), s)
        self.assertEqual(repair(legacy('愛與誠', 'big5'), 'title', '歌手 - 爱与诚.mp3'), '爱与诚')
        self.assertEqual(repair(legacy('风'), 'title', '歌手 - 风.mp3'), '风')
        self.assertEqual(repair('X\x11','title','Artist - 测试标题.mp3','Artist'), '测试标题')
        self.assertEqual(repair(legacy('曲目 6'),'title','06 夜晚.flac'), '夜晚')
        self.assertEqual(repair('abc\x01','title',''), 'abc\x01')

    def test_leave_existing_metadata(self):
        for value in ('Beyoncé', 'Sigur Rós', 'Zoë', 'LØVE', '¡Qué más!', '渔舟唱晚', '夜·HQ·第一辑',
                      '¿Qué?', 'Frühstück', 'A-Lin', '宇多田ヒカル', '', None):
            self.assertEqual(repair(value,'title','一位歌手 - 不同名称.mp3'), value)

    def test_editor_distinguishes_filename_and_reversible_text(self):
        args={'path':'演唱人 - 月光.mp3','title':'X\x11','artist':legacy('演唱人')}
        v=hints(args)
        self.assertEqual(v['title'], '')
        self.assertEqual(v['predictedTitle'], '月光')
        self.assertEqual(v['artist'], '演唱人')
        self.assertEqual(args['title'], 'X\x11')
        self.assertEqual(hints(dict(args,title=legacy('月光')))['title'],'月光')
