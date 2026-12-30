# SPDX-License-Identifier: GPL-3.0-only
"""Pure, synthetic tests for the standalone review workflow."""
import unittest
from dataclasses import replace

from review_core import Review, publication, screen, blocking


TAGS = {'title': '示例曲', 'artist': '示例歌手'}


def row(key, version='v1', **extra):
    return dict(id=key, audio_version=version, **extra)


def approved(key, group=None):
    return Review(key, 'v1', TAGS).approve('v1', confirmed_recording_id=group)


class Screening(unittest.TestCase):
    def test_legacy_short_titles_and_advertisements(self):
        for name in ('默','那英','迷漫'):
            legacy = name.encode('gbk').decode('latin1')
            self.assertEqual(blocking(TAGS | {'title':legacy}), {'title':'garbled'})
        for field in ('artist','title','composer','albumArtist','album'):
            self.assertIn(field, blocking(TAGS | {field:'samples.example.com-歌手'}))
        self.assertIn('artist', blocking(TAGS | {'artist':r'歌手甲\歌手乙'}))
        self.assertEqual(blocking(TAGS | {'title':'Été','album':'未知专辑'}), {})

    def test_fragmented_placeholders(self):
        for value in ('??&???', '---', '…', '／', 'N/A', 'NULL', '未知唱片集 (日期)'):
            self.assertEqual(screen(TAGS | {'artist': value}), {'artist': 'placeholder'})
        self.assertEqual(screen(TAGS | {'artist': '未确认???'}), {'artist': 'garbled'})

    def test_required_and_optional_fields(self):
        self.assertEqual(screen({'title': '  '}), {'title': 'missing', 'artist': 'missing'})
        self.assertEqual(screen(TAGS), {})
        self.assertEqual(screen(TAGS | {'album': '未知专辑'}), {'album': 'placeholder'})
        for name in ('音轨 12', 'Track_02', '【未命名】', '[Unknown Title]', '？？？'):
            with self.subTest(name=name):
                self.assertEqual(screen(TAGS | {'title': name}), {'title': 'placeholder'})

    def test_foreign_and_numeric_titles_stay_unchanged(self):
        for title in ('0', '00123', '１９８４', 'Track 09 and Beyond', 'Björk', '¡Qué más!',
                      'L’été', 'Łódź', '外文と日本語', '무제', 'Пример', 'أغنية', '🌙 2'):
            with self.subTest(title=title):
                item = Review('one', 'v1', {'title': title, 'artist': '123'})
                self.assertEqual(screen(item.tags), {})
                self.assertEqual(item.approve('v1').tags['title'], title)

    def test_symbols_alone_invalid_but_optional_issues_do_not_block_identity(self):
        for title in ('🌙', '★', '\u0301'):
            self.assertEqual(screen(TAGS | {'title': title}), {'title': 'invalid'})
        item = Review('one', 'v1', TAGS | {'album': '未分类专辑', 'albumArtist': '未知歌手'})
        self.assertEqual(item.approve('v1').status, 'approved')

    def test_garbled_text_is_flagged_without_rewriting_it(self):
        for title in ('示�例', '示\x02例', '\ue001', '\u200b', '甲\u200d乙', '列\ufeff表', '锟斤拷',
                      '示例'.encode('utf8').decode('latin1'),
                      '中文'.encode('gbk').decode('latin1'),
                      'Français'.encode('utf8').decode('latin1')):
            with self.subTest(title=title):
                item = Review('one', 'v1', TAGS | {'title': title})
                self.assertEqual(screen(item.tags), {'title': 'garbled'})
                self.assertEqual(item.tags['title'], title)
                with self.assertRaises(ValueError):
                    item.approve('v1')

    def test_malformed_optional_credit_blocks_only_until_corrected(self):
        for field in ('album', 'albumArtist', 'composer'):
            with self.subTest(field=field):
                item = Review('one', 'v1', TAGS | {field:'锟斤拷'})
                with self.assertRaises(ValueError):
                    item.approve('v1')
                self.assertEqual(item.edit('v1', {field:'修正'}).approve('v1').status, 'approved')


class ReviewFlow(unittest.TestCase):
    def test_suggestions_are_isolated_and_never_auto_approved(self):
        original = dict(TAGS)
        proposal = {'title': '建议曲名'}
        pending = Review('one', 'v1', original)
        candidate = pending.suggest('v1', proposal)
        original.clear()
        proposal.clear()
        self.assertEqual(candidate.tags['title'], TAGS['title'])
        self.assertEqual(candidate.candidate['title'], '建议曲名')
        for item in (pending, candidate):
            self.assertEqual(publication([row('one')], {'one': item}), ())
        with self.assertRaises(TypeError):
            candidate.candidate['title'] = '修改'
        reviewed = candidate.approve('v1')
        self.assertEqual(reviewed.tags['title'], '建议曲名')
        self.assertFalse(reviewed.candidate)
        self.assertEqual(publication([row('one')], {'one': reviewed}), (reviewed,))

    def test_reject_requires_manual_input_before_retry(self):
        item = Review('one', 'v1', {}).suggest('v1', {'title': '错误候选'})
        manual = item.reject('v1')
        self.assertEqual(manual.status, 'manual')
        self.assertFalse(manual.candidate)
        self.assertNotIn('title', manual.tags)
        with self.assertRaises(ValueError):
            manual.approve('v1')
        with self.assertRaises(ValueError):
            manual.suggest('v1', TAGS)
        edited = manual.edit('v1', {'title': '手填标题'})
        self.assertEqual(edited.status, 'pending')
        with self.assertRaises(ValueError):
            edited.approve('v1')
        second = edited.suggest('v1', {'artist': '候选歌手'})
        self.assertEqual(second.approve('v1').tags['title'], '手填标题')

    def test_versions_and_metadata_changes_invalidate_approval(self):
        pending = Review('one', 'v1', TAGS)
        with self.assertRaises(ValueError):
            pending.approve('v2')
        with self.assertRaises(ValueError):
            pending.suggest('v2', TAGS)
        item = approved('one', 'same')
        with self.assertRaises(ValueError):
            replace(item, audio_version='v2')
        for current in (row('one', 'v2'), {'id': 'one'}, row('different')):
            self.assertFalse(publication([current], {current['id']: item}))
        edited = item.edit('v1', {'album': '新专辑'})
        self.assertIsNone(edited.confirmed_recording_id)
        self.assertFalse(publication([row('one')], {'one': edited}))

    def test_invalid_or_ambiguous_identifiers_do_not_pass(self):
        with self.assertRaises(ValueError):
            Review('one', '', TAGS)
        with self.assertRaises(ValueError):
            approved('one', '  ')
        with self.assertRaises(ValueError):
            publication([row('one'), row('one')], {'one': approved('one')})
        with self.assertRaises(ValueError):
            Review('one', 'v1', TAGS).suggest('v1', {'confirmed_recording_id': 'x'})


class Publication(unittest.TestCase):
    def test_no_merging_from_similar_tags_or_unverified_group_hints(self):
        rows = [row(k, title='相同', duration=123, recording_id='same') for k in ('a', 'b', 'c')]
        reviews = {'a': approved('a'), 'b': approved('b'), 'c': approved('c', 'a')}
        self.assertEqual([r.track_id for r in publication(rows, reviews)], ['a', 'b', 'c'])

    def test_review_before_quality_and_no_physical_removal(self):
        rows = [row('a', extension='.mp3', kbps=128), row('b', extension='.mp3', kbps=320),
                row('c', extension='.flac'), row('d', 'v2', extension='.flac')]
        original_rows = [dict(r) for r in rows]
        reviews = {k: approved(k, 'same') for k in ('a', 'b', 'd')}
        reviews['c'] = Review('c', 'v1', TAGS).suggest('v1', {'album': '测试'})
        self.assertEqual(publication(rows, reviews), (reviews['b'],))
        reviews['c'] = reviews['c'].approve('v1', confirmed_recording_id='same')
        self.assertEqual(publication(rows, reviews), (reviews['c'],))
        self.assertEqual(rows, original_rows)
        self.assertEqual(len(reviews), 4)

    def test_equal_quality_result_does_not_depend_on_scan_order(self):
        rows = [row('a'), row('b')]
        reviews = {k: approved(k, 'same') for k in ('a', 'b')}
        self.assertEqual(publication(rows, reviews), publication(reversed(rows), reviews))
        self.assertEqual(len(publication(rows, reviews)), 1)
