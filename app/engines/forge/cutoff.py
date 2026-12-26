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
# a demonstrative after a preposition is a pronoun that ends the phrase ("rivers are 0.49% of that")
DEMONSTRATIVE = {"that", "this", "these", "those"}
PREPS = {"of", "on", "in", "for", "with", "by", "at", "from", "about", "than", "to", "after", "before", "over", "under",
         "into", "onto", "through", "beyond", "like"}
AUX = {"is", "are", "was", "were", "be", "been", "has", "have", "had", "do", "does", "did", "will", "would", "should", "could", "can", "may", "might", "must"}
SUBJECT = {"i", "you", "he", "she", "it", "we", "they", "there"}
ASKING = {"what", "which", "who", "whom", "where", "how"}
# the small words of French and Arabic that no sentence ends on, as written: "UN" and "La" are names
ELSEWHERE = set("la le les une des du et que dans leur leurs aux في من على إلى عن أن التي الذي أو لأن".split())
# verbs whose particle ends a sentence ("the freshwater we draw on", "the share life depends on"), by particle
PHRASAL = {"on": {"depend", "rely", "draw", "count", "build", "act", "focus", "hinge", "live", "carry", "base", "agree",
                  "insist", "call", "move", "touch", "turn", "pass", "follow", "catch", "keep", "go", "spend", "comment",
                  "improve", "bank", "capitalise", "capitalize", "deliver", "feed", "run", "take", "work",
                  "rest", "hang", "lean", "sit", "trade", "operate", "report"},   # "the range the case rests on"
           "upon": {"depend", "rely", "draw", "base", "call", "agree", "act"},
           "for": {"account", "care", "pay", "ask", "wait", "look", "plan", "stand", "allow", "provide", "budget",
                   "vote", "apply", "prepare", "search", "aim", "hope", "fight", "argue", "settle", "head"},
           "with": {"deal", "cope", "comply", "agree", "work", "live", "partner", "compete", "start", "begin", "end",
                    "side", "engage", "align", "interact"},
           "from": {"come", "benefit", "suffer", "recover", "draw", "result", "stem", "learn", "borrow", "choose"},
           "about": {"think", "care", "worry", "talk", "know", "hear", "ask", "bring", "come", "set", "go", "write"},
           "in": {"invest", "believe", "result", "participate", "engage", "specialise", "specialize", "join", "fit",
                  "step", "set", "kick", "phase", "lock", "factor", "build", "take", "come", "plug", "check"},
           "through": {"go", "follow", "carry", "get", "come", "pass", "see", "work", "think", "break", "push"},
           "over": {"take", "hand", "think", "carry", "roll", "win", "look", "pass", "start", "move"},
           "after": {"look", "come", "follow", "take", "seek"},
           "by": {"stand", "abide", "go", "pass", "come", "drop"},
           "at": {"settle", "look", "aim", "arrive", "stay", "meet", "stand", "sell", "value", "hold", "start", "stop", "point", "work"},
           "to": {"listen", "respond", "react", "agree", "stick", "commit", "add", "lead", "belong", "refer", "point",
                  "adapt", "object", "contribute", "amount", "come", "get", "turn", "look"}}


def _stem(w: str) -> set[str]:
    w = w.lower()
    out = {w}
    for suf, rep in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"), ("d", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            out.add(w[: len(w) - len(suf)] + rep)
    if len(w) > 4 and w[-1] == w[-2]:                  # "stopped" -> "stopp" -> "stop"
        out |= {x[:-1] for x in list(out) if len(x) > 3 and x[-1] == x[-2]}
    return out


def phrase_end(ws: list[str]) -> bool:
    """True when the last word ends the phrase although it is a joining word: a demonstrative pronoun after a preposition,
    the particle of a verb that takes it ("depends on", "draw on", "account for"), or a verb whose rest was said before."""
    if len(ws) < 2:
        return False
    last, prev = ws[-1].lower().strip("'"), ws[-2].lower().strip("'")
    before = [w.lower() for w in ws[:-2]]
    if last in DEMONSTRATIVE and prev in PREPS:
        return True
    if last == "not" and (prev in AUX or prev == "or" and before[-1:] != ["whether"]):          # "two do not", "whether orders fall or not"
        return True
    if last in AUX and prev in SUBJECT:                                                         # "as they are", "than we thought it would"
        return True
    if last in PREPS and (prev in ASKING or prev in AUX and ASKING & set(before)):              # "and what for", "what it has to"
        return True
    verbs = PHRASAL.get(last)
    return bool(verbs and _stem(prev) & verbs)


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
    if last in STOP or ws[-1] in ELSEWHERE:              # whatever stands behind it: a full stop is put on a cut text too
        return not phrase_end(ws)
    return as_cut and last in VERBS


def strip_dangling(t: str) -> str:
    """Drop trailing joining words and punctuation (and a stranded verb) from a cut; the text unchanged if nothing is left."""
    ws = t.split()
    while len(ws) > 1 and (ws[-1].lower().strip(",;:&-–'\"") in STOP or ws[-1].lower().strip(",;:'\"") in VERBS):
        ws.pop()
    out = " ".join(ws).rstrip(",;:&-– ")
    return out if len(_words(out)) >= 2 else t


def _plain(t: str) -> str:
    """A planned text as it is drawn: markdown bold and italics markers dropped."""
    return re.sub(r"\*\*|__", "", t)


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
    whole = {_norm(_plain(s)).rstrip(".") for s in srcs}   # texts the deck planned as they are: drawn whole, not cut
    out, seen = [], set()
    for n, t in _frames(prs):
        if re.fullmatch(r"[\d\s.,%$€£()+\-/:]+", t) or t.lower().startswith("source"):
            continue
        why = None
        if dangling(t):
            why = "ends on a word that needs a next one" if _words(t) and _words(t)[-1].lower() in STOP else "stops before the sentence is finished"
        elif srcs and _norm(t).rstrip(".") not in whole and cut_of(t, srcs):
            why = "is the front of a longer sentence that was cut"
        if why and (n, t) not in seen:
            seen.add((n, t))
            out.append((n, f"the text '{t if len(t) <= 60 else '...' + t[-57:]}' is cut off ({why}): write it as a whole sentence or phrase"))
    return out
