"""`undo_last_change`: "undo that" said in the chat (INTENT). The page has an Undo button, but a person says it in words,
and a model that has to take a change back by hand rebuilds the old file from memory. This puts the kept copy back.

It works on the chat's checkpoints (checkpoints.py), like the button, with the same care: only files that still hold
what the chat left in them, a copy of whatever it replaces is kept, and nothing outside the folder. Unlike the button it
keeps the conversation, and it is itself a change of the turn that asked for it, so the button can take it back."""
from __future__ import annotations

import shutil
import time

from meshpool_harness import checkpoints as CP, fsio
from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import ToolError

NAME = "undo_last_change"
T.SCHEMAS[NAME] = T._fn(NAME, (
    "Take back the last change this chat made to files: every file it changed goes back to exactly what it held before, "
    "and files it made are removed (a copy is kept). Use it when the user wants something undone, reverted or put back "
    "as it was, or when you changed the wrong file; never rebuild an old version by hand. Call it again to go back one "
    "more change. The result lists what was put back."),
    {"path": {"type": "string", "description": "Only this file, for example \"report.docx\". Leave it out for the whole "
                                               "last change."}}, [])


def _left(cp) -> list:
    """The finished turns with changes that no undo has taken back, newest first."""
    turns = cp._load()["turns"]
    have = {t.get("n") for t in turns}
    return [t for t in reversed(turns) if cp._done(t) and t.get("changed") and not t.get("pruned")
            and not t.get("undid") and t.get("taken_back") not in have]


def usable(agent) -> bool:
    """True when this chat keeps copies its own tools can put back."""
    cp = getattr(agent, "checkpoint", None)
    return cp is not None and getattr(cp, "mode", "") == "journal" and not getattr(cp, "disabled", "") \
        and not getattr(agent, "plan", False) and not getattr(agent, "_delegate_depth", 0)


def offered(agent) -> bool:
    """True once the chat has changed a file that can be put back. A chat that changed nothing has no use for it, and
    its first request to the model stays as it was."""
    if not usable(agent):
        return False
    try:                       # _undo_on: this turn was told to put a file back (agent/intent.py)
        if not getattr(agent, "_undo_on", False) and _left(agent.checkpoint):
            agent._undo_on = True                 # it stays from here on: a tool list that changes back costs a full read
        return bool(getattr(agent, "_undo_on", False))
    except Exception:  # noqa: BLE001 - a history that cannot be read offers no undo
        return False


def run(agent, args: dict) -> str:
    """Runs inside the turn's own checkpoint window (Checkpoints.tool), which books what it writes."""
    cp = getattr(agent, "checkpoint", None)
    if cp is None:
        raise ToolError("this chat keeps no copies of earlier versions, so nothing can be put back. Say so to the user.")
    want = str(args.get("path") or "").strip()
    rel = CP._rel_in_root(cp.root, want) if want else ""
    if want and not rel:
        raise ToolError(f"{want} is not in this chat's folder, so meshpool has no earlier copy of it.")
    with cp._lk:
        now = cp._open_turn()
        turns = _left(cp)
        if want:                                     # this turn's own change of the file comes first
            turns = ([now] if now and rel in (now.get("post") or {}) else []) + turns
            turns = [t for t in turns if rel in (t.get("post") or {})]
        if not turns:
            raise ToolError((f"this chat has not changed {want}" if want else "there is no earlier change left to take back")
                            + ". Tell the user what is in the folder now.")
        t = turns[0]
        pre, post = cp._pre_post(t)
        amb = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        paths = [rel] if want else [c["path"] for c in t.get("changed") or []]
        done, kept = _put_back(cp, paths, pre, post, amb)
        if done and t is not now:
            if not want or set(c["path"] for c in t["changed"]) <= {rel}:
                t["taken_back"] = (now or {}).get("n") or -1
            if now is not None:
                now["undid"] = True                  # the next "undo" goes one change further back, not forward again
            cp._dirty = True
            cp._flush()
    if not done:
        raise ToolError("nothing was put back. " + " ".join(kept))
    said = f"Put back what \"{str(t.get('title') or '').strip()[:80]}\" changed" if t is not now and t.get("title") else "Put back"
    return said + ":\n" + "\n".join("- " + d for d in done) + ("\nNot put back:\n" + "\n".join("- " + k for k in kept) if kept else "")


def _put_back(cp, paths, pre, post, amb) -> tuple:
    rules = CP._ignore_rules(cp.root)
    bdir = cp.store / "undone" / (time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1000}")
    done, kept = [], []
    plan = []
    for p in paths:                                   # every file is judged before one is touched
        cur, left, was = cp._value_of(p, rules, store=False), post.get(p), pre.get(p)
        if p in amb:
            kept.append(f"{p}: {CP.AMBIGUOUS_NOTE}")
        elif cur is not None and not CP._hashed(cur):
            kept.append(f"{p}: {CP._why_untracked(cur)}")
        elif not CP._same(cur, left):
            kept.append(f"{p}: {CP.CHANGED_AFTER}")
        elif was is not None and not CP._stored(was):
            kept.append(f"{p}: {CP._why_unsaved(was)}")
        elif not CP._same(cur, was):
            plan.append((p, was))
    for p, was in sorted(plan, key=lambda x: x[1] is not None):      # files it made go first
        f = cp.root / p
        try:
            if not cp._inside(f.parent):
                kept.append(f"{p}: it is behind a link that points outside the project, so it was left as is")
                continue
            data = cp._get(CP._sha(was)) if was is not None else b""
            if f.is_file() and not f.is_symlink():
                (bdir / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, bdir / p)
            if was is None:
                f.unlink()
                done.append(f"{p}: removed, it did not exist before")
                continue
            if f.is_symlink():
                f.unlink()
            f.parent.mkdir(parents=True, exist_ok=True)
            fsio.atomic_write_bytes(f, data, fsync=False, mode=CP._mode(was), keep_links=True)
            done.append(f"{p}: as it was before")
        except CP.MissingObject:
            kept.append(f"{p}: its earlier copy is missing or damaged, so it was left as is")
        except OSError as e:
            kept.append(f"{p}: could not be put back ({getattr(e, 'strerror', None) or e})")
    cp._trim_backups()
    return done, kept
