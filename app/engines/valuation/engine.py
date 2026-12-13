"""Assumption research for the DCF tools the desktop agent already has. This is not a separate tool, UI or entry point:
when the agent is asked for a DCF it calls dcf_from_scanned (meshpool_harness/agent/office_mcp_server.py), which calls
engines/sheets/scanned.build_dcf, which calls research_assumptions() below. Other model builders call the same function.

    aset = research_assumptions(fin, company="Oriental Weavers", country="EG", ticker="ORWE.CA", industry="...",
                                given={"terminal_growth": 0.06})
    aset.values()            # what the DCF may use, each value with its source, date and reason
    aset.flagged()           # what a person must look at (shown in the workbook and the tool's reply)
    to_dcf_inputs(aset)      # the dict build_dcf merges under the user's own inputs

Inside, ResearchEngine runs the fetch loop over the source registry (blocklist, freshness and confidence applied to every
figure), user values, the derivers that turn evidence into each assumption (DERIVERS), and the sanity rules. Phase 1
ships no derivers and no fetchers, so every key comes back MISSING and build_dcf keeps its current inputs; nothing is
filled with a placeholder. Phase 2 adds the derivers described in app/docs/dcf/DESIGN.md.

Network: the engine itself never opens a connection. Fetchers do, each through meshpool_harness.offline.require() like
engines/sheets/market.py. With no fetchers it runs fully offline.
"""
from __future__ import annotations

import os

import datetime as _dt
from dataclasses import dataclass, field
from typing import Callable, Protocol, runtime_checkable

from . import registry as _reg
from . import rules as _rules
from .inputs import HistoricalStatements, history_evidence
from .records import Assumption, AssumptionSet, CompanyProfile, Figure, Flag, Severity, Status

# Every assumption the DCF needs: key -> (unit, the registry inputs its evidence comes from, one-line meaning).
ASSUMPTION_KEYS = {          # in the order the derivers run: the discount rate first, then the forecast that uses it
    "risk_free": ("pct", ("risk_free_local", "risk_free_usd", "inflation"), "risk-free rate in the cash-flow currency"),
    "equity_risk_premium": ("pct", ("equity_risk_premium",), "mature market equity risk premium"),
    "country_risk_premium": ("pct", ("country_risk_premium", "sovereign_rating"), "added to the cost of equity"),
    "beta_unlevered": ("ratio", ("beta_unlevered",), "industry unlevered beta, relevered in the DCF"),
    "beta_levered": ("ratio", ("beta_unlevered",), "industry levered beta, used as is for banks and insurers"),
    "cost_of_debt": ("pct", ("cost_of_debt", "risk_free_local", "historical_financials"), "pre-tax marginal cost of debt"),
    "debt_weight": ("pct", ("debt_weight",), "target D / (D + E) at market values"),
    "distress_probability": ("pct", ("default_probability",),
                             "chance the firm fails before its cash flows arrive; 0 when the rating is better than BB"),
    "tax_rate": ("pct", ("tax_rate_statutory", "historical_financials"),
                 "tax on operating profit; the statutory (marginal) rate"),
    "terminal_risk_free": ("pct", ("risk_free_usd", "inflation"),
                           "risk-free rate in perpetuity, on long-run inflation; discounts the terminal value"),
    "terminal_country_risk_premium": ("pct", ("country_risk_premium",),
                                      "country risk premium in perpetuity: today's moves to it by the last forecast "
                                      "year; at most today's"),
    "terminal_growth": ("pct", ("real_gdp_growth", "inflation", "risk_free_local"),
                        "perpetual growth; at most nominal GDP growth and the risk-free rate"),
    "return_on_equity": ("pct", ("historical_financials",),
                         "return on book equity by forecast year, moving toward a sustainable level"),
    "payout_ratio": ("pct", ("historical_financials",),
                     "dividends / net income by forecast year; the stable payout funds terminal growth"),
    "revenue_growth": ("pct", ("historical_financials", "guidance", "consensus", "real_gdp_growth", "inflation"),
                       "revenue growth by forecast year, fading to terminal growth"),
    "ebitda_margin": ("pct", ("historical_financials", "industry_margin", "consensus"),
                      "EBITDA margin by forecast year, moving toward a sustainable level"),
    "da_pct_revenue": ("pct", ("historical_financials", "industry_reinvestment"), "D&A / revenue"),
    "capex_pct_revenue": ("pct", ("historical_financials", "guidance", "industry_reinvestment"),
                          "capex / revenue; at least D&A in the terminal year"),
    "nwc_pct_revenue": ("pct", ("historical_financials", "industry_reinvestment"),
                        "trade working capital as a level % of revenue; the cash flow is the change in the level"),
    "exit_multiple": ("x", ("exit_multiple",), "EV / EBITDA cross-check on the terminal value"),
}

# Which keys each valuation path needs. A bank or insurer is valued on equity (excess return): no capital structure,
# margins or reinvestment rates; a company valued on its operating cash flow needs no ROE or payout path.
FINANCIAL_KEYS = ("risk_free", "equity_risk_premium", "country_risk_premium", "beta_levered", "tax_rate",
                  "terminal_growth", "return_on_equity", "payout_ratio")
PATH_KEYS = {"financial": FINANCIAL_KEYS,
             "fcff": tuple(k for k in ASSUMPTION_KEYS if k not in ("beta_levered", "return_on_equity", "payout_ratio"))}

# The names scanned.build_dcf (INPUT_ASSUMPTIONS) and builder.dcf_block use for the scalar inputs.
DCF_NAMES = {"equity_risk_premium": "equity_risk_premium", "beta_unlevered": "beta_unlevered",
             "cost_of_debt": "cost_of_debt", "debt_weight": "debt_weight", "terminal_growth": "terminal_growth",
             "exit_multiple": "exit_multiple"}


@dataclass(frozen=True)
class FetchRequest:
    input_key: str               # a key of the registry's inputs (risk_free_local, beta_unlevered, ...)
    source_id: str               # which registry source to read
    company: CompanyProfile
    params: dict = field(default_factory=dict)      # e.g. {"tenor": "10Y"}, {"industry": "..."}


@runtime_checkable
class Fetcher(Protocol):
    """Reads one or more registry sources. A fetcher returns Figures whose SourceRef names the registry source, the URL
    actually read and the as-of date the source states. It returns [] when it finds nothing; it never invents."""
    source_ids: tuple

    def fetch(self, req: FetchRequest) -> list: ...


@dataclass
class Context:
    """What a deriver sees: the company, the statements, the evidence gathered so far, and a fetch function that goes
    through the registry (order, blocklist, freshness, confidence)."""
    company: CompanyProfile
    statements: HistoricalStatements | None
    history: dict
    today: _dt.date
    registry: _reg.Registry
    fetch: Callable[[str], list]
    log: list = field(default_factory=list)
    years: int = 5                                  # explicit forecast years
    done: dict = field(default_factory=dict)        # assumptions already set in this run (derivers run in key order)
    overrides: dict = field(default_factory=dict)   # what the user gave
    route: dict = field(default_factory=dict)       # edge-case routing decided before the derivers run


Deriver = Callable[[Context], "Assumption | None"]
DERIVERS: dict = {}               # key -> Deriver; derive.py fills it (see DESIGN.md section 4)
ROUTER: dict = {}                 # {"fn": router(ctx) -> route dict, "yardsticks": fn(ctx) -> Yardsticks}


def register(key: str):
    """Decorator: @register("terminal_growth") def derive(ctx) -> Assumption | None."""
    if key not in ASSUMPTION_KEYS:
        raise KeyError(f"unknown assumption key {key!r}")

    def deco(fn: Deriver) -> Deriver:
        DERIVERS[key] = fn
        return fn
    return deco


class ResearchEngine:
    def __init__(self, fetchers: list | None = None, registry: _reg.Registry | None = None,
                 today: _dt.date | None = None, derivers: dict | None = None, stop_at_first: bool = False,
                 years: int = 5, router=None, yardsticks=None):
        self.registry = registry or _reg.load_for_user()
        self.fetchers = list(fetchers or [])
        self.today = today or _dt.date.today()
        self.derivers = dict(DERIVERS if derivers is None else derivers)
        self.stop_at_first = stop_at_first          # stop after the first source that returns an admitted figure
        self.years = years
        self.router = router if router is not None else ROUTER.get("fn")
        self.yardsticks = yardsticks if yardsticks is not None else (ROUTER.get("yardsticks") or (lambda ctx: None))
        self.rejected: list = []                    # (figure, flags) dropped by the registry, kept for the audit trail
        self.unavailable: list = []                 # (input, source, reason) for sources that could not be read

    # ---- fetching through the registry
    def _fetchers_for(self, source_id: str) -> list:
        return [f for f in self.fetchers if source_id in tuple(f.source_ids)]

    def gather(self, input_key: str, company: CompanyProfile, **params) -> list:
        """Every admitted figure for an input, primary sources first. A source whose fetchers all fail is recorded in
        self.unavailable with the reason (never skipped silently). Blocked figures are dropped (kept in
        self.rejected); stale or weak ones are kept with lowered confidence. Figures that agree across independent
        sources are graded as corroborated."""
        prim, alt = self.registry.order(input_key, company.country)
        got: list = []
        for sid in prim + alt:
            figs = []
            for f in self._fetchers_for(sid):
                try:
                    figs = f.fetch(FetchRequest(input_key, sid, company, params)) or []
                except Exception as e:  # noqa: BLE001 - a failed source is recorded, and the next one is tried
                    self.unavailable.append((input_key, sid, str(e)[:300]))
                    continue
                if figs:
                    break
            for fig in figs:
                adm, flags = self.registry.admit(fig, input_key, self.today, country=company.country)
                if any(fl.severity == Severity.BLOCK for fl in flags):
                    self.rejected.append((fig, flags))
                    continue
                got.append((adm, flags))
            if self.stop_at_first and got:
                break
        out = []
        for i, (fig, flags) in enumerate(got):
            corr = any(self.registry.corroborates(fig, other) for j, (other, _) in enumerate(got) if j != i)
            if corr:
                fig, flags = self.registry.admit(fig, input_key, self.today, corroborated=True, country=company.country)
            out.append(_with_flags(fig, flags))
        return out

    # ---- the run
    def research(self, company: CompanyProfile, statements: HistoricalStatements | None = None,
                 overrides: dict | None = None, yardsticks: _rules.Yardsticks | None = None,
                 why: dict | None = None) -> AssumptionSet:
        """The assumption set for the company. overrides: {key: value} the user gave; they are used as given
        (status USER) and still checked by the rules. A key no deriver can set is MISSING, never filled in."""
        hist = history_evidence(statements) if statements else {}
        ctx = Context(company, statements, hist, self.today, self.registry, lambda k, **p: self.gather(k, company, **p),
                      years=self.years, overrides=dict(overrides or {}))
        aset = AssumptionSet(company=company, created=self.today.isoformat(), registry_version=self.registry.version)
        overrides = dict(overrides or {})
        unknown = set(overrides) - set(ASSUMPTION_KEYS)
        if unknown:
            raise KeyError(f"unknown assumption keys in overrides: {sorted(unknown)}")
        if self.router is not None:                 # edge cases first: the derivers read the route
            aset.route = ctx.route = self.router(ctx) or {}
            for code, msg in aset.route.get("flags") or []:
                aset.flags.append(Flag(code, Severity.REVIEW, msg))
        needed = PATH_KEYS.get((aset.route or {}).get("path", "fcff"), PATH_KEYS["fcff"])
        for key, (unit, _, meaning) in ASSUMPTION_KEYS.items():
            if key not in needed and key not in overrides:
                continue                            # not part of this valuation path
            if key in overrides:
                ctx.done[key] = aset.add(Assumption(key, overrides[key], unit=unit, method="user",
                                                    reason=(why or {}).get(key) or "Given by the user.",
                                                    status=Status.USER))
                continue
            fn = self.derivers.get(key)
            a = None
            if fn is not None:
                a = fn(ctx)
            if a is None:
                a = Assumption(key, None, unit=unit, status=Status.MISSING,
                               reason=f"Not researched yet ({meaning}).")
                a.flags.append(Flag("not_researched", Severity.REVIEW,
                                    f"No value for {key.replace('_', ' ')}: give one or wait for the research to find it.",
                                    key))
            ctx.done[key] = aset.add(a)
        for k, sid, why in self.unavailable:
            aset.unavailable.append([k, sid, why])
        y = yardsticks or self.yardsticks(ctx) or _rules.Yardsticks(history=hist)
        if not y.history:
            y.history = hist
        _rules.check(aset, y)
        aset._yardsticks = y                        # kept for the review loop's re-check
        return aset


def _with_flags(fig: Figure, flags: list) -> Figure:
    """Keep the registry's flags on the figure's note so they travel with it into the evidence list."""
    if not flags:
        return fig
    from dataclasses import replace
    extra = "; ".join(f"[{f.code}] {f.message}" for f in flags)
    return replace(fig, note=(fig.note + " | " if fig.note else "") + extra)


def research_assumptions(fin=None, company: str = "", country: str = "", currency: str = "", ticker: str = "",
                         exchange: str = "", industry: str = "", given: dict | None = None, fetchers: list | None = None,
                         today: _dt.date | None = None, years: int = 5, live: bool | None = None,
                         statements_url: str = "", revenue_mix: dict | None = None) -> AssumptionSet:
    """The one call a model builder makes. fin: the statements as read (scanned.Financials or anything with the same
    years/value/cell attributes), or None. given: values the user stated, by assumption key; they win and are still
    checked. live: read live sources (Treasury, CBE, Damodaran's monthly ERP) through the offline guard; default on,
    off when MH_VALUATION_LIVE=0. Never raises for missing research: a key nothing could set is MISSING with a reason."""
    import os
    from . import fetchers as _F
    st = HistoricalStatements.from_financials(fin) if fin is not None and getattr(fin, "years", None) else None
    if st is not None and statements_url:
        st.url = statements_url
    if not country and (currency or (st.currency if st else "")):     # the country of the reporting currency
        cur = (currency or st.currency).upper()
        country = next((n for n, r in _F.imf()["rows"].items() if r["currency"] == cur and n not in ("germany", "france")),
                       "germany" if cur == "EUR" else "")
    profile = CompanyProfile(company or (st.source if st and st.source else "company"), country=country or "",
                             currency=currency or (st.currency if st else ""), ticker=ticker or "", exchange=exchange or "",
                             industry=industry or "",
                             revenue_mix={str(k): float(v) for k, v in (revenue_mix or {}).items()
                                          if isinstance(v, (int, float)) and v > 0})
    given = dict(given or {})
    why = given.pop("_why", None) or {}                  # the source or reason that came with a given value
    known = {k: v for k, v in given.items() if k in ASSUMPTION_KEYS and v is not None}
    if live is None:
        from engines.valuation import knobs
        live = knobs.on("MH_VALUATION_LIVE")
    fx = fetchers if fetchers is not None else _F.default_fetchers(live=live)
    if live:                       # every live source read at once, within the build's fetch deadline (budget.py)
        _F.warm(fx, profile)
    aset = ResearchEngine(fetchers=fx, today=today, years=years).research(profile, st, overrides=known, why=why)
    _note_fallbacks(aset)
    return aset


def _note_fallbacks(aset: AssumptionSet) -> None:
    """Each source that could not be read, and what stood in for it (a saved snapshot and its date), into the job's
    notes, so the reply says it in plain words; the Assumption research tab lists them too."""
    from . import budget
    seen = set()
    for key, sid, why in aset.unavailable:
        if (key, sid) in seen:
            continue
        seen.add((key, sid))
        a = aset.get({"risk_free_local": "risk_free", "risk_free_usd": "risk_free"}.get(key, key))
        ev = [e for e in (a.evidence if a is not None else []) if e.source.source_id != sid]
        used = ""
        if ev:
            e = ev[0]
            saved = " (a saved copy)" if "saved copy" in (e.note or "") or "snapshot" in (e.note or "").lower() else ""
            used = (f" Used instead: {e.source.publisher or e.source.source_id}{saved}, dated "
                    f"{e.source.as_of or 'undated'}.")
        budget.note(f"{sid.replace('_', ' ')} could not be read for {key.replace('_', ' ')} ({str(why)[:120]})." + used)


def reference_us_rate(live: bool | None = None) -> Figure | None:
    """The 10-year US Treasury yield with its date (live feed, else the saved copy): the yardstick the market check
    builds its local-currency WACC band from."""
    import os
    from . import fetchers as _F
    if live is None:
        from engines.valuation import knobs
        live = knobs.on("MH_VALUATION_LIVE")
    for f in ([_F.TreasuryLive()] if live else []) + [_F.TreasurySnapshot()]:
        try:
            figs = f.fetch(FetchRequest("risk_free_usd", "us_treasury_par_curve", CompanyProfile("reference")))
        except Exception:  # noqa: BLE001 - the saved copy stands in when the live feed cannot be read
            continue
        if figs:
            return figs[0]
    return None


def rate_policy() -> str:
    """"local" (default from 0.0.34): a local-currency model is discounted at the local government yield as published,
    with no country risk premium on top. "damodaran": the yield less the sovereign default spread plus the country
    risk premium on equity, as before 0.0.34."""
    return "damodaran" if os.environ.get("MH_RF_POLICY", "local").strip().lower() == "damodaran" else "local"


def local_yield_basis(aset):
    """(default spread today, default spread in perpetuity) when the risk-free rate is a local government yield less
    the spread and the local policy is on: adding the spread back gives the yield as published. None otherwise (a
    dollar model, a pegged currency, a rate from inflation, the Damodaran policy)."""
    if rate_policy() != "local" or aset is None:
        return None
    rf = aset.get("risk_free")
    if rf is None or getattr(rf, "method", "") != "local_bond_less_default_spread" or len(rf.evidence) < 3:
        return None
    ds = rf.evidence[2].value
    if not isinstance(ds, (int, float)):
        return None
    crp, crp_t = aset.get("country_risk_premium"), aset.get("terminal_country_risk_premium")
    ratio = 1.0
    try:
        if crp is not None and crp_t is not None and crp.value and crp_t.value is not None and crp_t.value < crp.value:
            ratio = max(0.0, float(crp_t.value) / float(crp.value))
    except (TypeError, ValueError):
        ratio = 1.0
    return float(ds), round(float(ds) * ratio, 6)


def to_dcf_inputs(aset: AssumptionSet) -> dict:
    """The scalar inputs scanned.build_dcf(assumptions=...) accepts, from the usable assumptions. The workbook folds
    country risk into its risk-free input (market_check.country_defaults), so the adapter does the same. Per-year
    paths (growth, margin) are not passed yet: the workbook takes one flat rate until phase 2 adds the fading driver
    row and Params is updated with it."""
    v = aset.values()
    out = {DCF_NAMES[k]: v[k] for k in DCF_NAMES if k in v and not isinstance(v[k], list)}
    ly = local_yield_basis(aset)
    if ly is not None and "risk_free" in v:
        # 0.0.34, the owner's policy: the local-currency government yield as published is the risk-free rate, and
        # no country risk premium is added on top (Edita: 24.7% yield less 6.4% default spread plus a 9.7% premium
        # gave 28.1%, counting Egypt's risk twice). In perpetuity the long-run rate plus the default spread left
        # after its fade, never above today's yield.
        ds, ds_t = ly
        out["risk_free"] = round(v["risk_free"] + ds, 6)
        if "terminal_risk_free" in v:
            out["risk_free_terminal"] = round(min(v["terminal_risk_free"] + ds_t, out["risk_free"]), 6)
        return out
    rfa = aset.get("risk_free")
    if rate_policy() == "local" and rfa is not None and getattr(rfa, "method", "") not in (
            "us_treasury_10y", "usd_peg", "inflation_differential"):
        # a local rate that is not built from the dollar (a yield given or researched): it carries the country's risk
        for k in ("risk_free", "terminal_risk_free"):
            if k in v:
                out[DCF_NAMES.get(k, k) if k != "terminal_risk_free" else "risk_free_terminal"] = v[k]
        if "risk_free_terminal" in out and "risk_free" in out:
            out["risk_free_terminal"] = min(out["risk_free_terminal"], out["risk_free"])
        return out
    if "risk_free" in v:
        out["risk_free"] = v["risk_free"] + (v.get("country_risk_premium") or 0.0)
        if "terminal_risk_free" in v:          # inflation steps down here; the premium's own fade is crp_fade below
            out["risk_free_terminal"] = min(v["terminal_risk_free"], v["risk_free"]) + (v.get("country_risk_premium") or 0.0)
    crp, crp_t = v.get("country_risk_premium"), v.get("terminal_country_risk_premium")
    if isinstance(crp, (int, float)) and isinstance(crp_t, (int, float)) and crp_t < crp:
        a = aset.get("terminal_country_risk_premium")
        out["crp_fade"] = round(crp - crp_t, 6)           # on the cost of equity
        out["ds_fade"] = round((crp - crp_t) * float(getattr(a, "_debt_share", 0.0) or 0.0), 6)   # on the cost of debt
    return out
