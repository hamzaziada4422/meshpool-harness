"""The MD's view of the whole engagement: one running record per project folder, shared by the DCF and the deck.

Every time a builder consults the MD, asks it a question, or the MD reviews a file, a line goes in here (what, about which
file, what the MD said). The MD reads the record before it answers, so it knows what the DCF assumed when it judges the
deck, and what it already told the builder when the builder comes back. Kept under the Meshpool home, never in the
user's project folder. MH_MD_ENGAGEMENT=0 turns it off. Never raises.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path

MAX_NOTES = 60


def _path(project) -> Path | None:
    if os.environ.get("MH_MD_ENGAGEMENT", "1") == "0" or not project:
        return None
    from meshpool_harness.config import home
    h = hashlib.sha1(str(Path(str(project)).expanduser().resolve()).encode()).hexdigest()[:16]
    return home() / "memory" / "engagements" / f"{h}.json"


def notes(project) -> list[dict]:
    try:
        p = _path(project)
        return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else []
    except Exception:  # noqa: BLE001
        return []


def note(project, kind: str, text: str, about: str = "") -> None:
    """Add one line (kind: plan, question, answer, review, decision)."""
    try:
        p = _path(project)
        if p is None or not str(text).strip():
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = (notes(project) + [{"at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "kind": kind,
                                   "about": about, "text": str(text)[:900]}])[-MAX_NOTES:]
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001, S110 - the record is best effort
        pass


def view(project, limit: int = 25) -> str:
    """The record as a block for the MD's brief ("" when empty or off)."""
    return "\n".join(f"- [{n['at']}] {n['kind']}" + (f" ({n['about']})" if n.get("about") else "") + f": {n['text']}"
                     for n in notes(project)[-limit:])


def workbook(project) -> str:
    """The latest DCF workbook this engagement built ("" when none, or it is gone): the deck reads its figures from it
    (engines/valuation/facts.dcf_facts, via engines/forge/peers.workbook_facts), never from text a writer typed."""
    for n in reversed(notes(project)):
        if n.get("kind") == "workbook" and n.get("about") and Path(n["about"]).exists():
            return n["about"]
    return ""
