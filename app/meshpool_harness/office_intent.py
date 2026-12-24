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


def styled_deliverable(text: str) -> bool:
    """True when the message asks for a new deck or slide, report or memo, financial model or dashboard.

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
    if _AR_ASK.search(t) or _AR_LEAD.search(t):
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


_TARGET = re.compile(
    r"\b(?i:dcf(?:\s+valuation)?|valuation|value|valuing|worth)\s+(?i:model\s+)?(?i:of|for|on)?\s*"
    r"((?:[A-Z][\w&'.-]*)(?:\s+(?:[A-Z][\w&'.-]*|of|and|&|for|de|al|el|co\.?|plc|inc\.?|ltd\.?|sa|ag|nv)){0,5})"
    r"(?:\s*\(\s*([A-Za-z0-9]{1,8}(?:[.:-][A-Za-z]{1,4})?)\s*\))?")
_NAME = r"((?:[A-Z][\w&'.-]*)(?:\s+(?:[A-Z][\w&'.-]*|of|and|&|de|al|el|co\.?|plc|inc\.?|ltd\.?|sa|ag|nv)){0,5})"
_TICK = r"(?:\s*\(\s*([A-Za-z0-9]{1,8}(?:[.:-][A-Za-z]{1,4})?)\s*\))?"
# "a DCF and an investment memorandum for Oriental Weavers": the company comes after the other things asked for
_TARGET_LATER = re.compile(r"\b(?i:dcf|valuation)\b[^.?!\n]{0,90}?\b(?i:of|for|on)\s+" + _NAME + _TICK)
# "make me an Autodesk DCF", "an Oriental Weavers (ORWE.CA) company DCF": the company before the word DCF
_TARGET_BEFORE = re.compile(_NAME + _TICK + r"(?:'s)?\s+(?i:company\s+|full\s+)?(?i:dcf|valuation)\b")
# "should my fund invest in Edita, the Egyptian F&B company": on a valuation request, the company being invested in
_TARGET_INVEST = re.compile(r"\b(?i:invest(?:ing|ment)?|stake|buy(?:ing)?|position)\s+(?i:in|into)\s+" + _NAME + _TICK)
_NOT_NAME = {"make", "build", "create", "prepare", "please", "do", "run", "need", "want", "give", "a", "an", "the", "full",
             "quick", "new", "simple", "detailed", "proper", "excel", "dcf", "i", "we", "can", "could", "hi", "hey", "my",
             "our", "company", "investment", "memo", "memorandum", "and"}
_TICKER_COUNTRY = {".CA": "Egypt", ".SR": "Saudi Arabia", ".AD": "UAE", ".DU": "UAE", ".KW": "Kuwait", ".QA": "Qatar"}


def valuation_target(text: str) -> tuple[str, str, str]:
    """(company, ticker, country) named in a valuation request ("a DCF of Edita Food Industries (EFID.CA) in Excel"),
    or ("", "", "") when no company is named. The ticker is the one in brackets; the country is read from its exchange
    suffix. Used to start the DCF engine with no model call; a miss only means the model builds it."""
    t = str(text or "").split(SEP)[0]
    for rx in (_TARGET, _TARGET_LATER, _TARGET_BEFORE, _TARGET_INVEST):
        m = rx.search(t)
        if not m:
            continue
        words = re.sub(r"\s+(?:in|the|a|an|for|using|with|and)$", "", m.group(1).strip(), flags=re.I).split()
        while words and words[0].lower().strip(".,") in _NOT_NAME:      # "Make", "Build" at the start of a sentence
            words.pop(0)
        name = " ".join(words).strip(" .,-")
        if len(name) >= 3 and name.lower() not in {"excel", "a dcf", "the", "dcf"} and name.lower() not in _NOT_NAME:
            break
    else:
        return "", "", ""
    tick = (m.group(2) or "").upper()
    country = next((c for suf, c in _TICKER_COUNTRY.items() if tick.endswith(suf)), "")
    if not tick:                                   # "EGX: EFID", "(EFID.CA)" anywhere in the request
        mt = _EXCH_TICK.search(t)
        if mt:
            tick = (mt.group(2) + _EXCH_SUFFIX[mt.group(1).upper()]).upper()
            country = country or _TICKER_COUNTRY.get(_EXCH_SUFFIX[mt.group(1).upper()], "")
        else:
            mt = re.search(r"\b([A-Z0-9]{2,8}\.(?:CA|SR|AD|DU|KW|QA))\b", t)
            if mt:
                tick = mt.group(1)
                country = country or next((c for suf, c in _TICKER_COUNTRY.items() if tick.endswith(suf)), "")
    if not country:                                # 0.0.33: "Egypt", "Egyptian", "in EGP" name the market too. The
        mc = _COUNTRY_WORD.search(t)               # Edita request said none of these to the router, the DCF engine
        if mc:                                     # was skipped and a free build left the DCF tab empty (12 Dec)
            country = _COUNTRY_OF[mc.group(1).lower()]
    return name, tick, country


_EXCH_SUFFIX = {"EGX": ".CA", "TADAWUL": ".SR", "ADX": ".AD", "DFM": ".DU", "BOURSA KUWAIT": ".KW", "QSE": ".QA"}
_EXCH_TICK = re.compile(r"\b(EGX|Tadawul|ADX|DFM|Boursa Kuwait|QSE)\s*[:\-]?\s*([A-Z0-9]{2,8})\b", re.I)
_COUNTRY_OF = {"egypt": "Egypt", "egyptian": "Egypt", "egp": "Egypt", "saudi": "Saudi Arabia",
               "saudi arabia": "Saudi Arabia", "sar": "Saudi Arabia", "uae": "UAE", "emirati": "UAE",
               "united arab emirates": "UAE", "aed": "UAE", "dubai": "UAE", "abu dhabi": "UAE", "kuwait": "Kuwait",
               "kuwaiti": "Kuwait", "kwd": "Kuwait", "qatar": "Qatar", "qatari": "Qatar", "qar": "Qatar"}
_COUNTRY_WORD = re.compile(r"\b(united arab emirates|saudi arabia|abu dhabi|egyptian|egypt|saudi|emirati|uae|dubai|"
                           r"kuwaiti|kuwait|qatari|qatar|EGP|SAR|AED|KWD|QAR)\b", re.I)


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


def wants_revisions(text: str) -> bool:
    """Word tracked changes or comments: edit_office_file writes real revisions (w:ins / w:del wrapping runs) and
    comments. Office-7 on 59e49c8b: docx_tracked written by hand put <w:ins/> inside run properties, which Word does
    not accept or reject as a change; with edit_office_file's tracked_replace it passed 2/2 on 38f57ffb."""
    t = str(text or "").split(SEP)[0]
    return bool(_REVISIONS.search(t) or (_COMMENTS.search(t) and _WORD.search(t)))   # not "add a comment column"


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
    if _CODE_NAME.search(t) or (_CODE_ASK.search(t) and not office_file) or code_first(t):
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
# engine and reruns its checks.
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
# New slides for the deck ("add a slide on pricing", "add two slides about hiring") are add_slides, not a revision.
_ADD_SLIDES = re.compile(r"\b(?:add|insert|include|append)\b(?:\W+[\w&'-]+){0,3}?\W+slides?\b(?![\s-]*\d)", re.I)
_QUESTION_ONLY = re.compile(r"^\W*(?:what|why|how|where|when|who|which|is|are|does|do|can you explain)\b[^.!]*\?\s*$",
                            re.I)


def adds_slides(text: str) -> bool:
    """New slides for a deck the user has: "add a slide showing X" with the deck attached or named. add_slides keeps
    that deck's look. The owner, 15 Dec 2026: "update this add a slide showing how meshpool is better than github
    copilot" with meshpool-deck.pptx attached got no deck tools, and the agent spent 13 minutes and three rebuilds
    finding a way to run the engine by hand."""
    full = str(text or "")
    t = full.split(SEP)[0]
    return bool(_ADD_SLIDES.search(t) and not code_first(t)
                and (re.search(r"\.pptx?\b", full, re.I) or re.search(r"\b(?:the|this|that|my|our)\s+(?:deck|presentation)\b", t, re.I)))


def deck_followup(text: str, deck) -> bool:
    """True when a message in a chat with a built deck asks to change that deck ("fix the funnel", "no gray text",
    "the numbers don't add up", "make it look like think-cell"), not for a new deliverable, not about code, and not
    only a question. The chat's deck is passed in (deck: a path, or "" when the chat has none)."""
    if not deck:
        return False
    t = str(text or "").split(SEP)[0].strip()
    if not t or code_first(t) or _QUESTION_ONLY.match(t):
        return False
    if styled_deliverable(t) and not re.search(r"\b(?:the|this|that|my|same)\s+(?:[\w-]+\s+)?(?:slide|deck)\b", t, re.I):
        return False                                       # "make a new deck on pricing": a new deliverable
    if _ADD_SLIDES.search(t) and not re.search(r"\b(?:to|on|in) (?:the |this |that )?slides?\b", t, re.I):
        return False
    return bool(_REVISE_ASK.search(t) and _REVISE_THING.search(t))


def deck_note(deck: str, root=None) -> str:
    """The hidden note that goes with a deck follow-up: the engine rebuilds the slides, nothing is patched by hand."""
    p = Path(str(deck))
    try:
        shown = str(p.relative_to(Path(root))) if root else str(p)
    except ValueError:
        shown = str(p)
    return (SEP + f"[meshpool] This message asks to change {p.name}, the deck the slides engine built in this chat. "
            f"Call revise_slides with deck \"{shown}\", the user's words as the request, and the slide numbers if the "
            "user named them. The engine rebuilds those slides in the same layout family, keeps this chat's style "
            "rules and runs its checks again. Do not move or recolour shapes with python-pptx or edit_office_file, "
            "and do not draw a picture of the slide; only a plain typo fix may use edit_office_file. Then say what "
            "changed and what the checks found.")


# A command that draws with code: on a canvas of its own (PIL, cairo, an HTML-to-image tool), or a chart (matplotlib).
_CANVAS = re.compile(r"\bImageDraw\b|\bcairo\w*\b|\bhtml2image\b|\bimgkit\b|\bsvgwrite\b")
_PLOT = re.compile(r"\bmatplotlib\b|\bplt\.\w+\(|savefig\(")
PICTURE_OUT = re.compile(r"\.(?:png|jpe?g|svg|webp|gif)\b|savefig\(|\.save\(", re.I)
_TO_PASTE = re.compile(r"\b(?:charts?|graphs?|plots?|diagrams?)\b[^.;\n]{0,60}\bpaste\b", re.I)          # "a chart I can paste on my slide"
_SLIDE_NAMED = re.compile(r"""['"][^'"\n]*(?:slide|deck)[^'"\n]*\.(?:png|jpe?g|svg|webp|gif)['"]""", re.I)


DECK_BY_HAND = re.compile(r"\bPresentation\(\s*\)|\.slides\.add_slide\(|pptxgenjs|PptxGenJS")
_CODE_ASKED = re.compile(r"python-pptx|pptxgenjs|\bby hand\b|\bwith (?:a )?python (?:script|code)\b|"
                         r"\bwith (?:a script|code)(?=\s*(?:[.,;!?\n]|$))", re.I)
_BLANK_ASKED = re.compile(r"(?<!\bno )(?<!\bwithout )\b(?:empty|blank)\s+(?:[\w-]+\s+){0,2}?(?:decks?|slides?|presentations?|power ?points?|pptx?)\b", re.I)
_PUTS_ON_SLIDE = re.compile(r"\.text\b|\.add_run\(|add_(?:textbox|table|chart|shape)\(|\.add(?:Text|Table|Chart|Shape)\(")     # a logo is no content
_NEW_WORDS = re.compile(r"\.text\s*=(?!=)|\.add_run\(|add_(?:textbox|table|chart)\(")
_COPY = re.compile(r"\bdeepcopy\(|\b_spTree\.(?:append|insert_element_before)\(")
_DECK_OPEN = re.compile(r"\bPresentation\(\s*([^,)\s][^,)]*)")
_DECK_SAVE = re.compile(r"\.save\(\s*([^,)]+)")
# every shape of a slide is taken over, not one logo: a loop over its shapes, or the slide's own tree
_WHOLE_SLIDE = re.compile(r"\bfor\s+[\w, ()]+?\s+in\s+[^:\n]*?(?:\bshapes\b|spTree|\.element\b|_element\b|iterchildren)|"
                          r"\bdeepcopy\(\s*\w*(?:slides?\w*(?:\[[^\]]*\])?)\.(?:shapes\.)?(?:_element|element|_spTree)\b")
# a chart, against a page of words and boxes drawn with matplotlib
_CHART_CALL = re.compile(r"\.(?:barh?|pie|hist2?d?|scatter|boxplot|fill_between|imshow|errorbar|step|(?!\w*subplot)\w*plot\w*)\(|\bsns\.\w+\(")
_DRAWING_ASKED = re.compile(r"\b(?:diagrams?|flow ?charts?|org(?:ani[sz]ation)? charts?|timelines?|infographics?|drawings?|figures?|maps?)\b", re.I)


def _copies_slides(script: str, asked: str) -> bool:
    """Slides that exist are put in another place: two decks merged, a slide duplicated. The script opens a deck it did not
    save itself, copies all that is on a slide of it, and writes no words of its own unless the user asked for that copying.
    Taking the logo from a template, sending a background picture to the back, or opening the new file to check it, is not
    that."""
    if not _COPY.search(script) or not _WHOLE_SLIDE.search(script):
        return False
    def norm(x: str) -> str:
        return re.split(r"[\\/]", x.strip().strip("'\""))[-1]
    saved = [(norm(m.group(1)), m.start()) for m in _DECK_SAVE.finditer(script)]
    if not any(all(name != norm(m.group(1)) or at > m.start() for name, at in saved) for m in _DECK_OPEN.finditer(script)):
        return False
    from meshpool_harness.asked_thing import asks_to_copy_slides
    return not _NEW_WORDS.search(script) or asks_to_copy_slides(asked)


def builds_deck_by_hand(command: str, asked: str) -> bool:
    """True when a turn that asks for slides runs code that builds a deck itself (python-pptx Presentation(),
    add_slide, pptxgenjs) instead of calling the slides engine (owner, Dec 2026: "the slides are not using the engine";
    outside the Work profile nothing stopped it). Not when the user asked for a script, a program or a site that makes
    slides, or for an empty file to fill in, and not when slides that exist are copied (two decks merged into one)."""
    asked, t = str(asked or ""), str(command or "")
    if not DECK_BY_HAND.search(t):
        return False
    try:
        from meshpool_harness.agent import claims as CL
        from meshpool_harness.asked_thing import asks_for_program
        if not CL.asked_for_slides([asked]) or _CODE_ASKED.search(asked) or \
                asks_for_program(asked, lambda x: CL.asked_for_slides([x])):
            return False
    except Exception:  # noqa: BLE001
        return False
    return not (_copies_slides(t, asked) or (_BLANK_ASKED.search(asked) and not _PUTS_ON_SLIDE.search(t)))


def draws_slide_picture(command: str, asked: str, followup: bool = False) -> bool:
    """True when a turn that asks for a slide or deck (or changes the chat's built deck) runs a command that draws the
    slide as a picture with code, and the user did not ask for an image (release report, Nov 2026: the TAM/SAM/SOM
    slide was a PNG drawn with PIL). A photo that is there and is cropped, made smaller or put beside others is not
    drawn (words written on one are), and a chart may be for the document or page that was asked for with the deck."""
    t = str(command or "")
    canvas = _CANVAS.search(t) and not ("Image.open(" in t and not re.search(r"\.(?:multiline_)?text\(", t))
    if not (canvas or _PLOT.search(t)) or not PICTURE_OUT.search(t):
        return False
    try:
        from meshpool_harness.agent import claims as CL
        from meshpool_harness.asked_thing import asks_for_document
        if not (followup or CL.asked_for_slides([asked])) or CL.asked_for_graphics([asked]):
            return False
        if canvas or _SLIDE_NAMED.search(t) or not (_CHART_CALL.search(t) or _DRAWING_ASKED.search(asked)):
            return True
        return not (asks_for_document(asked) or _TO_PASTE.search(asked))
    except Exception:  # noqa: BLE001
        return False
