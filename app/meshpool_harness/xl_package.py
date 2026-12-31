"""A workbook as the file it is: a zip of parts, changed one part at a time. Every part nobody writes to keeps its bytes.

    k = Package(p.read_bytes())
    k.names(), k.read(part), k.write(part, data)
    k.sheet_part("Model")               the part that holds a sheet
    k.related(part)                     {relation id: Rel(kind, part or address, external)} of a part
    k.bytes(), k.save(path)

`children` and `Tag` find the elements of a part by their place in its text, so that one can be changed and the rest left as it was written."""
from __future__ import annotations

import io
import posixpath
import re
import struct
import zipfile
from copy import copy
from functools import lru_cache
from html import unescape
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape

from meshpool_harness.core.swallowed import swallowed

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHEET_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
# a comment, an instruction, a CDATA block, or one tag: (closing slash, name, attributes, slash of an empty element)
_TAG = re.compile(r"""<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|<(/?)([\w.:-]+)((?:[^<>"']|"[^"]*"|'[^']*')*?)(/?)>""", re.S)
_ATTR = re.compile(r"""([\w.:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class Rel(NamedTuple):
    kind: str                 # the last word of its type: worksheet, styles, drawing
    to: str                   # the part it leads to, or the address when it leads out of the file
    external: bool


class Tag(NamedTuple):
    name: str                 # without its prefix
    start: int
    end: int


def attrs(tag: str) -> dict:
    """The attributes of an opening tag, their values as they read."""
    return {m[1]: unescape(m[2] if m[2] is not None else m[3]) for m in _ATTR.finditer(tag)}


def quote(value) -> str:
    return escape(str(value), {'"': "&quot;", "\n": "&#10;", "\r": "&#13;", "\t": "&#9;"})


@lru_cache(256)
def _said(name: str):
    return re.compile(rf"""\s{re.escape(name)}\s*=\s*(?:"[^"]*"|'[^']*')""")


def with_attr(tag: str, name: str, value) -> str:
    """The opening tag with this attribute set, or taken out when value is None."""
    had = _said(name).search(tag)
    text = "" if value is None else str(value)
    new = "" if value is None else f' {name}="{text if text.isalnum() else quote(text)}"'
    if had:
        return tag[:had.start()] + new + tag[had.end():]
    end = re.search(r"\s*/?>$", tag)
    return tag[:end.start()] + new + tag[end.start():]


def root(xml: str) -> tuple[int, int]:
    """Where the opening tag of the outermost element starts and ends."""
    for m in _TAG.finditer(xml):
        if m[2]:
            return m.start(), m.end()
    raise ValueError("a part of the file has no content")


def children(xml: str) -> list[Tag]:
    """The elements right inside the outermost one, by their place in the text."""
    out, depth, start = [], 0, 0
    for m in _TAG.finditer(xml):
        if not m[2]:
            continue
        if m[1]:
            depth -= 1
            if depth == 1:
                out.append(Tag(m[2].rpartition(":")[2], start, m.end()))
        elif depth == 1:
            start = m.start()
            if m[4]:
                out.append(Tag(m[2].rpartition(":")[2], start, m.end()))
            else:
                depth = 2
        elif not m[4]:
            depth += 1
    if depth:
        raise ValueError("a part of the file ends in the middle")
    return out


def prefix(xml: str) -> str:
    """What stands before the names of its elements: "" or "x:"."""
    a, b = root(xml)
    return re.match(r"<([\w.-]+:)?", xml[a:b])[1] or ""


class Package:
    def __init__(self, data: bytes):
        self._data = data
        self._zip = zipfile.ZipFile(io.BytesIO(data))
        self._names = [i.filename for i in self._zip.infolist()]
        if len(set(self._names)) != len(self._names):
            raise ValueError("the file holds a part twice")
        self._new: dict[str, bytes] = {}
        self._gone: set[str] = set()

    # ---------------------------------------------------------------- parts
    def names(self) -> list[str]:
        return [n for n in self._names if n not in self._gone] + [n for n in self._new if n not in self._names]

    def __contains__(self, part: str) -> bool:
        return part in self._new or part in self._names and part not in self._gone

    def size(self, part: str) -> int:
        """How long a part is, without reading it."""
        return len(self._new[part]) if part in self._new else self._zip.getinfo(part).file_size

    def read(self, part: str) -> bytes:
        return self._new[part] if part in self._new else self._zip.read(part)

    def text(self, part: str) -> str:
        """A part as text. The files Excel and the others write are UTF-8."""
        data = self.read(part)
        said = re.match(rb"""\s*<\?xml[^>]*?encoding\s*=\s*["']([\w-]+)""", data.removeprefix(b"\xef\xbb\xbf"))
        if data[:2] in (b"\xff\xfe", b"\xfe\xff") or said and said[1].lower() not in (b"utf-8", b"us-ascii", b"ascii"):
            raise ValueError(f"{part} is not written in UTF-8")
        return data.decode("utf-8")

    def write(self, part: str, data: bytes | str) -> None:
        data = data.encode("utf-8") if isinstance(data, str) else data
        self._gone.discard(part)
        if part in self._names and self._zip.read(part) == data:
            self._new.pop(part, None)
        else:
            self._new[part] = data

    def changed(self) -> list[str]:
        """The parts that are not as they were, new ones and removed ones included."""
        return sorted(set(self._new) | self._gone)

    # ---------------------------------------------------------------- how parts hang together
    @staticmethod
    def _rels_of(part: str) -> str:
        folder, _, name = part.rpartition("/")
        return f"{folder}/_rels/{name}.rels" if folder else f"_rels/{name}.rels"

    def related(self, part: str = "") -> dict[str, Rel]:
        rels, out = self._rels_of(part), {}
        if rels not in self:
            return out
        for m in _TAG.finditer(self.text(rels)):
            if m[2] and not m[1] and m[2].rpartition(":")[2] == "Relationship":
                a = attrs(m[3])
                outside, to = a.get("TargetMode") == "External", a.get("Target", "")
                if not outside:
                    to = to.lstrip("/") if to.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), to))
                out[a["Id"]] = Rel(a.get("Type", "").rpartition("/")[2], to, outside)
        return out

    def one(self, part: str, kind: str) -> str:
        """The part of this kind that `part` leads to, "" when there is none."""
        return next((r.to for r in self.related(part).values() if r.kind == kind and not r.external and r.to in self), "")

    def relate(self, part: str, kind: str, to: str, external: bool = False) -> str:
        """A new relation of `part`; its id."""
        rels, had = self._rels_of(part), self.related(part)
        rid = next(f"rId{i}" for i in range(len(had) + 1, 2 * len(had) + 3) if f"rId{i}" not in had)
        xml = self.text(rels) if rels in self else f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{_RELS}"></Relationships>'
        target, mode = (to, ' TargetMode="External"') if external else ("/" + to, "")
        p = prefix(xml)
        self.write(rels, append(xml, f'<{p}Relationship Id="{rid}" Type="{REL}/{kind}" Target="{quote(target)}"{mode}/>'))
        return rid

    def unrelate(self, part: str, to: str) -> None:
        """Takes out the relation of `part` to the part `to`."""
        self.unlink(part, {i for i, r in self.related(part).items() if r.to == to and not r.external})

    def unlink(self, part: str, ids: set) -> None:
        """Takes out these relations of `part`, by their ids."""
        rels = self._rels_of(part)
        if not ids or rels not in self:
            return
        xml = self.text(rels)
        for t in reversed(children(xml)):
            if attrs(xml[t.start:t.end]).get("Id") in ids:
                xml = xml[:t.start] + xml[t.end:]
        self.write(rels, xml)

    def add(self, part: str, data: bytes | str, content_type: str) -> None:
        """A new part, and its content type."""
        self.write(part, data)
        xml = self.text("[Content_Types].xml")
        if content_type.endswith("vmlDrawing"):                     # these go by the ending of their name
            if not re.search(r'Extension="vml"', xml, re.I):
                at = root(xml)[1]
                self.write("[Content_Types].xml", f'{xml[:at]}<{prefix(xml)}Default Extension="vml" ContentType="{content_type}"/>{xml[at:]}')
            return
        self.write("[Content_Types].xml", append(xml, f'<{prefix(xml)}Override PartName="/{quote(part)}" ContentType="{content_type}"/>'))

    def remove(self, part: str) -> None:
        self._new.pop(part, None)
        if part in self._names:
            self._gone.add(part)
        xml = self.text("[Content_Types].xml")
        for t in reversed(children(xml)):
            if attrs(xml[t.start:t.end]).get("PartName", "").casefold() == f"/{part}".casefold():
                xml = xml[:t.start] + xml[t.end:]
        self.write("[Content_Types].xml", xml)

    def free(self, pattern: str) -> str:
        """The first name of the pattern ("xl/comments{}.xml") that no part has."""
        taken = {n.casefold() for n in self.names()}
        return next(n for i in range(1, len(taken) + 2) if (n := pattern.format(i)).casefold() not in taken)

    # ---------------------------------------------------------------- the workbook
    @property
    def book(self) -> str:
        part = self.one("", "officeDocument")
        if not part:
            raise ValueError("the file has no workbook in it")
        return part

    def sheets(self) -> list[dict]:
        """{name, sheetId, state, part, kind} of each sheet, in their order."""
        book, out = self.text(self.book), []
        rels, tags = self.related(self.book), next((t for t in children(book) if t.name == "sheets"), None)
        block = book[tags.start:tags.end] if tags else "<sheets/>"
        for t in children(block):
            a = attrs(block[t.start:t.end])
            r = rels.get(next((v for k, v in a.items() if k.rpartition(":")[2] == "id"), ""))
            if r:
                out.append({"name": a.get("name", ""), "sheetId": a.get("sheetId", ""), "state": a.get("state", "visible"), "part": r.to, "kind": r.kind})
        return out

    def sheet_part(self, title: str) -> str:
        return next((s["part"] for s in self.sheets() if s["name"] == title), "")

    # ---------------------------------------------------------------- out again
    def bytes(self, instead: dict | None = None, packed: bool = True) -> bytes:
        """The whole file. instead: {part: other content}, for a reader that needs only some of a sheet's cells. packed=False: for a file that is read once and thrown away."""
        buf = io.BytesIO()
        self._write(buf, instead or {}, packed)
        return buf.getvalue()

    def _write(self, to, instead: dict, packed: bool) -> None:
        with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED) as z:
            for info in self._zip.infolist():
                name = info.filename
                if name in self._gone:
                    continue
                if name not in instead and name not in self._new and self._as_it_is(z, info):
                    continue
                new = copy(info)                                    # writing notes the new place in it
                if not packed:
                    new.compress_type = zipfile.ZIP_STORED
                z.writestr(new, instead[name] if name in instead else self.read(name))
            for name, data in self._new.items():
                if name not in self._names:
                    z.writestr(name, instead.get(name, data))

    def _as_it_is(self, z: zipfile.ZipFile, info) -> bool:
        """Copies a part nobody wrote to without unpacking and packing it again, which takes seconds for a large workbook; False when it can't be done that way."""
        if info.extra or info.file_size >= 1 << 31 or info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            return False
        src = self._zip.fp
        src.seek(info.header_offset + 26)
        a, b = struct.unpack("<HH", src.read(4))
        src.seek(a + b, 1)
        data = src.read(info.compress_size)
        if len(data) != info.compress_size:
            return False
        new = copy(info)
        new.flag_bits &= ~0x08                                      # its size stands before it, not after
        z.fp.seek(z.start_dir)
        new.header_offset = z.fp.tell()
        z.fp.write(new.FileHeader(False))
        z.fp.write(data)
        z.filelist.append(new)
        z.NameToInfo[new.filename] = new
        z.start_dir = z.fp.tell()
        z._didModify = True
        return True

    def save(self, path) -> None:
        Path(path).write_bytes(self.bytes())


def split_cells(xml: str) -> tuple[str, str, str]:
    """A sheet's part before, in and after its cells."""
    m = re.search(r"<((?:[\w.-]+:)?)sheetData(?:\s[^<>]*)?(/?)>", xml)
    if not m:
        raise ValueError("a sheet without cells in it")
    if m[2]:
        return xml[:m.end()], "", xml[m.end():]
    end = xml.index(f"</{m[1]}sheetData>", m.end())
    return xml[:m.end()], xml[m.end():end], xml[end:]


def append(xml: str, new: str) -> str:
    """`new` as the last thing inside the outermost element."""
    a, b = root(xml)
    if xml[a:b].endswith("/>"):
        name = re.match(r"<([\w.:-]+)", xml[a:b])[1]
        return f"{xml[:b - 2].rstrip()}>{new}</{name}>{xml[b:]}"
    end = xml.rindex("</")
    return xml[:end] + new + xml[end:]


def unreadable(path) -> str:
    """Why this is no workbook that can be opened, in one sentence for the person; "" when it looks like one."""
    from meshpool_harness.docread import ole_kind
    p = Path(path)
    data = p.read_bytes()
    if not data:
        return f"{p.name} is empty: there is nothing in the file (0 bytes)."
    kind = ole_kind(p)
    if kind == "encrypted":
        return f"{p.name} is locked with a password. Take the password off in Excel (File, Info, Protect Workbook), save it and try again."
    if kind:
        return f"{p.name} is an old Excel file under a new name. Open it in Excel and save it as an Excel workbook (.xlsx)."
    if not data.startswith(b"PK"):
        what = "a web page" if re.match(rb"\s*(?:<!doctype|<html|<table|<\?xml)", data.removeprefix(b"\xef\xbb\xbf"), re.I) else "something else"
        return f"{p.name} is not an Excel workbook: it holds {what} under an Excel name. Open it in Excel and save it as an Excel workbook (.xlsx)."
    try:
        k = Package(data)
        if k._zip.testzip() is None and k.sheets():
            return ""
    except Exception as e:  # noqa: BLE001 - whatever is wrong with it, it can't be opened
        swallowed(e, "xl_package.unreadable")
    return f"{p.name} is damaged: part of the file is missing, so it can't be opened. Use an earlier copy, or let Excel repair it (Open, then Open and Repair)."
