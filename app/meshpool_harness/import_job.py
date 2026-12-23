"""One import of a ChatGPT or Claude data export, run in the background with a progress the page can poll, and kept in a
short history so it can be undone.

Steps: read the zip (every conversations*.json, projects, the export's own memory file), save every conversation as a
searchable thread, turn Claude projects into skills, import the memory file, and distill the whole history into facts for
the review tray (memory_distill). Importing the same export again adds nothing: threads and facts are matched by id and by
wording. `undo` removes what one import added (threads, facts still waiting in the tray, skills it made).
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import threading
import time
import uuid

from meshpool_harness import chat_import as CI
from meshpool_harness import fsio
from meshpool_harness.errors import why as _why

PHASES = ("reading", "chats", "projects", "memory", "done")
_LOCK = threading.Lock()
_MEM_FILE = re.compile(r"memor(?:y|ies)[^/]*\.(?:json|md|txt)", re.I)


def _history_path():
    from meshpool_harness import config as C
    return C.home() / "import-history.json"


def history() -> list[dict]:
    try:
        d = fsio.read_json(_history_path(), default=[])
        return d if isinstance(d, list) else []
    except fsio.CorruptFile:
        return []


def _record(row: dict) -> None:
    def add(cur):
        cur = cur if isinstance(cur, list) else []
        cur = [r for r in cur if r.get("id") != row["id"]]
        return ([row] + cur)[:20]
    try:
        fsio.update_json(_history_path(), add, default=[], private=True)
    except (fsio.CorruptFile, OSError, TimeoutError):
        pass


def set_status(state: str, phase: str = "", done: int = 0, total: int = 0, **extra) -> None:
    row = {"state": state, "phase": phase, "done": done, "total": total, "at": time.time(), **extra}
    try:
        fsio.atomic_write_json(CI._status_path(), row, private=True)
    except OSError:
        pass


def running() -> bool:
    st = CI.context_status()
    return st.get("state") == "working" and time.time() - float(st.get("at") or 0) < 900


def _memory_ids() -> set:
    from meshpool_harness import memstore as MS
    return {f["id"] for f in MS.facts()}


def run(path: str, use_model: bool = True, client=None, remove: bool = True, job: str = "") -> dict:
    """Do the whole import. Raises ValueError for a file that is not an export; any other failure is recorded in the status."""
    import zipfile
    from meshpool_harness import importer as IM
    from meshpool_harness import memory_distill as MD
    job = job or uuid.uuid4().hex[:10]
    out = {"id": job, "at": time.time(), "chats": [], "memory": [], "skills": [], "counts": {}}
    try:
        set_status("working", "reading", job=job)
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise ValueError("That file is not a .zip. Use the file ChatGPT or Claude gave you, without unzipping it.") from None
        kind = IM._export_kind(z)
        if kind == "unknown":
            raise ValueError("This does not look like a ChatGPT or Claude export (no conversations.json inside).")
        out["kind"] = kind
        convs = CI._all_json(z, r"conversations(-\d+)?\.json")
        parsed = CI.parse_chatgpt(convs) if kind == "chatgpt" else CI.parse_claude(convs)
        counts = out["counts"]
        counts.update(conversations=len(convs), messages=sum(len(c["messages"]) for c in parsed))
        before = _memory_ids()

        def chats_progress(i, n):
            set_status("working", "chats", i, n, job=job, kind=kind)
        wrote = CI.write_threads(parsed, progress=chats_progress)
        out["chats"] = wrote["ids"]
        counts.update(imported=wrote["imported"], skipped=wrote["skipped"], removed_earlier=wrote["removed_earlier"])

        set_status("working", "projects", job=job, kind=kind)
        pr = IM.import_export(path, model=False)               # Claude projects as skills; no model call here
        out["skills"] = list(pr.get("skills", []))
        counts["skills"] = len(out["skills"])

        set_status("working", "memory", 0, 1, job=job, kind=kind)
        mem_added = mem_dupes = 0
        for n in sorted(z.namelist()):                          # the export's own memory file, when it has one
            if _MEM_FILE.fullmatch(n.rsplit("/", 1)[-1]):
                try:
                    r = IM.import_memory_file(z.read(n), n.rsplit("/", 1)[-1])
                    mem_added += r["added"]
                    mem_dupes += r["duplicates"]
                except ValueError:
                    pass

        def memory_progress(i, n):
            set_status("working", "memory", i, max(n, 1), job=job, kind=kind)
        d = MD.distill(parsed, client=client, use_model=use_model, progress=memory_progress)
        counts.update(memory=d["memory"] + mem_added, memory_file=mem_added, memory_duplicates=mem_dupes,
                      instructions=d["instructions"], model_calls=d["model_calls"], notes=len(d["skipped"]))
        out["memory"] = sorted(_memory_ids() - before)
        out["notes"] = d["skipped"][:10]
        out["summary"] = CI.summary(wrote)
        _record(out)
        set_status("done", "done", 1, 1, job=job, kind=kind, memory=counts["memory"], instructions=counts["instructions"],
                   skills=out["skills"], counts=counts, summary=out["summary"], first=(out["chats"] or [""])[0],
                   notes=out["notes"])
        return out
    except ValueError as e:
        set_status("failed", error=str(e), job=job)
        raise
    except Exception as e:  # noqa: BLE001
        set_status("failed", error=_why(e), job=job)
        raise
    finally:
        if remove:
            try:
                os.unlink(path)
            except OSError:
                pass


def start(path: str, use_model: bool = True) -> dict:
    """Check the file now (so a wrong file is refused at once), then import in the background."""
    import zipfile
    from meshpool_harness import importer as IM
    with _LOCK:
        if running():
            os.unlink(path)
            raise ValueError("An import is already running. It takes a minute; the progress is on this page.")
        try:
            kind = IM._export_kind(zipfile.ZipFile(path))
        except zipfile.BadZipFile:
            os.unlink(path)
            raise ValueError("That file is not a .zip. Use the file ChatGPT or Claude gave you, without unzipping it.") from None
        if kind == "unknown":
            os.unlink(path)
            raise ValueError("This does not look like a ChatGPT or Claude export (no conversations.json inside).")
        job = uuid.uuid4().hex[:10]
        set_status("working", "reading", job=job, kind=kind)

    def go():
        with contextlib.suppress(Exception):             # the status file already says why
            run(path, use_model=use_model, job=job)
    threading.Thread(target=go, daemon=True).start()
    return {"job": job, "kind": kind, "started": True}


def undo(job: str) -> dict:
    """Remove what one import added. Facts the person already confirmed or edited stay; so do skills they changed."""
    from meshpool_harness import memstore as MS
    from meshpool_harness import skills as SK
    row = next((r for r in history() if r.get("id") == job), None)
    if not row:
        raise ValueError("That import is not in the list any more.")
    gone = {"chats": 0, "memory": 0, "skills": 0, "kept": 0}
    for tid in row.get("chats", []):
        d = CI._sessions() / tid
        if tid.startswith("imp-") and d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
            gone["chats"] += 1
    for fid in row.get("memory", []):
        f = MS.get(fid)
        if f and f.get("status") == "pending":
            MS.delete(fid, by="meshpool")
            gone["memory"] += 1
        elif f:
            gone["kept"] += 1
    for slug in row.get("skills", []):
        p = SK.folder() / slug
        md = p / "SKILL.md"
        try:
            if md.is_file() and "<!-- imported into Meshpool -->" in md.read_text(encoding="utf-8", errors="replace"):
                shutil.rmtree(p, ignore_errors=True)
                gone["skills"] += 1
        except OSError:
            pass
    def drop(cur):
        return [r for r in (cur if isinstance(cur, list) else []) if r.get("id") != job]
    fsio.update_json(_history_path(), drop, default=[], private=True)
    CI.list_dirty()
    return gone
