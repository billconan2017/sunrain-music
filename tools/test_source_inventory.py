import os
import tempfile
import unittest
from pathlib import Path

from source_inventory import inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "音频" / "歌手"
        self.folder.mkdir(parents=True)

    def test_only_declared_trees(self):
        (self.folder / "A.flac").write_bytes(b"dummy")
        (self.folder / "A.lrc").write_bytes(b"dummy")
        (self.folder / "B.mp4").write_bytes(b"dummy")
        (self.root / "视频").mkdir()
        (self.root / "视频" / "A.mp4").write_bytes(b"dummy")
        (self.root / "待核对").mkdir()
        (self.root / "待核对" / "A.mp3").touch()
        result = list(inventory(self.root))
        self.assertCountEqual([r.get("kind",r["state"]) for r in result],["audio","attachment","misplaced","video"])
        self.assertEqual(result[0]["category"], "歌手")
        self.assertEqual(result, list(inventory(self.root)))

    def test_links_are_not_new_recordings(self):
        a = self.folder / "a.mp3"
        a.write_bytes(b"fixture")
        os.link(a, self.folder / "b.mp3")
        (self.folder / "bad.mp3").touch()
        (self.folder / "c.mp3.part").touch()
        self.assertCountEqual([r["state"] for r in inventory(self.root)],["indexed","alias","empty","incomplete"])

    def test_unavailable_is_not_empty(self):
        with self.assertRaises(ValueError):
            list(inventory(self.folder))

    def test_symlink_not_followed(self):
        try:
            (self.folder / "loop").symlink_to(self.root, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))
        self.assertEqual([r["state"] for r in inventory(self.root)], ["symlink"])
