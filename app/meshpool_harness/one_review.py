"""What the end-of-turn office check (office_finish.py), the look at what was made (agent/look.py), the document tool and the
workbook engine's brief (agent/office_jobs.py) share: is the request a change to a file that is there, is it banking work, and
a repair never makes a file worse (Kept holds the version before it and puts it back when the checks say so).

Until 0.0.54 a second model also read each finished paper, chosen here. Its view was an opinion and is gone (agent/app_notes.py)."""
from __future__ import annotations

import contextlib
import re
from pathlib import Path

SEP = "\u200b"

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

_BANKING = re.compile(
    r"\b(?:dcf|lbo|m&a|mergers?|acquisitions?|fairness opinion|pitch ?book|investment bank\w*|investment committee|"
    r"IC (?:memo|paper)|deal (?:paper|memo|team|teaser)|(?:trading|transaction) (?:comps|multiples)|comparable companies|"
    r"precedent transactions?|leveraged|private equity|information memorandum|term sheet|ipo|wacc|equity research)\b|"
    r"لجنة الاستثمار|استحواذ|اندماج", re.I)


def ask_of(request: str) -> str:
    """What the person wrote, without the list of files that came with it: "Lease summary.pdf" among them says
    nothing about the work (27 Dec 2026)."""
    from meshpool_harness.chat_titles import request_text
    return re.sub(r"\s+", " ", request_text(str(request or "").split(SEP)[0], attached=False)).strip()


def banking(request: str) -> bool:
    """Deals, valuations and models for them."""
    t = ask_of(request)
    if _BANKING.search(t):
        return True
    from meshpool_harness.office_intent import valuation_job
    return valuation_job(t)


def is_change(request: str, there: bool) -> bool:
    """A change to a file that exists, not a new one. there: the file was in the folder before this turn."""
    t = ask_of(request)
    return (there or bool(_CHANGE.search(t) and not _NEW.search(t))) and not _REWRITE.search(t)


def text_of(path, limit: int = 22000) -> str:
    """The words of an Office file: all of it, in its own order, up to `limit` characters ("" for others)."""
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
    message that asked for the repair: a file that is to be shorter may lose most of its words. own: the chat's
    checkpoints.own_write, so that Undo still knows the file as this turn's. left_so: the chat's checkpoints.left_so: a file
    somebody else changed during the repair (the person, in Word) is theirs and stays as it is."""

    def __init__(self, paths, score, must=(), own=None, said=lambda p: [], asked: str = "", request: str = "",
                 left_so=None):
        self.must, self.was, self.own = {str(p) for p in must}, {}, own or (lambda p: contextlib.nullcontext())
        self.left_so = left_so or (lambda p: None)
        self.cut, self.request, self.before = asks_shorter(asked), request, {}
        for p in map(Path, paths):
            try:
                if p.stat().st_size > KEEP_BYTES:
                    continue
                side = {q: q.read_bytes() for q in p.parent.glob(glob_safe(p.name) + ".*.json")}
                self.was[p] = (p.read_bytes(), side, score(p), _amount_of(p))
                self.before[p] = (list(said(p)), _every_word(p), _cells(p))
            except OSError:
                continue

    def _further(self, p: Path, now: list[str]) -> bool:
        """As many findings as before, and still a step on: a finding is gone and the one in its place stood behind it, or
        empty cells of a workbook are filled in."""
        old, text, cells = self.before[p]
        gone, new = set(old) - set(now), set(now) - set(old)
        return bool(gone and new and all(_stood_there(m, text) for m in new)) or _filled(cells, _cells(p))

    def _whole(self, p: Path, had: int) -> bool:
        """Nothing that should be there was lost."""
        left = _amount_of(p)
        if had < 30 or left >= LOST * had:
            return True
        if not self.cut or left < max(20, CUT * had):
            return False
        from engines.review.asked_for import facts_lost
        return not facts_lost(self.request, self.before[p][1], _every_word(p))

    def settle(self, score, new_files: bool = False, said=lambda p: []) -> list[Path]:
        """The files put back. new_files: the repair was saved under another name, so a file that is gone was renamed."""
        from meshpool_harness.fsio import atomic_write_bytes
        back = []
        for p, (data, side, before, had) in self.was.items():
            try:
                if not p.is_file():
                    if new_files:
                        continue
                elif p.read_bytes() == data:
                    continue
                else:
                    after = score(p)
                    better = after < before or (after == before and (str(p) not in self.must or self._further(p, said(p))))
                    if better and self._whole(p, had):
                        continue
                if self.left_so(p) is False:
                    continue
                with self.own([p, *side]):
                    atomic_write_bytes(p, data)
                    for q, d in side.items():
                        atomic_write_bytes(q, d)
                back.append(p)
            except OSError:              # open in another program: it stays as it is, and the checks say what fails
                continue
        return back


def glob_safe(name: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", name)
