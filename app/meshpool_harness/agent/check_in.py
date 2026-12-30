"""A check-in, not a cap: a small change to a file, and after ten minutes no file has changed.

A cell in a workbook took 2 hours 44 minutes, and the chat showed steps going by. Now the chat says once what was tried and
what is in the way, and offers: keep going, give me what you have, stop. The work goes on while the card stands, and nothing
here ends anything because of the clock.

One Watch per turn. Agent._stall_watch, the thread every turn has, calls look() on it; what it says comes from the steps the
turn has shown (seen) and from the folder, never from a model. Whether a message is a small change is the app's own reading
(capabilities.edits, toolset). In doubt there is no card."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

AFTER_S = 600              # awake seconds of work without a changed file before the chat says so
AGAIN_S = 1200             # and after "Keep going", before it says so once more
ANSWER_S = 120             # "Give me what you have": how long the model has for its one answer
GAP_S = 20                 # more than this between two looks is a computer that slept
DISK_S = 10                # and the folder, for one look at it
SLOW_S = 60                # a step, or an answer of the model, that takes longer than this is what is in the way
FILES = (".xlsx", ".xlsm", ".xls", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".csv", ".odt", ".ods", ".odp")
_SHELL = {"bash", "bash_many", "bash_start", "shell", "exec_command", "write_stdin", "run_code", "terminal"}
_EDITS = {"edit", "write_file", "apply_patch", "notebook_edit", "multi_edit"}
_LOOKS = {"read_file", "grep", "glob", "read_document", "view_output", "list_files", "recalc_and_read", "check_workbook",
          "check_deck", "check_document", "bash_output"}
_WEB = {"web_search", "web_research", "web_fetch", "fetch_url"}
# "Don't change plan.xlsx, just tell me what B4 is": what comes after a no is not asked for
_NOT = re.compile(r"(?:\b(?:don['\u2019]?t|do not|never|without|ne)\b|(?<!\w)(?:لا|دون|بدون|بلا|عدم)(?!\w))[^,.;:!?\n،؛]*", re.I)
NOTE = ("[meshpool] The user looked at how far this is and asked for what there is now. Tools are off. Answer once, in the language "
        "of the user's request, in a few plain sentences: what was found out, what was tried, what stood in the way, and what the "
        "user can do next. {files} Promise no more work.")


def _words(key: str, **kw) -> str:
    from meshpool_harness.ui.carry_on import _words as words
    return words("checkin." + key, **kw)


# ---- whose turn it is ------------------------------------------------------------------------------------------------------
def names(text: str) -> list[str]:
    """The office files a message names or brings, each once, by name."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.office_intent import _FILE as ONE
    said = str(text or "").split(CAP.SEP)[0]
    return list(dict.fromkeys(m.group(0).strip(" .()-") for m in ONE.finditer(said) if m.group(0).lower().endswith(FILES)))


def small_change(text: str) -> str:
    """How sure the app is that a message asks for a small change to an office file that is there: "yes", "maybe" (it
    names the file and asks for no other work, in a language whose verbs the app doesn't know: a step that tries to
    change the file settles it), or ""."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness import office_intent as OI
    from meshpool_harness import pace as PACE
    from meshpool_harness.agent import critic as CR
    from meshpool_harness.agent import toolset as TS
    full = str(text or "").split(CAP.SEP)[0]
    own = TS._said(full)
    if not CAP._FILE.search(full) or len(own) > 400 or own.count("\n") > 4 or len(names(full)) > 2:
        return ""                                        # no file, a long brief (pace.classify's measure), or many files
    if CAP.needs(full) or OI.code_first(own) or TS.question(own) or PACE.report_only(own):
        return ""
    if CAP.edits(full):
        return "yes" if CR.asks_for_change(_NOT.sub(" ", own)) else "maybe"         # "Summarise the update in plan.xlsx"
    t = TS._plain(_NOT.sub(" ", own))
    asks = [m for m in TS._AR_EDIT.finditer(t) if not re.fullmatch(r"[وف]?غير", m.group(0)) or "\u064a\u0651" in own
            or not t[:m.start()].strip()]                # without its mark this word is also "not" and "other"
    if TS._AR_MAKE.search(t):
        return ""
    if asks or not re.search(r"[\u0600-\u06ff]", t) and TS._acts(t) == (False, True):       # "chnage B4" too
        return "yes"
    jobs = TS.kinds(full)
    return "maybe" if jobs and all(j.endswith(" edit") for j in jobs) and not own.rstrip().endswith(("?", "؟")) else ""


def _nobody_or_other_work(agent) -> bool:
    """A goal, a sub-agent, a review, plan mode, or a run with nobody there: no check-in."""
    return bool(getattr(agent, "goal_active", False) or getattr(agent, "_delegate_depth", 0) or getattr(agent, "reports_to_agent", False)
                or getattr(agent, "_is_grader", False) or agent.plan or getattr(agent, "headless", False)
                or os.environ.get("MESHPOOL_HEADLESS") == "1" or not (agent._watched() or getattr(agent, "ask", None)))


def _builds(agent) -> bool:
    """A deck or workbook build of this chat runs: that takes the time it takes, and has its own line."""
    from meshpool_harness.agent import office_jobs as OJ
    if any(j.get("scope") == agent.id and not j["event"].is_set() for j in list(OJ.JOBS.values()) if j.get("event")):
        return True
    return bool(OJ.unfinished(agent.id))


# ---- the folder ------------------------------------------------------------------------------------------------------------
def _within(fn, hung=None):
    """What fn finds in the folder, or `hung` when its drive does not answer: a look never holds up the thread that says so."""
    got = []

    def run():
        try:
            got.append(fn())
        except Exception as e:  # noqa: BLE001 - nothing found
            swallowed(e, "agent.check_in._within")
            got.append(None)
    t = threading.Thread(target=run, daemon=True, name="check-in-folder")
    t.start()
    t.join(DISK_S)
    return got[0] if got else hung


def _walk(root, cap: int = 20000):
    """(path, name) of the files under root, without hidden and vendored folders."""
    from meshpool_harness.agent.core import _WALK_SKIP
    seen = 0
    for d, dirs, files in os.walk(str(root)):
        dirs[:] = [x for x in dirs if not x.startswith(".") and (x not in _WALK_SKIP or "outputs" in x)]
        for f in files:
            seen += 1
            yield os.path.join(d, f), f
        if seen >= cap:
            return


def _is_file_of_theirs(name: str) -> bool:
    return name.lower().endswith(FILES) and not name.startswith(("~$", ".~", "."))


def changed(root, since: float, also=()) -> list[str]:
    """The office files, PDFs and tables written since then in the folder, or at the paths in `also`."""
    out = []
    for p in [*[x for x, n in _walk(root) if _is_file_of_theirs(n)], *map(str, also)]:
        try:
            if os.stat(p).st_mtime >= since and p not in out:
                out.append(p)
        except OSError:
            continue
    return out


def _only_in_the_cloud(p: Path) -> bool:
    """The name is there and the bytes are not: OneDrive's and iCloud's stand-ins."""
    try:
        st = os.stat(p)
        return bool(getattr(st, "st_file_attributes", 0) & 0x441000 or getattr(st, "st_flags", 0) & 0x40000000)
    except OSError:                                      # (offline, recall on open, recall on read; Mac: dataless)
        return p.with_name(f".{p.name}.icloud").exists()


# ---- one turn --------------------------------------------------------------------------------------------------------------
class Watch:
    def __init__(self, agent):
        self.agent, self.lock = agent, threading.RLock()
        self.t0 = self.last = time.time()
        self.total, self.next = 0.0, None                # awake seconds worked; when the card is due (None: AFTER_S)
        self.sure = None                                 # small_change() of this turn's request
        self.steps: list[list] = []                      # [kind, it worked, when it began, call id]
        self.ask, self.down, self.off = "", False, False
        self.open = ""                                   # the card that waits for a choice
        self.cards = 0
        self.have = self.gen = 0                         # "Give me what you have": when, and the Stop it made
        self.answered = self.gave_up = self.over = False
        self.leave = None                                # what Stop now does, from the chat (answer)

    # -- what the turn shows
    def seen(self, ev: dict) -> None:
        try:
            self._seen(ev)
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.seen")

    def _seen(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "tool_start":
            self.steps.append([self._kind(ev), None, time.time(), ev.get("id")])
        elif t == "tool_end":
            for s in reversed(self.steps):
                if s[3] == ev.get("id") and s[1] is None:
                    s[1] = bool(ev.get("ok"))
                    break
        elif t == "status" and "down" in ev:
            self.down = bool(ev["down"])                 # the service is out: that has its own line, with Retry now
        elif t == "user" and ev.get("steer"):
            from meshpool_harness import capabilities as CAP
            self.off = self.off or bool(CAP.needs(str(ev.get("text") or "")))      # "make it a new deck instead"

    def _kind(self, ev: dict) -> str:
        from meshpool_harness.agent import core as c
        name, said = str(ev.get("name") or "").rsplit("__", 1)[-1], str(ev.get("summary") or "")
        if name in _EDITS or name in c.OFFICE_WRITERS or name in _SHELL and self.agent._SAVES.search(said):
            return "change"
        if name in _SHELL:
            return "look" if name.startswith("bash") and c.T.read_only(said) else "run"
        return "look" if name in _LOOKS else "web" if name in _WEB else "other"

    # -- the thread every turn has
    def look(self) -> None:
        now = time.time()
        dt, self.last = min(max(0.0, now - self.last), GAP_S), now
        a = self.agent
        if self.have:
            return self._no_answer(now)
        if self.over or self.off or self.sure == "":
            return
        if self.sure is None:
            self.ask = str(getattr(a, "_asked_text", "") or "")
            self.sure = small_change(self.ask)
            if not self.sure:
                return
        due = AFTER_S if self.next is None else self.next
        if self.open:
            return
        if (getattr(a, "_awaiting_user", False) or getattr(a, "_question", None) or getattr(a, "_rate_at", None) or self.down
                or a._stop or _nobody_or_other_work(a) or _builds(a)):
            return                                       # that time is not work without a result
        self.total += dt
        if self.total < due or self.cards and self.next is None:
            return
        if self.sure == "maybe" and not any(s[0] == "change" for s in self.steps):
            return
        if _within(lambda: changed(a.root, self.t0, self._paths())):
            self.off = True
            return
        self._say()

    def _say(self) -> None:
        a = self.agent
        ev = {"type": "checkin", "id": "ci-" + uuid.uuid4().hex[:8], "mins": max(1, round(self.total / 60)), "tried": self.tried(),
              "blocked": self.blocked()}
        with self.lock:
            if self.over or a._stop:
                return
            self.open, self.next = ev["id"], None
            self.cards += 1
        quiet = getattr(a, "_last_ev_at", 0)
        a.emit(ev)
        a._last_ev_at = quiet                            # nothing moved: the stall line keeps its own count

    # -- what was tried, and what is in the way
    def tried(self) -> list[str]:
        out = []
        for kind in ("change", "run", "look", "web", "other"):
            mine = [s for s in self.steps if s[0] == kind]
            bad = sum(s[1] is False for s in mine)
            if mine:
                out.append(_words(f"tried_{kind}", n=len(mine)) + (_words("tried_failed", n=bad) if bad else ""))
        return out[:3] or [_words("tried_none")]

    def _paths(self) -> list[Path]:
        """The files the request names by a path outside the folder."""
        got = re.findall(r"((?:~|[A-Za-z]:)?[\\/][^\n\"'«»]*?\.(?:xlsx?|xlsm|docx?|pptx?))(?!\w)", self.ask, re.I)
        return [Path(os.path.expanduser(x)) for x in got]

    def _target(self) -> tuple[str, Path | None]:
        """(the name of the file to change, where it is or None)."""
        want = names(self.ask)
        for p in self._paths():
            if p.exists() or p.with_name(f".{p.name}.icloud").exists():
                return p.name, p
        low = {w.lower(): w for w in want}
        for p, n in _walk(self.agent.root):
            real = n[1:-7] if n.startswith(".") and n.endswith(".icloud") else n
            hit = next((w for w in low if real.lower() == w or real.lower().endswith(" " + w) and real.lower() in self.ask.lower()), "")
            if hit:
                return real, Path(p).with_name(real)
        return (want[-1] if want else ""), None

    def _in_the_file(self) -> str:
        """The sentence about the file itself, "" when nothing is wrong with it."""
        from meshpool_harness.core import permrules as PR
        name, at = self._target()
        shown = f"\u2068{name}\u2069" if re.search(r"[\u0600-\u06ff]", _words("stop")) else name
        if at is not None:
            if _only_in_the_cloud(at):
                return _words("in_cloud", name=shown)
            if PR.office_lock(at):
                return _words("open", name=shown)
            if at.exists() and not os.access(at, os.W_OK):
                return _words("locked", name=shown)
        elif name and "Attached files (" not in self.ask:
            return _words("not_found", name=shown)
        return ""

    def blocked(self) -> str:
        a, now = self.agent, time.time()
        said = _within(self._in_the_file, _words("no_drive"))
        if said:
            return said
        run = [s for s in self.steps if s[1] is None]
        if run and now - run[0][2] >= SLOW_S:
            return _words("slow_step", n=round((now - run[0][2]) / 60) or 1)
        asked = getattr(a, "model_req_at", None)
        quiet = now - max(asked or now, getattr(a, "_model_prog", 0) or 0)
        if not run and quiet >= SLOW_S:
            return _words("model_quiet", n=round(quiet / 60) or 1)
        ended = [s[1] for s in self.steps if s[1] is not None]
        bad = next((i for i, ok in enumerate(reversed(ended)) if ok), len(ended))
        if bad >= 2:
            return _words("failing", n=bad)
        return _words("not_saved" if any(s[0] == "change" for s in self.steps) else "not_tried")

    # -- the choice
    def choose(self, card: str, choice: str) -> None:
        """The person's answer. "stop" only closes the card: the chat stops the turn itself."""
        if choice not in ("keep", "have", "stop"):
            raise ValueError(_words("which"))
        with self.lock:
            if self.over or not card or card != self.open:
                raise ValueError(_words("over"))
            self.open = ""
            if choice == "keep":
                self.next = self.total + AGAIN_S
            self.agent.emit({"type": "checkin_done", "id": card, "choice": choice})
            if choice == "have":
                self.gen, self.have = getattr(self.agent, "_gen", 0) + 1, time.time()
                self.agent.stop()                        # the step it is in; the turn itself goes on to its one answer

    def _no_answer(self, now: float) -> None:
        a = self.agent
        if self.over or self.answered or now - self.have < ANSWER_S:
            return
        if not self.gave_up:
            self.gave_up = a._stop = True                # the model is not waited for any more: last_answer says so
        elif now - self.have >= ANSWER_S + 5:            # the step itself does not end
            self.answered = True
            a.emit({"type": "assistant", "text": self.no_words(), "streamed": False, "has_tools": False})
            if self.leave:                               # the chat goes on without the turn (ui/stop_now.py)
                self.leave()

    def close(self) -> None:
        """The turn is over."""
        with self.lock:
            card, self.open, self.over = self.open, "", True
            if self.have and not self.answered and getattr(self.agent, "_gen", 0) == self.gen:
                self.agent._stop = False                 # it ended by itself just then: nothing was stopped
        if card:
            self.agent.emit({"type": "checkin_done", "id": card, "choice": ""})

    # -- "Give me what you have"
    def asked(self) -> bool:
        """The person asked for what there is, and this turn has not answered them yet."""
        return bool(self.have and not self.answered)

    def last_answer(self, turn: dict, n0: int) -> str | None:
        """The turn's one answer with tools off, or meshpool's own words when none comes. None: the person pressed Stop."""
        from meshpool_harness.agent import leave as LV
        from meshpool_harness.agent.core import Interrupted
        from meshpool_harness.core import textcalls as TC
        a = self.agent
        LV.end_programs(a, self.t0)                      # nothing it left running changes a file after this answer
        with self.lock:
            a._stop = False
            if a._gen != self.gen:
                a._stop = True
                return None
        sp, a._partial_text = a.__dict__.pop("_stream_parts", None), ""
        a.__dict__.pop("_stream_calls", None)
        cut = "".join(sp[1]).rstrip() if sp and sp[0] == n0 else ""
        if cut.strip():                                  # an answer it was writing stays, and the last one comes after it
            a.messages.append({"role": "assistant", "content": cut})
            a.emit({"type": "assistant", "text": cut, "streamed": True, "has_tools": False, "partial": True})
        files = self._changed()
        a.messages.append({"role": "user", "content": NOTE.format(files=(
            "These files were changed: " + ", ".join(files) + "." if files else "No file was changed: say so."))})
        text, streamed = "", False
        try:
            if not self.gave_up:
                a._no_tools = True
                msg, streamed = a._chat(turn)
                text = TC.strip_markup(str(msg.get("content") or "")).strip()
        except (Interrupted, KeyboardInterrupt):
            if a._gen != self.gen:
                return None
            streamed = False
        except Exception as e:  # noqa: BLE001 - whatever the model does, the person gets an answer
            swallowed(e, "agent.check_in.last_answer")
            streamed = False
        finally:
            a._no_tools = False
        self.answered = True
        if a._gen == self.gen:
            a._stop = False
        if not text:
            text, streamed = self.no_words(), False
        a._partial_text = ""
        a.messages.append({"role": "assistant", "content": text})
        a.emit({"type": "assistant", "text": text, "streamed": streamed, "has_tools": False})
        self._offer()
        return text

    def _changed(self) -> list[str]:
        got = _within(lambda: changed(self.agent.root, self.t0, self._paths()))
        return list(dict.fromkeys(os.path.basename(p) for p in got or ()))

    def no_words(self) -> str:
        """The answer when the model gives none, in the person's language."""
        files = self._changed()
        ar = re.search(r"[\u0600-\u06ff]", self.ask)
        if ar:
            return (f"انتهى العمل دون رد أخير من النموذج. ملفات تغيرت: {'، '.join(files)}. افتحها وراجعها قبل استخدامها." if files else
                    "انتهى العمل دون رد أخير من النموذج، ولم يتغير أي ملف. أرسل الطلب مرة أخرى، أو اختر نموذجا آخر.")
        return (f"The work has ended without a last answer from the model. Files that changed: {', '.join(files)}. Open them and "
                "check them before you use them." if files else
                "The work has ended without a last answer from the model, and no file was changed. Send the request again, or pick "
                "another model.")

    def _offer(self) -> None:
        """A sound copy with the change in it that the work had not put in the folder yet: said, and offered as a draft."""
        try:
            p = _within(self._copy)
            if p is None:
                return
            jid = "copy-" + uuid.uuid4().hex[:8]
            to = Path(self.agent.dir) / "unfinished" / jid
            to.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, to / p.name)
            self.agent.emit({"type": "stopped_part", "job": jid, "what": p.name, "copy": True})
        except Exception as e:  # noqa: BLE001 - no offer
            swallowed(e, "agent.check_in._offer")

    def _copy(self) -> Path | None:
        from meshpool_harness.core import deliver as DL
        name, at = self._target()
        own = self.agent.ws.__dict__.get("_scratch_dir")
        if not own or at is None or not at.is_file() or changed(self.agent.root, self.t0, self._paths()):
            return None
        was = hashlib.sha256(at.read_bytes()).digest()
        got = [Path(p) for p in changed(own, self.t0) if p.lower().endswith(at.suffix.lower())]
        got = [p for p in got if DL.check_file(p)["ok"] and hashlib.sha256(p.read_bytes()).digest() != was]
        same = [p for p in got if p.name.lower() == name.lower()]
        return max(same or got, key=lambda p: p.stat().st_mtime) if same or len(got) == 1 else None


class _None:
    """No turn has begun."""
    open, have = "", 0

    def seen(self, ev):
        pass

    def asked(self):
        return False

    def choose(self, card, choice):
        raise ValueError(_words("over"))


NONE = _None()


def answer(session, card: str, choice: str) -> None:
    """What the person pressed on the card (Session's lock is not held)."""
    from meshpool_harness.ui import stop_now as SN
    w = getattr(session.agent, "check_in", NONE)
    were = SN.builds(session) if choice == "have" else []
    if w is not NONE:
        w.leave = lambda: session.stop(now=True)
    w.choose(card, choice)
    if choice == "stop":
        session.stop()
    elif choice == "have":
        for p in list(session.pendings.values()):        # a question it asks about a step that is over
            p["ev"].set()
        SN.offer(session, were)


def keep(session, jid: str) -> list[dict]:
    """The offered copy goes into the person's folder, next to their file. Returns its file rows; [] when it is gone."""
    from meshpool_harness.core import deliver as DL
    if not re.fullmatch(r"copy-[0-9a-f]{8}", jid):
        return []
    at = Path(session.agent.dir) / "unfinished" / jid
    src = next((p for p in at.glob("*") if p.is_file()), None) if at.is_dir() else None
    if src is None:
        return []
    root, n = Path(session.workdir), 1
    while (to := root / f"{src.stem} (draft{'' if n == 1 else f' {n}'}){src.suffix}").exists():
        n += 1
    shutil.copyfile(src, to)
    good, _ = DL.verified([str(to)], session.workdir)
    if good:
        shutil.rmtree(at, ignore_errors=True)            # kept once
    else:
        to.unlink(missing_ok=True)
    return good
