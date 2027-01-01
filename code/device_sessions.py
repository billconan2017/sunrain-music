# SPDX-License-Identifier: GPL-3.0-only
"""Long-lived Android device grants. Never store a usable device or playback token."""
from contextlib import closing, contextmanager
from hashlib import sha256
import os
import sqlite3
import stat


def fingerprint(value):
    return sha256(value.encode('utf-8')).digest()


class DeviceSessions:
    """Separate from the catalog writer. Each operation runs on a worker thread."""
    def __init__(self, path):
        self.path = path

    @contextmanager
    def _db(self):
        if self.path.is_symlink():
            raise OSError('Invalid device database')
        flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise OSError('Invalid device database')
            if os.name == 'posix' and stat.S_IMODE(info.st_mode) != 0o600:
                os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS grants(
                digest BLOB PRIMARY KEY, user TEXT NOT NULL, admin INTEGER NOT NULL,
                revision INTEGER NOT NULL, identity BLOB NOT NULL) WITHOUT ROWID""")
            yield db

    def add(self, digest, account):
        with self._db() as db:
            # A reset or a replacement of the account invalidates all old grants.
            # Other signed-in devices on this revision remain independent.
            db.execute("""DELETE FROM grants WHERE user=? AND
                          (admin<>? OR revision<>? OR identity<>?)""", account)
            db.execute("INSERT INTO grants VALUES(?,?,?,?,?)", (digest, *account))

    def lookup(self, digest):
        with self._db() as db:
            return db.execute("""SELECT user,admin,revision,identity FROM grants
                                 WHERE digest=?""", (digest,)).fetchone()

    def remove(self, digest):
        with self._db() as db:
            db.execute("DELETE FROM grants WHERE digest=?", (digest,))
