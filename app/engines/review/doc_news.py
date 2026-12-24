"""Does the first sentence of a memo give the news and its day (rule W2 of doc_md.py), or does it tell history?

"The office moves to Aldgate on 19/03/2027." and "The board has approved the move on Friday 19 March." open with the
answer. "On 3 March 1998 the firm opened its first office." is background. What decides is the verb the day belongs to:
the nearest one before it, or the next one when the sentence starts with the day. Pure functions, no files."""
from __future__ import annotations

import re
from datetime import date

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
NTH = r"\d{1,2}(?:st|nd|rd|th)?"
_DAY = re.compile(rf"\b(?:\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.](?:\d{{4}}|\d\d)|"
                  rf"(?:mon|tues|wednes|thurs|fri|satur|sun)day|{NTH} (?:of )?{MONTH}(?:,? \d{{4}})?|{MONTH} {NTH}(?:,? \d{{4}})?|{MONTH} \d{{4}}|tomorrow|"
                  r"next (?:week|month|year))\b", re.I)
# "since Monday", "three days before 19 March": said of what has been
_BEHIND = re.compile(r"\b(?:since|until last|last)\s+(?:\w+\s+){0,2}$", re.I)

_NOW = frozenset("will shall must should can may is are am needs".split())
_BE = frozenset("be is are am being get gets".split())
_WAS = frozenset("was were had did began went took came became grew held met saw made gave ran left built sold bought won lost "
                 "found stood wrote told spent brought kept knew".split())
_CHANGE = ("move open close reopen start begin end launch change join leave take become come go stop return relocate run "
           "arrive retire apply finish pay cost merge switch replace introduce introduces meet get give mean need plan expect "
           "work stay keep bring hold hand visit receive offer add cut rise fall increase drop expire renew").split()
_BARE = frozenset(_CHANGE)
_WITH_S = frozenset([w + "s" for w in _CHANGE] + "switches launches finishes goes begins".split())
_NOT_PAST = frozenset("need speed feed seed weed shed bed red hundred indeed exceed proceed succeed embed breed bleed".split())
# what somebody has settled or asked is the news of a memo: "has approved the move", "have been asked to hand in keys"
_SETTLED = frozenset("decided agreed approved confirmed signed chosen asked invited set scheduled planned booked arranged bought "
                     "taken secured leased accepted appointed extended postponed cancelled moved".split())
_BEFORE_NOUN = frozenset("the a an our your their its his her my this that these those any each every no of for to from with by "
                         "at in on new".split())
_AFTER_VERB = frozenset("to on in at by from for with as into over under until and or but its his her their our the a an it them "
                        "him us off out up down back again".split())
_THAT = re.compile(r",\s*(?:which|who|whose)\b[^,]*,|\b(?:who|which|that)\s+(?:has |have |had |was |were |is |are )?(?:\w+ly )?\w+", re.I)
_WORD = re.compile(r"[\w'’&-]+|[,;:()]")


NEWS, PAST, SETTLED = 0, 1, 2                                # SETTLED: "the board approved the move", news unless it is years old


def _said(words: list, k: int) -> int | None:
    """What the word at k says of its day: NEWS for a verb of now or to come, PAST or SETTLED, None when it is no verb here.
    A word with a capital is a name, a month or the start of the sentence (Reed, May, Will)."""
    w = words[k]
    if w[:1].isupper():
        return None
    noun = bool(k) and words[k - 1].islower() and words[k - 1].endswith("ed")       # "the planned move"
    prev = [x.lower() for x in words[max(0, k - 4):k] if not x.endswith("ly")]
    one, nxt = (prev[-1] if prev else ""), (words[k + 1].lower() if k + 1 < len(words) else "")
    if w in ("has", "have"):
        after = [x.lower() for x in words[k + 1:k + 5]]
        return NEWS if _SETTLED & set(after) or re.match(r"(?:to|a|an|the|no|its|new|\d.*)$", nxt) else PAST
    if w in _NOW:
        return NEWS
    if w in _WAS:
        return None if one in ("the", "a", "our") else PAST
    if w.endswith("ed") and len(w) > 3 and w not in _NOT_PAST or w in _SETTLED:
        if one in _BE or len(prev) > 1 and prev[-2] in _BE and one not in _BEFORE_NOUN:
            return NEWS                                      # "will be permanently closed", "is now closed"
        if {"has", "have"} & set(prev):
            return NEWS if w in _SETTLED else PAST
        if one == "," or (not one or one in _BEFORE_NOUN) and nxt and nxt not in _AFTER_VERB:
            return None                                      # "Harlow & Reed, founded in 1990,", "the newly fitted office"
        return SETTLED if w in _SETTLED and w not in ("moved", "set") else PAST
    if w in _WITH_S or w in _BARE and one and one != "office":
        return None if one in _BEFORE_NOUN or noun else NEWS
    return None


def _nearest(words: list, order) -> int | None:
    return next((s for k in order if (s := _said(words, k)) is not None), None)


def gives_the_news(lead: str) -> bool:
    first = re.split(r"(?<=[.!?])\s+", lead.strip(), maxsplit=1)[0]
    for m in _DAY.finditer(first):
        if _BEHIND.search(first[:m.start()]):
            continue
        before, after = _WORD.findall(first[:m.start()]), _WORD.findall(_THAT.sub(" ", first[m.end():]))
        said = _nearest(before, range(len(before) - 1, -1, -1))
        if said is None:
            said = _nearest(["", *after], range(1, len(after) + 1))
        old = any(int(y) < date.today().year - 1 for y in re.findall(r"(?:19|20)\d\d", m.group(0)))
        if said in (None, NEWS) or said == SETTLED and not old:
            return True
    return False
