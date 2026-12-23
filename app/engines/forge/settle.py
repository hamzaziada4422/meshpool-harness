"""The last layout step of every deck, on the drawn .pptx: no text may overlap other text, a table, a chart or a bar.

The checks found these overlaps on built decks (P8 overlap, P1 render_collision) but marked them "renderer" faults, so
no rewrite round fixed them and the decks shipped with a two-line title over the chart's caption, bullets under the
So-what bar and a table's last row under the text below it (MADS events deck, Dec 2026). This step settles each page
in code, the same way every time:

1. A title that needs more lines than its box gets a smaller size (never under TITLE_FLOOR); what it still needs
   pushes the body down.
2. The body is everything between the title and the foot (the So-what bar, the source line, the footer). A shape
   stacked under another that it collides with moves down, with everything under it in its column.
3. If the body then runs past the foot, or starts above the title's last line, it is scaled into the space between
   them as one piece: positions, heights and type together (never under BODY_FLOOR), so bars stay level with their
   labels and icons with their lines.
4. Two texts side by side on the same line that still collide: the smaller one goes to the speaker notes.

Every move is measured with the font the text is set in. Nothing is cut from a title, a table, a chart or the So-what
bar. What it changed is returned, one line per change.
"""
from __future__ import annotations

import re

from pathlib import Path

from pptx.util import Emu, Pt

from .common import font_file, text_width_in

EMU = 914400
TITLE_FLOOR = 18.0
BODY_FLOOR = 9.0
GAP = 0.08
NOTE_HEAD = "Moved off the slide so nothing overlaps:"


def _in(v) -> float:
    return (v or 0) / EMU


def _ph_type(sh) -> str:
    try:
        return str(sh.placeholder_format.type).split(".")[-1].split(" ")[0].upper() if sh.is_placeholder else ""
    except Exception:  # noqa: BLE001
        return ""


def _runs(sh):
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            yield p, r


_CTX: dict = {}                     # the slide being settled, its theme and the presentation's default text style


def _para_style(sh, p) -> tuple[float, str | None, bool]:
    """(size pt, font face, bold) a paragraph is drawn with: its runs, else what the shape, layout, master and theme
    give it (a template's title has no size of its own: 28pt comes from the master)."""
    from . import measure_pptx as MP
    r0 = next((r for r in p.runs if r.text.strip()), None)
    size = r0.font.size.pt if r0 is not None and r0.font.size else None
    face = r0.font.name if r0 is not None and r0.font.name else None
    bold = bool(r0 is not None and r0.font.bold)
    try:
        chain = MP._inherit_chain(sh, _CTX["slide"], int(p.level or 0), _CTX.get("pres"))
        if size is None:
            sz = MP._first_attr(chain, "a:defRPr", "sz")
            size = int(sz) / 100 if sz else None
        if face is None:
            face = MP._first_attr([c.find("a:defRPr", MP.NS) for c in chain], "a:latin", "typeface")
        if r0 is None or r0.font.bold is None:
            bold = bold or MP._first_attr(chain, "a:defRPr", "b") == "1"
        th = _CTX.get("theme") or {}
        title = _ph_type(sh) in ("TITLE", "CENTER_TITLE")
        face = MP._resolve_face(face, th) or (th.get("major") if title else th.get("minor"))
    except Exception:  # noqa: BLE001, S110 - theme unreadable: the run's own face (or the Office default below) is used
        pass
    if face and face.startswith("+"):                       # 0.0.33: a theme font left unresolved is the Office
        face = "Calibri Light" if face.startswith("+mj") else "Calibri"   # default, so every caller measures with
    return float(size or 18.0), face, bold                  # the same font (on Linux "+mn-lt" fell to a wider one)


def _size(sh, default=14.0) -> float:
    sz = [_para_style(sh, p)[0] for p in sh.text_frame.paragraphs if p.text.strip()]
    return max(set(sz), key=sz.count) if sz else default


def _font(sh, p=None):
    try:
        _, face, bold = _para_style(sh, p if p is not None else sh.text_frame.paragraphs[0])
        return font_file(face or "Calibri", bold)[0]
    except Exception:  # noqa: BLE001
        return None


def _need_h(sh, width=None) -> float:
    """Inches of height the shape's text needs at its own sizes, insets included."""
    tf = sh.text_frame
    w = (width if width is not None else _in(sh.width)) - 0.2
    total = 0.1
    for p in tf.paragraphs:
        text = "".join(r.text for r in p.runs)
        sz = max([r.font.size.pt for r in p.runs if r.font.size] or [_para_style(sh, p)[0]])
        path = _font(sh, p)
        if not text.strip():
            total += sz * 1.2 / 72 * 0.6
            continue
        lines, cur = 1, ""
        for word in text.split():
            trial = f"{cur} {word}".strip()
            if not cur or text_width_in(trial, sz, path) <= max(w * 0.95, 0.1):
                cur = trial
            else:
                lines += 1
                cur = word
        sb = (p.space_before.pt if p.space_before is not None else 0) / 72
        total += lines * sz * 1.2 / 72 + sb
    return total


def _is_text(sh) -> bool:
    return bool(getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip())


def _table_h(sh) -> float:
    try:
        tb = sh.table
    except Exception:  # noqa: BLE001
        return _in(sh.height)
    total = 0.0
    for i, row in enumerate(tb.rows):
        need = _in(row.height)
        for j, cell in enumerate(row.cells):
            w = _in(tb.columns[j].width) if j < len(tb.columns) else 1.0
            txt = cell.text_frame.text
            if not txt.strip():
                continue
            szs = [r.font.size.pt for p in cell.text_frame.paragraphs for r in p.runs if r.font.size] or [12.0]
            sz = max(szs)
            lines = 0
            for para in txt.split("\n"):
                cur, n = "", 1
                for word in para.split():
                    trial = f"{cur} {word}".strip()
                    if not cur or text_width_in(trial, sz, None) <= max((w - 0.2) * 0.95, 0.1):
                        cur = trial
                    else:
                        n += 1
                        cur = word
                lines += n
            need = max(need, lines * sz * 1.2 / 72 + 0.12)
        total += need
    return total


class Box:
    def __init__(self, sh):
        self.sh = sh
        self.x, self.y, self.w, self.h = _in(sh.left), _in(sh.top), _in(sh.width), _in(sh.height)
        self.text = _is_text(sh)
        self.table = getattr(sh, "has_table", False) and sh.has_table
        self.name = sh.name or ""

    def eff(self):
        """(top, bottom) the shape takes on the page once its text is laid out."""
        if self.table:
            return self.y, self.y + max(self.h, _table_h(self.sh))
        if not self.text:
            return self.y, self.y + self.h
        need = _need_h(self.sh)
        if need <= self.h:
            return self.y, self.y + self.h
        try:
            anchor = str(self.sh.text_frame.vertical_anchor or "").upper()
        except Exception:  # noqa: BLE001
            anchor = ""
        if "MIDDLE" in anchor:
            extra = (need - self.h) / 2
            return self.y - extra, self.y + self.h + extra
        if "BOTTOM" in anchor:
            return self.y - (need - self.h), self.y + self.h
        return self.y, self.y + need

    def move(self, dy):
        self.y += dy
        self.sh.top = Emu(int(round(self.y * EMU)))


def _overlap(a: Box, b: Box) -> tuple[float, float]:
    at, ab = a.eff()
    bt, bb = b.eff()
    ox = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    oy = min(ab, bb) - max(at, bt)
    return ox, oy


def _contains(p: Box, q: Box) -> bool:
    """p is a panel, card or bar behind q (no text of its own): drawn on purpose under it."""
    if p.text or p.table:
        return False
    return p.x <= q.x + 0.02 and p.y <= q.y + 0.02 and p.x + p.w >= q.x + q.w - 0.02 and p.y + p.h >= q.y + q.h - 0.02


def _declared(b: Box) -> bool:
    return b.name.startswith(("ov_", "Overlay"))


def _collides(a: Box, b: Box) -> bool:
    if not (a.text or b.text or a.table or b.table):
        return False
    if _declared(a) or _declared(b) or _contains(a, b) or _contains(b, a):
        return False
    if (a.text or a.table) and (b.text or b.table):
        pass
    elif not ((a.text and (b.table or _graphic(b))) or (b.text and (a.table or _graphic(a))) or a.text and _bar(b)
              or b.text and _bar(a)):
        return False
    ox, oy = _overlap(a, b)
    return ox > 0.03 and oy > 0.04 - _room(a, b)           # a later round asks for more clearance


def _room(a: Box, b: Box) -> float:
    """The extra clearance a checked round asks for under a text: a share of the taller text's height, as other
    font metrics stretch a paragraph in proportion (0 on the first round)."""
    f = _CTX.get("pad", 0.0)
    if not f:
        return 0.0
    hs = [x.eff()[1] - x.eff()[0] for x in (a, b) if x.text]
    return f * max(hs or [0.0])


def _graphic(b: Box) -> bool:
    return b.sh.shape_type is not None and "CHART" in str(b.sh.shape_type).upper() or \
        getattr(b.sh, "has_chart", False)


def _bar(b: Box) -> bool:
    """A filled shape with no text that is not a panel behind text: a data bar, a dot, an icon."""
    if b.text or b.table:
        return False
    return True


def _scale_text(sh, f: float, floor: float) -> None:
    for p in sh.text_frame.paragraphs:
        base = _para_style(sh, p)[0]
        for r in p.runs:
            cur = r.font.size.pt if r.font.size else base
            r.font.size = Pt(max(floor, round(cur * f * 2) / 2))


def _scale_table(sh, f: float) -> None:
    for row in sh.table.rows:
        row.height = Emu(int(row.height * f))
        for cell in row.cells:
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.size:
                        r.font.size = Pt(max(BODY_FLOOR, round(r.font.size.pt * f * 2) / 2))


def _keeps_aspect(sh) -> bool:
    t = str(sh.shape_type or "").upper()
    if "PICTURE" in t or "FREEFORM" in t or "GROUP" in t:
        return True
    try:
        return "OVAL" in str(sh.auto_shape_type).upper()
    except Exception:  # noqa: BLE001
        return False


def _note(slide, texts: list[str]) -> None:
    texts = [t.strip() for t in texts if t and t.strip()]
    if not texts:
        return
    tf = slide.notes_slide.notes_text_frame
    para = tf.add_paragraph() if tf.text.strip() else tf.paragraphs[0]
    para.text = NOTE_HEAD + " " + " ".join(t if t.endswith((".", "!", "?")) else t + "." for t in texts)


def _foot(b: Box, H: float, W: float) -> bool:
    t = b.sh.text_frame.text.strip() if b.text else ""
    if re.match(r"(?i)^(so what|source|sources|note|notes)\b", t):
        return True
    if _ph_type(b.sh) in ("FOOTER", "SLIDE_NUMBER", "DATE"):
        return True
    return b.y >= H - 0.75 and (b.text or b.h < 0.05)


FAULTS = {("P8", "overlap"), ("P1", "render_collision"), ("P1", "render_outside_box"), ("P5", "text_overflow"),
          ("P5", "autogrow_off_slide")}


def needs(res: dict) -> set[int]:
    """The slides (1-based) the checks found text overlapping or running out of its box on: the only ones settled,
    so a page that already reads well is never moved."""
    out = set()
    for f in res.get("failures") or []:
        if f.get("status") == "fail" and (f.get("rule"), f.get("check")) in FAULTS and str(f.get("slide") or "").isdigit():
            out.add(int(f["slide"]))
    return out


def settle_slide(slide, W: float, H: float, n: int, cover: bool = False) -> list[str]:
    done: list[str] = []
    shapes = [Box(sh) for sh in slide.shapes if sh.width and sh.height is not None]
    title = None
    for b in shapes:
        if _ph_type(b.sh) in ("TITLE", "CENTER_TITLE") and b.text:
            title = b
            break
    if title is None:
        cands = [b for b in shapes if b.text and b.y < 1.0 and b.w > 0.5 * W]
        title = max(cands, key=lambda b: _size(b.sh), default=None)
    # 1. the title fits its box, at a size no smaller than the floor
    if title is not None:
        start = _size(title.sh, 28.0)
        floor_ = max(TITLE_FLOOR, round(start * 0.8))
        while _need_h(title.sh) > title.h + 0.02 and _size(title.sh) > floor_:
            _scale_text(title.sh, (_size(title.sh) - 1) / _size(title.sh), floor_)
        if _size(title.sh) < start:
            done.append(f"slide {n}: title set at {_size(title.sh):g}pt (was {start:g}pt) to fit its box")
    if cover:                                               # a cover is laid out by its layout: the title fits, no more
        return done
    feet = [b for b in shapes if b is not title and _foot(b, H, W)]
    body = [b for b in shapes if b is not title and b not in feet and not (b.w >= 0.95 * W or b.h >= 0.9 * H)
            and not (b.x <= 0.01 and b.w < 0.15) and not (title is not None and b.y + b.h <= title.y + 0.05)]     # the
    # section name a template sets over the title is not body: counted as body, the whole page shrank to three quarters
    if not body:
        return done
    top_lim = (title.eff()[1] + GAP) if title is not None else 0.3
    bot_lim = min([b.y for b in feet if b.y > H * 0.55 and (b.text or b.h > 0.05)] + [H - 0.4]) - GAP
    _scaled = [0]
    for _round in range(60):
        # 2. a shape stacked under one it collides with moves down, with what is under it in its column
        moved = False
        order = sorted(body, key=lambda b: (b.eff()[0], b.x))
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                if not _collides(a, b):
                    continue
                at, ab = a.eff()
                bt, _ = b.eff()
                if bt - at < 0.15 and abs(b.y - a.y) < 0.15:
                    continue                                # side by side on one line: step 4
                dy = ab - bt + 0.06 + _room(a, b)
                row = [c for c in body if c is not a and b.y - 0.01 <= c.y + c.h / 2 <= b.y + b.h + 0.01]
                x0 = min(c.x for c in row + [b])             # its row moves with it (a bar with its label),
                x1 = max(c.x + c.w for c in row + [b])       # and everything under the row in those columns
                for c in body:
                    if c is a:
                        continue
                    if c in row or (c.eff()[0] >= bt - 0.01 and min(c.x + c.w, x1) - max(c.x, x0) > 0.02):
                        c.move(dy)
                done.append(f"slide {n}: '{_label(b)}' moved down {dy:.2f}in, clear of '{_label(a)}'")
                moved = True
                break
            if moved:
                break
        if moved:
            continue
        if _round and _scaled[0] >= 4:
            break
        _scaled[0] += 1
        # 3. the body sits between the title and the foot, scaled as one piece when it does not fit
        t0 = min(b.eff()[0] for b in body)
        t1 = max(b.eff()[1] for b in body)
        if t0 >= top_lim - 0.01 and t1 <= bot_lim + 0.01:
            break
        new_top = max(t0, top_lim)
        f = min(1.0, (bot_lim - new_top) / max(0.1, t1 - t0))
        if f < 0.35:
            f = 0.35
        for b in body:
            ny = new_top + (b.y - t0) * f
            if _keeps_aspect(b.sh):
                cx = b.x + b.w / 2
                nw, nh = b.w * f, b.h * f
                b.sh.width, b.sh.height = Emu(int(nw * EMU)), Emu(int(nh * EMU))
                b.sh.left = Emu(int((cx - nw / 2) * EMU))
                b.x, b.w, b.h = cx - nw / 2, nw, nh
            elif b.table:
                _scale_table(b.sh, f)
                b.h *= f
                b.sh.height = Emu(int(b.h * EMU))
            else:
                b.h *= f
                b.sh.height = Emu(int(b.h * EMU))
                if b.text and f < 1:
                    _scale_text(b.sh, f, BODY_FLOOR)
            b.move(ny - b.y)
        done.append(f"slide {n}: body fitted between the title and the foot (scale {f:.2f})")
        if f >= 0.999:
            break
    # 4. what still collides: side by side on one line, or nothing left to scale. The smaller text goes to the notes:
    # only for a real overlap. With the extra room of a later round, rows that stood close lost all their words.
    _CTX.pop("pad", None)
    for _ in range(40):
        hit = None
        for i, a in enumerate(body):
            for b in body[i + 1:]:
                if a.sh._element.getparent() is None or b.sh._element.getparent() is None:
                    continue
                if _collides(a, b):
                    hit = (a, b)
                    break
            if hit:
                break
        if not hit:
            break
        a, b = hit
        cand = [x for x in hit if x.text and not x.table]
        if not cand:
            break
        drop = min(cand, key=lambda x: (len(x.sh.text_frame.text.split()), x.w * x.h))
        _note(slide, [drop.sh.text_frame.text])
        drop.sh._element.getparent().remove(drop.sh._element)
        body.remove(drop)
        done.append(f"slide {n}: '{_label(drop)}' moved to the speaker notes: it overlapped other text")
    # the foot: a So-what bar and the source line never sit on each other
    feet.sort(key=lambda b: b.y)
    for a, b in zip(feet, feet[1:]):
        if a.text and b.text and _overlap(a, b)[0] > 0.03 and _overlap(a, b)[1] > 0.04:
            _scale_text(b.sh, 0.9, BODY_FLOOR)
            if _overlap(a, b)[1] > 0.04:
                a.move(-(_overlap(a, b)[1] + 0.04))
            done.append(f"slide {n}: '{_label(a)}' and '{_label(b)}' separated")
    return done


def _label(b: Box) -> str:
    t = b.sh.text_frame.text.strip() if b.text else b.name
    return (t[:40] + "...") if len(t) > 40 else t


def settle(path: str, skip=None, only: set[int] | None = None) -> list[str]:
    """Settle the deck at `path` in place: the slides in `only` (1-based; None = every slide); skip(i) True leaves
    0-based slide i alone (the user's own pages). Returns what changed."""
    from .common import open_pptx
    prs = open_pptx(path)
    W, H = _in(prs.slide_width), _in(prs.slide_height)
    done: list[str] = []
    from . import measure_pptx as MP
    try:
        theme = MP._theme(prs)
    except Exception:  # noqa: BLE001
        theme = {}
    pres_el = prs.part._element
    for i, slide in enumerate(prs.slides):
        if (skip is not None and skip(i)) or (only is not None and i + 1 not in only):
            continue
        _CTX.update(slide=slide, theme=theme, pres=pres_el)
        try:
            lay = (slide.slide_layout.name or "").lower()
            done += settle_slide(slide, W, H, i + 1, cover=i == 0 or "cover" in lay or lay.startswith("title"))
        except Exception as e:  # noqa: BLE001 - one page that cannot be settled leaves the others settled
            done.append(f"slide {i + 1}: not settled ({type(e).__name__})")
    if done:
        prs.save(path)
    return done


def settle_checked(path: str, check, res: dict, skip=None, rounds: int = 3) -> tuple[list[str], dict]:
    """Settle, check again, and repeat while the checks still find overlapping text (at most `rounds` times).
    check() returns a fresh validation result for the file. Returns (what changed, the last result)."""
    done: list[str] = []
    try:
        for k in range(rounds):
            only = {n for n in needs(res) if skip is None or not skip(n - 1)}
            if not only:
                break
            was = Path(path).read_bytes()
            _CTX["pad"] = 0.15 * k                          # 0.0.33: the checks still find an overlap the last round
            d = settle(path, skip=skip, only=only)          # thought it cleared (they measure text with other font
            if not d:                                       # metrics, on Linux or Windows): leave more room each time
                continue
            _CTX.pop("pad", None)                           # the checks measure without the extra room
            new = check()
            if len(needs(new)) >= len(only) and any("speaker notes" in x for x in d):       # words went and the page is no
                Path(path).write_bytes(was)                 # better for it: it keeps them
                continue
            done += d
            res = new
    finally:
        _CTX.pop("pad", None)
    return done, res
