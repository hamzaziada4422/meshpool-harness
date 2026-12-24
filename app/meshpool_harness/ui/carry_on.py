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
        """An outside agent's running steps that may have left the computer. meshpool's own agent has them in its history
        (agent/outside.unsure), which also holds after Stop and after a crash."""
        from meshpool_harness.agent import outside as OUT
        if getattr(getattr(session, "agent", None), "_begun", None) is not None:
            return []
        return [(n, a) for n, a, is_mcp in self.running.values()
                if OUT.leaves(n, a, session.workdir, getattr(session, "mcp", None), is_mcp)]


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


def ask(session, unsure: list) -> tuple[str, str, list]:
    """Put the steps nobody is sure of to the person and wait: (what they wrote themselves, the line for the model, the
    numbers of the steps they said no to). No answer, or Stop, counts as a no for now: nothing leaves the computer twice by
    itself."""
    agent = session.agent
    names = ", ".join(n for n, _ in unsure)
    if getattr(agent, "_ask", None) is None or not hasattr(agent, "reply") or session._unattended():
        return "", (f"[meshpool] The last {names} call was stopped while it ran and may have gone through already. Do not do it "
                    "again: say so, and ask the user first."), []
    from meshpool_harness.agent import ask as ASK
    yes, no = _words("again.yes"), _words("again.no")
    qs = [{"question": question(n, a, session.workdir), "header": _words("again.header") if len(unsure) == 1 else f"{i}", "multi": False,
           "options": [{"label": no, "description": "", "recommended": True}, {"label": yes, "description": "", "recommended": False}]}
          for i, (n, a) in enumerate(unsure[:4], 1)]
    p = {"id": "q-" + uuid.uuid4().hex[:10], "questions": qs, "ev": threading.Event(), "answers": None}
    agent._question, end = p, time.time() + ASK.timeout_s()
    session.emit({"type": "question", "id": p["id"], "questions": qs, "timeout_s": int(ASK.timeout_s())})
    while not p["ev"].wait(0.2) and time.time() < end and not session._stop_req:
        pass
    agent._question = None
    raw = p["answers"] if p["ev"].is_set() else None
    source = "user" if p["ev"].is_set() else "stopped" if session._stop_req else "timeout"
    answers = ASK.recommended(qs) if isinstance(raw, str) else ASK.coerce(qs, raw)
    typed = raw.strip() if isinstance(raw, str) else "\n".join(a["other"] for a in answers if a.get("other"))
    session.emit({"type": "question_done", "id": p["id"], "source": source, "answers": answers,
                  "text": f'"{typed[:2000]}"' if isinstance(raw, str) else ASK.summary(qs, answers)})
    lines = [f"{name}: " + ("the user said to do it again. Do it once more, now." if yes in a["selected"] else
                            "do it again only if the user's message above says so." if typed else
                            "it may have gone through already. Do not do it again; go on with the rest.")
             for (name, _), a in zip(unsure, answers + [{"selected": []}] * len(unsure))]
    said_no = [i for i, a in enumerate(answers[:len(qs)]) if source == "user" and not typed and no in a["selected"]]
    return typed, ("[meshpool] A step was stopped while it ran and may have gone through already." + (
        " The user was asked whether to do it again; the message above is their answer." if typed else "") + "\n" + "\n".join(lines)), said_no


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


def settle(session, text: str, token: int) -> tuple[str, str]:
    """Before a turn that goes on with earlier work (Try again, Continue, "go on"): the person is asked about each step
    nobody is sure of. Returns (the message, the hidden line for the model). What they type instead of picking an answer is
    their message: it stands in the chat and is sent again by a later Try again, so it is never lost."""
    from meshpool_harness.agent import outside as OUT
    from meshpool_harness.ui.agent_api import _TYPED_RESUME, GOAL_NEXT, RESUME_NEXT
    steps = session.__dict__.pop("_unsure_steps", None) or []
    if text not in (RESUME_NEXT, GOAL_NEXT) and not _TYPED_RESUME.fullmatch(text.strip()):
        return text, ""
    agent = getattr(session, "agent", None)
    if getattr(agent, "_begun", None) is not None and OUT.unsure(agent.messages, session.workdir):
        session._wait_mcp(token)                       # the connectors say which of their tools only look
        steps = OUT.unsure(agent.messages, session.workdir, getattr(session, "mcp", None))
    if not steps:
        return text, ""
    typed, note, said_no = ask(session, steps)
    if said_no and getattr(agent, "_begun", None) is not None:      # kept with the call: a model that hangs before it
        OUT.refuse(agent.messages, session.workdir, getattr(session, "mcp", None), said_no)     # answers asks nobody again
        agent.save()
    return typed or text, "\n\n\u200b" + note


SILENT_TRIES = 2


def after_silence(session, n: int, then: str, keep=lambda: True):
    """A goal or a scheduled run whose model went silent for the n-th time running: wait, then go on; (message, images) for
    the next turn, or None when it ends here. The error already says why."""
    from meshpool_harness.core import nocure as NC
    if n > min(SILENT_TRIES, len(NC.SILENT_WAITS_S)):
        return None
    wait = NC.SILENT_WAITS_S[n - 1]
    session.emit({"type": "status", "text": f"The model is not answering. Trying again in {max(1, round(wait / 60))} min "
                                            f"({n} of {SILENT_TRIES}). Press Stop to end."})
    return session._pause(wait, then, keep)
