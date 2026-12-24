"""Which of the model's calls had really started, on disk, so a chat opened again after a crash knows it.

The calls of a reply are saved before the first one runs. Killed then, a mail behind an open permission card and the second
of three mails looked just like the one that was going out: the person was asked about all of them and the model was told
that all may have run. <chat>/started.jsonl holds the calls of the last reply, {"calls": [ids]}, and one line per call that
got its yes, {"id": id}, written right before it runs. No file, or a call it does not list: nobody knows, as before."""
from __future__ import annotations

import json
import os
from pathlib import Path

from meshpool_harness.agent import outside as OUT

NAME = "started.jsonl"
NOT_STARTED = ("Not run: meshpool closed before this call started. It has NOT been done and nothing changed. If it is still "
               "wanted, call it again.")


def _path(agent) -> Path | None:
    folder = getattr(agent, "dir", None)
    keep = folder is not None and getattr(agent, "persist", True) and not getattr(agent, "deleted", False)
    return Path(folder) / NAME if keep else None


def _forget(p: Path) -> None:
    """A record that cannot be kept is taken away: a missing one says "nobody knows", a wrong one says "not run"."""
    try:
        p.unlink(missing_ok=True)
    except OSError:
        pass


def expect(agent, calls: list) -> None:
    """The calls of a new reply; none of them has started."""
    p = _path(agent)
    if p is None or not p.parent.is_dir():
        return
    try:
        p.write_text(json.dumps({"calls": [str(c.get("id")) for c in calls]}) + "\n", encoding="utf-8")
    except OSError:
        _forget(p)


def begin(agent, cid, name: str, args: dict) -> None:
    """The call runs next. When it may do something outside this computer, the line must outlive a power cut too."""
    p = _path(agent)
    if p is None or not p.is_file():
        return
    try:
        far = OUT.leaves(name, args, agent.root, getattr(agent, "mcp", None))
    except Exception:  # noqa: BLE001 - not known: the careful way
        far = True
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": str(cid)}) + "\n")
            f.flush()
            if far:
                os.fsync(f.fileno())
    except OSError:
        _forget(p)


def read(folder) -> tuple[set, set]:
    """(the calls that had not started, the ones that had) of the chat's last reply."""
    calls, began = set(), set()
    try:
        for line in (Path(folder) / NAME).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            calls |= set(row.get("calls") or [])
            began |= {row["id"]} if row.get("id") else set()
    except (OSError, ValueError, AttributeError, TypeError):      # a line cut in half: nobody knows
        return set(), began
    return calls - began, began


def after_crash(folder, messages: list, unknown: str) -> list:
    """The results that a crash lost, for the last reply's calls: "not run" for those that had not started. The others get
    `unknown`. Only fills in what is missing."""
    waiting, _ = read(folder)
    last = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("tool_calls")), None)
    if last is None or not waiting:
        return messages
    have = {m.get("tool_call_id") for m in messages[last + 1:]}
    end = next((i for i in range(last + 1, len(messages)) if messages[i].get("role") != "tool"), len(messages))
    lost = [{"role": "tool", "tool_call_id": c["id"], "content": NOT_STARTED if str(c["id"]) in waiting else unknown}
            for c in messages[last]["tool_calls"] if c.get("id") and c["id"] not in have]
    return messages[:end] + lost + messages[end:]
