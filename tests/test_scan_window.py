"""Speed must reflect actual audio scans, not MV imports or paused jobs."""
import os
import sqlite3
import sys
import unittest
from contextlib import ExitStack
from unittest.mock import patch

with ExitStack() as setup:
    setup.enter_context(patch.dict(os.environ, LAB_ORIGIN='http://localhost'))
    if os.name=='nt':
        setup.enter_context(patch.dict(sys.modules,fcntl=object()))
        for name in ('O_NOATIME','O_NOFOLLOW','O_DIRECTORY','O_CLOEXEC'):
            if not hasattr(os,name):
                setup.enter_context(patch.object(os,name,0,create=True))
    from fullserver import scan_window

class WindowTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE files(checked INTEGER,kind TEXT)')
        self.db.executemany('INSERT INTO files VALUES(?,?)',[(999,'audio')]*50+[(999,'video')]*9+
                            [(0,'audio'),(1200,'audio')])
        self.summary=dict(done=59,files=259,paused=False)
        self.rt=dict(heartbeat='992')
    def test_only_recent_audio(self):
        self.db.execute("INSERT INTO files VALUES(400,'audio')")
        result=scan_window(self.db,self.summary,self.rt,1000)
        self.assertEqual(result['audio_per_min'],5)
        self.assertEqual(result['remaining_min'],40)
    def test_unavailable(self):
        def remaining():
            return scan_window(self.db,self.summary,self.rt,1000)['remaining_min']
        self.assertIsNone(remaining())
        self.db.execute("INSERT INTO files VALUES(130,'audio')")
        self.summary['paused']=True
        self.assertIsNone(remaining())
        self.summary['paused']=False
        self.rt['heartbeat']='850'
        self.assertIsNone(remaining())
