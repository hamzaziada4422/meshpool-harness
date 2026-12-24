"""Which files of a chat's folder a web page uses: what its tags, its styles and its scripts load.

A name that only stands in the text of the page, in a comment or in a sentence is not used by it. The folder may be the
person's own, and a sentence that names "salaries.xlsx" must never put that file into a zip they send on."""
from __future__ import annotations

import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness import bundle as B
from meshpool_harness.core import deliver as DL

PICTURE = {"png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "avif", "bmp"}
_PART = PICTURE | {"css", "js", "mjs", "cjs", "webmanifest", "woff", "woff2", "ttf", "otf", "eot", "wasm", "glb", "gltf", "vtt"}
_FILE = _PART | (set(DL.DELIVERABLE) - {"zip"}) | {"json", "html", "htm", "webm", "ogv", "ogg", "m4a", "xml"}
_READ = {"html", "htm", "css", "js", "mjs", "cjs", "svg", "json", "webmanifest"}
_LOADS = {"href", "xlink:href", "src", "srcset", "imagesrcset", "poster", "data", "background"}
_URL = re.compile(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)|@import\s+[\"']([^\"']+)[\"']", re.I)
_TOKEN = re.compile(r"//[^\n]*|/\*.*?\*/|\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'|`((?:\\.|[^`\\])*)`", re.S)
# What a script does with a file it loads: fetch("a.csv"), d3.csv("a.csv"), x.src = "a.png", import x from "a.js"
_CALL = r"(?:\bfetch|\bimport|\brequire|\bimportScripts|\bnew (?:URL|Request|Worker|Audio)|\.(?:csv|tsv|json|text|xml|html|get|getJSON|ajax|load|parse|addAll|register)|\.open\(\s*[\"']\w+[\"']\s*,)"
_BEFORE = re.compile(_CALL + r"\s*\(?\s*$|\b(?:from|import)\s*$|(?:\.(?:src|href|data|poster)|\b(?:src|href|url)[\"']?)\s*[:=]\s*$", re.I)
_NAMED = re.compile(r"\b([\w$]+)\s*=\s*$")


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs, self.inside = [], ""

    def handle_starttag(self, tag, attrs):
        self.inside = tag if tag in ("script", "style") else ""
        a = {k: v or "" for k, v in attrs}
        for k, v in a.items():
            if k in ("srcset", "imagesrcset"):       # a.png 1x, b.png 2x
                self.refs += [(x.split()[0], True) for x in v.split(",") if x.split()]
            elif k in _LOADS:
                self.refs.append((v, True))
            elif k == "style":
                self.refs += _css(v)
            elif k.startswith("data-") or (k == "content" and "image" in (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()):
                self.refs.append((v, False))
            elif k.startswith("on"):
                self.refs += _script(v)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.inside = ""

    def handle_endtag(self, tag):
        self.inside = ""

    def handle_data(self, data):
        if self.inside:
            self.refs += _css(data) if self.inside == "style" else _script(data)


def _css(text: str) -> list:
    return [(m.group(1) or m.group(2), True) for m in _URL.finditer(re.sub(r"/\*.*?\*/", " ", text, flags=re.S))]


def _html(text: str) -> list:
    p = _Tags()
    p.feed(text)
    p.close()
    return p.refs


def _script(text: str) -> list:
    """(name, is it loaded for certain) for each string of a script or a JSON file that is a name of its own."""
    out = []
    for m in _TOKEN.finditer(text):
        v = next((g for g in m.groups() if g is not None), None)
        if not v:
            continue                                 # a comment
        v = v.replace("\\/", "/")
        if "<" in v:                                 # markup written by the script
            out += _html(re.sub(r"\\([\"'`])", r"\1", v))
            continue
        before = text[max(0, m.start() - 80):m.start()]
        name = _NAMED.search(before)
        sure = bool(_BEFORE.search(before) or (name and re.search(_CALL + r"\s*\(?\s*" + re.escape(name.group(1)) + r"(?![\w$])", text)))
        out.append((v, sure))
        out += _css(v) if "url(" in v else []
    return out


def _refs(text: str, ext: str) -> list:
    return _css(text) if ext == "css" else _html(text) if ext in ("html", "htm", "svg") else _script(text)


def page_files(root, page: str, made=()) -> list[str]:
    """The page and every file of the chat's folder it uses, and what those use: paths in the folder. A document, a table
    or another page that the chat did not make (`made`: what it did) is in only when the page links to it or loads it."""
    root, out, todo = Path(root), [], [page]
    top = posixpath.dirname(page)
    while todo and len(out) < 2000:
        rel = todo.pop(0)
        if rel in out:
            continue
        out.append(rel)
        ext = _ext(rel)
        if ext not in _READ:
            continue
        try:
            if (root / rel).stat().st_size > 5_000_000:
                continue
            refs = _refs((root / rel).read_text(encoding="utf-8", errors="replace"), ext)
        except (OSError, AssertionError, ValueError):            # HTMLParser on a page that is no page
            continue
        for ref, sure in dict.fromkeys(refs):
            ref = unquote(re.split(r"[?#]", ref.strip())[0])
            if _ext(ref) not in _FILE or re.match(r"[a-z][a-z0-9+.-]*:|//", ref, re.I) or "\0" in ref:
                continue
            for base in dict.fromkeys((posixpath.dirname(rel), top)):       # a script's paths are read from the page
                p = posixpath.normpath(posixpath.join(base, ref.replace("\\", "/").lstrip("/")))
                if p.startswith("..") or p in out or p in todo or not own(p):
                    continue
                if not sure and p not in made and _ext(p) not in _PART:
                    continue
                try:
                    if (root / p).is_file() and not B._refused(root / p, root):
                        todo.append(p)
                        break
                except OSError:
                    continue
    return out


def own(rel: str) -> bool:
    """A file of the person's result: not hidden, not a tool's own folder, not an engine's build file."""
    from meshpool_harness.ui import workbench as W
    parts = rel.split("/")
    return bool(rel) and not rel.endswith("/") and not any(p.startswith(".") or p in DL._SKIP_DIRS for p in parts) \
        and not W.is_build_file(rel) and not DL._office_temp(rel)


def _ext(p) -> str:
    return str(p).rsplit(".", 1)[-1].lower() if "." in str(p) else ""
