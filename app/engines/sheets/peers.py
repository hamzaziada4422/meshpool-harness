"""Peer figures for comps, from SEC filings and a labelled market price.

Why this module exists: the first version of peer_data kept a peer only when its filing carried every line the
formula needed, and dropped the rest with no word about why. Measured on 25 large US names, 9 were dropped
(Emerson, Rockwell, Eaton, GE, J&J, Exxon, Chevron, Deere, NextEra), most of them for filing no "operating income"
line. This module keeps the peer whenever its filings let it be built, says how every figure was got, and says in
plain words why a peer could not be built. Rules (research of 4 Dec 2026, 110 company-years backtested):

* Every line is on the same fiscal year end as revenue. A line the company stopped tagging is never read from an
  earlier year; it is derived another way or the peer fails with a reason.
* EBIT: reported operating income; else gross profit less operating expenses; else revenue less total costs (both
  checked against pre-tax income plus interest); else pre-tax income plus net interest, labelled approximate.
* Last twelve months only when every line has the same quarterly report end and that end is within 120 days of the
  company's newest quarterly report; otherwise the fiscal year, labelled.
* Foreign filers (IFRS tags) carry their reporting currency; a price in another currency is never put against it.
* A price is a labelled input, never silently trusted: foreign currency and ADR prices are left blank.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import date

US, IFRS = "us-gaap", "ifrs-full"
ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT", "10-KT/A", "20-F", "20-F/A", "40-F", "40-F/A")
QUARTER_FORMS = ("10-Q", "10-Q/A")
STALE_DAYS = 550                     # no annual report in the last 18 months
LTM_WINDOW_DAYS = 120                # LTM must end within this of the company's newest quarterly report

REVENUE = {US: ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet"],
           IFRS: ["Revenue", "RevenueFromContractsWithCustomers", "RevenueFromSaleOfGoods"]}
OPERATING = {US: ["OperatingIncomeLoss"], IFRS: ["ProfitLossFromOperatingActivities"]}
PRETAX = {US: ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
          IFRS: ["ProfitLossBeforeTax"]}
PRETAX_DOMESTIC = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"
PRETAX_FOREIGN = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign"
INTEREST_NET = {US: ["InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"], IFRS: []}   # + is income
INTEREST_EXPENSE = {US: ["InterestExpenseNonoperating", "InterestExpense", "InterestAndDebtExpense",
                         "InterestExpenseDebt"],
                    IFRS: ["FinanceCosts", "InterestExpense"]}
DA_TOTAL = {US: ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                 "DepreciationAmortizationAndAccretionNet", "OtherDepreciationAndAmortization",
                 "DepreciationAmortizationAndOther"],
            IFRS: ["DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense",
                   "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
                   "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"]}
# D&A filed in parts: depreciation, then amortisation of intangibles
DA_DEPRECIATION = {US: ["Depreciation", "DepreciationNonproduction"],
                   IFRS: ["AdjustmentsForDepreciationExpense", "DepreciationPropertyPlantAndEquipment",
                          "DepreciationExpense"]}
DA_AMORTISATION = {US: ["AmortizationOfIntangibleAssets", "CostOfGoodsAndServicesSoldAmortization"],
                   IFRS: ["AdjustmentsForAmortisationExpense", "AmortisationIntangibleAssetsOtherThanGoodwill",
                          "AmortisationExpense"]}
SBC = {US: ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"], IFRS: []}
STI = {US: ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
       IFRS: []}
CASH = {US: ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
        IFRS: ["CashAndCashEquivalents"]}
SHARES_DEI = ["EntityCommonStockSharesOutstanding"]
SHARES_FALLBACK = {US: [("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding")],
                   IFRS: [("ifrs-full", "NumberOfSharesOutstanding")]}
DEBT_TOTAL = [("us-gaap", "LongTermDebt"), ("us-gaap", "DebtLongtermAndShorttermCombinedAmount"),
              ("us-gaap", "ConvertibleNotesPayable"), ("us-gaap", "SeniorNotes")]
DEBT_NONCURRENT = [("us-gaap", "LongTermDebtNoncurrent"), ("us-gaap", "ConvertibleNotesPayableNoncurrent"),
                   ("us-gaap", "ConvertibleDebtNoncurrent"), ("us-gaap", "SeniorLongTermNotes"),
                   ("us-gaap", "LongTermNotesPayable")]
DEBT_CURRENT = [("us-gaap", "DebtCurrent"), ("us-gaap", "LongTermDebtCurrent"), ("us-gaap", "SeniorNotesCurrent"),
                ("us-gaap", "ConvertibleNotesPayableCurrent")]
IFRS_DEBT_TOTAL = [("ifrs-full", "Borrowings")]
IFRS_DEBT_PARTS = [("ifrs-full", "LongtermBorrowings"), ("ifrs-full", "CurrentPortionOfLongtermBorrowings"),
                   ("ifrs-full", "ShorttermBorrowings")]

# Companies that have an US ADR but do not file with the SEC, or large names often asked for: the plain answer is
# "does not file with the SEC", not "could not find".
NOT_SEC_FILERS = {"siemens", "siegy", "schneider electric", "schneider", "nestle", "roche", "lvmh", "airbus",
                  "volkswagen", "bmw", "mercedes benz", "daimler", "basf", "bayer", "allianz", "adidas", "loreal",
                  "danone", "vinci", "safran", "legrand", "samsung", "hitachi", "panasonic", "komatsu", "fanuc",
                  "keyence", "atlas copco", "sandvik", "volvo", "rolls royce"}
# a holding company that took over a registrant's ticker and carries no financial statements yet: its CIK -> the
# predecessor's CIK and name (Exxon Mobil Corp's 10-K facts stay on its old CIK)
SUCCESSORS = {2115436: (34088, "Exxon Mobil Corp")}
DEREGISTRATION_FORMS = ("15F-12B", "15F-12G", "15-12B", "15-12G", "15F-15D", "15F-12B/A", "15-15D")
_SUFFIX = {"inc", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "llc", "holdings", "holding",
           "group", "nv", "sa", "se", "ag", "adr", "ads", "lp", "the", "de", "cv"}


class Peers(list):
    """The names that could not be built, as a plain list (what callers always got), plus why:
    .reasons[name] = {"code", "text"}; .sentences() = the plain sentences for the user."""

    def __init__(self, *a):
        super().__init__(*a)
        self.reasons: dict[str, dict] = {}

    def add(self, name: str, code: str, text: str) -> None:
        if name not in self:
            self.append(name)
        self.reasons[name] = {"code": code, "text": text}

    def sentences(self) -> list[str]:
        return [self.reasons[n]["text"] for n in self if n in self.reasons]


class _Stop(Exception):
    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code, self.text = code, text


# ----------------------------------------------------------------------------------------------- points
def _days(a: str, b: str) -> int:
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return 0


def _points(facts: dict, tags, unit: str, annual: bool) -> list[dict]:
    """Every filed value across the (namespace, tag) pairs. Annual: full fiscal years from annual reports only;
    otherwise any report (the latest balance sheet may come from a quarterly one)."""
    out = []
    for ns, tag in tags:
        for u in (((facts.get("facts") or {}).get(ns) or {}).get(tag) or {}).get("units", {}).get(unit) or []:
            if "val" not in u or u.get("form") not in ANNUAL_FORMS + QUARTER_FORMS:
                continue
            if annual and (u.get("form") not in ANNUAL_FORMS or not u.get("start")
                           or not 330 <= _days(u["start"], u.get("end", "")) <= 380):
                continue
            out.append(dict(u, tag=tag))
    return out


def _latest(pts: list[dict], end: str | None = None) -> dict | None:
    """The latest value (the latest filing of it), or the one for the given period end."""
    if end:
        pts = [u for u in pts if u.get("end") == end]
    return max(pts, key=lambda u: (u.get("end", ""), u.get("filed", ""))) if pts else None


def _first_at(facts: dict, ns: str, tags, unit: str, end: str) -> dict | None:
    """The annual figure ending `end` from the first tag (in order) that has one: its latest filing."""
    for tag in tags:
        p = _latest(_points(facts, [(ns, tag)], unit, True), end)
        if p:
            return p
    return None


def _ltm(facts: dict, tags, fy: dict | None, unit: str = "USD") -> tuple[float | None, str]:
    """Last twelve months = the fiscal year + this year's year-to-date - last year's year-to-date (10-Q), the way a
    banker builds LTM. Returns (value, period end) or (None, "") when the 10-Qs do not give both year-to-dates."""
    if not fy or not fy.get("end"):
        return None, ""
    pts = [u for u in _points(facts, tags, unit, False) if u.get("start") and u.get("form") in QUARTER_FORMS]
    ytd = [u for u in pts if 0 < _days(fy["end"], u["start"]) <= 5 and _days(fy["end"], u["end"]) > 60]
    if not ytd:
        return None, ""
    cur = max(ytd, key=lambda u: (u["end"], u.get("filed", "")))
    span = _days(cur["start"], cur["end"])
    prior = [u for u in pts if abs(_days(u["end"], cur["end"]) - 365) <= 8 and abs(_days(u["start"], u["end"]) - span) <= 8]
    if not prior:
        return None, ""
    pr = max(prior, key=lambda u: u.get("filed", ""))
    return float(fy["val"]) + float(cur["val"]) - float(pr["val"]), cur["end"]


def _newest_quarter(facts: dict) -> str:
    """The end of the newest quarterly report the company has filed figures from."""
    best = ""
    for ns, tags in (facts.get("facts") or {}).items():
        if ns == "dei":
            continue
        for body in tags.values():
            for pts in (body.get("units") or {}).values():
                for u in pts:
                    if u.get("form") in QUARTER_FORMS and u.get("end", "") > best:
                        best = u["end"]
    return best


def _currency(facts: dict, ns: str) -> str | None:
    """The currency of the latest annual revenue (SAP also has stale 2017 USD points: the latest wins)."""
    best = None
    for tag in REVENUE[ns]:
        for unit, pts in (((facts.get("facts") or {}).get(ns) or {}).get(tag) or {}).get("units", {}).items():
            if not re.fullmatch(r"[A-Z]{3}", unit):
                continue
            for u in _points(facts, [(ns, tag)], unit, True):
                k = (u.get("end", ""), u.get("filed", ""), unit)
                if best is None or k > best:
                    best = k
    return best[2] if best else None


def has_revenue(facts: dict) -> bool:
    return any(_currency(facts, ns) for ns in (US, IFRS))


# ----------------------------------------------------------------------------------------------- the figures
def _debt_us(facts: dict, unit: str) -> tuple[float, str, str]:
    """(total debt, as-of date, how) at the latest balance sheet that reports it: a total tag (current portion
    included), or the non-current and current tags added on the same date (mixing them double-counted Tyler)."""
    def top(tags):
        pts = _points(facts, tags, unit, False)
        u = _latest(pts)
        return max((x for x in pts if x.get("end") == u["end"]), key=lambda x: float(x["val"])) if u else None
    tot, nc = top(DEBT_TOTAL), top(DEBT_NONCURRENT)
    end = max([u["end"] for u in (tot, nc) if u] or [""])
    if not end:
        return 0.0, "", "no debt tagged"
    if tot and tot["end"] == end:
        return float(tot["val"]), end, tot["tag"]
    cur = _latest(_points(facts, DEBT_CURRENT, unit, False), end)
    return float(nc["val"]) + (float(cur["val"]) if cur else 0.0), end, \
        nc["tag"] + (f" + {cur['tag']}" if cur else "")


def _debt_ifrs(facts: dict, unit: str) -> tuple[float, str, str]:
    tot = _latest(_points(facts, IFRS_DEBT_TOTAL, unit, False))
    if tot:
        return float(tot["val"]), tot["end"], tot["tag"]
    parts = _points(facts, IFRS_DEBT_PARTS, unit, False)
    u = _latest(parts)
    if not u:
        return 0.0, "", "no debt tagged"
    same = [x for x in parts if x["end"] == u["end"]]
    return sum(float(x["val"]) for x in same), u["end"], " + ".join(sorted({x["tag"] for x in same})) \
        + " (lease liabilities not included)"


def _pretax_interest(facts: dict, ns: str, unit: str, end: str) -> dict | None:
    """Pre-tax income plus net interest, as lines [(sign, tag, value)]; None when either part is missing."""
    g = lambda tags: _first_at(facts, ns, tags, unit, end)   # noqa: E731
    pre = g(PRETAX[ns])
    lines = []
    if pre:
        lines = [(1, pre["tag"], float(pre["val"]))]
    elif ns == US:
        d, f = g([PRETAX_DOMESTIC]), g([PRETAX_FOREIGN])
        if d and f:
            lines = [(1, d["tag"], float(d["val"])), (1, f["tag"], float(f["val"]))]
    elif ns == IFRS:
        pl, tx = g(["ProfitLoss"]), g(["IncomeTaxExpenseContinuingOperations"])
        if pl and tx:
            lines = [(1, pl["tag"], float(pl["val"])), (1, tx["tag"], float(tx["val"]))]
    if not lines:
        return None
    net = g(INTEREST_NET[ns]) if INTEREST_NET[ns] else None
    if net:
        lines.append((-1, net["tag"], float(net["val"])))
    else:
        ie = g(INTEREST_EXPENSE[ns])
        if not ie:
            return None
        lines.append((1, ie["tag"], float(ie["val"])))
    return {"val": sum(s * v for s, _, v in lines), "lines": lines}


def derive_ebit(facts: dict, ns: str, unit: str, end: str) -> dict | None:
    """EBIT at the fiscal year end: {"val", "lines", "code", "label", "approx"} or None."""
    g = lambda tags: _first_at(facts, ns, tags, unit, end)   # noqa: E731
    o = g(OPERATING[ns])
    if o:
        return {"val": float(o["val"]), "lines": [(1, o["tag"], float(o["val"]))], "code": "reported",
                "label": "operating income" if ns == US else "operating profit", "approx": False}
    pv = _pretax_interest(facts, ns, unit, end)
    if ns == US:
        gp, ox = g(["GrossProfit"]), g(["OperatingExpenses"])
        if gp and ox:
            x = float(gp["val"]) - float(ox["val"])
            if pv is None or abs(x - pv["val"]) <= 0.25 * abs(pv["val"]):
                return {"val": x, "lines": [(1, gp["tag"], float(gp["val"])), (-1, ox["tag"], float(ox["val"]))],
                        "code": "gp_opex", "label": "derived: gross profit less operating expenses", "approx": False}
        rv, ce = g(REVENUE[ns]), g(["CostsAndExpenses"])
        if rv and ce:
            x = float(rv["val"]) - float(ce["val"])
            if pv is None or abs(x - pv["val"]) <= 0.15 * abs(pv["val"]):      # GE's costs include interest: caught
                return {"val": x, "lines": [(1, rv["tag"], float(rv["val"])), (-1, ce["tag"], float(ce["val"]))],
                        "code": "rev_costs", "label": "derived: revenue less total costs", "approx": False}
    if pv:
        return {"val": pv["val"], "lines": pv["lines"], "code": "pretax_interest", "approx": True,
                "label": "approximate: pre-tax income plus net interest, includes other non-operating items"}
    return None


def derive_da(facts: dict, ns: str, unit: str, end: str) -> dict | None:
    """Depreciation and amortisation on the fiscal year end: a total tag, or the parts that are tagged on that year
    (labelled when only one part is). {"val", "lines", "label"} or None."""
    t = _first_at(facts, ns, DA_TOTAL[ns], unit, end)
    if t:
        note = " (includes impairment)" if "Impairment" in t["tag"] else ""
        return {"val": float(t["val"]), "lines": [(1, t["tag"], float(t["val"]))],
                "label": "depreciation and amortisation" + note}
    d, a = _first_at(facts, ns, DA_DEPRECIATION[ns], unit, end), _first_at(facts, ns, DA_AMORTISATION[ns], unit, end)
    lines = [(1, p["tag"], float(p["val"])) for p in (d, a) if p]
    if not lines:
        return None
    label = ("depreciation and amortisation" if d and a else
             "depreciation only (amortisation not tagged)" if d else "amortisation only (depreciation not tagged)")
    return {"val": sum(v for _, _, v in lines), "lines": lines, "label": label}


def _ltm_lines(facts: dict, ns: str, unit: str, fy_end: str, lines) -> tuple[float | None, str]:
    """LTM of a sum of lines (sign, tag, fy value): every line on the same quarterly end, else (None, "")."""
    total, ends = 0.0, set()
    for sign, tag, val in lines:
        v, e = _ltm(facts, [(ns, tag)], {"end": fy_end, "val": val}, unit)
        if v is None:
            return None, ""
        total += sign * v
        ends.add(e)
    return (total, ends.pop()) if len(ends) == 1 else (None, "")


def figures(facts: dict, today: str) -> dict:
    """Everything the comps row needs from one company's facts, or raises _Stop(code, text) with the reason it
    cannot be built. Money is in the reporting currency (the unit of the latest annual revenue)."""
    best = None
    for ns in (US, IFRS):
        ccy = _currency(facts, ns)
        if not ccy:
            continue
        rev = _latest(_points(facts, [(ns, t) for t in REVENUE[ns]], ccy, True))
        if rev and (best is None or rev["end"] > best[2]["end"]):
            best = (ns, ccy, rev)
    if not best:
        raise _Stop("no_financials", "no annual revenue was found in its SEC filings")
    ns, ccy, rev0 = best
    fy = rev0["end"]
    rev = _first_at(facts, ns, REVENUE[ns], ccy, fy)
    out = {"ns": ns, "ccy": ccy, "fy_end": fy, "fy_form": rev["form"], "fpi": rev["form"].startswith(("20-F", "40-F"))}
    if _days(fy, today) > STALE_DAYS:
        out["stale"] = True
        return out
    ebit = derive_ebit(facts, ns, ccy, fy)
    if not ebit:
        raise _Stop("no_operating_income", "no operating income and no way to estimate it")
    da = derive_da(facts, ns, ccy, fy)
    sbc = _first_at(facts, ns, SBC[ns], ccy, fy) if SBC[ns] else None
    lines = {"revenue": [(1, rev["tag"], float(rev["val"]))], "ebit": ebit["lines"],
             "da": da["lines"] if da else [], "sbc": [(1, sbc["tag"], float(sbc["val"]))] if sbc else []}
    vals = {"revenue": float(rev["val"]), "ebit": ebit["val"], "da": da["val"] if da else 0.0,
            "sbc": float(sbc["val"]) if sbc else 0.0}
    basis, ltm_end = "FY", ""
    newest = _newest_quarter(facts)
    if os.environ.get("MH_PEER_LTM", "1") != "0" and newest and _days(fy, newest) > 60:
        got, ends = {}, set()
        for k, ls in lines.items():
            if not ls:
                continue
            v, e = _ltm_lines(facts, ns, ccy, fy, ls)
            if v is None:
                break
            got[k] = v
            ends.add(e)
        else:
            if len(ends) == 1 and _days(next(iter(ends)), newest) <= LTM_WINDOW_DAYS:
                vals.update(got)
                basis, ltm_end = "LTM", next(iter(ends))
    out.update(vals=vals, basis=basis, ltm_end=ltm_end, ebit=ebit, da=da, sbc=bool(sbc), rev_form=rev["form"])
    # balance sheet: the latest one, not older than the fiscal year by more than 200 days
    cash_pts = _points(facts, [(ns, t) for t in CASH[ns]], ccy, False)
    cash = _latest(cash_pts)
    sti = _latest(_points(facts, [(ns, t) for t in STI[ns]], ccy, False)) if STI[ns] else None
    if cash and _days(fy, cash.get("end", "")) < -200:
        cash = None
    if sti and (not cash or sti.get("end") != cash.get("end")):
        sti = None                                                  # investments at another date: left out
    debt, d_end, d_how = (_debt_us if ns == US else _debt_ifrs)(facts, ccy)
    if d_end and _days(fy, d_end) < -200:
        debt, d_how = 0.0, "no current debt tagged"                 # a debt tag the company stopped using
    out.update(cash=float(cash["val"]) if cash else 0.0, cash_end=(cash or {}).get("end", ""),
               cash_form=(cash or {}).get("form", ""), sti=float(sti["val"]) if sti else 0.0,
               debt=debt, debt_how=d_how)
    sh = _latest(_points(facts, [("dei", t) for t in SHARES_DEI], "shares", False))
    if not sh:
        sh = _latest(_points(facts, SHARES_FALLBACK[ns], "shares", False))
    if not sh:
        raise _Stop("no_shares", "no share count was found in its SEC filings")
    out["shares"] = float(sh["val"])
    return out


# ----------------------------------------------------------------------------------------------- names
def _norm(s: str) -> str:
    t = re.sub(r"[.,'’]", "", str(s or "").lower().replace("&", " and "))
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    w = t.split()
    while w and w[-1] in _SUFFIX:
        w.pop()
    while w and w[0] == "the":
        w.pop(0)
    return " ".join(w)


def _squash(s: str) -> str:
    return _norm(s).replace(" ", "")


def resolve(name: str, rows: list[dict]) -> tuple[list[dict], str]:
    """The SEC registrants this name can be, best first, one per company: an exact ticker, then the whole company
    name (spaces and "Inc" ignored), then a name that starts with it (the SEC lists the biggest companies first, so
    "Emerson" is Emerson Electric, and the other match is named in the second value so the user sees it). "Siemens"
    is not "Siemens Energy AG/ADR": a name that is only the start of an ADR's name is not a match. Returns
    (companies, a plain remark about the choice or ""); raises _Stop with not_sec_filer or not_in_sec_index."""
    raw = name.strip()
    low, sq = raw.lower(), _squash(raw)
    seen, out = set(), []

    def add(r):
        k = int(r["cik_str"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    for r in rows:
        if str(r.get("ticker", "")).lower() == low:
            add(r)
    for r in rows:
        if sq and _squash(r.get("title", "")) == sq:
            add(r)
    if out:
        return out, ""
    if _norm(raw) in NOT_SEC_FILERS or low in NOT_SEC_FILERS:
        raise _Stop("not_sec_filer", f"{raw} does not file with the SEC, so its figures are not available here. "
                                     "Add them by hand or pick a US-listed peer.")
    n = _norm(raw)
    pre = []
    if n:
        for r in rows:
            t = _norm(r.get("title", ""))
            if t.startswith(n + " ") and not re.search(r"(?i)\b(adr|ads)\b", str(r.get("title", ""))):
                pre.append(r)
    firms = {}
    for r in pre:
        firms.setdefault(int(r["cik_str"]), r)
    if len(firms) == 1:
        return list(firms.values()), ""
    if len(firms) > 1:
        first, others = list(firms.values())[0], list(firms.values())[1:3]
        alt = " or ".join(f"{_display_title(r['title'])} ({r['ticker']})" for r in others)
        return list(firms.values()), (f"We read \"{raw}\" as {_display_title(first['title'])} ({first['ticker']}); it "
                                      f"could also be {alt}. Use the ticker to be sure.")
    near = [r for r in rows if n and _norm(r.get("title", "")).startswith(n)][:1]
    hint = f" Did you mean {_display_title(near[0]['title'])} ({near[0]['ticker']})? Give its ticker if so." if near else ""
    raise _Stop("not_in_sec_index", f"We could not find {raw} among SEC registrants. Check the spelling or give the "
                                    f"US ticker, or add figures by hand." + hint)


def _display_title(title: str) -> str:
    t = re.sub(r"(?i)[,.]?\s+(inc|corp|corporation|co|ltd|plc|llc|holdings|group|n\.v|s\.a)\.?$", "", str(title).strip())
    return " ".join(w if (len(w) <= 4 and w.isupper() and not w.isalpha()) or (len(w) <= 3 and w.isupper())
                    else w.capitalize() for w in t.split()) or str(title)


def _missing(e: Exception) -> bool:
    """The company has no facts (404), as against a network or SEC problem."""
    return getattr(e, "code", None) == 404 or "404" in str(e) or isinstance(e, (KeyError, FileNotFoundError, LookupError))


def deregistration(filings: dict | None) -> str | None:
    """The year of a Form 15 / 15F, from the submissions record, or None."""
    rec = ((filings or {}).get("filings") or {}).get("recent") or {}
    hits = [d for f, d in zip(rec.get("form") or [], rec.get("filingDate") or []) if f in DEREGISTRATION_FORMS]
    return max(hits)[:4] if hits else None


# ----------------------------------------------------------------------------------------------- one peer
def _price_for(fig: dict, tic: str, name: str, fetch_price) -> tuple[float | None, str, str, dict | None]:
    """(price, date, source text, note) where a price is trusted only in the reporting currency of the figures."""
    ccy = fig["ccy"]
    try:
        got = fetch_price(tic)
    except Exception:  # noqa: BLE001
        got = None
    if not got or not got[0]:
        return None, "", f"No price: paste it from your terminal ({ccy})", {
            "code": "no_price", "text": f"No price for {name}: paste it from your terminal."}
    price, day = float(got[0]), str(got[1] or "")
    pccy = (got[2] if len(got) > 2 else None) or ("USD" if ccy == "USD" else None)
    src = f"Yahoo Finance close, unofficial and may be delayed ({pccy or 'currency unknown'})"
    if pccy != ccy:
        return None, day, f"Enter price in {ccy}: the free feed gave {pccy or 'an unknown currency'}", {
            "code": "foreign_currency", "text": f"{name} reports in {ccy}; enter its price in {ccy}."}
    if fig["fpi"] and fig["fy_form"].startswith("20-F"):
        return None, day, f"Enter price per ordinary share in {ccy}: the US price may be for an ADR", {
            "code": "adr_price", "text": f"{name} files a 20-F, so its US share price may be for an ADR, which can "
                                         f"stand for several shares. Enter the price per ordinary share in {ccy}."}
    return price, day, src, None


def build_row(fig: dict, tic: str, title: str, name: str, fetch_price, label: str | None = None,
              successor: str | None = None) -> dict:
    v, scale = fig["vals"], 1e6
    ebit = fig["ebit"]
    ebitda = v["ebit"] + v["da"] + v["sbc"]
    price, day, psrc, pnote = _price_for(fig, tic, label or name, fetch_price)
    per = (f"LTM to {fig['ltm_end']} (FY to {fig['fy_end']} + year to date, 10-Q)" if fig["basis"] == "LTM"
           else f"{fig['fy_form']} FY to {fig['fy_end']}")
    da = fig["da"]
    notes = []
    if successor:
        notes.append({"code": "ticker_successor", "text": f"{label or name}: this ticker now belongs to a new holding "
                      f"company; we used the predecessor's filings ({successor})."})
    if ebit["code"] == "pretax_interest":
        notes.append({"code": "no_operating_income", "text": f"{label or name} reports no operating income line, so "
                      "EBIT is estimated as pre-tax income plus interest (typically within about 10%). If that is not "
                      "close enough, add EBIT by hand."})
    if pnote:
        notes.append(pnote)
    comments = {"ebitda": f"EBIT: {ebit['label']}. D&A: {da['label'] if da else 'not tagged, taken as zero'}. "
                          f"Period: {per}."}
    if price is None:
        comments["price"] = psrc
    row = {"name": (label or _display_title(title))[:40], "ticker": tic, "ccy": fig["ccy"], "price": price,
           "price_date": day if price else "", "price_src": psrc,
           "shares": fig["shares"] / scale, "debt": fig["debt"] / scale,
           "cash": (fig["cash"] + fig["sti"]) / scale, "revenue": v["revenue"] / scale, "ebitda": ebitda / scale,
           "basis": fig["basis"], "ebit_code": ebit["code"], "notes": notes, "comments": comments,
           "source": f"{tic}: P&L {per}; balance sheet {fig['cash_form']} at {fig['cash_end']} (SEC XBRL, "
                     f"{fig['ccy']} millions; EBIT {ebit['label']}; adj. EBITDA = EBIT + D&A + stock comp"
                     f"{'' if da else ', D&A not tagged'}{'' if fig['sbc'] else ', stock comp not tagged'}"
                     f"{'; D&A ' + da['label'] if da and da['label'] != 'depreciation and amortisation' else ''}"
                     f"; cash incl. short-term investments; debt {fig['debt_how']})",
           "illustrative": False}
    return row


def yahoo_price(tic: str) -> tuple[float, str, str | None]:
    """The last close from Yahoo's chart feed (unofficial, personal use) with its currency, a labelled
    convenience only: the Comps sheet has a Price column a banker overwrites from a terminal."""
    from engines.forge import research as RS
    dy = RS._yahoo(tic, "5d", "1d")
    cl = [(t, c) for t, c in zip(dy.get("timestamp") or [], dy["indicators"]["quote"][0].get("close") or []) if c]
    ccy = str((dy.get("meta") or {}).get("currency") or "").upper() or None
    return float(cl[-1][1]), time.strftime("%Y-%m-%d", time.gmtime(int(cl[-1][0]))), ccy


def peer_data(names: list[str], fetch_facts=None, fetch_price=None, tickers: dict | None = None,
              labels: dict | None = None, as_of: str | None = None, fetch_filings=None) -> tuple[list, Peers]:
    """Comps rows from filings and market prices, never from the model: for each peer its latest revenue and EBITDA
    (EBIT + D&A + stock comp, SEC XBRL, LTM when the quarterly reports give it), debt and cash at the latest balance
    sheet, shares outstanding and the last close where its currency matches. Returns (rows, names that could not be
    built); the second value is a list with .reasons[name] = {"code", "text"} in plain words."""
    from engines.sheets import spreading as SP
    today = as_of or time.strftime("%Y-%m-%d")
    got, failed = [], Peers()
    try:
        tick = tickers if tickers is not None else json.loads(SP._get(SP.TICKERS, SP.default_user_agent()))
    except Exception:  # noqa: BLE001
        for n in dict.fromkeys(n.strip() for n in names if n and n.strip()):
            failed.add(n, "sec_unreachable", "SEC data did not load. Try again.")
        return [], failed
    rows = list(tick.values()) if isinstance(tick, dict) else list(tick)
    price_fn = fetch_price or yahoo_price
    live = fetch_facts is None

    def load(cik):
        if live:
            time.sleep(0.12)                                   # SEC asks for under 10 requests a second
        return fetch_facts(cik) if fetch_facts else SP.fetch_companyfacts(cik)

    for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
        label = (labels or {}).get(name)
        shown = label or name
        try:
            cands, remark = resolve(name, rows)
            facts, hit, successor = None, None, None
            for cand in cands:
                try:
                    f = load(str(cand["cik_str"]).zfill(10))
                except Exception as e:  # noqa: BLE001
                    if _missing(e):
                        continue
                    raise _Stop("sec_unreachable", "SEC data did not load. Try again.") from e
                if has_revenue(f):
                    facts, hit = f, cand
                    break
                pred = SUCCESSORS.get(int(cand["cik_str"]))
                if pred:
                    try:
                        pf = load(str(pred[0]).zfill(10))
                    except Exception:  # noqa: BLE001
                        pf = None
                    if pf and has_revenue(pf):
                        facts, hit, successor = pf, cand, pred[1]
                        break
            if facts is None:
                top = cands[0]
                raise _Stop("not_sec_filer", f"{shown} is listed with the SEC ({top['ticker']}) but has no financial "
                                             "statements there. Add its figures by hand or pick another peer.")
            tic = str(hit["ticker"])
            try:
                fig = figures(facts, today)
            except _Stop as s:
                if s.code == "no_financials":
                    raise _Stop(s.code, f"{shown}: {s.text}. Add figures by hand.")
                if s.code == "no_operating_income":
                    raise _Stop(s.code, f"{shown} reports no operating income and the filings give no way to estimate "
                                        "it. Add EBIT by hand.")
                raise _Stop(s.code, f"{shown}: {s.text}. Add figures by hand.")
            if fig.get("stale"):
                fy = fig["fy_end"][:4]
                year = None
                try:
                    year = deregistration((fetch_filings(str(hit["cik_str"]).zfill(10)) if fetch_filings else
                                           json.loads(SP._get(f"https://data.sec.gov/submissions/CIK"
                                                              f"{str(hit['cik_str']).zfill(10)}.json",
                                                              SP.default_user_agent()))))
                except Exception:  # noqa: BLE001
                    year = None
                if year:
                    raise _Stop("deregistered", f"{shown} stopped filing with the SEC in {year}; its latest report "
                                                f"covers FY{fy}. Add current figures by hand.")
                raise _Stop("stale_filing", f"The latest annual report found for {shown} is for FY{fy}, over 18 "
                                            "months old. Add current figures by hand.")
            if any(g["ticker"] == tic for g in got):               # the same company asked for twice (name and ticker)
                continue
            row = build_row(fig, tic, successor or str(hit["title"]), name, price_fn, label=label, successor=successor)
            if remark and hit is cands[0]:
                row["notes"].insert(0, {"code": "name_match", "text": remark})
            got.append(row)
        except _Stop as s:
            failed.add(name, s.code, s.text)
    return got, failed


def user_sentences(rows: list[dict], failed) -> list[str]:
    """What the user is told about the peers: why each missing one is missing, and the cases where a figure is an
    estimate or a price must be entered. Plain words, no tags or codes."""
    out = list(getattr(failed, "sentences", lambda: [])())
    if not out and failed:
        out.append("Left out of the comps (no usable annual report found): " + ", ".join(failed) + ".")
    seen = set()
    for r in rows:
        for n in r.get("notes") or []:
            if n["text"] not in seen:
                seen.add(n["text"])
                out.append(n["text"])
    return out
