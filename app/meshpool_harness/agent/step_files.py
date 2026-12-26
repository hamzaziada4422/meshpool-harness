"""What a program of the agent did to the Office files of the folder, judged by the files it left and not by its text.

A workbook, document or deck the person had that lost text boxes, charts, pictures or the like: the agent and the person are
told, and the file as it was is kept beside it (edit_office_file does the same before it saves, office_mcp_server.py). What the
program was written to take out is no loss. A new deck that a program began from nothing is not handed over: the slides engine
builds decks (the owner, 10 December 2026). A deck made from one of the person's is an edit. The person is told of each one."""
from __future__ import annotations

import io
import os
import posixpath
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat

from meshpool_harness.core.swallowed import swallowed

_STEPS = ("shell", "bash", "bash_many", "exec_command", "write_stdin", "run_code")
CODE = (".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".sh", ".ps1", ".r")
# Sheet extensions (extLst ext uri) openpyxl drops on save, by what the user sees.
_XLSX_EXT_NAMES = {"{78C0D931-6437-407D-A8EE-F0AAD7539E65}": "data bars or other Excel 2010 conditional formats",
                   "{05C60535-1F16-4FD2-B633-F4F36F0B64E0}": "sparklines",
                   "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}": "Excel 2010 data validation lists",
                   "{A8765BA9-456A-4DAB-B4F3-ACF838C121DE}": "slicers",
                   "{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}": "slicers"}
_SHAPE = re.compile(rb"<(?:\w+:)?(?:sp|grpSp|cxnSp)[\s>/]")
_EXT_URI = re.compile(rb"<(?:\w+:)?ext\b[^>]*?\suri=\"(\{[^\"]+\})\"")
_PART = re.compile(r"(?:xl|word|ppt)/(charts/chart(?:ex)?\d*\.xml|pivottables/|vbaproject\.bin|comments|footnotes\.xml)")
_NAMES = {"charts": "charts", "pivottables": "pivot tables", "vbaproject.bin": "macros", "comments": "comments",
          "footnotes.xml": "footnotes"}


# How a program says that it takes something out, by what is missing after it. A workbook that openpyxl saves loses its text
# boxes and slicers whatever the program says; pictures, charts and comments go only through these names.
_TAKES_XLSX = {"pictures": re.compile(r"\b_images\b"), "charts": re.compile(r"\b_charts\b"), "comments": re.compile(r"\bcomment\b"),
               "pivot tables": re.compile(r"\b_pivots\b")}
_TAKES = re.compile(r"\bremove\w*\(|\bdrop_rel\(|\.(?:delete|clear|pop|decompose)\(|\bdel\b", re.I)


def xlsx_extras(p, skip=frozenset()) -> list[str]:
    """What an openpyxl load and save would drop from this workbook (a path, or its bytes as a file), in words for the
    user; [] when nothing. openpyxl keeps cells, styles, charts, images and plain comments, but not shapes and text
    boxes, form controls, slicers, timelines, threaded comments or the Excel 2010 extensions in a sheet."""
    found: list[str] = []

    def add(what):
        if what not in found:
            found.append(what)
    try:
        with zipfile.ZipFile(p) as z:
            for name in (n for n in z.namelist() if n not in skip):
                low = name.lower()
                if low.startswith("xl/drawings/drawing") and low.endswith(".xml"):
                    if _SHAPE.search(z.read(name)):
                        add("shapes or text boxes")
                elif low.startswith("xl/ctrlprops/"):
                    add("form controls")
                elif low.startswith(("xl/slicers/", "xl/slicercaches/")):
                    add("slicers")
                elif low.startswith(("xl/timelines/", "xl/timelinecaches/")):
                    add("timelines")
                elif low.startswith("xl/threadedcomments/"):
                    add("threaded comments")
                elif low.startswith("xl/worksheets/sheet") and low.endswith(".xml"):
                    tail = b""                       # streamed: a big sheet is never held whole
                    with z.open(name) as f:
                        while chunk := f.read(1 << 20):
                            text = tail + chunk
                            if b"extLst" in text:
                                for uri in _EXT_URI.findall(text):
                                    what = _XLSX_EXT_NAMES.get(uri.decode("ascii", "replace").upper())
                                    if what:
                                        add(what)
                                    elif uri.upper() != b"{B025F937-C7B1-47D3-B67F-A62EFF666E3E}":
                                        add("other Excel 2010 sheet extensions")   # that uri only links a rule to its x14 part
                            tail = text[-400:]
    except (OSError, zipfile.BadZipFile, KeyError):
        return []                                    # openpyxl reports a damaged file itself
    return found


def _drawn(xml: bytes) -> Counter:
    """The pictures and text boxes in a part, by the names of its elements whatever prefix they are written with. What stands
    there a second time for an old Word (mc:Fallback) counts once."""
    n: Counter = Counter()
    old = [0]

    def start(tag, _attrs):
        local = tag.rpartition(" ")[2]
        old[0] += local == "Fallback"
        if not old[0] and local in ("pic", "txbxContent"):
            n["pictures" if local == "pic" else "text boxes"] += 1

    def end(tag):
        old[0] -= tag.endswith(" Fallback")
    p = expat.ParserCreate(namespace_separator=" ")
    p.StartElementHandler, p.EndElementHandler = start, end
    p.Parse(xml, True)
    return n


def _parts(src, skip=frozenset()) -> Counter:
    """How many pictures, charts, text boxes and the like an Office file holds."""
    n: Counter = Counter()
    with zipfile.ZipFile(src) as z:
        for name in (x for x in z.namelist() if x not in skip):
            low = name.lower()
            m = _PART.match(low)
            if m:
                n[_NAMES[m[1].split("/")[0] if m[1] not in _NAMES else m[1]] if not m[1].startswith("comments") else "comments"] += 1
            if low.endswith(".xml") and (low.startswith(("xl/drawings/drawing", "ppt/slides/slide")) or re.match(
                    r"word/(?:document|header\d*|footer\d*)\.xml", low)):
                n += _drawn(z.read(name))
    return n


def _links(z, part: str) -> dict[str, str]:
    """The parts a part points to: id -> name."""
    at = f"{posixpath.dirname(part)}/_rels/{posixpath.basename(part)}.rels"
    return {r.get("Id"): posixpath.normpath(posixpath.join(posixpath.dirname(part), r.get("Target"))).lstrip("/") if not r.get(
        "Target", "").startswith("/") else r.get("Target")[1:] for r in ET.fromstring(z.read(at))
            if r.get("TargetMode") != "External"} if at in z.namelist() else {}


def _pages(z) -> dict[str, str]:
    """The sheets of a workbook by name, or the slides of a deck by id: their parts."""
    book = next((n for n in ("xl/workbook.xml", "ppt/presentation.xml") if n in z.namelist()), "")
    if not book:
        return {}
    to = _links(z, book)
    return {x.get("name") or x.get("id"): to.get(next((v for k, v in x.attrib.items() if k.endswith("}id")), ""), "")
            for x in ET.fromstring(z.read(book)).iter() if x.tag.endswith(("}sheet", "}sldId"))}


def _created(z) -> str:
    x = z.read("docProps/core.xml") if "docProps/core.xml" in z.namelist() else b""
    return next((e.text or "" for e in ET.fromstring(x).iter() if e.tag.endswith("}created")), "") if x else ""


def _on_pages_gone(before: bytes, path) -> frozenset | None:
    """The parts that went with a sheet or slide taken out of the file; None when the file was not edited but written new."""
    with zipfile.ZipFile(io.BytesIO(before)) as a, zipfile.ZipFile(path) as b:
        if not _created(a) or _created(a) != _created(b):
            return None
        was, now = _pages(a), _pages(b)
        lost = set(was) - set(now)
        if "xl/workbook.xml" in a.namelist() and set(now) - set(was):       # a sheet that got another name is not gone
            lost = set()

        def under(pages) -> set:
            todo, seen = [was[k] for k in pages], set()
            while todo:
                x = todo.pop()
                if x and x not in seen and x in a.namelist():
                    seen.add(x)
                    todo += [y for y in _links(a, x).values() if y not in was.values() and "/slideLayouts/" not in y]
            return seen
        return frozenset(under(lost) - under(set(was) - lost))


def gone(before: bytes, path, code: str = "") -> list[str]:
    """What the file at path no longer holds of what it held before, in words; [] when nothing is missing. code: the program
    that saved it; what it takes out itself, by name or with its sheet or slide, is not missing."""
    try:
        skip = _on_pages_gone(before, path)
        book = str(path).lower().endswith((".xlsx", ".xlsm"))

        def meant(kind):
            says = _TAKES_XLSX.get(kind) if book else _TAKES
            return bool(skip is not None and says and says.search(code))
        was, now = _parts(io.BytesIO(before), skip or frozenset()), _parts(path)
        out = [f"all {k}" if not now[k] and n > 1 else f"{n - now[k]} of its {n} {k}" if n > 1 else f"its {k.removesuffix('s') if k != 'macros' else k}"
               for k, n in was.items() if now[k] < n and not meant(k)]
        if book:
            have = xlsx_extras(path)
            out += [f"its {x}" for x in xlsx_extras(io.BytesIO(before), skip or frozenset()) if x not in have]
        return out
    except (OSError, zipfile.BadZipFile, KeyError, ValueError, ET.ParseError, expat.ExpatError):
        return []


def after(agent, name: str, args: dict) -> str:
    """After a step that ran: what the agent has to know about the Office files it left, "" when all is well."""
    from meshpool_harness.agent import own_programs as OP
    from meshpool_harness.core import permrules as PR
    cp = getattr(agent, "checkpoint", None)
    step = getattr(cp, "step", None)
    if name not in _STEPS or not step or not getattr(agent, "root", None):
        return ""
    try:
        pre, post = step
        command = str(args.get("code") or "") if name == "run_code" else "\n".join(PR.commands_of(name, args))
        code = command + "\n" + OP.code_run(command, agent._programs(), agent.root)
        OP.note(agent._programs(), [r for r, v in post.items() if v and pre.get(r) is None and r.lower().endswith(CODE)],
                str(getattr(agent, "_asked_text", "") or ""), agent.root)
        return _lost_parts(agent, cp, pre, post, code)
    except Exception as e:  # noqa: BLE001 - a note, never a failed step
        swallowed(e, "agent.step_files.after")
        return ""


def _lost_parts(agent, cp, pre: dict, post: dict, code: str) -> str:
    from meshpool_harness import checkpoints as CK
    out = ""
    for rel, now in post.items():
        path = cp.root / rel
        if not CK._stored(pre.get(rel)) or not now or path.suffix.lower() not in (".xlsx", ".xlsm", ".docx", ".docm", ".pptx", ".pptm"):
            continue
        before = cp._get(CK._sha(pre[rel]))
        what = gone(before, path, code)
        if not what:
            continue
        copy, n = path.with_name(f"{path.stem} (before the change){path.suffix}"), 1
        while copy.exists() and copy.read_bytes() != before:
            n += 1
            copy = path.with_name(f"{path.stem} (before the change {n}){path.suffix}")
        if not copy.exists():
            with cp.own_write(copy):
                copy.write_bytes(before)
        cp.__dict__.setdefault("put_aside", set()).add(copy.relative_to(cp.root).as_posix())
        lost = ", ".join(what)
        agent.__dict__.setdefault("_dropped_parts", {})[rel] = (path.name, lost, copy.name)
        out += (f"\n\n[meshpool] The program saved {path.name} without {lost}. The file as it was is kept as {copy.name}. If the user did "
                "not ask for that, put the kept file back under its name and make the change with edit_office_file.")
    return out


def say_dropped(agent, final: str) -> str:
    """What the person reads of it, under the reply: what their own files lost in this turn, and where the file as it was is.
    A turn that ends without a reply leaves it for the next one."""
    if not isinstance(final, str) or not agent.messages or agent.messages[-1].get("role") != "assistant":
        return final
    rows, note = agent.__dict__.pop("_dropped_parts", None) or {}, ""
    for rel, (name, lost, copy) in rows.items():
        path, kept = Path(agent.root) / rel, (Path(agent.root) / rel).with_name(copy)
        if path.exists() and kept.exists() and gone(kept.read_bytes(), path):
            note += f"\n\n({name} was saved without {lost}. The file as it was is kept as {copy}.)"
    if note:
        agent._add_note(final, note)
        final += note
    return final
