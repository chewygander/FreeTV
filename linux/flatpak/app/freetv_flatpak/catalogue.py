"""Public IPTV catalogue, safe bounded caching and XMLTV matching."""
from __future__ import annotations

import collections
import datetime as dt
import gzip
import hashlib
import io
import ipaddress
import json
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

BASE = "https://iptv-org.github.io/iptv/index."
MODES = {"Categories": "category", "Countries": "country", "Languages": "language"}
ATTR = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"')
LANG_CODES = {"English":"en,eng","French":"fr,fra,fre","German":"de,deu,ger","Spanish":"es,spa",
              "Italian":"it,ita","Portuguese":"pt,por","Arabic":"ar,ara","Polish":"pl,pol",
              "Turkish":"tr,tur","Russian":"ru,rus","Japanese":"ja,jpn","Korean":"ko,kor",
              "Chinese":"zh,zho,chi","Hindi":"hi,hin","Dutch":"nl,nld,dut","Welsh":"cy,cym,wel",
              "Irish":"ga,gle","Greek":"el,ell,gre","Ukrainian":"uk,ukr","Swedish":"sv,swe",
              "Danish":"da,dan","Norwegian":"no,nor","Finnish":"fi,fin","Czech":"cs,ces,cze",
              "Romanian":"ro,ron,rum","Hungarian":"hu,hun","Urdu":"ur,urd","Persian":"fa,fas,per"}
ALL = "All languages"

def web_url(s: str, *, https_only=False) -> bool:
    try:
        p = urllib.parse.urlsplit(s)
        valid=bool(p.hostname and p.scheme in (("https",) if https_only else ("https","http"))
                    and not p.username and not p.password and not any(ord(x)<32 for x in s))
        if not valid or p.hostname.lower() in ("localhost","localhost.localdomain") or p.hostname.endswith(".local"):
            return False
        try:
            return ipaddress.ip_address(p.hostname).is_global
        except ValueError:
            return True
    except ValueError:
        return False

@dataclass
class Channel:
    name: str
    id: str
    logo: str
    url: str
    groups: set[str] = field(default_factory=set)
    headers: dict[str,str] = field(default_factory=dict)
    @property
    def key(self):
        return hashlib.sha256(self.url.encode()).hexdigest()
    @property
    def country(self):
        m = re.search(r"\.([a-z]{2})(?:@|$)", self.id, re.I)
        return m.group(1).lower() if m else ""
    @property
    def display_id(self):
        return self.id.split("@")[0]

def parse_m3u(source):
    entries = {}
    attrs = None
    name = ""
    headers = {}
    for raw in source:
        line = raw.lstrip("\ufeff").strip()
        if line.startswith("#EXTINF:"):
            quotes = False
            cut = len(line)
            for i, c in enumerate(line):
                if c == '"':
                    quotes = not quotes
                elif c == "," and not quotes:
                    cut = i
                    break
            attrs = {k.lower():v.strip() for k,v in ATTR.findall(line[:cut])}
            name = line[cut+1:].strip() or attrs.get("tvg-name","")
            headers = {}
        elif attrs is not None and line.startswith("#EXTVLCOPT:"):
            option, _, value = line[11:].partition("=")
            # Preserve only the standard, non-secret user-agent setting.
            if option.lower() == "http-user-agent" and value and len(value)<512:
                headers["User-Agent"] = value
        elif attrs is not None and line and not line.startswith("#"):
            if web_url(line):
                groups = {g.strip() for g in attrs.get("group-title","").split(";") if g.strip()} or {"Uncategorised"}
                logo = attrs.get("tvg-logo","")
                if line in entries:
                    entries[line].groups.update(groups)
                else:
                    entries[line] = Channel(name or attrs.get("tvg-id") or "Unnamed channel",
                                             attrs.get("tvg-id",""), logo if web_url(logo,https_only=True) else "",
                                             line, groups, headers.copy())
            attrs = None
    return sorted(entries.values(), key=lambda c:c.name.casefold())

class LanguageIndex:
    def __init__(self, channels=()):
        self.ids=collections.defaultdict(set)
        self.urls=collections.defaultdict(set)
        self.names=set()
        for c in channels:
            self.names.update(c.groups)
            self.urls[c.url].update(c.groups)
            if c.id:
                self.ids[c.id].update(c.groups)
                self.ids[c.display_id].update(c.groups)
    def matches(self, channel, language):
        if not language or language == ALL:
            return True
        g=self.urls.get(channel.url) or self.ids.get(channel.id) or self.ids.get(channel.display_id) or set()
        return language in g

def atomic_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd, tmp=tempfile.mkstemp(prefix=".freetv-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def read_json(path: Path, default):
    try:
        obj=json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj,type(default)) else default
    except (OSError,ValueError):
        return default

def download(url, max_bytes, timeout=20):
    request=urllib.request.Request(url,headers={"User-Agent":"freeTV-Linux/1.0"})
    with urllib.request.urlopen(request,timeout=timeout) as f:
        # Public HTTPS endpoints are required for downloaded metadata.
        if not web_url(f.geturl(),https_only=True):
            raise ValueError("Non-HTTPS metadata redirect")
        data=f.read(max_bytes+1)
        if len(data)>max_bytes:
            raise ValueError("Download too large")
        return data

def fresh(path, age):
    try:
        return time.time()-path.stat().st_mtime < age and path.stat().st_size>0
    except OSError:
        return False

def read_playlist(path):
    try:
        with path.open(encoding="utf-8",errors="replace") as f:
            return parse_m3u(f)
    except OSError:
        return []

def get_playlist(cache, mode, refresh=False):
    if mode not in MODES.values():
        raise ValueError("Unknown catalogue")
    path=cache/f"{mode}.m3u"
    old=read_playlist(path)
    if old and not refresh and fresh(path,21600):
        return old,"Cached"
    try:
        raw=download(BASE+mode+".m3u",40*1024*1024)
        parsed=parse_m3u(io.StringIO(raw.decode("utf-8",errors="replace")))
        if not parsed:
            raise ValueError("Empty playlist")
        atomic_bytes(path,raw)
        return parsed,"Updated"
    except (OSError,ValueError):
        return old,"Offline · cached" if old else "Could not download catalogue"

def xmltv_time(value):
    value=value.strip()
    if not value:
        raise ValueError("Missing time")
    parts=value.split()
    raw=parts[0]
    stamp=dt.datetime.strptime(raw[:14],"%Y%m%d%H%M%S")
    tz=dt.timezone.utc if len(parts)==1 else dt.datetime.strptime(parts[1],"%z").tzinfo
    return stamp.replace(tzinfo=tz).timestamp()

def normal(s):
    return re.sub(r"[^a-z0-9]+","",s.casefold())

@dataclass(frozen=True)
class Programme:
    start: float
    stop: float
    title: str
    description: str = ""
    def local_time(self):
        return dt.datetime.fromtimestamp(self.start).strftime("%H:%M")

class Guide:
    def __init__(self, programmes=None, names=None):
        self.programmes=programmes or {}
        self.aliases=collections.defaultdict(set)
        for k, labels in (names or {}).items():
            for label in [k,*labels]:
                self.aliases[normal(label)].add(k)
        self.by_id={k.casefold():k for k in self.programmes}
    def match(self, channel):
        for query in (channel.id,channel.display_id):
            if query.casefold() in self.by_id:
                return self.by_id[query.casefold()]
        for query in (channel.display_id,channel.name):
            options=self.aliases.get(normal(query),set()) & self.programmes.keys()
            if len(options)==1:
                return next(iter(options))
        return None
    def now_next(self, channel, when=None):
        when=time.time() if when is None else when
        p=self.programmes.get(self.match(channel),[])
        current=next((pr for pr in p if pr.start<=when<pr.stop),None)
        threshold=current.stop if current else when
        upcoming=next((pr for pr in p if pr.start>=threshold),None)
        return current,upcoming

class LimitedReader:
    def __init__(self, obj, limit):
        self.obj=obj
        self.left=limit
    def read(self,n=-1):
        n=self.left+1 if n<0 else min(n,self.left+1)
        data=self.obj.read(n)
        self.left-=len(data)
        if self.left<0:
            raise ValueError("Guide exceeds decompression limit")
        return data

def parse_xmltv(raw: bytes, when=None):
    when=time.time() if when is None else when
    inp=io.BytesIO(raw)
    if raw.startswith(b"\x1f\x8b"):
        inp=gzip.GzipFile(fileobj=inp)
    limited=LimitedReader(inp,96*1024*1024)
    # ElementTree does not retrieve external resources. Reject a DTD explicitly
    # before parsing to avoid expansion or unexpected entity definitions.
    start=limited.read(4096)
    # A simple external XMLTV DTD is common; strip it without loading it.
    start=re.sub(rb"""<!DOCTYPE\s+tv(?:\s+SYSTEM\s+['"][^'"<>]+['"])?\s*>""",b"",start,flags=re.I)
    if b"<!DOCTYPE" in start.upper() or b"<!ENTITY" in start.upper():
        raise ValueError("Unsupported XML declaration")
    # Prime a stream with the first bytes, then parse with a size bound.
    parser=ET.XMLPullParser(events=("start","end"))
    programs=collections.defaultdict(list)
    names={}
    stack=[]
    def events():
        for event, elem in parser.read_events():
            if event=="start":
                stack.append(elem)
                continue
            if len(stack)==2 and elem.tag=="channel":
                names[elem.get("id","")]=[el.text or "" for el in elem.findall("display-name")]
            if len(stack)==2 and elem.tag=="programme":
                try:
                    a=xmltv_time(elem.get("start","")); b=xmltv_time(elem.get("stop",""))
                    title=(elem.findtext("title") or "").strip()
                    if title and b>a and b>when-86400 and a<when+7*86400:
                        programs[elem.get("channel","")].append(Programme(a,b,title,(elem.findtext("desc") or "").strip()[:1200]))
                except (ValueError,OverflowError):
                    pass
            if len(stack)==2:
                stack[0].remove(elem)
                elem.clear()
            if stack:
                stack.pop()
    parser.feed(start); events()
    while True:
        chunk=limited.read(65536)
        if not chunk:
            break
        parser.feed(chunk); events()
    parser.close(); events()
    return Guide({k:sorted(p,key=lambda x:x.start) for k,p in programs.items()},names)

def guide_sources(country):
    if not re.fullmatch("[a-z]{2}",country):
        return []
    result=[]
    if country in ("uk","gb"):
        result.append(("freeview","https://raw.githubusercontent.com/dp247/Freeview-EPG/master/epg.xml"))
        country="gb"
    if country=="us":
        result.append(("kanya-us","https://epg.kanya.io/us/guide.xml.gz"))
    result.append(("epg-"+country,"https://epg.pw/xmltv/epg_"+country.upper()+".xml.gz"))
    return result

def get_guides(cache,country,refresh=False):
    guides=[]
    for name,url in guide_sources(country):
        path=cache/(name+".xml")
        data=None
        if path.exists():
            try:
                data=path.read_bytes()
            except OSError:
                pass
        if refresh or data is None or not fresh(path,6*3600):
            try:
                updated=download(url,40*1024*1024,18)
                guide=parse_xmltv(updated)
                if not guide.programmes: raise ValueError("Guide has no usable listings")
                atomic_bytes(path,updated)
                guides.append(guide)
                continue
            except (OSError,ValueError,ET.ParseError,EOFError):
                pass
        if data:
            try:
                guides.append(parse_xmltv(data))
            except (OSError,ValueError,ET.ParseError,EOFError):
                pass
    return guides
