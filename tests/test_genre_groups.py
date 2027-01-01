"""Genre shelves are read-only, exhaustive and reversible for facet queries."""
import unittest

from genre_groups import UNKNOWN, genre_label, groups


class GenreShelfTests(unittest.TestCase):
    def test_aliases(self):
        examples = {
            '流行': ('Pop', 'POP', 'pOp', 'ＰＯＰ', '[Pop', '(13)Pop', '国语流行 (台版)',
                   '國語流行', 'CPOP', 'J-Pop', 'Jpop', '华语流行音乐【Chinese Pop Music】',
                   'KPOP,Ballad', '팝 > 팝, 팝 > 어쿠스틱'),
            '电子': ('Electronic', 'Drum & Bass', 'Hardstyle', 'hard-trance', 'Pop-Dance',
                   'Progressive House / Trance / Downtempo / Deep House'),
            '摇滚': ('Rock', 'Slow Rock', 'Heavy Metal', 'Folk/Rock', '팝 락 (Pop Rock)'),
            '民谣': ('Folk; General Folk', 'Pop-Folk'),
            '说唱': ('Rap', 'Hip-Hop/Rap', 'Hip Hop'),
            '动漫与ACG': ('Anime', 'アニメ'),
            '影视与游戏原声': ('影视原声', '電影原聲帶', 'Soundtrack', 'Bandes originales de films'),
            '纯音乐与轻音乐': ('纯音乐', 'New age, Relax, Instrumental', 'Instrumental'),
            '节奏布鲁斯与灵魂乐': ('R&B', 'RnB', 'Soul, Acoustic', 'R&B/Soul'),
            '独立与另类': ('Alternative & Indie', 'Indie Pop, Alternative, Singer-Songwriter'),
        }
        for expected, aliases in examples.items():
            for value in (expected, *aliases):
                with self.subTest(value=value):
                    self.assertEqual(genre_label(value), expected)

    def test_no_guessing(self):
        for value in (None, 13, '', ' ', '__unknown__', '未核实', '未知流派', 'Other',
                      'Chinese', 'Asia', '华语组合', '演唱会', '13', 'misc', '流行歌曲分享',
                      '电子下载', 'Pop, random text', 'rock enthusiast', '广告/流行', 'Pop\x00',
                      'Pop' * 100, '乐队', 'Classic', '收藏', '流行歌曲【分享】', UNKNOWN):
            with self.subTest(value=value):
                self.assertEqual(genre_label(value), UNKNOWN)

    def test_group_totals_and_original_filter_keys(self):
        rows = [(' Pop ', '10'), ('__unknown__', 999), ('流行', 8), ('POP', 4),
                ('Folk', 2), ('Pop-Folk', 1), ('JPop', 5), ('Rock', 10), ('分享', 2),
                ('Rock', 1), ('', 3), (None, 2)]
        self.assertEqual(groups(iter(rows)), [
            ('流行', 27, (' Pop ', '流行', 'POP', 'JPop')),
            ('摇滚', 11, ('Rock',)),
            ('民谣', 3, ('Folk', 'Pop-Folk')),
            (UNKNOWN, 1006, ('__unknown__', '分享', '', None)),
        ])
        self.assertEqual(sum(g[1] for g in groups(rows)), sum(int(n) for _, n in rows))

    def test_stable_tie_break_and_no_empty_shelves(self):
        rows = [('Rock', 5), ('Jazz', 5), ('Pop', 0), ('Folk', -1)]
        self.assertEqual(groups(rows), groups(reversed(rows)))
        self.assertEqual(len(groups(rows)), 2)
        self.assertEqual(groups([]), [])


if __name__ == '__main__':
    unittest.main()
