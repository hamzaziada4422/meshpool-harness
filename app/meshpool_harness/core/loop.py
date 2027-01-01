"""The agent loop: byte-stable prefix, validated tool calls, guards, caps, deterministic compaction."""
from __future__ import annotations

import hashlib
import json
import re
import os
from pathlib import Path
import time
from dataclasses import dataclass, field

from . import usage
from .guards import Abort, Guards, enabled, log_failure
from .metrics import CacheMeter
from .reply import turn_of, whole
from .tools import CORE, ToolError, Workspace, schemas, validate


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


EXPLORATION_LOCK = 25   # hard guard: soft nudges at 12/20 were ignored on django-15098 (60 turns, no edit)


@dataclass
class Caps:
    max_turns: int = 40
    max_output_tokens: int = 8192
    compact_chars: int = 600_000      # ~150k tokens; DeepSeek context is large and cached input is cheap
    max_seconds: int = 0              # wall-clock cap (0 = none); runners set the same limit the baseline gets
    keep_recent: int = 12             # tool results kept verbatim at compaction


@dataclass
class LoopResult:
    ok: bool
    answer: str = ""
    evidence: list = field(default_factory=list)
    artifacts: list = field(default_factory=list)
    turns: int = 0
    reason: str = ""
    need_context: dict | None = None
    prefix_sha: str = ""
    usage: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0})


def build_prefix(system_text: str, tool_names: list[str], skill_index: dict[str, str]) -> tuple[str, list, str]:
    """Byte-stable: no timestamps, ids, or file listings. Same engine+profile -> same bytes -> cache hits."""
    idx = "\n".join(f"- {k}: {v.splitlines()[0][:120]}" for k, v in sorted(skill_index.items()))
    sys_msg = system_text.rstrip() + ("\n\nSkills (load with load_skill when needed):\n" + idx if idx else "")
    tools = schemas(tool_names)
    sha = hashlib.sha256((sys_msg + json.dumps(tools, sort_keys=True)).encode()).hexdigest()[:16]
    return sys_msg, tools, sha


_FACT = re.compile(r"(?i)https?://\S+|\d[\d,.]*\s?(?:%|percent|bn|billion|mn|million|m\b|k\b|x\b)|[$€£¥]\s?\d|"
                   r"\b(?:19|20)\d\d\b|\d[\d,.]*\s?(?:usd|eur|gbp|sar|aed|egp|units|users|customers|employees)")


def fact_lines(text: str, budget: int = 1200) -> str:
    """The lines of a tool result that carry facts a later step needs: figures (percentages, money, amounts, years)
    and sources (URLs), in their order, each line at most 240 characters, no repeats, together at most budget.
    Compaction used to keep only an output's first 300 characters, so the numbers and sources a search or a read
    had found were gone after it, and the agent researched again or wrote the deck without them."""
    out, seen, used = [], set(), 0
    for ln in re.split(r"\n+|(?<=[.;!?])\s+(?=[A-Z0-9\"'(])", str(text or "")):
        ln = ln.strip()
        if len(ln) < 8 or not _FACT.search(ln):
            continue
        ln = ln[:240]
        k = ln.lower()
        if k in seen:
            continue
        if used + len(ln) + 1 > budget:
            break
        seen.add(k)
        out.append(ln)
        used += len(ln) + 1
    return "\n".join(out)


def unread_from(messages: list) -> int:
    """Where the results the model has not read yet begin: those after its last message, when that one asked for them.
    len(messages) when there are none."""
    last = max((i for i, m in enumerate(messages) if m.get("role") == "assistant"), default=len(messages))
    if last < len(messages) and not messages[last].get("tool_calls"):
        return len(messages)
    return next((i for i in range(last + 1, len(messages)) if messages[i].get("role") == "tool"), len(messages))


def _compact(messages: list, keep_recent: int) -> list:
    """Elide old tool outputs (they are saved to files already). Keeps system, task, and recent turns verbatim, and of
    each elided output its start and the lines with figures and sources (fact_lines), at most a quarter of it. A result
    the model has not read yet is never elided, however many there are."""
    tool_idx = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    first = unread_from(messages)
    keep_recent = max(keep_recent, sum(1 for i in tool_idx if i >= first))
    for i in tool_idx[:max(0, len(tool_idx) - keep_recent)]:
        c = messages[i].get("content") or ""
        if len(c) > 400 and not c.startswith("[elided"):
            facts = fact_lines(c[300:], budget=min(1500, max(0, len(c) // 4 - 300)))
            messages[i] = dict(messages[i], content="[elided at compaction] " + c[:300]
                               + ("\n[figures and sources it held:]\n" + facts if facts else ""))
    return messages


def _with_effort(client, model: str, extra):
    """The engine path takes the same reasoning effort as the app's agent: MH_REASONING_EFFORT, through the model's
    own capabilities (nothing is sent to a model that takes none)."""
    try:
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        eff = MC.resolve(getattr(client, "base_url", "") or "", PV.split(model)[1]).effort("task")
    except Exception:  # noqa: BLE001
        return extra
    if eff and "reasoning_effort" not in (extra or {}):
        return {**(extra or {}), "reasoning_effort": eff}
    return extra


def _keep_reasoning(ledger, model: str) -> bool:
    """Whether this model, on this endpoint, wants reasoning_content passed back inside a tool-call turn."""
    try:
        from . import modelcaps as MC
        from meshpool_harness import providers as PV
        base = getattr(ledger, "base_url", "") or PV.key_base()
        return bool(MC.resolve(base, PV.split(model)[1]).keep_reasoning)
    except Exception:  # noqa: BLE001
        return False


_HALF_CHAR = re.compile("[\ud800-\udfff]|\\\\u[dD][89a-fA-F]")       # half a character, as it is or escaped


def _sanitize_calls(calls: list, bad: list | None = None) -> list:
    """A tool call with invalid JSON arguments (e.g. truncated output, or two calls merged by a stream) makes the next
    request invalid (gateway HTTP 400). Arguments that are complete but not strict JSON (a raw newline in a string, a
    trailing comma) are repaired and the call runs. Otherwise the call is kept with arguments the API accepts that say
    what went wrong: {"__truncated__": true} when the text stops part-way, {"__invalid_json__": "<why>"} when it is
    complete but unreadable; tools.bad_args_error turns either into the tool result, for built-in and MCP tools alike.
    `bad`, when given, gets one dict per replaced call: id, name, the raw text, kind and why (for the run's trace)."""
    from .wire import arguments_problem, repair_arguments
    out = []
    for i, c in enumerate(calls):
        if not isinstance(c, dict):
            continue
        c = json.loads(json.dumps(c))
        if not isinstance(c.get("function"), dict):
            c["function"] = {}
        f = c["function"]
        if not isinstance(f.get("name"), str) or not f["name"].strip():
            f["name"] = "no_name_given"              # a history with a nameless call is refused by every provider;
        a = f.get("arguments")                       # validate() answers this one with the tools there are
        if isinstance(a, dict):                      # some OpenAI-compatible servers send an object
            f["arguments"] = json.dumps(a)
            a = f["arguments"]
        if not a:                                    # none given: null, "" or false
            f["arguments"] = a = "{}"
        try:
            ok = isinstance(json.loads(a or "{}"), dict)
        except (ValueError, TypeError):
            ok = False
        if not ok and isinstance(a, str):
            fixed = repair_arguments(a)
            if fixed is not None:
                f["arguments"], ok = json.dumps(fixed, ensure_ascii=False), True
        if not c.get("id"):
            c["id"] = f"call_{i}"
        elif not isinstance(c["id"], str):
            c["id"] = str(c["id"])[:64]
        c["id"], f["name"] = whole(c["id"]), whole(f["name"])
        if ok and _HALF_CHAR.search(f["arguments"]):
            said = json.loads(f["arguments"])
            if whole(said) != said:                      # an emoji cut in two: refused in a history, and by any file
                f["arguments"] = json.dumps(whole(said), ensure_ascii=False)
        if not ok:
            # validate()/bad_args_error tell the model what was wrong, not "missing required argument"
            kind, why = arguments_problem(whole(a)) if isinstance(a, str) else ("invalid", "")
            if kind != "cut":
                kind, why = "invalid", why or "the arguments are not a JSON object"
            f["arguments"] = (json.dumps({"__truncated__": True}) if kind == "cut"
                              else json.dumps({"__invalid_json__": why}))
            if bad is not None:
                bad.append({"id": c["id"], "name": f.get("name", ""), "raw": a if isinstance(a, str) else repr(a),
                            "kind": kind, "why": why})
        c["type"] = "function"
        out.append(c)
    return out


from .finishing import scope_report as _scope_report  # noqa: E402,F401  (shared with the app agent)

class _KeepWarm:
    """MH_KEEPWARM_S=<seconds> (default off). While tools run longer than that, re-send the conversation so far with
    max_tokens=24 every <seconds> (the gateway sends max_tokens=1 requests to a backend without this cache), so the
    serving side keeps its prompt cache warm. Run C showed almost all avoidable
    cache misses come after gaps over 40 s between calls. A ping reads the prefix at the
    cached price (about 50 times cheaper than a miss). The prefix ends before the latest assistant message, so the
    request stays valid (no tool call without its result) and is an exact prefix of the next real request. It keeps the
    real task_id so it carries the same prompt_cache_key and session header (same backend); role="keepwarm" marks it."""

    def __init__(self, client, model, messages, tools, ctx, period):
        import threading
        self.client, self.model, self.tools, self.ctx, self.period = client, model, tools, ctx, period
        self.prefix = [dict(m) for m in messages[:-1]]
        self.usage = {"keepwarm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
        self.stop = threading.Event()
        import contextvars
        self.th = threading.Thread(target=contextvars.copy_context().run, args=(self._loop,), daemon=True)   # same usage task
        self.th.start()

    def _loop(self):
        n = 0
        while not self.stop.wait(self.period) and n < int(os.environ.get("MH_KEEPWARM_MAX", "20")):
            n += 1
            try:
                r = self.client.chat(model=self.model, messages=self.prefix, tools=self.tools, max_tokens=24,
                                     task_id=self.ctx.get("task_id", ""), job_id=self.ctx.get("job_id", ""),
                                     role="keepwarm", profile=self.ctx.get("profile", "deepseek"))
            except Exception:                        # noqa: BLE001 - a failed ping must never touch the run
                return
            u = (r or {}).get("usage") or {}
            self.usage["keepwarm_calls"] += 1
            self.usage["prompt_tokens"] += u.get("prompt_tokens", 0)
            self.usage["completion_tokens"] += u.get("completion_tokens", 0)
            self.usage["cached_tokens"] += ((u.get("prompt_tokens_details") or {}).get("cached_tokens")
                                            or u.get("prompt_cache_hit_tokens") or 0)

    def finish(self, usage: dict):
        self.stop.set()
        self.th.join(timeout=1)
        for k, v in self.usage.items():
            usage[k] = usage.get(k, 0) + v


_STAGE_WORDS = {"write_file": "writing a file", "edit": "editing a file", "read_file": "reading", "bash": "running a step",
                "python": "calculating", "run_python": "calculating", "web_search": "searching the web",
                "fetch_url": "reading a page", "finish": "finishing", "todo": "planning"}


def _stage_step(turn: int, calls: list) -> None:
    """An office job's engine (MH_STAGE_LABEL set by cli.run_request): each step goes to the chat's working line, as
    "Workbook: step 4, writing a file". A no-op anywhere else."""
    label = os.environ.get("MH_STAGE_LABEL")
    if not label:
        return
    try:
        names = [(c.get("function") or {}).get("name", "") for c in calls]
        what = ", ".join(dict.fromkeys(_STAGE_WORDS.get(n, n.replace("_", " ")) for n in names if n))[:60]
        from meshpool_harness import checks as CK
        CK.stage(f"{label}: step {turn}" + (f", {what}" if what else ""))
    except Exception as _e:  # noqa: BLE001 - a progress line never breaks a job
        swallowed(_e, "core.loop._stage_step")


def run(*a, **kw):
    """Full-history archive (Meta-Harness / Harness²): every run's transcript is saved next to its workspace so an
    offline optimizer can grep raw traces instead of summaries. Local disk only; no tokens."""
    box = {}
    t0 = time.time()
    res = None
    try:
        res = _run(*a, _box=box, **kw)
    finally:
        try:                                     # where the time goes: model calls vs tools (MH_TIMING_LOG)
            if res is not None and os.environ.get("MH_TIMING_LOG"):   # opt-in: an embedding app gets no stray files
                ctx = kw.get("ctx") or {}
                path = Path(os.environ["MH_TIMING_LOG"])
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"task_id": ctx.get("task_id", ""), "turns": res.turns,
                                        "wall_s": round(time.time() - t0, 1),
                                        "model_s": round(res.usage.get("model_s", 0.0), 1),
                                        "tool_s": round(res.usage.get("tool_s", 0.0), 1),
                                        "model_calls": res.usage.get("model_calls", 0), "reason": res.reason}) + "\n")
        except Exception as _e:
            swallowed(_e, "core.loop.run")
        try:
            ws, ctx = kw.get("ws"), kw.get("ctx") or {}
            if ws is not None and box.get("messages") is not None:
                d = Path(ws.run_dir if hasattr(ws, "run_dir") else os.path.join(ws.root, ".run"))
                d.mkdir(parents=True, exist_ok=True)
                with open(d / f"transcript-{ctx.get('task_id', 'run')}.jsonl", "w", encoding="utf-8") as f:
                    for m in box["messages"]:   # each line whole JSON: a cut line read back as nothing (0.0.32 audit)
                        f.write(json.dumps(_short(m)) + "\n")
        except Exception as _e:
            swallowed(_e, "core.loop.run")
    return res


def _short(m: dict, limit: int = 20000) -> dict:
    c = m.get("content")
    return dict(m, content=c[:limit] + " [cut]") if isinstance(c, str) and len(c) > limit else m


class _Resume:
    """The loop's own checkpoint: the conversation after each turn, in the job folder (meshpool_harness/checkpoint.py).
    An engine the computer stopped is run again with MH_RESUME=1 and goes on from its last finished turn, with the
    files it wrote, instead of starting over (0.0.32). Off outside an engine job (MH_ENGINE_JOB) unless asked."""

    def __init__(self, ws, sha: str, task_text: str):
        self.cp = None
        if os.environ.get("MH_ENGINE_JOB") != "1" and os.environ.get("MH_LOOP_CHECKPOINT") != "1":
            return
        try:
            from meshpool_harness import checkpoint as CP
            self.cp = CP.Checkpoint(ws.root)
            self.step = "loop-" + CP.fingerprint(sha, task_text)
        except Exception as _e:  # noqa: BLE001 - a checkpoint never breaks a build
            swallowed(_e, "core.loop.resume")
            self.cp = None

    def load(self) -> dict | None:
        if self.cp is None:
            return None
        got = self.cp.get(self.step)
        return got if isinstance(got, dict) and isinstance(got.get("messages"), list) and got.get("turn") else None

    def save(self, turn: int, messages: list, res, ws, elapsed: float) -> None:
        if self.cp is None:
            return
        self.cp.put(self.step, {"turn": turn, "messages": messages, "usage": res.usage, "edits": ws.edits,
                                "elapsed": round(elapsed, 1)})


RESUME_NOTE = ("This build was interrupted after step {turn} (the computer stopped it) and has been resumed with "
               "everything so far: the files in the working directory are as you left them. Continue from where you "
               "stopped; do not redo work that is already done.")


def _run(*a, **kw) -> LoopResult:
    """Run the loop inside a usage task: the caller's, else a new one that carries the MH_BUDGET_USD limit."""
    if usage.current()[0] is not None:
        return _run_loop(*a, **kw)
    with usage.bind(usage.start_task(label="loop"), os.environ.get("MH_USAGE_SOURCE") or "engine"):
        return _run_loop(*a, **kw)


def _run_loop(task_text: str, *, client, model: str, profile, ws: Workspace, ctx: dict, system_text: str,
        tool_names: list[str] | None = None, caps: Caps | None = None, allow_test_edits=False,
        require_check=True, temperature=None, extra=None, finish_check=None, turn_hook=None,
        _box=None) -> LoopResult:
    """finish_check(answer, artifacts, ws) -> error message or None: engine-specific deterministic verifier.
    turn_hook(turn, max_turns, ws) -> message or None: an engine-specific note injected after a turn's tools ran."""
    caps = caps or Caps()
    tool_names = tool_names or (CORE + (["load_skill"] if ws.skills else []))
    if os.environ.get("MH_MULTI_CMD") == "1" and "bash" in tool_names and "bash_many" not in tool_names:
        tool_names = tool_names[:tool_names.index("bash") + 1] + ["bash_many"] + tool_names[tool_names.index("bash") + 1:]
    if os.environ.get("MH_OBSERVE") == "1" and "bash" in tool_names and "probe" not in tool_names:
        i = tool_names.index("bash") + 1                                     # see the bug before editing it
        tool_names = tool_names[:i] + ["probe", "trace"] + tool_names[i:]
    if os.environ.get("MH_TODO") == "1" and "todo" not in tool_names:      # required todo list (ForgeCode)
        tool_names = [n for n in tool_names if n != "finish"] + ["todo", "finish"]
    sys_msg, tools, sha = build_prefix(system_text, tool_names, ws.skills)
    from . import context as CTX
    _led = getattr(client, "ledger", None)
    win = CTX.window(model, getattr(_led, "base_url", "") or "", getattr(_led, "api_key", "") or "")
    ws.max_tool_chars = CTX.tool_output_chars(win)
    caps.max_output_tokens = CTX.max_output(win, caps.max_output_tokens)
    caps.compact_chars = CTX.compact_chars(win, CTX.estimate(tools) + CTX.estimate(sys_msg), caps.compact_chars)
    if CTX.is_small(win):                                # LiveClient tells the user once; the window shrinks the rest
        caps.keep_recent = min(caps.keep_recent, 4 if win <= 16_384 else 6)
        sys_msg = CTX.head_tail(sys_msg, int(win * 0.25 * CTX.CHARS_PER_TOKEN), "from the instructions to fit the window")
        tools = CTX.compact_tools(tools, win)
    messages = [{"role": "system", "content": sys_msg}, {"role": "user", "content": task_text}]
    if _box is not None:
        _box["messages"] = messages
    guards = Guards(ctx, ws, allow_test_edits=allow_test_edits, require_check=require_check)
    res = LoopResult(ok=False, prefix_sha=sha)
    bad_format = 0
    last_text = ""
    import os as _os
    if not caps.max_seconds and _os.environ.get("MH_MAX_SECONDS"):
        caps.max_seconds = int(_os.environ["MH_MAX_SECONDS"])
    t_start = time.time()
    meter = CacheMeter()
    _cguard = CTX.CompactGuard()
    saver = _Resume(ws, sha, task_text)
    first = 1
    if (back := saver.load()):                            # resumed: the conversation and the turns already used
        messages[:] = back["messages"]
        first = int(back["turn"]) + 1
        ws.edits = max(int(getattr(ws, "edits", 0) or 0), int(back.get("edits") or 0))
        t_start -= float(back.get("elapsed") or 0)
        for k, v in (back.get("usage") or {}).items():
            if isinstance(v, (int, float)) and k in res.usage:
                res.usage[k] = v
        note = RESUME_NOTE.format(turn=back["turn"])
        if messages and messages[-1].get("role") == "user":
            messages[-1] = dict(messages[-1], content=f"{messages[-1].get('content') or ''}\n{note}")
        else:
            messages.append({"role": "user", "content": note})
    try:                                                 # an engine job ends cleanly before the runner's deadline
        ends = float(os.environ.get("MH_BUILD_ENDS_MONO") or 0)            # kills it, with its answer and files said
        hard_end = ends - 150 if ends else 0.0
    except ValueError:                                   # (data analysis had no time limit of its own: 0.0.32 audit)
        hard_end = 0.0
    for turn in range(first, caps.max_turns + 1):
        res.turns = turn
        if hard_end and time.monotonic() > hard_end and turn > first:
            res.reason = "the build's time limit is close, so it stopped here with what it has"
            res.answer = res.answer or last_text
            log_failure(ctx, "time_cap", False, res.reason)
            return res
        if caps.max_seconds and time.time() - t_start > caps.max_seconds:
            res.reason = f"wall-clock cap {caps.max_seconds}s reached"
            log_failure(ctx, "time_cap", False, res.reason)
            return res
        _sz = sum(len(json.dumps(m)) for m in messages)
        if _sz > caps.compact_chars and _cguard.allow(_sz, ws.edits):
            messages = _compact(messages, caps.keep_recent)
            if sum(len(json.dumps(m)) for m in messages) > caps.compact_chars and CTX.is_small(win):
                from meshpool_harness.agent import compaction as _CP     # still over 70% of a small window: summarize
                _CP.compact_history(messages, client=client, model=model, win=win)
            _cguard.record(sum(len(json.dumps(m)) for m in messages), ws.edits, _sz)
            if _box is not None:
                _box["messages"] = messages
        _tc = time.time()
        try:                                     # the reserve inside chat refuses a call once the limit is reached
            resp = client.chat(model=model, messages=messages, tools=tools, task_id=ctx.get("task_id", ""),
                               job_id=ctx.get("job_id", ""), role=ctx.get("role", "worker"),
                               profile=ctx.get("profile", "deepseek"), max_tokens=caps.max_output_tokens,
                               temperature=temperature, extra=_with_effort(client, model, extra))
        except usage.BudgetExceeded as e:
            res.reason = str(e)
            log_failure(ctx, "budget_cap", False, res.reason)
            return res
        res.usage["model_s"] = res.usage.get("model_s", 0.0) + time.time() - _tc
        res.usage["model_calls"] = res.usage.get("model_calls", 0) + 1
        msg, u = turn_of(resp)                               # whatever came back, in the shape the lines below read
        res.usage["prompt_tokens"] += u.get("prompt_tokens", 0)
        res.usage["completion_tokens"] += u.get("completion_tokens", 0)
        _cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0
        res.usage["cached_tokens"] = res.usage.get("cached_tokens", 0) + _cached
        meter.observe(u, res.usage)                         # full cache misses (core/metrics.py)
        if not msg.get("tool_calls"):                        # a call written as text (<function=..>, [TOOL_CALLS], bare JSON)
            from .textcalls import recover as _recover
            _recover(msg, tool_names)
        calls = msg.get("tool_calls") or []
        keep = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("reasoning_content") and _keep_reasoning(_led, model):   # DeepSeek/Kimi thinking: sent back in the turn
            keep["reasoning_content"] = msg["reasoning_content"]
        if calls and os.environ.get("MH_SANITIZE_CALLS", "1") == "1":
            calls = _sanitize_calls(calls)
        # an accepted finish/need_context returns at once, so they must run after every other call in the reply
        _orig = calls
        calls = [c for c in calls if (c.get("function") or {}).get("name") not in ("finish", "need_context")] + \
                [c for c in calls if (c.get("function") or {}).get("name") in ("finish", "need_context")]
        reordered = calls != _orig       # finish was written before seeing the actions' results
        if calls:
            keep["tool_calls"] = calls
        messages.append(keep)
        nag = guards.check_quotes_error((msg.get("content") or "") + json.dumps(calls)[:2000]
                                        + (msg.get("reasoning_content") or "")[-3000:])
        if not calls:
            bad_format += 1
            if (msg.get("content") or "").strip():
                last_text = msg["content"].strip()
            if bad_format >= 3:
                res.reason = "model stopped calling tools"
                res.answer = res.answer or last_text           # what the model wrote is still its answer
                log_failure(ctx, "no_tool_call", False, (msg.get("content") or "")[:200])
                return res
            messages.append({"role": "user", "content": "Use the tools to continue. When done, call finish with "
                                                        "your answer and the exact passing check commands."
                                                        + (f"\n{nag}" if nag else "")})
            continue
        bad_format = 0
        injected = [nag] if nag else []
        _stage_step(turn, calls)
        _tt = time.time()
        turn_failed = False
        _kw_s = float(os.environ.get("MH_KEEPWARM_S", "0") or 0)
        warm = _KeepWarm(client, model, messages, tools, ctx, _kw_s) if _kw_s > 0 else None
        try:
            for c in calls:
                name = c.get("function", {}).get("name", "")
                raw = c.get("function", {}).get("arguments", "{}")
                out = None
                try:
                    args = validate(name, raw, tool_names)
                    if (name == "finish" and os.environ.get("MH_TODO") == "1" and res.usage.get("todo_refusals", 0) < 2
                            and [t for t in getattr(ws, "todos", []) if not t["done"]]):
                        res.usage["todo_refusals"] = res.usage.get("todo_refusals", 0) + 1
                        left = [t["text"] for t in ws.todos if not t["done"]]
                        messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content":
                                         "finish refused: these todo items are not done:\n- " + "\n- ".join(left)
                                         + "\nComplete them (or mark an item done if it is), then finish."})
                        continue
                    if name == "finish" and turn_failed:
                        out = ("finish not accepted: an action earlier in this same turn failed. Check the page or output, "
                               "then finish.")
                        messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                        continue
                    if (name == "finish" and os.environ.get("MH_SCOPE_CHECK") == "1" and require_check
                            and not res.usage.get("scope_shown")):
                        res.usage["scope_shown"] = 1
                        rep = _scope_report(ws)
                        if rep:
                            log_failure(ctx, "scope_check", True, rep[:200])
                            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": rep})
                            continue
                    if name == "finish":
                        g = guards.check_finish(args.get("evidence", []))
                        if not g:
                            g = guards.check_deliverables(task_text)
                        if not g and finish_check:
                            g = finish_check(args["answer"], args.get("artifacts", []), ws)
                            if g:
                                log_failure(ctx, "engine_check", True, g[:200])
                        if g:
                            out = g
                        else:
                            res.ok, res.answer = True, args["answer"]
                            res.evidence, res.artifacts = args.get("evidence", []), args.get("artifacts", [])
                            res.reason = "finished"
                            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": "accepted"})
                            return res
                    elif name == "need_context":
                        res.need_context = args
                        res.reason = "need_context"
                        return res
                    elif (name in ("bash", "run_tests", "grep", "glob") and require_check and ws.edits == 0
                          and turn > EXPLORATION_LOCK and os.environ.get("MH_MODE") not in ("terminal", "light")
                          and enabled("explore_lock")):
                        out = (f"ERROR: exploration budget exhausted ({EXPLORATION_LOCK} turns without changing any file). "
                               "Make your best edit now with edit/write_file (read_file is still available); commands "
                               "unlock after the first edit.")
                        log_failure(ctx, "exploration_lock", True, name)
                    elif name in ("bash", "run_tests"):
                        out, code = ws._run(args["command"], args.get("timeout_s"), "check" if name == "run_tests" else "bash")
                        if reordered and code != 0:
                            turn_failed = True
                        g = guards.after_command(args["command"], code, out)
                        if g:
                            injected.append(g)
                        g = guards.near_duplicate(args["command"])
                        if g:
                            injected.append(g)
                    else:
                        out = getattr(ws, name)(**args)
                except ToolError as e:
                    out = f"ERROR: {e}"
                    log_failure(ctx, "tool_format" if "argument" in str(e) or "JSON" in str(e) else "tool_error",
                                True, str(e))
                    if "stale edit" in str(e):
                        log_failure(ctx, "stale_edit", True, str(e))
                except Abort as e:
                    res.reason = str(e)
                    return res
                except Exception as e:  # noqa: BLE001  any other tool failure (OSError, NotImplementedError ...) is
                    out = f"ERROR: {type(e).__name__}: {e}"            # the model's to handle, not the end of the run
                    log_failure(ctx, "tool_error", True, out[:200])
                out = whole(str(out))                    # a file name or output that is not UTF-8 holds half characters
                messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                if str(out).startswith("ERROR") or "batch STOPPED" in str(out) or "\nERROR:" in str(out):
                    turn_failed = True
        finally:
            if warm:
                warm.finish(res.usage)
        res.usage["tool_s"] = res.usage.get("tool_s", 0.0) + time.time() - _tt
        g = guards.progress(turn, caps.max_turns, ws.edits, require_check)
        if g:
            injected.append(g)
        g = guards.stall(turn)
        if g:
            injected.append(g)
        g = guards.repeat_calls(calls)
        if g:
            injected.append(g)
        if os.environ.get("MH_TURN_NOTE") == "1" and caps.max_turns >= 30 and turn == caps.max_turns - 15:
            injected.append("NOTE: 15 turns left. Make sure what the task asks for exists and works now (files, "
                            "outputs, the fix); refine it afterwards if turns remain.")
        if turn_hook:
            g = turn_hook(turn, caps.max_turns, ws)
            if g:
                injected.append(g)
        if injected:
            messages.append({"role": "user", "content": "\n".join(injected)})
        saver.save(turn, messages, res, ws, time.time() - t_start)
    res.reason = f"turn cap {caps.max_turns} reached"
    log_failure(ctx, "turn_cap", False, res.reason)
    return res
