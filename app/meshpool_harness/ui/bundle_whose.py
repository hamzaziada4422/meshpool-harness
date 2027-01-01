"""Which of the new files did this reply make? A reply's file list comes from what changed in the folder while it ran, so a
file that another chat, a program it left running, or the person saved meanwhile is in it too, and may be private.

In a folder of its own (meshpool made it for this chat) all of it is the chat's. In any other folder a file is the chat's
only when a step of the chat says so (bundle_steps.py), and one that was there before only when a step surely writes it. What another chat's step says is that chat's. The rest is left out
of each zip the app makes and is named, with a click to include it. The rules are in tests/test_bundle_whose.py."""
from __future__ import annotations

import os
import time
from pathlib import Path

from meshpool_harness.ui import bundle_steps as BS

MADE: dict[str, str] = {}                            # a zip the app made itself, outside any step: path -> its chat
_SLACK = 0.1                                         # a file's time is a little coarser than an event's


def _near(a, b) -> bool:
    """One folder, or one inside the other."""
    try:
        a, b = Path(a).resolve(), Path(b).resolve()
    except OSError:
        return False
    return a == b or a in b.parents or b in a.parents


def _others(session) -> tuple[dict[str, list], bool]:
    """({chat: its steps} for the other open chats in this folder, whether any other chat has this folder)."""
    from meshpool_harness.ui import agent_api as A
    with A.LOCK:
        live = [s for s in A.LIVE.values() if s is not session and getattr(s, "workdir", "")]
    out = {}
    for s in live:
        if _near(s.workdir, session.workdir):
            with s.lock:
                evs = list(s.events)
            out[s.id] = BS.steps_of(s, evs)
    if out:
        return out, True
    try:                                             # closed meanwhile: what it left running can still write
        rows = A._disk_rows()[0]
        return out, any(k != session.id and r.get("workdir") and _near(r["workdir"], session.workdir) for k, r in rows.items())
    except Exception:  # noqa: BLE001
        return out, False


def _own_folder(session) -> bool:
    from meshpool_harness import project_store as PS
    return PS.is_scratch(session.workdir)


def _at_risk(session) -> set[str]:
    """What Undo's record marks as written while another chat (of another window of the app, too) was at work."""
    try:
        t = next((t for t in reversed(session.cp.turns()) if not t.get("done")), {}) if session.cp else {}
        return {str(c["path"]) for c in t.get("changed") or [] if c.get("ambiguous")}
    except Exception:  # noqa: BLE001 - a help here, not a need
        return set()


def sort_out(session, rels, before=()) -> dict | None:
    """{ours, theirs, unsure, with: {an unsure file: the other chats it may belong to}, both: the unsure ones that a step of
    this chat and one of another name} for the new files of the reply that is ending. None: all of them are the chat's.
    before: the files that earlier replies of this chat made."""
    root, rels = Path(session.workdir), list(dict.fromkeys(rels))
    others, shared = _others(session)
    made = {r: MADE.get(os.path.abspath(root / r)) for r in rels}
    if _own_folder(session) and not shared and not _at_risk(session) and not any(m and m != session.id for m in made.values()):
        return None
    with session.lock:
        evs = list(session.events)
    mine = BS.steps_of(session, evs)
    now, reply = time.time(), sum(e.get("type") == "user" and not e.get("steer") for e in evs) - 1
    whole, was_there = _new_folders(root, rels, before), _from_before(session, before)
    out = {"ours": [], "theirs": [], "unsure": [], "with": {}, "both": []}
    for rel in rels:
        if made[rel]:
            out["ours" if made[rel] == session.id else "theirs"].append(rel)
            continue
        kind, who, both = _one(root / rel, rel, mine, others, whole, reply, now, was_there(rel))
        out[kind].append(rel)
        if kind == "unsure" and who:
            out["with"][rel] = who
            out["both"] += [rel] if both else []
    return out


def turns_own(session, turn: list, rels, reply: str) -> tuple[set[str], set[str]]:
    """(those this turn surely wrote, those that get a card) of the files that are new in the folder since the turn began: the
    person, a colleague or another program saves files there meanwhile. Undo's record of meshpool's own agent says what it wrote, and
    so does a step that says it saved a file; an outside agent has only its steps. A card goes also to a file that turned up while a
    step ran (a script that says nothing), or that the reply names."""
    from meshpool_harness.core import deliver as DL
    rels, told = list(rels), DL.wrote_loose(turn)
    wrote = {r for r in rels if DL._loose(r.rsplit("/", 1)[-1]) in told}
    try:
        cp = getattr(session, "cp", None)
        rec = cp.turn_written() if cp is not None and cp.mode == "journal" else None
        wrote |= set(rels) & set(rec or ())
        got = sort_out(session, rels)
        if got is None:                              # a folder of the chat's own: nobody else has files in it
            return (wrote if rec is not None else set(rels)), set(rels)
        theirs = set(got["theirs"])
        wrote = (wrote if rec is not None else wrote | set(got["ours"])) - theirs
        steps, words = BS.steps_of(session, turn), BS.fold(reply)
    except Exception as e:  # noqa: BLE001 - when it can't be told each file has its card, and none is changed unasked
        BS.swallowed(e, "ui.bundle_whose.turns_own")
        return wrote, set(rels)

    def while_running(rel):
        try:
            st = (Path(session.workdir) / rel).stat()
        except OSError:
            return False
        at = max(st.st_mtime, st.st_ctime)
        return any(s["a"] - _SLACK <= at and (s["goes_on"] or not s["z"] or at <= s["z"] + _SLACK) for s in steps)
    return wrote, wrote | set(got["ours"]) | {r for r in got["unsure"] if BS.fold(r.rsplit("/", 1)[-1]) in words or while_running(r)}


def _from_before(session, before):
    """rel -> was it in the folder before this reply, and not made by an earlier one of this chat? Such a file is the
    person's: that a step names it is not enough. When nobody knows, it was."""
    from meshpool_harness.core import deliver as DL
    mark, mine = session.__dict__.get("_fs_mark"), {BS.fold(x) for x in before}
    try:
        t = next((t for t in reversed(session.cp.turns()) if not t.get("done")), {}) if session.cp else {}
        status = {str(c["path"]): c.get("status") for c in t.get("changed") or []}
    except Exception:  # noqa: BLE001 - a help here, not a need
        status = {}

    def was_there(rel: str) -> bool:
        if BS.fold(rel) in mine or status.get(rel) == "added":
            return False
        if status.get(rel) or mark is None:
            return True
        return rel in mark or not DL._shown_kind(rel.split("/")[-1])
    return was_there


def _new_folders(root: Path, rels: list, before) -> set[str]:
    """The folders in which every file is one of this chat's replies: it made them, none was there before."""
    known, out = {*rels, *before}, set()
    for d in {"/".join(r.split("/")[:i + 1]) for r in rels for i in range(r.count("/"))}:
        n = 0
        for dp, dirs, files in os.walk(root / d):
            dirs[:] = [x for x in dirs if not x.startswith((".", "__"))]
            here = [(Path(dp) / f).relative_to(root).as_posix() for f in files if not f.startswith((".", "~"))]
            n += len(here)
            if n > 5000 or not known.issuperset(here):
                break
        else:
            out.add(d)
    return out


def _one(p: Path, rel: str, mine: list, others: dict, whole: set, reply: int, now: float,
         person: bool = False) -> tuple[str, list, bool]:
    try:
        st = p.stat()
    except OSError:
        return "ours", [], False                     # gone: nothing to hand over, and the zip says so
    at, full = max(st.st_mtime, st.st_ctime), BS.fold(os.path.normpath(p))

    def says(s, folders=frozenset()):
        return BS.names(s, p) or BS.pattern(s, rel) or bool(folders and BS.folder(s["text"], rel, folders))

    def makes(s):                                    # a file from before the chat's reply: only a step that surely writes it
        return BS.writes(s, p, rel) if person else not s["reads"] and says(s, whole)

    def running(s):
        return s["a"] - _SLACK <= at <= (now if s["goes_on"] or not s["z"] else s["until"] or s["z"]) + _SLACK
    if any(full in s["sure"] and s["reply"] == reply for s in mine):
        return "ours", [], False                     # written with a tool that takes the file's name
    said = [s for s in mine if s["a"] - _SLACK <= at and (s["reply"] == reply or running(s)) and makes(s)]
    last = max((s["until"] or s["z"] or now for s in mine if s["reply"] == reply), default=now)
    we = any(running(s) for s in said) or bool(said) and at > last            # after its last step the app finishes its files
    they = [k for k, steps in others.items() if any(running(s) and (full in s["sure"] or says(s)) for s in steps)]
    if we and not they:
        return "ours", [], False
    if they:
        return ("unsure", they, True) if said else ("theirs", they, False)
    beside = [k for k, steps in others.items() if any(s["a"] - _SLACK <= at <= (s["z"] or now) + _SLACK for s in steps)]
    if beside and not said and not any(running(s) for s in mine):
        return "theirs", beside, False
    return "unsure", beside or [k for k, steps in others.items() if any(running(s) for s in steps)], False


def strangers(evs: list, turns=None) -> set[str]:
    """The files of a chat's record that it did not make, or that it cannot be told to have made."""
    shared = [e["shared"] for e in evs if e.get("type") == "files" and e.get("shared")]
    ours = {p for s in shared for p in s["ours"]}
    risk = {str(c["path"]) for t in turns or [] for c in t.get("changed") or [] if c.get("ambiguous")}
    return (risk | {p for s in shared for p in (*s["theirs"], *s["unsure"])}) - ours
