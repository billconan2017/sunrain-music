# SPDX-License-Identifier: GPL-3.0-only
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from multidict import MultiDict
from displaytags import _rewrite
from playback_guard import requested_ids, withdrawn, covered_albums
from unittest.mock import patch


class PublicationGuardTest(unittest.TestCase):
    def test_real_art_and_stock_art(self):
        with tempfile.TemporaryDirectory() as home:
            database = str(Path(home)/'test.db')
            db = sqlite3.connect(database)
            db.execute('CREATE TABLE media_file(album_id,folder_id,missing,has_cover_art)')
            db.execute('CREATE TABLE folder(id,image_files)')
            db.executemany('INSERT INTO media_file VALUES(?,?,?,?)', [
                ('a',1,0,1), ('b',2,0,0), ('c',1,0,0), ('c',1,1,1)])
            db.executemany('INSERT INTO folder VALUES(?,?)', [(1,'[]'), (2,'["cover.jpg"]')])
            db.commit()
            db.close()
            self.assertEqual(covered_albums('abc',database), {'a','b'})
        data = {'subsonic-response':{'status':'ok','albumList2':{'album':[
            {'id':'a','coverArt':'al-a'}, {'id':'c','coverArt':'al-c'}]}}}
        with patch('displaytags.covered_albums', return_value={'a'}):
            result = _rewrite('getAlbumList2', json.dumps(data), lambda ids:set())
        items = json.loads(result)['subsonic-response']['albumList2']['album']
        self.assertEqual(items, [{'id':'a','coverArt':'al-a'}, {'id':'c'}])

    def test_ids(self):
        args = MultiDict(id='a')
        self.assertEqual(requested_ids('/rest/getLyricsBySongId.view', args, b'id=b'), {'a','b'})
        self.assertEqual(requested_ids('/rest/getCoverArt', MultiDict(id='mf-song_0'), None), {'song'})
        self.assertEqual(requested_ids('/api/song/a', args, None), {'a'})
        self.assertEqual(requested_ids('/rest/search3', args, None), set())

    def test_retired_and_unscanned(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            database = str(root/'history.db')
            db = sqlite3.connect(database)
            db.execute('CREATE TABLE media_file(id TEXT, path TEXT, missing INTEGER)')
            db.executemany('INSERT INTO media_file VALUES(?,?,?)', [
                ('a','gone',1), ('b','just-retired',0), ('c','active',0), ('d','../unsafe',0)])
            db.commit()
            db.close()
            (root/'active').symlink_to('source')
            self.assertEqual(withdrawn('abcde',database,root), set('abd'))

    def test_old_playlist_keeps_valid_items(self):
        raw = json.dumps({'subsonic-response':{'status':'ok','playlist':{
            'name':'list','entry':[{'id':'show'}, {'id':'hide'}]}}})
        out = _rewrite('getPlaylist', raw, lambda ids: ids & {'hide'})
        playlist = json.loads(out)['subsonic-response']['playlist']
        self.assertEqual(playlist, {'name':'list','entry':[{'id':'show'}]})
