"""Excel and Word work are done by Hermes (owner, 14 Dec 2026: "use the hermes agent for DCF from now on"; "use
hermes for anything excel related"; "also for word docs hermes is the way to go"; "use it big time"). A chat message that
asks for a DCF, a workbook or a Word document, or to read, fix or change one, moves the chat to the bundled Hermes, which
does the work itself following Meshpool's checklists (skills `dcf-model`, `excel-model`, `excel-model-edit`,
`word-document`, and the hidden notes below). Meshpool's own workbook builders (dcf_from_scanned, make_spreadsheet,
spread_from_scanned, excel_build) were removed ("remove anything excel only we have, we dont need it");
fetch_financials, research_pack, the readers and the checkers (recalc_and_read, excel_map, excel_audit,
check_document) are Hermes's tools. Decks run on Hermes too ("use the libaries and icons libraries but with the hermes
agent"): Hermes drives them through Meshpool's slides engine (make_deck, add_slides, revise_slides, find_icon,
check_deck), which draws from the slide and icon libraries and checks every slide, so the deck rules stay in force. When
Hermes cannot run, a deck stays with the chat's own agent and the same engine.

MH_DCF_AGENT names the agent: "hermes" (default), or "" / "meshpool" to keep the chat's own agent."""
from __future__ import annotations

import os
import re
import sys

ASK = re.compile(r"(?i)\bDCFs?\b|discounted[- ]cash[- ]flows?|\bvaluation models?\b|\bintrinsic value\b")

_EXCEL = re.compile(r"(?i)\.(?:xlsx|xlsm|xlsb|xls|ods)\b|\bexcel\b|\bworkbooks?\b|\bspreadsheets?\b|\bgoogle sheets?\b|"
                    r"\bpivot ?tables?\b|\b[vx]lookups?\b|\bfinancial models?\b|\bthree[- ]statement models?\b|"
                    r"\bLBOs?\b|\bsensitivity tables?\b")
_OTHER_DELIVERABLE = ("presentation", "document")


def agent() -> str:
    v = os.environ.get("MH_DCF_AGENT", "hermes").strip().lower()
    return "" if v in ("", "0", "off", "meshpool", "none") else v


def asks(text: str) -> bool:
    """A message that asks for a DCF or valuation model (the request itself, not quoted files or notes)."""
    return bool(ASK.search(str(text or "")[:4000]))


_DECK = re.compile(r"(?i)\.(?:pptx?|key)\b|\bpower ?points?\b|\b(?:slide ?)?decks?\b|\bslides?\b|\bpresentations?\b|"
                   r"\bkeynotes?\b")
_WORD = re.compile(r"(?i)\.(?:docx|docm|dotx|doc|odt|rtf)\b|\b(?:ms )?word (?:docs?|documents?|files?|templates?)\b|"
                   r"\bin word\b|\bgoogle docs?\b|\btracked changes\b|\bredlines?\b")


def kind(text: str, caps: list) -> str:
    """What the agent is asked for: "dcf", "deck", "word", "excel", or "" (not its work). A deck, even one made from a
    workbook, is a deck: built by the slides engine with the libraries. Anything Excel goes to the agent (owner: "use
    hermes for anything excel related"), and so does any Word document ("for word docs hermes is the way to go")."""
    caps = list(caps or [])
    t = str(text or "")[:4000]
    if asks(t):
        return "dcf"
    if "presentation" in caps or _DECK.search(t):
        return "deck"
    if "document" in caps or _WORD.search(t):
        return "word"
    if "spreadsheet" in caps or _EXCEL.search(t):
        return "excel"
    return ""


def wants(text: str, caps: list) -> bool:
    return bool(kind(text, caps))


def hidden_note(text: str, caps: list) -> str:
    """The hidden checklist for this message on the agent: DCF, deck, Word or Excel."""
    k = kind(text, caps)
    return {"dcf": note, "deck": deck_note, "word": word_note, "excel": excel_note}.get(k, lambda _t: "")(text)


def deck_note(text: str) -> str:
    """The hidden instructions on a deck message sent to Hermes: the slides engine builds, with the libraries."""
    return """

[meshpool deck instructions, not shown to the user]
You are meshpool's deck agent. Every slide is built by meshpool's slides engine, never by you: it lays each slide out
from the slide libraries, draws icons from the icon libraries in one set per deck, and checks the deck rules. First open
skill `deck-library` with skill_view and follow it. The essentials:
1. Facts first: read the files the user named (read_document, read_financials) and gather what the slides must say.
   Figures come from the user's files or your research, each with its source; never invent one.
2. A new deck: make_deck with the whole storyline in the request (one message per slide, action titles in sentence
   case, the figures with their sources). If it answers BRIEF NEEDED, ask the user those questions in one short message,
   or pass the answers you already have, then call make_deck again.
3. Changes: revise_slides for a deck the engine built in this chat, add_slides for new slides in a deck the user has.
   find_icon when the user names an icon or a set. Never write or edit a .pptx with python-pptx or any script of your
   own, and never draw shapes by hand: the engine's layouts and checks are the point.
4. Check: check_deck on the file. Fix the failures in one revise_slides call that names every slide to change, then
   check again; at most two rounds, then stop and name what is still open. Each slide makes its own point: when two
   slides repeat each other, rewrite one to say something new. The number of slides the user asked for is fixed: never
   merge, drop or add slides to clear a check.
   A logo the user asks for: get it with company_logo, then name it in the make_deck request ("with the CI Capital logo
   on the cover"); the engine places it and keeps it when slides are revised. Never place it yourself.
5. The look: white space over grey boxes, black titles, no grey text, lines and arrows without shadows, no numbers
   beside icons, sentence case, no em dashes. Never put a library file, item id or name on a slide, never the sample
   text or numbers of a library item, and never a company's logo, colours or content from a library.
6. Reply: the deck's file name, one line per slide on what it shows, and anything the user still has to give. Say
   the checks passed only if the last check_deck passed; name any finding still open.
"""


def excel_note(text: str) -> str:
    """The hidden instructions on an Excel (not DCF) message sent to Hermes."""
    py = sys.executable or "python3"
    return f"""

[meshpool Excel instructions, not shown to the user]
You are meshpool's Excel engine: do this Excel work yourself. First open skill `excel-model` with skill_view (and
`excel-model-edit` when the user has a workbook) and follow it. The essentials:
1. Facts first: read the files the user named; fetch_financials for a listed company's statements, research_pack for
   market data. Ask only if a number that drives the whole model is missing.
2. A new workbook: one Python script under .meshpool/build/ in the chat folder, run with {py} (it has openpyxl). Fix
   by changing the script and running it again. Inputs typed once on an Inputs tab in blue; every other number a live
   formula; no typed numbers inside formulas; no hard-coded totals; the same column for the same period on every tab.
   No XLOOKUP, LET, LAMBDA, dynamic arrays or data tables; no circular references.
3. A workbook the user has: excel_map it first, edit a copy, keep its layout and styles, never overwrite a formula
   with a typed number unless asked, and report which outputs moved (excel_diff or excel_whatif).
4. House look: white background, black titles, no grey fills or grey text, thin lines, sentence case, no em dashes.
5. A Checks tab when anything must tie, each check zero when right, a master check on the Cover.
6. recalc_and_read until there are no error cells, then excel_audit. Read the key outputs back and judge them.
7. Reply with the file name, the numbers that matter and the assumptions to check; name any check still open, never
   call it clean otherwise. Keep working until the file is finished and clean."""


def note(text: str) -> str:
    """The hidden instructions on a DCF message sent to Hermes: what Meshpool wants from the model. The model is built
    with the DCF kit (owner, Dec 2026: "it takes almost 3 hours to get a DCF done ... We need to cut it down"; "it can
    actually 100% give you an Excel")."""
    py = sys.executable or "python3"
    from meshpool_harness import dcf_net as NET
    kit = NET.KIT
    return f"""

[meshpool DCF instructions, not shown to the user]
You are meshpool's Excel engine: build this DCF yourself as a real .xlsx with live formulas. First open skills
`dcf-model` and `excel-model` with skill_view and follow them. The essentials, none optional:
1. Facts: call fetch_financials (company, ticker, country) first. It saves the audited statements as a spread
   workbook, every printed line with its source page, one Spread tab per report, the latest interim on its own Spread
   tab, the revenue breakdown and a Notes tab (debt, leases, fixed assets): do not read or download those reports
   again. Then research_pack for price, shares,
   beta, rates, guidance and targets. The latest report's notes give debt maturities, leases and the share count. The
   web only for what is still missing; every figure on the Sources tab with source and date.
2. Build with meshpool's DCF kit, never from a blank script: it writes the whole model (Cover, Summary, Inputs,
   Historicals, Revenue build, Operating model, WACC, DCF, Sensitivity, Reverse DCF, Comps, Precedents, Checks,
   Sources), every forecast cell a live formula, in seconds:
     {py} "{kit}" init "<the fetch_financials workbook>" .meshpool/build/inputs.json
     (fill .meshpool/build/inputs.json: every value whose source starts "TO RESEARCH", with its source and date)
     {py} "{kit}" build .meshpool/build/inputs.json "<Company> DCF.xlsx"
   Build once right after init, before any research, so a file exists from the first minutes; then fill and build
   again. More segments, peers or precedents go in inputs.json. If fetch_financials fails, do not read the reports
   for hours: init from a history file ({{"company", "currency", "unit", "years", "history": {{"revenue": [...],
   ...}}}}) with the lines you have, or init - and type the history on Historicals. If .meshpool/build/ already holds
   a "DCF inputs.json" from an earlier turn, fill that one and build again.
3. Historicals: the kit copies the statements workbook's Spread tabs into the model, so
   every income statement and balance sheet line as printed is there with its source page. Depth only where it changes the answer: a debt
   schedule per facility (opening, drawdowns, repayments from the maturity note, closing) as a tab next to the
   kit's output, never a model rebuilt by hand. Never a flat debt line.
4. Research in one pass: research_pack, then the web for what is still open. A value you cannot find stays an open
   point; the model is still delivered with it listed on the Cover.
5. The kit already does the mechanics: CAPM WACC (free cash flow to the firm discounted at the WACC,
   never at the cost of equity alone; a cost of equity the user gives goes in as an input), stub period and
   mid-year discounting from valuation_date (Valuation date is today),
   Gordon and exit terminal values each with the other's implied figure, the bridge on diluted shares, scenarios,
   both sensitivity grids, comps, precedents and the football field. Your judgement goes in inputs.json, each with a
   source and a reason: the drivers (growth, margins, capex, working capital days), beta, the premia, the cost of
   debt and weights, and the currency's code (dcf_currency). Terminal growth is your judgement: long-run inflation
   plus real growth in the model's currency, below the WACC, with the reason beside it; the WACC x growth grid is
   centred on dcf_g. research_pack gives meshpool's reference for the currency; say why if yours is more than 1.5
   points from it.
6. Debt, leases, cash and minorities come from the latest balance sheet; the share count from the latest report.
7. Use the company's own revenue lines as segments when the Revenue breakdown tab has them.
8. House look: white background, black titles, no grey fills or grey text, thin lines, sentence case, no em dashes.
9. recalc_and_read until there are no error cells and every check holds; then check_workbook. Judge the outputs: WACC
   8-25% for an emerging market, terminal growth below WACC and argued, margins in line with history unless an input
   says why, terminal capex near depreciation. A value per share more than 50% from the price: check the share count, units and
   signs, then say on the Cover what drives the gap.
10. If the user asked for a PDF or summary, make_pdf from the recalculated numbers.
11. Reply with the file name, value per share, upside against the price, WACC, terminal growth, terminal value share
   and the main sources; name any check still open, never call it clean otherwise.
Never invent a figure: each input comes from the statements, the research pack or a cited source.
Do not call dcf_from_scanned or make_spreadsheet.
Never end the turn without the workbook: a model with open points listed on its Cover is a deliverable, no file is
not. Keep working until the file is finished and every check holds."""


def word_note(text: str) -> str:
    """The hidden instructions on a Word message sent to Hermes."""
    py = sys.executable or "python3"
    return f"""

[meshpool Word instructions, not shown to the user]
You are meshpool's Word engine: do this Word work yourself. First open skill `word-document` with skill_view (and
`anthropic-docx` for tracked changes, comments or templates) and follow it. The essentials:
1. Facts first: read every file the user named (read_document); research what is missing and note the source of
   every figure. Never invent a name, place, date, figure or event the user, their files or a cited source did not
   give: write around it, or say what is missing. Ask only if the purpose of the document is unclear.
2. Plan the outline before writing: the answer or recommendation first, then the sections that support it.
3. A new document: one Python script under .meshpool/build/ in the chat folder, run with {py} (it has python-docx),
   using real Word styles (Title, Heading 1-3, List Bullet, a table style), page numbers in the footer, and native
   tables for numbers. Fix by changing the script and running it again. make_document is fine for a plain memo.
4. A document the user has: read it first, edit a copy, keep its styles, numbering and headers; tracked changes when
   the user asks for a redline.
5. House look: white page, black headings, no grey text or grey shaded boxes, thin table lines, sentence case, no em
   dashes, one font family, figures right-aligned.
6. check_document on the file and fix what it lists; convert_document to PDF only if asked. A length the user
   gave (one page, two pages) is a limit: convert a copy to PDF under .meshpool/build/, count its pages, and cut
   words until it fits.
7. Reply with the file name and the two or three points that matter. Say a check passed only if its last run passed;
   name any finding still open. Keep working until the file is finished."""
