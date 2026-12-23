"""Finding the text an edit names, and changing only what differs.

A model types the text back instead of copying it: plain quotes for curly ones, a space for a no-break space, a hyphen
for a dash, Markdown marks around bold words, lines wrapped where it likes. `locate` finds the place anyway; `pieces`
gives the smallest set of changes from the old words to the new ones, so the rest keeps its formatting and typing."""
from __future__ import annotations

import bisect
import html
import re
import unicodedata

_QUOTES = {**dict.fromkeys("\u2018\u2019\u201a\u201b\u2032\u02bc\u00b4", "'"),
           **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033\u00ab\u00bb", '"')}
_DASHES = dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
_SAME = {**_QUOTES, **_DASHES, "\u2026": "..."}
_UNSEEN = set("\u00ad\u200b\u200c\u200d\u200e\u200f\u2060\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_WORD = re.compile(r"\d[\d.,]*\d|\w+|\s+|[^\w\s]", re.S)
MARKS = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])|`([^`\n]+)`|"
                   r"(?<!!)\[([^\[\]\n]+)\]\(((?:https?://|mailto:)[^\s()]+)\)", re.S)
_LINE_MARK = re.compile(r"(?m)^[ \t]*(?:#{1,6}[ \t]+|[-*+\u2022][ \t]+|\d{1,3}[.)][ \t]+|>[ \t]?)")


def canon(text: str, wrap: bool = True, entities: bool = False) -> tuple[str, list[int], list[int]]:
    """(the text as it reads, where each of its characters starts in `text`, where it ends). `wrap`: a line break
    reads as a space."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    i, n = 0, len(text)
    while i < n:
        ch, j = text[i], i + 1
        if ch in _UNSEEN:
            i = j
            continue
        if entities and ch == "&" and (m := _ENTITY.match(text, i)):
            ch, j = html.unescape(m.group()), m.end()
        if ch.isspace():
            ch = "\n" if ch == "\n" and not wrap else " "
            if out and out[-1] == ch == " ":                  # several spaces read as one
                ends[-1] = j
                i = j
                continue
            seen = ch
        else:
            seen = "".join(_SAME.get(c, c) for c in unicodedata.normalize("NFD", ch))
        for c in seen:
            out.append(c)
            starts.append(i)
            ends.append(j)
        i = j
    return "".join(out), starts, ends


def same(a: str, b: str) -> bool:
    """The two read the same."""
    return canon(a)[0].strip() == canon(b)[0].strip()


def unmark(text: str) -> str:
    """The words of Markdown text, without its marks."""
    text = _LINE_MARK.sub("", text)
    return MARKS.sub(lambda m: next(g for g in m.groups()[:4] if g is not None), text)


def locate(text: str, find: str, wrap: bool = True, entities: bool = False, marks: bool = True,
           case: bool = True) -> tuple[list, bool]:
    """([(start, end) of every place in `text` that reads as `find`], whether the space around `find` was left out).
    `case` False: other capitals are taken too, where they cannot be another word (reads_as)."""
    if not find:
        return [], False
    seen, starts, ends = canon(text, wrap, entities)
    hay = seen
    if not case:
        if len(hay.lower()) != len(hay):                         # a letter that changes length would shift every place
            return [], False
        hay = hay.lower()

    def hunt(given: str) -> list:
        needle = given if case else given.lower()
        out, at = [], hay.find(needle) if needle else -1
        while at >= 0:
            end = at + len(needle)
            if not (end < len(hay) and unicodedata.combining(hay[end])) and (      # "cafe" is not the start of "café"
                    case or reads_as(given, seen[at:end], text[max(0, starts[at] - 6):starts[at]])):
                a, b = starts[at], ends[end - 1]
                if not out or a >= out[-1][1]:
                    out.append((a, b))
            at = hay.find(needle, end)
        return out
    needle = canon(find, wrap, entities)[0]
    tries = [(needle, False), (needle.strip(), True)]
    if marks:
        tries.append((canon(unmark(find), wrap, entities)[0].strip(), True))
    for s, trimmed in tries:
        got = hunt(s)
        if got:
            return got, trimmed
    return [], False


_STARTS = re.compile(r"(?:^|[.!?\u061f\n>\u2022]|(?:^|\n)[-*#]+|(?:^|\n)\d+[.)])[\s\"'(\u201c\u2018]*$")


def reads_as(find: str, there: str, before: str = "") -> bool:
    """Whether `there`, which differs from `find` in its capitals only, is the text that was meant. "Mark" is not the
    "mark" of "please mark the date": a single word is taken only when a small letter was given for the one a sentence
    begins with. Of several words, the file may have more capitals than were typed, or a small letter where the phrase
    began with a capital, as long as another word is the same letter for letter."""
    ws = list(re.finditer(r"[^\W\d_]{2,}", find))
    if len(find) != len(there) or find == there:
        return find == there
    up = [i for i, (a, b) in enumerate(zip(find, there)) if a != b and a != a.lower()]        # a capital given, a small letter there
    if len(ws) < 2:
        only = [i for i, (a, b) in enumerate(zip(find, there)) if a != b]
        return not up and only == [ws[0].start() if ws else 0] and bool(_STARTS.search(before))
    return not up or up == [ws[0].start()] and any(find[m.start():m.end()] == there[m.start():m.end()] for m in ws[1:])


def recase(find: str, new: str, actual: str) -> str:
    """`new` for a place that reads `actual` and was looked for as `find`: the words that stay keep the capitals the
    place has ("the fee is 100" -> "the fee is 120" over "The fee is 100" is "The fee is 120")."""
    import difflib
    a, b, c = _tokens(find.strip()), _tokens(new), _tokens(actual.strip())
    low = [canon(t)[0].lower() for t in a]
    if len(a) != len(c) or low != [canon(t)[0].lower() for t in c] or [canon(t)[0] for t in a] == [canon(t)[0] for t in c]:
        return new
    out = list(b)
    for x, y, n in difflib.SequenceMatcher(None, low, [canon(t)[0].lower() for t in b], autojunk=False).get_matching_blocks():
        for k in range(n):
            if a[x + k] == b[y + k]:                              # a word whose capitals the change itself sets stays as given
                out[y + k] = c[x + k]
    return "".join(out)


def _tokens(s: str) -> list[str]:
    return _WORD.findall(s)


def pieces(old: str, new: str) -> list[tuple[int, int, str]]:
    """[(start, end, text)]: the parts of `old` that change and what stands there after, in order. Words that read the
    same stay as they are typed in `old`. Two texts with little in common are one change, not a patchwork."""
    import difflib
    a, b = _tokens(old), _tokens(new)
    ka, kb = [canon(t)[0] for t in a], [canon(t)[0] for t in b]
    if ka == kb and old != new:                                # only the typing differs, and that is what was asked
        ka, kb = a, b
    lo = 0
    while lo < min(len(a), len(b)) and ka[lo] == kb[lo]:
        lo += 1
    ha, hb = len(a), len(b)
    while ha > lo and hb > lo and ka[ha - 1] == kb[hb - 1]:
        ha, hb = ha - 1, hb - 1
    if ha == lo and hb == lo:
        return []
    pos = [0]
    for t in a:
        pos.append(pos[-1] + len(t))
    whole = [(pos[lo], pos[ha], "".join(b[lo:hb]))]
    sm = difflib.SequenceMatcher(None, ka[lo:ha], kb[lo:hb], autojunk=False)
    blocks = [(i + lo, j + lo, k) for i, j, k in sm.get_matching_blocks() if k and any(x.strip() and x[0].isalnum() for x in ka[i + lo:i + lo + k])]
    kept = sum(len(x) for i, _j, k in blocks for x in ka[i:i + k])
    size = max(sum(map(len, ka[lo:ha])), sum(map(len, kb[lo:hb])))
    if not blocks or kept < 0.5 * size:
        return whole
    out, i0, j0 = [], lo, lo
    for i, j, k in blocks + [(ha, hb, 0)]:
        if i > i0 or j > j0:
            out.append((pos[i0], pos[i], "".join(b[j0:j])))
        i0, j0 = i + k, j + k
    return out


def spans(marked: str) -> tuple[str, list[tuple[int, int, str, str]]]:
    """Markdown words as plain words and [(start, end, "bold" | "italic" | "code" | "link", address)]."""
    out: list[str] = []
    got: list[tuple[int, int, str, str]] = []
    n = last = 0
    for m in MARKS.finditer(marked):
        out.append(marked[last:m.start()])
        n += m.start() - last
        last = m.end()
        kind = ("bold", "italic", "code", "link")[next(i for i, g in enumerate(m.groups()[:4]) if g is not None)]
        inner, deeper = (m.group(3), []) if kind == "code" else spans(m.group(1) or m.group(2) or m.group(4))
        got.append((n, n + len(inner), kind, m.group(5) or ""))
        got += [(n + a, n + b, k, u) for a, b, k, u in deeper]
        out.append(inner)
        n += len(inner)
    out.append(marked[last:])
    return "".join(out), got


def moved(old: str, changes: list, new: str):
    """A function from a position in `new` to the position it has in the changed text (which keeps `old`'s typing)."""
    made, last, at_new, at_got = [], 0, [0], [0]
    for a, b, text in [*changes, (len(old), len(old), "")]:
        made += [*_tokens(old[last:a]), *([text] if text else [])]
        last = b
    n = g = 0
    lengths = [(len(t), t) for t in made]
    i = 0
    for t in _tokens(new):                                     # walk both token by token; they read the same
        n += len(t)
        need = len(canon(t)[0])
        while i < len(lengths) and need > 0:
            size, s = lengths[i]
            c = len(canon(s)[0])
            if c <= need or not c:
                g += size
                need -= c
                i += 1
            else:                                              # part of a longer inserted text
                g += need
                lengths[i] = (size - need, s[need:])
                need = 0
        at_new.append(n)
        at_got.append(g)

    def f(x: int) -> int:
        k = bisect.bisect_right(at_new, x) - 1
        return min(at_got[k] + (x - at_new[k]), at_got[k + 1] if k + 1 < len(at_got) else at_got[-1])
    return f


def nearest(texts: list[str], find: str) -> str:
    """The text most like `find`, or ""."""
    import difflib
    want = canon(unmark(find))[0].strip().lower()
    best, hit = 0.45, ""
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(want[:400])
    for t in texts[:5000]:
        s = canon(t)[0].strip().lower()[:400]
        if not s or not want:
            continue
        sm.set_seq1(s)
        if sm.real_quick_ratio() > best and sm.quick_ratio() > best and (r := sm.ratio()) > best:
            best, hit = r, t
    return hit


_TOTAL = re.compile(r"(?i)^\W*(?:(?:grand|sub|net|overall)[ -]?)?(?:total|sum)s?\b|^\W*(?:gesamt|summe|totaux|totale)\b|"
                    r"^\W*(?:\u0627\u0644)?(?:\u0625|\u0627)\u062c\u0645\u0627\u0644\u064a|^\W*(?:\u0627\u0644)?\u0645\u062c\u0645\u0648\u0639")


def is_total(label) -> bool:
    """The first cell of a total row: "Total", "Grand total", "الإجمالي", "المجموع"."""
    return bool(_TOTAL.search(str(label or "")))


def keep_endings(text: str, was: str) -> str:
    """`text` (plain \\n) with the ending each line had in `was`, for a file that mixes the two; new lines take the
    ending of the line before them."""
    import difflib
    old = was.split("\n")
    a = [ln.removesuffix("\r") for ln in old]
    b = text.replace("\r\n", "\n").split("\n")
    crlf = [ln.endswith("\r") for ln in old]
    out = [False] * len(b)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        for k in range(j2 - j1):
            i = i1 + k if tag != "insert" and i1 + k < i2 else max(0, min(i2, len(old)) - 1)
            out[j1 + k] = crlf[i]
    return "".join(ln + ("" if i == len(b) - 1 else "\r\n" if out[i] else "\n") for i, ln in enumerate(b))
