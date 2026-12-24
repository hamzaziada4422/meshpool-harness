"""Two chats at work in one folder at the same time: which of the new files did this reply make?

A reply's file list comes from what changed in the folder, so a file that another chat wrote meanwhile is in it too, and
that file must never get into a zip of this chat. Told by facts: which chat had a step running when the file was written,
and which one's step names it. What stays unclear is left out and named. The rules are in tests/test_bundle_whose.py."""
from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path

from meshpool_harness.core import deliver as DL

MADE: dict[str, str] = {}                            # a zip the app made itself, outside any step: path -> its chat
_BACKGROUND = {"bash_start", "exec_command"}         # the step ends and its program goes on
_SLACK = 0.1                                         # a file's time is a little coarser than an event's


def _fold(s) -> str:
    return unicodedata.normalize("NFC", str(s or "")).casefold()


def _turns(evs: list) -> list[dict]:
    """[{a, z, steps: [(from, to, names)]}] for each reply. After its last step a reply with steps counts as at work until
    it ends: the app finishes its files then."""
    now, out, on = time.time(), [], {}
    for e in evs:
        kind, t = e.get("type"), float(e.get("t") or 0)
        if kind == "user" and not e.get("steer"):
            if out and out[-1]["z"] is None:
                out[-1]["z"] = t
            out.append({"a": t, "z": None, "steps": []})
            on = {}
        elif not out:
            continue
        elif kind == "tool_start":
            on[e.get("id")] = [t, None, _fold(e.get("summary")), e.get("name") in _BACKGROUND]
            out[-1]["steps"].append(on[e.get("id")])
        elif kind == "tool_end" and e.get("id") in on:
            s = on[e["id"]]
            s[1] = None if s[3] else t
            s[2] += "\n" + "\n".join(_fold(p) for p in DL.paths_in_events([e], "."))      # "Saved letters/1.docx"
        elif kind == "checkpoint":
            out[-1]["z"] = t
    for r in out:
        end = r["z"] or now
        r["z"], steps = end, [(a, z or end, names) for a, z, names, _ in r["steps"]]
        r["steps"] = steps + ([(max(z for _, z, _ in steps), end, "")] if steps else [])
    return out


def _near(a, b) -> bool:
    """One folder, or one inside the other."""
    try:
        a, b = Path(a).resolve(), Path(b).resolve()
    except OSError:
        return False
    return a == b or a in b.parents or b in a.parents


def _others(session, since: float) -> list[dict]:
    """The replies of other chats in this folder that were at work since then."""
    from meshpool_harness.ui import agent_api as A
    with A.LOCK:
        live = [s for s in A.LIVE.values() if s is not session and getattr(s, "workdir", "")]
    out = []
    for s in live:
        if _near(s.workdir, session.workdir):
            with s.lock:
                evs = list(s.events)
            out += [r for r in _turns(evs) if r["z"] >= since]
    return out


def _names(step, name: str) -> bool:
    return bool(re.search(r"(?:^|[\s\"'`/\\=(\[,:])" + re.escape(name) + r"(?!\w|\.\w)", step[2]))


def _at_risk(session) -> set[str]:
    """What Undo's record marks as written while another chat (of another window of the app, too) was at work."""
    try:
        t = next((t for t in reversed(session.cp.turns()) if not t.get("done")), {}) if session.cp else {}
        return {str(c["path"]) for c in t.get("changed") or [] if c.get("ambiguous")}
    except Exception:  # noqa: BLE001 - a help here, not a need
        return set()


def sort_out(session, turn: list, rels) -> dict | None:
    """{ours, theirs, unsure} for the new files of the reply that is ending; None when no other chat was at work."""
    me = (_turns(turn) or [{"a": 0, "steps": []}])[-1]
    others, risk = _others(session, me["a"]), _at_risk(session)
    root = Path(session.workdir)
    rels = list(dict.fromkeys(rels))
    made = {r: MADE.get(os.path.abspath(root / r)) for r in rels}
    if not others and not risk and not any(m and m != session.id for m in made.values()):
        return None
    theirs = [s for r in others for s in r["steps"]]
    out = {"ours": [], "theirs": [], "unsure": []}
    for rel in rels:
        out[_one(root / rel, me["steps"], theirs, made[rel] and made[rel] == session.id, bool(others) or rel not in risk)
            if not made[rel] or made[rel] == session.id else "theirs"].append(rel)
    return out


def strangers(evs: list, turns=None) -> set[str]:
    """The files of a chat's record that another chat wrote, or may have written."""
    shared = [e["shared"] for e in evs if e.get("type") == "files" and e.get("shared")]
    ours = {p for s in shared for p in s["ours"]}
    risk = {str(c["path"]) for t in turns or [] for c in t.get("changed") or [] if c.get("ambiguous")}
    return (risk | {p for s in shared for p in (*s["theirs"], *s["unsure"])}) - ours


def _one(p: Path, mine: list, theirs: list, made: bool, known: bool) -> str:
    try:
        st = p.stat()
    except OSError:
        return "ours"                                # gone: nothing to hand over, and the zip says so
    if made:
        return "ours"
    at, name = max(st.st_mtime, st.st_ctime), _fold(p.name)
    here, there = ([s for s in steps if s[0] - _SLACK <= at <= s[1] + _SLACK] for steps in (mine, theirs))
    if known and here and not there:
        return "ours"
    if there and not here:
        return "theirs"
    we, they = any(_names(s, name) for s in here), any(_names(s, name) for s in there)
    return "unsure" if we == they else "ours" if we else "theirs"
