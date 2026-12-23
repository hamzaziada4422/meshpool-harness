"""How a deck opens: which look it takes, and the covers and section pages of that look.

Every deck opened on the same navy page with its title at the left and nothing on the rest. deck_look() reads the words of
the cover (what it is about, who it is for) and the brand, and picks one of the covers, section pages and closing pages that
suit them. The same words always give the same look, and the look is kept with the cover, so a deck made again, or edited,
stays as it was. The marks are plain geometry in the theme's own colours: native shapes a person can recolour or delete.
A client's template never comes here: it keeps its own cover (client_frame.big_page).
"""
from __future__ import annotations

import math
import re
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from .wordwrap import fit_words

W, H = 13.333, 7.5
STYLES = ("dark", "diagonal", "band", "photo", "split", "block", "rings", "grid", "waves", "circles", "route", "steps",
          "centre", "tiles")
PAPER = {"diagonal", "band", "split", "rings", "waves", "circles", "route", "steps", "tiles"}   # white where a logo stands
SECTIONS = ("bar", "field", "split", "half", "map")
CLOSINGS = ("rows", "columns", "dates", "panel", "owners")

# what a deck is about -> the covers, section pages and closings that suit it. A finance deck gets plain colour only.
_KINDS = (
    ("finance", r"loan|credit|refinanc\w*|results|earnings|budget\w*|audit\w*|dividend|invest\w*|diligence|valuation|bonds?|shareholders?|"
                r"lenders?|investors?|seed|series [a-d]|funding|merger|acquisition|ipo|equity|debt|treasury|financ\w*|accounts|bank\w*|board pack|"
                r"قرض|ائتمان|تمويل|نتائج|أرباح|ميزانية|موازنة|استثمار|مستثمر\w*|بنك|مالي\w*"),
    ("strategy", r"strateg\w*|cost|plan|programme|program|market entry|entering|organi[sz]ation\w*|redesign|integrat\w*|operations|review|options|"
                 r"growing|roadmap|pricing|supply|purchasing|board|committee|efficien\w*|performance|استراتيجي\w*|خطة|تشغيل|تكلفة|مجلس"),
    ("people", r"wedding|welcome|team|family|families|anniversary|reunion|staff|new starters?|volunteer\w*|residents|community|donors?|parents|"
               r"people|party|dinner|hr|culture|زفاف|عائلة|فريق|موظف\w*|مرحبا\w*|متطوع\w*"),
    ("learning", r"class|lecture|history|course|club|study|school|learning|workshop|training|lesson|students?|evening class|guide|introduction|"
                 r"university|seminar|درس|محاضرة|تاريخ|مدرسة|تعلم|تدريب|طلاب|دورة"),
    ("technology", r"machine|data|cloud|cyber|software|digital|robots?|ai|artificial|architecture|engineering|payments|security|platform|science|"
                   r"physics|astronomy|drones?|بيانات|رقمي\w*|تقني\w*|ذكاء|برمج\w*|سيبراني"),
    ("nature", r"wetlands?|health\w*|hospitals?|clinics?|food|water|climate|energy|garden\w*|sky|sea|coast|ocean|forest|diabetes|esg|emissions|"
               r"sustainab\w*|tomatoes|farm\w*|coffee|medical|patients?|leaks?|صحة|مستشفى|مياه|مناخ|طاقة|بيئة|زراع\w*|غذاء"),
    ("journey", r"trip|travel\w*|logistics|move|moving|route|cycling|city|cities|harbour|harbor|islands?|transport|delivery|deliveries|fleet|tour|"
                r"road|rail|port|air|airline|aqueducts?|رحلة|سفر|نقل|طريق|مدينة|ميناء|طيران"),
    ("product", r"launch\w*|brand|campaign|sales|selling|menu|product|marketing|creative|design|customers?|retail|store|music|jazz|art|fashion|"
                r"pitch|إطلاق|علامة|تسويق|مبيعات|منتج|عملاء"),
)
_COVERS = {
    "finance": ("dark", "split", "block", "diagonal"),
    "strategy": ("diagonal", "split", "steps", "block", "band"),
    "people": ("circles", "centre", "tiles", "band"),
    "learning": ("rings", "route", "tiles", "circles"),
    "technology": ("grid", "tiles", "rings"),
    "nature": ("waves", "rings", "circles"),
    "journey": ("route", "band", "waves"),
    "product": ("tiles", "band", "block", "circles"),
    "": ("split", "band", "rings", "tiles", "waves", "dark"),
}
_SOBER = ("rows", "dates", "panel", "owners", "columns")
_COVER_ART = {"finance": ("bar", "field", "split", "map")}


def _plain(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", str(t or "")).strip()


def _kind(s: dict) -> str:
    """What the deck is about, from its cover: the title counts most, then the subtitle and the line with the audience."""
    best, most = "", 0
    for name, rx in _KINDS:
        got = sum(k * len(re.findall(rf"(?i)(?<!\w)(?:{rx})(?!\w)", _plain(s.get(f)))) for f, k in (("title", 3), ("subtitle", 2), ("date", 1)))
        if name == "finance" and got >= 2:
            return name                                    # money first: "hospital bond" is a finance deck
        if got > most:
            best, most = name, got
    return best


def pick_look(s: dict, paper: bool = False) -> dict:
    """{"cover", "section", "closing"} for a deck with this cover. Read from its words alone: the same deck, the same look."""
    words = " ".join(re.sub(r"\W+", " ", " ".join(_plain(s.get(k)) for k in ("title", "subtitle"))).lower().split())
    seed = zlib.crc32(words.encode())
    kind = _kind(s)
    covers = [c for c in _COVERS[kind] if not paper or c in PAPER]
    sections = _COVER_ART.get(kind, SECTIONS)
    return {"cover": covers[seed % len(covers)], "section": sections[(seed >> 8) % len(sections)], "closing": _SOBER[(seed >> 16) % len(_SOBER)],
            "kind": kind}


def deck_look(slides) -> dict:
    """The look of this deck, kept on its cover. Without a cover (one page drawn alone) the plain pages: navy, a bar, rows."""
    cover = next((s for s in slides or [] if isinstance(s, dict) and s.get("archetype") == "cover"), None)
    if cover is None:
        return {"cover": "dark", "section": "bar", "closing": "rows", "kind": ""}
    paper, kept = _has_logo(), cover.get("_look")
    if not (isinstance(kept, dict) and kept.get("cover") in STYLES and kept.get("section") in SECTIONS and kept.get("closing") in CLOSINGS
            and (not paper or kept["cover"] in PAPER)):
        kept = cover["_look"] = pick_look(cover, paper)
    return kept


def _has_logo() -> bool:
    from . import chrome as CH
    logo = CH._brand().get("logo")
    return bool(logo and Path(str(logo)).exists()) or bool(CH._logo_paths())


# ------------------------------------------------------------------ marks
def _tone(shp, slot, light: float = 0.0):
    """A theme colour, or a tint of it: it still follows the theme when the user changes the deck's colours."""
    shp.fill.solid()
    shp.fill.fore_color.theme_color = slot
    if light:
        shp.fill.fore_color.brightness = light
    return shp


class _Art:
    """Draws the marks of a page behind its words, in the order they are called."""

    def __init__(self, sl, name="ov_CoverArt"):
        self.sl, self.name, self.k, self.at = sl, name, 0, 2

    def _back(self, shp, slot, light, name):
        self.k += 1
        shp.name = name or f"{self.name}{self.k}"
        _tone(shp, slot, light)
        shp.line.fill.background()
        el = shp._element
        el.getparent().remove(el)
        self.sl.shapes._spTree.insert(self.at, el)
        self.at += 1
        return shp

    def rect(self, x, y, w, h, slot, light=0.0, name=None, kind=MSO_SHAPE.RECTANGLE):
        from . import render as R
        return self._back(R._fill(self.sl, x, y, w, h, slot, "x", kind), slot, light, name)

    def disc(self, cx, cy, r, slot, light=0.0, name=None):
        return self.rect(cx - r, cy - r, 2 * r, 2 * r, slot, light, name, MSO_SHAPE.OVAL)

    def poly(self, loops, slot, light=0.0, name=None):
        """One shape from one or more closed outlines in inches."""
        from . import render as R
        loops = loops if isinstance(loops[0][0], (tuple, list)) else [loops]
        fb = self.sl.shapes.build_freeform(Inches(loops[0][0][0]), Inches(loops[0][0][1]))
        for k, pts in enumerate(loops):
            if k:
                fb.move_to(Inches(pts[0][0]), Inches(pts[0][1]))
            fb.add_line_segments([(Inches(x), Inches(y)) for x, y in pts[1:]], close=True)
        shp = fb.convert_to_shape()
        R._strip_style(shp)
        return self._back(shp, slot, light, name)


def _arc(cx, cy, r, a, b, n=40):
    """Points of an arc from angle a to b in degrees (0 = right, 90 = down)."""
    return [(cx + r * math.cos(math.radians(a + (b - a) * i / n)), cy + r * math.sin(math.radians(a + (b - a) * i / n))) for i in range(n + 1)]


def _dark(a, seed):                                        # navy, and tall panes of lighter navy at the right
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    for x, light in ((9.25, 0.06), (10.45, 0.13), (11.5, 0.22), (12.35, 0.34)):
        a.rect(x, 0, W - x, H, TC.TEXT_2, light)
    a.rect(13.0, 0, W - 13.0, H, TC.ACCENT_1)


def _split(a, seed):
    a.rect(8.9, 0, W - 8.9, H, TC.TEXT_2, name="ov_CoverPanel")
    a.rect(W - 2.2, 0, 2.2, 2.2, TC.ACCENT_1)
    a.rect(W - 2.2, 2.2, 2.2, 0.36, TC.TEXT_2, 0.25)


def _block(a, seed):
    a.rect(0, 0, W, 4.5, TC.ACCENT_1, name="ov_CoverBlock")
    a.rect(10.4, 2.75, W - 10.4, 3.1, TC.TEXT_2)
    a.rect(9.6, 4.5, 0.8, 0.8, TC.ACCENT_1, 0.6)


def _diagonal(a, seed):
    top, bot = 10.1, 7.4                                   # the block's slanted edge, top and bottom
    a.poly([(top, 0), (W, 0), (W, H), (bot, H)], TC.ACCENT_1, name="ov_CoverBlock")
    a.poly([(top - 0.55, 0), (top - 0.25, 0), (bot - 0.25, H), (bot - 0.55, H)], TC.ACCENT_3, name="ov_CoverStripe")


def _band(a, seed):
    edge = [(i * W / 40, 5.35 - 0.55 * math.sin(math.pi * (i / 40) * 1.15 + 0.35)) for i in range(41)]
    a.poly([(x, y - 0.32) for x, y in edge] + [(x, y - 0.22) for x, y in reversed(edge)], TC.ACCENT_3, name="ov_CoverStripe")
    a.poly(edge + [(W, H), (0, H)], TC.ACCENT_1, name="ov_CoverBlock")


def _rings(a, seed):                                       # rings that spread from the corner
    for r, slot, light in ((6.1, TC.ACCENT_1, 0.86), (4.9, TC.ACCENT_1, 0.66), (3.7, TC.ACCENT_1, 0.38), (2.5, TC.ACCENT_1, 0.0), (1.3, TC.TEXT_2, 0.0)):
        a.poly([(W, H)] + _arc(W, H, r, 180, 270), slot, light)


def _grid(a, seed):                                        # a field of points that grow towards one corner
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    step, up, near, far = 0.44, bool(seed & 1), [], []
    for i in range(11):
        for j in range(17):
            x, y = W - 0.24 - i * step, 0.24 + j * step
            d = math.hypot((W - x) / 4.9, (y if up else H - y) / 8.2)
            r = 0.17 * (1 - d)
            if r > 0.02:
                (near if r > 0.115 else far).append(_arc(x, y, r, 0, 330, 11))
    a.poly(far, TC.ACCENT_1, name="ov_CoverPoints1")
    a.poly(near, TC.ACCENT_1, 0.45, name="ov_CoverPoints2")


def _waves(a, seed):
    ph = (seed % 7) * 0.35
    for base, amp, k, slot, light in ((4.75, 0.42, 1.25, TC.ACCENT_1, 0.8), (5.35, 0.36, 1.5, TC.ACCENT_1, 0.45), (5.95, 0.3, 1.1, TC.ACCENT_1, 0.0),
                                      (6.5, 0.2, 1.4, TC.TEXT_2, 0.0)):
        edge = [(i * W / 60, base - 0.6 * (i / 60) ** 2 * (6.6 - base) + amp * math.sin(2 * math.pi * k * i / 60 + ph + base)) for i in range(61)]
        a.poly(edge + [(W, H), (0, H)], slot, light)


def _circles(a, seed):                                     # two that meet
    (ax, ay, ar), (bx, by, br) = ((10.15, 2.85, 2.35), (11.35, 5.25, 1.85)) if seed & 1 else ((10.9, 4.75, 2.35), (9.75, 2.2, 1.7))
    a.disc(ax, ay, ar, TC.ACCENT_1)
    a.disc(bx, by, br, TC.ACCENT_1, 0.62)
    d, t = math.hypot(bx - ax, by - ay), math.degrees(math.atan2(by - ay, bx - ax))
    u = math.degrees(math.acos((d * d + ar * ar - br * br) / (2 * d * ar)))
    v = math.degrees(math.acos((d * d + br * br - ar * ar) / (2 * d * br)))
    a.poly(_arc(ax, ay, ar, t - u, t + u) + _arc(bx, by, br, t + 180 - v, t + 180 + v), TC.TEXT_2)


def _route(a, seed):                                       # a road with stops on it
    a.rect(8.0, 0, W - 8.0, H, TC.BACKGROUND_2, name="ov_CoverPanel")
    way = [(8.75 + 3.0 * t + 0.62 * math.sin(t * 7.2 + 0.4), H - 6.35 * t) for t in (i / 60 for i in range(61))]
    side = []
    for i, (x, y) in enumerate(way):
        (x0, y0), (x1, y1) = way[max(0, i - 1)], way[min(60, i + 1)]
        n = math.hypot(x1 - x0, y1 - y0)
        side.append((-(y1 - y0) / n * 0.09, (x1 - x0) / n * 0.09))
    a.poly([(x + p, min(H, y + q)) for (x, y), (p, q) in zip(way, side)] + [(x - p, min(H, y - q)) for (x, y), (p, q) in reversed(list(zip(way, side)))],
           TC.ACCENT_1, 0.35)
    for i in (12, 27, 43):
        a.disc(*way[i], 0.26, TC.ACCENT_1)
        a.disc(*way[i], 0.12, TC.BACKGROUND_1)
    a.disc(*way[60], 0.55, TC.TEXT_2)
    a.disc(*way[60], 0.2, TC.BACKGROUND_1)


def _steps(a, seed):                                       # one flight of stairs in three depths: a climb, not a chart's bars
    for x, y, run, rise, slot, light in ((6.9, 6.75, 1.42, 1.02, TC.ACCENT_1, 0.8), (8.32, 6.75, 1.42, 1.02, TC.ACCENT_1, 0.0),
                                         (9.74, 6.75, 1.42, 1.02, TC.TEXT_2, 0.0)):
        pts = [(x, H)]
        while x < W - 0.01:
            nxt = min(W, x + run)
            pts += [(x, y), (nxt, y)]
            x, y = nxt, y - rise
        a.poly(pts + [(W, H)], slot, light)


def _centre(a, seed):
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    a.poly([(W, 0)] + _arc(W, 0, 3.1, 90, 180), TC.TEXT_2, 0.12)
    a.poly([(W, 0)] + _arc(W, 0, 1.7, 90, 180), TC.ACCENT_1)
    a.poly([(0, H)] + _arc(0, H, 3.1, 270, 360), TC.TEXT_2, 0.12)
    a.poly([(0, H)] + _arc(0, H, 1.7, 270, 360), TC.ACCENT_1)


def _tiles(a, seed):                                       # two columns of tiles, a third started
    z, rnd = H / 4, seed or 1
    inks = ((TC.ACCENT_1, 0.0), (TC.TEXT_2, 0.0), (TC.ACCENT_1, 0.45), (TC.ACCENT_1, 0.8))
    was: dict = {(0, 0): 0, (0, 3): 1}                      # the page's corners keep their colour
    for c in range(3):
        for r in range(4):
            if c == 2 and r != seed % 4:
                continue
            rnd = (rnd * 1103515245 + 12345) & 0x7FFFFFFF
            g = was[c, r] if (c, r) in was else next(
                k for k in ((rnd >> 8) % 4, 0, 1, 2, 3) if k not in (was.get((c, r - 1)), was.get((c, r + 1)), was.get((c - 1, r))))
            was[c, r] = g
            x, y = W - (c + 1) * z, r * z
            a.rect(x, y, z, z, *inks[g])
            ink = inks[(g + 2) % 4] if g != 1 else inks[2]
            form = (rnd >> 12) % 4 if c or r in (1, 2) else 1
            if form == 0:
                turn = (rnd >> 16) % 4
                cx, cy = ((x, y), (x + z, y), (x + z, y + z), (x, y + z))[turn]
                a.poly([(cx, cy)] + _arc(cx, cy, z, turn * 90, turn * 90 + 90, 24), *ink)
            elif form == 1:
                a.disc(x + z / 2, y + z / 2, z * 0.32, *ink)
            elif form == 2:
                a.poly([(x, y + z), (x + z, y), (x + z, y + z)] if rnd >> 18 & 1 else [(x, y), (x + z, y + z), (x, y + z)], *ink)


@dataclass
class _Look:
    """Where the words of a cover stand on its marks, and in which colours."""
    draw: object
    w: float = 7.6                                         # the title's column, from the left margin
    y: float = 3.55                                        # where the block of bar, title and subtitle stands
    at: str = "m"                                          # ... its middle, its top ("t") or its foot ("b")
    high: float = 4.6                                      # and the most it may be tall
    ink: object = TC.TEXT_1
    soft: object = TC.TEXT_2
    foot: tuple = (0.6, 6.55, 6.4)                         # the line with the date
    foot_ink: object = TC.TEXT_2
    foot_z: float = 14
    marks: tuple = ("right", False)                        # confidentiality and draft marks: side, light ink
    two: str = "panel"                                     # the ground its contents or figures stand on
    bar: object = TC.ACCENT_1
    sizes: tuple = field(default=(60, 54, 48, 44, 40, 36, 32, 28))


LOOKS = {
    "dark": _Look(_dark, 8.2, ink=TC.BACKGROUND_1, soft=TC.BACKGROUND_2, foot_ink=TC.BACKGROUND_2, marks=("left", True), two="navy"),
    "split": _Look(_split, 7.7, foot=(9.35, 6.4, 3.38), foot_ink=TC.BACKGROUND_1, foot_z=16, marks=("left", False)),
    "block": _Look(_block, 9.0, 4.05, "b", 3.2, TC.BACKGROUND_1, TC.TEXT_2, two="slant", bar=TC.BACKGROUND_1, marks=("left", True)),
    "diagonal": _Look(_diagonal, 6.9, 3.5, marks=("right", True), foot=(0.6, 6.55, 6.0), two="slant"),
    "band": _Look(_band, 9.6, 2.65, "m", 3.3, foot=(0.6, 6.5, 8.0), foot_ink=TC.BACKGROUND_1, two="foot"),
    "rings": _Look(_rings, 7.4, 1.35, "t", 3.6, two="pale"),
    "grid": _Look(_grid, 7.7, ink=TC.BACKGROUND_1, soft=TC.BACKGROUND_2, foot_ink=TC.BACKGROUND_2, marks=("left", True), two="pale"),
    "waves": _Look(_waves, 10.6, 1.2, "t", 3.0, foot=(0.6, 6.85, 8.0), foot_ink=TC.BACKGROUND_1, two="foot"),
    "circles": _Look(_circles, 6.8, two="foot"),
    "route": _Look(_route, 6.8),
    "steps": _Look(_steps, 8.2, 1.2, "t", 3.3, foot=(0.6, 6.55, 6.2)),
    "centre": _Look(_centre, 9.4, 3.6, ink=TC.BACKGROUND_1, soft=TC.BACKGROUND_2, foot=(3.4, 6.35, 6.533), foot_ink=TC.BACKGROUND_2,
                    marks=("left", True), two="pale"),
    "tiles": _Look(_tiles, 6.6, foot=(0.6, 6.55, 6.4), marks=("left", False), two="pale"),
}


# ------------------------------------------------------------------ the words of a cover
def _said(s) -> tuple[str, str]:
    """Title and subtitle; a subtitle that only repeats the title is dropped."""
    title, sub = _plain(s.get("title")), _plain(s.get("subtitle"))
    have, mine = set(re.findall(r"[\w$.]+", title.lower())), re.findall(r"[\w$.]+", sub.lower())
    return title, "" if mine and sum(w in have for w in mine) / len(mine) > 0.6 else sub


def _edge(x: float) -> float:
    from . import render as R
    return min((R.colx24(i) + R.CW for i in range(R.COLS) if R.colx24(i) + R.CW >= x - 0.02), default=x)


def set_title(ctx, s, sl, n, fit, x, y, w, ink, align=PP_ALIGN.LEFT, heading=True):
    """The title in its placeholder: its box ends on a column, the room its lines leave is the box's own margin."""
    from . import render as R
    t = sl.shapes.title
    right = x + w if align == PP_ALIGN.CENTER else _edge(x + w)
    t.left, t.top, t.width, t.height = Inches(x), Inches(y), Inches(right - x), Inches(fit.lines * R._pitch(fit.size, 1.05) / 72 + 0.06)
    tf = t.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_top = tf.margin_bottom = Inches(0)
    spare = max(0.0, right - x - fit.width)
    tf.margin_left, tf.margin_right = (Inches(spare / 2),) * 2 if align == PP_ALIGN.CENTER else (Inches(0), Inches(spare))
    fit.write(tf)
    ctx.track(n, _plain(s.get("title")), s.get("title_prov"))          # cover figures are sourced like any title (P13)
    for p in tf.paragraphs:
        p.alignment = align
        p.line_spacing = Pt(R._pitch(fit.size, 1.05))
        for r in p.runs:
            R._set_font(r, fit.size, ink, True, heading=heading)
    return t


def set_subtitle(ctx, s, sl, n, sub, fit, x, y, w, ink, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, h=None):
    from . import render as R
    ctx.track(n, sub, s.get("subtitle_prov") or s.get("title_prov"))
    for ph in list(sl.placeholders):
        if ph.placeholder_format.idx != 1:
            continue
        if not sub:
            ph._element.getparent().remove(ph._element)
            continue
        right = x + w if align == PP_ALIGN.CENTER else _edge(x + w)
        ph.left, ph.top, ph.width, ph.height = Inches(x), Inches(y), Inches(right - x), Inches(h or sub_height(fit))
        tf = ph.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        spare = max(0.0, right - x - fit.width)
        tf.margin_top = tf.margin_bottom = Inches(0.02)
        tf.margin_left, tf.margin_right = (Inches(spare / 2),) * 2 if align == PP_ALIGN.CENTER else (Inches(0), Inches(spare))
        fit.write(tf)
        for p in tf.paragraphs:
            p.alignment = align
            p.line_spacing = Pt(R._pitch(fit.size, 1.12))
            for r in p.runs:
                R._set_font(r, fit.size, ink)


def sub_height(fit) -> float:
    from . import render as R
    return fit.lines * R._pitch(fit.size, 1.12) / 72 + 0.08


def _foot(sl, s, look, align=PP_ALIGN.LEFT) -> None:
    """The date (and the client's name) in one line, the firm's own name under it."""
    from . import chrome as CH
    from . import render as R
    b = CH._brand()
    said = "  |  ".join(p for p in (_plain(s.get("date")), b.get("client") or "") if p)
    firm = _plain((b.get("footer") if b.get("footer_every") else None) or s.get("firm") or b.get("firm") or R.FIRM)
    x, y, w = look.foot
    w = _edge(x + w) - x if align != PP_ALIGN.CENTER else w
    if said:
        f = fit_words(said, w, R._font("body"), (look.foot_z, 12), 2)
        h = max(0.3, sub_height(f))
        if firm and y + h > 6.9:
            y = 6.86 - h
        CH._text(sl, x, y, w, h, "Date", [{"text": said, "size": f.size, "numbers": False, "color": look.foot_ink, "align": align}])
        y += h
    if firm and firm not in said:
        CH._text(sl, x, min(y, 6.9), w, 0.26, "Firm", [{"text": firm, "size": 12, "bold": True, "numbers": False, "color": look.foot_ink, "align": align}])


def cover(ctx, s, sl, n, style: str) -> None:
    """The cover (every one but the picture): its marks, then its words. With the deck's sections or the decision's figures to show it
    stands in two columns on a quiet ground of the same family."""
    from . import chrome as CH
    from . import render as R
    secs = (getattr(ctx, "sections", None) or []) if s.get("archetype") == "cover" and not getattr(ctx, "agenda_page", False) else []
    secs = secs if 2 <= len(secs) <= 6 else []             # an agenda page lists them: one contents list per deck
    figs = [m for m in s.get("metrics") or [] if isinstance(m, dict) and str(m.get("value") or "").strip()][:4]
    logo = R.BRAND.get("logo")
    white = bool(logo and Path(str(logo)).exists()) or not R.COVER_DARK
    if white and style not in PAPER:                       # a logo drawn for white paper needs white paper
        style = "split"
    look, seed = LOOKS[style], zlib.crc32(_plain(s.get("title")).encode())
    if secs or figs:
        _two_columns(ctx, s, sl, n, look if not (white or CH._logo_paths()) or look.two in ("panel", "foot") else replace(look, two="panel"), secs, figs)
        return
    title, sub = _said(s)
    look.draw(_Art(sl), seed)
    mid = style == "centre"
    al = PP_ALIGN.CENTER if mid else PP_ALIGN.LEFT
    x = (W - look.w) / 2 if mid else R.LEFT
    bold, reg = R._font("head", True), R._font("body")
    sf = fit_words(sub, min(look.w, 8.6), reg, (20, 18, 16), 3) if sub else None
    below = style == "block"                               # its subtitle stands under the colour
    room = look.high - 0.35 - (0.2 + sub_height(sf) if sf and not below else 0)
    f = fit_words(title, look.w, bold, look.sizes if len(title) < 60 else look.sizes[2:], 3 if len(title) < 60 else 4, lambda f: f.lines * R._pitch(f.size, 1.05) / 72 <= room)
    th = f.lines * R._pitch(f.size, 1.05) / 72
    tall = 0.35 + th + (0.2 + sub_height(sf) if sf and not below else 0)
    top = {"m": look.y - tall / 2, "t": look.y, "b": look.y - tall}[look.at]
    if style in PAPER and (white or CH._logo_paths()):
        top = max(top, 1.5)
    bw = R.span24(0, 1)[1]
    R._fill(sl, W / 2 - bw / 2 if mid else x, top, bw, 0.06, look.bar, "CoverBar")
    set_title(ctx, s, sl, n, f, x, top + 0.35, look.w, look.ink, al)
    if sf:
        set_subtitle(ctx, s, sl, n, sub, sf, x, 4.8 if below else top + 0.35 + th + 0.2, look.w, look.soft, al)
    else:
        set_subtitle(ctx, s, sl, n, "", None, x, 0, 1, look.soft)
    _foot(sl, s, look, al)
    _marks(ctx, s, sl, style in PAPER, look.marks)


def _marks(ctx, s, sl, paper: bool, marks) -> None:
    """Logos and the confidentiality and draft marks."""
    from . import chrome as CH
    from . import render as R
    own = R._logo(sl, R.RIGHT, 0.5, 0.55, 2.6, "ov_Logo", x_left=R.LEFT) if paper else 0
    if paper:
        CH._cover_logos(sl, R.LEFT + (own + 0.4 if own else 0), 0.5)
    else:
        CH._cover_logos(sl, R.RIGHT, 0.45, plate=True, align_right=True)
    side, light = marks
    CH.top_row(ctx, s, sl, light=light, left_at=(R.LEFT, 0.12) if side == "left" else None)


# ------------------------------------------------------------------ a cover in two columns
def _ground(sl, two: str, rtl: bool):
    """The quiet ground of a cover in two columns: (title ink, its soft ink, list ink, list rule, list number, foot ink)."""
    from . import render as R
    a, x = _Art(sl), R.colx24(15) - 0.02
    if two == "navy":
        a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
        a.rect(W - 0.3, 0, 0.3, H, TC.ACCENT_1)
        return TC.BACKGROUND_1, TC.BACKGROUND_2, TC.BACKGROUND_1, TC.ACCENT_1, TC.BACKGROUND_1, TC.BACKGROUND_2
    if two == "panel":
        a.rect(x - 0.1, 0, W - x + 0.1, H, TC.TEXT_2, name="ov_CoverPanel")
        a.rect(x - 0.22, 0, 0.12, H, TC.ACCENT_1)
        return TC.TEXT_1, TC.TEXT_2, TC.BACKGROUND_1, TC.ACCENT_1, TC.BACKGROUND_1, TC.TEXT_2
    if two == "slant":
        a.poly([(0, 0), (x + 0.1, 0), (x - 0.55, H), (0, H)], TC.TEXT_2, name="ov_CoverBlock")
        a.poly([(x + 0.1, 0), (x + 0.3, 0), (x - 0.35, H), (x - 0.55, H)], TC.ACCENT_1, name="ov_CoverStripe")
        return TC.BACKGROUND_1, TC.BACKGROUND_2, TC.TEXT_1, TC.ACCENT_5, TC.ACCENT_1, TC.BACKGROUND_2
    if two == "foot":
        for base, amp, slot, light in ((6.05, 0.2, TC.ACCENT_1, 0.6), (6.4, 0.16, TC.ACCENT_1, 0.0)):
            a.poly([(i * W / 60, base + amp * math.sin(2 * math.pi * 1.2 * i / 60 + base)) for i in range(61)] + [(W, H), (0, H)], slot, light)
        return TC.TEXT_1, TC.TEXT_2, TC.TEXT_1, TC.ACCENT_5, TC.ACCENT_1, TC.BACKGROUND_1
    a.rect(0, 0, W, H, TC.BACKGROUND_2, name="ov_CoverField")
    a.rect(0, 0, 0.28, H, TC.ACCENT_1, name="ov_CoverStripe")
    return TC.TEXT_1, TC.TEXT_2, TC.TEXT_1, TC.ACCENT_5, TC.ACCENT_1, TC.TEXT_2


def _two_columns(ctx, s, sl, n, look, secs, figs) -> None:
    """Title and subtitle at the left; at the right what the deck answers, in order, or the figures of the decision. One block: the bar
    stands on the line of the list's first rule and the subtitle ends on its foot."""
    from . import render as R
    ink, soft, l_ink, l_rule, l_no, f_ink = _ground(sl, look.two, False)
    title, sub = _said(s)
    w = R.colx24(13) + R.CW - R.LEFT - (0.35 if look.two == "slant" else 0)
    lead, mid = R.COVER_LEAD, R.COVER_MID - (0.15 if look.two == "foot" else 0)
    sf = fit_words(sub, w, R._font("body"), (18, 16), 3) if sub else None
    sh = sub_height(sf) if sf else 0
    room = R.COVER_SPAN - lead - (sh + 0.2 if sf else 0)
    f = fit_words(title, w, R._font("head", True), (54, 48, 44, 40, 36, 32, 28), 4, lambda f: f.lines * R._pitch(f.size, 1.05) / 72 <= room)
    th = f.lines * R._pitch(f.size, 1.05) / 72
    span = min(R.COVER_SPAN, max(R.COVER_SPAN - 0.3, lead + th + (sh + 0.2 if sf else 0)))
    top = mid - span / 2
    R._fill(sl, R.LEFT, top, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "CoverBar")
    set_title(ctx, s, sl, n, f, R.LEFT, top + lead, w, ink)
    if sf:                                                 # on the list's foot; under a short title it stays with the title
        near = top + lead + th + 0.2
        y = top + span - sh if top + span - sh - near < 1.0 else near
        set_subtitle(ctx, s, sl, n, sub, sf, R.LEFT, y, w, soft, anchor=MSO_ANCHOR.BOTTOM if y > near else MSO_ANCHOR.TOP, h=sh)
    else:
        set_subtitle(ctx, s, sl, n, "", None, R.LEFT, 0, 1, soft)
    x = R.colx24(16)
    wide = R.RIGHT - x - (0.1 if look.two == "navy" else 0)
    if secs:
        _contents(sl, [_plain(x_["title"]) for x_ in secs], x, top, wide, span, l_ink, l_rule, l_no)
    else:
        _figures(ctx, s, sl, n, figs, x, top, wide, span, l_ink, l_rule, l_no)
    if look.two == "foot":
        look = replace(look, foot=(R.LEFT, 6.75, 8.0), foot_ink=f_ink, foot_z=14)
    else:
        look = replace(look, foot=(R.LEFT, 6.5, w if look.two in ("panel", "slant") else 8.0), foot_ink=f_ink, foot_z=14)
    _foot(sl, s, look)
    _marks(ctx, s, sl, look.two in ("panel", "foot"), ("left", look.two in ("navy", "slant")))


def _contents(sl, words, x, y, w, span, ink, rule, no) -> None:
    from . import render as R
    k, pad = len(words), 0.14
    rh = span / k                                          # rows of one height: the size steps down until the longest fits, then
    for z in (18, 16, 15, 14, 13, 12):                     # the rows share the span by need
        need = [R._need([{"text": t, "size": z}], w - 0.7, 0.94) + pad for t in words]
        if max(need) <= rh or sum(max(nd, 0.5) for nd in need) <= span:
            break
    rows = [rh] * k if max(need) <= rh else [max(nd, 0.5) * span / max(span, sum(max(v, 0.5) for v in need)) for nd in need]
    R._rule(sl, x, y, w, rule, 0.5, "ov_CoverSecRuleTop")
    for i, t in enumerate(words):
        R._write(R._box(sl, x, y, 0.62, rows[i], f"ov_CoverSecNo{i + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": f"{i + 1:02d}", "size": 20, "bold": True, "heading": True, "numbers": False, "color": no}])
        R._write(R._box(sl, x + 0.7, y, w - 0.7, rows[i], f"ov_CoverSec{i + 1}", MSO_ANCHOR.MIDDLE), [{"text": t, "size": z, "numbers": False, "color": ink}])
        y += rows[i]
        R._rule(sl, x, y, w, rule, 0.5, f"ov_CoverSecRule{i + 1}" if i < k - 1 else "ov_CoverSecRuleEnd")


def _figures(ctx, s, sl, n, figs, x, y, w, span, ink, rule, no) -> None:
    from . import render as R
    rh = span / len(figs)
    z = int(min([40, rh * 32] + [40 * w / R._need_w(_plain(m["value"]), 41, True) for m in figs]))
    R._rule(sl, x, y, w, rule, 0.5, "CoverMetricRuleTop")
    for i, m in enumerate(figs):
        said = [{"text": _plain(m.get("label")), "size": 16 if len(figs) < 4 else 14, "numbers": False, "color": ink}]
        vh, lh = z * 1.15 / 72, R._need(said, w, 0.94) if said[0]["text"] else 0
        at = y + (rh - vh - lh) / 2
        R._write(R._box(sl, x, at, w, vh, f"role_numeral_CoverMetric{i + 1}"),
                 [{"text": _plain(m["value"]), "size": z, "bold": True, "heading": True, "numbers": False, "color": no}])
        ctx.track(n, str(m["value"]), m.get("prov") or s.get("title_prov"))
        if lh:
            R._write(R._box(sl, x, at + vh, w, lh, f"CoverMetricLabel{i + 1}"), said)
        y += rh
        R._rule(sl, x, y, w, rule, 0.5, f"CoverMetricRule{i + 1}" if i < len(figs) - 1 else "CoverMetricRuleEnd")


# ------------------------------------------------------------------ section pages
def section(ctx, s, sl, n) -> None:
    """The page that opens a section: its number once and large, its name, what it shows. All section pages of a deck share one design.
    No footer: it is not a content page."""
    from . import chrome as CH
    from . import render as R
    title = _plain(s.get("title"))
    no = CH.section_no(s, ctx)
    num = f"{int(no):02d}" if no.isdigit() else no
    secs = [x for x in (s.get("sections") or getattr(ctx, "sections", None) or []) if isinstance(x, dict) and x.get("title")]
    claim = _plain(next((x.get("detail") for x in secs if str(x.get("no")) == no and x.get("detail")), ""))
    if claim.lower().rstrip(".") == title.lower().rstrip("."):
        claim = ""                                         # a section named after its one page says it once
    firm = str(CH._brand().get("firm") or "").strip()
    want = str(s.get("section_style") or "")
    style = want if want in SECTIONS else (getattr(ctx, "look", None) or {}).get("section") or "bar"
    if style == "map" and not (2 <= len(secs) <= 7 and any(str(x.get("no")) == no for x in secs)):
        style = "split"                                    # a list of one section is no map
    if firm:
        style = "bar"                                      # the firm's name stands behind its section pages
    for ph in list(sl.placeholders):
        if ph.placeholder_format.idx == 1:
            ph._element.getparent().remove(ph._element)
    a = _Art(sl, "ov_DividerArt")
    _SECTION[style](ctx, s, sl, n, a, title, num, no, claim, secs, firm)
    light = {"field": True, "half": True, "split": False}.get(style, False)
    CH.top_row(ctx, s, sl, light=light)
    ct = CH.conf_text(CH._rtl(s))
    if ct and style in ("bar", "half"):
        CH._text(sl, R.LEFT, 7.1, CH._col_right(R.LEFT + 5.0) - R.LEFT, 0.22, "ov_ChromeConfidentialFoot",
                 [{"text": ct, "size": CH.MARK_PT, "numbers": False, "color": TC.ACCENT_6}], MSO_ANCHOR.MIDDLE)


def _numeral(sl, num, x, y, w, h, z, slot, light=0.0, right=True, anchor=MSO_ANCHOR.BOTTOM, name="ov_DividerWatermark"):
    """The section's number (or the firm's name) as the largest thing on the page, behind the words."""
    from . import render as R
    from .common import text_width_in
    if not num:
        return
    f = R._font("head", True)
    while z > 60 and text_width_in(num, z, f) > 0.94 * w:
        z -= 10
    box = R._box(sl, x, y, w, h, name, anchor)
    R._write(box, [{"text": num, "size": z, "bold": True, "heading": True, "numbers": False, "line_spacing": 1.0, "color": slot,
                    "align": PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT}])
    if light:
        for r in box.text_frame.paragraphs[0].runs:
            r.font.color.brightness = light
    _behind(sl, box)


def _behind(sl, shp) -> None:
    """Behind the words, over the marks already there."""
    title = sl.shapes.title._element
    el = shp._element
    el.getparent().remove(el)
    title.addprevious(el)


def _name(ctx, s, sl, n, x, w, y, ink, claim, soft, at="m", high=3.6, rule=True, num=""):
    """Section name, a short rule and what the section shows, as one block; returns where it ends."""
    from . import render as R
    said = _plain(s.get("title"))
    f = fit_words(f"{num}. {said}" if num else said, w, R._font("head", True), (54, 48, 44, 40, 36, 32, 28), 4,
                  lambda f: f.lines * R._pitch(f.size, 1.05) / 72 <= high - 1.2)
    th = f.lines * R._pitch(f.size, 1.05) / 72
    cf = fit_words(claim, min(w, 8.4), R._font("body"), (20, 18, 16), 3) if claim else None
    ch = sub_height(cf) if cf else 0
    tall = th + (0.36 if rule else 0.12) + (0.12 + ch if cf else 0)
    top = {"m": y - tall / 2, "t": y, "b": y - tall}[at]
    set_title(ctx, s, sl, n, f, x, top, w, ink)
    yy = top + th + 0.12
    if rule:
        R._fill(sl, x, yy + 0.06, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "ov_DividerRule")
        yy += 0.24
    if cf:
        right = _edge(x + w)
        shp = R._box(sl, x, yy + 0.12, right - x, ch, "ov_DividerClaim")
        cf.write(shp.text_frame)
        shp.text_frame.margin_right = Inches(max(0.0, right - x - cf.width))
        for p in shp.text_frame.paragraphs:
            p.line_spacing = Pt(R._pitch(cf.size, 1.12))
            for r in p.runs:
                R._set_font(r, cf.size, soft)
        yy += 0.12 + ch
    return yy


def _s_bar(ctx, s, sl, n, a, title, num, no, claim, secs, firm):
    from . import render as R
    a.rect(0, 0, 0.32, H, TC.ACCENT_1, name="ov_DividerBar")
    if firm:                                               # the firm's name is the large word: the number goes before the section's
        _numeral(sl, firm, 0.6, 3.6, 12.4, 3.8, 200, TC.ACCENT_1, 0.86)
        _name(ctx, s, sl, n, R.LEFT, 10.6, 3.1, TC.TEXT_1, claim, TC.TEXT_2, num=num)
        return
    _numeral(sl, num, 7.6, 2.4, 5.4, 5.0, 330, TC.ACCENT_1, 0.78)
    _name(ctx, s, sl, n, R.LEFT, 8.6, 3.1, TC.TEXT_1, claim, TC.TEXT_2)


def _s_field(ctx, s, sl, n, a, title, num, no, claim, secs, firm):
    from . import render as R
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_DividerField")
    _numeral(sl, num, R.LEFT, 0.55, 5.0, 2.1, 130, TC.BACKGROUND_1, right=False, anchor=MSO_ANCHOR.TOP)
    _name(ctx, s, sl, n, R.LEFT, 10.4, 5.95, TC.BACKGROUND_1, claim, TC.BACKGROUND_2, "b", 3.3)
    k = len(secs) if 2 <= len(secs) <= 9 else 0            # where the deck is: one length for each section
    at = next((i for i, x in enumerate(secs) if str(x.get("no")) == no), -1)
    if not k or at < 0:
        a.rect(W - 0.9, 0, 0.9, H, TC.ACCENT_1)
        return
    z = (W + 0.06) / k
    for i in range(k):
        a.rect(i * z, H - 0.3, z - 0.06, 0.3, TC.ACCENT_1 if i == at else TC.TEXT_2, 0.0 if i == at else 0.2, f"ov_DividerPart{i + 1}")


def _s_split(ctx, s, sl, n, a, title, num, no, claim, secs, firm):
    from . import render as R
    x = R.colx24(9)
    a.rect(0, 0, x - 0.55, H, TC.TEXT_2, name="ov_DividerPanel")
    a.rect(x - 0.55, 0, 0.12, H, TC.ACCENT_1)
    _numeral(sl, num, R.LEFT, 1.9, x - 0.55 - R.LEFT - 0.3, 3.2, 190, TC.BACKGROUND_1, right=False, anchor=MSO_ANCHOR.MIDDLE)
    _name(ctx, s, sl, n, x, R.RIGHT - x, 3.5, TC.TEXT_1, claim, TC.TEXT_2)


def _s_half(ctx, s, sl, n, a, title, num, no, claim, secs, firm):
    from . import render as R
    a.rect(0, 0, W, 4.6, TC.TEXT_2, name="ov_DividerField")
    a.rect(0, 4.6, W, 0.1, TC.ACCENT_1)
    _numeral(sl, num, 8.9, 0.5, R.RIGHT - 8.9, 3.95, 220, TC.ACCENT_1, 0.4)
    _name(ctx, s, sl, n, R.LEFT, 8.6, 4.2, TC.BACKGROUND_1, "", None, "b", 3.5, rule=False)
    if claim:
        f = fit_words(claim, 9.6, R._font("body"), (22, 20, 18), 3)
        right = _edge(R.LEFT + 9.6)
        shp = R._box(sl, R.LEFT, 5.05, right - R.LEFT, sub_height(f), "ov_DividerClaim")
        f.write(shp.text_frame)
        shp.text_frame.margin_right = Inches(max(0.0, right - R.LEFT - f.width))
        for p in shp.text_frame.paragraphs:
            p.line_spacing = Pt(R._pitch(f.size, 1.12))
            for r in p.runs:
                R._set_font(r, f.size, TC.TEXT_1)


def _s_map(ctx, s, sl, n, a, title, num, no, claim, secs, firm):
    """All sections one under the other, this one open."""
    from . import render as R
    at = next(i for i, x in enumerate(secs) if str(x.get("no")) == no)
    a.rect(0, 0, W, H, TC.BACKGROUND_2, name="ov_DividerField")
    k, x, w = len(secs), R.colx24(3), 9.4
    big = 2.5 if claim else 2.0
    rh = min(1.0, (6.5 - big) / (k - 1))
    y = (H - big - rh * (k - 1)) / 2
    for i, sec in enumerate(secs):
        mark = str(sec.get("no") or i + 1)
        mark = mark.zfill(2) if mark.isdigit() else mark
        if i == at:
            a.rect(0, y, W, big, TC.TEXT_2, name="ov_DividerPanel")
            a.rect(0, y, 0.32, big, TC.ACCENT_1, name="ov_DividerBar")
            _numeral(sl, mark, R.LEFT, y, x - R.LEFT, big, 66, TC.BACKGROUND_1, right=False, anchor=MSO_ANCHOR.MIDDLE)
            _name(ctx, s, sl, n, x, R.RIGHT - x, y + big / 2, TC.BACKGROUND_1, claim, TC.BACKGROUND_2, "m", big + 0.3, rule=False)
            y += big
            continue
        z = 16 if R._need([{"text": _plain(sec["title"]), "size": 18}], w) <= rh - 0.1 and rh < 0.6 else 18 if rh >= 0.6 else 14
        R._write(R._box(sl, R.LEFT, y, x - R.LEFT, rh, f"ov_DividerNo{i + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": mark, "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1}])
        R._write(R._box(sl, x, y, w, rh, f"ov_DividerName{i + 1}", MSO_ANCHOR.MIDDLE), [{"text": _plain(sec["title"]), "size": z, "numbers": False, "color": TC.TEXT_2}])
        y += rh
        if i < k - 1 and i + 1 != at:
            R._rule(sl, R.LEFT, y, R.RIGHT - R.LEFT, TC.ACCENT_5, 0.5, f"ov_DividerLine{i + 1}")


_SECTION = {"bar": _s_bar, "field": _s_field, "split": _s_split, "half": _s_half, "map": _s_map}
