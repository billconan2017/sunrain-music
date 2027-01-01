# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the Android directory adapter against the same projection as the web."""
import unittest
from unittest.mock import patch
from aiohttp import web
import native
if __package__:
    from . import test_artist_aliases as source
else:
    import test_artist_aliases as source


class PhoneDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.case=source.ArtistAliasTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.db=self.case.db
        modules=patch.dict("sys.modules",fast_api=source.fast_api)
        modules.start()
        self.addCleanup(modules.stop)

    def test_native_artist_filters_and_order_match_browser(self):
        for n in range(20,29):self.case.add(n,'陈小样')
        for group in ('solo','band','ensemble','all'):
            for order in ('popular','name','count'):
                expected=self.case.api(artist_type=group,sort=order)['artists']
                got=native._directory(self.db,'','',0,60,group,order)
                self.assertEqual([r['name'] for r in expected],[r['id'] for r in got])
                self.assertEqual([r['artist_type'] for r in expected],[r['artist_type'] for r in got])
                self.assertEqual([r['count'] for r in expected],[r['count'] for r in got])
                self.assertEqual(got[1:3],native._directory(self.db,'','',1,2,group,order))
        self.assertEqual('陈奕迅',native._directory(self.db,'陳奕','C',0,60,'solo','popular')[0]['name'])
        self.assertTrue(native._artists(self.db,'','',0,60,True))
        for initial,group,order in [('9','solo','name'),('','staff','name'),('','solo','oops')]:
            with self.assertRaises(web.HTTPBadRequest):
                native._directory(self.db,'',initial,0,60,group,order)

    def test_video_filter_precedes_paging_and_never_includes_audio(self):
        self.case.add(17,'Sample','video',title='Testing')
        self.case.add(18,'Sample','video',title='Zebra')
        def titles(lang,start=0):
            return [r['title'] for r in native._rows(self.db,'video',start,1,studio=True,mv_lang=lang)]
        self.assertEqual(titles('zh'),['样本'])
        self.assertEqual(titles('en'),['Testing'])
        self.assertEqual(titles('en',1),['Zebra'])
        self.assertEqual(titles('other'),[])
        self.assertEqual(titles('',0),['样本'])
