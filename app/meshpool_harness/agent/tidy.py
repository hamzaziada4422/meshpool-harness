"""What a turn left in the user's folder (work chats): which files are steps on the way, and a big heap of them put away.

Owner, Dec 2026 (Ferrari / Pirelli deck): asked for one PowerPoint, the chat folder ended with about 70 files - 60
diagnosis scripts, JSON batches, a CSV per sheet, three working copies of the workbook, a name map - and no deck. The
prompt already said "scratch files go in $TMPDIR"; a model under pressure ignores a sentence. The first two answers
moved what looked like scratch, and moved finished files with it.

The rule now: every file stays where it was made. The steps on the way (agent/worksteps.py) are folded into one row under
the turn's cards. Only when a turn leaves more than HEAP of them do those move, to <folder>/.meshpool/work/<stamp>/
(put_away); the row says so, and "Put back" returns each to its place (put_back). The files that were there before the
turn are never touched, and nothing is deleted.
"""
from __future__ import annotations

import contextlib
import os
import re
import threading
import time
import weakref
from pathlib import Path

from meshpool_harness.agent import worksteps as WS

WORK_DIR = (".meshpool", "work")
STAMP = re.compile(r"\d{8}-\d{6}(?:-\d+)?")
HEAP = 10                       # a turn that leaves more steps on the way than this gets its folder tidied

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
    # 0 stops the end-of-turn tidy that folds working files into one row and puts away a big heap of them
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


# Chats in the middle of a turn. Two of them in one folder never move files there: the chat that ended first once moved
# away what the other had just made, a finished deck included (testkit/all_tools.py, six chats in one folder, 0.0.52).
_AT_WORK: weakref.WeakSet = weakref.WeakSet()
_LOCK = threading.Lock()


def _overlap(a, b) -> bool:
    """Is one of these folders the other one, or inside it?"""
    a, b = (os.path.realpath(str(x)) + os.sep for x in (a, b))
    return a.startswith(b) or b.startswith(a)


def begin(agent) -> None:
    """A chat starts a turn: remember what its folder holds, and who else is at work there."""
    agent._tidy_before, agent._tidy_t0 = agent._tidy_start = snapshot(agent.root), time.time()
    agent._work_steps, agent._tidy_alone = WS.Steps(), True
    with _LOCK:
        for other in [o for o in _AT_WORK if o is not agent and getattr(o, "_in_turn", False)]:
            if _overlap(agent.root, other.root):
                agent._tidy_alone = other._tidy_alone = False
                if os.path.realpath(str(agent.root)) == os.path.realpath(str(other.root)):
                    agent._tidy_start = other._tidy_start      # the last to end hides the check files of both
        _AT_WORK.add(agent)


def end(agent) -> tuple[bool, bool]:
    """The chat's turn ends: (was it alone in its folder all the time, is nobody else at work there now)."""
    with _LOCK:
        _AT_WORK.discard(agent)
        busy = any(getattr(o, "_in_turn", False) and _overlap(agent.root, o.root) for o in _AT_WORK)
    return bool(getattr(agent, "_tidy_alone", False)), not busy


def _typed(text) -> str:
    """What the person wrote, without the notes only the model sees that follow it."""
    return str(text or "").split("\n\n\u200b")[0]


def asked(texts, existing=()) -> tuple[set[str], set[str]]:
    """(extensions the user's messages ask for, file names they name). A name of a file that already exists (the
    attachment, "about Model.xlsx") is the input, not a request for that kind."""
    exts: set[str] = set()
    names: set[str] = set()
    have = {Path(p).name.lower() for p in existing or ()}
    for t in texts or ():
        t = _typed(t)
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


_PICTURE = r"\b(?:images?|pictures?|png|jpe?g|svg|photos?|logos?|icons?|illustrations?)\b|صورة|صور|شعار|أيقونة"


def made(root, before: set[str], since: float) -> list[str]:
    """The files this turn made under root, as paths in it."""
    out, root = [], Path(root)
    for rel in sorted((snapshot(root, cap=40000) or set()) - before):
        if Path(rel).name.startswith(("~$", ".~lock")):
            continue
        try:
            if not since or (root / rel).stat().st_mtime >= since - 2:         # older: put there by someone else
                out.append(rel.replace(os.sep, "/"))
        except OSError:
            continue
    return out


def on_the_way(root, before: set[str] | None, since: float = 0.0, steps: WS.Steps | None = None, new=None) -> list[str]:
    """The files this turn made (`new`) that were steps on the way to its result, as paths in root."""
    if before is None:
        return []
    root = Path(root)
    changed = [rel for rel in before if since and _touched(root / rel, since)]
    return sorted(WS.folded(root, before, made(root, before, since) if new is None else new, steps, changed))


def _touched(p: Path, since: float) -> bool:
    try:
        return p.stat().st_mtime >= since
    except OSError:
        return False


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
    for rel in made(root, before, since):
        p = root / rel
        m = _SIDECAR.match(p.name)
        if not m or not any((p.parent / (m["stem"] + e)).exists() for e in _DELIVERABLE):
            continue
        try:
            dest = p.parent / ".meshpool" / "sidecars" / p.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, dest)
            moved.append((p, dest))
        except OSError:
            continue
    return moved


def put_away(root, files) -> tuple[str, list[str]]:
    """Move these files (paths in root) to <root>/.meshpool/work/<stamp>/, each at its own path there, and remove the
    folders this leaves empty. Returns (stamp, what moved)."""
    root = Path(root)
    first = time.strftime("%Y%m%d-%H%M%S")
    for i in range(1, 1000):
        stamp = first if i == 1 else f"{first}-{i}"
        try:
            root.joinpath(*WORK_DIR, stamp).mkdir(parents=True)
            break
        except FileExistsError:
            continue
    moved = _move(root, root.joinpath(*WORK_DIR, stamp), files)
    if not moved:
        root.joinpath(*WORK_DIR, stamp).rmdir()
    return stamp, moved


def away(root, stamp: str) -> set[str]:
    """The files put_away moved there that are still there, by the paths they had in root."""
    d = Path(root).joinpath(*WORK_DIR, stamp)
    return {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() or p.is_symlink()} if STAMP.fullmatch(stamp) else set()


def put_back(root, stamp: str) -> tuple[list[str], list[str]]:
    """Return every file of put_away to its place: (what came back, what stays because another file has its name now)."""
    files = sorted(away(root, stamp))
    here = Path(root).joinpath(*WORK_DIR, stamp)
    back = _move(here, Path(root), files)
    if files:
        with contextlib.suppress(OSError):                     # some are still in it
            here.rmdir()
    return back, [f for f in files if f not in back]


def _move(start: Path, to: Path, files) -> list[str]:
    """Move these files from one folder to the other, never over a file that is there, and remove the folders left empty."""
    moved = []
    for rel in files:
        try:
            if os.path.lexists(to / rel):
                continue
            (to / rel).parent.mkdir(parents=True, exist_ok=True)
            os.replace(start / rel, to / rel)
            moved.append(rel)
        except OSError:
            continue                                           # open in another program (Windows): left where it is
    for d in sorted({d for rel in moved for d in Path(rel).parents if d.name}, key=lambda x: -len(x.parts)):
        with contextlib.suppress(OSError):                     # not empty
            (start / d).rmdir()
    return moved


def note(stamp: str, moved: list[str]) -> str:
    """What the chat and the model are told about put_away."""
    shown = ", ".join(moved[:6]) + (f" and {len(moved) - 6} more" if len(moved) > 6 else "")
    return f"{len(moved)} working files were put away in {'/'.join(WORK_DIR)}/{stamp}: {shown}."
