"""A whole-file write that leaves part of the file out: "<!-- rest of the page unchanged -->".

A weak model asked for a small change writes the changed part and a line that says the rest is the same. Taken as the
file, everything else was gone. `fill` puts the left-out lines back from the file on disk. The same words also stand in
complete files, in a code sample or a quotation, so a line counts only as far as it says so, and a write is never
refused: where it cannot be read off what belongs there, the text is written as given and the model is told which lines
are gone."""
from __future__ import annotations

import difflib
import re
from collections import Counter
from pathlib import Path

_SAME = (r"(?:unchanged|(?:stays?|remains?|is|are|keep)(?: \w+)? (?:the )?(?:same|as[ -]is|unchanged|as before)|"
         r"same as (?:before|above|original|the original)|as before|as[ -]is|omitted(?: for brevity)?|not shown|goes here|"
         r"continues)")
_REST = r"(?:the )?(?:rest|remainder|everything else|all else)\b"
_LEFT = r"(?:the )?(?:rest|remainder|remaining|existing|other|previous|original|everything else|all else)\b"
_FILE = r"(?:code|file|page|document|component|script|module|markup|content|contents|html|css|text|article|letter|memo|report)"
_DOTS = "(?:\\.{3}|\u2026)"
_ARABIC = ("(?:\u0628\u0627\u0642\u064a|\u0628\u0642\u064a\u0629) .{0,60}(?:\u0643\u0645\u0627 (?:\u0647\u0648|\u0647\u064a)|"
           "(?:\u0628)?\u062f\u0648\u0646 \u062a\u063a\u064a\u064a\u0631)")
# says it outright: "rest of the page unchanged", "باقي المستند كما هو"; in a comment "... existing code ..." too
_SURE = re.compile("|".join([
    rf"(?:the )?(?:rest|remainder) of (?:the |this |your )?{_FILE}\b[^\n]{{0,40}}? ?{_SAME}",
    rf"(?:the )?(?:remaining|existing|other|previous|original) {_FILE}\b[^\n]{{0,40}}? ?{_SAME}", _ARABIC]), re.I)
_DOTTED = re.compile(rf"{_DOTS} ?{_LEFT}[^\n]{{0,60}}", re.I)
_PART_OF = re.compile(rf"(?:the )?(?:rest|remainder|remaining|existing)(?: of)?(?: the| this| your)? {_FILE}", re.I)
# may say it: "everything else stays the same" is also an ordinary remark
_LIKELY = re.compile(rf"{_REST}[^\n]{{0,60}}? ?{_SAME}", re.I)
# "# ...", "// existing code": as often part of a sample
_MAYBE = re.compile(rf"(?:the )?(?:rest|remainder) of (?:the |this |your )?{_FILE}(?: here)?|existing (?:code|content|text|lines)|{_DOTS}", re.I)
_COMMENT = re.compile(r"^(?:<!--|/\*+|//+|#+|--|;+|%+|\{/\*)\s*(.*?)\s*(?:-->|\*+/\}?)?$")
_BRACKET = re.compile(r"^[\[(*_]+\s*(.*?)\s*[\])*_]+[.]?$")
_PROSE = {".md", ".markdown", ".mdx", ".txt", ".rst", ".tex", ".rtf", ".org", ".adoc", ".csv", ".tsv", ".log", ".srt", ""}


def _says(line: str) -> int:
    """How surely the line stands for text that was left out: 3 it says so, 2 it may, 1 it could, 0 no."""
    s = line.strip()
    if not s or len(s) > 140:
        return 0
    c, b = _COMMENT.match(s), _BRACKET.match(s)
    m = c or b
    inner = (m.group(1) if m else s).strip()
    if m is None and not re.match(_DOTS, s):                      # a plain sentence of the text
        return 0
    if c and _DOTTED.fullmatch(inner):
        return 3
    bare = inner.strip(". \u2026")
    if _SURE.fullmatch(bare):
        return 3 if m else 2
    if _LIKELY.fullmatch(bare) or b and _PART_OF.fullmatch(bare):
        return 2
    return 1 if c and _MAYBE.fullmatch(inner) else 0


def _lines(text: str, prose: bool) -> list[tuple[int, int]]:
    """[(line number, how surely)] of the lines that stand for a left-out part. In prose a fenced sample is only a
    sample, and a comment with dots is no sign."""
    out, fence = [], ""
    for i, x in enumerate(text.split("\n")):
        m = re.match(r"\s*(```+|~~~+)", x) if prose else None
        if m and (not fence or m.group(1).startswith(fence)):
            fence = "" if fence else m.group(1)
        elif not fence and (n := _says(x)) and (n > 1 or not prose):
            out.append((i, n))
    return out


def said_in(markdown: str) -> str:
    """The first line of a document's text that says a part of it was left out, or ""."""
    rows = markdown.replace("\r\n", "\n").split("\n")
    return next((rows[i].strip() for i, _ in _lines("\n".join(rows), True)), "")


_NAMED = re.compile(r"\s*(?:(?:export|default|async|public|private|protected|static|final|def|class|function|fn|func|const|let|"
                    r"var|import|from|interface|type|struct|enum)\s+)+[\w.$]+|\s*(?:#{2,6}\s+)\S+|"
                    r"\s*<\w+\b[^>]*?\s(?:id|name)\s*=\s*[\"'][^\"']*")
_HEAD = re.compile(r"\s*(?:#+ |<h\d\b|(?:chapter|section|part|step|week|day)\b)", re.I)
_ONLY_ONE = re.compile(r"\s*(?:# \S|<(?:h1|title)\b)", re.I)          # the title: a file has one


def _alike(a: str, b: str) -> bool:
    """The line `a` is the old line `b`, changed: it starts with the same word, and a function, an import or a section
    has the same name."""
    a, b = a.strip().casefold(), b.strip().casefold()
    if _ONLY_ONE.match(a) and _ONLY_ONE.match(b):
        return a[:3] == b[:3]
    na, nb = _NAMED.match(a), _NAMED.match(b)
    if (na or nb) and (na and na.group()) != (nb and nb.group()):
        return False
    wa, wb = re.search(r"[^\W\d]\w*", a), re.search(r"[^\W\d]\w*", b)
    return (wa and wa.group()) == (wb and wb.group()) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6


def _shape(line: str) -> str:
    """The line without what it says: "- Buy bread" and "- Call Omar" are both a point of a list."""
    s = re.sub(r"<(/?\w+)[^>]*>", r"<\1>", line.strip().casefold())
    s = re.sub(r">[^<]*[^<\s][^<]*<", ">w<", s)
    s = re.sub(r"\"[^\"]*\"|'[^']*'|`[^`]*`", "s", s).rstrip(",;")
    m = re.match(r"(?:[-*+\u2022]|\d+[.)])\s", s)
    if m:
        return "- "
    head = re.match(r"[^\W\d][\w-]*", s)                           # code keeps its first word: path(...), return ...
    n = head.end() if head else 0
    return s[:n] + re.sub(r"(?:<w>|[\s.])*<w>(?:[\s.]*<w>)*", "w", re.sub(r"(?<![<\w/])[\w$%-]+(?![\w>])", "<w>", s[n:]))


def _tells(line: str) -> bool:
    """The line says what it is about: more than a number and the name of its field."""
    return bool(_NAMED.match(line) or _HEAD.match(line) or _said([_NAME.sub("", line, count=1)]))


def _said(rows: list) -> set:
    """The words of some lines, without their tags and their numbers."""
    text = re.sub(r"<[^>]*>", " ", "\n".join(rows).casefold())
    return set(re.findall(r"[^\W\d_][\w']*", text))


def _another(cur: list, old: list, new: list) -> bool:
    """The lines `new` are one more of what stands at the rows `old` of the file, not those lines changed: they are one of
    several alike there (points of a list, rows, entries), and what they say is something else."""
    old, n = sorted(old), len(old)
    rows = [i for i, x in enumerate(cur) if x.strip()]
    at = rows.index(old[0])
    beside = [b for b in (rows[max(0, at - n):at], rows[at + n:at + 2 * n]) if len(b) == n]
    form = [_shape(cur[i]) for i in old]
    alike = [b for b in beside if [_shape(cur[i]) for i in b] == form]
    if not alike:
        return False
    common = set.intersection(*(_said([cur[i] for i in b]) for b in alike))
    return _differ([cur[i] for i in old], new, common)


_NAME = re.compile(r"\s*(?:(return|yield|raise)\b|[\"']?([\w.#$@-][^{}:=()\"'<>]*?)[\"']?\s*[{:=])")


def _changed(pairs: list) -> bool:
    """The old lines are these new ones, changed: they say mostly the same, or it is one line under the same name."""
    pairs = [(a, b) for a, b in pairs if a.strip() != b.strip()]
    if any(_ONLY_ONE.match(a) and _ONLY_ONE.match(b) for a, b in pairs):
        return True
    old, new = [a for a, _ in pairs], [b for _, b in pairs]
    if len(pairs) == 1:
        a, b = _NAME.match(old[0]), _NAME.match(new[0])
        if a and b and a.groups() == b.groups():
            return True
    return not _said(old) and not _said(new) or not _differ(old, new)


def _differ(old: list, new: list, common: set = frozenset()) -> bool:
    """The two say something else: at most half of their words are the same."""
    a, b = _said(old) - common, _said(new) - common
    return not a or not b or len(a & b) * 2 <= len(a | b)


def _whole(rows: list) -> bool:
    """The lines close every tag and bracket they open, and no other."""
    text = "\n".join(rows)
    tags = [t.casefold() for t in re.findall(r"<(/?[A-Za-z][\w-]*)(?:\s[^<>]*)?(?<!/)>", text)]
    if any(tags.count(t.lstrip("/")) != tags.count("/" + t.lstrip("/")) for t in tags
           if t.lstrip("/") not in ("br", "hr", "img", "input", "meta", "link", "p", "li")):
        return False
    return all(text.count(a) == text.count(b) for a, b in ("{}", "[]", "()"))


def _indent(line: str) -> int:
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())


class _Part:
    """One written stretch between left-out parts: which lines of the file it stands for (lo to hi), and whether that is
    exact on each side."""

    def __init__(self, new: list, cur: list, at: int, first: bool, last: bool, more: bool = False):
        self.new, self.lo, self.hi, self.sure_lo, self.sure_hi, self.ok = new, 0, len(cur), first, last, True
        self.new_lo = self.new_hi = False                          # lines there that are neither in the file nor like one of it
        self.more = more                                           # its lines are more of the same, never old ones changed
        self.taken: list = []                                      # old lines that a changed one stands for
        rows = [i for i, x in enumerate(new) if x.strip()]
        if not rows:
            self.lo = self.hi = 0 if first else len(cur)
            self.sure_lo = self.sure_hi = first or last
            self.ok = first or last
            return

        def sure(good):
            """The lines that stand once in the file and once here, in the order they have there."""
            count, once = {}, Counter(x.strip() for x in new)
            for i, x in enumerate(cur):
                count.setdefault(x.strip(), []).append(i)
            out, low = [], at - 1
            for i in rows:
                hit = count.get(new[i].strip(), ())
                if len(hit) == 1 and once[new[i].strip()] == 1 and hit[0] > low and good(new[i]):
                    out.append((i, hit[0]))
                    low = hit[0]
            return out
        # "<td>13</td>" and "price: 13," stand there once, and yet are the price of something else that costs 13 too
        pins = sure(_tells) or sure(lambda x: not re.search(r"\w", re.sub(r"<[^>]*>", "", x))) or (
            not (first or last) and sure(bool)) or []
        edge = (rows[0], next((i for i, x in enumerate(cur) if x.strip()), 0)) if first else (
            rows[-1], max((i for i, x in enumerate(cur) if x.strip()), default=0))
        if more and (first or last) and new[edge[0]].strip() == cur[edge[1]].strip():
            pins = [edge]                                           # one line in the middle may be the same by chance: from the edge on
        if not pins and not first and not last:
            self.ok = False
            return
        if not last:
            i, k = pins[-1] if pins else (-1, at - 1)
            self.hi, self.sure_hi, self.new_hi = self._walk(cur, i, k, 1)
        if first and pins and pins[0][0] == rows[0] and any(x.strip() for x in cur[:pins[0][1]]):
            self.lo = pins[0][1]                                    # written from the middle on: what stands above stays
        if not first:
            i, k = pins[0] if pins else (len(new), len(cur))
            self.lo, self.sure_lo, self.new_lo = self._walk(cur, i, k, -1)
        self.ok = self.lo <= self.hi and self.lo >= at

    def _walk(self, cur: list, i: int, k: int, by: int) -> tuple[int, bool, bool]:
        """From a line that is in the file to the end of the stretch: (where the left-out part begins, whether every line
        up to it is one of the file, whether some are new). Changed lines are passed in the file too, all of them or none."""
        def step(rows, x, by=by):
            x += by
            while 0 <= x < len(rows) and not rows[x].strip():
                x += by
            return x if 0 <= x < len(rows) else None
        met = [(i, k)]                                              # the lines that are in both, from behind the sure one on
        a, b = step(self.new, i, -by), step(cur, k, -by)
        while a is not None and b is not None and cur[b].strip() == self.new[a].strip():
            met.insert(0, (a, b))
            a, b = step(self.new, a, -by), step(cur, b, -by)
        if a is b is None and 0 <= k < len(cur):                    # up to the end of both: also there it may go in
            met.insert(0, (len(self.new), len(cur)) if by < 0 else (-1, -1))
        x, n = step(self.new, i), step(cur, k)
        while x is not None and n is not None and cur[n].strip() == self.new[x].strip():
            i, k = x, n
            met.append((i, k))
            x, n = step(self.new, x), step(cur, n)
        if x is None:
            return (k + 1 if by > 0 else k), True, False
        pairs, wrote = [], []
        while x is not None and n is not None and (cur[n].strip() == self.new[x].strip() or _alike(self.new[x], cur[n])):
            pairs.append(n)
            wrote.append(self.new[x])
            x, n = step(self.new, x), step(cur, n)
        both = [(i, k) for i, k in met if 0 <= k < len(cur)]
        if x is not None or self.more or not _changed([(cur[n], w) for n, w in zip(pairs, wrote)]) or any(_another(cur, [k for _, k in both[n:]] + pairs, [self.new[i] for i, _ in both[n:]] + wrote)
                                             for n in range(len(both) + 1)):   # a new line among them: they go in beside the old ones
            return self._beside(cur, met, by), False, True
        self.taken += [cur[y].strip() for y in pairs if cur[y].strip() not in {z.strip() for z in self.new}]
        return (pairs[-1] + 1 if by > 0 else pairs[-1]), False, False

    def _beside(self, cur: list, met: list, by: int) -> int:
        """Where in the file new lines go in. The lines next to them that are in both may be theirs and not the file's: a
        new section ends with "</section>" as the one before it does. So they go in where they are whole, and not into
        the middle of what is indented deeper."""
        for i, k in reversed(met):
            mine = [x for x in (self.new[i + 1:] if by > 0 else self.new[:i]) if x.strip()]
            at = k + 1 if by > 0 else k
            after = next((x for x in cur[at:] if x.strip()), "")
            if mine and _whole(mine) and _indent(after) <= _indent(mine[0]):
                return at
        return met[-1][1] + 1 if by > 0 else met[-1][1]


def _with_comma(old: list, new: list, name: str) -> list:
    """`old` with a comma after its last entry, when entries of the same list follow it now."""
    last, first = next((x.strip() for x in reversed(old) if x.strip()), ""), next((x for x in new if x.strip()), "")
    if not last or not first.strip() or last[-1] in ",;:([{" or re.match(r"\s*[\])}]", first):
        return old
    if name != ".json" and not any(x.strip().endswith(",") and _shape(x) == _shape(last) for x in old):
        return old
    i = max(i for i, x in enumerate(old) if x.strip())
    return [*old[:i], old[i].rstrip() + ",", *old[i + 1:]]


def _filled(new: list, cur: list, gaps: list, ext: str = "", more: bool = False) -> tuple[str, bool, list] | int:
    """(the text with the file's lines at each gap, whether new lines were put in beside them, the old lines that changed
    ones stand for); or the number of a gap whose place is not clear, from 0 on; or one where nothing is missing, from
    -1 down."""
    cuts = [-1, *(i for i, _ in gaps), len(new)]
    parts, at = [], 0
    for n in range(len(cuts) - 1):
        p = _Part(new[cuts[n] + 1:cuts[n + 1]], cur, at, n == 0, n == len(cuts) - 2, more)
        if not p.ok:
            return max(0, n - 1)
        parts.append(p)
        at = p.hi if n < len(cuts) - 2 else at
    out = list(cur[:parts[0].lo]) if any(s == 3 for _, s in gaps) else []
    for n, (i, level) in enumerate(gaps):
        a, b = parts[n], parts[n + 1]
        old = cur[a.hi:b.lo] if b.lo >= a.hi else []
        if b.lo < a.hi or level == 1 and not (a.sure_hi and b.sure_lo and sum(1 for x in old if x.strip()) >= 3):
            return n
        beside = [p.new_hi if p is a else p.new_lo for p in (a, b) if any(x.strip() for x in p.new)]
        if level == 2 and beside and all(beside):                    # new text on every side: a remark in a rewritten one
            return n
        if not any(x.strip() for x in old):
            lost = [x for x in cur if x.strip() and x.strip() not in {y.strip() for y in new}]
            own = [x for m, x in enumerate(new) if m != i and x.strip() and x.strip() not in {y.strip() for y in cur}]
            if level == 3 and not more and lost and own and _differ(lost, own):       # nothing left for it to stand for
                return _filled(new, cur, gaps, ext, True)
            if level < 3:
                return -n - 1
        body = list(a.new)
        while body and not body[-1].strip():
            body.pop()
        if n:
            body = _join(out, body)
        out += body
        if b.lo == len(cur) and any(x.strip() for x in b.new):      # what follows is new and goes under everything
            while old and not old[-1].strip():
                old.pop()
        first = next((x for x in b.new if x.strip()), "")
        if b.new_lo and b.new[0].strip() and _shape(first) == _shape(next((x for x in reversed(old) if x.strip()), "")):
            while not old[-1].strip():                              # the next point of a list stands right under the last one
                old.pop()
        out += _join(out, _with_comma(old, b.new, ext) if b.new_lo and ext not in _PROSE else old)
    tail = parts[-1].new
    if any(x.strip() for x in tail):
        out += _join(out, tail)
    return "\n".join(out), any(p.new_lo or p.new_hi for p in parts), [x for p in parts for x in p.taken]


def _join(out: list, body: list) -> list:
    """`body` without the blank lines at its start that `out` ends with already."""
    body = list(body)
    while out and not out[-1].strip() and body and not body[0].strip():
        body.pop(0)
    return body


def fill(content: str, current: str, name: str = "") -> tuple[str, str]:
    """(the text to write, what to tell the model). `content` as it is and "" when nothing in it was left out."""
    new, cur = content.replace("\r\n", "\n").split("\n"), current.replace("\r\n", "\n").split("\n")
    have, prose = {x.strip() for x in cur}, Path(name).suffix.lower() in _PROSE
    shorter = sum(1 for x in new if x.strip()) < sum(1 for x in cur if x.strip())
    found = [(i, n) for i, n in _lines("\n".join(new), prose) if new[i].strip() not in have]
    gaps = [(i, n) for i, n in found if shorter or n == 3 and not prose]
    unclear = ""
    while gaps:
        got = _filled(new, cur, gaps, Path(name).suffix.lower())
        if isinstance(got, tuple):
            text, put, taken = got
            if text == "\n".join(new):
                return content, ""
            return text, "; the part you left out was kept as it was in the file" + (
                f". Old lines taken as changed by yours: {'; '.join(x[:80] for x in taken[:4])}" if taken else "") + (
                ". New lines of yours were put in beside the old ones there: if they replace old lines, take those out with "
                "edit" if put else "")
        i, _ = gaps.pop(got if got >= 0 else -got - 1)
        unclear = unclear or (new[i].strip()[:80] if got >= 0 else "")
    kept = {x.strip() for x in new}
    gone = [x for x in cur if x.strip() and x.strip() not in kept]
    if not unclear or len(gone) < 3:
        return content, ""
    old = "\n".join(gone)
    return content, (f". The line {unclear!r} was written as it stands. If it stood for text of the old file, that text is "
                     f"gone now: put it back with edit. {len(gone)} lines are no longer in the file:\n"
                     + old[:4000] + ("\n..." if len(old) > 4000 else ""))
