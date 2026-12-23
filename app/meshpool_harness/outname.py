"""Names for the files meshpool makes. A user sees "Edita DCF valuation.xlsx", never "model.xlsx" or "deck.pptx".

Three rules, applied where a new file is saved (agent/office_mcp_server._dest, agent/office_jobs.deliver):
1. A generic name (model, deck, output, document, ...) is replaced by one built from the subject and the kind of file.
2. The name follows the folder it lands in: a date prefix, a " v2" or "_v2" style, a "_" or a " " between words.
3. It is checked for a clash before the save: the same stem in the folder, a file made recently anywhere (the
   recent-outputs list in MESHPOOL_HOME, which is how a name used in another project folder is found without
   scanning the disk), or the name of the folder itself. On a clash the next free "v2", "v3" is used, and `note`
   says which name was chosen, for the status line.
Nothing here scans more than one folder; it is cheap on a slow laptop."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

GENERIC = {
    "model", "models", "deck", "decks", "output", "outputs", "document", "doc", "documents", "report", "file", "files",
    "presentation", "slides", "slide", "workbook", "spreadsheet", "sheet", "book", "book1", "untitled", "new", "newfile",
    "data", "result", "results", "test", "tmp", "temp", "draft", "final", "dcf", "valuation", "spread", "analysis",
    "template", "sample", "export", "my", "mydeck", "mymodel", "powerpoint", "excel", "word", "presentation1",
}
KINDS = {".xlsx": "workbook", ".xlsm": "workbook", ".pptx": "presentation", ".docx": "document", ".pdf": "document"}
_NOISE = re.compile(r"[\d\W_]+")
_VER = re.compile(r"(?:[ _-]v(\d+)| \((\d+)\))$", re.I)
_DATE = re.compile(r"^(\d{4}[-_.]?\d{2}[-_.]?\d{2})[ _-]")
_RECENT_MAX = 300
_LOCK = threading.Lock()


def is_generic(name: str) -> bool:
    """True for a name that tells the reader nothing: "model.xlsx", "deck (2).pptx", "output_final", "Book1"."""
    stem = _VER.sub("", Path(str(name or "")).stem).strip()
    words = [w for w in re.split(r"[\s_.-]+", stem.lower()) if w and not w.isdigit() and not re.fullmatch(r"v\d+", w)]
    return not words or all(w in GENERIC for w in words)


def friendly(name: str) -> str:
    """What the status line calls a file: its name, or, if the name is generic, what it is ("the Excel workbook")."""
    if not name:
        return "the file"
    if not is_generic(name):
        return Path(name).name
    return {"workbook": "the Excel workbook", "presentation": "the presentation",
            "document": "the document"}.get(KINDS.get(Path(name).suffix.lower(), ""), "the file")


def subject_of(text: str, limit: int = 48) -> str:
    """A short subject from a request or a title: "Build a DCF for Edita Food Industries" -> "Edita Food Industries"."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"^(?:please\s+)?(?:can you\s+)?(?:make|build|create|write|prepare|draft|put together|produce|generate)\s+"
               r"(?:me\s+)?(?:an?\s+|the\s+|a new\s+)?", "", t, flags=re.I)
    t = re.sub(r"^(?:excel|powerpoint|word|pdf|dcf|deck|presentation|spreadsheet|model|valuation|budget|report|document)"
               r"\b(?:\s+(?:model|deck|file))?\s+(?:about|on|for|of)\s+", "", t, flags=re.I) if re.match(
        r"^(?:excel|powerpoint|word|pdf|dcf|deck|presentation|spreadsheet|model|valuation)\b", t, re.I) else t
    t = re.split(r"[.\n:;!?]| (?:with|using|that|which|and then|from the|in excel|in powerpoint|answering|showing|covering|explaining)\b", t, maxsplit=1, flags=re.I)[0]
    t = re.sub(r"[\\/:*?\"<>|]+", " ", t).strip(" -_,")
    words = t.split()
    out = ""
    for w in words:
        if len(out) + len(w) + 1 > limit:
            break
        out = (out + " " + w).strip()
    return out


def descriptive(subject: str, ext: str, hint: str = "") -> str:
    """"Edita DCF valuation", "Water cycle explainer": the subject and the kind. `hint` may be a word such as "DCF"."""
    s = subject_of(subject)
    kind = {".xlsx": "workbook", ".xlsm": "workbook", ".pptx": "deck", ".docx": "document", ".pdf": "document"}.get(
        ext.lower(), "file")
    if hint:
        kind = hint
    if not s:
        return {"workbook": "Spreadsheet", "deck": "Presentation", "document": "Document"}.get(kind, "File")
    if re.search(rf"\b{re.escape(kind)}\b", s, re.I):
        return s[:1].upper() + s[1:]
    if hint == "DCF valuation" and re.search(r"\bdcf\b", s, re.I):
        return s[:1].upper() + s[1:]
    s = s[:1].upper() + s[1:]
    return f"{s} {kind}"


def convention(folder: Path) -> dict:
    """The folder's own naming style, read from the files already there: date prefix, version style, separator."""
    try:
        names = [p.stem for p in Path(folder).iterdir() if p.is_file() and not p.name.startswith(".")][:300]
    except OSError:
        names = []
    office = [n for n in names if n]
    dated = sum(1 for n in office if _DATE.match(n))
    under = sum(1 for n in office if "_" in n and " " not in n)
    spaced = sum(1 for n in office if " " in n)
    ver = [m for n in office for m in [_VER.search(n)] if m]
    style = "space"
    if ver:
        raw = ver[-1].group(0)
        style = "paren" if raw.strip().startswith("(") else ("under" if raw.startswith("_") else "space")
    n = max(1, len(office))
    return {"date": dated * 2 >= n and dated >= 2, "sep": "_" if under > spaced else " ", "ver": style,
            "date_fmt": next((_DATE.match(x).group(1) for x in office if _DATE.match(x)), "")}


def _recent_path() -> Path:
    from meshpool_harness import config
    return config.home() / "recent_outputs.json"


def _recent() -> list:
    try:
        v = json.loads(_recent_path().read_text(encoding="utf-8"))
        return [str(x) for x in v] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def remember(path) -> None:
    """Note a file we made, so its name is known when another folder picks a name later."""
    try:
        with _LOCK:
            cur = [p for p in _recent() if p != str(path)] + [str(path)]
            f = _recent_path()
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(cur[-_RECENT_MAX:]), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - a missing list only means one clash less is found
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "outname.remember")


def _taken(folder: Path, recent_names: set, stem: str, ext: str) -> bool:
    return (folder / (stem + ext)).exists() or (stem + ext).lower() in recent_names


def choose(folder, wanted: str, ext: str, subject: str = "", hint: str = "", edit_existing: bool = False,
           exact: bool = False) -> tuple:
    """(path, note): where to save a new file. `wanted` is the name the model or tool asked for (may be generic).
    note is "" when the name is as asked, else one plain sentence saying the name that was chosen and why.
    exact: `wanted` is a real name (a converted file's source), kept even when it is a word such as "report" or was
    used in another folder; only a file already in this folder gives it a number."""
    folder = Path(folder)
    ext = ext if ext.startswith(".") else "." + ext
    stem = Path(wanted or "").stem
    asked_generic = (not stem) or (not exact and is_generic(stem))
    conv = convention(folder)
    note = ""
    if asked_generic:
        base = descriptive(subject, ext, hint)
        if conv["sep"] == "_":
            base = base.replace(" ", "_")
        if conv["date"] and not _DATE.match(base):
            base = time.strftime("%Y-%m-%d") + ("_" if conv["sep"] == "_" else " ") + base
    else:
        base = stem
    if base.strip().lower() == folder.name.strip().lower():                 # a file named like its own folder
        base = f"{base}{'_' if conv['sep'] == '_' else ' '}{ {'.xlsx': 'workbook', '.pptx': 'deck'}.get(ext.lower(), 'file') }"
    recent_names = set() if exact else {Path(p).name.lower() for p in _recent()}
    first = base
    n = 1
    while _taken(folder, recent_names, base, ext):
        n += 1
        style = conv["ver"]
        base = f"{first}_v{n}" if style == "under" else (f"{first} ({n})" if style == "paren" and not asked_generic else
                                                        f"{first} v{n}")
    name = base + ext
    if asked_generic:
        note = f"Saved as {name}."
    elif base != first:
        note = f"{Path(wanted).name} was taken, so this one is {name}."
    return folder / name, note
