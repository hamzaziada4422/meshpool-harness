"""The chat's figure book (engines/sheets/book.py) at work, in the office tools and at the end of a turn.

    start(tool, args)       before a tool runs: the book as the workbooks are now, and the references in the text replaced by their figures
    finish(tool, args)      after it: what was made is noted, and every file that used a figure that changed gets the new one
    with_book(files, ...)   the workbook of this chat for an engine that was given none
    closing(...)            the end of a turn, for every agent: also what a script wrote or a person changed in Excel

A person's own file is never written to: only the places meshpool itself filled from a reference are filled again."""
from __future__ import annotations

import re
import shutil
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

APP = Path(__file__).resolve().parents[2]
WRITERS = {"make_document": ("markdown", "title"), "make_pdf": ("markdown", "title"), "make_deck": ("request",), "add_slides": ("request",), "revise_slides": ("request",)}
EDITS = ("edit_office_file", "add_table", "add_chart")          # their text may hold a template's own {{fields}}: only a cell or a name with | is ours
LOOKS = ("read_document", "read_financials", "recalc_and_read", "company_logo", "find_icon", "check_deck", "check_workbook", "check_document", "measure_office_file",
         "slide_layouts", "deck_search", "deck_check", "excel_map", "excel_trace", "excel_diff", "excel_audit", "office_find", "fit_text", "place_on_grid")
DOCS = (".docx", ".pptx", ".pdf")
_NOW = threading.local()                                         # the call that runs: what its references were, what it wrote


def _book():
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from engines.sheets import book
    return book


def _server():
    from meshpool_harness.agent import office_mcp_server as OS
    return OS


def _chat() -> str:
    """The chat whose book this is; "" for a server that serves no chat, which keeps none."""
    s = str(_server()._scope())
    return s if not s.startswith("pid") and _ours(s, _server()._project()) else ""


def _ours(chat: str, root) -> bool:
    """A sub-agent works in a copy of the folder: its files are not the ones the chat's book speaks of."""
    if not 1 <= len(chat) <= 160 or not all(c.isalnum() or c in "_.-" for c in chat) or ".." in chat:
        return False
    book = _book().load(chat)
    was = Path(book["root"] or root)
    return was.resolve() == Path(root).resolve() or not any((was / k).is_file() for k in book["files"])


def wrote(path) -> None:
    """A tool says which file it saved."""
    _NOW.wrote = [*(getattr(_NOW, "wrote", None) or []), Path(path)]


def _attached() -> list[Path]:
    OS = _server()
    asked = str(getattr(OS._CALL, "asked", None) or "").strip() or OS._asked_file()
    names, name = [], ""
    for line in OS._ATTACHED.findall(asked):
        for part in line.strip().split(", "):              # a name may hold a comma: it ends at its extension
            name = f"{name}, {part}" if name else part
            if 3 <= len(Path(name).suffix) <= 6:
                names, name = [*names, *([name] if name.lower().endswith((".xlsx", ".xlsm")) else [])], ""
        name = ""
    return [Path(p) for n in names[:6] for got, missing in [OS.OJ.resolve_files(OS._project(), [n])] if not missing for p in got]


def _of_folder(root: Path) -> list[Path]:
    """The workbooks in the chat's folder, for one a script saved a moment ago: newest first."""
    got = [p for p in root.glob("*.xls[xm]") if not p.name.startswith(("~$", ".")) and p.is_file()]
    return sorted(got, key=lambda p: -p.stat().st_mtime)[:6]


def _paths(args: dict) -> list[Path]:
    """The files a call names."""
    OS, out = _server(), []
    for k in ("path", "output", "deck", "save_as", "filename", "files"):
        for v in args.get(k) if isinstance(args.get(k), list) else [args.get(k)]:
            if isinstance(v, str) and Path(v).suffix.lower() in (*DOCS, ".xlsx", ".xlsm"):
                try:
                    p = OS._resolve(v)
                    if p.is_file():
                        out.append(p)
                except (OSError, ValueError):
                    continue
    return out


def start(tool: str, args: dict) -> tuple[dict, str]:
    """(the arguments with every reference filled, "") or (args, what goes back to the writer: nothing was made)."""
    _NOW.used, _NOW.wrote, _NOW.t0, _NOW.raw = [], [], time.time(), dict(args)
    if tool not in WRITERS and tool not in EDITS:
        return args, ""
    try:
        B, root, chat = _book(), _server()._project(), _chat()
        if chat:                                               # what a person changed in Excel since: before a new file is written from it
            B.note(chat, root, _attached())
            _NOW.synced = B.sync(chat, root, add=[], remake=_remake(chat, root))
        whole = tool in WRITERS
        if not any("{{" in t for t in _texts(args)):
            return args, ""
        if tool in EDITS:                                      # a file with fields of its own is a template: a plain {{name}} in it is one of them
            whole = not any(m for p in _paths(args) if p.suffix.lower() in DOCS[:2] for m in B.REF.finditer(B._all_text(p, [])))
        book = B.load(chat)
        had = [B._all_text(p, []) for p in _paths(args) if p.suffix.lower() in DOCS[:2]] if tool in EDITS else []
        style = B.written_in("\n".join([*had, *_texts(args)]))   # one file writes its figures in one way
        out, used, unknown = _fill(B, args, book, whole, style)
        if unknown or not book["figures"]:                     # a script saved the workbook, and no tool of ours saw it
            more = _of_folder(root)
            if chat:
                B.note(chat, root, more)
                B.refresh(chat, root, add=[])
                book = B.load(chat)
            else:
                book = {"figures": [f for p in more for f in B.build(p)]}
            out, used, unknown = _fill(B, args, book, whole, style)
        if unknown and (used and whole or any("!" in u["said"] or "|" in u["said"] or whole and (u["near"] or tool == "make_pdf") for u in unknown)):
            return args, B.unknown_note(unknown) + "\nNothing was made or changed."
        _NOW.used = used
        return out, ""
    except Exception as e:  # noqa: BLE001 - the tool runs as it was called
        swallowed(e, "agent.figures.start")
        return args, ""


def _texts(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    return [t for x in (v.values() if isinstance(v, dict) else v if isinstance(v, (list, tuple)) else ()) for t in _texts(x)]


def _fill(B, v, book, whole: bool, style: str):
    """fill() in every text of the arguments."""
    if isinstance(v, str):
        if "{{" not in v:
            return v, [], []
        if not whole:
            v, back = B.REF.sub(lambda m: m.group(0) if set("!|") & set(m.group(1)) else f"\x01{m.group(1)}\x02", v), True      # a template's own field stays one
        else:
            back = False
        out, used, unknown = B.fill(v, book, style)
        if not B._figs(book):
            unknown = [{"said": m.group(1), "near": []} for m in B.REF.finditer(v)]
        return (out.replace("\x01", "{{").replace("\x02", "}}") if back else out), used, unknown
    if isinstance(v, (dict, list)):
        used, unknown = [], []
        new = v.copy()
        for k in list(v) if isinstance(v, dict) else range(len(v)):
            new[k], u, n = _fill(B, v[k], book, whole, style)
            used, unknown = used + u, unknown + n
        return new, used, unknown
    return v, [], []


def job(jid: str) -> None:
    """The references a deck was asked with stay with its job: it may be delivered long after this call."""
    used = getattr(_NOW, "used", None)
    j = _server().OJ.JOBS.get(jid)
    if used and j is not None:
        j["figures"] = list(dict.fromkeys([*(j.get("figures") or []), *(u["id"] for u in used)]))


def finish(tool: str, args: dict, failed: bool = False) -> str:
    """What the agent reads after the result: which figures changed, and the sentences that hold one now. "" when nothing did."""
    try:
        chat = _chat()
        if not chat or tool in LOOKS and not args.get("save"):
            return ""
        OS, B, root = _server(), _book(), _server()._project()
        used, raw = getattr(_NOW, "used", None) or [], getattr(_NOW, "raw", None) or args
        books, docs = [], []
        if not failed:
            for p in [*(getattr(_NOW, "wrote", None) or []), *_paths(args)]:
                (books if p.suffix.lower() in B.BOOKS else docs).append(p)
            if used and tool in EDITS and docs:                # "<name> (edited).docx" beside a file that is open elsewhere
                docs += [p for p in docs[0].parent.glob(f"*{docs[0].suffix}") if p.stat().st_mtime >= getattr(_NOW, "t0", 0) - 1 and not p.name.startswith("~$")]
        for j in list(OS.OJ.JOBS.values()):
            if j.get("scope", "") == chat and j.get("delivered") and not j.get("in_book"):
                j["in_book"] = True
                for p in OS.OJ._made(j):
                    if p.suffix.lower() in B.BOOKS:
                        books.append(p)
                    elif p.suffix.lower() in DOCS:
                        _record(B, chat, root, p, ids=j.get("figures"))
        new = B.note(chat, root, books)
        if B.load(chat)["used"]:                               # nobody uses a figure yet: the workbook is read when somebody does
            got = B.sync(chat, root, add=[], remake=_remake(chat, root))
        else:
            got = {}
        now = getattr(_NOW, "t0", 0) - 1
        for p in dict.fromkeys(p.resolve() for p in docs):
            if tool == "make_pdf" and used:
                keep = {k: raw.get(k) for k in ("markdown", "title", "paper", "brand") if raw.get(k) is not None}
                _record(B, chat, root, p, used=used, made={"tool": tool, "args": keep, "asked": str(getattr(OS._CALL, "asked", None) or "")[:6000]})
            elif tool not in ("make_deck", "add_slides", "revise_slides") and p.stat().st_mtime >= now:
                _record(B, chat, root, p, used=used or None)
        early = getattr(_NOW, "synced", None) or {}
        _NOW.synced = None
        bare = list(dict.fromkeys(f"{u['text']} ({u['id']}, {u['bare']} by its heading)" for u in used if u.get("bare") and not failed))
        return _said(early) + _said(got) + (_BARE.format(n=", ".join(bare[:12])) if bare else "") + (_HOW.format(f=", ".join(new)) if new and tool not in WRITERS else "")
    except Exception as e:  # noqa: BLE001 - the tool's own result stands
        swallowed(e, "agent.figures.finish")
        return ""


_HOW = "\nWrite a figure of {f} as {{{{Sheet!Cell}}}} or {{{{Name | case | year}}}}, in your reply too: it then follows the workbook. It gives the number as its cell shows it; write its unit yourself, as in ${{{{Plan!B4}}}}m."


_BARE = "\nPut in without a unit, because the cell shows none: {n}. Where the words beside it do not say the unit, write it there."


def _said(got: dict) -> str:
    if not got.get("line") or not (got["filled"] or got["stale"]):
        return ""
    out = f"\nmeshpool tells the person this under your reply, so do not repeat it: {got['line']}"
    if got["read"]:
        out += "\nThese sentences hold a new figure. Change the words around it where they no longer fit it:\n" + "\n".join(f"- {t}" for t in got["read"])
    if got["stale"]:
        out += "\nNot changed, because these places hold no reference, or nobody can say which cell is meant: " + ", ".join(p.name for p in got["stale"]) + ". Put the right figures in."
    return out


def _record(B, chat, root, p, used=None, ids=None, made=None) -> None:
    if p.is_file():
        B.refresh(chat, root, add=[])
        B.record(chat, root, p, used=used, ids=ids, made=made)


def _remake(chat, root):
    """A PDF cannot be written into: the text it was made from is filled and laid out again."""
    def again(path, how) -> bool:
        if how.get("tool") != "make_pdf":
            return False
        OS, B = _server(), _book()
        kw, used, unknown = _fill(B, how["args"], B.load(chat), True, B.written_in("\n".join(_texts(how["args"]))))
        if unknown:
            return False
        had = {k: getattr(OS._CALL, k, None) for k in ("project", "chat", "asked")}
        try:
            OS._CALL.project, OS._CALL.chat, OS._CALL.asked = str(root), chat, how.get("asked") or ""
            _, bad = OS.make_pdf(**kw, _path=Path(path))
        finally:
            for k, v in had.items():
                setattr(OS._CALL, k, v)
        if not bad:
            B.record(chat, root, path, used=used, made=how)
        return not bad
    return again


# ---- the deck engine -------------------------------------------------------------------------------------------------------------
def with_book(files: list | None, request: str) -> list | None:
    """The files of an engine's call, with the workbook of this chat that the request is about. The engine writes its slides from it and its truth check
    reads it, so a figure cannot come from the agent's memory of the model. A workbook without stored results is given as a copy that has them."""
    try:
        OS, B, chat, root = _server(), _book(), _chat(), _server()._project()
        if not chat or str(request or "").lstrip().startswith("["):
            return files
        named = {Path(str(f)).name.lower() for f in files or []}
        B.refresh(chat, root, add=[])
        book = B.load(chat)
        want = {u["file"] for u in getattr(_NOW, "used", None) or []}
        out = []
        for k in book["files"]:
            p = B._path(k, root)
            if p.name.lower() in named or not p.is_file():
                continue
            if k in want or _about(B, [f for f in book["figures"] if f["file"] == k], p, request):
                out.append(_with_values(p, root))
        return [*(files or []), *(str(p) for p in out[:3])] if out else files
    except Exception as e:  # noqa: BLE001 - the deck is built as called
        swallowed(e, "agent.figures.with_book")
        return files


def _about(B, figs: list[dict], p: Path, request: str) -> bool:
    """The request names the workbook, two of its lines, or one of its cases."""
    if p.stem.lower() in request.lower():
        return True
    said = f" {B.words(request)} "
    names = {w for f in figs for w in (B.words(B._no_year(f["name"])),) if len(w) > 2 and f" {w} " in said}
    cases = {w for f in figs for w in (B.words(f["case"]),) if " " in w and f" {w} " in said}
    return len(names) > 1 or any(" " in n for n in names) or bool(cases)


def _with_values(p: Path, root: Path) -> Path:
    from meshpool_harness import xl_values
    if not xl_values._uncached(p):
        return p
    d = Path(root) / ".meshpool" / "tmp" / "book"
    d.mkdir(parents=True, exist_ok=True)
    q = d / p.name
    shutil.copy2(p, q)
    xl_values.fill(q)
    return q


# ---- the end of a turn -------------------------------------------------------------------------------------------------------------
def closing(chat: str, root, final: str, wrote=(), since: float = 0, own=None, lang: str = "en", write: bool = True) -> str:
    """The reply as the person gets it, with every file brought up to the workbooks first. wrote: the files this turn wrote, by a script too.
    write: False in a chat that may only plan."""
    try:
        if not chat or not _ours(str(chat), root):
            return final
        B, root = _book(), Path(root)
        paths = [p for w in wrote or () if (p := Path(root) / w).is_file() and not p.name.startswith("~$") and ".meshpool" not in p.parts]
        books, docs = [p for p in paths if p.suffix.lower() in B.BOOKS][:12], [p for p in paths if p.suffix.lower() in B.USERS]
        if not books and not docs and not B.load(chat)["files"] and "{{" not in final:
            return final
        B.note(chat, root, books)
        rows = []
        if write:
            B.sync(chat, root, add=[], own=own, remake=_remake(chat, root), lang=lang)
            book = B.load(chat)
            for p in docs:
                known = (book["made"].get(B._key(p, root)) or {}).get("sha") == B._sha(p)
                used, gone, fields = _settle(B, chat, root, p, own)
                if used or gone or fields:
                    rows.append((p.name, gone, fields))
                if used or gone or not known:
                    B.record(chat, root, p, used=used or None)
        else:
            B.refresh(chat, root, add=[])
        _claim(B.load(chat), root)
        if "{{" in final and not B.load(chat)["figures"] or B.open_refs(final, B.load(chat)):                   # a script saved the workbook, and no tool of ours saw it
            B.note(chat, root, _of_folder(root))
            B.refresh(chat, root, add=[])
        book = B.load(chat)
        text = B.fill(final, book)[0]
        keep = {n for p in _docs_of(root) for n in B.raw(p)} if B.open_refs(text, book) else ()          # a reply may speak of the fields of a template
        out, gone = B.left_open(text, book, keep=keep)
        say = "\n\n".join(t for t in (B.told_once(chat, since, lang), B.left_out([("", gone, [])] + rows, lang)) if t and t not in out)
        return f"{out.rstrip()}\n\n{say}".strip() if say else out
    except Exception as e:  # noqa: BLE001 - the reply stands as written
        swallowed(e, "agent.figures.closing")
        return _book().left_open(final, [])[0]


def _claim(book: dict, root: Path) -> None:
    """"Checked that the figures match" (checks.py) is not said of a file that holds one that does not, or one that nobody can compare."""
    from meshpool_harness import checks as CK
    B = _book()
    for m in B._marks(book):
        said = ", ".join(dict.fromkeys(f["text"] for f in m["figures"]))
        CK.failed("figures_match", f"the figures in {m['name']} match the workbook", len(m["figures"]), m["name"])
        CK._detail("figures_match", m["name"], [f"F1: in {m['name']}, {said} may not be what the workbook says now"])


def _docs_of(root: Path) -> list[Path]:
    """The documents of the chat's folder that can hold fields, newest first."""
    got = [p for p in root.iterdir() if p.suffix.lower() in DOCS[:2] and not p.name.startswith(("~$", ".")) and p.is_file()]
    return sorted(got, key=lambda p: -p.stat().st_mtime)[:12]


def _settle(B, chat: str, root, p: Path, own) -> tuple[list, list, list]:
    """The references a script left in a file, filled or taken out (book.settle)."""
    try:
        if p.suffix.lower() == ".pdf":                     # nobody writes into it: what shows is told
            return [], [], B.raw(p)
        if "{{" not in (p.read_text(encoding="utf-8", errors="replace") if p.suffix.lower() not in DOCS else B._all_text(p, [])):
            return [], [], []
        book = B.load(chat)
        if any(B.settle(p, book, write=False)[:2]) and not book["files"] or B.settle(p, book, write=False)[1]:
            B.note(chat, root, _of_folder(Path(root)))
            B.refresh(chat, root, add=[])
            book = B.load(chat)
        with own([p]) if own else nullcontext():
            return B.settle(p, book)
    except Exception as e:  # noqa: BLE001 - open elsewhere, or no text: the other files go on
        swallowed(e, "agent.figures._settle")
        return [], [], []
