# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests. Run python -B -m unittest -v test_tagcore from /app."""

import io
import json
import tempfile
import unittest
import enrichment
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TDRC, TRCK, USLT

import tagcore


class Tags(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "临时副本.tmp"

    def test_mp3(self):
        # Synthetic MPEG frame headers with zero payload, no music.
        data = (bytes.fromhex("ff fb 90 64") + bytes(413)) * 12
        self.path.write_bytes(data)
        before = tagcore.read_tags(self.path)
        self.assertEqual(before["title"], "")
        self.assertFalse(before["cover"] or before["lyrics"])
        self.assertGreater(before["duration"], 0)
        self.assertEqual(self.path.read_bytes(), data)
        tags = ID3()
        tags.add(APIC(mime="image/png", type=3, data=b"test-image"))
        tags.add(USLT(lang="zho", text="test-lyrics"))
        tags.add(TRCK(text="03/15"))
        tags.add(TDRC(text="2001"))
        tags.update_to_v23()
        tags.save(self.path, v2_version=3)
        fields = dict(title="新曲名", artist="甲与乙", album="专辑", albumArtist="乙", year="2023", track="4")
        tagcore.write_tags(self.path, fields | dict(cover=False, lyrics="", filename="ignored"))
        after = tagcore.read_tags(self.path)
        self.assertEqual({k: after[k] for k in fields}, fields)
        self.assertTrue(after["cover"] and after["lyrics"])
        saved = ID3(self.path)
        self.assertEqual(saved.version[:2], (2, 3))
        self.assertEqual(saved.getall("APIC")[0].data, b"test-image")
        self.assertEqual(saved.getall("USLT")[0].text, "test-lyrics")
        self.assertEqual(str(saved["TRCK"]), "4/15")
        self.assertTrue(self.path.read_bytes().endswith(data))

    def test_flac(self):
        # STREAMINFO only, stereo 16-bit 44.1 kHz, one second.
        info = ((44100 << 44) | (1 << 41) | (15 << 36) | 44100).to_bytes(8, "big")
        self.path.write_bytes(b"fLaC\x80\0\0\x22\x10\0\x10\0" + bytes(6) + info + bytes(16))
        self.assertEqual(tagcore.read_tags(self.path)["duration"], 1)
        audio = FLAC(self.path)
        audio["lyrics"] = "keep"
        audio["date"] = "2022-12-11"
        audio["artist"] = ["甲", "乙"]
        picture = Picture()
        picture.data = b"cover-bytes"
        picture.mime = "image/png"
        audio.add_picture(picture)
        audio.save()
        tagcore.write_tags(self.path, {"title": "曲目", "year": 2022, "track": 7,
                                        "artist": "甲, 乙", "albumArtist": "丙", "lyrics": "ignore"})
        result = tagcore.read_tags(self.path)
        self.assertEqual(result["albumArtist"], "丙")
        self.assertEqual(result["track"], "7")
        self.assertTrue(result["lyrics"] and result["cover"])
        saved = FLAC(self.path)
        self.assertEqual(saved["lyrics"], ["keep"])
        self.assertEqual(saved["date"], ["2022-12-11"])
        self.assertEqual(saved["artist"], ["甲", "乙"])
        self.assertEqual(saved.pictures[0].data, b"cover-bytes")

    def test_validation_precedes_writes(self):
        self.path.write_bytes(b"placeholder")
        tagcore.write_tags(self.path, {"title": "  ", "album": None, "lyrics": "", "cover": False})
        for invalid in ({"year": "202"}, {"track": "0"}, {"title": "a\x00b"}, {"artist": []}):
            with self.assertRaises(ValueError):
                tagcore.write_tags(self.path, {"album": "new"} | invalid)
        self.assertEqual(self.path.read_bytes(), b"placeholder")


def reply(data):
    stream=io.BytesIO(data)
    stream.headers=Message()
    stream.headers['Content-Type']='application/json'
    stream.status=200
    return stream


class Search(unittest.TestCase):
    def setUp(self):
        # Replace the HTTP transport itself. No test can make live requests.
        opener = patch.object(enrichment, "build_opener")
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)
        self.enterContext(patch.object(enrichment, '_NEXT',dict.fromkeys(enrichment._INTERVAL,0.)))
        self.enterContext(patch.object(enrichment.time,'sleep'))
        enrichment._store.cache_clear()
        self.addCleanup(enrichment._store.cache_clear)

    def test_itunes(self):
        song = dict(trackName="测试", artistName="甲", collectionName="专辑", collectionArtistName="乙",
                    releaseDate="2020-09-01T00:00:00Z", trackNumber=2, trackTimeMillis=130250,
                    previewUrl="ignored", artworkUrl100="ignored")
        self.open.return_value = reply(json.dumps({"results": [None, song, song]}).encode())
        self.assertEqual(tagcore.search_tags("测试", "甲"), [
            dict(source="iTunes", title="测试", artist="甲", album="专辑", albumArtist="乙",
                 year="2020", track="2", duration=130.25)])
        self.open.assert_called_once()
        query = parse_qs(urlsplit(self.open.call_args.args[0].full_url).query)
        self.assertEqual(query["country"], ["CN"])
        self.assertEqual(query["term"], ["测试 甲"])

    def test_chinese_catalogue_fallback(self):
        self.open.side_effect = [
            reply(b'{"resultCount":0,"results":[]}'),
            reply(b'{"resultCount":1,"results":[{"artistName":"artist","trackName":"track"}]}')]
        self.assertEqual(tagcore.search_tags("track","artist")[0]['title'], 'track')
        self.assertEqual(parse_qs(urlsplit(self.open.call_args.args[0].full_url).query)['country'],['HK'])

    def test_fallback(self):
        song = {"title": "样本", "artist-credit": [{"name": "甲", "joinphrase": " & "}, {"name": "乙"}],
                "length": 210000, "releases": [{"title": "唱片", "date": "2018",
                                                 "media": [{"track": [{"number": "3"}]}]}]}
        self.open.side_effect = [TimeoutError(), reply(json.dumps({"recordings": [song]}).encode())]
        self.assertEqual(tagcore.search_tags("样本", "甲"), [
            dict(source="MusicBrainz", title="样本", artist="甲 & 乙", album="唱片", albumArtist="",
                 year="2018", track="3", duration=210)])

    def test_empty_and_bad_responses(self):
        self.assertEqual(tagcore.search_tags("  ", ""), [])
        self.open.assert_not_called()
        self.open.side_effect = [reply(b"{" + bytes(768*1024)), reply(b"not JSON")]
        self.assertEqual(tagcore.search_tags("样本", ""), [])
        self.assertEqual(self.open.call_count, 2)
