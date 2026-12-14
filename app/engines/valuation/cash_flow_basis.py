"""Which free cash flow the value is the present value of: to the firm (FCFF, at WACC) or to equity (FCFE, at the cost of
equity). The framework the agent and the builder follow, in order, stopping at the first question that decides
(masterclass_dcf.md says the same in words):

  a. Bank, insurer, broker or lender: debt is the raw material, so the equity basis (excess return, dividend discount).
  b. Leverage set to change a lot on a known path (LBO or recap, a stated deleveraging plan, project or asset finance, a large
     debt-funded acquisition): FCFE at the cost of equity with the debt schedule forecast, APV as the cross-check.
  c. Net debt immaterial (under 0.5x EBITDA, or debt weight under 10%): FCFF; the two bases converge and FCFF needs no debt
     forecast.
  d. Otherwise, leverage stable or moving gradually to a target: FCFF at WACC with target weights.

choose() returns the basis, the rate it is discounted at, what it gives (enterprise or equity value) and the reasons, so the
workbook can say why it is valued the way it is."""
from __future__ import annotations

import re

FINANCIAL = re.compile(r"(?i)\b(banks?|banking|insur\w*|reinsur\w*|brokers?|brokerage|lenders?|lending|leasing finance|microfinance|"
                       r"consumer finance|asset management)\b")
LEVERAGE_PATH = re.compile(r"(?i)\b(lbo|leveraged buy[- ]?out|recap(italisation|italization)?|delever(age|aging|aging plan)?|"
                           r"project finance|asset finance|debt[- ]funded acquisition|take[- ]private)\b")
ASKED_FCFE = re.compile(r"(?i)\bfcfe\b|free cash flow to equity")
ASKED_FCFF = re.compile(r"(?i)\bfcff\b|free cash flow to the firm")
IMMATERIAL_ND_EBITDA = 0.5
IMMATERIAL_DEBT_WEIGHT = 0.10


def choose(industry: str = "", brief: str = "", net_debt: float | None = None, ebitda: float | None = None,
           debt_weight: float | None = None) -> dict:
    """The cash-flow basis for this company, with the reasons in plain words."""
    why: list[str] = []
    text = f"{industry} {brief}"
    if FINANCIAL.search(industry or ""):
        return {"basis": "equity", "rate": "cost of equity", "gives": "equity value",
                "label": "Equity basis (excess return, dividend discount)",
                "why": [f"{industry} is a financial business: debt is its raw material, so free cash flow to the firm "
                        "and WACC have no meaning; equity is valued directly."]}
    nd_x = (net_debt / ebitda) if (net_debt is not None and ebitda and ebitda > 0) else None
    if ASKED_FCFE.search(brief or ""):
        why.append("The request asks for free cash flow to equity.")
        return {"basis": "fcfe", "rate": "cost of equity", "gives": "equity value",
                "label": "Free cash flow to equity, at the cost of equity", "why": why}
    if LEVERAGE_PATH.search(text) and not ASKED_FCFF.search(brief or ""):
        m = LEVERAGE_PATH.search(text).group(0)
        why.append(f"Leverage is set to change on a known path ({m}): a WACC with constant weights would misprice it, so "
                   "equity cash flow after the scheduled debt flows, at a cost of equity relevered year by year.")
        return {"basis": "fcfe", "rate": "cost of equity", "gives": "equity value",
                "label": "Free cash flow to equity, at the cost of equity", "why": why}
    if ASKED_FCFF.search(brief or ""):
        why.append("The request asks for free cash flow to the firm.")
    if nd_x is not None and nd_x < IMMATERIAL_ND_EBITDA:
        why.append(f"Net debt is {nd_x:.1f}x EBITDA" + (" (net cash)" if nd_x < 0 else "") + ", under "
                   f"{IMMATERIAL_ND_EBITDA:.1f}x: free cash flow to the firm and to equity converge, and the firm basis "
                   "needs no debt forecast.")
    elif debt_weight is not None and debt_weight < IMMATERIAL_DEBT_WEIGHT:
        why.append(f"Debt is {debt_weight:.0%} of the capital structure, under {IMMATERIAL_DEBT_WEIGHT:.0%}: the two "
                   "bases converge and the firm basis needs no debt forecast.")
    else:
        why.append("Leverage is stable or moving gradually toward a target (no buyout, recap or deleveraging plan was "
                   "found), so the operating cash flow is discounted at a WACC with target weights and the debt is "
                   "taken off in the bridge to equity.")
    why.append("The terminal value is Gordon growth on normalised free cash flow; the exit-multiple method is used only "
               "when asked for.")
    return {"basis": "fcff", "rate": "WACC", "gives": "enterprise value, then the bridge to equity",
            "label": "Free cash flow to the firm, at WACC", "why": why}
