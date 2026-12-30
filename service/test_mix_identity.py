# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic basenames only. No audio or provider calls."""
import unittest

from mix_identity import mix_fields


class MixIdentity(unittest.TestCase):
    def test_preserves_title_version_and_explicit_credit(self):
        for filename, artist, title in (
            ('Mp3_云岛Dj白鹭-午夜航线中文串烧V2.mp3', '云岛Dj白鹭', '午夜航线中文串烧V2'),
            ('03. DJ云雀 — 星河远行 (House Set 2020) B面.flac', 'DJ云雀', '星河远行 (House Set 2020) B面'),
            ('DJ蓝湾《薄雾清晨》海边混音专辑[独家].wav', 'DJ蓝湾', '《薄雾清晨》海边混音专辑[独家]'),
            ('DJ雾灯%20全英文旅客夜话慢摇串烧.mp3', 'DJ雾灯', '全英文旅客夜话慢摇串烧'),
            ('DJ North - Northern Lights Session Vol. 3.mp3', 'DJ North', 'Northern Lights Session Vol. 3'),
            ('Dj雾岛Remix2024风车小镇车载大碟A面.mp3', 'Dj雾岛', 'Remix2024风车小镇车载大碟A面'),
        ):
            with self.subTest(filename=filename):
                self.assertEqual(mix_fields(filename, 3611.8), dict(artist=artist, title=title))

    def test_tail_credits_do_not_select_an_individual_singer(self):
        for filename, artist, title in (
            ('风铃的夏日·示例歌手精选车载串烧-远港DJ雾桥.mp3','远港DJ雾桥','风铃的夏日·示例歌手精选车载串烧'),
            ('周末的月台·国语串烧（DJ松涛-Mix）.mp3','DJ松涛','周末的月台·国语串烧 (Mix)'),
            ('晚风起航慢摇串烧-DJ云雀Remix[独家].mp3','DJ云雀','晚风起航慢摇串烧 (Remix)[独家]'),
            ('【北方的旷野电音串烧】DJ白鹭.mp3','DJ白鹭','【北方的旷野电音串烧】'),
        ):
            with self.subTest(filename=filename):
                self.assertEqual(mix_fields(filename, 1800), dict(artist=artist,title=title))

    def test_timing_and_input_limits(self):
        name = 'DJ白鹭 - 远行日记慢摇串烧.mp3'
        for duration in (None, '1800', True, -1, 300, 900, float('nan'), float('inf'), 90000):
            with self.subTest(duration=duration):
                self.assertIsNone(mix_fields(name, duration))
        for malformed in (None, 1024, '', '目录/'+name, '目录\\'+name, '长'*321 + name):
            self.assertIsNone(mix_fields(malformed, 1800))

    def test_no_credit_guess_or_generic_title(self):
        for name in (
            '123456.mp3', '2025-月台夜话中文串烧.mp3', '歌者甲 - 旅行日记车载串烧.mp3',
            'DJ - 月台夜话慢摇串烧.mp3', 'DJ舞曲 - 月台夜话慢摇串烧.mp3',
            'DJ中文串烧-月台夜话车载专辑.mp3', 'DJHouse - 月台夜话电音专辑.mp3',
            'DJ123 - 月台夜话慢摇串烧.mp3', 'DJ白鹭-1234.mp3', 'DJ白鹭-2024全中文车载慢摇串烧.mp3',
            'DJ白鹭-迷雾单曲.mp3', 'DJ云雀VS DJ灯塔 - 远行夜话串烧.mp3',
            'DJ云雀-远行夜话车载串烧-DJ雾灯.mp3', 'DJ Blue Fog - Northern Lights Session.mp3',
        ):
            with self.subTest(name=name):
                self.assertIsNone(mix_fields(name, 3000))

    def test_no_ads_or_damaged_tags(self):
        for text in ('https://example.invalid', 'www.example.invalid', 'example.com',
                     'example.invalid', 'example%2Ecom',
                     '公众号', '微信', '广告', '免费下载', 'Q群123456789', '锟斤拷',
                     '\u200b', '�', 'A\x07B', '演示'.encode('utf8').decode('latin1')):
            with self.subTest(text=text):
                self.assertIsNone(mix_fields(f'DJ云雀-远方星火{text}车载串烧.mp3', 3600))
