"""A check-in, not a cap: ten minutes of work without a word to the person.

A cell in a workbook took 2 hours 44 minutes, and the chat showed steps going by. Now the chat says once what was tried and
what is in the way, or which file is saved already, and offers: keep going, give me what you have, stop. The work goes on
while the card stands, and nothing here ends anything because of the clock.

One Watch per turn. Agent._stall_watch, the thread every turn has, calls look() on it; what it says comes from the steps the
turn has shown (seen) and from the folder, never from a model. When it speaks depends on what happened and never on how the
request is worded: somebody is there, no build runs, and there was no answer to them for ten minutes. Three rounds read the size
of a job from the words of the message, and each time it was wrong about the next ones.

The same card when one file has been saved thirty times (saved). That is a form filled in row by row, or one slide that never
gets better; no count can tell which, and the person can."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

AFTER_S = 600              # awake seconds of work without an answer to the person before the chat says so
AGAIN_S = 1200             # and after "Keep going", before it says so once more
ANSWER_S = 120             # "Give me what you have": how long the model has for its one answer
GAP_S = 20                 # more than this between two looks is a computer that slept
DISK_S = 10                # and the folder, for one look at it
SEARCH_S = 3600            # new searches of the web and files not opened before put the card off for so long at most
SAVES = 30                 # saves of one file before the chat says so; after "Keep going" twice as many more
SLOW_S = 60                # a step, or an answer of the model, that takes longer than this is what is in the way
PICTURES = (".png", ".jpg", ".jpeg", ".svg", ".html")
FILES = (".xlsx", ".xlsm", ".xls", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".csv", ".odt", ".ods", ".odp")
_SHELL = {"bash", "bash_many", "bash_start", "shell", "exec_command", "write_stdin", "run_code", "terminal"}
_EDITS = {"edit", "write_file", "apply_patch", "notebook_edit", "multi_edit"}
_LOOKS = {"read_file", "grep", "glob", "read_document", "view_output", "list_files", "recalc_and_read", "check_workbook",
          "check_deck", "check_document", "bash_output"}
_WEB = {"web_search", "web_research", "web_fetch", "fetch_url"}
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


def _other_work(agent) -> bool:
    """A goal, a sub-agent, a review or plan mode: each has lines of its own, or belongs to a turn that has."""
    return bool(getattr(agent, "goal_active", False) or getattr(agent, "_delegate_depth", 0) or getattr(agent, "reports_to_agent", False)
                or getattr(agent, "_is_grader", False) or agent.plan)


def _nobody(agent) -> bool:
    """A scheduled or headless run: nobody can press anything, so what a card would say is one line in the record of the run."""
    return bool(getattr(agent, "headless", False) or os.environ.get("MESHPOOL_HEADLESS") == "1"
                or not (agent._watched() or getattr(agent, "ask", None)))


def _nobody_or_other_work(agent) -> bool:
    return _other_work(agent) or _nobody(agent)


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


def _is_file_of_theirs(name: str, kinds=FILES + PICTURES) -> bool:
    return name.lower().endswith(kinds) and not name.startswith(("~$", ".~", "."))


def _files(root, also=(), kinds=FILES + PICTURES) -> dict[str, tuple[int, int]]:
    """{path: (size, when it was written)} of the files of these kinds in the folder, and of those at the paths in `also`."""
    out = {}
    for p in [*[x for x, n in _walk(root) if _is_file_of_theirs(n, kinds)], *map(str, also)]:
        try:
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
        except OSError:
            continue
    return out


def changed(root, since: float, also=(), were: dict | None = None, kinds=FILES + PICTURES) -> list[str]:
    """The files written since then in the folder, or at the paths in `also`, the newest first; with `were` (_files() at the start)
    also one that is another now under an old date: last week's version put back with cp -p."""
    old = set(were.values()) if were is not None else ()
    got = {p: st for p, st in _files(root, also, kinds).items() if st[1] >= since * 1e9
           or were is not None and (were[p] != st if p in were else st not in old)}        # (a file with a new name is no change)
    return sorted(got, key=lambda p: -got[p][1])


def _same_bytes(a, b) -> bool:
    try:
        return os.path.getsize(a) == os.path.getsize(b) and hashlib.sha256(Path(a).read_bytes()).digest() == hashlib.sha256(Path(b).read_bytes()).digest()
    except OSError:
        return False


def _same_contents(a, b) -> bool:
    """The same bytes, or an Office file that was only saved again: every part of it is the same but the dates."""
    def parts(p):
        with zipfile.ZipFile(p) as z:
            return {(i.filename, i.CRC, i.file_size) for i in z.infolist() if not i.filename.startswith("docProps/")}
    try:
        return _same_bytes(a, b) or parts(a) == parts(b)
    except (OSError, zipfile.BadZipFile):
        return False


# a path outside the folder in a command: /Users/me/Desktop/plan.xlsx, ~/Desktop/plan.xlsx, C:\\Users\\me\\plan.xlsx
_OUTSIDE = re.compile(r"(?<![\w./\\])((?:~|\$HOME|\$\{HOME\}|[A-Za-z]:)?[\\/][^\n\"'<>|;&*?]{0,300}?\.(?:xlsx|xlsm|xls|docx?|pptx?|pdf|csv|od[tsp]))(?!\w)", re.I)


def _place_of_theirs(p: str) -> bool:
    """A place where a person keeps files, not one for scratch work."""
    parts = Path(p).parts
    if {"Desktop", "Documents", "Downloads"} & set(parts):
        return True
    scratch = [tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/tmp", "/dev"]
    return not any(x.startswith(".") for x in parts) and not any(p.startswith(x.rstrip("/\\") + os.sep) for x in scratch)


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
        self.total, self.due = 0.0, AFTER_S              # awake seconds worked; when the card is due
        self.count: dict[str, int] = {}                  # how often each file was saved, by its path
        self.saves = SAVES                               # when the person is told
        self.noted = False                               # a run with nobody there: its one line stands in the record
        self.searched: dict[str, float] = {}             # the searches and pages of the web, each when first
        self.were: dict | None = None                    # the files as they were at the first look
        self.looked = False
        self.read: dict[str, float] = {}                 # the files its steps have opened, by name, and when first
        self.theirs: set | None = None                   # the names of the person's files,
        self.known, self.opened = 0, 0.0                 # how many of the opened names were looked up in it, and when the last of theirs was
        self.wrote: list[str] = []                       # files outside the folder that its commands name
        self.steps: list[list] = []                      # [kind, it worked, when it began, call id, the files it names]
        self.ask, self.down = "", False
        self.open = ""                                   # the card that waits for a choice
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
            said = str(ev.get("summary") or "")[:20000]
            self.steps.append([self._kind(ev), None, time.time(), ev.get("id"), {n.lower() for n in names(said)}])
            self._names(said, self.steps[-1][0])
            if self.steps[-1][0] == "web":
                self.searched.setdefault(" ".join(said.casefold().split()), time.time())
        elif t == "tool_end":
            for s in reversed(self.steps):
                if s[3] == ev.get("id") and s[1] is None:
                    s[1] = bool(ev.get("ok"))
                    break
        elif t == "status" and "down" in ev:
            self.down = bool(ev["down"])                 # the service is out: that has its own line, with Retry now
        elif t == "user" and ev.get("steer") or t == "assistant" and not ev.get("has_tools") and str(ev.get("text") or "").strip():
            self.due = max(self.due, self.total + AFTER_S)      # an answer, or more to do. A line beside a step ("Let me check") is neither

    def _names(self, said: str, kind: str) -> None:
        """The files a step names: one more of the person's that it opens, and those a command may write outside the folder."""
        if kind != "change":
            for n in names(said):
                self.read.setdefault(n.lower(), time.time())
        for p in _OUTSIDE.findall(said):
            p = os.path.expanduser(re.sub(r"^\$\{?HOME\}?", "~", p.replace("\\ ", " ")))
            if p not in self.wrote and len(self.wrote) < 40 and _place_of_theirs(p):
                self.wrote.append(p)

    def _kind(self, ev: dict) -> str:
        from meshpool_harness.agent import core as c
        name, said = str(ev.get("name") or "").rsplit("__", 1)[-1], str(ev.get("summary") or "")
        if name in _EDITS or name in c.OFFICE_WRITERS or name in _SHELL and self.agent._SAVES.search(said):
            return "change"
        if name in _SHELL:
            return "look" if name.startswith("bash") and c.T.read_only(said) else "run"
        return "look" if name in _LOOKS else "web" if name in _WEB else "other"

    def begin(self) -> None:
        self.ask = str(getattr(self.agent, "_asked_text", "") or "")

    # -- the thread every turn has
    def look(self) -> None:
        now = time.time()
        dt, self.last = min(max(0.0, now - self.last), GAP_S), now
        a = self.agent
        if self.have:
            return self._no_answer(now)
        if self.over or self.open:
            return
        if not self.looked:                              # here and not before the first step: most turns are over before this
            self.looked, self.ask = True, self.ask or str(getattr(a, "_asked_text", "") or "")
            self.were = _within(lambda: _files(a.root, self._paths()))
        if (getattr(a, "_awaiting_user", False) or getattr(a, "_question", None) or getattr(a, "_rate_at", None) or self.down
                or a._stop or _other_work(a) or _builds(a)):
            return                                       # that time is not work without a word
        self.total += dt
        if self.total < self.due or self.noted:
            return
        if self.total < SEARCH_S and now - max(self._opened(), *self.searched.values(), 0.0) < AFTER_S / 2:
            return                                       # column F filled in from the web, twenty statements read one after another
        if not _nobody(a):
            return self._say()
        path = _within(self._saved) or ""
        self._note(" ".join(x.strip().rstrip(".") + "." for x in (
            _words("head_file" if path else "head_time", n=max(1, round(self.total / 60)), name=os.path.basename(path)),
            *self.tried(), self.blocked(bool(path))) if x))

    def _note(self, text: str) -> None:
        """The one line in the record of a run with nobody there. It ends nothing."""
        quiet, self.noted = getattr(self.agent, "_last_ev_at", 0), True
        self.agent.emit({"type": "status", "text": text})
        self.agent._last_ev_at = quiet                   # nothing moved: the stall line keeps its own count

    def looked_at(self, path: str, n: int) -> None:
        """One file was opened n times (or more), and no answer brought more than a few new words (agent_guards). With somebody there the
        card comes after ten minutes; a run with nobody there can be over before, or go on for the night."""
        a = self.agent
        try:
            if n >= SAVES and not (self.noted or a._stop or _other_work(a)) and _nobody(a):
                self._note(_words("head_looks", n=n, name=os.path.basename(path)))
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.looked_at")

    def _opened(self) -> float:
        """When it last opened one more of the person's files, other than those the request names; 0.0: never."""
        if self.theirs is None:                          # once: "q3 plan.xlsx" is also found as plan.xlsx
            low = [os.path.basename(p).lower() for p in self.were or ()]
            self.theirs = {*low, *(x[i + 1:] for x in low for i, c in enumerate(x) if c == " ")}
        new = list(self.read.items())[self.known:]       # and each name once, not at every look
        if new:
            mine = set(map(str.lower, names(self.ask)))
            self.known += len(new)
            self.opened = max([self.opened, *(t for n, t in new if n in self.theirs and n not in mine)])
        return self.opened

    def _saved(self) -> str:
        """The file of this turn that a person would open first, "" when there is none: one that the request names, then an Office
        file before a PDF or a picture, the newest first. One that is half written, a mere copy of what was there, or a scratch file
        (_recalc.xlsx) is not said to be there."""
        from meshpool_harness.core import deliver as DL
        were = self.were or {}
        size = {}
        for p, (n, _) in were.items():
            size.setdefault(n, []).append(p)
        got = changed(self.agent.root, self.t0, [*self._paths(), *self.wrote], self.were)
        mine = set(map(str.lower, names(self.ask)))
        for p in sorted(got, key=lambda p: (os.path.basename(p).lower() not in mine or not self._meant(p), p.lower().endswith(PICTURES), p.lower().endswith((".pdf", ".csv")))):
            if not os.path.basename(p).startswith("_") and DL.check_file(p)["ok"] and (p in were or not any(_same_bytes(p, q) for q in size.get(os.path.getsize(p), ()))):
                return p
        return ""

    def saved(self, path) -> None:
        """A step saved this Office file. After many saves of one file the person is told, and decides: the model is not, and
        nothing is switched off."""
        try:
            n = self.count[str(path)] = self.count.get(str(path), 0) + 1
            a = self.agent
            if n < self.saves or self.open or self.over or self.have or a._stop:
                return
            self.saves = n + 2 * SAVES
            if _nobody_or_other_work(a):                 # nobody can press anything: it stands in the record of the run
                self._note(_words("head_saves", n=n, name=os.path.basename(str(path))))
            else:
                self._say(str(path), n)
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.saved")

    def _say(self, path: str = "", saves: int = 0) -> None:
        a = self.agent
        path = path or _within(self._saved) or ""
        ev = {"type": "checkin", "id": "ci-" + uuid.uuid4().hex[:8], "mins": max(1, round(self.total / 60)), "tried": self.tried(),
              "blocked": "" if saves else self.blocked(bool(path))}
        if saves:
            ev["saves"] = saves
        if path:
            ev["file"] = os.path.basename(path)
            try:
                ev["path"] = Path(path).relative_to(a.root).as_posix()       # what Open on the card opens
            except ValueError:
                pass                                     # on the Desktop
        with self.lock:
            if self.over or a._stop:
                return
            self.open = ev["id"]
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

    def _meant(self, path) -> bool:
        """The request can mean this file: it names no folder with that name (plan.xlsx), or this one (Work/plan.xlsx)."""
        from meshpool_harness.agent.file_looks import plain
        said, name = plain(self.ask.replace("\\", "/")).casefold(), plain(os.path.basename(path)).casefold()
        rel = plain(os.path.relpath(path, self.agent.root)).replace(os.sep, "/").casefold()
        return "/" + name not in said or any(re.search(r"(?<![\w/.-])(?:\./)?" + re.escape(x), said) for x in (name, rel))

    def _target(self) -> tuple[str, Path | None]:
        """(the name of the file to change, where it is). None: it isn't there, or several have that name and the request doesn't say which."""
        want = names(self.ask)
        for p in self._paths():
            if p.exists() or p.with_name(f".{p.name}.icloud").exists():
                return p.name, p
        low, hits = {w.lower(): w for w in want}, []
        for p, n in _walk(self.agent.root):
            real = n[1:-7] if n.startswith(".") and n.endswith(".icloud") else n
            hit = next((w for w in low if real.lower() == w or real.lower().endswith(" " + w) and real.lower() in self.ask.lower()), "")
            if hit and self._meant(Path(p).with_name(real)):
                hits.append((real, Path(p).with_name(real)))
        if hits:
            return hits[0] if sum(x[0].lower() == hits[0][0].lower() for x in hits) == 1 else (hits[0][0], None)
        return (want[-1] if want else ""), None

    def _somewhere(self, name: str) -> bool:
        """A file of this name is in a folder of the chat, also where _walk does not go (dist, .github), or not all of it was looked at:
        a linked folder, one that can't be listed, too many files."""
        from meshpool_harness.agent.file_looks import plain
        n, name, shut = 0, plain(name).casefold(), []
        for root in (self.agent.root, *(getattr(self.agent.ws, "extra_roots", None) or ())):
            for d, dirs, files in os.walk(str(root), onerror=shut.append):
                n += len(files)
                if (n > 20000 or any(plain(f).casefold().endswith(name) for f in files)
                        or any(os.path.islink(os.path.join(d, x)) or getattr(os.path, "isjunction", os.path.islink)(os.path.join(d, x)) for x in dirs)):
                    return True
        return bool(shut)

    def _in_the_file(self) -> str:
        """The sentence about the file itself, "" when nothing is wrong with it."""
        from meshpool_harness.core import permrules as PR
        name, at = self._target()
        bad = [s for s in self.steps if s[1] is False]   # the file a deck is made from may well be open: it is in the way of a step that failed
        shown = f"\u2068{name}\u2069" if re.search(r"[\u0600-\u06ff]", _words("stop")) else name
        if at is not None:
            if _only_in_the_cloud(at):
                return _words("in_cloud", name=shown)
            if bad and PR.office_lock(at):
                return _words("open", name=shown)
            if bad and at.exists() and not os.access(at, os.W_OK):
                return _words("locked", name=shown)
        elif any(name.lower() in s[4] for s in bad) and not self._somewhere(name):        # (a new file that the request names isn't there either)
            return _words("not_found", name=shown)
        return ""

    def blocked(self, there: bool = False) -> str:
        """What is in the way, "" when nothing is known to be. there: a file is saved already. That no file was found says nothing:
        one may be saved where nobody looks (dist, .github, another folder of the chat), so no card says that nothing is saved."""
        a, now = self.agent, time.time()
        said = "" if there else _within(self._in_the_file, _words("no_drive"))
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
        return _words("failing", n=bad) if bad >= 2 else ""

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
                self.due = self.total + AGAIN_S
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
        LV.end_all(a, self.t0, secs=2.0)                 # no file it was converting is written after this answer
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
            "These files were changed: " + ", ".join(files) + "." if files else
            "The chat's folder shows no changed file, but not every place was looked at: say that something is saved, or that nothing is, "
            "only when the steps above show it."))})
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
        got = _within(lambda: changed(self.agent.root, self.t0, [*self._paths(), *self.wrote], self.were)
                      or changed(self.agent.root, self.t0, kinds=("",))[:10])          # a page, a script: any chat can have a card
        return list(dict.fromkeys(os.path.basename(p) for p in got or ()))

    def no_words(self) -> str:
        """The answer when the model gives none, in the person's language."""
        files = self._changed()
        ar = re.search(r"[\u0600-\u06ff]", self.ask)
        if ar:
            return (f"انتهى العمل دون رد أخير من النموذج. ملفات تغيرت: {'، '.join(files)}. افتحها وراجعها قبل استخدامها." if files else
                    "انتهى العمل دون رد أخير من النموذج. أرسل الطلب مرة أخرى، أو اختر نموذجا آخر.")
        return (f"The work has ended without a last answer from the model. Files that changed: {', '.join(files)}. Open them and "
                "check them before you use them." if files else
                "The work has ended without a last answer from the model. Send the request again, or pick another model.")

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
        """The newest sound copy, in the turn's own scratch folder, of a file that itself is as it was."""
        from meshpool_harness.core import deliver as DL
        name, at = self._target()
        own = self.agent.ws.__dict__.get("_scratch_dir")
        if not own:
            return None
        done = {p.lower().rpartition(".")[2] for p in changed(self.agent.root, self.t0, [*self._paths(), *self.wrote], self.were, FILES)}
        got = [Path(p) for p in changed(own, self.t0, kinds=FILES) if DL.check_file(p)["ok"] and p.lower().rpartition(".")[2] not in done]
        if at is not None:
            mine = [p for p in got if p.name.lower() == name.lower()]
            got = mine or [p for p in got if p.suffix.lower() == at.suffix.lower()]
            if not mine and len(got) != 1:
                return None
        for p in got:
            size = p.stat().st_size                      # a mere copy of any file, or of each that has its name, has no changes in it
            of = [q for q in self.were or {} if os.path.basename(q).lower() == p.name.lower()] + [str(at)] * (at is not None)
            like = [q for q, st in (self.were or {}).items() if st[0] == size]
            if of and all(map(os.path.isfile, of)) and not any(_same_contents(p, q) for q in {*of, *like}):
                return p
        return None


class _None:
    """No turn has begun."""
    open, have = "", 0

    def seen(self, ev):
        pass

    def saved(self, path):
        pass

    def looked_at(self, path, n):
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
    while True:
        to = root / f"{src.stem} (draft{'' if n == 1 else f' {n}'}){src.suffix}"
        try:
            with open(src, "rb") as a, open(to, "xb") as b:      # never over a file that is there, also one made just now
                shutil.copyfileobj(a, b)
            break
        except FileExistsError:
            n += 1
    good, _ = DL.verified([str(to)], session.workdir)
    if good:
        shutil.rmtree(at, ignore_errors=True)            # kept once
    else:
        to.unlink(missing_ok=True)
    return good
