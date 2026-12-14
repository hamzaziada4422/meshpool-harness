"""DCFs and Excel work are done by Hermes (owner, 14 Dec 2026: "use the hermes agent for DCF from now on ... use hermes
agent fully for this"; "we will use hermes fully for DCF and excel from now on"). A chat message that asks for a DCF, a
new workbook or a change to an .xlsx moves the chat to the bundled Hermes, which builds or edits the workbook itself with
live formulas, following Meshpool's checklists (skills `dcf-model` and `excel-model`, and the hidden notes below).
Meshpool's own workbook engines (dcf_from_scanned, make_spreadsheet) are not offered to Hermes; research_pack, reading,
recalc_and_read, edit_office_file and make_pdf still are.

MH_DCF_AGENT names the agent for DCFs and Excel: "hermes" (default), or "" / "meshpool" to keep the chat's own agent."""
from __future__ import annotations

import os
import re
import sys

ASK = re.compile(r"(?i)\bDCFs?\b|discounted[- ]cash[- ]flows?|\bvaluation models?\b|\bintrinsic value\b")

# The office server's switch: "off" drops Meshpool's DCF engine from the tools an agent is given.
ENGINE_ENV = "MH_OFFICE_DCF_ENGINE"
OWN_ENGINE_TOOLS = ("dcf_from_scanned", "ask_md", "make_spreadsheet")
_EXCEL_EDIT = re.compile(r"(?i)\.xlsx?\b|\.xlsm\b|\bexcel\b|\bworkbook\b|\bspreadsheet\b")


def agent() -> str:
    v = os.environ.get("MH_DCF_AGENT", "hermes").strip().lower()
    return "" if v in ("", "0", "off", "meshpool", "none") else v


def asks(text: str) -> bool:
    """A message that asks for a DCF or valuation model (the request itself, not quoted files or notes)."""
    return bool(ASK.search(str(text or "")[:4000]))


def wants(text: str, caps: list) -> bool:
    """The message is Excel work: a DCF, a new workbook (capability "spreadsheet"), or a change to a workbook."""
    return asks(text) or "spreadsheet" in (caps or []) or ("edit" in (caps or []) and
                                                             bool(_EXCEL_EDIT.search(str(text or "")[:4000])))


def excel_note(text: str) -> str:
    """The hidden instructions on an Excel (not DCF) message sent to Hermes."""
    py = sys.executable or "python3"
    return f"""

[Meshpool Excel instructions, not shown to the user]
Do this Excel work yourself. Follow skill `excel-model` (in skills/meshpool).
1. New workbook: write it with a Python script run with {py} (it has openpyxl). Inputs typed once (blue font), every
   other number a live formula; a Checks tab when the model has totals that must tie. Name the file as the user asked.
2. A workbook the user has: read it first (read_document), keep its layout and styles, change it with edit_office_file
   or openpyxl, and never overwrite a formula with a typed number unless asked.
3. Then call recalc_and_read on the file. Fix every error cell and broken formula, and recalc again until it is clean.
4. Reply with the file name and what is in it. Keep working until the file is finished and clean."""


def note(text: str) -> str:
    """The hidden instructions on a DCF message sent to Hermes: what Meshpool wants from the model."""
    py = sys.executable or "python3"
    return f"""

[Meshpool DCF instructions, not shown to the user]
Build this DCF yourself as a real .xlsx with live Excel formulas. Follow skill `dcf-model` (in skills/meshpool).
1. Facts first: call fetch_financials for the company (with its ticker and country). It saves the audited statements
   as a spread workbook, every printed line with its source page. Then call research_pack for market data, guidance
   and broker targets. Use read_document or read_financials on any file the user attached, and the web only for what
   is still missing.
2. Write the workbook with a Python script run with {py} (it has openpyxl). Inputs typed once on an Inputs tab (blue
   font); every other number is a formula that points to them. No hard-coded forecast values.
3. Historicals: start the model from the fetch_financials workbook (load it with openpyxl and add your tabs, or copy
   its Spread tabs in) so every income statement and balance sheet line item as printed in the AFS is there, five
   years, each line as a number and every subtotal and total a formula over its lines. Never type a total. A check
   row per statement compares your total with the printed total; another shows assets minus liabilities and equity.
   All must be zero. If a source only gives totals, say so on the tab; never invent lines.
   Tabs: Cover, Inputs, Historicals, Revenue build, Costs, Fixed assets, Debt, Working capital, Free cash flow
   (unlevered, five forecast years), WACC, Valuation, Sensitivity, Checks, Sources.
   - Debt: a real schedule per year: opening debt, drawdowns and repayments (from the maturity note), closing debt,
     interest at a rate on average debt; it feeds the forecast interest line.
   - WACC: CAPM cost of equity (or the cost of equity the user gave), after-tax cost of debt, target weights. Unlevered
     free cash flow is discounted at the WACC, never at the cost of equity alone.
   - Valuation date is today: discount each year's cash flow from today (mid-year), count only the part of the current
     year still to come, and take net debt, minorities and shares from the latest balance sheet. Gordon growth and
     exit multiple terminal values, cross-checked; terminal value share of EV; value per share against the price.
   - Sensitivity grids as formulas (WACC x terminal growth, WACC x exit multiple). Checks tab: all the check rows
     above, all zero. Sources tab: every input with its source and date.
4. State the currency and units on every tab. Name the file as the user asked, in the chat's folder.
5. Then call recalc_and_read on the file. Fix every error cell and broken formula it lists, and recalc again until it
   is clean and Checks are all zero. Read the key outputs back and make sure they are sensible (WACC 8-25% for an
   emerging market, terminal growth below WACC, terminal value share stated).
6. If the user asked for a PDF or a summary, write it with make_pdf from the recalculated numbers.
7. Reply with the file name, value per share, upside against the price, WACC, terminal growth and the main sources.
Do not call dcf_from_scanned or make_spreadsheet for this model. Keep working until the file is finished and clean."""
