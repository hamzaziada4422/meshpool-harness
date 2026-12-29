"""Model clients. LiveClient goes through eval/ledger.Ledger (budget guard + ledger); MockClient replays fixtures."""
from __future__ import annotations

import json
import re
import os
import sys
import threading
from pathlib import Path

from meshpool_harness.core import usage


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

WITHHELD = ("[output withheld: the API gateway rejected this command output, probably because of long hex, byte or "
            "key-like strings. Re-run the command so it prints decoded values or a short summary instead.]")


_HEXISH = None


def _hex_score(text: str) -> float:
    """Share of a text that looks like hex dumps, long hex runs or byte escapes (what the gateway's filter rejects)."""
    global _HEXISH
    if _HEXISH is None:
        import re
        _HEXISH = re.compile(r"(?:\b[0-9a-fA-F]{2}\b[ ]){6,}|[0-9a-fA-F]{16,}|(?:\\x[0-9a-fA-F]{2}){3,}")
    if not text:
        return 0.0
    return sum(len(m.group(0)) for m in _HEXISH.finditer(text)) / len(text)


TAG = "[meshpool]"
PLAIN_NOTE = ("Some automatic checks on your reply above could not be shown. Read your reply once more, correct any "
              "figure you cannot source, and send it again in full.")


def untag(text: str) -> str:
    """The gateway's filter refuses a message holding a "[meshpool]" tag anywhere but at its very start (two notes
    joined into one message, or a note after other text: Edita real-model run, HTTP 400 "rejected as invalid" on
    every retry). A leading tag stays; every later one goes. Only the outgoing copy is changed."""
    if not isinstance(text, str) or TAG not in text[1:]:
        return text
    head = TAG if text.startswith(TAG) else ""
    return head + text[len(head):].replace(TAG + " ", "").replace(TAG, "")


def _is_note(m) -> bool:
    c = m.get("content")
    return m.get("role") == "user" and isinstance(c, str) and c.lstrip("\u200b").startswith(TAG)


def _trailing_notes(messages) -> list:
    """The meshpool notes sent after the model's last message (a check sending a reply back, a nudge)."""
    out = []
    for m in reversed(messages):
        if m.get("role") != "user":
            break
        if _is_note(m):
            out.append(m)
    return out


def _plain_notes(notes: list) -> bool:
    """Second step after a rejection tied to a note: strip every tag from the notes after the model's last message
    (`notes`, from _trailing_notes before any change). True when something changed."""
    changed = False
    for m in notes:
        c = m["content"].replace(TAG + " ", "").replace(TAG, "")
        if c != m["content"]:
            m["content"], changed = c, True
    return changed


def _replace_notes(notes: list) -> bool:
    """Last step: the notes themselves are refused, so they are replaced by one short plain request. The turn goes
    on (the reply is checked again when it comes back) instead of ending with an error."""
    if not notes or all(m["content"] == PLAIN_NOTE for m in notes):
        return False
    for m in notes:
        m["content"] = PLAIN_NOTE
    return True


def _withhold_latest_output(messages, limit=6, since: int = 0) -> bool:
    """Withhold one tool output after a content-tied rejection: the most hex-like output first, else the newest.
    Only outputs added since the last request that went through (`since`) are candidates: an output the gateway
    already took is not the trigger, and withholding it only blinds the model (Edita run: four good recalc
    results withheld for a rejection caused by a note). At most `limit` per conversation, so a rejection caused
    by something else still ends the run instead of erasing the history."""
    if sum(1 for m in messages if m.get("content") == WITHHELD) >= limit:
        return False
    tools = [m for m in messages[since:] if m.get("role") == "tool" and m.get("content") != WITHHELD]
    if not tools:
        return False
    worst = max(tools, key=lambda m: _hex_score(str(m.get("content") or "")))
    target = worst if _hex_score(str(worst.get("content") or "")) > 0.05 else tools[-1]
    target["content"] = WITHHELD
    return True


_CONTEXT_RX = None


MODEL_DENIED = (r"model[_ ]not[_ ]enabled|not enabled for (?:you|your (?:account|key|plan|organi[sz]ation|team))|"
                r"key_model_access_denied|model[_ ]access[_ ]denied|not (?:allowed|permitted|authori[sz]ed) to (?:use|access) "
                r"(?:this|the) model|no access to (?:this|the) model|model\b[^.\n]{0,60}not (?:enabled|allowed|permitted)")


def model_denied(msg: str) -> bool:
    """True when a 401/403 says the account may not use this model (meshpool's model_not_enabled: "This model
    (Balanced) is not enabled for you. Switch to another model."): the sign-in and key are fine, so it is never
    reported as a sign-in that ended (0.0.51, owner's screenshot)."""
    import re
    if re.search(r"api[_ ]keys?[_ ](?:are |is )?(?:not enabled|disabled)", msg or "", re.I):
        return False                                # the workspace takes no keys: this is about the key
    return bool(re.search(MODEL_DENIED, msg or "", re.I))


_SPENT_CODE = r"monthly[_ ]allowance[_ ]exceeded|insufficient_quota"


def said_by_service(body) -> str:
    """The service's own error (code, type, message) as text for classify_error, "" when there is none. An error that
    was put in plain words, or cut to a few hundred characters, has lost the code that says the allowance is spent."""
    if isinstance(body, (bytes, str)):
        try:
            body = json.loads(body)
        except ValueError:
            return ""
    e = body[0] if isinstance(body, list) and body else body
    e = e.get("error", e) if isinstance(e, dict) else None
    if not isinstance(e, dict):
        return ""
    return "; ".join(f"{k}: {str(e[k])[:300]}" for k in ("code", "type", "message") if e.get(k))


def classify_error(msg: str) -> str:
    """What a failed model call means, for the retry policy of both LiveClient.chat and the app agent (agent/core.py):
    'tls' (the endpoint's certificate is not trusted: retrying cannot help), 'auth' (key refused), 'model_denied' (a 401/403 saying this account may not use the model), 'model_missing' (the endpoint does not serve that model), 'quota' (a budget or quota is spent: never retried), 'rate_limit' (429), 'gateway_reject' (the gateway's 400 "rejected as invalid", which comes
    at random for valid requests: GATEWAY_ISSUES #10), 'context' (a 400 saying the request is longer than the model's
    context), 'vision' (a 4xx about images or content types), 'bad_request' (any other 4xx not named above: 400, 405, 409,
    415, 422 ...; the request itself is wrong, so it is not retried unchanged), 'transient' (5xx,
    connection lost, timeout) or 'fatal'."""
    global _CONTEXT_RX
    import re
    if _CONTEXT_RX is None:
        _CONTEXT_RX = (re.compile(r"context[ _-]?(?:length|window)|maximum context|too many tokens|prompt is too long|"
                                  r"input is too long|reduce the length|exceeds? the (?:model'?s? )?(?:context|maximum (?:context|input|prompt|number of (?:input )?tokens|length))|"
                                  r"token limit", re.I),
                       re.compile(r"image|vision|multi-?modal|content[ _-]?type|content part", re.I))
    m = msg or ""
    from meshpool_harness.core import errtext as ET
    from meshpool_harness.core import refusals as RF
    if RF.is_tls_error(m):
        return "tls"
    if ("HTTP 401" in m or "HTTP 403" in m) and model_denied(m):
        return "model_denied"                       # the key is good; this account may not use this model
    if "HTTP 401" in m or "HTTP 403" in m:
        return "auth"
    if ("HTTP 400" in m or "HTTP 404" in m) and re.search(
            r"(?:invalid|unknown|unsupported|no such|not a valid) model|model[ _-]?not[ _-]?found|model\b[^.\n]{0,80}?"
            r"(?:not found|does not exist|doesn't exist|is not available|not supported|no longer|unavailable)"
            r"|key_model_access_denied|deployment ?not ?found|deployment[^.\n]{0,60}(?:does not exist|not found)", m, re.I):
        return "model_missing"                      # an old chat on a model the endpoint no longer serves
    if "HTTP 400" not in m and re.search(_SPENT_CODE, ET.without_links(m), re.I):
        return "quota"                              # before the length check: "your request exceeds this month's allowance"
    from meshpool_harness.core.context import is_context_error
    if is_context_error(m) and not re.search(r"HTTP 429|rate.?limit|per minute", m, re.I):
        return "context"                            # any status: llama.cpp and Ollama servers use 400, 500 or 200
    if "HTTP 413" in m or re.search(r"entity too large|payload too large|request too large", m, re.I):
        return "context"                            # the request is too big: shrink it like a context overflow
    # A thinking/reasoning/token "budget" is a request setting, not money: a 400 about it is a plain bad request.
    money = re.sub(r"(?:thinking|reasoning|tokens?|output)[ _.-]*budget\w*|budget[_ ]tokens|"
                   r"budget (?:for|of) (?:\w+ )?tokens?", " ", ET.without_links(m), flags=re.I)
    if not re.search(r"HTTP (?:400|5\d\d)", m) and re.search(        # (a 400 may quote what the person wrote, a 5xx is an outage)
            r"this\s+month's\s+allowance|used\s+your\s+monthly\s+(?:allowance|budget)", re.sub(r"\\+u(?:0027|2019)|\\+'|\u2019", "'", m), re.I):
        return "quota"
    if re.search(r"HTTP 402|budget (has been )?exceeded|budget_exceeded|exceededbudget|"
                 r"insufficient[_ ](credits?|balance|funds|quota)|quota[_ ]exhausted|out of credits|"
                 r"credit balance is too low|max budget (?:for|of|has|reached)", money, re.I) or (
                     re.search(r"HTTP 4(?!00)\d\d", m) and ET.limit_reached(m)):
        return "quota"                              # spent: waiting or retrying cannot help (UHP: quota_exhausted)
    if "HTTP 429" in m:
        return "rate_limit"
    if "rejected as invalid" in m:
        return "gateway_reject"
    if re.search(r"HTTP 4\d\d", m):
        if _CONTEXT_RX[0].search(m):
            return "context"
        if _CONTEXT_RX[1].search(m):
            return "vision"
        return "bad_request"
    if any(code in m for code in ("HTTP 5", "HTTP 0", "upstream", "timed out")):
        return "transient"
    return "fatal"


def stated_wait(msg: str) -> float | None:
    """The wait (seconds, uncapped, >= 0) the server stated in an error text, or None when it stated nothing:
    `[retry-after-ms: N]`, `[retry-after: N]` (delta seconds), `[retry-after: <HTTP-date>]`, or the gateway's
    "resets at: YYYY-MM-DD HH:MM:SS" (UTC, converted to seconds from now, plus 3 s of slack)."""
    import calendar
    import re
    import time
    text = msg or ""
    try:
        ms = re.search(r"\[retry-after-ms:\s*(\d+(?:\.\d+)?)\s*\]", text, re.I)
        if ms:
            return float(ms.group(1)) / 1000.0
        ra = re.search(r"\[retry-after:\s*([^\]]+?)\s*\]", text, re.I)
        if ra:
            val = ra.group(1)
            if re.fullmatch(r"\d+(?:\.\d+)?", val):
                return float(val)
            from email.utils import parsedate_to_datetime
            from datetime import timezone
            dt = parsedate_to_datetime(val)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, dt.timestamp() - time.time())
        mt = re.search(r"resets at: (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", text)
        if mt:
            reset = calendar.timegm(time.strptime(mt.group(1), "%Y-%m-%d %H:%M:%S"))
            return max(0.0, reset - time.time() + 3)
    except (ValueError, TypeError, OverflowError, IndexError):
        return None
    return None


def rate_limit_wait(msg: str, n429: int, backoff: bool = True, cap: float | None = None) -> float:
    """Seconds to wait after the n-th 429 in a row: the stated wait when the message gives one (see stated_wait; up to
    cap), else 3, 6, 12 ... 60 s (backoff; "please slow down" 429s clear in seconds) or 65 s (a token window). With
    no cap a retry-after is held to 300 s and a reset time to 120 s; the app agent passes what is left of its wait
    budget."""
    import re
    wait = min(60, 3 * 2 ** (max(1, n429) - 1)) if backoff else 65
    stated = stated_wait(msg)
    if stated is None:
        return wait
    if re.search(r"\[retry-after(?:-ms)?:", msg or "", re.I):   # the gateway said how long
        return max(1.0, min(300.0 if cap is None else max(1.0, cap), stated))
    return max(5.0, min(120.0 if cap is None else max(5.0, cap), stated))


MAIN_PHASES = ("phase_2_build",)             # the user's own turn; every other phase is a side call
CONNECT_BUDGET_S = 120.0                     # a main turn gives up on a dead connection or 5xx after this long
SIDE_BUDGET_S = 15.0                         # compaction, classify, memory, summaries: two tries, then fail fast
try:                                         # a lost connection is waited out this long (30 min), not given up after 120 s
    OFFLINE_BUDGET_S = max(0.0, float(os.environ.get("MH_OFFLINE_WAIT_S", "1800")))
except ValueError:
    OFFLINE_BUDGET_S = 1800.0


TRANSIENT_RETRIES = 2                        # a call that got no answer at all (HTTP 0, a timeout) is tried again twice
OUT_OF_CREDIT = ("The model provider refused the request: out of credit or budget. Top up or switch model in "
                 "Settings.")


class OutOfCredit(RuntimeError):
    """HTTP 402 (or the provider's words for a spent budget): the turn stops at once, nothing is retried."""


def is_network_down(msg: str) -> bool:
    """True when this computer has no network at all (no name lookup, no route): that is waited out (OFFLINE_BUDGET_S),
    as the line comes back by itself. A silent endpoint (a timeout, a dropped reply) is not: it is tried twice more."""
    import re
    return bool(re.search(r"Name or service not known|nodename nor servname|getaddrinfo|Network is unreachable|"
                          r"No route to host|Temporary failure in name resolution|network is down|"
                          r"Errno -[23]\b|Errno 101\b|Errno 51\b|Errno 65\b", msg or "", re.I))


def is_connection_loss(msg: str) -> bool:
    """True when a failed call means the network (not the service) is gone: the request never reached the endpoint or
    its reply was cut off. Such a call is resent, with backoff, until the connection is back (OFFLINE_BUDGET_S)."""
    import re
    if re.search(r"refused|ECONNREFUSED|endpoint is down|marked down", msg or "", re.I):
        return False                          # a refused port is a stopped service, not a cut line; a down endpoint
                                              # was already waited for by the gateway
    return bool(re.search(r"HTTP 0|connection (?:problem|reset|aborted|error|lost)|timed out|urlopen error|"
                          r"Name or service not known|nodename nor servname|getaddrinfo|Network is unreachable|"
                          r"No route to host|Temporary failure in name resolution|EOF occurred|Broken pipe|"
                          r"RemoteDisconnected|IncompleteRead|stream ended", msg or "", re.I))


def _reply_chars(r) -> int:
    """Characters in a reply's text, reasoning and tool-call arguments (the estimate when no usage came back)."""
    try:
        m = r["choices"][0]["message"]
        n = len(m.get("content") or "") + len(m.get("reasoning_content") or "")
        return n + sum(len((c.get("function") or {}).get("arguments") or "") for c in m.get("tool_calls") or [])
    except (KeyError, IndexError, TypeError, AttributeError):
        return 0


def _request_chars(messages) -> int:
    try:
        return len(json.dumps(messages))
    except (TypeError, ValueError):
        return 0


def _tell_retry(text: str) -> None:
    import sys
    print(f"[meshpool] {text}", file=sys.stderr, flush=True)


_PROBE_GUARD = threading.Lock()
_PROBE_LOCKS: dict = {}          # (endpoint, model) -> lock held by the first, probing call
_PROVEN: set = set()             # keys that have had one successful reply: no lock needed any more


def _reset_probe() -> None:
    with _PROBE_GUARD:
        _PROBE_LOCKS.clear()
        _PROVEN.clear()


class LiveClient:
    notify = None                            # optional callable(text): told once after the first failure that a retry follows

    def __init__(self, phase: str = "phase_2_build"):
        self.phase = phase
        try:
            from eval.ledger import Ledger          # benchmark runs: budget ledger + accounting
            self.ledger = Ledger(phase)
        except ImportError:                         # installed on its own: plain transport
            from meshpool_harness.core.wire import SimpleLedger
            self.ledger = SimpleLedger(phase)

    def chat(self, *, model, messages, **kw):
        """S-03: until an (endpoint, model) has had one successful reply, only one call at a time runs it, so a refused
        parameter is learned by that one probe (then dropped by every waiter) instead of 400-ing once per parallel thread."""
        from meshpool_harness.core import modelcaps as MC
        key = MC.endpoint_key(getattr(self.ledger, "base_url", None), model)
        if key in _PROVEN:
            return self._chat_send(model=model, messages=messages, **kw)
        with _PROBE_GUARD:
            lock = _PROBE_LOCKS.setdefault(key, threading.RLock())
        with lock:                                        # held for the whole send/learn/resend loop; freed on any exit
            r = self._chat_send(model=model, messages=messages, **kw)   # re-reads MC.refused() itself, after the lock
            _PROVEN.add(key)
            return r

    def _chat_send(self, *, model, messages, role="worker", **kw):
        """_send, with the call in the engine job's pulse and trace (heartbeat.py; nothing outside a job)."""
        from meshpool_harness import heartbeat as HB
        cid = HB.call_start(role, model)
        if not cid:
            return self._send_whole(model=model, messages=messages, role=role, **kw)
        try:
            r = self._send_whole(model=model, messages=messages, role=role, **kw)
        except BaseException as e:
            HB.call_end(cid, error=e)
            raise
        HB.call_end(cid, usage=(r or {}).get("usage") if isinstance(r, dict) else None)
        return r

    CONTINUES = 2                            # a reply cut at the output limit is continued this many times at most
    CONTINUE_NOTE = ("[meshpool] Your reply was cut off at the output limit. Continue exactly where it stopped, "
                     "without repeating anything.")

    def _send_whole(self, *, model, messages, max_tokens=8192, **kw):
        """_send, and a reply that stopped at the output limit (finish_reason "length", stop_reason "max_tokens") is
        continued: the model is asked to go on from where it stopped, at most CONTINUES times, and the parts are joined
        into one reply. 0.0.36: long replies were cut at 8,192 tokens. A caller that asked for a small reply on purpose
        (a label, a route, under 1,000 tokens) gets it as it came."""
        r = self._send(model=model, messages=messages, max_tokens=max_tokens, **kw)
        if not max_tokens or int(max_tokens) < 1000:
            return r
        parts, n, last = [], 0, r
        while n < self.CONTINUES and _cut_text(last):
            n += 1
            parts.append(last["choices"][0]["message"]["content"])      # only what this part added
            more = list(messages) + [{"role": "assistant", "content": "".join(parts)},
                                     {"role": "user", "content": self.CONTINUE_NOTE}]
            last = self._send(model=model, messages=more, max_tokens=max_tokens, **kw)
            r = _joined(parts, r, last)
        return r

    def _send(self, *, model, messages, tools=None, task_id="", job_id="", role="worker", profile="deepseek",
              max_tokens=8192, temperature=None, extra=None, attempts: int | None = None):
        allow = [m.strip() for m in os.environ.get("MH_MODEL_ALLOW", "").split(",") if m.strip()]
        if allow and model not in allow:                 # a cost cap: only these models may be called; a fallback
            raise RuntimeError(f"model {model} not allowed (MH_MODEL_ALLOW={','.join(allow)})")   # chain moves on
        from meshpool_harness.profiles import apply, for_model
        prof = for_model(model, os.environ.get("MH_PROFILE"))
        if max_tokens == 8192:        # the default asked for no size: a model that writes more (Claude: 32,000) is not cut at 8,192
            max_tokens = max(8192, output_limit(model, prof))
        if prof["family"] != "deepseek":
            _b = {"max_tokens": max_tokens} if max_tokens else {}
            if temperature is not None:
                _b["temperature"] = temperature
            messages, b = apply(prof, messages, _b, role if role in ("planner", "verifier") else "worker")
            temperature = b.get("temperature")
            profile = prof["family"]
            _mct = b.get("max_completion_tokens")             # profile limits.param: models that reject max_tokens
        else:
            _mct = None
        ex = dict(extra or {})
        if _mct:
            ex["max_completion_tokens"] = _mct
        if tools:
            ex["tools"] = tools
            ex.setdefault("tool_choice", "auto")
        import time
        from meshpool_harness.core import context as CTX
        base_url = getattr(self.ledger, "base_url", None)
        win = CTX.window(model, base_url, getattr(self.ledger, "api_key", "") or "")
        CTX.tell_once(model, win, self.notify or _tell_retry)
        from meshpool_harness.core import modelcaps as MC, models as MD
        if MC.is_missing(base_url, model):               # learned from an earlier 404: do not call (nothing is billed)
            raise RuntimeError(f"meshpool HTTP 404: model {model} is not deployed on this endpoint (remembered; not called)")
        gone, mct = MC.refused(base_url, model), False   # fields this endpoint refused for this model before
        if "temperature" in gone:
            temperature = None
        mct = "max_tokens" in gone
        for k in gone:
            ex.pop(k, None)
        tried: set = set()
        tighten, shrinks = 1.0, 0
        adapted: set = set()                     # refusals already answered by changing the request (once each)
        max_tokens, temperature = self._apply_learned(model, ex, max_tokens, temperature)   # right the first time
        last = None
        side = (getattr(self, "phase", "phase_2_build") not in MAIN_PHASES) or role in ("router", "keepwarm")
        offline_budget = OFFLINE_BUDGET_S
        engine_wait = 0.0
        if side and os.environ.get("MH_ENGINE_JOB") == "1" and role not in ("router", "keepwarm"):
            # Inside an engine job every call is part of the file being built: the deck's storyline gave up on its first
            # 429 or 502 (a 15 s side budget), and the whole deck failed. Wait like a main call, within a budget that
            # leaves the job's own time limit room (MH_ENGINE_CALL_WAIT_S, 300 s).
            try:
                engine_wait = max(0.0, float(os.environ.get("MH_ENGINE_CALL_WAIT_S", "300")))
            except ValueError:
                engine_wait = 300.0
            if engine_wait > 0:
                side = False
                offline_budget = min(OFFLINE_BUDGET_S, engine_wait)
        t_start, told = time.time(), False
        # The attempts (3 for a side call, 25 otherwise) are for failures that are not rate limits (sporadic 502s,
        # rejected requests). A 429 never uses one up: it is bounded by the per-call wait budget, so a long but
        # in-budget wait cannot end the loop early, and an endless 429 stream ends when the budget is spent.
        try:
            rl_budget = max(0.0, float(os.environ.get("MH_RATE_LIMIT_WAIT_S", "1800")))
        except ValueError:
            rl_budget = 1800.0
        if engine_wait:
            rl_budget = min(rl_budget, engine_wait)
        waited, attempt, stripped_reasoning = 0.0, 0, False
        conn_n, t_down, said_down = 0, None, False         # connection losses in a row, since when, told the user yet
        silent_n = 0                                       # calls that got no answer at all (HTTP 0, a timeout)
        while attempt < (attempts or (3 if side else 25)):
            try:
                send, sent_tools, out_tok = CTX.fit(messages, ex.get("tools"), win, max_tokens, tighten)
                ex2 = dict(ex, tools=sent_tools) if sent_tools is not None and "tools" in ex else ex
                if mct:                                       # a model that refuses max_tokens takes the newer name
                    ex2 = dict(ex2, max_completion_tokens=out_tok)
                req_chars = _request_chars(send)
                ubase = getattr(self.ledger, "base_url", "") or ""
                res = usage.reserve(model, request_chars=req_chars, max_tokens=out_tok, base=ubase)   # may raise
                if os.environ.get("MH_DEBUG_MAXTOK"):          # which output limit really went out (bench diagnosis)
                    print(f"[maxtok] client {model} asked={max_tokens} sent={out_tok} role={role}", file=sys.stderr, flush=True)
                from meshpool_harness.core.wire import SimpleLedger
                sk = {"side": side} if isinstance(self.ledger, SimpleLedger) else {}   # side: no waiting out an outage
                try:
                    r = self.ledger.chat(model=model, messages=send, profile=profile, task_id=task_id,
                                         role=role, job_id=job_id, max_tokens=out_tok, temperature=temperature,
                                         extra=ex2, retries=0, **sk)
                except BaseException:
                    res.close()
                    raise
                usage.record(model, r.get("usage"), base=ubase, reservation=res, request_chars=req_chars,
                             reply_chars=_reply_chars(r), served=str(r.get("model") or ""),
                             source=os.environ.get("MH_USAGE_SOURCE")
                             or ("engine" if self.phase in MAIN_PHASES else "helper:" + self.phase))
                self._n429 = 0                                    # a success resets the 429 backoff
                if said_down:                                     # the connection came back: the call went through
                    (self.notify or _tell_retry)("Connection is back. Resuming where it stopped.")
                self._check_silent_cut(model, send, sent_tools, r, win)
                _log_event(task_id, role, model, r)
                if os.environ.get("MH_LLM_TRACE"):            # every prompt and reply, for tracing a run (local file)
                    from meshpool_harness.core import llm_trace
                    llm_trace.record(task_id=task_id, role=role, model=model, messages=send, reply=r,
                                     started=t_start, extra=ex2)
                return r
            except RuntimeError as e:
                last = e
                from meshpool_harness.core import endpoint as EP
                k = getattr(self.ledger, "api_key", "") or getattr(self, "api_key", "") or ""   # (on the ledger)
                msg = EP.redact_key(str(e), k)
                if isinstance(getattr(e, "body", None), (dict, list)):   # the service's structured error (param, code)
                    msg += " " + EP.redact_key(json.dumps(e.body)[:2000], k)
                kind = classify_error(msg)
                if kind == "quota":                                # 402: out of credit; a retry or a wait cannot help
                    raise OutOfCredit(f"{OUT_OF_CREDIT} ({msg[:300]})") from e
                cur = attempt
                conn = kind == "transient" and not side and is_connection_loss(msg)
                if conn and not is_network_down(msg):
                    # 0.0.36 live run: an endpoint that answered nothing (HTTP 0, no first byte) held the turn for
                    # half an hour of retries. The network is up, the endpoint is silent: two more tries, then say so.
                    silent_n += 1
                    if silent_n > TRANSIENT_RETRIES:
                        raise RuntimeError(f"The model did not answer after {silent_n} tries, so this step was "
                                           f"stopped. Send the message again, or pick another model. ({msg[:200]})") from e
                    if not told:
                        told = True
                        from meshpool_harness.core import errtext as ET
                        (self.notify or _tell_retry)(f"The model did not answer ({ET.reason(msg)}). Trying again.")
                    time.sleep(2.0 * 2 ** (silent_n - 1))           # 2 s, then 4 s
                    continue
                if kind != "rate_limit" and not conn:             # a lost connection is bounded by its wait budget
                    attempt += 1
                if kind == "bad_request" and "reasoning_content" in msg and not stripped_reasoning:
                    stripped_reasoning = True                  # the server refuses the field: drop it, retry once
                    for m in messages:
                        if isinstance(m, dict):
                            m.pop("reasoning_content", None)
                    continue
                if kind == "tls":                                  # an untrusted certificate: say how to trust it
                    from meshpool_harness.core import refusals as RF
                    raise RuntimeError("The endpoint's TLS certificate is not trusted. "
                                       + (RF.diagnose(msg) or {}).get("note", "") + " (" + msg[:160] + ")")
                if kind == "context":                              # an output-size error is not a long conversation
                    cfix = self._adapt_refusal(msg, dict(ex, model=model, messages=messages, max_tokens=max_tokens),
                                               model, adapted)
                    if cfix and cfix.get("action") == "max_out":
                        max_tokens = min(max_tokens, int(cfix["max_output"]))
                        if "max_completion_tokens" in ex:
                            ex["max_completion_tokens"] = max_tokens
                        if cfix.get("context_window"):
                            win = CTX.learn(model, int(cfix["context_window"])) if int(cfix["context_window"]) < win else win
                        continue
                if kind == "context":                              # too long: learn the real window, shrink, retry now
                    shrinks += 1
                    said = CTX.parse_limit(msg)
                    if said and said < win:
                        win = CTX.learn(model, said, explicit=True)
                        CTX.tell_once(model, win, self.notify or _tell_retry)
                    tighten *= 0.7
                    if shrinks > 4:
                        raise
                    continue
                if kind == "model_missing":                        # not deployed here: remember it, never retry
                    MC.learn_missing(base_url, model)
                    raise
                if kind == "model_denied":                         # this account may not use it: a retry cannot help
                    raise
                if kind == "vision" and any(isinstance(m.get("content"), list) and any(
                        isinstance(p, dict) and p.get("type") in ("image_url", "input_image", "image") for p in m["content"])
                        for m in messages):
                    MC.learn_no_vision(base_url, model)            # text-only here: image reviews skip it from now on
                    raise
                if kind == "bad_request":                          # the endpoint named what it cannot take: fix, not resend
                    body = dict(ex, model=model, messages=messages, max_tokens=max_tokens)
                    if temperature is not None:
                        body["temperature"] = temperature
                    fix = self._adapt_refusal(msg, body, model, adapted)
                    if fix:
                        if fix.get("action") == "max_out":
                            max_tokens = min(max_tokens, int(fix["max_output"]))
                            if "max_completion_tokens" in ex:
                                ex["max_completion_tokens"] = max_tokens
                        elif fix.get("action") == "max_tokens_param":
                            ex["max_completion_tokens"] = max_tokens
                        elif fix.get("action") == "no_tools":
                            ex.pop("tools", None)
                            ex.pop("tool_choice", None)
                        elif fix.get("action") == "drop_field":
                            for f in fix["fields"]:
                                MC.learn_refused(base_url, model, f)   # persisted per endpoint: the next client never sends it
                                if f == "temperature":
                                    temperature = None
                                else:
                                    ex.pop(f, None)
                        continue
                if "HTTP 400" in msg:                              # a refused field: drop it and resend at once
                    sent = set(ex) | {"max_tokens"} | ({"temperature"} if temperature is not None else set()) | (
                        {"prompt_cache_key", "user"} if os.environ.get("MH_CACHE_KEY") == "1" and task_id else set())
                    f = MD.unsupported_param(msg, sent)
                    if f and f not in tried:
                        tried.add(f)
                        MC.learn_refused(base_url, model, f)
                        ex.pop(f, None)
                        if f == "temperature":
                            temperature = None
                        elif f == "max_tokens":
                            mct = True
                        continue
                if kind in ("bad_request", "vision", "gateway_reject") and cur == 0:
                    from meshpool_harness.core.tools import clean      # invalid request: clean every message once
                    for m in messages:
                        if isinstance(m.get("content"), str):
                            m["content"] = clean(m["content"])
                    continue
                if kind == "gateway_reject" and cur < 4:      # gateway rejects valid requests at random
                    time.sleep(2 * cur)                        # (GATEWAY_ISSUES #10): retry the same request
                    continue
                if (kind == "gateway_reject" and os.environ.get("MH_400_WITHHOLD") == "1"
                        and _withhold_latest_output(messages)):
                    # The rejection is tied to content (e.g. hex or byte strings in a command's output; GATEWAY_ISSUES
                    # #12), so retrying the same request cannot pass. Withhold the newest tool output and tell the
                    # model, instead of crashing the whole run.
                    continue
                if kind == "rate_limit":                    # meshpool team token limit: wait for the window to reset
                    self._n429 = getattr(self, "_n429", 0) + 1
                    left = rl_budget - waited
                    stated = stated_wait(msg)
                    if stated is not None:                      # the server said when the window resets: wait that
                        wait = max(1.0, stated)
                        if wait > left:
                            raise RuntimeError(f"{msg} [rate limit: it resets in {wait:.0f}s, after the {rl_budget:.0f}s "
                                               f"wait budget (MH_RATE_LIMIT_WAIT_S); {left:.0f}s left]") from e
                    else:
                        if left <= 0:
                            raise RuntimeError(f"{msg} [rate limit: the {rl_budget:.0f}s wait budget "
                                               f"(MH_RATE_LIMIT_WAIT_S) is spent]") from e
                        wait = min(left, rate_limit_wait(msg, self._n429, os.environ.get("MH_429_BACKOFF") == "1"))
                    if side and (wait > SIDE_BUDGET_S or time.time() - t_start + wait > SIDE_BUDGET_S):
                        raise
                    waited += wait
                    time.sleep(wait)
                    continue
                if kind != "transient":
                    raise
                if conn:
                    conn_n += 1
                    t_down = t_down or time.time()
                    wait = min(15, 2 ** min(conn_n, 4))         # 2, 4, 8, 15 s: quick to notice the connection is back
                    if time.time() - t_down + wait > offline_budget:
                        raise                                   # still gone after the whole wait: say so
                    if not said_down:
                        said_down = True
                        (self.notify or _tell_retry)(f"Connection lost. Waiting for it to come back (up to "
                                                     f"{max(1, int(offline_budget // 60))} min), then resuming where it stopped.")
                    time.sleep(wait)
                    continue
                wait = min(30, 2 ** (cur + 1))
                # an engine job waits its whole budget out: a 503 that lasts two minutes failed the deck in a live run
                budget = SIDE_BUDGET_S if side else (engine_wait if engine_wait else CONNECT_BUDGET_S)
                if side and cur >= 1 or time.time() - t_start + wait > budget:
                    raise                                       # out of budget: the user sees the real error now
                if not told and not side:
                    told = True
                    from meshpool_harness.core import errtext as ET     # the cause in words, not the raw body
                    (self.notify or _tell_retry)(f"The model did not answer ({ET.reason(msg)}). Retrying for up to "
                                                 f"{int(budget)} s.")
                time.sleep(min(wait, 2.0) if side else wait)
        raise last

    @staticmethod
    def _apply_learned(model, ex: dict, max_tokens, temperature):
        """What this endpoint+model already refused (modelcaps, persisted): applied before the first request."""
        try:
            from meshpool_harness import providers as PV
            from meshpool_harness.core import modelcaps as MC
            c = MC.resolve(PV.key_base(), model)
            if c.source.get("max_output") == "learned" and max_tokens:
                max_tokens = min(int(max_tokens), int(c.max_output))
            for f in c.refused:
                if f == "temperature":
                    temperature = None
                elif f not in ("model", "messages", "max_tokens"):
                    ex.pop(f, None)
            if c.max_tokens_param == "max_completion_tokens" or "max_tokens" in c.refused:
                ex["max_completion_tokens"] = max_tokens
            elif "max_completion_tokens" in ex and max_tokens:
                ex["max_completion_tokens"] = min(int(ex["max_completion_tokens"]), int(max_tokens))
            if c.no_tools:
                ex.pop("tools", None)
                ex.pop("tool_choice", None)
        except Exception as _e:  # noqa: BLE001 - what was learned is an optimisation
            swallowed(_e, "core.client.LiveClient._apply_learned")
        return max_tokens, temperature

    @staticmethod
    def _adapt_refusal(msg: str, body: dict, model: str, adapted: set) -> dict | None:
        """refusals.diagnose for the request-fixable actions, once per field/action in one call; what it shows is
        remembered per endpoint+model (modelcaps.learn). None: nothing to change, fall through to the old handling."""
        from meshpool_harness.core import modelcaps as MC
        from meshpool_harness.core import refusals as RF
        d = RF.diagnose(msg, body)
        if not d or d["action"] not in ("drop_field", "max_tokens_param", "max_out", "no_tools"):
            return None
        if d["action"] == "drop_field":
            d["fields"] = [f for f in d["fields"] if ("drop", f) not in adapted]
            if not d["fields"]:
                return None
            adapted.update(("drop", f) for f in d["fields"])
            d["learn"] = {"refused": list(d["fields"])}
        else:
            if (d["action"],) in adapted:
                return None
            adapted.add((d["action"],))
        try:
            from meshpool_harness import providers as PV
            MC.learn(PV.key_base(), model, **d["learn"])
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "core.client.LiveClient._adapt_refusal")
        return d

    def _check_silent_cut(self, model, sent, tools, resp, win) -> None:
        """Ollama and some local servers cut a too-long prompt without an error (core/context.observe_silent_cut judges
        it: local endpoints only, total prompt tokens, two matching replies, a sane floor)."""
        try:
            from meshpool_harness.core import context as CTX
            CTX.observe_silent_cut(model, CTX.estimate(sent) + CTX.estimate(tools or []), (resp or {}).get("usage") or {},
                                   win, getattr(self.ledger, "base_url", None))
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "core.client.LiveClient._check_silent_cut")

    def spent(self) -> float | None:
        st = getattr(self.ledger, "state", None)          # SimpleLedger (stand-alone install) has no spend state
        return getattr(st, "since_start", None) if st is not None else None


def output_limit(model: str, prof: dict | None = None) -> int:
    """The longest reply to ask a model for: its profile's limit, else its own limit in defaults/model_hints.json
    (max_output), else 8,192."""
    lim = int(((prof or {}).get("limits") or {}).get("max_output_tokens") or 0)
    if lim > 0:
        return lim
    try:
        from meshpool_harness.core import modelcaps as MC
        return int(MC.hint_max_output(model) or 8192)
    except Exception as _e:  # noqa: BLE001 - the plain default
        swallowed(_e, "core.client.output_limit")
        return 8192


def _cut_text(r) -> bool:
    """A text reply that stopped at the output limit (no tool call in it)."""
    try:
        ch = r["choices"][0]
        m = ch.get("message") or {}
        return (str(ch.get("finish_reason") or "") in ("length", "max_tokens") and not m.get("tool_calls")
                and isinstance(m.get("content"), str) and bool(m["content"].strip()))
    except (KeyError, IndexError, TypeError, AttributeError):
        return False


def _on_from(head: str, rest: str) -> str:
    """The text and its continuation. Asked to go on inside a JSON answer, a model often writes the item it was in once more from its
    start: the first, half written, goes. Glued as they came, the two made a plan of six slides unreadable after the fourth."""
    if head.lstrip()[:1] not in ("{", "["):
        return head + rest
    more = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", rest)
    if more[:1] not in ("{", "["):
        return head + rest
    key, at = re.sub(r"\s", "", more)[:32], [i for i, c in enumerate(head) if not c.isspace()]
    k = "".join(head[i] for i in at).rfind(key) if len(key) >= 12 else -1
    return head[:at[k]] + more if k >= 0 else head + rest


def _joined(parts: list, first: dict, nxt: dict) -> dict:
    """The continued reply: the parts so far and the new one as one message, the usage of every part added up."""
    out = dict(nxt)
    try:
        ch = dict(nxt["choices"][0])
        m = dict(ch.get("message") or {})
        m["content"] = _on_from("".join(parts), m.get("content") or "")
        ch["message"] = m
        out["choices"] = [ch] + list(nxt["choices"][1:])
    except (KeyError, IndexError, TypeError):
        return first
    u1, u2 = first.get("usage") or {}, nxt.get("usage") or {}
    if isinstance(u1, dict) and isinstance(u2, dict) and (u1 or u2):
        out["usage"] = {k: (u1.get(k, 0) + u2.get(k, 0)) if isinstance(u1.get(k, 0), (int, float))
                        and isinstance(u2.get(k, 0), (int, float)) else u2.get(k, u1.get(k))
                        for k in set(u1) | set(u2)}
    return out


def _log_event(task_id: str, role: str, model: str, resp: dict) -> None:
    """One JSON line per model call to MH_EVENT_LOG (the web app tails it for live progress)."""
    path = os.environ.get("MH_EVENT_LOG")
    if not path:
        return
    try:
        import time
        msg = ((resp.get("choices") or [{}])[0].get("message") or {})
        calls = []
        for c in msg.get("tool_calls") or []:
            f = c.get("function") or {}
            args = f.get("arguments") or ""
            try:
                a = json.loads(args)
                short = a.get("command") or a.get("path") or a.get("pattern") or a.get("answer") or a.get("name") \
                    or a.get("url") or a.get("action") or args
            except (ValueError, AttributeError):
                short = args
            calls.append({"name": f.get("name", ""), "args": str(short)[:400]})
        u = resp.get("usage") or {}
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0
        ev = {"t": time.time(), "task": task_id, "role": role, "model": model,
              "text": (msg.get("content") or "")[:1200], "tools": calls,
              "in": u.get("prompt_tokens", 0), "cached": cached, "out": u.get("completion_tokens", 0)}
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")
    except Exception as _e:
        swallowed(_e, "core.client._log_event")


class MockClient:
    """Replays a list of assistant messages (OpenAI format). Records every request for assertions."""

    def __init__(self, script: list[dict] | str, usage: dict | list | None = None):
        """usage: the usage dict of every reply, or a list with one per reply (the last one repeats)."""
        if isinstance(script, str):
            script = [json.loads(l) for l in Path(script).read_text(encoding="utf-8").splitlines() if l.strip()]
        self.script = list(script)
        self.requests: list[dict] = []
        self._usage = usage if usage is not None else {"prompt_tokens": 100, "completion_tokens": 20}
        self._n = 0

    def chat(self, *, model, messages, tools=None, **kw):
        req_chars = _request_chars(messages)
        res = usage.reserve(model, request_chars=req_chars, max_tokens=kw.get("max_tokens") or 0)   # may raise
        self.requests.append({"model": model, "messages": json.loads(json.dumps(messages)), "tools": tools, **kw})
        if not self.script:
            res.close()
            raise RuntimeError("MockClient script exhausted")
        msg = self.script.pop(0)
        u = self._usage[min(self._n, len(self._usage) - 1)] if isinstance(self._usage, list) else self._usage
        self._n += 1
        out = {"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
               "usage": u}
        usage.record(model, u, reservation=res, request_chars=req_chars, reply_chars=_reply_chars(out),
                     source=os.environ.get("MH_USAGE_SOURCE") or "engine")
        return out

    def spent(self) -> float:
        return 0.0


def tool_call(name: str, args: dict, cid: str | None = None) -> dict:
    """Helper for writing mock scripts."""
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": cid or f"call_{name}_{abs(hash(json.dumps(args, sort_keys=True))) % 10**8}", "type": "function",
         "function": {"name": name, "arguments": json.dumps(args)}}]}
