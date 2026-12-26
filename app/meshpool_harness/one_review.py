"""Who reads a finished file before the person gets it, when, and how often. The one place that decides it: for the
end-of-turn office check (office_finish.py), the look at what was made (agent/look.py) and the workbook engine's brief
(agent/office_jobs.py).

- Free checks written in code run every time (office_finish.check_file, engines/review/asked_for.py). They cost no call.
- A new letter, memo, plan or other Word document of the person's own is always read once: what a memo invents can only be seen by a reader (24
  December 2026: a lease date nobody gave). A report, a workbook or a deck only when stakes or size call for it: money, law, a board,
  a client, more than about three pages, or the person asks for a check. One reader, one checklist, one repair after it.
- The reader is the person who will really read it, taken from the request: a parent for a school letter, the landlord
  for a rent letter, the investment committee for a deal paper. The banker reads banking work only.
- A repair never makes a file worse: Kept holds the version before it and puts it back when the checks say so.

Everything here is a rule on the request's words and the file's size, so it is the same with every model."""
from __future__ import annotations

import contextlib
import difflib
import re
from dataclasses import dataclass
from pathlib import Path

PAGES = 3                 # more than this many pages (or slides, or sheets) is read by a model
WORDS_A_PAGE = 420
SEP = "\u200b"

# ---- what the stakes are ----------------------------------------------------------------------------------------------
_STAKES = [
    ("money", re.compile(
        r"\b(?:budgets?|invoices?|loans?|mortgages?|valuations?|dcf|lbo|pric(?:e|es|ing)|quot(?:e|es|ation)s? (?:for|to)|"
        r"quotations?|fees?|salar(?:y|ies)|payroll|tax(?:es)?|vat|financials?|financial (?:model|plan|statements?)|"
        r"forecasts?|cash ?flow|p&l|profit (?:and|&) loss|balance sheet|invest(?:ment|ors?|ing)|funding|fundrais\w+|grants?|"
        r"rent|deposits?|refunds?|compensation|wages|debts?|insurance|pensions?|costs?|savings|expenses?|revenues?|"
        r"earnings|(?:q[1-4]|quarterly|annual|yearly|full[- ]year) results)\b|"
        r"ميزاني[ةه]|موازن[ةه]|فاتور[ةه]|قرض|تمويل|استثمار|مستثمر|أسعار|راتب|رواتب|ضريب[ةه]|إيجار|ايجار|تكلف[ةه]|تكاليف", re.I)),
    ("legal", re.compile(
        r"\b(?:contracts?|agreements?|nda|leases?|tenanc(?:y|ies)|tenants?|landlords?|legal|lawyers?|solicitors?|attorneys?|courts?|"
        r"tribunal|lawsuits?|claims?|notice (?:to (?:end|quit|leave|vacate|terminate)|of termination|period)|terms (?:and|&) conditions|terms of service|licen[cs]e agreement|"
        r"dismissal|redundanc(?:y|ies)|resignation|settlement|power of attorney|visa|immigration|compliance|regulators?|"
        r"disciplinary|grievance|warranty|liability|(?:written|final|performance|formal) warning|(?:job|employment) offers?|offer letters?|consent forms?|last will|will and testament)\b|\b(?:write|draft|make|prepare)(?: me)? (?:a|my|our|his|her) will\b|"
        r"عقد|عقود|اتفاقي[ةه]|قانون|قانوني|محكم[ةه]|محامي|استقال[ةهت]|[إا]نذار|المالك|لمالك|وصي[ةه]", re.I)),
    ("a board", re.compile(
        r"\bboard (?!games?\b)(?:papers?|memos?|meetings?|members?|packs?|decks?|reports?|updates?|of|presentation|approval)|"
        r"\b(?:for|to|by|before) (?:the|our|my) (?:\w+ )?board\b(?! games?\b)|\b(?:trustees?|directors|shareholders?|steering committee|"
        r"steerco|investment committee|minister|ministry|parliament|council)\b|\bIC (?:memo|paper)\b|"
        r"مجلس (?:ال)?(?:إدارة|ادارة|الإدارة|الادارة)|للمجلس|الوزير|الوزارة|المساهمين", re.I)),
    ("a client", re.compile(
        r"\bclients?\b|\bproposals?\b|\btenders?\b|\brfp\b|\bbids?\b|\bpitch\b|\bstatement of work\b|\bcustomers? (?:letter|proposal)|"
        r"\b(?:to|for) (?:a|the|our|my) (?:\w+ )?customers?\b|عميل|العملاء|عطاء|مناقصة|عرض سعر", re.I)),
]
# A poem on the cost of love, a story about a boy who claims he can fly: the words above mean nothing in them.
_FOR_FUN = re.compile(r"\b(?:poems?|songs?|limericks?|bedtime story|(?:short )?stor(?:y|ies) (?:about|of|for)|bake sale|packing list|"
                      r"birthday|party invit\w+|thank[- ]you (?:notes?|cards?|letters?))\b|قصيدة|قصة عن", re.I)
# "contarct", "buget", "invoce": one typing mistake must not turn the reader off. Only long words, and never a real one.
_SPELL = ("contract", "agreement", "budget", "invoice", "landlord", "tenancy", "client", "proposal", "investor", "resignation",
          "salary", "mortgage", "valuation", "shareholder", "insurance")
_REAL = {"contact", "contacts", "contacted", "contrast", "contrasts", "contracted", "contractor", "contractors", "extract", "clint",
         "proposed", "propose", "proposes", "inventor", "designation", "disagreement", "agreements", "evaluation", "assurance",
         "insurances", "invoiced", "budgeted", "stakeholder", "stakeholders", "tendency", "vacancy", "salty", "celery"}
_BIG_SUM = re.compile(r"(?:[$€£¥]\s?|\b(?:usd|eur|gbp|sar|aed|egp)\s?)(\d[\d,.]*)\s?(k|m|mn|bn|million|billion|thousand)?\b|"
                      r"\b(\d[\d,.]*)\s?(k|m|mn|bn|million|billion|thousand)?\s?(?:pounds|dollars|euros|riyals?|dirhams?|usd|"
                      r"eur|gbp|sar|aed|egp)\b", re.I)
_CHECK = re.compile(
    r"\b(?:double|triple)[- ]?check|\bproof-?read|\bget it right\b|\bmust be (?:right|correct|perfect)\b|\bno mistakes\b|"
    r"\b(?:check|review|verify) (?:it|this|that|them|everything|your work|the (?:numbers|figures|totals|spelling|facts|result))\b|"
    r"\b(?:have|get) (?:it|this) (?:checked|reviewed)\b|\bmake sure (?:it|that|everything|all|the \w+)\b[^.]{0,20}\b(?:right|correct|accurate|adds? up)\b|"
    r"راجع(?:ه|ها|\s)|تأكد|دقق|بدون أخطاء", re.I)
_NO_CHECK = re.compile(
    r"\b(?:no|without|skip(?: the)?) (?:a |any )?(?:review|checks?|checking|proof-?reading)\b|"
    r"\b(?:don'?t|do not|no need to) (?:bother )?(?:check|review|proof-?read)\b(?! (?:back )?with (?:me|us)\b)|"
    r"\b(?:rough|quick) (?:first )?draft\b|بدون مراجعة", re.I)
_ROUGH = re.compile(r"\b(?:rough|quick) (?:first )?draft\b", re.I)
_ASKED_PAGES = re.compile(r"\b(\d{1,3})[- ](?:to[- ]\d{1,3}[- ])?(?:page|slide)s?\b|\b(four|five|six|seven|eight|nine|ten|twelve|"
                          r"fifteen|twenty)[- ](?:page|slide)s?\b", re.I)

# A change to a file that is there already: what changed is checked in code. Only a rewrite of a file that matters is read.
_CHANGE = re.compile(
    r"^\W*(?:(?:please|now|ok(?:ay)?|and|also|then|can you|could you|just)\W+)*(?:change|fix|update|replace|move|rename|add|"
    r"remove|delete|insert|correct|sort|filter|swap|make (?:it|the|this|that|them)|bold|highlight|merge|split|convert|get rid of|"
    r"straighten|crop|rotate|flip|compress|copy|zip|unzip|tidy|sign|put (?:all|these|them|my|(?:an?|the) [\w ]{2,30} (?:on|in|around|under|at)\b)|"
    r"export|save(?! money))\b(?!\s+(?:for|on|about|memo|plan|notice)\b)|^\W*(?:غيّ?ر|عدّ?ل|أضف|اضف|احذف|صحح|حوّ?ل)\b", re.I)
_REWRITE = re.compile(r"\b(?:rewrite|re-?draft|redo|re-?structure|revise|rework|translate|expand|summari[sz]e|write)\b|"
                      r"أعد (?:كتابة|صياغة)|ترجم", re.I)

# "Convert my notes into a board paper", "Make the client a proposal", "Sort out a contract for the cleaner": the first verb is
# one of a change, and what comes out is a new document. It is named with "a", or as what the thing is made into. What is
# added to a file ("add a payment clause to the contract") or done to it ("make the contract shorter") is a change.
_NEW_DOC = (r"(?:papers?|proposals?|contracts?|agreements?|nda|leases?|letters?|memos?|reports?|decks?|presentations?|budgets?|invoices?|"
            r"plans?|quotes?|quotations?|offers?|models?|cvs?|resumes?|briefs?|polic(?:y|ies)|statements?|summar(?:y|ies)|pitch|forecasts?|"
            r"tenders?|bids?|minutes|wills?|notices?|valuations?|dcf|lbo|appraisals?|applications?|business case|one-pagers?)"
            r"(?!\s+(?:clauses?|sections?|slides?|lines?|tables?|columns?|pages?|rows?|headers?|titles?|numbers?|dates?|tabs?|sheets?)\b)")
_GAP = r"(?:(?!(?:to|in|of|for|the|on|with|from|at|by|and)\b)[\w'&-]+\s+){0,4}"
_NEW = re.compile(
    rf"\b(?:make|put|turn|convert|merge|combine|split|copy|save|export|move|sort|fix up|tidy)\b"
    rf"[^.\n]{{0,80}}?\b(?:an?|new|into|as)\s+(?:(?:an?|our|the|my|new)\s+)*{_GAP}{_NEW_DOC}\b|"
    rf"\bmake\s+(?:me\s+|us\s+)?(?:the|this|our|my)\s+{_GAP}{_NEW_DOC}\s*(?=(?:for|about|on|to go|covering|based)\b|[.,!?]|$)|"
    rf"\b(?:make|create|write|draft|prepare|build|produce|draw up|put together)\s+(?:me\s+|us\s+)?an?\s+{_GAP}{_NEW_DOC}\b|"
    r"\b(?:split|add up)\b[^.\n]{0,80}\b(?:in|into|make|build|create)\s+an?\s+(?:\w+\s+){0,2}(?:spreadsheet|workbook|excel)\b|"
    r"(?:إلى|الى)\s+(?:مذكرة|تقرير|عرض|عقد|رسالة|خطاب|ورقة|ميزانية|موازنة|فاتورة|اتفاقية|اتفاق|مقترح|خطة)", re.I)

# ---- who reads it -----------------------------------------------------------------------------------------------------
_BANKING = re.compile(
    r"\b(?:dcf|lbo|m&a|mergers?|acquisitions?|fairness opinion|pitch ?book|investment bank\w*|investment committee|"
    r"IC (?:memo|paper)|deal (?:paper|memo|team|teaser)|(?:trading|transaction) (?:comps|multiples)|comparable companies|"
    r"precedent transactions?|leveraged|private equity|information memorandum|term sheet|ipo|wacc|equity research)\b|"
    r"لجنة الاستثمار|استحواذ|اندماج", re.I)
COMMITTEE = "a member of the investment committee"
BANKER = "a managing director at an investment bank"
_READERS = [
    (r"investment committee|\bIC (?:memo|paper)\b|deal (?:paper|memo)|لجنة الاستثمار", COMMITTEE),
    (r"\bparents?\b|\bpupils?\b|\bschool\b|أولياء الأمور|ولي الأمر|المدرسة", "a parent reading the school's letter at home"),
    (r"\blandlords?\b|\brent\b|\blease\b|\btenancy\b|المالك|إيجار|ايجار", "the landlord reading this letter"),
    (r"\btenants?\b|المستأجر", "the tenant reading this letter"),
    (r"\bboard (?!games?\b)|\btrustees?\b|\bdirectors\b|\bboard\W*$|مجلس|للمجلس", "a board member reading it before the meeting"),
    (r"\binvestors?\b|\bshareholders?\b|\bfundrais\w+|المستثمر|المساهم", "an investor deciding whether to invest"),
    (r"\bminist(?:er|ry)\b|\bcouncil\b|\bregulators?\b|الوزارة|الوزير", "the official deciding the case"),
    (r"\bcourt\b|\btribunal\b|\bclaim\b|المحكمة", "the judge reading the case"),
    (r"\btender\b|\brfp\b|\bbid\b|مناقصة|عطاء", "the buyer comparing this bid with others"),
    (r"\bclients?\b|\bproposal\b|\bpitch\b|\bcustomers?\b|عميل|العملاء", "the client deciding whether to say yes"),
    (r"\bbank\b|\bloan\b|\bmortgage\b|البنك|قرض", "the bank officer deciding the case"),
    (r"\binvoices?\b|فاتورة", "the person paying this invoice"),
    (r"\bcv\b|\bresume\b|\bcover letter\b|\bjob application\b|سيرة ذاتية", "the manager who is hiring"),
    (r"\bemployees?\b|\bstaff\b|\bteam\b|\bcolleagues?\b|الموظفين", "a colleague reading it at work"),
    (r"\bcontracts?\b|\bagreements?\b|\bnda\b|عقد|اتفاقية", "the other party before they sign"),
    (r"\bbudgets?\b|\bexpenses?\b|ميزانية|موازنة|تكاليف", "the person keeping to this budget"),
    (r"\bpatients?\b", "a patient reading it at home"),
    (r"\bstudents?\b|\bclass\b|الطلاب", "a student in the class"),
    (r"\breports?\b|\banalysis\b|تقرير", "the manager reading it before a decision"),
]
_READERS = [(re.compile(p, re.I), who) for p, who in _READERS]
_TO = re.compile(r"\b(?:to|for)\s+((?:[\w'&-]+\s*){1,5})|(?:إلى|الى|ل(?=ل|ـ|ولي|مجلس))\s*((?:\S+\s*){1,4})", re.I)
SOMEONE = "someone opening it for the first time"


def ask_of(request: str) -> str:
    return re.sub(r"\s+", " ", str(request or "").split(SEP)[0]).strip()


def _spelled(t: str) -> str:
    """The request with the words of _SPELL as they are spelled, to look for what is at stake."""
    def right(m):
        w = m.group().lower()
        one = w[:-1] if w.endswith("s") else w
        if w in _REAL or one in _REAL or one in _SPELL:
            return m.group()
        return next((x for x in _SPELL if sorted(x) == sorted(one)), "") or \
            next(iter(difflib.get_close_matches(one, _SPELL, 1, 0.84)), m.group())
    return re.sub(r"[A-Za-z]{5,13}", right, t)


def _says_it_is(path) -> str:
    """The first line of a file, for a message that only says "do it again for the gardener"."""
    if path is None or Path(path).suffix.lower() not in (".docx", ".pptx"):
        return ""
    return next((x for x in text_of(path, 400).splitlines() if x.strip()), "")[:120]


def reader(request: str) -> str:
    """The person who will really read it: first whom the request names after "to" or "for", then what it is about."""
    t = ask_of(request)
    for part in [m.group(1) or m.group(2) or "" for m in _TO.finditer(t)] + [t]:
        who = next((w for rx, w in _READERS if rx.search(part)), "")
        if who:
            return who
    return BANKER if banking(t) else SOMEONE


def banking(request: str) -> bool:
    """Deals, valuations and models for them: the only work the banker reads."""
    t = ask_of(request)
    if _BANKING.search(t):
        return True
    from meshpool_harness.office_intent import valuation_job
    return valuation_job(t)


@dataclass
class Read:
    needed: bool           # a model reads it
    why: str               # "money", "a client", "6 pages", "you asked"; "" when nobody needs to
    who: str               # as whom
    banking: bool = False
    own: bool = False      # the person's own letter, memo or plan: read as the one who sends it would


def finance(read: Read) -> bool:
    """Is this money work, whoever reads it: a loan, a valuation, a budget, a forecast?"""
    return read.banking or read.why == "money"


def _amount(m) -> float:
    n, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    try:
        v = float(n.replace(",", "").rstrip("."))
    except ValueError:
        return 0.0
    return v * {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}.get((unit or " ")[0].lower(), 1)


def size(path) -> int:
    """About how many pages, slides or sheets with work on them a file has; 0 when that cannot be told."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".docx":
            return max(1, -(-_words(p) // WORDS_A_PAGE))
        if ext == ".pptx":
            from pptx import Presentation
            return len(Presentation(str(p)).slides)
        if ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            wb = load_workbook(str(p), read_only=True)
            try:
                return len(wb.sheetnames)
            finally:
                wb.close()
        if ext == ".pdf":
            from pypdf import PdfReader
            return len(PdfReader(str(p)).pages)
    except Exception:  # noqa: BLE001 - a file that cannot be read is the free checks' finding
        return 0
    return 1


def is_change(request: str, there: bool) -> bool:
    """A change to a file that exists, not a new one. there: the file was in the folder before this turn."""
    t = ask_of(request)
    return (there or bool(_CHANGE.search(t) and not _NEW.search(t))) and not _REWRITE.search(t)


# read for what was asked, not for what a longer paper would hold: a one-page memo about an office move was sent back for a
# go/no-go date and a contingency section, and came out at 670 words (24 December 2026)
_OWN_KINDS = {"memo", "plan", "document"}


def _own_paper(request: str, path=None) -> bool:
    """A Word document of the person's own: a letter, memo, plan or the like, not a report or a proposal."""
    from engines.review import doc_kinds as K
    kinds = K.OWN_FACTS | _OWN_KINDS
    if path is None:                                       # nothing made yet: only what the request names
        return bool(kinds & set(K._named(request, "word")))
    return Path(path).suffix.lower() == ".docx" and K.classify(request, "word") in kinds


_AGAIN = re.compile(r"\b(?:again|same|another|one more|also|too|as well)\b|(?<!\w)(?:مرة|كمان|أخرى|اخرى|تاني|تانية|نفس)(?!\w)", re.I)


def unwanted(request: str) -> bool:
    """The person said that no check is needed."""
    t = _spelled(ask_of(request))
    return bool(_NO_CHECK.search(t)) and not (_ROUGH.search(t) and _CHECK.search(t))      # "a rough draft, but check the numbers"


def decide(request: str, path=None, changed: bool = False) -> Read:
    """Does a model read this file, and as whom? changed: the file was there before this turn."""
    from meshpool_harness.agent.lookreview import request_scope
    t = _spelled(ask_of(request))
    who, bank = reader(t), banking(t)
    own = not bank and _own_paper(t, path)
    no = Read(False, "", who, bank, own)
    if unwanted(request):
        return no
    if _CHECK.search(t):
        return Read(True, "you asked", who, bank, own)
    again = path is not None and not changed and len(t.split()) <= 12 and bool(_AGAIN.search(t))    # a new file came of it
    if (request_scope(t) != "change" and not again) or is_change(t, changed):
        return no
    if path is not None and Path(path).suffix.lower() in (".ics", ".csv", ".zip"):
        return no
    fun = bool(_FOR_FUN.search(t))
    why = "" if fun else next((name for name, rx in _STAKES if rx.search(t)), "")
    if not why and not fun and again:
        first = _says_it_is(path)
        why = next((name for name, rx in _STAKES if rx.search(first)), "")
        who = reader(first) if why and who == SOMEONE else who
    if not why and any(_amount(m) >= 10_000 for m in _BIG_SUM.finditer(t)):
        why = "money"
    if not why:
        asked = _ASKED_PAGES.search(t)
        n = max(size(path) if path is not None else 0,
                (int(asked.group(1)) if asked.group(1) else PAGES + 1) if asked else 0)
        why = f"{n} pages" if n > PAGES else ""
    if not why and not fun and own:
        why = "a document"
    return Read(True, why, who, bank, own) if why else no


# ---- the one checklist ------------------------------------------------------------------------------------------------
SYSTEM = """You are a reviewer. You did not build what you are about to look at, and you do not know how it was built. It is a file someone asked for, and you read it as the person named below, who will really use it. You see the request, the text of the file, pictures of its pages when there are any, and what was measured.

Go through this list once:
1. Is everything the request asks for there? Name a part that is missing.
2. Are names, dates and amounts the ones in the request, and the same everywhere in the file?
3. Do totals, shares and differences add up?
4. Is anything left over or unfinished: a placeholder, a note to the writer, an empty part, a table that is cut off?
5. Is it in one language, the one asked for, and spelled right?
6. Is each important figure or claim given in the request, sourced, or marked as an assumption? Nothing invented.
7. Can this reader see at once what it says and what to do, in a tone that fits them?

Rules:
- Judge only from what you are given, and quote what is wrong. If you did not see it, it is not a problem.
- The request's own choices win. If it says something is a placeholder, it is not a problem.
- "blocker": this reader is misled, cannot use it, or would send it back. "major": wrong or confusing. "minor": rough. Taste is not a problem.
- For a request to change something, a problem is only what the change got wrong or broke.
- Without pictures, say nothing about how it looks.
- "pass" is true when there is no blocker or major problem. When nothing is wrong, "problems" is [].
- Answer with one JSON object and nothing else."""

BANKING = """This is banking work, so also check: every input has a source and a date; nothing is typed that should be a formula; the valuation bridge ties and its assumptions would survive a hostile committee; the recommendation and the number behind it can be found in ten seconds."""


OWN = """This is the person's own letter, memo or plan, so read it also as the careful person who sends it:
- It claims nothing they did not say. A date, place, rule, reason or promise the request does not give is a "major" problem: say to take it out.
- A detail only the sender has (a legal name, an address, a reference number): a field in square brackets is right. Never ask for a detail the request does not have.
- Do not ask for legal points, sections or details the request did not ask for: the length it asks for (one page) comes first."""


def system(read: Read) -> str:
    return SYSTEM + ("\n\n" + BANKING if read.banking else "\n\n" + OWN if read.own else "")


def lessons(path) -> str:
    """What this person's earlier reviews and comments taught (the memory page), for the reader."""
    try:
        from engines.review.memory import lessons_block
        kinds = ("docs", "excel") if str(path).lower().endswith((".xlsx", ".xlsm")) else ("docs",)
        return "\n".join(x for x in (lessons_block(k) for k in kinds) if x)
    except Exception:  # noqa: BLE001 - no memory page: nothing to add
        return ""


def text_of(path, limit: int = 22000) -> str:
    """What the reader reads of an Office file: all of it, in its own order, up to `limit` characters ("" for others)."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            from engines.sheets import review_digest
            return review_digest.digest(str(p), budget=limit)
        if ext == ".docx":
            out = "\n".join(_docx_lines(p))
        elif ext == ".pptx":
            from pptx import Presentation
            rows = []
            for n, s in enumerate(Presentation(str(p)).slides, 1):
                rows.append(f"SLIDE {n}: " + " / ".join(x for x in _on_slide(s.shapes) if x))
            out = "\n".join(rows)
        else:
            return ""
    except Exception:  # noqa: BLE001 - a file that cannot be read is the free checks' finding
        return ""
    return out if len(out) <= limit else out[:limit] + "\n(the rest is not shown: it is not cut off in the file)"


def _on_slide(shapes) -> list[str]:
    """What stands on a slide, in words: its text, the cells of its tables, its charts and pictures, groups opened."""
    out = []
    for sh in shapes:
        if sh.shape_type == 6:                              # a group
            out += _on_slide(sh.shapes)
        elif getattr(sh, "has_table", False) and sh.has_table:
            out.append("TABLE: " + " ; ".join(" | ".join(c.text.strip() for c in r.cells) for r in sh.table.rows))
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            try:
                p = sh.chart.plots[0]
                out.append("CHART: " + "; ".join(f"{x.name}: " + ", ".join(f"{c} {v}" for c, v in zip(p.categories, x.values)) for x in p.series))
            except Exception:  # noqa: BLE001 - a chart kind python-pptx does not read: it is there
                out.append("CHART")
        elif sh.shape_type == 13:
            out.append("PICTURE")
        elif sh.has_text_frame:
            out.append(sh.text_frame.text.strip().replace("\n", " "))
    return out


def _docx_lines(p: Path) -> list[str]:
    """In the order of the page: with every table at the end, a reader said "nothing appears under When we move" about a memo
    whose dates stood in a table under that heading, and it was written again (24 December 2026)."""
    from docx import Document
    out = []
    for x in Document(str(p)).iter_inner_content():
        if hasattr(x, "rows"):
            out += ["TABLE"] + [" | ".join(c.text.strip() for c in r.cells) for r in x.rows] + ["END OF TABLE"]
        else:
            if x.text.strip():
                out.append(("# " if (x.style.name if x.style is not None else "").lower().startswith(("heading", "title")) else "") + x.text)
            if x._p.xpath(".//w:drawing | .//w:pict"):
                out.append("(a picture or chart stands here)")
    return out


def _words(p: Path) -> int:
    return sum(len(x.split()) for x in _docx_lines(p))


def read_file(client, model: str, path, request: str, read: Read, found: list | None = None) -> dict | None:
    """The one reader's verdict on a file from its text alone (an outside agent's work, or the look is off): the same
    checklist and the same verdict as the look's (agent/lookreview.py). None when it could not be had."""
    from meshpool_harness.agent import lookreview as LR
    text, _ = LR.build_user("verdict", "doc", {"label": Path(path).name, "file": str(path), "files": []}, {}, ask_of(request),
                            True, list(found or []), read.who)
    try:
        r = client.chat(model=model, messages=[{"role": "system", "content": system(read)}, {"role": "user", "content": text}],
                        max_tokens=2000, temperature=0.1, task_id="file-review", role="verifier",
                        extra={"response_format": {"type": "json_object"}})
        d = LR.parse_json(r["choices"][0]["message"].get("content") or "")
        v = LR.normalize_verdict(d, request, "doc", read.who)
    except Exception:  # noqa: BLE001 - the reader is advice; the free checks stand
        return None
    return v and LR.scope_filter(v, request, True, list(found or []))


# ---- a repair never makes it worse ------------------------------------------------------------------------------------
KEEP_BYTES = 60_000_000
LOST = 0.6                # a repair that leaves less than this share of the content has lost some of it,
CUT = 0.05                # unless it was asked to cut: then this much, with every name and date of the request in it
_SHORTER = re.compile(
    r"\btoo (?:long|wordy|much text|many (?:words|pages|slides|sections))\b|\bshort(?:er|en\w*)\b|\btrim\b|\bcondens\w+|\bconcise\b|"
    r"\bwordy\b|\bverbose\b|\bpadding\b|\bpadded\b|\bfiller\b|\brambl\w+|\blong-winded\b|\brepetiti\w+|\brepeat(?:s|ed|ing)?\b|"
    r"\b(?:half a|one|a single|two) pages?\b|\b(?:runs|goes) (?:on|to)\b|\bcut (?!off\b|short\b)(?:\w+ ){0,4}\w+|\bless text\b|\bappears twice\b|"
    r"\b(?:remove|delete|drop|take out|leave out) (?:\w+ ){0,4}(?:sections?|pages?|paragraphs?|slides?|sheets?|tables?|half|rest|"
    r"everything|sentences)\b|طويل|اختص|اختصار|تكرار|مكرر", re.I)


def asks_shorter(asked: str) -> bool:
    """What was sent back asks for a shorter file."""
    return bool(_SHORTER.search(str(asked or "")))


def _content(p: Path) -> int:
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(str(p), read_only=True)
        try:
            return sum(1 for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for v in r if v not in (None, ""))
        finally:
            wb.close()
    return len(text_of(p, 10 ** 9).split())


def _cells(p: Path) -> dict:
    """{(sheet, row, column): value} of a workbook, {} for another file or one that does not open."""
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return {}
    from openpyxl import load_workbook
    try:
        wb = load_workbook(str(p), read_only=True)
        try:
            return {(ws.title, i, j): v for ws in wb.worksheets for i, r in enumerate(ws.iter_rows(max_row=5000, values_only=True))
                    for j, v in enumerate(r) if v not in (None, "")}
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 - it does not open
        return {}


def _every_word(p: Path) -> str:
    if p.suffix.lower() in (".xlsx", ".xlsm"):              # the reader's digest of a workbook would recalculate it
        return "\n".join(str(v) for v in _cells(p).values())
    return text_of(p, 10 ** 7)


def _data(p: Path) -> list:
    """The charts and tables of a deck or a document, each as rows of cells."""
    from engines.review import together as T
    f = T.load(p) if p.suffix.lower() in (".docx", ".pptx") else None
    return [rows for _w, _name, rows in T._charts(f, notes=False)] + [rows for _w, rows in f.tables if rows] if f else []


def _facts(p: Path) -> str:
    """What the files say, as the slides engine left it beside its deck."""
    from engines.forge.tools import _sidecar
    facts = _sidecar(p, "facts") if p.suffix.lower() == ".pptx" else None
    facts = facts.get("facts") if isinstance(facts, dict) else facts
    return "\n".join(str(f.get("text") or "") for f in facts or [] if isinstance(f, dict) and not f.get("agent_asserted"))


def _lines(p: Path, typed: bool = True, charts: bool = False) -> str:
    """The file a line for each paragraph and row, for its figures. typed: a formula stands as "=", else as it is written."""
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        rows: dict = {}
        for (sheet, i, _), v in _cells(p).items():
            rows.setdefault((sheet, i), []).append("=" if typed and str(v).startswith("=") else str(v))
        return "\n".join(" | ".join(r) for r in rows.values())
    if p.suffix.lower() in (".docx", ".pptx"):
        from engines.review import together as T
        if charts:
            return T.lines(p)
        f, own = T.load(p), _worked_out(p) if p.suffix.lower() == ".pptx" else []
        return "\n".join([t for w, t, _head in f.lines if (w, t) not in own] + [" | ".join(map(str, r)) for _w, rows in f.tables for r in rows]) if f else ""
    return _every_word(p)


def _worked_out(p: Path) -> set:
    """(slide, text) of what the slides engine itself worked out from a chart and wrote on it, an average or a growth rate. It comes and goes with
    the title and the bars; the bars are compared on their own (figures.data_moved)."""
    from pptx import Presentation

    from engines.forge.chartforms import WORKED_OUT
    return {(f"slide {i}", s.text_frame.text.strip()) for i, page in enumerate(Presentation(str(p)).slides, 1) for s in page.shapes if s.name.startswith(WORKED_OUT) and s.has_text_frame}


def _filled(was: dict, now: dict) -> bool:
    """Empty cells inside the tables that were there are filled in, and nothing else is touched."""
    if not was or any(now.get(k) != v for k, v in was.items()):
        return False
    rows, cols = {k[:2] for k in was}, {(k[0], k[2]) for k in was}
    new = [k for k in now if k not in was]
    return bool(new) and all(k[:2] in rows and (k[0], k[2]) in cols for k in new)


def _stood_there(message: str, text: str) -> bool:
    """What a finding quotes and counts was in this text already."""
    flat = lambda t: re.sub(r"(?<=\d),(?=\d)", "", " ".join(t.lower().split()))  # noqa: E731
    message, text = flat(message), flat(text)
    bits = [a or b for a, b in re.findall(r"\"([^\"]{3,})\"|(?<!\w)'([^']{3,})'(?!\w)", message)] + re.findall(r"\d{3,}", message)
    return bool(bits) and all(x.strip(" .…") in text for x in bits)


def _amount_of(p: Path) -> int:
    try:
        return _content(p)
    except Exception:  # noqa: BLE001 - does not open: no content anyone can use
        return 0


class Kept:
    """The files as they stood when a repair was asked for. settle() puts one back when the repair did not help: score(path)
    is what the checks say, lower is better. must: the files whose repair those checks asked for, which have to be better;
    any other (a reader asked for it, or nobody did) only must not be worse. said(path): the findings as sentences: a check
    that names one fault at a time shows the next one when the first is put right, and that is a better file. asked: the
    message that asked for the repair: a file that is to be shorter may lose most of its words, and only a figure it is about may be
    another one afterwards (engines/review/figures.py moved). strict: a reader asked for the repair, not a check that wants a part added.
    source(): what else a new figure may come from. own: the chat's
    checkpoints.own_write, so that Undo still knows the file as this turn's."""

    def __init__(self, paths, score, must=(), own=None, said=lambda p: [], asked: str = "", request: str = "",
                 strict: bool = False, source=lambda: ""):
        self.must, self.was, self.own = {str(p) for p in must}, {}, own or (lambda p: contextlib.nullcontext())
        self.cut, self.request, self.before = asks_shorter(asked), request, {}
        self.asked, self.strict, self.source, self.lines, self.whole, self.data = asked, strict, source, {}, {}, {}
        self.unsure: list = []                             # what the person is told: {"file", "now": names, "what": values that are others}
        for p in map(Path, paths):
            try:
                if p.stat().st_size > KEEP_BYTES:
                    continue
                side = {q: q.read_bytes() for q in p.parent.glob(glob_safe(p.name) + ".*.json")}
                self.was[p] = (p.read_bytes(), side, score(p), _amount_of(p))
                self.before[p] = (list(said(p)), _every_word(p), _cells(p))
                self.lines[p] = _lines(p, self._typed(p))
                self.whole[p], self.data[p] = _lines(p, self._typed(p), charts=True), _data(p)
            except OSError:
                continue

    def _further(self, p: Path, now: list[str], at: Path) -> bool:
        """As many findings as before, and still a step on: a finding is gone and the one in its place stood behind it, or
        empty cells of a workbook are filled in."""
        old, text, cells = self.before[p]
        gone, new = set(old) - set(now), set(now) - set(old)
        return bool(gone and new and all(_stood_there(m, text) for m in new)) or _filled(cells, _cells(at))

    def _typed(self, p: Path) -> bool:
        """Only the typed figures of a workbook are compared when the repair is about it: its formulas follow them."""
        return str(p) in self.must or p.name in self.asked

    def moved(self, p: Path, now_at: Path | None = None) -> list[str]:
        """Lines whose figures the repair changed although it was not about them, and the values of charts and tables that it changed.
        now_at: the file under its new name."""
        from engines.review import figures as F
        q = now_at or p
        known, now = lambda: "\n".join([self.request, *self.whole.values(), self.source()]), _lines(q, self._typed(p))  # noqa: E731
        strict = self.strict and not self.cut
        return F.moved(self.lines.get(p, ""), now, self.asked, known, strict) or \
            F.data_moved(self.data.get(p, []), _data(q), self.asked, "\n".join([self.request, *(t for x, t in self.whole.items() if x != p), self.source(), _facts(q)]), strict, now)

    def _alike(self, p: Path, q: Path) -> bool:
        """Does q hold most of the text of p, or most of the values of its charts and tables?"""
        from engines.review import figures as F
        cells = lambda tables: {(*k, v) for t in tables for k, v in F.cells(t).items()}  # noqa: E731
        words = lambda t: {x for w in t.lower().split() if (x := "".join(c for c in w if c.isalpha()))}      # noqa: E731 - the figures are what may change
        for a, b in ((words(self.before[p][1]), words(_every_word(q))), (cells(self.data[p]), cells(_data(q)))):
            if a and b and 2 * len(a & b) > (min(len(a), len(b)) if self.cut else len(a)):
                return True
        return False

    def _heir(self, p: Path, new: list[Path]) -> Path | None:
        """The file that p was saved as when p is gone: the one new file of its kind that holds most of it; p itself when nothing took its place;
        None when it went into another kind of file, or when two could be it: then the person is told of the values that are others."""
        like = [q for q in new if q != p and q.is_file() and self._alike(p, q)]
        same = [q for q in like if q.suffix.lower() == p.suffix.lower()]
        if len(same) == 1 or not like:
            return same[0] if same else p
        if what := list(dict.fromkeys(x for q in same for x in self.moved(p, q))):
            self.unsure.append({"file": p.name, "now": [q.name for q in same], "what": what[:2]})
        return None

    def _whole(self, p: Path, had: int, now_at: Path) -> bool:
        """Nothing that should be there was lost."""
        left = _amount_of(now_at)
        if had < 30 or left >= LOST * had:
            return True
        if not self.cut or left < max(20, CUT * had):
            return False
        from engines.review.asked_for import facts_lost
        return not facts_lost(self.request, self.before[p][1], _every_word(now_at))

    def settle(self, score, new_files=(), said=lambda p: []) -> list[Path]:
        """The files put back. new_files: the files that the repair wrote under a name that was not there; one of them may be a file that is gone."""
        from meshpool_harness.fsio import atomic_write_bytes
        back = []
        for p, (data, side, before, had) in self.was.items():
            try:
                at = p if p.is_file() else self._heir(p, [Path(q) for q in new_files])
                if at is None or at.is_file() and at.read_bytes() == data:
                    continue
                if at.is_file():
                    after = score(at)
                    better = after < before or (after == before and (str(p) not in self.must or self._further(p, said(at), at)))
                    if better and self._whole(p, had, at) and not self.moved(p, at):
                        continue
                beside = {q.with_name(at.name + q.name[len(p.name):]): d for q, d in side.items()}      # under the name it has now
                with self.own([at, *beside]):
                    atomic_write_bytes(at, data)
                    for q, d in beside.items():
                        atomic_write_bytes(q, d)
                back.append(at)
            except OSError:              # open in another program: it stays as it is, and the checks say what fails
                continue
        return back


def glob_safe(name: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", name)
