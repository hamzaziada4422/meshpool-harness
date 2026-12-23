"""The partner loop: the model works as the brain of the valuation. After a build it reads what the release gate found
and what the build had to ask, decides what to do about each, does it, and builds again, until the gate is clear or
nothing it can do moves it. The gate is computed in Python from the sheet's own formulas, so the model cannot talk its
way to "ready": it can only change inputs, and every input it changes is checked and labelled.

    res, log = run(build, client, company=..., currency=...)    # build(answers) -> build_dcf's result

What the model may do, and the discipline on each:
  research  a fact the statements did not give (the local 10-year yield, the share count, dividends since the year
            end, a bridge line): it writes a web search, meshpool reads the pages, the model returns the number with
            the exact words it came from, and the number is kept only when that quote is in the page and the number is
            in the quote (guidance.verified). The source is the page.
  judge     a judgement the build asked for (the long-run working capital level, why the DCF should stand against the
            sector multiple, whether to accept growth that earns its cost of capital only): an answer inside bounds,
            with the reasoning, labelled in the file as the model's judgement for the user to confirm.
Nothing else: the discount rate, the forecast research and the arithmetic stay with the engine.
"""
from __future__ import annotations

import json
import os
import re
from meshpool_harness.core import reply as RP

FACTS = {   # key -> (unit, what it is, kept when inside this range)
    "local_yield": ("pct", "the latest yield on the 10-year local-currency government bond", (0.0, 0.6)),
    "shares_outstanding_m": ("num", "shares outstanding, in millions, net of treasury shares", (0.001, 1e6)),
    "dividends_since_m": ("num", "dividends paid to the company's shareholders since the last year end, millions", (0, 1e7)),
    "debt_m": ("num", "total borrowings at the last year end, millions", (0, 1e8)),
    "cash_m": ("num", "cash and deposits at the last year end, millions", (0, 1e8)),
    "nci_m": ("num", "non-controlling interests in equity at the last year end, millions", (0, 1e8)),
    "investments_m": ("num", "investments in associates and financial investments at the last year end, millions", (0, 1e8)),
    "leases_m": ("num", "lease liabilities at the last year end, millions", (0, 1e8)),
}
JUDGEMENTS = ("nwc_long_run", "reason_methods", "accept")
MAX_ROUNDS = 4
TEMPERATURE = 0.2

PLAN = """You are the partner running a DCF valuation. The engine built the model and its release gate (computed from
the model's own formulas) gave a status, blocks and points to check, and the build asked questions it could not
answer itself. Decide what to do about each so the model becomes right, not so the gate goes quiet: a wrong answer
that clears the gate is worse than an open question.

You can:
- research a fact: give a web search query that would find it (company name, the exact item, the year). Facts:
  {facts}
- judge: answer a judgement question with a value and one or two sentences of reasoning that a valuation partner
  would sign. Judgement keys: nwc_long_run (a share of revenue, a level the business can reach: compare its own best
  years and its industry), reason_methods (one sentence: why the DCF value stands against the sector multiple, or say
  null if it should not), accept (["ronic"] only if growth that earns below its cost of capital is truly what the
  business will do).
Leave a question for the user when neither fits. Return ONLY JSON:
{{"research": [{{"key": "...", "query": "..."}}], "judgements": {{"key": {{"value": ..., "why": "..."}}}},
  "note": "what you are doing and why, one sentence"}}"""

EXTRACT = """You read web pages for one number. Return ONLY JSON {{"value": number or null, "quote": "the exact words
from the page that state it, copied character for character", "date": "the date the page gives for it, or ''"}}.
The number: {what}, for {company}. Give a rate as a percent number as written (21.3 for 21.3%). Do not compute or
guess; if no page states it, value null."""


def enabled() -> bool:
    from engines.valuation import knobs     # a safe retry turns it off for its own build only
    return knobs.on("MH_VALUATION_AUTOPILOT")


def _ask(client, system: str, user: str, task: str) -> dict | None:
    from .review import _models
    for m in _models():
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                            max_tokens=1500, temperature=TEMPERATURE, task_id=task,
                            extra={"response_format": {"type": "json_object"}})
            d = RP.read(r, {"research": [{"key": RP.TEXT, "query": RP.TEXT}], "judgements": {"*": {"why": RP.TEXT}},
                            "note": RP.TEXT, "quote": RP.TEXT, "date": RP.TEXT})
            if d is not None:
                return d
        except Exception:  # noqa: BLE001 - the next model, then nothing
            continue
    return None


def state_of(res: dict) -> dict:
    """What the partner sees: the gate's verdict and reasons, the questions, and the headline numbers."""
    g = res.get("gate") or {}
    m = g.get("metrics") or {}
    mk = res.get("market") or {}
    return {"status": g.get("status"), "score": g.get("score"),
            "blocks": [b["message"] for b in g.get("block") or []],
            "to_check": [r["message"] for r in g.get("review") or []][:8],
            "questions": [{"key": q["key"], "ask": q["ask"], "used_now": q["used"]} for q in res.get("questions") or []],
            "numbers": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()},
            "value_per_share": mk.get("dcf_per_share"), "market_price": mk.get("price")}


def plan(client, res: dict, company: str, done: dict) -> dict:
    facts = "; ".join(f"{k}: {v[1]}" for k, v in FACTS.items())
    user = json.dumps({"company": company, "model": state_of(res), "already_answered": sorted(done)}, default=str)
    return _ask(client, PLAN.format(facts=facts), user, "dcf_partner_plan") or {}


def research(key: str, query: str, client, company: str, search=None, fetch=None, pages: int = 4,
             place: tuple = ()) -> dict | None:
    """{value, source, quote, date} for a fact, kept only when the quote is in the page and the number in the quote."""
    from .guidance import verified
    if search is None or fetch is None:
        from meshpool_harness import web
        search = search or (lambda q, n=8: web.search(q, n=n))
        fetch = fetch or web.fetch
    unit, what, (lo, hi) = FACTS[key]
    try:
        hits = search(query, n=8) or []
    except Exception:  # noqa: BLE001 - no search: the question stays for the user
        return None
    for h in hits[:pages]:
        url = h.get("url") if isinstance(h, dict) else str(h)
        if not url:
            continue
        try:
            d = fetch(url)
        except Exception:  # noqa: BLE001
            continue
        text = (d.get("text") if isinstance(d, dict) else str(d)) or ""
        if not text.strip():
            continue
        got = _ask(client, EXTRACT.format(what=what, company=company), text[:12000], f"dcf_partner_{key}")
        if not got or got.get("value") is None or not got.get("quote"):
            continue
        try:
            v = float(got["value"])
        except (TypeError, ValueError):
            continue
        if not verified({"value": v, "quote": got["quote"]}, text, pct=False):
            continue
        dte = str(got.get("date") or "")
        if key == "local_yield" and (not dte or re.sub(r"\s+", " ", dte).lower() not in re.sub(r"\s+", " ", text).lower()):
            continue                                 # the date must be the page's own, not the model's
        if not _right_kind(key, got["quote"], url, place, dte, v):
            continue
        val = v / 100 if unit == "pct" and v > 1 else v
        if not lo <= val <= hi:
            continue
        return {"value": val, "source": url, "quote": got["quote"].strip()[:300], "date": str(got.get("date") or "")}
    return None


TENOR = re.compile(r"(?i)\b10[- ]?(y|yr|year|years)\b|ten[- ]year|10 سنوات|عشر سنوات")
SCALE = re.compile(r"(?i)(million|\bmn\b|mln|billion|\bbn\b|thousand|\d\s?m\b)|مليون|مليار|ألف|الف")


def _in_millions(quote: str, v: float) -> bool:
    """The number read, converted by the scale written beside it in the quote, is the value in millions."""
    for m in re.finditer(r"(\d[\d,]*\.?\d*)\s*(thousand|million|mn|mln|m\b|billion|bn|ألف|الف|مليون|مليار)?", quote or "",
                         re.I):
        try:
            n = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        w = (m.group(2) or "").lower()
        mult = 1e-3 if w in ("thousand", "ألف", "الف") else 1e3 if w in ("billion", "bn", "مليار") else 1.0 if w else None
        if mult is not None and abs(n * mult - v) <= max(0.01, abs(v) * 0.01):
            return True
    return False


def _right_kind(key: str, quote: str, url: str, place: tuple = (), date: str = "", v: float | None = None) -> bool:
    """The number is the thing asked for: a blocked site never counts; a yield must be the 10-year one, of this
    country or currency, dated this year; an amount in millions must read as millions once its written scale is
    applied (a per-share dividend, or thousands, is not a total in millions)."""
    from . import registry as _reg
    try:
        if _reg.load().classify(url).status == "blocked":
            return False
    except Exception as _e:  # noqa: BLE001 - no registry: the other checks still stand
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "valuation.partner.registry")
    if key == "local_yield":
        import datetime as _dt
        words = [w.lower() for w in place if w]
        here = (quote or "").lower() + " " + (url or "").lower()
        if words and not any(w in here for w in words):
            return False
        if str(_dt.date.today().year) not in (date + " " + (quote or "")):
            return False
        return bool(TENOR.search(quote or ""))
    if key.endswith("_m"):
        return bool(SCALE.search(quote or "")) and (v is None or _in_millions(quote, v))
    return True


def _judged(key: str, item, res: dict):
    """A judgement answer inside its bounds, or None."""
    if not isinstance(item, dict):
        return None
    v, why = item.get("value"), str(item.get("why") or "").strip()
    if not why:
        return None
    if key == "nwc_long_run":
        now = ((res.get("market") or {}).get("ctx") or {}).get("params")
        cur = getattr(now, "nwc", None)
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        if not 0.0 <= v <= 1.0 or (cur is not None and v > cur + 1e-9) or (cur is not None and v < 0.4 * cur):
            return None                         # a level the business can plausibly reach, from where it is
        return v, why
    if key == "reason_methods":
        return (str(v).strip(), why) if isinstance(v, str) and len(v.strip()) > 20 else None
    if key == "accept":
        return (["ronic"], why) if v == ["ronic"] or v == "ronic" else None
    return None


def run(build, client, company: str = "", answers: dict | None = None, max_rounds: int = MAX_ROUNDS,
        search=None, fetch=None) -> tuple:
    """Build, read the gate, act, build again. Returns (the last build's result, the log of rounds). Stops when the
    gate is ready, when a round adds nothing, when two rounds in a row do not raise the gate's score, or when the job's
    budget (engines/valuation/budget.py: awake seconds and model calls shared with the reviewer and the research) has
    no room for another round. res["partner"]["stopped"] says why in plain words and ["open"] what is still open."""
    from . import budget
    ans = dict(answers or {})
    by_model = dict(ans.get("_by_model") or {})
    res = build(ans)
    log, best, flat = [], (res.get("gate") or {}).get("score") or 0, 0
    stopped = ""
    for rnd in range(1, max_rounds + 1):
        g = res.get("gate") or {}
        if g.get("status") == "ready":
            stopped = "the release gate is clear"
            break
        if client is None:
            stopped = "no model is configured to work the open points"
            break
        j = budget.current()
        why = budget.spent()
        if not why and j is not None and not j.room_for_build():
            why = f"the job's time ({j.seconds:.0f} s) has no room for another full build"
        if why:
            stopped = why
            break
        open_keys = {q["key"] for q in res.get("questions") or []}
        p = plan(client, res, company, {k for k in ans if not k.startswith("_")})
        added = {}
        for it in (p.get("research") or [])[:4]:
            if budget.spent():
                break
            k, q = (it or {}).get("key"), (it or {}).get("query")
            if k in FACTS and k not in ans and isinstance(q, str) and q.strip():
                got = research(k, q, client, company, search, fetch, place=_place(res))
                if got:
                    added[k] = got["value"]
                    by_model[k] = signed(k, got["value"], {"how": "found", "source": got["source"],
                                                           "quote": got["quote"], "date": got["date"]})
                else:
                    budget.note(f"The model looked for {FACTS[k][1]} and found no page that states it: it stays open.")
        for k, item in (p.get("judgements") or {}).items():
            if k in JUDGEMENTS and k not in ans and k in open_keys:      # only what the build asked: never "accept" unasked
                got = _judged(k, item, res)
                if got:
                    added[k] = got[0]
                    by_model[k] = signed(k, got[0], {"how": "judgement", "why": got[1]})
        log.append({"round": rnd, "status": g.get("status"), "score": g.get("score"), "note": p.get("note", ""),
                    "added": {k: by_model[k] for k in added}})
        if not added:
            stopped = budget.spent() or "the model found nothing more it could research or judge"
            break
        if j is not None and not j.room_for_build():
            stopped = f"the job's time ({j.seconds:.0f} s) has no room for another full build"
            break
        ans.update(added)
        ans["_by_model"] = by_model
        res = build(ans)
        sc = (res.get("gate") or {}).get("score") or 0
        flat = flat + 1 if sc <= best else 0
        best = max(best, sc)
        if flat >= 2:
            stopped = "two rounds in a row did not improve the gate"
            break
    else:
        stopped = f"the partner's {max_rounds} rounds were used"
    g = res.get("gate") or {}
    if g.get("status") == "ready":
        stopped = "the release gate is clear"
    res["partner"] = {"rounds": log, "answers": {**{k: v for k, v in ans.items() if not k.startswith("_")},
                                                 "_by_model": by_model},     # resend as is: provenance travels with it
                      "by_model": by_model, "stopped": stopped,
                      "open": list(dict.fromkeys([b.get("message", "") for b in g.get("block") or []]
                                                 + [q.get("ask", "") for q in res.get("questions") or []]))[:8]}
    return res, log


def _place(res: dict) -> tuple:
    """Words a local yield's page must carry: the currency, the country, its code."""
    mk = res.get("market") or {}
    cur = str(mk.get("currency") or "")
    ctx = mk.get("ctx") or {}
    ct = ctx.get("country_ref") or {}
    name = str(ct.get("name") or "")
    code = {"EGP": "eg", "SAR": "sa", "AED": "ae"}.get(cur.upper(), "")
    return tuple(x for x in (cur, name, f"/{code}" if code else "", "egypt" if cur == "EGP" else "") if x)


def _device_key() -> bytes:
    """A random key made once on this device, kept in the app's data folder (never in the repo, the ledger or a log):
    it signs what the model found or judged, so a record sent back with the answers cannot be forged by a client."""
    from meshpool_harness import config as _C
    f = _C.home() / "valuation" / "device.key"
    try:
        k = f.read_bytes()
        if len(k) >= 32:
            return k
    except OSError:
        pass
    k = os.urandom(32)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(k)
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return k


def _canon(v):
    return round(float(v), 6) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def sign(key: str, value, record: dict) -> str:
    import hashlib
    import hmac
    import json
    body = json.dumps([key, _canon(value), {k: v for k, v in (record or {}).items() if k != "sig"}],
                      sort_keys=True, default=str)
    return hmac.new(_device_key(), body.encode("utf-8"), hashlib.sha256).hexdigest()


def signed(key: str, value, record: dict) -> dict:
    return {**record, "sig": sign(key, value, record)}


def verify(key: str, value, record) -> bool:
    import hmac
    return isinstance(record, dict) and isinstance(record.get("sig"), str) and \
        hmac.compare_digest(record["sig"], sign(key, value, record))


def by_whom(key: str, answers: dict) -> str:
    """"Given by the user" only for a figure the user's own words contain; every other input was researched by the agent
    (the office tool records the keys the prompt holds in answers["_user_given"]; a caller that does not is the user's)."""
    ug = (answers or {}).get("_user_given")
    return "Given by the user" if ug is None or key in ug else "Researched by the agent"


def label(key: str, answers: dict) -> str:
    """The source label for an input the user, or the model, answered."""
    bm = (answers or {}).get("_by_model") or {}
    b = bm.get(key)
    if not b:
        src = str((answers or {}).get(key + "_source") or "").strip()
        who = by_whom(key, answers)
        return who + ", sourced: " + src[:300] if len(src) >= 30 else who
    if b.get("how") == "found":
        host = re.sub(r"^https?://(www\.)?", "", str(b.get("source") or "")).split("/")[0]
        return f"Found by the model: {host}" + (f", {b['date']}" if b.get("date") else "")
    return "The model's judgement (confirm it): " + str(b.get("why") or "")[:160]
