"""Which of several versions does "the final memo", "the new files", "the latest version" mean?

These words choose, so they are never filler. The app is certain only when the names of the files answer it: Memo final
beside Memo draft, Offer v2 beside Offer v1. In every other case it says so, and a zip the model made stays as it is; the
files given here are then only for a reply that has no zip at all, and none when a wrong one could be among them."""
from __future__ import annotations

import posixpath
import re

from meshpool_harness import bundle as B

_FINAL = {"final", "finals", "finished", "finalised", "finalized", "نهائي", "نهائيه"}
_NEW = {"new", "newer", "newest", "latest", "last", "recent", "updated", "current", "جديد", "جديده", "جديدين", "جديدتين", "جدد",
        "اخير", "اخيره", "اخر", "احدث", "محدث", "محدثه"}
_OLD = {"old", "older", "oldest", "previous", "original", "earlier", "قديم", "قديمه", "سابق", "سابقه"}
_ELSE = {"other", "others", "ready", "complete", "completed", "اخري"}
CHOICE = _FINAL | _NEW | _OLD | _ELSE
_LESS = _OLD | {"draft", "drafts", "copy", "rough", "wip", "مسوده", "نسخه"}
_MARK = CHOICE | _LESS | {"version", "ver", "rev", "clean", "revised", "النسخه"}
_NO_MARK = {"ready", "complete", "completed", "other", "others", "اخري", "اخر"}  # a name with these is just a name
_READY = re.compile(r"\b(?:ready|completed?)\b(?! (?:\w+ )?(?:files?|documents?|docs?|ones?|versions?|letters?|reports?)\b)", re.I)
_NEW_ZIP = re.compile(rf"\bnew (?={B._ZIPN}\b)", re.I)
_YOU_JUST = re.compile(r"\b(?:(?:that|which|what) )?(?:you(?:'ve| have)? )?just(?: now)? (?:made|created|wrote|written|generated|built|did|finished|sent)\b", re.I)


def bare(w: str) -> str:
    """An Arabic word without "and", "the", "for" in front: والنهائية, النهائيه, نهائيه."""
    if w.isascii():
        return w
    return re.sub(r"^(?:و|ف)?(?:ب|ك|ل)?(?:ال|لل)(?=\w{2})", "", w)


def ready(part: str) -> str:
    """The request with only the words that choose: "in a new zip" and "zip these once ready" choose nothing."""
    return _YOU_JUST.sub(" latest ", _NEW_ZIP.sub(" ", _READY.sub(" ", part)))


def chooses(words) -> list[str]:
    return [w for w in words if bare(w) in CHOICE]


def _tokens(name: str) -> list[str]:
    stem = posixpath.splitext(posixpath.basename(name))[0]
    return [bare(w) for w in re.findall(r"[^\W_]+", B._plain(stem).casefold())]


def _number(tokens: list) -> int:
    """The version in a name: 2 for "Offer v2" and "Offer version 2", else 0."""
    for i, w in enumerate(tokens):
        m = re.fullmatch(r"(?:v|ver|version|rev)(\d{1,3})", w)
        if m or (w in ("v", "ver", "version", "rev") and i + 1 < len(tokens) and tokens[i + 1].isdigit()):
            return int(m.group(1) if m else tokens[i + 1])
    return 0


def _base(tokens: list) -> tuple:
    """A name without what marks its version: Memo final, Memo draft and Memo v2 are all "memo"."""
    out, skip = [], False
    for w in tokens:
        if skip and w.isdigit():
            skip = False
            continue
        skip = w in ("v", "ver", "version", "rev")
        if not skip and (w not in _MARK or w in _NO_MARK) and not re.fullmatch(r"(?:v|ver|version|rev)\d{1,3}", w):
            out.append(w)
    return tuple(out)


def _family(w: str) -> set:
    return next((f for f in (_FINAL, _NEW, _OLD) if w in f), {w})


def _named(choice: str, group: dict, order: dict) -> set:
    """The files of one group of versions that a word picks by their names. Empty when the names do not answer it."""
    fam = _family(choice)
    exact = {p for p, t in group.items() if choice in t}
    hit = exact or {p for p, t in group.items() if fam & set(t)}
    if fam is _NEW and not hit:
        n = {p: _number(t) for p, t in group.items()}
        hit = {p for p in n if n[p] == max(n.values())} if all(n.values()) else set()
    if not hit or len(hit) == len(group):
        return set()
    if fam is _NEW:                                  # "Report new" is not the new one when "Report final" is there, or came later
        rest = [p for p in group if p not in hit]
        if any(_FINAL & set(group[p]) or (_NEW & set(group[p])) or order.get(p, 0) > max(order.get(h, 0) for h in hit) for p in rest):
            return set()
        if any(_number(group[p]) for p in rest) and not all(_number(group[p]) for p in group):
            return set()
    return hit


def _alike(pool: dict) -> bool:
    """Could two of these be versions of one thing, or is one of them marked as a version?"""
    rows = {p: _tokens(r["name"]) for p, r in pool.items()}
    if any((set(t) & _MARK) - _NO_MARK or _number(t) for t in rows.values()):
        return True
    seen: dict = {}
    for p, t in rows.items():
        stem = posixpath.splitext(p)[0]
        for w in {w for w in t if len(w) > 2 and not w.isdigit()}:
            if seen.setdefault(w, stem) != stem:     # memo.docx and memo.pdf are one thing
                return True
    return False


def pick(choice: list[str], cand: dict, chat: dict, told: list[dict], narrowed: bool) -> tuple[dict, bool]:
    """(the files, is that certain). cand: the files the other words of the phrase fit, of those of the chat. narrowed: were
    there other words. told: the files of each reply, oldest first."""
    words = {bare(w) for w in choice}
    order = {p: i for i, files in enumerate(told) for p in files}
    groups: dict = {}
    for p, r in chat.items():
        t = _tokens(r["name"])
        groups.setdefault(_base(t), {})[p] = t
    if len(words) == 1:
        w, hit, open_ = next(iter(words)), {}, False
        for g in groups.values():
            mine = [p for p in g if p in cand]
            if not mine:
                continue
            got = _named(w, g, order) & set(mine)
            hit.update({p: chat[p] for p in got})
            open_ = open_ or not got
        if hit:
            return hit, not open_
    if words <= _NEW:                                # by when: the last reply that made one of them
        for files in reversed(told):
            got = {p: cand[p] for p in files if p in cand}
            if got:
                return ({}, False) if len(got) > 1 and (sum(map(bool, told)) < 2 or narrowed) and _alike(got) else (got, False)
    if words & (_OLD | {"other", "others", "اخري"}) or (len(cand) > 1 and _alike(cand)):
        return {}, False
    return dict(cand), False
