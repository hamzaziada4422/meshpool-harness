"""What a program of the agent did to the Office files of the folder, judged by the files it left and not by its text.

A workbook, document or deck the person had that lost text boxes, charts, pictures or the like: the agent and the person are
told, and the file as it was is kept beside it (edit_office_file does the same before it saves, office_mcp_server.py). A new
deck drawn by a program is not handed over: the slides engine builds decks (the owner, 10 December 2026)."""
from __future__ import annotations

import io
import os
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

_STEPS = ("shell", "bash", "bash_many", "exec_command", "write_stdin", "run_code")
CODE = (".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".sh", ".ps1", ".r")
_DRAWS = re.compile(r"\b(?:from|import)\s+pptx\b|pptxgen|ppt/slides|PowerPoint\.Application", re.I)
# Sheet extensions (extLst ext uri) openpyxl drops on save, by what the user sees.
_XLSX_EXT_NAMES = {"{78C0D931-6437-407D-A8EE-F0AAD7539E65}": "data bars or other Excel 2010 conditional formats",
                   "{05C60535-1F16-4FD2-B633-F4F36F0B64E0}": "sparklines",
                   "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}": "Excel 2010 data validation lists",
                   "{A8765BA9-456A-4DAB-B4F3-ACF838C121DE}": "slicers",
                   "{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}": "slicers"}
_SHAPE = re.compile(rb"<(?:\w+:)?(?:sp|grpSp|cxnSp)[\s>/]")
_EXT_URI = re.compile(rb"<(?:\w+:)?ext\b[^>]*?\suri=\"(\{[^\"]+\})\"")
_PICTURE = re.compile(rb"<(?:xdr|pic|p):pic[\s>]")
_PART = re.compile(r"(?:xl|word|ppt)/(charts/chart(?:ex)?\d*\.xml|pivottables/|vbaproject\.bin|comments|footnotes\.xml)")
_NAMES = {"charts": "charts", "pivottables": "pivot tables", "vbaproject.bin": "macros", "comments": "comments",
          "footnotes.xml": "footnotes"}


def xlsx_extras(p) -> list[str]:
    """What an openpyxl load and save would drop from this workbook (a path, or its bytes as a file), in words for the
    user; [] when nothing. openpyxl keeps cells, styles, charts, images and plain comments, but not shapes and text
    boxes, form controls, slicers, timelines, threaded comments or the Excel 2010 extensions in a sheet."""
    found: list[str] = []

    def add(what):
        if what not in found:
            found.append(what)
    try:
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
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


def _parts(src) -> Counter:
    """How many pictures, charts, text boxes and the like an Office file holds."""
    n: Counter = Counter()
    with zipfile.ZipFile(src) as z:
        for name in z.namelist():
            low = name.lower()
            m = _PART.match(low)
            if m:
                n[_NAMES[m[1].split("/")[0] if m[1] not in _NAMES else m[1]] if not m[1].startswith("comments") else "comments"] += 1
            if low.endswith(".xml") and (low.startswith(("xl/drawings/drawing", "ppt/slides/slide")) or re.match(
                    r"word/(?:document|header\d*|footer\d*)\.xml", low)):
                x = z.read(name)
                n["pictures"] += len(_PICTURE.findall(x))
                n["text boxes"] += x.count(b"txbxContent>") // 2 if low.startswith("word/") else 0
    return n


def gone(before: bytes, path) -> list[str]:
    """What the file at path no longer holds of what it held before, in words; [] when nothing is missing."""
    try:
        was, now = _parts(io.BytesIO(before)), _parts(path)
        out = [f"all {k}" if not now[k] and n > 1 else f"{n - now[k]} of its {n} {k}" if n > 1 else f"its {k.removesuffix('s') if k != 'macros' else k}"
               for k, n in was.items() if now[k] < n]
        if str(path).lower().endswith((".xlsx", ".xlsm")):
            have = xlsx_extras(path)
            out += [f"its {x}" for x in xlsx_extras(io.BytesIO(before)) if x not in have]
        return out
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return []


def _slides(src) -> list[str]:
    """The words on each slide."""
    try:
        with zipfile.ZipFile(src) as z:
            return [re.sub(rb"\s+", b" ", b" ".join(re.findall(rb"<a:t>([^<]*)</a:t>", z.read(n)))).decode("utf-8", "replace").strip()
                    for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    except (OSError, zipfile.BadZipFile, KeyError):
        return []


def after(agent, name: str, args: dict) -> str:
    """After a step that ran: what the agent has to know about the Office files it left, "" when all is well."""
    cp = getattr(agent, "checkpoint", None)
    step = getattr(cp, "step", None)
    if name not in _STEPS or not step or not getattr(agent, "root", None):
        return ""
    try:
        pre, post = step
        return _lost_parts(agent, cp, pre, post) + _drawn_decks(agent, cp, name, args, pre, post)
    except Exception as e:  # noqa: BLE001 - a note, never a failed step
        swallowed(e, "agent.step_files.after")
        return ""


def _lost_parts(agent, cp, pre: dict, post: dict) -> str:
    from meshpool_harness import checkpoints as CK
    out = ""
    for rel, now in post.items():
        path = cp.root / rel
        if not CK._stored(pre.get(rel)) or not now or path.suffix.lower() not in (".xlsx", ".xlsm", ".docx", ".docm", ".pptx", ".pptm"):
            continue
        before = cp._get(CK._sha(pre[rel]))
        what = gone(before, path)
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
    """Under the reply: what the person's own files lost in this turn, and where the file as it was is."""
    rows = agent.__dict__.pop("_dropped_parts", None) or {}
    note = ""
    for rel, (name, lost, copy) in rows.items():
        path, kept = Path(agent.root) / rel, (Path(agent.root) / rel).with_name(copy)
        if path.exists() and kept.exists() and gone(kept.read_bytes(), path):
            note += f"\n\n({name} was saved without {lost}. The file as it was is kept as {copy}.)"
    if note and isinstance(final, str) and agent.messages and agent.messages[-1].get("role") == "assistant":
        agent._add_note(final, note)
        return final + note
    return final


def _drawn_decks(agent, cp, name: str, args: dict, pre: dict, post: dict) -> str:
    from meshpool_harness.agent import own_programs as OP
    from meshpool_harness.core import permrules as PR
    from meshpool_harness.office_intent import program_asked
    made = agent._programs()
    asked = str(getattr(agent, "_asked_text", "") or "")
    command = str(args.get("code") or "") if name == "run_code" else "\n".join(PR.commands_of(name, args))
    if _DRAWS.search(command + "\n" + OP.code_run(command, made, agent.root)):
        agent._deck_code_ran = asked
    new = [r for r, v in post.items() if v and pre.get(r) is None and r.lower().endswith((".pptx", ".pptm"))]
    OP.note(made, [r for r, v in post.items() if v and pre.get(r) is None and r.lower().endswith(CODE)], asked, agent.root)
    if not new or getattr(agent, "_deck_code_ran", None) != asked or program_asked(asked) or not agent._offered_tool("make_deck") \
            or os.environ.get("MH_SLIDE_GUARD", "1") == "0" or _their_program(agent.root, made):
        return ""
    others = [set(_slides(p)) - {""} for p in Path(agent.root).rglob("*.ppt[xm]") if p.relative_to(agent.root).as_posix() not in new][:50]
    others += [set(_slides(io.BytesIO(cp._get(v.split(":")[0])))) - {""} for r, v in pre.items()
               if v and not v.startswith("!") and r.lower().endswith((".pptx", ".pptm"))]
    out = ""
    for rel in new:
        path = cp.root / rel
        words = _slides(path)
        if not words or any(len(o & set(words)) * 2 >= len(o) for o in others if o):
            continue                                   # no slide in it, or a deck that was there, changed or copied
        aside = Path(agent.dir) / "set-aside"
        aside.mkdir(parents=True, exist_ok=True)
        with cp.own_write(path):
            shutil.move(str(path), str(aside / path.name))
        out += (f"\n\n[meshpool] {path.name} was drawn by a program, so it is not handed over and no longer in the folder: decks are "
                "built by the slides engine. Call make_deck with the user's request in their own words. If the user asked for the "
                f"program itself, give them the program. The file it made is at {aside / path.name}.")
    return out


def _their_program(root, made: dict) -> bool:
    """The person has a program of their own here that builds slides."""
    from meshpool_harness.checkpoints import made_by_tool
    n = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not made_by_tool(os.path.join(base, d))]
        for f in files:
            n += 1
            if n > 5000:
                return False
            p = os.path.join(base, f)
            if f.lower().endswith((*CODE, ".ipynb")) and os.path.realpath(p) not in made and _DRAWS.search(_head(p)):
                return True
    return False


def _head(p: str) -> str:
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read(200_000)
    except OSError:
        return ""
