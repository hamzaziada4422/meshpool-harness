"""What a message needs a harness to be able to make, and which harnesses can make it.

A chat asking for a PowerPoint must get one, whichever agent the chat runs on: the chat checks every message here (not
only the first), gives the agent the tools and a plain note that it can do it, and hands the chat over, with its
history, to an agent that can when the current one cannot. Only when no agent Meshpool has can do it does the chat say
so (see ui/agent_api.Session._capability_turn).

needs() is plain rules, no model call: a file type named outright (PowerPoint, ppt, xlsx, Word document) counts on its
own; a general word (deck, slides, report, spreadsheet, PDF) counts with a request to make something ("make", "need",
"turn this into"). A false positive costs little: the agent gets office tools it does not use.
"""
from __future__ import annotations

import re

# capability -> (what the user calls it, how Meshpool's office tools make it)
CAPS: dict[str, tuple[str, str]] = {
    "presentation": ("PowerPoint presentations", "make_deck (or office_task where you have it)"),
    "document": ("Word documents", "make_document"),
    "spreadsheet": ("Excel workbooks", "a script that writes the workbook with live formulas (skill excel-model), "
                                       "then recalc_and_read"),
    "pdf": ("PDF files", "make_pdf"),
}
OFFICE = frozenset(CAPS)

# A file type named outright: enough on its own.
_STRONG = {
    "presentation": r"power ?points?|pptx?s?|keynotes?|google slides|slide ?decks?|pitch ?decks?|slideshows?",
    # "docx" alone, not "doc" or "docs": in a code chat "docs" means documentation (docs/, "update the docs")
    "document": r"word (?:docs?|documents?|files?)|docxs?|google docs?",
    # 0.0.34: "make me a DCF for Edita" names no file type; a DCF or a valuation model is a workbook all the same
    "spreadsheet": r"excel(?: (?:files?|workbooks?|sheets?|models?))?|xlsx?s?|google sheets?|dcfs?|"
                   r"discounted cash ?flows?|valuation models?|three[- ]statement models?|lbo models?",
    "pdf": r"pdfs?",
}
# A general word: counts when the message asks for something to be made.
_WEAK = {
    # "an exhibit" is a consulting slide; "Exhibit B to the agreement" is part of a contract, not a slide
    "presentation": r"decks?|slides?|presentations?|exhibits?(?!\s+(?:[a-h]|\d{1,2}|[ivx]+|to)\b)",
    "document": r"documents?|doc|memos?|reports?|proposals?|one[- ]pagers?|one[- ]page (?:summary|summaries|brief|"
                r"briefs|overview)|briefs?|letters?|white ?papers?",
    "spreadsheet": r"spreadsheets?|workbooks?|financial models?|trackers?",
    "pdf": r"",
}
_MAKE = re.compile(r"\b(make|makes|making|create|creating|build|building|generate|produce|prepare|put together|draft|"
                   r"write|design|turn (?:this|it|that|these|them|[\w().-]+(?: [\w().-]+){0,3}) into|convert|export|save (?:it )?as|need|want|"
                   r"give me|send me|can you do|could you do|help me (?:make|build|create|with))\b", re.I)
_READ_ONLY = re.compile(r"\b(read|open|summari[sz]e|what(?:'s| is) in|explain|review|look at|check) (?:this|the|my|"
                        r"attached|that)\b", re.I)


# A how-to or explain question, or a request for a summary, is about reading, not making, unless it names a making verb.
_QUESTION = re.compile(r"^\W*(?:how (?:do|can|should|would|could|to)\b|what(?:'s| is| are| does)\b|why\b|explain\b|where\b)", re.I)
_SUMMARY = re.compile(r"\b(?:summary|summaries|summari[sz]e|tl;?dr|overview) ?(?:of|for)?\b", re.I)
_DO_MAKE = re.compile(r"\b(make|create|build|generate|produce|prepare|put together|draft|write|design|convert|export|"
                      r"turn (?:this|it|that|these|them) into|save (?:it )?as)\b", re.I)


def _rx(words: str) -> re.Pattern | None:
    """A whole word that is not part of a path or a file name: "report" in report.py, "docs" in docs/index.md and
    "slides" in src/slides/ name code, not a file to make. ".docx" on its own still counts."""
    return re.compile(r"(?<![a-z0-9/\\])(?:" + words + r")(?![a-z0-9])(?![./\\]\w)", re.I) if words else None


_STRONG_RX = {k: _rx(v) for k, v in _STRONG.items()}
_WEAK_RX = {k: _rx(v) for k, v in _WEAK.items()}
SEP = "\n\n​"                       # notes only the model sees follow this (pace.SEP)


# A word, then name characters, then an office extension. The match may start only where a run of name characters
# starts, so one long run (a pasted blob) is scanned once, not once per character: linear, not quadratic.
_FILE = re.compile(r"(?<![\w .()-])[ .()-]*\w[\w .()-]*\.(?:xlsx?|xlsm|docx?|pptx?)(?![\w])", re.I)
_EDIT = re.compile(r"\b(add|raise|lower|change|fix|update|replace|edit|modify|rename|delete|remove|insert|set|correct|"
                   r"adjust|increase|decrease|fill|append|reformat|format|sort|filter|swap|highlight|translate|"
                   r"proofread|tidy|clean up|shorten|rewrite|tweak|bump|apply)\b", re.I)
_NEW = re.compile(r"\b(new|another|fresh|from scratch|create|build|generate|make|produce|draft|design|put together|"
                  r"turn (?:this|it|that|these|them) into|convert|export|save (?:it )?as)\b", re.I)


def edits(text: str) -> bool:
    """The message changes an office file that exists ("In inventory.xlsx add a Value column"): a named .xlsx, .docx or
    .pptx with an edit verb and no ask for a new file. That is edit_office_file's job (or python on the file), never
    the engines that build a file from nothing (make_spreadsheet, make_deck: minutes and many model calls)."""
    t = str(text or "").split(SEP)[0]
    return bool(_FILE.search(t) and _EDIT.search(t) and not _NEW.search(t))


# A file the user already has, named by its type: "the PDF in this folder", "my Excel file from the bank". Not a file
# to make unless the message also asks to make one (Maya: "an invoice (it's the PDF in this folder). How much do I owe
# them?" got the hidden "make this PDF" note, and the reply talked about it).
_HAVE = re.compile(r"\b(?:the|this|that|my|attached|your|their|our)\s+(?:attached\s+)?(?:" + "|".join(_STRONG.values())
                   + r")\b(?=\s+(?:in|on|from|attached|here|above|below|you|i|they|she|he|we|that|which)\b)", re.I)


# A file the user names by its name is one they have: "Which region in orders.xlsx sells most?" asks a question and
# "Write a Word report on orders.xlsx" asks for a document, not a workbook (0.0.36 stress: the first got a workbook it
# did not want, the second a false "No workbook was saved"). A bare ".xlsx" or "an xlsx" still names a type to make.
# The names are the ones r"\w[\w()-]*\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w)" finds, each put out as one space,
# found by a scan instead: that pattern, tried at every letter of a pasted 300,000-character token, took minutes
# (0.0.36 CI). A name ends at the first dot after its first letter, so each dot is looked at once: linear.
_RUN = re.compile(r"[\w().-]+")
_LETTER = re.compile(r"\w")
_NAMED_EXT = re.compile(r"(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w)", re.I)


def _strip_named(t: str) -> str:
    """t with every named file ("orders.xlsx", "(Q3 report).docx") put out as one space."""
    out, last = [], 0
    for run in _RUN.finditer(t):
        pos, end = run.span()
        while True:
            dot = t.find(".", pos, end)
            if dot < 0:
                break
            first, ext = _LETTER.search(t, pos, dot), _NAMED_EXT.match(t, dot + 1)
            if first and ext:                      # from its first letter to the end of the extension
                out += [t[last:first.start()], " "]
                last = pos = ext.end()
            else:                                  # no name ends at this dot: none that starts before it ends later
                pos = dot + 1
    out.append(t[last:])
    return "".join(out)


_INPUT_NAMED = re.compile(r"\b(?:on|from|of|about|using|based on|for|summari[sz]ing|analy[sz]ing|convert|turn|export)\s+(?:the\s+|my\s+|this\s+|"
                          r"that\s+|attached\s+)?(?:file\s+)?\w[\w()-]*\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?![\w])", re.I)
# "a deck from the attached pdf", "a memo based on my Excel file": the type of a file the user has, not one to make
_INPUT_TYPE = re.compile(r"\b(?:on|from|of|about|using|based on|summari[sz]ing|analy[sz]ing)\s+(?:the|this|that|my|attached|"
                         r"your|their|our)\s+(?:attached\s+)?(?:" + "|".join(_STRONG.values()) + r")\b", re.I)
# "Just tell me, don't make a file": an answer in the chat, whatever else the message names. Only a "no" on a making
# verb counts: "No files attached, use the web" and "I have no files yet" still ask for the deck they name.
_NO_FILE = re.compile(r"\b(?:do not|don'?t|dont|no need to|without)\s+(?:make|making|create|creating|build|building|write|"
                      r"writing|save|saving|produce|producing|generate|generating)\s+(?:me\s+)?(?:a\s+|an\s+|any\s+)?"
                      r"(?:new\s+|other\s+|more\s+)?(?:files?|workbooks?|documents?|spreadsheets?|decks?|excel|word)\b",
                      re.I)
# "An updated version of budget.xlsx", "a translation of brochure.pdf", "a new model based on old_model.xlsx": a new
# file of the named file's type. Counts only when nothing else is asked for ("a Word report based on orders.xlsx" is a
# document).
_DERIVED = re.compile(r"\b(?:(?:versions?|cop(?:y|ies)|translations?|updates?|revisions?|editions?|variants?)\s+of|"
                      r"based on)\s+(?:the\s+|my\s+|this\s+|that\s+|our\s+|attached\s+)?(?:file\s+)?\w[\w()-]*"
                      r"\.(xlsx?|xlsm|docx?|pptx?|pdf)(?!\w)", re.I)
_EXT_CAP = {"xls": "spreadsheet", "xlsx": "spreadsheet", "xlsm": "spreadsheet", "doc": "document", "docx": "document",
            "ppt": "presentation", "pptx": "presentation", "pdf": "pdf"}


def _no_file(t: str) -> bool:
    """The message says not to make a file, and does not also ask, with a making verb, for a file type by name ("Make
    a PowerPoint on Acme, don't make any other files")."""
    if not _NO_FILE.search(t):
        return False
    rest = _NO_FILE.sub(" ", t)
    if not _MAKE.search(rest):
        return True
    rest = _strip_named(rest)
    return not any(rx and rx.search(rest) for rx in _STRONG_RX.values())


def needs(text: str) -> list[str]:
    """The capabilities a message asks for, in CAPS order. Empty for a question about a file the user already has
    ("summarize this pdf", "it's the PDF in this folder") unless it also asks to make one."""
    t = str(text or "").split(SEP)[0]
    if not t.strip() or edits(t) or _no_file(t):
        return []
    make = bool(_MAKE.search(t))
    derived = [_EXT_CAP[m.group(1).lower()] for m in _DERIVED.finditer(t)] if make else []
    t = _INPUT_TYPE.sub(" ", _INPUT_NAMED.sub(" ", t)) if make else _strip_named(t)
    if not make:
        t = _HAVE.sub(" ", t)
    if _QUESTION.search(t) or (_SUMMARY.search(t) and not _DO_MAKE.search(t)):
        return []
    if not make and _READ_ONLY.search(t):
        return []
    out = []
    for cap in CAPS:
        strong, weak = _STRONG_RX[cap], _WEAK_RX[cap]
        if (strong and strong.search(t) and (make or not _READ_ONLY.search(t))) or (make and weak and weak.search(t)):
            out.append(cap)
    return out or [c for c in CAPS if c in derived]


def of_harness(h: dict) -> frozenset:
    """What a harness can make. Meshpool's own agents and every outside agent that gets the meshpool-office server
    (Pi, Hermes and the ACP agents, unless their manifest says office: false) make all four."""
    if not isinstance(h, dict):
        return frozenset()
    if h.get("type") == "auto":
        return OFFICE
    if h.get("id") in ("meshpool-work", "meshpool-code"):
        return OFFICE
    if h.get("type") in ("pi", "acp"):
        return OFFICE if h.get("office", True) else frozenset()
    return frozenset()


def labels(caps) -> str:
    names = [CAPS[c][0] for c in caps if c in CAPS]
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


EDIT_NOTE = (SEP + "[meshpool] To change a file that exists, use edit_office_file (it keeps the formatting and "
             "formulas), add_slides for new slides in an existing deck, or edit it directly with openpyxl, "
             "python-docx or python-pptx. Do not rebuild it with "
             "make_deck or office_task.")


# The same for office direct (a lean Work chat), where edit_office_file and the engines are not offered: SpreadsheetBench
# on 38f57ffb, sb-374-31 got EDIT_NOTE, which named tools the turn did not have.
EDIT_NOTE_DIRECT = (SEP + "[meshpool] Change the existing file in place with openpyxl, python-docx or python-pptx, "
                    "keeping its sheets, styles and formulas, and do exactly what was asked to every row or cell it "
                    "applies to. Keep the years, dates and labels the request names as literal values in formulas: "
                    "never put TODAY(), NOW() or YEAR(TODAY()) in place of a year it states. "
                    "Check a formula change by reading the formula text; do not recalculate unless the "
                    "request asks for computed values. For Word tracked changes or comments, use edit_office_file "
                    "(tracked_replace, tracked_delete, tracked_insert_after, comments): it writes real revisions. "
                    "Do not rebuild the file.")


# How the agent makes each file itself when it writes office files directly (office direct, a lean Work chat).
DIRECT = {
    "presentation": "python-pptx (native charts through chart_data, not pictures)",
    "document": "python-docx",
    "spreadsheet": "openpyxl (live formulas, not typed results)",
    "pdf": "reportlab",
}


def one_slide_note(asked: str) -> str:
    """For a message that asks for one slide ("Make a timeline slide of ..."): the deck is that slide alone. p3
    battery: the agent passed slides 2 "title + the slide", and the user got a cover, the slide and a closing page."""
    try:
        from meshpool_harness.office_intent import _ONE_SLIDE
        from engines.forge.brief import one_slide
    except Exception:  # noqa: BLE001 - engines not shipped
        return ""
    t = str(asked or "").split(SEP)[0]
    if not (_ONE_SLIDE.search(t) and one_slide(t)):
        return ""
    return (" The user asks for one slide: call make_deck with slides 1. That one slide is the whole file, with no "
            "cover, agenda or closing slide.")


# How every agent works on an office turn (a deck, workbook, document or DCF), from the owner, 15 Dec 2026, after a
# 29-minute turn for one slide (three rebuilds, a disk search for the engine, review rounds on the user's own slides).
WORK_RULES = SEP + """[meshpool] How to work on this file. Work in the fewest steps that give a correct, finished file.
Before you start:
- The files the user attached are named in the message with their full path. Open that path directly. Never search the disk for a file, an app folder or an engine.
- Use the tools you have been given. If a tool you expect (make_deck, add_slides, revise_slides, read_document, check_deck, the DCF kit) is missing, say so in one line and stop. Do not look for a command-line way to run meshpool's engines, and do not read meshpool's own program files.
- "Continue where you left off" means carry on with the user's last real request, with the same tools.
Building:
- Decide the approach once, then build once. Do not rebuild the same slide or workbook to compare versions. Fix what is wrong in the file you have.
- For a new deck, call make_deck straight away with the user's request. make_deck researches the company and the facts itself: do not run web_research, research_pack or web searches before it. research_pack is for a DCF or comps workbook only.
- To add slides to a deck the user has, call add_slides once with the full content and the position ("before slide 8"). It keeps the deck's look. Do not rebuild the deck.
- For a DCF, follow the kit steps in order: fetch the financials, init and build, fill the open inputs from one research pass, build again, recalculate and read once, reply. Never write the workbook by hand.
- Reading a CSV in Python: find its separator (; tab | or comma, or a "sep=" first line) and its decimal sign, and read codes with leading zeros, numbers of more than 15 digits and phone numbers as text (pandas: dtype=str for those columns), so no digit is lost.
- Do not copy files, rename them or clean up work folders unless the user asked. Never combine a cleanup with another command.
- Do not write notes, request files, logs or summaries to disk unless the user asked for them.
Checking:
- Run each check (check_deck, check_workbook, check_document) once on the final file. Run it again only after a real fix.
- Fix only what this turn made or changed. Findings on the user's own slides or sheets that you did not touch are not yours: mention them in one line at most, and do not offer to fix them unless asked.
- Do not re-raise a point you already raised in this chat.
Replying:
- When the file is saved, reply with its name and full path, what it says or what changed in two or three sentences, and anything the user must still fill in, confirm or fix. Do not mention checks, tools or what passed. Then stop.
- When the user says "give me the file", reply with the file name and path only.
- Ask the user something only when you cannot go on without the answer. In Bypass mode, pick the sensible option and keep going.
- Never say a file was made unless it is on disk now."""
_MISSING = " If a tool you expect (make_deck, add_slides, revise_slides, read_document, check_deck, the DCF kit) is missing, say so in one line and stop."


def work_rules(own_tools: bool = True) -> str:
    """own_tools=False: a chat on Codex's request (core.Agent.office_c171_for) works through exec_command alone. The
    named tools are always missing there, so the rule told it to stop on every office job."""
    return WORK_RULES if own_tools else WORK_RULES.replace(_MISSING, "")



def note(caps, harness: dict | None = None, direct: bool = False, asked: str = "") -> str:
    """The hidden note that goes with a message asking for a file: the agent can make it, with which tools, and must
    not answer that it cannot. direct: the agent writes the file itself (office direct), so the note names the
    library, not an engine tool it may not have (office3 xlsx_budget: 27 calls spent looking for make_spreadsheet)."""
    if list(caps or []) == ["edit"]:
        return EDIT_NOTE_DIRECT if direct else EDIT_NOTE
    caps = [c for c in caps if c in CAPS]
    if not caps:
        return ""
    # Release report, Nov 2026: "Make a slide that shows the TAM, SAM, and SOM" came back as a PNG drawn with Python,
    # with overlapping and gray text no check could see. A slide is a .pptx; a picture only when the user asks for one.
    pic = (" A slide or deck is a .pptx, never a picture drawn with code (PIL, matplotlib, HTML). If the user asks "
           "for an image of it, make the .pptx first, then export it with convert_document.") \
        if "presentation" in caps else ""
    if direct:
        how = "; ".join(f"{CAPS[c][0]}: {DIRECT[c]}" for c in caps)
        return (SEP + f"[meshpool] The user asks for {labels(caps)}. Write "
                + ("these files" if len(caps) > 1 else "this file")
                + f" yourself ({how}) in the project folder under the exact name the user gave, check it once "
                "(reopen it; recalculate through LibreOffice headless only when computed values are asked for) "
                "and say where it is. Do not answer that "
                "you cannot, or hand over code to paste. For open details pick sensible defaults and say which. Fix "
                "real defects only." + pic + " If the message does not ask for a new file, ignore this note.")
    how = "; ".join(f"{CAPS[c][0]}: {CAPS[c][1]}" for c in caps)
    return (SEP + f"[meshpool] The user asks for {labels(caps)}. Make "
            + ("these files" if len(caps) > 1 else "this file")
            + f" with the office tools ({how}), save in the project folder under the name the user gave, check it, "
            "and say where it is. Do not answer that you cannot, or hand over code to paste. For open details use "
            "the recommended defaults (make_deck: brief_ok=true and save_as with the "
            "user's file name) and say which; ask at most one question, only if "
            "it changes the whole file. Fix real defects only; rebuild at most once." + pic
            + (one_slide_note(asked) if "presentation" in caps else "") + " If the message does "
            "not ask for a new file, ignore this note.")


def pick(caps, current: str, ranked: list[str], ready: dict) -> str | None:
    """The harness to run a message that needs `caps`: the current one when it can; else the first in `ranked`
    (Auto's order for the task) that is ready and can; else any ready one that can; else None (no agent can)."""
    need = set(caps)
    if not need:
        return current
    if need <= of_harness(ready.get(current) or {}):
        return current
    for hid in [*ranked, *ready]:
        h = ready.get(hid)
        if h and h.get("type") != "auto" and need <= of_harness(h):
            return hid
    return None
