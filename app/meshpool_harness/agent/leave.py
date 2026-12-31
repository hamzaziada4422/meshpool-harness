"""Stop now: end what a turn runs, and leave a turn that does not end.

Stop sets one flag on the agent, and the next turn takes it off again. That is enough for a step that looks at the flag.
A read of a network drive that hangs never does, and a turn left behind like that woke up in the middle of the next
message: two turns in one chat, with one memory. So a turn that is left never shares its agent with the next one. The old
agent stays stopped for good: it says nothing, saves nothing, changes no file and starts no program, whenever its step
comes back. The chat goes on with a new agent, which has everything that was said and done.

    end_programs(agent, since)      # its commands, in the background too, and what they started; not those of earlier turns
    was = mark(agent)               # this agent is done
    new = successor(agent, was, since, emit=..., approve=...)
"""
from __future__ import annotations

import copy
import threading
import time
import weakref
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

# What a chat's agent knows besides its messages: what Agent.resume reads from the saved chat, and what the messages of
# this chat have switched on. The rest is about one turn, or read again when it is needed.
_KEEP = ("usage", "title", "created", "model", "effort", "lane", "route", "_route_text", "_user_said", "_todos", "_turn_no",
         "office_on", "office_on_all", "office_edit", "office_c171", "chat_deck", "chat_rules", "chat_mode",
         "no_internet", "capability_on", "_origin_led", "_private_words", "_begun", "_partial_text", "_stream_parts",
         "_stream_calls", "_c171_env_text", "unfinished", "ask", "headless", "recover_min", "model_named", "max_steps",
         "_own_prompt", "_rest_told")
_KEEP_WS = ("seen", "original", "commands", "edits", "written", "created", "_n", "extra_roots", "error_context", "anywhere",
            "max_tool_chars")


def _helpers(agent) -> list:
    """The sub-agents this agent runs."""
    return [c["agent"] for d in list((getattr(agent, "_delegations", None) or {}).values())
            for c in list(d.children.values()) if c.get("agent") is not None]


def _runs(e: dict) -> bool:
    return e["p"].poll() is None or ("th" not in e and "end" not in e)       # (or only what it started runs)


def _programs(a, since: float, until: float | None) -> tuple[list, list]:
    """(the programs of this agent's commands of the turn, those that may belong to an earlier one): proctree.started_in, and what a
    command it moved to the background has under it."""
    from meshpool_harness import proctree
    ws = a.ws
    mine, unsure = proctree.started_in(ws.__dict__.get("_scratch_dir") or "", since, until)
    have = {p.pid for p in mine}
    for e in [*list((ws.__dict__.get("_bg") or {}).values()), *list((ws.__dict__.get("_xs_map") or {}).values())]:
        if _runs(e) and since <= e["t0"] < (until or e["t0"] + 1):
            mine += [p for p in proctree.members(e["p"]) if p.pid not in have]
    return mine, unsure


def still_running(agent, since: float, until: float | None = None) -> tuple[list[str], list[str]]:
    """(the names of the programs of this turn that go on, the names of those left open: they have a window on the screen). The
    first are one that runs as another user, one that hangs on a drive, one that may belong to an earlier turn."""
    from meshpool_harness import proctree
    on, open_ = [], []
    for a in [*_helpers(agent), agent]:
        try:
            mine, unsure = _programs(a, since, until)
            shown = {p.pid: p for p in proctree.windows(mine)}
            open_ += [f"{p.name()} ({p.pid})" for p in shown.values() if p.ppid() not in shown]
            on += [f"{p.name()} ({p.pid})" for p in [*mine, *unsure] if p.pid not in shown]
        except Exception as e:  # noqa: BLE001 - it has just ended, or it can't be read
            swallowed(e, "agent.leave.still_running")
    return list(dict.fromkeys(on)), list(dict.fromkeys(open_))


def end_programs(agent, since: float, until: float | None = None) -> int:
    """One pass at ending every program this agent started between since and until, with everything those started: a command, one
    it moved to the background, one that left its command's group, and a LibreOffice. Each is asked first and ended a second
    later; returns how many still ran. Two go on: a program in the background with a window on the screen, where the person may be
    typing, and what an earlier turn started (the preview server the person asked for). Never raises."""
    from meshpool_harness import lo_shared, proctree
    n = 0
    for a in [*_helpers(agent), agent]:
        try:
            mine = _programs(a, since, until)[0]
            n += proctree.end(mine, but=proctree.windows(mine))
            own = a.ws.__dict__.get("_scratch_dir")
            if own:
                lo_shared.end_for(own, since, until)
        except Exception as e:  # noqa: BLE001 - Stop never fails
            swallowed(e, "agent.leave.end_programs")
    return n


def end_all(agent, since: float, until: float | None = None, secs: float = 5.0) -> None:
    """end_programs until a pass finds nothing twice in a row (a program that keeps starting more), for so many seconds at most."""
    end, none = time.monotonic() + secs, 0
    while none < 2 and time.monotonic() < end:
        none = 0 if end_programs(agent, since, until) else none + 1
        time.sleep(0.1)


def close_requests(agent) -> None:
    """Close the model requests of the turn that is being stopped. Only while the turn has the agent: after that, the open request
    is the next message's."""
    for a in [*_helpers(agent), agent]:
        try:
            a._abort_live()
        except Exception as e:  # noqa: BLE001 - Stop never fails
            swallowed(e, "agent.leave.close_requests")


def mark(agent) -> dict:
    """Leave this agent for good, and return what the chat's next agent takes over. Quick: no disk, no wait."""
    for a in [*_helpers(agent), agent]:
        a.left = a.ws.left = True
        a.approve = lambda *_a, **_k: ("no", "The user stopped this turn.")
        a.checkpoint = None
    was = _state(agent)
    was["open"] = dict(agent.__dict__.get("_open_calls") or {})
    with agent._inbox_lock:
        was["added"], agent._inbox = agent._inbox, []
    ended = copy.copy(agent)                             # the trace of the run gets its end from here, once
    agent.persist = False
    threading.Thread(target=_end_trace, args=(ended,), daemon=True, name="meshpool-left-turn").start()
    return was


def _state(agent) -> dict:
    was = {k: copy.copy(v) if isinstance(v, (dict, list, set)) else v for k, v in list(agent.__dict__.items()) if k in _KEEP}
    for _ in range(20):                                  # its thread may still be adding to them
        try:
            was["messages"] = copy.deepcopy(agent.messages)
            break
        except RuntimeError:                             # changed while they were copied
            time.sleep(0.01)
    return was


def _end_trace(agent) -> None:
    from meshpool_harness.agent.core import Interrupted
    from meshpool_harness.core import runtrace as RT
    RT.run_end(agent, "", Interrupted())


def successor(old, was: dict, since: float, emit, approve):
    """A new agent for the chat of `old`, as old would be after a Stop that worked. It reads the chat's folder, so on a
    drive that hangs it hangs too: call it on a thread of its own."""
    from meshpool_harness.agent.core import Agent
    was = was or _state(old)
    new = Agent(str(old.root), session_id=old.id, profile=old.profile, emit=emit, approve=approve, mode=old.mode)
    new.dir, new.persist = old.dir, not getattr(old, "deleted", False)
    for k in _KEEP:
        if k in was:
            setattr(new, k, was[k])
    new.plan = old.plan
    new.interactive = getattr(old, "interactive", None)
    new.mcp = old.mcp
    new.messages = was["messages"]
    _hand_over(old.ws, new.ws, since)
    n0 = len(new.messages)
    new._repair()
    new._begun.clear()
    new._mark_stopped(n0)
    if was.get("added"):                                  # what the person added goes along with the next message
        new.emit = lambda ev: None                       # (the chat has shown it: ui/stop_now.py)
        new._inbox = was["added"]
        new._take_inbox()
        new.emit = emit
    return new


def _hand_over(old, new, since: float) -> None:
    """The workspace of the left agent for the new one: what it read and ran, its temporary folder (a script the next
    message goes on with), and the programs that go on."""
    for k in _KEEP_WS:
        if k in old.__dict__:
            v = old.__dict__[k]
            new.__dict__[k] = copy.copy(v)
    new.run_dir = Path(old.run_dir)
    d, fin = old.__dict__.pop("_scratch_dir", None), old.__dict__.pop("_scratch_fin", None)
    if d:
        import shutil
        if fin is not None:
            fin.detach()
        new.__dict__["_scratch_dir"] = d
        new.__dict__["_scratch_fin"] = weakref.finalize(new, shutil.rmtree, d, True)
    for name, count in (("_bg", "_bg_n"), ("_xs_map", "_xs_n")):
        mine = old.__dict__.get(name) or {}
        keep = {k: e for k, e in list(mine.items()) if e["t0"] < since}
        for k in keep:                                   # out of the old one: it ends what it still holds when it goes
            mine.pop(k, None)
        if keep:
            new.__dict__[name] = keep
        if old.__dict__.get(count):
            new.__dict__[count] = old.__dict__[count]
    if new.__dict__.get("_xs_map"):
        from meshpool_harness.core.tools import _kill_sessions
        new.__dict__["_xs_fin"] = weakref.finalize(new, _kill_sessions, new.__dict__["_xs_map"])
