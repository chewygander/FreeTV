import datetime as dt
import gzip
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from freetv_flatpak.catalogue import (ALL, Channel, LanguageIndex, Guide, Programme, atomic_bytes,
    download, get_playlist, guide_sources, parse_m3u, parse_xmltv, read_json, web_url, xmltv_time)

PLAYLIST='''#EXTM3U
#EXTINF:-1 tvg-id="ExampleOne.uk@HD" tvg-logo="https://example.com/logo.png" group-title="News",Example One, HD
#EXTVLCOPT:http-user-agent=TestPlayer
https://example.com/one.m3u8
#EXTINF:-1 tvg-id="ExampleOne.uk@HD" group-title="General",Example One
https://example.com/one.m3u8
#EXTINF:-1 tvg-id="ExampleTwo.fr" group-title="Culture",Example Two
https://example.com/two.m3u8
#EXTINF:-1 group-title="Bad",Local
http://127.0.0.1/test.m3u8
#EXTINF:-1 group-title="Bad",Private
https://test:secret@example.com/test.m3u8
'''
LANG='''#EXTM3U
#EXTINF:-1 tvg-id="ExampleOne.uk" group-title="English",Example One
https://example.com/one.m3u8
#EXTINF:-1 tvg-id="ExampleTwo.fr" group-title="French",Example Two
https://example.com/another.m3u8
'''
TEST_TIME=xmltv_time("20261222184000 +0000")
XML='''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tv SYSTEM "xmltv.dtd">
<tv>
<channel id="ExampleOne.uk"><display-name>Example One</display-name></channel>
<programme start="20261222190000 +0000" stop="20261222200000 +0000" channel="ExampleOne.uk"><title>Next Show</title></programme>
<programme start="20261222180000 +0000" stop="20261222190000 +0000" channel="ExampleOne.uk"><title>Live News</title><desc>News bulletin</desc></programme>
</tv>'''.encode()
class Core(unittest.TestCase):
    def test_m3u(self):
        result=parse_m3u(io.StringIO(PLAYLIST))
        self.assertEqual(len(result),2)
        c=result[0]
        self.assertEqual(c.name,"Example One, HD")
        self.assertEqual(c.groups,{"News","General"})
        self.assertEqual(c.headers,{"User-Agent":"TestPlayer"})
        self.assertEqual(c.country,"uk")
        self.assertEqual(c.display_id,"ExampleOne.uk")
        self.assertEqual(len(c.key),64)
    def test_language(self):
        result=parse_m3u(io.StringIO(PLAYLIST))
        lang=LanguageIndex(parse_m3u(io.StringIO(LANG)))
        self.assertTrue(lang.matches(result[0],"English"))
        self.assertTrue(lang.matches(result[1],"French"))
        self.assertFalse(lang.matches(result[0],"French"))
        self.assertTrue(all(lang.matches(c,ALL) for c in result))
    def test_xmltv(self):
        c=parse_m3u(io.StringIO(PLAYLIST))[0]
        for source in [XML,gzip.compress(XML)]:
            guide=parse_xmltv(source,TEST_TIME)
            now,nxt=guide.now_next(c,TEST_TIME)
            self.assertEqual((now.title,nxt.title),("Live News","Next Show"))
            self.assertEqual(now.description,"News bulletin")
            self.assertEqual(guide.now_next(c,now.stop)[0].title,"Next Show")
    def test_bad_xml(self):
        with self.assertRaises(ValueError):
            parse_xmltv(b'<!DOCTYPE tv [<!ENTITY test "hello">]><tv>&test;</tv>',TEST_TIME)
    def test_timezone(self):
        self.assertEqual(xmltv_time("20261222190000 +0100"),xmltv_time("20261222180000 +0000"))
    def test_sources(self):
        self.assertTrue(guide_sources("uk")[0][1].startswith("https://raw.githubusercontent.com/"))
        self.assertTrue(guide_sources("uk")[-1][1].endswith("epg_GB.xml.gz"))
        self.assertEqual(guide_sources("../"),[])
    def test_cache(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            with patch("freetv_flatpak.catalogue.download",return_value=PLAYLIST.encode()):
                rows,state=get_playlist(p,"category")
                self.assertEqual(state,"Updated")
                self.assertEqual(len(rows),2)
            with patch("freetv_flatpak.catalogue.download",side_effect=OSError("offline")):
                rows,state=get_playlist(p,"category",True)
                self.assertEqual(state,"Offline · cached")
                self.assertEqual(len(rows),2)
                rows,state=get_playlist(p,"language",True)
                self.assertFalse(rows)
            atomic_bytes(p/"settings.json",json.dumps({"language":"English"}).encode())
            self.assertEqual(read_json(p/"settings.json",{})["language"],"English")
    def test_url_constraints(self):
        self.assertFalse(web_url("file:///tmp/secret"))
        self.assertFalse(web_url("http://192.168.1.1/live"))
        self.assertFalse(web_url("https://user:pass@example.com/"))
        self.assertTrue(web_url("https://example.com/live.m3u8"))
if __name__=="__main__":
    unittest.main()
