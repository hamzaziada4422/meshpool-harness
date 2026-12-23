"""What a deck build did and how long each step took (Dec 2026: a deck took about 45 minutes after the app said
"2 to 5 minutes"). Every stage line the build shows goes in here with its start and duration; build() writes it to
timeline.json next to the deck. The build also has one wall-clock budget: past it no new review, storyboard or
quality round starts, and the deck ships with its open issues listed. Builds run one at a time, so one recorder."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

# MH_DECK_BUDGET_S: seconds after which no new review round starts (default 900 = 15 minutes; 0 = no budget)
DEFAULT_BUDGET_S = 0          # no wall clock: rounds are capped by count, a stuck call by call_cap's hang guard
# MH_DECK_ROUNDS_S: 0.0.37 (owner: "it takes forever"; the Edita deck spent 8 of its 15 minutes on three review and
# tracing rounds after the first full draw at 6.5). Past this many seconds no new review, repair or tracing round
# starts; the round under way finishes and the rest is done by code. It never shortens a model call (call_cap reads
# only the hard budget above). 0 = rounds capped by count alone.
DEFAULT_ROUNDS_S = 360

_T: dict = {}
_LOCK = threading.RLock()


def _awake_clock():
    """A clock that stops while the computer sleeps. time.monotonic already does on a Mac and on Linux, but not on
    Windows, where a laptop closed for an hour came back with the 420 s budget spent and no review round run (0.0.32
    audit, S7). Windows' unbiased interrupt time leaves the sleep out; time.monotonic is the fallback."""
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32                      # type: ignore[attr-defined]
            box = ctypes.c_ulonglong()
            if k32.QueryUnbiasedInterruptTime(ctypes.byref(box)):
                def now() -> float:
                    k32.QueryUnbiasedInterruptTime(ctypes.byref(box))
                    return box.value / 1e7                    # 100 ns units
                return now
        except Exception:  # noqa: BLE001, S110 - an old Windows: the plain clock
            pass
    return time.monotonic


_now = _awake_clock()


def begin(budget_s: float | None = None, spent: float = 0.0) -> None:
    """spent: seconds an earlier run of this build already used (a resumed build goes on with the time it has left,
    it does not get a second full budget)."""
    b = budget_s if budget_s is not None else float(os.environ.get("MH_DECK_BUDGET_S") or DEFAULT_BUDGET_S)
    _T.clear()
    try:
        soft = float(os.environ.get("MH_DECK_ROUNDS_S") if os.environ.get("MH_DECK_ROUNDS_S") is not None
                     else DEFAULT_ROUNDS_S)
    except ValueError:
        soft = float(DEFAULT_ROUNDS_S)
    _T.update(t0=_now() - max(0.0, float(spent or 0.0)), budget=b, soft=soft, steps=[], cut=[], cut_why={}, lost=[],
              spend={"calls": 0, "tokens": 0, "usd": 0.0, "replayed": 0}, orphans=[])


def _kind(text: str) -> str:
    return re.sub(r"\s*\(round \d+\)", "", re.sub(r"\d+", "N", text)).strip()


def mark(text: str) -> None:
    """A new stage starts; the previous one ends."""
    if not _T:
        return
    now = _now()
    if _T["steps"]:
        _T["steps"][-1]["secs"] = round(now - _T["steps"][-1]["_t"], 2)
    _T["steps"].append({"stage": text, "kind": _kind(text), "at": round(now - _T["t0"], 2), "_t": now})


def fallback(what: str, why: str) -> None:
    """A path that did not work and was replaced by another one: always recorded (timeline.json 'fallbacks'), never silent."""
    if _T:                                    # {} before a build begins: nowhere to keep it
        _T.setdefault("fallbacks", []).append({"what": what, "why": str(why)[:300], "at": round(elapsed(), 1) if _T else 0.0})
        _persist()


_NOTE_KEYS = ("cut", "cut_why", "lost", "fallbacks", "timeouts")


def _persist() -> None:
    """What the reply must say (cuts, fallbacks, lost steps, timeouts) is kept with the build's journal, so a build
    resumed after a stop still says what its first run cut or lost."""
    fn = _T.get("persist") if _T else None
    if fn:
        try:
            fn({k: _T.get(k) for k in _NOTE_KEYS})
        except Exception:  # noqa: BLE001, S110 - a full disk costs the resume, not the build
            pass


def restore(notes: dict | None) -> None:
    """The notes an earlier run of this build kept (resume)."""
    if not _T or not isinstance(notes, dict):
        return
    for k in _NOTE_KEYS:
        v = notes.get(k)
        if isinstance(v, list):
            _T.setdefault(k, [])
            _T[k].extend(x for x in v if x not in _T[k])
        elif isinstance(v, dict):
            _T.setdefault(k, {}).update(v)


def cap_fallback(seconds: float | None = None) -> None:
    """The full pipeline that takes over from the fast path gets a hard 3 minutes (MH_DECK_FALLBACK_S) before no new round or stage starts;
    it ships what it has (B8.2: both old builders stalled for 25-28 minutes)."""
    if not _T:
        return
    sec = seconds if seconds is not None else float(os.environ.get("MH_DECK_FALLBACK_S") or 0)
    if sec > 0:
        _T["budget"] = min(_T.get("budget") or 1e12, elapsed() + sec)


def call_cap(default: float = 600.0) -> float:
    """A model call may wait no longer than the time left in the build's budget (never less than 60 s): a call queued behind another
    run on the same gateway slot cannot hold the build for 10 minutes (B8, 9 Dec: 30+ minutes with the fast path 'running')."""
    if not _T or not _T.get("budget"):
        return default
    return max(60.0, min(default, _T["budget"] - elapsed()))


def elapsed() -> float:
    return _now() - _T["t0"] if _T else 0.0


def rounds_over() -> bool:
    """No further round will start (the soft limit has passed): a check that only feeds one is not worth its call."""
    soft = _T.get("soft") or 0
    return bool(soft and elapsed() >= soft)


def over_budget(what: str = "") -> bool:
    """True once the build's time budget or its model-call/cost budget (spend_over) is spent; the loop that asked stops
    and the cut is recorded with its reason, so the reply can say it in one plain line."""
    if not _T:
        return False
    soft = _T.get("soft") or 0
    why = "time" if (_T["budget"] and elapsed() >= _T["budget"]) or (soft and elapsed() >= soft) else \
        "cost" if spend_over() else ""
    if not why:
        return False
    if what and what not in _T["cut"]:
        _T["cut"].append(what)
        _T.setdefault("cut_why", {})[what] = why
        _persist()
    return True


def lost(what: str, why: str = "") -> None:
    """Something the user would care about did not happen (a research step, a slide's repair, a profile that could not
    be read): recorded in timeline.json 'lost' and said in the reply (reply_line), never only in a log."""
    if not _T:
        return
    with _LOCK:
        if not any(x["what"] == what for x in _T.setdefault("lost", [])):
            _T["lost"].append({"what": str(what)[:160], "why": _plain_why(why), "at": round(elapsed(), 1)})
    _persist()


def _plain_why(why) -> str:
    t = re.sub(r"\s+", " ", str(why or "")).strip()
    t = re.sub(r"(?i)\b(?:meshpool )?http \d{3}:?\s*", "", t)
    return t[:160]


def report() -> dict:
    if not _T:
        return {}
    mark("end")
    steps = [{k: v for k, v in s.items() if k != "_t"} for s in _T["steps"][:-1]]
    by: dict[str, dict] = {}
    for s in steps:
        d = by.setdefault(s["kind"], {"count": 0, "secs": 0.0})
        d["count"] += 1
        d["secs"] = round(d["secs"] + s.get("secs", 0), 2)
    sp = dict(_T.get("spend") or {})
    sp["usd"] = round(float(sp.get("usd") or 0.0), 4)
    sp.update(limits=spend_limits(), over=spend_over())
    return {"total_s": round(elapsed(), 2), "budget_s": _T["budget"], "cut": list(_T["cut"]),
            "cut_why": dict(_T.get("cut_why") or {}), "lost": list(_T.get("lost") or []),
            "timeouts": list(_T.get("timeouts", [])), "fallbacks": list(_T.get("fallbacks", [])), "steps": steps,
            "by_kind": by, "spend": sp, "orphans": len(_T.get("orphans") or [])}


# What the reply says about a run that was cut short, fell back or lost a step, from timeline.json: one plain line.
_FALLBACK_WORDS = {"thin deck path": "the quick writer did not produce the deck, so the full pipeline built it ({why})",
                   "code-mode deck writer": "the deck-as-code writer produced no deck, so the slide writers built it",
                   "research gate": "research found fewer sourced figures than the deck needs ({why})",
                   "storyline": "the model did not return a storyline, so the deck follows the outline in your request",
                   "research rescue": "a second research try could not run ({why})",
                   "whole-deck writer": "the one-author deck writer failed, so each slide was written on its own ({why})",
                   "research dossier": None}         # said through lost() when it was not the user's own choice


def reply_line(rep: dict | None) -> str:
    """One plain sentence for the chat when the build cut a round for time or cost, used a fallback, lost a step or
    had calls that did not answer; "" when it ran as planned."""
    rep = rep or {}
    parts: list[str] = []
    cut, why = list(rep.get("cut") or []), dict(rep.get("cut_why") or {})
    by_cost = [c for c in cut if why.get(c) == "cost"]
    by_time = [c for c in cut if c not in by_cost]
    if by_time:
        parts.append(f"to stay within the build's time limit, {_join(by_time)} stopped early")
    if by_cost:
        parts.append(f"to stay within the build's model-call and cost limit, {_join(by_cost)} stopped early")
    for f in rep.get("fallbacks") or []:
        what = str(f.get("what"))
        tpl = _FALLBACK_WORDS.get(what, what + " was replaced by another path ({why})")
        if tpl:
            parts.append(tpl.replace("{why}", _short(f.get("why"))).replace(" ()", ""))
    for x in rep.get("lost") or []:
        parts.append(f"{x.get('what')} did not run" + (f" ({_short(x.get('why'))})" if x.get("why") else ""))
    n_to = len(rep.get("timeouts") or [])
    if n_to:
        parts.append(f"{n_to} model call{'s' if n_to != 1 else ''} did not answer in time and "
                     f"{'were' if n_to != 1 else 'was'} skipped")
    if not parts:
        return ""
    seen, uniq = set(), []
    for p_ in parts:
        if p_ not in seen:
            seen.add(p_)
            uniq.append(p_)
    txt = "; ".join(uniq[:6]) + ("; and more (timeline.json)" if len(uniq) > 6 else "")
    return " Note: " + txt[0].upper() + txt[1:] + "."


def _join(xs: list[str]) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _short(why) -> str:
    t = re.sub(r"\s+", " ", str(why or "")).strip().rstrip(".")
    return t if len(t) <= 90 else t[:87].rsplit(" ", 1)[0] + "..."


def write(out: Path) -> dict:
    rep = report()
    try:
        (Path(out) / "timeline.json").write_text(json.dumps(rep, indent=1))
    except OSError:
        pass
    return rep


# ---- one call policy for every model stage of a deck build (GuardedClient) -------------------------------------
# MH_DECK_CALL_S: seconds one model call may take to answer once it is sent (default 240). Inside an engine job the
# client itself also waits out rate limits and a dropped line for up to MH_ENGINE_CALL_WAIT_S (300 s), so the guard's
# deadline is the two together: it never cuts the client's own backoff short. A call that misses its deadline is
# abandoned (its late answer is ignored) and NOT sent again while it can still answer, so one step is never billed
# twice at once. A model service that is down (5xx, a dropped line, a 429 the client gave up on) is waited out for
# every stage, not just the storyline: 10, 20, 40, then 60 s apart, for MH_DECK_OUTAGE_S (default 300; the old
# MH_STORY_OUTAGE_S is read too) counted from when the outage began, shared by all calls, and never past the build's
# time budget.
DEFAULT_CALL_S = 240
# What a call is for says how long it is worth waiting for (0.0.52: a seven-slide deck took 44 minutes, most of it spent
# waiting for a model that thought for two to four minutes over a check). Every step named here goes on without its
# answer: the deck is planned without the analysis, a slide keeps its last version, a check is left out. The first match
# in the call's task id counts; a step not named keeps the deadline above. MH_DECK_CAPS scales them (2 = twice as long, 0 = off).
CALL_CAPS = ((r"-intent$", 45), (r"-dossier", 60), (r"-(?:answer|deepq|pageq|peers)$", 60),
             (r"-synthesis$", 150), (r"-(?:synthesis\d|consult)$", 75), (r"-story-short$", 120), (r"-story2$", 60),
             (r"-story$", 240), (r"-clarity", 60), (r"-icons$", 30), (r"-reader", 60), (r"-tidy$", 60), (r"-fix\w", 120))
DEFAULT_OUTAGE_S = 300
# The per-build spend budget: past it no new round starts (over_budget) and the reply says so. MH_DECK_MAX_CALLS (300),
# MH_DECK_MAX_TOKENS (0 = no cap) and MH_DECK_MAX_USD (3.0, under the chat's own $5 MH_BUDGET_USD so a build ends its
# rounds cleanly instead of being stopped mid-round by the chat's limit). At 1.5 times a limit no new call is sent.
DEFAULT_MAX_CALLS = 300
DEFAULT_MAX_USD = 0.0               # no USD limit (owner, Dec 2026); MH_DECK_MAX_USD sets one
HARD_FACTOR = 1.5

_wait = time.sleep                    # tests make the outage waits instant


class TimedOut(RuntimeError):
    pass


class BudgetSpent(RuntimeError):
    """The build's model-call or cost budget is spent well past its limit: no further call is sent."""


def _num_env(name: str, default: float) -> float:
    try:
        v = os.environ.get(name)
        return float(v) if v not in (None, "") else float(default)
    except ValueError:
        return float(default)


def spend_limits() -> dict:
    return {"calls": int(_num_env("MH_DECK_MAX_CALLS", DEFAULT_MAX_CALLS)),
            "tokens": int(_num_env("MH_DECK_MAX_TOKENS", 0)), "usd": _num_env("MH_DECK_MAX_USD", DEFAULT_MAX_USD)}


def spend_over(factor: float = 1.0) -> bool:
    """True once the build has used its model-call, token or cost budget (times factor)."""
    if not _T:
        return False
    sp, lim = _T.get("spend") or {}, spend_limits()
    return any(lim[k] > 0 and float(sp.get(k) or 0) >= lim[k] * factor for k in ("calls", "tokens", "usd"))


def spent_calls() -> int:
    return int((_T.get("spend") or {}).get("calls") or 0) if _T else 0


def _count(model: str, resp) -> None:
    if not _T:
        return
    tok, usd = 0, 0.0
    try:
        u = (resp or {}).get("usage") or {}
        tok = int(u.get("prompt_tokens") or u.get("input_tokens") or 0) + int(
            u.get("completion_tokens") or u.get("output_tokens") or 0)
        if u:
            from meshpool_harness.core import usage as _U
            c, _ = _U.cost_of(str(model), _U.normalize(u))
            usd = float(c or 0.0)
    except Exception:  # noqa: BLE001, S110 - an unpriced model counts its calls and tokens only
        pass
    with _LOCK:
        sp = _T.setdefault("spend", {"calls": 0, "tokens": 0, "usd": 0.0, "replayed": 0})
        sp["calls"] = int(sp.get("calls") or 0) + 1
        sp["tokens"] = int(sp.get("tokens") or 0) + tok
        sp["usd"] = float(sp.get("usd") or 0.0) + usd


def purpose_cap(task_id: str) -> float:
    """Seconds the build waits for this call by what it is for, 0 when nothing special is set."""
    k = _num_env("MH_DECK_CAPS", 1.0)
    return next((s * k for rx, s in CALL_CAPS if re.search(rx, task_id or "")), 0.0) if k > 0 else 0.0


def call_deadline(own: float | None = None, call_s: float | None = None) -> float:
    """Seconds the guard waits for one call: the answer time plus the client's own rate-limit and outage wait inside an
    engine job, and never more than the time left in the build's budget (call_cap, at least 60 s). 0 = no deadline."""
    if own is not None:
        return float(own)
    base = call_s if call_s is not None else _num_env("MH_DECK_CALL_S", DEFAULT_CALL_S)
    if not base:
        return 0.0
    wait = _num_env("MH_ENGINE_CALL_WAIT_S", 300) if os.environ.get("MH_ENGINE_JOB") == "1" else 0.0
    total = float(base) + max(0.0, wait)
    if _T and _T.get("budget") and float(base) >= 60:
        total = min(total, max(float(base), call_cap(total)))
    return total


def model_down(e: BaseException) -> bool:
    """A failed call worth waiting out: the model service is down, overloaded or unreachable (5xx, a dropped line, a
    429 the client gave up on), not an answer it gave that could not be used. A call this guard abandoned for its
    deadline is not one: that model is slow, not down, and asking again would bill the step twice."""
    if isinstance(e, (TimedOut, BudgetSpent)):
        return False
    if isinstance(e, (ConnectionError, TimeoutError)):
        return True
    try:
        from meshpool_harness.core.client import classify_error
        return classify_error(str(e)) in ("transient", "rate_limit")
    except Exception:  # noqa: BLE001
        return False


def outage_s() -> float:
    v = os.environ.get("MH_DECK_OUTAGE_S") or os.environ.get("MH_STORY_OUTAGE_S")
    try:
        return float(v) if v not in (None, "") else float(DEFAULT_OUTAGE_S)
    except ValueError:
        return float(DEFAULT_OUTAGE_S)


def _down_since() -> float:
    """When the current outage began (shared by every call of the build), started now if none is running."""
    with _LOCK:
        if _T.get("down_since") is None:
            _T["down_since"] = _now()
        return _T["down_since"]


def _up() -> None:
    if _T and _T.get("down_since") is not None:
        with _LOCK:
            _T["down_since"] = None


# ---- the call journal: every answered call is kept, so a resumed build makes no model call it already paid for ------
_RUN_ID = re.compile(r"\s*<run id=\"[0-9a-f]+\"/>")


def bind_journal(get, put) -> None:
    """get(step) -> payload or None (reads only when resuming), put(step, payload): the build's checkpoint."""
    if _T:
        _T["journal"] = (get, put)
        _T["seen"] = {}


def _journal_key(kw: dict) -> str | None:
    if not _T or not _T.get("journal"):
        return None
    import hashlib
    try:
        msgs = [dict(m, content=_RUN_ID.sub("", m["content"]) if isinstance(m.get("content"), str) else m.get("content"))
                for m in kw.get("messages") or []]
        raw = json.dumps([kw.get("model"), msgs, kw.get("max_tokens"), bool(kw.get("tools"))], sort_keys=True,
                         default=str)
    except Exception:  # noqa: BLE001 - an unusual request is simply not journalled
        return None
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    with _LOCK:                                  # the k-th identical request is its own step: a retry after a bad
        seen = _T.setdefault("seen", {})         # answer is not answered by the same bad answer when resumed
        seen[h] = seen.get(h, 0) + 1
        return f"call:{h}:{seen[h]}"


def _keepable(r) -> dict | None:
    try:
        ch = [{"message": {k: v for k, v in (c.get("message") or {}).items() if k in ("role", "content", "tool_calls")},
               "finish_reason": c.get("finish_reason")} for c in (r or {}).get("choices") or []]
        if not ch:
            return None
        return {"choices": ch, "usage": (r or {}).get("usage") or {}, "model": (r or {}).get("model")}
    except Exception:  # noqa: BLE001
        return None


# A model that thinks before it answers spent nine tenths of a build's waiting time thinking: 9,000 to 21,000 hidden tokens
# for a slide of 1,000 (live decks, 22 and 23 Dec 2026), and the model service takes no switch that turns it down. Asked in
# words, the same slide came back in 14 s instead of 58 and a rewrite in 10 s instead of 94, as good on the page: the
# checks after each step find what a second look would have. MH_DECK_BRISK=0 leaves the words out.
_BRISK = ("\n\nWork fast. Think in at most {n} words: settle the point, the figures and the form, then write the answer straight "
          "away. Never draft the answer in your thinking, never go through the rules one by one, never check it a second time: "
          "the program checks it after you.")


def brisk(kw: dict) -> dict:
    """The call with the words that keep its thinking short, at the end of its last message. A Claude model has its own
    setting for this (build._planning_extra) and is asked as before."""
    msgs = kw.get("messages")
    if (os.environ.get("MH_DECK_BRISK", "1") == "0" or not isinstance(msgs, list) or not msgs or not isinstance(msgs[-1], dict)
            or msgs[-1].get("role") != "user" or str(kw.get("model")).lower().startswith(("claude", "anthropic"))):
        return kw
    words = _BRISK.format(n=250 if re.search(r"-(?:story|synthesis|code)", str(kw.get("task_id") or "")) else 120)
    said = msgs[-1].get("content")
    if isinstance(said, str):
        said += words
    elif isinstance(said, list):
        said = said + [{"type": "text", "text": words.strip()}]
    else:
        return kw
    return dict(kw, messages=msgs[:-1] + [dict(msgs[-1], content=said)])


class GuardedClient:
    """The build's client under one policy for every model stage: a deadline consistent with the client's own backoff,
    no duplicate call while an abandoned one can still answer, outages waited out (shared window), the per-build
    spend budget, and the call journal for resumed builds. Errors are RuntimeErrors (TimedOut, BudgetSpent), so every
    caller's existing failure handling applies. Other attributes pass straight through."""

    def __init__(self, inner, call_s: float | None = None):
        if type(inner) is GuardedClient:                   # never two guards (two deadlines, two journal entries)
            call_s, inner = call_s if call_s is not None else inner._call_s, inner._inner
        self._inner = inner
        self._call_s = call_s

    def __getattr__(self, name):
        return getattr(self._inner, name)

    @property
    def __class__(self):                      # isinstance(client, LiveClient) must see through the deadline wrapper: it did
        return self._inner.__class__          # not, so research, synthesis and the dossier were silently off in every live build

    def chat(self, **kw):
        own = kw.pop("_call_s", None)                      # a call that is known to be long (the whole deck as code)
        key = _journal_key(kw)
        if key:
            got = _T["journal"][0](key)
            if isinstance(got, dict) and got.get("choices"):
                with _LOCK:
                    _T["spend"]["replayed"] = int(_T["spend"].get("replayed") or 0) + 1
                return got
        if _T and spend_over(HARD_FACTOR):
            raise BudgetSpent("the build's model-call and cost budget is spent (MH_DECK_MAX_CALLS, MH_DECK_MAX_TOKENS, "
                              "MH_DECK_MAX_USD); no further call was sent")
        kw, n = brisk(kw), 0                               # after the journal key: a resumed build finds its calls
        while True:
            try:
                r = self._once(kw, own)
            except Exception as e:  # noqa: BLE001 - only an outage is waited out; anything else goes up as it was
                if not model_down(e) or not _T:
                    raise
                start = _down_since()
                n += 1
                pause = min(60.0, 10.0 * 2 ** min(n - 1, 8))
                left_budget = (_T["budget"] - elapsed()) if _T.get("budget") else 1e12
                if _now() - start + pause > outage_s() or pause > left_budget:
                    raise
                (_T.get("stage") or mark)(f"the model service is not answering; trying again in {int(pause)} s")
                _wait(pause)
                continue
            _up()
            _count(kw.get("model"), r)
            if key:
                keep = _keepable(r)
                if keep is not None:
                    try:
                        _T["journal"][1](key, keep)
                    except Exception:  # noqa: BLE001, S110 - a full disk costs the resume, not the build
                        pass
            return r

    def _once(self, kw: dict, own):
        import contextvars
        limit = call_deadline(own, self._call_s)
        cap = purpose_cap(str(kw.get("task_id") or "")) if own is None else 0.0
        limit = min(limit, cap) if cap and limit else limit or cap
        if not limit:
            return self._inner.chat(**kw)
        box: dict = {}
        ctx = contextvars.copy_context()

        def run():
            try:
                box["r"] = ctx.run(self._inner.chat, **kw)
            except BaseException as e:  # noqa: BLE001 - handed back to the caller's thread
                box["e"] = e
        t = threading.Thread(target=run, daemon=True, name="deck-model-call")
        t.start()
        t.join(limit)
        if "r" in box:
            return box["r"]
        if "e" in box:
            raise box["e"]
        # abandoned: the thread may still answer, and that answer is dropped; nothing is sent again for this step
        box["abandoned"] = True
        if _T:
            with _LOCK:
                _T.setdefault("timeouts", []).append({"model": str(kw.get("model")), "task": str(kw.get("task_id") or ""),
                                                      "after_s": round(limit, 1), "at": round(elapsed(), 1)})
                _T.setdefault("orphans", []).append(t)
            _persist()
        raise TimedOut(f"{kw.get('model')} did not answer within {limit:.0f}s; the step was skipped, not sent again "
                       "while the first call could still answer (MH_DECK_CALL_S)")


def orphans_alive() -> int:
    """Abandoned calls still running (their answers will be ignored)."""
    return sum(1 for t in (_T.get("orphans") or []) if t.is_alive()) if _T else 0
