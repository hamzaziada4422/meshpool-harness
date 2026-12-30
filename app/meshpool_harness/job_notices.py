"""Builds that end after the chat's turn did: the user and the agent are told.

A deck, workbook or analysis keeps building after the call that started it returns "Still working", often after the
turn has ended. Nobody was told when it finished or failed: the chat's watcher stops with the turn, and the agent only
learned it if it happened to call office_job_status (0.0.32 review). Now the office server posts a notice when such a
build ends; the app shows a desktop notification, and the agent's next turn in that chat starts with what happened.

One small file per chat: ``<runs>/sessions/<chat>/office-jobs/notices.jsonl``, lines of {"jid", ...}, {"ack"} or {"say"}.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()


def _file(scope: str) -> Path | None:
    from meshpool_harness import config as C
    name = re.sub(r"[^\w.-]", "_", str(scope or ""))[:80]
    if not name or name.startswith("pid"):
        return None
    return C.runs_dir() / "sessions" / name / "office-jobs" / "notices.jsonl"


def _append(scope: str, row: dict) -> bool:
    """False when the disk did not take it."""
    f = _file(scope)
    if f is None:
        return True
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK, open(f, "ab+") as fh:
            if fh.tell():                       # a full disk took half of the last row: this one starts a line of its own
                fh.seek(-1, 2)
            cut = fh.read(1) not in (b"", b"\n")
            fh.write(b"\n" * cut + json.dumps(row, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        return True
    except OSError:
        return False


def post(scope: str, jid: str, engine: str, ok: bool, text: str, files: list[str] | None = None) -> bool:
    return _append(scope, {"jid": jid, "engine": engine, "ok": bool(ok), "text": str(text)[:600],
                    "files": [str(x) for x in files or []][:10], "ts": time.time()})


def say(scope: str, jid: str, text: str) -> None:
    """A line for the person while a build goes on (it stopped answering and was started again): the app writes it in the
    chat, whether a turn runs there or not. Not a notice of an end, so the agent is not told."""
    _append(scope, {"say": str(text)[:300], "id": f"{jid}-{time.time():.0f}", "ts": time.time()})


def lines(scope: str, within_s: float = 3600.0) -> list[dict]:
    """The lines of say() from the last hour."""
    f, got = _file(scope), []
    try:
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()[-200:] if f is not None else []:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("say") and time.time() - float(r.get("ts") or 0) < within_s:
                got.append(r)
    except OSError:
        pass
    return got


def ack(scope: str, jid: str) -> None:
    if any(n["jid"] == jid for n in pending(scope)):
        _append(scope, {"ack": jid, "ts": time.time()})


def pending(scope: str) -> list[dict]:
    f = _file(scope)
    if f is None or not f.is_file():
        return []
    got, seen = {}, set()
    try:
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("ack"):
                seen.add(r["ack"])
            elif r.get("jid"):
                got[r["jid"]] = r
    except OSError:
        return []
    return [r for j, r in got.items() if j not in seen]


def take(scope: str) -> str:
    """The note the agent's next turn starts with ("" when nothing ended since), and the notices marked seen."""
    rows = pending(scope)
    if not rows:
        return ""
    for r in rows:
        _append(scope, {"ack": r["jid"], "ts": time.time()})
    parts = []
    for r in rows:
        names = ", ".join(Path(x).name for x in r.get("files") or [])
        parts.append(f"the {r.get('engine')} build {r['jid']} " + ("finished" if r.get("ok") else "ended without "
                     "finishing") + (f" ({names})" if names else "") + (f": {r.get('text')}" if r.get("text") else ""))
    return ("\n\n​[meshpool] Since your last reply, " + "; ".join(parts) + ". Tell the user in one plain "
            "sentence if it bears on this message; call office_job_status with the id for the full report.")


def recent_scopes(within_s: float = 3600.0) -> list[str]:
    """Chats with a notices file written in the last hour (the app's watcher looks only at these)."""
    from meshpool_harness import config as C
    out, now = [], time.time()
    try:
        for f in (C.runs_dir() / "sessions").glob("*/office-jobs/notices.jsonl"):
            try:
                if now - f.stat().st_mtime < within_s:
                    out.append(f.parent.parent.name)
            except OSError:
                continue
    except OSError:
        pass
    return out
