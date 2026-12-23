"""One trace bundle per chat: what went in, what ran, what came out, so a bad result can be followed back to its cause.

Every chat run appends to <session folder>/trace.jsonl, one JSON object per line:

    run      a turn starts: turn_id, initiated_by (user, reviewer, agent), the user's text (full text in blobs/), the
             attachments (name, size, sha256), the model, the app version, the settings that were set
    llm      a model step (kind "model"): one model call
    tool     a tool step (kind "tool"): one tool call
    step     a helpers step (kind "helpers"): model calls of helpers (reviewers, claim checks) that ran after the turn's
             last step, so the turn's totals still add up to its steps
    verdict  a check or review tool's answer (check_deck, check_workbook, check_document, review_*), with its step_id
    check    a check the app ran (a finish check, a review round, the figures check), with the step_id it belongs to
    message  an assistant message as the user saw it, with the step_id of the model step that wrote it
    bad_args a tool call whose arguments were not a JSON object: the raw text as the model sent it (first 2 KB)
    turn     a turn ends: stop_reason (completed, timeout, turn_limit, interrupted, budget, error, sendback_cap) and
             what set it, totals that are the sum of the turn's step rows, and each assistant message with the ids of
             the steps that followed it
    files    at the end of the turn: every file the turn left in the folder, with its sha256 and size

Every step row (Edita run, Dec 2026: the log showed 307, 311 or 321 steps depending on where one looked, no cost per
step, no stop reason, and 100 patches as a file name only) has the same fields:

    step_id, turn_id, kind (model, tool, helpers), trigger (user, agent, a send-back's name such as review_round_3 or
    offer_nudge, user_steer), model, tool, input_ref and output_ref (the full bodies in blobs/: the whole patch, the
    whole command, the whole reply), status, result_summary (for a check: "8 passed, 4 failed: B23, B45"),
    input_tokens, cached_tokens, output_tokens, cost_usd (from the usage ledger records of the turn's task, helpers
    included, so no call is left out), model_calls, duration_ms.

step_id counts every model step and every tool step of the chat, once, in the order they ran: that is the one step
count. render_log() turns the trace into a readable Markdown log of the whole chat (also log.md in the session folder,
written at the end of every turn); /log in the chat saves it to the project folder.

Personal data is scrubbed on the way in: keys and tokens (redact.py), e-mail addresses, home-folder paths. Nothing is
sent anywhere. bundle() zips the trace, the readable log, the blobs, the saved chat, the incidents of the same minutes
and a manifest with the hash of each part: the "Report this run" button hands that zip to the person to attach to a
report. MH_RUN_TRACE=0 turns the trace off; MH_TRACE_BLOBS=0 keeps the full bodies out (MH_TRACE_BLOB_MAX caps one).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

NAME = "trace.jsonl"
LOG_NAME = "log.md"
BLOBS = "blobs"
_LOCK = threading.Lock()
_ST_LOCK = threading.RLock()
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HOME = re.compile(r"(/Users/|/home/|C:\\Users\\)[^/\\\s\"']+")
_SKIP = {".git", "node_modules", "__pycache__", ".venv", ".meshpool"}
_VERDICT = re.compile(r"^(check_|review_)")
CAP_TEXT = 4000
CAP_FILES = 400
LOG_EVERY_TURN = 256_000         # bytes of trace up to which log.md is written at the end of every turn
STEP_ROWS = ("llm", "tool", "step")


def on() -> bool:
    return os.environ.get("MH_RUN_TRACE", "1") != "0"


def scrub(text) -> str:
    """text with keys, e-mail addresses and the user name in home-folder paths hidden."""
    from meshpool_harness.redact import redact
    s = redact(str(text if text is not None else ""))
    s = _EMAIL.sub("[email]", s)
    return _HOME.sub(lambda m: m.group(1) + "[user]", s)


def sha256(path, limit: int = 200 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            n = 0
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                n += len(chunk)
                if n > limit:
                    return ""
    except OSError:
        return ""
    return h.hexdigest()


def _clip(text) -> dict:
    s = str(text if text is not None else "")
    return {"text": scrub(s[:CAP_TEXT]), "sha256": hashlib.sha256(s.encode("utf-8", "replace")).hexdigest(),
            "chars": len(s)}


def _swallow(e: BaseException, where: str) -> None:
    from meshpool_harness.core.swallowed import swallowed
    swallowed(e, where)


def _persist(agent) -> bool:
    return on() and bool(getattr(agent, "persist", True)) and getattr(agent, "dir", None) is not None


def _write(agent, row: dict) -> None:
    if not _persist(agent):
        return
    try:
        d = Path(agent.dir)
        d.mkdir(parents=True, exist_ok=True)
        row = {"t": round(time.time(), 3), **row}
        with _LOCK, open(d / NAME, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 - a trace that cannot be written never breaks the run
        _swallow(e, "runtrace.write")


def _blob_cap() -> int:
    try:
        return max(1000, int(os.environ.get("MH_TRACE_BLOB_MAX", "2000000") or 2000000))
    except ValueError:
        return 2000000


def _blob(agent, name: str, text) -> str:
    """The full body in <session>/blobs/<name>, scrubbed; returns "blobs/<name>" (or "" when not kept)."""
    if not _persist(agent) or os.environ.get("MH_TRACE_BLOBS", "1") == "0":
        return ""
    s = str(text if text is not None else "")
    if not s:
        return ""
    cap = _blob_cap()
    if len(s) > cap:
        s = s[:cap] + f"\n\n[... cut here: {len(s) - cap:,} more characters, sha256 " \
                      f"{hashlib.sha256(str(text).encode('utf-8', 'replace')).hexdigest()}]"
    try:
        d = Path(agent.dir) / BLOBS
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(scrub(s), encoding="utf-8")
        return f"{BLOBS}/{name}"
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.blob")
        return ""


# ---------------------------------------------------------------- per-chat state: step and turn numbering, usage
def _st(agent) -> dict:
    """The trace state of this chat: the step and turn counters (continued from the trace file of a reopened chat),
    the usage-ledger cursor and what the current turn has done so far."""
    with _ST_LOCK:
        st = agent.__dict__.get("_rt")
        d = str(getattr(agent, "dir", ""))
        if st is not None and st.get("dir") == d:
            return st
        st = {"dir": d, "step": 0, "turn": 0, "task": None, "cursor": 0, "model_step": 0, "last_step": 0,
              "turn_steps": [], "msgs": [], "flags": {}, "review_n": 0, "review_seen": 0, "msg_seen": 0,
              "turn_t0": 0.0, "initiated_by": "user", "turn_open": False}
        n_steps = 0
        for r in rows(d) if d else []:
            if r.get("ev") in STEP_ROWS:
                n_steps += 1
                st["step"] = max(st["step"], int(r.get("step_id") or 0))
            if r.get("ev") == "run":
                st["turn"] = max(st["turn"] + (0 if r.get("turn_id") else 1), int(r.get("turn_id") or 0))
        st["step"] = max(st["step"], n_steps)
        agent.__dict__["_rt"] = st
        return st


def _model(agent) -> str:
    try:
        return str(agent.current_model() or "")
    except Exception:  # noqa: BLE001 - the model name is context, not worth failing the run
        return ""


def _usage_delta(agent, st: dict) -> dict:
    """Tokens and cost of the usage-ledger records of the turn's task since the last step (the chat's own call, and
    any helper, reviewer, sub-agent or office engine that recorded under the task)."""
    out = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model_calls": 0,
           "unpriced_calls": 0}
    t = getattr(agent, "_task", None)
    if t is None or not hasattr(t, "records"):
        return out
    try:
        recs = t.records()
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.usage")
        return out
    with _ST_LOCK:
        if st.get("task") != getattr(t, "id", None):
            st["task"] = getattr(t, "id", None)
            t0 = float(st.get("turn_t0") or 0) - 1
            st["cursor"] = next((i for i, r in enumerate(recs) if float(r.get("ts") or 0) >= t0), len(recs))
        new, st["cursor"] = recs[st["cursor"]:], len(recs)
    helpers: dict = {}
    for r in new:
        out["input_tokens"] += int(r.get("in") or 0)
        out["cached_tokens"] += int(r.get("cached") or 0)
        out["output_tokens"] += int(r.get("out") or 0)
        out["model_calls"] += 1
        c = r.get("cost")
        if c is None:
            out["unpriced_calls"] += 1
        else:
            out["cost_usd"] += float(c)
        src = str(r.get("source") or "")
        if src != "chat":
            h = helpers.setdefault(src or "other", {"calls": 0, "cost_usd": 0.0})
            h["calls"] += 1
            h["cost_usd"] = round(h["cost_usd"] + float(c or 0.0), 6)
    out["cost_usd"] = round(out["cost_usd"], 6)
    if helpers:
        out["helpers"] = helpers
    return out


def _next_step(st: dict) -> int:
    with _ST_LOCK:
        st["step"] += 1
        st["last_step"] = st["step"]
        st["turn_steps"].append(st["step"])
        return st["step"]


# ---------------------------------------------------------------- what started a model step
_SENDBACK = (
    (re.compile(r"Time is up for this quick request", re.I), "quick_wrap"),
    (re.compile(r"goal's time budget", re.I), "goal_wrap"),
    (re.compile(r"ends by offering more work", re.I), "offer_nudge"),
    (re.compile(r"ends with what you will do next", re.I), "promise_nudge"),
    (re.compile(r"contradicts what meshpool's checks found", re.I), "claims_check"),
    (re.compile(r"says things the deck does not show", re.I), "deck_claims_check"),
    (re.compile(r"Figures in your reply do not match the workbook", re.I), "figures_check"),
    (re.compile(r"was cut off at the output limit", re.I), "continue_after_cut_off"),
    (re.compile(r"stopped part-way by the provider's content filter", re.I), "content_filter_retry"),
    (re.compile(r"hard limit", re.I), "time_limit_note"),
    (re.compile(r"\breview", re.I), "review"),
)


def _text_of(m: dict) -> str:
    c = (m or {}).get("content")
    if isinstance(c, list):
        return " ".join(str(p.get("text", "")) if isinstance(p, dict) and p.get("type") == "text" else "[image]"
                        for p in c)
    return str(c or "")


def trigger(messages, st: dict | None = None) -> tuple[str, str]:
    """(name, text) of what led to the next model call: "user" (the user's message), "user_steer" (a message added
    while the agent worked), "agent" (the results of its own tool calls), or the name of a send-back of a finished reply
    (review_round_N, offer_nudge, claims_check, quick_wrap ...)."""
    msgs = list(messages or [])
    if not msgs:
        return "user", ""
    last = msgs[-1]
    role = last.get("role")
    if role == "tool":
        return "agent", ""
    if role != "user":
        return "agent", ""
    text = _text_of(last)
    own = text.split("\n\n\u200b")[0].strip()
    if not own.startswith(("[meshpool]", "[Meshpool]")):
        return ("user_steer" if own.startswith("[Added by the user") else "user"), own[:200]
    prev = next((m for m in reversed(msgs[:-1]) if m.get("role") != "user"), {})
    if prev.get("role") == "tool":                       # a note after tool results: the agent carries on
        return "agent", own[:200]
    name = next((n for rx, n in _SENDBACK if rx.search(own)), "")
    if st is not None and st.get("review_n", 0) > st.get("review_seen", 0):
        st["review_seen"] = st["review_n"]
        return f"review_round_{st['review_n']}" + (f"_{name}" if name else ""), own[:200]
    if name:
        return name, own[:200]
    words = re.findall(r"[a-z]+", own[len("[meshpool]"):].lower())[:4]
    return "sendback:" + ("_".join(words) or "note"), own[:200]


def _messages_body(msgs) -> str:
    out = []
    for m in msgs:
        head = str(m.get("role") or "")
        if m.get("tool_call_id"):
            head += f" ({m['tool_call_id']})"
        body = _text_of(m)
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            body += f"\n[tool call {f.get('name', '')}] {f.get('arguments', '')}"
        out.append(f"--- {head}\n{body}")
    return "\n\n".join(out)


# ---------------------------------------------------------------- summaries of a step's result
_CELL = re.compile(r"(?:'[^'\n]{1,60}'|\b[A-Za-z_][\w.]{0,40})!\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?"
                   r"|\b(?:cells?|in|at|range)\s+\$?([A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?)\b")
_CODES = re.compile(r"\bX\d+=(pass|fail|warn|not_run)\b")
_PASSED = re.compile(r"(\d+)\s+(?:checks?\s+)?(?:on the \w+\s+)?passed", re.I)
_FAILED = re.compile(r"(\d+)\s+(?:checks?\s+)?(?:on the \w+\s+)?(?:failed|did not pass)", re.I)


def check_summary(text: str) -> dict | None:
    """{"passed", "failed", "cells", "line"} read from a check tool's output, or None when it is not a check result.
    The cells are the ones named in failing lines, so a result says where: "8 passed, 4 failed: B23, B45"."""
    s = str(text or "")
    codes = _CODES.findall(s)
    if codes:
        passed, failed = codes.count("pass"), codes.count("fail")
    else:
        p, f = _PASSED.search(s), _FAILED.search(s)
        if not p and not f:
            return None
        passed, failed = int(p.group(1)) if p else 0, int(f.group(1)) if f else 0
    cells: list[str] = []
    for ln in s.splitlines():
        if not re.search(r"(?i)fail|error|false|wrong|#(?:REF|VALUE|DIV|NAME|N/A)|mismatch|hardcod|not pass", ln):
            continue
        for m in _CELL.finditer(ln):
            c = m.group(1) or m.group(0)
            if c not in cells:
                cells.append(c)
    line = f"{passed} passed, {failed} failed" + (": " + ", ".join(cells[:8]) if cells else "") + \
           (f" (+{len(cells) - 8} more)" if len(cells) > 8 else "")
    return {"passed": passed, "failed": failed, "cells": cells[:40], "line": line}


def _first_line(s: str, n: int = 160) -> str:
    for ln in str(s or "").splitlines():
        ln = re.sub(r"</?untrusted_content[^>]*>", "", ln).strip()
        if ln:
            return ln[:n]
    return ""


def tool_summary(name: str, out: str, failed: bool) -> str:
    chk = check_summary(out) if _VERDICT.match((name or "").rsplit("__", 1)[-1]) else None
    if chk:
        return chk["line"]
    first = _first_line(out)
    return ("error: " if failed and not first.lower().startswith(("error", "not run", "not made")) else "") + first


# ---------------------------------------------------------------- the rows
def run_start(agent, text, images=None, files=None, initiated_by: str | None = None) -> None:
    """A turn starts. files: paths the user attached. initiated_by: user (default), reviewer or agent; a caller that
    starts a turn on the user's behalf can set agent._initiated_by instead."""
    from meshpool_harness import __version__
    st = _st(agent)
    att = []
    for p in files or []:
        pp = Path(str(p))
        att.append({"name": scrub(pp.name), "bytes": pp.stat().st_size if pp.is_file() else 0, "sha256": sha256(pp)})
    for im in images or []:
        att.append({"name": scrub((im or {}).get("name", "image")), "bytes": len(str((im or {}).get("data", ""))),
                    "sha256": hashlib.sha256(str((im or {}).get("data", "")).encode()).hexdigest()})
    who = initiated_by or agent.__dict__.pop("_initiated_by", None) or _who(text)
    agent._trace_t0 = time.time()
    with _ST_LOCK:
        st["turn"] += 1
        st.update({"turn_steps": [], "msgs": [], "flags": {}, "review_n": 0, "review_seen": 0, "model_step": 0,
                   "turn_t0": agent._trace_t0, "initiated_by": who, "turn_open": True,
                   "msg_seen": len(getattr(agent, "messages", None) or [])})
    try:
        st["at"] = (Path(agent.dir) / NAME).stat().st_size          # where this turn's rows begin in the trace
    except (OSError, TypeError):
        st["at"] = 0
    tid = st["turn"]
    ref = _blob(agent, f"turn{tid}_input.txt", text) if len(str(text or "")) > CAP_TEXT else ""
    _write(agent, {"ev": "run", "turn_id": tid, "initiated_by": who, "input": _clip(text),
                   **({"input_ref": ref} if ref else {}), "attachments": att, "model": _model(agent),
                   "version": __version__, "mode": getattr(agent, "mode", ""),
                   "settings": sorted(k for k in os.environ if k.startswith("MH_") and not re.search(r"KEY|TOKEN|SECRET", k))})


def _who(text) -> str:
    t = str(text or "").lstrip()
    if t.startswith(("/review", "/qa")):
        return "reviewer"
    if t.startswith(("[meshpool]", "[Meshpool]")):
        return "agent"
    return "user"


def llm(agent, ok: bool, started: float, reply=None, error: str = "") -> None:
    """A model step: one model call. reply: {"choices": [{"finish_reason", "message"}], "usage"}."""
    st = _st(agent)
    ch = ((reply or {}).get("choices") or [{}])[0] if isinstance(reply, dict) else {}
    msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
    msgs = list(getattr(agent, "messages", None) or [])
    with _ST_LOCK:
        seen = st.get("msg_seen", 0)
        if seen > len(msgs):                                   # compacted since: the last message is the new input
            seen = max(0, len(msgs) - 1)
        new_in, st["msg_seen"] = msgs[seen:], len(msgs)
        trig, why = trigger(msgs, st)
    sid = _next_step(st)
    st["model_step"] = sid
    calls = [str((c.get("function") or {}).get("name") or "") for c in msg.get("tool_calls") or []]
    body = str(msg.get("content") or "")
    if msg.get("tool_calls"):
        body += "\n\n--- tool calls ---\n" + "\n".join(
            f"{(c.get('function') or {}).get('name', '')}: {(c.get('function') or {}).get('arguments', '')}"
            for c in msg["tool_calls"])
    finish = ch.get("finish_reason")
    status = "error" if not ok else ("cut_off" if finish == "length" else "ok")
    if not ok:
        summary = scrub(error)[:200]
    elif calls:
        summary = "asked for " + ", ".join(calls)
    else:
        summary = f"reply, {len(str(msg.get('content') or '')):,} characters" if msg else "reply"
    u = _usage_delta(agent, st)
    row = {"ev": "llm", "step_id": sid, "turn_id": st["turn"], "kind": "model", "trigger": trig,
           "model": _model(agent), "tool": None,
           "input_ref": _blob(agent, f"{sid}_input.txt", _messages_body(new_in)),
           "output_ref": _blob(agent, f"{sid}_output.txt", body),
           "status": status, "result_summary": summary, **u, "duration_ms": int((time.time() - started) * 1000),
           "ok": ok, "finish": finish, "usage": (reply or {}).get("usage") if isinstance(reply, dict) else None,
           "s": round(time.time() - started, 2), "error": scrub(error)[:600]}
    if why and trig != "user":
        row["trigger_text"] = scrub(why)
    _write(agent, row)


BAD_ARGS_CAP = 2048


def bad_args(agent, name: str, raw, kind: str, why: str, finish=None) -> None:
    """The arguments of a call the loop could not read, as the model sent them, so the cause (a cut-off reply, a raw
    newline, two calls run together) can be seen after the run."""
    s = str(raw if raw is not None else "")
    _write(agent, {"ev": "bad_args", "name": name, "raw": scrub(s[:BAD_ARGS_CAP]), "chars": len(s),
                   "sha256": hashlib.sha256(s.encode("utf-8", "replace")).hexdigest(), "kind": kind,
                   "why": scrub(str(why or ""))[:400], "finish": finish, "step_id": _st(agent).get("model_step")})


def args_text(args) -> str:
    """A tool call's arguments as a person reads them: the short ones as JSON, then each multi-line text (a patch, a
    file's content, a shell command) as it is, so the blob shows the patch and not one escaped line."""
    if not isinstance(args, dict):
        return json.dumps(args, default=str, ensure_ascii=False, indent=1)
    long = {k: v for k, v in args.items() if isinstance(v, str) and ("\n" in v or len(v) > 200)}
    short = {k: v for k, v in args.items() if k not in long}
    parts = [json.dumps(short, default=str, ensure_ascii=False, indent=1)] if short or not long else []
    parts += [f"----- {k} -----\n{v}" for k, v in long.items()]
    return "\n".join(parts)


def tool(agent, name: str, args, out, started: float, exc: BaseException | None = None) -> None:
    """A tool step: one tool call, with the full arguments (a patch, a command) and the full result in blobs/."""
    st = _st(agent)
    out_s = str(out if out is not None else "")
    failed = exc is not None or out_s.startswith("ERROR") or out_s.startswith("Not made") or out_s.startswith("[meshpool] Not run")
    not_run = out_s.startswith(("Not run", "[meshpool] Not run"))
    sid = _next_step(st)
    args_s = args_text(args)
    status = "not_run" if not_run else ("error" if failed else "ok")
    summary = tool_summary(name, out_s, failed)
    if exc is not None:
        summary = scrub(f"{type(exc).__name__}: {exc}")[:200]
    row = {"ev": "tool", "step_id": sid, "turn_id": st["turn"], "kind": "tool", "trigger": "agent",
           "parent_step": st.get("model_step") or None, "model": _model(agent), "tool": name,
           "input_ref": _blob(agent, f"{sid}_input.txt", args_s), "output_ref": _blob(agent, f"{sid}_output.txt", out_s),
           "status": status, "result_summary": scrub(summary), **_usage_delta(agent, st),
           "duration_ms": int((time.time() - started) * 1000),
           "name": name, "args": _clip(json.dumps(args, default=str, ensure_ascii=False)),
           "result": _clip(out_s), "ok": not failed, "s": round(time.time() - started, 2)}
    if exc is not None:
        from meshpool_harness import incidents
        row["trace"] = incidents.trace(exc)
        row["error"] = scrub(f"{type(exc).__name__}: {exc}")[:600]
    _write(agent, row)
    if _VERDICT.match((name or "").rsplit("__", 1)[-1]):
        chk = check_summary(out_s) or {}
        _write(agent, {"ev": "verdict", "tool": name, "ok": not failed, "text": scrub(out_s[:1200]), "step_id": sid,
                       "turn_id": st["turn"], **({"summary": chk["line"], "cells": chk["cells"]} if chk else {})})


def check(agent, kind: str, ok: bool, text: str, step_id: int | None = None, **more) -> None:
    """A check the app ran, attached to the step it judged (by default the turn's last model step: the reply)."""
    st = _st(agent)
    sid = step_id or st.get("model_step") or st.get("last_step") or None
    _write(agent, {"ev": "check", "kind": kind, "ok": bool(ok), "text": scrub(str(text or ""))[:1200],
                   "step_id": sid, "turn_id": st["turn"], **more})


def observe(agent, ev) -> None:
    """Called with every event the agent emits (core.Agent.emit): an assistant message gets the id of the model step
    that wrote it (in the event too, so the saved transcript has it), check results and review rounds are attached to
    the step they followed, and Stop, errors and the send-back cap are noted for the turn's stop reason."""
    if not on() or not isinstance(ev, dict):
        return
    try:
        st = agent.__dict__.get("_rt")
        if st is None or not st.get("turn_open"):
            return
        typ = ev.get("type")
        if typ == "assistant":
            text = str(ev.get("text") or "")
            if not text.strip():
                return
            sid = st.get("model_step") or st.get("last_step") or 0
            ev.setdefault("step_id", sid)
            with _ST_LOCK:
                st["msgs"].append({"step_id": sid, "at_step": st.get("last_step") or 0})
                k = len(st["msgs"])
            ref = _blob(agent, f"{sid}_message{k}.txt", text) if len(text) > CAP_TEXT else ""
            _write(agent, {"ev": "message", "role": "assistant", "step_id": sid, "turn_id": st["turn"],
                           "text": scrub(text[:CAP_TEXT]), "chars": len(text), **({"ref": ref} if ref else {})})
        elif typ == "user" and ev.get("steer"):
            _write(agent, {"ev": "message", "role": "user", "steer": True, "turn_id": st["turn"],
                           "step_id": st.get("last_step") or None, "text": scrub(str(ev.get("text") or ""))[:CAP_TEXT]})
        elif typ == "check":
            check(agent, str(ev.get("kind") or "check"), bool(ev.get("ok")), ev.get("text") or "",
                  step_id=st.get("last_step") or None, subject=scrub(str(ev.get("subject") or "")))
        elif typ == "review_round":
            st["review_n"] = st.get("review_n", 0) + 1
            what = ",".join(k for k in ev if k not in ("type", "t")) or "review"
            check(agent, "review_round", False, f"round {st['review_n']}: {what}", step_id=st.get("model_step") or None)
        elif typ == "interrupted":
            st["flags"]["interrupted"] = True
        elif typ == "error":
            text = str(ev.get("text") or "")
            if re.search(r"Stopped after \d+ steps", text):
                st["flags"]["turn_limit"] = text[:200]
            else:
                st["flags"]["error"] = text[:300]
        elif typ == "status" and re.search(r"Finish checks sent this reply back enough times", str(ev.get("text") or "")):
            st["flags"]["sendback_cap"] = True
    except Exception as e:  # noqa: BLE001 - an event is never lost to the trace
        _swallow(e, "runtrace.observe")


def stop_reason(agent, exc: BaseException | None = None) -> tuple[str, str]:
    """(stop_reason, what set it) for the turn that is ending."""
    st = _st(agent)
    f = st.get("flags") or {}
    if exc is not None:
        name = type(exc).__name__
        if name in ("Interrupted", "KeyboardInterrupt"):
            return "interrupted", "Stop"
        if name == "BudgetExceeded":
            return "budget", scrub(str(exc))[:200]
        return "error", scrub(f"{name}: {exc}")[:200]
    if f.get("interrupted"):
        return "interrupted", "Stop"
    if getattr(agent, "budget_stopped", False):
        return "budget", "the spending limit"
    if f.get("turn_limit"):
        return "turn_limit", f["turn_limit"]
    if f.get("error") and getattr(agent, "unfinished", False):
        return "error", scrub(f["error"])
    if f.get("sendback_cap"):
        return "sendback_cap", "finish checks sent the reply back MH_SENDBACKS times"
    g = getattr(agent, "_last_g", None) or {}
    fresh = isinstance(g, dict) and float(g.get("t0") or 0) >= float(st.get("turn_t0") or 0) - 1
    if fresh and g.get("turn_out"):
        return "timeout", "the reply's hard time limit"
    if fresh and getattr(agent, "_pace_wrapped", False):
        try:
            from meshpool_harness import pace as PACE
            lim = f"{PACE.QUICK_S} s or {PACE.QUICK_STEPS} rounds"
        except Exception:  # noqa: BLE001
            lim = "a few seconds"
        return "timeout", f"quick-request budget ({lim}, pace.py): the message was read as a quick question"
    if fresh and g.get("goal_wrapped"):
        return "timeout", "the goal's time budget"
    return "completed", ""


def _sum(rows_: list[dict]) -> dict:
    keys = ("input_tokens", "cached_tokens", "output_tokens", "model_calls", "unpriced_calls")
    out = {k: sum(int(r.get(k) or 0) for r in rows_) for k in keys}
    out["cost_usd"] = round(sum(float(r.get("cost_usd") or 0) for r in rows_), 6)
    out["duration_ms"] = sum(int(r.get("duration_ms") or 0) for r in rows_)
    return out


def run_end(agent, reply="", exc: BaseException | None = None) -> None:
    """The turn ends: a helpers step for model calls made after its last step, the turn row (stop reason, totals equal
    to the sum of its step rows, each assistant message with the steps that followed it), every file the turn left in
    the folder, and the readable log (log.md) brought up to date."""
    st = _st(agent)
    t0 = getattr(agent, "_trace_t0", 0) or 0
    try:
        left = _usage_delta(agent, st)
        if left["model_calls"]:
            sid = _next_step(st)
            _write(agent, {"ev": "step", "step_id": sid, "turn_id": st["turn"], "kind": "helpers", "trigger": "agent",
                           "model": _model(agent), "tool": None, "input_ref": "", "output_ref": "", "status": "ok",
                           "result_summary": "model calls of checks and helpers after the last step: " + ", ".join(
                               sorted((left.get("helpers") or {"chat": 1}).keys())), **left, "duration_ms": 0})
        why, detail = stop_reason(agent, exc)
        mine = [r for r in rows(agent.dir, int(st.get("at") or 0)) if r.get("ev") in STEP_ROWS and r.get("turn_id") == st["turn"]] \
            if _persist(agent) else []
        tot = _sum(mine)
        tot.update({"steps": len(mine), "model_steps": sum(r.get("kind") == "model" for r in mine),
                    "tool_steps": sum(r.get("kind") == "tool" for r in mine)})
        ids = [int(r.get("step_id") or 0) for r in mine]
        msgs = []
        ms = st.get("msgs") or []
        for i, m in enumerate(ms):
            # the steps after this message, up to the model step that wrote the next one
            nxt = max(ms[i + 1]["step_id"], m["at_step"] + 1) if i + 1 < len(ms) else 10 ** 12
            msgs.append({"step_id": m["step_id"], "follow": [s for s in ids if m["at_step"] < s < nxt]})
        _write(agent, {"ev": "turn", "turn_id": st["turn"], "initiated_by": st.get("initiated_by", "user"),
                       "stop_reason": why, "stop_detail": detail, "started": round(t0, 3),
                       "duration_ms": int((time.time() - t0) * 1000) if t0 else 0,
                       "step_ids": [min(ids), max(ids)] if ids else [], "totals": tot, "messages": msgs,
                       "reply": _clip(reply)})
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.run_end.turn")
    found = []
    try:
        for dp, dns, fns in os.walk(agent.root):
            dns[:] = [d for d in dns if d not in _SKIP]
            for fn in fns:
                p = Path(dp) / fn
                try:
                    st_ = p.stat()
                except OSError:
                    continue
                if st_.st_mtime >= t0:
                    found.append({"path": scrub(str(p.relative_to(agent.root))), "bytes": st_.st_size, "sha256": sha256(p)})
                if len(found) >= CAP_FILES:
                    break
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.run_end.files")
    _write(agent, {"ev": "files", "files": found, "reply": _clip(reply), "turn_id": st["turn"]})
    st["turn_open"] = False
    if _persist(agent) and os.environ.get("MH_RUN_LOG", "1") != "0":
        try:
            p = Path(agent.dir) / LOG_NAME
            size, was = (Path(agent.dir) / NAME).stat().st_size, int(st.get("log_at") or 0)
            # The log is the whole chat, written anew. In a long chat it is brought up to date when the trace grew by a
            # tenth, so all the writing together stays in proportion to the chat; whoever asks for the log (/log, the
            # menu, a report, log_note) gets it made at that moment.
            if size < LOG_EVERY_TURN or size >= was * 1.1 or not p.exists():
                p.write_text(render_log(agent.dir), encoding="utf-8")
                st["log_at"] = size
        except Exception as e:  # noqa: BLE001
            _swallow(e, "runtrace.run_end.log")


def rows(session_dir, start: int = 0) -> list[dict]:
    """The trace's rows; start: the byte to read from (a turn's own rows, without reading the whole chat's)."""
    p = Path(session_dir) / NAME
    if not p.exists():
        return []
    out = []
    with open(p, "rb") as f:
        f.seek(start if 0 < start <= p.stat().st_size else 0)
        text = f.read().decode("utf-8", "replace")
    for ln in text.split("\n"):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


# ---------------------------------------------------------------- the readable log
def _hm(t) -> str:
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(t)))
    except (TypeError, ValueError):
        return ""


def _day(t) -> str:
    try:
        return time.strftime("%d %b %Y, %H:%M:%S", time.localtime(float(t)))
    except (TypeError, ValueError):
        return ""


def _usd(x) -> str:
    from meshpool_harness.core.usage import fmt_usd
    return fmt_usd(float(x or 0))


def _dur(ms) -> str:
    s = int(ms or 0) / 1000
    if s < 60:
        return f"{s:.1f} s"
    return f"{int(s // 60)} min {int(s % 60)} s"


def _quote(text: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in str(text or "").splitlines()) or ">"


def _ranges(ids) -> str:
    """[2, 3, 4, 7] -> "2 to 4, 7": the steps in the order they ran."""
    ids = sorted({int(i) for i in ids if str(i).lstrip("-").isdigit()})
    parts, i = [], 0
    while i < len(ids):
        j = i
        while j + 1 < len(ids) and ids[j + 1] == ids[j] + 1:
            j += 1
        parts.append(str(ids[i]) if j == i else f"{ids[i]}, {ids[j]}" if j == i + 1 else f"{ids[i]} to {ids[j]}")
        i = j + 1
    return ", ".join(parts)


def _after_each(messages) -> list[str]:
    """One line per assistant message of a turn, in order, with the steps that ran after it."""
    out, seen = [], set()
    for k, m in enumerate(messages or [], 1):
        if not isinstance(m, dict):
            continue
        sid, follow = m.get("step_id"), _ranges(m.get("follow") or [])
        key = (sid, follow)
        if key in seen:                              # one model step that wrote two messages: listed once
            continue
        seen.add(key)
        who = f"Message {k} (from step {sid})" if sid else f"Message {k}"
        out.append(f"- {who}: " + (f"steps {follow}" if follow else "no steps after it"))
    return out


def _events_log(sd: Path) -> str:
    """The log of a chat with no trace (an outside agent such as Hermes or Codex runs over ACP and writes none): its
    saved messages and tool calls, in order. "" when the chat has no saved events either."""
    try:
        from meshpool_harness import session_store as SS
        data = SS.read(sd) or {}
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.events_log")
        return ""
    evs = [e for e in data.get("events") or [] if isinstance(e, dict)]
    if not any(e.get("type") in ("user", "assistant") for e in evs):
        return ""
    title = str(data.get("title") or "")
    out = [f"# Full log of chat {sd.name}" + (f": {scrub(title)}" if title else ""), "",
           (f"Agent: {scrub(data['harness'])}. " if data.get("harness") else "")
           + "This agent keeps no step trace: the log lists the chat's messages and tool calls as the chat saved them.",
           ""]
    n_tool = 0
    for e in evs:
        typ = e.get("type")
        if typ in ("user", "assistant"):
            if out[-1].startswith("- "):
                out.append("")
            who = "You" if typ == "user" else "Assistant"
            out += [f"**{who}**" + (f" ({_hm(e['t'])})" if e.get("t") else "") + ":", _quote(scrub(e.get("text") or "")), ""]
        elif typ == "tool_end":
            n_tool += 1
            ok = "ok" if e.get("ok", True) else "failed"
            what = scrub(str(e.get("summary") or e.get("output") or ""))[:160].splitlines()
            out.append(f"- **Tool call {n_tool}**" + (f" {_hm(e['t'])}" if e.get("t") else "") + f" · {e.get('name') or 'tool'}"
                       f" · {ok}" + (f" · {what[0]}" if what and what[0].strip() else ""))
    out.append("")
    return "\n".join(x for i, x in enumerate(out) if x or i == 0 or out[i - 1])


def render_log(session_dir) -> str:
    """The whole chat as a readable Markdown log, from its trace alone: each turn with who started it, how it stopped,
    its messages, every step (trigger, model or tool, status, result, tokens, cost, time, links to the full input and
    output in blobs/), the checks attached to each step, and totals that are the sums of the step rows."""
    sd = Path(session_dir)
    tr = rows(sd)
    if not tr:
        ev_log = _events_log(sd)
        if ev_log:
            return ev_log
    title = ""
    try:
        meta = json.loads((sd / "meta.json").read_text(encoding="utf-8")) if (sd / "meta.json").exists() else {}
        title = str(meta.get("title") or "")
    except (OSError, ValueError):
        title = ""
    turns: list[dict] = []
    cur: dict | None = None
    n_auto = 0
    for r in tr:
        ev = r.get("ev")
        if ev == "run":
            cur = {"run": r, "items": [], "end": None, "files": None}
            turns.append(cur)
            continue
        if cur is None:
            cur = {"run": {}, "items": [], "end": None, "files": None}
            turns.append(cur)
        if ev in STEP_ROWS and not r.get("step_id"):
            n_auto += 1
            r = {**r, "step_id": f"~{n_auto}"}
        if ev == "turn":
            cur["end"] = r
        elif ev == "files":
            cur["files"] = r
        else:
            cur["items"].append(r)
    steps_all = [r for t in turns for r in t["items"] if r.get("ev") in STEP_ROWS]
    tot = _sum(steps_all)
    t_first = tr[0].get("t") if tr else None
    t_last = tr[-1].get("t") if tr else None
    out = [f"# Full log of chat {sd.name}" + (f": {scrub(title)}" if title else ""), ""]
    out.append(f"Started {_day(t_first)} · last event {_day(t_last)}  ")
    out.append(f"{len(turns)} turns · {len(steps_all)} steps ({sum(r.get('kind') == 'model' or r.get('ev') == 'llm' for r in steps_all)} "
               f"model steps, {sum(r.get('ev') == 'tool' for r in steps_all)} tool steps) · {tot['model_calls']:,} model calls "
               f"(helpers included) · tokens in {tot['input_tokens']:,} (cached {tot['cached_tokens']:,}), out "
               f"{tot['output_tokens']:,} · cost {_usd(tot['cost_usd'])}" + (
                   f" ({tot['unpriced_calls']} calls could not be priced)" if tot["unpriced_calls"] else ""))
    out += ["", "A step is one model call or one tool call; every step has one number, in the order the steps ran. "
                "The full input and output of a step are in the blobs folder next to this log.", ""]
    summary_rows = []
    for i, t in enumerate(turns, 1):
        run, end = t["run"], t["end"] or {}
        tid = run.get("turn_id") or i
        who = run.get("initiated_by") or "user"
        stop = end.get("stop_reason") or ""             # a turn that never ended (a crash, still running): left out
        steps = [r for r in t["items"] if r.get("ev") in STEP_ROWS]
        ts = _sum(steps)
        dur = end.get("duration_ms") or (int((float(steps[-1].get("t") or 0) - float(run.get("t") or 0)) * 1000)
                                         if steps and run.get("t") else None)
        out.append(f"## Turn {tid}: started by {who}" + (f" · {stop}" if stop else "")
                   + (f" ({end['stop_detail']})" if end.get("stop_detail") else ""))
        out.append(" · ".join(x for x in (
            _day(run.get("t")), _dur(dur) if dur is not None else "", f"{len(steps)} steps",
            f"{ts['model_calls']} model calls · tokens in {ts['input_tokens']:,} (cached {ts['cached_tokens']:,}), out "
            f"{ts['output_tokens']:,} · {_usd(ts['cost_usd'])}" if ts["model_calls"] else "") if x))
        out.append("")
        txt = ((run.get("input") or {}).get("text") or "").split("\n\n\u200b")[0]
        if txt or run:
            out.append(f"**{'You' if who == 'user' else who.capitalize()}** ({_hm(run.get('t'))}):")
            out.append(_quote(txt) + (f"\n> (full text: {run['input_ref']})" if run.get("input_ref") else ""))
            out.append("")
        for r in t["items"]:
            ev = r.get("ev")
            if ev == "message":
                who_m = "Assistant" if r.get("role") == "assistant" else "You (added while it worked)"
                if out and out[-1].startswith(("- ", "  - ")):
                    out.append("")                       # a paragraph of its own, not part of the step list
                out.append(f"**{who_m}** ({_hm(r.get('t'))}" + (f", from step {r['step_id']}" if r.get("step_id") and
                                                                 r.get("role") == "assistant" else "") + "):")
                out.append(_quote(r.get("text") or "") + (f"\n> (full text: {r['ref']})" if r.get("ref") else ""))
                out.append("")
            elif ev in STEP_ROWS:
                kind = r.get("kind") or ("model" if ev == "llm" else "tool" if ev == "tool" else "helpers")
                what = (f"tool {r.get('tool') or r.get('name')}" if kind == "tool" else
                        "model" + (f" {r['model']}" if r.get("model") else "") if kind == "model" else "helpers")
                status = r.get("status") or ("ok" if r.get("ok", True) else "error")
                res = r.get("result_summary") or ((r.get("result") or {}).get("text") or "")[:160]
                cost = (f" · in {int(r.get('input_tokens') or 0):,} / cached {int(r.get('cached_tokens') or 0):,} / out "
                        f"{int(r.get('output_tokens') or 0):,} · {_usd(r.get('cost_usd'))}") if r.get("model_calls") else ""
                trig = f" · trigger: {r['trigger']}" if r.get("trigger") and kind != "tool" else ""   # a tool: its model step
                refs = " · ".join(f"[{lab}]({r[k]})" for lab, k in (("input", "input_ref"), ("output", "output_ref"))
                                  if r.get(k))
                ms = r.get("duration_ms") if r.get("duration_ms") is not None else \
                    int(float(r["s"]) * 1000) if r.get("s") is not None else None
                took = f" · {_dur(ms)}" if ms is not None else ""
                out.append(f"- **Step {r.get('step_id')}** {_hm(r.get('t'))} · {what}{trig} · {status}{took}{cost}"
                           + (f" · {scrub(res)}" if res else "") + (f" · {refs}" if refs else ""))
            elif ev in ("verdict", "check"):
                label = r.get("summary") or r.get("text") or ""
                label = _first_line(label, 240)
                out.append(f"  - check{(' ' + r['kind']) if r.get('kind') else ''} (step {r.get('step_id') or '?'}): "
                           f"{'passed' if r.get('ok') else 'did not pass'}: {label}")
            elif ev == "bad_args":
                out.append(f"  - unreadable arguments for {r.get('name')} ({r.get('why')})")
        if t["files"] and t["files"].get("files"):
            out.append("")
            out.append("Files changed in this turn: " + ", ".join(
                f"{f['path']} ({int(f.get('bytes') or 0):,} bytes)" for f in t["files"]["files"][:40]))
        if end.get("messages"):
            out += ([] if out[-1] == "" else [""]) + ["Steps after each message:", ""] + _after_each(end["messages"])
        out.append("")
        summary_rows.append((tid, who, stop, dur, len(steps), ts))
    out += ["## Time and cost by turn", "",
            "| Turn | Started by | Stop reason | Time | Steps | Model calls | Tokens in | Cached | Tokens out | Cost |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for tid, who, stop, dur, n, ts in summary_rows:
        out.append(f"| {tid} | {who} | {stop} | {_dur(dur) if dur is not None else ''} | {n} | {ts['model_calls']} | {ts['input_tokens']:,} | "
                   f"{ts['cached_tokens']:,} | {ts['output_tokens']:,} | {_usd(ts['cost_usd'])} |")
    out.append(f"| All | | | | {len(steps_all)} | {tot['model_calls']} | {tot['input_tokens']:,} | "
               f"{tot['cached_tokens']:,} | {tot['output_tokens']:,} | {_usd(tot['cost_usd'])} |")
    out.append("")
    return "\n".join(out)


def absolute_links(text: str, session_dir) -> str:
    """The log's blobs/ links made absolute, for a copy saved or downloaded outside the chat's folder."""
    base = (Path(session_dir).resolve() / BLOBS).as_uri()
    return text.replace(f"]({BLOBS}/", f"]({base}/").replace(f"(full text: {BLOBS}/", f"(full text: {base}/")


def export_log(session_dir, dest) -> str:
    """Write the readable log of the chat to dest; returns dest. A copy outside the chat's folder links to the full
    step bodies by absolute path."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = render_log(session_dir)
    if dest.resolve().parent != Path(session_dir).resolve():
        text = absolute_links(text, session_dir)
    dest.write_text(text, encoding="utf-8")
    return str(dest)


_LOG_CMD = re.compile(r"^\s*/log\s*$", re.I)
_LOG_ASK = re.compile(
    r"\b(?:(?:full|complete|entire|whole|all(?: of)?(?: the)?|detailed)\s+(?:\w+\s+){0,2}?(?:logs?|transcript|history)\b"
    r"[^.?!\n]{0,60}\b(?:chat|conversation|session|this|run)\b"
    r"|\b(?:logs?|transcript)\s+(?:of|for)\s+(?:this|the|our|my|that)\s+(?:entire\s+|whole\s+)?(?:chat|conversation|session|run)\b"
    # "the full logs", "logs to debug", "send me the debug log", "export the log", "what took so long"
    r"|\b(?:full|complete|entire|whole|detailed|debug(?:ging)?)\s+logs?\b(?!\s+(?:file\s+)?(?:of|from|for)\s+(?:the\s+)?"
    r"(?:server|service|app|build|container|pod|database|db|nginx|deploy\w*)\b)"
    r"|\blogs?\s+(?:to|so (?:i|we) can|for)\s+debug"
    r"|\b(?:send|give|show|export|share|download|save|attach|get)\s+(?:me\s+|us\s+)?(?:the|this|a|my|your|our)?\s*"
    r"(?:debug\s+|chat\s+|run\s+|readable\s+)?logs?\b(?!\s+(?:file\s+)?(?:of|from|for)\s+(?:the\s+)?"
    r"(?:server|service|app|build|container|pod|database|db|nginx|deploy\w*)\b)"
    r"|\bwhat took (?:you |it |this |that |the \w+ )?so long\b"
    r"|\bwhy (?:was|is|did|does) (?:it|this|that|you|the (?:run|chat|turn|reply|answer|agent))\s+(?:take\s+)?"
    r"(?:so |this |that )?(?:slow|long)\b)",
    re.I)


def is_log_command(text) -> bool:
    return bool(_LOG_CMD.match(str(text or "")))


def asks_for_log(text) -> bool:
    """The user asks in words for the log of this chat ("all of the logs for this entire chat")."""
    return bool(_LOG_ASK.search(str(text or "").split("\n\n\u200b")[0]))


def log_note(agent, text):
    """For a message that asks for this chat's log in words: the readable log is written now (log.md in the session
    folder) and a hidden note tells the model to hand that file over, instead of rebuilding a log from transcript.jsonl
    over fifteen shell steps (Edita run, steps 295-321). Other messages come back unchanged."""
    if not isinstance(text, str) or not asks_for_log(text) or not _persist(agent):
        return text
    try:
        p = Path(agent.dir) / LOG_NAME
        export_log(agent.dir, p)
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.log_note")
        return text
    return text + ("\n\n\u200b[meshpool] The app keeps a full readable log of this chat, made from its trace: " + str(p)
                   + " (every message, every step with its trigger, tool, status, result, tokens, cost and time, links "
                   "to each step's full input and output, and each turn's stop reason; it was brought up to date just "
                   "now, before this message). Give the user that file: copy it into their folder, or turn it into the "
                   "format they asked for. If they asked why it was slow or what took so long, read that file and answer "
                   "from its step times. Do not rebuild a log from transcript.jsonl or trace.jsonl. The user can also "
                   "type /log at any time to save it.")


def bundle(session_dir, dest) -> str:
    """Zip the trace, the readable log, the blobs, the saved chat, the incidents of the same period and a manifest;
    scrubbed. Returns dest."""
    sd, dest = Path(session_dir), Path(dest)
    parts: dict[str, str] = {}
    tr = rows(sd)
    parts[NAME] = "\n".join(json.dumps(r, ensure_ascii=False) for r in tr)
    sj = sd / "session.json"
    if sj.exists():
        parts["session.json"] = scrub(sj.read_text(encoding="utf-8", errors="replace"))
    t0, t1 = (tr[0]["t"], tr[-1]["t"] + 5) if tr else (0, 0)
    inc = []
    try:
        from meshpool_harness import incidents
        import calendar
        for r in incidents.read(days=14):
            try:
                at = calendar.timegm(time.strptime(str(r.get("ts")), "%Y-%m-%dT%H:%M:%SZ"))
            except ValueError:
                continue
            if t0 - 5 <= at <= t1:
                inc.append(json.dumps(r, default=str, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.bundle.incidents")
    parts["incidents.jsonl"] = scrub("\n".join(inc))
    try:
        parts[LOG_NAME] = render_log(sd)
    except Exception as e:  # noqa: BLE001
        _swallow(e, "runtrace.bundle.log")
    budget = 25 * 1024 * 1024
    bd = sd / BLOBS
    if bd.is_dir():
        for p in sorted(bd.iterdir()):
            try:
                s = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(s) > budget:
                break
            budget -= len(s)
            parts[f"{BLOBS}/{p.name}"] = s
    from meshpool_harness import __version__
    steps = [r for r in tr if r.get("ev") in STEP_ROWS]
    manifest = {"session": sd.name, "version": __version__, "made": time.strftime("%Y-%m-%d %H:%M:%S"),
                "parts": {k: hashlib.sha256(v.encode("utf-8", "replace")).hexdigest() for k, v in parts.items()},
                "steps": {"all": len(steps), "llm": sum(r.get("ev") == "llm" for r in tr),
                          "tool": sum(r.get("ev") == "tool" for r in tr),
                          "failed_tools": sum(r.get("ev") == "tool" and not r.get("ok") for r in tr)},
                "totals": _sum(steps)}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        for k, v in parts.items():
            z.writestr(k, v)
    return str(dest)
