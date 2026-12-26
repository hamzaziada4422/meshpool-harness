"""The zip and XML side of review_edits: an Office file opened so that one part can change while every other part stays
byte for byte, and pieces (a paragraph, a shape, a slide, a sheet) can be copied in from an earlier version of the file
with what they refer to."""
from __future__ import annotations

import copy
import difflib
import io
import posixpath
import re
import zipfile

from lxml import etree

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
MAX_XML = 150_000_000                 # unpacked size of the whole file; bigger is listed without its changes
SHARED = ("slideLayout", "slideMaster", "theme", "notesMaster", "styles", "settings", "fontTable")     # never copied in twice


class Conflict(Exception):
    """This change cannot go back alone: the spot no longer holds what the agent left."""

    def __init__(self, why: str = "edited"):
        super().__init__(why)
        self.why = why


def local(el) -> str:
    return el.tag.rpartition("}")[2] if isinstance(el.tag, str) else ""


def rtype(rel) -> str:
    return (rel.get("Type") or "").rpartition("/")[2]


def noise(key: str) -> bool:
    """An attribute editors write anew on every save."""
    space, _, name = key.rpartition("}")
    return name.startswith("rsid") or name in ("dirty", "err", "smtClean", "smtId") or bool(space) and name in ("paraId", "textId")


def canon(el, drop=()) -> bytes:
    """An element as text to compare: without the ids editors renew on every save, and without the children in `drop`."""
    el = copy.deepcopy(el)
    for x in list(el.iter()):
        if not isinstance(x.tag, str) or local(x) in drop or local(x) in ("proofErr", "lastRenderedPageBreak", "extLst"):
            if x is not el and x.getparent() is not None:
                x.getparent().remove(x)
            continue
        for k in list(x.attrib):
            if noise(k):
                del x.attrib[k]
        if x.text and not x.text.strip() and len(x):
            x.text = None
        if x.tail and not x.tail.strip():
            x.tail = None
    el.tail = None
    return etree.tostring(el, method="c14n", exclusive=True)


class Package:
    def __init__(self, data: bytes):
        self.z = zipfile.ZipFile(io.BytesIO(data))
        self.infos = {i.filename: i for i in self.z.infolist()}
        if sum(i.file_size for i in self.infos.values()) > MAX_XML:
            raise ValueError("too large to compare")
        self.new: dict = {}                                       # part -> bytes, for parts replaced or added
        self.trees: dict = {}
        self.dirty: set = set()
        self.gone: set = set()

    # ---- parts
    def names(self) -> list:
        return [n for n in [*self.infos, *(x for x in self.new if x not in self.infos)] if n not in self.gone]

    def has(self, name: str) -> bool:
        return name not in self.gone and (name in self.new or name in self.infos)

    def read(self, name: str) -> bytes:
        if name in self.dirty:
            return etree.tostring(self.trees[name], xml_declaration=True, encoding="UTF-8", standalone=True)
        return self.new[name] if name in self.new else self.z.read(name)

    def tree(self, name: str):
        """The root element of an XML part. Call touch(name) after changing it."""
        if name not in self.trees:
            p = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
            self.trees[name] = etree.fromstring(self.read(name), p)
        return self.trees[name]

    def touch(self, name: str) -> None:
        self.dirty.add(name)

    def put(self, name: str, data: bytes) -> None:
        self.new[name] = data
        self.trees.pop(name, None)
        self.dirty.discard(name)
        self.gone.discard(name)

    def drop(self, name: str) -> None:
        """Take a part out, with its relationships and its content type."""
        if not self.has(name):
            return
        self.gone.add(name)
        self.dirty.discard(name)
        self.gone.add(rels_name(name))
        self.dirty.discard(rels_name(name))
        types = self.tree("[Content_Types].xml")
        for o in list(types):
            if o.get("PartName") == "/" + name:
                types.remove(o)
                self.touch("[Content_Types].xml")

    def save(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n in self.names():
                info = copy.copy(self.infos.get(n))               # writing an entry notes its new place in it
                if info is None:
                    info = zipfile.ZipInfo(n, (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, self.read(n))
        return out.getvalue()

    # ---- relationships
    def rels(self, part: str) -> list:
        n = rels_name(part)
        return [x for x in self.tree(n) if local(x) == "Relationship"] if self.has(n) else []

    def target(self, part: str, rel) -> str:
        t = rel.get("Target") or ""
        if rel.get("TargetMode") == "External":
            return t
        return t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), t))

    def rel(self, part: str, rid: str):
        return next((r for r in self.rels(part) if r.get("Id") == rid), None)

    def related(self, part: str, kind: str) -> list:
        """The parts of one kind (slide, chart, header...) this part points at, in the order they are listed."""
        return [self.target(part, r) for r in self.rels(part)
                if rtype(r) == kind and r.get("TargetMode") != "External" and self.has(self.target(part, r))]

    def add_rel(self, part: str, kind_uri: str, target: str, external: bool = False) -> str:
        n = rels_name(part)
        if not self.has(n):
            self.put(n, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{REL}"/>'.encode())
        root = self.tree(n)
        used = {r.get("Id") for r in root}
        i = len(used) + 1
        while f"rId{i}" in used:
            i += 1
        e = etree.SubElement(root, f"{{{REL}}}Relationship", Id=f"rId{i}", Type=kind_uri,
                             Target=target if external else "/" + target)
        if external:
            e.set("TargetMode", "External")
        self.touch(n)
        return f"rId{i}"

    # ---- copying in from another version of the file
    def bring_part(self, src: "Package", name: str, memo: dict | None = None) -> str:
        """Copy the part `name` of `src` here, with what it points at, and return its name here. A part this file already
        has with the same content, and the ones a file has once (layouts, themes), are used as they are."""
        memo = {} if memo is None else memo
        if name in memo:
            return memo[name]
        kind = posixpath.basename(name)
        if self.has(name) and (kind.startswith(SHARED) or (not src.has(rels_name(name)) and self.read(name) == src.read(name))):
            memo[name] = name
            return name
        here = name
        stem, ext = posixpath.splitext(name)
        base, i = stem.rstrip("0123456789"), 1
        while self.has(here):
            here, i = f"{base}{i}{ext}", i + 1
        memo[name] = here
        self.put(here, src.read(name))
        self._type_from(src, name, here)
        if src.has(rels_name(name)):
            self.put(rels_name(here), f'<Relationships xmlns="{REL}"/>'.encode())
            root = self.tree(rels_name(here))
            for r in src.rels(name):
                e = etree.SubElement(root, f"{{{REL}}}Relationship", Id=r.get("Id"), Type=r.get("Type"))
                if r.get("TargetMode") == "External":
                    e.set("Target", r.get("Target"))
                    e.set("TargetMode", "External")
                else:
                    t = src.target(name, r)
                    e.set("Target", "/" + (self.bring_part(src, t, memo) if src.has(t) else t))
            self.touch(rels_name(here))
        return here

    def _type_from(self, src: "Package", name: str, here: str) -> None:
        st, types = src.tree("[Content_Types].xml"), self.tree("[Content_Types].xml")
        ext = posixpath.splitext(name)[1].lstrip(".").lower()
        over = next((o.get("ContentType") for o in st if o.get("PartName") == "/" + name), None)
        if over:
            etree.SubElement(types, f"{{{CT}}}Override", PartName="/" + here, ContentType=over)
        elif not any((o.get("Extension") or "").lower() == ext for o in types):
            d = next((o for o in st if (o.get("Extension") or "").lower() == ext), None)
            if d is not None:
                types.insert(0, copy.deepcopy(d))
        else:
            return
        self.touch("[Content_Types].xml")

    def bring(self, src: "Package", src_part: str, el, part: str):
        """A copy of `el` (from src_part of src) to be placed in `part` here: the pictures, links and charts it refers to
        come along and its ids point at them."""
        el = copy.deepcopy(el)
        el.tail = None
        for x in el.iter():
            for k, v in list(x.attrib.items()) if isinstance(x.tag, str) else []:
                if not k.startswith("{" + R + "}") or not v:
                    continue
                r = src.rel(src_part, v)
                if r is None:
                    continue
                if r.get("TargetMode") == "External":
                    same = next((q.get("Id") for q in self.rels(part) if q.get("Target") == r.get("Target")
                                 and q.get("Type") == r.get("Type")), None)
                    x.set(k, same or self.add_rel(part, r.get("Type"), r.get("Target"), True))
                    continue
                t = src.target(src_part, r)
                if not src.has(t):
                    continue
                here = self.bring_part(src, t)
                same = next((q.get("Id") for q in self.rels(part) if q.get("Type") == r.get("Type")
                             and self.target(part, q) == here), None)
                x.set(k, same or self.add_rel(part, r.get("Type"), here))
        return el


def rels_name(part: str) -> str:
    d, b = posixpath.split(part)
    return f"{d}/_rels/{b}.rels" if d else f"_rels/{b}.rels"


def swap(old, new) -> None:
    """Put `new` where `old` is."""
    new.tail = old.tail
    old.getparent().replace(old, new)


def remove(el) -> None:
    p = el.getparent()
    if p is None:
        raise Conflict()
    p.remove(el)


# ---- which piece became which -------------------------------------------------------------------------------------------
def likeness(a: str, b: str) -> float:
    if a == b:
        return 1.0
    x, y = a.split(), b.split()
    if not x or not y:
        return 0.0
    if len(x) * len(y) > 250_000:                                 # two very long texts: by the words they share
        sx, sy = set(x), set(y)
        return 2 * len(sx & sy) / (len(sx) + len(sy))
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()


def pair_up(a: list, b: list, like=likeness, least: float = 0.34) -> list:
    """Pairs (i, j), in order, of the pieces of a and b that are most likely the same piece edited. Runs of the same
    length that are too long to compare one by one are paired by position."""
    n, m = len(a), len(b)
    if not n or not m:
        return []
    if n * m > 3600:
        return [(i, i) for i in range(n)] if n == m else []
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    take = [[0.0] * m for _ in range(n)]
    for i in range(n):
        for j in range(m):
            r = like(a[i], b[j])
            take[i][j] = r + 0.05 if r >= least or (n == m and i == j) else -1.0
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            score[i][j] = max(score[i + 1][j], score[i][j + 1], take[i][j] + score[i + 1][j + 1] if take[i][j] >= 0 else -1.0)
    out, i, j = [], 0, 0
    while i < n and j < m:
        if take[i][j] >= 0 and score[i][j] == take[i][j] + score[i + 1][j + 1]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif score[i][j] == score[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def align(a: list, b: list, like=likeness, least: float = 0.34, pairs=True) -> list:
    """Steps from a to b, in order: ("same", i, j), ("changed", i, j), ("gone", [i...], j), ("added", i, [j...])."""
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out += [("same", i, j) for i, j in zip(range(i1, i2), range(j1, j2))]
            continue
        i, j = i1, j1
        for p, q in [*(((i1 + x, j1 + y) for x, y in pair_up(a[i1:i2], b[j1:j2], like, least)) if pairs else ()), (i2, j2)]:
            if p > i:
                out.append(("gone", list(range(i, p)), j))
            if q > j:
                out.append(("added", p, list(range(j, q))))
            if p < i2 and q < j2:
                out.append(("changed", p, q))
            i, j = p + 1, q + 1
    return out
