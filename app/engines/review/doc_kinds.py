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
    "letter": {"office": "word", "label": "letter", "match": r"\b(letter|cover letter|email draft|notice)\b",
               "sections": [("salutation", r"\b(dear|to whom)\b"), ("closing", r"\b(regards|sincerely|yours|best wishes|thank you)\b")],
               "answer_first": True, "dated": True, "next_steps": False,
               "demands": [("Date, salutation and closing present.", "doc_md:W14"), ("The purpose is in the first paragraph.", "doc_md:W2")]},
    "minutes": {"office": "word", "label": "meeting minutes", "match": r"\b(minutes|meeting notes|action items)\b",
                "sections": [("attendees", r"\battendees?|present|participants?\b"), ("actions", r"\b(actions?|next steps|decisions?)\b")],
                "answer_first": False, "dated": True, "next_steps": True,
                "demands": [("Attendees, decisions and action items with owner and date.", "doc_md:W14")]},
    "plan": {"office": "word", "label": "plan / SOP / policy", "match": r"\b(plan|procedure|sop|policy|playbook|runbook|guideline|handbook|roadmap)\b",
             "sections": [("purpose", r"\b(purpose|objective|goal|scope|overview)\b")], "answer_first": True, "dated": False,
             "next_steps": False, "demands": [("Purpose and scope first, owners named, steps numbered.", "doc_md:W14")]},
    "contract": {"office": "word", "label": "agreement", "match": r"\b(agreement|contract|nda|terms (?:and|&) conditions|terms of service)\b",
                 "sections": [("parties", r"\b(parties|between|party)\b"), ("signature", r"\b(signature|signed|executed|witness)\b")],
                 "answer_first": False, "dated": True, "next_steps": False,
                 "demands": [("Parties, date, definitions and signature block.", "doc_md:W14"), ("A lawyer must review it before use.", "judge")]},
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

_ORDER = {"word": ["contract", "minutes", "memo", "proposal", "letter", "plan", "report", "brief", "document"],
          "excel": ["model", "comps", "budget", "tracker", "schedule", "dataset"],
          "deck": ["board", "pitch", "training", "deck"]}
_DEFAULT = {"word": "document", "excel": "dataset", "deck": "deck"}


def office_of(path_or_ext: str) -> str:
    s = str(path_or_ext or "").lower()
    for ext, o in OFFICE.items():
        if s.endswith(ext) or s == ext:
            return o
    return ""


def classify(text: str, office: str = "word", head: str = "") -> str:
    """The kind for a request (text) and, if given, the start of the document itself (head). The request wins."""
    try:
        for src in (text or "", head or ""):
            low = src.lower()
            for k in _ORDER.get(office, []):
                if k in ("document", "deck"):
                    continue
                if re.search(KINDS[k]["match"], low):
                    return k
    except Exception:  # noqa: BLE001, S110
        pass
    return _DEFAULT.get(office, "document")


def demands(kind: str) -> list[tuple[str, str]]:
    k = KINDS.get(kind) or KINDS["document"]
    return list(UNIVERSAL if k["office"] == "word" else UNIVERSAL[1:4]) + list(k.get("demands") or [])


def open_gaps(kind: str) -> list[str]:
    """The demands only a model reviewer checks today."""
    return [d for d, g in demands(kind) if g == "judge"]


def brief(kind: str) -> str:
    """The MD's demands for this kind as text for the builder, before it writes."""
    k = KINDS.get(kind) or KINDS["document"]
    lines = "\n".join(f"- {d}" for d, _ in demands(kind))
    out = (f"MD standard for a {k['label']} (the user's own instructions override any line):\n{lines}\n"
           "Every number has its source beside it; if you do not have one, say so in the text, never invent it.")
    try:                                    # what this user's earlier reviews and comments taught (the memory page)
        from engines.review.memory import lessons_block
        les = lessons_block("docs")
        return out + ("\nLessons from earlier reviews and the user's comments:\n" + les if les else "")
    except Exception:  # noqa: BLE001
        return out
