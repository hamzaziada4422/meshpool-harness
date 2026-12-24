"""No line ends inside a range, a unit or a hyphenated word ("Endorse the 2026-" over "28 strategy", "provides 1.4" over
"points").

last_line.settle moves such a break by the inset of the block where that costs nothing. Where it cannot, the space or the
hyphen at the end of that line, and no other on the page, becomes the one that does not break: the words read, print and
edit as before, and the line breaks in front of them in every program. Nothing is joined that would not fit its box, and
where a line may well not end there, not at the price of a line or of one short word alone on the last."""
from __future__ import annotations

from pptx.oxml.ns import qn

from . import last_line as L
from . import unit_words as UW
from . import whitespace as WS

NO_BREAK = {" ": "\u00a0", "-": "\u2011", "\u2010": "\u2011"}
WIDE = 0.75            # of its line: words joined to more than this are left to break
EDGE = (1.04, 1.02, 1.0, 0.98, 0.96, 0.93)           # as last_line.EDGE, a little wider: a join costs nothing when not needed
HERE = (1.0, 1.01)     # of the width as measured: a line that ends there in both does so on the page
EDGE_AR = EDGE + (1.1, 0.88)                         # Arabic is drawn in the reader's own face


def _texts(p) -> list:
    """[(the text element, where it starts in the paragraph)], a hard break counted as one character."""
    out, at = [], 0
    for el in p:
        if el.tag in (qn("a:r"), qn("a:fld")):
            t = el.find(qn("a:t"))
            if t is not None:
                out.append((t, at))
                at += len(t.text or "")
        elif el.tag == qn("a:br"):
            at += 1
    return out


def _said(p) -> str:
    return "".join((el.findtext(qn("a:t")) or "") if el.tag != qn("a:br") else "\v" for el in p
                   if el.tag in (qn("a:r"), qn("a:fld"), qn("a:br")))


def _ends(words: list, room: float) -> list[int]:
    """Where in the paragraph each line but the last ends (the place of the space or hyphen it ends on)."""
    out, wide, gap, last = [], 0.0, 0.0, None
    for w in words:
        if w is None:
            wide, gap, last = 0.0, 0.0, None
            continue
        if last is not None and wide + gap + w[1] > room:
            out.append(last)
            wide, gap = 0.0, 0.0
        wide, gap = wide + gap + w[1], w[2]
        last = w[3] if w[2] else w[3] - 1                    # after a word the space, after "month-" the hyphen itself
    return out


def _join(p, at: int) -> bool:
    for t, a in _texts(p):
        k = at - a
        if 0 <= k < len(t.text or ""):
            c = NO_BREAK.get(t.text[k])
            if c:
                t.text = t.text[:k] + c + t.text[k + 1:]
            return bool(c)
    return False


def _span(words: list, at: int, glue) -> tuple[float, set]:
    """The unbroken stretch around a place, were all its joins held: its width, and every place in it."""
    k = next((i for i, w in enumerate(words) if w and at in (w[3], w[3] - 1)), None)
    if k is None:
        return 0.0, set()
    place = lambda w: w[3] if w[2] else w[3] - 1             # noqa: E731
    a = b = k
    while a and words[a - 1] is not None and place(words[a - 1]) in glue:
        a -= 1
    while b + 1 < len(words) and words[b + 1] is not None and place(words[b]) in glue:
        b += 1
    held = words[a:b + 1]
    return sum(w[1] + (w[2] if i < b - a else 0.0) for i, w in enumerate(held)), {place(w) for w in held[:-1]}


def _whole(words: list) -> list:
    """The words as respace._need counts them: "month-end" in one piece."""
    out: list = []
    for w in words:
        if w is not None and out and out[-1] is not None and not out[-1][2]:
            out[-1] = (out[-1][0] + w[0], out[-1][1] + w[1], *w[2:])
        else:
            out.append(w)
    return out


def _fits(sh, cell, paras: list, room: float, title: bool) -> bool:
    """Do the words, laid out as given, stay inside the box (or the row) of their text?"""
    tf = cell.text_frame if cell is not None else sh.text_frame
    pitch = max((p.line_spacing.pt if hasattr(p.line_spacing, "pt") else 1.2 * max([r.font.size.pt for r in p.runs if r.font.size] or [12.0]))
                for p in tf.paragraphs) / 72
    lines = sum(len(L._lines(w, (room - ind) * 0.97)) for w, ind in paras)
    if cell is None and not title:
        from .respace import _need
        known = sum(len(L._lines(_whole(w), (room - ind) * 0.97)) for w, ind in paras)
        return _need(sh) + max(0, lines - known) * pitch <= sh.height / 914400 + 0.05
    box = cell or tf
    tall = sh.height / 914400 if cell is None else next((WS._emu(r.height) for r in sh.table.rows if any(c._tc is cell._tc for c in r.cells)), 0.0)
    return lines * pitch + WS._emu(box.margin_top) + WS._emu(box.margin_bottom) <= tall + 0.02


def _worse(old: list, new: list, wide: float) -> bool:
    """Would these words, held, take a line more on the page, or end on one short word where they did not? Asked for a break
    that is only nearly there: "Data platform, self-service" measures a hair wider than its line and is drawn on it, so its
    three even lines stay three, no word alone on a fourth.
    Not asked for a title: there the split word is what is seen, and last_line.settle evens the lines out after."""
    alone = lambda n, x: len(n) > 1 and len(" ".join(n[-1][0]).split()) == 1 and n[-1][1] < L.SHORT * wide * x     # noqa: E731
    for x in HERE:
        a, b = L._lines(old, wide * x), L._lines(new, wide * x)
        if len(b) > len(a) or alone(b, x) and not alone(a, x):
            return True
    return False


def settle(slide) -> int:
    """Hold together what a line of the slide may end inside. Returns the number of blocks changed."""
    from .common import ARABIC
    k, faces = 0, L._faces(slide)
    for sh, cell, paras, room, title in list(L.blocks(slide, UW.glued)):
        body = cell._tc.txBody if cell is not None else sh.text_frame._txBody
        base, changed = L._inherited(slide, sh) if title else {}, False
        for j, p in enumerate(body.findall(qn("a:p"))):
            words, ind = paras[j]
            text, wide = _said(p), room - ind
            glue = UW.glued(text)
            if not glue or len(words) < 2:
                continue
            for _try in range(8):                            # a join moves the lines after it: look again
                edges = EDGE_AR if ARABIC.search(text) else EDGE
                here = set.intersection(*(set(_ends(words, wide * x)) for x in HERE)) & set(glue)
                may = {e for x in edges for e in _ends(words, wide * x) if e in glue} - here
                done = False
                for ends, sure in ((here, True), *(({e}, False) for e in sorted(may))):
                    risk: set = set()
                    for e in ends:
                        span, places = _span(words, e, glue)
                        risk |= places if span <= WIDE * wide else {e} if _span(words, e, {e})[0] <= WIDE * wide else set()
                    was = [(t, t.text) for t, _a in _texts(p)]
                    if not risk or not any([_join(p, e) for e in risk]):
                        continue
                    new = (L._words(p, faces, base), ind)
                    now = paras[:j] + [new] + paras[j + 1:]
                    before, after = (sum(len(L._lines(w, (room - i_) * 0.97)) for w, i_ in q) for q in (paras, now))
                    if after > before and not _fits(sh, cell, now, room, title) or not (sure or title) and _worse(words, new[0], wide):
                        for t, old in was:
                            t.text = old
                        continue
                    paras, words, changed, done = now, new[0], True, True
                    break                                    # the places have moved: read the lines again
                if not done:
                    break
        k += changed
    return k
