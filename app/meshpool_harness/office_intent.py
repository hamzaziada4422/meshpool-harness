"""Does an office request need the office engines, or is it a job on a file the user already has?

Plain rules, no model call. Two questions:
- styled_deliverable(text): the message asks for a new styled deliverable, which the engines exist for: a deck or
  presentation, a report or memo, a financial model or a dashboard. A lean Work chat under MH_OFFICE_DIRECT=1 offers
  office_task and the office make_* tools only then (agent/core.py); everything else (sort, filter, fill, add a column
  or a slide, convert, extract, recompute, rename a sheet, small builds) is done with openpyxl, python-docx or
  python-pptx through the shell, as Codex does.
- derive_job(request, files): an engine was handed a job that edits or derives from an existing workbook. The sheets
  engine then keeps the source's sheets and layout: no Cover or Checks tab and no title rows unless asked.
"""
from __future__ import annotations

import re
from pathlib import Path

from meshpool_harness.ui import message_files as MF

SEP = "\n\n​"                  # notes only the model sees follow this (pace.SEP)

# A file named in the message: "report.docx" is a file, not a request for a report.
# A match starts only where a run of name characters starts: the old form ([\w][\w.()-]*) retried from every
# character of one long unbroken token, which was quadratic (a 300 KB token held the server for minutes).
_FILE = re.compile(r"(?<![\w.()-])[.()-]*\w[\w.()-]*\.(?:xlsx|xlsm|xls|csv|docx?|pptx?|pdf|od[tsp])\b", re.I)

# The styled deliverables the engines build. "a pptx" or "a ppt" with no file name is a new deck too (a file name was
# taken out before this runs); "an exhibit" is a consulting slide; "a one-pager" or "a one-page summary" is a short
# report.
_NOUN = (r"(?:(?:pitch |slide |board |investor |sales )?decks?|presentations?|slides|slideshows?|power ?points?"
         r"|pptx|ppts?|exhibits?(?!\s+(?:[a-h]|\d{1,2}|[ivx]+|to)\b)|one[- ]pagers?"
         r"|one[- ]page (?:summary|summaries|brief|briefs|overview|report)"
         r"|reports?|memos?|memorand(?:um|a)|briefings?|white ?papers?|proposals?"
         # papers and updates written for a reader ("a board paper for the CEO", "a 6-slide board update"); a bare
         # "paper" or "update" is not one ("update q3.xlsx", "paper towels")
         r"|(?:board|position|discussion|policy|strategy|research|concept|options|decision|investment|briefing"
         r"|consultation|working|green)\s+papers?|(?:board|investor|shareholder|quarterly|annual)\s+updates?"
         # a size makes a deliverable of whatever follows ("a 6-slide board update", "a two-page brief")
         r"|(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)[- ](?:slide|page)r?"
         r"(?=\s+[a-z])(?!\s+(?:of|in|to|from)\b)"
         r"|(?:financial|three[- ]statement|3[- ]statement|dcf|lbo|valuation|operating|budget|forecast(?:ing)?"
         r"|revenue|pricing|cash ?flow|p&l|saas)\s+models?"
         r"|dashboards?"
         # models named on their own ("a DCF valuation", "an LBO", "a comps table", "a 3-year budget", "an
         # amortization schedule"); not the verb in "need to budget" or "want to schedule a call"
         r"|dcfs?|lbos?|valuations?|comps|comparables|three[- ]statements?|3[- ]statements?|cash ?flows?"
         r"|(?<!\bto )(?:budgets?|forecasts?|schedules?|models?))")
# Asked for: a making verb a few words before the noun ("make a 10-slide pitch deck", "turn the notes into a deck").
_ASK = re.compile(r"\b(?:make|create|build|prepare|draft|write|produce|design|generate|assemble|put together|"
                  r"give me|need|want|into|turn)\b(?:\W+[\w&'-]+){0,6}?\W+" + _NOUN + r"\b", re.I)
# A deliverable the message points at as one that exists ("make the report in q3.docx shorter") ...
_OLD = re.compile(r"\b(?:the|this|that|my|our|your|its|existing|current|attached)\s+(?:[\w&-]+\s+){0,2}?"
                  + _NOUN + r"\b", re.I)
# ... unless it also asks for a new one ("... and make a deck from it").
_FRESH = re.compile(r"\b(?:a|an|new|another|into)\s+(?:[\w&-]+\s+){0,3}?" + _NOUN + r"\b", re.I)
# One new slide: "Make a slide that shows the TAM, SAM and SOM", "I need one slide on hiring", "make a title slide",
# "turn this into a slide". The singular counts only after "a", "an", "one", "single", "new" or "another", with no
# "the", "this", "for" or "to" between, so a slide that exists ("a chart for the slide", "slide 3 of deck.pptx") and
# code ("a slide-in animation") stay out. A slide is a deck of one: the slides engine makes it and checks it.
# (Release report, Nov 2026: "Make a slide that shows the TAM, SAM, and SOM ..." matched nothing here, so the agent
# drew a PNG with Python over 15 rounds, with overlapping text and gray text it said were not there.)
_ONE_SLIDE = re.compile(
    r"\b(?:make|create|build|prepare|draft|design|produce|generate|assemble|put together|give me|need|want|into)\b"
    r"(?:\W+[\w&'-]+){0,4}?\W+(?:a|an|one|single|1|new|another)\s+"
    r"(?:(?!(?:the|this|that|these|my|our|your|its|to|for|on|in|of|from|with|at)\b)[\w&'-]+\s+){0,3}?"
    r"slide\b(?![\s-]*(?:#\s*)?\d)(?!-(?:in|out|over)\b)(?!\s+(?:in|out|over)\b)", re.I)

# Asked for with no verb, as people write a brief: the message or a sentence of it opens with the deliverable and what
# it is about ("Deck on Autodesk for our investment committee: should we own the stock?", "A board paper for Ferrari's
# CEO, at most 15 pages.", "One slide that shows TAM, SAM and SOM"). Only nouns that are never a verb or a column name
# open it, so "Report the total revenue" and "Budget for Q3 is 2m?" stay out. (Stress run, Dec 2026: the Ferrari
# board paper and the Autodesk deck matched nothing, so the agent answered in the chat and made no file.)
_LEAD = re.compile(
    r"(?:^|[.?!:;]\s+|\n\s*)(?:(?:a|an|one|single|my|new|quick|short)\s+)?"
    r"(?:(?!(?:add|insert|delete|remove|drop|fix|edit|update|change|move|reorder|rename|merge|split|copy|check|review"
    r"|read|open|send|share|print|export|convert|the|this|that|these|those|my|our|your|its|\d+)\b)[\w&'-]+\s+){0,3}?"
    r"(?:(?:pitch |slide |board |investor |sales )?decks?|presentations?|slides|slideshows?|power ?points?"
    r"|(?:board|position|discussion|policy|strategy|research|briefing|white)\s+papers?|memos?|briefings?|one[- ]pagers?"
    r"|(?:board|investor)\s+updates?|(?<=\bone )slide|(?<=\ba )slide|(?<=\bsingle )slide"
    r"|(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)[- ](?:slide|page)r?"
    r"(?:\s+[\w&'-]+){1,2}?)"
    r"\s+(?:on|about|for|covering|that|which|showing|explaining|to|of|with)\s+\S", re.I)
# Arabic: a making verb, then the deliverable within a few words ("اعمل عرض تقديمي من ٦ شرائح عن ..."), or the
# deliverable opening the message ("عرض تقديمي عن ..."). "عرض" alone is also an offer or a price quote, so it counts
# only as "عرض تقديمي" or a PowerPoint.
_AR_NOUN = (r"(?:ال)?(?:عرض\s+(?:ال)?(?:تقديمي|بوربوينت|باوربوينت)|شرائح|شريحة|بوربوينت|باوربوينت|تقرير|مذكرة"
            r"|ورقة\s+(?:ال)?(?:مجلس|موقف|سياسات|استراتيجية)|نموذج\s+(?:ال)?مالي|لوحة\s+(?:ال)?(?:تحكم|معلومات|مؤشرات))")
_AR_ASK = re.compile(r"(?:اعمل|اعملي|اعملوا|إعمل|اصنع|إصنع|جهز|جهّز|حضر|حضّر|أنشئ|انشئ|سوي|سوّي|أبغى|ابغى|أبغي|ابغي"
                     r"|ابي|أبي|أريد|اريد|عايز|عاوز|عايزة|محتاج|محتاجة|اكتب|صمم|ابن|حول|حوّل|أعد|اعد|أعدّ)"
                     r"(?:\s+\S+){0,6}?\s+" + _AR_NOUN)
_AR_LEAD = re.compile(r"(?:^|[.؟?!:]\s+)" + _AR_NOUN + r"\s+(?:عن|حول|ل|لـ|في|من)\s")

# A letter or a CV to write: a making verb and its object, with nothing but adjectives between ("a formal letter", "my
# résumé"), so that a letter of the alphabet, a letter to explain and a CV parser stay out.
_LETTER = re.compile(
    r"\b(?:make|create|build|prepare|draft|write|produce|design|generate|put together|give me|need|want|into)(?:\s+(?:me|us|up))?"
    r"\s+(?:(?:a|an|one|another|my|our|two|three|(?<=write )the|(?<=draft )the)\s+|(?=letters? to\b))"
    r"(?:(?!(?:that|which|to|for|of|in|on|from|with|each|every|first|last|capital|single|random|\d+|\w*function|script)\b)[\w'-]+\s+){0,3}?"
    r"(?:letters?|cvs?|curriculum vitae|r[eé]sum[eé]s?)\b(?!-)"
    r"(?!\s+(?:of (?:the|each|every)|parser|builder|scanner|button|function|script|model|pipeline|class|app|website|page|grades?|"
    r"count\w*|size|words?|frequenc\w+|opener|shorter|longer|better|clearer|look|sound|fit)\b)", re.I)
_AR_LETTER = re.compile(_AR_ASK.pattern[:-len(_AR_NOUN)] + r"(?:ال)?(?:خطاب|سيرة\s+(?:ال)?ذاتية|سيرتي\s+الذاتية|رسالة\s+رسمية)")


def styled_deliverable(text: str) -> bool:
    """True when the message asks for a new deck or slide, report, memo, letter or CV, financial model or dashboard.

    styled_deliverable("Make a 10-slide pitch deck for investors")            -> True
    styled_deliverable("Make a slide that shows the TAM, SAM and SOM")         -> True
    styled_deliverable("Turn notes.docx into a presentation")                  -> True
    styled_deliverable("Sort score.xlsx by midterm1 into sorted_score.xlsx")   -> False (an edit of a file)
    styled_deliverable("Make the report in q3.docx shorter")                   -> False (the report exists)
    styled_deliverable("Add a chart of revenue to slide 3 of deck.pptx")      -> False (no new deliverable)
    """
    t = str(text or "").split(SEP)[0]
    named = bool(_FILE.search(t))
    t = _FILE.sub(" ", t)                     # "report.docx", "deck.pptx" are files, not deliverables
    if _ONE_SLIDE.search(t) and not code_first(t):
        return True
    if _LETTER.search(t) and not code_first(t):
        return True
    if _AR_ASK.search(t) or _AR_LEAD.search(t) or _AR_LETTER.search(t):
        return True
    # "Value Apple with a DCF in Excel" has no build verb, so the chat was told to write the model by hand: 317 calls,
    # 17 minutes and the $5 limit in the stress run "dcf". A valuation in a workbook is always a new model.
    if not named and valuation_job(t) and _MODEL_WORD.search(t):
        return True
    if not (_ASK.search(t) or (_LEAD.search(t) and not code_first(t))):
        return False
    return not (named and _OLD.search(t) and not _FRESH.search(t))


_MODEL_WORD = re.compile(r"\b(?:dcf|excel|xlsx|spreadsheet|workbook|model)\b", re.I)


# The output file named in the request: "make deck.pptx", "create budget.xlsx", "save it as q3.docx", "write report.pdf".
_OUT_FILE = re.compile(r"\b(?:make|create|build|write|produce|generate|prepare|draft|output|save(?:\s+it)?\s+as|named|called)"
                       r"\s+(?:a\s+|an\s+|the\s+|me\s+|new\s+)?[\"'`]?[\w][\w.()-]*\.(?:pptx?|docx?|xlsx|xlsm|pdf)\b", re.I)


_DECK_OUT = re.compile(r"\b(?:make|create|build|write|produce|generate|prepare|draft|output|save(?:\s+it)?\s+as|named|called)"
                       r"\s+(?:a\s+|an\s+|the\s+|me\s+|new\s+)?[\"'`]?[\w][\w.()-]*\.pptx?\b", re.I)
# a deck that does not exist yet, in the user's words ("a 6 slide deck", "a new presentation", "\u0639\u0631\u0636 \u0645\u0646 3 \u0634\u0631\u0627\u0626\u062d")
_DECK_NEW = re.compile(r"\b(?:a|an|new|another)\s+(?:[\w&-]+\s+){0,4}?(?:decks?|presentations?|slideshows?|power ?points?|pptx?)\b"
                       r"|\b(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|twelve)[- ]slides?\b|\u0639\u0631\u0636", re.I)
_DECK_ASK = re.compile(r"\b(?:decks?|presentations?|slides?|slideshows?|power ?points?|pptx|ppts?)\b", re.I)


def names_output(text: str) -> bool:
    """The request names the file to make ("Make deck.pptx, 4 to 6 slides ...", "make budget.xlsx: a 12-month
    budget"): a concrete file the agent builds itself, as Codex does."""
    return bool(_OUT_FILE.search(str(text or "").split(SEP)[0]))


def engines_wanted(text: str) -> bool:
    """Office direct offers the engines only for an open-ended styled deliverable: a new deck, report or model the
    user describes without naming the file ("Make a 10-slide pitch deck for investors"). Frozen round on 1c0b6df5,
    Office-7: pptx_chart ("Make deck.pptx, 4 to 6 slides ...") ran the slides engine for 33 and 84 calls, $0.27 of
    the arm's $0.39, where Codex built the deck by hand for $0.02; xlsx_budget ("make budget.xlsx: a 12-month
    budget") took 26 and 18 calls against Codex's 10 and 5. Both grade the same when built by hand.
    A deck is the exception: a new deck always goes to the slides engine, file name or not. Built by hand it skips the
    storyline, the checks, the rewrites and the fit, and that is what users got in the desktop app when they wrote
    "save it as board.pptx": text over its boxes, overlaps and no final check. A benchmark grade is not their deck."""
    if not styled_deliverable(text):
        return False
    t = str(text or "").split(SEP)[0]
    if _DECK_OUT.search(t) or _DECK_ASK.search(_FILE.sub(" ", t)):
        return True
    return not names_output(text)


_STMT = re.compile(r"\b(?:financial\s+)?statements?\b|\bfinancials\b|\bbalance\s+sheet\b|\bincome\s+statement\b|"
                   r"\bcash\s*flow\b|\bannual\s+report\b|\bscans?\b|\bscanned\b|\bp\s*&\s*l\b|القوائم|ميزانية", re.I)
_STMT_TO = re.compile(r"\b(?:spread|excel|xlsx|spreadsheet|workbook|sheet|dcf|model|valuation)\b", re.I)


_VALUE = re.compile(r"\b(?:dcf|valu(?:e|ation|ing)|fair\s+value|intrinsic\s+value|price\s+target|target\s+price|"
                    r"(?:what(?:'s|\s+is)|how\s+much\s+is)\s+.{1,60}\s+worth|worth)\b|تقييم|القيمة العادلة|القيمه العادله|قي?ّ?م\s+شرك|كم\s+(?:تساوي|قيمة|قيمه)", re.I)
_VALUE_NOT = re.compile(r"\b(?:value|values)\s+(?:(?:is|are|was|were)\s+)?(?:in|of|at)\s+(?:column|cell|row|the\s+(?:column|cell|row|field))|"
                        r"\bcells?\s+[A-Z]{1,3}\d+\b|"
                        r"\.(?:xlsx|xlsm|xls|docx?|pptx?|csv)\b|\b(?:deck|slides?|presentation)\b", re.I)


_DCF_BUILD = re.compile(r"\b(?:build|create|make|prepare|do|run|need|want|produce|put\s+together)\b.{0,80}\bdcf\b|"
                        r"\bdcf\b.{0,60}\b(?:of|for|on)\s+[A-Z]", re.I)
_FILE_OR_CELLS = re.compile(r"\.(?:xlsx|xlsm|xls|docx?|pptx?|csv)\b|\b(?:update|edit|change|fix|sort)\b|"
                            r"\b(?:value|values)\s+(?:in|of)\s+(?:column|cell|row)", re.I)


def valuation_job(text: str) -> bool:
    """A request to value a company, with or without its report ("value Oriental Weavers", "a DCF of Elsewedy",
    "what is CIB worth"). The chat moves to Hermes, which builds the model from fetch_financials and research_pack;
    the user names no tool. An edit to a workbook or deck the user already has is not one."""
    t = str(text or "").split(SEP)[0]
    if _DCF_BUILD.search(t) and not _FILE_OR_CELLS.search(t):     # "a DCF in Excel and a deck": still a valuation job
        return True
    return bool(_VALUE.search(t)) and not _VALUE_NOT.search(t)


_SHEET_ASK = re.compile(r"\b(?:dcf|valuation model|three[- ]statement|spreadsheet|workbook|excel|xlsx)\b", re.I)


def wants_workbook(text: str) -> bool:
    """The request is for an Excel model: a DCF or valuation, a three-statement model, or a spreadsheet by name. The
    first message of a chat decides it (UI-13: a DCF ask that ended on a Word file named "spend")."""
    t = str(text or "").split(SEP)[0]
    return valuation_job(t) or statements_job(t) or bool(_SHEET_ASK.search(t) and _OFFICE_ASK.search(t))


def lacks_workbook(text: str, paths) -> bool:
    """An Excel model was asked for and no workbook was made: whatever else the turn wrote is not the result."""
    return wants_workbook(text) and not any(str(p).lower().endswith((".xlsx", ".xlsm", ".xls")) for p in paths or [])


_TS_TARGET = re.compile(
    r"\b(?i:three|3)[- ](?i:statement)(?:s)?\s+(?i:model|forecast|financial model)?\s*(?i:of|for|on)\s+"
    r"((?:[A-Z][\w&'.-]*)(?:\s+(?:[A-Z][\w&'.-]*|of|and|&)){0,4})"
    r"(?:\s*\(\s*([A-Za-z0-9]{1,8}(?:[.:-][A-Za-z]{1,4})?)\s*\))?")


def three_statement_target(text: str) -> tuple[str, str]:
    """(company, ticker) named in "build a three-statement model for Autodesk (ADSK)", else ("", "")."""
    m = _TS_TARGET.search(str(text or "").split(SEP)[0])
    if not m:
        return "", ""
    name = re.sub(r"\s+(?:in|the|a|an|for|using|with|and)$", "", m.group(1).strip(), flags=re.I).strip(" .,-")
    return (name, (m.group(2) or "").upper()) if len(name) >= 3 else ("", "")


def statements_job(text: str) -> bool:
    """A request to put a report's statements into Excel, or to build a DCF from a report or of a company ("spread
    these statements into Excel", "build a DCF from this report", "value Oriental Weavers"). Those go through
    fetch_financials and read_financials, which read scans and check every total, so the chat must offer them (not Codex's one command tool, which read the pages by shell OCR)."""
    t = str(text or "").split(SEP)[0]
    return bool(_STMT.search(t) and _STMT_TO.search(t)) or valuation_job(t)


_REVISIONS = re.compile(r"\b(?:track(?:ed)?[\s-]+changes?|track changes|redline|redlin(?:e|ing)|revision marks?)\b", re.I)
_COMMENTS = re.compile(r"\b(?:add|insert|leave|with)\s+(?:a\s+|the\s+)?comments?\b(?!\s+column)", re.I)
_WORD = re.compile(r"\.docx?\b|\bword\b|\bdocument\b|\bcontract\b|\bmemo\b|\bletter\b", re.I)

_FILL = re.compile(r"\b(?:fill(?:ing)?(?:\s+(?:in|out|up))?|complete|tick)\b[^.?!\n]{0,60}?(?:\bforms?\b|\btemplate\b|\bbox(?:es)?\b|\.docx\b|\.pdf\b)|"
                   r"(?:املأ|املئي|عبئ|تعبئة|ملء)[^.؟!\n]{0,40}(?:النموذج|الاستمارة|نموذج|استمارة)", re.I)


def wants_revisions(text: str) -> bool:
    """Word tracked changes or comments: edit_office_file writes real revisions (w:ins / w:del wrapping runs) and
    comments. Office-7 on 59e49c8b: docx_tracked written by hand put <w:ins/> inside run properties, which Word does
    not accept or reject as a change; with edit_office_file's tracked_replace it passed 2/2 on 38f57ffb. A form to fill in counts too: fill_form knows its cells, tick boxes and PDF
    fields, and python-docx sees neither content controls nor PDFs."""
    t = str(text or "").split(SEP)[0]
    return bool(_REVISIONS.search(t) or _FILL.search(t) or (_COMMENTS.search(t) and _WORD.search(t)))   # not "add a comment column"


SHEET_SOURCES = (".xlsx", ".xlsm", ".xls", ".csv")
_SHEET_NAME = re.compile(r"(?<![\w.()-])[.()-]*(\w[\w.()-]*\.(?:xlsx|xlsm|xls|csv))\b", re.I)   # linear, as _FILE
# A name the request gives to the output, not a source: "save it as x.xlsx", "into x.xlsx", "output x.xlsx".
_OUT_CUE = re.compile(r"\b(?:as|into|output(?:\s+(?:to|it\s+(?:to|as)))?|named|called)\s*[\"'`]?\s*$", re.I)


def _named_sources(request: str, files=(), workdir=None) -> list[str]:
    """Workbook or CSV names in the request that are real inputs: a file handed in (`files`) or one that exists under
    workdir, and not the output's name ("save it as apple_valuation.xlsx", "into sorted.xlsx")."""
    t = str(request or "").split(SEP)[0]
    given = {Path(str(f)).name.lower() for f in files or []}
    out = []
    for m in _SHEET_NAME.finditer(t):
        if _OUT_CUE.search(t[max(0, m.start(1) - 40):m.start(1)]):
            continue
        name = m.group(1)
        if name.lower() in given or (workdir and (Path(workdir) / name).is_file()):
            out.append(name)
    return out


def derive_job(request: str, files=(), workdir=None) -> bool:
    """An engine job that edits or derives from an existing workbook: a workbook or CSV is an input (handed in, or
    named in the request and present under workdir) and the request does not ask for a model, dashboard, report or
    deck. A build that uses an input ("a DCF valuation using financials.xlsx") is never a derive job."""
    if styled_deliverable(request):
        return False
    return any(Path(str(f)).suffix.lower() in SHEET_SOURCES for f in files or []) or \
        bool(_named_sources(request, files, workdir))


_NAMED_SHEET = re.compile(r"\b(?:sheet|tab|worksheet)s?\s+(?:called\s+|named\s+|titled\s+)?[\"'`‘“][^\"'`’”\n]{1,31}"
                          r"[\"'`’”]|[\"'`‘“][^\"'`’”\n]{1,31}[\"'`’”]\s+(?:sheet|tab|worksheet)\b|"
                          r"\b(?:sheet|tab|worksheet)\s+(?:called|named|titled)\s+\w", re.I)

# A list, a table or a simple summary: one sheet with the data first. A forecast, a budget with assumptions or
# scenarios is a model and keeps the model structure (Cover, Inputs, Calc, Outputs, Checks). Maya's Flowers: a price
# list for 12 bouquets came back with those five tabs, a formula legend and range columns, opening on the Cover.
_MODEL_ASK = re.compile(r"\b(?:models?|forecasts?|projections?|budgets?|scenarios?|sensitivit(?:y|ies)|assumptions?|"
                        r"what[- ]if|dcf|lbo|valuations?|comps|precedents?|three[- ]statements?|3[- ]statements?|"
                        r"p&l|profit and loss|income statements?|balance sheets?|cash ?flows?|npv|irr|break[- ]?even|"
                        r"amorti[sz]ation|loan|mortgage|pricing model|unit economics|cap table|waterfall|"
                        r"financials?)\b", re.I)
_TABLE_ASK = re.compile(r"\b(?:lists?|listing|tables?|price ?lists?|menus?|catalogu?es?|inventor(?:y|ies)|rosters?|"
                        r"directory|directories|registers?|logs?|trackers?|checklists?|contacts?|schedules?|rotas?|"
                        r"timetables?|summar(?:y|ies)|totals?|one row (?:per|for each)|each row|columns?)\b", re.I)


def table_job(request: str) -> bool:
    """The request asks for a list, a table or a simple summary, not a model: the sheets engine builds one sheet with
    the data first and at most a totals row.

    table_job("make a price list for 12 bouquets with name, size and price")   -> True
    table_job("a staff contact list with name, phone and email")                -> True
    table_job("Build a 12-month budget for a coffee shop with assumptions")     -> False (a model)
    table_job("a 3-year revenue forecast with scenarios")                       -> False
    """
    t = str(request or "").split(SEP)[0]
    return bool(_TABLE_ASK.search(t)) and not _MODEL_ASK.search(t)


def asks_for(request: str) -> set[str]:
    """What an edit request asks for outright that an edit otherwise never does: a "cover" or "checks" tab, a "title"
    row above the header, or to "rename" sheets."""
    t = str(request or "").lower()
    out = set()
    # A sheet the request names ("one sheet 'Summary'", "a tab called Totals") is a rename it asks for. priya018:
    # "a summary workbook ... One sheet 'Summary'" was checked as an edit of rooms.xlsx, the checker refused the new
    # name, and the sheet stayed "Rooms".
    if re.search(r"\brenam", t) or _NAMED_SHEET.search(str(request or "")):
        out.add("rename")
    if re.search(r"\bcover\s*(?:sheet|tab|page)\b", t):
        out.add("cover")
    if re.search(r"\b(?:checks?|error[- ]checks?|integrity checks?)\s*(?:sheet|tab)\b", t):
        out.add("checks")
    if re.search(r"\b(?:title|heading) (?:row|line)s?\b|\b(?:add|insert|put|place|include|write|give it|create|"
                 r"make)(?:\s+[\w'-]+){0,2}?\s+(?:title|heading)s?\b|\btitle (?:it|the (?:sheet|table|tab|workbook|"
                 r"report))\b|\bwith (?:a|the) (?:title|heading)\b|\b(?:a|the) (?:title|heading) (?:at|above|on top|"
                 r"across|over)\b", t):
        out.add("title")
    return out


# The office file a request is about: Word, Excel, PowerPoint or PDF. A CSV counts only when the request also asks for
# an office file ("turn sales.csv into a workbook"): a CSV on its own is data work any agent does.
_OFFICE_NAME = re.compile(r"(?<![\w.()-])[.()-]*\w[\w.()-]*\.(?:xlsx|xlsm|xls|docx?|pptx?|pdf|od[tsp])\b", re.I)
_CODE_NAME = re.compile(r"(?<![\w.()-])[.()-]*\w[\w.()-]*\.(?:py|js|mjs|ts|tsx|jsx|rb|go|rs|java|kt|cs|cpp|cc|c|h|"
                        r"php|sh|ps1|sql|ipynb)\b", re.I)
_CODE_ASK = re.compile(r"\b(?:bug|stack ?trace|traceback|exception|unit tests?|pytest|refactor|function|class|module|"
                       r"script|repo(?:sitory)?|endpoint|api|library|parser|compile)\b", re.I)
# Words that make a request about code even when it names an office file (release review, 0.0.18: "fix the bug where
# report.xlsx export crashes", "Add support for .pptx uploads in the upload handler", "add a slide-in animation to the
# sidebar component" all went to Work and out of the Code chat). The office file there is what the code reads or
# writes, not the deliverable. A sheet function ("the VLOOKUP function", "an Excel function") is not code.
_CODE_WINS = re.compile(
    r"\b(?:bugs?|buggy|stack ?traces?|tracebacks?|pytest|unit tests?|refactor\w*|implement\w*|importers?|exporters?|"
    r"handlers?|components?|carousels?|animations?|animated|endpoints?|codebase|repo(?:sitory)?|compil\w+|parsers?|"
    r"crash(?:es|ed|ing)?|regressions?|frontend|backend|middleware|"
    r"(?:failing|broken|flaky|integration|e2e|end-to-end) tests?|tests? (?:fail\w*|pass\w*|suite)|"
    r"(?:write|add|run|fix) (?:a |the |some )?tests?|"
    r"(?:to|in|into|from|for|of) (?:the|our|my|this) (?:web ?)?app(?:lication)?|"
    r"(?:pdf|excel|xlsx?|csv|docx?|word|pptx?|powerpoint)\s+(?:export|import|upload|download)(?:s|ing)?"
    r"(?!\s+(?:of|the|this|it|my|a)\b)|"
    r"(?:pdf|excel|xlsx?|csv|docx?|word|pptx?|powerpoint)\s+(?:support|feature|button|endpoint))\b"
    r"|\w+\.(?:xlsx|xls|docx|pptx|pdf)\s+(?:export|import|upload)(?:s|er|ing)?\b(?!\s+(?:of|the|this|it|my|a)\b)"
    r"|(?<![\w./\\-])(?-i:[a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?![\w.])"      # generate_report, a code identifier
    r"|(?-i:\b[a-z_][a-z0-9_]*\(\))", re.I)
_CODE_FUNCTION = re.compile(r"\bfunctions?\b", re.I)
_SHEET_FUNCTION = re.compile(r"\b(?:excel|sheet|spreadsheet|workbook|formula|vlookup|xlookup|index|match|sumifs?|"
                             r"countifs?|averageifs?|if|sum|lookup)\s+functions?\b|\bfunctions?\s+in\s+(?:a |the )?"
                             r"(?:cell|column|row|sheet|formula)", re.I)
_OFFICE_SUFFIX = (".xlsx", ".xlsm", ".xls", ".docx", ".doc", ".pptx", ".ppt", ".pdf")
# A change to a deck, memo or workbook asked in words (Daniel, round 3: "Add two slides to the same deck ... Add short
# speaker notes to every slide too"): a doing verb a few words before an office deliverable.
_OFFICE_ASK = re.compile(r"\b(?:make|create|build|add|edit|update|change|write|draft|prepare|turn|convert|export|"
                         r"shorten|extend|insert|remove|delete|rewrite|redo|fix|restyle|rebrand|summari[sz]e)\b"
                         r"(?:\W+[\w&'-]+){0,8}?\W+(?:slides?|decks?|presentations?|speaker notes|memos?|"
                         r"spreadsheets?|workbooks?|word documents?|power ?points?|excel|pptx|ppts?|one[- ]pagers?|"
                         r"one[- ]page (?:summary|summaries|brief|briefs|overview|report)|"
                         r"exhibits?(?!\s+(?:[a-h]|\d{1,2}|[ivx]+|to)\b))\b", re.I)


def code_first(text: str) -> bool:
    """True when a request is about code even if it names an office file: "fix the bug where report.xlsx export
    crashes", "implement generate_report so it writes report.docx", "Add PDF export to the app". The file there is
    what the code reads or writes, so the request stays with the Code agent."""
    t = str(text or "").split(SEP)[0]
    if _CODE_WINS.search(t):
        return True
    return bool(_CODE_FUNCTION.search(t)) and not _SHEET_FUNCTION.search(t)


def about_code(text: str, office_file: bool = False) -> bool:
    """The request is about code: it names a code file or a thing only code has. office_file: it names an office file
    too, so a word like "script" or "class" alone does not decide."""
    t = str(text or "").split(SEP)[0]
    return bool(_CODE_NAME.search(t) or (_CODE_ASK.search(t) and not office_file) or code_first(t))


def office_work(text: str, files=()) -> bool:
    """The request's main input or output is an office file (xlsx, xls, docx, pptx, pdf, or a CSV made into one of
    them): meshpool Work is the engine for it. A request about code that only mentions such a file is not.

    office_work("Take rooms.xlsx ... make rooms-summary.xlsx with the areas and a total")   -> True
    office_work("Make a 10-slide pitch deck for investors")                                   -> True
    office_work("Turn sales.csv into a workbook with a chart")                                -> True
    office_work("make me a DCF for Edita")                                                    -> True (a valuation)
    office_work("clean this csv and chart revenue")                                           -> False (no office file)
    office_work("fix the bug in export.py that writes report.xlsx")                           -> False (code)
    office_work("Add support for .pptx uploads in the upload handler")                         -> False (code)
    """
    t = str(text or "").split(SEP)[0]
    if not t.strip():
        return False
    office_file = bool(_OFFICE_NAME.search(t)) or any(
        Path(str(f)).suffix.lower() in _OFFICE_SUFFIX for f in files or [])
    if about_code(t, office_file):
        return False
    if office_file or _OFFICE_ASK.search(t):
        return True
    if _DCF_BUILD.search(t) or valuation_job(t):
        # 0.0.34: "make me a DCF for Edita" names no file type, and went to an outside agent with no office tools,
        # which answered with a menu; a DCF or a valuation is a workbook, so it is office work
        return True
    try:
        from meshpool_harness import capabilities as CAP
        # a file type named outright ("the PDF", "an Excel file", "a PowerPoint"), or one asked for
        return bool(CAP.needs(t)) or any(rx is not None and rx.search(t) for rx in CAP._STRONG_RX.values()) or (
            bool(_SHEET_NAME.search(t)) and bool(re.search(r"\b(?:workbooks?|spreadsheets?|excel)\b", t, re.I)))
    except Exception:  # noqa: BLE001
        return False


# Phase 2 (release report, Nov 2026): after the first slide, "fix the funnel", "I don't want any gray text ever, and
# make the funnel look better", "the numbers don't add up" and "make it look like think-cell" were done by patching
# shapes with python-pptx (or redrawing a picture) and the slide broke a little more each round. A follow-up like that,
# in a chat whose deck the slides engine built, is a revision of that deck: revise_slides rebuilds the slides with the
# engine and reruns its checks. These words are a hint: what the model is told and offered in a chat with a deck does not
# depend on them (deck_state.py).
_REVISE_ASK = re.compile(
    r"\b(?:fix|change|edit|redo|re-?do|rework|rebuild|re-?build|improve|update|adjust|tweak|move|resize|re-?size|align|"
    r"recolou?r|swap|replace|remove|drop|shorten|simplify|clean ?up|tidy|polish|restyle|correct|"
    r"make (?:it|the|this|them|that|everything|all|each|every)\b|"
    r"looks? (?:better|cleaner|nicer|bad|off|wrong|weird|cluttered|busy|like)|"
    r"(?:don'?t|do not|never) (?:want|like|use|need)|(?:no|without|any) (?:gr[ae]y|grey)|"
    r"(?:does|do)(?:n'?t| not) (?:look|make sense|add up|match|reconcile|fit|line up|align)|"
    r"(?:numbers?|figures?|maths?|totals?|values?) (?:are|is) (?:wrong|off|inconsistent)|"
    r"overlap\w*|misalign\w*|cut off|too (?:big|small|busy|dense|small|long|much|many|wide|narrow|light|dark)|"
    r"think-?cell|mckinsey|bigger|smaller|wider|narrower|bolder|lighter|darker|ugly|messy|cramped|"
    # p3 battery: "add a percentage bracket for the total change" went to make_deck and left "deck (2).pptx" beside
    # the deck, with no bracket drawn: adding a mark to the built slide is a revision too
    r"add|insert|include|show|put|label|annotate|highlight|mark)\b", re.I)
_REVISE_THING = re.compile(
    r"\b(?:slides?|decks?|funnel|charts?|titles?|text|fonts?|colou?rs?|arrows?|bars?|circles?|labels?|numbers?|"
    r"figures?|layout|bands?|tiers?|TAM|SAM|SOM|legend|axis|footnotes?|sources?|take-?away|spacing|alignment|"
    r"gr[ae]y|it|this|that|everything|look|brackets?|percent(?:age)?s?|totals?|change|differences?|deltas?|cagr|"
    r"growth|arrows?|callouts?|gantt|milestones?|icons?|names?|roles?|units?|segments?|series)\b", re.I)
# New slides for the deck ("add a slide on pricing", "add two slides about hiring") are add_slides, not a revision. What makes
# a slide new is the little word before it ("a", "another", "one more", "new") or, in Arabic, that it has no "the": "add a
# slide", "I need another slide", "put in a pricing slide". "The slide on pricing", "slide 3" and "each slide" are there already.
# "I need two slides merged into one", "I want a slide deleted": slides that are there. "Two slides made" and "added" are new ones, and so
# is every slide after "add": what stands behind it is what the new one is about ("add a slide on costs cut last year").
_DONE = (r"(?:deleted|removed|dropped|merged|combined|joined|swapped|switched|reordered|re-?arranged|moved|cut|hidden|split|shortened|simplified|translated|fixed|corrected|cleaned|"
         r"changed|updated|edited|revised|reworked|redone|redesigned|resized|renamed|restyled|exported|printed|checked|gone|out|off|shorter|longer|lighter|darker|bigger|smaller|simpler|clearer)")
_DONE_TO = (rf"(?!\s+(?:(?:to )?(?:be|get|being) |all |both )?{_DONE}\b|\s+(?:on|about|with) \w+ (?:(?:to )?(?:be|get|being) {_DONE}|(?:merged|combined|joined) in(?:to)?)\b)")
_AFTER = r"(?![\w'])(?![\s#-]*[\d٠-٩])(?!\s+by slide\b)(?!\s+(?:numbers?|deck|pack|show|master|transitions?|titles?|notes?|layouts?|size)\b)(?!-\w)"
_SLIDE_END = _DONE_TO + _AFTER
_NEW_SLIDE = r"slides?" + _AFTER
# "two slides at most", "a slide missing": how many there are, not one to make
_COUNTED = r"(?!\s+(?:at (?:the )?(?:very )?most|max(?:imum)?|tops|or (?:less|fewer)|in (?:total|all)|missing|too (?:many|few)|long)\b)"
_NEXT = r"(?!(?:to|on|onto|in|into|of|for|from|with|at|under|each|every|all|both|this|that|these|those|slides?)\b)[\w&'%-]+"
# a slide the deck has, wished better: "the deck should have a clearer first slide"
_WISHED = r"(?!(?<!new )(?<!another )(?<!extra )(?:first|different|better|clearer|cleaner|nicer|stronger|simpler|shorter|lighter|darker|bolder|bigger|smaller)\b)" + _NEXT
_NEW = r"(?:an?|one|two|three|some|a (?:few|couple of)|another|(?:one |two |three |a few |some )?(?:more|extra|additional|new|further)|an? (?:extra|additional|new|further|second))"
_PUT = r"(?:in|also|me|us|please|just|quickly|maybe|back|there)"
_ADD_WORD = r"(?:add(?:ing)?|insert(?:ing)?|append(?:ing)?|includ(?:e|ing))"
_ADD_EN = re.compile(
    rf"\b{_ADD_WORD}(?:\W+{_PUT})*(?!\W+(?:the|my|our|your|these|those|all|his|her|their)\W+slides\b)(?:\W+(?!no\b){_NEXT}){{0,5}}?\W+(?<!\w-){_NEW_SLIDE}|"                              # add (two pricing) slides
    rf"\b{_ADD_WORD}(?:\W+{_PUT})*\W+(?:an?|another|(?:an? )?new)\W+slide[\s#-]*\d+(?!\w)(?!\s+(?:titles?|notes?|numbers?|layouts?)\b)|"             # "a slide 4": its place
    rf"\bas (?:an?|another|one) (?:new|extra|additional|separate|second|further|more) slide{_AFTER}|"
    rf"\b(?:extend|expand|complete|finish|end|close|open|start|begin|round off|top off)(?:ing)? (?:the|this|that|my|our|it)(?: [\w-]+)?(?: off)? with\W+{_NEW}(?:\W+{_WISHED}){{0,3}}?\W+(?<!\w-){_NEW_SLIDE}|"
    rf"\bfollow(?:ed)? (?:\w+ ){{0,3}}?(?:slide \d+ |slide |it |that |this )(?:up )?(?:with|by)\W+{_NEW}(?:\W+{_NEXT}){{0,3}}?\W+(?<!\w-){_NEW_SLIDE}|"
    rf"\b(?:way|possible) to (?:get|have)\W+{_NEW}(?:\W+{_NEXT}){{0,3}}?\W+(?<!\w-){_NEW_SLIDE}|"
    rf"\bslides (?:as (?:they are|is)|unchanged|untouched|alone|the same)\b[^.!?\n]{{0,25}}?\b{_ADD_WORD}(?:\W+{_PUT})*\W+(?:(?:one|another)(?: more| new)?|a new one|another one) (?:about|on|for|with|showing)\b|"
    rf"\b(?:put|throw|slip|drop|squeeze|fit|stick|work)(?:ting|ing)?(?:\W+{_PUT})*\W+{_NEW}(?:\W+{_NEXT}){{0,3}}?\W+(?<!\w-)slides?{_SLIDE_END}|"
    rf"\b(?:needs?|wants?|would like|'d like|give|(?:can|could|may|let'?s|should) (?:i|we|you)? ?(?:have|get|do|use)|(?:is|are) missing|misses|lacks|want to see|"
    rf"there (?:should|must|ought to|has to|needs to|could) be|(?:should|must|ought to|has to|needs to|could) (?:have|include|contain))"
    rf"(?:\W+(?:{_PUT}|to (?:add|have|see|make)|it to have))*\W+(?!one\W+(?!more|extra|additional|new|further)){_NEW}(?:\W+{_WISHED}){{0,3}}?\W+(?<!\w-)slides?{_COUNTED}{_SLIDE_END}|"
    # "make a slide" alone may be a deck of one: it is this deck's when it says "another", or names the deck
    rf"\b(?:make|create|do|build|write|draft|prepare|design)(?:\W+{_PUT})*\W+(?:another|(?:an? |one |two |three |some |a few )?(?:more|extra|additional|new|further))"
    rf"(?:\W+{_NEXT}){{0,3}}?\W+(?<!\w-)slides?{_SLIDE_END}|"
    rf"\b(?:make|create|do|build|write|draft|prepare|design)(?:\W+{_PUT})*\W+{_NEW}(?:\W+{_NEXT}){{0,3}}?\W+(?<!\w-)slides?{_SLIDE_END}[^.!?\n]{{0,80}}?"
    rf"\b(?:in|to|for|into|at the end of) (?:the|this|that|my|our) (?:[\w-]+ )?(?:deck|presentation|slides)\b|"
    # no verb at all: "new slide: pricing", "one more slide on pricing, please"
    rf"(?:^|[.!?\n:;,])\W*(?:(?:hi|hey|hello|ok|okay|and|also|please|pls|then|so|maybe|plus|how about|what about|why not)\W+)*"
    rf"(?:another|(?:one |two |three |a few |an? )?(?:more|extra|additional|new|further))(?:\W+{_NEXT}){{0,2}}?\W+slides?{_SLIDE_END}|"
    rf"^\W*(?:(?:hi|hey|hello|ok|okay|also|please|pls|then|maybe|plus|how about|what about)\W+)*an?\W+(?:{_NEXT}\W+)?slide{_SLIDE_END}\W+(?:about|on|for|with|showing|that|comparing)\b|"
    r"^\W*slides? (?:about|on|for|showing|comparing) (?:(?!(?:is|are|was|has|have|needs?|should|must|can|looks?|to|and|but)\b)[\w&'%-]+\W+){1,6}(?:please|pls|plz)\W*$", re.I)
_FR_NEW = r"(?:une?|deux|trois|encore une?|une? autre|une? nouvelle|(?:une? )?(?:nouvelle|deuxi[eè]me)|quelques|des)"
_FR_SLIDE = r"(?:diapos?(?:itives?)?|slides?|planches?|transparents?)(?!\w)(?![\s#-]*\d)"
_ADD_FR = re.compile(
    rf"\b(?:r?ajout\w{{1,4}}|ins[eéè]r\w{{1,3}}|int[eéè]gr\w{{1,3}}|mets|mett\w{{2,3}}|glisse[rz]?|faudrait|faut|besoin d(?:'|e )|veux|voudrais|voulons|aimerais|manque)"
    rf"(?:[ -](?:moi|nous|y|aussi|donc|juste))*\W*\b{_FR_NEW} (?:(?!(?:titre|note|image|ligne|logo)\b)[\w'-]+ ){{0,2}}?{_FR_SLIDE}|"
    rf"(?:^|[.!?\n;,])\W*(?:(?:et|aussi|svp|bonjour|alors)\W+)*(?:encore une|(?:une )?nouvelle|une autre) {_FR_SLIDE}|"
    rf"\b(?:r?ajout\w{{1,4}}|ins[eéè]r\w{{1,3}}) (?:moi |nous )?une (?:nouvelle )?(?:diapo(?:sitive)?|slide|planche) \d+ (?:sur|avec|pour)\b", re.I)
# After _letters(): one form for the letters people write in several ways. "شريحة" without "the" is a new one.
_AR_SLIDE = r"(?:شريحه|شريحتين|شرائح|شرايح|سلايد(?:ات|ين|ز)?|slides?)" + _SLIDE_END + r"(?!\s*رقم)"
_AR_MORE = r"(?:زياده|زياد|جديد(?:ه|تين)?|اضافي(?:ه|تين)?|اخري|تاني(?:ه)?|ثاني(?:ه)?|كمان|ايضا|برضو|بعد)"
_AR_STEP = r"(?!(?:في|علي|عن|من|الي|لكل|كل|تحت|فوق|داخل|بكل|جوه|جميع)\b)(?!ل(?:ل|كل)\w)\w+"
_ADD_AR = re.compile(
    rf"(?<!\w)[وف]?(?:ا?ضيف|ا?ضف|تضيف|نضيف|اضافه|زو?د|زيد|تزود|نزود|ادرج|تدرج|ادخل|ضم|الحق|add)(?:وا?|ي|لي|لنا|و?لي)?(?:\s+{_AR_STEP}){{0,2}}?\s+(?:ال)?{_AR_SLIDE}|"
    rf"(?<!\w)[وف]?(?:حط|تحط|ضع|تضع|خلي|محتاج(?:ه|ين)?|احتاج|نحتاج|بحتاج|عايز(?:ه|ين)?|عاوز(?:ه|ين)?|ابغي?|نبغي?|ابي|نبي|اريد|نريد|بدي|بدنا|ودي|ناقص(?:ه|نا)?|لازم|ممكن|اعطني|اعطيني|هات)(?:ي|لي|لنا)?"
    rf"(?:\s+{_AR_STEP}){{0,2}}?\s+{_AR_SLIDE}(?!\s+ال\w)|"
    rf"(?<!\w)[وف]?(?:ا?عمل|تعمل|نعمل|سوي?|تسوي|انشئ|انشيء|ا?كتب|جهز|صمم|حضر)(?:ي|لي|لنا)?(?:\s+{_AR_STEP}){{0,2}}?\s+{_AR_SLIDE}\s+(?:\w+\s+)?{_AR_MORE}(?!\w)|"
    rf"(?:^|[.!؟?\n:;،,])\W*(?:و\s*)?(?:{_AR_MORE}\s+)?{_AR_SLIDE}\s+{_AR_MORE}(?!\w)|(?:^|[.!؟?\n:;،,])\W*(?:و\s*)?{_AR_MORE}\s+{_AR_SLIDE}|"
    rf"(?<!\w)[وف]?(?:ا?ضيف|ا?ضف|تضيف|نضيف|اضافه|زو?د|زيد|تزود|نزود|ادرج|تدرج|ادخل)(?:ي|لي|لنا)?\s+(?:شريحه|سلايد|slide)\s*(?:رقم\s*)?[\d٠-٩]+\s+(?:عن|حول|بخصوص|فيها|فيه|تشرح|توضح)(?!\w)", re.I)
# "Don't add a slide, just shorten slide 3", "how do I add a slide?", "should we add another slide?"
_ADD_NOT = re.compile(r"(?<!why )\b(?:do(?:n'?t| not)|never|without|no need (?:to|for)|instead of|rather than|not|no|(?:ne|n')\s*\w+ pas|sans)\b(?!\W+(?:only|just)\b)[^.!?;,\n]{0,40}?"
                      r"\b(?:slides?|diapos?(?:itives?)?)\b|(?<!\w)(?:لا|ما|بدون|بلا|من غير|مش|مو)\s+(?:\w+\s+){0,3}?(?:شريحه|شرائح|سلايد\w*)", re.I)
_ADD_ASKS = re.compile(r"^\W*(?:(?:hi|hey|hello|ok|okay|so|and|please)\W+)*(?!(?:is|was) (?:it (?:\w+ )?(?:possible|ok|okay|fine|feasible)|there (?:a|any) way)\b[^?]*? to\b|are you able to\b)(?:what(?! about\b)|why(?! (?:not|don'?t)\b)|how(?! about\b)|where|when|who|which|is|are|was|does|do (?:i|we|you think)|did|has|have|"
                       r"should|explain|comment|pourquoi|combien|est-ce qu'il y a|كيف|ازاي|هل (?:يوجد|هناك|في|فيه)|ليش|ليه|لماذا|كم|ما هي|ماذا|ايش|وين|اين|فين)(?!\w)[^.!?؟\n]*[?؟]?\s*$", re.I)
_ALMOST = {"slide": ("slide", "slides"), "page": ("page", "pages"), "add": ("add",), "insert": ("insert",), "another": ("another",)}
_REAL = {"side", "sides", "slice", "slices", "slicer", "slime", "glide", "glides", "slider", "sliders", "sliced", "bride", "pride", "guide", "slit", "slip", "sled", "solid", "ideas",
         "asides", "aside", "inset", "insets", "invert", "inserts", "inserted", "dad", "and", "dada", "other", "others", "mother", "bother", "idle", "sidle", "elide", "deals", "leads", "ideal",
         "paige", "pager", "pagers", "paged", "gape", "gapes", "pare", "pace", "paces"}
_SENT_DECK = re.compile(r"\.(?:pptx?|pptm|potx|pdf)(?![\w])", re.I)
_THIS_DECK = re.compile(r"\b(?:the|this|that|my|our|same) (?:[\w-]+ )?(?:deck|presentation|slides|slideshow|power ?point)\b|\b(?:la|cette|ma|notre) pr[eé]sentation\b|"
                        r"(?<!\w)(?:هذا |هذه |هاد |نفس )?(?:ال|لل|بال|عال)(?:عرض|بريزنتيشن|برزنتيشن|بوربوينت|شرائح|شرايح|ديك)(?!\w)", re.I)


def _letters(text: str) -> str:
    """Lower case, a straight apostrophe, one form for Arabic letters people write in several ways, no vowel signs."""
    t = re.sub(r"[\u064b-\u0652\u0640]", "", text.lower())
    return t.translate(str.maketrans("أإآٱةىی\u2019\u2018", "ااااهيي''"))


def _spelled(t: str) -> str:
    """The few words this looks for, spelled right: "ad a slied", "isnert anohter sldie"."""
    from difflib import SequenceMatcher
    words = re.findall(r"(?<![\w./\\-])[a-z]{2,9}(?![\w./\\-])", t)
    put = {}
    for w in dict.fromkeys(words):
        if w in _REAL or w in ("slide", "slides", "page", "pages", "add", "insert", "another"):
            continue
        for right, forms in _ALMOST.items():
            hit = next((f for f in forms if sorted(f) == sorted(w) or right != "add" and w[0] == f[0] and SequenceMatcher(None, f, w).ratio() >= 0.85), "")
            if hit or right == "add" and re.fullmatch(r"ad|aad|addd|ads(?= a)|ading|adding", w):
                put[w] = hit or right
                break
    if put.get("ad") and not re.search(r"\bad\W+(?:in\W+)?(?:an?|one|two|another|some|new|more|slides?|pages?)\b", re.sub(r"[a-z]+", lambda m: put.get(m[0], m[0]) if m[0] != "ad" else "ad", t)):
        put.pop("ad")                                      # "an ad for the new store"
    return re.sub(r"(?<![\w./\\-])[a-z]{2,9}(?![\w./\\-])", lambda m: put.get(m[0], m[0]), t) if put else t


def new_slides(text: str) -> bool:
    """The words ask for slides that are not there yet, whatever deck they are for: "can you add one more slide on
    pricing", "new slide: pricing", "أضف شريحة عن التسعير", "ajoute une diapositive". Not a change to a slide that is
    there ("make the pricing slide shorter", "add a chart to slide 3"), a question, or "don't add a slide"."""
    t = _spelled(_FILE.sub(" ", _letters(MF.without_note(str(text or "").split(SEP)[0])[:6000])))
    if not re.search(r"slide|diapo|planche|transparent|شريح|شراي?ئ?ح|سلايد", t):
        return False
    t = _ADD_NOT.sub(" ", t)
    for part in re.split(r"(?<=[.!?؟\n])\s+|\n", t):
        if not _ADD_ASKS.match(part) and (_ADD_EN.search(part) or _ADD_FR.search(part) or _ADD_AR.search(part)):
            return True
    return False


_SLIDE_WORD = re.compile(r"\b(?:slides?|diapos?(?:itives?)?|planches?|(?:un|des|les?|ces?|du|aux?)\s+transparents?)\b|(?<!\w)\w{0,3}(?:شريحه|شريحتين|شرائح|شرايح|سلايد\w{0,3})(?!\w)")


def may_add_slides(text: str, deck="") -> bool:
    """A deck is there and the message speaks of slides: add_slides goes to the model beside the tools that change a slide, and the model says
    which one the words ask for. new_slides() told them apart by lists of words, and each round of reviews found requests on both sides that
    it got wrong ("pricing slide after slide 4 please"). It is only asked where a wrong answer costs nothing."""
    full = str(text or "").split(SEP)[0]
    own = MF.without_note(full)
    if code_first(own) or not _SLIDE_WORD.search(_spelled(_FILE.sub(" ", _letters(own[:6000])))):
        return False
    return bool(deck) or bool(_SENT_DECK.search(own)) or any(sent_deck(names) and not _report(names, own) for names in MF.lists(full))


def sent_deck(names: list) -> str:
    """The first of these files that can be a deck: PowerPoint, or a PDF; "" for none."""
    return next((n for n in names if _SENT_DECK.search(n[-6:])), "")


def _report(names: list, asked: str) -> bool:
    """The decks among these files are PDFs that are there, and none of them is slides: a contract, a report."""
    from meshpool_harness import pdf_kind
    decks = [n for n in names if _SENT_DECK.search(n[-6:])]
    if not decks or any(not n.lower().endswith(".pdf") for n in decks):
        return False
    there = [Path(n) for n in decks[:6]]
    return all(p.is_absolute() and p.is_file() and pdf_kind.kind(p, asked).kind == "report" for p in there)


def adds_slides(text: str, deck="") -> bool:
    """New slides for a deck the user has: "add a slide showing X" with the deck attached or named, as a PowerPoint file or as
    slides in PDF. deck: the deck of an earlier message, "" when there is none. add_slides keeps that deck's look. The owner,
    15 Dec 2026: "update this add a slide showing how meshpool is better than github copilot" with meshpool-deck.pptx
    attached got no deck tools, and the agent spent 13 minutes and three rebuilds finding a way to run the engine by hand."""
    full = str(text or "").split(SEP)[0]
    own = MF.without_note(full)
    if not new_slides(own) or code_first(own):
        return False
    if deck or _THIS_DECK.search(_letters(own)):
        return True
    return bool(_SENT_DECK.search(own)) or any(sent_deck(names) and not _report(names, own) for names in MF.lists(full))


# A page for a PDF that is there: the same ways to ask, with a page (or what fills one: an appendix, a clause) for the slide. "Add
# page numbers", "add a page break" and "add a table to page 3" are something else.
_AFTER_PAGE = (r"(?![\w'])(?!\s+by\s+page)(?!\s+(?:i|we) (?:should|must|need to|have to|ought to)\b)(?!\s+(?:references?|refs?|summar(?:y|ies)|overview|memo|numbers?|numbering|breaks?|borders?|headers?|footers?|titles?|margins?|colou?rs?|size|count|layouts?|setup|orientation|order|ranges?)\b)(?!-\w)")
_PAGE_END = _DONE_TO + _AFTER_PAGE


def _page(end: str) -> str:
    return (rf"(?:(?:one[- ]page )?(?:pages?(?![\s#-]*[\d٠-٩]){end}|(?<=new )page(?= \d)|summary(?= (?:to|in|into|for|at|on)\b))|cover (?:sheet|letter)s?(?!\w)|"
            rf"(?:appendix|appendices|annex(?:es|ures?)?|addend(?:um|a)|schedules?|clauses?|sections?){end})")


_PAGE = _page(_PAGE_END)
_FR_PAGE = r"(?:pages?(?! de garde num)|annexes?|clauses?|sections?)(?!\w)(?![\s#-]*\d)"
_AR_PAGE = (r"(?:صفح(?:ه|ات|تين)|(?:ملحق|ملاحق|غلاف|بند(?:ين)?|بنود|قسم(?:ين)?)|pages?)" + _PAGE_END + r"(?![\s#-]*[\d٠-٩])(?!\s*رقم)")
_NOT_A_PAGE = re.compile(r"(?<!\w)(?:و|ب|ل)?(?:ال)?(?:ارقام|رقم|ترقيم|فاصل|فواصل|حدود|هوامش|هامش|راس|تذييل|عنوان|عناوين|اخر|اول|نفس|كل|جميع|هذه|هاي|هذي)\s+(?:ال|لل)?صفح\w+")


_BESIDE_PAGE = re.compile(r"\b(?:before|after|behind|between|above|below|near|beside|next to|until|till|from)\s+(?:the\s+|this\s+|that\s+)?(?:\w+\s+)?"
                          r"(?:pages?|clauses?|sections?|schedules?|appendix|annex)\b")


def _of_pages(rx: re.Pattern, noun: str, page: str) -> re.Pattern:
    """A pattern for new slides, asking for pages of a document."""
    return re.compile(rx.pattern.replace(noun, page).replace("(?:deck|presentation|slides)", "(?:pdf|contract|agreement|report|document|doc|file|form|lease|letter|paper|"
                                                             "proposal|policy|statement|study)"), rx.flags)


_PAGES = (_of_pages(_of_pages(_ADD_EN, _NEW_SLIDE, _page(_AFTER_PAGE)), "slides?" + _SLIDE_END, _PAGE), _of_pages(_ADD_FR, _FR_SLIDE, _FR_PAGE), _of_pages(_ADD_AR, _AR_SLIDE, _AR_PAGE))
_PAGES = (re.compile(_PAGES[0].pattern.replace("slides?" + _COUNTED + _SLIDE_END, _PAGE).replace("slide" + _SLIDE_END, _PAGE).replace("slide" + _AFTER, _page(_AFTER_PAGE)), _PAGES[0].flags), *_PAGES[1:],
          re.compile(rf"\b{_ADD_WORD}(?:\W+{_PUT})*\W+(?:an?|another|(?:an? )?new)\W+page \d+ (?:about|on|with|for|showing)\b", re.I))
# "Give me a one page summary", "make me a page of notes on this": something to read, not a page of the document
_TO_READ = re.compile(r"\b(?:give|get|show|send|tell|write|make|do|create|prepare) (?:me|us)\W+(?:an?|one|two|some|a few)\W+(?!(?:new |extra |additional |further )(?:page|section|clause|appendix|annex|schedule)s?(?! of notes| of key| of highlights))"
                      r"(?![^.!?\n]*\b(?:at the (?:end|front|start|back)|in front|(?:after|before|behind) (?:page|clause|section|the)|(?:to|into|in) (?:the|this|my|our) (?:pdf|contract|agreement|document|file|lease|report)))[^.!?\n]*")
_NO_PAGES = re.compile(_ADD_NOT.pattern.replace(r"\b(?:slides?|diapos?(?:itives?)?)\b", r"\b(?:pages?|annex\w*|appendi\w+|clauses?|sections?)\b")
                       .replace("(?:شريحه|شرائح|سلايد\\w*)", "(?:صفح\\w+|ملحق|بند|قسم|غلاف)"), _ADD_NOT.flags)
_OTHER_FILE = re.compile(r"\.(?:docx?|xls[xmb]?|csv|pptx?|pptm|odt|rtf|md|txt|html?)(?!\w)", re.I)


def new_pages(text: str) -> bool:
    """The words ask for a page that is not there yet, whatever file it is for: "add a page about pricing", "insert an appendix after
    page 4", "أضف صفحة عن الأسعار", "ajoute une page". Not a question, page numbers, a change to a page, or "don't add a page"."""
    t = _spelled(_FILE.sub(" ", _letters(MF.without_note(str(text or "").split(SEP)[0])[:6000])))
    t = _BESIDE_PAGE.sub(" , ", _NOT_A_PAGE.sub(" . ", _TO_READ.sub(" . ", _NO_PAGES.sub(" ", t))))
    return any(not _ADD_ASKS.match(part) and any(rx.search(part) for rx in _PAGES) for part in re.split(r"(?<=[.!?؟\n])\s+|\n", t))


def adds_page(text: str, pdf="") -> bool:
    """A new page for a PDF the person has: attached or named here, or sent before (pdf). make_pdf(insert_into) puts it in. A slide
    asked for in a PDF that is a contract or a report is one too."""
    full = str(text or "").split(SEP)[0]
    own = MF.without_note(full)
    if code_first(own) or not (new_pages(own) or new_slides(own)):
        return False
    if re.search(r"\.pdf(?!\w)", full, re.I):
        return True
    return bool(pdf) and not _OTHER_FILE.search(full)


def pdf_slides(text: str) -> bool:
    """A PDF sent with this message is slides: its new page is a slide, and add_slides makes it."""
    from meshpool_harness import pdf_kind
    full = str(text or "").split(SEP)[0]
    there = [Path(n) for n in MF.paths(full) if n.lower().endswith(".pdf")]
    return any(p.is_absolute() and p.is_file() and pdf_kind.kind(p, MF.without_note(full)).kind == "deck" for p in there[:6])


_QUESTION_ONLY = re.compile(r"^\W*(?:what|why|how|where|when|who|which|is|are|does|do|can you explain)\b[^.!]*\?\s*$",
                            re.I)


def deck_followup(text: str, deck) -> bool:
    """True when a message in a chat with a built deck asks to change that deck ("fix the funnel", "no gray text",
    "the numbers don't add up", "make it look like think-cell"), not for a new deliverable, not about code, and not
    only a question. The chat's deck is passed in (deck: a path, or "" when the chat has none). False says nothing:
    "less text" and every Arabic ask is one too. Never decide from it what the model may do (deck_state.note)."""
    if not deck:
        return False
    t = str(text or "").split(SEP)[0].strip()
    if not t or code_first(t) or _QUESTION_ONLY.match(t):
        return False
    if styled_deliverable(t) and not re.search(r"\b(?:the|this|that|my|same)\s+(?:[\w-]+\s+)?(?:slide|deck)\b", t, re.I):
        return False                                       # "make a new deck on pricing": a new deliverable
    if new_slides(t) and not re.search(r"\b(?:to|on|in) (?:the |this |that )?slides?\b", t, re.I):
        return False
    return bool(_REVISE_ASK.search(t) and _REVISE_THING.search(t))


# A command that draws on a canvas of its own (PIL, cairo, an HTML-to-image tool), or with matplotlib. Opening, cropping or
# joining pictures that exist draws nothing (24 December 2026: reading a size was refused three times in one turn).
PICTURE_DRAW = re.compile(r"\bImageDraw\b|(\bmatplotlib\b|\bplt\.\w+\(|savefig\()|"
                          r"\bcairo\w*\b|\bhtml2image\b|\bimgkit\b|\bsvgwrite\b")
PICTURE_OUT = re.compile(r"\.(?:png|jpe?g|svg|webp|gif)\b|savefig\(|\.save\(", re.I)
# matplotlib that plots data, saved under a name that is not a slide's, is a chart; words and boxes on a figure are a page
_PLOTS_DATA = re.compile(r"\.(?:barh?|pcolor(?:mesh|fast)?|contourf?|hexbin|matshow|heatmap|violinplot|stem|eventplot|pie|hist2?d?|scatter|boxplot|fill_between|imshow|errorbar|step|(?!\w*subplot)\w*plot)\(")


def draws_slide_picture(command: str, asked: str, followup: bool = False) -> bool:
    """True when a turn that asks for a slide or deck (or changes the chat's built deck) runs a command that draws the
    slide as a picture with code, and the user did not ask for an image (release report, Nov 2026: the TAM/SAM/SOM
    slide was a PNG drawn with PIL). A chart for the memo or the page beside the deck is not one."""
    t = str(command or "")
    if not PICTURE_OUT.search(t):
        return False
    drawn = list(PICTURE_DRAW.finditer(t))
    chart = _PLOTS_DATA.search(t) and not re.search(r"(?i)slides?[ _-]?\d*\.(?:png|jpe?g|svg|webp|gif)\b", t)
    if not any(not m[1] or not chart for m in drawn):
        return False
    try:
        from meshpool_harness.agent import claims as CL
        return (followup or CL.asked_for_slides([asked])) and not CL.asked_for_graphics([asked])
    except Exception:  # noqa: BLE001
        return False
