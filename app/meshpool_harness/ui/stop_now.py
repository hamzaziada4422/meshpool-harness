"""Stop now: the chat is ready again in seconds, also when a step does not end.

Stop asks the turn to end and waits for the step it is in. A file on a network drive that hangs, or a command that keeps
its children, never got there, and the chat said "Stopping" for as long. Stop now ends the open request, the command the turn
waits for and the builds of this chat (agent/leave.py), and gives the turn a moment. Then the chat goes on without it:
the turn's token is taken away, so nothing it does later counts, and the chat gets a new agent from what was said.

After any Stop, a program that a command left in the background goes on, and the chat names it: it may be an editor or a server the
person is using, which nobody can tell from outside.

After any Stop, a build that had finished a part says so in the chat, and offers it as a draft. Nothing is put in the
person's folder before they press that."""
from __future__ import annotations

import threading
import time

from meshpool_harness.agent import check_in as CI
from meshpool_harness.agent import leave as LV
from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui.carry_on import _words

GRACE_S = 1.5              # how long a turn may take to end by itself once its programs are gone
OUTSIDE_S = 3.5            # an outside agent answers a cancel itself, and its programs end with it
SENT = "Stopped. Send a message to continue."
_HERE = threading.local()  # the turn this thread runs: (session, token)


def here(s, token: int) -> None:
    _HERE.turn = (s, token)


def gone(s) -> bool:
    """This thread works for a turn of the chat that was left: what it still does no longer counts."""
    t = getattr(_HERE, "turn", None)
    return t is not None and t[0] is s and t[1] in s._left


def press(s) -> None:
    """The person pressed Stop now (Session.stop has asked the turn to end already)."""
    with s.lock:
        tok = s._turn_id
        if s.state not in ("working", "waiting") or s._undo_token == tok or s._leaving == tok:
            return
        s._leaving = tok
        agent, since = s.agent, s.t_turn
    threading.Thread(target=_end, args=(s, tok, agent, since), daemon=True, name=f"stop-now-{s.id}").start()


def _end(s, tok: int, agent, since: float) -> None:
    outside = s.harness.get("type") in ("acp", "pi")
    if not _over(s, tok, agent, since, OUTSIDE_S if outside else GRACE_S) and outside:
        try:
            (getattr(agent, "_hard_restart", None) or agent.close)()       # the next message starts it again
        except Exception as e:  # noqa: BLE001
            swallowed(e, "ui.stop_now._end")
        _over(s, tok, agent, since, GRACE_S)
    try:
        until = _leave(s, tok, agent, since, outside)
    except Exception as e:  # noqa: BLE001 - whatever happens, the chat does not stay on "Stopping"
        swallowed(e, "ui.stop_now._leave")
        until = time.time()
        agent.left = True                                    # never shared with the next turn, whatever failed
        s._end_turn(s._leaving, True)
    if not outside:
        _sweep(s, agent, since, until)


def after(s) -> None:
    """The person pressed Stop: once the turn is over, its LibreOffice ends, and the chat names what still runs."""
    with s.lock:
        tok = s._turn_id
        if s.state not in ("working", "waiting") or s._sweeping == tok or s.harness.get("type") in ("acp", "pi"):
            return
        s._sweeping = tok
        agent, since = s.agent, s.t_turn

    def wait():
        while True:
            with s.changed:
                if s._leaving is not None and s._leaving >= tok:
                    return                                   # Stop now took over
                if s._turn_id != tok or s.state not in ("working", "waiting"):
                    until = s.t_turn if s._turn_id != tok else time.time()
                    break
                s.changed.wait(0.25)
        _sweep(s, agent, since, until)
    threading.Thread(target=wait, daemon=True, name=f"stop-programs-{s.id}").start()


def _sweep(s, agent, since: float, until: float) -> None:
    LV.end_all(agent, since, until)
    if getattr(agent, "left", False) and s.new_agent is not None:
        s.new_agent.wait(60)                                 # it takes over what is in the background

    def on() -> dict:
        return LV.background({id(a): a for a in (agent, s.agent)}.values(), since, until)
    was = on()
    if was:
        time.sleep(0.5)                                      # one that is just ending is no news
        names = [f"{name} ({pid})" for pid, name in on().items() if pid in was]
        if names:
            s.emit({"type": "status", "text": _words("stop.runs_on", names=", ".join(names[:5]) + (" ..." if names[5:] else ""))})


def _over(s, tok: int, agent, since: float, secs: float) -> bool:
    """Close the turn's request, and end its LibreOffice until the turn has ended by itself. False: it has not, after secs."""
    with s.lock:                                             # under the lock no other turn begins: a later one's request is never closed
        if s._turn_id == tok and s.state in ("working", "waiting"):
            LV.close_requests(agent)
    end = time.time() + secs
    while time.time() < end:
        with s.lock:
            until = None if s._turn_id == tok and s.state in ("working", "waiting") else \
                s.t_turn if s._turn_id != tok else time.time()
        if until is not None:
            return True
        LV.end_office(agent, since)
        time.sleep(0.1)
    return False


def _leave(s, tok: int, agent, since: float, outside: bool) -> float:
    """Go on without the turn, unless it has ended meanwhile. Returns when the next turn could begin."""
    with s.lock:
        if s._turn_id != tok:
            return s.t_turn
        if s.state not in ("working", "waiting"):
            return time.time()
        s._left = s._left | {tok}
        s._turn_id += 1
        mine = s._leaving = s._turn_id
        s._stop_req, s._stop_at = True, (mine, s._stop_at[1])
        if s._interrupting == tok:
            s._interrupting = mine
        for p in s.pendings.values():
            if p.get("token") == tok:
                p["token"] = mine
                p["ev"].set()
        at = dict(s._at)
    first = not getattr(agent, "left", False)                # (else: left before, and its successor is on its way)
    was = LV.mark(agent) if first and not outside else {}
    if outside:
        agent.left, agent._emit, agent.approve = True, lambda ev: None, lambda *a, **k: ("no", "")
    s.new_agent = threading.Event() if first else s.new_agent
    if first:
        threading.Thread(target=_succeed, args=(s, agent, was, outside), daemon=True).start()
    _say(s, was, at)
    tail = threading.Thread(target=_tidy, args=(s, mine, at), daemon=True)
    tail.start()
    tail.join(GRACE_S)
    if tail.is_alive():                                      # the folder itself does not answer: nothing more is read there
        s._left = s._left | {mine}
        s._folder_hangs = True
    s.new_agent.wait(GRACE_S)                                # (a message sent before it is there waits for it: next_agent)
    until = time.time()
    try:
        s._end_turn(mine)
    finally:
        s._folder_hangs = False
    return until


def _say(s, was: dict, at: dict) -> None:
    """What the chat shows of the turn that was left: the same as after a Stop that worked."""
    if not getattr(s, "_turn_open", False) and at.get("text"):
        s.emit({"type": "user", "text": at["text"].split("\u200b")[0].strip(), "images": []})
        s.emit({"type": "interrupted", "text": "Stopped before it started. Your message is kept above; send it again to "
                                               "run it."})
        return
    for cid, name in was.get("open", {}).items():
        s.emit({"type": "tool_end", "id": cid, "name": name, "ok": False, "denied": False,
                "output": "Not finished: the turn ended."})
    if was.get("added"):
        s.emit({"type": "steer_read", "n": len(was["added"])})
    s.emit({"type": "interrupted", "text": "Stopped. What you added wasn't answered yet; it goes along with your next "
                                           "message." if was.get("added") else SENT})


def _tidy(s, mine: int, at: dict) -> None:
    here(s, mine)
    s._turn_epilogue(at.get("root", ""), at.get("ev0", len(s.events)), at.get("cp", False))


def _succeed(s, old, was: dict, outside: bool) -> None:
    """The chat's next agent, in place of the one that was left."""
    try:
        if outside:
            new = type(old)(s.harness, s.workdir, session_id=s.id, emit=s.emit, approve=s.approve, mode=old.mode)
            for k in ("title", "created", "events", "usage", "model", "_had_turn_model"):
                if hasattr(old, k):
                    setattr(new, k, getattr(old, k))
            if s.harness.get("type") == "pi":
                new.resume, new._had_session = True, getattr(old, "_had_session", True)
            else:
                new.loaded_from = getattr(old, "loaded_from", None) or getattr(old, "acp_session", None)
        else:
            new = LV.successor(old, was, s.emit, s.approve)
            new.interactive = lambda: not s.scheduled and not getattr(s, "deleted", False)
        s._bind_always(new)
        new.no_internet = s.no_internet
        lock = old.__dict__.get("_save_lock")
        held = lock.acquire(timeout=1) if lock else False    # a save of the old one that is under way comes first
        try:
            with s.lock:
                if s.agent is not old:                       # the chat moved to another agent meanwhile
                    return
                new.mode, new.deleted = old.mode, getattr(old, "deleted", False)
                if not outside:
                    new.checkpoint, new.mcp = s.cp, s.mcp
                s.agent = new
            if s.effort:
                s._apply_effort()
            new.save(**({} if outside else {"full": True}))
            s._mark_saved()
        finally:
            if held:
                lock.release()
    except Exception as e:  # noqa: BLE001
        swallowed(e, "ui.stop_now._succeed")
    finally:
        s.new_agent.set()


def next_agent(s, token: int) -> None:
    """A turn begins: the agent of the one before was left, and the new one may still be on its way."""
    for more in (True, False):
        if s.new_agent is None:
            return
        while not s.new_agent.wait(0.1):
            if s._stop_req or s._turn_id != token:
                return
        if not getattr(s.agent, "left", False):
            break
        if not more:
            raise RuntimeError("the chat's folder does not answer. Check that its drive is connected and send it again.")
        s.new_agent = threading.Event()                      # it could not be made then: once more
        threading.Thread(target=_succeed, args=(s, s.agent, {}, s.harness.get("type") in ("acp", "pi")),
                         daemon=True).start()
    if hasattr(s.agent, "usage_task"):
        s.agent.usage_task = s._usage_task


# ---- the part of a stopped build that is finished ------------------------------------------------------------------------
def builds(s) -> list[dict]:
    """The builds of this chat that run now, whichever process has them. Asked before they are told to stop."""
    from meshpool_harness.agent import office_jobs as OJ
    try:
        return OJ.unfinished(s.id)
    except Exception as e:  # noqa: BLE001 - Stop never fails
        swallowed(e, "ui.stop_now.builds")
        return []


def offer(s, were: list[dict]) -> None:
    """Say what each stopped build has to show, once it has stopped, and once only: Stop and then Stop now is one Stop."""
    from meshpool_harness.agent import office_jobs as OJ
    with s.lock:
        were = [r for r in were if r["id"] not in s._offered]
        s._offered = s._offered | {r["id"] for r in were}

    def look():
        left, end = {r["id"] for r in were}, time.time() + 30
        while left and time.time() < end:
            for r in OJ._records(s.id):
                if r.get("id") not in left or not r.get("done"):
                    continue
                left.discard(r["id"])
                part = OJ.stopped_part(r) if r.get("stopped") else {}
                if part:
                    s.emit({"type": "stopped_part", **part})
            time.sleep(0.2)
    if were:
        threading.Thread(target=look, daemon=True, name="meshpool-stopped-part").start()


def _names(good: list[dict]) -> list[dict]:
    return [{"path": g["path"], "name": g["name"]} for g in good]


def keep(s, jid: str) -> None:
    """Keep it as a draft: the stopped build's part goes into the person's folder, and gets its card."""
    from meshpool_harness import job_notices as JN
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.core import deliver as DL
    from meshpool_harness.ui import agent_api as AA
    if s.state in ("working", "waiting"):
        raise ValueError(_words("stop.keep_later"))
    if jid.startswith("copy-"):                              # the unfinished copy of a small change (agent/check_in.py)
        good = CI.keep(s, jid)
        if not good:
            raise ValueError(_words("stop.keep_none"))
        s.emit({"type": "files", "files": [dict(g, new=True) for g in good], "broken": [], "missing": []})
        s.emit({"type": "stopped_part", "job": jid, "kept": True, "files": _names(good)})
        return
    rec = next((r for r in OJ._records(s.id) if r.get("id") == jid), None)
    if rec is None or jid not in OJ.JOBS and not OJ.revive(rec) or not OJ._as_is(jid):
        raise ValueError(_words("stop.keep_none"))
    j = OJ.JOBS[jid]
    why = "; ".join(f"{name}: {w}" for name, w in j.get("not_delivered") or [])
    good, _ = DL.verified([str(p) for p in OJ._made(j)], s.workdir)
    if not good:
        raise ValueError(why or _words("stop.keep_none"))
    s.emit({"type": "files", "files": [dict(g, new=True) for g in good], "broken": [], "missing": []})
    s.emit({"type": "stopped_part", "job": jid, "kept": True, "files": _names(good)})
    AA._NOTICED.add(jid)                                     # no "Your deck is ready": they just pressed it
    JN.post(s.id, jid, rec.get("engine", ""), True, "the user kept its finished part as a draft",      # for the agent's next turn
            [g["abs"] for g in good])
