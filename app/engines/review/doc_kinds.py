"""The router: what kind of document is this, and what would an MD demand of it?

Any Word, Excel or PowerPoint request gets a kind (memo, report, budget, tracker, comps, board deck ...). A kind has the
MD's demands, each tied to the gate that enforces it. The lesson from the DCF (rubric 9.1, MD 5.8): a demand that no
deterministic gate checks is a wish, so every demand names its gate, and tests/test_doc_md.py fails when one names a gate
that does not exist. "judge" means only the MD reviewer can check it today; those are listed as open gaps, never hidden.

gate: "doc_md:Wn" (engines/review/doc_md.py, Word), "sheets" (engines/sheets finish_check / forge validate_xlsx),
"forge" (forge validate_pptx and consistency/synthesis), "judge" (model reviewer only).
Never raises.
"""
from __future__ import annotations

import os
import re

OFFICE = {".docx": "word", ".xlsx": "excel", ".xlsm": "excel", ".pptx": "deck"}

# What every document owes its reader, whatever the type (the user's own request overrides each one).
UNIVERSAL = [
    ("The answer or the ask comes first; the reader knows what to decide or do after the first lines.", "doc_md:W2"),
    ("Every figure has a source (or is marked as an assumption or estimate) next to it.", "doc_md:W5"),
    ("No error, placeholder or leftover: no #REF!, TBD, lorem ipsum, [Name], stray markdown.", "doc_md:W3"),
    ("Totals add up and shares sum to 100%; the same figure is never given two values.", "doc_md:W6"),
    ("Structure a reader can navigate: headings in order, no empty sections, no walls of text.", "doc_md:W4"),
    ("No unsupported superlatives (best, leading, guaranteed) without evidence.", "doc_md:W19"),
]

KINDS: dict[str, dict] = {
    "memo": {"office": "word", "label": "memo", "match": r"\b(memo|memorandum|briefing note|note to|internal note)\b",
             "sections": [("header", r"\b(to|from|date|subject|re)\b\s*:"), ("recommendation", None)],
             "answer_first": True, "dated": True, "next_steps": True,
             "demands": [("To / From / Date / Subject block.", "doc_md:W14"),
                         ("States the recommendation or decision needed in the first paragraph.", "doc_md:W2"),
                         ("Ends with next steps, owners and dates.", "doc_md:W13")]},
    "report": {"office": "word", "label": "report", "match": r"\b(report|analysis|study|review|assessment|white ?paper|findings)\b",
               "sections": [("summary", None)], "answer_first": True, "dated": True, "next_steps": True,
               "demands": [("Executive summary up front with the conclusion and its key figures.", "doc_md:W2"),
                           ("Findings sections each prove a claim; recommendations and next steps close it.", "doc_md:W13"),
                           ("Methods, data sources and limitations stated.", "doc_md:W5")]},
    "proposal": {"office": "word", "label": "proposal", "match": r"\b(proposal|quote|quotation|bid|rfp response|statement of work|sow|offer)\b",
                 "sections": [("scope", r"\bscope|deliverables?|what we will\b"), ("price", r"\b(price|pricing|fees?|cost|budget|investment)\b"),
                              ("timeline", r"\b(timeline|schedule|milestones?|phases?|plan)\b")],
                 "answer_first": True, "dated": True, "next_steps": True,
                 "demands": [("Scope, price and timeline each have their own section.", "doc_md:W14"),
                             ("Opens with the client's problem and our answer, not our history.", "doc_md:W2"),
                             ("Closes with acceptance steps.", "doc_md:W13")]},
    "letter": {"office": "word", "label": "letter", "match": r"\b(letter|cover letter|email draft)\b",
               "sections": [("salutation", r"\b(dear|to whom)\b|(?:^|\n)\s*(?:hello|hi|good (?:morning|afternoon|evening)|greetings)\b"), ("closing", r"\b(regards|sincerely|faithfully|yours|(?:best|warm|kind) wishes|all the best|many thanks|thank you)\b")],
               "answer_first": True, "dated": True, "next_steps": False,
               "demands": [("Date, salutation and closing present.", "doc_md:W14"), ("The purpose is in the first paragraph.", "doc_md:W2")]},
    "notice": {"office": "word", "label": "notice", "match": r"\b(?:notice|poster|announcement)\b(?! board| period)",
               "sections": [], "answer_first": False, "dated": False, "next_steps": False,
               "demands": [("What happens, where and when, in the first lines; whom to ask.", "judge")]},
    "minutes": {"office": "word", "label": "meeting minutes", "match": r"\b(minutes|meeting notes|action items)\b",
                "sections": [("attendees", r"\battendees?|present|participants?\b"), ("actions", r"\b(actions?|next steps|decisions?)\b")],
                "answer_first": False, "dated": True, "next_steps": True,
                "demands": [("Attendees, decisions and action items with owner and date.", "doc_md:W14")]},
    "plan": {"office": "word", "label": "plan / SOP / policy", "match": r"\b(plan|procedure|sop|policy|playbook|runbook|guideline|handbook|roadmap)\b",
             "sections": [("purpose", r"\b(purpose|objective|goal|scope|overview)\b")], "answer_first": True, "dated": False,
             "next_steps": False, "demands": [("Purpose and scope first, owners named, steps numbered.", "doc_md:W14")]},
    "contract": {"office": "word", "label": "agreement", "match": r"\b(agreement|contract|nda|terms (?:and|&) conditions|terms of service)\b",
                 "sections": [("parties", r"\b(parties|between|party)\b"), ("signature", r"\b(signatures?|signed|executed|witness)\b")],
                 "answer_first": False, "dated": True, "next_steps": False,
                 "demands": [("Parties, date, definitions and signature block.", "doc_md:W14"), ("A lawyer must review it before use.", "judge")]},
    "invoice": {"office": "word", "label": "invoice", "match": r"\b(invoice|receipt|purchase order|credit note)\b",
                "sections": [], "answer_first": False, "dated": True, "next_steps": False,
                "demands": [("Number, date, both parties, the items, the total and how to pay.", "judge")]},
    "form": {"office": "word", "label": "form",
             "match": r"\b((?:request|application|registration|consent|feedback|order|claim|entry|booking|intake|leave|sign-?up) form|"
                      r"questionnaire|checklist)\b",
             "sections": [], "answer_first": False, "dated": False, "next_steps": False,
             "demands": [("Every field is named and has room to write in.", "judge")]},
    "cv": {"office": "word", "label": "CV", "match": r"\b(cv|curriculum vitae|r\u00e9sum\u00e9|(?:a|my|his|her|their|new|one-page) resume)\b",
           "sections": [], "answer_first": False, "dated": False, "next_steps": False,
           "demands": [("One or two pages: contact details, then the newest work first.", "judge")]},
    "brief": {"office": "word", "label": "one-pager / brief", "match": r"\b(one[- ]pager|summary|brief|overview|fact ?sheet|profile)\b",
              "sections": [], "answer_first": True, "dated": False, "next_steps": False,
              "demands": [("One page of conclusions with the figures behind them.", "doc_md:W2")]},
    "document": {"office": "word", "label": "document", "match": r".", "sections": [], "answer_first": True, "dated": False,
                 "next_steps": False, "demands": []},
    # Excel
    "model": {"office": "excel", "label": "financial model", "match": r"\b(dcf|lbo|model|valuation|three[- ]statement|forecast|projection|cash ?flow|p&l|income statement|balance sheet)\b",
              "demands": [("Inputs, calculations and outputs separated; every input has a source.", "sheets"),
                          ("Balance and cash checks pass; no errors; no plugs.", "sheets"),
                          ("Scenarios differ in the drivers, not a growth rate.", "judge")]},
    "budget": {"office": "excel", "label": "budget", "match": r"\b(budget|expenses?|spend|cost plan|capex|opex)\b",
               "demands": [("Totals are formulas and tie to the line items.", "sheets"), ("Actual vs budget with variance and a note on each large one.", "judge"),
                           ("Each amount has a source or an assumption cell.", "sheets")]},
    "tracker": {"office": "excel", "label": "tracker", "match": r"\b(tracker|log|register|pipeline|crm|inventory|checklist|to-?do|backlog)\b",
                "demands": [("One header row, one record per row, no merged cells, no blank rows.", "sheets"),
                            ("Status, owner and date columns use fixed values.", "sheets")]},
    "comps": {"office": "excel", "label": "comparables / benchmarking", "match": r"\b(comps|comparables?|peers?|benchmark|precedents?)\b",
              "demands": [("Peer selection rationale; every multiple has a source and a date.", "sheets"), ("Median and mean are formulas; outliers flagged.", "sheets")]},
    "schedule": {"office": "excel", "label": "schedule / calculator", "match": r"\b(schedule|calculator|amortization|loan|timetable|rota|calendar|invoice)\b",
                 "demands": [("Every result is a formula on visible inputs.", "sheets"), ("Rates and dates are sourced.", "sheets")]},
    "dataset": {"office": "excel", "label": "table / dataset", "match": r"\b(table|list|dataset|export|data)\b",
                "demands": [("Clean headers, consistent types, units in the header.", "sheets")]},
    # PowerPoint
    "board": {"office": "deck", "label": "board / committee deck", "match": r"\b(board|investment committee|ic memo|steerco|steering committee|exec(utive)? update)\b",
              "demands": [("Opens with the decision and the recommendation.", "forge"), ("Titles are full-sentence conclusions; no contradictions between slides.", "forge"),
                          ("Every figure sourced; risks and next steps closing.", "forge")]},
    "pitch": {"office": "deck", "label": "pitch / sales deck", "match": r"\b(pitch|sales deck|investor|fundrais|proposal deck|capabilit)\b",
              "demands": [("Problem, answer, proof, ask.", "forge"), ("Claims carry evidence.", "forge")]},
    "training": {"office": "deck", "label": "training / explainer deck", "match": r"\b(training|workshop|lesson|tutorial|onboarding|explain)\b",
                 "demands": [("One idea per slide, an example for each, a summary and a check.", "judge")]},
    "deck": {"office": "deck", "label": "deck", "match": r".", "demands": [("Action titles, dense but readable slides, sourced figures.", "forge")]},
}

# The figures in these are the writer's own (a fee, a date, a salary): no source is asked for beside each.
OWN_FACTS = frozenset({"letter", "contract", "minutes", "invoice", "form", "cv", "notice"})

_ORDER = {"word": ["contract", "minutes", "invoice", "form", "cv", "memo", "proposal", "letter", "notice", "plan", "report", "brief", "document"],
          "excel": ["model", "comps", "budget", "tracker", "schedule", "dataset"],
          "deck": ["board", "pitch", "training", "deck"]}
_DEFAULT = {"word": "document", "excel": "dataset", "deck": "deck"}


def office_of(path_or_ext: str) -> str:
    s = str(path_or_ext or "").lower()
    for ext, o in OFFICE.items():
        if s.endswith(ext) or s == ext:
            return o
    return ""


# The same kinds in Arabic, with the prefixes a word can carry ("الخطاب", "بتقرير").
_AR_PRE = r"\b(?:و|ب|ل)?(?:ال|لل)?"
_AR = {"memo": "مذكرة", "report": "تقرير|دراسة|تحليل", "proposal": r"عرض\s+(?:ال)?(?:سعر|أسعار)|مقترح", "letter": "خطاب|رسالة",
       "notice": "إعلان|اعلان|إشعار", "minutes": "محضر", "plan": "خطة|سياسة", "contract": "عقد|اتفاقية", "invoice": "فاتورة",
       "form": "نموذج|استمارة", "cv": r"سيرة\s+(?:ال)?ذاتية|سيرتي\s+الذاتية|سيرته\s+الذاتية|سيرتها\s+الذاتية"}
_AR_MAKE = re.compile(r"\b(?:اكتب|اكتبي|اعمل|اعملي|جهز|جهّز|حضر|حضّر|أنشئ|انشئ|صمم|أعد|اعد|أريد|اريد|عايز|عايزة|محتاج|محتاجة)"
                      r"(?:\s+(?:لي|لنا))?\s+$")
_AR_INTO = re.compile(r"\b(?:في|إلى|الى)\s+$")              # "summarize the contract in a memo"
# A length of time is no meeting ("four minutes from the station"), and a verb in the text of a document does not name
# it ("Plan desks, moves and small repairs", "report on it each month", "what we offer").
_DURATION = re.compile(r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|fifty|sixty|"
                       r"few|several|some|many|extra|more)[ -]minutes\b|\bminutes (?:from|away|later|ago|on foot|walk)\b")
_VERB_USE = re.compile(r"\b(?:and|to|will|you|we|they|please|then|can|must) (?:plan|report|review|quote|offer|bid|study)\b|"
                       r"(?:^|\n)\W*(?:plan|review|report|offer|quote) (?!(?:for|of|on|to|no|number|and|by|from|in)\b)[a-z]")

_MAKE_BEFORE = re.compile(r"(?:\b(?:write|draft|make|create|prepare|produce|build|turn (?:it|this|that) into|"
                          r"in|as|into)\b(?:\s+(?:a|an|the|my|our|me|us))?(?:\s+[\w-]+){0,3}\s*)$")


def _found(k: str, low: str):
    """Every place where a text names kind k."""
    out = list(re.finditer(KINDS[k]["match"], low))
    if k in _AR and KINDS[k]["office"] == "word":
        out += re.finditer(_AR_PRE + f"(?:{_AR[k]})\\b", low)
    return sorted(out, key=lambda m: m.start())


def _named(text: str, office: str) -> list[str]:
    """The kinds a text names, in the order they appear."""
    low, hits = _DURATION.sub(" ", (text or "").lower()), []
    for k in _ORDER.get(office, []):
        if k in ("document", "deck"):
            continue
        found = _found(k, low)
        if found:
            hits.append((found[0].start(), k))
    return [k for _, k in sorted(hits)]


def classify(text: str, office: str = "word", head: str = "") -> str:
    """The kind for a request (text) and, if given, the start of the document itself (head). The request decides,
    but not by the first kind it mentions: "summarize the attached supply contract in a one-page memo" asks for a memo
    (0.0.36 review: it was graded as an agreement and sent back for parties and a signature). In order: a letter's
    opening "Dear"; the one kind a making verb or "in a" points at; the document's own kind when the request names it
    too; the one kind the request names; the document's own kind; the first kind the request names."""
    try:
        if office == "word" and re.search(r"(?m)^\s*(?:dear|to whom it may concern|تحية طيبة)\b", (head or "").lower()):
            return "letter"                             # "Dear ..." opens a letter, under its letterhead
        asked, own = _named(text, office), _named(_VERB_USE.sub(" ", (head or "").lower()), office)
        low = (text or "").lower()
        made = [k for k in asked
                if any(_MAKE_BEFORE.search(low[:m.start()]) or _AR_MAKE.search(low[:m.start()])
                      or m[0][:2] not in ("ال", "لل") and _AR_INTO.search(low[:m.start()]) for m in _found(k, low))]
        if len(made) == 1:
            return made[0]
        both = [k for k in own if k in asked]
        if both:
            return both[0]
        if len(asked) == 1:
            return asked[0]
        if own:
            return own[0]
        if asked:
            return asked[0]
    except Exception:  # noqa: BLE001, S110
        pass
    return _DEFAULT.get(office, "document")


def asked_kind(sheet, path) -> str:
    """The kind the job sheet gives for this document ("credit memo"); "" when there is no sheet, or it does not tell which of its documents this is."""
    lines = [f for f in (sheet or {}).get("files") or [] if isinstance(f, dict) and f.get("kind") == "document"]
    name = os.path.basename(str(path))
    mine = [f for f in lines if os.path.basename(str(f.get("path") or "")) == name] or (lines if len(lines) == 1 else [])
    kinds = _named(str(mine[0].get("what") or ""), "word") if len(mine) == 1 else []
    return kinds[-1] if kinds else ""                   # "a report in a memo": the last word is the thing itself


def demands(kind: str) -> list[tuple[str, str]]:
    k = KINDS.get(kind) or KINDS["document"]
    base = list(UNIVERSAL if k["office"] == "word" else UNIVERSAL[1:4])
    if k["office"] == "word":
        base = [d for d in base if not (d[1] == "doc_md:W5" and kind in OWN_FACTS) and not (d[1] == "doc_md:W2" and not k.get("answer_first"))]
    return base + list(k.get("demands") or [])


def open_gaps(kind: str) -> list[str]:
    """The demands only a model reviewer checks today."""
    return [d for d, g in demands(kind) if g == "judge"]


def brief(kind: str) -> str:
    """The MD's demands for this kind as text for the builder, before it writes."""
    k = KINDS.get(kind) or KINDS["document"]
    lines = "\n".join(f"- {d}" for d, _ in demands(kind))
    out = (f"MD standard for a {k['label']} (the user's own instructions override any line):\n{lines}\n"
           + ("Use the figures, names and dates the user gave; for a name, address or reference you "
              "do not have write one short field in square brackets, such as [Landlord's name], and say in the answer which to fill in. "
              "Never invent one, never write a line of dots in the text, and leave out what the text reads well without."
              if kind in OWN_FACTS else
              "Every number has its source beside it; if you do not have one, say so in the text, never invent it. A date, time, place, "
              "rule or arrangement of the user's own organization that they did not give (when a lease ends, who can work from home) is "
              "not yours to write: leave it out, and name in the answer what they may want to add. Add no section they did not ask for "
              "to a short document."))
    try:                                    # what this user's earlier reviews and comments taught (the memory page)
        from engines.review.memory import lessons_block
        les = lessons_block("docs")
        return out + ("\nLessons from earlier reviews and the user's comments:\n" + les if les else "")
    except Exception:  # noqa: BLE001
        return out


# The framework the MD writes the maker's build brief from: structure, tabs or sections, required sources, checks,
# conventions. One per kind; the MD turns it into a brief specific to the user's request (engines/review/maker_md.py).
FRAMEWORK = {
    "model": "Tabs: Cover (purpose, date, version, key outputs), Inputs (every typed number, unit, source, date, range), "
             "Historicals (as reported, one source per line), Calc (formulas only, no typed numbers), Scenarios (base/up/down differ in "
             "drivers), Outputs (answer first), Checks (balance, cash tie, totals, no errors, master flag). Conventions: blue inputs, black "
             "formulas, one sign convention, units in headers, years left to right, no hard-codes in formulas, named cells for key outputs.",
    "budget": "Tabs: Summary (totals by category, budget vs actual, variance and a one-line reason for each large one), Assumptions "
              "(every rate, price, headcount with source and date), Detail (one row per line item, formulas to the summary), Checks "
              "(detail sums to summary, no errors). Conventions: blue typed inputs with a Source column, monthly then totals, currency "
              "and period in the title, variances as formulas, nothing hard-coded.",
    "tracker": "One Data tab: a single header row, one record per row, no merged cells or blank rows; columns for ID, item, owner, status "
               "(a fixed list with validation), priority, due date, last update, source or link. A Summary tab with counts by status and "
               "overdue items as formulas. A Lists tab for the allowed values. Conventions: dates as dates, frozen header, filters on.",
    "comps": "Tabs: Summary (selection rationale, median/mean as formulas, where the target sits), Peers (one row per company: ticker, "
             "market cap, EV, revenue, EBITDA, multiples as formulas, source and as-of date per row), Inputs (peer set criteria), Checks. "
             "Conventions: every multiple has a source and a date, outliers flagged not removed silently, one currency, consistent "
             "period (LTM or FY) stated.",
    "schedule": "Tabs: Inputs (rates, dates, amounts with source), Schedule (every row a formula of the inputs), Summary (totals, key dates), "
                "Checks (closing balance zero, totals tie). Conventions: blue inputs, no hard-codes, dates as dates.",
    "dataset": "One Data tab with a clean header row, consistent types per column, units in the header, no merged cells; a README tab "
               "(what it is, source, date, definitions); a Summary tab of formulas if the user asked for analysis.",
    "memo": "Header block (To, From, Date, Subject). First paragraph: the recommendation or decision needed and the one number that "
            "matters. Then Background (short), Analysis (headings, each proving one claim with a sourced figure), Risks and what would "
            "change the answer, Next steps (action, owner, date). Source line under every table and chart.",
    "report": "Title, date, author. Executive summary (conclusion, three to five key figures, recommendation). Sections each headed by "
              "a finding; method and data sources; risks and limitations; recommendations; next steps; appendix for detail. A Source line "
              "under every table and chart; define every acronym once.",
    "proposal": "Opens with the client's problem and our answer. Scope and deliverables, approach, team, timeline with milestones, price "
                "with what is and is not included, assumptions, terms, acceptance steps. Every claim of experience carries a reference.",
    "letter": "Date, addressee, salutation, first paragraph states the purpose, body, the ask or next step, closing and signature.",
    "notice": "Title that says what happens and when; one or two short paragraphs or a list: where, from when to when, what to do; "
              "whom to ask.",
    "minutes": "Meeting title, date, attendees, apologies; decisions first; action items as a table (action, owner, due date); "
               "discussion notes by agenda item; date of next meeting.",
    "plan": "Purpose and scope, owner and audience, numbered steps or phases with owners and dates, risks, exceptions, review date.",
    "contract": "Parties, date, definitions, obligations of each party, term and termination, payment, liability, governing law, "
                "signature block. State plainly that a lawyer must review it before use.",
    "invoice": "Title, invoice number, date and due date; seller and buyer with addresses and tax numbers; items with quantity, unit "
               "price and amount; subtotal, tax, total due; how to pay.",
    "form": "Title, one line on how to use it, a two-column table with a blank cell for each field, tick boxes for choices, a line to "
            "sign and date.",
    "cv": "Name and contact line, a two-line profile, work with the newest first (role, employer, dates, results), education, skills. "
          "One or two pages.",
    "brief": "One page: the conclusion in the first line, three to five key figures with sources, what it means, what to do.",
    "document": "Title, date, the answer or purpose in the first lines, sections with headings, sourced figures, next steps.",
    "board": "Decision and recommendation first; situation; options with the numbers; risks; financial impact; next steps. Full-sentence "
             "action titles, a source on every exhibit, no contradictions between slides.",
    "pitch": "Problem, answer, proof (numbers with sources), market, model, traction, team, ask. Action titles; one message per slide.",
    "training": "Objectives, one idea per slide with an example, a recap and a check of understanding.",
    "deck": "Answer first, action titles, one message per slide, sourced exhibits, closing recommendation with next steps.",
}


def framework(kind: str) -> str:
    return FRAMEWORK.get(kind) or FRAMEWORK["document"]


# Skills loaded for each kind by the router (bundled in defaults/skills; the user can disable any). The first group is what
# the MD reads when it writes the build brief; the names go to the maker with the brief so it loads them with use_skill.
SKILLS = {
    "word": ["anthropic-docx", "memo"],
    "excel": ["excel-model", "anthropic-xlsx"],
    "deck": ["anthropic-pptx"],
}
SKILLS_BY_WORDS = [
    (r"\b(dcf|discounted cash|valuation|wacc|intrinsic|fair value)\b",
     ["finance-dcf-valuation", "finance-valuation-method-selection", "finance-assumption-book", "finance-three-statement-model"]),
    (r"\b(three[- ]statement|income statement|balance sheet|cash ?flow statement|forecast model|financial model)\b",
     ["finance-three-statement-model", "finance-assumption-book"]),
    (r"\b(comps|comparables?|trading multiples?|peer (?:set|group))\b", ["finance-trading-comps"]),
    (r"\b(precedent|transactions? multiples?|m&a comps)\b", ["finance-precedent-transactions"]),
    (r"\b(variance|budget vs|actual vs)\b", ["finance-variance-analysis"]),
    (r"\b(spread|scanned|annual report|financial statements? (?:into|to) excel)\b", ["statements-to-excel"]),
    (r"\b(proposal|quote|quotation)\b", ["invoice-quote"]),
    (r"\b(report|co-?author|long document|white ?paper)\b", ["anthropic-doc-coauthoring"]),
]


def skills_for(request: str, kind: str) -> list[str]:
    """The skill names the router loads for this request: by office type, then by what the words ask for. Only skills that
    exist and are enabled for the model (the user may have switched one off)."""
    import re as _re
    office = (KINDS.get(kind) or KINDS["document"])["office"]
    names = list(SKILLS.get({"word": "word", "excel": "excel", "deck": "deck"}[office], []))
    low = (request or "").lower()
    for pat, more in SKILLS_BY_WORDS:
        if _re.search(pat, low):
            names += more
    out = []
    try:
        from meshpool_harness import skills as SK
        have = {s["name"] for s in SK.for_model()}
        out = [n for n in dict.fromkeys(names) if n in have]
    except Exception:  # noqa: BLE001 - no skills store: none
        out = []
    return out


def skills_text(names: list[str], cap: int = 3500) -> str:
    """The skills' instructions (front matter and override notes included), each cut to `cap` characters, for the MD."""
    parts = []
    try:
        from meshpool_harness import skills as SK
        for n in names:
            txt = SK.instructions(n)
            parts.append(txt[:cap] + ("\n[... cut; load the skill for the rest]" if len(txt) > cap else ""))
    except Exception:  # noqa: BLE001, S110
        pass
    return "\n\n".join(parts)
