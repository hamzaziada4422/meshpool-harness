"""Only the files the user asked for stay in their folder (work chats).

Owner, Dec 2026 (Ferrari / Pirelli deck): asked for one PowerPoint, the chat folder ended with about 70 files - 60
diagnosis scripts, JSON batches, a CSV per sheet, three working copies of the workbook, a name map - and no deck. The
prompt already said "scratch files go in $TMPDIR"; a model under pressure ignores a sentence. This makes it hold
whatever the model does:

- a helper file (script, JSON, CSV, text, log) written by a file tool into the user's folder is refused up front,
  with the private $TMPDIR path to use instead (helper_refusal);
- at the end of every turn, the files the turn created in the user's folder whose kind the user did not ask for are
  moved to <folder>/.meshpool/work/<stamp>/ (strays, put_away): nothing is deleted, the user's own files and the
  files that were there before the turn are never touched, and the chat says what was moved and where.

What counts as asked: the kinds the user's messages name in words ("a deck", "an Excel model", "a CSV") or by a new
file name ("save it as plan.xlsx"). A file the user named is always kept. When the messages name no kind at all,
only pure helper files (scripts, JSON, logs) are moved, never a document, workbook, deck, picture or CSV.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import weakref
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

WORK_DIR = (".meshpool", "work")

# Files that are only ever working material in a documents chat, unless the user asks for that kind.
HELPER = (".py", ".pyc", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".vbs", ".bas",
          ".r", ".sql", ".json", ".jsonl", ".log", ".tmp", ".bak", ".patch", ".diff", ".pkl", ".pickle", ".npy", ".sig")
# Files that are deliverables when asked for and working material when not (a CSV dump of each sheet, a PDF render to
# check the slides, a second workbook copy, a notes file).
MAYBE = (".csv", ".tsv", ".txt", ".md", ".xlsx", ".xlsm", ".xls", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".png",
         ".jpg", ".jpeg", ".svg", ".html", ".htm", ".odt", ".ods", ".odp", ".xml", ".zip")

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".meshpool", ".venv", "venv", "meshpool outputs"}

# What each kind of deliverable is called in a request. A word names a kind only outside a file name.
_KINDS = (
    ((".pptx", ".ppt", ".odp"), r"\b(?:decks?|presentations?|slides?|slideshows?|power ?points?|pptx|ppts?|keynote)\b"),
    ((".xlsx", ".xlsm", ".xls", ".ods"),
     r"\b(?:excel|xlsx|xls|spreadsheets?|workbooks?|sheets?|tabs?|three[- ]statement|3[- ]statement|"
     r"(?:dcfs?|lbos?)(?!\s+(?:decks?|presentations?|slides?|pitch|pages?|memos?|reports?))|"
     r"(?:financial|valuation|operating|budget|forecast|revenue|pricing|cash ?flow|p&l|saas|merger|accretion)"
     r"\s+models?|(?:build|make|create|prepare|draft|update|fix|repair|edit)\s+(?:a\s+|an\s+|the\s+|my\s+|this\s+)?"
     r"(?:[\w&-]+\s+){0,2}?models?)\b"),
    ((".docx", ".doc", ".odt", ".pdf"), r"\b(?:word|docx|documents?|memos?|memorand(?:um|a)|reports?|letters?|contracts?|"
                                r"briefs?|briefings?|proposals?|one[- ]pagers?|white ?papers?|essays?|articles?)\b"),
    ((".pdf",), r"\bpdfs?\b"),
    ((".csv", ".tsv"), r"\b(?:csvs?|tsvs?|comma[- ]separated)\b"),
    ((".md",), r"\b(?:markdown|md files?|\.md)\b|\blogs?\b"),
    ((".txt",), r"\b(?:text files?|txt|plain text|notes? files?)\b"),
    ((".json", ".jsonl"), r"\bjson\b"),
    ((".xml",), r"\bxml\b"),
    ((".html", ".htm"), r"\b(?:html|web ?pages?|websites?|landing pages?)\b"),
    ((".zip",), r"\b(?:zip|archive)\b"),
    ((".png", ".jpg", ".jpeg", ".svg"), r"\b(?:images?|pictures?|png|jpe?g|svg|charts?|graphs?|logos?|icons?|"
                                        r"diagrams?|infographics?|illustrations?|photos?)\b"),
    ((".py", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".vbs", ".bas", ".r",
      ".sql"), r"\b(?:scripts?|python|code|macros?|vba|programs?|bash|powershell|javascript|sql)\b"),
    ((".log",), r"\blogs?\b"),
)
# The same kinds asked for in Arabic (meshpool's users write in Arabic as often as in English).
_KINDS += (
    ((".pptx", ".ppt", ".odp"), r"عرض(?:ا)? تقديمي|شرائح|شريحة|بوربوينت|باوربوينت|بريزنتيشن"),
    ((".xlsx", ".xlsm", ".xls", ".ods"), r"إكسل|اكسل|إكسيل|جدول بيانات|ملف بيانات|نموذج مالي|مصنف"),
    ((".docx", ".doc", ".odt", ".pdf"), r"وورد|مستند|تقرير|مذكرة|خطاب|رسالة|عقد"),
    ((".pdf",), r"بي دي إف|بي دي اف"),
)
_NAMED = re.compile(r"(?<![\w.()-])[.()-]*\w[\w .()&-]*?\.([A-Za-z0-9]{1,5})\b")
_FILE_WORD = re.compile(r"(?<![\w.()-])[.()-]*\w[\w.()-]*\.[A-Za-z0-9]{1,5}\b")


def enabled() -> bool:
    # 0 stops the end-of-turn tidy that moves helper scripts and scratch files out of the user's folder
    return os.environ.get("MH_TIDY_OUTPUTS", "1") != "0"


def snapshot(root, cap: int = 20000) -> set[str] | None:
    """The files under root now, as relative paths: what a turn finds there is never moved. None when the folder is too
    big to list quickly (then nothing is moved at the end of the turn; the up-front refusal still holds)."""
    out: set[str] = set()
    root = str(root)
    try:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x.lower() not in _SKIP_DIRS and not x.startswith(".")]
            for f in files:
                out.add(os.path.relpath(os.path.join(d, f), root))
                if len(out) > cap:
                    return None
    except OSError:
        return None
    return out


# Chats at work in one folder at the same time, by folder: they tidy it together, when the last of them ends its turn.
# Each on its own, the chat that ended first moved away what the other had just made, a finished deck included
# (testkit/all_tools.py, six chats in one folder, 0.0.52).
_TOGETHER: dict[str, dict] = {}
_LOCK = threading.Lock()


def _said(agent) -> list[str]:
    return list(getattr(agent, "_user_said", None) or []) or [getattr(agent, "_asked_text", "") or ""]


def _drop_ended(g: dict, but=None) -> None:
    """A turn that ended without end() is not waited for."""
    for i, ref in list(g["at_work"].items()):
        a = ref()
        if a is None or a is but or not getattr(a, "_in_turn", False):
            g["texts"] += _said(a) if a is not None else []
            g["leave"] = g["leave"] or a is None           # what it was asked for is not known
            del g["at_work"][i]


def begin(agent, before: set[str] | None, t0: float) -> None:
    """A chat starts a turn in its folder, which held these files."""
    key = os.path.realpath(str(agent.root))
    with _LOCK:
        for k in list(_TOGETHER):
            _drop_ended(_TOGETHER[k], agent)
            if not _TOGETHER[k]["at_work"]:
                del _TOGETHER[k]
        g = _TOGETHER.setdefault(key, {"before": before, "t0": t0, "texts": [], "at_work": {}, "leave": before is None})
        g["at_work"][id(agent)] = weakref.ref(agent)
        for k, other in _TOGETHER.items():                 # a chat in a folder inside this one, or around it
            if k != key and ((k + os.sep).startswith(key + os.sep) or (key + os.sep).startswith(k + os.sep)):
                g["leave"] = other["leave"] = True


def end(agent) -> tuple[set[str], list[str], float] | None:
    """The chat's turn ends: (files there before, what the user asked for, since when) for the tidy, over every chat
    that was at work in the folder meanwhile. None while another still is, or when the files cannot be told apart."""
    key = os.path.realpath(str(agent.root))
    with _LOCK:
        g = _TOGETHER.get(key)
        if g is None or g["at_work"].pop(id(agent), None) is None:
            return None
        g["texts"] += _said(agent)
        _drop_ended(g)
        if g["at_work"]:
            return None
        del _TOGETHER[key]
        return None if g["leave"] else (g["before"], g["texts"], g["t0"])


def built_for_others(scope: str, since: float) -> set[str]:
    """Files that office builds of other chats put in place since then: a build goes on after its chat's turn, and its
    deck can arrive in the middle of another chat's."""
    out: set[str] = set()
    try:
        from meshpool_harness import config as C
        for f in (*C.runs_dir().glob("sessions/*/office-jobs/*/job.json"), *C.runs_dir().glob("office-jobs/*/*/job.json")):
            try:
                if f.stat().st_mtime < since - 2:
                    continue
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if r.get("scope") != scope:
                out.update(os.path.realpath(p) for p in r.get("delivered") or [])
    except Exception as e:  # noqa: BLE001 - no records: nothing to leave out
        swallowed(e, "agent.tidy.built_for_others")
    return out


def asked(texts, existing=()) -> tuple[set[str], set[str]]:
    """(extensions the user's messages ask for, file names they name). A name of a file that already exists (the
    attachment, "about Model.xlsx") is the input, not a request for that kind."""
    exts: set[str] = set()
    names: set[str] = set()
    have = {Path(p).name.lower() for p in existing or ()}
    for t in texts or ():
        t = str(t or "").split("\n\n​")[0]                 # notes only the model sees follow this
        for m in _FILE_WORD.finditer(t):
            nm = m.group(0).strip(".()-").lower()
            if nm and nm not in have:
                names.add(nm)
                exts.add("." + nm.rsplit(".", 1)[-1])
        bare = _FILE_WORD.sub(" ", t)
        found: set[str] = set()
        for kind, rx in _KINDS:
            if re.search(rx, bare, re.I):
                found.update(kind)
        # "a workbook with a chart", "a deck with charts": the chart is inside the office file, not a picture beside it
        # (stress run: a chart request left preview-1.png and preview-2.png). A picture counts only when it is named
        # as one ("a PNG of the chart", "an image") or no office file is asked for.
        if found & {".xlsx", ".pptx", ".docx"} and not re.search(_PICTURE, bare, re.I):
            found -= {".png", ".jpg", ".jpeg", ".svg"}
        exts.update(found)
    return exts, names


_PICTURE = r"\b(?:images?|pictures?|png|jpe?g|svg|photos?|logos?|icons?|illustrations?)\b"


# A copy the agent kept for itself, whatever was asked: the stress run's "Sort scores.xlsx" left scores_backup.xlsx
# (unreadable, at that) beside the sorted file.
_WORKING_COPY = re.compile(r"(?:^|[\W_])(?:backups?|bak|copy|orig(?:inal)?|old|tmp|temp|before|scratch|working|preview|render|snapshot)(?:$|[\W_\d])",
                           re.I)


def strays(root, before: set[str] | None, texts, since: float = 0.0) -> list[Path]:
    """The files this turn created under root that the user did not ask for (see the module note)."""
    if before is None:
        return []
    root = Path(root)
    exts, names = asked(texts, before)
    now = snapshot(root, cap=40000) or set()
    # a picture or a CSV beside the deck that was asked for is working material; when the turn made nothing of the
    # kind asked for, it is the only thing the user got (a slide drawn as a PNG): it stays, and the review says why
    # it is the wrong kind
    made_asked = any(Path(rel).suffix.lower() in exts for rel in now - before)
    movable = HELPER + (MAYBE if exts and made_asked else ())
    out = []
    for rel in sorted(now - before):
        p = root / rel
        ext = p.suffix.lower()
        if p.name.lower() in names:
            continue
        copy_ = ext in MAYBE and bool(_WORKING_COPY.search(p.stem))     # "scores_backup.xlsx", "deck copy.pptx"
        if not copy_ and (ext not in movable or ext in exts):
            continue
        if p.name.startswith(("~$", ".~lock")):
            continue
        try:
            if since and p.stat().st_mtime < since - 2:
                continue                                       # older than the turn: put there by someone else
        except OSError:
            continue
        out.append(p)
    return out


_SIDECAR = re.compile(r"^(?P<stem>.+)\.(?:brief|provenance|recompute|storyline|facts|qa|slides)\.json(?:\.sig)?$", re.I)
_DELIVERABLE = (".pptx", ".xlsx", ".xlsm", ".docx", ".pdf")


def hide_sidecars(root, before: set[str] | None, since: float = 0.0) -> list[tuple[Path, Path]]:
    """The signed check files an engine wrote beside a deliverable this turn ("deck.provenance.json" and its ".sig")
    move together to <folder>/.meshpool/sidecars/, where the checkers still find them (integrity.sidecar_path). Moved
    to the work folder one by one, the JSON left and its ".sig" stayed in the user's folder (stress run, Dec 2026), and
    the deck lost the provenance its checks read."""
    if before is None:
        return []
    root = Path(root)
    moved = []
    for rel in sorted((snapshot(root, cap=40000) or set()) - before):
        p = root / rel
        m = _SIDECAR.match(p.name)
        if not m or not any((p.parent / (m["stem"] + e)).exists() for e in _DELIVERABLE):
            continue
        try:
            if since and p.stat().st_mtime < since - 2:
                continue
            dest = p.parent / ".meshpool" / "sidecars" / p.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, dest)
            moved.append((p, dest))
        except OSError:
            continue
    return moved


def put_away(root, files, stamp: str | None = None) -> tuple[Path | None, list[tuple[Path, Path]]]:
    """Move these files under <root>/.meshpool/work/<stamp>/, keeping their relative paths, then remove the folders the
    move left empty (only ones that are now empty). Returns (the folder, [(from, to)])."""
    root = Path(root)
    if not files:
        return None, []
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    used = root.joinpath(*WORK_DIR)                             # the name of a second that is taken gets a number
    dest_root = next(d for n in range(1, 10_000) if not (d := used / (stamp if n == 1 else f"{stamp}-{n}")).exists())
    moved = []
    dirs = set()
    for f in files:
        try:
            rel = Path(f).resolve().relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        dest = dest_root / rel
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(f, dest)
        except OSError:
            continue                                           # open in another program (Windows): left where it is
        moved.append((Path(f), dest))
        dirs.update(Path(f).parents)
    for d in sorted(dirs, key=lambda x: -len(x.parts)):
        try:
            if d.resolve() != root.resolve() and root.resolve() in d.resolve().parents and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    return dest_root, moved


def note(root, folder: Path | None, moved) -> str:
    if not moved:
        return ""
    root = Path(root)
    names = [os.path.relpath(a, root) for a, _ in moved]
    shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
    where = os.path.relpath(folder, root) if folder else ".meshpool/work"
    return (f"Kept only the files you asked for: {len(moved)} working file{'s' if len(moved) != 1 else ''} this turn "
            f"made ({shown}) moved to {where} in this folder.")


def helper_refusal(path: str, root, texts, scratch: str, existed: bool) -> str:
    """A file tool about to create a helper file (a script, JSON, a CSV dump) in the user's folder: refused, with the
    private folder to use. "" to let the write go ahead (an existing file, a kind the user asked for, a scratch path)."""
    # 1 refuses a helper script/JSON/CSV written into the user's folder mid-turn. Off by default: the model then runs
    # the script from the folder anyway and the turn fails (golden replays, Dec 2026); the turn-end tidy moves such
    # files out of the folder all the same
    if existed or not path or os.environ.get("MH_HELPER_WRITE_GUARD", "0") != "1":
        return ""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in HELPER + (".csv", ".tsv", ".txt"):
        return ""
    try:
        q = (Path(root) / p).resolve() if not p.is_absolute() else p.resolve()
        if scratch and Path(scratch).resolve() in q.parents:
            return ""
        if Path(root).resolve() not in q.parents:
            return ""
        if any(x.startswith(".") for x in q.relative_to(Path(root).resolve()).parts[:-1]):
            return ""
    except (OSError, ValueError):
        return ""
    exts, names = asked(texts)
    if ext in exts or p.name.lower() in names:
        return ""
    where = (str(Path(scratch) / p.name) if scratch else "$TMPDIR/" + p.name)
    return (f"[meshpool] Not run: {p.name} is a working file, and only the files the user asked for go in their "
            f"folder. Write it to {where} instead ($TMPDIR is private to this task), and run it from there.")
