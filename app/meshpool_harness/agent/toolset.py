"""Which tools a Work chat's request lists. The tools for the job in front of it, not all of them.

A memo, a letter or a CV gets make_document and the edit tool, a workbook its tools, a deck its tools, a question none
of them. Every other tool stays one step away: the lookup tool (mcp_assist.FIND) returns its full description and lists
it from the next step on, and a call to a tool that is there but not listed simply runs, also under its short name.

  start(agent, asked)      a new message: decide its tools. They stay for the whole turn, and only grow in it.
  offer(agent, own, mcp)   the list to send. Order: what every request has, the lookup tool, this job's tools, tools
                           looked up. The first part never moves, so a provider's cache can hold.
  resolve(agent, message)  "make_document", which was not listed, becomes the tool's full name.
  engines(text)            the message asks for a new document, deck, report or model (office_intent's rule, and
                           letters, CVs, speeches, plans and the like, in English and Arabic, with typing mistakes).

Words decide, not a model. Too many tools cost a few hundred tokens, too few can cost the job, so in doubt the tools stay:
a plain question, a thank you or a picture brings none, and leaves those of a file the chat made where they are. What a chat works on is read from its own messages, so it
is the same after a restart, and "change the date" after three other questions still gets the edit tool, as does the
answer to a question meshpool asked before it began. agent/core.py asks this module only on the lean Work route."""
from __future__ import annotations

import difflib
import json
import os
import re
import unicodedata
from pathlib import Path

from meshpool_harness.agent import mcp_assist as MA
from meshpool_harness.capabilities import _EDIT, _MAKE, SEP

FIND = MA.FIND
OFFICE, HELPER = "mcp__meshpool_office__", "mcp__meshpool_assistant__"
ALWAYS = {"memory_save", "project_note", "search_chats", "read_document"}    # of meshpool's own servers
NEVER = {"run_subtasks"}                                    # delegate_task's old form
# Whoever makes a file looks at its pages, and can hand it over as a PDF: with every file job, as in Claude Cowork. An Arabic
# "one page with a chart" from a workbook came without them, so nobody saw the page (26 Dec 2026).
LOOK = ("view_output", "convert_document")
# The tools of each job, by short name, in the order they are listed. A job is "document", "document edit" and so on.
JOBS = {
    "document": ("make_document", "edit_office_file", "check_document", *LOOK),
    "document edit": ("edit_office_file", "check_document", *LOOK),
    "deck": ("edit_office_file", *LOOK),            # written by the model and looked at by it (chat_text.PAGES)
    "deck look": ("make_deck", "add_slides", "office_job_status", "check_deck"),     # in the company look of Settings
    "deck edit": ("edit_office_file", *LOOK),
    "deck add": ("add_slides", "edit_office_file", *LOOK),
    "deck here": ("revise_slides", "add_slides", "edit_office_file", "convert_document", "check_deck"),   # the chat has a finished deck
    "deck sent": ("edit_office_file", *LOOK),     # the person's own deck: changed in place, never redrawn
    "template": ("house_template", "deck_profile", "deck_idmap", "deck_structure", "deck_fill", "deck_check"),
    "workbook": ("edit_office_file", "recalc_and_read", "check_workbook", *LOOK),
    "workbook edit": ("edit_office_file", "recalc_and_read", "check_workbook", *LOOK),
    "study": ("excel_map", "excel_trace", "excel_whatif", "excel_diff", "excel_audit"),
    "finance": ("office_task", "fetch_financials", "read_financials", "research_pack", "office_find", "edit_office_file",
                "recalc_and_read", "check_workbook"),
    "pdf": ("make_pdf",),
    "convert": ("convert_document",),
    "logo": ("company_logo",),
    "later": ("schedule_task", "list_scheduled_tasks", "delete_scheduled_task"),
    "memory": ("memory_view", "memory_forget"),
    "browser": (),                                          # every tool of the browser server
}
ORDER = list(dict.fromkeys(n for names in JOBS.values() for n in names))
_BY_EXT = {"doc": "document", "docx": "document", "ppt": "deck", "pptx": "deck", "xls": "workbook", "xlsx": "workbook",
           "xlsm": "workbook"}
_EXT = re.compile(r"\.(docx?|pptx?|xls[xm]?)(?![a-z0-9])", re.I)
_KIND_OF_TOOL = {"make_document": "document", "make_deck": "deck", "revise_slides": "deck", "add_slides": "deck",
                 "check_workbook": "workbook", "recalc_and_read": "workbook"}

# ---------------------------------------------------------------------------------------------------------- the words
# Nouns that name a file by themselves, and those that need a making verb ("report the total" is not a report).
_NOUNS = {
    "document": (r"(?:cover )?letters?|memos?|memorand(?:um|a)|cvs?|r[eé]sum[eé]s?|curriculum vitae|proposals?|press releases?|"
                 r"word (?:doc\w*|files?)|docx?|one[- ]pagers?|eulog(?:y|ies)|white ?papers?|handbooks?",
                 r"documents?|reports?|speech(?:es)?|toasts?|plans?|contracts?|agreements?|ndas?|minutes|agendas?|polic(?:y|ies)|"
                 r"manuals?|guides?|checklists?|itinerar(?:y|ies)|newsletters?|certificates?|questionnaires?|job descriptions?|"
                 r"leases?|brochures?|leaflets?|flyers?|board packs?|(?:a|my|her|his|our) will|"
                 r"references?|recommendations?|statements?|briefs?|briefings?|papers?|essays?|notices?|invoices?|quotes?|"
                 r"quotations?|programmes?|biograph(?:y|ies)|bios?|word|forms?|(?:one|two|three|four|five|six|\\d+)[- ]pages?"),
    "deck": (r"(?:slide |pitch )?decks?|power ?points?|pptx?s?|slideshows?|presentations?", r"slides?"),
    "workbook": (r"excel|xlsx?|spreadsheets?|workbooks?|timesheets?|google sheets?",
                 r"budgets?|trackers?|inventor(?:y|ies)|price ?lists?|cash ?flows?|forecasts?|rotas?|rosters?|sheets?|"
                 r"schedules?|ledgers?|registers?|p ?& ?l|profit and loss|balance sheets?"),
}
_RX = {k: [re.compile(rf"(?<![\w./\\-])(?:{x})(?![\w])(?![./\\]\w)(?!\s*#?\d)", re.I) for x in v] for k, v in _NOUNS.items()}
# The same in Arabic, after _plain() has made the letters one form. A noun may carry "the", "and", "for", "with".
_AR = {
    "document": (r"خطاب|رساله|رسالة|سيره ذاتيه|سيرتي الذاتيه|سي ?في|مذكره|مقترح|بيان صحفي|(?:ملف|مستند) وورد|وورد|خطبه",
                 r"تقرير|كلمه(?= (?:ل|عن |في |بمناسب|ترحيب|شكر|افتتاح|تخرج))|خطه|عقد|اتفاقيه|محضر|جدول اعمال|سياسه|دليل|شهاده|توصيه|"
                 r"وثيقه|مستند|انذار|اقرار|طلب(?= (?:اجازه|استقاله|نقل|وظيفه|توظيف|سلفه))|استقاله|جواب|نشره|برنامج|فاتوره|عرض سعر|"
                 r"نموذج|مقال|اعلان"),
    "deck": (r"عرض (?:ال)?(?:تقديمي|بوربوينت|باوربوينت)|بوربوينت|باوربوينت|برزنتيشن|بريزنتيشن", r"شرائح|شريحه|سلايد\w*"),
    "workbook": (r"اكسل|ايكسل|اكسيل|جدول بيانات", r"ميزانيه|موازنه|جدول|كشف|قائمه اسعار|جرد|حسابات"),
}
_AR_RX = {k: [re.compile(rf"(?<!\w)(?:[وفبلك]|ول|لل|ب|فب)?(?:ال)?(?:{x})(?:\w{{0,2}})(?!\w)") for x in v] for k, v in _AR.items()}
_AR_MAKE = re.compile(r"(?<!\w)[وف]?(?:ا?كتب|نكتب|تكتب|ا?عمل|تعمل|جهز|تجهز|حضر|انشئ|انشيء|سوي?|تسوي|صمم|ابغي?|ابي|اريد|نريد|عايز|عايزه|عاوز|"
                      r"محتاج|احتاج|نحتاج|صغ|اعد|بدي|طلع|ساعدني|حول|ترجم|ابن)(?:ه|ها|لي|لنا|ه لي|ي)?(?!\w)")
_AR_EDIT = re.compile(r"(?<!\w)[وف]?(?:غير|عدل|صحح|صلح|احذف|امسح|شيل|اضف|ضيف|زود|زد|بدل|استبدل|حدث|اختصر|قصر|طول|رتب|انقل|خلي?|حط|ضع|"
                      r"كبر|صغر|لون|ترجم|اجعل|نسق)(?:ه|ها|ي|هم|لي)?(?!\w)")
_MORE_EDIT = re.compile(r"\b(?:make (?:it|this|that|them|these|the)|short(?:er|en)|longer|bigger|smaller|move|put|use|undo|instead|redo|"
                        r"rename|colou?r|bold|merge|split|also|again|chnage|cahnge|chagne|updte|delte|edt|fx)\b", re.I)
_VERB_TYPOS = re.compile(r"\b(?:wri?te?|wirte|wrtie|rite|mke|maek|mak|creat|craete|crate|prepair|prepar|drft|darft|genrate|desing|bild)\b", re.I)
_CONVERT = re.compile(r"\b(?:convert|export|save (?:it |this |that |them |the \w+ )?(?:as|to)|turn .{1,60}?\b(?:in)?to|(?:change|make) .{1,60}?\binto)\b|"
                      r"(?<!\w)(?:حول|تحويل|صدر|بصيغه)(?:ه|ها|لي)?(?!\w)", re.I)
_TO_FORMAT = re.compile(r"\b(?:to|as|into) (?:an? )?(?:\w+ )?(?:pdf|word|docx|excel|xlsx|powerpoint|pptx)\b", re.I)
_PDF = re.compile(r"(?<!\w)(?:\.?pdfs?|(?:ال)?(?:بي دي اف|بدف))(?!\w)", re.I)
_FINANCE = re.compile(r"\b(?:dcf|lbo|comps|comparable compan\w+|three[- ]statement|3[- ]statement|valuation)\b", re.I)
_STUDY = re.compile(r"\b(?:audit|trace|precedents?|dependents?|what[- ]?if|sensitivit\w+|compare|differences?|diff|broken|errors?|"
                    r"where does .{1,40} come from|understand|how .{1,30} works?)\b|(?<!\w)(?:راجع|قارن|دقق|تتبع)", re.I)
_TEMPLATE = re.compile(r"\btemplates?\b|\b(?:from|keep(?: only)?|with|using) slides? \d|\.potx\b|(?<!\w)(?:ال)?قالب", re.I)
_LOGO = re.compile(r"\blogos?\b|(?<!\w)(?:ال)?(?:شعار|لوجو|لوغو)", re.I)
_LATER = re.compile(r"\b(?:remind(?:er|ers)?|schedul\w*|every (?:other )?(?:day|morning|evening|night|week|month|hour|year|mon|tue|wed|thu|"
                    r"fri|sat|sun|weekday)\w*|daily|weekly|monthly|hourly|each (?:day|morning|week|month)|later today|automatically|"
                    r"(?:tomorrow|tonight|on \w+day|next \w+) at \d)|(?<!\w)(?:ذكرني|تذكير|كل (?:يوم|صباح|اسبوع|شهر|ساعه|احد|اثنين)|"
                    r"جدوله|يوميا|اسبوعيا|شهريا)", re.I)
_MEMORY = re.compile(r"\b(?:forget|memor(?:y|ies)|remember(?:ed)?|know about me)\b|(?<!\w)(?:انس|تنسي?|ذاكره|ذاكرتك|تعرف عني)(?!\w)", re.I)
_HI = r"^\W*(?:(?:hi|hey|hello|ok|okay|so|and|btw|by the way|quick question|also|please|pls)[\s,:!-]+)*"
_WH = r"(?:what|wat|wht|who|whom|whose|when|where|why|how|hw|which|wich)"
_AR_WH = r"(?:ما|ماذا|مين|من هو|من هي|كم|متي(?! ما)|اين|فين|وين|ليش|ليه|لماذا|كيف|ازاي|ايش|شو|ايه)"
# A question to answer in words, whatever verb is in it: "how do I write a cover letter?", "should I make a will?". Not a
# request in the form of one ("is it possible to ...", "do you mind ...", "هل يمكنك ..."), nor "do it again", "have it ready",
# "what I need is ...", "when you have finished ...", "why not add ...".
_ASKS = re.compile(_HI + rf"(?:{_WH}(?:'?s| (?:is|are|was|were|am|do|does|did|will|would|can|could|should|has|have|had|to))|"
                   r"(?:is|are|was|were)(?! (?:it|this|that|there) (?:\w+ )?(?:possible|ok|okay|alright|fine|(?:a|any) (?:way|chance))\b| you able\b)|"
                   r"does|did|am|should|do (?:you know|i|we|they|people|the \w+ (?:need|have))|(?:has|have) (?:i|we|they)|"
                   r"(?:(?:can|could|would|will) you )?(?:tell me|explain|say)|calculate|define|احسب|اشرح|"
                   r"هل(?! (?:من )?(?:ال)?(?:ممكن|يمكن\w*|تستطيع\w*|تقدر\w*|بامكان\w*|بالامكان|يمديك|لك ان))|"
                   rf"{_AR_WH}(?= (?:هو|هي|هذا|هذه)\b)|(?:كيف|ازاي|كم|من هو|من هي))(?![\w'])", re.I)
# The same with nothing in it that makes or changes: "what icons fit a page about water", "why so many".
_ASKS_BARE = re.compile(_HI + rf"(?:(?!when|where){_WH}(?! (?:i|we|you|he|she|they|it|it's|the|my|our|this|that|if|a|an|about|not|\w+n't)\b)|{_AR_WH})(?![\w'])", re.I)
_SUM = re.compile(r"^\W*\d[\d\s.,]*(?:[-+*/x×÷^%=]|times|plus|minus|by|divided by|percent of|في|ضرب|زائد|ناقص|علي)\s*(?:of )?\d", re.I)
_THEN = re.compile(r"\b(?:and|then)\b|[,،;]|\s(?=و\w)")
_BACK = re.compile(r"^\W*(?:what|how) (?:about|if)\b|^\W*(?:ماذا (?:عن|لو)|طيب و)", re.I)     # "what about March?": a change, asked softly
# A question about the file itself ("why is there no date?", "is the total right?"): what comes next is often the repair.
_ITS = re.compile(r"\b(?:it|its|it's|this|that|these|those|them|there)\b|"
                  r"\b(?:the|my|our|your) (?:\w+ ){0,2}(?:%s|dates?|totals?|titles?|pages?|tables?|columns?|rows?|cells?|sections?|paragraphs?|"
                  r"headings?|sentences?|words?|figures?|numbers?|charts?|fonts?|formulas?|file)\b|"
                  r"(?<!\w)(?:هذا|هذه|هاي|هاد|هذي|فيه|فيها|منه|منها|(?:ال|لل)(?:%s|تاريخ|مجموع|اجمالي|عنوان|صفحه|فقره|رقم|ارقام|ملف))(?!\w)"
                  % ("|".join(x for v in _NOUNS.values() for x in v), "|".join(x for v in _AR.values() for x in v)), re.I)
_THANKS = re.compile(r"\W*(?:(?:many |ok(?:ay)? |great |perfect |cool |no )*(?:thanks?|thank you|thx|ty|cheers|great|perfect|cool|hi|hello|"
                     r"good (?:morning|evening))(?: so much| a lot| very much| you)?|شكرا(?: جزيلا| لك)?|تسلم|ممتاز|مرحبا|السلام عليكم)\W*", re.I)
# Session._save_files puts these on a message with files
_ATTACHED = re.compile(r"(?m)^(?:Attached files \(in [^)\n]*\): |The user's own files? (?:is|are) at: ).*$")
# "make this friendlier: Send me the numbers": the text is in the message, no file is meant
_PASTED = re.compile(r"^\W*(?:(?:please|can you|could you) )*(?:make (?:this|it)|translate|rewrite|rephrase|reword|proofread|shorten|fix|correct|"
                     r"summari[sz]e|ترجم|صحح|لخص|اعد صياغه)[^:\n]{0,60}[:\n]\s*\S", re.I)
_LONE = {"letter", "letters", "memo", "resume", "proposal", "report", "speech", "contract", "document", "agreement", "presentation",
         "powerpoint", "slides", "spreadsheet", "workbook", "excel", "budget", "agenda", "newsletter", "certificate",
         "itinerary", "checklist", "خطاب", "رساله", "مذكره", "تقرير", "اتفاقيه", "ميزانيه", "بوربوينت", "اكسل", "شرائح", "مقترح"}
# Real words a typing mistake of the ones above must not be taken for.
_NOT_TYPO = {"better", "latter", "later", "litter", "setter", "matter", "demo", "exact", "expert", "excess", "gadget", "resumed",
             "assume", "consume", "present", "reports", "reporter", "support", "resort", "speed", "contact", "contacts", "contrast",
             "context", "slide", "sliders", "slices", "sides", "docs", "representation", "documented", "agreements", "excels", "proposed"}


def _said(text: str) -> str:
    """The person's own words: without the notes, and without the lines the app adds for files sent with them."""
    return _ATTACHED.sub("", str(text or "").split(SEP)[0]).strip()


def _plain(text: str) -> str:
    """Lower case, a straight apostrophe, and one form for Arabic letters people write in several ways (أ إ آ, ة ه, ى ي), no vowel signs."""
    t = re.sub(r"[\u064b-\u0652\u0640]", "", _said(text)[:6000].lower())
    return t.translate(str.maketrans("أإآٱةى\u2019", "ااااهي'"))


def _typo(t: str) -> str:
    """The kind of file a misspelled word means: "leter", "lettre", "presntation", "spredsheet". "" for none."""
    for w in dict.fromkeys(re.findall(r"[^\W\d_]{4,16}", t)):
        w = re.sub(r"^(?:ال|لل)", "", w)
        if w in _NOT_TYPO or len(w) < 4:
            continue
        hit = next((x for x in _LONE if sorted(x) == sorted(w)), "") or \
            next(iter(difflib.get_close_matches(w, _LONE, 1, 0.84)), "")
        for kind in _RX:
            if hit and any(rx.search(hit) for rx in (*_RX[kind], *_AR_RX[kind])):
                return kind
    return ""


def _acts(t: str) -> tuple[bool, bool]:
    """(asks for something to be made, asks for a change)."""
    return (bool(_MAKE.search(t) or _VERB_TYPOS.search(t) or _AR_MAKE.search(t)),
            bool(_EDIT.search(t) or _MORE_EDIT.search(t) or _AR_EDIT.search(t)))


def question(text: str) -> bool:
    """Only a question or a sum, not a request to make or change something: "What is 12 times 9?", "wats 5% of 80",
    "كم يساوي ١٢ في ٩". Not "can you make it shorter?", not "why is the total wrong? fix it", and nothing in doubt."""
    t = _plain(text).strip()
    if not re.search(r"[^\W\d_]{2}", t):
        return bool(_SUM.search(t))
    asked = False
    for s in re.findall(r"[^.!?؟\n]+[.!?؟]*", re.sub(r"(?<=\d)\.(?=\d)|\.(?=\w)", "_", t)):
        if not re.search(r"\w", s):
            continue
        if _BACK.search(s):
            return False
        q = bool(_ASKS.search(s) and not any(_starts(x) for x in _THEN.split(s)[1:]) or
                 (_ASKS_BARE.search(s) or _SUM.search(s)) and not any(_acts(s)))
        if not q and (any(_acts(s)) or s.rstrip().endswith(("?", "؟"))):
            return False
        asked = asked or q
    return asked


def _starts(part: str) -> bool:
    """This part of a sentence begins with an order: "... and put it in a memo"."""
    part = re.sub(r"^\W*(?:(?:then|please|also|you|maybe) )*", "", part)
    return any((m := rx.search(part)) and m.start() == 0 for rx in (_MAKE, _EDIT, _MORE_EDIT, _AR_MAKE, _AR_EDIT))


def kinds(text: str) -> set:
    """The jobs this message names: "document", "deck edit", "convert" ... Empty when it names none."""
    from meshpool_harness import office_intent as OI
    full = own = str(text or "").split(SEP)[0]
    if _PASTED.search(_plain(own)):                         # the text it is about says nothing about the job
        own = re.split(r"[:\n]", own.strip(), maxsplit=1)[0]
    t, out = _plain(own), set()
    if OI.valuation_job(own) or OI.statements_job(own):
        out.add("finance")
    if _LATER.search(t):
        out.add("later")
    if _MEMORY.search(t):
        out.add("memory")
    if question(own):
        return out
    if _FINANCE.search(t):
        out.add("finance")
    make, edit = _acts(t)
    named = {_BY_EXT[m.group(1).lower()] for m in _EXT.finditer(full)}     # a file by its name, or sent with the message
    bare = OI._FILE.sub(" ", t)
    acting = " \n ".join(x for x in re.split(r"[.!?؟;\n]+", bare) if any(_acts(x)))    # not every word of a pasted brief
    said = {k for k in _RX if _RX[k][0].search(bare) or _AR_RX[k][0].search(bare) or _RX[k][1].search(acting) or _AR_RX[k][1].search(acting)}
    if not named and not said and (make or edit or len(t.split()) <= 12):
        said = {x for x in [_typo(bare)] if x}
    convert = bool(_CONVERT.search(t)) and bool(named or said or _PDF.search(t)) or bool(_TO_FORMAT.search(t))
    if convert or _PDF.search(bare):
        out.add("convert")
    if _PDF.search(bare) and make and (said or not convert):
        out.add("pdf")
    new = make or not edit
    into = {k for k in said if re.search(rf"\b(?:in(?:to)?|as|on) (?:an?|another) (?:\w+ ){{0,3}}(?:{'|'.join(_NOUNS[k])})(?!\w)", bare)}   # "put it in a memo"
    for k in named | said:
        if k in named and (edit or not make or OI.names_output(own) and k == "workbook"):
            out.add(k + " edit")
        if k in said and (new or k in into) or k in named and make and not convert and not said - {k}:
            out.add(k)
        if k in said and edit and not make:
            out.add(k + " edit")
    if OI.engines_wanted(own) and not out & {"document", "deck", "workbook", "finance"}:
        out.add("document")
    if any(k.startswith("deck") for k in out):
        if OI.adds_slides(own):
            out = out - {"deck"} | {"deck add", "deck edit"}
        if _TEMPLATE.search(t) and (named or edit):
            out.add("template")
    if any(k.startswith("workbook") for k in out) and _STUDY.search(t):
        out.add("study")
    if _LOGO.search(t) and out:
        out.add("logo")
    return out


def engines(text: str) -> bool:
    """A new document, deck, report or model, to be made with its tool and not by a script: office_intent's rule, and the
    letters, CVs, speeches and plans it does not know. Not a change to a file the message names."""
    from meshpool_harness import office_intent as OI
    if OI.engines_wanted(text):
        return True
    own = str(text or "").split(SEP)[0]
    return bool(kinds(own) & {"document", "deck"}) and not _EXT.search(own) and not OI.code_first(own) and not OI.names_output(own)


def note(text: str) -> str:
    """What goes with a message that only wants a file in another format, in place of the notes on how to build one."""
    return SEP + ("[meshpool] The file is there already: call convert_document on it once, then say where the new one is. Do not "
                  "write it again by hand.") if kinds(text) == {"convert"} and _EXT.search(str(text or "").split(SEP)[0]) else ""


# ----------------------------------------------------------------------------------------------- what the chat works on
def _short(name: str) -> str:
    return str(name).rsplit("__", 1)[-1]


def _norm(name: str) -> str:
    return str(name).replace("-", "_")


def _own_words(m: dict) -> str:
    c = m.get("content")
    return (c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c or [] if isinstance(p, dict))).split(SEP)[0]


def _office(jobs) -> set:
    return {j for j in jobs if j.split()[0] in _RX or j == "finance"}


def before(messages) -> tuple[str, set, set, bool]:
    """What the chat works on: (the kind of its last office file, the jobs asked for then, meshpool's own tools used then,
    nothing was made yet). An ask that got a question back counts, so its answer finds the tools of the job. Jobs that are
    no office file ("remind me") count for the message right after them."""
    kind, jobs, used, extra, turns = "", set(), [], set(), 0
    for m in reversed([x for x in messages or [] if isinstance(x, dict)]):
        words = _own_words(m) if m.get("role") in ("user", "assistant") else ""
        named = _EXT.findall(words)
        for f in reversed([(c.get("function") or {}) for c in m.get("tool_calls") or [] if isinstance(c, dict)]):
            n, hit = _short(f.get("name", "")), _EXT.findall(str(f.get("arguments") or ""))
            kind = kind or _KIND_OF_TOOL.get(n, "") or (_BY_EXT[hit[-1].lower()] if hit else "")
            if n in ORDER:
                used.append(n)
        made = bool(kind)
        if m.get("role") == "assistant" and named:
            kind = kind or _BY_EXT[named[-1].lower()]
        if m.get("role") != "user" or words.startswith("[") and not words.startswith(_STEER):
            continue
        jobs |= kinds(words.removeprefix(_STEER))
        if words.startswith(_STEER):                        # added while it worked: the same turn
            continue
        turns += 1
        if turns == 1:
            extra = {n for j in jobs - _office(jobs) for n in JOBS.get(j, ())} | set(used)
        if named:
            kind = kind or _BY_EXT[named[-1].lower()]
        if kind or _office(jobs):
            first = next(iter(sorted(_office(jobs))), "").split(" ")[0]
            return kind or ("workbook" if first == "finance" else first), _office(jobs), set(used) | extra, not made
        jobs, used = set(), []
        if turns >= 60:
            break
    return "", set(), extra, False


_BY_SCRIPT = ("exec_command", "shell", "bash", "bash_many", "run_code", "write_file", "apply_patch")


def made(messages) -> set:
    """The kinds of every office file this chat made or changed, from its tool calls: a workbook and a deck made before the memo are still
    there after a restart. A file that was only read or spoken of is none. Of steps that were shortened away, the files their note names."""
    from meshpool_harness.agent import compaction as CP
    from meshpool_harness.core import permrules as PR
    out = set()
    for m in [x for x in messages or [] if isinstance(x, dict)]:
        if m.get("role") == "user" and _own_words(m).startswith(CP.MARK):
            out |= {_BY_EXT[x.lower()] for x in _EXT.findall(_own_words(m).split(CP.USER_MARK)[0])}
        for f in [(c.get("function") or {}) for c in m.get("tool_calls") or [] if isinstance(c, dict)]:
            n, text = _short(f.get("name", "")), str(f.get("arguments") or "")
            if n in _KIND_OF_TOOL:
                out.add(_KIND_OF_TOOL[n])
            elif n == "edit_office_file":
                path = re.search(r'"path"\s*:\s*"((?:[^"\\]|\\.)*)"', text)           # not a file that one of its changes names
                out |= {_BY_EXT[x.lower()] for x in _EXT.findall(path[1] if path else "")}
            elif n in _BY_SCRIPT and _EXT.search(text) and PR._SAVES.search(text := text.replace('\\"', '"')):
                said = " ".join(a or b for _, a, _, b in PR._SAVED_AS.findall(text))     # no name in it: wb.save(out), so any it has
                out |= {_BY_EXT[x.lower()] for x in _EXT.findall(said or text)}
    return out


def _office_files(root) -> list[list[str]]:
    """The Word, Excel and PowerPoint files in a folder, each with the folders it lies in: not through a whole disk."""
    files = []
    for n, (d, subs, names) in enumerate(os.walk(root)):
        subs[:] = [x for x in subs if not x.startswith(".") and x not in ("node_modules", "venv")]
        at = os.path.relpath(d, root).split(os.sep) if d != str(root) else []
        files.extend([unicodedata.normalize("NFC", y) for y in (x, *at)] for x in names if _EXT.search(x) and not x.startswith("~$"))
        if n >= 300:
            break
    return files


def named_here(text: str, root, code: bool) -> bool:
    """The message says the whole name of an office file of this folder, without its ending: "in Hartley plan and hours, push the start".
    code: a chat of the Code tab, where README, test data or data are words of every day: there a name of three words or more."""
    def plain(x):
        return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", x).casefold()).split())
    said = f" {plain(str(text or '').split(SEP)[0])} "
    for name in {plain(re.sub(r"\.\w+$", "", x[0])) for x in _office_files(root)} if len(said) > 4 else ():
        if len(name) > 2 and re.search(r"[^\W\d]", name) and name.count(" ") >= 2 * code and re.search(rf" [وبلف]?{re.escape(name)} ", said):
            return True
    return False


def opened(messages) -> set:
    """The tools that change the office files this chat has opened with read_document: whoever reads the workbook may be asked to change it."""
    out = set()
    for m in [x for x in messages or [] if isinstance(x, dict)]:
        for f in [(c.get("function") or {}) for c in m.get("tool_calls") or [] if isinstance(c, dict)]:
            if _short(f.get("name", "")) == "read_document":
                out |= {n for x in _EXT.findall(str(f.get("arguments") or "")) for n in JOBS[_BY_EXT[x.lower()] + " edit"]}
    return out


def made_here(messages, root) -> bool:
    """This chat made or changed an office file: for a chat in the person's folder after a restart. What a note names, or a script that
    was written to a file, counts only when such a file is there, for a script in the folder it names: code that exports a workbook has
    made none yet, and its tests may hold a "report.xlsx". A note doesn't say whether a file it names was made or only read."""
    from meshpool_harness.agent import compaction as CP
    files = []

    def there(text: str, folders: bool = True) -> bool:
        if not files:
            files.extend(["", *_office_files(root)])      # looked for once
        text = unicodedata.normalize("NFC", text)
        return any(all(y in text for y in (x if folders else x[:1])) for x in files[1:])
    kept = []
    for m in [x for x in messages or [] if isinstance(x, dict)]:
        if m.get("role") == "user" and _own_words(m).startswith(CP.MARK) and not there(_own_words(m).split(CP.USER_MARK)[0], False):
            continue
        calls = []
        for c in [c for c in m.get("tool_calls") or [] if isinstance(c, dict)]:
            f = c.get("function") or {}
            try:                                          # "\\u0645" in the arguments is a letter of the name
                text = "\n".join(map(str, json.loads(f.get("arguments") or "{}").values()))
            except (ValueError, AttributeError):
                text = str(f.get("arguments") or "")
            if _short(f.get("name", "")) not in _BY_SCRIPT or not _EXT.search(text) or not (
                    _short(f.get("name", "")) in ("write_file", "apply_patch") or re.search(r"\bcat\s*>|\btee\b", text)) or there(text):
                calls.append(c)
        kept.append({**m, "tool_calls": calls})
    return bool(made(kept))


def _asked_back(messages) -> bool:
    """meshpool's last reply ended with a question to the person."""
    last = next((_own_words(m) for m in reversed(messages or []) if isinstance(m, dict) and m.get("role") == "assistant"
                 and _own_words(m).strip()), "")
    return bool(re.search(r"[?؟]", last[-300:]))


_STEER = "[Added by the user while you were working]"       # Agent.send puts it on what is added in a running turn


def _in_folder(root) -> str:
    """The kind of the office files in the chat's folder ("" for none, "document" when there are several kinds)."""
    try:
        there = {_BY_EXT[m.group(1).lower()] for i, p in enumerate(Path(root).iterdir()) if i < 300
                 and not p.name.startswith(("~$", ".")) and (m := _EXT.search(p.name[-6:]))}
    except (OSError, TypeError):
        return ""
    return there.pop() if len(there) == 1 else "document" if there else ""


def _on_the_web(messages) -> bool:
    """The browser was used in the turn before this message."""
    for m in reversed([x for x in messages or [] if isinstance(x, dict)]):
        if any(_short((c.get("function") or {}).get("name", "")).startswith("browser") for c in m.get("tool_calls") or []):
            return True
        if m.get("role") == "user" and not _own_words(m).startswith("["):
            return False
    return False


def _follows(own: str, said, waits: bool) -> bool:
    """This message goes on with the file the chat works on. waits: it was asked for and is not made yet."""
    from meshpool_harness.agent import make_image as MI
    p, back = _plain(own).strip(), _asked_back(said)
    if _THANKS.fullmatch(p) or not re.search(r"[^\W\d_]{2}", p):      # "great", "12": the answer to a question, or nothing
        return back
    if question(own):
        return waits and back or any(_acts(p)) or bool(_ITS.search(p) or re.search(_HI + r"(?:explain|define|اشرح)", p, re.I))
    return not MI.asks(own) or bool(_ITS.search(p))


def start(agent, asked: str, deck: str = "", how: str = "engine") -> None:
    """deck: the finished deck this chat has (how: built by the "engine", "made" by a script of this chat, or "sent" in). Its slides go to the model with the message, so its tools
    do too, whatever the words are and whether or not the chat was closed since. A new message: the tools it gets. A follow-up ("change the date", "shorter", "investors") keeps those of the file
    the chat works on, and so does a question about it; a chat that made no file yet has what every chat has."""
    from meshpool_harness.agent.core import _WEB_ASK
    own, said = str(asked or "").split(SEP)[0], getattr(agent, "messages", None)
    jobs, want = kinds(own), set()
    kind, then, used, waits = before(said)
    follows = _follows(own, said, waits)
    if getattr(agent, "office_revisions", False):
        jobs.add("document edit")
    if getattr(agent, "deck_followup", ""):
        jobs = {j for j in jobs if j != "deck"} | {"deck edit"}
    if "deck" in jobs:
        from meshpool_harness.chat_text import company_look
        jobs = jobs | {"deck look"} if company_look() else jobs
    office = _office(jobs)
    if follows:
        if not kind and _acts(_plain(own))[1] and not question(own):
            kind = _in_folder(getattr(agent, "root", None))
        # "update the budget section" may be about the memo: only a new file, or one named, is surely another job
        if not office or not _EXT.search(own) and all(j.endswith(" edit") for j in office):
            want = {n for j in ({kind + " edit"} if kind else set()) | then for n in JOBS.get(j, ())} | used
    elif kind and not waits:                       # "should we?" about the paper it made: the list stays as it was
        want = {n for j in {kind + " edit"} | then for n in JOBS.get(j, ())} | used
    want |= {n for j in jobs for n in JOBS.get(j, ())}
    if kind and not waits:                         # nothing leaves the list of a chat with a file: a shorter list costs more
        want |= (getattr(agent, "_tools_for", None) or set()) | {n for k in made(said) for n in JOBS[k + " edit"]}
    if office or deck:                             # the note beside the pack: what else is wanted often stands in a file of theirs
        want.add("make_document")
    if deck and (follows or any(j.startswith("deck") for j in jobs)):
        want |= set(JOBS["deck here" if how == "engine" else "deck sent"])
    if not office and (re.search(_WEB_ASK, own, re.I) or follows and _on_the_web(said)):
        want.add("browser")
    agent._tools_for, agent._tools_found = want, []


def add(agent, text: str) -> None:
    """The person added something while the turn runs: its tools join at the end, nothing leaves."""
    found = getattr(agent, "_tools_found", None)
    if found is not None:
        have = getattr(agent, "_tools_for", set())
        found += [n for n in ORDER if n in {x for j in kinds(text) for x in JOBS.get(j, ())} - set(have) - set(found)]


# ------------------------------------------------------------------------------------------------------------- the list
WHAT = ("Get a tool that is not in this list. Say what you need in a few words, or name the tool: it comes back with its full "
        "description, and you can call it from the next step. Look here before you say that something cannot be done or "
        "write a script for it. The rest of the tools: ")


class Box(MA.LazyTools):
    """The lookup behind FIND. core.py runs it (Agent._run_tool_raw); it finds by meaning in English and Arabic."""

    def __init__(self, agent):
        super().__init__("work")
        self.agent = agent

    # what people call a thing -> words of the tool that does it
    SAME = (("word docx letter memo cv resume report contract paper write", "make_document"), ("powerpoint pptx slides presentation deck", "make_deck"),
            ("change edit modify update fix replace", "edit_office_file"), ("pdf", "make_pdf convert_document"),
            ("convert export format save turn", "convert_document"), ("excel xlsx spreadsheet workbook calculate formula", "recalc_and_read check_workbook"),
            ("remind reminder later schedule daily weekly", "schedule_task"), ("forget", "memory_forget"), ("logo", "company_logo"),
            ("icon icons", "find_icon"), ("template", "house_template deck_profile"), ("audit errors", "excel_audit"), ("dcf valuation financials statements", "fetch_financials"),
            ("chart data analyse analyze csv", "analyze_data"), ("browser website click page", "browser_open"),
            ("خطاب رساله مذكره وثيقه مستند وورد سيره تقرير", "make_document"), ("عرض شرائح بوربوينت", "make_deck"), ("تعديل عدل غير تغيير", "edit_office_file"),
            ("تحويل حول صيغه", "convert_document"), ("اكسل جدول ميزانيه", "recalc_and_read check_workbook"), ("تذكير ذكرني جدوله", "schedule_task"))

    def search(self, all_, query: str = "", names=None, limit: int = 4) -> str:
        by = getattr(self.agent, "_tools_rest", None) or {s["function"]["name"]: s for s in all_}
        text = " ".join([str(query or ""), *(str(n) for n in (names if isinstance(names, list) else [names] if names else []))])
        q = _plain(text)
        words = set(re.findall(r"\w{3,}", q.replace("_", " "))) - {"the", "and", "for", "with", "tool", "tools", "file", "files", "that", "this",
                                                                      "need", "can", "make", "create"}
        words |= {re.sub(r"^(?:ال|لل)", "", w) for w in words}
        exact = [n for n in by if re.search(rf"(?<!\w){re.escape(_short(n))}(?!\w)", q)]
        hinted = {x for keys, tools in self.SAME if words & set(keys.split()) for x in tools.split()}
        score = {}
        for n, s in by.items():
            mine, says = set(_short(n).lower().split("_")), _plain(s["function"].get("description") or "")
            score[n] = 4 * (_short(n) in hinted) + 3 * len({w for w in words if any(w.startswith(m) or m.startswith(w) for m in mine if len(m) > 2)}) + \
                sum(bool(re.search(rf"(?<!\w){re.escape(w)}", says)) for w in words)
        best = max(score.values(), default=0)
        picked = exact or [n for n in sorted(by, key=lambda n: -score[n]) if score[n] and score[n] * 2 >= best][:limit]
        if not picked:
            return "No tool matches that. Use other words, or a name from this tool's description. The names: " + _index(by)
        self.agent._tools_found += [n for n in picked if n not in self.agent._tools_found]
        from meshpool_harness.chat_text import company_look
        new = "\n\nA new deck: write it yourself, $TMPDIR/slides.md says how. make_deck is for a deck it made before." \
            if any(_short(n) == "make_deck" for n in picked) and not company_look() else ""
        return "You can call these now:" + "".join(
            f"\n\n{n}\n{f.get('description', '')}\nparameters: {json.dumps(f.get('parameters', {}), ensure_ascii=False)}"
            for n in picked for f in [by[n]["function"]]) + new


def _index(names) -> str:
    """The short names, the browser's as one."""
    short = [_short(n) for n in names]
    web = [n for n in short if n.startswith("browser")]
    return ", ".join([n for n in short if n not in web] + (["browser_open (the browser)"] if web else [])) + "."


def _job_list(want, found, rest: dict, browser: set) -> list:
    """The names in `rest` to list: this job's in ORDER, then what was looked up, in the order it was found."""
    at = {_short(n): n for n in rest}
    out = [at[n] for n in ORDER if n in want and n in at]
    out += [n for n in rest if "browser" in want and n in browser]
    out += [n for f in found for n in ([f] if f in rest else [at[f]] if f in at else [])]
    return list(dict.fromkeys(out))


def _data_only(schema: dict) -> dict:
    """office_task without its slides engine. A new deck is written by the model with the page parts (chat_text.PAGES), and
    the engine is for a company look set in Settings. A finance chat still listed it with "use it for slide decks": the
    model handed over a finished buyout case, and the engine drew a buyout of its own, in another currency (27 Dec 2026)."""
    s = json.loads(json.dumps(schema))
    f = s["function"]
    f["description"] = ("Hand a data analysis with charts to meshpool's data engine and get the finished file back. Describe "
                        "the whole deliverable in `request`; list input files from the project folder in `files`. Slides: "
                        "write them yourself, $TMPDIR/slides.md says how.")
    f["parameters"]["properties"] = {k: v for k, v in f["parameters"]["properties"].items() if k in ("request", "files")} | {
        "engine": {"type": "string", "enum": ["data"]}}
    return s


def offer(agent, own: list, mcp: list, browser=()) -> list:
    """The tools of this request. own: meshpool's built-in ones, all of them; mcp: every tool of every server."""
    from meshpool_harness.core import tools as T
    want, found = getattr(agent, "_tools_for", None) or set(), getattr(agent, "_tools_found", None)
    if found is None:
        found = agent._tools_found = []
    chat = bool(getattr(agent, "chat_mode", False) or getattr(agent, "office_on", False) or want)
    from meshpool_harness.chat_text import company_look
    look = company_look()
    first, rest = [x for x in own if x["function"]["name"] != "office_task"], {}
    for x in mcp:
        n = _norm(x["function"]["name"])
        if _short(n) in NEVER or n.startswith("mcp__meshpool_web__"):
            continue
        if x["function"]["name"] in browser or n.startswith((OFFICE, HELPER)) and (
                _short(n) not in ALWAYS or n.startswith(OFFICE) and not chat):
            rest[x["function"]["name"]] = x
        elif not n.startswith("mcp__meshpool_") or n.startswith((OFFICE, HELPER)):
            first.append(x)
    if any(x["function"]["name"] == "office_task" for x in own) or _whole(agent):
        rest["office_task"] = T.SCHEMAS["office_task"] if look else _data_only(T.SCHEMAS["office_task"])
        if getattr(agent, "office_engines", False) and want and not {_short(n) for n in rest} & want:
            want = want | {"office_task"}                   # the office server is not there: its engines still are
    agent._tools_all = [x["function"]["name"] for x in first] + list(rest)
    agent._tools_rest, agent._lazy = rest, getattr(agent, "_lazy", None) if isinstance(getattr(agent, "_lazy", None), Box) else Box(agent)
    if len(rest) > 1:                                       # nothing to look up without the servers
        find = json.loads(json.dumps(MA.FIND_SCHEMA))
        find["function"]["description"] = WHAT + _index(rest)
        first.append(find)
    return first + [rest[n] for n in _job_list(want, found, rest, set(browser))]


def also(agent) -> list:
    """meshpool's built-in tools that may be called without being listed: never in plan mode, nor by a sub-agent or a
    checker, whose own lists say what they may do."""
    return ["office_task"] if "office_task" in (getattr(agent, "_tools_rest", None) or ()) and _whole(agent) else []


def _whole(agent) -> bool:
    """The chat itself, free to work."""
    return not (getattr(agent, "plan", False) or getattr(agent, "_is_grader", False) or getattr(agent, "_delegate_depth", 0))


def known(agent) -> list:
    """Every name that works in a call besides the listed ones, full and short: a call written as text is read with it."""
    rest = getattr(agent, "_tools_rest", None) or {}
    return [*rest, *(_short(n) for n in rest)] if rest else []


_LOOKS = re.compile(r"(?:mcp_)?(?:find|search|look_?up|load|get|list|more)_(?:more_)?tools?|tools?_(?:search|find|lookup)")


def resolve(agent, msg: dict) -> None:
    """A call to a tool that is there but not listed, under its short name or with a small slip in the prefix, gets the
    full name, and the tool is listed from the next step on. Names nobody has stay as they are."""
    rest = getattr(agent, "_tools_rest", None)
    if not rest:
        return
    for c in msg.get("tool_calls") or []:
        f = c.get("function") if isinstance(c, dict) else None
        name = f.get("name") if isinstance(f, dict) else None
        if not isinstance(name, str) or name in agent._tools_all and name not in rest:
            continue
        n = re.sub(r"^(?:functions?|tools?|default_api)[.:]", "", name.strip())
        hit = next((x for x in agent._tools_all if _norm(x) == _norm(n)), "") or next(
            (x for x in agent._tools_all if _norm(x).startswith("mcp__meshpool_") and _short(x) == _short(_norm(n)) and ("__" not in n or "meshpool" in n)), "")
        if hit:
            f["name"] = hit
            if hit in rest and hit not in agent._tools_found:
                agent._tools_found.append(hit)
        elif _LOOKS.fullmatch(n.lower()):
            f["name"] = FIND
