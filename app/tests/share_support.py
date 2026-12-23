"""Shared set-up for the export tests (test_share_export.py, test_share_page.py): a chat with a given record, and the
two routes asked the way the page asks them."""
from __future__ import annotations

import json
import re
import struct
import threading
import unicodedata
import urllib.error
import urllib.request
import zipfile
import zlib
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from lxml import etree
from lxml import html as LH

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def png(w=40, h=30, rgb=(20, 90, 160)) -> bytes:
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))   # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b""))


@pytest.fixture
def down(tmp_path, monkeypatch):
    d = tmp_path / "Downloads"
    monkeypatch.setenv("MH_DOWNLOADS_DIR", str(d))
    return d


@pytest.fixture
def ask(A, down):  # noqa: F811 - A comes from test_ws09_turns
    """ask("/api/share/save", chat=..., format=...) -> (status, answer)"""
    from meshpool_harness.ui import server as S
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, /, **body):
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{path}", method="POST",
                                     data=json.dumps(body).encode(),
                                     headers={"X-Meshpool-Token": S.TOKEN, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    yield call
    httpd.shutdown()
    httpd.server_close()


def chat(A, *events, title="Bakery plan", incognito=False):  # noqa: F811
    """An open chat whose record is these events: a string is an answer, ("ask", text) a question, a dict an event."""
    from test_ws09_turns import mk
    s = mk(A)
    s.incognito = incognito
    evs = []
    for e in events:
        if isinstance(e, str):
            e = {"type": "assistant", "text": e, "streamed": False}
        elif isinstance(e, tuple):
            e = {"type": "user", "text": e[1]}
        evs.append(dict(e, i=len(evs), t=1_760_000_000 + len(evs)))
    s.events = evs
    A.LIVE[s.id] = s
    A.write_meta(s.id, title=title, renamed=True, **({"incognito": True} if incognito else {}))
    return s


def one(A, reply, question="What about it?", **kw):  # noqa: F811
    return chat(A, ("ask", question), reply, {"type": "turn_end"}, **kw)


class Html:
    def __init__(self, path):
        self.raw = Path(path).read_text(encoding="utf-8")
        self.root = LH.document_fromstring(self.raw.encode("utf-8"), parser=LH.HTMLParser(encoding="utf-8"))

    def all(self, xp):
        return self.root.xpath(xp)

    @property
    def text(self) -> str:
        """What a reader sees: no style sheet, no script, no hidden copy of a formula."""
        r = LH.fromstring(etree.tostring(self.root, encoding="unicode", method="html"))
        for e in r.xpath("//head | //style | //script | //*[local-name()='annotation']"):
            e.drop_tree()
        return re.sub(r"\s+", " ", r.text_content())


class Docx:
    def __init__(self, path):
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            self.parts = {n: z.read(n) for n in z.namelist()}
        self.body = etree.fromstring(self.parts["word/document.xml"])
        self.rels = etree.fromstring(self.parts["word/_rels/document.xml.rels"])
        st = etree.fromstring(self.parts["word/styles.xml"])
        self.names = {s.get(W + "styleId"): s.find(W + "name").get(W + "val") for s in st.iter(W + "style")}
        import docx
        docx.Document(str(path))                       # it opens

    def tags(self, name):
        return list(self.body.iter(W + name))

    @staticmethod
    def words(el) -> str:
        return "".join(t.text or "" if t.tag != W + "br" else "\n" for t in el.iter(W + "t", M + "t", W + "br"))

    def paragraphs(self):
        """[(style name, text, element)], the ones inside tables too."""
        out = []
        for p in self.tags("p"):
            s = p.find(f"{W}pPr/{W}pStyle")
            out.append((self.names.get(s.get(W + "val"), "") if s is not None else "Normal", self.words(p), p))
        return out

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(t for _, t, _ in self.paragraphs()))

    @property
    def links(self) -> set:
        return {r.get("Target") for r in self.rels if r.get("Type", "").endswith("/hyperlink")}

    @property
    def media(self) -> list:
        return [n for n in self.parts if n.startswith("word/media/")]


def pdf(path):
    """(pages, the text, the page size in points)"""
    import pypdf
    r = pypdf.PdfReader(str(path))
    t = unicodedata.normalize("NFKC", "\n".join(p.extract_text() or "" for p in r.pages))
    box = r.pages[0].mediabox
    return r, re.sub(r"[ \t]+", " ", t), (round(float(box.width)), round(float(box.height)))


OPEN = {"html": Html, "docx": Docx}


def everything(path) -> str:
    """Every word in a file, seen or not (properties, comments, attributes), for "this must not be in it"."""
    p = Path(path)
    if p.suffix == ".html":
        return p.read_text(encoding="utf-8")
    if p.suffix == ".docx":
        with zipfile.ZipFile(p) as z:
            return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if not n.startswith("word/media/"))
    r, t, _ = pdf(p)
    return t + "\n" + json.dumps({k: str(v) for k, v in (r.metadata or {}).items()}, ensure_ascii=False)
