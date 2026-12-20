"""The last step of a deck build: what the checks still fail after the writer's rewrites is fixed in the file itself.

Three decks asked for in the app went back to the writer up to four times and still shipped with titles over the
limit, 96 words where 45 fit, text overflowing its box, 10pt text where 12pt is the floor and boxes that overlap.
A writer model does not cut to a number reliably. This does, mechanically, on the drawn .pptx:

- a long title is cut at a sentence or clause break that fits (the full title goes to the speaker notes);
- extra bullets and extra body words are cut: each paragraph to its first sentence, then each to its leading clauses,
  then the last paragraphs, and what is cut goes to the speaker notes, so nothing the writer said is lost;
- text that overflows its box, grows off the slide or was shrunk below the floor is set at full size and cut to fit;
- two boxes that overlap: the first is made to end before the second starts and its text is cut to the new size;
- text the rendered page shows colliding: the longer of the two is cut by a third.

Numbers are never split, a cut never ends on "and", "of" or "the", and a box always keeps at least one paragraph.

Since 0.0.33 a body text is never cut inside a sentence and never taken off the slide (the water cycle deck shipped
"The same water has cycled for billions", an agenda with two blank rows and an issue tree with no labels: unfinished
thoughts, not slides). Only whole sentences and whole points go to the notes; overflow and overlap are settled by
layout (settle.py: moved, sized, scaled), not by cutting. MH_FIT_CUT=1 brings the old cutting back.
"""
from __future__ import annotations

import re

from pptx import Presentation
from pptx.util import Emu, Pt

from .measure_pptx import _walk, measure

import os as _os


def _cuts() -> bool:
    """The old behaviour (cut inside a sentence, take a box off the slide): only with MH_FIT_CUT=1."""
    return _os.environ.get("MH_FIT_CUT", "0") == "1"

EMU_IN = 914400
FIXABLE = {("P11", "title_words"), ("P11", "title_lines"), ("P10", "body_words"), ("P10", "bullets"),
           ("P5", "text_overflow"), ("P5", "font_below_minimum"), ("P5", "autogrow_off_slide"), ("P8", "overlap"),
           ("P1", "render_collision")}
_TAIL = set(("and or of to the a an in on for with by at from as while because but that which than into over under "
             "per vs versus its their our this these those is are was were be will so if when where").split())
_CLAUSE = re.compile(r"(?<=[,;:])\s+|\s+(?=(?:while|whereas|because|but|which|although|though|despite|"
                     r"unless|whereby)\s)|\s+(?=[-\u2013]\s)", re.I)   # never at "and", "as", "before": half a clause
NOTE_HEAD = "Cut from the slide to fit:"
MIN_WORDS = 3          # a box is never left with fewer words: it goes, its text to the notes ("The" on a card, live)
TITLE_MIN = 6          # a title is never cut below this; a longer one that still does not fit is reported


def fixable(res: dict, skip=None) -> list[dict]:
    """The failures this step can fix, on slides it may change (skip(i) True leaves 0-based slide i alone)."""
    out = []
    for f in res.get("failures") or []:
        if f.get("status") != "fail" or (f.get("rule"), f.get("check")) not in FIXABLE:
            continue
        n = f.get("slide")
        if not str(n or "").isdigit() or int(n) < 1:
            continue
        if skip is not None and skip(int(n) - 1):
            continue
        out.append(f)
    return out


def shorten(text: str, n: int, floor: int | None = None) -> str:
    """At most n words, ending at a sentence, then a clause, break where one keeps at least half; a hard cut drops
    trailing joining words and punctuation."""
    words = text.split()
    if len(words) <= n:
        return text
    if n <= 0:
        return ""
    floor = max(3, n // 2) if floor is None else floor

    def fill(parts, sep=" "):
        got = ""
        for p in parts:
            cand = (got + sep + p).strip() if got else p.strip()
            if len(cand.split()) > n:
                break
            got = cand
        return got
    def ok(g):                                    # a comma inside a noun phrase ("and a mature, defended
        if not g or len(g.split()) < floor:      # category") is no break (0.0.37)
            return False
        rest = text.strip()[len(g):].split() if text.strip().startswith(g) else []
        return not (_open_phrase(g) and rest and rest[0].lower().strip(",;:'\"") not in _STARTS)
    got = fill(re.split(r"(?<=[.!?])\s+", text.strip()))
    if not ok(got):
        got = fill(_CLAUSE.split(text.strip()))
    if not ok(got):                                             # a weaker break: before "and", "as", "with"
        got = fill(re.split(r"\s+(?=(?:and|as|with|after|before|so|since|while|because|but|whereas)\s)", text.strip(), flags=re.I))
    if not ok(got):
        got = " ".join(words[:n])
    ws = got.split()
    while len(ws) > 1 and ws[-1].lower().strip(",;:-") in _TAIL:
        ws.pop()
    out = " ".join(ws).rstrip(",;:- ")
    return _whole_or(out, text, floor)


_DETS = set("a an the its their our his her my your this that these those each every no some any more most less"
            " many few several".split())


_STARTS = _DETS | _TAIL | set("while whereas because but which although though despite unless we it they he she i "
                               "there who whose".split())


def _open_phrase(t: str) -> bool:
    """A cut that ends one word after an article or determiner ("... and a mature"): the noun is missing."""
    ws = re.sub(r"[*_]", "", str(t or "")).split()
    return len(ws) >= 3 and ws[-2].lower().strip("'\"(") in _DETS and not re.search(r"[.!?)%]$", ws[-1])


def _whole_or(out: str, text: str, floor: int) -> str:
    """A cut that stops before its sentence is finished ("Next year's plan keeps") is not left: the stranded words go,
    and when that leaves too little the text stays whole (the box then scales it)."""
    from . import cutoff as CO
    if out != text and CO.dangling(out, as_cut=True):
        out2 = CO.strip_dangling(out)
        return out2 if len(out2.split()) >= floor and not CO.dangling(out2, as_cut=True) else text
    return out


def _by_name(slide, name):
    return next((sh for sh, _d, _b in _walk(slide.shapes) if sh.name == name), None)


def _paras(sh):
    return [p for p in sh.text_frame.paragraphs if p.text.strip()] if getattr(sh, "has_text_frame", False) else []


def _set(p, text: str) -> None:
    """The paragraph's text. A cut is a prefix of what was there, so the runs are trimmed from the end and a bold
    lead-in keeps its bold; any other text goes into the first run's formatting."""
    runs = p.runs
    if not runs:
        p.add_run().text = text
        return
    if text and "".join(r.text for r in runs).startswith(text):
        left = len(text)
        for r in runs:
            if left <= 0:
                r._r.getparent().remove(r._r)
                continue
            n = len(r.text)
            if n > left:
                r.text = r.text[:left].rstrip()
            left -= min(n, left)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def _drop(p) -> None:
    p._p.getparent().remove(p._p)


def _note(slide, cut: list[str]) -> None:
    cut = [c.strip() for c in cut if c and c.strip()]
    if not cut:
        return
    tf = slide.notes_slide.notes_text_frame
    para = tf.add_paragraph() if tf.text.strip() else tf.paragraphs[0]
    para.text = NOTE_HEAD + " " + " ".join(c if c.endswith((".", "!", "?")) else c + "." for c in cut)


_MARKER = re.compile(r"^\s*(?:\d{1,2}[.)]?|[A-Z][.)]|[•·▪◦–-])\s*$")


def _cut_text(sh, keep: int, cut: list) -> bool:
    """Cut a box's text to `keep` words. In order: each paragraph to its first sentence; each trimmed at a clause break
    to no less than 60% of itself; then the last paragraphs go whole (a list of full points reads better than nine
    fragments); a single paragraph left over is cut at a sentence or clause break. At least one paragraph stays."""
    ps = _paras(sh)
    total = sum(len(p.text.split()) for p in ps)
    if total <= keep or not ps:
        return False
    if keep < MIN_WORDS:
        return _remove(sh, cut) if _cuts() else False
    for p in sorted(ps, key=lambda p: -len(p.text.split())):        # first sentence of each, longest first
        if total <= keep:
            break
        t = p.text.strip()
        first = re.split(r"(?<=[.!?])\s+", t)[0]
        if first != t and len(first.split()) >= 4:
            cut.append(t[len(first):].strip())
            total -= len(t.split()) - len(first.split())
            _set(p, first)
    for p in sorted(ps, key=lambda p: -len(p.text.split())):        # a light trim at a clause break
        if total <= keep:
            break
        t = p.text.strip()
        w = len(t.split())
        if w < 10 or not _cuts():
            continue
        s_ = _clause_cut(t, max(6, int(w * 0.6)), max(6, w - (total - keep)))
        if s_ and s_ != t:
            cut.append(t)
            total -= w - len(s_.split())
            _set(p, s_)
    ps = _paras(sh)
    # 0.0.46: a numbered item's "01" is a marker, not a point: it is never cut and never the one paragraph that stays
    # (a live run cut four insight columns down to 01, 02, 04 alone)
    real = [k for k in range(len(ps)) if not _MARKER.match(ps[k].text)]
    while total > keep and len(real) > 1:                          # the last points go whole
        # a line without a figure goes before one with a figure (a live run cut "€40bn" off a sizing row and kept
        # its label: the slide sized nothing)
        # the first paragraph is the box's head and stays; under a "01" marker the item's plain lead may go before
        # the line that carries its figure
        cand = (real if real and real[0] > 0 else real[1:])[::-1]
        plain = [k for k in cand if not re.search(r"\d", ps[k].text)]
        k = plain[0] if plain else cand[0]
        real.remove(k)
        p = ps[k]
        cut.append(p.text)
        total -= len(p.text.split())
        _drop(p)
    ps = [q for q in _paras(sh) if not _MARKER.match(q.text)]
    if total > keep and ps and _cuts():                            # what is left is one paragraph
        t = ps[0].text
        s_ = shorten(t, keep)
        if s_ and s_ != t:
            cut.append(t)
            _set(ps[0], s_)
    if _words(sh) < MIN_WORDS and _cuts():                         # a stub is worse than no box
        return _remove(sh, cut)
    return True


def _remove(sh, cut: list) -> str:
    """The box goes (a placeholder is emptied instead) and its text to the notes. Returns "removed"."""
    cut.extend(p.text for p in _paras(sh))
    if getattr(sh, "is_placeholder", False):
        ps = _paras(sh)
        _set(ps[0], "")
        for p in ps[1:]:
            _drop(p)
    else:
        sh._element.getparent().remove(sh._element)
    return "removed"


def _clause_cut(text: str, floor: int, want: int) -> str:
    """The text ended at the clause break nearest to `want` words but not under `floor`; unchanged if none."""
    parts = _CLAUSE.split(text.strip())
    best, got = "", ""
    for part in parts:
        got = (got + " " + part).strip() if got else part.strip()
        n = len(got.split())
        if n > max(want, floor) and best:
            break
        if floor <= n <= max(want, floor):
            best = got
    if not best:
        return text
    ws = best.split()
    while len(ws) > 1 and ws[-1].lower().strip(",;:-") in _TAIL:
        ws.pop()
    return _whole_or(" ".join(ws).rstrip(",;:- "), text, floor)


def _full_size(sh, floor: float, m: dict) -> float:
    """Text shrunk below the floor (by autofit or by its size) set back to the floor, using the sizes the measurement
    resolved through the layout. Returns the area ratio the text must shrink by to fit at full size."""
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    scale = float(m.get("font_scale") or 1.0)
    sizes = [float(q.get("size") or 18.0) * scale for q in m.get("paras") or []]
    small = [x for x in sizes if x < floor - 0.01]
    ratio = min(small) / floor if small else 1.0
    body = sh.text_frame._txBody.find(A + "bodyPr")
    na = body.find(A + "normAutofit") if body is not None else None
    if na is not None:
        for k in ("fontScale", "lnSpcReduction"):
            na.attrib.pop(k, None)
    for i, p in enumerate(_paras(sh)):          # the shrink is off: each paragraph is at its own size, the floor at least
        if i < len(sizes) and sizes[i] / scale < floor - 0.01:
            for r in p.runs:
                r.font.size = Pt(floor)
    return ratio * ratio


def _words(sh) -> int:
    return sum(len(p.text.split()) for p in _paras(sh))


def apply(path: str, todo: list[dict], rules: dict | None = None) -> list[str]:
    """Fix the given failures in the file and save it. Each box gets one target per call (the tightest of what its
    checks ask), so three checks on one title cut it once. Returns what was done, one line each (empty: nothing)."""
    if not todo:
        return []
    from .common import load_rules
    R = (rules or load_rules())["pptx"]
    measured = measure(str(path), rules)
    prs = Presentation(path)
    slides = list(prs.slides)
    done: list[str] = []
    by_slide: dict[int, list[dict]] = {}
    for f in todo:
        by_slide.setdefault(int(f["slide"]), []).append(f)
    m_slides = {s_.get("n", i + 1): s_ for i, s_ in enumerate(measured.get("slides") or [])}
    for n, fs in sorted(by_slide.items()):
        if n > len(slides):
            continue
        slide, cut = slides[n - 1], []
        rec = m_slides.get(n) or {}
        mshapes = {s_["name"]: s_ for s_ in rec.get("shapes") or []}
        tname = next((s_["name"] for s_ in rec.get("shapes") or [] if s_.get("role") in ("title", "title_inferred")), None)
        title = _by_name(slide, tname) if tname else None
        body = [sh for sh in _textboxes(slide) if (mshapes.get(sh.name) or {}).get("role") == "body"]
        try:
            if title is not None and _paras(title):
                line = _fit_title(title, [f for f in fs if f["check"] in ("title_words", "title_lines")
                                          or f.get("shape") == title.name], mshapes.get(title.name) or {}, R, cut)
                if line:
                    done.append(f"slide {n}: {line}")
            keep: dict[str, int] = {}                                   # per box: the tightest word target
            for f in fs:
                sh = _by_name(slide, f.get("shape") or "") if f.get("shape") and " x " not in f["shape"] else None
                if sh is None or (title is not None and sh.name == title.name) or not _paras(sh):
                    continue
                w = _words(sh)
                if f["check"] == "text_overflow" and f.get("limit"):
                    keep[sh.name] = min(keep.get(sh.name, w), int(int(f["limit"]) * 0.9))
                elif f["check"] == "autogrow_off_slide":
                    keep[sh.name] = min(keep.get(sh.name, w), int(w * 0.7))
                elif f["check"] == "font_below_minimum" and f.get("limit"):
                    ratio = _full_size(sh, float(f["limit"]), mshapes.get(sh.name) or {})
                    if ratio < 1.0:
                        keep[sh.name] = min(keep.get(sh.name, w), max(3, int(w * ratio * 0.95)))
                    done.append(f"slide {n}, {sh.name}: text set at {float(f['limit']):g}pt")
            bl = next((f for f in fs if f["check"] == "bullets" and f.get("limit")), None)
            if bl:                                                      # extra points go whole, from the end
                pts = []
                for sh in body:
                    flags = [q.get("bullet") for q in (mshapes.get(sh.name) or {}).get("paras") or []]
                    pts += [(sh, p) for i, p in enumerate(_paras(sh)) if i < len(flags) and flags[i]]
                extra = len(pts) - int(bl["limit"])
                for sh, p in reversed(pts):
                    if extra <= 0:
                        break
                    if len(_paras(sh)) > 1:
                        cut.append(p.text)
                        _drop(p)
                        extra -= 1
                done.append(f"slide {n}: points cut to {bl['limit']}")
            bw = next((f for f in fs if f["check"] == "body_words" and f.get("limit")), None)
            if bw:                                                      # the slide's words, spread over its boxes
                have = {sh.name: min(_words(sh), keep.get(sh.name, 10 ** 6)) for sh in body}
                target = int(int(bw["limit"]) * 0.9)
                if sum(have.values()) > target and _cap_for(list(have.values()), target) < 6:
                    # many small boxes (an agenda's details, a grid's captions): three-word fragments read worse than
                    # none, so the smallest print goes whole, one size at a time, the names and headings stay
                    size = {sh.name: max([q.get("size") or 18.0 for q in (mshapes.get(sh.name) or {}).get("paras") or []]
                                         or [18.0]) for sh in body}
                    for sz in sorted(set(size.values()))[:-1]:
                        if sum(have.values()) <= target:
                            break
                        for name in [x for x in have if size[x] == sz and have[x] > 3]:   # numerals stay
                            keep[name], have[name] = 0, 0
                if sum(have.values()) > target:                         # the biggest boxes give first: one cap for
                    cap = _cap_for(list(have.values()), target)         # all, so a short label is left whole
                    for name, w in have.items():
                        if w > cap:
                            keep[name] = min(keep.get(name, w), max(3, cap))
            for name, k in keep.items():
                sh = _by_name(slide, name)
                w = _words(sh) if sh is not None else 0
                if sh is not None and k == 0 and w and not _cuts():
                    continue                                    # never a box taken off: the layout pass makes room
                if sh is not None and k == 0 and w:
                    _remove(sh, cut)
                    done.append(f"slide {n}, {name}: small print taken off the slide ({w} words)")
                elif sh is not None and w > k:
                    got = _cut_text(sh, k, cut)
                    if got == "removed":
                        done.append(f"slide {n}, {name}: taken off the slide, too little room for its text ({w} words)")
                    elif got:
                        done.append(f"slide {n}, {name}: text cut from {w} to {_words(sh)} words to fit")
            for f in fs:
                if not _cuts() and f["check"] in ("overlap", "render_collision"):
                    continue                                    # settled by layout (settle.py), never by cutting
                if f["check"] == "overlap":
                    names = (f.get("shape") or "").split(" x ", 1)
                    a_, b_ = (_by_name(slide, x) for x in names) if len(names) == 2 else (None, None)
                    if a_ is not None and b_ is not None:
                        moved = _separate(a_, b_, cut)
                        if moved is not None:
                            done.append(f"slide {n}: {moved.name} made to end before the box next to it")
                elif f["check"] == "render_collision":
                    for x, y in re.findall(r"'([^']{3,})' x (?:table )?'([^']{3,})'", f.get("message") or ""):
                        hits = [sh for sh in (_holding(slide, x), _holding(slide, y))
                                if sh is not None and (title is None or sh.name != title.name)]
                        if hits:
                            sh = max(hits, key=_words)
                            w = _words(sh)
                            got = _cut_text(sh, max(MIN_WORDS, int(w * 0.67)), cut) if w > MIN_WORDS else False
                            if got:
                                done.append(f"slide {n}, {sh.name}: " + ("taken off the slide" if got == "removed"
                                            else f"text cut from {w} to {_words(sh)} words") + " (it ran into other text)")
        except Exception as e:  # noqa: BLE001 - a slide that cannot be fitted is left as checked
            done.append(f"slide {n}: not fitted ({type(e).__name__})")
        _note(slide, cut)
    if done:
        prs.save(path)
    return done


def _clean_cut(full: str, part: str) -> bool:
    """The cut ends where the sentence or a clause ends, not mid-phrase ("The plan is EGP 1.5bn, close")."""
    if not full.startswith(part):
        return False
    rest = full[len(part):].lstrip()
    return not rest or rest[0] in ",;:.\u2013-" or bool(re.match(
        r"(?:and|but|while|whereas|because|which|as|with|after|before|so|since|although|though)\b", rest, re.I))


def _cap_for(sizes: list[int], target: int) -> int:
    """The largest cap c with sum(min(x, c)) <= target."""
    lo, hi = 0, max(sizes or [0])
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if sum(min(x, mid) for x in sizes) <= target:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _textboxes(slide):
    return [sh for sh, _d, _b in _walk(slide.shapes) if _paras(sh)]


def _fit_title(title, fs: list[dict], m: dict, R: dict, cut: list) -> str:
    """A title over its word or line limit, or overflowing its box: first set smaller, down to the title floor, then
    cut at a sentence or clause break that keeps a verb. The full title goes to the notes."""
    if not fs:
        return ""
    from .validate_pptx import _has_verb
    T, floor = R["titles"], float(R["text_fit"]["min_title_pt"])
    t = " ".join(p.text.strip() for p in _paras(title))
    w = len(t.split())
    target, need = w, 1.0                            # need: the share of today's area the text must fit in
    for f in fs:
        lim, meas = f.get("limit"), f.get("measured")
        if f["check"] == "title_words" and lim:
            target = min(target, int(lim))
        elif f["check"] == "title_lines" and lim and meas:
            need = min(need, float(lim) / float(meas))
        elif f["check"] in ("text_overflow",) and lim and meas:
            need = min(need, float(lim) / float(meas))
        elif f["check"] == "autogrow_off_slide":
            need = min(need, 0.7)
    out = []
    if need < 1.0:
        scale = float(m.get("font_scale") or 1.0)
        size = max([float(q.get("size") or 18.0) for q in m.get("paras") or []] or [18.0]) * scale
        new = max(floor, round(size * need ** 0.5 * 0.96))
        if new < size - 0.4:
            for p in _paras(title):
                for r in p.runs:
                    r.font.size = Pt(new)
            out.append(f"title set at {new:g}pt")
        left = need / ((new / size) ** 2)
        if left < 1.0:
            target = min(target, max(TITLE_MIN, int(w * left * 0.95)))   # never a stub of a title
    if target < w:
        s_ = shorten(t, target, floor=min(TITLE_MIN, target))   # a whole clause with its verb, never a stub
        if T.get("require_verb") and not _has_verb(s_):   # a cut that loses the verb: the first clause that has one
            for k in range(target + 1, w):
                c = shorten(t, k)
                if _has_verb(c):
                    s_ = c
                    break
        if s_ and s_ != t and _clean_cut(t, s_) and len(s_.split()) >= min(TITLE_MIN, target):
            ps = _paras(title)
            _set(ps[0], s_)
            for p in ps[1:]:
                _drop(p)
            if not any(c.startswith("Full title:") for c in cut):
                cut.append(f"Full title: {t}")
            out.append(f"title cut from {w} to {len(s_.split())} words")
    return ", ".join(out)


def _holding(slide, snippet: str):
    """The text box whose text holds the rendered snippet (the first 20 characters of a line on the page)."""
    s = " ".join(snippet.split()).lower()
    hits = [sh for sh, _d, _b in _walk(slide.shapes) if _paras(sh)
            and s in " ".join(" ".join(p.text for p in _paras(sh)).split()).lower()]
    return max(hits, key=_words) if hits else None


def _separate(a, b, cut: list):
    """Two top-level boxes that overlap: the upper (or left) one is made to end before the other, its text cut to the
    smaller box. A box drawn inside another, or two that cannot be pulled apart by shrinking one, are left alone.
    Returns the box that moved, or None."""
    gap, E = int(0.06 * EMU_IN), int(0.01 * EMU_IN)
    if None in (a.left, a.top, a.width, a.height, b.left, b.top, b.width, b.height):
        return None

    def inside(p, q):
        return p.left >= q.left - E and p.top >= q.top - E and p.left + p.width <= q.left + q.width + E \
            and p.top + p.height <= q.top + q.height + E
    if inside(a, b) or inside(b, a):
        return None
    ox = min(a.left + a.width, b.left + b.width) - max(a.left, b.left)
    oy = min(a.top + a.height, b.top + b.height) - max(a.top, b.top)
    if oy <= ox:                                   # they meet top to bottom: the upper one ends above the lower
        up, low = (a, b) if a.top <= b.top else (b, a)
        if not _paras(up) and _paras(low):
            return None                            # a picture or band over text: not a text cut
        new = low.top - gap - up.top
        if new < int(0.3 * EMU_IN):
            return None
        ratio, up.height = new / up.height, Emu(new)
        box = up
    else:                                          # side by side: the left one ends before the right
        lt, rt = (a, b) if a.left <= b.left else (b, a)
        if not _paras(lt) and _paras(rt):
            return None
        new = rt.left - gap - lt.left
        if new < int(0.8 * EMU_IN):
            return None
        ratio, lt.width = new / lt.width, Emu(new)
        box = lt
    if _paras(box) and ratio < 1.0:
        _cut_text(box, max(3, int(_words(box) * ratio * 0.9)), cut)
    return box
