# SPDX-License-Identifier: GPL-3.0-only
import json
import unittest

from lyric_review import review_lyrics


def review(text, **overrides):
    fields = dict(recording_id='甲', source_recording_id='甲', version=2,
                  source_version=2, duration_ms=5000)
    fields.update(overrides)
    return review_lyrics(text, **fields)


class LyricReviewTests(unittest.TestCase):
    def test_corrupted_input_has_no_display_lines(self):
        for data in ('甲\x00乙', '[00:01]甲\ufffd', '\ud800'):
            result = review(data)
            self.assertEqual(result['issues'], ['invalid_encoding'])
            self.assertFalse(result['lines'])

    def test_plain_is_read_only_and_has_no_fabricated_timestamps(self):
        result = review('\ufeff[ar:甲]\r\n乙\r\n丙')
        self.assertEqual(json.loads(json.dumps(result)), {
            'status': 'plain', 'read_only': True, 'issues': [],
            'lines': [{'start_ms': None, 'text': '乙'}, {'start_ms': None, 'text': '丙'}]})

    def test_expands_repeats_stably_with_global_offset(self):
        result = review('[00:01.2][00:03.456]甲\n[00:02.20][00:04]乙\n[00:02:20]丙\n[offset:+100]')
        self.assertEqual(result['status'], 'synced')
        self.assertEqual([(row['start_ms'], row['text']) for row in result['lines']],
                         [(1100, '甲'), (2100, '乙'), (2100, '丙'), (3356, '甲'), (3900, '乙')])
        self.assertEqual(review('[offset:-250]\n[00:00]乙')['lines'][0]['start_ms'], 250)

    def test_malformed_or_untrusted_timing_never_becomes_a_timeline(self):
        for text, issue in [
            ('[00:02]甲\n[00:01]乙', 'non_monotonic'),
            ('[00:02][00:01]甲', 'non_monotonic'),
            ('[00:00]甲\n[offset:1]', 'out_of_bounds'),
            ('[00:05]乙', 'out_of_bounds'),
            ('[00:60]甲', 'invalid_timestamp'),
            ('[00:01][00:02.1234]甲', 'invalid_timestamp'),
            ('[offset:甲]\n[00:00]乙', 'invalid_timestamp'),
            ('[offset:0]\n[offset:1]\n乙', 'conflicting_offsets'),
            ('[00:01]甲\n乙', 'mixed_format'),
            ('[00:01]' * 100 + '甲' * 6000, 'too_large'),
        ]:
            with self.subTest(issue=issue):
                self.assertEqual(review(text), {'status': 'review', 'read_only': True,
                                                'issues': [issue], 'lines': []})
        self.assertEqual(review('[00:01]甲', duration_ms=None)['issues'], ['invalid_duration'])
        self.assertEqual(review('[00:04.999]甲')['status'], 'synced')

    def test_wrong_recording_version_and_late_responses_are_not_displayed(self):
        for changes, status, issue in [
            ({'source_recording_id': '乙'}, 'mismatch', 'recording_mismatch'),
            ({'source_version': 3}, 'mismatch', 'version_mismatch'),
            ({'source_version': ' '}, 'review', 'missing_identity'),
            ({'request_id': 1, 'active_request_id': 2}, 'stale', 'request_changed'),
            ({'request_id': 1}, 'stale', 'request_changed'),
        ]:
            with self.subTest(changes=changes):
                self.assertEqual(review('甲', **changes), {'status': status, 'read_only': True,
                                                          'issues': [issue], 'lines': []})
        self.assertEqual(review('甲', request_id=2, active_request_id=2)['status'], 'plain')

    def test_instrumental_is_explicit_not_guessed_from_absent_text(self):
        for text in [None, '', '[ar:甲]\n[00:00]']:
            self.assertEqual(review(text)['status'], 'missing')
        self.assertEqual(review('乙', instrumental=True),
                         {'status': 'instrumental', 'read_only': True, 'issues': [], 'lines': []})


if __name__ == '__main__':
    unittest.main()
