"""The things a request asks for, as a list that is ticked off (G9 of the swarm brief). "Write a letter to the bank, a
budget and a checklist" is three things; a weak model makes two and says "Done". The list is read from the request with
the grammar of a list and what a document is (below), whatever it is about; what the chat really made ticks it.

- The person sees it in the Progress tab, with a tick for each thing that is there.
- The model is told once when something is missing and the reply gives no reason (agent/intent.py).
- It is kept with the chat, so "go on" after a restart, or in the next message, knows what is still open.

A list that cannot be read with confidence is no list: one thing asked for needs none.

Where it is called, for the day the job sheet (engines/review/job.py) takes its place:
- agent/intent.py: the section "the list of what was asked for", and nothing else there;
- agent/core.py: `self.asked`, made in Agent.__init__ and reset, written in the session file and loaded from it;
- ui/agent_api.py: `Session.view` ("asked", drawn by #pgAsked in ui/app.js) and `undone` when a turn is taken back;
- chat_rewind.py: `undone`; pace.py: `split`, so three small jobs are not hurried."""
from __future__ import annotations

import os
import re
from pathlib import Path

from meshpool_harness.agent.things import (_AR, _DEF, _INDEF, _MAKES, _POSS, _PREP, _WORD, _bare, _one, FILE, POLITE as _POLITE, SEP, alike as _alike,
                                            led, norm as _norm, thing, words)

MAX_ITEMS, KEEP_FOR = 12, 3          # KEEP_FOR: messages after it that a list with open items stays on the model's mind

# ---------- how many things a sentence asks for -----------------------------------------------------------------------------
# How many things does a request ask for? "Write a letter to the bank, a budget and a checklist" asks for three,
# "Write a letter to my mom, my dad and my sister" for one. Commas and "and" look the same in both, so they decide
# nothing alone (agent/asked.py read every list as a list of things at first, and told the model that "my dad" was still
# missing). What does, for any subject and in both languages:
#
# - a piece is a thing of its own only when it names something a person is handed (`thing`: the noun it is about, "a
#   cover letter" -> letter, says so) or a file, or is a job on a file;
# - what follows a preposition belongs to it: "a report on the costs and the profit", "a flyer with a photo and a map".
#   A piece leaves that reach only when it is built like the first thing and not like what follows the preposition:
#   "a letter to THE bank, A budget";
# - a job done to "it" or "them" goes on with the thing before.
#
# In doubt there is no list: a list that is wrong costs a needless round and a wrong Progress tab.

# "a budget tracker", "a profit and loss sheet": the word before them says what they hold, so "a budget and expense
# tracker" can be one thing
_HOLDS = frozenset("tracker template form sheet log page folder file table calculator model planner".split())
_DETS = re.compile(rf"\b(?:({_INDEF})|({_POSS})|({_DEF}))\b", re.I)
_HAS = frozenset("with without including containing has have comparing between covering showing listing called named titled".split())
# the last ones say what a thing holds: "خطة تشمل ميزانية" (a plan that includes a budget), "موقع بصفحة رئيسية" (with a home page)
_AR_PREP = re.compile(r"(?:^|\s)(?:(إلى|الى|في|كملفات|كملف)(?=\s)|(عن|حول|من|بين|على|مع|فيه|فيها|عليه|عليها|بها|به|ب|بـ|بدون|باسم|"
                      r"(?:شامل|متضمن)[ةا]?|(?:[يت](?:شمل|تضمن|ضم|حتوي|حوي|عرض|وضح|شرح|غطي|بين|ناقش|تناول|تكلم|تحدث|ركز|ذكر))(?:\s+على|\s+عن)?)(?=\s)|"
                      r"(?=(ب(?:ال)?)(?:صفح|صور|جدول|جداول|رسم|رسوم|خريط|ملخص|مقدم|قائم|نموذج|عنوان|شعار))|(لل|لـ|ل)(?=[" + _AR + r"]{2}))", re.I)
# "Add a chart", "include a summary", "ضيف جدول": the verb of what goes INTO a thing. What it names is a part of that thing,
# however it is listed; it makes nothing a person is handed on its own
_INTO = re.compile(r"^\W*(?:(?:also|then|and|please|now|just|next|finally|make sure (?:to|you)|be sure to)\s+)*(?:(?:add|include|insert|put|attach|embed|"
                   r"append|incorporate|merge|combine|replace)\b|(?:use|show|place|feature|mention|cover|contain|join|swap)\s+(?:an?|the|my|our|some|one|two|three)\b)"
                   r"|^\W*و?(?:أضف|اضف|أضيفي|اضيفي|ضيف|ضيفي|حط|حطي|ضع|ضعي|أدرج|ادرج|أدخل|ادخل|زود|أرفق|ارفق|استخدم|استعمل|اذكر|أذكر|ادمج|دمج|اجمع)\s", re.I)
_IN_IT = re.compile(r"\b(?:on|in|into|inside|within) (?:it|them)\b|(?:^|\s)(?:فيه|فيها|فيهم|عليه|عليها|بداخله|بداخلها)(?=\s|$)", re.I)
# "a chart and a table in the report", "a photo and a map on the poster": they go into a thing that is there
_IN_DOC = re.compile(r"\b(?:in|into|inside|on)\s+(?:the|my|our|your|this|that)\s+([\w'-]+(?:\s+[\w'-]+)?)\s*$", re.I)
_BOXES = frozenset("folder file zip archive directory desktop".split())
_SHEETS = frozenset("poster flyer flier leaflet brochure card page slide sign banner label menu website site cover".split())
# nouns that are mostly a part of something: they stand alone when they are asked for alone, not when they are added
PARTS = frozenset("table chart graph diagram picture image photo map logo icon drawing illustration page slide title "
                  "description key جدول رسم صورة خريطة شعار لوجو صفحة شريحة".split())
MOSTLY_PARTS = PARTS | frozenset("summary sheet form agenda outline ملخص نموذج".split())      # in a sentence after the one that names the thing
_WANTS_IT = re.compile(r"\b(?:who|which|that)\s+\w+\s+(?:an?|the|some)\b", re.I)            # "my boss, who wants a chart"
_SAME = re.compile(r"^\W*(?:(?:an?|another|one|the|و)\s+)*cop(?:y|ies)\b(?!\s+of\b)|^\W*و?نسخة\s+(?:إلى|الى|ل)"
                   r"|^\W*(?:one|two|three|four|five|\d+)[ -](?:pages?|slides?|sheets?|sides?)\W*$", re.I)       # "an email to Tom and a copy to Sara"
_BACK = re.compile(r"\b(?:it|its|them|itself)\b|^\W*(?:that|this|these|those)\b(?!\s+\w)|\bones?\W*$|(?:^|\s)[" + _AR + r"]{3,}(?:ها|هم|هما)(?:\s|$)", re.I)
_INSIDE = re.compile(r"\b(?:at|on) (?:the )?(?:top|bottom|end|start|beginning|side|back|front|cover|last page|first page)\b|\binside\b|^\W*save (?:as|to|in)\b", re.I)
_READS = re.compile(r"^\W*(?:read|open|look at|check|use|using|take|load|go through|see|افتح|اقرأ|اقرا|شوف|راجع)\s", re.I)
_TO_EACH = re.compile(r"\b(?:to|both|each of|each|every one of)\s*$|\b(?:create|make|write|save|generate|produce)(?: me)?\s*$|(?:إلى|الى|كلا من|كل من)\s*$", re.I)
def many(piece: str) -> bool:
    """The thing a piece names is more than one ("3 letters", "these files")."""
    t = piece.strip(" .,;:!\"'()")
    m = _PREP.search(t)
    toks = _WORD.findall(t[:m.start()] if m and m.start() else t)
    last = _bare(toks[-1]) if toks else ""
    return bool(re.match("[a-z]", last)) and _one(last) != last or bool(re.search("[" + _AR + "](?:ات|ين)(?:\\s|$)", t))


def goes_back(piece: str) -> bool:
    """The piece is about the thing before it: "send it to me", "at the top"."""
    return bool(_BACK.search(piece) or _INSIDE.search(piece))


def _det(piece: str) -> str:
    """How a piece points: "a" (new), "my", "the", or "" (says nothing)."""
    m = _DETS.match(piece.strip())
    return "" if not m else "a" if m.group(1) else "my" if m.group(2) else "the"


class _Piece:
    """The thing at the head of a piece, and what its last preposition is about."""

    def __init__(self, text: str):
        self.text = text
        self.noun = thing(text)
        self.arabic = bool(re.match("[^A-Za-z]*[" + _AR + "]", text))
        if self.arabic:
            ms = list(_AR_PREP.finditer(text))
            self.prep = "" if not ms else "has" if ms[-1].group(2) or ms[-1].group(3) else "to"
            after = text[ms[-1].end():] if ms else ""
            self.det = "the" if re.match(r"\s*(?:ال|لل)", self._head()) else "a"
            self.obj = "the" if after.startswith("ال") or ms and ms[-1].group(4) == "لل" else "a"
        else:
            head = next(iter(_DETS.finditer(text)), None)
            ms = [m for m in _PREP.finditer(text) if m.start()]
            self.prep = "" if not ms else ms[-1].group().lower()
            self.det = "" if not head or ms and head.start() > ms[0].start() else _det(text[head.start():])
            self.obj = _det(text[ms[-1].end():]) if ms else ""
            if any(m.group().lower() in _HAS or m.group().lower().endswith("ing") for m in ms) or _WANTS_IT.search(text):
                self.prep = "with"

    def _head(self) -> str:
        toks = self.text.split()
        return toks[1] if len(toks) > 1 and _MAKES.match(self.text) else toks[0] if toks else ""


def _own(last: _Piece, p: _Piece, making: bool) -> bool:
    """`p` stands next to the thing `last` names, not next to what `last` says about it."""
    if not p.noun or led(p.text) or _INSIDE.search(p.text) or _SAME.search(p.text) or p.det != "a" and goes_back(p.text):
        return False                                      # "a tweet to promote it" is a thing, "send it to me" is not
    if p.prep and p.prep == last.prep != "with" and last.noun and not p.arabic:
        return True                                       # "the contract as text and the letter as text"
    if p.arabic and last.arabic:
        if not last.prep:
            return last.noun != "" and (p.det == "a" or last.det == "the" and making)
        return p.det == "a" and (last.prep == "to" or last.obj == "the")
    if not last.prep:
        if p.det == "a":
            return bool(last.noun or not led(last.text) or making or FILE.search(last.text))     # not "add a flag, a test"
        return bool(last.noun) and (making if p.det else True) and (not p.det or p.det == last.det)
    if last.prep == "with":
        return False
    if p.det == "a":
        return last.obj != "a" or last.prep == "to"
    # "a letter to the bank, budget and checklist" is a list in a hurry; "a guide to the invoices and contracts" is not
    # nor is "a policy for email, text and phone use": there the first of them has no "the" either
    return not p.det and bool(last.noun) and last.prep in ("to", "for") and bool(last.obj) and not many(p.text)


def _job(piece: str) -> bool:
    """A job on a file of its own: "add a total to sales.xlsx", "zip both"."""
    m = FILE.search(piece)
    return bool(m and not _INSIDE.search(piece) and piece[:m.start()].strip() and not _PREP.match(piece.strip()) and not _BACK.search(piece[:m.start()])
                and not _det(piece)) or bool(re.match(r"\w+ (?:both|all)(?: of them)?$", piece.strip(), re.I))


def _asks_new(piece: str) -> bool:
    """"make a budget", "write me the letter": a making verb with a thing of its own."""
    m = _MAKES.match(piece)
    rest = re.sub(r"^\s*(?:me|us)\s+", "", piece[m.end():]) if m else ""
    return bool(m and thing(rest or piece) and (_det(rest) == "a" or re.match("[" + _AR + "]", piece.strip())
                                                and not goes_back(piece)) and not _INSIDE.search(piece))


def goes_in(piece: str) -> bool:
    """The piece says what goes into a thing: "add a chart", "حط خريطة"."""
    return bool(_INTO.match(piece))


def _works(piece: str) -> bool:
    """The piece is led by a verb that makes nothing new: "add a chart", "merge the letter", "update sales.xlsx"."""
    return not _MAKES.match(piece) and (goes_in(piece) or led(piece) or _job(piece))


def stands(piece: str) -> bool:
    """A sentence, a line or a row that asks for one thing of its own."""
    return not _SAME.search(piece) and bool(_asks_new(piece) or thing(piece) and _det(piece) == "a" and not _INSIDE.search(piece))


def _in_doc(piece: str) -> bool:
    m = _IN_DOC.search(piece)
    n = thing(m.group(1)) if m else ""
    return bool(n) and n not in _BOXES and (n in _SHEETS or not re.match(r"on\b", m.group(), re.I))


def things(pieces: list, seps: list, strong: tuple = ()) -> list:
    """The things among the pieces of one sentence, each with what belongs to it. `seps[i]` stood before `pieces[i]`;
    `strong`: the indexes that come after "and also", "then" or ";", which can hold any other job too."""
    if len(pieces) < 2:
        return pieces
    if any(re.search(r"\bor\b|(?:^|\s)(?:أو|او)\s", p, re.I) for p in pieces[1:]):
        return [_join(pieces, seps)]
    k = max((i for i, p in enumerate(pieces) if _IN_IT.search(p) or i and _in_doc(p)), default=-1)
    while k > 0 and not (_MAKES.match(pieces[k]) or goes_in(pieces[k]) or led(pieces[k])):
        k -= 1
    if k >= 0:                                            # "..., I want a photo and a map on it": all of it is about the thing before
        pieces, seps, strong = pieces[:k + 1], seps[:k + 1], tuple(i for i in strong if i < k)
        if k < 1 or len(pieces) < 3:
            return [_join(pieces, seps)]
        pieces, seps = pieces[:k], seps[:k]
    making = bool(_MAKES.match(pieces[0]))
    out, last = [[0]], _Piece(pieces[0])
    named = [bool(FILE.search(p)) and not re.sub(r"\W|^(?:the|both)\b", "", FILE.sub("", p, count=1), flags=re.I) for p in pieces]
    f0 = FILE.search(pieces[0])
    each = f0 is not None and _TO_EACH.search(pieces[0][:f0.start()]) is not None and not last.noun      # "add a total to a.xlsx and b.xlsx"
    nouns = [thing(p) for p in pieces]
    if making and nouns[0] and nouns[0] not in PARTS and all(n in PARTS and not _asks_new(p) for n, p in zip(nouns[1:], pieces[1:])):
        return [_join(pieces, seps)]                      # "a menu for my cafe, a drinks page and a dessert page"
    works = _works(pieces[0])                             # the verb in charge: what follows "add" is added, whatever it is
    for i in range(1, len(pieces)):
        t = pieces[i]
        p = _Piece(t)
        if goes_in(t) and not _job(t) or works and not (named[i] or _asks_new(t) or _job(t) and not thing(t) or led(t) or i in strong and not goes_in(pieces[out[-1][0]])):
            works = works or goes_in(t)
            out[-1].append(i)
            continue
        works = _works(t)
        if named[i]:
            new = each
        elif i in strong:
            new = _own(last, p, making) or _asks_new(t) or not goes_back(t) and not _SAME.search(t) and (
                last.prep != "with" and (bool(p.noun) or p.det == "a") or
                led(t) or bool(FILE.search(t))
                or re.match("[" + _AR + "]", t) is not None and len(t.split()) > 1)
        else:
            unknown = len(pieces) > 2 and making and last.noun and not last.prep and p.det == "a" == _det(t) and not goes_back(t) and not _SAME.search(t)
            new = _own(last, p, making) or unknown or _asks_new(t) or _job(t) and (len(out) > 1 or not t.lower().endswith(("both", "all")))
        if new:
            out.append([i])
            last = p
        else:
            out[-1].append(i)
            if not p.noun and _PREP.match(t):
                last = _Piece(_join([pieces[x] for x in out[-1]], [seps[x] for x in out[-1]]))
    if any(_Piece(pieces[g[0]]).det in ("the", "my") for g in out[1:]) \
            and any(not _PREP.match(pieces[x]) for g in out for x in g[1:]):
        return [_join(pieces, seps)]                      # "make the letter, the budget and the checklist shorter": one job on three
    got = [_join([pieces[x] for x in g], [seps[x] for x in g]) for g in out]
    if len(got) == 2 and len(pieces) == 2 and not strong and not named[1]:
        a, b = _Piece(got[0]), _Piece(got[1])                # "a budget and expense tracker": one determiner, one thing or two
        if not b.det and not a.arabic and not a.prep and b.noun in _HOLDS:
            return [got[0] + seps[1] + got[1]]
    keep, reading = [], False                             # "use a photo, a map and a logo": all of it is what goes in
    for g, x in zip(out, got):
        reading = bool(_READS.match(x)) or reading and not (_asks_new(x) or _job(x) or led(x) or g[0] in strong)
        keep += [] if reading else [x]
    return keep


def _join(pieces: list, seps: list) -> str:
    return pieces[0] + "".join(s + p for s, p in zip(seps[1:], pieces[1:]))


# ---------- the list ------------------------------------------------------------------------------------------------------------
_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_DIGITS = "0-9\u0660-\u0669\u06f0-\u06f9"
_ITEM = re.compile(rf"^[ \t]*(?:\(?[{_DIGITS}]{{1,2}}[.)\-:\u060c]|[-*\u2022])[ \t]+(\S.*?)[ \t]*$", re.M)
_ASKS = re.compile(r"[?\uff1f\u061f]\s*$")
_WH = re.compile(r"^\s*(?:what|whats|which|who|whose|why|how|hows|when|where|is|are|was|were|does|did|has|am|"
                 r"(?:do|have)(?=\s+(?:i|you|we|they|the|these|those)\b))\b"
                 r"|^\s*(?:\u0645\u0627\u0630\u0627|\u0645\u062a\u0649|\u0647\u0644|\u0643\u064a\u0641|\u0644\u0645\u0627\u0630\u0627|\u0623\u064a\u0646|\u0643\u0645|\u0643\u0627\u0645|\u0645\u064a\u0646|\u0641\u064a\u0646|\u0644\u064a\u0647|\u0627\u064a\u0647|\u0625\u064a\u0647)\s", re.I)
# a sentence that tells something ("I went to the shop, the bank and ...") asks for nothing; "I need", "I want" do
_TELLS = re.compile(r"^\s*(?:(?:i|we|you)\s+(?:(?:also|just|still)\s+)?(?!need\b|want\b|would\b|also\b|just\b|still\b|have to\b|wanna\b|gotta\b|must\b|should\b|can\b|could\b)|(?:i'm|i've|we're|we've|he|she|it|"
                    r"they|there|this|that|these|those|thanks|thank)\b"
                    r"|(?:the|my|our|your)\s+(?:[\w'-]+\s+){1,3}?(?:also\s+)?(?:needs?|has|have|had|is|are|was|were|should|must|will|does|did|wants?)\b)", re.I)
_EXPLAIN = re.compile(r"\s*(?:explain|describe|compare|define|tell me (?:what|how|why|if|which|about))\b"
                      r"|\s*(?:\u0627\u0634\u0631\u062d|\u0642\u0627\u0631\u0646)", re.I)
# words that go on with what came before: "..., as text files", "..., for the move", "..., keep it short"
_GOES_ON = re.compile(r"^(?:\d[\d.,]*|one|as|in|into|on|at|for|from|with|without|to|by|per|of|or|but|not|no|each|all|both of|which|that|who|"
                      r"where|when|while|if|because|since|so|using|based|including|like|such|e\.?g|i\.?e|etc|about|under|over|"
                      r"keep|leave|only|don't|dont|do not|never|make sure|it|them|please|pls|thanks|thank you|"
                      r"\u0641\u064a|\u0645\u0646|\u0639\u0644\u0649|\u0625\u0644\u0649|\u0627\u0644\u0649|\u0639\u0646|\u0645\u0639|\u0628\u062f\u0648\u0646|\u0643\u0645\u0644\u0641\u0627\u062a|\u0643\u0645\u0644\u0641|\u0628\u0633|\u0644\u0643\u0646|\u0623\u0648|\u0627\u0648|\u0644\u0627|\u0627\u0644\u0644\u064a|\u0627\u0644\u062a\u064a|\u0627\u0644\u0630\u064a)(?:\s|$)", re.I)
_AFTER_COLON_NOT = re.compile(r"\b(?:this|these|that|following|below|error|text|note|says?|said|subject)\s*$", re.I)
# "I need three files: ...", "make: ...": the words before the colon say that several things come, or say nothing else
_SEVERAL = re.compile(r"\b(?:files|documents|docs|things|items|pieces|jobs|tasks|two|three|four|five|six|[2-9])\b|[\u0662-\u0669]"
                      r"|\u0645\u0644\u0641\u0627\u062a|\u0645\u0633\u062a\u0646\u062f\u0627\u062a|\u062d\u0627\u062c\u0627\u062a|\u0623\u0634\u064a\u0627\u0621"
                      r"|^\s*(?:\S+\s+){0,3}(?:need|want|make|create|write|prepare|do|\u0645\u062d\u062a\u0627\u062c|\u0639\u0627\u064a\u0632|\u0627\u0643\u062a\u0628|\u062c\u0647\u0632|\u0623\u0631\u064a\u062f)(?: me| us)?\s*$", re.I)
_COUNTED = re.compile(r"\b(?:these|following|files|documents|docs|things|items|jobs|tasks|two|three|four|five|six|[2-9])\b|[\u0662-\u0669]|\u0645\u0644\u0641\u0627\u062a|\u062d\u0627\u062c\u0627\u062a|\u0645\u0647\u0627\u0645", re.I)
_LEADS = re.compile(r"\s*(?:also|then|next|finally|plus|and)\b|\s*(?:\u0648?\u0643\u0645\u0627\u0646|\u062b\u0645)\s", re.I)
# "I also need", "You also forgot", "Can I then get": the word stands inside the clause and parts nothing
_NO_WORDS = re.compile(r"^\W*(?:(?:i|we|you|u|he|she|they|it|can|could|would|will|may|might|should|must|do|does|did|and|but|so|or|please|also|just|then|"
                       r"i(?:'|\u2019)d|we(?:'|\u2019)d|\u0648|\u0623\u0646\u0627|\u0627\u0646\u0627|\u0646\u062d\u0646|\u0627\u062d\u0646\u0627|\u0625\u062d\u0646\u0627|\u0645\u0645\u0643\u0646|\u0643\u0645\u0627\u0646|\u0623\u064a\u0636\u0627)\b\W*)+$", re.I)
_CREATES = re.compile(r"\s*(?:make|create|build|generate|produce|prepare|draft|write|design|put together|draw up|\u0627\u0639\u0645\u0644|\u0625\u0639\u0645\u0644|\u0627\u0643\u062a\u0628|\u062c\u0647\u0632|\u062d\u0636\u0631|\u0635\u0645\u0645|"
                      r"\u0623\u0646\u0634\u0626|\u0627\u0646\u0634\u0626|\u0633\u0648\u064a|\u0627\u0635\u0646\u0639)", re.I)
_WANTS = re.compile(r"\s*(?:(?:hi|hello|hey|please)\W+)*(?:(?:i|we)(?:['\u2019]d like| (?:need|want|would like))|\u0645\u062d\u062a\u0627\u062c|\u0639\u0627\u064a\u0632|\u0639\u0627\u0648\u0632|\u0623\u0631\u064a\u062f|\u0627\u0631\u064a\u062f)", re.I)
# a sentence that says itself that it adds one more thing: "Also a budget.", "I also need a budget.", "I need a budget too."
_ADDS = re.compile(r"\s*(?:(?:i|we|you|can|could|would|will|please|\u0623\u0646\u0627|\u0627\u0646\u0627)\s+){0,3}(?:also|\u0643\u0645\u0627\u0646)\b|.*\s(?:too|as well|\u0623\u064a\u0636\u0627|\u0627\u064a\u0636\u0627|\u0643\u0645\u0627\u0646)\W*$", re.I | re.S)
_ALSO = re.compile(r"\s*(?:[;\u061b]|,?\s+(?:and then|and also|as well as|then|also|plus)\s|\s\+\s|\s\u062b\u0645\s|\s\u0648\u0643\u0645\u0627\u0646\s|\s\u0643\u0645\u0627\u0646\s|\s\u0648\u0623\u064a\u0636\u0627\s)\s*", re.I)
_SOFT = re.compile(r"\s*[,\u060c]\s*(?:and\s+|&\s*|\u0648(?=\s))?|\s+(?:and|&|\u0648)\s+|\s+(?=\u0648[\u0621-\u064a]{3})", re.I)
_OWN_FILE = re.compile(r"^(.{3,}?)\s+with\s+(an?\s.{3,}?\s+(?:in|as)\s+(?:a|an|its|their)\s+(?:separate|own|second|different)\b.*)$", re.I | re.S)
# "two letters, one formal and one friendly"
_ONE_AND_ONE = re.compile(r"^(.{3,}?\s(?:one|\u0648\u0627\u062d\u062f\u0629?)\s[^,]{2,40}?),?\s+(?:and\s+|\u0648\s?)((?:one|\u0648\u0627\u062d\u062f\u0629?)\s.{2,40})$", re.I | re.S)


def split(text: str) -> list:
    """The two or more things a request asks for, in its own words and order; [] when it asks for one thing, asks a
    question, or cannot be read as a list with confidence."""
    t = _FENCE.sub(" ", str(text or "").split("\n\n" + SEP)[0].replace(SEP, ""))[:6000].strip()
    if not t or re.search(r"^(?:diff --git|@@ |From: |>)", t, re.M):
        return []
    if "\n" not in t and re.match(r"(?:.*\s)?\(?1[.)]\s", t):            # "I need 1) a letter 2) a budget"
        t = re.sub(r"(?:^|\s+)(?=\(?[1-9][.)]\s+\S)", "\n", t).strip()
    rows = [m.group(1) for m in _ITEM.finditer(t)]
    out = _rows(t, rows) if len(rows) >= 2 else _sentences(t) if len(t) <= 1200 else []
    out = list(dict.fromkeys(x for x in map(_tidy, out) if x and not _NO_WORDS.match(x)))
    return out if 2 <= len(out) <= MAX_ITEMS else []


def _rows(t: str, rows: list) -> list:
    """The rows of a list that are things asked for: not the material, and not what one thing is to be like or to hold
    ("Write a letter to the bank\n- keep it short\n- formal tone")."""
    ms = list(_ITEM.finditer(t))
    head, tail = t[:ms[0].start()].strip(), t[ms[-1].end():].strip()
    if head and (len(head) > 200 or _ASKS.search(head)) or len(tail) > 160 or len(rows) > MAX_ITEMS or any(len(r) > 300 for r in rows):
        return []
    if head:
        said = [_POLITE.sub("", x).strip() for x in re.split(r"(?<=[.!?\u061f:])\s+|\n+", head) if x.strip()]
        if any((n := thing(x)) and n not in ("folder", "zip", "archive") and not many(x) and not _TELLS.match(x) for x in said):
            return []                                     # one thing is asked for, and the rows are about it
        own = sum(bool(thing(r) or stands(r) or FILE.search(r)) for r in rows)
        if own * 2 < len(rows) and not (own or sum(map(led, rows)) * 2 >= len(rows)) and not _SEVERAL.search(said[-1].rstrip(": ") if said else ""):
            return []
        if not own and not any(map(led, rows)) and not _COUNTED.search(head):
            return []                                     # "I need:\n- milk\n- eggs"
    return [r for r in rows if not _ASKS.search(r)]


def _sentences(t: str) -> list:
    """The things the sentences ask for. After a sentence that asked for something, one that neither makes ("Make a
    checklist.") nor adds ("Also a budget.") is about that thing: "Include a summary, a table and a chart.", "I want a
    photo and a map." So is what goes into it, however it is said: "Also add a chart."."""
    out, seen, anchor, wants = [], [], "", False
    sents = [x.strip() for x in re.split(r"(?<=[.!?\u061f])\s+|\n+", t) if x.strip()]
    for s in sents:
        got = _sentence(s)
        bare, adds = _POLITE.sub("", s), bool(_LEADS.match(s) or _ADDS.match(s))
        if got and (out or anchor and (thing(anchor) or FILE.search(anchor))):
            makes = _CREATES.match(bare) is not None
            if not (adds or makes or wants and _WANTS.match(s)) or goes_in(bare) or not makes and any(thing(x) in MOSTLY_PARTS for x in got):
                names = {f.lower() for f in FILE.findall(" ".join(out + [anchor]))}
                got = [x for x in got if any(f.lower() not in names for f in FILE.findall(x))]      # a job on a file of its own
                adds = True
        wants = wants or bool(_WANTS.match(s))
        if len(got) == 1:
            x, n = got[0], thing(got[0])
            if adds and (out or anchor) and (n or led(x) or FILE.search(x)) and not goes_back(x):
                got = [anchor, x] if anchor else [x]      # "I need a letter. Also a budget."
            elif stands(x) and (n not in seen or re.search(r"\s(?:to|for|about|on|of)\s", x)):
                got = [x]                                 # not "Write a letter to Sam. I want a polite letter."
            else:
                anchor = anchor or ("" if out else x)
                continue
        if got:
            out += got
            seen += [thing(x) for x in got]
            anchor = ""
    if len(out) < 2 and len(sents) > 1 and len(sents) == t.count("\n") + 1:                   # one thing a line, nothing else
        flat = [_tidy(x) for x in sents]
        if all(thing(x) and len(x.split()) <= 6 and not goes_back(x) for x in flat):
            return flat
    return out


_VERBAL = re.compile(r"(?!(?:an?|the|my|our)\b)[a-z]+(?:s|ed)?\s+(?:an?|the|my|our|some|to)\b|(?:needs?|wants?|has|have|should|must|is|are)\b", re.I)


def _tidy(s: str) -> str:
    s = _POLITE.sub("", s.strip()).strip(" \t.,;:\u060c\u061b!")
    s = re.sub(r"[\s,]+(?:pls|plz|please|thanks|thx|too|as well|also|\u0645\u0646 \u0641\u0636\u0644\u0643|\u0644\u0648 \u0633\u0645\u062d\u062a)$", "", s, flags=re.I)
    if s[:1] == "\u0648" and thing(s) and thing(s)[0] != "\u0648":      # "and a receipt", in one word
        s = s[1:]
    return re.sub(r"\s+", " ", re.sub(r"\bboth (?=\S+\.\w)", "", s))[:140]


def _sentence(s: str) -> list:
    """The things one sentence asks for: [] for a question or a statement, one, or more."""
    bare = _POLITE.sub("", s)
    if _ASKS.search(s) and not re.match(r"\s*(?:can|could|would|will)\s", s, re.I) or _WH.match(bare) or _EXPLAIN.match(bare) or _TELLS.match(s) \
            or _GOES_ON.match(bare) and not _counts(bare) and not (":" in bare and _SEVERAL.search(bare.split(":")[0])):
        return []
    s = re.sub(r"[?\u061f.!]+\s*$", "", s)
    m = _OWN_FILE.match(s) or _ONE_AND_ONE.match(s)
    if m and any(map(thing, re.split(r"[,\u060c]|\s(?:one|\u0648\u0627\u062d\u062f\u0629?)\s", m.group(1)))):
        return [m.group(1), m.group(2)]
    m = re.match(r"^(.{3,80}?):\s*(\S.*)$", s, re.S)
    if m and not FILE.search(m.group(1)) and not _AFTER_COLON_NOT.search(m.group(1)):
        got, head = _cut(m.group(2))[0], _POLITE.sub("", m.group(1))
        own = sum(bool(thing(x) or stands(x)) for x in got)
        if len(got) > 1 and not any(goes_in(x) and not FILE.search(x) for x in got) and all(len(x.split()) <= 6 and not _WH.match(x) and not re.search(r"\bor\b", x) for x in got) \
                and own and (not thing(head) or many(head) or thing(head) in ("folder", "zip", "archive")) and (_SEVERAL.search(m.group(1)) or own * 2 >= len(got) and (not thing(head) or many(head))):
            return got                                    # "Plan a trip to Luxor: itinerary, packing list and costs"
        return [s]                                        # "Columns: name, age and city", "Page one answers: buy or walk away, and why"
    pieces, seps, strong, pos = [], [], [], 0
    for m in [*_ALSO.finditer(s), None]:                  # at "and also", "then", ";" first, then at the commas in between
        part = s[pos:m.start() if m else len(s)]
        if m and (_NO_WORDS.match(part) or re.fullmatch(r"\s*also\s*", m.group(), re.I) and _VERBAL.match(s[m.end():])):
            continue                                      # "I also need", "the deck also needs": inside one clause
        if part.strip() and not (_GOES_ON.match(part.strip()) and pieces):
            ps, ss = _cut(part)
            if pieces and ps:
                strong.append(len(pieces))
                ss[0] = sep
            pieces, seps = pieces + ps, seps + ss
        if m:
            sep, pos = m.group(), m.end()
    if any(len(x.split()) > 25 for x in pieces):
        return [s]
    pieces = [_POLITE.sub("", x, count=1) or x if i in strong or not i else x for i, x in enumerate(pieces)]
    return [x for x in (_tidy(p) for p in things(pieces, seps, tuple(strong))) if x]


def _counts(s: str) -> bool:
    """"2 receipts", "one invoice": a number that counts things, not "10, 20 and 30"."""
    return bool(re.match(r"\s*(?:\d{1,2}|one)\s", s, re.I) and thing(re.split(r"[,\u060c]|\s(?:and|&)\s", s)[0]))


def _cut(s: str) -> tuple:
    """(pieces, what stood before each) of `s` at its commas and its "and"s; a piece that only goes on with the one
    before ("for the move") stays with it."""
    out, seps, pos, sep = [], [], 0, ""

    def add(x):
        if x.strip():
            out.append(x.strip())
            seps.append(sep if out[1:] else "")
    for m in _SOFT.finditer(s):
        nxt = s[m.end():]
        glued = re.match(r"\u0648[\u0621-\u064a]", nxt) is not None and m.group().isspace()
        if m.start() < pos:
            continue
        if not glued and _GOES_ON.match(nxt) and not _counts(nxt):
            if re.match(r"\s*[,\u060c]", m.group()):          # ", as text files": said of everything, part of nothing
                add(s[pos:m.start()])
                end = re.search(r"[,\u060c]", nxt)
                pos = m.end() + (end.start() if end else len(nxt))
                sep = " "
            continue
        add(s[pos:m.start()])
        sep = m.group() + ("\u0648" if glued else "")
        pos = m.end() + (1 if glued else 0)
    add(s[pos:])
    return out, seps


# ---------- what is there -------------------------------------------------------------------------------------------------
_KINDS = ((("zip", "\u0632\u064a\u0628", "\u0645\u0636\u063a\u0648\u0637"), (".zip", ".7z", ".tar", ".gz")),
          (("pdf",), (".pdf",)), (("csv",), (".csv",)),
          (("excel", "spreadsheet", "workbook", "sheet", "\u0627\u0643\u0633\u0644", "\u0625\u0643\u0633\u0644", "\u0627\u0643\u0633\u064a\u0644", "\u0634\u064a\u062a"), (".xlsx", ".xlsm", ".csv", ".ods")),
          (("word", "\u0648\u0648\u0631\u062f", "\u0648\u0631\u062f"), (".docx", ".doc", ".odt")),
          (("powerpoint", "deck", "slides", "presentation"), (".pptx", ".odp")))


def _score(item: str, name: str) -> int:
    stem = words(os.path.splitext(name)[0].replace("/", " ").replace("_", " ").replace("-", " "))
    return sum(1 for w in words(item) if any(_alike(w, x) for x in stem))


def _named(item: str, name: str) -> bool:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return any(f.replace("\\", "/").rsplit("/", 1)[-1].lower() == base for f in FILE.findall(item))


def match(items: list, files: list) -> dict:
    """{index of an open item: the file that shows it is done}. Each file counts for one thing: first by a name the
    item says, then by what its name is about, then by its kind, then because as many files are left as things."""
    left = [i for i, it in enumerate(items) if not it["done"]]
    used = {f for it in items for f in it.get("files") or []}
    free = [f for f in files if f not in used]
    out: dict = {}

    def take(pairs):
        for _, i, f in sorted(pairs, key=lambda p: (-p[0], p[1])):
            if i not in out and f in free:
                out[i] = f
                free.remove(f)
    take([(1, i, f) for i in left for f in free if _named(items[i]["text"], f)])
    take([(s, i, f) for i in left if i not in out for f in free if (s := _score(items[i]["text"], f))])
    kinds = {i: {e for ws, es in _KINDS for e in es if set(ws) & {_norm(w) for w in re.findall(r"[^\W_]+", items[i]["text"])}}
             for i in left if i not in out}
    take([(1, i, f) for i, k in kinds.items() for f in free if os.path.splitext(f)[1].lower() in k])
    for i in left:                                            # "budget and checklist.txt" is both
        if i not in out:
            w = words(items[i]["text"])
            out.update({i: f for f in files if w and _score(items[i]["text"], f) == len(w)})
    rest, other = [i for i in left if i not in out], [f for f in free if not any(_score(it["text"], f) for it in items)]
    if rest and len(other) >= len(rest):                      # not a second try at a thing that is ticked
        out.update(zip(rest, other))
    return out


# ---------- a thing inside a file, or in the reply ------------------------------------------------------------------------
def texts(root, files: list) -> list:
    """What the files say, to look for parts in them: a document's lines, a workbook's sheets by name."""
    out = []
    for f in files[-12:]:
        p = Path(root) / f
        try:
            if p.suffix.lower() in (".xlsx", ".xlsm"):
                import zipfile
                with zipfile.ZipFile(p) as z:
                    names = re.findall(r"<sheet [^>]*?name=\"([^\"]+)\"", z.read("xl/workbook.xml").decode("utf-8", "replace"))
                out += [n + "\n" + "." * 80 for n in names]
            elif p.is_file() and p.stat().st_size < 3_000_000 and p.suffix.lower() in _READ:
                from meshpool_harness.figures_match import text_of
                t = text_of(p)
                if p.suffix.lower() in (".html", ".htm"):
                    t = re.sub(r"<(?:style|script)\b.*?</(?:style|script)>", " ", t, flags=re.S | re.I)
                    t = re.sub(r"<[^>]+>", " ", re.sub(r"</?(?:h\d|p|div|li|br|tr|section|title)\b[^>]*>", "\n", t, flags=re.I))
                out.append(t[:200_000])
        except Exception:  # noqa: BLE001 - a file that cannot be read shows nothing
            continue
    return out


_READ = (".txt", ".md", ".html", ".htm", ".rtf", ".docx", ".pptx", ".pdf")


def has_part(text: str, item: str, others: list, least: int = 40) -> bool:
    """The text holds the thing itself: a line of its own that names it, like a title, with something under it. A
    sentence that only mentions it ("I attach my budget and the checklist") does not, nor does a line in a list."""
    kind, w = thing(item), words(item)
    if not w:
        return False
    lines = [x.strip() for x in text.splitlines() if x.strip()]

    def names(line, kind, w):
        bare = re.sub(r"[*_#`|=]+", " ", line).strip()
        if re.match(r"(?:[-\u2022]|\*(?!\*))\s", line) or re.search(r"[.!?\u061f;,\u060c]$|[:,\u060c]\s*\S", bare):
            return False
        n = len(bare.split())
        if not n or n > (10 if bare.endswith(":") else 6):
            return False
        have = words(bare)
        return any(thing(x) == kind for x in bare.strip(":").split()) if kind else all(any(_alike(a, b) for b in have) for a in w)
    for i, line in enumerate(lines[:-1]):
        if names(line, kind, w) and not any(names(lines[i + 1], thing(o), words(o)) for o in others) \
                and sum(map(len, lines[i + 1:])) >= least:
            return True
    return False


_NOT = re.compile(r"\b(?:not|no|nothing|none|cannot|without|unable|missing|skipped|instead|because|unless|\w+n[\u2019']t)\b"
                  r"|(?:^|\s)(?:\u0644\u0645|\u0644\u0646|\u0644\u0627|\u0644\u064a\u0633|\u0644\u064a\u0633\u062a|\u0645\u0627|\u0645\u0634|\u0628\u062f\u0648\u0646|\u063a\u064a\u0631|\u0644\u0623\u0646|\u062a\u0639\u0630\u0631|\u0644\u0644\u0623\u0633\u0641)(?:\s|$)", re.I)


def says(reply: str, item: str) -> str:
    """"why": the reply tells why the thing is not there; "yes": the reply speaks of it; "" otherwise."""
    w = words(item)
    best = ""
    for s in re.split(r"(?<=[.!?\u061f])\s+|\n+", str(reply or "")):
        have = words(s)
        n = sum(1 for x in w if any(_alike(x, y) for y in have))
        if n and n * 2 >= len(w):
            if _NOT.search(s):
                return "why"
            best = "yes"
    return best


def _in_one(reply: str, item: str, file: str) -> bool:
    """One sentence speaks of the thing and names the file."""
    name = file.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return any(name in s.lower() and says(s, item) == "yes" for s in re.split(r"(?<=[.!?\u061f])\s+|\n+", reply))


# ---------- the list of one chat ----------------------------------------------------------------------------------------------
class Asked:
    """items: [{"text", "done", "files", "why"}]; mi: where its message is in the history; age: messages since."""

    def __init__(self, items=(), mi: int = 0, age: int = 0, files=()):
        self.items, self.mi, self.age, self.files = [dict(i) for i in items], mi, age, list(files)

    @classmethod
    def load(cls, d) -> "Asked":
        d = d if isinstance(d, dict) else {}
        items = [{"text": str(i.get("text") or "")[:140], "done": bool(i.get("done")), "files": list(i.get("files") or []),
                  "why": bool(i.get("why"))} for i in d.get("items") or [] if isinstance(i, dict) and i.get("text")]
        return cls(items, int(d.get("mi") or 0), int(d.get("age") or 0), [str(f) for f in d.get("files") or []])

    def dump(self) -> dict:
        return {"items": self.items, "mi": self.mi, "age": self.age, "files": self.files[-200:]} if self.items else {}

    def public(self) -> list:
        return [{"text": i["text"] if "." in i["text"].split(" ")[0] else i["text"][:1].upper() + i["text"][1:],
                 "done": i["done"]} for i in self.items]

    def open(self) -> list:
        return [i for i in self.items if not i["done"]]

    def hear(self, text: str, mi: int) -> str:
        """A new message: a list of its own replaces the one before. Returns the note for the model about what is still
        open from before, or ""."""
        got = split(text)
        if got:
            self.__init__([{"text": x, "done": False, "files": [], "why": False} for x in got], mi)
            return ""
        if self.items and not self.open():
            self.__init__()                               # all of it is there: the next message is about something else
        self.age += bool(self.items)
        if not self.open() or self.age > KEEP_FOR:
            return ""
        done = [i["text"] for i in self.items if i["done"]]
        return ("[meshpool] An earlier request in this chat asked for several things. "
                + (f"Done: {'; '.join(done)}. " if done else "") + "Not done yet: "
                + "; ".join(i["text"] for i in self.open()) + ". If this message asks you to go on or finish, do those now; "
                "if it asks for something else, do only that.")

    def saw(self, files) -> bool:
        """The files the turn has written so far. True when something was ticked."""
        if not self.items:
            return False
        self.files = list(dict.fromkeys(self.files + list(files or [])))
        got = match(self.items, self.files)
        for i, f in got.items():
            self.items[i].update(done=True, files=[f], why=False)
        return bool(got)

    def inside(self, root) -> None:
        """Several of the things in one file, each under its own title or on its own sheet."""
        got = texts(root, self.files) if self.open() else []
        for it in self.open():
            others = [i["text"] for i in self.items if i is not it]
            if any(has_part(t, it["text"], others) for t in got):
                it.update(done=True, why=False)

    def did(self, args: str) -> None:
        """Jobs on files that were there ("fix the typo"): what the turn's own edits wrote speaks of the job in every
        word. Not for a thing that is to be made: a letter that mentions the budget is no budget."""
        have = words(args[:60_000])
        for it in self.open():
            w = words(it["text"])
            if w and not thing(it["text"]) and all(any(_alike(x, y) for y in have) for x in w):
                it["done"] = True

    def heard(self, reply: str, told: bool = False, asked_again: bool = False) -> None:
        """What the model said in the turn. A thing is there when the reply holds it; `told`: an answer in words, no tool
        was used, so its text is the things. A mention is enough for a job ("renamed the loader") and for a question,
        never for a thing: "the budget is done" makes no budget. After it was asked about once, the model's word ends
        the asking, and the thing stays open in the list unless the word names a file that is there."""
        from meshpool_harness.core.finishing import is_question
        reply = str(reply or "")
        files = any(i["files"] for i in self.items)
        there = [has_part(reply, i["text"], [o["text"] for o in self.items if o is not i], 80) for i in self.items]
        told = told and len(reply) > 60 * len(self.items) and not any(there)      # titles for some of them: only those
        for it, here in zip(self.items, there):
            if it["done"]:
                continue
            v = says(reply, it["text"])
            it["why"] = v == "why"
            job = not thing(it["text"]) and not FILE.search(it["text"])
            if here or told and v != "why" or v == "yes" and (job or not files and not thing(it["text"]) or is_question(it["text"])):
                it["done"] = True
            elif v == "yes" and asked_again:
                f = [f for f in self.files if _in_one(reply, it["text"], f)]
                it.update(done=bool(f), why=not f, files=f[:1])

    def undone(self, root, mi: int | None = None) -> None:
        """Changes were taken back: a thing whose file is gone is open again; a list whose message went goes too."""
        if mi is not None and mi <= self.mi:
            self.__init__()
        for it in self.items:
            if it["files"] and not any(os.path.exists(os.path.join(str(root), f)) for f in it["files"]):
                it.update(done=False, files=[])
        self.files = [f for f in self.files if os.path.exists(os.path.join(str(root), f))]
