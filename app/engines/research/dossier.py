"""The company dossier: research that runs BEFORE a deck or a model is planned.

A model built from the last annual report alone misses what changed since: a hospital group that moved to an
asset-light model in 2025 (sale-and-leaseback, management contracts) has different capex, depreciation, lease costs
and margins from the history in its statements. The dossier finds that first.

    d = build_dossier(brief, facts, client=client, models=["deepseek-v4.1-flash"], out_dir=out)
    facts += d["facts"]                  # sourced facts (F ids), each with its passage and URL
    d["changes"]                         # what changed in the business, with evidence and what it affects
    d["open"]                            # checklist questions research could not answer (shown, never invented)

Steps: (1) identify the company or companies the brief is about (name, ticker, listing, country, investor
relations site, a market data symbol); (2) the question list: an analyst's standard checklist (strategy and business
model changes, latest results and earnings release, guidance, M&A and disposals, financing, capex plan, capital
returns, management and shareholders, regulation and macro, competitors, recent news) plus the questions this brief
raises; (3) answer every question from the web, filings and investor-relations documents with
engines/forge/research.investigate (facts only from passages; every number in a fact appears in its passage);
(4) market data for listings outside the SEC's list; (5) what changed: structural changes that make history a poor
guide, each with its evidence and the model lines and slides it affects. Everything is written to dossier.json and
dossier.md in out_dir.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from meshpool_harness.core import reply as RP


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


CHECKLIST = [
    ("strategy", "What changed in {co}'s strategy or business model in the last 24 months (asset-light shift, "
                 "sale and leaseback, management contracts, divestitures, spin-offs, new segments or markets)?", ""),
    ("results", "What did {co} report in its latest earnings release or quarterly results (revenue, EBITDA, net "
                "income, margins, growth)?", "year"),
    ("annual", "What does {co}'s latest annual report or investor presentation say about segments, capacity and "
               "strategy?", ""),
    ("guidance", "What guidance or outlook has {co}'s management given for the current and next year?", "year"),
    ("deals", "Which acquisitions, disposals, partnerships or asset sales has {co} announced since {y2}?", ""),
    ("financing", "How is {co} financed: debt, refinancing, capital raises, leases and credit ratings since {y2}?", ""),
    ("capex", "What is {co}'s capital expenditure plan and expansion pipeline (new facilities, beds, stores, "
              "capacity)?", ""),
    ("returns", "What is {co}'s dividend and share buyback policy and recent payouts?", ""),
    ("people", "Have there been management changes, major shareholder moves or takeover offers at {co} since "
               "{y2}?", "year"),
    ("macro", "Which regulation, pricing, currency or inflation factors in {country} affect {co} now?", "year"),
    ("peers", "Who are {co}'s main competitors and how does {co} compare on size, growth and margins?", ""),
    ("news", "What are the most important news items about {co} in the last six months?", "month"),
]


def _chat_json(client, models, system, user, task_id, max_tokens=2500, *, shape: dict | None = None, errors: list | None = None) -> dict | None:
    """The first JSON object a model returns, in `shape` (core.reply; None: any object). Each model is asked in JSON mode, then once more as plain text with a
    larger budget: a model that answers JSON mode with an empty or cut-off reply left a live Autodesk deck with no
    company identified, so no filings, no share price and no researched fact at all (deck bench, Dec 2026).
    errors: what went wrong with each try is appended here (the caller reports it; a deck build's guard has already
    waited out an outage), so a failure is never only in the debug log."""
    for m in models or []:
        for extra, budget in (({"response_format": {"type": "json_object"}}, max_tokens), (None, max_tokens * 2)):
            try:
                r = client.chat(model=m, messages=[{"role": "system", "content": system},
                                                   {"role": "user", "content": user}],
                                max_tokens=budget, temperature=0.1, task_id=task_id, **({"extra": extra} if extra else {}))
                got = RP.read(r, RP.ANY if shape is None else shape)
                if got is not None:
                    return got
            except Exception as e:  # noqa: BLE001 - plain text next, then the next model, then nothing
                swallowed(e, f"engines.research.dossier._chat_json[{m}]")
                if errors is not None:
                    errors.append(f"{type(e).__name__}: {str(e)[:120]}")
    if errors is not None and not errors:
        errors.append("no model returned JSON")
    return None


IDENTITY = {"companies": [RP.item("name", "short", "ticker", "exchange", "country", "market_symbol", "ir_site")],
            "decision": RP.TEXT, "market": RP.item("name", "geography"), "questions": [RP.TEXT]}
CHANGED = {"changes": [{"change": RP.TEXT, "when": RP.TEXT, "evidence": [RP.TEXT], "affects": [RP.TEXT],
                        "so_what": RP.TEXT}]}

IDENTIFY = """You read a brief for a consulting deck or a financial model and say which companies it is about and
what the research must find before anyone plans the work. Return ONLY JSON:
{"companies": [{"name": "full legal or common name", "short": "the name as people search for it",
  "ticker": "exchange ticker or empty", "exchange": "e.g. NASDAQ, EGX, LSE, or private", "country": str,
  "market_symbol": "Yahoo Finance symbol for a listed company (e.g. COST, CLHO.CA, VOD.L) or empty",
  "ir_site": "investor relations domain if you know it, else empty"}],
 "decision": "the decision the work serves, one line",
 "market": {"name": "the market the brief sizes or studies, a few words (e.g. SME lending), or empty",
            "geography": "its country or region, or empty"},
 "questions": ["up to 6 research questions this specific brief raises that a standard company checklist would
 not cover"]}
Only companies the brief is about (the subject, a target, the main peer named). Never invent a ticker: leave it
empty if unsure."""


_SUFFIX = re.compile(r"(?i)\b(?:inc|incorporated|corp|corporation|co|company|ltd|limited|plc|holdings?|group|n\.?v|s\.?a|ag|"
                     r"se|the|class [a-c]|/[a-z]{2}/?)\b\.?")
_COMMON = set("""deck slide slides board update strategy should launch market markets plan review company companies
analyst analysts training model investment committee growth revenue product products price prices pricing target
general global first united american national international capital financial health care energy data cloud
service services group partners trust bank pool block target gap visa match square shift ally best
charging electric europe european power water solar wind fast public private corridor wedge focused focus pure core
peak edge rise""".split())


def sec_guess(brief: str, rows: list[dict] | None = None, top: int = 1500) -> list[dict]:
    """The listed US company a brief names, found without a model: a word of the request that is the whole name of
    one of the SEC's largest filers ("deck on autodesk for our IC" -> AUTODESK, INC., ADSK). Used only when the
    model identified no company: a live run that identified none researched nothing and the deck invented its numbers.
    company_tickers.json is ordered by size, so only the first `top` filers count (a common word is not a small cap)."""
    request = (brief or "").split("\n--- ", 1)[0]
    mark = "[[the user's own words]]"
    if mark in request:   # the user's words only: the agent's brief is prose ("a large pool" matched POOL CORP and
        request = request.split(mark, 1)[1].split("[[end of the user's own words]]", 1)[0]  # the deck researched it)
    request = request[:2000]
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z&.-]{3,}", request) if w.lower() not in _COMMON]
    if not words:
        return []
    if rows is None:
        try:
            from engines.sheets import spreading as SP
            tick = json.loads(SP._get(SP.TICKERS, SP.default_user_agent(), timeout=15))
            rows = list(tick.values()) if isinstance(tick, dict) else list(tick)
        except Exception as e:  # noqa: BLE001 - no SEC list, no guess
            swallowed(e, "engines.research.dossier.sec_guess")
            return []
    names: dict[str, dict] = {}
    for r in rows[:top]:
        core = re.sub(r"[\s,.]+", " ", _SUFFIX.sub(" ", str(r.get("title") or ""))).strip().lower()
        if core and " " not in core:
            names.setdefault(core, r)
    out = []
    for w in dict.fromkeys(w.lower().strip(".-") for w in words):
        r = names.get(w)
        if r and r.get("ticker"):
            out.append({"name": str(r.get("title")), "short": w.capitalize() if w.islower() else w,
                        "ticker": str(r["ticker"]).upper(), "exchange": "US-listed (SEC filer)", "country": "US",
                        "market_symbol": str(r["ticker"]).upper(), "ir_site": "", "guessed": True})
    return out[:2]


def _live(client) -> bool:
    """A real model client (the SEC list is fetched only for live builds; tests and stubs stay off the network)."""
    try:
        from meshpool_harness.core.client import LiveClient
    except Exception:  # noqa: BLE001
        return False
    return isinstance(client, LiveClient)


def identify(brief: str, client, models, task_id: str = "dossier") -> dict:
    errs: list = []
    got = _chat_json(client, models, IDENTIFY, brief[:12000], f"{task_id}-identify", shape=IDENTITY,
                     errors=errs) or {}
    cos = [c for c in got.get("companies") or [] if isinstance(c, dict) and (c.get("name") or c.get("short"))]
    mk = got.get("market") if isinstance(got.get("market"), dict) else {}
    # a brief about a market (TAM/SAM/SOM for EV charging in Europe) is about no company: no guess. The guess is for
    # a brief that names a listed company the model missed ("deck on autodesk for our IC").
    if not cos and not str(mk.get("name") or "").strip() and os.environ.get("MH_SEC_GUESS", "1") != "0" \
            and _live(client):
        cos = sec_guess(brief)
    out = {"companies": cos[:3], "decision": str(got.get("decision") or ""),
           "market": {"name": str(mk.get("name") or ""), "geography": str(mk.get("geography") or "")},
           "questions": [str(q) for q in got.get("questions") or [] if str(q).strip()][:6]}
    if not got and errs:                       # the model could not be asked: said, not mistaken for "no company"
        out["error"] = errs[-1]
    return out


def questions_for(ident: dict, now: str | None = None, limit: int = 14) -> list[dict]:
    """The checklist for the main company plus the brief's own questions, as investigate() question dicts."""
    year = int((now or time.strftime("%Y"))[:4])
    cos = ident.get("companies") or []
    if not cos:
        return [{"question": q, "why": "the brief", "kind": "brief"} for q in ident.get("questions") or []][:limit]
    main = cos[0]
    co = main.get("short") or main.get("name")
    out = [{"question": t.format(co=co, y2=year - 2, country=main.get("country") or "its markets"),
            "why": "analyst checklist", "kind": k, "recency": rec, "company": co}
           for k, t, rec in CHECKLIST]
    out += [{"question": q, "why": "the brief", "kind": "brief", "company": co} for q in ident.get("questions") or []]
    return out[:limit]


def _queries(q: dict, ident: dict) -> list[str]:
    """Search queries a person would type: the company name in quotes, the topic words, the year; the IR site and
    filetype:pdf for reports."""
    co = q.get("company") or ""
    main = (ident.get("companies") or [{}])[0]
    name = f'"{co}"' if co else ""
    year = time.strftime("%Y")
    topic = {
        "strategy": ["asset-light strategy", "sale and leaseback", "business model change"],
        "results": [f"results {year} revenue EBITDA", "earnings release"],
        "annual": ["annual report pdf", "investor presentation"],
        "guidance": ["guidance outlook", "management expects"],
        "deals": ["acquisition", "disposal sale stake"],
        "financing": ["loan refinancing debt", "bond rating"],
        "capex": ["capex expansion new hospital beds" if "hospital" in (co or "").lower() else "capex expansion plan"],
        "returns": ["dividend", "share buyback"],
        "people": ["CEO appointed", "stake acquisition offer"],
        "macro": [f"{main.get('country') or ''} regulation prices inflation".strip()],
        "peers": ["competitors market share"],
        "news": ["news"],
    }.get(q.get("kind"), [])
    out = [f"{name} {t}".strip() for t in topic[:2]]
    if q.get("kind") in ("annual", "results") and main.get("ir_site"):
        out.append(f"{name} {topic[0]} site:{main['ir_site']}".strip())
    if q.get("kind") == "sizing":
        return list(q.get("queries") or [])[:3]
    if q.get("kind") == "brief" or not out:
        # the words a person would type, not the question's sentence: "What is the total addressable market for SME
        # lending in Egypt, and how is it defined (...)?" found TAM how-to guides and nothing on Egypt (live run).
        # With no company the queries are left to investigate(), which writes 2-3 short ones per question.
        from engines.forge.research import _keywords
        if not co:
            return []
        out.append(f"{name} {_keywords(q['question'], 6)}".strip())
    return out[:3]


def sizing_questions(brief: str, ident: dict, now: str | None = None) -> list[dict]:
    """A request for a sized market (TAM, SAM and SOM, a market size) gets the questions that size it first, with the
    queries that find the figures: the market's value, the official statistics and the demand or finance gap."""
    from engines.forge import sizing as SZ
    if not SZ.sizing_asked(brief.split("\n--- ", 1)[0]):
        return []
    mk = ident.get("market") if isinstance(ident.get("market"), dict) else {}
    m, g = str(mk.get("name") or "").strip(), str(mk.get("geography") or "").strip()
    if not m:
        m, g = SZ.market_of(brief.split("\n--- ", 1)[0])
    if not m:
        return []
    year = int((now or time.strftime("%Y"))[:4])
    where = f" in {g}" if g else ""
    lend = bool(re.search(r"(?i)\b(lend\w*|loans?|credit|financ\w*|banking)\b", m))
    qs = [{"question": f"How large is the {m} market{where}: its total value in local currency and US dollars, "
                       f"latest year?", "kind": "sizing",
           "queries": [f"{g} {m} market size".strip(), f"{g} {m} total value billion {year - 1}".strip(),
                       f"{g} {m} statistics report".strip()]},
          {"question": f"How many customers or firms does the {m} market{where} serve, and what share is served "
                       "today?", "kind": "sizing",
           "queries": [f"{g} {m} number of customers".strip(), f"{g} {m} share served penetration".strip()]}]
    if lend:
        qs.append({"question": f"What is the outstanding loan book and the finance gap for {m}{where}?",
                   "kind": "sizing",
                   "queries": [f"{g} {m} finance gap IFC".strip(), f"central bank {g} {m} loans outstanding".strip(),
                               f"{g} {m} credit portfolio billion".strip()]})
    else:
        qs.append({"question": f"What is the forecast growth of the {m} market{where}?", "kind": "sizing",
                   "queries": [f"{g} {m} market forecast CAGR".strip(), f"{g} {m} market growth".strip()]})
    for q in qs:
        q["why"] = "the request asks for a sized market"
    return qs


CHANGES = """You are a senior analyst. From the sourced findings below, list the structural changes in the
company's business that make its historical financial statements a poor guide to the future (e.g. an asset-light
shift, a sale and leaseback, a big acquisition or disposal, a new segment, a change in ownership or financing, a
regulatory or currency shock). For each: what changed, when, the fact ids that show it, and which model lines and
slides it affects (revenue mix, margins, capex, depreciation, leases, working capital, debt, tax, share count).
Use ONLY the findings; never infer a change they do not state. Return ONLY JSON:
{"changes": [{"change": str, "when": str, "evidence": ["F12"], "affects": ["capex", "depreciation"],
  "so_what": "one line: how the model or deck must reflect it"}]}"""


DATA_BLOCK = re.compile(r"(?m)^--- .+\.(?:csv|xlsx|xlsm|xls) ---$")    # engine._brief's block for an attached data file


_LISTING = re.compile(r"\((?:Nasdaq|NYSE|NYSE American|LSE|TSX|ASX|EGX|Tadawul|ADX|DFM)\s*:\s*[A-Z0-9.]{1,6}\)", re.I)


_TRADED = re.compile(r"(?i)\bper (?:common )?share\b.{0,40}\bdividend|\bdividend\b.{0,60}\bper (?:common )?share\b|"
                     r"\bquarterly dividend\b|\bearnings per share\b|\bshare price\b|\bmarket cap(?:italisation|italization)?\b")


def listed_namesake(text: str, ident: dict) -> bool:
    """A found page that gives a stock listing for a company the brief names but the identifier found private (no
    ticker) is about another firm with the same name: the real Meridian Bank (Nasdaq: MRBK) of Pennsylvania for the
    Meridian Bank of a sale brief. The fact is dropped rather than put in the deck as the client's."""
    text = text or ""
    listed = _LISTING.search(text)
    traded = _TRADED.search(text)
    for c in ident.get("companies") or []:
        name = (c.get("name") or c.get("short") or "").strip()
        if not name or c.get("ticker") or c.get("market_symbol"):
            continue
        if listed and re.search(r"(?i)\b" + re.escape(name), text):
            return True
        first = (re.findall(r"\w+", name) or [""])[0]      # an Arabic name has no Latin word
        if traded and first and str(c.get("exchange") or "").lower() == "private" and re.search(rf"\b{re.escape(first)}\b", text):
            return True                                   # a dividend per common share is a listed firm's news
        initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", name)).upper()
        for m in re.finditer(r"(?i)\b" + re.escape(name) + r"\s*\((?-i:([A-Z]{2,5}))\)", text):
            if m.group(1) not in (initials, initials[:len(m.group(1))]):   # "(MRBK)" is a ticker, "(MAM)" its initials
                return True
    return False


_US_EXCHANGE = re.compile(r"(?i)\b(?:nyse|nasdaq|amex|otc|cboe|bats|new york stock exchange)\b")


def sec_filer(c: dict) -> bool:
    """A company the identifier places on a US exchange, or in the US with a ticker: the only kind SEC XBRL and a
    US quote can be about. A private firm or one listed elsewhere would be matched to a US namesake by name."""
    exch = str(c.get("exchange") or "")
    if _US_EXCHANGE.search(exch):
        return True
    country = str(c.get("country") or "").strip().lower()
    return country in ("us", "usa", "united states", "united states of america") and bool(
        c.get("ticker") or c.get("market_symbol")) and "private" not in exch.lower()


def _fact_where(f: dict) -> str:
    """A found fact with where it came from: its text, source title and address (the ticker is often only there)."""
    src = f.get("source")
    src = " ".join(str(v) for v in src.values()) if isinstance(src, dict) else str(src or "")
    return " ".join([str(f.get("text") or ""), src, str(f.get("url") or ""), str(f.get("title") or "")])


def build_dossier(brief: str, facts: list[dict], *, client, models: list[str], out_dir: str, rules: dict | None = None,
                  now: str | None = None, search_fn=None, fetch_fn=None, task_id: str = "dossier",
                  max_questions: int | None = None, require_company: bool = False,
                  time_budget_s: float | None = None) -> dict:
    """Research the brief's company before planning. Never raises: a failed step is recorded and skipped.
    require_company: when identify() finds no company, return an empty dossier at once (no web research, nothing written)."""
    from engines.forge import research as RS
    t0 = time.time()
    out = Path(out_dir)
    ident = identify(brief, client, models, task_id)
    if require_company and not ident.get("companies"):     # nothing to research: no questions, no files
        return {"identity": ident, "questions": [], "facts": [], "changes": [], "open": [],
                "seconds": round(time.time() - t0, 1), "failures": []}
    out.mkdir(parents=True, exist_ok=True)
    if not ident.get("companies") and DATA_BLOCK.search(brief):    # a brief about the user's own data file: web
        d = {"identity": ident, "questions": [], "facts": [], "changes": [], "open": [], "failures": [],   # revenue
             "seconds": round(time.time() - t0, 1),                  # figures of unrelated firms ended up as facts
             "skipped": "the brief is about the attached data; no company to research"}
        (out / "dossier.json").write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
        (out / "dossier.md").write_text(to_markdown(d), encoding="utf-8")
        return d
    qs = questions_for(ident, now, int(max_questions or os.environ.get("MH_DOSSIER_QUESTIONS") or 14))
    sz = sizing_questions(brief, ident, now)          # a sized market: its figures first, within the cap
    qs = (sz + qs)[:max(len(sz), int(max_questions or os.environ.get("MH_DOSSIER_QUESTIONS") or 14))]
    for q in qs:
        q["queries"] = _queries(q, ident)
    r = dict(rules or {})
    left_s = float(os.environ.get("MH_DOSSIER_SECONDS") or time_budget_s or 420) - (time.time() - t0)   # the step's time, not
    caps = dict(RS.caps(rules), max_questions=len(qs), time_budget_s=max(20.0, left_s), facts_per_question=3,   # the search's
        max_sources_per_question=4)
    r["review"] = dict((r.get("review") or {}), research=caps)
    # SEC filings and US quotes only for a company listed in the US: "Agility" (Kuwait) was read as Agility Robotics
    # and "ValU" (private, Egypt) as Value Line, and their US filings filled two decks as the subject's figures
    names = [c.get("short") or c.get("name") for c in ident.get("companies") or [] if sec_filer(c)]
    try:
        res = RS.investigate(qs, facts, client=client, models=models, out_dir=str(out), rules=r,
                             task_id=f"{task_id}-research", search_fn=search_fn, fetch_fn=fetch_fn,
                             names=names)
    except Exception as e:  # noqa: BLE001
        res = {"facts": [], "questions": [{"question": q["question"], "status": f"failed: {str(e)[:120]}",
                                           "facts": []} for q in qs],
               "failures": [f"the web research failed ({type(e).__name__}: {str(e)[:120]})"]}
    new = [f for f in res.get("facts") or [] if not listed_namesake(_fact_where(f), ident)]
    have = " ".join(f.get("text", "") for f in facts + new)
    tics = [(c.get("name") or c.get("short"), c["market_symbol"]) for c in ident.get("companies") or []
            if c.get("market_symbol") and f"({c['market_symbol']}) share price" not in have]
    if tics and search_fn is None and os.environ.get("MH_RESEARCH_MARKET", "1") != "0":
        try:
            new += RS.market_facts(tics, RS.next_fact_no(facts + new), rates="Treasury yield" not in have)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "engines.research.dossier.build_dossier")
    found = [f for f in new if f.get("research")]
    changes = []
    if found:
        ch_err: list = []
        got = _chat_json(client, models, CHANGES, "\n".join(f"{f['id']}: {f['text']}" for f in found)[:24000],
                         f"{task_id}-changes", 2500, shape=CHANGED, errors=ch_err) or {}
        if not got and ch_err:
            res.setdefault("failures", []).append(f"the summary of what changed could not be written ({ch_err[-1]})")
        ids = {f["id"] for f in found}
        for c in got.get("changes") or []:
            ev = [e for e in c.get("evidence") or [] if e in ids] if isinstance(c, dict) else []
            if ev and c.get("change"):                # a change with no evidence among the findings is dropped
                changes.append({"change": str(c["change"]), "when": str(c.get("when") or ""), "evidence": ev,
                                "affects": [str(a) for a in c.get("affects") or []],
                                "so_what": str(c.get("so_what") or "")})
    log = res.get("questions") or []
    open_ = [q["question"] for q in log if not q.get("facts")]
    fails = list(res.get("failures") or [])
    if ident.get("error"):
        fails.insert(0, f"the company could not be identified ({ident['error']})")
    d = {"identity": ident, "questions": log, "facts": new, "changes": changes, "open": open_,
         "seconds": round(time.time() - t0, 1), "failures": fails}
    (out / "dossier.json").write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
    (out / "dossier.md").write_text(to_markdown(d), encoding="utf-8")
    return d


def to_markdown(d: dict) -> str:
    cos = ", ".join(c.get("name") or c.get("short") for c in d["identity"].get("companies") or []) or "the brief"
    lines = [f"# Research dossier: {cos}", "", f"Decision: {d['identity'].get('decision') or 'n/a'}", ""]
    if d["changes"]:
        lines += ["## What changed (history is a poor guide here)", ""]
        lines += [f"- **{c['change']}** ({c['when']}; {', '.join(c['evidence'])}). Affects: "
                  f"{', '.join(c['affects']) or 'n/a'}. {c['so_what']}" for c in d["changes"]] + [""]
    lines += ["## Questions and findings", ""]
    byid = {f["id"]: f for f in d["facts"]}
    for q in d["questions"]:
        lines.append(f"### {q['question']}")
        lines += [f"- {fid}: {byid[fid]['text']}" for fid in q.get("facts") or [] if fid in byid] or \
                 [f"- {q.get('status') or 'nothing found'}"]
        lines.append("")
    other = [f for f in d["facts"] if not f.get("question")]
    if other:
        lines += ["## Filed and market figures", ""] + [f"- {f['id']}: {f['text']}" for f in other] + [""]
    if d["open"]:
        lines += ["## Open questions (not answered by any source found)", ""] + [f"- {q}" for q in d["open"]]
    return "\n".join(lines) + "\n"


def brief_block(d: dict) -> str:
    """What the planner must see: the structural changes and the open questions, short."""
    parts = []
    if d.get("changes"):
        parts.append("What changed in the business (from research; plan and model around it, cite the evidence):\n"
                     + "\n".join(f"- {c['change']} ({c['when']}; evidence {', '.join(c['evidence'])}): {c['so_what']}"
                                 for c in d["changes"]))
    if d.get("open"):
        parts.append("Research could not answer (say so where it matters; never fill with an estimate):\n"
                     + "\n".join(f"- {q}" for q in d["open"][:8]))
    return "\n\n".join(parts)
