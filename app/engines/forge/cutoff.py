"""Cut-off text: a sentence or phrase on a page that stops before it is finished.

One definition shared by the shorteners (never leave a cut like this) and the deck gate (never deliver one):
- it ends on a word that needs a next word (article, preposition, conjunction, auxiliary, or a transitive verb after a clause cut),
- it ends on ",", ":", ";", "&" or a dash,
- a bracket or quote opened is not closed,
- it is a leading part of a longer text of the deck's own (a source) that stops mid-word, or mid-clause on such a word.
"""
from __future__ import annotations

import re

STOP = set(("a an the of to in on for with by at from as and or but nor so than that which who whom whose while because if when "
            "where whereas although though into onto over under per via vs versus its their our his her this these those is are was "
            "were be been being will would should could can may might must has have had do does did not no than about between "
            "within without across after before during until upon toward towards through against among").split())
# transitive verbs a clause cut leaves without their object ("Next year's plan keeps" | ", changes and tests ...")
VERBS = set(("keep keeps back backs change changes test tests fund funds cap caps fix fixes build builds move moves add adds "
             "drop drops cut cuts repeat repeats book books find finds make makes show shows give gives take takes use uses "
             "reduce reduces raise raises grow grows launch launches review reviews approve approves choose chooses align "
             "aligns shift shifts split splits merge merges close closes open opens run runs set sets start starts stop stops "
             "need needs require requires keeps collect collects record records name names drive drives lift lifts lower lowers "
             "protect protects deliver delivers expand expands enlarge enlarges prioritise prioritises prioritize prioritizes "
             "stress stresses confirm confirms hold holds win wins lose loses").split())
_OPEN, _CLOSE = "([{“‘", ")]}”’"


def _words(t: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ɏ؀-ۿ']+|\d[\d.,%]*", t)


def balanced(t: str) -> bool:
    for o, c in (("(", ")"), ("[", "]"), ("{", "}"), ("“", "”")):
        if t.count(o) != t.count(c):
            return False
    return t.count('"') % 2 == 0


def dangling(t: str, as_cut: bool = False) -> bool:
    """True when the text ends where a sentence does not. as_cut: also a transitive verb last (the text is a clause cut)."""
    s = (t or "").strip()
    if len(_words(s)) < 2:
        return False
    if s[-1] in ",:;&–—-/" or not balanced(s):
        return True
    ws = _words(s)
    last = ws[-1].lower().strip("'")
    if last in STOP:
        return True
    return as_cut and last in VERBS


def strip_dangling(t: str) -> str:
    """Drop trailing joining words and punctuation (and a stranded verb) from a cut; the text unchanged if nothing is left."""
    ws = t.split()
    while len(ws) > 1 and (ws[-1].lower().strip(",;:&-–'\"") in STOP or ws[-1].lower().strip(",;:'\"") in VERBS):
        ws.pop()
    out = " ".join(ws).rstrip(",;:&-– ")
    return out if len(_words(out)) >= 2 else t


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("’", "'").replace("‘", "'")).strip().lower()


def cut_of(text: str, sources) -> str | None:
    """The longer source text this one is the front of (cut at a word it needs a next word after, or mid-word), else None."""
    a = _norm(text).rstrip(".")
    if len(a) < 8:
        return None
    for s in sources:
        b = _norm(s)
        i = b.find(a)
        if i < 0 or len(b) <= i + len(a) + 3 or (i and b[i - 1].isalnum()):
            continue
        rest = b[i + len(a):]
        if rest[0].isalnum():                          # stops inside a word
            return s
        if dangling(text, as_cut=True):
            return s
    return None


def _frames(prs):
    for n, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            frames = []
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                frames = [p.text for p in sh.text_frame.paragraphs]
            elif getattr(sh, "has_table", False) and sh.has_table:
                frames = [c.text for r in sh.table.rows for c in r.cells]
            for t in frames:
                t = t.replace("\x0b", " ").strip()
                if t:
                    yield n, t


def findings(path, sources=None) -> list[tuple[int, str]]:
    """(slide, message) for every text on the deck that is cut off."""
    from pptx import Presentation
    prs = Presentation(str(path)) if not hasattr(path, "slides") else path
    srcs = [s for s in (sources or []) if isinstance(s, str) and len(s) > 8]
    out, seen = [], set()
    for n, t in _frames(prs):
        if re.fullmatch(r"[\d\s.,%$€£()+\-/:]+", t) or t.lower().startswith("source"):
            continue
        why = None
        if dangling(t):
            why = "ends on a word that needs a next one" if _words(t) and _words(t)[-1].lower() in STOP else "stops before the sentence is finished"
        elif srcs and cut_of(t, srcs):
            why = "is the front of a longer sentence that was cut"
        if why and (n, t) not in seen:
            seen.add((n, t))
            out.append((n, f"the text '{t[:60]}' is cut off ({why}): write it as a whole sentence or phrase"))
    return out
