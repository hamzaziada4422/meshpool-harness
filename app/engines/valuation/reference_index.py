"""The reference index: for each sheet role a strong model has, the blocks (row labels) its reference sheet carries.

A hash table keyed by role. A workbook's sheets are matched to the closest role by title, then each matched sheet is read
against that role's blocks, so the finding names the sheet and what it lacks ("DCF lacks: discount factor, present value").
The roles and blocks come from docs/dcf/REFERENCE_PATTERNS.md (own wording; no licensed file is bundled)."""
from __future__ import annotations

import re

ROLES = {
    "historicals": {"title": r"histor|spread", "blocks": {
        "revenue": r"^revenue|^net sales|^sales$", "operating profit": r"operating (profit|income)|ebit\b",
        "D&A": r"depreciation|amortis", "capex": r"capex|capital expenditure|property",
        "receivables": r"receivable", "inventory": r"inventor", "payables": r"payable", "cash": r"cash", "debt": r"borrowing|debt"}},
    "revenue build": {"title": r"revenue build|^drivers?$|operations", "blocks": {
        "volume": r"volume", "price": r"price|per unit|arpu|per index", "revenue": r"revenue", "check": r"gap|check|status"}},
    "dcf": {"title": r"^dcf$", "blocks": {
        "revenue": r"^revenue", "EBITDA": r"^ebitda\b", "D&A": r"depreciation", "EBIT": r"^ebit\b", "tax": r"tax",
        "capex": r"capex|capital expenditure", "working capital": r"working capital", "free cash flow": r"free cash flow|ufcf",
        "discount factor": r"discount", "present value": r"present value|\bpv\b", "terminal value": r"terminal value",
        "enterprise value": r"enterprise value", "equity value": r"equity value", "value per share": r"per share"}},
    "wacc": {"title": r"wacc|^dcf$|^inputs?$", "blocks": {
        "risk-free": r"risk[- ]free", "beta": r"beta", "equity risk premium": r"equity risk premium|^erp", "cost of equity": r"cost of equity",
        "cost of debt": r"cost of debt", "weights": r"debt weight|weight", "WACC": r"\bwacc\b"}},
    "comps": {"title": r"multiples|comps", "blocks": {
        "peer rows": r".+", "EV/EBITDA": r"ev ?/ ?ebitda", "median": r"median", "implied value": r"implied"}},
    "precedents": {"title": r"precedent|transaction", "blocks": {
        "EV/EBITDA": r"ev ?/ ?ebitda", "median": r"median", "implied value": r"implied"}},
    "summary": {"title": r"summary|dashboard", "blocks": {
        "value per share": r"per share", "market price": r"market price|price", "football field": r"football|trading multiples|52-week",
        "primary method": r"primary method", "weights": r"weight"}},
    "checks": {"title": r"^checks?$", "blocks": {"checks": r"\w"}},
}


def match(titles: list) -> dict:
    """{sheet title: role} for every sheet that fits a role (the first role whose title pattern fits)."""
    out = {}
    for t in titles:
        for role, spec in ROLES.items():
            if role == "wacc":
                continue                      # the WACC block lives on the DCF or Inputs tab: read there, not as a sheet
            if re.search(spec["title"], t, re.I):
                out[t] = role
                break
    return out


def gaps(wb) -> list:
    """[(sheet, role, [missing blocks])] for matched sheets, read from column A of an openpyxl workbook."""
    found = []
    for title, role in match(wb.sheetnames).items():
        ws = wb[title]
        labels = [str(ws.cell(r, 1).value).strip() for r in range(1, min(ws.max_row, 300) + 1) if ws.cell(r, 1).value]
        text = labels if role != "comps" else labels + [str(c.value) for row in ws.iter_rows(max_row=12) for c in row if c.value]
        miss = [b for b, rx in ROLES[role]["blocks"].items() if not any(re.search(rx, x, re.I) for x in text)]
        if miss and role != "checks":
            found.append((title, role, miss))
    # the WACC build is read across the Inputs and DCF tabs together
    labs = [str(ws.cell(r, 1).value) for ws in wb.worksheets if re.search(ROLES["wacc"]["title"], ws.title, re.I)
            for r in range(1, min(ws.max_row, 300) + 1) if ws.cell(r, 1).value]
    miss = [b for b, rx in ROLES["wacc"]["blocks"].items() if not any(re.search(rx, x, re.I) for x in labs)]
    if miss:
        found.append(("Inputs/DCF", "wacc", miss))
    return found
