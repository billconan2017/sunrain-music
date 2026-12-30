# SPDX-License-Identifier: GPL-3.0-only
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
import song_browser as browser


class SongBrowserTests(unittest.TestCase):
    listener = ('a', 'Alex')
    other = ('b', 'Bob')
    admin = ('c', 'Chris')

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        root = Path(home.name)
        self.db = str(root / 'player.db')
        paths = patch.multiple(browser, DATABASE=self.db, STORE=str(root / 'feedback.db'))
        paths.start()
        self.addCleanup(paths.stop)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE user(id,user_name,is_admin);
                INSERT INTO user VALUES ('a','Alex',0),('b','Bob',0),('c','Chris',1);
                CREATE TABLE user_library(user_id,library_id);
                INSERT INTO user_library VALUES ('a',1),('b',1);
                CREATE TABLE annotation(item_id,user_id,starred);
                INSERT INTO annotation VALUES ('one','a',1),('two','b',1);
                CREATE TABLE media_file(id,library_id,missing,title,artist,duration,
                    genre TEXT DEFAULT '',path TEXT DEFAULT 'folder/track.mp3',
                    tags TEXT DEFAULT '{}',album TEXT DEFAULT 'A',lyrics TEXT DEFAULT 'v1');
                INSERT INTO media_file(id,library_id,missing,title,artist,duration,genre) VALUES
                    ('one',1,0,'Alpha','Test',180,'Pop'),
                    ('two',1,0,'Beta','Test',210,'Pop'),
                    ('hidden',2,0,'Private','Test',60,'Rock'),
                    ('gone',1,1,'Removed','Test',90,'Rock');
            """)

    def test_type_hints_and_unknown(self):
        row = dict(tags=json.dumps({'genre':[{'value':'Rock'}]}), genre='',
                   title='Alpha', artist='Test', path='folder/x.mp3', album='')
        self.assertEqual(browser.classify(row), 'rock')
        row.update(tags='bad json', path='国风/x.mp3')
        self.assertEqual(browser.classify(row), 'guofeng')
        row.update(path='folder/x.mp3')
        self.assertEqual(browser.classify(row), 'other')

    def test_overlay_rechecks_credit_and_timing(self):
        from lyric_recheck import replacement
        ticks='\n'.join(f'[00:{i:02}.00] test-{i}' for i in (5,15,20,40))
        self.assertTrue(replacement(ticks,'A','B','C',60))
        self.assertIsNone(replacement('[ar:X]\n'+ticks,'A','B','C',60))
        self.assertIsNone(replacement(ticks,'A','B','C',35))

    def test_counts_and_filters_use_real_library_permissions(self):
        counts = browser.browse(self.listener, dbfile=self.db)
        self.assertEqual([(r['id'],r['count']) for r in counts], [('pop',2)])
        self.assertEqual(browser.browse(self.admin,'rock',{},self.db), ['hidden'])
        self.assertEqual(browser.browse(self.listener,'rock',{},self.db), [])
        self.assertEqual(browser.browse(self.listener,'pop',{'starred':'true'},self.db), ['one'])
        self.assertEqual(browser.browse(self.listener,'pop',{'title':'beta'},self.db), ['two'])
        self.assertEqual(browser.browse(self.listener,'pop',{'_sort':'duration','_order':'DESC'},self.db),
                         ['two','one'])
        with self.assertRaises(web.HTTPUnauthorized):
            browser.browse(('a','Chris'), dbfile=self.db)
        with self.assertRaises(web.HTTPBadRequest):
            browser.browse(self.listener,'invalid',{},self.db)

    def test_metadata_and_timeline_checks(self):
        def check(*times, **attributes):
            version = dict(synced=True, line=[{'start':t} for t in times])
            version.update(attributes)
            return browser.usable(version, 'Alpha', 'Test', 180)
        self.assertTrue(check(1200,150000,displayArtist='Test',displayTitle='Alpha'))
        self.assertTrue(check(0,synced=False))
        self.assertFalse(check(1200,150000,displayArtist='Someone'))
        self.assertFalse(check(1200,150000,displayTitle='Beta'))
        self.assertFalse(check(1200,182000))
        self.assertFalse(check(1200,154000,150000))
        self.assertFalse(check(1200,10000))
        self.assertFalse(check(1200,150000,offset=25000))
        self.assertFalse(check(1200,None))

    def test_feedback_only_affects_matching_owner_and_revision(self):
        def visible(name):
            versions = [{'synced':True,'line':[{'start':1200},{'start':150000}]}]
            envelope = {'status':'ok','lyricsList':{'structuredLyrics':versions}}
            data = browser.filter_lyrics({'subsonic-response':envelope}, 'one', name)
            return bool(data['subsonic-response']['lyricsList']['structuredLyrics'])
        with self.assertRaises(web.HTTPNotFound):
            browser.report(self.listener,'hidden')
        with self.assertRaises(web.HTTPNotFound):
            browser.report(self.admin,'gone')
        self.assertTrue(visible('Alex'))
        self.assertEqual(browser.report(self.listener,'one'), 'personal')
        self.assertFalse(visible('alex'))
        self.assertTrue(visible('Bob'))
        self.assertEqual(browser.report(self.admin,'one'), 'library')
        self.assertFalse(visible('Bob'))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE media_file SET lyrics='v2' WHERE id='one'")
        self.assertTrue(visible('Alex'))
        self.assertTrue(visible('Bob'))
