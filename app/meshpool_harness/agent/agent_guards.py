"""The checks around each step and at the end of a turn: loop and stuck detection, escalation notes and budgets, the
nudge budget, and the gates that decide whether a turn may finish (grader, claims, office verification).

Part of agent.core.Agent, which inherits GuardsMixin (docs/plan/CORE_SPLIT.md, extract 1). The methods moved from
core.py unchanged, except that names core itself defines are read as _c.NAME at call time, so a test that patches
core.NAME still reaches them."""
from __future__ import annotations

import contextlib
import json
import logging
import os
from pathlib import Path
import re
import time

from meshpool_harness.agent import mcp_assist as MA
from meshpool_harness.agent import repeats as RP
from meshpool_harness.core import usage
from meshpool_harness.core.loop import _sanitize_calls
from meshpool_harness.core.swallowed import swallowed



_STILL = re.compile(r"\s*(?:Still working|Still reading the pages|The same request is already being built)")


def _waiting(c: dict, out=None) -> bool:
    """A call that waits on long work: polling a running command (write_stdin), asking for an office build's status, or
    a build or scanned-report call that answered it is still going. Twelve such calls over a 30-minute build are
    waiting, not circling: the no-progress guards counted them and turned tools off mid-build ("the last 6 steps
    changed nothing") while the build was fine."""
    name = str((c.get("function") or {}).get("name", "")).rsplit("__", 1)[-1]
    if name in ("write_stdin", "office_job_status"):
        return True
    return out is not None and bool(_STILL.match(str(out or "")))

_DELIVERABLE_ANSWER = ("which files are made and where, what they show, what is assumed or still missing (the "
                       "open points), and what the user should check or decide.")


_WHY_NOT = (("out of time", "time"), ("token budget", "budget"), ("could not be read", "unreadable"),
            ("review model failed", "model"))


def why_not(error: str) -> str:
    """The kind of reason a check did not run, for the app's own words in the reader's language ("": say the error)."""
    return next((k for part, k in _WHY_NOT if part in str(error or "")), "")


class GuardsMixin:
    """Mixed into agent.core.Agent: the methods read and write the agent's own state."""

    def _step_cap(self) -> int:
        """Steps allowed in one turn (0 = no cap): the constructor's max_steps, else MH_MAX_STEPS (a positive number;
        0, off or none lift the cap), else no cap. At a cap the turn stops; the next message continues."""
        if self.max_steps:
            return int(self.max_steps)
        raw = str(os.environ.get("MH_MAX_STEPS", "") or "").strip().lower()
        if raw in ("0", "off", "none", "no", "false"):
            return 0
        try:
            n = int(raw)
        except ValueError:
            return self.DEFAULT_STEPS
        return n if n > 0 else self.DEFAULT_STEPS

    def _loop_tripped(self, g: dict) -> bool:
        """Outer breaker: no progress for MH_STUCK_STEPS + MH_REPEAT_STOP steps and the last MH_REPEAT_STOP step
        signatures identical or a repeating 2- or 3-step block (MH_REPEAT_STOP=0 turns it off)."""
        try:
            stop = int(os.environ.get("MH_REPEAT_STOP", "8") or 0)
            stuck = int(os.environ.get("MH_STUCK_STEPS", "36") or 36)
        except ValueError:
            stop, stuck = 8, 36
        sigs = g.get("sigs", [])
        if stop <= 0 or g.get("np", 0) < stuck + stop or len(sigs) < stop:
            return False
        w = sigs[-stop:]
        return any(all(w[i] == w[i - p] for i in range(p, len(w))) for p in (1, 2, 3))

    def _track_progress(self, calls: list, outs: list, g: dict):
        """Per turn, independent of V3: steps since a file changed or a new non-read-only command succeeded, and the
        step's signature (its calls plus a hash of what they returned)."""
        import hashlib
        # steps in a row whose every call (tool and arguments) was already made this turn: going over old ground. A
        # step that reads a new file or runs a new command is exploring, not stuck (_budget_escalation)
        keys = [str(c.get("function", {}).get("name", "")) + ":" + str(c.get("function", {}).get("arguments", ""))[:2000]
                for c in calls]
        made = g.setdefault("call_keys", set())
        fresh = any(k not in made for k in keys) or any(
            _waiting(c, o) for c, o in zip(calls, outs))   # polling a long build is not circling
        made.update(keys)
        g["np_x"] = 0 if fresh else g.get("np_x", 0) + 1
        seen = g.setdefault("b_seen", set())
        new = [c for c in self.ws.commands if c.get("code") == 0 and c["cmd"] not in seen and not _c.T.read_only(c["cmd"])]
        g["b_seen"].update(c["cmd"] for c in self.ws.commands)
        # an office tool that wrote the deck or file is progress too: a Mekko turn of research, make_deck and a
        # revise_slides that saved the deck was told "the last 7 steps changed nothing. Tools are off now" and
        # answered that it could not fix the slide (p3 battery)
        wrote = any(str(c.get("function", {}).get("name", "")).rsplit("__", 1)[-1] in _c.OFFICE_WRITERS
                    and not re.match(r"\s*(?:<[^>]*>\s*)?(?:Refused|Error|Input file not found|The deck .* not found)",
                                     str(o or ""))
                    for c, o in zip(calls, outs))
        if new or wrote or self.ws.edits != g.get("b_edits", g["edits0"]):
            g["np"], g["sigs"], g["b_edits"] = 0, [], self.ws.edits
            return
        g["np"] = g.get("np", 0) + 1
        sig = "|".join(str(c.get("function", {}).get("name", "")) + ":" + str(c.get("function", {}).get("arguments", ""))[:2000]
                       for c in calls) + "#" + hashlib.md5("\x00".join(map(str, outs)).encode("utf-8", "replace")).hexdigest()
        g["sigs"] = (g.get("sigs", []) + [sig])[-12:]

    def _break_loop(self, calls: list, g: dict, turn: dict) -> str:
        """End a turn that is going round in circles. The pending calls are not run (each gets a result, so the history
        stays valid); one last request with tools off gives a best-effort answer, followed by the files changed."""
        note = "Not run: stopped, the agent was repeating itself."
        for c in calls:
            self.messages.append({"role": "tool", "tool_call_id": c["id"], "content": note})
        self.messages.append({"role": "user", "content": (
            "[meshpool] You are repeating yourself, so this turn ends now. Do not call any tool. In plain words: say what "
            "is done, what is not, and what you would try next.")})
        self._finish, self._no_tools = None, True
        try:
            msg, streamed = self._chat(turn)
        finally:
            self._no_tools = False
        text = (msg.get("content") or "").strip()
        keep = {"role": "assistant", "content": text}
        late = _sanitize_calls(msg.get("tool_calls") or [])
        if late:                                     # a model that ignores tool_choice "none": answered, not run
            keep["tool_calls"] = late
        self.messages.append(keep)
        for c in late:
            self.messages.append({"role": "tool", "tool_call_id": c["id"], "content": note})
        files = []
        for f in sorted(getattr(self.ws, "turn_files", ()) or ()):
            try:
                files.append(os.path.relpath(f, self.root))
            except ValueError:
                files.append(str(f))
        text = text or "I stopped because I was repeating the same steps without making progress."
        if files:
            text += "\n\nFiles changed this turn: " + ", ".join(files)
        self.emit({"type": "assistant", "text": text, "streamed": False, "has_tools": False})
        self.emit({"type": "error", "loop": True,
                   "text": "Stopped: the agent kept repeating the same steps without progress. What it "
                           "did so far is kept; send a message to steer it."})
        return text

    # ---------- independent grader (agent/grader.py) -----------------------------------------------------------
    def _repeat_note(self, name: str, args: dict, ok: bool) -> str:
        """E2E-AUTONOMY: the same connected-app call that already succeeded this turn, made again, and not a read:
        say it may have been done twice. Reads are never flagged."""
        if not (_c.E2E and MA.assist_on()):
            return ""
        done = self.__dict__.setdefault("_done_calls", {})
        if self._turn_no != done.get("_turn"):
            done.clear()
            done["_turn"] = self._turn_no
        if not ok or MA.read_like(name):
            return ""
        key = name + ":" + json.dumps(args, sort_keys=True, default=str)     # all of it: a correction may stand far down
        if key in done:
            return MA.REPEAT
        done[key] = True
        return ""

    # the end-of-turn nudges whose point is to make the model go on (act, build the file, do the rest): never after a
    # reply that hands the turn back to the user
    _GO_ON_NUDGES = frozenset({"auto_go", "promise", "offer", "act", "file", "finish"})

    @staticmethod
    def _nudge_limit() -> int:
        """MH_NUDGE_BUDGET: how many soft end-of-turn nudges one turn may spend; 0 is unlimited."""
        try:
            return max(0, int(os.environ.get("MH_NUDGE_BUDGET", "3") or 0))
        except ValueError:
            return 3

    def _nudge_ok(self, g, name: str = "") -> bool:
        """True while this turn has soft nudges left. Hard checks (a reply cut off, a malformed call, a steer, an
        office file that is wrong) never ask, nor do checks of the work (_NUDGE_WORK). A skip is logged at debug
        level only. A reply that asks the user to choose or offers a next step (review_loop.hands_back) ends the
        turn: the nudges that push a reply on (_GO_ON_NUDGES) never fire on it (the Edita run took up four of its own
        offers: "Which do you want?" then "I'll build the standard-case model now")."""
        if name in self._GO_ON_NUDGES and g.get("handed_back"):
            return False
        lim = self._nudge_limit()
        if name in self._NUDGE_WORK or not lim or g.get("nudges", 0) < lim:
            return True
        skipped = g.setdefault("nudges_skipped", [])
        if name and name not in skipped:
            skipped.append(name)
            logging.getLogger("meshpool.nudge").debug("nudge '%s' skipped: budget of %d used up", name, lim)
        return False

    def _nudged(self, g, name: str = "") -> None:
        """Count one soft nudge against this turn's budget (checks of the work do not count)."""
        if name not in self._NUDGE_WORK:
            g["nudges"] = g.get("nudges", 0) + 1

    def _engine_built(self, p, since: float) -> bool:
        """A file an engine job of this chat delivered this turn: it ran its own sourcing and checks."""
        try:
            from meshpool_harness.agent import office_jobs as OJ
            scope = str(getattr(getattr(self, "mcp", None), "chat", "") or "") or str(getattr(self, "id", "") or "")
            return OJ.engine_built_since(p, scope, since, engine="slides") or \
                OJ.engine_built_since(p, scope, since, engine="sheets")
        except Exception:  # noqa: BLE001
            return False

    def _turn_engine_text(self, since: float) -> str:
        """Text of the decks an engine built this turn: the figures in them are the engine's, traced to its sources."""
        out = []
        for f in sorted(getattr(self.ws, "turn_files", ()) or ())[:6]:
            p = Path(f) if os.path.isabs(str(f)) else Path(self.root) / str(f)
            if p.suffix.lower() == ".pptx" and p.is_file() and self._engine_built(p, since):
                try:
                    from meshpool_harness import docread
                    out.append(docread.extract(p, max_chars=60_000))
                except Exception:  # noqa: BLE001, S110 - an unreadable file adds no text to check
                    pass
        return "\n".join(out)

    def _turn_document_text(self, since: float | None = None) -> list[str]:
        """Text of the decks, reports and notes written this turn (pptx, docx, md, txt), for the sourced-figures check.
        Workbooks are checked against their own sources elsewhere (figures_match, the MD rubric); a deck an engine
        built this turn has its own sourcing (since given: those are left out)."""
        out = []
        for f in sorted(getattr(self.ws, "turn_files", ()) or ())[:6]:
            p = Path(f) if os.path.isabs(str(f)) else Path(self.root) / str(f)
            if since is not None and p.is_file() and self._engine_built(p, since):
                continue
            if p.suffix.lower() in (".pptx", ".docx", ".md", ".txt") and p.is_file():
                try:
                    from meshpool_harness import docread
                    out.append(docread.extract(p, max_chars=60_000))
                except Exception as e:                  # noqa: BLE001 - an unreadable file is skipped
                    logging.getLogger("meshpool.nudge").debug("sourced check could not read %s: %s", p, e)
        return out

    def _grade_info(self, g: dict, final: str) -> dict:
        from meshpool_harness.agent import grader as GR
        msgs = self.messages[:g.get("msg1")]           # msg1: an earlier answer is checked, not what came after it
        calls, research = GR.count_calls(msgs, g.get("msg0", 0))
        reqs = GR.requests(msgs, g.get("msg0", 0))
        route = getattr(self, "route", None)
        return {"todos": [t for t in getattr(self, "_todos", []) if isinstance(t, dict)], "calls": calls,
                "research": research, "final": final, "request": " ".join(reqs[-3:]), "requests": reqs,
                "files": GR.files_changed(self.root, g.get("t0", self.created), getattr(self.ws, "turn_files", ())),
                "after_plan": bool(g.get("after_plan")), "deep": getattr(route, "lane", "") == "deep",
                "root": str(self.root), "actions": self._accepted_actions()}

    def _accepted_actions(self) -> list[str]:
        """Connected-app writes the tools accepted this turn (for the reviewer's evidence)."""
        done = self.__dict__.get("_done_calls") or {}
        if done.get("_turn") != getattr(self, "_turn_no", None):
            return []
        return [k[:200] for k in done if k != "_turn"]

    def _local_check_passed(self) -> bool:
        """The engine's own validator (check_deck, check_workbook, check_document) passed and nothing was written after
        it: the deliverable already met the house rules, so a reviewer loop would only re-read it (MH_GRADER_LOCAL=0 off)."""
        last_ok, last_write = None, -1
        if getattr(self, "_tamper_flags", None):
            return False                      # a way round a check was seen: the independent review still runs
        for i, t in enumerate(getattr(self, "trace", [])[-60:]):
            name = str(t.get("tool", "")).replace("-", "_")
            if re.search(r"(^|__)check_(deck|workbook|document)$", name):
                last_ok = i if t.get("ok", True) and not re.search(r"\bfail", str(t.get("arg", "")), re.I) else None
            elif name in ("write_file", "edit", "apply_patch", "shell", "exec_command", "bash") or \
                    re.search(r"(^|__)(make_|edit_|add_|convert_)", name):
                last_write = i
        return last_ok is not None and last_ok > last_write

    def _small_job(self, info: dict) -> bool:
        """Any lane: under 10 tool calls, one or two files that are not a deck, workbook or web page, a short final
        answer and no failing command after the last edit. A reviewer loop on a one-page document cost 30 to 60
        percent more than the job. Decks, workbooks, pages, multi-file builds and long jobs keep the review."""
        files = [str(f) for f in info.get("files") or []]
        if info.get("calls", 99) >= 10 or not files or len(files) > 2 or len(info.get("final") or "") >= 1500:
            return False
        if any(f.lower().endswith((".pptx", ".xlsx", ".xlsm", ".html", ".htm", ".pbix")) for f in files):
            return False
        after = [c for c in self.ws.commands if c.get("after_edit", -1) >= self.ws.edits and c.get("kind") != "read"]
        return not after or after[-1].get("code") == 0

    def _small_code_verified(self) -> bool:
        """A code task (not a document, deck or app) where the agent ran something after its last edit and the last
        such run succeeded. The independent grader on these cost 2 to 4 times the task itself (measured: $0.0086 against
        $0.0024 per task) and found nothing the passing run had not; it stays for plans, long jobs and app tasks."""
        if self.profile != "code":
            return False
        after = [c for c in self.ws.commands if c.get("after_edit", -1) >= self.ws.edits and c.get("kind") != "read"]
        if os.environ.get("MH_GRADER_ANY_GREEN") == "1":   # A/B: a check that passed at any point after the last edit
            return any(c.get("code") == 0 for c in after)     # (a later probe may fail on purpose), as Codex does
        return bool(after) and after[-1].get("code") == 0

    def _grade_commands(self, g: dict) -> list:
        return [c for c in self.ws.commands[g.get("cmd0", 0):] if c.get("kind") != "read"] or \
            self.ws.commands[g.get("cmd0", 0):][-6:]

    def _grade_usage(self, res: dict, turn: dict) -> None:
        self._absorb_usage(turn)                       # the grader's own calls are in the task already (source grader)

    def _grade_gate(self, g: dict, turn: dict, final: str, force: bool = False) -> tuple[bool, str]:
        """At the final answer of a big task: an independent review. Returns (True, final) when the findings were sent
        back to the agent to fix, else (False, final with the 'Independent check' section). Never raises, never blocks."""
        try:
            from meshpool_harness.agent import grader as GR
            if not force and getattr(self, "goal_active", False):
                return False, final        # goal mode: the goal's own checks score the work (agent/goal.py)
            if not force and (getattr(self, "_is_grader", False) or getattr(self, "_delegate_depth", 0) or self.plan
                              or self._lean() or self._bare_codex() or not GR.enabled()
                              or not final.strip() or final.strip() == "(no reply)"):
                return False, final
            info = self._grade_info(g, final)
            why = "you asked for it" if force else GR.large(info)
            if not why:
                return False, final
            if not force and os.environ.get("MH_GRADER_LOCAL", "1") != "0" and self._local_check_passed():
                return False, final        # check_deck / check_workbook / check_document passed on the last build
            if not force and why.startswith("files made") and os.environ.get("MH_GRADER_SMALL", "0") != "1" and (
                    self._small_code_verified() or self._small_job(info)):
                return False, final        # a small job, or a code change whose own checks passed: no second model loop
            rounds = g.get("grade_rounds", 0)
            if not force:                     # asked for: the line under the answer says it (Session.grade)
                self.emit({"type": "status", "text": "Independent check: a separate reviewer is checking the result"
                           + (f" (round {rounds + 1})" if rounds else "") + "..."})
            res = GR.run(self, info, self._grade_commands(g))
            self._grade_usage(res, turn)
            rework = (not force and "error" not in res and GR.needs_rework(res) and rounds < GR.limits()["rounds"] and not g.get("sent_back"))
            text = GR.report(res, rounds)
            ev = GR.event(res, text=text, rounds=rounds, why=why, secs=res.get("secs", 0), usage=res.get("usage") or {},
                          forced=force, rework=rework, model=res.get("model", ""))
            if res.get("error"):
                why = why_not(res["error"])            # nothing came back at all: the service, not what it wrote
                ev["why_not"] = "model" if why == "unreadable" and not (res.get("usage") or {}).get("out") else why
            self.last_review = dict(ev, turn=getattr(self, "_turn_no", 0))
            self.emit(ev)
            if rework:
                g["grade_rounds"] = rounds + 1
                self.messages.append({"role": "user", "content": GR.inject_text(res, self.profile == "code")})
                self._trace_note("grader", f"round {rounds + 1}: {res['not_met']} not met")
                return True, final
            self._trace_note("grader", res.get("verdict", "error"))
            if self.messages and self.messages[-1].get("role") == "assistant" and isinstance(
                    self.messages[-1].get("content"), str) and not force:
                self.messages[-1]["content"] += "\n\n" + text
            return False, (final + "\n\n" + text) if not force else final
        except (_c.Interrupted, KeyboardInterrupt, usage.BudgetExceeded):
            raise
        except Exception as e:  # noqa: BLE001 - the check must never break the turn
            try:
                from meshpool_harness.agent import grader as GR
                res = {"error": f"it hit a problem: {str(e)[:80]}"}
                text = GR.report(res)
                ev = GR.event(res, text=text, rounds=g.get("grade_rounds", 0), why="", secs=0, usage={}, forced=force)
                if force:
                    self.last_review = dict(ev, turn=getattr(self, "_turn_no", 0))
                self.emit(ev)
                if force:
                    return False, final
                return False, final + "\n\n" + text
            except Exception:  # noqa: BLE001
                return False, final

    def grade_now(self, at: int | None = None) -> dict:
        """Check a piece of work on demand (/grade, "Check this"): the same independent review, no rework round. at: the
        place of an earlier user message in the history, to check its answer; None is the last piece of work.
        Returns the review event: every way out of a check asked for sends one."""
        self._stop = False
        turn = {"in": 0, "cached": 0, "out": 0, "calls": 0}

        def own(m):                                  # the user's own message, not a note of meshpool's
            return m.get("role") == "user" and not str(m.get("content") or "").startswith(("[meshpool]", "[Added by"))
        g = getattr(self, "_last_g", None) if at is None else None
        final = getattr(self, "_last_final", "") if g is not None else ""
        if g is None:
            i = at if at is not None else max((i for i, m in enumerate(self.messages) if own(m)), default=0)
            end = next((k for k in range(i + 1, len(self.messages)) if own(self.messages[k])), None)
            g = {"msg0": i, "msg1": end, "t0": self.created, "cmd0": 0 if end is None else len(self.ws.commands),
                 "after_plan": False, "grade_rounds": 0}
        final = final or next((m["content"] for m in reversed(self.messages[g.get("msg0", 0):g.get("msg1")])
                               if m.get("role") == "assistant" and isinstance(m.get("content"), str)
                               and m["content"].strip() and m["content"].strip() != "(no reply)"), "")
        if not final.strip():
            ev = {"type": "review", "verdict": "error", "error": "there is nothing to check yet", "why_not": "nothing",
                  "forced": True, "text": "Independent check: there is nothing to check yet.", "items": [], "met": 0,
                  "total": 0}
            self.emit(ev)
            return ev
        self.last_review = None
        self._task = usage.start_task(chat=self.id, label="grade")
        with usage.bind(self._task, "chat"):
            self._grade_gate(g, turn, final, force=True)
        return getattr(self, "last_review", None) or {}

    def _tree_sig(self):
        """A fingerprint of the project's files except the ones the agent makes only to probe with (_probe.py, check_*.py,
        scratch files): None for a very large tree. Equal fingerprints mean no task file changed in between."""
        h, n = 0, 0
        skip = {".git", "node_modules", "__pycache__", ".run", ".meshpool", ".venv", "venv", ".pytest_cache", ".mypy_cache"}
        try:
            for dp, dn, fn in os.walk(self.root):
                dn[:] = [d for d in dn if d not in skip]
                for f in fn:
                    rel = os.path.relpath(os.path.join(dp, f), self.root).replace("\\", "/")
                    if self._SCRATCH.search(rel):
                        continue
                    st = os.stat(os.path.join(dp, f))
                    h ^= hash((rel, st.st_mtime_ns, st.st_size))
                    n += 1
                    if n > 4000:
                        return None
        except OSError:
            return None
        return h

    @staticmethod
    def _write_target(name: str, args: str):
        """(file, tiny) for a call that edits one file, else None. tiny: under 400 characters of change."""
        try:
            a = json.loads(args or "{}")
        except ValueError:
            return None
        if name == "apply_patch":
            body = str(a.get("input") or "")
            files = re.findall(r"^\*\*\* (?:Update|Add) File: (.+)$", body, flags=re.M)
            return (files[0].strip(), len(body) < 400) if len(files) == 1 else None
        if name in ("edit", "write_file") and a.get("path"):
            return (str(a["path"]), len(str(a.get("new") or a.get("content") or "")) < 400)
        return None

    def _repeat_guard(self, c: dict, g: dict, cut: bool = False) -> str:
        """Run a tool call, unless the same call has just run three times in a row with the same result: a fourth time
        cannot tell the model anything new (one such loop, 60 calls and 1M tokens, cost more than a hundred tasks).
        Switches, all off by default (not measured on the 52 tasks yet):
        MH_REPEAT_WINDOW=1  count over the last 12 calls, not only in a row, and only while no file changed;
        MH_REPEAT_SHAPE=1   a shell command that differs only in its numbers counts as the same call;
        MH_FAILURE_HINT=1   the second identical failure gets a note to change approach."""
        f = c.get("function", {})
        key = str(f.get("name", "")) + ":" + str(f.get("arguments", ""))[:2000]
        if os.environ.get("MH_REPEAT_SHAPE") == "1" and f.get("name") in ("shell", "exec_command", "bash", "bash_many"):
            key = re.sub(r"\d+", "#", key)
        runs = g.setdefault("same", [])
        edits = self.ws.edits
        nm = str(f.get("name", ""))
        count = g.setdefault("ran", {})
        wanted = count.get(key, 0) < min(RP.asked_runs(getattr(self, "_asked_text", "")), 200)   # "run it 5 times"
        look = nm.startswith("mcp__") and MA.read_like(nm) and not RP.changes(nm)
        seen0 = self._read_state(nm, str(f.get("arguments", "")))
        wf = self._write_target(nm, str(f.get("arguments", "")))
        if wf and os.environ.get("MH_REPEAT_WRITES", "1") != "0":
            st = g.setdefault("wl", {}).setdefault(wf[0], {"n": 0, "mark": g.get("wprog", 0)})
            if st["mark"] != g.get("wprog", 0):
                st["n"], st["mark"] = 0, g.get("wprog", 0)     # something else changed since the last edit: not a loop
            if wf[1]:
                try:
                    a_ = json.loads(str(f.get("arguments", "")) or "{}")
                except ValueError:
                    a_ = {}
                st["n"] += RP.goes_over_it_again(st, *RP.tiny_edit(nm, a_))
                st["all"] = st.get("all", 0) + 1
                if st["n"] > 8 or st["all"] > RP.MANY:
                    return (f"[meshpool] Not done: you have changed the same words in {wf[0]} {max(st['n'], st['all']) - 1} times and nothing "
                            "else changed. Run the real check or answer; no more edits of these words this turn.")
            else:
                st["n"] = st["all"] = 0
        if os.environ.get("MH_REPEAT_READS", "1") != "0" and (
                self._inspection(nm, str(f.get("arguments", ""))) or look):
            bg = self.ws.__dict__.get("_bg") or {}
            prev = [r for r in runs if r[0] == key and r[2] == edits]
            if len(prev) >= 2 and nm in ("bash", "bash_many", "shell", "exec_command"):
                seen0 = self._tree_sig()
            news = (look and len(prev) < 10 and time.time() - prev[-1][7] > RP.LATER_S if prev else False) or \
                any(r[5] is not None and r[5] != seen0 for r in prev[-2:])     # changed by the person or by time
            if not news and not wanted and (not prev or RP.still_there(self.messages, prev[-1][4])) and not any(e["p"].poll() is None for e in list(bg.values())) and len(prev) >= 2 and \
                    len({r[1] for r in prev}) == 1:
                # the same look, nothing changed since, the same result twice already: a third run says nothing new
                g["refused"] = g.get("refused", 0) + 1
                runs.append((key, prev[-1][1], edits, False, prev[-1][4], seen0, False, prev[-1][7]))   # counts toward the 5th ask
                del runs[:-12]
                more = (" You have asked this " + str(len(prev) + 1) + " times. Change your approach: edit, run the "
                        "tests, or answer with what you have." if len(prev) >= 4 else "")
                return ("[meshpool] Not run: you already ran this; the result is unchanged and no file changed since. "
                        "It was: " + str(prev[-1][4])[:200].replace("\n", " ") + more)
        if nm in ("shell", "exec_command", "bash", "bash_many") and os.environ.get("MH_REPEAT_SHELL", "1") != "0" \
                and not self._POLL.search(str(f.get("arguments", ""))):
            # the same command three times in a row with no file changed between them and the same answer but for its
            # times (a git command that moves state: whatever it printed), or a
            # pair of commands taking turns (git stash, git stash pop, five times: Omar's run): the fourth is refused.
            # For other commands, "no file changed" also covers a change made outside the edit tools (a script that
            # writes, a fixed input): the three runs must each have left the tree as it is now. A git
            # command that moves state (stash, pop, checkout) changes the tree itself, so it counts by edits only.
            gitcmd = bool(re.search(r"(?:^|[\s\"';&|(])git\s", str(f.get("arguments", ""))))
            sig0 = None if gitcmd else self._tree_sig()
            g["_sig0"] = (id(c), sig0)
            tail = [r for r in runs if r[2] == edits]
            ks = [r[0] for r in tail]
            n3 = len(ks) >= 3 and ks[-1] == ks[-2] == ks[-3] == key
            if n3 and sig0 is not None:
                n3 = all(len(r) <= 5 or r[5] is None or r[5] == sig0 for r in tail[-3:])
            if n3 and not gitcmd:
                n3 = len({r[8] for r in tail[-3:]}) == 1 and not wanted
            bg = self.ws.__dict__.get("_bg") or {}
            if not any(e["p"].poll() is None for e in list(bg.values())) and (
                    n3 or
                    (len(ks) >= 5 and ks[-1] != key and ks[-2] == ks[-4] == key and ks[-1] == ks[-3] == ks[-5])):
                g["refused"] = g.get("refused", 0) + 1
                return ("[meshpool] Not run: you are repeating yourself. This command (or this pair of commands) "
                        "has just run again and again, and no file changed in between. Running it once more changes "
                        "nothing. Do something different, or answer with what you have.")
        cycle = "" if wanted else self._stuck_cycle(nm, key, runs, edits)
        if cycle:
            g["refused"] = g.get("refused", 0) + 1
            return cycle
        if os.environ.get("MH_REPEAT_WINDOW") == "1":
            stuck = (sum(1 for r in runs if r[0] == key and r[2] == edits and r[3]) >= 3
                     and len({r[1] for r in runs if r[0] == key and r[2] == edits}) == 1)
        else:
            stuck = (len(runs) >= 3 and all(r[0] == key and r[3] for r in runs[-3:])
                 and len({r[1] for r in runs[-3:]}) == 1)
        if stuck and not wanted:
            g["refused"] = g.get("refused", 0) + 1
            return ("[meshpool] Not run: this exact call has run three times with the same result. Running it again "
                    "changes nothing. Change the command or the files first, or finish and tell the user what is "
                    "blocking you.")
        sh = (nm in ("shell", "exec_command", "bash", "bash_many") and os.environ.get("MH_REPEAT_SHELL", "1") != "0"
              and not self._POLL.search(str(f.get("arguments", ""))))     # a poll of a job or service may repeat
        pre = g.pop("_sig0", None)
        sig = (pre[1] if pre and pre[0] == id(c) else self._tree_sig()) if sh else None
        if sh and sig is not None:
            bg = self.ws.__dict__.get("_bg") or {}
            # killed with no project file changed since: a changed input or fixed code may well run now
            killed = [r for r in runs if r[0] == key and len(r) > 6 and r[6] and r[5] == sig]
            if len(killed) >= 2 and not any(e["p"].poll() is None for e in list((self.ws.__dict__.get("_bg") or {}).values())):
                return ("[meshpool] Not run: this command was killed twice already (exit 137 or 124: it ran out of memory "
                        "or time). Running it again will not change that. Use a smaller input, a shorter timeout, or "
                        "another approach.")
            same = [r for r in runs if r[0] == key and len(r) > 5 and r[5] == sig]
            if not any(e["p"].poll() is None for e in list(bg.values())):
                if len(same) >= 2 and len({r[1] for r in same}) == 1 and not wanted and \
                        RP.still_there(self.messages, same[-1][4]):
                    return ("[meshpool] Not run: you already ran this command; the result is unchanged and no project file "
                            "changed since. It was: " + str(same[-1][4])[:200].replace("\n", " "))
        if sh and not wanted:
            why = RP.long_run(g.get("long"), key, (edits, sig))
            if why:
                g["refused"] = g.get("refused", 0) + 1
                return "[meshpool] Not run: " + why
        # exec_command fingerprints the tree before and after it runs, and this guard did the same around it: four
        # walks of up to 4,000 files per command. The guard's walk is handed to _run_tool and _run_tool's back.
        self.__dict__.pop("_sig_post", None)
        self._sig_pre = (id(c), sig) if sh else None
        count[key] = count.get(key, 0) + 1
        self._hand_before()
        try:
            out = self._run_tool(c, cut=cut)
        finally:
            self._sig_pre = None
        out = self._hand_after(f, out)
        import hashlib
        h = hashlib.md5(str(out).encode("utf-8", "replace")).hexdigest()
        failed = bool(re.search(r"\[exit (?!0\b)\d+\]|Process exited with code (?!0\b)-?\d+|timed out|Traceback|Error|"
                                r"failed|not found", str(out)))
        if os.environ.get("MH_FAILURE_HINT") == "1" and failed and \
                any(r[0] == key and r[1] == h and r[2] == edits for r in runs):
            out = str(out) + ("\n[meshpool] The same call failed the same way again. Do not repeat it: narrow it (one "
                              "case, a shorter timeout), print what it is waiting on, or change the code first.")
        wnote = ""
        nwr = g.get("wl", {}).get(wf[0], {}).get("n", 0) if wf else 0
        if wf and wf[1] and nwr > 4:
            wnote = (f"\n[meshpool] You have edited {wf[0]} {nwr} times with tiny changes and nothing else "
                     "changed; stop editing it and run the real check, or answer.")
        if wf:
            for k, v in g.get("wl", {}).items():
                if k != wf[0]:
                    v["n"] = 0
            g["wprog"] = g.get("wprog", 0) + (0 if wf[1] and nwr > 0 else 1)
        else:                                      # a command whose key is new or whose pass/fail flipped is progress
            last = [r for r in runs if r[0] == key]
            if not last or last[-1][3] != failed:
                g["wprog"] = g.get("wprog", 0) + 1
                if not self._inspection(nm, str(f.get("arguments", ""))):
                    for st in g.get("wl", {}).values():
                        st["all"] = 0                    # a new command, or a check that changed its mind: the edits lead somewhere
        if sh:
            post = self.__dict__.pop("_sig_post", None)
            sig2 = post[1] if post and post[0] == id(c) and post[1] is not None else self._tree_sig()
            sq = g.get("sseq") or {}
            sq = {"sig": sig2, "h": h, "n": sq["n"] + 1} if sq and sq.get("sig") == sig2 and sq.get("h") == h and sig2 is not None \
                else {"sig": sig2, "h": h, "n": 1}
            g["sseq"] = sq
            RP.note_run(g.setdefault("long", {}), key, (self.ws.edits, sig2), out)
            if sq["n"] in (6, 12, 24) and RP.says_something(out):     # a note only: ten files converted all say "Done"
                wnote += ("\n[meshpool] Your last " + str(sq["n"]) + " commands gave the same result. If they are checks, they "
                          "keep giving the same result: change approach or answer. If each did its own part of the work, go on.")
            sig = sig2
        out = str(out) + wnote if wnote else out
        # a kill by memory or time: the exit code, bash's "1234 Killed" line or the tool's own timeout note; not the
        # words "timed out" or "Killed" anywhere in a log (a passing test_request_timed_out)
        oom = bool(re.search(r"\[exit (137|124)\]|\brc=(137|124)\b|exit(?:ed with)? code (137|124)\b|"
                             r"(?m:^|\d\s+)Killed\b|\[timed out after \d+s\]", str(out)))
        runs.append((key, h, edits, failed, str(out)[:240], sig if sh else seen0, oom, time.time(), RP.same_but_for_time(out)))   # a failed call counts for the failure breaker; a read for the read breaker
        del runs[:-12]
        return out

    def _read_state(self, name: str, args: str):
        """What a file tool is about to look at, so a change made outside the chat counts as new; None when unknown."""
        if name not in ("read_file", "grep", "glob"):
            return None
        try:
            path = json.loads(args or "{}").get("path")
        except (ValueError, AttributeError):
            return None
        return RP.file_state(self.root, path) if name == "read_file" and path else self._tree_sig()

    def _hand_state(self):
        from meshpool_harness.agent import handmade as HM
        st, cp = self.__dict__.setdefault("_hand", HM.State()), getattr(self, "checkpoint", None)
        t = cp._open_turn() if cp is not None and cp.mode == "journal" else None
        HM.begin(st, t["n"] if t else self.__dict__.get("_hand_turn", 0), cp)
        return HM, st, cp

    def _hand_before(self) -> None:
        """Files the person changed by hand since the app last wrote them (agent/handmade.py)."""
        try:
            HM, st, cp = self._hand_state()
            bg = self.ws.__dict__.get("_bg") or {}
            HM.before(st, any(e["p"].poll() is None for e in list(bg.values())), getattr(cp, "own_stamps", None))
        except Exception as e:  # noqa: BLE001 - never the reason a call does not run
            swallowed(e, "agent.handmade.before")

    def _hand_after(self, f: dict, out):
        try:
            HM, st, _ = self._hand_state()
            note = HM.after(st, self.root, str(f.get("arguments", "")), getattr(self.ws, "turn_files", ()))
            return str(out) + note if note else out
        except Exception as e:  # noqa: BLE001
            swallowed(e, "agent.handmade.after")
            return out

    @staticmethod
    def _tool_error(out: str) -> bool:
        return bool(re.match(r"\s*(?:ERROR\b|Error\b|\[exit [1-9]\d*\]|Tool error|Failed\b)", str(out or "")))

    def _stuck_cycle(self, name: str, key: str, runs: list, edits: int) -> str:
        """The refusal for a call that would continue one of OpenHands' stuck patterns, or ""."""
        if os.environ.get("MH_STUCK_PATTERNS", "1") == "0" or name in self._STUCK_SKIP or \
                self._STUCK_POLL.search(name) or self._inspection(name, key.split(":", 1)[-1]):
            return ""
        tail = []
        for r in reversed(runs):                       # the calls since the last file change, newest last
            if r[2] != edits:
                break
            tail.insert(0, r)
        same = [r for r in tail[-3:] if r[0] == key]
        if len(tail) >= 3 and len(same) == 3:
            # pressing the same key or adding the same row does something each time, and says "ok" each time; an
            # outside service asked again later may have news
            fresh = RP.acts(name) and not any(self._tool_error(r[4]) for r in same) or (
                name.startswith("mcp__") and len(same[-1]) > 7 and time.time() - same[-1][7] > RP.LATER_S)
            if len({r[1] for r in same}) == 1 and not fresh:
                return ("[meshpool] Not run: this exact call has run three times in a row and returned the same "
                        "thing each time. A fourth run will not change it. Use what you have, change the request, "
                        "or finish and say what is blocking you.")
            if all(self._tool_error(r[4]) for r in same):
                return ("[meshpool] Not run: this exact call has failed three times in a row. Read the last error "
                        "and change the call, try another source or tool, or finish and say what failed.")
        if len(tail) >= 6:
            w = tail[-6:]
            if key in (w[-1][0], w[-2][0]) and w[0][0] != w[1][0] and all(w[i][0] == w[i + 2][0] and w[i][1] == w[i + 2][1]
                                                              for i in range(4)):
                return ("[meshpool] Not run: you are going round in a circle. These two calls have taken turns three "
                        "times with the same results. Use what you have, or try something different.")
        return ""

    @staticmethod
    def _inspection(name: str, args: str) -> bool:
        """A call that only reads: read_file, grep, glob, or shell commands that core/tools.read_only accepts."""
        if name in ("read_file", "grep", "glob"):
            return True
        if name in ("bash", "bash_many", "shell", "exec_command"):
            try:
                a = json.loads(args or "{}")
            except ValueError:
                return False
            cmds = a.get("commands") if name == "bash_many" else [a.get("cmd" if name == "exec_command" else "command")]
            if name == "shell" and a.get("command") is not None:
                cmds = [_c.T.shell_script(a["command"])]          # the script inside ["bash", "-lc", script]
            cmds = [x for x in (cmds or []) if isinstance(x, str) and x.strip()]
            return bool(cmds) and all(_c.T.read_only(x) for x in cmds)
        return False

    def _shape_run_note(self, c: dict, g: dict, out: str = "") -> str:
        """The same shell command again and again with only its numbers changed and no file edited in between, each
        run succeeding and only reporting how long it took (eval 283eced2, perf-dag-paths: the fix was done at 28 s, then 50 timing runs of one python -c
        with the input size bumped 44, 50, 56 ... 320, to 352 s; no failure, no refusal, so no other guard saw it).
        Inspection commands already have a refusal for this; this covers runs. 4th in a row: a note; 20th: tools off.
        MH_SHAPE_NUDGE / MH_SHAPE_WRAP tune it (0 turns it off)."""
        f = c.get("function", {})
        if f.get("name") not in ("shell", "exec_command", "bash", "bash_many"):
            return ""
        if self._FAILED.match(str(out)):               # failing runs are the failure guard's: start over
            g.pop("shape_key", None)
            return ""
        try:
            nudge = int(os.environ.get("MH_SHAPE_NUDGE", "4") or 0)
            wrap = int(os.environ.get("MH_SHAPE_WRAP", "20") or 0)
        except ValueError:
            nudge, wrap = 4, 20
        if not RP.is_timing(out):                      # page 9 of a report, or the figures of 2019: each run is new work
            g.pop("shape_key", None)
            return ""
        shape = re.sub(r"\d+", "#", str(f.get("arguments", ""))[:2000])
        key = (shape, getattr(self.ws, "edits", 0))
        if g.get("shape_key") == key:
            fp = self._tree_fingerprint()              # a command that writes files (touch f1, f2 ...) is progress
            g["shape_n"] = g.get("shape_n", 0) + 1 if fp == g.get("shape_fp") else 1
        else:
            fp, g["shape_n"] = None, 1
        g["shape_key"], g["shape_fp"] = key, fp if fp is not None else self._tree_fingerprint()
        n = g["shape_n"]
        if wrap > 0 and n >= wrap and not g.get("hard_wrap"):
            g["hard_wrap"] = True
            return (f"\n[meshpool] You have run this command {n} times with only its numbers changed and no file "
                    "changed. Tools are off now: answer with what the runs showed.")
        if nudge > 0 and n == nudge:
            return (f"\n[meshpool] This is the {n}th run of the same command with only its numbers changed, and no file "
                    "changed in between. More sizes will not change the conclusion: decide from what you have, then "
                    "finish or make the next change.")
        return ""

    def _tree_fingerprint(self, cap: int = 20000) -> int:
        """Names, sizes and mtimes of the project's files (no .git, at most `cap` entries): cheap, and it changes when
        a shell command writes a file."""
        h, n = 0, 0
        try:
            for dp, dns, fns in os.walk(self.root):
                dns[:] = [d for d in dns if d not in (".git", "node_modules", "__pycache__", ".venv")]
                for fn in fns:
                    try:
                        st = os.stat(os.path.join(dp, fn))
                    except OSError:
                        continue
                    h ^= hash((dp, fn, st.st_size, st.st_mtime_ns))
                    n += 1
                    if n >= cap:
                        return h
        except OSError:
            pass
        return h

    def _office_verify_note(self, g: dict) -> str:
        """Office direct: once the file is saved and MH_OFFICE_VERIFY_CAP (4) checks in a row have passed since, the
        result says once to stop checking and answer. Office-7 on 59e49c8b: pptx_chart 38 calls and xlsx_budget 41
        where Codex used 10-12, most of them re-checks of a file that was already right."""
        if g.get("verify_capped") or not self._office_direct():
            return ""
        try:
            cap = int(os.environ.get("MH_OFFICE_VERIFY_CAP", "4") or 0)
        except ValueError:
            cap = 4
        if cap <= 0:
            return ""
        cmds = (getattr(self.ws, "commands", None) or [])[g.get("cmds0", 0):]
        saved = [i for i, c in enumerate(cmds) if c.get("code") == 0 and self._SAVES.search(str(c.get("cmd", "")))]
        if not saved:
            return ""
        after = cmds[saved[-1] + 1:]
        # only checks count: a read or an assert, never a script that may itself write (`python make_letter.py 3`)
        looks = [c for c in after if re.search(r"\bassert\b|\bcheck|\bverify|load_workbook|Document\(|Presentation\(|"
                                               r"\bunzip\b|\bgrep\b|\bcat\b|\bhead\b", str(c.get("cmd", "")), re.I)]
        if len(looks) < cap or len(looks) != len(after) or any(c.get("code") not in (0, None) for c in after):
            return ""
        g["verify_capped"] = True
        return (f"\n[meshpool] The file is saved and your last {len(after)} checks passed. Stop checking: answer now, "
                "unless a check showed a real defect in the file.")

    def _cycle_note(self, c: dict, g: dict) -> str:
        """broad2 (swe_sympy): core looped patch -> test -> patch (4.8 edits and 9.3 checks a run, 5 runs at the step
        cap) where Codex read, edited once and checked once. After MH_CYCLE_NOTE project edits that were each followed
        by a failing check (0, the default, is off until measured), the result says once to stop patching and find the
        cause."""
        try:
            limit = int(os.environ.get("MH_CYCLE_NOTE", "0") or 0)
        except ValueError:
            limit = 0
        if limit <= 0 or g.get("cycle_done") or (c.get("function") or {}).get("name") not in ("shell", "bash"):
            return ""
        cmds = getattr(self.ws, "commands", None) or []
        last = cmds[-1] if cmds else None
        edits = getattr(self.ws, "edits", 0)
        if not last or not edits or last.get("code") in (0, None) or \
                not self.ws._CHECKISH.search(str(last.get("cmd", ""))):
            return ""
        failed = g.setdefault("cycle_fail", set())
        failed.add(last.get("after_edit", edits))
        if len(failed) < limit:
            return ""
        g["cycle_done"] = True
        return (f"\n[meshpool] The check still fails after {len(failed)} rounds of edits. Stop patching: read the "
                "failing test and the code it runs, find the root cause, then make one fix that addresses it.")

    def _scratch_rewrite_note(self, c: dict, g: dict) -> str:
        """Eval (4530fc66): 3.3 run calls and 0.8 failed runs a task against Codex's 2.1 and 0.2, mostly the same
        check script written again and again (7 rewrites of /tmp/check.py in a row on one task) while the project
        code stayed as it was. From the 3rd write of one scratch path with no project change, the result says so."""
        if os.environ.get("MH_SCRATCH_NOTE", "1") == "0":
            return ""
        f = c.get("function", {})
        args = str(f.get("arguments", ""))
        if f.get("name") not in ("shell", "exec_command", "bash", "bash_many") or "<<" not in args and "tee" not in args:
            return ""
        edits = getattr(self.ws, "edits", 0)
        seen = g.setdefault("scratch_w", {})
        if g.get("scratch_edits") != edits:          # the project changed: rewriting the check now is fair
            seen.clear()
            g["scratch_edits"] = edits
        note = ""
        for m in self._SCRATCH_W.finditer(args):
            path = m.group(1) or m.group(2)
            seen[path] = seen.get(path, 0) + 1
            if seen[path] == 3:
                note = (f"\n[meshpool] You have written {path} 3 times and the project code has not changed since. "
                        "The check is not the problem to solve: keep this script, fix the project code it tests, and "
                        "run the same script again after the edit.")
        return note

    _OFFICE_CALL = re.compile(r"meshpool[-_]office__|^office_task$|^(?:mcp__[\w-]+__)?(?:make_(?:document|spreadsheet|"
                              r"deck|presentation)|edit_office_file|dcf_from_scanned|research_pack|check_(?:workbook|"
                              r"document|deck))$")

    def _deliverable_task(self, g: dict | None = None) -> bool:
        """This turn makes an office deliverable (a workbook, memo or deck), not a code change: a Work chat, or a turn
        whose calls went to the office tools. The escalation notes then speak of the file and the open points, not of
        patches and probe scripts (EGX run, Dec 2026: a DCF turn was told to "fix what it shows with a small patch" and
        "not write new probe scripts")."""
        if getattr(self, "profile", "") == "work":
            return True
        start = (g or {}).get("msg0", 0) if isinstance(g, dict) else 0
        for m in self.messages[start:]:
            for c in m.get("tool_calls") or () if isinstance(m, dict) else ():
                if self._OFFICE_CALL.search(str((c.get("function") or {}).get("name") or "")):
                    return True
        return False

    def _refusal_escalation(self, g: dict) -> str:
        """A model that keeps re-sending a call the guards refuse burns a request per refusal (eval traces: 18 and 26
        refusals in a row, up to the timeout). After MH_REFUSED_NUDGE refusals in a row it is told plainly to change
        course; at twice that, again; at MH_REFUSED_WRAP the next reply has tools off and must answer."""
        try:
            nudge = int(os.environ.get("MH_REFUSED_NUDGE", "2") or 0)
            wrap = int(os.environ.get("MH_REFUSED_WRAP", "6") or 0)
        except ValueError:
            nudge, wrap = 2, 6
        k = g.get("rseq", 0)
        if wrap > 0 and k >= wrap and not g.get("rwrap_done"):
            g["rwrap_done"] = g["hard_wrap"] = True        # once per turn: the next call has no tools
            g["rseq"] = 0
            return ("Your last calls were refused because they repeat a call whose result you already have. Tools "
                    "are off now. Give your final answer: " + (_DELIVERABLE_ANSWER if self._deliverable_task(g) else
                                                               "what you changed, what works, and what is left."))
        level = (2 * nudge if k >= 2 * nudge else nudge) if nudge > 0 else 0
        if nudge > 0 and k >= nudge and g.get("rnote_at", 0) < level:   # crossing, not equality: a step can refuse several
            g["rnote_at"] = level
            return ("Stop sending that call: it was refused " + str(k) + " times in a row and will be refused again. "
                    "You already have its result above. Your next call must be different: " + (
                        "build or change the file with the arguments it needs, written out in full, or give your "
                        "final answer." if self._deliverable_task(g) else
                        "change a file with apply_patch, run a different check, or give your final answer.")
                    + (" If you send it again, tools turn off." if level >= 2 * nudge and wrap > 0 else ""))
        if k == 0:
            g.pop("rnote_at", None)
        return self._failure_escalation(g)

    def _budget_escalation(self, g: dict, turn: dict) -> str:
        """A turn that has run long AND stopped making progress (no file changed, no new command succeeded for
        several steps) is told to converge, then, much later, has tools turned off. Eval (283eced2): the default
        profile cost 1.25x Codex and took 1.59x its time, almost all from a few runs that went to the 600 s limit
        with 17k-42k output tokens; the median task cost the same as Codex. A turn that keeps progressing is never
        cut: long builds are fine. MH_TURN_SOFT_S / MH_TURN_HARD_S (seconds), MH_TURN_OUT_SOFT / MH_TURN_OUT_HARD
        (output tokens) and MH_TURN_STALL (steps without progress) tune it; 0 turns a limit off."""
        def num(k, d):
            try:
                return int(os.environ.get(k, d) or 0)
            except ValueError:
                return d
        stall = num("MH_TURN_STALL", 3)
        np_ = g.get("np", 0)
        if stall <= 0 or np_ < stall or g.get("hard_wrap"):
            return ""
        # owner, Dec 2026: long tasks were told to "converge" and then had tools cut while they were still reading
        # their way through a codebase or the web (reads are not progress above). Only a turn that also repeats
        # calls it already made is stuck; one that keeps opening new files or running new commands carries on.
        if os.environ.get("MH_TURN_EXPLORE_OK", "1") != "0" and g.get("np_x", 0) < stall:
            return ""
        secs = time.time() - g.get("t0", time.time())
        out = int((turn or {}).get("out", 0) or 0) if isinstance(turn, dict) else 0
        over = lambda v, k, d: (lambda lim: lim > 0 and v >= lim)(num(k, d))
        if np_ >= 2 * stall and (g.get("np_x", 0) >= 2 * stall or os.environ.get("MH_TURN_EXPLORE_OK", "1") == "0") \
                and not g.get("bwrap_done") and (
                over(secs, "MH_TURN_HARD_S", 360) or over(out, "MH_TURN_OUT_HARD", 0)):
            g["bwrap_done"] = g["hard_wrap"] = True
            return (f"This task has run {int(secs)} s and the last {np_} steps changed nothing. Tools are off now. "
                    "Give your final answer: " + (_DELIVERABLE_ANSWER if self._deliverable_task(g) else
                                                  "what you changed, what works, what does not and why."))
        if not g.get("bnote_done") and (over(secs, "MH_TURN_SOFT_S", 180) or over(out, "MH_TURN_OUT_SOFT", 0)):
            g["bnote_done"] = True
            if self._deliverable_task(g):
                return (f"This task has run {int(secs)} s and the last {np_} steps changed nothing. Stop gathering and "
                        "retrying: build the deliverable now from what you already have (the sources, figures and "
                        "files above), with each missing input as a clearly labelled assumption. Check the file once, "
                        "then answer and list the open points: what is assumed, what could not be found, and what "
                        "the user should confirm.")
            return (f"This task has run {int(secs)} s and the last {np_} steps changed nothing. Converge now: pick the "
                    "one check that decides whether the task is done, fix what it shows with a small patch, run it "
                    "once more, and answer. Do not write new probe scripts.")
        return ""

    _LOOKED_FILE = re.compile(r"([^\\/\"'\n=(]{0,200}\.(?:pptx|docx|xlsx|xlsm))\b", re.I)

    def _same_file_looks(self, calls: list, g: dict) -> str:
        """Step after step that only looks at the same Office file. "Slide 3 has too much text, make it lighter" on a slide
        with four words: a real model read the file 25 times in seven minutes, each time with a new command, changed
        nothing and said nothing (24 December 2026). New files and new commands are exploring, so no other guard saw it.
        After six looks the model is told to change it or say what it found; much later tools go off and it answers."""
        import json as _json
        try:
            named = set()
            for c in calls:
                raw = str(c.get("function", {}).get("arguments", "") or "")
                try:
                    vals = _json.loads(raw)
                    raw = "\n".join(str(v) for v in vals.values()) if isinstance(vals, dict) else raw
                except ValueError:
                    pass
                named |= {m.group(1).strip().lower() for m in self._LOOKED_FILE.finditer(raw)}
            now = tuple(sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in Path(self.root).iterdir()
                               if p.suffix.lower() in (".pptx", ".docx", ".xlsx", ".xlsm") and not p.name.startswith("~$")))
        except OSError:
            return ""
        edits = self.ws.edits
        if g.get("look_sig") != (now, edits):                  # a file was made or changed: that is work, not looking
            g["look_sig"], g["looks"] = (now, edits), {}
            return ""
        looks = g.setdefault("looks", {})
        for n in named:
            looks[n] = looks.get(n, 0) + 1
        if not named or g.get("hard_wrap"):
            return ""
        name = max(named, key=lambda n: looks[n])
        n, book = looks[name], name.endswith(("xlsx", "xlsm"))      # a workbook is also read to answer questions about it
        first, last = (12, 30) if book else (6, 14)
        if n == last:
            g["hard_wrap"] = True
            return (f"You have looked at {name} in {n} steps and changed nothing. Tools are off now. Answer the user: what the file "
                    "really has where they pointed, what you would change, and one short question if you need their choice.")
        if n in (first, first + 4):
            return (f"You have looked at {name} in {n} steps and changed nothing. You know enough. Make the smallest change that does "
                    "what the user asked, now. If the file is not as they describe it (the slide they call crowded has four words), "
                    "do not look further: tell them what is there, say what you suggest, and ask one short question.")
        return ""

    def _step_budget(self, g: dict) -> str:
        """Lean lane: a dynamic step budget (arXiv 2510.16786: start low, extend once; 24-68% less cost at about the same
        solve rate). The runaway budget above only sees steps that change nothing; a run of distinct probes that all
        succeed (final21: 34-43 steps on regex-redos and window-median, where Codex took 9-18) is invisible to it. At
        MH_STEP_NOTE tool steps (off until measured; 14 is the candidate) the model is told where it stands; at twice that, to finish; at MH_STEP_WRAP
        tool steps (off by default, 0; 40 is the candidate) tools go off. 0 turns either one off."""
        if not self._lean():
            return ""
        try:
            soft = int(os.environ.get("MH_STEP_NOTE", "0") or 0)
            wrap = int(os.environ.get("MH_STEP_WRAP", "0") or 0)
        except ValueError:
            soft, wrap = 0, 0
        n = g["lean_steps"] = g.get("lean_steps", 0) + 1
        if wrap and n >= wrap and not g.get("hard_wrap"):
            g["hard_wrap"] = True
            return (f"That is {n} steps. Tools are off now. Give your final answer: what you changed, what works, "
                    "and what you could not finish.")
        if soft and n >= 2 * soft and not g.get("step_note2"):
            g["step_note2"] = g["step_note1"] = True
            return (f"That is {n} steps, far more than tasks like this need. Finish now: make the one remaining fix if "
                    "there is one, run the deciding check once, and answer.")
        if soft and n >= soft and not g.get("step_note1"):
            g["step_note1"] = True
            return (f"That is {n} steps; most tasks like this are done in under 10. Stop probing: decide what is left, "
                    "fix it, run one check that asserts the requested behaviour, and finish.")
        return ""

    def _failure_escalation(self, g: dict) -> str:
        """Distinct calls that all fail, with no file changed in between, are a loop the repeat guards cannot see. After
        MH_FAILED_NUDGE failures in a row the model is told to stop and read the error; at twice that, again; at
        MH_FAILED_WRAP the next reply has tools off. A changed file or any call that succeeds resets the count."""
        try:
            nudge = int(os.environ.get("MH_FAILED_NUDGE", "4") or 0)
            wrap = int(os.environ.get("MH_FAILED_WRAP", "12") or 0)
        except ValueError:
            nudge, wrap = 4, 12
        k = g.get("fseq", 0)
        if k == 0:
            g.pop("fnote_at", None)
            return ""
        if wrap > 0 and k >= wrap and not g.get("fwrap_done") and not g.get("hard_wrap"):
            g["fwrap_done"] = g["hard_wrap"] = True        # once per turn: the next call has no tools
            g["fseq"] = 0
            return ("Your last " + str(k) + " calls all failed and no file changed. Tools are off now. Give your "
                    "final answer: " + (_DELIVERABLE_ANSWER + " Quote the last error." if self._deliverable_task(g)
                                        else "what you changed, what works, what fails and the exact error."))
        level = (2 * nudge if k >= 2 * nudge else nudge) if nudge > 0 else 0
        if nudge > 0 and k >= nudge and g.get("fnote_at", 0) < level:
            g["fnote_at"] = level
            return ("Your last " + str(k) + " calls all failed and no file changed since. Stop varying the same "
                    "attempt: read the last error message word for word and fix its cause. " + (
                        "If a tool says an argument is missing or wrong, send that argument; if an input cannot be "
                        "found, build the file with a labelled assumption for it and list it as an open point."
                        if self._deliverable_task(g) else
                        "If a one-line python -c keeps failing, write the script to a file first. If an edit is "
                        "rejected, read the file and patch a smaller, exact hunk.")
                    + (" If the failures go on, tools turn off." if level >= 2 * nudge and wrap > 0 else ""))
        return ""

    def _v3_notes(self, step: int, calls: list, g: dict) -> str:
        """Harness v3 guards for one step: repeated identical calls, no progress for 12 or 24 steps, and the
        step budget. They add a short note for the model; they never block anything."""
        notes = []
        for c in calls:
            f = c.get("function", {})
            if not _waiting(c):                          # polling a long command or build is waiting, not repeating
                g["hist"].append(f.get("name", "") + ":" + str(f.get("arguments", ""))[:500])
        if _c.E2E:                                          # the same lookup over and over, spread among other calls
            seen = g.setdefault("dups", {})
            for c in calls:
                f = c.get("function", {})
                if _waiting(c) or f.get("name") in ("bash", "bash_many", "bash_start", "bash_output", "bash_stop", "todo_write",
                                     "update_plan", "edit", "write_file", "apply_patch", "shell", "exec_command",
                                     "write_stdin", "probe", "trace"):
                    continue
                k = f.get("name", "") + ":" + str(f.get("arguments", ""))[:500]
                seen[k] = seen.get(k, 0) + 1
                if seen[k] == 3:
                    notes.append(f"You have made the same {f.get('name')} call three times; the result does not "
                                 "change. Use what you already have, or ask a different question (another query, "
                                 "page or source).")
        g["n_calls"] = g.get("n_calls", 0) + len(calls)
        h = g["hist"] = g["hist"][-12:]
        hit = len(h) >= 3 and h[-1] == h[-2] == h[-3]
        for k in (2, 3):
            if not hit and len(h) >= 3 * k and h[-k:] == h[-2 * k:-k] == h[-3 * k:-2 * k]:
                hit = True
        if hit and g["doom_at"] < g["n_calls"] - 6:     # can fire again later (the history itself is capped at 12)
            g["doom_at"] = g["n_calls"]
            notes.append("You are repeating the same tool calls and getting the same results. Stop and reconsider: "
                         "use a different tool, different arguments or a different approach.")
        # Progress is a changed file or a new command that does something; read-only inspection (cat, sed -n, od,
        # git show, ls) succeeds every time and is not progress.
        new = [c for c in self.ws.commands if c.get("code") == 0 and c["cmd"] not in g["seen"]
               and not _c.T.read_only(c["cmd"])]
        g["seen"].update(c["cmd"] for c in self.ws.commands)
        # owner, Dec 2026: reading through a big codebase is not being stuck. With MH_TURN_EXPLORE_OK on (default) these
        # notes and the tools-off stop need the turn to also be repeating calls it already made (_track_progress np_x)
        circling = os.environ.get("MH_TURN_EXPLORE_OK", "1") == "0" or g.get("np_x", 0) >= 3
        if new or self.ws.edits != g["edits"]:
            g["last"], g["edits"] = step, self.ws.edits
        elif not circling:
            pass
        elif step - g["last"] in (12, 24) and self.profile == "code":
            notes.append(f"{step - g['last']} steps without progress (no file changed, no new command succeeded). "
                         "Your current approach is not converging. In one sentence, state a different hypothesis or "
                         "a simpler route, then try it.")
        elif step - g["last"] >= int(os.environ.get("MH_STUCK_STEPS", "36")) and self.profile == "code" \
                and not g.get("hard_wrap_done"):
            g["hard_wrap_done"] = g["hard_wrap"] = True   # once: the next call has no tools and must answer
            notes.append("You have made no progress for a long time. Stop here: say what works, what does not, and "
                         "what you would try next. Do not call another tool.")
        cap = getattr(self, "_turn_cap", 0)
        if cap >= 30 and step == cap - 15:
            notes.append("15 steps left in this turn. Make sure what the user asked for exists and works now; refine "
                         "it afterwards if steps remain.")
        return " ".join(notes)

    def _user_raw(self) -> list:
        """The person's messages of this chat as they were sent, with the notes that name their files."""
        said = [str(t or "") for t in getattr(self, "_user_said", None) or []]
        for m in self.messages:                               # a chat that was opened again, or is longer than what is kept
            t = m.get("content") if m.get("role") == "user" else None
            t = t if isinstance(t, str) else " ".join(str(p.get("text") or "") for p in t or [] if isinstance(p, dict) and p.get("type") == "text")
            if t and "saved at:" in t and not t.startswith("[meshpool]") and t not in said:
                said.append(t)
        return said

    def _sources(self, messages=(), skip=()):
        """What a figure of this chat may rest on: one list for every check (agent/sources.py)."""
        from meshpool_harness.agent import honesty as CL, sources as SRC
        cp = getattr(self, "checkpoint", None)
        return SRC.listed(self.root, self._user_raw(), skip, SRC.made_here(cp), CL.web_pages(list(messages)), SRC.by_hand(cp),
                          SRC.opened(self.messages, self.root), float(getattr(self, "created", 0) or 0), SRC.kept(self.id))

    def _claims_pre(self, asked: str) -> str:
        """Before the turn: a number the user states that differs by more than 0.5 percent from their own file gets a
        hidden note (use the file's figure, say so in one line); a push-back with no new evidence gets a note not to
        flip a sourced figure. Cheap: files are read only when the message names a metric with a number."""
        self._conflicts = []
        if re.search(r"(?i)\b(deck|slides?|workbook|spreadsheet|excel|model|balance sheet|income statement|valuation|dcf|lbo|"
                     r"comps|financials?|report|pptx|xlsx|docx)\b", str(asked or "")):
            self._blocker_on = True                          # a finance deliverable: the honest way out (report_blocker) is offered
        try:
            from meshpool_harness.agent import honesty as CL
            CL.new_turn()                                   # one folder listing per turn
            own = str(asked or "").split("\u200b")[0]
            if not own.strip() or os.environ.get("MH_CLAIMS", "1") == "0" or getattr(self, "_is_grader", False):
                return ""
            if CL.is_pushback(own):
                return CL.PUSHBACK_NOTE
            if not any(CL._metric_values(own, m) for m in CL._METRICS):
                return ""
            src = [x for x in self._sources(self.messages[-30:]).texts if x[0] != "your messages"]      # what they said, against their files
            self._conflicts = CL.conflicts(own, src)
            return CL.pre_note(self._conflicts)
        except Exception as e:  # noqa: BLE001 - a guard must never break the turn
            swallowed(e, "agent.core._claims_pre")
            return ""

    def _turn_did(self, g: dict) -> dict:
        """{path relative to the folder: (its bytes before this turn, or None when it is new, its bytes now, or None when it is gone)}."""
        from meshpool_harness.agent import intent as INT, outcome as OC
        root, cp, out = Path(self.root), getattr(self, "checkpoint", None), {}
        mine = os.path.realpath(self.dir) + os.sep                  # the chat's own records, when they are kept inside the project

        def now(rel):
            try:
                return (root / rel).read_bytes() if (root / rel).stat().st_size <= 30_000_000 else None
            except OSError:
                return None
        from meshpool_harness.file_net import written_since
        t = cp._open_turn() if cp is not None and cp.mode == "journal" else None
        pre = {rel: str(v or "") for rel, v in ((t or {}).get("pre") or {}).items() if INT._own(rel)}
        for rel, v in sorted(pre.items())[:60]:
            if v.startswith("!") or os.path.realpath(root / rel).startswith(mine):
                continue
            was, new = cp._get(v.partition(":")[0]) if v else None, now(rel)
            if (was is not None or new is not None) and ((t.get("post") or {}).get(rel) != v or was != new):
                out[rel] = (was, new)
        for rel in written_since(root, g.get("t0", self.created) + 1):       # Undo is off, the file is too big for it, or a job of its own wrote it:
            if pre.get(rel, "!").startswith("!") and INT._own(rel) and not os.path.realpath(root / rel).startswith(mine):
                out.setdefault(rel, (OC.UNKNOWN, now(rel)))                   # something was written, and what was there before is not known
        return out

    def _outcome(self, g: dict, final: str) -> str:
        """The reply with what this turn did to the files, as facts (agent/outcome.py), and what of the person's own changes is not in them."""
        if self.plan or getattr(self, "goal_active", False) or not self._turn_ask_is_own(g):
            return final
        from meshpool_harness.agent import intent as INT, outcome as OC, preload as PRELOAD
        asked = INT.whole_ask(self, g)
        lang, sheet = OC.tongue(asked), INT.sheet_of(self)
        from meshpool_harness.agent.look import strip_checked
        line = str((getattr(self, "last_look", None) or {}).get("line") or "")
        lead = OC.other_language(asked, strip_checked(final, line), lang)      # the app's own "Checked:" line is no part of the answer
        out = f"{final.rstrip()} \u2026\n\n{OC.say('broken', lang)}" if OC.breaks_off(final, getattr(self, "_finish", None) or "stop") else final
        out = f"{lead}\n\n{out.strip()}" if lead else out
        HM, st, cp = self._hand_state()
        HM.before(st, False, getattr(cp, "own_stamps", None))       # changed since the last call
        did = self._turn_did(g)
        from meshpool_harness.filereply import language
        from meshpool_harness.office_finish import answer_note
        note = answer_note(getattr(g.get("office_gate"), "report", None) or {}, language(self._user_texts()), final)      # said after this one
        lines = OC.of_files(did, final, lang, self.root, INT.not_listed(self, sheet, did, asked), f"{line}\n{note}") if did else []
        tried = [n for n in INT.tried(self, g, did) if n not in note]      # the reason it was left as it is stands there
        if did:
            lines += [OC.say("kept", lang, f=n) for n in tried[:3]]
        else:
            seen = "\n".join(str(m.get("content") or "")[:20000] + json.dumps(m.get("tool_calls") or "", ensure_ascii=False)[:20000]
                             for m in self.messages if m.get("role") == "tool" or m.get("tool_calls"))
            seen += "\n".join(PRELOAD.without_list(str(m.get("content") or "").partition("\u200b")[2])[:20000]      # attached files
                              for m in self.messages if m.get("role") == "user")
            lines = OC.of_nothing(asked, final, self.root, seen, bool(self._tool_msgs_since(g.get("msg0", 0))), INT.all_done(self), lang, tried, INT.asks_to_look(asked))
        where = HM.copies(st)
        with cp.own_write([c for *_, c in where]) if where and cp is not None else contextlib.nullcontext():      # Undo takes the copy away too
            HM.finish(st, where)
        self._hand_turn = self.__dict__.get("_hand_turn", 0) + 1
        return "\n\n".join(x for x in (out if not lines and not st.lost else out.rstrip(), " ".join(lines), HM.line(st, lang)) if x)

    def _right_gate(self, g: dict, final: str, tools_off: bool = False) -> tuple[bool, str]:
        """Is the reply right (agent/rightcheck.py)? (send back, reply): sent back with everything that does not agree
        with the files and results, or, when the mistake stays, delivered with a plain line. Never raises."""
        try:
            from meshpool_harness.agent import rightcheck as RC
            late = tools_off or self._pace_wrapped or g.get("sent_back") or g.get("finals", 0) >= self._sendback_cap()
            note, out = RC.gate(self, g, final, not late)
        except (_c.Interrupted, KeyboardInterrupt, usage.BudgetExceeded):
            raise
        except Exception as e:  # noqa: BLE001 - a guard must never break the turn
            swallowed(e, "agent.core._right_gate")
            return False, final
        if note:
            self.messages.append({"role": "user", "content": note})
            return True, final
        if out != final:
            self._reword_final(final, out)
        return False, out

    def _with_sources(self, g: dict, step):
        """step() while the reader of the answer knows what this turn rests on (engines/review/claims.py): the person's files and words, what
        they changed by hand, the pages and the results of its steps. Read only when there is something to compare."""
        from engines.review import claims as C
        from meshpool_harness.agent import honesty as HO
        from meshpool_harness.agent import sources as SRC

        def rests_on():
            cp, msgs = getattr(self, "checkpoint", None), self.messages[g.get("msg0", 0):]
            return C.rests_on(self.root, self._user_raw(), SRC.made_here(cp), SRC.by_hand(cp), HO.web_pages(self.messages), HO.step_results(msgs),
                              opened=SRC.opened(self.messages, self.root), since=float(getattr(self, "created", 0) or 0), kept=SRC.kept(self.id))
        mark = C.GIVEN.set(rests_on)
        try:
            return step()
        finally:
            C.GIVEN.reset(mark)

    def _in_its_voice(self, g: dict, line: str, reply: str) -> str:
        """The line the app wants to add below this reply, said as the reply speaks. Where nobody can say it so, it is "" and the plain line
        is shown beside the reply when the turn ends (agent/voice.py, _beside)."""
        from meshpool_harness import providers as PV
        from meshpool_harness.agent import honesty as CL, voice
        nobody, own = self._figures_chat(), PV.split(self.current_model())[1]
        below, beside = voice.add(line, reply, "\n".join(self._user_texts()[-1:]), nobody or (lambda s, u: CL._chat(s, u, own)))
        g.setdefault("beside", []).extend([beside] if beside else [])
        return below

    def _beside(self, g: dict) -> None:
        """What the app has to say of the reply and could not say in its voice: meshpool's own notes, below it."""
        for line in dict.fromkeys([*g.pop("beside", ()), *getattr(g.get("office_gate"), "beside", ())]):
            self.emit({"type": "status", "about_reply": True, "text": line})

    def _reword_final(self, was: str, out: str) -> None:
        """The last reply, in the history and on the page, with these words."""
        for m in reversed(self.messages):
            if m.get("role") == "assistant" and not m.get("tool_calls"):
                if isinstance(m.get("content"), str) and m["content"].strip() == str(was).strip():
                    m["content"] = out
                break
        self.emit({"type": "reply_trim", "text": out})

    def _figures_chat(self):
        """Who looks where a figure comes from: the check's own model (None), or nobody when this chat runs on a sign-in, because its
        files go to no other service."""
        from meshpool_harness import providers as PV
        if PV.split(self.current_model())[0] == "key":
            return None

        def nobody(*_a, **_k):
            raise RuntimeError("this chat runs on a sign-in")
        return nobody

    def _claims_gate(self, g: dict, final: str) -> str:
        """The last look at the reply (agent/claims.py): the one plain line about a figure the user gave, sentences that
        say something was checked when no tool looked, and one sentence when a figure in a file made this turn could
        not be traced. Nothing is added to a clean result. Never raises, never blocks."""
        try:
            from meshpool_harness.agent import honesty as CL
            CL.new_turn()                                    # files made during the turn count: look at the folder again
            if (os.environ.get("MH_CLAIMS", "1") == "0" or getattr(self, "_is_grader", False)
                    or getattr(self, "_delegate_depth", 0) or not str(final or "").strip() or final.strip() == "(no reply)"):
                return final
            msgs = self.messages[g.get("msg0", 0):]
            out = self._outcome(g, final)
            bad = CL.unbacked_claims(out, msgs, self.root)
            if bad:
                out = CL.rewrite_unbacked(out, bad)
            cs = getattr(self, "_conflicts", None) or []
            if cs and not CL.reply_has_conflict_line(out, cs):
                out = "\n\n".join(x for x in (out.rstrip(), self._in_its_voice(g, CL.conflict_line(cs), final)) if x)
            from meshpool_harness.agent import grader as GR
            files = GR.files_changed(self.root, g.get("t0", self.created), getattr(self.ws, "turn_files", ()))
            # a deck an engine built this turn is checked by the engine's own trace below (every figure to the fact it
            # came from): the blind check, which never sees the engine's research, called its derived SOM untraced
            t0_ = g.get("t0", self.created)
            blind = [f for f in files if not (str(f).lower().endswith(".pptx") and self._engine_built(
                Path(f) if os.path.isabs(str(f)) else Path(self.root) / str(f), t0_))]
            from meshpool_harness import xl_keep as XK
            from meshpool_harness.agent import sources as SRC
            cp = getattr(self, "checkpoint", None)
            blind = [f for f in blind if " (your version" not in str(f)]          # a copy of the person's own file (handmade.py)
            gate = g.get("office_gate")                           # what the reader of the finished work has read (engines/review) is not asked about twice
            read = {str(Path(p).resolve()) for p in getattr(gate, "paths", ())} if (getattr(gate, "reader", None) or {}).get("read") else set()
            blind = [f for f in blind if str(f).lower().endswith(SRC.BOOKS) or str((Path(self.root) / str(f)).resolve()) not in read]
            res = CL.verify_turn(self.root, blind, self.messages, out, chat=self._figures_chat(),
                                 before=(lambda p: XK.before_turn(cp, p)) if cp else None, words=self._user_raw(), made=SRC.made_here(cp), hand=SRC.by_hand(cp),
                                 since=float(getattr(self, "created", 0) or 0), kept=SRC.kept(self.id))
            try:                                  # a deck with a figure nothing traces is not done, whatever the reply says
                from engines.forge import trace as TR
                nf = [TR.not_finished(TR.read_report(f if os.path.isabs(str(f)) else os.path.join(self.root, str(f))))
                      for f in files if str(f).lower().endswith(".pptx")]
                nf = [x for x in nf if x and x not in out]
                if nf:
                    out = out.rstrip() + "\n\n" + nf[0] + ". Tell me which file and page it comes from, or say to take it out."
            except Exception as _swx:  # noqa: BLE001
                swallowed(_swx, "agent.core.trace_line")
            if res["line"] and (line := self._in_its_voice(g, res["line"], final)):
                out = out.rstrip() + "\n\n" + line
            if out != final or res["line"]:
                CL.log(self.ws.run_dir, {"unbacked": [w for _, w in bad], "conflicts": cs, "verify": {
                    k: v for k, v in res["result"].items() if k != "unsupported"} | {
                    "unsupported": [u["line"] for u in res["result"].get("unsupported") or []]}})
            if out != final:
                self._reword_final(final, out)
            return out
        except (_c.Interrupted, KeyboardInterrupt, usage.BudgetExceeded):
            raise
        except Exception as e:  # noqa: BLE001 - a guard must never break the turn
            swallowed(e, "agent.core._claims_gate")
            return final

    def _blocker_stop(self, calls: list, outs: list, g: dict) -> str:
        """The turn's honest exit. A report_blocker call ends the turn with its message. A check that fails the same way
        three times gets one note (another rebuild will not change it); the fifth time the turn ends plainly."""
        b = self.__dict__.pop("_blocker", "")
        if b:
            return b
        try:
            from meshpool_harness.agent import honesty as CL
            seen = g.setdefault("check_fails", {})
            for c, out in zip(calls, outs):
                name = (c.get("function") or {}).get("name") or ""
                if CL.failing_check(name, str(out)):
                    k = CL.failure_signature(name.rsplit("__", 1)[-1], str(out))
                    seen[k] = seen.get(k, 0) + 1
                    if seen[k] == 3:
                        self.messages.append({"role": "user", "content": (
                            "[meshpool] This check has now failed the same way 3 times. Another rebuild will not change "
                            "it. If the data cannot support the result, call report_blocker and say what is missing; "
                            "otherwise fix the real cause, not the check.")})
                    elif seen[k] >= 5:
                        return CL.blocker_text({"reason": "The same check kept failing after several rebuilds, so the "
                                                "result cannot be shown as correct.", "what_is_missing":
                                                "A decision from you on the failing figures, or the data behind them."})
        except Exception as e:  # noqa: BLE001
            swallowed(e, "agent.core._blocker_stop")
        return ""


from meshpool_harness.agent import core as _c  # noqa: E402  (last: core imports this module first)
