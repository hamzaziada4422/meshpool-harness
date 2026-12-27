"""The common data-source interface: ask for fundamentals, estimates, prices, comps or transactions and get the answer
from the best connected vendor, labelled with where it came from, or None so the caller uses free sources.

    from meshpool_harness import marketdata
    r = marketdata.fetch("fundamentals", "ADSK")      # Result or None
    r.source        # "Bloomberg Terminal (Desktop API, this computer), retrieved 2026-12-08"

Order: Bloomberg (the user's own desk), then S&P Capital IQ, FactSet, LSEG, Daloopa, Morningstar, PitchBook, each only
for the kinds it answers. A vendor that fails (signed out, no entitlement, offline) is skipped and the reason is kept in
last_errors(), never swallowed into a wrong number. Results are cached in memory for CACHE_SECONDS and never written
to disk: vendor licences do not let Meshpool keep their data.
"""
from __future__ import annotations

import os
import threading
import time

from meshpool_harness.marketdata.base import KINDS, NotSupported, Result, VendorError
from meshpool_harness.marketdata.vendors import PREFERENCE, VENDORS

CACHE_SECONDS = 15 * 60
_LOCK = threading.Lock()
_CACHE: dict = {}
_ERRORS: dict = {}


def swallowed(exc, where):
    try:
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:
        return
    _note(exc, where)


# ---------- which vendors are connected ----------

def _rows() -> dict:
    from meshpool_harness import mcp_apps as CN
    rows = {}
    for r in CN.listing():
        rows[r["id"]] = r
    return rows


def _connector_row(v, rows: dict):
    own = rows.get(v.connector)
    if own and own.get("connected"):
        return own
    for r in rows.values():          # one the user added by address and named after the vendor (LSEG had no card before 0.0.55)
        if r.get("custom") and v.id in r["name"].lower().replace(" ", ""):
            return r
    return own


def connected() -> list:
    """Vendors the user has connected and left on, in the order they are asked."""
    try:
        rows = _rows()
    except Exception as e:  # noqa: BLE001 - never break research because the connector files are unreadable
        swallowed(e, "marketdata.router.connected")
        return []
    out = []
    for vid in PREFERENCE:
        v = VENDORS[vid]
        r = _connector_row(v, rows)
        if r and r.get("connected") and r.get("enabled"):
            out.append(v)
    return out


def status() -> list[dict]:
    """One row per vendor for Settings and diagnostics."""
    try:
        rows = _rows()
    except Exception:  # noqa: BLE001
        rows = {}
    out = []
    for vid in PREFERENCE:
        v = VENDORS[vid]
        r = _connector_row(v, rows)
        out.append({"id": v.id, "name": v.name, "kind": v.kind, "does": list(v.does), "needs": v.needs,
                    "terms": v.terms, "connector": (r or {}).get("id", v.connector),
                    "connected": bool(r and r.get("connected")), "enabled": bool(r and r.get("enabled")),
                    "last_error": _ERRORS.get(v.id, "")})
    return out


def last_errors() -> dict:
    return dict(_ERRORS)


def source_ids() -> list[str]:
    """Valuation registry source ids of the connected vendors (engines/valuation Registry.licensed)."""
    return [v.source for v in connected()]


# ---------- fetching ----------

def label(v, retrieved: str) -> str:
    where = "Desktop API, this computer" if v.kind == "terminal" else "meshpool connector"
    return f"{v.name} ({where}), retrieved {retrieved}"


def _bloomberg(kind: str, ticker: str) -> Result:
    from meshpool_harness.marketdata import bloomberg as B
    d = B.diagnose()
    if not d["ok"]:
        raise VendorError(d["message"])
    rows, note = B.Bloomberg().answer(kind, ticker)
    if not rows:
        raise VendorError(note or "Bloomberg returned no figures.")
    return Result(kind, B.ticker(ticker), "bloomberg", "", rows=rows, text=note)


QUESTIONS = {
    "fundamentals": "{t}: the last five fiscal years of revenue, EBITDA, operating income, net income, free cash flow, "
                    "capital expenditure, cash and total debt, in USD millions, with the fiscal period of each figure.",
    "estimates": "{t}: consensus estimates for the next three fiscal years of revenue, EBITDA and EPS (mean, number of "
                 "analysts, as-of date).",
    "prices": "{t}: latest share price, market capitalisation, enterprise value, shares outstanding and the 52-week "
              "high and low, with the date.",
    "comps": "{t}: the closest listed peers with market cap, EV/EBITDA and P/E on the last twelve months and the next "
             "fiscal year.",
    "transactions": "{t}: precedent M&A transactions in its sector in the last five years with date, target, acquirer, "
                    "deal value and EV/revenue or EV/EBITDA where disclosed.",
}
_KIND_WORDS = {"fundamentals": ("fundamental", "financial", "statement"), "estimates": ("estimate", "consensus"),
               "prices": ("price", "quote", "market"), "comps": ("comp", "peer"),
               "transactions": ("deal", "transaction", "m&a")}


def pick_tool(v, kind: str, tools: list[dict]) -> dict | None:
    """The tool to call: one whose name says the kind, else the vendor's hinted tool names, else a single search tool."""
    names = [(t, t.get("name", "").lower()) for t in tools]
    for words in (_KIND_WORDS[kind], v.hints):
        for w in words:
            for t, n in names:
                if w in n:
                    return t
    return tools[0] if len(tools) == 1 else None


def build_args(kind: str, ticker: str, tool: dict) -> dict:
    """Arguments for a tool whose schema we read at run time: a question for a search tool, else the ticker."""
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    props, req = schema.get("properties") or {}, schema.get("required") or []
    args: dict = {}
    for k in props:
        kl = k.lower()
        if kl in ("query", "question", "prompt", "q", "text", "input"):
            args[k] = QUESTIONS[kind].format(t=ticker)
            break
    else:
        for k in props:
            if k.lower() in ("ticker", "symbol", "identifier", "company", "tickers", "symbols", "id", "name"):
                args[k] = [ticker] if props[k].get("type") == "array" else ticker
                break
    missing = [k for k in req if k not in args]
    if missing or (not args and req):
        raise VendorError(f"The {tool.get('name')} tool needs {', '.join(missing or req)}, which meshpool cannot fill "
                          "from a ticker yet.")
    return args


def _mcp(v, kind: str, ticker: str) -> Result:
    from meshpool_harness import config as C
    from meshpool_harness import mcp_apps as CN
    from meshpool_harness import offline as _OFF
    from meshpool_harness.agent.mcp import Server
    try:
        _OFF.require()
    except Exception as e:  # noqa: BLE001 - the offline guard has its own exception type
        raise VendorError(f"the internet is off ({e})") from e
    rows = _rows()
    r = _connector_row(v, rows)
    spec = CN.spec_for(r["id"]) if r else None
    if not spec:
        raise VendorError(f"{v.name} is not connected.")
    srv = Server("md-" + v.id, spec, C.runs_dir() / "mcp-logs", [os.getcwd()])
    srv.start(45)
    try:
        if srv.status != "connected":
            raise VendorError(f"{v.name} did not connect: {CN._plain(srv.error)}")
        tool = pick_tool(v, kind, srv.tools)
        if not tool:
            raise VendorError(f"{v.name} has no tool meshpool can match to {kind} "
                              f"(it offers: {', '.join(t['name'] for t in srv.tools)[:300]}).")
        text, is_err = srv.call(tool["name"], build_args(kind, ticker, tool))
    finally:
        srv.close()
    if is_err:
        raise VendorError(f"{v.name} said: {CN._plain(text)}")
    if not text.strip():
        raise VendorError(f"{v.name} returned nothing for {ticker}.")
    return Result(kind, ticker.upper(), v.id, "", text=text[:20000])


def fetch(kind: str, ticker: str, vendor: str | None = None, use_cache: bool = True) -> Result | None:
    """The answer from the first connected vendor that has one, or None (use free sources). `vendor` pins one."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    ticker = (ticker or "").strip()
    if not ticker:
        return None
    for v in connected():
        if vendor and v.id != vendor:
            continue
        if kind not in v.does:
            continue
        key = (v.id, kind, ticker.upper())
        with _LOCK:
            hit = _CACHE.get(key)
        if hit and use_cache and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        try:
            res = _bloomberg(kind, ticker) if v.kind == "terminal" else _mcp(v, kind, ticker)
        except NotSupported as e:
            _ERRORS[v.id] = str(e)
            continue
        except Exception as e:  # noqa: BLE001 - a vendor failing must never stop the build; the reason is kept
            _ERRORS[v.id] = str(e)[:300]
            swallowed(e, f"marketdata.router.fetch.{v.id}")
            continue
        _ERRORS.pop(v.id, None)
        res.source = label(v, res.retrieved)
        for d in res.rows:
            d.note = (d.note + "; " if d.note else "") + res.source
        with _LOCK:
            _CACHE[key] = (time.time(), res)
        return res
    return None


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


# ---------- what the agent is told ----------

def guidance() -> str:
    """A paragraph for the research, valuation and deck prompts; empty when nothing is connected."""
    vs = connected()
    if not vs:
        return ""
    names = ", ".join(v.name for v in vs)
    return (f"Licensed data is connected: {names}. For company financials, consensus estimates, prices, trading comps "
            "and deal data, query these first (their tools are in your tool list) and prefer them to free web pages; "
            "use SEC filings and company documents to check them, and the web only for what they do not cover. Cite "
            "each figure as the vendor's name with the retrieval date, e.g. [S&P Capital IQ, 2026-12-08]. Never write "
            "'user provided' for a figure you got from a vendor. If a vendor call fails, say so and fall back to free "
            "sources; do not invent a figure. Vendor data is licensed: keep it to the files the user asked for.")
