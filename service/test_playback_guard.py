# SPDX-License-Identifier: GPL-3.0-only
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from multidict import MultiDict
from displaytags import _rewrite
from playback_guard import requested_ids, withdrawn


class PublicationGuardTest(unittest.TestCase):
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
