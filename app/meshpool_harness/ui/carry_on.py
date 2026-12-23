"""Try again on a reply that hangs, when the attempt has already done something.

It used to stop the turn, take the attempt out of the chat and send the request once more, so a mail went out twice and a
message added meanwhile was lost. Now what is finished stays: the turn stops and goes on from there, as after an error.
Only an attempt in which nothing has happened starts over. A step that was still running and may have left the computer
(agent/outside.py) is put to the person first, in every permission mode, and the model is told what they said."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

GOES_ON = "Resuming where it stopped. Everything done so far is kept."


def _words(key: str, **kw) -> str:
    """An interface sentence for a card made here, in the person's language (ui/strings)."""
    from meshpool_harness import config as C
    lang = str(C.read().get("MH_UI_LANG") or os.environ.get("MH_UI_LANG") or "en").strip().lower()
    folder = Path(__file__).resolve().parent / "strings"
    for name in (lang, "en"):
        try:
            text = json.loads((folder / f"{name}.json").read_text(encoding="utf-8")).get(key) if name in ("en", "ar") else None
        except (OSError, ValueError):
            text = None
        if text:
            return re.sub(r"\{(\w+)\}", lambda m: str(kw.get(m.group(1), m.group(0))), text)
    return key


class Attempt:
    """What the turn that began at events[pos] has done by now."""

    def __init__(self, session, pos: int):
        with session.lock:
            evs = [dict(e) for e in session.events[pos + 1:]]
        self.turn = getattr(session, "_turn_id", None)
        self.done = {str(e.get("id")) for e in evs if e.get("type") == "tool_end"}
        self.added = any(e.get("type") == "user" and e.get("steer") for e in evs)
        begun = getattr(getattr(session, "agent", None), "_begun", None)
        if begun is not None:                          # the calls that really run: one waiting for a yes is not in it
            self.running = {str(k): v for k, v in dict(begun).items()}
        else:                                          # an outside agent: what its steps say
            self.running = {str(e.get("id")): (str(e.get("name") or "") if e.get("mcp") else "bash", {"command": e.get("summary")}, bool(e.get("mcp")))
                            for e in evs if e.get("type") == "tool_start" and str(e.get("id")) not in self.done}
        from meshpool_harness.ui.agent_api import _turn_outcome
        how = _turn_outcome(evs)
        self.finished = not (how["error"] or how["interrupted"]) and any(e.get("type") == "turn_end" for e in evs)

    @property
    def happened(self) -> bool:
        return bool(self.done or self.added or self.running)

    def unsure(self, session) -> list:
        """The running calls that may have gone through, as [(name, args)]: no result came, and they may have left the
        computer."""
        from meshpool_harness.agent import outside as OUT
        agent = getattr(session, "agent", None)
        results = {str(m.get("tool_call_id")): str(m.get("content") or "") for m in getattr(agent, "messages", None) or []
                   if isinstance(m, dict) and m.get("role") == "tool"}
        out = []
        for cid, (name, args, is_mcp) in self.running.items():
            said = results.get(cid)
            if said is not None and not said.startswith(OUT.STOPPED[:40]) and "[stopped by the user]" not in said:
                continue                               # it came to its end while the turn was stopping
            if OUT.leaves(name, args, session.workdir, getattr(session, "mcp", None), is_mcp):
                out.append((name, args))
        return out


def question(name: str, args: dict, root=None) -> str:
    """"The mail to Ann may have been sent already. Send it again?": what is known of one step, for the person."""
    n = str(name or "")
    short = n.split("__", 2)[-1] if n.startswith("mcp__") else n
    low = re.sub(r"([a-z])([A-Z])", r"\1_\2", short).lower()
    to = next((args[k] for k in ("to", "recipient", "recipients", "to_email", "email", "channel", "channel_id", "user")
               if args.get(k)), "")
    to = ", ".join(str(x.get("email") or x.get("name") or "") if isinstance(x, dict) else str(x) for x in to[:3]) \
        if isinstance(to, list) else str(to)
    to = " ".join(to.split())[:80]
    sends = re.search(r"send|reply|forward|post", low)
    kind = "mail" if sends and (re.search(r"mail", low + n.lower()) or args.get("subject")) else \
        "message" if sends and re.search(r"message|chat|dm|sms|slack|whatsapp|telegram", low + n.lower()) else ""
    if kind:
        return _words(f"again.{kind}_to" if to else f"again.{kind}", to=to)
    if n.startswith("mcp__"):
        return _words("again.app", what=short.replace("_", " ").replace("-", " "), app=n.split("__")[1].replace("-", " ").replace("_", " "))
    from meshpool_harness.core import permrules as PR
    cmd = " ".join("; ".join(PR.commands_of(n, args)).split())
    return _words("again.command", cmd=cmd[:120] + ("..." if len(cmd) > 120 else "")) if cmd else _words("again.step")


def ask(session, unsure: list) -> str:
    """Put the steps nobody is sure of to the person and wait. Returns the line for the model. No answer, or Stop, is a no:
    nothing leaves the computer twice by itself."""
    agent = session.agent
    yes, no = _words("again.yes"), _words("again.no")
    qs = [{"question": question(n, a, session.workdir), "header": _words("again.header") if len(unsure) == 1 else f"{i}", "multi": False,
           "options": [{"label": no, "description": "", "recommended": True}, {"label": yes, "description": "", "recommended": False}]}
          for i, (n, a) in enumerate(unsure[:4], 1)]
    names = [n for n, _ in unsure]
    raw, source = None, "headless"
    if getattr(agent, "_ask", None) is not None and hasattr(agent, "reply"):
        from meshpool_harness.agent import ask as ASK
        p = {"id": "q-" + uuid.uuid4().hex[:10], "questions": qs, "ev": threading.Event(), "answers": None}
        agent._question, end = p, time.time() + ASK.timeout_s()
        session.emit({"type": "question", "id": p["id"], "questions": qs, "timeout_s": int(ASK.timeout_s())})
        while not p["ev"].wait(0.2) and time.time() < end and not session._stop_req:
            pass
        agent._question = None
        source = "user" if p["ev"].is_set() else "stopped" if session._stop_req else "timeout"
        raw = p["answers"] if p["ev"].is_set() else None
        answers = ASK.coerce(qs, raw) if not isinstance(raw, str) else ASK.recommended(qs)
        shown = f'"{raw.strip()[:2000]}"' if isinstance(raw, str) else ASK.summary(qs, answers)
        session.emit({"type": "question_done", "id": p["id"], "source": source, "answers": answers, "text": shown})
        if isinstance(raw, str):
            return (f"[meshpool] The last {', '.join(names)} call may have gone through already. Asked whether to do it again, the "
                    f'user said: "{raw.strip()[:2000]}". Do not do it again unless that says so.')
        lines = []
        for (name, _), a in zip(unsure, answers):
            if a.get("other"):
                lines.append(f'{name}: the user said: "{a["other"]}". Do not do it again unless that says so.')
            elif yes in a["selected"]:
                lines.append(f"{name}: the user said to do it again. Do it once more, now.")
            else:
                lines.append(f"{name}: it may have gone through already. Do not do it again; go on with the rest.")
        return "[meshpool] A step was stopped while it ran.\n" + "\n".join(lines)
    return (f"[meshpool] The last {', '.join(names)} call was stopped while it ran and may have gone through already. Do not do it "
            "again: say so, and ask the user first.")


def go_on(session, was: Attempt) -> None:
    """The attempt stopped: carry on from what it did."""
    from meshpool_harness.ui.agent_api import RESUME_NEXT
    unsure = was.unsure(session)
    token = session._claim_turn()
    if token is None:
        return                                         # a message sent meanwhile runs already: it carries on
    session._was_stopped = False                       # it goes on: no "I stopped" note with the next message
    session._unsure_steps = unsure
    session._start_turn(RESUME_NEXT, None, token, cont=True)


def note(session) -> str:
    """For the model, with the message that goes on: "" when nothing is unsure. Asks the person first."""
    unsure = session.__dict__.pop("_unsure_steps", None)
    return "\n\n\u200b" + ask(session, unsure) if unsure else ""
