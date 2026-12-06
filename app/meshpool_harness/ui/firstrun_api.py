"""First run from the user's own files, and "While you were away".

    GET  /api/firstrun/scan?folder=      3 starters tied to real files: only names, types, sizes and dates are read
    POST /api/firstrun/samples           copy 3 small bundled samples into "meshpool samples" and return a starter
    GET  /api/away                       finished runs and cards since the user last looked
    POST /api/away/seen                  the user has looked
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs

from meshpool_harness import config as C


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SKIP_DIRS = {"node_modules", ".git", "__pycache__", "venv", ".venv", "Library", "AppData"}
SAMPLES = ("Q3_sales.xlsx", "meeting-notes.docx", "customer-feedback.csv")
MAX_STARTERS = 5
SAMPLE_PROMPT = "Summarize Q3_sales.xlsx in one slide: the headline, the regions behind target, and one next step."
# The first-launch starters: each works on one bundled sample, so a new user's first click gives a real file
SAMPLE_STARTERS = (
    ("Turn sales figures into a slide", SAMPLE_PROMPT),
    ("Pull action items from meeting notes",
     "Read meeting-notes.docx and write the action items as a Word file: who does what, by when."),
    ("Find the top complaints in feedback",
     "Read customer-feedback.csv and make an Excel workbook of the top complaints, with counts and a chart."),
)


def _allowed(folder: str, picked: bool = False) -> Path | None:
    """Only folders the user already gave Meshpool (a project, a project's linked folder, a chat's folder), or its own
    project folder. picked=True: the user has just chosen this folder in the folder picker, so it is theirs to read
    names from, as long as it sits in their own home folder."""
    try:
        p = Path(folder).expanduser().resolve()
    except (OSError, ValueError):
        return None
    if not p.is_dir():
        return None
    try:
        from meshpool_harness.ui import workbench as W
        from meshpool_harness.ui.desktop import default_project
        roots = [Path(r["path"]).resolve() for r in W.projects() if r.get("path")] + [default_project().resolve()]
        try:
            roots += [r.resolve() for r in W.known_roots()]        # also the folders linked to a project
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.firstrun_api._allowed")
        if any(p == r or r in p.parents for r in roots):
            return p
        if picked:
            try:
                if not any(x.startswith(".") for x in p.relative_to(Path.home().resolve()).parts):
                    return p
            except ValueError:
                pass
    except Exception:  # noqa: BLE001
        return p
    return None


def starters_for(files: list[dict]) -> list[dict]:
    """Up to MAX_STARTERS starters from file names and types (never contents), most recent files first: a workbook gets
    "Check the numbers in X", a CSV "Summarize X", and so on. Two files of the same kind may each get one."""
    files = sorted(files, key=lambda f: -f["mtime"])
    pick: list[dict] = []
    rules = [("sheet", 2), ("doc", 1), ("deck", 1), ("pdf", 1), ("text", 1)]
    for kind, n_max in rules:
        for f in [x for x in files if x["kind"] == kind][:n_max]:
            if len(pick) >= MAX_STARTERS:
                break
            n, ext = f["name"], Path(f["name"]).suffix.lower()
            if kind == "sheet":
                text = f"Check the numbers in {n}" if ext in (".xlsx", ".xls") else f"Summarize {n}"
            elif kind == "deck":
                text = f"Turn {n} into a one-page memo"
            elif kind == "pdf":
                text = f"Summarize {n} in five bullet points"
            else:
                text = f"Turn {n} into an action plan"
            pick.append({"label": text[:48], "prompt": text + ".", "file": f["path"], "name": n})
    return pick[:MAX_STARTERS]


KINDS = {".xlsx": "sheet", ".xls": "sheet", ".csv": "sheet", ".docx": "doc", ".doc": "doc", ".pptx": "deck",
         ".pdf": "pdf", ".md": "text", ".txt": "text"}


def scan(folder: str, limit: int = 300, picked: bool = False) -> dict:
    if not folder:                                   # no folder chosen yet: Meshpool's own project folder
        from meshpool_harness.ui.desktop import default_project
        folder = str(default_project())
    p = _allowed(folder, picked)
    if p is None:
        return {"files": 0, "starters": []}
    files: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(p):
        rel = Path(dirpath).relative_to(p).parts
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")] if len(rel) < 2 else []
        for n in filenames:
            if len(files) >= limit:
                break
            kind = KINDS.get(Path(n).suffix.lower())
            if not kind or n.startswith((".", "~$")):
                continue
            f = Path(dirpath) / n
            try:
                st = f.stat()
            except OSError:
                continue
            if f.is_file():
                files.append({"name": n, "path": str(f), "kind": kind, "size": st.st_size, "mtime": st.st_mtime})
        if len(files) >= limit:
            break
    return {"files": len(files), "starters": starters_for(files), "folder": str(p)}


def samples(starter: int = 0) -> dict:
    from meshpool_harness.ui.desktop import default_project
    dst = C.kept_or_new(default_project(), "meshpool samples", "Meshpool samples")   # an older copy keeps its name
    dst.mkdir(parents=True, exist_ok=True)
    src = C.APP / "defaults" / "samples"
    for n in SAMPLES:
        if (src / n).is_file() and not (dst / n).exists():
            shutil.copy2(src / n, dst / n)
    try:
        from meshpool_harness.ui import workbench as W
        W.add_project(str(dst), dst.name)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.firstrun_api.samples")
    i = starter if isinstance(starter, int) and 0 <= starter < len(SAMPLE_STARTERS) else 0
    return {"folder": str(dst), "files": [n for n in SAMPLES if (dst / n).exists()], "prompt": SAMPLE_STARTERS[i][1],
            "starters": [{"label": a, "prompt": b} for a, b in SAMPLE_STARTERS]}


def handle(method: str, u, body: bytes = b""):
    import json
    q = parse_qs(u.query)
    if u.path == "/api/firstrun/scan" and method == "GET":
        return 200, scan((q.get("folder") or [""])[0], picked=(q.get("picked") or [""])[0] == "1")
    if u.path == "/api/firstrun/samples" and method == "POST":
        try:
            n = int((json.loads(body or b"{}") or {}).get("starter") or 0)
        except (ValueError, TypeError, AttributeError):
            n = 0
        return 200, samples(n)
    if u.path == "/api/away" and method == "GET":
        from meshpool_harness import away
        return 200, away.report()
    if u.path == "/api/away/seen" and method == "POST":
        from meshpool_harness import away
        away.mark_seen()
        return 200, {"ok": True}
    return 404, {"error": "not found"}
