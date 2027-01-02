"""Agent sessions for the web app: each session is an Agent running in a thread, with its own MCP servers.
The page polls for events and answers approval requests."""
from __future__ import annotations

import contextlib
import errno
import json
import logging
import re
import os
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio
from meshpool_harness import session_store as SS
from meshpool_harness import incidents as INC
from meshpool_harness import chat_titles as CT
from meshpool_harness.errors import why as _why
from meshpool_harness.agent.history_repair import repair_tool_pairs
from meshpool_harness.agent import mcp as M
from meshpool_harness.agent.core import SESSIONS, Agent
from meshpool_harness.agent import goal as GL
from meshpool_harness import harnesses as HR
from meshpool_harness.core import usage
from meshpool_harness.harnesses.acp import ACPAgent
from meshpool_harness.harnesses.pi_rpc import PiAgent
from meshpool_harness.ui import carry_on as CARRY
from meshpool_harness.ui import figure_api as FIG
from meshpool_harness.ui import job_api as JOB
from meshpool_harness.ui import message_files as MF
from meshpool_harness.ui import waiting as WAIT


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_LOG = logging.getLogger(__name__)

LIVE: dict[str, "Session"] = {}

# Update gate: while an update is being installed no turn or scheduled run may start (M11-02).
GATE = threading.Lock()
QUIESCING = [False]
_GATE_MSG = "meshpool is restarting to install an update. Send this again in a moment."


def quiesce() -> bool:
    """Close the gate if nothing is running. False (gate left open) while any live chat works or waits."""
    with GATE:
        if any(s.state in ("working", "waiting") for s in list(LIVE.values())) or _building():
            return False
        QUIESCING[0] = True
        return True


def _building() -> bool:
    """A deck, workbook or analysis still builds after its chat went idle (its call answered long ago): an update now
    would restart the app and end it (0.0.32 audit)."""
    try:
        from meshpool_harness.agent import mcp as M
        from meshpool_harness.agent import office_jobs as OJ
        if any(j.get("pid") and not j.get("done") for j in list(OJ.JOBS.values())):
            return True                          # office_task in this process
        return M.building()                      # the office server's builds
    except Exception as _e:  # noqa: BLE001 - never block an update on a failed look
        swallowed(_e, "ui.agent_api._building")
        return False


def resume() -> None:
    with GATE:
        QUIESCING[0] = False


def _claim_working(sess) -> None:
    """Set a session to "working" under the gate, or refuse while an update is being installed."""
    with GATE:
        if QUIESCING[0]:
            raise ValueError(_GATE_MSG)
        sess.state = "working"
LOCK = threading.Lock()
_SKIP = {"text_delta", "stream_reset", "model_start", "model_end", "usage", "context", "queued", "tool_output",
         "review_start",            # "Check this" is running: the page's line, until the review event
         "goal"}                    # "goal": a live ping for the goal card, which reads goal_state from every view
# A text_delta of a finished reply (Session._fold_deltas): one shared, never-mutated marker in place of each, so event
# positions stay put. It has no "i"; outward views (Session.view, the event stream) leave it out.
_DELTA_GONE = {"type": "text_delta", "text": "", "gone": True}
# FL-R6a: the same for a streamed piece of the model's reasoning once the call's saved copy (thought, final) arrived.
_THOUGHT_GONE = {"type": "thought", "text": "", "delta": True, "gone": True}
_RUN_MCP_SPEC: list = []    # meshpool --mcp-config for this terminal run, read once (run_mcp_spec)


def run_mcp_spec() -> str:
    """meshpool --mcp-config: the servers for this terminal run only. FL-V17: read once and taken out of the
    environment, so commands the agent runs, MCP servers and other child runs (a nested meshpool -p) do not start
    them too. Chats opened later in the same terminal (/clear, /resume) still get them."""
    if os.environ.get("MESHPOOL_FRONTEND") != "terminal":
        return ""
    if "MH_MCP_CONFIG" in os.environ:
        _RUN_MCP_SPEC[:] = [os.environ.pop("MH_MCP_CONFIG")]
    return _RUN_MCP_SPEC[0] if _RUN_MCP_SPEC else ""
# /goal: goal mode (agent/goal.py). The agent keeps taking turns until an independent check says the bar is met, a
# budget runs out, it is stuck or it needs the user. Each goal turn carries goal.note() (hidden in the chat, after \u200b).
GOAL_NEXT = "Continue working toward the goal."
GOAL_NET_WAIT_S = 30                                 # first pause before a goal picks up after an outage (doubles, 5 min max)


class _GoalParent:
    """Who the goal's grader works for when the chat runs an outside agent (Codex, Pi, Hermes): the chat's folder,
    its MCP tools and a model meshpool can call. Stop on the chat stops the check."""
    profile = "code"

    def __init__(self, s):
        self._s = s
        self.root = Path(s.workdir)
        self.id = s.id
        self.mcp = getattr(s, "mcp", None)

    @property
    def _stop(self) -> bool:
        return bool(getattr(self._s, "_stop_req", False))

    def current_model(self) -> str:
        return os.environ.get("MH_MODEL") or ""


def agent_token(agent) -> int:
    f = getattr(agent, "turn_token", None)
    return f() if callable(f) else 0


_NET_RE = re.compile(r"Couldn't reach the model|Can't reach |model service had a problem|model is busy|HTTP 0|HTTP 5\d\d|HTTP 429|"
                     r"rate.?limit|too many requests|(?:code|status)\W{0,3}429\b|overloaded",
                     re.I)                          # an outage or a key whose slots are full: wait it out


def _turn_outcome(evs: list) -> dict:
    """How a turn ENDED, from its events. An error counts only if nothing came after it: a later reply with text,
    a text delta or a tool start/end means the agent recovered (Pi reports an error before its own retry)."""
    err, acted, reply = None, False, ""
    for e in evs:
        t = e.get("type")
        if t == "error":
            err = e
        elif err is not None and (t in ("text_delta", "tool_start", "tool_end")
                                  or (t == "assistant" and (e.get("text") or "").strip())):
            err = None
        if t == "tool_end":
            acted = True
        if t == "assistant":
            reply = e.get("text") or ""
    return {"error": err, "silent": bool(err and err.get("silent")), "interrupted": any(e.get("type") == "interrupted" for e in evs),
            # "resume": False: the service was reached, and only a person can go on (core/nocure.py)
            "net": bool(err and err.get("resume") is not False and _NET_RE.search(err.get("text") or "")), "acted": acted, "reply": reply}
# A turn cut off by a rate limit or an outage (no goal set) in an unattended run (a scheduled task): the chat waits,
# then picks the task up by itself, up to RESUME_TRIES times in a row (30 s, 1, 2, 4, 5 min). Typing a message or
# pressing Stop takes over at once. A chat someone is in stops at the error, which has Try again (audit 0.0.23, N2: the
# "did not answer for 3 min" error was followed by 5 more tries on its own, and the chat stayed busy).
RESUME_NEXT = "Continue where you left off."
_TYPED_RESUME = re.compile(r"(?i)(?:ok(?:ay)?[, ]+)?(?:please\s+)?(?:resume|continue|carry on|go on|keep going|try again|retry)(?:\s+(?:please|pls|where you left off|from where you (?:left off|stopped)))?[.! ]*")
# Says outright that it picks the last request up, whatever the last turn did. A bare "continue" or "try again" counts
# only after a turn that did not finish (an error, a stop, or no reply): after a finished answer it is a new message.
_RESUME_OUTRIGHT = re.compile(r"(?i).*\b(?:resume|where you left off|from where you (?:left off|stopped))\b.*")


def outage_words(text: str) -> str:
    """What kind of outage an error is, in a few plain words, so a refused connection is never called a rate limit."""
    t = str(text or "")
    host = re.search(r"(?:Can't|Couldn't) reach (?:the model endpoint \()?([\w.:-]+[\w])", t)
    where = f" {host.group(1)}" if host and host.group(1) not in ("the", "model") else " the model endpoint"
    if re.search(r"rate.?limit|too many requests|HTTP 429|(?:code|status)\W{0,3}429\b|model is busy|usage limit", t, re.I):
        return "The model is rate limited right now"
    if re.search(r"overloaded|HTTP 5\d\d|model service had a problem|keeps failing", t, re.I):
        return "The model service is having problems right now"
    if re.search(r"refused|ECONNREFUSED", t, re.I):
        return f"Can't reach{where}: the connection was refused"
    if re.search(r"getaddrinfo|Name or service not known|nodename nor servname|ENOTFOUND|could not resolve|DNS", t, re.I):
        return f"Can't reach{where}: its address could not be found"
    if re.search(r"timed? ?out|did not answer for", t, re.I):
        return f"Can't reach{where}: it did not answer in time"
    return f"Can't reach{where}"
RESUME_WAIT_S = 30
RESUME_TRIES = 5
# A chat someone is in resumes by itself after a lost connection only (not a rate limit or a 5xx, which keep Try
# again): the work so far stays in the conversation, and the next turn carries on from it. Short waits first, since
# the connection usually returns in seconds; the call itself already waited up to 3 minutes for it.
RESUME_CONN_TRIES = 20
RESUME_CONN_WAIT_S = 5
_CONN_RE = re.compile(r"HTTP 0|Can't reach |Couldn't reach|connection problem|timed out|urlopen error|did not answer|"
                      r"getaddrinfo|Name or service not known|connection (?:reset|lost)|stream ended|cut off", re.I)

_REPLY = ("assistant", "reply_trim")        # the words of an answer, and the same answer corrected
_KEEP = {"user", "assistant", "reply_trim", "reply_superseded", "reply_continues", "offer", "tool_end", "interrupted", "error", "turn_end", "approval", "approval_done",
         "checkpoint", "status", "plan", "check", "checks_line", "task_receipt", "insight", "review", "retry_ok",
         "review_round", "steps_retried", "goal_check", "goal_rubric", "steps_failed", "files", "job", "changed"}
# A step's files, for "a later step redid it" (Session._mark_retried_steps): names with an extension in its summary.
# The ending is looked for first and the name is read back from it: one pattern for both took minutes on a page with a
# picture inside it (300 KB without a blank), and every other chat stood still meanwhile.
_STEP_FILE = re.compile(r"\.(?:xlsx|xlsm|xls|csv|tsv|docx|doc|pptx|ppt|pdf|md|txt|html?|json|png|jpe?g|svg|py|js|ts)\b", re.I)
_NAME_BACK = re.compile(r"[\w ()+-]*")
_MAKER = re.compile(r"^(?:make_|write|edit|create|apply_patch|office_task|add_slides|convert|save)", re.I)
_SHELL = re.compile(r"bash|shell|exec|command|terminal", re.I)


def _files_named(e: dict) -> set:
    """The file names a step's summary or arguments mention, lower case. "from rooms.xlsx" also gives "rooms.xlsx":
    a name may hold spaces, so every tail of the words before the extension is a candidate."""
    args = e.get("args")
    text = " ".join([str(e.get("summary") or ""), json.dumps(args) if isinstance(args, (dict, list)) else str(args or "")])
    out, last = set(), 0
    for m in _STEP_FILE.finditer(text):
        stem = re.sub(r"^\W+", "", _NAME_BACK.match(text[max(last, m.start() - 255):m.start()][::-1]).group()[::-1])
        if not stem:
            continue
        words, last = (stem + m.group(0)).split(), m.end()
        out.update(" ".join(words[i:]).lower() for i in range(len(words)))
    return out


# Transient "trying again" notices (core.py): tagged retry:true; a retry_ok event follows once the model answers.
_RETRY_RE = re.compile(r"Trying again \(\d+ of \d+\)|^Rate limited by the endpoint|^Trying again without streaming|"
                       r"^The model is busy \(rate limited\)\. |"
                       r"^Usage limit reached")
_RETRY_DONE = ("usage", "model_end", "text_delta", "assistant", "tool_start")
_BUSY = ("working", "waiting")
# Turn state machine (Session._set_state): the only moves a chat's state may make.
_MOVES = {("starting", "idle"), ("starting", "working"), ("idle", "working"), ("working", "waiting"),
          ("waiting", "working"), ("working", "idle"), ("waiting", "idle")}


def _transcript(sid: str) -> dict | None:
    try:
        return SS.TranscriptLog(SESSIONS / sid).read()
    except OSError:
        return None
DELETED: set[str] = set()                            # deleted this run: never reopened, even by a late page poll


def _messages_from_events(events: list) -> list:
    """The conversation (what the user and the agent said) from an ACP thread's saved events, so a chat from an agent
    Meshpool no longer has can go on in Meshpool's own agent with its context."""
    out = []
    for e in events:
        if e.get("type") in ("user", "assistant") and str(e.get("text") or "").strip():
            out.append({"role": e["type"], "content": str(e["text"])})
    return out


def _with_plain(e: dict, root=None, before: bool = False) -> dict:
    """A step event with its plain title for Chat mode (core.plain_step, built on the approval cards' own titles), so the
    page shows "Created open-house.html" and keeps the command itself in the step's details. `before`: the step has not
    run yet (Session.emit), the only time to tell a file it makes from one it changes."""
    if e.get("type") != "tool_start" or "plain" in e:
        return e
    try:
        from meshpool_harness.agent.core import plain_step
        p = plain_step(e.get("name") or "", e.get("summary") or "", bool(e.get("mcp")), root, before)
    except Exception:  # noqa: BLE001 - a title is a help, never a second failure
        p = None
    return dict(e, plain=p) if p else e


def _approval_view(kind, title, detail, clean=None, root=None) -> dict:
    """The plain line and file preview of an approval card (core.approval_view), redacted like the card's detail."""
    try:
        from meshpool_harness.agent.core import approval_view
        v = approval_view(kind, title, detail, root)
        if clean and v.get("file"):
            v["file"] = dict(v["file"], text=clean(v["file"]["text"]))
        return v
    except Exception:  # noqa: BLE001 - the plain view is a help, never a second failure
        return {}


def _redact(text: str) -> str:
    from meshpool_harness.errors import tool_card    # a reopened chat's cards read like the live ones
    from meshpool_harness.redact import redact
    return redact(tool_card(text))


def _own_output(out: str) -> str:
    """What a command printed itself: without the lines its tool puts on top (exec_command's header, the two lines over an
    output that was cut, bash's "[exit 1]")."""
    from meshpool_harness.agent.tui_render import exec_output
    out = re.sub(r"\AWarning: truncated output \(original token count: \d+\)\nTotal output lines: \d+\n", "", exec_output(out))
    return re.sub(r"\A\[exit[^\]\n]*\]\n?", "", out)


_COUNTED = re.compile(r"\b[1-9]\d* (?:failed|failing|passed|passing|errors?)\b|^Ran [1-9]\d* tests?\b", re.M)       # a runner's own result


def _exit_answers(cmd: str, out: str) -> bool:
    """A command that ended with an error code and still did what it was for: a test run that found a failing test, a search
    without a match. A test run counts only when its output shows that tests ran: failed ones by name, or a count. The name
    of the runner proves nothing, it may not be installed ("No module named pytest")."""
    from meshpool_harness.agent import core as C_
    from meshpool_harness.core import tools as T
    m = re.match(r"\[exit (?:code )?(-?\d+)\]", out)
    code = int(m.group(1)) if m else T.exec_exit_code(out)
    if code in (None, 0):
        return False
    own = _own_output(out).replace("(no output)", "")
    if C_._no_match(cmd, code, own):
        return True
    return C_._is_test_cmd(cmd) and bool(T.failed_test_ids(own) or _COUNTED.search(own))


def undo_note(r: dict, replies: int = 1, files: bool = True) -> str:
    """The note the model gets after Undo: which of its replies the user undid and what happened to the files.
    "The user undid your previous reply. These files were restored to how they were before it: Bouquet Price
    List.xlsx." Each file is named by its path in the chat's folder."""
    def names(xs):
        seen = list(dict.fromkeys(x for x in (re.sub(r"^(\./)+", "", str(x).replace("\\", "/").strip()) for x in xs or []) if x))
        return ", ".join(seen[:8]) + (f" and {len(seen) - 8} more" if len(seen) > 8 else "")
    n = max(1, int(replies or 1))
    what, it = ("your previous reply", "it") if n == 1 else (f"your last {n} replies", "them")
    out = [f"The user undid {what}."]
    if not files:
        out.append(f"The files {it} changed were kept as they are now.")
        return " ".join(out)
    lost = dict.fromkeys(r.get("gone") or [])
    restored, deleted, gone, kept = names(r.get("restored")), names(r.get("deleted")), names(lost), names(
        [p for p in r.get("kept") or [] if p not in lost] + list(r.get("outside") or []))
    if restored:
        out.append(f"These files were restored to how they were before {it}: {restored}.")
    if deleted:
        out.append(f"These files {it} made were removed: {deleted}.")
    if kept:
        out.append(f"These files were not put back and are as they are now: {kept}.")
    if gone:
        out.append(f"These files are gone and could not be brought back: {gone}.")
        if at := "; ".join(f"{now} holds the same as {p}" for p, now in list((r.get("moved") or {}).items())[:8]):
            out.append(f"They may only have been renamed or moved: {at}.")
    if not (restored or deleted or kept or gone):
        out.append("No files were changed back.")
    return " ".join(out) + _old_scripts(r)


def _old_scripts(r: dict) -> str:
    """Undo and Try again put a file back, not the script that made it: the model ran it once more for another change, and the
    table the person had thrown out was in the deck again."""
    if not any(str(p).lower().endswith((".pptx", ".xlsx", ".xlsm", ".docx", ".pdf")) for p in r.get("restored") or []):
        return ""
    return (" Scripts you wrote in $TMPDIR were not put back and can still hold what was undone: change the restored file itself, "
            "or bring the script in line with it before you run it again.")


def rewound_note(r: dict) -> str:
    """The note after Try again, Edit or Rewind, for an office file that went back; "" for none."""
    more = _old_scripts(r)
    return undo_note({k: v for k, v in r.items() if k == "restored"}).replace(
        "The user undid your previous reply.", "The user went back to before an earlier reply of yours, which is no longer in this chat.") if more else ""


def add_undo_note(sid: str, note: str) -> None:
    """Keep a note about what was undone for the chat's next message, after one that still waits."""
    if not note:
        return
    try:
        old = str(read_meta(sid).get("undo_note") or "")
        write_meta(sid, undo_note=(old + " " + note).strip() if old else note)
    except Exception as _e:  # noqa: BLE001 - a note never breaks Undo
        swallowed(_e, "ui.agent_api.add_undo_note")


def _undo_reasons(r: dict) -> dict:
    """{path: why Undo left it}, from its notes ("data/a.csv: it changed after ..."). A path may hold a colon itself."""
    out: dict = {}
    for n in map(str, r.get("notes") or []):
        for m in re.finditer(": ", n):
            out.setdefault(n[:m.start()], n[m.end():])
    return out


def undo_words(r: dict) -> dict:
    """{path: the words of the Undo dialog (undo.<this> in ui/strings)} for the files Undo leaves, from the reasons it gives
    (checkpoints.revert_to_before): "stays" for one changed after the reply, and only for that; "lost_..." for one that is
    not there and does not come back."""
    from meshpool_harness import checkpoints as CP
    codes = {CP.CHANGED_AFTER: "", CP.GONE_AFTER: "after", CP.AMBIGUOUS_NOTE: "shared"}
    for mark, code in (("!ignored", "ignored"), ("!link", "link"), ("!big:", "big")):
        codes.update({x: code for x in (CP._why_untracked(mark), CP._why_unsaved(mark), CP._why_unsaved(mark, True))})
    reasons, gone, out = _undo_reasons(r), set(r.get("gone") or []), {}
    for p in r.get("kept") or []:
        code = codes.get(reasons.get(p, CP.CHANGED_AFTER), "other")
        out[p] = ("lost" if p in gone else "stays") + (f"_{code}" if code else "")
    return out


def undo_message(r: dict) -> tuple[str, str]:
    """(the line the chat shows after Undo, the details behind it). The line names the files Undo restored or removed
    and every changed file it could not put back; the folder holding copies of what Undo replaced is only in the
    details (WF-07: a full checkpoints path filled the chat; WF-C: "Files are back to how they were" while a file
    outside the chat's folder still had the agent's change)."""
    def once(xs):
        """Each file once, whatever order it came in: the same path listed twice (a file kept and also reported as
        outside, or a list that repeated itself) is one file ("Not restored: a, b, a, b")."""
        seen, out = set(), []
        for x in xs:
            key = re.sub(r"^(\./)+", "", str(x).replace("\\", "/").strip())
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out

    def named(x):
        """A file as people read it: its name, and the folder it is in when it is not at the top ("a.xlsx (in Prices)")."""
        name = Path(x).name or x
        folder = str(Path(x).parent).replace("\\", "/")
        return name if folder in ("", ".") else f"{name} (in {folder})"

    def names(xs, n=4):
        xs = [named(x) for x in once(xs)]
        return ", ".join(xs[:n]) + (f" and {len(xs) - n} more" if len(xs) > n else "")

    def count(xs, word):
        n = len(once(xs))
        return f"{word} {n} file{'' if n == 1 else 's'} ({names(xs)})"
    restored, deleted, kept, outside = (once(r.get(k) or []) for k in ("restored", "deleted", "kept", "outside"))
    done = [s for s in (count(restored, "Restored") if restored else "",
                        count(deleted, "removed" if restored else "Removed") if deleted else "") if s]
    if not done and r.get("conversation") is False and not kept and not outside:
        # OM-08: nothing left the conversation and no file changed: "Undone." said something happened that did not
        return "Nothing to undo: that turn changed no files and is no longer in the conversation.", ""
    from meshpool_harness.checkpoints import CHANGED_AFTER
    notes = [str(n) for n in r.get("notes") or []]
    reasons = _undo_reasons(r)
    why = {p: reasons.get(p, "") for p in kept}
    # Maya's Flowers: "No files in this chat's folder had changed. Not restored: Bouquet Price List.xlsx" said two
    # things that cannot both be true. A file the turn changed but Undo kept is named as kept, never as unchanged.
    if done:
        msg = "Undone. " + " and ".join(done) + "."
    elif kept or outside:
        msg = "Undone. No files were put back."
    else:
        msg = "Undone. No files in this chat's folder had changed."
    opened = once(r.get("open") or [])
    if opened:
        msg += (f" {names(opened)} {'looks' if len(opened) == 1 else 'look'} open in another program: close {'it' if len(opened) == 1 else 'them'} "
                "there without saving, or the next save brings the undone change back.")
    gone = set(once(r.get("gone") or []))
    lost, kept = [p for p in kept if p in gone], [p for p in kept if p not in gone]      # not there any more: "kept as it is" is not true of them
    if lost:
        same = {why[p].split(", so ")[0] for p in lost}
        msg += f" Not brought back: {names(lost)}" + (f", because {same.pop()}." if len(same) == 1 and "" not in same
                                                      else " (see details for why).")
        msg += "".join(f" {named(now)} holds the same as {named(p)}." for p, now in list((r.get("moved") or {}).items())[:4])
    if kept:
        one = len(kept) == 1
        if all(not why[p] or why[p] == CHANGED_AFTER for p in kept):
            msg += (f" Kept as {'it is' if one else 'they are'}: {names(kept)}, because {'it' if one else 'they'} "
                    "changed after the agent's edit.")
        else:
            msg += f" Kept as {'it is' if one else 'they are'}: {names(kept)} (see details for why)."
    if outside:
        msg += f" Not restored, because Undo only covers this chat's folder: {names(outside)}."
    gone_c, kept_c = r.get("commits_undone") or [], r.get("commits_kept") or []
    if gone_c:                               # the commit the undone reply made is taken back too (first-hour run)
        msg += (f" Took back the commit it made ({gone_c[0]})." if len(gone_c) == 1 else
                f" Took back the {len(gone_c)} commits it made.")
    elif kept_c:
        msg += (f" The commit it made ({kept_c[0]}) stays in the history" if len(kept_c) == 1 else
                f" The {len(kept_c)} commits it made stay in the history") + \
            (f", because {r.get('commits_why')}." if r.get("commits_why") else ".")
    det = list(notes)                        # why each file was kept: changed later, never stored, a link...
    if len(gone_c) > 1:
        det.append("Commits taken back: " + "; ".join(gone_c))
    det += [f"{p}: {CHANGED_AFTER}" for p in kept if not why[p]]
    if outside:
        det.append("Changed outside this chat's folder, not restored: " + ", ".join(Path(x).name or x for x in once(outside)))
    if r.get("backup"):                      # the folder of saved copies is not shown: nothing technical in the details
        det.append("meshpool kept a copy of what Undo replaced, in case you change your mind.")
    return msg, "\n".join(det)


def events_from_messages(messages: list) -> list:
    """Rebuild a transcript from saved messages (for sessions reopened after the app restarted)."""
    from meshpool_harness.agent import sendback as SB
    evs, outputs, first = [], {m.get("tool_call_id"): m.get("content", "") for m in messages if m.get("role") == "tool"}, ""
    for m in messages:
        r = m.get("role")
        if r == "user":
            c = m.get("content", "")
            if isinstance(c, list):
                c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
            if SB.is_note(c):                         # meshpool's own note to the model: never the user's words
                if evs and evs[-1]["type"] == "assistant":
                    how = SB.kind(c)
                    first = evs[-1]["text"] if how == "goes_on" else ""
                    evs.append({"type": "reply_continues"} if first else {"type": "reply_superseded", "kind": how})
                continue
            first = ""
            evs.append({"type": "user", "text": str(c).split("\n\n\u200b")[0]})
        elif r == "assistant":
            if m.get("content") and m["content"] != "(no reply)":
                evs.append({"type": "assistant", "text": SB.glue(first, m["content"]), "streamed": False,
                            **({"has_tools": True} if m.get("tool_calls") else {}), **({"whole": True} if first else {}),
                            **({"partial": True} if SB.CUT_OFF.search(m["content"]) else {})})
                first = ""
            for c in m.get("tool_calls") or []:
                f = c.get("function") or {}
                try:
                    from meshpool_harness.agent.core import _summary
                    summ = _summary(f.get("name", ""), json.loads(f.get("arguments") or "{}"))
                except ValueError:
                    summ = ""
                out = outputs.get(c.get("id"), "")
                if f.get("name") == "ask_user":           # a question card, answered, as it looked at the time
                    evs += _replay_question(c.get("id"), f.get("arguments"), out)
                    continue
                evs.append({"type": "tool_start", "id": c.get("id"), "name": f.get("name", ""), "summary": summ,
                            "mcp": f.get("name", "").startswith("mcp__"), "diff": ""})
                evs.append({"type": "tool_end", "id": c.get("id"), "name": f.get("name", ""),
                            "ok": not out.startswith(("ERROR", "The user denied")),
                            "denied": out.startswith("The user denied"), "output": _redact(out[:6000])})
    for i, e in enumerate(evs):
        e["i"] = i
    return evs


def _replay_question(cid, raw_args, out: str) -> list:
    from meshpool_harness.agent import ask as ASK
    try:
        args = json.loads(raw_args or "{}") if isinstance(raw_args, str) else dict(raw_args or {})
        qs = ASK.normalize(args)
    except Exception:  # noqa: BLE001  a malformed call was answered with an error; show nothing for it
        return []
    if not out or out.startswith("ERROR"):
        return []
    stopped = out.startswith("Not run")
    return [{"type": "question", "id": cid, "questions": qs, "timeout_s": 0},
            {"type": "question_done", "id": cid, "source": "stopped" if stopped else "replay", "answers": [],
             "text": "Stopped before you answered." if stopped else ASK.replay_text(out)}]


MODES = ("ask", "edits", "auto", "skip", "bypass")


def _meta_path(sid: str) -> Path:
    return SESSIONS / sid / "meta.json"


_METAS: dict = {}                   # meta.json path -> (mtime, size, meta): the sidebar lists every chat every few s


def _plain_id(sid) -> bool:
    """A chat id is one folder name (the routes take [\\w-]+): "", ".." or a path would reach outside the chats folder."""
    return isinstance(sid, str) and bool(re.fullmatch(r"[\w-]+", sid))


def read_meta(sid: str) -> dict:
    if not _plain_id(sid):
        return {}
    p = _meta_path(sid)
    try:
        st = p.stat()
        hit = _METAS.get(sid)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return dict(hit[2])
        m = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(m, dict):                    # damaged: read as none, not an error in every list of the chats
            return {}
        _METAS[sid] = (st.st_mtime_ns, st.st_size, m)
        return dict(m)
    except (OSError, ValueError):
        return {}


_META_LOCK = threading.RLock()      # read-modify-write of meta.json: turn, post-turn and request threads all write it


def write_meta(sid: str, **kw) -> dict:
    if not _plain_id(sid):
        return {}
    s = LIVE.get(sid)
    if s is None and not (SESSIONS / sid).is_dir():
        return {}                                     # deleted thread: do not recreate its folder
    with _META_LOCK:
        m = read_meta(sid)
        m.update({k: v for k, v in kw.items() if v is not None})
        _meta_path(sid).parent.mkdir(parents=True, exist_ok=True)
        tmp = _meta_path(sid).with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(m), encoding="utf-8")
        C.replace_file(tmp, _meta_path(sid))
        _METAS.pop(sid, None)
        _TIED[0] += bool({"forked_from", "uploads_of"} & kw.keys())
        list_dirty()
        return m


def _image_text(images: list) -> str:
    """OCR of attached images, added to the message so every model (with or without vision) gets their text."""
    try:
        import base64
        from meshpool_harness import ocr
        if not ocr.available():
            return ""
        out, some = [], images[:6]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=ocr.slots()) as pool:          # side by side, as the pages of a scanned PDF are
            read = list(pool.map(lambda im: ocr.read_image(base64.b64decode(im.get("data", ""))), some))
        for im, r in zip(some, read):
            if r["text"].strip():
                out.append(f"[Text in the attached image {im.get('name', 'image')} (OCR)]\n{r['text'][:4000]}")
        return ("\n\n\u200b" + "\n\n".join(out)) if out else ""
    except Exception:  # noqa: BLE001  OCR is a helper; the image still goes to the model
        return ""


_FILLER = re.compile(r"^(?:please|pls|can you|could you|would you|i want you to|i need you to|i'd like you to)\s+",
                     re.I)


_FILEISH = re.compile(r"\.[A-Za-z0-9]{1,5}$")


def _path_name(tok: str) -> str:
    """The file (or last folder) name of a path token, for a title: "/home/dan/Reports/q3.pdf" -> "q3.pdf"."""
    parts = [x for x in re.split(r"[/\\]+", tok) if x and not re.fullmatch(r"[A-Za-z]:|~|\.{1,2}", x)]
    return parts[-1] if parts else tok


def _paths_to_names(t: str) -> str:
    """Paths in t replaced by their file names, whole: quoted ones (which may hold spaces) and bare tokens that start
    at a root (/, ~/, ./, C:\\) with two or more parts, or that end in a file name. A single "/word" stays: it is a
    command, removed later."""
    t = re.sub(r"[\"'`]([^\"'`]*[/\\][^\"'`]*)[\"'`]", lambda m: _path_name(m.group(1)), t)

    def one(m):
        tok, tail = re.match(r"(.*?)([.,;:!?)\]]*)$", m.group(0)).groups()
        rooted = re.match(r"(?:~|\.{1,2}|[A-Za-z]:)?[/\\]", tok)
        several = len([x for x in re.split(r"[/\\]+", tok) if x]) >= 2
        if _FILEISH.search(tok) or (rooted and (several or tok[:1] not in "/\\")):
            return _path_name(tok) + tail
        return m.group(0)
    return re.sub(r"(?<!\S)[^\s]*[/\\][^\s]*", one, t)


_SKILL = re.compile(r"(?<!\S)[$/][\w-]+(?![\w/\\.-])")             # "$deck" or "/deck": a skill or a command
_DELIVERABLE = (".pptx", ".xlsx", ".docx", ".pdf", ".html", ".csv", ".md")


def deliverable_title(path: str) -> str:
    """A file's name as a chat title: "Ridgeway_PdM_Client_Deck.pptx" reads "Ridgeway PdM Client Deck"."""
    stem = Path(str(path).replace("\\", "/")).stem
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", stem)).strip()[:80]


_KIND = {".pptx": "deck", ".docx": "document", ".xlsx": "workbook", ".pdf": "PDF", ".html": "page", ".csv": "data",
         ".md": "notes"}


def _file_title(path: str) -> str:
    """deliverable_title without the mark a second copy gets: "Client deck (2).pptx" reads "Client deck"."""
    return re.sub(r"\s*\((?:updated|edited|copy|\d+)\)$", "", deliverable_title(path), flags=re.I)


def work_title(paths: list, ask: str = "", shown: str | None = None) -> str:
    """A chat title from the files it made, oldest first, or "" when no name says more than the ask (chat_titles.says_more;
    ask: the whole request, shown: the title it gives the chat). One file: its name ("Ridgeway PdM Client Deck"). Several
    that share their first words: those words and what each one is ("Ridgeway PdM: deck and memo"). Several that share
    nothing: the newest one's name, only when the ask names no subject, and then only of the kind it names
    (chat_titles.files_for). A name that says nothing ("d", "index", "output", "deck") is never used."""
    for_all = CT.clear_ask(ask, ask if shown is None else shown)
    if CT.asks_for_a_kind(ask) and (mine := [p for p in CT.files_for(paths, ask)[0] if CT.about_ask(_file_title(p))]):
        paths, ask, shown, for_all = mine, "", None, False            # "Make a pitch deck": the deck says whose it is
    elif not CT.about_ask(ask):
        paths, for_all = CT.files_for(paths, ask)
    names: list[tuple[str, str]] = []
    for p in paths:
        t = _file_title(p)
        if str(p).lower().endswith(_DELIVERABLE) and CT.names_something(t) and t.lower() not in [n.lower() for n, _ in names]:
            names.append((t, Path(str(p)).suffix.lower()))
    words = [n.split() for n, _ in names]
    common = []
    for ws in zip(*words):
        if len({w.lower() for w in ws}) != 1:
            break
        common.append(ws[0])
    together = len(names) > 1 and CT.says_more(" ".join(common), ask, shown)
    if for_all:
        # one of several files says what that file is, not what the chat is about: the name must hold for all of them
        if len({_file_title(p).lower() for p in paths}) > len(names) or (len(names) > 1 and not together):
            return ""
    if not together:
        return next((n for n, _ in reversed(names) if CT.says_more(n, ask, shown)), "")
    kinds = []
    for ws, (_, ext) in zip(words, names):
        rest = ws[len(common):]
        k = rest[-1] if rest else _KIND.get(ext, "file")
        k = k if k.isupper() and len(k) > 1 else k.lower()
        if k not in kinds:
            kinds.append(k)
    kinds = kinds[:3]
    tail = kinds[0] if len(kinds) == 1 else ", ".join(kinds[:-1]) + " and " + kinds[-1]
    return (" ".join(common) + ": " + tail)[:80]


def _apps_own(text) -> bool:
    """A follow-up the app itself sends to the agent (save the file, fill the DCF's open points). GO_ON: chats saved up to
    0.0.53, where Bypass permissions answered a question for the person."""
    from meshpool_harness import dcf_net as NET
    from meshpool_harness import file_net as FN
    return str(text or "").strip().startswith((FN.WRITE_NEXT[:40], FN.GO_ON, NET.FILL_TAG, JOB.TAG))


def _carries_on(text: str) -> bool:
    """A message that only goes on with the one before it: "Continue where you left off." (Try again, a resume), the
    goal's next step, meshpool's own follow-ups (file_net, dcf_net), or a typed "resume" or "go on" (0.0.36 DCF: "resume"
    lost the DCF note and the net)."""
    t = str(text or "").strip()
    return (t in (RESUME_NEXT, GOAL_NEXT) or bool(_TYPED_RESUME.fullmatch(t))
            or _apps_own(t))


def retitle_from_work(sid: str, root: Path, made: list, reset: bool = False, asked: str = "",
                      opened: str = "") -> str:
    """Title a chat after the work: once a turn makes a file whose name says more than the request (`asked`), the
    chat takes that name: "Go ahead" becomes "Ridgeway PdM Client Deck", and "Build me a calculator app" is never
    "index" or "User guide". Never over a name the user gave (rename). Returns the new title, or "" when nothing
    changed. A title an older version took from a file with no real name goes back to the first message, and so does, on
    `reset` (after Undo), any title whose file is gone. A chat that opened with only a hello (`opened`) is named from the
    request that came after it: "Build me a calculator app", not "Hi"."""
    try:
        meta = read_meta(sid)
        if meta.get("renamed") or (meta.get("title") and not meta.get("auto_title")):
            return ""
        files = []
        for o in made or []:
            p = str(o.get("path") or "")
            try:
                files.append(((root / p).stat().st_mtime, p))
            except OSError:
                continue
        files = [p for _, p in sorted(files)]
        from meshpool_harness.office_intent import lacks_workbook
        typed = CT.panel_ask(asked)[1]                 # never the block the Office panel puts before the words
        if lacks_workbook(typed, [p for p in files if p.lower().endswith(_DELIVERABLE)]):
            files = []                                 # a DCF ask that made only a memo: the memo does not name the chat
        rt = meta.get("reply_title") or ""             # the title the first reply gave (_title_after_reply)
        ask = _SKILL.sub("", _paths_to_names(CT.request_text(typed)))
        shown = nice_title(typed)
        shown = "" if shown == "New chat" else CT.request_text(shown, attached="Attached files (in " in typed)
        title = work_title(files, ask, shown)
        now = str(meta.get("title") or "")
        back, later = rt, opened and opened != asked and not thin_message(asked)
        if later and (CT.about_ask(ask) or not rt):
            back = nice_title(typed)                   # what the chat is called when no file names it
        if title and title != now:
            write_meta(sid, title=title, auto_title=True)
            return title
        stem = now.split(": ")[0].lower()              # "Ridgeway PdM: deck and memo" is named by both files
        gone = reset and not any(_file_title(p).lower().startswith(stem) for p in files)
        if title or now == back:
            return ""
        if not now or meta.get("auto_title") and (gone or now == rt or not CT.about_something(now)):
            # Maya, round 4: after Undo the chat was back on the invoice question but still read "Bouquet price list"
            write_meta(sid, title=back, auto_title=bool(back))     # "": the view shows the first message again
            return back if back != rt else ""
    except Exception as _e:  # noqa: BLE001 - a title is never worth breaking the turn
        swallowed(_e, "ui.agent_api.retitle_from_work")
    return ""


def nice_title(text: str) -> str:
    """A short thread title from the first message: the first sentence, without greetings, skill names or the hidden
    notes meshpool adds, capitalised and cut at a word under 48 characters. A path is never cut: it becomes its file
    name, and a link becomes its site ("Download the logo from acme.com and save it")."""
    t = str(text or "").split("\n\n\u200b")[0].replace("\u200b", "").strip()   # notes start with this separator
    files = MF.names(t)
    if files:                                          # the files sent with it are not the person's words
        t = MF.without_note(t).strip()
        if not t:                                      # sent without a word: the chat is about the files
            return files[0] + (f" (+{len(files) - 1})" if len(files) > 1 else "")
    if not t or t in ("New thread", "New chat", "Session"):
        return "New chat" if t in ("", "New thread") else t
    lines = CT.ask_lines(t)
    t = lines[0] if lines else ""
    g = CT.GREETING.match(t)
    if g and g.end() == len(t) and len(lines) > 1:        # "Hi!" on a line of its own, the request below it
        t = lines[1]
    elif g and len(t[g.end():].split()) >= 2:              # "Hi! The file ..." -> "The file ..."
        t = t[g.end():]
    t = _paths_to_names(t)
    t = _SKILL.sub("", t)
    t = re.split(r"(?<=[.!?])\s", t)[0].strip(" .!?:;,-")
    full = t
    for _ in range(3):
        t = _FILLER.sub("", t).strip()
    if len(t.split()) < 2:                     # "hi there" stays "Hi there", not "There"
        t = full
    t = re.sub(r"\s+", " ", t)
    if not t:
        return "New chat"
    if len(t) > 48:
        words, cut = t.split(" "), ""
        for w in words:
            if len(cut) + len(w) + bool(cut) > 48:
                break
            cut += " " * bool(cut) + w
        if len(cut) <= 20:                             # one long word after a short start
            w = words[len(cut.split(" ")) if cut else 0]
            cut = (cut + " " + w).strip() if _FILEISH.search(w.rstrip(".,;:!?")) and len(cut) + len(w) < 72 \
                else t[:48]                            # a file name is kept whole
        t = cut.rstrip(" ,;:") + ("…" if cut != t else "")
    return t[0].upper() + t[1:]


_WORD = re.compile(r"[^\W_]+")
# How a reply often opens before it says anything: "Sure!", "Of course,", "Here's", "Got it."
_REPLY_OPENER = re.compile(r"^(?:sure(?: thing)?|of course|okay|ok|got it|certainly|absolutely|great|no problem|alright|"
                           r"all right|yes|done|thanks|thank you|happy to help|here(?:['’]s| is| are)|below is|"
                           r"(?:hi|hello|hey)(?: there)?)\b[\s,.!:;-]*", re.I)


def thin_message(text: str) -> bool:
    """A first message too short to name a chat ("Ok", "hi", "yes please"), or only a link: fewer than three words once
    greetings and skill names are out."""
    t = nice_title(text)
    return t == "New chat" or CT.only_links(t) or len(_WORD.findall(t)) < 3


def reply_title(first: str, reply: str) -> str:
    """The chat's title once its first reply is in (CXO U-H4). A first message that says what the chat is about keeps
    its title (returns ""). A thin one ("Ok") is named from the reply: its first heading, else its first sentence that
    is not a question or a greeting, without "Sure, here is". "" when the reply has no such line either."""
    if not thin_message(first):
        return ""
    text = re.sub(r"```.*?```", " ", str(reply or ""), flags=re.S)
    head = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", text, re.M)
    cands = [head.group(1)] if head else []
    for para in [p for p in re.split(r"\n\s*\n", text) if p.strip()][:3]:
        line = re.sub(r"^\s*(?:[-*+>]|\d+[.)])\s+", "", para.strip().splitlines()[0])
        cands += re.split(r"(?<=[.!?])\s+", line)[:4]
    for c in cands:
        c = re.sub(r"[*_`]+|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", c).strip()
        if not c or c.rstrip().endswith("?"):
            continue
        for _ in range(3):
            c = _REPLY_OPENER.sub("", c, count=1).strip()
        t = nice_title(c) if c else ""
        if t and t != "New chat" and len(_WORD.findall(t)) >= 2:
            return t
    return ""


def dedupe_titles(rows: list) -> list:
    """Chats with the same title read "Ok", "Ok (2)", "Ok (3)" in the list, oldest first, so Recents never shows two
    rows that look the same (CXO U-H4). A name the user gave is left as it is, and counts as taken: no other chat is
    shown with it. QA report: titles collided with unstable suffixes (the number of a chat changed between lists, and
    a made-up "Ok (2)" could match a chat really called that). The number follows creation time and id only, and a
    shown title is never one another row already has."""
    taken = {str(r.get("title") or "").strip().lower() for r in rows if r.get("title")}
    seen: dict[str, list] = {}
    for r in rows:
        if r.get("title"):
            seen.setdefault(str(r["title"]).strip().lower(), []).append(r)
    for group in seen.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: (not r.get("renamed"), float(r.get("created") or 0), str(r.get("id"))))
        n = 1
        for r in group[1:]:
            if r.get("renamed"):
                continue                                 # the user's own name stays, even if another has it
            base = str(r["title"])
            while True:
                n += 1
                cand = f"{base} ({n})"
                if cand.lower() not in taken:
                    break
            taken.add(cand.lower())
            r["title"] = cand
    return rows


# Chats running a turn, by folder. Undo compares the folder before and after a turn, so it cannot tell this chat's
# changes from another chat's (or an edit the user saved) made at the same time; such a turn is marked shared and
# Undo refuses it rather than delete someone else's work.
_ACTIVE: dict[str, set] = {}
_ACTIVE_LOCK = threading.Lock()


def mark_shared(root: str):
    """Someone else (the user's editor) changed files under `root`: every turn running there is shared."""
    r = str(Path(root).resolve()) if root else ""
    with _ACTIVE_LOCK:
        for o in _ACTIVE.get(r, ()):
            o._turn_shared = True


def _last_reply(agent) -> str:
    """The agent's last answer as text, for the learning loop's context ("" when the harness does not expose it)."""
    try:
        for m in reversed(getattr(agent, "messages", None) or []):
            if isinstance(m, dict) and m.get("role") == "assistant":
                c = m.get("content")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                if isinstance(c, str) and c.strip():
                    return c[:2000]
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._last_reply")
    return ""

class _Always(set):
    """The "Allow ... in this chat" set of an agent, saved to the chat's meta.json whenever it changes, so the choice
    survives the reaper closing the chat, a restart and a handoff to another agent."""

    def __init__(self, items=(), on_change=None):
        super().__init__(items)
        self._cb = on_change

    def _changed(self):
        cb = getattr(self, "_cb", None)
        if cb:
            try:
                cb(set(self))
            except Exception as _e:  # noqa: BLE001 - failing to save a choice never stops the turn
                swallowed(_e, "ui.agent_api._Always._changed")

    def add(self, x):
        new = x not in self
        super().add(x)
        if new:
            self._changed()

    def update(self, *others):
        n = len(self)
        super().update(*others)
        if len(self) != n:
            self._changed()

    def discard(self, x):
        had = x in self
        super().discard(x)
        if had:
            self._changed()

    def remove(self, x):
        super().remove(x)
        self._changed()

    def clear(self):
        had = bool(self)
        super().clear()
        if had:
            self._changed()


UNATTENDED_NOTE = ("This is an unattended scheduled run, so nothing can be approved. Do what you can without it "
                   "and say in your summary what needed the user.")


class Session:
    scheduled = None           # class default: the scheduled task that started this thread
    incognito = False          # class defaults: tests and old callers build a Session without __init__
    no_internet = False
    auto_resume = True         # wait out an outage and carry on (the terminal's -p turns it off: a script wants the failure)
    listeners = ()             # front ends that watch the events (the terminal): callables taking the stored event
    _saved_mtime = 0.0
    _ck_run, _ck_n, _ck_stop = "", 0, None
    _opened_n = 0              # a chat opened again: how many events it had, until its next turn starts
    _turn_id = 0               # the token of the current turn (see _claim_turn / _end_turn)
    _stop_req = False          # Stop was pressed for the current turn
    _interrupting = None       # the token of the turn a "send now" message is stopping
    _away = False              # an approval card went unanswered: the user is away until they answer or type again
    _after_stop = None         # messages sent once Stop was pressed: they run as their own turn (list, made lazily)
    _retry_open = False        # a retry notice is showing: the next good model event resolves it
    _undo_token = None         # the turn an Undo / Rewind holds: a message sent meanwhile waits in the queue
    _open_deltas = ()          # positions in self.events of the text_delta events of the reply still streaming
    _open_thoughts = ()        # positions in self.events of the streamed reasoning pieces not folded yet (FL-R6a)
    gs = None                  # goal mode: the goal's state (agent/goal.py, sessions/<id>/goal.json), None without one
    goal_checker = None        # tests: fn(session, state, why) -> check result, in place of the gates and the grader
    goal_drafter = None        # tests: fn(session, state) -> criteria, in place of grader.draft_rubric
    _goal_turn = None          # the running turn carries the goal (None: not known, an older caller)

    def __init__(self, workdir: str | None = None, resume_id: str | None = None, mode: str | None = None,
                 harness: str | None = None, kind: str = "code", model: str | None = None, plan: bool = False,
                 no_mcp: bool = False, no_internet: bool = False):
        self.events: list[dict] = []
        self.listeners: list = []
        from meshpool_harness import telemetry as _TM
        _tl = _TM.listener(self)                  # G-16: spans and metrics, only with MH_OTEL=1 and an endpoint
        if _tl:
            self.listeners.append(_tl)
        self.epoch = int(time.time() * 1000)      # a resumed thread is a new event list: pages reset on change
        self.plan = bool(plan)
        self.effort = ""                        # /effort: this chat's reasoning effort ("" = the setting)
        self.goal, self._goal_idle, self._goal_net = "", 0, 0   # /goal: goal mode, see agent/goal.py and set_goal
        self.cp = None
        self.lock = threading.RLock()          # re-entrant: a steer taken under it emits an event
        self.changed = threading.Condition(self.lock)    # notified by emit(): event streams wait on it, not sleep
        self.state = "starting"
        self.queue: list = []                       # messages sent while a harness without mid-turn input works
        # Instructions and memory go with the first message. Kept in the chat's meta, so a restart or an idle close
        # before that message does not lose them (M20-06); a chat saved before this was kept has them already.
        self.ctx_pending = bool(read_meta(resume_id).get("ctx_pending")) if resume_id else True
        self.incognito = bool(resume_id and read_meta(resume_id).get("incognito"))   # no memory, learning or insights
        # "No internet for this chat" (offline.py): no web tools and no online apps; a chat keeps it across restarts
        self.no_internet = bool(no_internet or (resume_id and read_meta(resume_id).get("no_internet")))
        self.scheduled: dict | None = None           # the scheduled task that started this thread
        self.pendings: dict = {}                     # open approvals by id: harnesses may ask several at once
        self.mcp = None
        self._mcp_ready = threading.Event()          # set once _start_mcp has finished (connected or not)
        self.agent = None
        self.touched = time.time()                   # last view, send or event: idle threads are closed (_reap)
        mode = C.normalize_mode(mode, None)
        if mode not in MODES and resume_id:
            mode = read_meta(resume_id).get("mode")      # a chat keeps its own mode across restarts
        self.mode = C.normalize_mode(mode, None) or C.permission_mode()
        self._n = 0
        kw = dict(emit=self.emit, approve=self.approve, mode=self.mode)
        legacy = False
        if resume_id:
            data = _saved(resume_id)
            if not data:
                raise KeyError(resume_id)
            if data.get("workdir") and not Path(data["workdir"]).is_dir():
                raise ProjectMissing(data["workdir"])
            old = data.get("harness") or "meshpool-code"
            # A chat from an agent Meshpool no longer has (HR.LEGACY) continues in the built-in agent it maps to.
            legacy = HR.retired(old) in ("meshpool-code", "meshpool-work") and "messages" not in data
            self.harness = HR.get(old, None if legacy else (read_meta(resume_id).get("model") or None))
            self.kind = data.get("kind") or self.harness.get("mode", "code")
            if legacy:
                a = Agent(data["workdir"], session_id=resume_id,
                          profile="work" if self.harness["id"] == "meshpool-work" else "code", **kw)
                a.messages = [a.messages[0]] + _messages_from_events(data.get("events") or [])
                a.title = data.get("title", "")
                a.created = data.get("created", a.created)
                self.agent = a
                with self.lock:
                    self.events = [{k: v for k, v in e.items() if k != "i"} for e in data.get("events") or []]
                    self.events = [dict(e, i=i) for i, e in enumerate(self.events)]
            elif self.harness["type"] in ("acp", "pi"):
                cls = PiAgent if self.harness["type"] == "pi" else ACPAgent
                self.agent = cls.resume(data, self.harness, **kw)
                with self.lock:
                    self.events = [dict(e, i=i) for i, e in enumerate(self.agent.events)]
            else:
                a = Agent.resume(data["workdir"], resume_id, **kw)
                if not a:
                    raise KeyError(resume_id)
                self.agent = a
                with self.lock:
                    self.events = events_from_messages(a.messages[1:])
        else:
            if not workdir or not Path(workdir).expanduser().is_dir():
                raise ValueError(f"Project folder not found: {workdir or '(empty)'}")
            hid = harness or HR.default_for(kind)
            if hid == "meshpool-auto":                     # Auto picks per task; without one, use the mode default
                hid = "meshpool-code" if kind == "code" else "meshpool-work"
            self.harness = HR.get(hid, model)               # credentials from the provider of the thread's model
            if not self.harness.get("ready", True):        # nothing to run on under the chosen provider
                raise ValueError(f"{self.harness['name']} cannot run yet. {self.harness.get('setup') or ''}".strip())
            self.kind = kind if kind in HR.MODES else self.harness.get("mode", "code")
            if self.harness["type"] in ("acp", "pi"):
                from meshpool_harness import offline as OFF
                if self.internet_off():                    # an agent meshpool does not run cannot be kept offline
                    raise ValueError(OFF.harness_refusal(self.harness))
                if self.harness.get("unsupported"):        # Claude Code, or the app's own npx/uvx is missing
                    raise ValueError(self.harness["unsupported"])
                if not self.harness.get("available"):
                    raise ValueError(f"{self.harness['name']} is not installed on this computer. "
                                     + (self.harness.get("install") or ""))
                cls = PiAgent if self.harness["type"] == "pi" else ACPAgent
                self.agent = cls(self.harness, workdir, **kw)
            else:
                self.agent = Agent(workdir, profile="work" if self.harness["id"] == "meshpool-work" else "code", **kw)
            self.agent.save()
        self.id, self.workdir = self.agent.id, str(self.agent.root)
        if not resume_id:
            write_meta(self.id, ctx_pending=True)
        self._bind_always(self.agent)
        self.agent.no_internet = self.no_internet
        if self.harness["type"] not in ("acp", "pi"):
            # ask_user waits for this page's answer; a scheduled run has no one watching, so it takes the defaults
            self.agent.interactive = lambda: not self.scheduled and not getattr(self, "deleted", False)
        if resume_id:
            self.kind = read_meta(self.id).get("kind") or self.kind
            tr = _transcript(self.id)
            if tr and tr.get("events"):
                with self.lock:
                    self.events = [dict(e, i=i) for i, e in enumerate(tr["events"])]
                self._opened_n = len(self.events)        # what was added before that and not read goes along (ui/waiting.unread)
                if tr.get("running"):
                    kept = self._restore_partial()
                    self.emit({"type": "interrupted", "restarted": True, "resend": WAIT.behind(tr["events"], self.attachments_dir()),
                               "text": "meshpool closed while this was running, so it stopped. "
                                       + ("The reply so far is above. " if kept else "")
                                       + "Press Continue to pick it up, or send your message again."})
                    self._persist(running=False)
            try:                                     # an approval, question or step left open when the app closed
                self._close_open_items(turns=bool(tr and tr.get("events")))
                self._box().restore()     # messages it had taken but not started on
            except Exception as _e:  # noqa: BLE001 - never blocks reopening a chat
                swallowed(_e, "ui.agent_api.Session.__init__")
        else:
            write_meta(self.id, kind=self.kind, mode=self.mode)   # Cowork or Code, and its permission mode
        if model:
            self.set_model(model)
        if resume_id:
            meta = read_meta(self.id)
            self.plan = bool(meta.get("plan", self.plan))
            self.effort = str(meta.get("effort") or "")
            self.goal = str(meta.get("goal") or "")
            if meta.get("model") and not getattr(self.agent, "model", None) and not legacy:
                self.set_model(meta["model"])
        if hasattr(self.agent, "plan"):
            self.agent.plan = self.plan
        if self.effort:
            self._apply_effort()
        from meshpool_harness.checkpoints import Checkpoints
        outside = self.harness["type"] in ("acp", "pi")
        self.cp = Checkpoints(self.workdir, SESSIONS / self.id / "checkpoints", mode="scan" if outside else "journal",
                              seq_floor=int(read_meta(self.id).get("turn_seq") or 0))
        if not outside:
            self.agent.checkpoint = self.cp          # the agent books what its own tools wrote (core._run_tool)
            if resume_id:
                self._close_cut_off_turn()
        if self.harness["type"] in ("acp", "pi"):
            self._set_state("idle", expect=("starting",))
        else:
            if legacy:
                self.emit({"type": "status", "text": f"meshpool no longer includes the agent this chat started with. "
                                                     f"It continues in {self.harness['name']}."})
                self.agent.save()
            if no_mcp:                                   # the terminal's --no-mcp: no servers, ready at once
                self.state = "idle"
                self._mcp_ready.set()
            else:
                threading.Thread(target=self._start_mcp, daemon=True).start()
        self._mark_saved()
        if resume_id:
            try:                                     # goal mode: the saved goal, and a countdown when it was working
                self._goal_load()
            except Exception:  # noqa: BLE001 - a damaged goal file never stops a chat from opening
                self.gs = None

    def _mark_saved(self):
        """Remember when session.json was last written by this Session, to notice another front end's writes."""
        try:
            self._saved_mtime = (SESSIONS / self.id / "session.json").stat().st_mtime
        except (OSError, AttributeError):
            pass

    def _close_open_items(self, turns: bool = True):
        """A chat reopened after the app closed: whatever was open then can never be answered or finished. Appends,
        once, what closes it: approval_done / question_done / tool_end for each, and a synthetic turn_end when the
        last user message has no end. Running it again adds nothing. Ids may be ints (old transcripts) or strings."""
        with self.lock:
            evs = list(self.events)
        done = {"approval": set(), "question": set(), "tool": set()}
        for e in evs:
            t = e.get("type")
            if t == "approval_done":
                done["approval"].add(str(e.get("id")))
            elif t == "question_done":
                done["question"].add(str(e.get("id")))
            elif t == "tool_end":
                done["tool"].add(str(e.get("id")))
        out, seen = [], set()
        last_end = max((n for n, e in enumerate(evs) if e.get("type") == "turn_end"), default=-1)
        for n, e in enumerate(evs):
            t, i = e.get("type"), str(e.get("id"))
            if e.get("id") is None or (t, i) in seen:
                continue
            if t == "approval" and i not in done["approval"]:
                out.append({"type": "approval_done", "id": e["id"], "decision": "stopped", "closed": True})
            elif t == "question" and e.get("timeout_s") and i not in done["question"]:
                out.append({"type": "question_done", "id": e["id"], "source": "stopped", "answers": [],
                            "text": "meshpool closed before you answered.", "closed": True})
            elif t == "tool_start" and i not in done["tool"] and n > last_end:   # steps of finished turns stay as they were
                out.append({"type": "tool_end", "id": e["id"], "name": e.get("name", ""), "ok": False,
                            "stopped": True, "output": "Not run: meshpool closed before this step finished."})
            else:
                continue
            seen.add((t, i))
        if turns or any(e.get("type") == "turn_end" for e in evs):
            last = max((n for n, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=None)
            if last is not None and not any(e.get("type") in ("turn_end", "interrupted") for e in evs[last + 1:]):
                out.append({"type": "turn_end", "synthetic": True})
        for ev in out:
            self.emit(ev)
        if out:
            self._persist(running=False)

    def _start_mcp(self):
        try:
            self._start_mcp_servers()
        finally:
            self._mcp_ready.set()

    def _start_mcp_servers(self):
        # Nothing about starting tools reaches the chat (Hamza, 8 Dec 2026): a chat shows what the user asked for. A tool
        # that cannot start goes to the incident log and to Settings, Custom tools; the model is told only when it
        # calls that tool.
        try:
            # Meshpool Work and Meshpool Code get the office server Hermes and Pi get: decks (make_deck), Word
            # documents, workbooks, PDFs, conversions and document reading. Work's own office_task covers slides,
            # sheets and data too. A Code chat in Codex style shows the office tools only once a message asks for an
            # office file (Agent.office_on), so coding chats do not pay for them.
            from meshpool_harness.harnesses.acp import office_extra
            extra = office_extra(self.workdir)
            spec = run_mcp_spec()
            if spec:                                  # meshpool --mcp-config: servers for this terminal run only
                from meshpool_harness.agent.tui import _mcp_for_run
                try:
                    extra = {**(extra or {}), **_mcp_for_run(spec)}
                except ValueError as e:
                    self.emit({"type": "status", "text": f"--mcp-config: {e}"})
            mgr = M.Manager(roots=[self.workdir], extra=extra, chat=self.id)
            mgr.no_internet = self.internet_off       # servers that reach the internet stay unstarted and uncalled
            self._mcp_starting = mgr                  # close() stops a start in flight at once, not after it returns
            try:
                if getattr(self, "_closed", False):
                    return
                self.mcp = mgr.start(timeout=float(os.environ.get("MH_MCP_START_S", "45")))
            finally:
                self._mcp_starting = None
            if getattr(self, "_closed", False):       # the chat was closed while its servers were starting
                self.mcp.close()
                return
            self.agent.mcp = self.mcp
            self.mcp.model = lambda: getattr(self.agent, "model", None) or ""
            self._note_tool_start_failures(self.mcp.status())
            if self.mcp.config_error:
                INC.record("mcp", "config_invalid", "read the tool settings", msg=self.mcp.config_error, recovered=False)
        except Exception as e:
            INC.record("mcp", "start_failed", "start the chat's tools", exc=e, recovered=False)
            if isinstance(e, OSError) and e.errno in (errno.EMFILE, errno.ENFILE):
                self.emit({"type": "error", "text": "This chat could not start its tools: the computer's limit of open "
                                                    "files was reached. Close chats you are not using and try again."})
        self._set_state("idle", expect=("starting",))     # a turn that started meanwhile keeps "working"

    def _note_tool_start_failures(self, rows):
        """Every tool server that did not start becomes one incident (component mcp, code server_failed), never a chat
        line: the request may have nothing to do with it. Settings, Custom tools shows each one's reason."""
        for r in rows or []:
            if r.get("status") == "error" and r.get("name") and not str(r.get("error") or "").startswith("skipped"):
                INC.record("mcp", "server_failed", f"start {r['name']}", msg=f"{r['name']}: "
                           f"{r.get('reason') or M.short_reason(r.get('error'))}", recovered=False)

    # ---- the turn state machine. Every move of self.state goes through _claim_turn / _set_state / _end_turn, under
    # self.lock, tied to the token of the turn it belongs to (self._turn_id).
    def _claim_turn_locked(self):
        if getattr(self, "state", "idle") in _BUSY:
            return None
        with GATE:                                   # an update is being installed: no turn may start (M11-02)
            if QUIESCING[0]:
                raise ValueError(_GATE_MSG)
            self.state = "working"
        self._turn_id += 1
        self._stop_req = False
        self.t_turn = time.time()
        return self._turn_id

    def _claim_turn(self):
        """Idle/starting -> working under the lock: the token of the new turn, or None when a turn already runs."""
        with self.lock:
            return self._claim_turn_locked()

    def _hold_turn(self, busy: str):
        """Claim the turn for an Undo / Rewind, which changes the conversation and the files: no turn may start while
        it runs, and a message sent meanwhile is queued (not added to a turn that is not running) and runs after it.
        Returns the token to pass to _end_turn(token, notice=False) when done; raises ValueError(busy) when busy."""
        with self.lock:
            token = self._claim_turn_locked()
            if token is None:
                raise ValueError(busy)
            self._undo_token = token
            self._turn_open = False                  # no reply runs: _end_turn must not add a turn_end for one
        return token

    def _set_state(self, to: str, token=None, expect=None) -> bool:
        """Move to `to` when allowed. Refused when `token` is not the current turn, when the state is not one of
        `expect`, or when the move is not one of the allowed ones. Returns whether it moved."""
        with self.lock:
            cur = getattr(self, "state", None)
            if token is not None and token != self._turn_id:
                return False
            if expect is not None and cur not in expect:
                return False
            if cur != to and (cur, to) not in _MOVES:
                return False
            self.state = to
            return True

    def _no_dead_links(self, ev: dict) -> dict:
        """A reply that names a file in a folder the app cannot open (a model's own scratch folder: Sara's
        "A copy ... is at /tmp/.../Budget_2026.backup.xlsx") says its name as plain text, not a link that opens on
        "That folder is not one of your projects." (office_guard.unlink_dead_paths). Never raises."""
        try:
            from meshpool_harness import office_guard as OG
            from meshpool_harness.ui import workbench as WB

            def can_open(d):
                WB.check_root(d)
                return True
            text = str(ev.get("text") or "")
            new = OG.unlink_dead_paths(text, str(getattr(self, "workdir", "") or ""), can_open)
            return dict(ev, text=new) if new != text else ev
        except Exception:  # noqa: BLE001
            return ev

    def _corrected(self, ev: dict) -> dict | None:
        """reply_trim: the answer of this turn with a line added or a promise taken out. The saved answer is changed in
        place and the event goes on to the page, so an open chat and a reopened one read the same. The turn's own
        "Checked: ..." line and the independent check's section are shown apart from the answer: they are left out.
        None when there is nothing to change."""
        text, a = str(ev.get("text") or ""), getattr(self, "agent", None)
        from meshpool_harness.replytext import dashless
        for part in ((getattr(a, "last_look", None) or {}).get("line"), (getattr(a, "last_review", None) or {}).get("text")):
            part = dashless(str(part or "")).strip()
            if part and "\n\n" + part in text:
                text = text.replace("\n\n" + part, "", 1)
        text = text.strip()
        if not text:
            return None
        with self.lock:
            for i in range(len(self.events) - 1, -1, -1):
                e = self.events[i]
                if e.get("type") == "user" and not e.get("steer"):
                    break
                if e.get("type") == "assistant" and not e.get("has_tools") and not e.get("look"):
                    if str(e.get("text") or "").strip() == text:
                        return None
                    e["text"] = text
                    return dict(ev, text=text)
        return None

    def _answered_before_added(self) -> bool:
        """A message the user added while it worked was read after the last answer: that answer stands, and the next one
        is about the added message. It does not take the first one's place."""
        with self.lock:
            for e in reversed(self.events):
                t = e.get("type")
                if t == "steer_read":
                    return True
                if t == "user" or (t == "assistant" and not e.get("has_tools")):
                    return False
        return False

    def _first_part(self) -> str:
        """The answer that was cut at the output limit and is being continued now ("": the next text is a new one)."""
        with self.lock:
            goes_on = False
            for e in reversed(self.events):
                t = e.get("type")
                if t == "reply_continues":
                    goes_on = True
                elif t == "user" and not e.get("steer") or t == "assistant" and not goes_on:
                    return ""
                elif t == "assistant":
                    return str(e.get("text") or "")
        return ""

    def _keep_partial(self) -> None:
        """A stop in the middle of an answer: what was written so far is saved as an answer, before the "Stopped" line,
        so it is there when the chat is reopened. text_delta events are never saved."""
        with self.lock:
            now = "".join(str(self.events[p].get("text") or "") for p in (self._open_deltas or ())
                          if 0 <= p < len(self.events) and not self.events[p].get("gone"))
            text = max(now, str(self.__dict__.pop("_held_text", "") or ""), key=len)
        if text.strip():
            self._emit_piece(text.rstrip(), True)

    def _emit_piece(self, text: str, streamed: bool) -> None:
        """An answer that stopped half way. partial: it does not take the place of a finished answer before it."""
        from meshpool_harness.agent import sendback as SB
        first = self._first_part()
        self.emit({"type": "assistant", "text": SB.glue(first, text), "streamed": streamed, "has_tools": False,
                   "partial": True, **({"whole": True} if first else {})})

    def emit(self, ev: dict):
        self._question_state(ev)
        t = ev.get("type")
        if t == "turn_end":
            JOB.ended(self)                          # with no page open the sheet's place in the chat is kept here
            FIG.ended(self)                          # what this turn changed in the figures, under its answer
        if t == "user" and _apps_own(ev.get("text")):
            ev["own"] = True                         # a next step of the app's: the page never shows it as the person's words
        if "down" not in ev:
            self._last_ev_at = time.time()           # what the outside agent's endpoint watch counts quiet from
        if t == "model_wait":                        # a note for the terminal (waiting for the model): not part of the chat,
            for fn in list(self.listeners):          # and it must not reset the page's own quiet timer
                try:
                    fn(ev)
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session.emit")
            return
        if (t == "interrupted" and self._interrupting is not None and self._interrupting == self._turn_id
                and getattr(self, "state", None) in _BUSY):
            self._interrupting = None                # the new message is being answered: do not say "send a message"
            ev = dict(ev, text="Stopped the previous request.")
        elif t == "interrupted" and getattr(self, "_going_on", None) == self._turn_id:
            ev = dict(ev, text=CARRY.GOES_ON)        # Try again: it goes on by itself, nothing to send
        if t == "error" and not ev.get("detail") and (getattr(self, "harness", None) or {}).get("type") in ("acp", "pi"):
            # An outside engine's own error ("unexpected status 404 Not Found: ..., url: http://...") in plain words;
            # its raw text goes in the Details fold (core/errtext.outside).
            from meshpool_harness.core import errtext as ET
            ev = dict(ev, text=HR.hide_keys(ev.get("text") or "", self.harness, getattr(self, "agent", None)))
            plain, raw = ET.outside(ev["text"])
            if raw:
                ev = dict(ev, text=plain, detail=raw)
        if t in _REPLY and ("\u200b" in str(ev.get("text") or "") or "Today is " in str(ev.get("text") or "")):
            from meshpool_harness import assistant as _AS     # U-C4: an echo of the hidden context is never shown
            clean = _AS.strip_hidden(str(ev["text"]))
            if clean != ev["text"]:
                ev = dict(ev, text=clean)
        if t in _REPLY and "eshpool]" in str(ev.get("text") or ""):
            from meshpool_harness import assistant as _AS     # N5: nor a meshpool note the model quoted back
            clean = _AS.strip_notes(str(ev["text"]))
            if clean != ev["text"]:
                ev = dict(ev, text=clean)
        if t in _REPLY and "<" in str(ev.get("text") or ""):
            # tool markup the model wrote as text (Maya, round 3: "<invoke_placeholder> </invoke_placeholder>" three
            # times in a reply, kept in the transcript): never shown, never saved as the reply
            from meshpool_harness.core import textcalls as TC
            clean = TC.display_safe(str(ev["text"]))
            if clean != ev["text"]:
                ev = dict(ev, text=clean)
        if t in _REPLY and "—" in str(ev.get("text") or ""):
            from meshpool_harness import replytext as RT        # no em dashes in what the user reads (phase 2, item 6)
            ev = dict(ev, text=RT.dashless(str(ev["text"])))
        if t in _REPLY and "check" in str(ev.get("text") or "") and getattr(self, "kind", "") != "code":
            from meshpool_harness import replytext as RT
            ev = dict(ev, text=RT.without_check_talk(str(ev["text"])))
        offer = False
        if t in _REPLY and ev.get("text") and self._no_folder_chat():
            from meshpool_harness import nofolder as NF          # "run this in a session that has a shell": a plain
            made = self._turn_made_file()                         # offer and an "Add a folder" button instead,
            offer = NF.wants_folder(ev["text"], made)             # unless this turn made a file
            if offer:
                ev = dict(ev, text=NF.plain(ev["text"], made))
        if t in _REPLY and "/" in str(ev.get("text") or ""):
            ev = self._no_dead_links(ev)
        if t == "reply_trim":                         # the answer as corrected at the end of the turn: not a new bubble
            ev = self._corrected(ev)
            if ev is None:
                return
        if t == "reply_superseded" and self._answered_before_added():
            return
        if t == "tool_start":                        # its words, while the folder is as it was before the step
            ev = _with_plain(ev, getattr(self, "workdir", None), before=True)
        if t == "interrupted":
            self._keep_partial()
        if t == "review" and ev.get("forced") and "ask" not in ev:
            ev = dict(ev, ask=self.__dict__.get("_grade_ask") or 0)      # which answer "Check this" was pressed on
        if t == "turn_end":
            self._deliver_files()                    # the files this turn really made, as cards; claims about missing ones
            self._mark_retried_steps()               # failed steps a later step redid: not problems in the count
        if t == "status" and _RETRY_RE.search(str(ev.get("text") or "")):
            ev = dict(ev, retry=True)                # a transient notice: resolved by retry_ok once the call works
            self._retry_open = True
        elif self._retry_open and t in _RETRY_DONE:
            self._retry_open = False
            self.emit({"type": "retry_ok"})
        if t == "user" and not ev.get("steer") and not ev.get("pre") and self.__dict__.get("_pre_user_i") is not None:
            with self.lock:                          # the message is already on screen (_pre_user): it only gains its place in the history
                i = self.__dict__.pop("_pre_user_i", None)
                if i is not None and i < len(self.events) and self.events[i].get("type") == "user":
                    self.events[i].pop("pre", None)
                    if "mi" in ev:
                        self.events[i]["mi"] = ev["mi"]
                    self.changed.notify_all()
                    after = self.__dict__.pop("_after_user", None)
                    if after:
                        self.emit(after)
                    return
        with self.lock:
            ev = dict(ev, i=len(self.events), t=time.time())
            if t == "user" and ev.get("pre"):
                self._pre_user_i = ev["i"]
            if t == "user" and not ev.get("steer") and (ids := self._box().shown(ev["i"])):
                ev["wid"] = ids                      # the messages that waited for this turn (ui/waiting.py)
            self.events.append(ev)
            if t == "text_delta":
                if not isinstance(self._open_deltas, list):
                    self._open_deltas = []
                self._open_deltas.append(ev["i"])
            elif self._open_deltas and t in ("assistant", "stream_reset", "turn_end"):
                if t == "stream_reset":              # the page keeps the longest try on the screen: so does a stop
                    was = "".join(str(self.events[p].get("text") or "") for p in self._open_deltas
                                  if 0 <= p < len(self.events) and not self.events[p].get("gone"))
                    self._held_text = max(was, str(self.__dict__.get("_held_text") or ""), key=len)
                self._fold_deltas(final=t != "turn_end")
            if t in ("assistant", "user", "turn_end"):
                self.__dict__.pop("_held_text", None)
            if t == "thought" and not ev.get("final"):
                if not isinstance(self._open_thoughts, list):
                    self._open_thoughts = []
                self._open_thoughts.append(ev["i"])
            elif self._open_thoughts and t == "thought":
                self._fold_thoughts()                # the call's saved copy is here: the streamed pieces can go
            elif self._open_thoughts and t == "turn_end":
                self._open_thoughts = []             # no saved copy came (a stop, or a harness that sends none): kept
            self.changed.notify_all()
        self._keep_lease()
        if ev.get("type") == "user" and not ev.get("steer"):
            try:
                from meshpool_harness.core import deliver as _DL
                self._fs_mark = _DL.snapshot(self.workdir)   # what the folder held before this turn: new files are its output
                self._turn_t0 = time.time()                  # files written after this are the turn's own (brand guard)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session.emit")
            self._turn_open = True                   # a turn is running until its turn_end arrives
        elif ev.get("type") == "turn_end":
            self._turn_open = False
        if ev.get("type") in ("user", "turn_end", "interrupted", "error", "approval", "steer_read", "unsteer"):
            self._persist()                          # moments a restart must not lose: write now
        elif ev.get("type") in _KEEP or ev.get("type") == "text_delta":   # a streaming reply: kept as partial.txt
            self._persist_soon()
        if ev.get("save_error"):
            self._save_again_soon()
        for fn in list(self.listeners):                  # outside the lock: a listener may call back into the Session
            try:
                fn(ev)
            except Exception as _e:  # noqa: BLE001 - a front end's drawing never breaks the turn
                swallowed(_e, "ui.agent_api.Session.emit")
        if ev.get("type") == "user" and not ev.get("steer"):
            after = self.__dict__.pop("_after_user", None)
            if after:                                # the fallback line goes under the message it is about
                self.emit(after)
        if offer:                                    # the reply offered a folder: the app shows the button under it
            self.emit({"type": "offer", "action": "add_folder", "label": "Add a folder"})

    def _keep_lease(self) -> None:
        """A run that works, or waits to go on, keeps its scheduled task claimed: another process must not start it too."""
        lease = getattr(self, "_lease", None)
        if lease and time.time() - getattr(self, "_lease_beat", 0) > 60:
            self._lease_beat = time.time()

            def beat(tid=lease[0], tok=lease[1]):
                from meshpool_harness import assistant as AS
                AS.renew(tid, tok)
            threading.Thread(target=beat, daemon=True).start()

    def _box(self) -> WAIT.Box:
        """The messages taken but not yet saved as part of the chat (ui/waiting.py)."""
        with self.lock:
            box = self.__dict__.get("_waiting")
            if box is None:
                box = self._waiting = WAIT.Box(self, SESSIONS / str(getattr(self, "id", "") or "-"))
            return box

    def _pre_user(self, text: str, images: list) -> None:
        """Show the user's own message, with its attachment names, before the slow reading of the images starts. The
        agent's own "user" event later joins this one instead of adding a second (see emit)."""
        self.__dict__.pop("_pre_user_i", None)
        self.emit({"type": "user", "text": text.split("\u200b")[0].strip(),
                   "images": [str(im.get("name") or "image") for im in images if isinstance(im, dict)],
                   "plan": self.plan, "pre": True})

    def _no_folder_chat(self) -> bool:
        """True for a chat that works in its own private folder, not in one the user chose."""
        try:
            from meshpool_harness import project_store as PS
            return bool(getattr(self, "workdir", "")) and PS.is_scratch(self.workdir)
        except Exception:  # noqa: BLE001
            return False

    def _deliver_files(self) -> None:
        """Before a turn ends: check on disk every file this turn's tools said they made. Those that pass are sent
        as one "files" event (the page draws a card for each, in Chat and in Work); a file the reply names as made
        that is nowhere on disk is sent as `missing`, so the page says so under the reply. Never raises."""
        try:
            from meshpool_harness.core import deliver as DL
            with self.lock:
                evs = list(self.events)
            start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
            turn = evs[start:]
            root = Path(self.workdir)
            reply = "\n".join(e.get("text") or "" for e in turn if e.get("type") == "assistant" and not e.get("has_tools"))
            asked = "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "user")
            from meshpool_harness.ui import bundle_whose as BW     # what a colleague saved here meanwhile is not the turn's
            new_here = DL.changed_since(self.__dict__.get("_fs_mark"), root)
            wrote, carded = BW.turns_own(self, turn, new_here, reply)
            seen = DL.paths_in_events(turn, root) + [r for r in new_here if r in carded]
            not_ours = set(new_here) - carded
            also = [] if getattr(self, "kind", "") == "code" else DL.also_named(self.__dict__.get("_fs_mark"), root, reply)
            good, bad = DL.verified(seen + DL.shown(turn, reply, root, asked), root, also=also)   # a deck shown as pictures: the file too
            from meshpool_harness.ui import workbench as _WB
            good = [g for g in good if not (g["inside"] and _WB.is_build_file(g["path"]))]   # an engine's own build files are not output
            good = [g for g in good if not DL._INTERNAL_RX.search(str(g.get("abs") or g["path"]))]   # a long tool result kept on disk
            named = (reply + "\n" + asked).lower()            # a conversion made only to look at it: "check.pdf" had a card
            good = [g for g in good if not (g["inside"] and re.match(r"(?:te?mp|\$\{?TE?MP(?:DIR)?\}?)[/\\]", str(g["path"]), re.I)      # above the memo
                                            and Path(str(g["path"])).name.lower() not in named)]
            good = [g for g in good if not DL.OFFICE_PART_RX.search(str(g["path"]).replace("\\", "/"))]
            DL.mark_new(good, self.__dict__.get("_fs_mark"), self.__dict__.get("_turn_t0"), self.attachments_dir())
            for g in good:                           # a step read it, and somebody else saved it since: not this turn's work
                g["new"] = g["new"] and not (g["inside"] and g["path"] in not_ours)
            if getattr(self, "kind", "") != "code":
                good = DL.without_side_files(good, reply, asked)
                DL.mark_named(good, reply, asked)
            t0 = float(self.__dict__.get("_turn_t0") or 0)
            old = [f for e in evs[:start] if e.get("type") == "files" for f in e.get("files") or []]
            before = {str(f.get("name") or "").lower() for f in old}
            from meshpool_harness import file_net as FN     # the kinds of file this turn was to make: an earlier one is not it
            due = {x for k in (FN.KINDS if asked.startswith(FN.WRITE_NEXT) else FN.wanted(asked)) for x in FN.KINDS[k]}
            past = [f for f in old if f.get("new", True) and Path(str(f.get("name") or "")).suffix.lower() not in due]
            # the files the person attached, in this message or an earlier one, and those a step opened: never "missing"
            given = DL.given_names((e.get("text") for e in evs if e.get("type") == "user"), self.attachments_dir()) - DL.wrote_loose(turn)
            calls = "\n".join(DL.strings(e) for e in turn if e.get("type") == "tool_start")
            bad = DL.still_broken(bad, turn, root, good, reply, asked, t0, given, calls)
            # a scratch copy that is gone is no loss ("I could not find a usable file for: Board update.pdf", 24 December)
            bad = [b for b in bad if not re.search(r"(?:^|[/\\])te?mp[/\\]", os.path.relpath(str(b["path"]), root)
                                                   if os.path.isabs(str(b["path"])) else str(b["path"]), re.I)
                   and not DL._INTERNAL_RX.search(str(b["path"])) and not DL.only_scratch(str(b["path"]), turn, named)]
            told = {Path(str(b["path"])).name.lower() for b in bad}              # each file is named once
            as_left = self.cp.turn_left() if self.__dict__.get("cp") else {}
            missing = [m for m in DL.claims_missing(reply, root, good, asked, t0, before, past, given, calls, as_left) if Path(m).name.lower() not in told]
            if any(e.get("plan") for e in turn if e.get("type") == "user"):
                missing = []                         # a plan names the file it will make
            if getattr(getattr(self, "agent", None), "_folder_gone", False):
                bad = missing = []                   # the folder's drive went away: the reply says it, and nothing is to be made again
            elif self.__dict__.get("cp") and (bad or any(e.get("type") == "interrupted" for e in turn)):
                for rel in [p for p, kept in self.cp.torn() if kept]:       # Undo brings back the one from before: the line says so
                    row = next((b for b in bad if os.path.normpath(root / str(b["path"])) == os.path.normpath(root / rel)), None)
                    if row is None:
                        bad.append(row := {"path": rel, "why": DL.check_file(root / rel)["why"]})
                    row["kept"] = True
            try:                                     # owner, Dec 2026: no firm name or logo the user did not ask for, on
                from engines.forge import brand_guard as _BG     # every deck and Word file, from any agent
                said = "\n".join(str(e.get("text") or "") for e in evs if e.get("type") == "user")
                t0 = self.__dict__.get("_turn_t0")
                mark = self.__dict__.get("_fs_mark") or {}
                keep = None
                for g in good:                   # only files this turn wrote: a deck the user brought keeps its own logo
                    fp = Path(str(g.get("abs") or (root / g["path"])))
                    if t0 is None or not fp.is_file() or fp.stat().st_mtime < t0 - 1:
                        continue
                    cp = self.__dict__.get("cp")
                    if g.get("inside") and (str(g["path"]) not in wrote or cp and (cp.left_so(fp) is False or cp.was_there(fp, unchanged=True))):
                        continue                 # somebody else saved it while the turn ran, or the turn only moved it
                    if g.get("inside") and str(g["path"]) in mark and not _BG.made_by_us(fp):
                        continue                 # the user's own file, edited in place: its firm and logo are theirs
                    if _BG.copied(fp, root, mark) and not _BG.made_by_us(fp):
                        continue                 # a copy of one of theirs
                    if keep is None:             # what the user's own files carry (their template's logo) stays
                        box = self.attachments_dir()       # with the project's own files in it (project_store.chat_files)
                        src = [x for x in (*box.glob("*"), *box.glob("knowledge/*")) if x.is_file()]
                        src += [root / r for r in mark if r.lower().endswith((".pptx", ".docx", ".potx", ".dotx")) and not Path(r).name.startswith("~$")]
                        keep = _BG.marks(src, secs=3)
                    if not keep["all"] or self.__dict__.get("_fs_mark") is None:
                        continue                 # not every file was read: a mark in this one may well be theirs
                    _BG.scrub(str(fp), said, keep=keep)
            except Exception as _e:  # noqa: BLE001 - the guard never breaks a turn
                swallowed(_e, "ui.agent_api.Session._deliver_files.brand_guard")
            from meshpool_harness.agent import make_image as MI
            MI.mark(good, getattr(self, "agent", None))
            from meshpool_harness.ui import bundle_api as BA    # "zip these": the app makes the zip when the model did not
            more = BA.for_event(self, turn, good, missing, bad, sorted(not_ours))
            if good:
                DL.register([g for g in good if not g["inside"]])
            if good or bad or missing or more:         # 300: a folder of 60 letters is one card, and all of it is downloaded
                self.emit({"type": "files", "files": good[:300], "broken": bad[:10], "missing": missing[:10], **more})
        except Exception as _e:  # noqa: BLE001 - a check must never break a turn
            swallowed(_e, "ui.agent_api.Session._deliver_files")

    def _turn_made_file(self) -> bool:
        """True when a step of this turn that writes files (make_*, write, edit, save...) worked."""
        try:
            with self.lock:
                evs = list(self.events)
            start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
            makers = set()
            for e in evs[start:]:
                if e.get("type") == "tool_start" and _MAKER.search(str(e.get("name") or "").split("__")[-1]):
                    makers.add(e.get("id"))
                elif e.get("type") == "tool_end" and e.get("id") in makers and e.get("ok"):
                    return True
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._turn_made_file")
        return False

    def _turn_steps_all_failed(self) -> int:
        """How many steps this turn ran when every one of them failed, else 0. A step the user denied, an ask_user
        card and a step a later one redid ("retried") are not failures (B9, 0.0.21 audit). Nor is anything in a turn the
        person stopped, and a test run or a search whose exit code is the answer worked."""
        with self.lock:
            evs = list(self.events)
        start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
        retried = {i for e in evs[start:] if e.get("type") == "steps_retried" for i in e.get("ids") or []}
        ends = [e for e in evs[start:] if e.get("type") == "tool_end" and e.get("name") != "ask_user"]
        if not ends or any(e.get("ok") or e.get("denied") or e.get("id") in retried for e in ends):
            return 0
        if getattr(self, "_stop_req", False) or any(e.get("type") == "interrupted" for e in evs[start:]):
            return 0
        ran = {e.get("id"): str(e.get("summary") or "") for e in evs[start:] if e.get("type") == "tool_start"}
        return 0 if any(_exit_answers(ran.get(e.get("id"), ""), str(e.get("output") or "")) for e in ends) else len(ends)

    def _unsaved_steps(self) -> list:
        """The ids of this turn's steps that write a file when every one of them failed, nothing in the folder changed and all that
        worked beside them only reads (`ls`): the answer may still say "I have saved the list". [] when anything else may have done
        the work, when it cannot be told, and after a step the person denied or a Stop."""
        cp = self.__dict__.get("cp")
        with self.lock:
            evs = list(self.events)
        evs = evs[max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0):]
        ends = [e for e in evs if e.get("type") == "tool_end" and e.get("name") != "ask_user"]
        if cp is None or getattr(self, "_stop_req", False) or any(e.get("type") == "interrupted" for e in evs) or any(e.get("denied") for e in ends):
            return []
        from meshpool_harness.agent import core as AC
        from meshpool_harness.core import permrules as PR
        from meshpool_harness.ui import bundle_steps as BS
        reads = AC.READ_ONLY - AC.WRITES_FILES - {"save_tool", "get_capability"} | AC.PLAN_MCP
        start, failed = {e.get("id"): e for e in evs if e.get("type") == "tool_start"}, []
        for e in ends:
            st = start.get(e.get("id")) or {}
            name = str(st.get("name") or e.get("name") or "")
            short = name.split("__")[-1]
            ours = name == short or name.startswith("mcp__meshpool_office__")
            if e.get("ok"):
                if not (name in reads or name == short and BS._READERS.search(short) and not _MAKER.search(short)
                        or _SHELL.search(short) and PR.safe_read_chain(str(st.get("summary") or ""), self.workdir)):
                    return []
            elif ours and _MAKER.search(short) and name not in reads and short != "convert_document":   # often only a way to read a file
                failed.append(e.get("id"))
        return failed if failed and cp.turn_written() == [] else []

    def _last_step_error(self, of=None) -> str:
        """The first line the last step of this turn (the last one in `of`) printed itself, without "ERROR:": why it did not work."""
        with self.lock:
            last = next((e for e in reversed(self.events) if e.get("type") == "tool_end" and (of is None or e.get("id") in of)), None) or {}
        text = _own_output(str(last.get("output") or last.get("out") or last.get("text") or ""))
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        if any(x.startswith("Traceback (most") for x in lines):  # Python says what was wrong in its last line
            lines = lines[-1:]
        line = next(iter(lines), "")
        return re.sub(r"^(?:ERROR|Error)\s*:\s*", "", line)[:200]

    def _mark_retried_steps(self):
        """Before a turn_end: the failed steps of this turn that a later step redid (the same file worked on and the
        later step worked) are marked "retried" ({"type": "steps_retried", "ids": [...]}), so the step count does not
        call them problems. Priya: make_spreadsheet failed, ls and two checks then failed on the missing file, a
        script made it and the check passed: "7 steps, 4 had a problem" for a task that worked."""
        try:
            with self.lock:
                evs = list(self.events)
            start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
            steps, order = {}, []
            for e in evs[start:]:
                if e.get("type") == "tool_start" and e.get("id") is not None:
                    steps[e["id"]] = {"name": str(e.get("name") or ""), "about": _files_named(e), "ok": None}
                    order.append(e["id"])
                elif e.get("type") == "tool_end" and e.get("id") in steps:
                    st = steps[e["id"]]
                    st["ok"] = bool(e.get("ok")) or bool(e.get("denied"))
            ids = []
            for k, sid in enumerate(order):
                st = steps[sid]
                if st["ok"] is not False or not st["about"]:
                    continue
                maker = _MAKER.search(st["name"].split("__")[-1]) is not None
                for later in order[k + 1:]:
                    lt = steps[later]
                    if lt["ok"] and st["about"] & lt["about"] and (
                            not maker or _MAKER.search(lt["name"].split("__")[-1]) or _SHELL.search(lt["name"])):
                        ids.append(sid)
                        break
            if ids:
                self.emit({"type": "steps_retried", "ids": ids})
        except Exception as _e:  # noqa: BLE001 - a label never breaks a turn
            swallowed(_e, "ui.agent_api.Session._mark_retried_steps")

    def _fold_deltas(self, final: bool):
        """Under self.lock. A reply streams as many text_delta events (one per token or so); kept for the whole session
        they cost memory and a reload replayed every one. Once the reply is complete they are folded IN PLACE (positions
        never move: event_index, checkpoints' event_index, since= cursors and ev0 slices all stay right):
        `final` (an assistant event carries the whole text, or stream_reset discarded it): each becomes _DELTA_GONE,
        a shared marker the page is never sent. At turn_end without such an event (an outside agent stopped
        mid-reply): each run of consecutive deltas becomes one delta with the run's text, so what the page shows is
        unchanged."""
        idx, self._open_deltas = self._open_deltas, []
        evs = self.events
        idx = [p for p in idx if 0 <= p < len(evs) and evs[p].get("type") == "text_delta" and not evs[p].get("gone")]
        if final:
            for p in idx:
                evs[p] = _DELTA_GONE
            return
        k = 0
        while k < len(idx):
            j = k
            while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
                j += 1
            first = idx[k]
            evs[first] = dict(evs[first], kept=True)     # saved with the chat: there is no other copy of these words
            if first < (self.__dict__.get("_tlog_n") or 0):
                self._tlog_n = None                      # its place is already on disk: write the file again
            if j > k:
                evs[first]["text"] = "".join(str(evs[p].get("text") or "") for p in idx[k:j + 1])
                for p in idx[k + 1:j + 1]:
                    evs[p] = _DELTA_GONE
            k = j + 1

    def _fold_thoughts(self):
        """Under self.lock. FL-R6a: reasoning streams as many thought events (one per token or so), like a reply's
        text. Once the call's saved copy (one thought event, final, with the whole text) has arrived, each streamed
        piece becomes _THOUGHT_GONE, a shared marker the page is never sent and that is never saved. Positions never
        move, so since= cursors and event indexes stay right. The page adds any part it had not seen yet from the
        saved copy (app.js, case "thought")."""
        idx, self._open_thoughts = self._open_thoughts, []
        evs = self.events
        for p in idx:
            if 0 <= p < len(evs) and evs[p].get("type") == "thought" and not evs[p].get("gone") \
                    and not evs[p].get("final"):
                evs[p] = _THOUGHT_GONE

    def _restore_partial(self) -> bool:
        """After a restart mid-reply: the reply as far as it had streamed (partial.txt, written by _persist) goes back
        into the chat and the agent's history, marked as cut off. True when there was one."""
        pf = SESSIONS / str(getattr(self, "id", "")) / "partial.txt"
        try:
            text = pf.read_text(encoding="utf-8", errors="ignore").rstrip() if pf.exists() else ""
            if pf.exists():
                pf.unlink()
        except OSError as e:
            _LOG.warning("partial reply unreadable: %s", e)
            return False
        if not text:
            return False
        kept = text + "\n\n(This reply was cut off when meshpool closed.)"
        msgs = getattr(self.agent, "messages", None)
        said = str((msgs or [None])[-1].get("content") or "") if msgs and isinstance(msgs[-1], dict) else ""
        if isinstance(msgs, list) and not (msgs[-1:] and said.startswith(text[:200])):   # kept by the agent as it closed
            msgs.append({"role": "assistant", "content": kept})
            try:
                self.agent.save()
            except Exception as e:  # noqa: BLE001 - the chat still shows the text
                _LOG.warning("could not save the restored reply: %s", e)
        self._emit_piece(kept, False)
        return True

    def _persist_soon(self):
        """Steps arrive many per second: write the transcript at most once every two seconds instead of on every step."""
        with self.lock:
            if getattr(self, "_flush", None):
                return
            self._flush = threading.Timer(2.0, self._persist)
            self._flush.daemon = True
            self._flush.start()

    def _persist(self, running: bool | None = None):
        """Save what the thread shows (steps, stop notes, approvals), so it looks the same after a restart, and
        whether a turn is still running, so a turn cut off by a restart can say so.

        Never while this thread holds the chat's lock: a save waits for the save before it, which itself needs the
        chat's lock to go on. A message added to a running turn in that moment froze the whole app. Such a save is
        done at once by a thread of its own."""
        with self.lock:
            t, self._flush = getattr(self, "_flush", None), None
        if t:
            t.cancel()
        if getattr(self.lock, "_is_owned", bool)():  # still held, by a caller
            with self.lock:
                self._flush = threading.Timer(0, self._persist, kwargs={"running": running})
                self._flush.daemon = True
                self._flush.start()
            return
        sid = getattr(self, "id", None)
        if not sid or sid in DELETED or getattr(self.agent, "deleted", False) or getattr(self, "_quit_saved", False):
            return
        try:
            d = SESSIONS / sid
            d.mkdir(parents=True, exist_ok=True)
            plock = self.__dict__.get("_plock") or self.__dict__.setdefault("_plock", threading.RLock())
            with plock:                              # the emit thread and the 1 s timer thread must not interleave
                log = self.__dict__.get("_tlog")
                if log is None or log.dir != d:
                    log = self._tlog = SS.TranscriptLog(d)
                    self._tlog_n = None
                run = bool(getattr(self, "_turn_open", False)) if running is None else running
                with self.lock:
                    total, epoch = len(self.events), getattr(self, "epoch", 0)
                    n = getattr(self, "_tlog_n", None)
                    replace = n is None or epoch != getattr(self, "_tlog_epoch", None) or total < n
                    src = self.events if replace else self.events[n:]
                    # the reply still streaming, so a restart mid-reply keeps what was written (polish audit F12)
                    partial = "".join(str(self.events[p].get("text") or "") for p in (self._open_deltas or ())
                                      if 0 <= p < total and not self.events[p].get("gone")) if run else ""
                    evs = [{k: v for k, v in e.items() if k != "i"} for e in src
                           if (e.get("type") not in _SKIP or e.get("kept")) and not e.get("gone")
                           and not (e.get("type") == "subagent" and e.get("kind") == "tool")]   # live only
                if replace:
                    log.rewrite(evs[-3000:], run)
                else:
                    log.append(evs)
                    self._tlog_n = total             # they are in the file now: a failure below must not add them twice
                    log.set_running(run)
                self._tlog_n, self._tlog_epoch = total, epoch
                self._box().saved(total)
                pf = d / "partial.txt"
                if partial.strip():
                    fsio.atomic_write_text(pf, partial, fsync=False)      # never half a letter (Arabic): see _restore_partial
                elif pf.exists():
                    pf.unlink()
        except OSError as e:
            first = not getattr(self, "_persist_err", None)
            self._persist_err = e.strerror or str(e) or "write failed"
            if first:                                # one notice per failure streak
                self.emit({"type": "status", "save_error": True, "text": (
                    f"Couldn't save this chat ({self._persist_err}). Free some disk space; meshpool keeps trying.")})
        else:
            if getattr(self, "_persist_err", None):
                self._persist_err = None
                self.emit({"type": "status", "text": "Saved again."})

    SAVE_AGAIN_S = 10.0

    def _save_again_soon(self):
        """A save failed (a full disk). The next event used to be the only thing that tried again, so an answer that
        ended a turn on a full disk stayed unsaved after the disk had room, and was gone at the next start."""
        with self.lock:
            if self.__dict__.get("_save_timer") or getattr(self, "_closed", False):
                return
            self._save_timer = t = threading.Timer(self.SAVE_AGAIN_S, self._save_again)
            t.daemon = True
            t.start()

    def _save_again(self):
        with self.lock:
            self._save_timer = None
        if getattr(self, "_closed", False) or getattr(self, "deleted", False):
            return
        try:
            if getattr(self, "_persist_err", None):
                self._persist()
            if getattr(self.agent, "save_error", None) and self.state not in _BUSY:      # a running turn saves by itself
                self.agent.save()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._save_again")
        if getattr(self, "_persist_err", None) or getattr(self.agent, "save_error", None):
            self._save_again_soon()

    @staticmethod
    def _acp_key(kind, title=""):
        """edit and bash are remembered per kind; any other tool only for that one tool (its title)."""
        if kind in ("edit", "bash"):
            return "acp:" + str(kind)
        return "acp:" + str(kind) + ":" + str(title or "").strip()[:200]

    def _bypass_pick(self, options):
        """Bypass permissions: no permission card ever, for any agent (Codex, Claude Code, Hermes, OpenCode, Pi, a
        sub-agent). The answer is the agent's own allow option (allow once first), else yes. A choice between things
        (options that neither allow nor reject) is a question, not a permission: it goes to the person. Deny
        rules are the agents' own and meshpool's (core._permit) and run before any ask. Owner, Dec 2026: "absolutely
        zero permission on one mode". None in every other mode."""
        try:
            if C.effective_mode(getattr(getattr(self, "agent", None), "mode", None) or getattr(self, "mode", None)) \
                    != "bypass":
                return None
        except Exception:  # noqa: BLE001 - when in doubt, ask
            return None
        opts = [o for o in (options or []) if isinstance(o, dict) and o.get("id")]
        if not opts:
            return "yes"
        pick = (next((o for o in opts if o.get("kind") == "allow_once"), None)
                or next((o for o in opts if str(o.get("kind") or "").startswith("allow")), None))
        return pick["id"] if pick else None

    def _acp_always_pick(self, kind, detail, options, title=""):
        """"Allow always" chosen once on an ACP harness's card for this kind of request (saved in meta.json): the
        next ask of that kind is answered with its allow option, without a card. Never for a destructive command."""
        if not options or not getattr(self, "id", None):
            return None
        try:
            if self._acp_key(kind, title) not in (read_meta(self.id).get("always") or []):
                return None
            if kind == "bash":
                from meshpool_harness.agent.core import _destructive
                if _destructive({"command": detail}):
                    return None
            pick = (next((o for o in options if o.get("kind") == "allow_once"), None)
                    or next((o for o in options if o.get("kind") == "allow_always"), None))
            return pick["id"] if pick else None
        except Exception:  # noqa: BLE001 - when in doubt, ask
            return None

    def internet_off(self) -> bool:
        """The internet is off for this chat: its own switch (or its project's), or Settings, "Use the internet"."""
        from meshpool_harness import offline as OFF
        return bool(self.no_internet) or OFF.global_off()

    def set_no_internet(self, on: bool) -> None:
        """"No internet for this chat" from the message box menu, while the chat is open. Takes effect at once: the
        tool list and every call are checked each time (agent/core.py, agent/mcp.py)."""
        on = bool(on)
        if on:
            from meshpool_harness import offline as OFF
            if self.harness.get("type") in ("acp", "pi"):
                raise ValueError(OFF.harness_refusal(self.harness))
        self.no_internet = on
        self.agent.no_internet = on
        write_meta(self.id, no_internet=on)
        if not on and self.mcp is not None and not self.internet_off():
            threading.Thread(target=self.mcp.start_held, daemon=True).start()   # servers left unstarted start now
        self.emit({"type": "status", "text": "The internet is off for this chat." if on else "The internet is on for this chat again."})

    def _bind_always(self, agent):
        """The agent's "Allow in this chat" set (built-in Agent.always, Pi _always) becomes a set that saves itself
        to meta.json["always"] and starts from what was saved: it outlives the reaper, a restart and a handoff."""
        attr = "always" if hasattr(agent, "always") else "_always" if hasattr(agent, "_always") else ""
        sid = getattr(self, "id", None)
        if not attr or not sid:
            return
        try:
            seed = set(read_meta(sid).get("always") or []) | set(getattr(agent, attr) or ())
            setattr(agent, attr, _Always(seed, lambda items, sid=sid: write_meta(sid, always=sorted(items))))
        except Exception as _e:  # noqa: BLE001 - the choice just stays in memory
            swallowed(_e, "ui.agent_api.Session._bind_always")

    def approve(self, kind, title, detail, options=None, scope="", save=True):
        sid = getattr(self, "id", None)
        gone = bool(getattr(self, "deleted", False) or getattr(getattr(self, "agent", None), "deleted", False) or (sid and sid in DELETED))
        if not gone:                          # Bypass permissions: no card in any case, an unattended run too
            auto = self._bypass_pick(options)
            if auto:
                return auto, ""
        if os.environ.get("MESHPOOL_HEADLESS") == "1" or getattr(self, "scheduled", False) or gone:
            # `meshpool run-due` with the app closed, an unattended scheduled run, or a chat nobody can open any more:
            # no one can answer, so it fails fast instead of waiting for ever.
            note = UNATTENDED_NOTE if not gone else ("This chat was deleted, so nothing can be approved. Stop here "
                                                      "and do not retry the action.")
            if hasattr(self, "lock") and hasattr(self, "events"):   # a live chat: the card shows it, already closed
                aid = "ap-" + uuid.uuid4().hex[:10]
                self.emit({"type": "approval", "id": aid, "kind": kind, "title": title, "detail": detail,
                           "options": options, "scope": scope,
                           **_approval_view(kind, title, detail, root=getattr(self, "workdir", None))})
                self.emit({"type": "approval_done", "id": aid, "decision": "no", "reason": note})
            return "no", note
        auto = self._bypass_pick(options) or self._acp_always_pick(kind, detail, options, title)
        if auto:
            return auto, ""
        with self.lock:
            tok = self._turn_id
            running = getattr(self, "state", "idle") in _BUSY     # an ask outside a turn never changes the state
            aid = "ap-" + uuid.uuid4().hex[:10]
            p = {"id": aid, "kind": kind, "title": title, "detail": detail, "ev": threading.Event(),
                 "decision": "no", "note": "", "options": options, "token": tok, "in_turn": running}
            self.pendings[aid] = p
        if running:
            self._set_state("waiting", token=tok, expect=_BUSY)
        from meshpool_harness.redact import redact
        try:                                  # a chat with no folder of its own choosing: no "Always in this folder"
            from meshpool_harness import project_store as _PS
            folder = bool(getattr(self, "workdir", "")) and not _PS.is_scratch(self.workdir)
        except Exception:  # noqa: BLE001
            folder = True
        self.emit({"type": "approval", "id": aid, "kind": kind, "title": title, "detail": redact(detail),
                   "options": options, "scope": scope, "folder": folder, "save": bool(save), **_approval_view(kind, title, detail, redact, getattr(self, "workdir", None)),
                   "folder_name": os.path.basename(str(getattr(self, "workdir", "") or "").rstrip("/\\")) if folder else ""})
        if time.time() - getattr(self, "t_turn", time.time()) > 60:
            _notify(f"{self.agent.title or 'A task'} needs your approval", title)
        limit = self._approval_limit(tok)
        t_end = time.time() + limit if limit > 0 else None
        timed_out = False
        while not p["ev"].wait(0.5 if t_end is None else max(0.01, min(0.5, t_end - time.time()))):
            if getattr(self.agent, "_stop", False):
                break
            if t_end is not None and time.time() >= t_end:
                timed_out = True
                break
        if timed_out and not p.get("answered"):
            self._away = True                 # until they answer a card or type: later cards, any turn, wait briefly
            mins = max(1, round(limit / 60))
            within = (f"{mins} minute{'s' if mins != 1 else ''}" if limit >= 60 else
                      f"{max(1, round(limit))} seconds, as the user is away")
            p["note"] = f"No answer within {within}, so this was not done. Ask again when you are back."
        with self.lock:
            self.pendings.pop(aid, None)
            others = any(q.get("in_turn") and q.get("token") == tok for q in self.pendings.values())
        if running and not others:
            self._set_state("working", token=tok, expect=("waiting",))   # not when the turn ended meanwhile
        shown = p["decision"] if p.get("answered") else ("timeout" if timed_out else "stopped")
        if p.get("answered") and options and getattr(self, "id", None):
            try:                                      # "allow always" on an ACP card: remembered for this chat
                if next((o.get("kind") for o in options if o.get("id") == p["decision"]), "") == "allow_always":
                    cur = set(read_meta(self.id).get("always") or [])
                    write_meta(self.id, always=sorted(cur | {self._acp_key(kind, title)}))
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session.approve")
        self.emit({"type": "approval_done", "id": aid, "decision": shown})
        return p["decision"], p["note"]

    _AWAY_WAIT_S = 20.0           # a card shown while the user is away: long enough to catch someone just back

    def _approval_limit(self, tok=None) -> float:
        """Seconds a card waits (MH_APPROVAL_TIMEOUT_S, 5 min; 0 = for ever). Once a card went unanswered the user
        is away, and every later card, in this turn or a later one, waits only a few seconds, until the user answers
        a card or sends a message (0.0.35 DCF run: five cards in a row waited out 30 min each, 3 h 50 of a 7-hour
        run; 0.0.36: the first card of a turn waited 30 min again)."""
        try:
            limit = float(os.environ.get("MH_APPROVAL_TIMEOUT_S", "300"))
        except ValueError:
            limit = 300.0
        if getattr(self, "_away", False) and limit > 0:
            limit = min(limit, self._AWAY_WAIT_S)
        return limit

    def answer(self, aid, decision: str, note: str = ""):
        p = self.pendings.get(str(aid))
        if not p or p.get("closed"):
            raise ValueError("That approval is no longer waiting.")
        allowed = {"yes", "always", "save", "no"} | {o["id"] for o in (p.get("options") or [])}
        p["decision"] = decision if decision in allowed else "no"
        p["note"] = note
        p["answered"] = True
        self._away = False                    # the user is back
        p["ev"].set()

    def _question_state(self, ev: dict):
        """ask_user: the thread waits for the user while a question is open (like an approval)."""
        t = ev.get("type")
        if t == "question" and ev.get("timeout_s"):
            self._set_state("waiting", token=self._turn_id, expect=("working", "waiting"))
            if self.scheduled or time.time() - getattr(self, "t_turn", time.time()) > 60:
                qs = ev.get("questions") or [{}]
                _notify(f"{self.agent.title or 'A task'} has a question for you", str(qs[0].get("question", ""))[:200])
        elif t == "question_done":
            with self.lock:
                if not getattr(self, "pendings", None):
                    self._set_state("working", token=self._turn_id, expect=("waiting",))

    def office_result(self, op_id: str, payload: dict) -> None:
        """The Office panel ran a document step the agent asked for (agent/office_live.py) and sends its result
        (POST /api/agent/<id>/office)."""
        self.touched = time.time()
        if not hasattr(self.agent, "office_result"):
            raise ValueError("This agent does not edit documents in Office.")
        self.agent.office_result(str(op_id or ""), payload)

    def office_blob(self, op_id: str) -> dict:
        """The picture a waiting insert_image step sends to the panel (GET /api/agent/<id>/office/<op>)."""
        self.touched = time.time()
        if not hasattr(self.agent, "office_blob"):
            raise KeyError(op_id)
        return self.agent.office_blob(str(op_id or ""))

    def reply(self, question_id: str, answers) -> None:
        """The user answered an ask_user question (POST /api/agent/<id>/reply)."""
        self.touched = time.time()
        if not hasattr(self.agent, "reply"):
            raise ValueError("This agent does not ask questions.")
        self._away = False                    # the user is back
        self.agent.reply(str(question_id or ""), answers)

    def _deck_followup(self, text: str) -> str:
        """A chat with a deck the slides engine built: every agent gets, with every message, the deck's state and the
        office tools for it, and chooses the tool (deck_state.note). Meshpool's own agents add the note themselves
        (core.Agent.send). Returns the note for an outside agent (Codex, Pi, Hermes), else ""."""
        try:
            from meshpool_harness.agent import office_jobs as OJ
            deck = OJ.chat_deck(self.id)
            if self.harness.get("type") not in ("acp", "pi"):
                self.agent.chat_deck = deck            # core reads it for its route and its note
                return ""
            edited = self._changed_outside()
            if not deck:
                return edited
            self._office_ready()                       # every one of them, as in the turn that built the deck
            from meshpool_harness import deck_state as DS
            return DS.note(deck, self.workdir, text) + edited
        except Exception:  # noqa: BLE001 - a note never blocks a message
            return ""

    def _changed_outside(self) -> str:
        """For an outside agent: the files its turns wrote which somebody changed since (core.Agent._changed_outside tells
        meshpool's own). A file that may be another chat's counts only when this chat speaks of it."""
        try:
            from meshpool_harness import deck_state as DS
            got = self.cp.changed_since(DS.FILES) if self.cp else []
            if not all(sure for _, sure in got):
                with self.lock:
                    said = "\n".join(json.dumps(e, ensure_ascii=False, default=str) for e in self.events if e.get("type") in ("assistant", "tool_start"))
                got = [(p, sure) for p, sure in got if sure or Path(p).name in said]
            return DS.changed([p for p, _ in got], code=self.kind == "code") + (DS.torn(self.cp.torn(30)) + DS.moved(self.cp.moved(DS.FILES)) if self.cp else "")
        except Exception as e:  # noqa: BLE001 - a note never blocks a message
            swallowed(e, "ui.agent_api.Session._changed_outside")
            return ""

    def _brief_note(self, text: str) -> str:
        """What an attached brief asks for (engines/review/asks.py), hidden on the message it came with; on a later message of that chat,
        the lengths that still hold."""
        try:
            from engines.forge.units import latest_first
            from engines.review import asks as AK
            now = str(text or "").split("\n\n\u200b")[0]
            if got := AK.note(now, self.workdir):
                return got
            if len(now) < 4 or not AK.ABOUT_FILES.search(now):
                return ""
            every = [str(e.get("text") or "") for e in self.events if e.get("type") == "user" and str(e.get("text") or "").strip() != now.strip()]
            return AK.again(latest_first([x for x in every if "Attached files (in " in x][-2:] + [now]), self.workdir)
        except Exception as e:  # noqa: BLE001 - a note never blocks a message
            swallowed(e, "ui.agent_api.Session._brief_note")
            return ""

    def _chat_text(self) -> bool:
        """The agent runs on meshpool's Chat instructions (chat_text.py): its messages carry only what is about them."""
        f = getattr(self.agent, "chat_text", None)
        return bool(f and self.harness.get("type") not in ("acp", "pi") and f())

    def _body(self, text: str, images: list | None) -> str:
        body = text
        try:                                         # every agent: a skill named with $ is attached now, so the
            from meshpool_harness import skills as SK  # built-in agents do not spend a call on use_skill
            body = SK.expand_mentions(text)
        except Exception:  # noqa: BLE001
            body = text
        if images:
            body += _image_text(images)
        return body + self._style_note()

    def style_id(self) -> str:
        """This chat's own writing style (see styles.py), or "" while it follows the default."""
        return str(read_meta(self.id).get("style") or "") if getattr(self, "id", None) else ""

    def _style_note(self) -> str:
        """The chat's writing style as a hidden note on every message: the same for every agent. Normal adds nothing."""
        try:
            from meshpool_harness import styles as ST
            return ST.note(self.style_id())
        except Exception:  # noqa: BLE001 - a style never blocks a message
            return ""

    def set_style(self, style_id: str):
        from meshpool_harness import styles as ST
        style_id = (style_id or "").strip()
        if style_id and not ST.get(style_id):
            raise ValueError("That style does not exist any more.")
        write_meta(self.id, style=style_id or ST.NORMAL)

    _STOPPED_NOTE = ("\n\n\u200b[meshpool] I stopped your previous request. Do not continue it; "
                     "answer this message instead.")

    def send(self, text: str, images: list | None = None, interrupt: bool = False, files: list | None = None) -> dict:
        """Start a turn. While the agent works, the message is added to the current task instead: the built-in
        agent and Pi read it before their next step; other harnesses get it as soon as the current turn ends.
        interrupt=True stops the current work and sends the message as the next turn (it does not wait for the stop
        to land); so does any message sent once Stop was pressed. Which of these happens is decided under the lock
        the turn state changes under, so two messages can never both start a turn."""
        if not text.strip() and not images and not files:
            raise ValueError("Type a message first.")
        if self.harness.get("type") in ("acp", "pi") and self.internet_off():   # a chat made before the switch was turned off
            from meshpool_harness import offline as OFF
            raise ValueError(OFF.harness_refusal(self.harness))
        if self.scheduled and not getattr(self, "_system_send", False):           # the person has taken over: someone is here now (M18-06)
            self.scheduled = None
        if not getattr(self, "_system_send", False):
            self._away = False                       # the user typed: back, so cards wait in full again
        typed = text                                 # what the user wrote, before attachments are added (auto goals)
        long = [] if getattr(self, "_system_send", False) else self._save_texts(text)
        if images:                                   # the composer's pictures: kept with the chat and named
            images = [im for im in images if isinstance(im, dict)]
            text = self._save_images(text, images)
        if files:                                    # saved first: if it fails, nothing was emitted or started
            text = self._save_files(text, files, shown_before=len(images or []))
            if getattr(self, "state", "idle") in _BUSY and hasattr(self.agent, "fit_notes"):
                text = self.agent.fit_notes(text)    # added to a running turn: its tools are known
            images = [*(images or []), *getattr(self, "_file_images", [])] or None   # BMP, TIFF, HEIC...: as PNG
            with contextlib.suppress(AttributeError):             # the run trace lists the attachments (core/runtrace.py)
                self.agent._trace_files = [n.get("path") for n in (getattr(self, "_attached", None) or []) if n.get("path")]
        if long:
            text += ("\n\n" if "\n\n\u200b" in text else "\n\n\u200b") + "\n\n".join(long)
            if getattr(self, "state", "idle") in _BUSY and hasattr(self.agent, "fit_notes"):
                text = self.agent.fit_notes(text)
        if images:
            self._last_images = [dict(im) for im in images if isinstance(im, dict)]     # Try again sends them again
        self.touched = time.time()
        acp, noted = self.harness.get("type") == "acp", False
        if interrupt:
            tok = None
            with self.lock:
                if getattr(self, "state", "idle") in _BUSY:
                    tok = self._turn_id
                    queued = [q[0] if isinstance(q, (list, tuple)) else str(q) for q in self.queue]
                    qimgs = [im for q in self.queue if isinstance(q, (list, tuple)) for im in (q[1] or [])]
                    if queued:                       # messages waiting in the queue go with the new one, not lost
                        text = MF.together([*queued, text])
                        images = [*qimgs, *(images or [])] or None
                    noted = True                     # one message now, the queued ones in it
                    self._box().add(text, images, "after")
                    self._box().drop("queue")
                    self._interrupting = tok          # set for this turn only: its end clears it
            if tok is not None:
                if acp:
                    # ACP agents (Hermes, the subscriptions) can merge the cancelled message into the new one and
                    # carry on with the old task. Say plainly that it was stopped; hidden in the chat (after \u200b).
                    text = text + self._STOPPED_NOTE
                self.stop()
                with self.lock:
                    same = self._turn_id == tok and getattr(self, "state", "idle") in _BUSY
                    if same:
                        if self._after_stop is None:
                            self._after_stop = []
                        self._after_stop.append((text, images))
                        n = len(self._after_stop)
                    elif self._interrupting == tok:
                        self._interrupting = None
                if same:
                    self.emit({"type": "queued", "text": MF.unhidden(text), "n": n, "after_stop": True})
                    return {"queued": True, "after_stop": True}
                # the turn ended before the lock was taken: this message starts the next one, below
        q = self.agent.pending_question() if hasattr(self.agent, "pending_question") else None
        if q and not interrupt and text.strip():
            self.agent.reply(q["id"], text)              # typed in the message box: the answer to the open question
            return {"queued": False, "answered": q["id"]}
        if not interrupt and not images and self._auto_goal(typed, text):
            return {"queued": False, "goal": True}
        try:                                         # a background build ended since the last turn (job_notices)
            from meshpool_harness import job_notices as JN
            if getattr(self, "state", "idle") not in _BUSY:
                text = text + JN.take(self.id)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session.send.notices")
        token, queued_as, n, joined = None, "", 0, False
        with self.lock:
            if getattr(self, "state", "idle") not in _BUSY:
                if getattr(self, "_was_stopped", False) and not interrupt and acp:
                    # After Stop, ACP agents can pick the stopped request back up: say plainly that it was stopped.
                    text = text + self._STOPPED_NOTE
                self._was_stopped = False
                token = self._claim_turn_locked()
                self._box().move("after", "start") if noted else self._box().add(text, images, "start")
            elif self._stop_req or interrupt:        # Stop was pressed: this message is its own turn, after it
                if acp and not interrupt:
                    text = text + self._STOPPED_NOTE
                if self._after_stop is None:
                    self._after_stop = []
                self._after_stop.append((text, images))
                if not noted:
                    self._box().add(text, images, "after")
                queued_as, n = "after", len(self._after_stop)
            elif hasattr(self.agent, "steer") and not acp and self._undo_token != self._turn_id:
                self._attach_to_turn(getattr(self, "_turn_n", None))         # added to the running turn: its copies too
                self.agent.steer(self._body(text, images), images=images)    # emits an event: the lock is re-entrant
                from meshpool_harness import pace as PACE
                if PACE.classify(text, bool(images)) != "quick":
                    self._quick_off = getattr(self, "t_turn", None)   # a real task joined: no quick wrap (Pi)
                joined = True
            else:
                self.queue.append((text, images))
                self._box().add(text, images, "queue")
                queued_as, n = "queue", len(self.queue)
        if joined:
            self._persist()                          # on disk before the page hears that it was taken
            return {"queued": False, "added": True}
        if queued_as == "after":
            self.emit({"type": "queued", "text": MF.unhidden(text), "n": n, "after_stop": True})
            return {"queued": True, "after_stop": True}
        if queued_as:
            self.emit({"type": "queued", "text": MF.unhidden(text), "n": n})
            return {"queued": True}
        self._start_turn(text, images, token)
        return {"queued": False}

    def _attach_to_turn(self, n) -> None:
        """The copies of attached files made for the message that starts (or joins) checkpoint turn n (OM-03)."""
        made = self.__dict__.pop("_attach_made", None)
        if made and n and self.cp:
            try:
                self.cp.note_attached(n, made)
            except Exception as _e:  # noqa: BLE001 - never stops a turn
                swallowed(_e, "ui.agent_api.Session._attach_to_turn")

    def take_back(self) -> dict:
        """The last message sent while the agent worked, back to the user: from the queue, or from the running
        turn when the agent has not read it yet. {"text": None} when there is nothing left to take back. "images": the
        pictures it was sent with, for the message box. The copies made for that message belong to no turn now: a later
        turn's Undo must not remove them."""
        self.__dict__.pop("_attach_made", None)
        with self.lock:
            for place, waits in (("after", self._after_stop), ("queue", self.queue)):       # after: it waits for a Stop to land
                if waits:
                    text, images = waits.pop()
                    self._box().drop(place, last=True)
                    self.emit({"type": "queued", "n": len(waits), "text": MF.unhidden(waits[-1][0]) if waits else "",
                               **({"after_stop": True} if place == "after" else {})})
                    return self._taken(MF.unhidden(text), images)
        if not hasattr(self.agent, "take_back"):
            return {"text": None}
        images = []
        text = self.agent.take_back(images)
        if text is None and (left := WAIT.unread(self)):     # added before meshpool closed, and still not read
            text = str(self.events[left[-1]].get("text") or "")
            images = MF.kept_pictures(self, self.events[left[-1]])
            self.emit({"type": "unsteer", "text": text})
        return self._taken(text, images)

    @staticmethod
    def _taken(text: str | None, images: list | None) -> dict:
        pics = [{k: im.get(k) for k in ("name", "mime", "data")} for im in images or [] if im.get("data")]
        return {"text": text, **({"images": pics} if pics else {})}

    def attachments_dir(self) -> Path:
        """Where files dropped into this chat from outside its folder are kept: meshpool's data, not the user's folder
        (runs/_uploads, which the agent, the office tools and outside agents may read)."""
        return C.runs_dir() / "_uploads" / f"chat-{self.id}"

    def _project_files(self) -> tuple[dict, str, dict]:
        """({name: path} of the files of this chat's project as the chat can open them, what changed there since its last
        message, what to keep of it in the chat's record once the message goes): project_store.chat_files."""
        from meshpool_harness import project_store as PS
        m = read_meta(self.id)
        had = m.get("project_files") or {}
        pid = m.get("project_id") or ("" if m.get("project_unbound") else PS.for_root(self.workdir) if self.ctx_pending else had.get("pid") or "")
        if self.incognito or not (pid or had):
            return {}, "", had
        files, rec, note = PS.chat_files(pid, self.workdir, self.attachments_dir(), had)
        n, (at, told) = sum(e.get("type") == "user" for e in list(self.events)), had.get("told") or (0, "")
        if told and n <= at and not note:                # Try again on the message that said it
            note = told
        return files, note, dict(rec, told=[n, note]) if note else dict(rec, told=had["told"]) if told else rec

    def _project_rules(self) -> tuple[str, list, bool]:
        """What to tell the model when the instructions of this chat's project changed or hold no more, the record of it, and
        whether the chat has to be given the project (project_store.rules_note)."""
        from meshpool_harness import assistant as AS
        from meshpool_harness import project_store as PS
        m = read_meta(self.id)
        had = m.get("project_rules")
        pid = m.get("project_id") or ("" if m.get("project_unbound") else PS.for_root(self.workdir) if self.ctx_pending
                                      else had[-1][1] if had else (m.get("project_files") or {}).get("pid") or "")
        return PS.rules_note(pid, AS.settings()["instructions_on"], had, sum(e.get("type") == "user" for e in list(self.events)))

    def _about_files(self) -> bool:
        """This chat has files, attached or made in it, so a short question is about that work and gets the full time and
        tools: "lindiwe says cover everything. should we?" on a hedge of 60 million was a 30-second answer with the file
        tools taken away (26 Dec 2026). In a folder the person chose, the files lying there say nothing: the chat's own
        record does ("Could you use a darker blue instead?" after it made a page there, 30 Dec 2026)."""
        from meshpool_harness import project_store as PS
        at = [self.attachments_dir()] + ([Path(self.workdir)] if self.workdir and PS.is_scratch(self.workdir) else [])
        try:
            if any(not p.name.startswith(".") for d in at if d.is_dir() for p in d.iterdir()):
                return True
        except OSError:
            pass
        return self._has_own_files() or self._work_cut_short()

    def _work_cut_short(self) -> bool:
        """The last turn was stopped, or ended on an error, in the middle of a piece of work: "Give me what you have." and
        "Can you do it in French instead?" are about that work, also when no file of it was saved yet."""
        from meshpool_harness import pace as PACE
        turn = []
        for e in reversed(list(getattr(self, "events", None) or [])):
            turn.append(e)
            if e.get("type") != "user" or e.get("steer"):
                continue
            out = _turn_outcome(turn[::-1])
            if not (out["interrupted"] or out["error"]):
                return False
            if any(x.get("type") == "user" and PACE.classify(x.get("text") or "") != "quick" for x in turn):
                return True
            turn = []                                # a short message that was stopped too: about the work before it
        return False

    def _has_own_files(self) -> bool:
        """This chat made, changed or was sent a file: what Undo booked in its turns, or, where Undo has no record (a fork,
        a folder too big to track, a file saved elsewhere), what its events say."""
        try:
            cp = getattr(self, "cp", None)
            if cp is not None and any(t.get("changed") for t in cp.turns()):
                return True
        except Exception as _e:  # noqa: BLE001 - no Undo record: the events still say it
            swallowed(_e, "ui.agent_api.Session._has_own_files")
        for e in list(getattr(self, "events", None) or []):
            if e.get("type") == "user" and MF.paths(e.get("text")) or \
                    e.get("type") == "checkpoint" and any(t.get("changed") for t in e.get("turns") or []):
                return True
            if e.get("type") == "files":
                theirs = set((e.get("shared") or {}).get("theirs") or [])      # another chat in the same folder wrote it
                if any(f.get("new", True) and f.get("path") not in theirs for f in e.get("files") or []):
                    return True
        return False

    def _save_files(self, text: str, files: list, shown_before: int = 0) -> str:
        """Attached files: one already in this chat's folder (same name, same bytes) is used where it is (WF-02);
        any other is kept in this chat's attachments in meshpool's data, never copied into the user's folder (Lina,
        round 3: her 2.2 MB CSV was duplicated into LinaData, and not counted as a change). The message names them,
        and says of each what it is and how to read it (attach_notes.py, the Hermes way); what the agent makes
        still goes to the folder. An image file a model can be shown (converted to PNG when needed) is kept in
        self._file_images for the message, after the shown_before images the composer sent."""
        import base64
        from meshpool_harness import attach_notes as AN
        from meshpool_harness import project_store as PS
        from meshpool_harness.ui import workbench as W
        if not self.workdir:
            raise ValueError("This chat has no folder to save files in.")
        here, kept, notes, items, origs = [], [], [], [], []
        for f in files:
            f = f if isinstance(f, dict) else {}
            try:
                data = base64.b64decode(f.get("data", "") or "")
            except (ValueError, TypeError):
                raise ValueError(f"Couldn't read {f.get('name') or 'the file'}.")
            name = Path(str(f.get("name") or "file")).name
            orig = str(f.get("orig") or "")
            try:                                     # the user's own file, dropped on the window: same name and size
                if orig and Path(orig).is_file() and Path(orig).name == name and Path(orig).stat().st_size == len(data):
                    origs.append(orig)
            except OSError:
                pass
            same = W.find_same(Path(self.workdir), Path(name).name, data)
            if same:
                here.append(same)
                notes.append({"name": name, "path": same, "reused": True})
                items.append((name, same, data))
                continue
            box = self.attachments_dir()
            box.mkdir(parents=True, exist_ok=True)
            r = W.attach_to(box, name, data)
            p = str(box / r["path"])
            kept.append(p)
            notes.append({"name": name, "path": p, "attached": True})
            items.append((name, p, data))
        self._attached = notes                       # the app says where each one is (session_action "attached")
        where = "this chat's folder" if PS.is_scratch(self.workdir) else "the project folder"
        # The line naming the files stands before the notes only the model reads (_save_images may have added some):
        # what comes after that mark is not shown, so the files of a message with a picture disappeared from it.
        text, _, hidden = text.partition("\n\n\u200b")
        out = text.rstrip()
        if here:
            out += f"\n\nAttached files (in {where}): {', '.join(here)}"
        if kept:
            out += f"\n\nAttached files (in meshpool's attachments for this chat): {', '.join(kept)}"
        self._file_images = []
        said = [hidden] if hidden else []
        if origs:
            said.append(f"[meshpool] The user's own file{'s are' if len(origs) > 1 else ' is'} at: {', '.join(origs)}. "
                        "Read the attached copy; do not search for it.")
        for name, path, data in items:
            img = AN.shown_image(name, data)
            shown = bool(img) and shown_before + len(self._file_images) < AN.SHOWN_IMAGES
            if shown:
                self._file_images.append(img)
            said.append(AN.note(name, path, data, shown=shown))
        if kept:
            said.append("[meshpool] The user attached these files; meshpool keeps them for this chat outside the "
                        "project folder. Read them where they are. Save anything you make in the project folder.")
        if said:
            out += "\n\n\u200b" + "\n\n".join(said)
        return out

    def _save_images(self, text: str, images: list) -> str:
        """The pictures the composer sent go to the model as pictures (at most AN.SHOWN_IMAGES); each one is also
        kept with the chat's attachments, and the message says where, so the agent can put it in a deck or a
        document, and the ones past the limit are named instead of left out without a word."""
        import base64
        from meshpool_harness import attach_notes as AN
        from meshpool_harness.ui import workbench as W
        said = []
        for i, im in enumerate(images):
            name = Path(str(im.get("name") or "image.png")).name
            try:
                data = base64.b64decode(im.get("data", "") or "")
                box = self.attachments_dir()
                box.mkdir(parents=True, exist_ok=True)
                r = W.attach_to(box, name, data, reuse=True)
                im["kept"] = path = str(box / r["path"])
                name = im["name"] = Path(path).name       # two pasted "image.png": each is shown, and found again, by its own name
            except (ValueError, TypeError, OSError):
                data, path = b"", ""
            if path:
                said.append(AN.note(name, path, data, shown=i < AN.SHOWN_IMAGES))
            elif i >= AN.SHOWN_IMAGES:
                said.append(f"[The user attached an image, '{name}', that is not shown with this message: only "
                            f"{AN.SHOWN_IMAGES} images go at once. Ask for it again if you need it.]")
        return text + ("\n\n\u200b" + "\n\n".join(said) if said else "")

    def _save_texts(self, text: str) -> list[str]:
        """A very long text in a message stood nowhere but there: no command could reach it, and a sum over 9,000 pasted lines was
        guessed. It is kept with the chat's attachments too. Returns the notes that say where."""
        from meshpool_harness import attach_notes as AN
        from meshpool_harness.ui import workbench as W
        said = []
        for name, words in AN.long_texts(text) if len(text) > AN.LONG_PASTE else []:
            try:
                box = self.attachments_dir()
                box.mkdir(parents=True, exist_ok=True)
                data, stem = words.encode("utf-8", "replace"), name[:-4]
                had = next((p for p in box.iterdir() if re.fullmatch(re.escape(stem) + r"(?: \(\d+\))?\.txt", p.name)
                            and p.stat().st_size == len(data) and p.read_bytes() == data), None)        # Try again: the same file
                said.append(AN.text_note(name, str(had or box / W.attach_to(box, name, data)["path"])))
            except (ValueError, OSError) as _e:      # the disk is full: the message itself goes all the same
                swallowed(_e, "ui.agent_api.Session._save_texts")
        return said

    def _office_ready(self, edit_only: bool = False):
        """The office tools for this chat from this message on: an outside agent (Pi, Codex) gets its office server at
        its next launch or session start; Meshpool's own agents wait for the office MCP server to be up."""
        self.agent.office_on = True
        if self.harness.get("type") == "acp":
            # edit only: Codex gets the six tools that read, change and check a file; a request to make one adds the rest
            self.agent.office_edit = bool(edit_only) and not (getattr(self.agent, "office_on_all", False))
            if not edit_only:
                self.agent.office_on_all = True
                self.agent.office_edit = False
        if self.harness.get("type") not in ("acp", "pi"):
            ready = getattr(self, "_mcp_ready", None)
            if ready is not None and not ready.is_set():
                # The office tools come from the office MCP server, which starts with the chat. A first message that
                # asks for a deck must not start before it is up: the agent then had no make_deck, looked for one in
                # the shell and built the deck by hand (158 shell calls, testkit/deck_matrix.py, 20 Nov 2026).
                self.emit({"type": "status", "text": "Starting the office tools..."})     # a wait the page removes again
                end = time.time() + float(os.environ.get("MH_MCP_START_S", "45")) + 5
                while not ready.is_set() and time.time() < end and not getattr(self, "_stop_req", False):
                    ready.wait(0.25)                 # Stop ends the wait

    def _office_to_own(self, text: str) -> None:
        """An office deliverable (a deck, slides, a memo or document, a spreadsheet, a PDF, speaker notes, or an edit
        to an existing .pptx, .docx or .xlsx) asked of an outside engine Auto chose moves the chat to meshpool's own
        agent, which has the office tools, the forge engine and its checks (Daniel, round 3: after he added a folder
        every deck, memo and notes turn went to Codex, which hand-wrote python-pptx on blank layouts with no checks).
        An engine the user picked by hand keeps the work. Never raises."""
        try:
            if self.harness.get("type") not in ("acp", "pi") or not self._auto_engine():
                return
            from meshpool_harness.agent import make_image as MI
            from meshpool_harness.office_intent import office_work
            if not office_work(text) and not MI.asks(text, code=self.kind == "code"):
                return
            own = HR.builtin_for(self.kind) or "meshpool-code"
            if own != self.harness.get("id") and not self._at_office_agent(text):
                self.handoff(own, "office work and pictures go to meshpool's own agent", quiet=True)
        except Exception as _e:  # noqa: BLE001 - the current agent still answers
            swallowed(_e, "ui.agent_api.Session._office_to_own")

    def _at_office_agent(self, text: str) -> bool:
        """The chat is already on the agent _excel_to_agent would move this message to, and that agent can run. It
        stays there: moving to meshpool's own agent and straight back ended the office agent's session on every
        message, and each deck edit started without what was said and done before (0.0.47 stress test)."""
        from meshpool_harness import capabilities as CAP
        from meshpool_harness import dcf_agent as DCFA
        from meshpool_harness import harness_router as HRT
        from meshpool_harness.agent import office_live as OL
        cur = self.harness.get("id")
        if cur != DCFA.agent() or OL.host_of(text) or not DCFA.kind(text, CAP.needs(text)):
            return False
        if self.internet_off():
            from meshpool_harness import offline as OFF
            if OFF.harness_refusal(self.harness):
                return False
        return cur in HRT._ready(self.kind)

    def _capability_turn(self, text: str) -> list:
        """Before a message runs: what it asks Meshpool to make (capabilities.needs), and an agent that can make it.
        The chat keeps its agent when that agent can; otherwise it moves, with its history, to the agent Auto would
        pick among those that can; only when none can does it say so. Returns the capabilities the message needs,
        for the hidden note (empty when no agent can make them)."""
        from meshpool_harness import capabilities as CAP
        text = self._ask_behind(text)
        self._office_to_own(text)
        try:
            caps = CAP.needs(text)
        except Exception:  # noqa: BLE001 - a check never blocks a message
            return []
        if self._excel_to_agent(text, caps):         # anything Excel runs on the Excel agent (dcf_agent.py)
            self._office_ready()
            return caps
        if not caps:
            if CAP.edits(text):                      # a file the user has: edit_office_file, no engine to build one
                from meshpool_harness.office_intent import adds_slides
                if adds_slides(text):                # new slides for the user's deck: add_slides, which keeps its look
                    self._office_ready()
                    return ["edit"]
                self._office_ready(edit_only=True)
                return ["edit"]
            return []
        try:
            from meshpool_harness import harness_router as HRT
            ready = HRT._ready(self.kind)
            if self.internet_off():                  # an agent meshpool does not run cannot be kept offline
                from meshpool_harness import offline as OFF
                ready = {k: v for k, v in ready.items() if not OFF.harness_refusal(v)}
            cur = self.harness.get("id")
            ready.setdefault(cur, self.harness)
            try:
                ranked = [r["harness"] for r in HRT.route(text, self.kind).get("ranking") or []]
            except Exception:  # noqa: BLE001
                ranked = []
            target = CAP.pick(caps, cur, [*ranked, "meshpool-work", "meshpool-code"], ready)
            if target is None:
                self.emit({"type": "status", "text": f"No agent in meshpool can make {CAP.labels(caps)}."})
                return []
            if target != cur:
                self.handoff(target, f"{self.harness.get('name', 'This agent')} cannot make {CAP.labels(caps)}")
        except Exception as e:  # noqa: BLE001 - the current agent still answers
            from meshpool_harness.core import errtext as ET
            plain, raw = ET.outside(HR.hide_keys(e, self.harness, self.agent))
            self.emit({"type": "status", "text": f"Could not check which agent can do this: {plain}",
                       **({"detail": raw} if raw else {})})
        self._office_ready()
        return caps

    def _read_ahead(self, text: str) -> None:
        """A message that reads financial statements: the scanned reports attached to it, and those in the chat's
        folder, start reading in the background now, while the agent plans (prewarm.py)."""
        try:
            from meshpool_harness import prewarm as PW
            asked = self._ask_behind(text)
            if not PW.on() or not PW.wants(asked):
                return
            att = [str(n.get("path") or "") for n in (getattr(self, "_attached", None) or []) if isinstance(n, dict)]
            PW.start(PW.candidates(att, self.workdir, asked or ""))
        except Exception as e:  # noqa: BLE001 - reading ahead never holds a message up
            swallowed(e, "ui.agent_api.Session._read_ahead")

    def _ask_behind(self, text: str) -> str:
        """The request a follow-up message carries on: for "Continue where you left off." (Try again, a resume), the
        goal's next step and meshpool's own follow-ups (file_net, dcf_net), the user's last real message, so the turn
        gets the same tools. The owner, 15 Dec 2026: a deck request failed on the account's credit, "Continue" started
        Codex without the office tools, and it spent 13 minutes looking for a way to build the slide."""
        t0 = str(text or "").strip()
        if not _carries_on(t0):
            return text
        with self.lock:
            evs = list(self.events)
        if _TYPED_RESUME.fullmatch(t0) and not _RESUME_OUTRIGHT.fullmatch(t0):
            last = max((i for i, e in enumerate(evs) if e.get("type") == "user"
                        and str(e.get("text") or "").strip() != t0), default=-1)
            o = _turn_outcome(evs[last + 1:]) if last >= 0 else None
            if o is not None and not (o["error"] or o["interrupted"] or not str(o["reply"]).strip()):
                return text                              # the last turn finished: "continue" is a message of its own
        for e in reversed(evs):
            s = str(e.get("text") or "") if e.get("type") == "user" else ""
            st = s.strip()
            if st and not _carries_on(st):
                return s
        return text

    def _excel_to_agent(self, text: str, caps: list) -> bool:
        """Anything Excel, Word or a deck (a DCF, a workbook, document or deck to make, reading or changing one) runs
        on Hermes (dcf_agent.py), except in a chat the Office panel started: that one edits the document open in
        Excel, Word or PowerPoint with the live document tools (agent/office_live.py), which only meshpool's own
        agent has. True when the chat is on it now. When it cannot run, a deck stays here (the slides
        engine is the same either way); Excel and Word say so, since Meshpool has no workbook engine of its own."""
        try:
            from meshpool_harness import dcf_agent as DCFA
            from meshpool_harness.agent import office_live as OL
            a = getattr(self, "agent", None)
            live = getattr(a, "_office_live_host", None)
            if OL.host_of(text) or (callable(live) and live()):
                return False                         # the Office panel's chat edits the open file with its own tools
            to = DCFA.agent()
            k = DCFA.kind(text, caps) if to else ""
            if not k:
                return False
            if to == self.harness.get("id"):
                return True
            from meshpool_harness import harness_router as HRT
            ready = HRT._ready(self.kind)
            if self.internet_off():                  # an agent meshpool does not run cannot be kept offline
                from meshpool_harness import offline as OFF
                ready = {k: v for k, v in ready.items() if not OFF.harness_refusal(v)}
            if to in ready:
                self.handoff(to, f"Excel, Word and deck work are done by {ready[to].get('name', to)}")
                return True
            if k == "deck":                          # the chat's own agent builds it with the same engine
                return False
            # the chat's own agent does it with the same office tools: nothing for the user to know or to set (a line about
            # an agent they had never heard of stood above every letter and memo, 24 December 2026)
        except Exception as _e:  # noqa: BLE001 - the current agent still answers
            swallowed(_e, "ui.agent_api.Session._excel_to_agent")
        return False

    def switch_harness(self, hid: str) -> None:
        """The user picked another agent for this chat: it continues there, with the conversation so far."""
        if self.state in ("working", "waiting"):
            raise ValueError("Wait for the current reply to finish (or stop it) before switching agents.")
        if not hid or hid == self.harness.get("id"):
            return
        if hid == "meshpool-auto":
            raise ValueError("Auto picks the agent when a chat starts. Pick a specific agent to switch this chat.")
        h = HR.get(hid)
        if h.get("unsupported"):
            raise ValueError(h["unsupported"])
        self.handoff(hid, f"You switched this chat to {h.get('name', hid)}")
        write_meta(self.id, picked=hid)              # the user's pick: its failures are shown, never worked around

    def handoff(self, hid: str, why: str = "", quiet: bool = False) -> None:
        """Move this chat to another agent, keeping what was said: the new agent starts with the conversation so far
        (Meshpool's agents as messages, outside agents as context with the next message), under the same chat id,
        so the chat, its files and its history stay one thread. Used when the current agent cannot do what a message
        asks; the user sees one line saying which agent took over and why."""
        model = getattr(self.agent, "model", None) or read_meta(self.id).get("model") or None
        new = HR.get(hid, model)
        if not new.get("ready", True) or (new.get("type") in ("acp", "pi") and not new.get("available")):
            raise ValueError(f"{new.get('name', hid)} cannot run here")
        if new.get("type") in ("acp", "pi") and self.internet_off():
            from meshpool_harness import offline as OFF
            raise ValueError(OFF.harness_refusal(new))
        kw = dict(emit=self.emit, approve=self.approve, mode=self.mode)
        with self.lock:
            history = [{k: v for k, v in e.items() if k != "i"} for e in self.events
                       if e.get("type") in ("user", "assistant", "tool_start")]
        old = self.agent
        if new["type"] in ("acp", "pi"):
            cls = PiAgent if new["type"] == "pi" else ACPAgent
            a = cls(new, self.workdir, session_id=self.id, **kw)
            a.events = list(history)                  # before_turn() reads them; _carry sends them with the message
            a._carry = any(e.get("type") in ("user", "assistant") for e in history)
        else:
            a = Agent(self.workdir, session_id=self.id, profile="work" if hid == "meshpool-work" else "code", **kw)
            a.messages = [a.messages[0]] + _messages_from_events(history)
            a.interactive = lambda: not self.scheduled and not getattr(self, "deleted", False)
            if hasattr(a, "plan"):
                a.plan = self.plan
        if model and hasattr(a, "model") and not getattr(a, "model", None):
            try:
                from meshpool_harness import providers as PV
                if not new.get("providers") or PV.split(model)[0] in new["providers"]:
                    a.model = model
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session.handoff")
        self._bind_always(a)                         # "Allow in this chat" goes with the chat, not the agent
        a.no_internet = self.no_internet
        self.agent, self.harness = a, new
        # the chat's chosen effort travels with it; Off does not go to an outside agent, which sends it as a level
        if self.effort and not (self.effort == "off" and new["type"] in ("acp", "pi")):
            try:
                self._apply_effort()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session.handoff")
        try:
            if hasattr(old, "close") and old is not a:
                old.close()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session.handoff")
        if self.cp:                                   # Meshpool's agent books by its tools, an outside agent by scan
            a_out = new["type"] in ("acp", "pi")
            a.checkpoint = None if a_out else self.cp
            if a_out:
                self.cp.mode = "scan"
            else:                                     # mid-turn: what the old agent, closed above, wrote is booked and its scan window
                try:                                  # closed. Left open, it marks what other chats here write as "another chat was working"
                    self.cp.to_journal()
                except Exception as _e:  # noqa: BLE001 - a checkpoint never stops the change of agent
                    swallowed(_e, "ui.agent_api.Session.handoff")
                    self.cp.mode = "journal"
        if new["type"] in ("acp", "pi"):
            if self.mcp:
                try:
                    self.mcp.close()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session.handoff")
                self.mcp = None
        elif self.mcp:
            a.mcp = self.mcp
        else:
            self._mcp_ready.clear()
            threading.Thread(target=self._start_mcp, daemon=True).start()
        a.save()
        write_meta(self.id, routed=hid, handoff=hid)
        if quiet:                                    # the caller says it in its own line: no "Using ..." line
            self.emit({"type": "status", "using": True, "text": f"Using {_short_harness(new['name'])}",
                       "moved": {"harness": hid, "reason": why}})
            return
        self.emit({"type": "status", "using": True, "text": f"Using {_short_harness(new['name'])}",
                   "handoff": {"harness": hid, "reason": why}})

    FALLBACK_LINE = "That way of working failed, so meshpool used its own agent."

    def _watch_outside(self, token) -> None:
        """An outside agent's turn (Codex, Pi, Hermes on the key endpoint): meshpool does not see its model calls, so a
        dead model service looked like a slow one ("Still waiting for the model (3 min)", Maya). When the agent has
        said nothing for MH_OUTSIDE_PROBE_S (15 s), the endpoint's address is checked with a plain connection: nothing
        answering (connection refused, a name that does not resolve) is the service-down line at once, the same line
        meshpool's own agent shows, and it says so again when the service answers. Never through a proxy (a direct
        connection there says nothing); never sends a request."""
        try:
            every = float(os.environ.get("MH_OUTSIDE_PROBE_S", "15") or 15)
        except ValueError:
            every = 15.0
        if every <= 0 or self.harness.get("provider") != "key":
            return
        try:
            from meshpool_harness import providers as PV
            base = PV.key_base()
        except Exception:  # noqa: BLE001
            return
        again = max(1, int(min(every, 10)))
        down, last = False, 0.0
        while (self._turn_id == token and getattr(self, "state", "idle") in _BUSY and not self._stop_req
               and self.harness.get("type") in ("acp", "pi")):
            time.sleep(min(0.5, every / 4))
            now = time.time()
            if (not down and now - getattr(self, "_last_ev_at", now) < every) or now - last < (again if down else every):
                continue
            last = now
            why = _unreachable(base)
            if why is None:
                return                                 # behind a proxy or not a plain address: nothing to tell
            if why and not down:
                down = True
                self.emit({"type": "status", "down": True, "text": f"The model endpoint isn't answering ({why}). "
                                                                   f"Checking again in {again} s. Press Stop to end."})
            elif not why and down:
                down = False
                self.emit({"type": "status", "down": False, "text": "The model endpoint is answering again."})

    def _fallback_prepare(self, caps: list, token) -> None:
        """meshpool's own agent took over a turn the outside engine failed (_engine_fallback): it gets what the turn
        set up for the engine (office tools, connectors, lane, spending task), and the open checkpoint turn becomes
        one its tools book, at the message it starts from, so Undo cuts its conversation there."""
        a = self.agent
        if hasattr(a, "usage_task"):
            a.usage_task = getattr(self, "_usage_task", None)
        if caps:
            self._office_ready(edit_only=list(caps) == ["edit"])
        self._wait_mcp(token)
        rr = getattr(self, "_turn_route", None)
        if rr is not None and hasattr(a, "lane"):
            a.lane = rr.lane if rr.lane != "chat" else "task"
        if hasattr(a, "_repair"):
            a._expect_gen = getattr(a, "_gen", 0)
        if self.cp and hasattr(a, "messages"):
            try:
                self.cp.to_journal(len(a.messages))
            except Exception as _e:  # noqa: BLE001 - a checkpoint never blocks the message
                swallowed(_e, "ui.agent_api.Session._fallback_prepare")

    def _engine_failure(self, ev0: int | None = None) -> str:
        """The error that ended this turn of an outside engine (Codex, Pi, Hermes) before it did any work: it could not
        start, or the model service answered its first call with an HTTP 4xx or 5xx, or nothing answered. "" when the turn
        did something (a step, a reply), was stopped, or did not fail that way."""
        if self.harness.get("type") not in ("acp", "pi"):
            return ""
        from meshpool_harness.core import errtext as ET
        with self.lock:
            evs = list(self.events[ev0:]) if ev0 is not None else []
        if any(e.get("type") in ("tool_start", "interrupted", "approval") or (
                e.get("type") == "assistant" and str(e.get("text") or "").strip()) for e in evs):
            return ""
        err = getattr(self.agent, "start_error", None) or getattr(self.agent, "turn_failed", None)
        if err:
            return str(err)
        for e in evs:
            raw = str(e.get("detail") or e.get("text") or "") if e.get("type") == "error" else ""
            if raw and ET.engine_failed(raw):
                return raw
        return ""

    def _auto_engine(self) -> bool:
        """This chat runs on the engine Auto chose (at the start, or when a message needed another agent), not on
        one the user picked."""
        m = read_meta(self.id)
        hid = self.harness.get("id")
        return bool(hid and m.get("routed") == hid and m.get("picked") != hid)

    def _engine_fallback(self, text: str, ev0: int | None = None) -> bool:
        """The outside engine Auto chose failed before doing any work (_engine_failure): the same message runs again on
        meshpool's own agent, with one plain line in the chat and the details in its fold; no engine name, no URL
        (Maya and Priya: "unexpected status 404 Not Found: ..., url: http://127.0.0.1:.../v1/responses", then a click
        on "Use meshpool Code instead" to get anything done). True when the chat moved and the caller should send the
        message again. Once per chat. An engine the user picked keeps its plain error and gets a one-click way to
        meshpool's own agent instead. Never raises."""
        try:
            raw = self._engine_failure(ev0)
            if not raw or self._stop_req or getattr(self, "_fallback_done", False):
                return False
            own = HR.builtin_for(self.kind) or "meshpool-code"
            failed = self.harness.get("id")
            if own == failed:
                return False
            if not self._auto_engine():
                self.emit({"type": "status", "using": True, "text": f"Using {_short_harness(self.harness['name'])}",
                           "back": {"harness": own, "name": HR.get(own)["name"]}})
                return False
            self._fallback_done = True
            from meshpool_harness.core import errtext as ET
            raw = HR.hide_keys(raw, self.harness, self.agent)
            plain, _ = ET.outside(raw)
            if not ET.is_raw(raw) and plain:
                plain = "It could not start."
            line = {"type": "status", "fallback": True, "text": self.FALLBACK_LINE, "detail": plain,
                    "raw": ET._redact(raw)[:2000]}
            if ev0 is not None:
                # The failed attempt (its copy of the message, the error, its turn end) goes: the chat shows the
                # message once, then the line under it, and the next agent's history carries it once. The line that
                # named the engine Auto chose stays where it is (positions never move) but no longer names it.
                with self.lock:
                    kept = []
                    for e in self.events[:ev0]:
                        if e.get("using") and not e.get("handoff") and (
                                (e.get("auto") or {}).get("harness") == failed or e.get("back")):
                            e = dict({k: v for k, v in e.items() if k != "back"}, text="Using meshpool")
                        kept.append(e)
                    self.events = [dict(e, i=i) for i, e in enumerate(kept)]
                    self._after_user = line
                self.epoch += 1                      # the page reloads the transcript instead of appending to it
                self._persist(running=True)
            else:
                self.emit(line)
            self.handoff(own, "the engine Auto chose failed", quiet=True)
            return True
        except Exception:  # noqa: BLE001 - the failed turn already told the user; nothing new may break it
            return False

    # ---- 0.0.10: checks, receipts, memory tracking, learning and insights around a turn. None of it may slow or
    # fail a turn: the slow parts run on a thread, every call is guarded.
    def _turn_begin(self):
        self._ck_run, self._ck_n = f"{self.id}:{int(self.t_turn)}", 0
        self._ck_shown = None                          # the footer this turn sent, for _recheck_footer
        if not getattr(self, "_awake", False):         # no idle sleep while this turn runs (awake.py)
            from meshpool_harness import awake as AW
            AW.hold()
            self._awake = True
        try:
            from meshpool_harness import checks as CK
            CK.begin(self._ck_run)
            self._ck_stop = threading.Event()

            def watch(run=self._ck_run, stop=self._ck_stop):
                while not stop.wait(1.5):
                    self._emit_checks(run)
            threading.Thread(target=watch, daemon=True, name="meshpool-checks").start()
        except Exception:  # noqa: BLE001
            self._ck_run = ""
        if self.incognito:
            try:
                from meshpool_harness import memstore as MS
                MS.incognito_begin(self.id)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session._turn_begin")

    def _emit_checks(self, run):
        try:
            from meshpool_harness import checks as CK
            evs = CK.events_for(run, since=self._ck_n)
            self._ck_n += len(evs)
            for e in evs:
                self.emit(e)
            if any(e.get("type") == "job_stage" for e in evs):
                a = getattr(self, "agent", None)      # an engine job that reports its stage is working, not stuck: the
                if a is not None:                     # agent's stall watch (core._stall_watch) counts it as activity
                    a._last_ev_at = time.time()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._emit_checks")

    def _turn_finish(self):
        if getattr(self, "_awake", False):
            from meshpool_harness import awake as AW
            AW.release()
            self._awake = False
        lease = getattr(self, "_lease", None)
        if lease:                                    # the run is over: its task may run again
            self._lease = None
            from meshpool_harness import assistant as AS
            AS.release(*lease)
        run = getattr(self, "_ck_run", "")
        if getattr(self, "_ck_stop", None):
            self._ck_stop.set()
        try:
            all_failed = self._turn_steps_all_failed()
        except Exception:  # noqa: BLE001 - a label never breaks a turn
            all_failed = 0
        if all_failed:
            # B9: the answer must not look like success over steps that all failed. The page puts a warning on the
            # answer and opens the steps; the done check below says it instead of "all good".
            # U2 (0.0.23 audit): said once, by this warning; no "Checked · none of the steps worked" line as well.
            n = all_failed
            self.emit({"type": "steps_failed", "n": n, "text": "None of the steps worked", "why": self._last_step_error(),
                       "summary": (f"{'The step' if n == 1 else f'All {n} steps'} in this turn failed, so anything the "
                                   "answer says was done did not happen. The steps above show what went wrong.")})
        else:
            try:
                unsaved = self._unsaved_steps()
            except Exception as _e:  # noqa: BLE001 - a label never breaks a turn
                unsaved = swallowed(_e, "ui.agent_api.Session._unsaved_steps")
            if unsaved:
                all_failed = len(unsaved)
                self.emit({"type": "steps_failed", "n": all_failed, "unsaved": True, "text": "Nothing was saved",
                           "why": self._last_step_error(unsaved), "summary": "Every step that should have saved a file failed, and no file "
                           "in the folder changed in this turn. The steps above show what went wrong."})
        if run:
            try:
                from meshpool_harness import checks as CK
                self._emit_checks(run)
                CK.end(run)
                sm = CK.summary(run)
                look = ""
                ll = getattr(self.agent, "last_look", None)           # the look of this turn: in the footer, not the reply
                if isinstance(ll, dict) and ll.get("turn") == getattr(self.agent, "_turn_no", 0) and ll.get("line") \
                        and ll.get("shown") != self._turn_id:
                    look = str(ll["line"]).split("\n\n")[0]
                    ll["shown"] = self._turn_id
                with self.lock:                              # the turn's own reply: an unsure one gets no "all good"
                    said = next((str(e.get("text") or "") for e in reversed(self.events)
                                 if e.get("type") == "assistant" and not e.get("look")
                                 and str(e.get("text") or "").strip()), "")
                short, full = CK.footer(look, sm, reply=[said, str(ll["line"]) if look else ""])
                if short and self._stopped_turn() and short.startswith("Checked"):
                    # QA report: a stopped check showed "stopped" beside "Checked". Stop ended the turn before the work
                    # and its checks were finished, so the footer says only that much.
                    short = "Stopped · checked only part of the work"
                    full = ("You stopped this turn, so the work and its checks did not finish. " + full).strip()
                if short and not all_failed:
                    # Lina, Priya (round 3): "Checked as ...: found nothing to fix." read as noise in the answer. One
                    # short muted line in the turn's footer ("Checked · all good"), the sentence and items in its fold.
                    # Something still to look at, or a check that could not run, gets the warning mark (0.0.23).
                    warn = bool(re.search(r"\bto look at\b|\bnot checked\b|^Not checked|^Stopped", short, re.I))
                    self.emit({"type": "checks_line", "text": short, "summary": full, "items": sm.get("items", []),
                               "details": sm.get("details", []), **({"look": look} if look else {}),
                               **({"warn": True} if warn else {})})
                    self._ck_shown = (run, int(sm.get("failed") or 0), len(sm.get("not_checked") or []), look,
                                      said, warn)
                    secs = float(os.environ.get("MH_FOOTER_RECHECK_S", "8") or 0)
                    if secs > 0:                         # a check that reports late still reaches the open chat
                        threading.Thread(target=self._recheck_footer, args=(secs,), daemon=True,
                                         name="meshpool-footer-recheck").start()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session._turn_finish")
            self._ck_run = ""
        try:                                         # phase 2: the slides this turn made, and the checks that ran
            self._deck_preview(run)
        except Exception as _e:  # noqa: BLE001 - a picture never breaks a turn
            swallowed(_e, "ui.agent_api.Session._turn_finish")
        if self.incognito:
            try:
                from meshpool_harness import memstore as MS
                MS.incognito_end(self.id)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session._turn_finish")

    def _deck_preview(self, run: str = "") -> None:
        """When this turn made or changed a deck (a slides job of this chat finished during it), the reply area shows
        its slides (thumbnails the job drew into its own folder) and the checks that ran, with what was not checked
        said plainly (checks.summary). The terminal prints one short line for it."""
        from meshpool_harness.agent import office_jobs as OJ
        got = OJ.turn_previews(self.id, float(getattr(self, "t_turn", 0) or 0) - 1)
        if not got:
            return
        sm = {}
        if run:
            from meshpool_harness import checks as CK
            sm = CK.summary(run)
        seen_decks: set = set()
        for g in got:                                    # newest first: a deck the turn built and then fixed shows once
            if Path(g["deck"]).name in seen_decks:
                continue
            seen_decks.add(Path(g["deck"]).name)
            if len(seen_decks) > 2:
                break
            rel = ""
            try:                                         # the deck's place in this chat's folder, for Open and Show
                rel = Path(g["deck"]).resolve().relative_to(Path(self.workdir).resolve()).as_posix()
            except (ValueError, OSError, AttributeError, TypeError):
                pass
            self.emit({"type": "deck_preview", "deck": Path(g["deck"]).name, "path": g["deck"], "rel": rel,
                       "slides": g.get("slides") or 0, "hidden": g.get("hidden") or 0, "images": g["images"], "why": g.get("why", ""),
                       "checks": str(sm.get("line") or ""), "not_checked": list(sm.get("not_checked") or []),
                       "failed": int(sm.get("failed") or 0), "details": list(sm.get("details") or [])[:6],
                       "alternatives": OJ.slide_alternatives(self.id, g.get("job", ""))})

    def _stopped_turn(self) -> bool:
        """The turn that just ended was ended by Stop. After Stop nothing more goes to a model for it: no learning
        call, no summary (QA report, Stop: one extra provider call after Stop in 20 of 20 timed stops)."""
        return bool(getattr(self, "_stop_req", False) or getattr(getattr(self, "agent", None), "_stop", False))

    def _after_turn(self, text: str, ev0: int, t0: float):
        text0 = text.split("\u200b")[0]
        stopped = self._stopped_turn()
        if not self.incognito and not stopped:
            try:                                    # facts an agent saved this turn: this chat is their source
                from meshpool_harness import memstore as MS
                MS.attribute_since(t0, self.id, text0)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session._after_turn")
            try:                                    # the learning loop: what the user taught goes to memory,
                from meshpool_harness import learn as LRN   # for this chat's next turn and every new chat
                LRN.after_turn_async(self.id, text, _last_reply(self.agent), on_learned=lambda got: self.emit(
                    {"type": "status", "text": "Noted for next time: " + "; ".join(got),
                     "undo": {"ids": list(LRN.LAST_IDS.get(self.id, []))}}))
            except Exception as _e:  # noqa: BLE001 - learning never touches the turn
                swallowed(_e, "ui.agent_api.Session._after_turn")
            try:                                    # Hermes's review loop: facts and skills from the whole turn
                from meshpool_harness import skill_learn as SL
                SL.review_async(self.id, list(getattr(self.agent, "messages", None) or []), text0,
                                on_learned=lambda lines: [self.emit({"type": "status", "text": x}) for x in lines
                                                          if not x.startswith(("Learned a skill", "Improved a skill"))])   # Memory, Learned lists them
            except Exception as _e:  # noqa: BLE001 - learning never touches the turn
                swallowed(_e, "ui.agent_api.Session._after_turn")
        try:                                        # the receipt: time, cost and the agent Auto chose
            from meshpool_harness import receipts as RC
            r = RC.receipt_for(self.id)
            if r:
                self.emit({"type": "task_receipt", **r})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._after_turn")
        threading.Thread(target=self._post_turn, args=(ev0, stopped), daemon=True,
                         name="meshpool-after-turn").start()

    def _recheck_footer(self, wait: float = 8.0) -> bool:
        """MP-04: a check that reports after the footer went out (a workbook's values filled in, a document's figures
        compared, a slow office job's last rule) used to show only after a reload. For a few seconds after the turn the
        record is read again; when it holds a new problem or a new "not checked", the footer is sent again with the
        warning, replacing the first. True when it was."""
        shown = getattr(self, "_ck_shown", None)
        if not shown:
            return False
        run, failed0, skipped0, look, said, warn0 = shown
        from meshpool_harness import checks as CK
        end = time.time() + wait
        while True:
            sm = CK.summary(run)
            if int(sm.get("failed") or 0) > failed0 or len(sm.get("not_checked") or []) > skipped0:
                short, full = CK.footer(look, sm, reply=[said])
                if not short:
                    return False
                self._ck_shown = (run, int(sm.get("failed") or 0), len(sm.get("not_checked") or []), look, said, True)
                self.emit({"type": "checks_line", "text": short, "summary": full, "items": sm.get("items", []),
                           "details": sm.get("details", []), "update": True,
                           **({"look": look} if look else {}), "warn": True})
                return True
            if time.time() >= end:
                return False
            time.sleep(0.5)

    def _post_turn(self, ev0: int, stopped: bool = False):
        """Off the turn's path: register files made, summarise an idle chat, look for an insight to show."""
        try:
            if not self.incognito:
                from meshpool_harness import artifacts_registry as AR
                from meshpool_harness.ui import workbench as W
                root = Path(self.workdir).resolve()
                with self.lock:
                    evs = list(self.events[ev0:])
                made = W.outputs_from(evs, [], root)
                for o in made:
                    if o["path"].lower().endswith((".pptx", ".xlsx", ".docx")):
                        try:
                            AR.register(str(root / o["path"]), self.id, incognito=self.incognito)
                        except Exception as _e:  # noqa: BLE001 - one file the registry refuses never skips the title
                            swallowed(_e, "ui.agent_api.Session._post_turn")
                self._title_after_reply()
                self._retitle(None, evs)
                self._missing_workbook(made)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._post_turn")
        try:
            from meshpool_harness import summaries as SU
            if not self.incognito and not stopped:            # a summary is a model call: none after Stop
                SU.on_idle_async(self.id)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._post_turn")
        try:
            from meshpool_harness import insights as IN
            if not self.incognito and hasattr(IN, "scan_after_turn"):
                for c in IN.scan_after_turn(self.id) or []:
                    self.emit({"type": "insight", "card": c})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._post_turn")

    def _key_problem(self) -> str:
        """A masked or mangled key: one clear message for every agent ("" when the key looks usable)."""
        try:
            from meshpool_harness import providers as PV
            if self.harness.get("type") != "auto" and PV.split(getattr(self.agent, "model", None) or "")[0] == "key":
                return PV.key_problem(PV.key())
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._key_problem")
        return ""

    def _wait_mcp(self, token: int):
        """A message sent while the MCP servers still start (up to 45 s) is accepted; its turn waits here, on the turn's
        own thread, until they are up, so the agent has its tools. Stop ends the wait."""
        if self.harness.get("type") in ("acp", "pi"):
            return
        ready = getattr(self, "_mcp_ready", None)
        if ready is None or ready.is_set():
            return
        end = time.time() + float(os.environ.get("MH_MCP_START_S", "45")) + 5
        while not ready.wait(0.2):
            if self._stop_req or self._turn_id != token or time.time() > end:
                break

    def _start_turn(self, text: str, images: list | None, token: int | None = None, cont: bool = False,
                    taken: bool = False):
        """_run_turn, for a turn taken with a token: when its thread cannot even start (the computer is out of threads
        or memory, the folder's drive went away) the turn ends and the error reaches the sender. The chat used to stay
        on "working" for good, and Stop could not end it. taken: a message accepted earlier (the queue): its sender is
        gone, so the chat shows it and says why."""
        try:
            self._run_turn(text, images, token, cont)
        except Exception as e:
            with _ACTIVE_LOCK:
                for folder in [k for k, users in _ACTIVE.items() if self in users]:
                    _ACTIVE[folder].discard(self)
                    if not _ACTIVE[folder]:
                        del _ACTIVE[folder]
            if taken and text not in (GOAL_NEXT, RESUME_NEXT):
                try:
                    self.emit({"type": "user", "text": text.split("\u200b")[0].strip(),
                               "images": [str(i.get("name") or "image") for i in images or []]})
                    self.emit({"type": "error", "text": f"This message could not run: {_why(e)}"})
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn")
            if token is not None:
                self._end_turn(token, True)
            if not taken:
                raise

    def _run_turn(self, text: str, images: list | None, token: int | None = None, cont: bool = False):
        """Run one turn (`cont`: a continuation - goal next turn, resume after an outage - keeps the usage task of the
        message that began the work, so the spending limit covers the whole goal). Run one turn on its own thread. `token` is the turn this message was given by _claim_turn (send, or
        _end_turn handing over to the next message); everything slow (key check, capability wait, MCP wait,
        checkpoint) happens inside it, and every way out of the thread ends it with _end_turn."""
        if token is None:
            token = self._claim_turn()
            if token is None:
                return
        try:
            goal_on = self._goal_turn_start(text)    # goal mode: this turn works toward the goal under its budgets
        except Exception:  # noqa: BLE001 - a goal problem never blocks a message
            goal_on = self._goal_turn = False
        if goal_on:
            self._usage_task = self._goal_task_for(self.gs)   # one task, and its money limit, for the whole goal
        elif not (cont and getattr(self, "_usage_task", None)):
            self._usage_task = usage.start_task(chat=self.id, label="scheduled" if self.scheduled else "task")
        if hasattr(self.agent, "usage_task"):
            self.agent.usage_task = self._usage_task          # the agent (or harness) records its calls in this task
        ev0 = len(self.events)
        root = str(Path(self.workdir).resolve()) if self.workdir else ""
        with _ACTIVE_LOCK:
            others = _ACTIVE.setdefault(root, set()) - {self}
            self._turn_shared = bool(others)
            for o in others:
                o._turn_shared = True
            _ACTIVE[root].add(self)
        self._turn_n = None

        def stopped_before_start():                  # Stop pressed before the agent started: never start it
            if not self._stop_req:
                return False
            if text in (RESUME_NEXT, GOAL_NEXT):         # meshpool's own words to go on: the person never wrote them
                self.emit({"type": "interrupted", "text": "Stopped. Send a message to continue."})
                return True
            self.emit({"type": "user", "text": text.split("\u200b")[0].strip(), "images": []})
            self.emit({"type": "interrupted", "text": "Stopped before it started. Your message is kept "
                                                      "above; send it again to run it."})
            return True

        def go():
            nonlocal text
            synthetic, cp_begun, nxt, rules_rec = False, False, None, None
            try:
                try:
                    C.load_into_env(override=True)      # newest settings (model, key) for this turn
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                bad = self._key_problem()
                if bad:
                    self.emit({"type": "user", "text": text, "images": []})
                    self.emit({"type": "error", "text": bad})
                    synthetic = True
                    return
                text, asked = CARRY.settle(self, text, token)     # a step nobody is sure of: the person is asked first
                caps = self._capability_turn(text)
                self._read_ahead(text)
                self._wait_mcp(token)
                if stopped_before_start():
                    synthetic = True
                    return
                if hasattr(self.agent, "plan"):
                    changed = bool(self.agent.plan) != self.plan
                    self.agent.plan = self.plan
                    if changed and hasattr(self.agent, "apply_mode"):
                        self.agent.apply_mode()      # an agent with its own modes (Codex): the mode the turn runs in
                WAIT.give(self, text)                    # what was added before meshpool closed and never read
                idx = len(self.agent.messages) if self.harness["type"] not in ("acp", "pi") else None
                files, files_note, files_rec = {}, "", None
                try:                                     # before the checkpoint: these copies are no change of the turn
                    files, files_note, files_rec = self._project_files()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                if self.cp:
                    cp_begun = True
                    try:
                        from meshpool_harness.ui import workbench as WB
                        t = self.cp.begin_turn(text.strip().splitlines()[0] if text.strip() else "Images", idx,
                                               event_index=ev0, named=WB.named_there(text, self.cp.root))
                        self._turn_n = (t or {}).get("n")
                        self._attach_to_turn(self._turn_n)
                        if t is None and self.cp.disabled and not getattr(self, "_cp_noted", False):
                            self._cp_noted = True          # say it once per thread, not on every turn
                            self.emit({"type": "status", "text": self.cp.disabled})
                    except Exception as e:  # noqa: BLE001
                        self.emit({"type": "status", "text": f"Could not record a checkpoint: {e}"})
                if images:                              # reading a scan takes seconds: the message shows first (qa1-001)
                    self._pre_user(text, images)
                try:                                 # Chat mode, not the Code tab: the agent reads office files with
                    self.agent.chat_mode = read_meta(self.id).get("code_mode") is not True   # read_document
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                body = self._body(text, images) + asked
                from meshpool_harness.ui import bundle_api as BA
                body += BA.note(self, text)             # "zip these": hidden, the app makes the zip
                body += self._deck_followup(text)       # the chat's deck as it is now, and its tools
                body += self._brief_note(text)          # what the attached brief asks for, and its lengths
                own_text = self._chat_text()
                from meshpool_harness import dcf_agent as DCFA
                asked_for = self._ask_behind(text)      # "resume" keeps the request's own notes
                agent_own = self.harness.get("id") == DCFA.agent() and DCFA.wants(asked_for, caps or [])
                if caps and own_text:                   # a file is asked for: what is special about this kind
                    from meshpool_harness import chat_text as CHAT
                    from meshpool_harness.agent import toolset as TS
                    body += TS.note(text) or CHAT.file_note(caps, asked_for)      # another format of a file that is there
                elif caps and not agent_own:            # a file the agent can make: say so, with the tools
                    from meshpool_harness import capabilities as CAP
                    body += CAP.note(caps, self.harness, asked=text)
                if images and own_text:                 # figures in a photo: read twice
                    from meshpool_harness import chat_text as CHAT
                    body += CHAT.picture_note("(OCR)]" in body)
                if agent_own:                           # hidden: the DCF, deck, Word or Excel checklist for Hermes
                    body += "\n\n\u200b" + DCFA.hidden_note(asked_for, caps or []).strip()
                if caps and not own_text:               # every other agent, every office turn: the owner's working rules
                    from meshpool_harness import capabilities as CAP
                    body += CAP.work_rules(chat=self._goal_mode() != "code")   # an imported Code chat has no code_mode mark
                from meshpool_harness import pace as PACE
                quick = (not self.plan and not self.scheduled and not self.goal
                         and PACE.classify(text, bool(images), goal=goal_on) == "quick"    # goal turns: deep work
                         and not self._about_files())
                self._turn_route = None
                try:                                    # per message: the lane (and, on Auto, the fast model)
                    from meshpool_harness import hrouter as HRR
                    rr = HRR.route(text, kind=self.kind, workdir=self.workdir)
                    self._turn_route = rr
                    quick = quick and rr.lane == "chat"   # the router moved it to a task (a deliverable asked for):
                    #                                       no quick wrap either
                    if hasattr(self.agent, "lane"):
                        self.agent.lane = "chat" if quick and rr.lane == "chat" else rr.lane if rr.lane != "chat" \
                            else "task"
                    pending = getattr(self, "route_addon", "")
                    if pending and self.harness["type"] in ("acp", "pi"):
                        self.route_addon = ""           # an outside agent: the method rides on its first message
                        body += "\n\n\u200b" + pending.strip()
                except Exception as _e:  # noqa: BLE001 - routing never blocks a message
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                u0 = dict(getattr(self.agent, "usage", {}) or {})
                if goal_on:
                    body += self._goal_body()           # the goal, the frozen rubric, the last findings
                if quick:
                    body += PACE.NOTE                   # hidden in the chat; a small budget for a quick request
                    if hasattr(self.agent, "pace_deadline"):
                        self.agent.pace_deadline = time.time() + PACE.QUICK_S
                    elif self.harness["type"] == "pi" and hasattr(self.agent, "nudge"):
                        threading.Thread(target=self._pi_quick_wrap,
                                         args=(self.agent, self.t_turn, agent_token(self.agent), None, token), daemon=True).start()
                elif hasattr(self.agent, "pace_deadline"):
                    self.agent.pace_deadline = 0
                commits: list = []                   # what this turn used up: spent only once it really starts (M20-03)
                rules_note, lost = "", False
                try:
                    rules_note, rules_rec, lost = self._project_rules()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                if self.ctx_pending:
                    try:
                        from meshpool_harness import assistant as AS
                        m0 = read_meta(self.id)
                        pid = m0.get("project_id") or ""
                        ex = list(m0.get("memory_exclude") or [])
                        outside = self.harness.get("type") in ("acp", "pi")
                        tools = "all"                  # which Meshpool tools this agent has (names only those)
                        if outside:
                            tools = "deferred" if self.harness.get("type") == "pi" else (
                                "all" if not self.harness.get("lean") else "none")
                        elif own_text:                 # a tool named that is not there gets searched for on the disk
                            tools = "chat"             # (pdf_report: view_output, 42 calls against Codex's 10)
                        body += "\n\n\u200b" + AS.context_block(
                            text, self.workdir, pid, chat_id=self.id, incognito=self.incognito, exclude=ex,
                            lookup=not m0.get("project_unbound"), rules=outside, tools=tools,
                            chat=m0.get("code_mode") is not True,     # Chat mode: plain outcomes, not code
                            files=files,
                            names=None if outside or own_text or not hasattr(self.agent, "note_tools") else
                            self.agent.note_tools(text),
                            data_rule=outside or not own_text and bool(getattr(self.agent, "_style", lambda: False)()),
                            # Pi: the office rules ride on the message that asks for a file (capabilities.note),
                            # not on every chat's first message
                            # A Code chat of meshpool's own agent gets them with a message about an office file
                            # (core.send, a moment from now): no tool is named before it is there.
                            office=tools == "all" and (outside or self.agent.profile != "code" or bool(caps) or bool(
                                re.search(r"\.(?:docx?|xlsx?|pptx?|pdf)\b", asked_for, re.I)))
                            or bool(getattr(self.agent, "office_on", False)) and not caps)

                        def spend_ctx(pid=pid, ex=ex):
                            self.ctx_pending = False
                            write_meta(self.id, ctx_pending=False, memory_exclude_sent=ex,
                                       **({"project_ctx": pid} if pid else {}))
                        commits.append(spend_ctx)
                    except Exception:  # noqa: BLE001
                        self.ctx_pending = False
                else:                               # a chat moved into a project later gets the project once, next turn
                    try:
                        m = read_meta(self.id)
                        pid = m.get("project_id") or ""
                        moved = bool(pid and m.get("project_ctx") != pid)
                        if lost and not moved and not self.incognito:      # the message that brought the project was taken back
                            moved, pid = True, rules_rec[-1][1]
                        if rules_note and not (moved and "\n" in rules_note):     # the block below has the new ones
                            body += "\n\n\u200b" + rules_note
                        if moved:
                            from meshpool_harness import assistant as AS
                            files_note = ""          # the list says it all
                            pb = AS.project_block(pid, text, m.get("memory_exclude") or [], files)
                            if pb:
                                body += "\n\n\u200b" + pb
                            commits.append(lambda pid=pid: write_meta(self.id, project_ctx=pid))
                        if files_note:              # a file of the project was replaced or added since the last message
                            body += "\n\n\u200b" + files_note
                    except Exception as _e:  # noqa: BLE001
                        swallowed(_e, "ui.agent_api.Session._start_turn.go")
                if rules_rec is not None and rules_rec != read_meta(self.id).get("project_rules"):
                    commits.append(lambda: write_meta(self.id, project_rules=rules_rec))
                if files_rec is not None and files_rec != (read_meta(self.id).get("project_files") or {}):
                    commits.append(lambda: write_meta(self.id, project_files=files_rec))
                try:                                    # what Undo did since the last message (note_undo)
                    un = str(read_meta(self.id).get("undo_note") or "")
                    if un:
                        body += "\n\n\u200b" + un
                        commits.append(lambda: write_meta(self.id, undo_note=""))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                try:                                    # facts the user left out of this chat after its start
                    if not self.ctx_pending:
                        m1 = read_meta(self.id)
                        ex, sent = list(m1.get("memory_exclude") or []), list(m1.get("memory_exclude_sent") or [])
                        if set(ex) - set(sent):
                            from meshpool_harness import memstore as MS
                            gone = [f["text"] for f in map(MS.get, set(ex) - set(sent)) if f]
                            if gone:
                                body += ("\n\n\u200b" + "The user left these out of this chat. Ignore them from now on:\n"
                                         + "\n".join("- " + g for g in gone))
                            commits.append(lambda ex=ex: write_meta(self.id, memory_exclude_sent=ex))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                try:                                    # preferences learned after the last turn apply now
                    from meshpool_harness import learn as LRN
                    lines = LRN.peek(self.id)
                    if lines:
                        body += "\n\n\u200b" + LRN.note(lines)
                        commits.append(lambda lines=lines: LRN.commit(self.id, lines))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                try:                                    # a style rule the user set in this chat ("no gray text ever")
                    from meshpool_harness import chat_rules as CR   # holds for every later turn, and is checked
                    rules = CR.remember(self.id, text, write_meta)
                    self.agent.chat_rules = rules        # the look step measures them on what the turn made
                    if rules:
                        body += CR.SEP + CR.note(rules)
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                # The Stop generation of the agent that will run the turn (a handoff above may have replaced it):
                # a Stop from here on either trips the check below or changes the generation send() checks.
                gen0 = getattr(self.agent, "_gen", 0)
                if stopped_before_start():          # Stop pressed while the checkpoint was taken
                    synthetic = True
                    return
                for spend in commits:
                    try:
                        spend()
                    except Exception as _e:  # noqa: BLE001
                        swallowed(_e, "ui.agent_api.Session._start_turn.go")
                self._turn_begin()
                if self.harness.get("type") not in ("acp", "pi"):
                    self._model_follows_endpoint()
                if self.harness.get("type") not in ("acp", "pi") and hasattr(self.agent, "_repair"):
                    self.agent._expect_gen = gen0     # a Stop since the message was taken ends this turn at once
                elif self.harness.get("type") in ("acp", "pi"):
                    threading.Thread(target=self._watch_outside, args=(token,), daemon=True).start()
                if images:
                    self.agent.send(body, images=images)
                else:
                    self.agent.send(body)
                if self._engine_fallback(text, ev0):   # the engine Auto picked failed before any work: run it here
                    self._fallback_prepare(caps, token)
                    if images:
                        self.agent.send(body, images=images)
                    else:
                        self.agent.send(body)
                try:
                    from meshpool_harness.hrouter import outcomes as OUT
                    OUT.log_turn(self, getattr(self, "_turn_route", None), u0, ev0=ev0,
                                 turn=self._turn_n if self._turn_n is not None
                                 else sum(1 for e in self.events if e.get("type") == "user" and not e.get("steer")))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
                self._after_turn(text, ev0, self.t_turn)
            except Exception as e:  # noqa: BLE001 - a bug here must end in a message, not a chat stuck on working
                try:
                    with self.lock:
                        shown = any(x.get("type") == "user" for x in self.events[ev0:])
                    if not shown:
                        if rules_rec:                # it never reached the model: the next message brings them again
                            n = sum(e0.get("type") == "user" for e0 in list(self.events))
                            write_meta(self.id, project_rules=[x for x in rules_rec if x[0] < n])
                        self.emit({"type": "user", "text": text.split("\u200b")[0].strip(), "images": []})
                    from meshpool_harness.core import errtext as ET
                    error = HR.hide_keys(e, self.harness, self.agent, 2000)
                    plain, raw = ET.outside(error)
                    self.emit({"type": "error", "text": f"This message could not run: {(plain or error)[:300]}",
                               **({"detail": raw} if raw else {})})
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._start_turn.go")
            finally:
                try:
                    nxt = self._turn_epilogue(root, ev0, cp_begun)
                except Exception:  # noqa: BLE001
                    nxt = None
                self._end_turn(token, synthetic, nxt)
        threading.Thread(target=go, daemon=True).start()

    def _turn_epilogue(self, root: str, ev0: int, cp_begun: bool):
        """What runs after a turn, however it ended. Each step is guarded alone: one failing (a full disk, a locked
        file) never skips the rest. Returns the goal or auto-resume follow-up (message, images), or None."""
        def guard(fn, *a):
            try:
                return fn(*a)
            except Exception:  # noqa: BLE001
                return None
        again = guard(self._dcf_net, ev0) or None    # a DCF asked for and no workbook written: meshpool builds it,
        # then the agent gets one short turn to research the open inputs and rebuild (dcf_net.fill_next)
        again = again or guard(self._file_net, ev0)  # a file asked for and none saved: once more, then it is said
        if not again:
            guard(self._job_failed, ev0)             # a deck or workbook build that ended without its file says so
        guard(self._finish_values)                   # before the checkpoint closes: the write is booked to this turn
        guard(self._turn_finish)
        with _ACTIVE_LOCK:
            _ACTIVE.get(root, set()).discard(self)
            if not _ACTIVE.get(root):
                _ACTIVE.pop(root, None)              # not every folder ever worked in
        if self.cp and cp_begun:
            guard(self._end_cp_turn)
        while (not getattr(self.agent, "_stop", False) and not self._stop_req and hasattr(self.agent, "has_steers")
               and guard(self.agent.has_steers)):         # added with Enter just as the turn ended: answer it now
            try:
                self._resume_steers()
            except Exception as e:  # noqa: BLE001
                guard(self.emit, {"type": "error", "text": str(e)})
                break
        guard(lambda: write_meta(self.id, model=getattr(self.agent, "model", None), plan=self.plan))
        stopped = getattr(self.agent, "_stop", False) or self._stop_req
        with self.lock:                              # a message waiting to run: it goes first, the goal waits
            waiting = bool(self._after_stop) or bool(self.queue)
        if stopped and self.gs is not None and getattr(self, "_goal_turn", False):
            guard(self._goal_stopped, ev0)           # Stop in a goal turn: counted, and the goal pauses
        elif stopped and self.gs is not None and self.gs.get("status") in ("working", "checking"):
            guard(self._goal_stopped, ev0, False)    # a goal frozen while this turn ran: it pauses, nothing is counted
        if waiting or stopped:
            return None
        if self.goal or (self.gs is not None and self.gs.get("status") in ("working", "checking")):
            return guard(self._goal_next, ev0)       # these take self.lock themselves: never called under it
        if again:
            return again
        return guard(self._resume_next, ev0)

    def _end_turn(self, token: int, synthetic: bool = False, nxt=None, notice: bool = True):
        """The only way a turn ends. A stale token is ignored. A turn that opened (a "user" event) but never
        closed gets a synthetic turn_end, so the saved transcript never says it is still running. Then, under the
        lock: the next message (sent after Stop, then the queue, then the goal / auto-resume follow-up `nxt` the
        caller decided) takes over as a new turn, or the chat goes idle. Approvals this turn left open are closed."""
        if token != self._turn_id:
            return
        self._retry_open = False                     # no retry_ok for a turn that ends in an error
        try:
            if synthetic or getattr(self, "_turn_open", False):
                self.emit({"type": "turn_end", "synthetic": True})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._end_turn")
        item, skip_late = None, False
        while True:
            with self.lock:
                if token != self._turn_id:
                    return
                agent = self.agent
                stopped = getattr(agent, "_stop", False)
                late = (not skip_late and not stopped and not self._stop_req and hasattr(agent, "has_steers")
                        and agent.has_steers())
                if not late:
                    if self._after_stop:             # sent after Stop: always runs, as its own turn
                        self._box().move("after", "start")
                        items, self._after_stop = self._after_stop, []
                        item = (MF.together([t for t, _ in items]), [im for _, ims in items for im in (ims or [])])
                    elif getattr(self, "queue", None):   # Stop clears the queue: what is in it now was sent after Stop
                        self._box().move("queue", "start")
                        items, self.queue = self.queue, []
                        item = (MF.together([t for t, _ in items]), [im for _, ims in items for im in (ims or [])])
                        if stopped and self.harness.get("type") == "acp":
                            item = (item[0] + self._STOPPED_NOTE, item[1])
                    elif nxt and not stopped and not self._stop_req:
                        item = nxt
                    for p in getattr(self, "pendings", {}).values():  # a card of this turn nobody can answer any more
                        if p.get("in_turn") and p.get("token") == token and not p.get("answered"):
                            p["decision"], p["closed"] = "no", True
                            p["ev"].set()
                    if self._interrupting == token:
                        self._interrupting = None
                    if item:
                        self._turn_id += 1
                        new = self._turn_id
                        self.state, self._stop_req, self._was_stopped = "working", False, False
                        self.t_turn = time.time()
                    else:
                        took = time.time() - getattr(self, "t_turn", time.time())
                        self.state = "idle"
                        self._box().drop("start")    # nothing starts any more
                    break
            try:
                self._resume_steers()
            except Exception as e:  # noqa: BLE001
                skip_late = True
                try:
                    self.emit({"type": "error", "text": str(e)})
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._end_turn")
        if item:
            try:
                self.emit({"type": "queued", "text": "", "n": 0})
                self._start_turn(item[0], item[1] or None, new,
                                 cont=item[0] in (GOAL_NEXT, RESUME_NEXT), taken=True)   # stays "working": straight into the next one
            except Exception:  # noqa: BLE001
                self._end_turn(new, True)
        elif notice and not synthetic:
            self._turn_done_notice(took)

    def _turn_done_notice(self, took: float):
        """After a turn that went idle: mark the chat unread and, for a long or scheduled one, tell the user."""
        try:
            if not getattr(self, "deleted", False):
                write_meta(self.id, unread=True)     # cleared by the page when the chat is opened
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._turn_done_notice")
        try:
            if (self.scheduled or took > 45) and not getattr(self.agent, "_stop", False):
                last = next((e.get("text") for e in reversed(self.events)
                             if e.get("type") == "assistant" and e.get("text")), "") or "Finished."
                _notify(("Done: " if not self.scheduled else "Scheduled task done: ")
                        + (self.agent.title or "task")[:60], last.strip()[:200])
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._turn_done_notice")

    def _file_net(self, ev0: int):
        """A message that asked for a workbook, Word document, deck or PDF, and a turn that saved none (file_net.py):
        an outside agent is sent back once to save it (returns the follow-up turn); if it still saves nothing, the user
        is told so. None when nothing is missing."""
        from meshpool_harness import file_net as FN
        if not FN.on() or getattr(self.agent, "_stop", False) or self._stop_req or self.goal or (
                self.gs is not None and self.gs.get("status") in ("working", "checking")):
            return None
        with self.lock:
            evs = list(self.events[ev0:])
        out = _turn_outcome(evs)
        if out["interrupted"] or out["error"]:
            return None
        said = next((str(e.get("text") or "") for e in evs if e.get("type") == "user"), "").split("\u200b")[0].strip()
        retry = said.startswith(FN.WRITE_NEXT)
        if not retry:
            self._file_net_ask, self._file_net_since = said, getattr(self, "t_turn", time.time())
        ask = getattr(self, "_file_net_ask", "") or ""
        kinds = FN.wanted(ask)
        if not kinds or FN.asks_back(out["reply"]):
            return None
        folder = Path(self.cp.root if self.cp else self.workdir)
        wrote = self.cp.turn_written() if self.cp else None
        if retry or wrote is None:                   # the first turn's files too, or no journal to ask
            wrote = list(wrote or []) + FN.written_since(folder, getattr(self, "_file_net_since", time.time()))
        gone = FN.missing(kinds, wrote)
        if not gone:                                 # a file of that kind is there; is every file the reply names?
            lost = [] if retry or isinstance(self.agent, Agent) else FN.named_not_saved(evs, kinds)
            if lost:
                self.emit({"type": "status", "text": f"{', '.join(lost)} was not saved: asking the agent to save it."})
                return (FN.WRITE_NEXT + f" Your reply names {', '.join(lost)}, and no such file is on disk.", None)
            return None
        # meshpool's own agent already sends a turn back in its loop (a file named but not on disk, a command for an
        # answer, a deliverable not written) and says what it could not confirm: nothing more is done about it here
        inside = isinstance(self.agent, Agent)
        if not retry and not inside:
            twice = {self._JOB_KIND.get(r["engine"]) for r in self._failed_jobs() if r.get("retried")}
            if "presentation" in twice & set(gone):
                twice.add("pdf")                     # "a deck, exported as PDF": made from the deck
            if set(gone) <= twice:                   # meshpool already ran these builds twice: not two more runs of
                return None                          # each at the user's cost; _job_failed says why there is no file
            self.emit({"type": "status", "text": "No file was saved for this request: asking the agent to save it."})
            return (FN.WRITE_NEXT, None)
        left = [FN.WORDS[k] for k in gone]
        if left and not inside and not self._failed_jobs():     # a build that failed is said by _job_failed, with why
            self.emit({"type": "error", "text": f"No {' or '.join(left)} was saved for this request. Send it again, "
                                                "or switch the model or agent and send it again."})
        return None

    _JOB_KIND = {"slides": "presentation", "sheets": "spreadsheet"}      # an engine -> the kind of file it makes (file_net)

    def _failed_jobs(self) -> list[dict]:
        """This chat's builds that ended without a file since its message was sent, the save-it-now turn included."""
        from meshpool_harness import file_net as FN
        from meshpool_harness.agent import office_jobs as OJ
        with self.lock:
            said = next((str(e.get("text") or "") for e in reversed(self.events) if e.get("type") == "user"), "")
        since = float(getattr(self, "t_turn", 0) or 0)
        if said.startswith(FN.WRITE_NEXT):
            since = min(since, float(getattr(self, "_file_net_since", since)))
        return OJ.failed_jobs(self.id, since - 1)

    def _job_failed(self, ev0: int) -> None:
        """A build of this turn ended without its file: the chat says so and why, whatever the reply says (0.0.52).
        Not when the turn got such a file after all, when it was stopped, or when the reply asks the user something."""
        from meshpool_harness import file_net as FN
        if getattr(self.agent, "_stop", False) or self._stop_req:
            return
        with self.lock:
            evs = list(self.events[ev0:])
            shown = {e.get("job") for e in self.events if e.get("type") == "error" and e.get("job")}
        out = _turn_outcome(evs)
        if out["interrupted"] or out["error"] or FN.asks_back(out["reply"]):
            return
        got = {Path(str(f.get("name") or f.get("path") or "")).suffix.lower()
               for e in evs if e.get("type") == "files" for f in e.get("files") or [] if f.get("new", True)}
        got |= {Path(w).suffix.lower() for w in (self.cp.turn_written() if self.cp else None) or []}
        rows = [r for r in self._failed_jobs() if not got & set(FN.KINDS.get(self._JOB_KIND.get(r["engine"], ""), ()))]
        last = {r["engine"]: r for r in rows}             # one line per kind of file: the last try
        for r in last.values():
            if r["job"] not in shown:
                self.emit({"type": "error", "text": r["error"], "job": r["job"]})

    def _dcf_net(self, ev0: int):
        """A turn that asked for a DCF and ended without a DCF workbook gets one built by meshpool with the DCF kit
        (dcf_net.py), booked to this turn. 0.0.35: a 2h45 run ended with "So no file exists yet." Returns the follow-up
        turn that fills its open points (message, None), once per request, or None."""
        if getattr(self.agent, "_stop", False) or self._stop_req:
            return None
        from meshpool_harness import dcf_agent as DCFA
        from meshpool_harness import dcf_net as NET
        with self.lock:
            evs = list(self.events[ev0:])
        raw = next((str(e.get("text") or "") for e in evs if e.get("type") == "user"), "").split("\u200b")[0]
        if getattr(self, "plan", False):
            return None                                 # plan mode writes nothing, the net included
        out = _turn_outcome(evs)
        if out["error"] is not None and not out["reply"].strip():
            return None                                 # the turn failed (credit, outage): the error says so, no net
        behind = getattr(self, "_ask_behind", None)
        ask = behind(raw) if behind else raw            # a typed "resume" carries the DCF request on
        folder = Path(self.cp.root if self.cp else self.workdir)
        took = time.time() - getattr(self, "t_turn", time.time())
        if not out["reply"].strip() and not any(
                e.get("type") == "assistant" and str(e.get("text") or "").strip() for e in evs):
            took = max(took, NET.LONG_TURN)             # it ended in silence: failed, however short (0.0.36 DCF)
        need = NET.needed(folder, DCFA.asks(ask), took)
        if need is False:
            return ""
        self.emit({"type": "status", "text": "No model file was written: meshpool is building the DCF workbook."})
        try:
            res = NET.build(folder, need if isinstance(need, Path) else None, ask,
                            own=self.cp.own_write if self.cp else None)
        except Exception as e:  # noqa: BLE001 - said, never a stuck turn
            from meshpool_harness.core import errtext as ET
            error = HR.hide_keys(e, getattr(self, "harness", None), self.agent, 2000)
            plain, raw = ET.outside(error)
            self.emit({"type": "error", "text": f"meshpool could not build the DCF workbook either: {plain or HR.hide_keys(e, getattr(self, 'harness', None), self.agent)}",
                       **({"detail": raw} if raw else {})})
            return ""
        self.emit({"type": "status", "text": NET.message(res)})
        if raw.strip().startswith(NET.FILL_TAG) or self.goal or (
                self.gs is not None and self.gs.get("status") in ("working", "checking")):
            return None                               # once per request; a goal has its own next turn
        nxt = NET.fill_next(res)
        return (nxt, None) if nxt else None

    def _finish_values(self) -> int:
        """meshpool's finish hook for every harness: workbooks this turn wrote whose formulas have no stored results
        get them (xl_values.fill), booked to the turn like any write. meshpool's own agent already does it when it
        answers (agent/core._cache_formula_values); an outside agent (Codex, Pi, Hermes) did not, and Priya's
        Codex-made workbook was saved with no totals showing. Only files the turn wrote: one it only read is never
        rewritten. Returns how many cells were filled."""
        if os.environ.get("MH_CACHE_FORMULAS", "1") == "0" or not self.cp:
            return 0
        wrote = self.cp.turn_written()
        if not wrote:
            return 0
        from meshpool_harness import seen_files as SF
        from meshpool_harness import xl_keep, xl_values
        n, chat = 0, self.cp.store.parent.name
        for rel in wrote[:200]:
            p = Path(self.cp.root) / rel
            if p.suffix.lower() != ".xlsx" or p.name.startswith("~$") or not p.is_file():
                continue
            if self.cp.left_so(p) is False:     # changed by somebody else since: booked here, Undo would take it back
                continue
            with self.cp.own_write(p):
                try:                            # a reference typed as text ('Valuation!$B$58') becomes its formula first
                    known = SF.as_noted(chat, p)
                    if xl_values.link_text_refs(p):         # the next edit by address is of this file, not of somebody else's
                        SF.scripted(chat, [p], known)
                except Exception as _e:  # noqa: BLE001 - the fill still runs
                    swallowed(_e, "ui.agent_api.Session._finish_values.link")
                kept: list = []
                n += xl_values.fill(p, before=xl_keep.before_turn(self.cp, p), notes=kept)
            for text in kept:
                self.emit({"type": "status", "text": text})
        return n

    def _close_cut_off_turn(self):
        """A chat reopened after the app closed in the middle of a turn: the files that turn changed get their card and their
        Undo, as at the end of any turn. Once: the turn is closed then."""
        try:
            left = self.cp.close_cut_off()
            from meshpool_harness.ui import workbench as W
            turns = W.own_changes([left], self.cp.root) if left else []
            if turns and turns[0].get("changed"):
                self.emit({"type": "checkpoint", "turns": turns, "cut_off": True})
                self._persist(running=False)
        except Exception as _e:  # noqa: BLE001 - never blocks reopening a chat
            swallowed(_e, "ui.agent_api.Session._close_cut_off_turn")

    def _end_cp_turn(self):
        """Close the open checkpoint turn, remember the turn counter, and tell the page which turn it was."""
        if not self.cp:
            return
        try:
            with self.lock:
                last = next((i for i in range(len(self.events) - 1, -1, -1) if self.events[i].get("type") == "user"), 0)
                stopped = any(e.get("type") == "interrupted" for e in self.events[last:])
            self.cp.end_turn(stopped)
            write_meta(self.id, turn_seq=self.cp.seq)
            from meshpool_harness.ui import workbench as W
            turns = self.cp.turns()
            ev = {"type": "checkpoint", "turns": W.own_changes(turns[-1:], self.cp.root)}
            try:                                   # files the turn said it saved and then deleted: no card for them
                with self.lock:
                    evs = list(self.events[int((turns[-1] if turns else {}).get("event_index") or 0):])
                gone = W.gone_files(evs, self.cp.root)
                if gone:                           # never "gone": view(), the stream and the transcript leave events with that out,
                    ev["removed_files"] = gone     # and the reply lost its Undo (UXFILES 2)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session._end_cp_turn")
            self.emit(ev)
            self._retitle(turns)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._end_cp_turn")

    def _title_after_reply(self) -> str:
        """Once, after the first reply: a chat whose first message was too thin to name it ("Ok") is named from that
        reply (reply_title). Never over a name the user gave or a title already set; a file the chat makes later
        still renames it (_retitle). Returns the new title, or ""."""
        if self.incognito:
            return ""
        try:
            meta = read_meta(self.id)
            if meta.get("renamed") or meta.get("title") or meta.get("reply_titled"):
                return ""
            with self.lock:
                first = next((str(e.get("text") or "") for e in self.events if e.get("type") == "user"), "")
                reply = next((str(e.get("text") or "") for e in self.events if e.get("type") == "assistant"
                              and not e.get("look") and str(e.get("text") or "").strip()), "")
            if not reply:
                return ""
            title = reply_title(getattr(self.agent, "title", "") or first, reply)
            named = {"title": title, "auto_title": True, "reply_title": title} if title else {}
            write_meta(self.id, reply_titled=True, **named)
            return title
        except Exception:  # noqa: BLE001 - a title is never worth breaking the turn
            return ""

    def _missing_workbook(self, made: list):
        """An Excel model was asked for first and the chat has made no workbook: say so on the result line, once. The whole
        chat counts, not this turn: "cut the deck to 3" got it under a chat whose first reply made the model. And only the
        person's words: an attached financials.xlsx had read as an ask for one (27 Dec 2026)."""
        from meshpool_harness.office_intent import lacks_workbook
        earlier = [str(c.get("path") or "") for t in (self.cp.turns() if self.cp else []) for c in t.get("changed") or []]
        with self.lock:
            first = next((str(e.get("text") or "") for e in self.events if e.get("type") == "user"), "")
            said = any(e.get("type") == "checks_line" and e.get("missing_workbook") for e in self.events)
        first = CT.request_text(CT.panel_ask(first)[1], attached="Attached files (in " in first)
        if made and not said and lacks_workbook(first, [o["path"] for o in made] + earlier):
            self.emit({"type": "checks_line", "text": "No spreadsheet was made yet, so there is no model to check.",
                       "summary": "You asked for an Excel model. This reply did not produce one; the file above is "
                                  "not the result.", "items": [], "details": [], "warn": True,
                       "missing_workbook": True})

    def _retitle(self, turns: list | None = None, evs: list | None = None, reset: bool = False) -> str:
        """Name the chat after what it made, from every turn's checkpoint (the files really added) and this turn's
        events. Daniel, 0.0.18: the chat kept "This is the Northfield bench...": the event scan missed "Saved as: X"
        and "Files: - X", so retitle_from_work saw no deliverable."""
        if self.incognito:
            return ""
        try:
            from meshpool_harness.ui import workbench as W
            root = Path(self.cp.root if self.cp else self.workdir).resolve()
            made: dict = {}
            if turns is None and self.cp:
                turns = self.cp.turns()
            for t in W.own_changes(turns or [], root):
                for c in t.get("changed") or []:
                    if c.get("status") == "added":
                        made.setdefault(str(c["path"]), {"path": str(c["path"])})
            for o in W.outputs_from(evs or [], [], root):
                made.setdefault(o["path"], o)
            from meshpool_harness.ui import bundle_whose as BW
            with self.lock:                        # a file the user attached is theirs, not something this chat made
                for p in BW.strangers(self.events, turns):      # nor is one that another chat in this folder wrote
                    made.pop(p, None)
                said = [str(e.get("text") or "") for e in self.events if e.get("type") == "user"]
            attached = {x.strip() for t in said for line in re.findall(r"Attached files \(in [^)]*\): ([^\n]+)", t)
                        for x in line.split(", ")}
            if not reset and any(k not in attached for k in made):
                try:                               # the time from the first launch to the first file (local log)
                    from meshpool_harness.ui import firstrun_api as FR
                    FR.note_first_file()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "ui.agent_api.Session._retitle")
            own = said[:1] + [t for t in said[1:] if not _carries_on(t)]        # not what meshpool sent to go on
            return retitle_from_work(self.id, root, [o for k, o in made.items() if k not in attached], reset=reset,
                                     asked=CT.first_request(own), opened=next(iter(own), ""))
        except Exception:  # noqa: BLE001
            return ""

    def _resume_steers(self):
        """Answer what the user added just as the turn ended, as a turn of its own: its file changes get their own
        checkpoint (so Undo and the rewound chat agree), titled by the added message."""
        title, ev_i = "Added message", None
        with self.lock:
            for e in reversed(self.events):
                if e.get("type") == "user" and e.get("steer"):
                    ev_i = e.get("i")
                    t = str(e.get("text") or "").strip()
                    if t:
                        title = t.splitlines()[0]
                    break
            if ev_i is None:
                ev_i = len(self.events)
        began = False
        if self.cp:
            try:
                msgs = None if self.harness["type"] in ("acp", "pi") else len(self.agent.messages)
                began = self.cp.begin_turn(title, msgs, event_index=ev_i) is not None
            except Exception:  # noqa: BLE001
                began = False
        try:
            return self.agent.resume_steers()
        finally:
            if began:
                self._end_cp_turn()

    def grade(self, ask: float = 0) -> dict:
        """"Check this": an independent review of one answer, on demand (works with the switch off). ask: the time of the
        user message it answers (0: the last one). Runs beside nothing else: the chat must be idle. What comes of it is
        always one review event with that time, so the page puts it under the answer it is about."""
        busy = "meshpool is busy with another message"
        if self.state in _BUSY:
            raise ValueError(busy)
        token = self._claim_turn()
        if token is None:
            raise ValueError(busy)
        with self.lock:
            asks = [i for i, e in enumerate(self.events) if e.get("type") == "user" and not e.get("steer")]
            pos = next((i for i in asks if ask and abs(float(self.events[i].get("t") or 0) - float(ask)) < 1e-3),
                       asks[-1] if asks else None)
            ask = self.events[pos].get("t") or 0 if pos is not None else 0

        def fail(why: str, error: str = ""):
            self.emit({"type": "review", "verdict": "error", "forced": True, "ask": ask, "why_not": why,
                       "error": error, "text": "This could not be checked" + (f": {error}" if error else "") + ".",
                       "items": [], "met": 0, "total": 0})
        self._grade_ask = ask
        self.emit({"type": "review_start", "ask": ask})

        def go():
            try:
                if not hasattr(self.agent, "grade_now"):
                    fail("agent", "meshpool's reviewer does not work with this agent")
                elif pos is None or pos == asks[-1]:
                    self.agent.grade_now()
                else:
                    from meshpool_harness import chat_rewind as CR
                    self.agent.grade_now(CR.message_for_event(self, pos))
            except Exception as e:  # noqa: BLE001
                from meshpool_harness.agent.core import Interrupted
                fail(*(("stopped", "it was stopped") if isinstance(e, Interrupted) else ("", str(e)[:160].rstrip("."))))
            finally:
                self._grade_ask = None
                self._end_turn(token, notice=False)
        threading.Thread(target=go, daemon=True, name="meshpool-grade").start()
        return {"started": True}

    def set_route(self, spec: str):
        """The user picked the harness for this chat (the route chip). Applies from the next message; on the
        built-in agents the system prompt changes once, so one request misses the prompt cache."""
        from meshpool_harness import hrouter as HRR
        from meshpool_harness.hrouter.route import addon
        from meshpool_harness.hrouter.specs import SPECS
        if spec not in SPECS:
            raise ValueError(f"Unknown harness {spec!r}.")
        first = next((e.get("text") for e in self.events if e.get("type") == "user"), "") or ""
        r = HRR.route(first, kind=self.kind, workdir=self.workdir, force=spec)
        if hasattr(self.agent, "route"):
            self.agent.route = r
            if self.agent.messages:
                self.agent.messages[0] = {"role": "system", "content": self.agent.system_prompt()}
            self.agent.save()
        else:
            self.route_addon = addon(r)           # an outside agent: rides on the next message
        write_meta(self.id, route=r.spec, route_label=r.label, route_profile=r.profile or None)
        self.emit({"type": "status", "route": r.to_dict(), "text": f"Harness: {r.label} (picked by you)."})

    def set_model(self, model: str, check: bool = False):
        from meshpool_harness import policy as POL
        model = POL.enforce_model((model or "").strip(), substitute=not check)
        from meshpool_harness import providers as PV
        sup = self.harness.get("providers") or []
        own = {m.get("id") for m in (getattr(self.agent, "available_models", None) or []) if isinstance(m, dict)}
        prov = PV.split(model)[0] if model and model not in own else None   # the agent's own model ids carry no prefix
        if prov and sup and prov not in sup:
            raise ValueError(f"{self.harness['name']} cannot run {PV.name(prov)} models. Start a new chat with an "
                             "agent that can.")
        if (prov and self.harness["type"] == "acp" and self.harness.get("provider")
                and prov != self.harness["provider"] and self.agent.acp_session):
            raise ValueError(f"This chat runs {self.harness['name']} on {self.harness.get('runs_on')}. To use "
                             f"{PV.name(prov)}, start a new chat.")
        # A pick in the model menu (check=True, the "model" action only) on an agent that uses the picker's models: a
        # name the endpoint's list lacks is refused. Never when a chat is created or reopened: a chat saved on a model
        # that is gone must still open (review, 0.0.18: get(sid) raised and the chat's history could not be shown).
        # A variant suffix (OpenRouter's ":nitro", ":online") counts as its base model, which is what the list has.
        if check and prov and self.harness.get("models") == "meshpool" and model != getattr(self.agent, "model", None):
            known = _known_models(prov)
            bare = PV.split(model)[1]
            if known is not None and bare not in known and bare.split(":", 1)[0] not in known:
                raise ValueError(f"The endpoint does not offer a model named {model}. Pick one from the model list.")
        if hasattr(self.agent, "set_model"):
            self.agent.set_model(model)
        else:
            self.agent.model = model or None
        old = read_meta(self.id)
        if model and model == old.get("model") and old.get("model_base"):
            write_meta(self.id, model=model)            # reopened: the address it was picked on stays
        else:
            write_meta(self.id, model=model, model_base=PV.key_base() if model and PV.split(model)[0] == "key" else "")

    def _model_follows_endpoint(self):
        """QA report: after the provider changed in Settings, a chat kept sending the model it had picked on the old
        provider, a name the new one does not serve. A chat's own key-endpoint model belongs to the address it was
        picked on: on another address it gives way to the new default, and the chat says so."""
        try:
            from meshpool_harness import provider_setup as PS
            from meshpool_harness import providers as PV
            meta = read_meta(self.id)
            model, was = str(meta.get("model") or ""), str(meta.get("model_base") or "")
            cur = getattr(self.agent, "model", None) or ""
            if not model or not was or cur != model or PV.split(model)[0] != "key":
                return
            if PS._same_endpoint(was, PV.key_base()):
                return
            if hasattr(self.agent, "set_model"):
                self.agent.set_model(None)
            else:
                self.agent.model = None
            write_meta(self.id, model="", model_base="")
            new = os.environ.get("MH_MODEL") or PV.DEFAULT_MODEL
            self.emit({"type": "status", "text": f"This chat's model {PV.split(model)[1]} belonged to your previous "
                       f"provider ({PV.host(was)}). It now uses {PV.split(new)[1]} on {PV.host(PV.key_base())}."})
        except Exception as _e:  # noqa: BLE001 - a check that fails keeps the chat as it was
            swallowed(_e, "ui.agent_api.Session.provider_switch")

    # ---- goal mode (agent/goal.py): a goal and a bar, a rubric frozen before turn 1, an independent check that scores
    # the work, and budgets and stop rules enforced here, in code. The user always wins: a message, Stop or clearing
    # the goal takes effect even mid-turn.
    def _goal_mode(self) -> str:
        """code or chat: the Code tab's chats are scored by their tests, build and lint; the rest by the office checks."""
        try:
            cm = read_meta(self.id).get("code_mode")
        except Exception:  # noqa: BLE001
            cm = None
        return "code" if cm is True or (cm is None and getattr(self, "kind", "") == "code") else "chat"

    def _goal_save(self):
        if self.gs is not None and getattr(self, "id", None):
            GL.save(SESSIONS / self.id, self.gs)
            if not self.gs.get("tampered"):
                GL.remember(SESSIONS / self.id, self.gs)   # the frozen contract's hash, kept in this process

    def _goal_ping(self):
        """A live event for the goal card (it also reads goal_state from every view). Not saved in the transcript."""
        try:
            self.emit({"type": "goal", "state": self._goal_public()})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._goal_ping")

    def _goal_public(self):
        st = self.gs
        if not st or st.get("dismissed"):
            return None
        return GL.public(st)

    def _goal_hold(self, on: bool):
        """The computer stays awake for the whole goal, not only while a turn runs (awake.py)."""
        try:
            from meshpool_harness import awake as AW
            if on and not getattr(self, "_goal_awake", False):
                AW.hold()
                self._goal_awake = True
            elif not on and getattr(self, "_goal_awake", False):
                AW.release()
                self._goal_awake = False
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.Session._goal_hold")

    def _goal_lock(self):
        lk = self.__dict__.get("_glock")
        if lk is None:
            lk = self.__dict__.setdefault("_glock", threading.RLock())
        return lk

    def _goal_ensure(self):
        """The goal's state. A goal from an older meshpool (only its text, in the chat's meta) or one set directly gets
        a contract with the fallback rubric, frozen, so it keeps working under the same rules."""
        if self.gs is None and getattr(self, "goal", ""):
            self.gs = GL.freeze(GL.new(self.goal, self._goal_mode()))
            self._goal_save()
        return self.gs

    def _goal_load(self):
        """A reopened chat: its saved goal, and what a restart means for it. A goal that was working resumes by itself
        after a countdown the user can cancel; a rubric still open for edits gets a fresh countdown."""
        st = GL.load(SESSIONS / self.id)
        if st is None and self.goal:
            st = GL.freeze(GL.new(self.goal, self._goal_mode()))
        self.gs = st
        if st is None:
            return
        self.goal = st["goal"] if st.get("status") in GL.OPEN else ""
        if st.get("status") == "checking":
            st["status"] = "working"                 # the check was cut off: the next one runs again
        if st.get("status") == "working":
            self._goal_save()
            self._goal_resume_later()
        elif st.get("status") in ("drafting", "review"):
            if not st.get("rubric"):
                st["rubric"] = GL.normalise_rubric([], st["goal"], st["mode"])
            GL.review(st, st["rubric"])
            self._goal_save()
            threading.Thread(target=self._goal_wait_freeze, args=(st,), daemon=True, name="meshpool-goal-freeze").start()
        else:
            self._goal_save()

    def _goal_resume_later(self, secs: float | None = None):
        st = self.gs
        secs = float(st["budgets"].get("resume_s", GL.DEFAULTS["resume_s"]) if secs is None else secs)
        at = st["resume_at"] = time.time() + secs
        self._goal_save()
        self.emit({"type": "status", "goal": True, "text": f"The goal resumes by itself in {secs:.0f} s. Press Cancel on "
                                                           "the goal card to keep it paused."})
        threading.Thread(target=self._goal_resume_wait, args=(st, at), daemon=True, name="meshpool-goal-resume").start()

    def _goal_resume_wait(self, st: dict, at: float):
        while time.time() < at:
            if self.gs is not st or st.get("resume_at") != at or st.get("status") != "working" \
                    or getattr(self, "_closed", False):
                return
            time.sleep(0.2)
        with self._goal_lock():
            if self.gs is not st or st.get("resume_at") != at or st.get("status") != "working":
                return
            st["resume_at"] = 0.0
            self._goal_save()
        self._goal_hold(True)
        self._goal_ping()
        self._goal_kick()

    def _auto_goal(self, typed: str, full: str) -> bool:
        """0.0.21: a bigger ask (goal.auto_reason, on the text as typed), sent to an idle chat with no goal, runs as a
        goal. Never in plan mode, for a one-shot run (meshpool -p), a scheduled run, an ACP agent, or while a turn runs
        (the message joins that turn). A message sent while an automatic goal's rubric is drafted joins its first turn.
        Decided under the chat's lock, so two messages at once cannot both start one."""
        if getattr(self, "_auto_skip", False):           # the goal was cleared before it started: a normal message
            self._auto_skip = False
            return False
        try:
            with self.lock:
                if getattr(self, "state", "idle") in _BUSY or getattr(self, "_system_send", False) or self.scheduled:
                    return False
                gs = self.gs
                if gs and gs.get("auto") and gs.get("status") in ("drafting", "review") and not gs.get("turns"):
                    gs["first"] = (gs.get("first") or gs["goal"]) + "\n\n" + full     # with the request it follows
                    self._goal_save()
                    self.emit({"type": "queued", "text": full, "n": 1})
                    return True
                if gs and gs.get("status") in GL.OPEN:
                    return False
                if getattr(self, "plan", False) or getattr(self.agent, "plan", False):
                    return False
                if getattr(self.agent, "headless", False) or getattr(self, "auto_resume", True) is False:
                    return False
                if (getattr(self, "harness", None) or {}).get("type") == "acp":
                    return False
                why = GL.auto_reason(typed)
                if not why:
                    return False
                self.set_goal(typed, auto=why, first=full, **GL.auto_budgets())
                return True
        except Exception:  # noqa: BLE001 - a normal turn when in doubt
            return False

    def set_goal(self, text: str, bar=None, auto: str = "", first: str | None = None, resend: bool = True,
                 **budgets):
        """/goal: a goal and a bar. A rubric is drafted first and shown for edits; it freezes on its own after 60 s
        or when the user presses Start, then meshpool works turn after turn until an independent check says the bar
        is met, a budget runs out, it is stuck, or it needs the user. An empty text clears the goal, even mid-turn."""
        text = (text or "").strip()[:2000]
        old = self.gs
        had = bool(getattr(self, "goal", "")) or bool(old and old.get("status") in GL.OPEN)
        self._goal_t = time.time()
        self._goal_idle, self._goal_net = 0, 0
        goal_turn_running = getattr(self, "state", "idle") in _BUSY and bool(getattr(self, "_goal_turn", False))
        if not text:
            self.goal = ""
            write_meta(self.id, goal="")
            again = None
            if old is not None and old.get("status") in GL.OPEN:
                if old.get("auto") and not old.get("turns") and old.get("status") in ("drafting", "review"):
                    again = old.get("first") or old.get("goal")   # meshpool's own guess, undone: the message as sent
                old.update(status="cleared", reason="you cleared it", resume_at=0.0, ended=time.time())
                self._goal_save()
            self._goal_hold(False)
            if goal_turn_running:
                self.stop()                          # the user wins, even in the middle of a goal turn
            if had:
                self._goal_ping()
                self.emit({"type": "status", "goal": True, "text": "Goal cleared."})
            if again and resend:
                self._auto_skip = True
                self.send(again)
            elif again:
                self.emit({"type": "status", "goal": True, "text": "Stopped before it started: the message was not sent."})
            return
        st = GL.new(text, self._goal_mode(), bar=bar, **budgets)
        if auto:                                     # started by meshpool, not by /goal: no wait for edits
            st["auto"], st["budgets"]["freeze_s"] = auto, 0
            st["first"] = first or text              # the whole message (attachments too) for the first turn
        self.gs, self.goal = st, text
        write_meta(self.id, goal=text)
        self._goal_save()
        if goal_turn_running:
            self.stop()                              # the old goal's turn ends: the new goal starts from its rubric
        self._goal_ping()
        if auto:
            self.emit({"type": "status", "goal": True, "auto": True,
                       "text": f"This is a bigger job ({auto}), so meshpool works on it as a goal: it writes a rubric, "
                               f"works until an independent check passes (at most {st['budgets']['turns']} turns) and "
                               "reports. Clear the goal before it starts to send it as a normal message instead; after "
                               "that, clearing it stops the work. Settings: MH_AUTO_GOAL=0 turns this off."})
        else:
            self.emit({"type": "status", "goal": True,
                       "text": f"Goal set: {text}. meshpool writes a rubric to check the work against first; work "
                               f"starts when it is frozen (in {st['budgets']['freeze_s']} s, or press Start). Press "
                               "Stop or clear the goal to end it."})
        threading.Thread(target=self._goal_draft, args=(st,), daemon=True, name="meshpool-goal-draft").start()

    def _goal_task_for(self, st: dict):
        """The goal's usage task: every goal turn, the rubric and the checks record into it, and its limit is what is
        left of the goal's money budget. A restart makes a new one; the spend before it is kept in spent_base."""
        t = getattr(self, "_goal_task", None)
        if t is not None and getattr(self, "_goal_task_of", None) is st:
            return t
        st["spent_base"] = float(st.get("spent", 0.0))
        usd = float(st["budgets"].get("usd") or 0)
        left = max(0.000001, usd - st["spent_base"]) if usd > 0 else 0.0
        t = usage.start_task(chat=self.id, budget_usd=left, label="goal")
        self._goal_task, self._goal_task_of = t, st
        return t

    def _goal_spent(self):
        st, t = self.gs, getattr(self, "_goal_task", None)
        if st is None:
            return None
        try:
            return float(st.get("spent_base", 0.0)) + (float(t.spent()) if t is not None and
                                                       getattr(self, "_goal_task_of", None) is st else 0.0)
        except Exception:  # noqa: BLE001
            return None

    def _goal_parent(self):
        """Who the grader works for: meshpool's own agent, or for an outside agent (Codex, Pi, Hermes) a stand-in with
        the chat's folder, tools and model."""
        a = getattr(self, "agent", None)
        if a is not None and hasattr(a, "grade_now"):
            return a
        return _GoalParent(self)

    def _goal_draft(self, st: dict):
        """Write the rubric before turn 1 (grader.draft_rubric), then open it for edits until it freezes."""
        err = ""
        try:
            if self.goal_drafter:
                crit = self.goal_drafter(self, st)
            else:
                from meshpool_harness.agent import grader as GR
                task = self._goal_task_for(st)
                with usage.bind(task, "chat"):
                    r = GR.draft_rubric(self._goal_parent(), st["goal"], st["mode"], st["bar"])
                crit, err = r.get("criteria") or [], r.get("error") or ""
        except Exception as e:  # noqa: BLE001 - a failed draft falls back to the general criteria
            crit, err = GL.fallback_rubric(st["goal"], st["mode"]), str(e)[:120]
        with self._goal_lock():
            if self.gs is not st or st.get("status") != "drafting":
                return                               # cleared, replaced or started meanwhile
            GL.review(st, crit)
            st["draft_note"] = err
            st["spent"] = max(float(st.get("spent", 0.0)), self._goal_spent() or 0.0)
            self._goal_save()
        self.emit({"type": "goal_rubric", "rubric": st["rubric"], "until": st["draft_until"], "note": err})
        self._goal_ping()
        self._goal_wait_freeze(st)

    def _goal_wait_freeze(self, st: dict):
        while time.time() < float(st.get("draft_until") or 0):
            if self.gs is not st or st.get("status") != "review" or getattr(self, "_closed", False):
                return
            time.sleep(0.2)
        try:
            self.goal_start(_st=st)
        except ValueError:
            pass

    def goal_start(self, rubric=None, _st=None):
        """Freeze the rubric (Start, or the countdown ran out) and start the first goal turn."""
        with self._goal_lock():
            st = self.gs
            if st is None or (_st is not None and st is not _st):
                raise ValueError("There is no goal waiting to start.")
            if st.get("status") not in ("drafting", "review"):
                raise ValueError("The goal has already started.")
            GL.freeze(st, rubric)
            self._goal_save()
        self._goal_hold(True)
        self._goal_ping()
        self.emit({"type": "status", "goal": True, "text": f"Rubric frozen: {len(st['rubric'])} criteria. Working toward "
                                                           f"{GL.fmt(st['bar'])}/10."})
        self._goal_kick()

    def _goal_kick(self) -> bool:
        """Start a goal turn now when the chat is free; when a turn runs, its end picks the goal up (_goal_next)."""
        st = self.gs
        if not st or st.get("status") != "working" or getattr(self, "_closed", False):
            return False
        try:
            token = self._claim_turn()
        except ValueError:                           # an update is being installed: the goal waits for the restart
            return False
        if token is None:
            return False
        try:
            first = st.get("first") or st["goal"]     # an automatic goal: the message exactly as the user sent it
            self._start_turn(first if not st.get("turns") else GOAL_NEXT, None, token, cont=bool(st.get("turns")))
        except Exception:  # noqa: BLE001
            self._end_turn(token, True)
            return False
        return True

    def goal_action(self, op: str, b: dict | None = None):
        """The goal card's buttons: start (with the edited rubric), edit, resume, cancel_resume, clear, dismiss."""
        b = b or {}
        st = self.gs
        if op == "clear":
            return self.set_goal("")
        if st is None:
            raise ValueError("This chat has no goal.")
        if op == "start":
            return self.goal_start(b.get("rubric"))
        if op == "edit":
            with self._goal_lock():
                if st.get("status") not in ("drafting", "review"):
                    raise ValueError("The rubric is frozen. Clear the goal and set a new one to change it.")
                GL.edit(st, b.get("rubric") or [])
                self._goal_save()
            self._goal_ping()
            return None
        if op == "cancel_resume":
            with self._goal_lock():
                if st.get("status") != "working" or not st.get("resume_at"):
                    raise ValueError("The goal is not waiting to resume.")    # a late click: the countdown is over
                st.update(resume_at=0.0, status="paused", reason="you cancelled the automatic resume")
            self._goal_save()
            self._goal_hold(False)
            self._goal_ping()
            return None
        if op == "dismiss":
            if st.get("status") in GL.ACTIVE:
                raise ValueError("Clear the goal first.")
            st["dismissed"] = True
            self._goal_save()
            self._goal_ping()
            return None
        if op == "resume":
            if st.get("status") not in ("paused", "stopped") or st.get("tampered"):
                raise ValueError("This goal cannot be resumed. Set a new one.")
            fresh = GL.budgets()                     # a budget raised in Settings since: the larger one counts
            for k in ("usd", "hours", "turns", "checks"):
                cur, new = float(st["budgets"].get(k) or 0), float(fresh.get(k) or 0)
                if k == "usd":
                    st["budgets"][k] = 0.0 if cur == 0 or new == 0 else max(cur, new)   # 0: no money limit
                else:
                    st["budgets"][k] = type(st["budgets"][k])(max(cur, new))
            st.pop("budget_hit", None)
            if GL.exhausted(st):
                raise ValueError("The goal is at its budget. Raise the budget in Settings, then resume it.")
            st["rubric_hash"] = GL.contract_hash(st)   # the budgets are part of the contract: the user raised one
            st.update(status="working", reason="", question="", idle=0, blocker="", blocker_n=0, ended=0.0,
                      converged=False)
            self.goal = st["goal"]
            write_meta(self.id, goal=self.goal)
            self._goal_save()
            self._goal_hold(True)
            self._goal_ping()
            self._goal_kick()
            return None
        raise ValueError("Unknown goal action.")

    def _goal_turn_start(self, text: str) -> bool:
        """At the start of a turn: whether it runs under the goal, and the goal's settings for the agent."""
        st = self._goal_ensure()
        if st is not None and st.get("status") == "paused" and text != GOAL_NEXT and not st.get("tampered"):
            st.update(status="working", reason="", question="")      # the user's reply carries the goal on
            self._goal_save()
            self._goal_hold(True)
            self._goal_ping()
        on = bool(st and st.get("status") in ("working", "checking"))
        self._goal_turn = on
        if on and st.get("resume_at"):
            st["resume_at"] = 0.0                    # the user sent a message during the countdown: it runs now
            self._goal_save()
        a = getattr(self, "agent", None)
        if a is not None and hasattr(a, "goal_active"):
            a.goal_active = on
            a.goal_brief = (lambda: GL.brief(self.gs)) if on else ""
            hours = float(st["budgets"].get("hours") or 0) if on else 0.0
            a.wrap_deadline = time.time() + max(1.0, hours * 3600 - float(st.get("elapsed", 0.0))) if on and hours else 0.0
            a.wrap_text = ("[meshpool] The goal's time budget is used up. Do not call more tools. Write the report: "
                           "what is done and what is not. End with GOAL: READY or GOAL: CONTINUE.") if on else ""
        return on

    def _goal_body(self) -> str:
        """The hidden note for a goal turn: the goal, the frozen rubric, the last findings, the converge line at 80
        percent of a budget (once)."""
        st = self.gs
        text = "\n\n​" + GL.note(st)
        if GL.missing_capabilities(st) and getattr(self, "agent", None) is not None:
            self.agent.capability_on = True          # the check found a criterion that needs a tool meshpool lacks
        if GL.converge_due(st):
            st["converged"] = True
            self._goal_save()
        return text

    def _goal_outcome(self, evs: list) -> dict:
        """How a goal turn ended, for goal.decide()."""
        out = _turn_outcome(evs)
        word, rest = GL.parse_line(out["reply"])
        loop = any(e.get("type") == "error" and e.get("loop") for e in evs)
        err = ""
        if out["error"] is not None and not loop:
            err = "net" if out["net"] else GL.error_kind(out["error"].get("text") or "")
        needs = rest or "What should I do next?" if word == GL.NEEDS else ""
        reply = out["reply"].strip()
        if not word and not err and not out["interrupted"] and not loop and reply:
            tail = reply.split("\n\n")[-1].strip()
            if tail.endswith("?"):                   # no GOAL line, a question: the agent asks the user (the old rule)
                needs = tail[-400:]
        blocker = rest if word == GL.BLOCKED else ((out["error"] or {}).get("text") or "") if err == "other" else ""
        pending = str(getattr(getattr(self, "agent", None), "cap_pending", "") or "")
        return {"interrupted": out["interrupted"], "silent": out["silent"], "error": err, "acted": out["acted"],
                "ready": word == GL.READY and not err and not out["interrupted"], "needs": needs, "blocker": blocker,
                "loop": loop, "changed": self._goal_files_changed(out["acted"]), "word": word,
                "approval_pending": pending}

    def _goal_files_changed(self, acted: bool) -> bool:
        """Did this turn change any file? From the checkpoints (what the turn really wrote), else from its steps."""
        cp = getattr(self, "cp", None)
        if cp is None:
            return bool(acted)
        try:
            turns = cp.turns()
            n = getattr(self, "_turn_n", None)
            last = turns[-1] if turns else None
            if last is None or (n is not None and int(last.get("n") or 0) != int(n)):
                return False
            return bool(last.get("changed"))
        except Exception:  # noqa: BLE001
            return bool(acted)

    def _goal_stopped(self, ev0: int, count: bool = True):
        """Stop was pressed during a goal turn: count the turn and pause the goal. A message or Resume carries it on.
        count=False: the turn did not carry the goal (it started before the goal was frozen), so it is not counted."""
        st = self.gs
        if st is None or st.get("status") not in ("working", "checking"):
            return
        if count:
            GL.record_turn(st, {"acted": True}, secs=time.time() - getattr(self, "t_turn", time.time()),
                           spent=self._goal_spent())
        GL.apply(st, {"action": "paused", "reason": "you stopped it"})
        self._goal_save()
        self._goal_hold(False)
        self._goal_ping()
        self.emit({"type": "status", "goal": True, "text": "Goal paused: you stopped it. Send a message or press "
                                                           "Resume on the goal card to carry on."})

    def _goal_next(self, ev0: int):
        """After a turn under a goal: the next turn's message, or None when the goal is met, stopped or paused."""
        with self.lock:
            evs = self.events[ev0:]
        st = self._goal_ensure()
        if st is None or st.get("status") not in ("working", "checking"):
            return None
        if getattr(self, "_goal_turn", None) is False:
            # set or frozen while this turn ran: that turn never saw the goal, so the goal starts now
            return (st["goal"] if not st.get("turns") else GOAL_NEXT, [])
        out = self._goal_outcome(evs)
        if getattr(getattr(self, "agent", None), "budget_stopped", False):
            out["error"], st["budget_hit"] = "budget", "usd"
        GL.record_turn(st, out, secs=time.time() - getattr(self, "t_turn", time.time()), spent=self._goal_spent())
        if not st.get("tampered") and GL.disk_changed(SESSIONS / self.id):
            st["tampered"] = True                    # goal.json was rewritten during the turn: no check, the goal pauses
        if out["error"] == "net" and not out["interrupted"] and not GL.exhausted(st) and not st.get("tampered"):
            # An outage, not the task: never give up on the goal for it. The turn already waited for the endpoint;
            # pause a little longer each time (30 s up to 5 min) so a long outage is waited out without hammering
            # the gateway, then pick the goal up. Stop, or clearing the goal, ends the wait.
            self._goal_save()
            n = self._goal_net = getattr(self, "_goal_net", 0) + 1
            wait = min(10 * GOAL_NET_WAIT_S, GOAL_NET_WAIT_S * 2 ** (n - 1))
            self.emit({"type": "status", "text": f"Goal: the model connection failed. Picking the goal up again in "
                                                 f"{wait:.0f} s (try {n}). Press Stop or clear the goal to end it."})
            return self._pause(wait, GOAL_NEXT, lambda: bool(self.goal) and self.gs is st
                               and st.get("status") == "working")
        if out["silent"] and not out["interrupted"] and not GL.exhausted(st) and not st.get("tampered"):
            st["silent_n"] = int(st.get("silent_n") or 0) + 1      # kept with the goal: a restart does not start the count again
            self._goal_save()
            again = CARRY.after_silence(self, st["silent_n"], GOAL_NEXT, lambda: bool(self.goal) and self.gs is st
                                        and st.get("status") == "working")
            if again or st["silent_n"] <= CARRY.SILENT_TRIES or st.get("status") != "working":
                return again
            st.pop("silent_n", None)                 # Resume starts a new count; quiet turns are not "stuck"
            st["idle"] = 0
            return self._goal_apply({"action": "paused", "reason": "the model is not answering", "question": "", "findings": {}}, None)
        elif not out["silent"]:
            st.pop("silent_n", None)
        if not out["error"]:
            self._goal_net = 0
        check = None
        if out["error"] in ("", "budget") and not out["interrupted"] and not st.get("tampered"):
            why = GL.check_due(st, out)
            if why:
                check = self._goal_check(why)
                if check is None:                    # Stop was pressed during the check
                    out["interrupted"] = True
        d = GL.decide(st, out, check)
        return self._goal_apply(d, check)

    def _goal_apply(self, d: dict, check):
        st = self.gs
        GL.apply(st, d)
        act = d.get("action")
        if act in ("continue", "wait"):
            self._goal_save()
            self._goal_ping()
            return (GOAL_NEXT, [])
        st["report"] = GL.report(st, check)
        self._goal_save()
        self._goal_hold(False)
        if act in ("met", "stopped"):
            self.goal = ""
            write_meta(self.id, goal="")
        self._goal_ping()
        if act == "paused" and d.get("reason") == "you stopped it":
            self.emit({"type": "status", "goal": True, "text": "Goal paused: you stopped it. Send a message or press "
                                                               "Resume on the goal card to carry on."})
        else:
            self.emit({"type": "assistant", "text": st["report"], "goal_report": True, "streamed": False})
        return None

    def _goal_check(self, why: str):
        """One independent check: the gates first, then the grader with the frozen rubric. The score is computed
        here from the grader's statuses. None when Stop was pressed during it."""
        from meshpool_harness.agent import core as K
        st = self.gs
        st["status"] = "checking"
        self._goal_save()
        self._goal_ping()
        t0 = time.time()
        try:
            if self.goal_checker:
                check = dict(self.goal_checker(self, st, why) or {})
            else:
                check = self._goal_run_check(st, why)
        except (K.Interrupted, KeyboardInterrupt):
            st["status"] = "working"
            return None
        except Exception as e:  # noqa: BLE001 - a broken check is reported, it never ends the goal by itself
            check = {"error": f"the check failed: {str(e)[:120]}", "items": [], "gates": []}
        if getattr(self, "_stop_req", False):
            st["status"] = "working"
            return None
        items = {i.get("id"): i for i in check.get("items") or [] if isinstance(i, dict)}
        check["items"] = [dict(items.get(c["id"]) or {"status": "unverified", "evidence": "the check gave no answer"},
                               id=c["id"], text=c["text"], must=bool(c.get("must"))) for c in st["rubric"]]
        sc = GL.score(st["rubric"], {i["id"]: i.get("status") for i in check["items"]}, float(st["bar"]))
        check.update(score=sc["score"], raw=sc["raw"], must_open=sc["must_open"],
                     gates_ok=GL.gates_ok(check.get("gates") or []))
        GL.record_check(st, check, secs=time.time() - t0, spent=self._goal_spent(), why=why)
        st["status"] = "working"
        self._goal_save()
        bar = float(st["bar"])
        met = GL.met_bar(check, bar)
        names = {"not_met": [], "unverified": []}
        for i in check["items"]:
            if i["status"] in names:
                names[i["status"]].append(i["text"])
        bad_gates = [g.get("name") for g in check.get("gates") or [] if g.get("ok") is False]
        # a gate that could not run (LibreOffice did not draw the pages) is said with its reason, never left out
        skipped_gates = [f"{g.get('name')} ({g.get('why')})" if g.get("why") else str(g.get("name"))
                         for g in check.get("gates") or [] if g.get("ok") is None]
        text = (f"Check {st['checks']}: {GL.fmt(check['score'])}/{GL.fmt(bar)}. "
                + ("It meets the bar." if met else f"Below the bar of {GL.fmt(bar)}.")
                + (f" Not met: {'; '.join(names['not_met'][:4])}." if names["not_met"] else "")
                + (f" Could not check: {'; '.join(names['unverified'][:3])}." if names["unverified"] else "")
                + (f" Gates failed: {', '.join(bad_gates[:3])}." if bad_gates else "")
                + (f" Gates that could not run: {'; '.join(skipped_gates[:3])}." if skipped_gates else "")
                + (f" The check had a problem: {check['error'][:120]}." if check.get("error") else ""))
        self.emit({"type": "goal_check", "n": st["checks"], "score": check["score"], "bar": bar, "met": met,
                   "why": why, "items": check["items"], "gates": check.get("gates") or [], "error": check.get("error", ""),
                   "history": [h.get("score") for h in st.get("history") or []], "text": text})
        return check

    def _goal_info(self, st: dict) -> dict:
        """What the goal check sees of the work: the goal and what the user added, the last reply, the files changed
        since the goal started, the plan."""
        from meshpool_harness.agent import grader as GR
        root = Path(self.workdir)
        with self.lock:
            evs = list(self.events)
        said = [str(e.get("text") or "").split("​")[0].strip() for e in evs if e.get("type") == "user"
                and str(e.get("text") or "").strip() not in ("", GOAL_NEXT, RESUME_NEXT)]
        extra = [s for s in said if s and s != st["goal"]][-4:]
        final = next((str(e.get("text") or "") for e in reversed(evs) if e.get("type") == "assistant"
                      and not e.get("goal_report") and str(e.get("text") or "").strip()), "")
        a = getattr(self, "agent", None)
        return {"requests": ["The goal: " + st["goal"]] + [f"(added by the user) {x[:1500]}" for x in extra],
                "request": st["goal"], "final": GL.strip_line(final), "root": str(root),
                "files": GR.files_changed(root, float(st.get("started") or st.get("created") or 0)),
                "todos": [t for t in getattr(a, "_todos", []) or [] if isinstance(t, dict)], "calls": 0, "actions": []}

    def _goal_run_check(self, st: dict, why: str) -> dict:
        from meshpool_harness.agent import core as K
        from meshpool_harness.agent import grader as GR
        root = Path(self.workdir)
        lim = int(st["budgets"].get("gate_seconds") or GL.DEFAULTS["gate_seconds"])

        def stop():
            return bool(getattr(self, "_stop_req", False))
        if st.get("mode") == "chat":
            gates = GL.chat_gates(root, GL.office_files(root, float(st.get("started") or st.get("created") or 0)), lim)
        else:
            gates = GL.run_code_gates(root, lim, stop=stop)
        if stop():
            raise K.Interrupted()
        parent = self._goal_parent()
        ws = getattr(parent, "ws", None)
        cmds = [c for c in (getattr(ws, "commands", None) or []) if c.get("kind") != "read"][-14:]
        task = self._goal_task_for(st)
        old = task.budget
        task.budget = 0.0                            # a check always runs, even at the money limit; its cost counts
        try:
            with usage.bind(task, "chat"):
                res = GR.run(parent, self._goal_info(st), cmds, rubric=st["rubric"], gates=gates)
        finally:
            task.budget = old
        return {"items": res.get("items") or [], "gates": gates, "fix": res.get("fix") or [],
                "blockers": res.get("blockers") or [], "needs_user": res.get("needs_user") or "",
                "error": res.get("error") or ""}

    def _pause(self, wait: float, then: str, keep=lambda: True):
        """Wait out an outage or a rate limit before the next turn. Returns (message, images) to send next: `then`
        when the wait runs out, or what the user wrote meanwhile; None when Stop is pressed or keep() turns false."""
        end = time.time() + wait
        while time.time() < end:
            self._keep_lease()                       # a long wait (15 min after a silent model) outlives the claim
            if not keep() or getattr(self, "_stop_req", False) or getattr(self.agent, "_stop", False):
                return None
            if hasattr(self.agent, "has_steers") and self.agent.has_steers():
                break                                # the user wrote meanwhile: go now, their message goes along
            with self.lock:
                if getattr(self, "queue", None):     # ACP harnesses queue it instead: send it, not `then`
                    self._box().move("queue", "start")
                    items, self.queue = self.queue, []
                    return ("\n\n".join(t for t, _ in items), [im for _, ims in items for im in (ims or [])])
            time.sleep(min(0.5, max(0.0, end - time.time())))
        return (then, [])

    def _resume_next(self, ev0: int):
        """After a turn with no goal: when it ended on a rate limit or an outage (not Stop), wait and pick the task
        up again by itself, so a long task is not left half done. None when there is nothing to pick up."""
        if (os.environ.get("MH_AUTO_RESUME", "1") == "0" or not self.auto_resume
                or getattr(getattr(self, "agent", None), "budget_stopped", False)):
            return None                              # off, or the spending limit stopped it: never run on by itself
        with self.lock:
            evs = self.events[ev0:]
        out = _turn_outcome(evs)
        if out["interrupted"]:
            self._resume_n = self._silent_n = 0
            return None
        if out["silent"] and self._unattended():     # nobody is there to press Try again: twice more, then it ends
            self._silent_n = getattr(self, "_silent_n", 0) + 1
            again = CARRY.after_silence(self, self._silent_n, RESUME_NEXT)
            self._silent_n = self._silent_n if again else 0
            return again
        self._silent_n = 0
        if not out["net"]:
            self._resume_n = 0                       # a good turn (or another kind of error): start the count again
            return None
        if not self._unattended():
            if not _CONN_RE.search((out["error"] or {}).get("text") or ""):
                self._resume_n = 0                   # N2: someone is here and saw the error, which has Try again
                return None
            n = self._resume_n = getattr(self, "_resume_n", 0) + 1       # a lost connection: carry on from the same spot
            if n > RESUME_CONN_TRIES:
                self._resume_n = 0
                self.emit({"type": "status", "text": "Still no connection. Everything done so far is kept: press Try "
                                                     "again when you are back online and it carries on from there."})
                return None
            wait = min(30, RESUME_CONN_WAIT_S * 2 ** (n - 1))
            self.emit({"type": "status", "text": f"Connection lost. Resuming where it stopped in {wait:.0f} s (try {n} "
                                                 f"of {RESUME_CONN_TRIES}). Everything done so far is kept. Press Stop "
                                                 "to take over."})
            return self._pause(wait, RESUME_NEXT)
        n = self._resume_n = getattr(self, "_resume_n", 0) + 1
        what = outage_words((out["error"] or {}).get("text") or "")
        if n > RESUME_TRIES:
            self._resume_n = 0
            self.emit({"type": "status", "text": f"{what}, after {RESUME_TRIES} tries. Everything done so far is "
                                                 "kept: send \"continue\" when it is back to pick up where it "
                                                 "stopped."})
            return None
        wait = min(10 * RESUME_WAIT_S, RESUME_WAIT_S * 2 ** (n - 1))
        self.emit({"type": "status", "text": f"{what}. Picking the task up again in {wait:.0f} s (try {n} of "
                                             f"{RESUME_TRIES}). Type a message or press Stop to take over."})
        return self._pause(wait, RESUME_NEXT)

    def _unattended(self) -> bool:
        """Nobody is watching this chat's turns: a scheduled run, or `meshpool run-due` with the app closed."""
        return bool(getattr(self, "scheduled", None)) or os.environ.get("MESHPOOL_HEADLESS") == "1"

    def _pi_quick_wrap(self, agent, turn, tok0, wait: float | None = None, turn_tok: int | None = None):
        """Pi: when a quick request runs past its time, tell Pi to answer (a note only the model sees). It targets the
        turn send() starts after tok0 and nothing later; a real task added meanwhile (send) cancels it."""
        from meshpool_harness import pace as PACE
        end = time.time() + (PACE.QUICK_S + 10 if wait is None else wait)
        tok = tok0
        while tok == tok0 and time.time() < end:          # send() has not started its turn yet
            time.sleep(0.05)
            tok = agent_token(agent)
        if tok == tok0:
            return False
        time.sleep(max(0.0, end - time.time()))
        if (self.state == "working" and self.t_turn == turn and not getattr(agent, "_stop", False)
                and getattr(self, "_quick_off", None) != turn and (turn_tok is None or self._turn_id == turn_tok)):
            try:
                return bool(agent.nudge(PACE.WRAP, tok))   # only while that same turn runs; no chat message
            except Exception:  # noqa: BLE001
                return False
        return False

    def set_plan(self, on: bool):
        self.plan = bool(on)
        if self.state in ("working", "waiting"):     # the running turn keeps its tools; this applies to the next one
            write_meta(self.id, plan=self.plan)
            self.emit({"type": "status", "text": f"Plan mode turns {'on' if self.plan else 'off'} from your next "
                                                 "message."})
            return
        if hasattr(self.agent, "plan"):
            self.agent.plan = self.plan
        if hasattr(self.agent, "apply_mode"):
            self.agent.apply_mode()                  # an agent with its own modes (Codex) switches to read-only
        write_meta(self.id, plan=self.plan)

    EFFORTS = ("off", "low", "medium", "high", "xhigh")

    def _apply_effort(self):
        self.agent.effort = self.effort                  # core.Agent reads it when it builds the request
        if hasattr(self.agent, "set_effort"):
            self.agent.set_effort(self.effort)           # an agent with its own models (Codex's bare[effort] ids)

    def set_effort(self, level: str):
        """/effort: how hard the model thinks, for this chat only ("" goes back to the Settings value)."""
        level = (level or "").strip().lower()
        if level in ("default", "auto", "none-set"):
            level = ""
        if level and level not in self.EFFORTS:
            raise ValueError("Effort is one of: " + ", ".join(self.EFFORTS) + " (or empty for the default).")
        self.effort = level
        self._apply_effort()
        write_meta(self.id, effort=level)

    def _turn_cut(self, turn: int):
        """Position in the transcript of the user event that started this checkpoint turn, or None (old turns)."""
        from meshpool_harness import chat_rewind as CR
        t = next((x for x in (self.cp.turns() if self.cp else []) if x.get("n") == int(turn)), None)
        if not t:
            return None
        with self.lock:
            return CR.turn_event_pos(self.events, t)

    def revert(self, turn: int) -> dict:
        """Undo checkpoint turn `turn` and everything after it: the files, the conversation and the transcript. Holds
        the turn while it runs (see _hold_turn), so a message sent meanwhile waits and runs after it."""
        if not self.cp:
            raise ValueError("No checkpoints for this chat.")
        token = self._hold_turn("Stop the agent before undoing a turn.")
        try:
            return self._revert(turn)
        finally:
            self._end_turn(token, notice=False)

    def _revert(self, turn: int) -> dict:
        cut = self._turn_cut(turn)
        with self.lock:
            had = (len(getattr(self.agent, "messages", None) or []), len(self.events))
        try:
            undone = sum(1 for t in self.cp.turns() if int(t.get("n") or 0) >= int(turn)) or 1
        except Exception:  # noqa: BLE001
            undone = 1
        r = self.cp.revert_to_before(int(turn))
        idx = r.get("message_index")
        built_in = self.harness["type"] not in ("acp", "pi")
        if built_in and isinstance(idx, int) and 0 < idx <= len(self.agent.messages):
            self.agent.messages = self.agent.messages[:idx]
            self.agent.save()
            with self.lock:
                self._open_deltas = []
                self._open_thoughts = []
                if cut is not None:                  # keep the transcript up to there: earlier turns keep their Undo
                    self.events = [dict(e, i=i) for i, e in enumerate(self.events[:cut])]
                else:
                    self.events = events_from_messages(self.agent.messages[1:])
        else:
            if hasattr(self.agent, "forget_session"):
                self.agent.forget_session()          # the harness's own session still holds the undone turns
            with self.lock:
                # the harness keeps its own history; keep the transcript up to that turn
                if cut is None:
                    users = [i for i, e in enumerate(self.events) if e.get("type") == "user" and not e.get("steer")]
                    cut = users[int(turn) - 1] if 0 < int(turn) <= len(users) else len(self.events)
                self._open_deltas = []
                self._open_thoughts = []
                self.events = [dict(e, i=i) for i, e in enumerate(self.events[:cut])]
                if hasattr(self.agent, "events"):
                    self.agent.events = [{k: v for k, v in e.items() if k not in ("i", "t")} for e in self.events]
                    self.agent.save()
        self.epoch += 1
        with self.lock:                          # whether the conversation lost anything (undo_message says so)
            r["conversation"] = (len(getattr(self.agent, "messages", None) or []), len(self.events)) != had
        self._persist(running=False)
        if built_in:                             # the title follows the work that is left (never a name the user gave)
            self._retitle(reset=True)
        try:                                     # Undo counts against every logged turn it removed; never breaks Undo
            from meshpool_harness.hrouter import outcomes as OUT
            logged = {x.get("turn") for x in OUT.rows(self.id) if isinstance(x.get("turn"), int)}
            for n in sorted(t for t in logged if t >= int(turn)):
                OUT.mark(self.id, "undo", n)
        except Exception as _e:
            swallowed(_e, "ui.agent_api.Session._revert")
        msg, detail = undo_message(r)
        copies = str(r.get("backup") or "") if Path(str(r.get("backup") or "/nowhere")).is_dir() else ""
        if copies:                                    # "Show the copies" may open this folder
            from meshpool_harness.core import deliver as DL
            DL.register([{"abs": str(Path(copies).resolve())}])
        self.emit({"type": "status", "text": msg, **({"detail": detail} if detail else {}), **({"copies": copies} if copies else {}),
                   "undo_files": {"deleted": list(r.get("deleted") or []), "restored": list(r.get("restored") or [])}})
        if r.get("conversation") is not False or r.get("restored") or r.get("deleted"):
            self.note_undo(undo_note(r, undone))
        return r

    def note_undo(self, note: str) -> None:
        """What Undo did, for the model: it rides, hidden, on the next message (see _start_turn), as the other notes
        do. Without it the conversation was rewound with no trace, and "did my prices go back?" got a confused answer
        (Maya). The undone messages stay gone."""
        add_undo_note(self.id, note)

    def rewind(self, event_index: int, files: bool = True) -> dict:
        """Go back to just before one of the user's messages (the event at `event_index`): the conversation, the
        transcript and, with `files`, the file changes made from there on. Returns {text, undo[, forked][, images][, note]}:
        images are the pictures that message had (message_files.pictures), to be sent again with it, note names
        files the message was sent with and never showed (message_files.unseen_note). The chat says
        something only when files went back, or could not."""
        from meshpool_harness import chat_rewind as CR
        token = self._hold_turn("Stop the agent before rewinding.")      # as revert(): a message sent meanwhile waits
        try:
            pos = int(event_index)
            images, note = MF.pictures(self, pos), MF.unseen_note(self, pos)      # read first: the message leaves the chat
            r = CR.rewind(self.id, CR.message_for_event(self, pos), files=bool(files), session=self, held=True,
                          event_index=pos)
            if images:
                r["images"] = images
            if note:
                r["note"] = note
            u = r.get("undo") or {}
            if any(u.get(k) for k in ("restored", "deleted", "kept", "outside")):
                msg, detail = undo_message(u)
                self.emit({"type": "status", "text": "Rewound. " + msg[len("Undone. "):],
                           **({"detail": detail} if detail else {}),
                           "undo_files": {"deleted": list(u.get("deleted") or []), "restored": list(u.get("restored") or [])}})
            return r
        finally:
            self._end_turn(token, notice=False)

    def retry(self) -> dict:
        """Try again (the page's line under a long wait): stop the turn if one runs, wait for it to end, then run the
        user's last message again in place of that attempt, with the images it had. The attempt leaves the chat, so
        the message shows once and no "Stopped. Send a message to continue." line is left behind (Maya: Try again
        posted the message twice under "Stopped."). Files stay as they are. An attempt that has already done something is not run
        again: it stops and goes on from there (ui/carry_on.py).

        A turn that is still running is waited for in the background: the request returns at once ({"retrying":
        True}) and the new attempt streams in like any turn; a failure shows as an error line in the chat. Otherwise
        returns what send returns."""
        q = self.agent.pending_question() if hasattr(self.agent, "pending_question") else None
        if q:                                          # it waits for the person's answer, not for the model
            return {"retrying": False, "question": q["id"]}
        with self.lock:
            pos = next((i for i in range(len(self.events) - 1, -1, -1) if self.events[i].get("type") == "user"
                        and not self.events[i].get("steer")
                        and (str(self.events[i].get("text") or "").strip() or self.events[i].get("images"))), None)
        if pos is None:
            raise ValueError("There is no message to send again.")
        if self._ended_on_outage(pos):                 # nothing wrong with the request: carry on, never start over
            return self._resume_in_place()
        was = CARRY.Attempt(self, pos)
        if getattr(self, "state", "idle") not in _BUSY:
            if was.happened and was.finished:          # it came to its end just as the button was pressed
                return {"retrying": False, "finished": True}
            return CARRY.go_on(self, was) or {"retrying": True, "resumed": True} if was.happened else self._retry_from(pos)
        self.stop(going_on=was.turn)

        def later():
            try:
                end = time.time() + float(os.environ.get("MH_RETRY_STOP_S", "25"))
                while getattr(self, "state", "idle") in _BUSY and self._turn_id == was.turn and time.time() < end:
                    time.sleep(0.1)
                if self._turn_id != was.turn or self._going_on != was.turn:
                    return                           # a message sent meanwhile took over, or Stop was pressed
                if getattr(self, "state", "idle") in _BUSY:
                    raise ValueError("It is still stopping. Press Try again in a moment.")
                self._going_on = None
                CARRY.go_on(self, was) if was.happened else self._retry_from(pos)
            except Exception as e:  # noqa: BLE001 - shown in the chat: the request has already returned
                self.emit({"type": "error", "text": str(e) or "Try again did not work. Send the message again."})
        threading.Thread(target=later, daemon=True, name=f"retry-{self.id}").start()
        return {"retrying": True}

    def _ended_on_outage(self, pos: int) -> bool:
        """The turn that began at events[pos] ended on an error (lost connection, outage, rate limit, credits or quota
        spent, provider error, a cut-off reply), with the model's own conversation intact: Try again then continues
        it (every tool result so far stays) instead of rewinding and starting over."""
        if os.environ.get("MH_RETRY_RESUMES", "1") == "0" or self.harness.get("type") not in (None, "", "builtin"):
            return False
        with self.lock:
            evs = list(self.events[pos:])
        out = _turn_outcome(evs)
        return bool(out["error"] and not out["interrupted"] and getattr(self.agent, "messages", None))

    def _resume_in_place(self) -> dict:
        """Continue the stopped turn from the last completed step: the conversation as it stands plus one line."""
        if getattr(self, "state", "idle") in _BUSY:
            return {"retrying": False, "busy": True}
        token = self._claim_turn()
        if token is None:
            return {"retrying": False, "busy": True}
        self.emit({"type": "status", "text": "Resuming where it stopped. Everything done so far is kept."})
        self._start_turn(RESUME_NEXT, None, token, cont=True)
        return {"retrying": True, "resumed": True}

    def _retry_images(self, pos: int) -> list | None:
        """The images the message at events[pos] was sent with, read back from the model's copy of it (the event only
        keeps their names), else from the chat's own files. Never the ones another message was sent with."""
        with self.lock:
            ev = dict(self.events[pos]) if 0 <= pos < len(self.events) else {}
        names = list(ev.get("images") or [])
        if not names:
            return None
        out = []
        try:
            from meshpool_harness import chat_rewind as CR
            msg = (getattr(self.agent, "messages", None) or [])[CR.message_for_event(self, pos)]
            parts = msg.get("content") if isinstance(msg, dict) else None
            for part in (parts if isinstance(parts, list) else [])[1:]:
                if not isinstance(part, dict) or part.get("type") != "image_url":
                    break                            # figure pages follow with their own labels: not the user's
                url = str((part.get("image_url") or {}).get("url") or "")
                head, _, data = url.partition(";base64,")
                if head.startswith("data:") and data:
                    out.append({"name": names[len(out)] if len(out) < len(names) else "image", "mime": head[5:],
                                "data": data})
        except Exception:  # noqa: BLE001
            out = []
        if not out:                                  # an outside agent keeps no copy: the files kept with the chat, by their names
            out = [im for im in MF.pictures(self, pos) if not im.get("gone")]
        return out[:len(names)] or None

    def _retry_from(self, pos: int) -> dict:
        with self.lock:
            text = str(self.events[pos].get("text") or "")
        images = self._retry_images(pos)
        from meshpool_harness import chat_rewind as CR
        r = CR.rewind(self.id, CR.message_for_event(self, pos), files=False, session=self, event_index=pos)
        if r.get("forked"):                           # an outside agent that cannot drop the attempt: send it as is
            text = r.get("text") or text
        self._was_stopped = False                    # the message itself runs again: no "I stopped" note with it
        return self.send(text, images=images)

    def fork(self, event_index: int) -> str:
        """A new chat with the conversation up to the end of the exchange that starts at this message."""
        from meshpool_harness import chat_rewind as CR
        return CR.fork(self.id, CR.message_for_event(self, int(event_index)), session=self)

    def stop(self, going_on=None):
        """Stop the turn. going_on: the turn Try again stops to carry on from it (ui/carry_on.py)."""
        self._going_on = going_on
        gs = self.gs
        if gs and gs.get("auto") and gs.get("status") in ("drafting", "review") and not gs.get("turns"):
            self.set_goal("", resend=False)          # Stop before an automatic goal started: it does not start
        with self.lock:
            self._stop_req = True                    # checked before the agent starts: its own flag resets then
            if getattr(self, "state", "idle") in _BUSY:
                self._was_stopped = True             # a request really was cut short
            had = bool(self.queue)
            self.queue = []
            if had:
                self._box().drop("queue")
            pend = list(self.pendings.values())
        if had:
            self.emit({"type": "queued", "text": "", "n": 0})
        if self.agent:
            self.agent.stop()
        if not getattr(self.agent, "keep_builds", False):      # (not the user's Stop: the chat closes)
            from meshpool_harness.agent import office_jobs as OJ
            OJ.stop_scope(self.id)                   # a build taken up when the chat was opened runs in this process
        for p in pend:
            p["ev"].set()

    def set_mode(self, mode: str, save: bool = True):
        """Change the access mode. save=False is for this run only: the chat's stored mode stays as it was."""
        self.agent.mode = self.mode = C.normalize_mode(mode, "ask")
        if save:
            write_meta(self.id, mode=self.mode)      # restored on resume: an Ask chat stays Ask
        if hasattr(self.agent, "apply_mode"):
            try:
                self.agent.apply_mode()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.Session.set_mode")

    def view(self, since: int) -> dict:
        self.touched = time.time()
        JOB.seen(self)                               # before the events are read: its own event is one of them
        with self.lock:
            n = len(self.events)
            raw = self.events[since:]
        evs = [e for e in raw if not e.get("gone")]  # a folded reply's deltas: its assistant event shows the text
        evs = [_with_plain(e, self.workdir) for e in evs]
        a = self.agent
        meta = read_meta(self.id)
        try:
            oq = (a.pending_question() or {}).get("id") if hasattr(a, "pending_question") else None
        except Exception:  # noqa: BLE001
            oq = None
        with self.lock:
            open_ids = [k for k, p in self.pendings.items() if not p.get("closed")]
        try:
            ops = a.office_open_ops() if hasattr(a, "office_open_ops") else []
        except Exception:  # noqa: BLE001
            ops = []
        return {"id": self.id, "workdir": self.workdir, "state": self.state, "mode": C.effective_mode(a.mode),
                "open": {"approvals": open_ids, "question": oq, "office_ops": ops},
                "turn_started": getattr(self, "t_turn", None) if self.state in ("working", "waiting") else None,
                # True while a model request is made or waited on, False when none is; None when the harness cannot say
                "model_inflight": (getattr(a, "model_req_at", None) is not None) if hasattr(a, "model_req_at") else None,
                # the model is busy: seconds to the next try and until it gives up; None once it answered (retry_ok)
                "rate_wait": a.rate_wait() if hasattr(a, "rate_wait") and self._retry_open else None,
                "title": meta.get("title") or nice_title(a.title), "pinned": bool(meta.get("pinned")),
                "project_id": _project_of(meta, self.workdir), "scratch": bool(meta.get("scratch")),
                "code_mode": meta.get("code_mode"),       # False: a chat in a folder that was never started from the Code tab
                "usage": a.usage, "context": getattr(a, "context", None), "kind": self.kind,
                "harness": {k: self.harness.get(k) for k in ("id", "name", "type", "description", "models", "provider",
                                                             "providers", "runs_on")},
                "model": (a.current_model() if hasattr(a, "current_model") else
                          getattr(a, "model", None) or a.agent_info.get("name", self.harness["name"])),
                "harness_models": getattr(a, "available_models", None), "plan": self.plan, "goal": self.goal,
                "goal_state": self._goal_public(),
                "effort": self.effort,
                "style": self.style_id() or _default_style(), "incognito": bool(self.incognito),
                "no_internet": bool(self.no_internet), "internet_off": self.internet_off(),
                "worktree": meta.get("worktree") or None, **_versions(meta),
                "epoch": self.epoch, "turns": _own_turns(self.cp),
                "checkpoints_note": self.cp.disabled if self.cp else "",
                "events": evs, "total": since + len(raw) if since <= n else n,
                "mcp": self.mcp.status() if self.mcp else None, "trust": _trust_note(self.workdir), "job": JOB.view(self),
                "book": FIG.view(self)}

    def quitting(self):
        """meshpool closes: said on disk before anything ends, so the next start goes on from the finished steps of a
        build, or says why there is no file."""
        from meshpool_harness.agent import office_jobs as OJ
        self.quits = True
        if self.agent:
            if not getattr(self.agent, "quits", False):       # a Stop pressed before this stays one in what the model reads
                self.agent.stopped_first = bool(getattr(self.agent, "_stop", False))
            self.agent.quits = True
        OJ.mark_quit([self.id])
        # The chat as it is now, with the last seconds of a reply still being written. Ending the turn from here on is
        # not the user's Stop: it is not saved, so the next start says meshpool closed and offers Continue.
        try:
            self._persist()
            self._quit_saved = getattr(self, "_quit_saved", False) or bool(getattr(self, "_turn_open", False))
        except Exception as _e:  # noqa: BLE001 - closing never fails
            swallowed(_e, "ui.agent_api.Session.quitting")

    def close(self, end_terminals: bool = True):
        """The chat is closed: it stops, and its MCP servers, its agent and the shells and commands it ran in the
        Terminal panel end. end_terminals=False: only this copy of a chat that stays open is dropped. A deck or
        workbook it still builds is stopped only when the chat is deleted; quits (set by quitting()) ends it as quit."""
        if getattr(self, "quits", False):
            self.quitting()                           # again: what it started since
        if hasattr(self.agent, "stop"):
            self.agent.keep_builds = not getattr(self, "deleted", False)
        self._closed = True                           # an MCP start still running closes its servers when it finishes
        self._goal_hold(False)                        # goal.json keeps the goal; reopening the chat picks it up
        self.stop()
        if end_terminals:
            try:
                from meshpool_harness.ui import workbench as W
                W.term_stop_owner(getattr(self, "id", ""))
            except Exception as _e:  # noqa: BLE001 - a terminal that is already gone is fine
                swallowed(_e, "ui.agent_api.Session.close")
        _release(getattr(self, "id", ""))
        starting = getattr(self, "_mcp_starting", None)
        if starting is not None:                     # its servers are still starting: they stop what they started
            starting.close()
        if self.mcp:
            self.mcp.close()
        if hasattr(self.agent, "close"):
            self.agent.close()


# ---------- module API used by server.py ----------------------------------------------------------------------------

def _default_style() -> str:
    try:
        from meshpool_harness import styles as ST
        return ST.default_id()
    except Exception:  # noqa: BLE001
        return "normal"


_TRUST_NOTES: dict = {}             # workdir -> (stamp of the files the note depends on, note)


def _trust_stamp(workdir: str) -> tuple:
    """What the trust note depends on: the trusted-folders files and the project's risky files (inode, mtime, size)."""
    from meshpool_harness import trust as TR
    w = Path(workdir)
    out: list = [os.environ.get("MH_TRUST_PROJECT", ""), str(C.home())]
    for f in (TR._store(), C.home() / "trusted_projects.json", w / ".meshpool" / "hooks.json",
              w / ".meshpool" / "permissions.json", w / ".mcp.json", w / ".meshpool" / "mcp.json"):
        try:
            st = os.stat(f)
            out.append((st.st_ino, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _trust_note(workdir: str) -> dict | None:
    """When the folder has hooks or allow rules that are being ignored until the user trusts it. Every chat view asks,
    so the answer is kept until one of the files it depends on changes."""
    if not workdir:
        return None
    try:
        from meshpool_harness import trust as TR
        stamp = _trust_stamp(workdir)
        hit = _TRUST_NOTES.get(workdir)
        if hit and hit[0] == stamp:
            return dict(hit[1], files=list(hit[1]["files"])) if hit[1] else None
        files = TR.needs_prompt(workdir)
        note = {"files": files, "text": TR.message(workdir)} if files else None
    except Exception:  # noqa: BLE001 - a status line must never break the chat view
        return None
    if len(_TRUST_NOTES) > 200:
        _TRUST_NOTES.clear()
    _TRUST_NOTES[workdir] = (stamp, note)
    return dict(note, files=list(files)) if note else None


def create(body: dict) -> dict:
    """Start a chat. A private folder made for it is removed again when anything before the chat exists fails (M20-04)."""
    made: list = []
    try:
        return _create(body, made)
    except BaseException:
        from meshpool_harness import project_store as PS
        for p in made:
            PS.remove_scratch(p)
        raise


def _create(body: dict, made: list) -> dict:
    from meshpool_harness import policy as POL
    POL.enforce_model(str(body.get("model") or ""))   # a new chat on a model the policy forbids: refused (ValueError)
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui.desktop import default_project
    wd = (body.get("workdir") or "").strip().strip('"')
    pid = (body.get("project_id") or "").strip()
    if pid and not PS.get_meta(pid):
        raise ValueError("That project does not exist any more.")
    link = (PS.get_meta(pid).get("link") or {}) if pid else {}
    scratch = False
    if not wd and link.get("path"):                 # a chat in a project with a linked folder or repository works there
        wd = link["path"]
        if not Path(wd).is_dir():
            raise ValueError(f"This project's folder ({wd}) was moved or deleted. Link it again on the project page.")
    if not wd:                                      # a chat that needs no folder: it gets a private one
        wd, scratch = PS.new_scratch(pid), True
        made.append(wd)
    elif Path(wd).expanduser().resolve() == default_project().resolve():
        wd = str(default_project())
        Path(wd).mkdir(parents=True, exist_ok=True)
    harness, routed = body.get("harness") or None, None
    kind_given = body.get("kind")
    office = str(body.get("office") or "")[:20]
    if office:
        # The Office panel's chat edits the open workbook, deck or document with the live document tools, which only
        # meshpool's own agent has: never Auto's pick or the user's default agent (Hermes, Codex...), which would
        # answer in words. It is the panel's own chat and is not listed in the app.
        harness, kind_given = HR.builtin_for("cowork"), "cowork"
    kind = kind_given or ("code" if link.get("path") else "cowork")
    task = body.get("task") or ""
    hr = None
    try:                                            # the specialised harness: a few ms, no model call
        from meshpool_harness import hrouter as HRR
        from meshpool_harness.hrouter.specs import get as spec_of
        hr = HRR.route(task, files=body.get("files") or [], workdir=wd, kind=kind,
                       force=body.get("spec") or None) if (task or body.get("spec")) else None
    except Exception:  # noqa: BLE001
        hr = None
    if (harness or HR.default_for(kind)) == "meshpool-auto":
        from meshpool_harness import harness_router as HRT
        if not kind_given and kind == "code":
            # Chat mode in a linked folder: office work is Work's (Priya: rooms.xlsx in her Studio folder went to Codex
            # as "docs words in a Code chat"). The Code tab (kind given) keeps its own agents (S-04).
            try:
                from meshpool_harness.office_intent import office_work
                if office_work(task, body.get("files") or []):
                    kind = "cowork"
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api._create")
        routed = HRT.route(task, kind, category=spec_of(hr.spec).backend if hr else None,
                           model=body.get("model") or None)
        harness = routed["harness"]
        if not kind_given:                          # no Work or Code switch: the agent Auto picked decides the kind
            try:
                m = HR.get(harness).get("mode")
                kind = m if m in HR.MODES else kind
            except (KeyError, ValueError):
                pass
    model = body.get("model") or None
    try:
        from meshpool_harness import providers as PV
        h = HR.get(harness or HR.default_for(kind))
        if model and h.get("providers") and PV.split(model)[0] not in h["providers"]:
            model = None                            # a model this agent cannot run: it uses its own default
    except (KeyError, ValueError):
        pass
    plan = body.get("plan")
    if isinstance(plan, str):
        plan = plan.strip().lower() in ("1", "true", "yes", "on")
    if plan is None:                                # no say in the request: Settings, "Plan first", decides
        try:
            from meshpool_harness.ui import account_api as SV2
            plan = SV2.profile()["plan_first"]
        except Exception:  # noqa: BLE001
            plan = False
    from meshpool_harness import offline as OFF
    no_net = bool(body.get("no_internet")) or bool(pid and PS.get_meta(pid).get("no_internet"))   # a project's setting is inherited
    if no_net or OFF.global_off():
        try:
            h_now = HR.get(harness or HR.default_for(kind))
        except (KeyError, ValueError):
            h_now = {}
        if OFF.harness_refusal(h_now):              # agents meshpool does not run cannot be kept offline
            if routed:                              # Auto picked one: use meshpool's own agent instead
                harness, routed = HR.builtin_for(kind) or "meshpool-code", None
            else:
                raise ValueError(OFF.harness_refusal(h_now))
    wt, made_wt = _chat_worktree(body, wd, kind, scratch, task)
    if wt:
        wd = wt["workdir"]                          # the chat works in its own isolated copy of the folder
    try:
        s = Session(workdir=wd, mode=body.get("mode"), harness=harness,
                    kind=kind, model=model, plan=bool(plan), no_mcp=bool(body.get("no_mcp")), no_internet=no_net)
    except BaseException as e:
        if scratch:                                 # the private folder made above must not be left behind
            PS.remove_scratch(wd)
        if made_wt:
            from meshpool_harness import worktrees as WT
            WT.discard(wt["id"])
        if isinstance(e, OSError) and e.errno in (errno.EMFILE, errno.ENFILE):
            # not "[Errno 24] Too many open files": say what to do (the page shows this text where Send was pressed)
            raise ValueError("meshpool cannot start another chat: this computer's limit of open files was reached. "
                             "Close the chats you are not using, then send again.") from e
        raise
    made.clear()                                    # the chat exists: it owns its folder now
    if body.get("effort"):
        s.set_effort(str(body["effort"]))
    if wt:
        from meshpool_harness import worktrees as WT
        WT.set_owner(wt["id"], "chat", s.id)
        write_meta(s.id, worktree=WT.summary(wt))
    if hr is not None:
        try:
            from meshpool_harness.hrouter.route import addon
            if hasattr(s.agent, "set_route"):
                s.agent.set_route(hr, task)
                s.agent.save()
            else:
                s.route_addon = addon(hr)
            write_meta(s.id, route=hr.spec, route_label=hr.label, route_profile=hr.profile or None)
            if hr.spec not in ("general", "docs"):
                s.emit({"type": "status", "route": hr.to_dict(),
                        "text": f"Working as: {hr.label}."})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api._create")
    if routed:
        # The chat shows a short neutral label; why Auto picked it travels with the event for the Session panel.
        using_ev = {"type": "status", "using": True, "text": f"Using {_short_harness(routed['name'])}",
              "auto": {"harness": routed["harness"], "category": routed.get("category"), "reason": routed.get("reason")}}
        try:                                        # S-04: Auto picked something other than the mode's own agent: one click back
            back = HR.own_for(kind)
            if back and back != routed["harness"]:
                using_ev["back"] = {"harness": back, "name": HR.get(back)["name"]}
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api._create")
        s.emit(using_ev)
        write_meta(s.id, routed=routed["harness"])
    else:
        try:
            s.emit({"type": "status", "using": True, "text": f"Using {_short_harness(HR.get(harness or HR.default_for(kind))['name'])}"})
        except (KeyError, ValueError):
            pass
    write_meta(s.id, project_id=pid or "", scratch=bool(scratch),
               code_mode=(kind_given == "code") if kind == "code" else None)
    if office:
        write_meta(s.id, office=office)     # made from the Code tab, or only in a folder
    if body.get("terminal"):                        # started in the terminal: the app's first start still onboards
        write_meta(s.id, terminal=True)
    if body.get("memory_exclude"):                  # facts left out before the first message (the context X-ray)
        write_meta(s.id, memory_exclude=[str(i) for i in body["memory_exclude"]][:200])
    if body.get("incognito"):                       # no memory read or written, no learning, nothing logged for insights
        s.incognito = True
        write_meta(s.id, incognito=True)
    if no_net:                                      # kept with the chat: it stays off after a restart
        write_meta(s.id, no_internet=True)
    try:
        from meshpool_harness import styles as ST
        picked = str(body.get("style") or "")
        write_meta(s.id, style=picked if picked and ST.get(picked) else ST.default_id())   # fixed for this chat
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._create")
    if body.get("effort") and hasattr(s.agent, "effort"):
        try:
            s.set_effort(str(body["effort"]))
        except ValueError:
            pass
    if pid:
        PS.touch(pid)
    with LOCK:
        LIVE[s.id] = s
    _claim(s.id)
    _start_reaper()
    if not scratch and not pid and not body.get("terminal"):
        # The app's folder list is folders the user chose in the app. First-hour run, 0.0.18: the terminal's folder
        # (~/work, where the command was typed) went on it, and the app's next start made it a pinned project.
        try:
            from meshpool_harness.ui import workbench as W
            W.add_project(wt["source"] if wt else s.workdir)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api._create")
    return s.view(0)


def _chat_worktree(body: dict, wd: str, kind: str, scratch: bool, task: str) -> tuple:
    """(record, made here) of the isolated copy a new chat works in, or (None, False). ``worktree_id``: a copy made
    for it already (a scheduled run); ``worktree: true``: a Code chat asked for one ("Work in an isolated copy")."""
    from meshpool_harness import worktrees as WT
    if body.get("worktree_id"):
        return WT.get(str(body["worktree_id"])), False
    if body.get("worktree") and not scratch and wd:
        if kind != "code":
            raise ValueError("Isolated copies are for Code chats.")
        return WT.create(wd, owner_kind="chat", title=(task or "").strip()[:80]), True
    return None, False


def worktree_users(folder: str, exclude: str = "") -> list:
    """Open chats that work directly in ``folder`` (not in an isolated copy of it): a new chat there is offered one."""
    from meshpool_harness import worktrees as WT
    want = WT._norm(folder)
    with LOCK:
        live = list(LIVE.values())
    out = []
    for s in live:
        if s.id == exclude or getattr(s, "deleted", False) or not s.workdir:
            continue
        m = read_meta(s.id)
        if WT._norm(s.workdir) == want and not m.get("worktree"):
            out.append({"id": s.id, "title": m.get("title") or nice_title(s.agent.title or "New chat"),
                        "state": s.state})
    return out


def _known_models(prov: str) -> set | None:
    """Model ids (without the provider prefix) a provider is known to serve, from the lists already read; None when
    no list is known, so a model picker that is offline never blocks a name. Never a network call."""
    try:
        if prov == "chatgpt":                  # its list leaves out hidden models that still work: no check
            return None
        from meshpool_harness.ui import workbench as W
        return W.known_models()
    except Exception:  # noqa: BLE001 - a check that cannot run allows the name
        return None


def _unreachable(base: str, timeout: float = 3.0):
    """Why nothing answers at a model endpoint's address ("nothing answered at that address (connection refused)"),
    "" when a connection opens, None when a direct connection says nothing (a proxy is in the way, no address)."""
    import socket
    import urllib.request
    from urllib.parse import urlparse
    try:
        u = urlparse(str(base or ""))
        host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return None
    if not host or (urllib.request.getproxies().get(u.scheme or "http") and not urllib.request.proxy_bypass(host)):
        return None
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return ""
    except ConnectionRefusedError:
        return "nothing answered at that address (connection refused)"
    except socket.gaierror:
        return "its name could not be found (DNS lookup failed)"
    except OSError as e:
        if getattr(e, "errno", None) in (101, 113, 10050, 10051, 10065):
            return "this computer has no network route to it"
        return ""                                    # a slow connection is not a dead one


def _short_harness(name: str) -> str:
    """'Meshpool Work' and 'Meshpool Code' read as Meshpool; Codex, Pi, OpenCode and Hermes keep their names."""
    return "meshpool" if str(name).lower().startswith("meshpool") else str(name)


_REAPER: list = []


KEEP_IDLE, KEEP_IDLE_S = 20, 300.0        # unused chats held open at most, and how long each one is held all the same


def _runs_background(s) -> bool:
    """A command the agent left running (bash_start: a dev server). Closing its chat would leave it running with nobody
    able to read or stop it."""
    bg = getattr(getattr(getattr(s, "agent", None), "ws", None), "__dict__", {}).get("_bg") or {}
    return any(e["p"].poll() is None for e in list(bg.values()))


def _builds(sid: str) -> bool:
    """A deck, workbook or analysis of this chat still builds (an outside agent's office server ends with the chat)."""
    from meshpool_harness.agent import office_jobs as OJ
    return bool(OJ.unfinished(sid))


def _reap_once(idle_s: float) -> list:
    """Close threads nobody has used for idle_s seconds: not working, not waiting for an answer, not viewed. Their
    MCP servers and harness processes end; opening the thread again resumes it from its saved state. Of more than
    KEEP_IDLE unused threads the longest unused close after KEEP_IDLE_S: each open one holds about 0.4 MB, and a busy
    quarter of an hour can open a hundred."""
    now, closed = time.time(), []
    with LOCK:
        from meshpool_harness.ui import pty_term as PT
        from meshpool_harness.ui import workbench as W
        idle = [(sid, s) for sid, s in LIVE.items()
                if s.state not in ("working", "waiting", "starting") and not s.pendings and not s.queue
                and now - getattr(s, "touched", now) > min(idle_s, KEEP_IDLE_S)
                and not PT.owns_live(sid) and not W.term_owns_live(sid)    # a shell left open (a dev server in it) keeps its chat open
                and not _runs_background(s) and not _builds(sid)]
        idle.sort(key=lambda x: x[1].touched)
        extra = len(idle) - KEEP_IDLE
        idle = [(sid, s) for i, (sid, s) in enumerate(idle) if i < extra or now - s.touched > idle_s]
        for sid, _ in idle:
            LIVE.pop(sid, None)
    for sid, s in idle:
        try:
            s.close()
        except Exception as _e:  # noqa: BLE001 - a helper that is already gone is fine
            swallowed(_e, "ui.agent_api._reap_once")
        closed.append(sid)
    return closed


def _idle_s() -> float:
    """MH_IDLE_CLOSE_S (default 900; 0 = never): how long an unused thread keeps its helper processes."""
    from meshpool_harness import lowmem
    return lowmem.idle("MH_IDLE_CLOSE_S", 900.0, floor=120.0)


def _start_reaper():
    idle_s = _idle_s()
    if _REAPER:
        return
    purge_due()                                    # chats deleted before the app last closed
    if idle_s <= 0:
        return

    def loop():
        while True:
            time.sleep(min(60.0, max(5.0, idle_s / 4)))
            for step in (purge_due, lambda: _reap_once(idle_s)):
                try:
                    step()
                except Exception as _e:  # noqa: BLE001 - one bad chat folder must not end the clean-up for good
                    swallowed(_e, "ui.agent_api._start_reaper")
    th = threading.Thread(target=loop, daemon=True, name="meshpool-reaper")
    _REAPER.append(th)
    th.start()


class ChatBusy(ValueError):
    """The chat is open in another running Meshpool process (the terminal or the app): two would overwrite each other."""


def _live_file(sid: str) -> Path:
    return SESSIONS / sid / "live.json"


_CLAIMS: dict = {}                  # chat id -> its open lock file (fsio.hold): free again when this process ends


def _claim(sid: str, write: bool = True) -> None:
    """Record that this process has the chat open. Another live process that has it refuses (ChatBusy); a dead one's
    claim (a crash) is taken over, also when another program has its number now."""
    f = _live_file(sid)
    try:
        rec = json.loads(f.read_text(encoding="utf-8"))
        rec = rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        rec = {}
    pid, held = rec.get("pid"), None
    other = isinstance(pid, int) and pid != os.getpid() and HR._pid_alive(pid)
    if sid not in _CLAIMS and f.parent.is_dir():
        try:
            held = fsio.hold(f.with_name("live.lock"))
            other = held is None or (other and not rec.get("held"))      # an older version holds no lock file
        except OSError:                               # no locks here, or no room: its number alone says it
            pass
    if other:
        if held is not None:
            held.close()
        where, way = "the terminal", "Type /exit there"
        if rec.get("frontend") != "terminal":           # the app has no button that closes a chat: _reap_once lets go of it
            idle = _idle_s()
            where, way = "the meshpool app", "Quit meshpool" + (
                f", or open another chat there and wait about {max(1, round(idle / 60))} minutes" if idle > 0 else "")
        raise ChatBusy(f"This chat is open in {where} (process {pid}). {way}. Or work in a copy: meshpool chats fork {sid}")
    if not write:
        if held is not None:
            held.close()
        return
    if held is not None:
        _CLAIMS[sid] = held
    if not f.parent.is_dir():
        return
    try:
        fsio.atomic_write_json(f, {"pid": os.getpid(), "frontend": os.environ.get("MESHPOOL_FRONTEND") or "app",
                                   "t": time.time(), "held": sid in _CLAIMS}, indent=None, fsync=False)
    except OSError:
        pass


def _release(sid: str) -> None:
    if not sid:
        return
    f = _live_file(sid)
    try:
        if json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():
            f.unlink()
    except (OSError, ValueError, AttributeError):
        pass
    held = _CLAIMS.pop(sid, None)
    if held is not None:
        held.close()


def _stale(s: Session) -> bool:
    """An idle chat whose session.json another process has written since: its copy here is out of date."""
    if (getattr(s, "state", "") != "idle" or getattr(s, "pendings", None)
            or not hasattr(getattr(s, "agent", None), "messages") or not getattr(s, "id", "")):
        return False
    try:
        m = (SESSIONS / s.id / "session.json").stat().st_mtime
    except OSError:
        return False
    if m <= s._saved_mtime + 0.001:
        return False
    if not all(isinstance(x, dict) for x in s.agent.messages):
        return False                                    # Pi / ACP agents keep no Meshpool message list ([None])
    if len(saved_messages(s.id)) != len([x for x in s.agent.messages if x.get("role") != "system"]):
        return True
    s._saved_mtime = m                                  # same content: our own write
    return False


class ProjectMissing(ValueError):
    """The chat's project folder was moved or deleted: its history can be read but not continued."""


_OPENING: dict = {}                 # chat id -> [lock, users]: only one request builds the Session of a saved chat


@contextlib.contextmanager
def _opening(sid: str):
    """The gate for building chat sid's Session. Dropped once nobody holds or waits for it, so the table holds only
    chats being opened right now, not every chat ever opened."""
    with LOCK:
        gate = _OPENING.get(sid)
        if gate is None:
            gate = _OPENING[sid] = [threading.Lock(), 0]
        gate[1] += 1
    try:
        with gate[0]:
            yield
    finally:
        with LOCK:
            gate[1] -= 1
            if gate[1] == 0 and _OPENING.get(sid) is gate:
                del _OPENING[sid]


def get(sid: str, no_mcp: bool = False) -> Session:
    if sid in DELETED or read_meta(sid).get("deleted"):
        raise KeyError(sid)
    with LOCK:
        s = LIVE.get(sid)
    if s and _stale(s):                          # another front end wrote this chat: show what it wrote
        with LOCK:
            if LIVE.get(sid) is s:
                del LIVE[sid]
        s.close(end_terminals=False)             # the chat itself stays open: its shells too
        s = None
    if s:
        return s
    with _opening(sid):                          # polls reopen the same chat at once: build one Session, not many
        with LOCK:
            s = LIVE.get(sid)
        if s:
            return s
        _claim(sid, write=False)                 # refuses while another running process has this chat open
        s = Session(resume_id=sid, **({"no_mcp": True} if no_mcp else {}))    # reopen a saved session
        _claim(sid)
        with LOCK:
            dead = sid in DELETED or bool(read_meta(sid).get("deleted"))   # deleted while it was being built
            live = s if dead else LIVE.setdefault(sid, s)
        if dead:
            try:
                s.deleted = True
                if getattr(s, "agent", None) is not None:
                    s.agent.deleted = True
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.get")
            s.close()
            raise KeyError(sid)
        if live is not s:
            s.close(end_terminals=False)         # a second copy of an open chat
            _claim(sid)
        else:
            try:                                 # a build that failed while the chat was closed
                from meshpool_harness import job_notices as JN
                from meshpool_harness.agent import office_jobs as OJ
                OJ.settle(sid)
                _say_failed_builds(s, JN.pending(sid))
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.get.notices")
        return live


def session_action(sid: str, act: str, b: dict) -> dict:
    """What the app's /api/agent/<id>/(send|stop|answer|mode|compact|grade|model|plan|goal|revert|route|harness|style|
    effort) routes do; the terminal's slash commands and `meshpool chats` call it too. Returns the chat's view."""
    s = get(sid)
    since = int(b.get("since", 10 ** 9))
    home = str(getattr(s.agent, "root", "") or "")
    if act in ("send", "retry") and home and not Path(home).is_dir():      # moved while the chat was open: nothing could be read or saved
        raise ValueError(f"This chat's folder {Path(home).name} was moved or deleted, so the message was not sent. "
                         "Put the folder back, or start a new chat in the folder you use now.")
    if act == "send":
        s._attached = []
        r = s.send(b.get("text", ""), images=b.get("images") or None, interrupt=bool(b.get("interrupt")),
                   files=b.get("files") or None)
        return dict(s.view(since), sent=r, attached=list(getattr(s, "_attached", None) or []))
    if act == "take_back":                          # a message sent while the agent worked, back to the box
        return dict(s.view(since), taken=s.take_back())
    if act == "retry":                              # Try again: stop, then the last message again, shown once
        return dict(s.view(since), sent=s.retry())
    if act == "probe":                              # Retry now, on the outage line: check the endpoint at once
        from meshpool_harness.core import gateway as GW
        return dict(s.view(since), probed=GW.probe_now())
    if act == "stop":
        s.stop()
    elif act == "grade":
        s.grade(float(b.get("ask") or 0))
    elif act == "answer":
        s.answer(str(b.get("id", "")), b.get("decision", "no"), b.get("note", ""))   # ap-<hex> ids (ws09)
    elif act == "run_report":                       # Report this run: one zip of what went in, what ran and what came out
        import base64
        import tempfile

        from meshpool_harness.core import runtrace as RT
        with tempfile.TemporaryDirectory() as td:
            z = RT.bundle(SESSIONS / s.id, Path(td) / "run.zip")
            data = Path(z).read_bytes()
        return dict(s.view(since), report={"name": f"meshpool-run-{s.id}.zip", "data": base64.b64encode(data).decode()})
    elif act == "run_log":                          # /log: the chat's full log as one readable Markdown file
        from meshpool_harness.core import runtrace as RT
        sd = Path(getattr(s.agent, "dir", None) or SESSIONS / s.id)      # where this chat's trace is written
        return dict(s.view(since), log={"name": f"Chat log {s.id}.md", "text": RT.absolute_links(RT.render_log(sd), sd)})
    elif act == "compact":
        if s.state in ("working", "waiting"):
            raise ValueError("Wait for the task to finish or stop it, then compact.")
        r = s.agent.compact_now(str(b.get("focus") or "")) if hasattr(s.agent, "compact_now") else None
        return dict(s.view(since), compacted=r)
    elif act == "mode":
        s.set_mode(b.get("mode", "ask"))
    elif act == "model":
        s.set_model(b.get("model", ""), check=True)
    elif act == "harness":
        s.switch_harness(b.get("harness", ""))
    elif act == "route":
        s.set_route(b.get("spec", ""))
    elif act == "plan":
        s.set_plan(bool(b.get("on")))
    elif act == "internet":
        s.set_no_internet(bool(b.get("off")))
    elif act == "goal":
        if b.get("op"):                             # the goal card: start, edit, resume, cancel_resume, clear, dismiss
            s.goal_action(str(b["op"]), b)
        else:
            s.set_goal(b.get("text", ""), bar=b.get("bar"))
    elif act == "job":                               # a line of the job sheet changed on the screen
        said = JOB.change(s, b)
        return dict(s.view(since), **said)
    elif act == "figures":                           # a figure on the screen and its cell (figure_api.py)
        return FIG.answer(s, b)
    elif act == "style":
        s.set_style(b.get("style", ""))
    elif act == "effort":
        s.set_effort(b.get("effort", ""))
    elif act == "undo_plan":                         # what Undo would do, touching nothing (the dialog before it)
        if not s.cp:
            raise ValueError("No checkpoints for this chat.")
        plan = s.cp.revert_to_before(int(b.get("turn", 0)), dry=True)
        return {**plan, "words": undo_words(plan)}
    elif act == "revert":
        turn, undone = int(b.get("turn", 0)), None
        if str(b.get("what") or "both") == "chat":   # the conversation only: the files stay as they are
            pos = s._turn_cut(turn)
            if pos is None:
                raise ValueError("That reply cannot be taken back without its files.")
            try:
                n = sum(1 for t in s.cp.turns() if int(t.get("n") or 0) >= turn) if s.cp else 1
            except Exception:  # noqa: BLE001
                n = 1
            s.rewind(pos, files=False)
            s.note_undo(undo_note({}, n, files=False))
        else:
            u = s.revert(turn)
            undone = {**{k: list(u.get(k) or []) for k in ("deleted", "restored", "kept")}, "said": undo_message(u)[0]}
        if not b.get("keep_versions"):               # Undo or Edit: the earlier answers belonged to that message
            with s.lock:                             # the page's number for a message, not the checkpoint's: that runs ahead after an Undo
                left = sum(1 for e in s.events if e.get("type") == "user" and not e.get("steer"))
            vs = {k: v for k, v in (read_meta(s.id).get("versions") or {}).items() if k.isdigit() and int(k) <= left}
            write_meta(s.id, versions=vs)
        if undone is not None:                         # the app closes or refreshes a preview of these files
            return dict(s.view(since), undone=undone)
    else:
        raise ValueError("Unknown chat action.")
    return s.view(since)


def view(sid: str, since: int) -> dict:
    """A chat for the page. A chat whose project folder is gone still shows its history, read-only."""
    try:
        return get(sid).view(since)
    except ProjectMissing as e:
        tr = _transcript(sid) or {}
        evs = tr.get("events") or events_from_messages(saved_messages(sid))
        evs = [_with_plain(dict(x, i=i)) for i, x in enumerate(evs)]
        evs.append({"type": "error", "i": len(evs), "text": f"This chat's project folder ({e}) was moved or deleted, "
                    "so it can't continue here. Its history is above; start a new chat to keep working."})
        meta = read_meta(sid)
        return {"id": sid, "workdir": str(e), "state": "idle", "readonly": True, "mode": "ask", "kind":
                meta.get("kind") or "code", "title": meta.get("title") or "Chat", "pinned": bool(meta.get("pinned")),
                "usage": {}, "harness": {}, "model": meta.get("model"), "plan": False, "goal": meta.get("goal", ""), "epoch": 0, "turns": [],
                "checkpoints_note": "", "events": evs[since:], "total": len(evs), "mcp": None}


def _project_of(meta: dict, workdir: str, legacy: dict | None = None) -> str:
    """The project a chat belongs to: the one stored with it (an empty string means it was taken out of its project);
    for chats made before projects existed, the project that was made from the folder they work in."""
    if "project_id" in meta:
        return meta.get("project_id") or ""
    if legacy is None:
        try:
            from meshpool_harness import project_store as PS
            legacy = PS.legacy_map()
        except Exception:  # noqa: BLE001
            legacy = {}
    return legacy.get(workdir or "", "")


def _listed_project(meta: dict, workdir: str, legacy: dict, kind: str | None = None) -> str:
    """The project a chat is listed under. A Code session whose folder is a project's linked folder is listed under
    that project even when it was started outside it (Code mode, a folder pick): Lina's data question in a project
    became a Code session that was no longer under the project. Listing only: the chat's own project, its
    instructions and memory, stay as stored. A chat taken out of its project (project_unbound) stays out."""
    pid = _project_of(meta, workdir, legacy)
    if pid or meta.get("project_unbound") or (meta.get("kind") or kind) != "code" or not workdir:
        return pid
    return (legacy or {}).get(workdir) or ""          # both paths are stored resolved: no disk access per row


def _list_project(r: dict, m: dict, legacy: dict, live_pids: set) -> None:
    """Set a listed row's project_id (where the sidebar shows it) and project_linked: whether the chat's own project
    is that one. A Code session listed under a project by its folder is not linked, so the menu does not tick it as
    if it were."""
    wd = r.get("workdir") or ""
    pid = _listed_project(m, wd, legacy, r.get("kind"))
    r["project_id"] = pid if pid in live_pids else ""
    r["project_linked"] = bool(r["project_id"]) and _project_of(m, wd, legacy) == r["project_id"]


_ROWS: dict = {}                    # session.json path -> (mtime, size, row): imported histories can be thousands


_LIST_CACHE: list = [0.0, None, ""]       # [time built, decorated rows of the chats saved on disk]
_LIST_TTL = 2.0                        # seconds; writes made here drop the cache at once (list_dirty)
_LIST_LOCK = threading.Lock()


def list_dirty() -> None:
    """A chat was saved, renamed, moved or deleted here: the next sidebar call rebuilds the saved-chat rows."""
    _LIST_CACHE[1] = None


def _decorate(r: dict, m: dict, legacy: dict, live_pids: set) -> dict:
    r["title"] = m.get("title") or r["title"]
    if r["title"] == "New chat":                  # killed before its first message was started: found by that message
        r["title"] = nice_title((WAIT.read(SESSIONS / str(r.get("id") or "-")) or ["New chat"])[0])
    r["pinned"], r["archived"] = bool(m.get("pinned")), bool(m.get("archived"))
    r["renamed"] = bool(m.get("renamed"))         # a name the user gave: never given a "(2)" in the list
    r["unread"] = bool(m.get("unread")) and r.get("state") not in ("working", "waiting")
    r["scheduled"] = bool(m.get("scheduled"))
    r["pr"] = m.get("pr") or None                 # the pull request last seen for this session (the row's icon and card)
    _list_project(r, m, legacy, live_pids)
    r["_m"] = m                                   # kept for the cached rows: projects are re-resolved on every call
    r["scratch"] = bool(m.get("scratch"))
    r["terminal"] = bool(m.get("terminal"))        # started in the terminal (the app's onboarding ignores these)
    r["office"] = m.get("office") or ""             # the Office panel's chat: shown in Excel, Word or PowerPoint only
    r["code_mode"] = m.get("code_mode")           # False: a chat in a folder that was never started from the Code tab
    r["kind"] = m.get("kind") or r.get("kind") or "code"
    if m.get("worktree"):                         # a chat in an isolated copy is listed under the folder it came from
        r["worktree"] = m["worktree"].get("id")
        r["workdir"] = m["worktree"].get("source") or r.get("workdir")
    return r


def _project_info() -> tuple:
    try:
        from meshpool_harness import project_store as PS
        return PS.link_index()
    except Exception:  # noqa: BLE001
        return {}, set()


def _disk_rows() -> tuple:
    """Rows of the saved chats, built from session.json and meta.json at most every _LIST_TTL seconds (the page asks
    every few seconds, and every ask used to stat and decorate every chat)."""
    with _LIST_LOCK:
        t, hit = _LIST_CACHE[0], _LIST_CACHE[1]
        if hit is not None and time.monotonic() - t < _LIST_TTL and _LIST_CACHE[2:] == [str(SESSIONS)]:
            return hit
        rows = {}
        from meshpool_harness import project_store as PS
        if SESSIONS.exists():
            for p in SESSIONS.glob("*/session.json"):
                if p.parent.name.startswith("sub-"):
                    continue
                try:
                    key = SS.stamp(p.parent)
                    hit_row = _ROWS.get(str(p))
                    if hit_row and hit_row[0] == key:
                        rows[hit_row[2]["id"]] = dict(hit_row[2])
                        continue
                    d = SS.read_head(p.parent) or SS.read(p.parent)     # the small head record: no messages loaded
                except OSError:
                    continue
                if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"]:
                    continue
                row = {"id": d["id"], "title": nice_title(d.get("title") or "New chat"),
                       "workdir": PS.moved_home(d.get("workdir")) if d.get("workdir") else d.get("workdir"),
                       "updated": d.get("updated") or 0, "created": d.get("created") or 0, "state": "saved",
                       "kind": d.get("kind") or "code",
                       "harness": HR.retired(d.get("harness") or "") or d.get("harness") or "meshpool-code",
                       "model": d.get("model"),
                       "imported": (d.get("imported") or {}).get("source", "")}
                _ROWS[str(p)] = (key, None, row)
                rows[d["id"]] = dict(row)
        legacy, live_pids = _project_info()
        base = {}
        for sid, r in rows.items():
            m = read_meta(sid)
            if not m.get("deleted"):
                base[sid] = _decorate(r, m, legacy, live_pids)
                base[sid]["cut"] = SS.TranscriptLog(SESSIONS / sid).cut_off()   # its job ended with the app (opening it says so and clears this)
        res = (base, legacy, live_pids)
        _LIST_CACHE[:] = [time.monotonic(), res, str(SESSIONS)]
        return res


def _own_turns(cp) -> list:
    """The checkpoint turns for the page: copies of unchanged files left out of "changed" (workbench.own_changes)."""
    if not cp:
        return []
    from meshpool_harness.ui import workbench as W
    return W.own_changes(cp.turns(), cp.root)


def listing() -> list:
    base, _, _ = _disk_rows()
    legacy, live_pids = _project_info()           # projects change by their own store, so never from the cache
    rows = {}
    for sid, r in base.items():
        if sid not in DELETED:
            r = dict(r)
            m = r.pop("_m")
            _list_project(r, m, legacy, live_pids)
            rows[sid] = r
    with LOCK:
        live = list(LIVE.items())
    for sid, s in live:
        if sid in DELETED:
            continue
        m = read_meta(sid)
        if m.get("deleted"):
            continue
        r = {"id": sid, "title": nice_title(s.agent.title or "New chat"), "workdir": s.workdir,
             "updated": time.time() if s.state != "idle" else rows.get(sid, {}).get("updated", time.time()),
             "state": s.state, "kind": s.kind, "harness": s.harness["id"],
             "created": rows.get(sid, {}).get("created") or getattr(s.agent, "created", 0) or 0}   # one creation time, live or not
        rows[sid] = _decorate(r, m, legacy, live_pids)
        rows[sid].pop("_m", None)
    # P-07: no cap; the page asks for a window (limit, offset). The Office panel's chats live in the panel, not the app.
    return dedupe_titles(sorted((r for r in rows.values() if not r.get("office")), key=lambda r: -r["updated"]))


def listing_page(limit: int = 0, offset: int = 0) -> dict:
    """The sidebar list in windows: the newest ``limit`` chats after ``offset`` (0 = all), with the total and whether more follow."""
    rows = listing()
    if limit and limit > 0:
        window = rows[max(0, offset): max(0, offset) + limit]
        return {"sessions": window, "total": len(rows), "more": max(0, offset) + limit < len(rows)}
    return {"sessions": rows, "total": len(rows), "more": False}


def exists(sid: str) -> bool:
    with LOCK:
        if sid in LIVE:
            return True
    return bool(re.fullmatch(r"[\w-]+", sid or "")) and (SESSIONS / sid).is_dir()


_DEL_LOCK = threading.Lock()
_DEL_TIMERS: dict = {}


def _grace() -> float:
    try:
        return float(os.environ.get("MH_DELETE_GRACE_S", "8"))
    except ValueError:
        return 8.0


def _write_meta_raw(sid: str, m: dict) -> None:
    from meshpool_harness import fsio
    fsio.atomic_write_json(_meta_path(sid), m, indent=None, private=True)
    _METAS.pop(sid, None)


def _has_user_message(sid: str) -> bool:
    with LOCK:
        s = LIVE.get(sid)
    if s is not None:
        with s.lock:
            if any(e.get("type") == "user" for e in s.events):
                return True
    tr = _transcript(sid) or {}
    if any(e.get("type") == "user" for e in tr.get("events") or []):
        return True
    return any(m.get("role") == "user" for m in (_saved(sid) or {}).get("messages") or [] if isinstance(m, dict))


def _chats() -> set:
    """The ids of the chats there are, open or only saved, without the ones that are really deleted."""
    with LOCK:
        ids = set(LIVE)
    if SESSIONS.exists():
        ids |= {p.name for p in SESSIONS.iterdir() if p.is_dir() and _plain_id(p.name) and not p.name.startswith("sub-")}
    return ids - DELETED


def _also_in(sid: str, folder: str, ties: list | None = None) -> list:
    """The other chats that work in this private folder, as a fork does. Those waiting to be deleted, which Undo can
    still bring back, come last. ties: what the chats share, when it was read already."""
    from meshpool_harness import project_store as PS
    if not folder or not PS.is_scratch(folder):
        return []
    out = [o for o in (ties or chat_ties())[1].get(Path(folder).resolve(), ()) if o != sid and o not in DELETED]
    return sorted(out, key=lambda o: bool(read_meta(o).get("deleted")))


def _uploads_of(sid: str) -> set:
    """The chats whose attached files this chat's messages name: itself, the chat it was forked from, and the ones a
    deleted chat in between handed on."""
    m = read_meta(sid)
    came = m.get("forked_from") if isinstance(m.get("forked_from"), dict) else {}
    return {x for x in [sid, came.get("sid"), *(m.get("uploads_of") or [])] if _plain_id(x)}


def uploads_in_use() -> set:
    """The chats, deleted ones too, whose attached files a chat still names."""
    return set().union(*(_uploads_of(o) for o in _chats()))


_TIED = [0]                         # how often a chat was tied to another since the start, as a fork is (write_meta)


def chat_ties() -> list:
    """What the chats share, in one pass over all of them: [_TIED at the time, {private folder: the chats that work in it}, {chat: the
    chats that name its attached files}, the chats it knows]. Who deletes many chats reads this once (_purge), not again for each."""
    ties = [_TIED[0], {}, {}, set()]
    _disk_rows()                                      # the saved chats are read once, for the list
    return _tie(ties, _chats())


def _tie_new(ties: list) -> list:
    """Adds the chats that came since the list was read, by any process: one look at the names, and only the new ones are read."""
    new = {n for n in os.listdir(SESSIONS) if _plain_id(n) and not n.startswith("sub-")} if SESSIONS.is_dir() else set()
    with LOCK:
        new |= set(LIVE)
    return _tie(ties, new - ties[3] - DELETED)


def _tie(ties: list, ids: set) -> list:
    from meshpool_harness import project_store as PS
    _, folders, names, known = ties
    for o in sorted(ids):
        for x in _uploads_of(o):
            names.setdefault(x, set()).add(o)
        with LOCK:
            s = LIVE.get(o)
        try:
            row = _ROWS.get(str(SESSIONS / o / "session.json"))
            wd = getattr(s, "workdir", None) if s is not None else (row[2] if row else SS.read(SESSIONS / o) or {}).get("workdir")
            if wd:
                folders.setdefault(Path(wd if s is not None else PS.moved_home(wd)).resolve(), []).append(o)
                known.add(o)                          # one without a folder is still being made: it is looked at again
        except (OSError, ValueError):
            continue
    return ties


def _purge(sid: str, force: bool = False, ties: list | None = None) -> None:
    """Really remove a deleted chat (stop it, its folder, checks records, private folder). Idempotent; a chat that was
    undeleted meanwhile is left alone. ties: chat_ties(), from who deletes many."""
    import shutil
    with _DEL_LOCK:
        if sid in DELETED and not (SESSIONS / sid).exists():
            return
        m = read_meta(sid)
        if not force and not m.get("deleted"):
            return
        t = _DEL_TIMERS.pop(sid, None)
        if t and t is not threading.current_thread():
            t.cancel()
        try:
            from meshpool_harness import chat_import as CI
            CI.bury(sid)                                  # an imported chat the person deleted stays deleted (M21-02)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api._purge")
        if ties is None:
            ties = chat_ties()
        elif ties[0] != _TIED[0]:                         # a chat was forked since: the fork keeps the folder and the files
            ties[:] = chat_ties()
        scratch_dir = ""
        if m.get("scratch"):
            scratch_dir = (_saved(sid) or {}).get("workdir") or (LIVE[sid].workdir if sid in LIVE else "")
        uploads, names = _uploads_of(sid), ties[2]
        for o in names.get(sid, set()) - {sid} - DELETED:
            ties[0] += bool(write_meta(o, uploads_of=sorted((_uploads_of(o) | uploads) - {o})))
            for x in uploads:
                names.setdefault(x, set()).add(o)
        with LOCK:
            DELETED.add(sid)
            list_dirty()
            s = LIVE.pop(sid, None)
        uploads = {x for x in uploads if names.get(x, set()) <= DELETED}
        import sys as _sys                                # the Office panel's token no longer reaches it
        _sv = _sys.modules.get("meshpool_harness.ui.server")
        if _sv is not None and hasattr(_sv, "OFFICE_CHATS"):
            _sv.OFFICE_CHATS.discard(sid)
    if s:
        s.deleted = True
        s.agent.deleted = True                        # its last save after stopping must not recreate the thread
        s.close()
        end = time.time() + 6
        while s.state in ("working", "waiting") and time.time() < end:
            time.sleep(0.1)
    d = SESSIONS / sid
    if d.is_dir() and d.parent == SESSIONS:
        shutil.rmtree(d, ignore_errors=True)
    for x in uploads:                                 # the files dropped into it go with it, once no fork names them
        shutil.rmtree(C.runs_dir() / "_uploads" / f"chat-{x}", ignore_errors=True)
    list_dirty()
    try:                                              # the look's pictures of its pages go with it
        from meshpool_harness.agent import look as LK
        LK.forget(sid)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._purge")
    try:                                              # its checks records go with it
        from meshpool_harness import checks as CK
        for f in [CK._file(sid), *CK._dir().glob(f"{CK._safe(sid)}_*.jsonl")]:
            f.unlink(missing_ok=True)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._purge")
    if scratch_dir:                                   # the chat's private folder goes with it
        from meshpool_harness import project_store as PS
        with _DEL_LOCK:                               # asked last: stopping the chat took a while, and a chat can have started in it
            for heir in _also_in(sid, scratch_dir, _tie_new(ties))[:1]:   # another works in it, as a fork does: it is that one's now
                write_meta(heir, scratch=True)
                scratch_dir = ""
        PS.remove_scratch(scratch_dir)
    try:                                              # and its words in the search on this computer
        from meshpool_harness.finder import index as FI
        FI.forget_chat(sid)
    except Exception as _e:  # noqa: BLE001 - the next search drops it too
        swallowed(_e, "ui.agent_api._purge")
    try:                                              # and its isolated copy (unmerged work stays on its branch)
        from meshpool_harness import worktrees as WT
        WT.prune_owner("chat", sid)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._purge")


def purge_due() -> list:
    """Purge every chat whose delete grace has run out (also after a restart: the page need not be open)."""
    out, now, grace, ties = [], time.time(), _grace(), None
    if not SESSIONS.exists():
        return out
    for p in list(SESSIONS.glob("*/meta.json")):
        sid = p.parent.name
        m = read_meta(sid)
        if m.get("deleted") and now - float(m.get("deleted_at") or 0) >= grace:
            try:
                ties = ties or chat_ties()
                _purge(sid, ties=ties)
                out.append(sid)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.purge_due")
    return out


def _files_of(sid: str) -> dict:
    """The files a chat made or changed that are still there, for the question before it is deleted. own: they are in the
    chat's private folder, so they go with it (_purge); else they stay in the folder it works in. None are named when
    another chat works in that private folder too: they stay with that one."""
    from meshpool_harness import project_store as PS
    from meshpool_harness.checkpoints import Checkpoints
    from meshpool_harness.ui import workbench as W
    m = read_meta(sid)
    with LOCK:
        s = LIVE.get(sid)
    root = s.workdir if s else (_saved(sid) or {}).get("workdir") or ""
    out = {"own": bool(m.get("scratch")) and PS.is_scratch(root), "folder": Path(root).name if root else "", "names": []}
    if any(not read_meta(o).get("deleted") for o in _also_in(sid, root)):
        return dict(out, own=False)
    if root and Path(root).is_dir():
        with s.lock if s else contextlib.nullcontext():
            evs = list(s.events) if s else (_transcript(sid) or {}).get("events") or []
        turns = s.cp.turns() if s and s.cp else Checkpoints(root, SESSIONS / sid / "checkpoints").turns()
        for e in evs:                                 # a fork has no record of its own for what the first chat made
            if e.get("type") == "checkpoint":
                turns = turns + (e.get("turns") or [])
            elif e.get("type") == "files":
                turns = turns + [{"changed": [f for f in e.get("files") or [] if f.get("path") and f.get("inside") and f.get("new", True)]}]
        out["names"] = [Path(o["path"]).name for o in W.outputs_from(evs, turns, Path(root).resolve())]
    return out


def _versions(meta: dict) -> dict:
    """The earlier answers of a chat's messages for the page, each with the words it answered. One kept before those were
    noted can belong to another message (Undo left it under its number), so it is not shown."""
    asks = meta.get("versions_ask") or {}
    return {"versions": {k: v for k, v in (meta.get("versions") or {}).items() if k in asks}, "versions_ask": asks}


def thread_action(sid: str, body: dict) -> dict:
    act = body.get("action")
    if not exists(sid):
        raise KeyError("That chat no longer exists. Refresh the list.")
    if act == "files":                                # what Delete would take with it, touching nothing
        return _files_of(sid)
    if act == "rename":
        write_meta(sid, title=(body.get("title") or "").strip()[:120], renamed=True)    # the user's own name is never replaced
    elif act in ("pin", "unpin"):
        write_meta(sid, pinned=act == "pin")
    elif act in ("archive", "unarchive"):
        write_meta(sid, archived=act == "archive")
    elif act == "keep_version":                      # Try again: the answer being replaced stays viewable
        turn, text = int(body.get("turn") or 0), str(body.get("text") or "")[:20000]
        if turn < 1 or not text.strip():
            raise ValueError("Give the reply's turn and text.")
        vs = {k: v for k, v in (read_meta(sid).get("versions") or {}).items() if k.isdigit() and int(k) < turn}
        had, was = (read_meta(sid).get("versions") or {}).get(str(turn)) or [], read_meta(sid).get("versions_ask") or {}
        asks = {k: v for k, v in was.items() if k in vs}
        if isinstance(body.get("ask"), str):          # the words it answered: the page shows it under these only
            asks[str(turn)] = body["ask"][:2000]
            had = had if was.get(str(turn)) == asks[str(turn)] else []       # answers to a message that stood here before
        vs[str(turn)] = had[-3:] + [text]
        write_meta(sid, versions=vs, versions_ask=asks)
    elif act in ("seen", "unseen"):                   # the blue dot: a finished chat nobody has opened yet
        write_meta(sid, unread=act == "unseen")
    elif act == "move":                               # into a project, or out of it (project_id empty)
        pid = (body.get("project_id") or "").strip()
        if pid:
            from meshpool_harness import project_store as PS
            if not PS.get_meta(pid):
                raise ValueError("That project does not exist any more.")
        if not read_meta(sid):
            raise KeyError("Chat not found.")
        write_meta(sid, project_id=pid, project_ctx="", project_unbound=not pid)
        try:                                          # the chat's own folder follows it to the new project (M20-01)
            from meshpool_harness import project_store as PS
            wd = (_saved(sid) or {}).get("workdir") or (LIVE[sid].workdir if sid in LIVE else "")
            PS.rebind_chat(wd, pid)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.thread_action")
    elif act == "delete":                             # soft: the server purges it after the grace, page or no page
        import sys as _sys                            # the Office panel's token stops reaching it at once
        _sv = _sys.modules.get("meshpool_harness.ui.server")
        if _sv is not None and hasattr(_sv, "OFFICE_CHATS"):
            _sv.OFFICE_CHATS.discard(sid)
        with _DEL_LOCK:
            if sid in DELETED:
                raise KeyError("That chat no longer exists. Refresh the list.")
            write_meta(sid, deleted=True, deleted_at=time.time())
            old = _DEL_TIMERS.pop(sid, None)
            if old:
                old.cancel()
            if _grace() > 0:
                t = threading.Timer(_grace(), _purge, args=(sid,))
                t.daemon = True
                _DEL_TIMERS[sid] = t
                t.start()
        list_dirty()
        if _grace() <= 0:                         # MH_DELETE_GRACE_S=0: no Undo window, gone at once
            _purge(sid)
    elif act == "undelete":
        with _DEL_LOCK:
            if sid in DELETED or not read_meta(sid).get("deleted"):
                raise ValueError("This chat was already deleted.")
            m = read_meta(sid)
            m.pop("deleted", None)
            m.pop("deleted_at", None)
            _write_meta_raw(sid, m)
            t = _DEL_TIMERS.pop(sid, None)
            if t:
                t.cancel()
        list_dirty()
    elif act == "fork":                               # a new chat from this one, up to a message (default: all of it)
        from meshpool_harness import chat_rewind as CR
        mi = body.get("message_index")
        return {"ok": True, "id": CR.fork(sid, None if mi is None else int(mi))}
    elif act == "discard":                            # a brand-new chat whose first message failed
        if _has_user_message(sid):
            raise ValueError("This chat already has messages.")
        _purge(sid, force=True)
    else:
        raise ValueError("Unknown chat action.")
    return {"ok": True}


_RAW: dict = {}                      # session.json path -> ((mtime, size), text, lowercase text) for search
_RAW_BYTES = [0]
_RAW_CAP = 48 * 1024 * 1024          # characters x 2 copies; beyond it a file is read each time


_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_MARKS = re.compile(r"(\*\*|__|~~|`+)")


def plain_markdown(text: str) -> str:
    """Markdown as plain reading text: no **, `, #, list dashes or link targets (a search snippet is not the rendered reply)."""
    t = _MD_LINK.sub(r"\1", str(text or ""))
    t = re.sub(r"(?m)^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+", "", t)
    t = re.sub(r"(?m)^\s*\|?[\s:|-]{3,}\|?\s*$", " ", t)
    t = _MD_MARKS.sub("", t)
    t = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]*?)\*(?![\w*])", r"\1", t)
    t = t.replace("|", " ")
    return " ".join(t.split())


def _plain_snippet(text: str, q: str, words: list) -> str:
    """About 160 characters of plain text around the first match, starting and ending at a whole word. The note that
    lists a message's files is left out; when a word is only in it (a file's name), the names follow the text."""
    plain = plain_markdown(MF.without_note(text))
    if not all(w in plain.lower() for w in words):
        plain = " ".join([plain, *MF.names(text)]).strip()
    lo = plain.lower()
    j = lo.find(q) if q in lo else min((lo.find(w) for w in words if w in lo), default=0)
    a, b = max(0, j - 60), min(len(plain), j + 100)
    if a > 0 and plain[a - 1] != " ":
        k = plain.find(" ", a)
        a = a if k < 0 or k >= j else k + 1
    if b < len(plain) and plain[b] != " ":
        k = plain.rfind(" ", j, b)
        b = k if k > j else b
    return ("…" if a > 0 else "") + plain[a:b].strip() + ("…" if b < len(plain) else "")


def search(q: str) -> list:
    """Chats that hold every word of q, in any order and anywhere in the chat ("dropped rows" finds "rows were
    dropped"), newest first, with a snippet around the first place a word appears."""
    q = q.strip().lower()
    words = q.split()
    if not words:
        return []
    from meshpool_harness.finder import index as FI
    hits = []
    quick = all(32 <= ord(c) < 127 for c in q) and not any(c in q for c in '"\\')     # plain ASCII text is never escaped in the saved JSON
    for p in SESSIONS.glob("*/session.json") if SESSIONS.exists() else []:
        if p.parent.name.startswith("sub-") or read_meta(p.parent.name).get("incognito"):
            continue                                     # a sub-agent's session, or a chat that leaves no trace
        try:
            page = p.with_name("transcript.jsonl")
            key = (SS.stamp(p.parent), FI._stat(str(page)))
            hit = _RAW.get(str(p))
            if hit and hit[0] == key:
                raw, low = hit[1], hit[2]
            else:
                if quick and not (p.parent / "session.journal").exists():
                    # P-07: a chat that cannot contain the words is skipped from its raw text (no parse, no re-dump)
                    try:
                        low0 = p.read_text(encoding="utf-8", errors="replace").lower() + "\n" + \
                            str(read_meta(p.parent.name).get("title") or "").lower()
                        if page.exists():
                            low0 += page.read_text(encoding="utf-8", errors="replace").lower()
                        if not all(w in low0 for w in words):
                            continue
                    except OSError:
                        continue
                try:
                    sd = SS.read(p.parent)
                except OSError:
                    continue
                if not isinstance(sd, dict):
                    continue
                sd = {k: sd[k] for k in ("id", "title", "workdir", "updated") if k in sd} | {
                    "events": [{"type": r, "text": t} for r, t in FI.chat_parts(p.parent, sd)]}      # what the page shows
                raw = json.dumps(sd, ensure_ascii=False, default=str)
                low = raw.lower()
                if _RAW_BYTES[0] + 2 * len(raw) <= _RAW_CAP:      # keep the text of recent searches in memory, up to a cap
                    old_hit = _RAW.get(str(p))
                    _RAW_BYTES[0] += 2 * len(raw) - (2 * len(old_hit[1]) if old_hit else 0)
                    _RAW[str(p)] = (key, raw, low)
        except OSError:
            continue
        named = str(read_meta(p.parent.name).get("title") or "").lower()
        if not all(w in low or w in named for w in words):
            continue                                     # the name the person gave the chat counts too (F-07)
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"]:
            continue
        if read_meta(d["id"]).get("deleted") or any(h["id"] == d["id"] for h in hits):
            continue
        title = read_meta(d["id"]).get("title") or nice_title(d.get("title") or "New chat")
        # Search what the user reads (titles, messages, replies), not the saved JSON around it.
        texts = [title]
        texts += [e["text"] for e in d.get("events") or []]
        shown = "\n".join(texts).lower()
        if not all(w in shown for w in words):
            continue
        body = texts[1:] or texts                         # the words in the messages, not just in the title, make the snippet
        hit = next((s for s in body if q in s.lower()), None) or \
            max(body, key=lambda s: sum(w in s.lower() for w in words))
        snippet = _plain_snippet(hit, q, words)
        hits.append({"id": d["id"], "title": title, "workdir": d.get("workdir"), "updated": d.get("updated") or 0,
                     "snippet": snippet})
    return sorted(hits, key=lambda r: -r["updated"])[:50]


def mcp_info() -> dict:
    path = M.config_file()
    text = path.read_text(encoding="utf-8") if path.exists() else '{\n  "mcpServers": {}\n}\n'
    try:
        cfg = M.load_config(path)
        try:
            live = M.active_config(path)               # the spec the chats start (and record_health remembers)
        except (ValueError, OSError):
            live = cfg
        servers = [{"name": n, "enabled": not s.get("disabled"), "description": s.get("description", ""),
                    "kind": "http" if s.get("url") else "stdio",
                    "target": s.get("url") or " ".join([s.get("command", "")] + [str(a) for a in s.get("args", [])]),
                    # N1: why its last start failed, so Settings says it (it was only in runs/mcp-logs)
                    "problem": (M.short_reason(M.last_failure(n, live.get(n) or s))
                                if not s.get("disabled") and M.last_failure(n, live.get(n) or s) else "")}
                   for n, s in cfg.items() if isinstance(s, dict)]
        err = ""
    except ValueError as e:
        servers, err = [], f"mcp.json is not valid JSON: {e}"
    # the helper processes running now (one per shared server, not one per chat): for a debug view and bug reports
    return {"path": str(path), "text": text, "servers": servers, "error": err, "running": M.live_processes()}


def _test_server(name: str, spec: dict) -> dict | None:
    """Start one server on its own and report how it went (nothing else starts)."""
    import tempfile
    one = {k: v for k, v in spec.items() if k not in ("disabled", "needs_test")}
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "mcp.json"
        p.write_text(json.dumps({"mcpServers": {name: one}}), encoding="utf-8")
        m = M.Manager(roots=[str(Path.home())], path=p).start(timeout=40, use_health=False)
        try:
            return next((r for r in m.status() if r["name"] == name), None)
        finally:
            m.close()


def mcp_save(body: dict) -> dict:
    path = M.config_file()
    if "text" in body:
        try:
            json.loads(body["text"])
        except ValueError as e:
            raise ValueError(f"Not valid JSON: {e}")
        new = json.loads(body["text"])                # a machine-wide policy may turn new connectors off
        new = (new.get("mcpServers") or new.get("servers") or {}) if isinstance(new, dict) else {}
        try:
            was = M.load_config(path)
        except (OSError, ValueError):
            was = {}
        M.policy_check(was, new if isinstance(new, dict) else {})
        M.write_text_atomic(path, body["text"].rstrip() + "\n")
    elif "name" in body:
        if body.get("enabled"):                       # an imported server is switched on only once it starts (F-17)
            cur = M.load_config(path).get(body["name"])
            if isinstance(cur, dict) and cur.get("needs_test"):
                row = _test_server(body["name"], cur)
                if not row or row.get("status") != "connected":
                    why = (row or {}).get("error") or "it did not start"
                    raise ValueError(f"{body['name']} did not start ({str(why)[:200]}). It stays off. Check its "
                                     "command and keys, then try again.")

        def toggle(servers):
            srv = servers.get(body["name"])
            if not isinstance(srv, dict):
                raise ValueError(f"No server named {body['name']}")
            if body.get("enabled"):
                srv.pop("disabled", None)
                srv.pop("needs_test", None)
            else:
                srv["disabled"] = True
        if not path.exists():
            raise ValueError(f"No server named {body['name']}")
        M.edit_config(toggle, create=False)
    return mcp_info()


def mcp_test(body: dict) -> dict:
    C.load_into_env(override=True)
    wd = (body.get("workdir") or "").strip() or str(Path.home())
    m = M.Manager(roots=[wd if Path(wd).is_dir() else str(Path.home())]).start(timeout=90, use_health=False)
    try:
        return {"status": m.status(), "error": m.config_error}
    finally:
        m.close()


def close_all():
    live = list(LIVE.values())
    for s in live:                                # every chat first, saved as it is now: closing takes seconds, and no
        try:                                      # chat may go on (or call the model) while the rest is taken down
            if hasattr(s, "quitting"):
                s.quitting()
            if hasattr(getattr(s, "agent", None), "stop"):
                s.agent.keep_builds = True        # as close() does: not the user's Stop, a build is ended as quit
            s.stop()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.close_all")
    try:                                          # M26-01: whatever a chat's close() does, no command outlives the app
        from meshpool_harness.ui import workbench as W
        W.term_stop_all()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api.close_all")
    try:
        from engines.forge.common import kill_all_soffice      # P-04: nor a LibreOffice preview run
        kill_all_soffice()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api.close_all")
    try:
        from meshpool_harness import lo_shared                 # the LibreOffice every process shares: the app is closing
        lo_shared.stop()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api.close_all")
    with LOCK:
        live = list(LIVE.values())                # with a chat opened since
        ths = [threading.Thread(target=m.close, daemon=True) for m in (getattr(s, "mcp", None) for s in live) if m]
        for th in ths:                            # their tools at once: a browser may take six seconds to end
            th.start()
        for th in ths:
            th.join(15)
        for s in live:
            try:
                if hasattr(s, "quitting"):
                    s.quitting()
                s.close()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.close_all")


_NOTICED: set = set()


def _notice_pass() -> None:
    from meshpool_harness import job_notices as JN
    for sc in JN.recent_scopes():
        s = LIVE.get(sc)
        if s is not None and getattr(s, "state", "idle") in _BUSY:
            continue                         # its turn is running: the agent reports it itself
        rows = [r for r in JN.pending(sc) if time.time() - float(r.get("ts") or 0) >= 15]
        if s is not None:
            _say_failed_builds(s, rows)
        for r in rows:
            if r["jid"] in _NOTICED:
                continue
            _NOTICED.add(r["jid"])
            what = {"slides": "deck", "sheets": "workbook", "data": "analysis"}.get(r.get("engine"), "file")
            names = ", ".join(Path(x).name for x in r.get("files") or [])
            if r.get("ok"):
                _notify(f"Your {what} is ready", names or "It is in your folder.")
            else:
                _notify(f"Your {what} was not finished", (r.get("text") or "Open the chat to see why.")[:200])


_SAY_LOCK = threading.Lock()


def _say_failed_builds(s, rows: list[dict]) -> None:
    """The background builds that ended without a file, said in the chat, each once: in an open chat (_notice_pass) and
    in one opened again after the build ended (get). Not one whose file a later build made."""
    made = {r.get("engine"): n for n, r in enumerate(rows) if r.get("ok")}
    with _SAY_LOCK:
        with s.lock:
            said = {e.get("job") for e in s.events if e.get("type") == "error"}
        for n, r in enumerate(rows):
            if ("could not be finished" in str(r.get("text")) and not r.get("ok") and r["jid"] not in said
                    and made.get(r.get("engine"), -1) < n):
                s.emit({"type": "error", "text": r["text"], "job": r["jid"]})


def _notice_watch() -> None:
    """Every 10 s: a background build that ended in a chat with no turn running gets a desktop notification, once."""
    while True:
        time.sleep(10)
        try:
            _notice_pass()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.notice_watch")


_NOTICE_THREAD: list = []


def start_notice_watch() -> None:
    if not _NOTICE_THREAD:
        t = threading.Thread(target=_notice_watch, daemon=True, name="meshpool-job-notices")
        _NOTICE_THREAD.append(t)
        t.start()


def _notify(title: str, body: str):
    if os.environ.get("MESHPOOL_FRONTEND") == "terminal":     # the terminal shows its own prompt
        return
    try:
        from meshpool_harness.ui.desktop import notify
        notify(title, body)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api._notify")


def run_scheduled(t: dict) -> str:
    """Start a new thread for a scheduled task and send its prompt. Returns the thread id."""
    from meshpool_harness import assistant as AS
    token = t.get("claim")                       # from due(); Run now takes its own
    if not token:
        try:
            token = AS.claim(t["id"])
        except KeyError:                         # the task was deleted just now: this run still goes ahead
            token = ""
        else:
            if not token:
                raise ValueError("This task is still running. Wait for it to finish, or stop its chat first.")
    try:
        folder = t.get("folder") or ""
        if folder and not Path(folder).expanduser().is_dir():
            raise ValueError(f"The folder for this task ({folder}) was moved or deleted. Edit the task and pick it again.")
        rf = AS.run_folder(t)                   # a repository: the run gets its own isolated copy
        try:
            v = create({"workdir": rf["workdir"], "harness": t.get("harness") or None, "kind": t.get("kind") or "cowork",
                        "task": t.get("prompt", ""), "plan": False,      # nobody is there to approve a plan
                        "worktree_id": rf.get("worktree_id") or None})
        except BaseException:
            if rf.get("worktree_id"):
                from meshpool_harness import worktrees as WT
                WT.discard(rf["worktree_id"])
            raise
        s = get(v["id"])
        s.scheduled = dict(t, claim=token)
        s._lease = (t["id"], token) if token else None
        late = ""
        if t.get("late"):
            h = float(t.get("late_s") or 0) / 3600
            late = (f"This run was due {h:.0f} hours ago: meshpool was closed or the computer was off. "
                    "It ran as soon as it could.")
            s.emit({"type": "status", "text": late})
        write_meta(s.id, title=f"{t.get('name') or 'Scheduled task'} ({time.strftime('%d %b %H:%M')})"
                   + (" (late)" if late else ""), scheduled=t["id"])
        s._system_send = True                    # the run's own prompt is not the person taking over
        s.send(t["prompt"] + (f"\n\n\u200b({late} " if late else "\n\n\u200b(") + "This is a scheduled run. The user is not "
               "watching: make reasonable choices, say which ones you made, and finish with a short summary.)")
        s._system_send = False
        AS.set_thread(t["id"], s.id)
        return s.id
    except BaseException as e:
        AS.run_failed(t["id"], token, str(e))
        raise


def recover_worktrees():
    """At app start: remove isolated copies whose creation never finished, whose chat was deleted, or whose
    sub-agent's process is gone. Copies of chats that still exist are kept."""
    try:
        from meshpool_harness import worktrees as WT

        def alive(kind, oid, rec):
            if kind == "chat":                      # no id yet: a chat being made right now
                return exists(oid) if oid else time.time() - float(rec.get("created") or 0) < 600
            return WT._default_alive(kind, oid, rec)
        return WT.recover(alive)
    except Exception:  # noqa: BLE001
        return None


def probe_mcp():
    """A little after app start, start every enabled MCP server of the user's own once and remember which fail, so
    threads skip broken ones. Meshpool's own tool servers are not started here (each is a Python process of 50 MB or
    more and a few hundred files to open, which a laptop with antivirus feels at launch); a chat starts them when it
    needs them. Runs at low priority."""
    try:
        time.sleep(float(os.environ.get("MH_PROBE_MCP_DELAY_S", "20")))
        C.load_into_env(override=True)
        from meshpool_harness import lowpri
        with lowpri.background():
            M.Manager(roots=[str(Path.home())]).start(timeout=45, use_health=False, skip_builtin=True).close()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api.probe_mcp")


def prune_old_chats(days: float | None = None, now: float | None = None) -> list[str]:
    """Settings, Keep chats for: deletes chats not touched for that many days (the same way Delete does), except
    pinned ones and chats that are running. Returns the ids deleted. 0 or unset: nothing is deleted."""
    if days is None:
        try:
            days = float(os.environ.get("MH_KEEP_DAYS") or C.read().get("MH_KEEP_DAYS") or 0)
        except ValueError:
            days = 0
    days = int(days or 0)
    if days < 1 or not SESSIONS.is_dir():
        return []
    cutoff = (now or time.time()) - days * 86400
    gone, ties = [], None
    for d in list(SESSIONS.iterdir()):
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        sid = d.name
        if sid.startswith("sub-") or sid in LIVE:      # a sub-agent's own record, or a chat that is open now
            continue
        meta = read_meta(sid)
        if meta.get("pinned"):
            continue
        try:
            last = max(f.stat().st_mtime for f in d.iterdir()) if any(d.iterdir()) else d.stat().st_mtime
        except OSError:
            continue
        if last < cutoff:
            try:
                ties = ties or chat_ties()
                _purge(sid, force=True, ties=ties)       # no undo window: the user asked for chats this old to go
                gone.append(sid)
            except Exception:  # noqa: BLE001
                continue
    try:                                              # and the look's pictures of chats that are gone, as old
        from meshpool_harness.agent import look as LK
        LK.prune(cutoff, keep=[d.name for d in SESSIONS.iterdir() if d.is_dir()])
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.agent_api.prune_old_chats")
    return gone


def scheduler_loop():
    from meshpool_harness import assistant as AS
    last_prune = 0.0
    while True:
        if time.time() - last_prune > 86400:          # Keep chats for N days: at start, then once a day
            last_prune = time.time()
            try:
                prune_old_chats()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.scheduler_loop")
            try:                                       # the Undo history limit, when the user set one (P2)
                from meshpool_harness.ui import account_api as _SV
                _SV.prune_checkpoints()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.agent_api.scheduler_loop")
        try:                                           # 0.0.43: temp files that are no longer used, and the storage
            from meshpool_harness import storage_keeper as _SK          # limit (15 GB by default), every 20 minutes
            if _SK.EVERY <= time.time() - _SK._LAST[0]:
                threading.Thread(target=_SK.maybe_sweep, name="storage-keeper", daemon=True).start()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.scheduler_loop")
        try:
            for t in ([] if QUIESCING[0] else AS.due()):      # due tasks stay due and run after the restart
                if not AS.still_claimed(t):
                    continue
                try:
                    run_scheduled(t)
                except Exception as e:  # noqa: BLE001           # run_scheduled kept the reason on the task
                    _notify(f"Scheduled task could not start: {t.get('name')}", str(e)[:200])
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.agent_api.scheduler_loop")
        time.sleep(20)


def _saved(sid: str) -> dict | None:
    from meshpool_harness import project_store as PS
    try:
        d = SS.read(SESSIONS / sid)
        if d and isinstance(d.get("messages"), list):
            d["messages"] = repair_tool_pairs(d["messages"])[0]       # a saved chat never loads with an orphan
        if d and d.get("workdir"):
            d["workdir"] = PS.moved_home(d["workdir"])
            d = PS.moved_files(d, sid)
        return d
    except OSError:
        return None


def saved_messages(sid: str) -> list:
    """Messages of a saved chat. session.json is written without the system prompt, so skip index 0 only when it is one."""
    msgs = (_saved(sid) or {}).get("messages")
    msgs = msgs if isinstance(msgs, list) else []
    if msgs and isinstance(msgs[0], dict) and msgs[0].get("role") == "system":
        return msgs[1:]
    return msgs


def harness_info() -> dict:
    HR.ensure_defaults()
    secret = ("env", "auth", "env_unset")         # launch details: they can hold API keys, and the page needs none
    return {"harnesses": [{k: v for k, v in h.items() if k not in secret} for h in HR.load_all()],
            "examples": HR.examples(), "folder": str(HR.folder()),
            "defaults": {m: HR.default_for(m) for m in HR.MODES}}


def harness_change(body: dict) -> dict:
    if body.get("text"):
        HR.add(body["text"])
    elif body.get("example"):
        HR.add_example(body["example"])
    elif body.get("remove"):
        HR.remove(body["remove"])
    elif body.get("default_mode") in HR.MODES:
        hid = body.get("id") or ""
        HR.get(hid)                                  # raises KeyError for an unknown harness
        C.write({f"MH_HARNESS_{body['default_mode'].upper()}": hid})
        C.load_into_env(override=True)
    return harness_info()


def resume_goals() -> list:
    """After a restart: open each chat whose goal was still running, so it resumes by itself after its countdown (the
    page shows a Cancel button). MH_GOAL_RESUME=0 turns it off. Returns the chat ids opened."""
    if os.environ.get("MH_GOAL_RESUME", "1") == "0":
        return []
    opened = []
    try:
        dirs = [p.parent for p in SESSIONS.glob("*/goal.json")]
    except OSError:
        return []
    for d in dirs:
        st = GL.load(d)
        sid = d.name
        if not st or st.get("status") not in ("working", "checking", "drafting", "review") or sid in DELETED:
            continue
        try:
            if read_meta(sid).get("deleted"):
                continue
            get(sid)
            opened.append(sid)
        except Exception:  # noqa: BLE001 - a chat that cannot open (its folder is gone, another process has it)
            continue
    return opened
