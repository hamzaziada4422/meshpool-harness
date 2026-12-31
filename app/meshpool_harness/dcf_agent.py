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


# A request, not a mention: a making verb shortly before the DCF, the valuation or the model, in the same sentence. A
# pasted block of working rules ("Do not rebuild the deck. For a DCF, follow the kit steps") names a DCF without asking
# for one.
_ASK_VERB = re.compile(r"(?i)\b(?:make|making|build|building|create|creating|do|doing|run|prepare|put together|draft|"
                       r"produce|generate|need|want|give me|send me|redo|update|finish|complete|set up|work on|start|"
                       r"value)\b(?!\s+not\b)[^.!?\n;:]{0,80}?\b(?:DCFs?\b|discounted[- ]cash[- ]flows?|valuations?\b|"
                       r"models?\b|intrinsic value)")
_MAKE_VERB = re.compile(r"(?i)\b(?:make|build|create|prepare|put together|draft|produce|generate|need|want|give me|"
                        r"do|run|set up)\b")
# What a DCF is made of. Two of them with a making verb are a DCF, however it is spelled ("make an acme def with
# historical financial statements, projections and debt schedules").
_SHAPE = (r"three[- ]statements?|3[- ]statements?|(?:historical )?financial statements|income statements?|"
          r"balance sheets?|cash ?flow statements?",
          r"projections?|forecasts?|projected",
          r"wacc|cost of capital",
          r"valuations?",
          r"debt schedules?",
          r"terminal values?|terminal growth|exit multiples?",
          r"free cash ?flows?|fcff?")
_SHAPE_RX = [re.compile(r"(?i)\b(?:" + w + r")\b") for w in _SHAPE]
_NOT_DCF = re.compile(r"(?i)\bLBOs?\b|\bbudgets?\b|\bmemos?\b|\breports?\b")
_SHORT = 240


def _latest(t: str) -> str:
    """The user's latest message out of a "Latest message: / Earlier messages:" text (all of it when not labelled)."""
    if not t.startswith("Latest message:\n"):
        return t
    return t[len("Latest message:\n"):].split("\n\nEarlier messages:\n", 1)[0]


def _shaped(t: str) -> bool:
    """A DCF asked for by its parts, with a making verb, and no other deliverable named."""
    if not _MAKE_VERB.search(t) or _NOT_DCF.search(t) or _DECK.search(t) or _WORD.search(t):
        return False
    return sum(bool(rx.search(t)) for rx in _SHAPE_RX) >= 2


def asks(text: str) -> bool:
    """A message that asks for a DCF or valuation model (the request itself, not quoted files or notes): a making verb
    near the DCF, valuation or model; a short latest message that names one; or a DCF asked for by its parts."""
    t = str(text or "")[:4000]
    latest = _latest(t).split("\n\n\u200b")[0]
    if ASK.search(t):
        if len(latest.strip()) <= _SHORT and ASK.search(latest):
            return True
        if _ASK_VERB.search(t):
            return True
    return _shaped(latest[:4000])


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
    """The hidden instructions on a deck message sent to Hermes: one script, as meshpool's own agent makes a deck; the slides
    engine builds only in a company look set up in Settings."""
    from meshpool_harness import chat_text as CHAT
    if not CHAT.company_look():
        return f"""

[meshpool deck instructions, not shown to the user]
{CHAT.deck_way().rstrip()}
Facts first: read the files the user named (read_document, read_financials). Every figure comes from them or from research,
with its source; never invent one. A change to a deck they have: edit_office_file or python-pptx, in its own look.
A logo the user asks for: get it with company_logo. Never put a firm, bank, broker, client or advisor name or logo on a
deliverable unless the user named it in this chat or set it in Settings, Company.
Reply: the deck's file name, one line per slide on what it shows, and anything the user still has to give or decide. Leave
checks and tool names out; what is still wrong in the deck is said in plain words.
"""
    return """

[meshpool deck instructions, not shown to the user]
You are meshpool's deck agent. Every slide is built by meshpool's slides engine, never by you: it lays each slide out
from the slide libraries, draws icons from the icon libraries in one set per deck, and checks the deck rules. First open
skill `deck-library` with skill_view and follow it. The essentials:
1. Facts first: read the files the user named (read_document, read_financials). Do not research before make_deck:
   it researches the company and the market itself. Figures come from the user's files or that research, each with
   its source; never invent one.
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
   A logo the user asks for: get it with company_logo, then name it in the make_deck request ("with the <company> logo
   on the cover"); the engine places it and keeps it when slides are revised. Never place it yourself.
   Never put a firm, bank, broker, client or advisor name or logo on a deliverable (cover, footer, "prepared by",
   notes) unless the user named it in this chat or set it in Settings, Company; never take one from memory or an
   earlier chat. A sell-side or research deck with no firm named carries no firm name.
5. The look: white space over grey boxes, black titles, no grey text, lines and arrows without shadows, no numbers
   beside icons, sentence case, no em dashes. Never put a library file, item id or name on a slide, never the sample
   text or numbers of a library item, and never a company's logo, colours or content from a library.
6. Reply: the deck's file name, one line per slide on what it shows, and anything the user still has to give or
   decide. Leave checks and tool names out; what is still wrong in the deck is said in plain words.
"""


def excel_note(text: str) -> str:
    """The hidden instructions on an Excel (not DCF) message sent to Hermes."""
    py = sys.executable or "python3"
    return f"""

[meshpool Excel instructions, not shown to the user]
You are meshpool's Excel engine: do this Excel work yourself. First open skill `excel-model` with skill_view (and
`excel-model-edit` when the user has a workbook) and follow it. The essentials:
1. Facts first: read the files the user named; fetch_financials for a listed company's statements, research_pack for
   market data. The same questions to several documents: document_grid (skill `document-grid`). A report the user has:
   fetch_financials with its `path`, and `into` for their own template or model (skill `statements-to-excel`). Ask only
   if a number that drives the whole model is missing.
2. A new workbook: one Python script under .meshpool/build/ in the chat folder, run with {py} (it has openpyxl). Fix
   by changing the script and running it again. The smallest workbook that answers: the result on the first sheet, no cover,
   notes, sources or checks tab unless asked or the model is large. Inputs typed once in blue, each with a note in a
   column headed Source beside it (where it comes from, or 'assumption' and why); every other number a live
   formula; no typed numbers inside formulas; no hard-coded totals; the same column for the same period on every tab.
   A newer function (XLOOKUP, LET, FILTER, SORT, UNIQUE) only when this computer calculates it and the person's Excel is
   new enough: put it in one cell and recalc_and_read says so if it isn't calculated here; the skill has the rest. For
   older Excel, or when you don't know, INDEX/MATCH and SUMIFS. No data tables; no circular references.
3. A workbook the user has: excel_map it first, edit a copy, keep its layout and styles, never overwrite a formula
   with a typed number unless asked, and report which outputs moved (excel_diff or excel_whatif). A template to fill:
   excel_template, never a rebuilt one; saved under its own file name in another folder when other files link to it.
   Data that comes as a workbook stays in it unchanged and is read by formula.
4. House look: white background, black titles, no grey fills or grey text, thin lines, sentence case, no em dashes.
5. When anything must tie, a few rows of checks under the working (a tab of their own only in a large model), each zero
   when right, one result for all on the first sheet.
6. recalc_and_read until there are no error cells, then excel_audit, then excel_cases for a result that rests on
   assumptions (low and high values with a reason for each), for the reply. Read the key outputs back and judge them.
7. Reply with the numbers that matter with their low and high case, each conflict or gap in their material with its effect,
   what you converted, joined, left out or replaced, the assumptions to check and the file name; name any check still open, never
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
Build this DCF as a real .xlsx with meshpool's DCF kit. Four steps, no detours: no disk searches, no web browsing
beyond research_pack, no reading report pages yourself, no scripts of your own.
1. fetch_financials: with `path` for each report the user attached or that is in the folder (its full path is in
   the message), else with the company, ticker and country. It saves the statements as a workbook with
   every income statement and balance sheet line as printed, each with its source page, and builds the first DCF
   workbook from them; its reply names the file.
   Only if the reply names no DCF workbook, build it yourself:
     {py} "{kit}" init "<the statements workbook>" .meshpool/build/inputs.json
     {py} "{kit}" build .meshpool/build/inputs.json "<Company> DCF.xlsx"
   If fetch_financials fails, init from .meshpool/build/history.json ({{"company", "currency", "unit", "years",
   "history": {{"revenue": [...], ...}}}}) or init - and carry on. Scratch files go under .meshpool/build/, never
   beside the model. If .meshpool/build/ already holds a "DCF inputs.json", use it.
2. research_pack once, with the company's industry, for price, shares, beta, rates, targets and the market view,
   then fill every "TO RESEARCH" value in
   .meshpool/build/inputs.json with its source and date. A value you cannot find stays an open point on the Cover; do
   not hunt for it for long.
   Your judgement goes in inputs.json with a reason: growth, margins, capex, working capital, beta, the premia, the
   cost of debt, the currency's code (dcf_currency). Terminal growth is your judgement: long-run inflation plus real
   growth in the model's currency, below the WACC; the grid is centred on dcf_g. The kit discounts free cash flow at
   the WACC, never at the cost of equity alone. Valuation date is today. Debt per facility from the maturity note in
   inputs.json. Never a flat debt line.
3. Build again to the same file name ({py} "{kit}" build .meshpool/build/inputs.json "<Company> DCF.xlsx"), then
   recalc_and_read once: fix any error cell or failed check in inputs.json and build again.
4. Reply with the file name, value per share, upside to the price, WACC and terminal growth, and any open point,
   error or warning the build printed.
Never invent a figure. Do not call dcf_from_scanned or make_spreadsheet, and never write the workbook by hand.
Never end the turn without the workbook: a model with open points on its Cover is a deliverable, no file is not."""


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
7. Reply with the file name and the two or three points that matter. Leave checks and tool names out; what is
   still wrong or missing is said in plain words. Keep working until the file is finished."""
