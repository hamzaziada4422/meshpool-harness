"""Workspace preload for the lean code lane: what an agent's first two or three calls would fetch, given up front.

Codex, Pi and OpenCode all open a task the same way: `ls`, `cat` the files the request names, `git log`/`git status`,
`python --version`. Each of those is a full model round trip (the whole prefix re-sent, a reply generated). Agentless and
Aider's repo map showed that handing the model the project's layout and the relevant source up front removes those
rounds without hurting solves. Here: the file list, the git state, the interpreter, and the full text of the files
most likely to matter, inside a fixed character budget. Everything is computed locally (no model call) and the block
rides on the first user message, so it is part of the cached prefix for every later call.

Off: MH_PRELOAD=0. Budget: MH_PRELOAD_CHARS (default 14000). The large-codebase line: MH_LARGE_REPO_NOTE=0 turns it off.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv", ".mypy_cache", ".ruff_cache",
             "dist", "build", ".tox", ".idea", ".vscode", ".next", ".meshpool", ".run", "target"}
TEXT_EXTS = {".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".toml", ".cfg", ".ini", ".yaml",
             ".yml", ".md", ".txt", ".csv", ".tsv", ".sh", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".c", ".h",
             ".cc", ".cpp", ".hpp", ".cs", ".swift", ".sql", ".html", ".css", ".xml", ".env.example", ""}
MAX_LIST = 200
MAX_FILE = 9000           # characters: a bigger file is listed with its size, not inlined


def _files(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(filenames):
            if f.startswith(".") and f not in (".env.example",):
                continue
            out.append(Path(dirpath) / f)
            if len(out) >= 2000:
                return out
    return out


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def _regular(p: Path) -> bool:
    """A plain file of its own: not a FIFO or device (opening one can block or never end) and not a symlink (it can
    point anywhere, ~/.ssh included)."""
    try:
        return stat.S_ISREG(os.lstat(p).st_mode)
    except OSError:
        return False


def _is_text(p: Path) -> bool:
    if p.suffix.lower() not in TEXT_EXTS or not _regular(p):
        return False
    try:
        with open(p, "rb") as f:
            head = f.read(2048)
    except OSError:
        return False
    return b"\0" not in head


def _words(p: Path) -> str | None:
    """All of a text file in its own words, whatever encoding it was saved in (docread.decode_text). None when it could not be
    decoded, or when what came out reads as nonsense (Russian or Japanese in an old encoding): such a file is listed and not
    shown, because the block tells the model not to open again what it shows."""
    raw = p.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        from meshpool_harness import docread
        from meshpool_harness import text_guess as TG
        text = docread.decode_text(raw, cut=False)
        # "£" is taken out first: beside a price it is no doubt, and a till export often has no other sign of its encoding
        if "\ufffd" in text or not TG.reads_right(docread.encoding_of(raw)[0], text.replace("\u00a3", "")):
            return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _git(root: Path) -> str:
    from meshpool_harness import bundled
    git = bundled.git_exe()                                 # the app's own Git (never the macOS developer-tools prompt)
    if not (root / ".git").exists() or not git:
        return "not a git repository"
    try:
        from meshpool_harness.core.tools import safe_git    # the repo's own config runs no program here
        r = subprocess.run([git, *safe_git("log", "--oneline", "--no-textconv", "-5")[1:]], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        log = r.stdout.strip() if r.returncode == 0 else ""
        s = subprocess.run([git, *safe_git("status", "--short")[1:]], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=5)
        st = s.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    parts = ["recent commits:\n" + log if log else "no commits yet"]
    if st:
        lines = st.splitlines()
        parts.append("uncommitted changes:\n" + "\n".join(lines[:20]) + (f"\n... {len(lines) - 20} more" if len(lines) > 20 else ""))
    return "\n".join(parts)


def _python() -> str:
    exe = shutil.which("python3") or shutil.which("python")
    if not exe:
        return ""
    from meshpool_harness import config as C
    got = C.program_version(exe)                   # once per program file, not once per chat
    return got[1] if got else ""


def is_large(root, budget: int | None = None) -> bool:
    """Too large to show in the workspace block: over MAX_LIST files, or over 4x the preload budget in bytes."""
    budget = budget or int(os.environ.get("MH_PRELOAD_CHARS", "14000"))
    try:
        files = _files(Path(root))
    except OSError:
        return False
    return len(files) > MAX_LIST or sum(_size(p) for p in files) > 4 * budget


def build(root, request: str = "", budget: int | None = None, seen=None, code: bool = True) -> str:
    """seen(path, text): called for every file whose full text goes into the block. code False: a chat of the Chat tab,
    whose folder of letters is no codebase (three Word files got "find the tests that cover it")."""
    root = Path(root)
    budget = budget or int(os.environ.get("MH_PRELOAD_CHARS", "14000"))
    files = _files(root)
    if not files:
        return ""
    rel = [p.relative_to(root).as_posix() for p in files]
    words = {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", request or "")}
    named = {m.lower() for m in re.findall(r"[\w./-]+\.\w+", request or "")}

    def score(i: int) -> tuple:
        r = rel[i]
        stem = Path(r).stem.lower()
        hit = (r.lower() in named or Path(r).name.lower() in named) * 100 + (stem in words) * 20
        try:
            size = files[i].stat().st_size
        except OSError:
            size = 10 ** 9
        return (-hit, "test" in r.lower(), size)

    order = sorted(range(len(files)), key=score)
    listing = []
    for r, p in zip(rel[:MAX_LIST], files[:MAX_LIST]):
        try:
            listing.append(f"{r} ({p.stat().st_size} B)")
        except OSError:
            listing.append(r)
    if len(rel) > MAX_LIST:
        listing.append(f"... and {len(rel) - MAX_LIST} more files")
    used = sum(len(x) + 1 for x in listing)
    shown = []
    for i in order:
        p = files[i]
        if _size(p) > MAX_FILE * 4 or not _is_text(p):
            continue                                  # never read a big file whole just to find it is too long
        try:
            text = _words(p)
        except OSError:
            continue
        if text is None or len(text) > MAX_FILE or used + len(text) > budget:
            continue
        shown.append(f'<file path="{rel[i]}">\n{text.rstrip()}\n</file>')
        if seen is not None:
            seen(p, text)
        used += len(text) + 30
    # A large codebase: the block can only list it, and the economy prompt ("read what you need in one turn") then
    # pushed the model to patch before it understood the code. broad2 (swe_sympy): core edited after ~6 turns and
    # looped patch -> check (4.8 edits, 9.3 checks), where Codex read for ~19 turns, edited once and checked once.
    large = len(files) > MAX_LIST or sum(_size(p) for p in files) > 4 * budget
    env = [x for x in (_python(), _git(root)) if x] if code else []
    if code:
        head = "meshpool read the project for you before your first turn: its files" + (
            ", the git state and the full text of the files below. They are current; do not list them, or cat the ones shown, again." if shown else
            " and the git state. They are current; do not list them again. No file's text is shown here.")
    else:                                             # a folder of PDFs: "do not open those again" kept the model from the papers
        head = "The files in this folder now" + (", with the full text of the ones shown below. Do not list them or open those shown in full again. "
                                                 "Open any other one you need." if shown else ".")
    out = ["<workspace>", head,
           "Files:\n" + "\n".join(listing)]
    if env:
        out.append("Environment: " + "\n".join(env))
    out += shown
    if large and code and os.environ.get("MH_LARGE_REPO_NOTE", "1") != "0":
        out.append("This is a large codebase and most of it is not shown above. Before your first edit, find the code "
                   "involved and the tests that cover it (rg), read them, and understand the cause; then make one "
                   "complete fix and run the most relevant tests once.")
    out.append("</workspace>")
    return "\n\n".join(out)
