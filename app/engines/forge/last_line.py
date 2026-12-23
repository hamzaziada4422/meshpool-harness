"""No block of two or more lines ends on one short word ("On-time delivery improved to / 96.1%").

The words are laid out here as the page will show them: every run at its own size, in its own face, over the width its
box leaves. A block that ends on one short word gets a slightly wider inset on its far side, so that every line breaks a
little earlier and the last one takes a second word; where that would cost a line, a slightly narrower inset takes the
word back up. No word is added, dropped or joined and no hard break is written, so
the text stays as easy to edit as before; a block never takes more lines than it had."""
from __future__ import annotations

import copy
import re
from functools import lru_cache

from pptx.oxml.ns import qn

from . import whitespace as WS

SHORT = 0.4            # of the width of its block: a last word wider than this holds its line
TITLE_SHORT = 0.3      # of a title's longest line: a last line under this reads as one that fell off
EDGE = (1.02, 1.0, 0.98, 0.96)       # programs set a line a little wider or narrower than measured: a break holds in all
_HYPHEN = r"(?<=[^\W\d_]{2})-(?=[^\W\d_])"       # "month-end": programs may end a line on it; "2022-2026" stays whole
STEP, MOST = 0.03, 0.42        # inches a try narrows a block by, and the most of its width it may give up
LEAST = 0.1            # inches of inset a filled box keeps when a word needs a little more room
_SKIP = re.compile(r"(?i)^(?:source|foot|firm|slide ?n|slide number|date|ov_tag|ov_sectionno|stamp|ov_stamp|tracker|ov_tracker|logo|confid|"
                   r"role_numeral|ov_role_numeral)")

_STEP = re.compile(r"^(?:Action|Lead)\d+$")              # the name of a next step (render.a_closing, endings.py)


@lru_cache(maxsize=256)
def _file(face: str, bold: bool):
    from .common import font_file
    from .render import METRIC
    return font_file(face, bold, False, METRIC)[0]


def _w(text: str, pt: float, path) -> float:
    from .common import text_width_in
    return text_width_in(text, pt, path)


def _faces(slide) -> dict:
    """{"+mj-lt": the heading face, "+mn-lt": the body face} of the slide's theme."""
    master = slide.slide_layout.slide_master.part
    try:
        blob = next(r.target_part for r in master.rels.values() if r.reltype.endswith("/theme")).blob
    except StopIteration:
        return {}
    out = {}
    for tag, key in ((b"majorFont", "+mj-lt"), (b"minorFont", "+mn-lt")):
        m = re.search(rb"<a:" + tag + rb">.*?<a:latin[^>]*typeface=\"([^\"]*)\"", blob, re.S)
        out[key] = m.group(1).decode("utf-8", "ignore") if m and m.group(1) else "Arial"
    return out


def _inherited(slide, sh) -> dict:
    """Size, weight, face and insets a title takes from its layout and master."""
    got: dict = {}
    nodes = [sh._element]
    for up in (slide.slide_layout, slide.slide_layout.slide_master):
        nodes += [p._element for p in up.placeholders if p.placeholder_format.type in (1, 3)]
    for n in nodes:
        for k in ("lIns", "rIns"):
            if n.find(f".//{qn('a:bodyPr')}") is not None and n.find(f".//{qn('a:bodyPr')}").get(k) is not None:
                got.setdefault(k, int(n.find(f".//{qn('a:bodyPr')}").get(k)) / 914400)
    nodes = [n.find(f".//{qn('a:lstStyle')}/{qn('a:lvl1pPr')}/{qn('a:defRPr')}") for n in nodes]
    nodes.append(slide.slide_layout.slide_master._element.find(f".//{qn('p:titleStyle')}/{qn('a:lvl1pPr')}/{qn('a:defRPr')}"))
    for n in (x for x in nodes if x is not None):
        lat = n.find(qn("a:latin"))
        for k, v in (("sz", n.get("sz")), ("b", n.get("b")), ("face", lat.get("typeface") if lat is not None else None)):
            if v is not None:
                got.setdefault(k, v)
        if n.getparent().get("algn"):
            got.setdefault("algn", n.getparent().get("algn"))
    return got


def _words(p, faces: dict, base: dict) -> list:
    """The paragraph as [(word, its width, the width of a space after it)], None where a hard break stands."""
    out, open_ = [], False                                 # open_: the word before runs on in the next run
    for el in p:
        if el.tag == qn("a:br"):
            out.append(None)
            open_ = False
        if el.tag not in (qn("a:r"), qn("a:fld")):
            continue
        rp, text = el.find(qn("a:rPr")), el.findtext(qn("a:t")) or ""
        lat = rp.find(qn("a:latin")) if rp is not None else None
        face = (lat.get("typeface") if lat is not None else None) or base.get("face") or "+mn-lt"
        bold = ((rp.get("b") if rp is not None else None) or base.get("b") or "0") in ("1", "true")
        pt = int((rp.get("sz") if rp is not None else None) or base.get("sz") or 1400) / 100
        path = _file(faces.get(face, face), bold)
        space = _w("a a", pt, path) - _w("aa", pt, path)
        for piece in re.findall(rf"\S+?{_HYPHEN}|\S+|[^\S\u00a0]+", text):
            if piece.isspace():
                open_ = False
                if out and out[-1]:                          # "mid- and long-term": a space follows this hyphen
                    out[-1] = (out[-1][0], out[-1][1], space)
            elif open_ and out and out[-1]:
                w = out[-1]
                out[-1] = (w[0] + piece, w[1] + _w(piece, pt, path), space)
            else:
                out.append((piece, _w(piece, pt, path), space))
                open_ = True
            if re.search(r"[^\W\d_]{2}-$", piece):     # a line may end on this hyphen
                w = out[-1]
                out[-1] = (w[0], w[1], 0.0)
                open_ = False
    return out


def _lines(words: list, room: float) -> list[tuple[list, float]]:
    """[(the words of a line, its width)] as they wrap in room."""
    out, cur, wide, gap = [], [], 0.0, 0.0
    for w in words:
        if w is None:
            out.append((cur, wide))
            cur, wide = [], 0.0
        elif cur and wide + gap + w[1] > room:
            out.append((cur, wide))
            cur, wide, gap = [w[0]], w[1], w[2]
        else:
            whole = cur and not gap                          # the second half of "month-end" on the line of the first
            wide, gap = wide + (gap if cur else 0.0) + w[1], w[2]
            if whole:
                cur[-1] += w[0]
            else:
                cur.append(w[0])
    return out + [(cur, wide)]


def _left_over(lines, room: float, title: bool) -> bool:
    if len(lines) < 2 or not lines[-1][0]:
        return False
    last, wide = lines[-1]
    if any(t and (t[-1] == "·" or re.search(r"[^\W\d_]{2}-$", t[-1])) for t, _w2 in lines[:-1]):       # "Set the walk-" over "away terms"
        return True
    if title and wide < TITLE_SHORT * max(w for _t, w in lines) and sum(len(t) for t, _w2 in lines) >= 4:
        return True
    return len(last) == 1 and wide < SHORT * room and len(lines[-2][0]) > 1


def _indent(p) -> float:
    pr = p.find(qn("a:pPr"))
    return (int(pr.get("marL") or 0) / 914400) if pr is not None else 0.0


def blocks(slide):
    """(shape, table cell or None, paragraphs as words with their indents, room in inches, is a title) of each text."""
    faces = _faces(slide)
    for sh in WS._flatten(slide.shapes):
        if _SKIP.match(sh.name or ""):
            continue
        if getattr(sh, "has_table", False) and sh.has_table:
            wide = [WS._emu(c.width) for c in sh.table.columns]
            for row in sh.table.rows:
                for j, c in enumerate(row.cells):
                    if not c.is_spanned and c.text_frame.text.strip():
                        room = sum(wide[j:j + (c.span_width if c.is_merge_origin else 1)]) - WS._emu(c.margin_left) - WS._emu(c.margin_right)
                        yield sh, c, [(_words(p, faces, {}), _indent(p)) for p in c._tc.txBody.findall(qn("a:p"))], room, False
            continue
        if not sh.has_text_frame or not sh.text_frame.text.strip() or sh.text_frame.word_wrap is False:
            continue
        title = sh.is_placeholder and sh.placeholder_format.type in (1, 3)
        if sh.is_placeholder and not title:
            continue
        wide = sh.width
        if wide is None:
            continue
        tf = sh.text_frame
        base = _inherited(slide, sh) if title else {}
        oval = sh._element.find(f".//{qn('a:prstGeom')}[@prst='ellipse']") is not None      # its words keep to a square inside
        room = WS._emu(wide) * (0.707 if oval else 1.0) - base.get("lIns", WS._emu(tf.margin_left)) - base.get("rIns", WS._emu(tf.margin_right))
        if room > 0.3 and not int(getattr(sh, "rotation", 0) or 0):
            yield sh, None, [(_words(p, faces, base), _indent(p)) for p in tf._txBody.findall(qn("a:p"))], room, title


def left_over(slide) -> list[tuple]:
    """(shape, the word or words left alone) for every block that ends a paragraph on one short word."""
    out = []
    for sh, _c, paras, room, title in blocks(slide):
        if not _state(paras, room, title)[0] or _give_in(sh, _c, paras, room, title) is None:
            continue
        for words, ind in paras:
            at = [_lines(words, (room - ind) * e) for e in EDGE]
            last = next((x[-1][0] for x in at if _left_over(x, room - ind, title)), None)
            if last:
                out.append((sh, " ".join(last)))
    return out


def _state(paras, room: float, title: bool) -> tuple[int, list]:
    """How many paragraphs end on a short word at one of EDGE, and the lines of each paragraph."""
    laid = [[_lines(words, (room - ind) * e) for e in EDGE] for words, ind in paras]
    return sum(any(_left_over(x, room - ind, title) for x in at) for at, (_w2, ind) in zip(laid, paras)), [max(map(len, at)) for at in laid]


def _side(sh, cell, base) -> float:
    """Where the lines of a block start: 0 on the left, 1 on the right, a half in the middle."""
    body = cell._tc.txBody if cell is not None else sh.text_frame._txBody
    ppr = next((p.find(qn("a:pPr")) for p in body.findall(qn("a:p")) if p.find(qn("a:pPr")) is not None), None)
    algn, rtl = (ppr.get("algn"), ppr.get("rtl") == "1") if ppr is not None else (None, False)
    algn = algn or base.get("algn")
    return 0.5 if algn == "ctr" else 1.0 if algn == "r" or rtl else 0.0


def _spare(sh, cell) -> float:
    """What a block may grow by into its own far inset, which keeps LEAST inches."""
    if cell is not None or sh.is_placeholder:
        return 0.0
    near = _side(sh, None, {})
    left, right = WS._emu(sh.text_frame.margin_left) - LEAST, WS._emu(sh.text_frame.margin_right) - LEAST
    return max(0.0, right if near == 0 else left if near == 1 else 2 * min(left, right))


def _give(paras, room: float, title: bool, more: float = 0.0) -> float | None:
    """The least a block is narrowed by so that fewer of its paragraphs end on one short word, on no more lines; below
    zero when only a little more room, at most `more`, brings the word back up."""
    bad, tall = _state(paras, room, title)
    best, give = (bad, 0.0), STEP
    while bad and give <= MOST * room:
        n, now = _state(paras, room - give, title)
        if n < best[0] and all(a <= b for a, b in zip(now, tall)):
            best = (n, give)
            if not n:
                break
        give += STEP
    give = -STEP
    while best[0] and -give <= more:
        n, _now = _state(paras, room - give, title)
        if n < best[0]:
            best = (n, give)
        give -= STEP
    return best[1] or None


def _give_in(sh, cell, paras, room: float, title: bool) -> float | None:
    """_give, less what the box cannot hold. A text that only MAY end on one word (its lines a little wider than measured)
    has that word's line counted in; breaking earlier then takes the line for certain, and in a box as tall as its words
    it ran out below (the first of three takeaways under a row of charts)."""
    give = _give(paras, room, title, _spare(sh, cell))
    if give is None or give < 0 or cell is not None or title:
        return give
    more = sum(len(_lines(w, room - give - ind)) - len(_lines(w, room - ind)) for w, ind in paras)
    if more > 0:
        from .respace import _need
        pitch = max((p.line_spacing.pt if hasattr(p.line_spacing, "pt") else 1.2 * max([r.font.size.pt for r in p.runs if r.font.size] or [12.0]))
                    for p in sh.text_frame.paragraphs) / 72
        if _need(sh) + more * pitch > sh.height / 914400 + 0.05:
            return None
    return give


def settle(slide) -> int:
    """Break the lines of every such block a little earlier. Returns the number of blocks changed."""
    from pptx.util import Emu
    k, done = 0, set()
    for sh, cell, paras, room, title in list(blocks(slide)):
        give = _give_in(sh, cell, paras, room, title)
        if give is None:
            continue
        host = cell or sh.text_frame
        base = _inherited(slide, sh) if title else {}
        near = _side(sh, cell, base)
        if near:
            host.margin_left = Emu(int((base.get("lIns", WS._emu(host.margin_left)) + near * give) * 914400))
        if near < 1:
            host.margin_right = Emu(int((base.get("rIns", WS._emu(host.margin_right)) + (1 - near) * give) * 914400))
        k += 1
        done.add(id(sh._element))
    return k + len(_whole_steps(slide) - done)


def _whole_steps(slide) -> set:
    """The name of a next step breaks between its words: "2026-28" and "co-manufacturer" stood on two lines of a closing page, because
    the programs may end a line on any hyphen. Its box gives up a little of its width."""
    from pptx.util import Emu

    from .wordwrap import cuts, fit_words
    out, faces = set(), None
    for sh in slide.shapes:
        if not _STEP.match(sh.name or "") or not sh.has_text_frame or not sh.text_frame.paragraphs[0].runs:
            continue
        p = sh.text_frame.paragraphs[0]
        said, pt = "".join(r.text for r in p.runs), max([r.font.size.pt for r in p.runs if r.font.size] or [0])
        if not pt or p._p.find(qn("a:br")) is not None or not re.search(r"\w[-\u2010\u2013]\w", said):
            continue
        faces = faces or _faces(slide)
        lat = p.runs[0]._r.find(f"{qn('a:rPr')}/{qn('a:latin')}")
        face = lat.get("typeface") if lat is not None else "+mn-lt"
        path = _file(faces.get(face, face), bool(p.runs[0].font.bold))
        tf = sh.text_frame
        room = WS._emu(sh.width) - WS._emu(tf.margin_left) - WS._emu(tf.margin_right)
        if not cuts(said, room, path, pt):
            continue
        side = "margin_left" if _side(sh, None, {}) == 1 else "margin_right"
        room += WS._emu(getattr(tf, side))                 # what an earlier try took is given back
        f = fit_words(said, room, path, (pt,), 4, fair=1.9)
        setattr(tf, side, Emu(int(max(0.0, room - f.width) * 914400)))
        if f.said and len(p.runs) == 1:                    # no width does it: the line ends here on purpose
            r = p.runs[0]._r
            for line in reversed(f.said[1:]):
                more = copy.deepcopy(r)
                more.find(qn("a:t")).text = line
                r.addnext(more)
                r.addnext(r.makeelement(qn("a:br"), {}))
            r.find(qn("a:t")).text = f.said[0]
        out.add(id(sh._element))
    return out
