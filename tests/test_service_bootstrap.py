"""Synthetic bootstrap tests. Do not use any real library or account data."""
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import bootstrap
from listener_store import ListenerStore, derive


class Provisioning(unittest.TestCase):
    def test_owner_only(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            owner = tmp/'owner.json'
            pw = 'T'+secrets.token_hex(3)[:5]
            name = 'tester'
            fields = {'DATA':tmp, 'ACCOUNT':owner, 'ROOTS':tmp/'source-roots.json'}
            with patch.multiple(bootstrap, **fields), patch('sys.stdin.isatty',return_value=True), \
                 patch('builtins.input',return_value=name), patch('getpass.getpass',return_value=pw):
                with patch('getpass.getpass',return_value=pw[:5]):
                    with self.assertRaises(SystemExit):
                        bootstrap.initialize({})
                self.assertFalse(owner.exists())
                bootstrap.initialize({})
                with self.assertRaises(SystemExit):
                    bootstrap.initialize({})
                self.assertNotIn(pw, owner.read_text())
                auth = json.loads(owner.read_text())
                self.assertEqual(auth['digest'],derive(pw,auth['salt']))
                db = sqlite3.connect(':memory:')
                db.row_factory = sqlite3.Row
                try:
                    store = ListenerStore(db,tmp,tmp)
                    self.assertEqual(store.roles,{name:(True,1)})
                finally:
                    db.close()

    def test_mount_must_be_readonly(self):
        from types import SimpleNamespace
        with patch('pathlib.Path.stat',return_value=SimpleNamespace(st_mode=0o40755,st_dev=2,st_ino=101)), \
             patch('os.statvfs',create=True,return_value=SimpleNamespace(f_flag=0)), \
             patch('os.ST_RDONLY',1,create=True):
            with self.assertRaises(SystemExit):
                bootstrap.roots()

    def test_mounts_must_be_distinct(self):
        from types import SimpleNamespace
        with patch('pathlib.Path.stat',return_value=SimpleNamespace(st_mode=0o40755,st_dev=2,st_ino=101)), \
             patch('os.statvfs',create=True,return_value=SimpleNamespace(f_flag=1)), \
             patch('os.ST_RDONLY',1,create=True):
            with self.assertRaises(SystemExit):
                bootstrap.roots()

