"""Build a deck exactly on the user's own slide master ("follow my template").

The normal forge path draws its own page on a copy of the master. This path does not: it picks one of the master's own
layouts for each slide (by what the slide holds and which language it is in), and puts the content INTO that layout's
placeholders: the title, the text, the chart, the table, the picture, the source line, the tracker, the figures. Nothing
is drawn on top. The theme (colours, fonts), the placeholder positions, the logo and the confidentiality tag stay the
master's own; anything meshpool adds refers to the theme (accent colours, theme fonts), never to a fixed colour or face.
The footer, date and page number of the layout are copied onto every slide (python-pptx leaves them off), so they show
as the master says, for example "Page 4".
"""
from __future__ import annotations

import copy
import datetime
import json
import re
from pathlib import Path

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from . import chart_auto as CA
from . import master_catalog as MC
from . import meaning as MG
from . import notes as NT
from .common import font_file, is_rtl, open_pptx, positive_axis_ids, wrap_lines
from .label_decimals import measured
from .sourced import cites_of
from .common import numbers as number_tokens

EMU = 914400.0
A = MC.A
P = MC.P
DIVIDERS = {"cover", "section_divider", "appendix_divider", "end"}
ACCENTS = ["accent1", "accent2", "accent3", "accent4", "accent6"]       # accent5 is kept back for negative numbers
THEME = {f"accent{i}": getattr(MSO_THEME_COLOR, f"ACCENT_{i}") for i in range(1, 7)}
THEME.update({"tx1": MSO_THEME_COLOR.TEXT_1, "bg1": MSO_THEME_COLOR.BACKGROUND_1})
NUM_CELL = re.compile(r"^\s*([(\-−+]?)\s*([$€£]?)\s*(\d[\d,]*)(\.\d+)?\s*(%|x|pp|[mMbBkK]|bn)?\s*([)]?)\s*$")


# ------------------------------------------------------------------------------------------------ text helpers
def _clean(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", str(t or "")).strip()


def _txt(v) -> str:
    if isinstance(v, dict):
        return str(v.get("text") or v.get("title") or v.get("lead") or v.get("label") or "")
    return str(v or "")


def _paras(s: dict) -> list[dict]:
    """The slide's words as paragraphs: [{"text", "level", "bold"}]."""
    out: list[dict] = []

    def add(text, level=0, bold=False):
        t = str(text or "").strip()
        if t:
            out.append({"text": t, "level": level, "bold": bold})
    for b in s.get("blocks") or []:
        if isinstance(b, dict):
            add(b.get("text") or b.get("lead"), 0, bool(b.get("text") or b.get("lead")) and bool(b.get("bullets")))
            for x in b.get("bullets") or []:
                add(_txt(x), 1)
        else:
            add(b)
    for key in ("bullets", "steps", "points"):
        for x in s.get(key) or []:
            if isinstance(x, dict):
                add(x.get("lead") or x.get("title") or x.get("text"), 0, bool(x.get("lead") or x.get("title")) and bool(x.get("text")))
                if x.get("lead") or x.get("title"):
                    add(x.get("text") or x.get("detail"), 1)
                for y in x.get("bullets") or []:
                    add(_txt(y), 1)
            else:
                add(x)
    call = s.get("callout")
    if isinstance(call, dict):
        add(call.get("text"), 0, True)
        for x in call.get("bullets") or []:
            add(_txt(x))
    for r in s.get("rows") or []:
        if isinstance(r, dict):
            for c in r.get("cells") or []:
                if isinstance(c, dict):
                    add(c.get("lead"), 0, True)
                    for x in c.get("bullets") or []:
                        add(_txt(x), 1)
    for p in s.get("parts") or []:
        if isinstance(p, dict) and not p.get("_used"):
            out += _part_paras(p)
    return out


def _part_paras(p: dict) -> list[dict]:
    """The words of one part of a grid slide (text, callout, and the takeaway or bullets a part carries). A chart, table
    or harvey part is drawn, a stats part is shown as figures (_stats_paras): neither is repeated here."""
    out: list[dict] = []
    t = p.get("type")

    def add(text, level=0, bold=False):
        s_ = str(text or "").strip()
        if s_:
            out.append({"text": s_, "level": level, "bold": bold})
    if t == "stats":
        return out
    if t in ("text", "callout") and p.get("heading"):
        add(p["heading"], 0, True)
    if t == "callout":
        add(_txt(p.get("text")), 0, True)
    for b in p.get("blocks") or []:
        if isinstance(b, dict):
            add(b.get("text") or b.get("lead"), 0, bool(b.get("bullets")))
            for x in b.get("bullets") or []:
                add(_txt(x), 1)
        else:
            add(b)
    if t == "text" and isinstance(p.get("text"), str):
        add(p["text"])
    if p.get("takeaway"):
        add(_txt(p["takeaway"]), 0, True)
    for x in p.get("bullets") or []:
        add(_txt(x), 0 if t != "text" else 0)
    return out


def _stats_paras(items: list) -> list[dict]:
    out: list[dict] = []
    for i in items:
        if isinstance(i, dict) and str(i.get("value") or "").strip():
            out.append({"text": _clean(i.get("value")), "level": 0, "bold": True, "nobullet": True})
            if str(i.get("label") or "").strip():
                out.append({"text": _clean(i.get("label")), "level": 0, "nobullet": True})
    return out


_NUM_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers_in(text: str) -> list[float]:
    out = []
    for m in _NUM_TOKEN.findall(str(text or "")):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _chart_numbers(c: dict) -> set[float]:
    """Every number the chart itself shows: its values, targets, line labels and the numbers in its category names."""
    nums: set[float] = set()
    for se in c.get("series") or []:
        for v in (se.get("values") or []) if isinstance(se, dict) else []:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.add(round(float(v), 2))
    for key in ("target", "median"):
        if isinstance(c.get(key), (int, float)):
            nums.add(round(float(c[key]), 2))
    for key in ("target_label", "title"):
        nums.update(round(x, 2) for x in _numbers_in(c.get(key)))
    vl = c.get("value_line")
    if isinstance(vl, dict):
        nums.update(round(x, 2) for x in _numbers_in(vl.get("label")))
        if isinstance(vl.get("value"), (int, float)):
            nums.add(round(float(vl["value"]), 2))
    for cat in c.get("categories") or []:
        nums.update(round(x, 2) for x in _numbers_in(cat))
    return nums


def _repeats_chart(text: str, shown: set[float]) -> bool:
    nums = _numbers_in(text)
    return bool(nums) and all(round(x, 2) in shown for x in nums)


def _panel_beside_chart(s: dict, c: dict) -> list[dict]:
    """The words beside a chart that carries headline figures: the takeaway, then at most two more lines, one style (a
    bullet each, the figure in bold), none of them restating what the chart already shows."""
    shown = _chart_numbers(c)
    cand: list[str] = []
    for i in s.get("_stats") or []:
        if isinstance(i, dict) and str(i.get("value") or "").strip():
            v, lab = _clean(i.get("value")), _clean(i.get("label"))
            if not _repeats_chart(v, shown):
                cand.append(f"**{v}** {lab}".strip())
    for d in _paras(s):
        if not _repeats_chart(d["text"], shown):
            cand.append(d["text"])
    paras = [{"text": t, "level": 0} for t in cand[:2]]
    tk = _txt(s.get("takeaway"))
    if tk.strip():
        paras = [{"text": _clean(tk), "level": 0, "bold": True}] + paras
    return paras


def _theme_font(r):
    """The theme's body font named on the run itself (a free text box or a cell has no layout to inherit it from)."""
    rPr = r._r.get_or_add_rPr()
    for e in rPr.findall(qn("a:latin")):
        rPr.remove(e)
    lat = etree.SubElement(rPr, qn("a:latin"))
    lat.set("typeface", "+mn-lt")


def _runs(p, text: str, bold: bool = False, size: float | None = None, theme: bool = False):
    """Runs for `text`, with **marked** phrases in bold; no fonts or colours: the template's styles apply."""
    text = re.sub(r"\^\w+", "", text)
    parts = re.split(r"(\*\*.+?\*\*)", text)
    for part in parts:
        if not part:
            continue
        b = part.startswith("**") and part.endswith("**") and len(part) > 4
        r = p.add_run()
        r.text = part[2:-2] if b else part
        if b or bold:
            r.font.bold = True
        if size:
            r.font.size = Pt(size)
        if theme:
            _theme_font(r)


def _rtl_fix(p, rtl: bool):
    """A right-to-left paragraph on a layout that is not right to left: direction set on the paragraph itself."""
    pPr = p._p.get_or_add_pPr()
    pPr.set("rtl", "1")
    pPr.set("algn", "r")


def _write_paras(shape, paras: list[dict], rtl_para: bool = False, size: float | None = None):
    tf = shape.text_frame
    first = True
    for d in paras:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        if first:
            for r in list(p.runs):
                r._r.getparent().remove(r._r)
        first = False
        if d.get("level"):
            p.level = min(int(d["level"]), 4)
        if d.get("nobullet"):                                  # a figure and its label read as a pair, not a list
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", "0")
            pPr.set("indent", "0")
            for e in pPr.findall(qn("a:buNone")):
                pPr.remove(e)
            etree.SubElement(pPr, qn("a:buNone"))
        _runs(p, d["text"], d.get("bold", False), d.get("size") or size, theme=not getattr(shape, "is_placeholder", True))
        if rtl_para:
            _rtl_fix(p, True)


# ------------------------------------------------------------------------------------------------ fitting
class Fit:
    def __init__(self, fonts: dict):
        self.minor = font_file(fonts.get("minor") or "Calibri")[0]
        self.major = font_file(fonts.get("major") or "Georgia")[0]

    def lines(self, text: str, w: float, size: float, major=False) -> int:
        return wrap_lines(_clean(text), max(w, 0.3), size, self.major if major else self.minor, 0.93)

    def height(self, paras: list[dict], slot, rtl=False) -> float:
        w = slot.w - 0.2 if slot.role in ("takeaway",) else slot.w
        h = 0.0
        for d in paras:
            lvl = d.get("level", 0)
            size = max(slot.size - 2 * lvl, 12.0) if slot.size >= 12 else slot.size
            n = self.lines(d["text"], w - 0.28 - 0.3 * lvl, size)
            h += n * size * 1.2 / 72 + 0.085
        return h


def _shorten_title(fit: Fit, title: str, w: float, size: float, max_lines: int) -> tuple[str, bool]:
    if fit.lines(title, w, size, True) <= max_lines:
        return title, False
    words = title.split()
    # prefer a clause boundary, then whole words
    for cut in (r"\s[:;–—-]\s", r",\s"):
        pieces = re.split(cut, title)
        while len(pieces) > 1:
            pieces.pop()
            cand = re.sub(r"[,;:\s–—-]+$", "", " ".join(pieces))
            if len(cand.split()) >= 4 and fit.lines(cand, w, size, True) <= max_lines:
                return cand, True
    while len(words) > 3 and fit.lines(" ".join(words), w, size, True) > max_lines:
        words.pop()
    return re.sub(r"[,;:\s]+$", "", " ".join(words)), True


AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _arabic_date(d: str) -> str:
    """'4 December 2026' as '4 ديسمبر 2026': a right-to-left footer keeps its date in one run of Arabic words."""
    for en, ar in zip(EN_MONTHS, AR_MONTHS):
        if en in d:
            return d.replace(en, ar)
    return d


# ------------------------------------------------------------------------------------------------ the deck
class Deck:
    def __init__(self, prs, cat: MC.Catalogue, rules: dict, date: str):
        self.prs, self.cat, self.rules, self.date = prs, cat, rules, date
        self.date_ar = _arabic_date(date)
        self.fit = Fit(cat.fonts)
        self.section = ""
        self.sec_no = 0
        self.errors: list[str] = []
        self.remarks: list[str] = []
        self.n = 0
        self.prov: dict = {}                                 # the provenance map (render_strict hands it to the checker)
        self.ctx = _Ctx(self)

    # -------------------------------------------------------------- what the slide holds
    def _prep(self, s: dict) -> dict:
        """The slide's exhibits in the shapes the layouts take: the annotations its message needs, a benchmark as a bar
        chart with its median line, a grid's chart part as the chart, its harvey, table or matrix as the table, its
        figures as the figure boxes. Nothing is invented: every number is the slide's own."""
        try:
            s = CA.annotate_slide(s)
        except Exception as e:  # noqa: BLE001 - an annotation is never worth a lost slide
            self.remarks.append(f"an annotation was skipped ({type(e).__name__})")
        parts = [dict(p) for p in s.get("parts") or [] if isinstance(p, dict)]
        b = s.get("benchmark")
        if isinstance(b, dict) and not s.get("chart"):
            charts = _benchmark_charts(b)
            if charts:
                s["chart"] = CA.auto_annotate(charts[0], s)
                s["_more_charts"] = charts[1:]
        if not s.get("chart"):
            for p in parts:
                if p.get("type") == "chart" and isinstance(p.get("chart"), dict):
                    s["chart"], p["_used"] = p["chart"], True
                    if p.get("heading") and not s.get("subtitle"):
                        s["subtitle"] = _clean(p["heading"])
                    break
        tb = s.get("table")
        if not s.get("chart") and not (isinstance(tb, dict) and tb.get("rows")):
            for p in parts:
                if p.get("type") == "harvey" and p.get("rows"):
                    s["table"], p["_used"] = _harvey_table(p), True
                    if p.get("subtitle") and not s.get("subtitle"):
                        s["subtitle"] = _clean(p["subtitle"])
                    break
                if p.get("type") == "table" and isinstance(p.get("table") or p, dict):
                    inner = p["table"] if isinstance(p.get("table"), dict) else p
                    if inner.get("rows"):
                        s["table"], p["_used"] = inner, True
                        break
            else:
                if s.get("archetype") == "challenge_matrix" and s.get("rows") and s.get("columns"):
                    s["table"] = _matrix_table(s)
                    s["rows"], s["columns"] = [], []
        stats = [i for p in parts if p.get("type") == "stats" for i in p.get("items") or [] if isinstance(i, dict)]
        if stats and not s.get("chart") and not (isinstance(s.get("table"), dict) and s["table"].get("rows")) \
                and not (s.get("metrics") or s.get("kpis")):
            s["metrics"] = [{"value": i.get("value"), "label": i.get("label")} for i in stats]
            stats = []
            for p in parts:
                if p.get("type") == "stats":
                    p["_used"] = True
        s["_stats"] = stats
        s["parts"] = parts
        first_prov = next((x for k in ("title_prov",) for x in (s.get(k) or []) if x), None)
        tk = s.get("takeaway")
        if not first_prov and isinstance(tk, dict):
            first_prov = next((x for x in (tk.get("prov") or []) if x), None)
        self.ctx.slide_prov = [first_prov] if first_prov else None
        self.ctx.slide_head, self.ctx.slide_title = _txt(s.get("subtitle")).strip(), _txt(s.get("title")).strip()
        return s

    # -------------------------------------------------------------- choosing
    def role_of(self, s: dict) -> str:
        arch = s.get("archetype")
        if arch == "cover":
            return "cover"
        if arch in ("section_divider", "appendix_divider") and not s.get("sections"):
            return "section"
        if arch == "agenda" or (arch == "section_divider" and s.get("sections")):
            return "agenda"
        if arch == "end":
            return "text"
        if s.get("quote") or arch == "quote":
            return "quote"
        if arch == "disclaimer" or s.get("legal"):
            return "disclaimer"
        c = s.get("chart") if isinstance(s.get("chart"), dict) else None
        if c and c.get("kind") not in ("stats", "bubble") and c.get("categories") and c.get("series"):
            return "chart"
        if isinstance(s.get("table"), dict) and s["table"].get("rows"):
            return "table"
        if s.get("picture") or s.get("image"):
            return "picture"
        if (s.get("metrics") or s.get("kpis")) and arch != "cover":
            return "kpi"
        cols = s.get("columns")
        if arch in ("two_column", "comparison") or (isinstance(cols, list) and len(cols) == 2):
            return "twocol"
        return "text"

    def pick(self, role: str, rtl: bool, n: int):
        order = {"chart": ("chart", "text"), "table": ("table", "text"), "kpi": ("kpi", "text"), "picture": ("picture", "text"),
                 "quote": ("quote", "text"), "disclaimer": ("disclaimer", "text"), "twocol": ("twocol", "text"),
                 "agenda": ("agenda", "text"), "section": ("section", "cover"), "cover": ("cover", "section"), "text": ("text",)}[role]
        for r in order:
            cands = self.cat.of_role(r, rtl)
            if cands:
                if r != role:
                    self.remarks.append(f"slide {n}: the template has no {role} layout; its text layout is used")
                return cands[0], r
        any_ = [lay for lay in self.cat.layouts if not lay.hidden and lay.one("title")]
        if any_:
            return any_[0], "text"
        raise ValueError("the template has no usable layout")

    # -------------------------------------------------------------- adding one slide
    def add(self, s: dict, queue: list):
        self.n += 1
        n = self.n
        s = dict(s)
        for k in ("title", "subtitle"):
            if isinstance(s.get(k), str):
                s[k] = _clean(s[k])
        if isinstance(s.get("source"), str):
            s["source"] = {"text": s["source"]}
        s = self._prep(s)
        role = self.role_of(s)
        words = " ".join([str(s.get("title") or ""), " ".join(d["text"] for d in _paras(s)), _txt(s.get("takeaway"))])
        rtl = bool(self.rules.get("arabic_on_ar", True)) and is_rtl(words)
        info, got = self.pick(role, rtl, n)
        role = got
        if rtl and not info.rtl:
            self.remarks.append(f"slide {n}: Arabic text, but the template has no right-to-left {role} layout")
        sl = self.prs.slides.add_slide(info.layout)
        from . import chartforms as CF, component as CO
        CF.THEME.set(CO.target_theme(sl))                 # chart labels read on the company's own colours
        arch = s.get("archetype") or role
        sl._element.find(qn("p:cSld")).set("name", f"arch:{arch} node:{s.get('node', '')} density:balanced strict:{role}")
        bypos = {}
        for ph in sl.placeholders:
            bypos[ph.placeholder_format.idx] = ph
        used: set = set()
        rtl_para = rtl and not info.rtl
        title_slot = info.one("title")
        title = s.get("title")
        if role == "section":
            self.sec_no += 1
            self.section = _clean(title)
        if title_slot is not None and title:
            t, cut = _shorten_title(self.fit, _clean(title), title_slot.w, title_slot.size, int(self.rules.get("title_max_lines", 2)))
            if self.rules.get("title_no_period", True):
                t = t.rstrip(".")
            if cut:
                self.remarks.append(f"slide {n}: the title was shortened to fit {self.rules.get('title_max_lines', 2)} lines; in full: {_clean(title)}")
            ph = bypos.get(title_slot.idx)
            if ph is not None:
                _write_paras(ph, [{"text": t}], rtl_para)
                used.add(title_slot.idx)
        getattr(self, f"_fill_{role}")(s, sl, info, bypos, used, n, queue, rtl_para)
        self._common(s, sl, info, bypos, used, n, role)
        self._clean_empty(sl, used)
        self._footers(sl, info, n)
        if s.get("notes"):
            NT.write(sl, s["notes"], NT.WORDS)
        return sl

    # -------------------------------------------------------------- fills
    def _fill_cover(self, s, sl, info, bypos, used, n, queue, rtl_para):
        for role, text in (("subtitle", s.get("subtitle")), ("dateline", s.get("date"))):
            slot = info.one(role)
            if slot and text and slot.idx in bypos:
                _write_paras(bypos[slot.idx], [{"text": _clean(text)}], rtl_para)
                used.add(slot.idx)

    def _fill_section(self, s, sl, info, bypos, used, n, queue, rtl_para):
        slot = info.one("secno")
        if slot and slot.idx in bypos:
            _write_paras(bypos[slot.idx], [{"text": f"{self.sec_no:02d}"}], False)
            used.add(slot.idx)

    def _fill_agenda(self, s, sl, info, bypos, used, n, queue, rtl_para):
        items = [_clean(_txt(x)) for x in s.get("items") or s.get("sections") or []]
        slot = info.one("agenda")
        if slot and slot.idx in bypos and items:
            _write_paras(bypos[slot.idx], [{"text": i} for i in items[:8]], rtl_para)
            used.add(slot.idx)

    def _body_into(self, slot, paras, bypos, used, n, queue, s, rtl_para, carry=True):
        """Paragraphs into a text placeholder; what does not fit goes on a continuation slide."""
        if slot is None or slot.idx not in bypos or not paras:
            return paras
        keep, rest, h = [], [], 0.0
        room = slot.h
        if sum(self.fit.height([d], slot) for d in paras) > room:   # a step or two smaller before a continuation
            floor = max(float(self.rules.get("min_font") or 12), slot.size * 0.78)   # slide that holds one line
            z = float(slot.size) - 1
            while z >= floor:
                sh = copy.copy(slot)
                sh.size = z
                if sum(self.fit.height([d], sh) for d in paras) <= room:
                    _write_paras(bypos[slot.idx], [dict(d, size=d.get("size") or max(z - 2 * int(d.get("level") or 0),
                                                                                      12.0)) for d in paras], rtl_para)
                    used.add(slot.idx)
                    return []
                z -= 1
        for d in paras:
            hh = self.fit.height([d], slot)
            if keep and h + hh > room:
                rest.append(d)
            elif not keep or h + hh <= room:
                keep.append(d)
                h += hh
            else:
                rest.append(d)
        _write_paras(bypos[slot.idx], keep, rtl_para)
        used.add(slot.idx)
        return rest

    def _more(self, s, rest_paras, queue, n, key="blocks"):
        if rest_paras and len(queue) < 40:
            title = _clean(s.get("title"))
            cont = {k: v for k, v in s.items() if k not in ("blocks", "bullets", "steps", "points", "rows", "callout", "notes", "chart", "table",
                                                              "takeaway", "metrics", "kpis", "columns", "footnotes")}
            cont["title"] = title if re.search(r"\(continued\)$", title) else f"{title} (continued)"
            cont["blocks"] = [{"text": d["text"], "bullets": []} for d in rest_paras]
            cont["archetype"] = "argument_only"
            queue.insert(0, cont)
            self.errors.append(f"slide {n}: text carried to a continuation slide (more than one slide holds)")

    def _fill_text(self, s, sl, info, bypos, used, n, queue, rtl_para):
        paras = _paras(s)
        slot = info.one("body") or info.one("left")
        tk = _txt(s.get("takeaway"))
        if tk.strip():
            paras += [{"text": _clean(tk), "level": 0, "bold": True}]
        self._more(s, self._body_into(slot, paras, bypos, used, n, queue, s, rtl_para), queue, n)

    def _fill_twocol(self, s, sl, info, bypos, used, n, queue, rtl_para):
        cols = s.get("columns")
        if isinstance(cols, list) and len(cols) == 2:
            groups = [_paras(c) if isinstance(c, dict) else [{"text": _txt(x), "level": 0} for x in (c if isinstance(c, list) else [c])] for c in cols]
        else:
            blocks = [b for b in s.get("blocks") or [] if isinstance(b, dict)]
            if len(blocks) >= 2:
                groups = [_paras({"blocks": blocks[:1]}), _paras({"blocks": blocks[1:]})]
            else:
                allp = _paras(s)
                half = (len(allp) + 1) // 2
                groups = [allp[:half], allp[half:]]
        for role, grp in (("left", groups[0]), ("right", groups[1])):
            rest = self._body_into(info.one(role), grp, bypos, used, n, queue, s, rtl_para)
            if rest:
                self.errors.append(f"slide {n}: {role} column is longer than its area; {len(rest)} lines left out")

    def _fill_kpi(self, s, sl, info, bypos, used, n, queue, rtl_para):
        mets = [m for m in (s.get("metrics") or s.get("kpis") or []) if isinstance(m, dict) and str(m.get("value") or "").strip()]
        slots = info.get("kpi")
        for m, slot in zip(mets, slots):
            if slot.idx in bypos:
                val = _clean(m.get("value"))
                size = float(slot.size)                          # a long figure ("$701m - $841m") steps down to fit its box
                while size > 24 and self.fit.lines(val, slot.w - 0.3, size, True) > 1:
                    size -= 2
                _write_paras(bypos[slot.idx], [{"text": val, "level": 0, "size": size if size < slot.size else None},
                                               {"text": _clean(m.get("label") or ""), "level": 1}], rtl_para)
                used.add(slot.idx)
        if len(mets) > len(slots):
            left = mets[len(slots):]
            NT.moved(s, "; ".join(f"{_clean(m.get('value'))} {_clean(m.get('label') or '')}" for m in left))
            self.remarks.append(f"slide {n}: only {len(slots)} figures fit the layout; {len(left)} went to the speaker notes")
        paras = _paras(s)
        tk = _txt(s.get("takeaway"))
        if tk.strip():
            paras = [{"text": _clean(tk), "level": 0, "bold": True}] + paras
        self._more(s, self._body_into(info.one("body"), paras, bypos, used, n, queue, s, rtl_para), queue, n)

    def _fill_quote(self, s, sl, info, bypos, used, n, queue, rtl_para):
        q = s.get("quote")
        text = _txt(q) if q else _txt((s.get("blocks") or [""])[0])
        by = (q.get("by") or q.get("attribution") or "") if isinstance(q, dict) else str(s.get("attribution") or "")
        for role, val in (("quote", text), ("attrib", by)):
            slot = info.one(role)
            if slot and val and slot.idx in bypos:
                _write_paras(bypos[slot.idx], [{"text": _clean(val)}], rtl_para)
                used.add(slot.idx)

    def _fill_disclaimer(self, s, sl, info, bypos, used, n, queue, rtl_para):
        legal = s.get("legal")
        paras = [{"text": _clean(t)} for t in (legal if isinstance(legal, list) else [legal]) if t] if legal else _paras(s)
        slot = info.one("legal")
        if slot and slot.idx in bypos:
            _write_paras(bypos[slot.idx], paras, rtl_para)
            used.add(slot.idx)

    def _fill_picture(self, s, sl, info, bypos, used, n, queue, rtl_para):
        pic = s.get("picture") or s.get("image")
        path = pic.get("path") if isinstance(pic, dict) else pic
        slot = info.one("picture")
        if slot and slot.idx in bypos and path and Path(str(path)).exists():
            gf = bypos[slot.idx].insert_picture(str(path))
            gf._element.nvPicPr.cNvPr.set("descr", _clean((pic.get("alt") if isinstance(pic, dict) else "") or s.get("title") or "Picture"))
            used.add(slot.idx)
        self._more(s, self._body_into(info.one("body"), _paras(s), bypos, used, n, queue, s, rtl_para), queue, n)

    def _fill_chart(self, s, sl, info, bypos, used, n, queue, rtl_para):
        slot = info.one("chart")
        c = dict(s["chart"])
        if slot and slot.idx in bypos:
            gf = self._chart_into(bypos[slot.idx], slot, c, sl, n, s)
            k_ = c.get("kind") or "column"                    # the kind really drawn, for the visual graph
            self.drawn = getattr(self, "drawn", {})
            self.drawn.setdefault(str(n), []).append(k_ if k_ in KINDS or k_ == "waterfall" else "column")
            if gf is not None:
                gf._element.find(f".//{qn('p:cNvPr')}").set("descr", f"Chart: {_clean(s.get('title'))}")
            used.add(slot.idx)
        if s.get("_stats"):
            paras = _panel_beside_chart(s, c)
        else:
            paras = _paras(s)
            tk = _txt(s.get("takeaway"))
            if tk.strip():
                paras = [{"text": _clean(tk), "level": 0, "bold": True}] + paras
        if s.get("subtitle"):                                  # what the chart measures, in its unit and period
            paras = [{"text": _clean(s["subtitle"]), "level": 0, "nobullet": True}] + paras
        tslot = info.one("takeaway") or info.one("body")
        rest = self._body_into(tslot, paras, bypos, used, n, queue, s, rtl_para)
        if rest:
            NT.moved(s, "; ".join(d["text"] for d in rest))
            self.remarks.append(f"slide {n}: {len(rest)} lines did not fit beside the chart and went to the speaker notes")
        for more in s.get("_more_charts") or []:               # a benchmark's other measures follow on their own slides
            if len(queue) < 40:
                cont = {k: v for k, v in s.items() if k not in ("chart", "_more_charts", "benchmark", "notes", "bullets", "takeaway",
                                                                  "footnotes", "parts", "_stats")}
                cont.update(chart=more, title=_clean(s.get("title")) + " (continued)" if "(continued)" not in _clean(s.get("title"))
                            else _clean(s.get("title")), archetype="bar_takeaway", subtitle=more.get("_title", ""))
                queue.insert(0, cont)

    def _chart_into(self, ph, slot, c: dict, sl, n: int, s: dict):
        """The chart in the layout's chart box. Column, bar, stacked and line charts (and the diverging bar and histogram)
        go through the annotation drawing (chartforms), so a growth arrow, a difference arrow, a value line or a
        callout is drawn on them; a waterfall is a real waterfall; a pie keeps the plain chart. Colours are the
        template's accents in its order, brick only on negatives; every annotation is a theme-coloured shape."""
        from . import chartextra as CX
        from . import chartforms as CF
        kind = c.get("kind") or "column"
        c["_head"], c["_title"] = getattr(self.ctx, "slide_head", None), getattr(self.ctx, "slide_title", None)
        neg = self.rules.get("negative_accent")
        order = [a for a in ACCENTS if a != neg] if neg else ["accent1", "accent2", "accent3", "accent4", "accent5", "accent6"]
        c["_palette"] = [THEME[a] for a in order]
        c["_no_preset"] = True
        c["_context_color"] = THEME["accent6"] if "accent6" != neg else THEME["accent4"]
        if neg:
            c["_neg_color"] = THEME[neg]
        c["_unit_fmt"] = _unit_fmt(c.get("unit"))
        c["style"] = "classic"
        if self.ctx.slide_prov and not c.get("prov"):
            c["prov"] = self.ctx.slide_prov
        if kind == "waterfall":
            return _waterfall(ph, c, self.rules, self.ctx, n)
        if kind == "range" and len(c.get("series") or []) >= 2:   # a football field: the renderer's own, in the
            from . import render as R                              # layout's chart box, in the template's theme
            frame = R._range_chart(self.ctx, sl, n, c, slot.x, slot.y, slot.w, slot.h, "Chart")
            ph._element.getparent().remove(ph._element)
            return frame
        if kind in CX.DRAWN_EXTRA:
            frame = CF.draw(self.ctx, sl, n, c, slot.x, slot.y, slot.w, slot.h, "Chart")
            ph._element.getparent().remove(ph._element)
            return frame
        if kind in CF.NATIVE or kind in CX.NATIVE_EXTRA:
            try:
                gf = CF.draw(self.ctx, sl, n, c, slot.x, slot.y, slot.w, slot.h, "Chart")
            except Exception as e:  # noqa: BLE001 - the plain chart still carries the figures
                self.remarks.append(f"slide {n}: the chart annotations were left out ({type(e).__name__}: {e})")
                return _add_chart(ph, c, self.rules, self.fit)
            _graft(ph, gf)
            return gf
        if kind not in KINDS:
            self.remarks.append(f"slide {n}: a {kind} chart is drawn as columns on a company template")
        return _add_chart(ph, c, self.rules, self.fit)

    def _fill_table(self, s, sl, info, bypos, used, n, queue, rtl_para):
        t = s["table"]
        slot = info.one("table")
        note = [{"text": _clean(_txt(s.get("takeaway"))), "level": 0, "bold": True}] if _txt(s.get("takeaway")).strip() else []
        note += _paras(s)
        if s.get("subtitle"):
            note = [{"text": _clean(s["subtitle"]), "level": 0}] + note
        if slot and slot.idx in bypos:
            box_h = 0.0
            if note:
                paras_ = [dict(p, nobullet=True) for p in note]
                st = type("S", (), {"w": slot.w - 0.5, "size": 14.0, "role": "body"})
                box_h = min(self.fit.height(paras_, st) + 0.3, 0.26 * slot.h)
                if len(t.get("rows") or []) > 6:                 # a long table keeps its rows; the note takes what is left
                    box_h = min(box_h, 0.4)
            gf, left, marks = _add_table(bypos[slot.idx], slot, t, self.rules, self.cat.table_style, self.fit, rtl_para or info.rtl,
                                  keep=slot.h - (box_h + 0.2 if note else 0.0), head=(getattr(self.ctx, "slide_head", ""), getattr(self.ctx, "slide_title", "")))
            gf._element.nvGraphicFramePr.cNvPr.set("descr", f"Table: {_clean(s.get('title'))}")
            used.add(slot.idx)
            if note:
                self._note_below(s, sl, info, slot, gf.top / EMU + gf.height / EMU, note, n, rtl_para or info.rtl)
            if left and len(queue) < 40:
                cont = dict(s, title=(_clean(s.get("title")) if "(continued)" in _clean(s.get("title")) else _clean(s.get("title")) + " (continued)"),
                            table=dict(t, rows=left, _marks=marks), notes="")
                queue.insert(0, cont)
                self.errors.append(f"slide {n}: rows carried to a continuation slide (content longer than one slide)")

    def _note_below(self, s, sl, info, slot, y0, paras, n, rtl):
        """The takeaway, bullets and next step of a table slide, in a plain text box in the free part of the table area
        (under the table, over the footnote): theme font, 16 pt down to 12, no fill. The layout has no box for them."""
        foot = info.one("footnote") or info.one("source")
        y1 = (foot.y if foot else slot.y + slot.h) - 0.08
        top = y0 + 0.2
        size = 16.0
        h = y1 - top - 0.3                                   # room for the words; the box adds its own margins
        paras = [dict(p, nobullet=True) for p in paras]
        inner = slot.w - 0.5
        while size > 12 and self.fit.height(paras, type("S", (), {"w": inner, "size": size, "role": "body"})) > h:
            size -= 1
        keep, used_h = [], 0.0
        for d in paras:
            hh = self.fit.height([d], type("S", (), {"w": inner, "size": size, "role": "body"}))
            if used_h + hh > h and keep:
                continue
            keep.append(d)
            used_h += hh
        dropped = [d for d in paras if d not in keep]
        if h < 0.25 or not keep:
            NT.moved(s, "; ".join(d["text"] for d in paras))
            self.remarks.append(f"slide {n}: there was no room under the table; its words went to the speaker notes")
            return
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.enum.shapes import MSO_SHAPE
        tb = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(slot.x), Inches(top), Inches(slot.w), Inches(min(h + 0.3, used_h + 0.3)))
        tb.name = "ov_TableTakeaway"                        # the template's emphasis panel: light fill, no outline
        tb.shadow.inherit = False
        tb.fill.solid()
        tb.fill.fore_color.theme_color = MSO_THEME_COLOR.BACKGROUND_2
        tb.line.fill.background()
        st_ = tb._element.find(qn("p:style"))
        if st_ is not None:
            tb._element.remove(st_)
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.25)
        tf.margin_top = tf.margin_bottom = Inches(0.12)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _write_paras(tb, keep, rtl, size)
        for p_ in tf.paragraphs:
            if not rtl:
                p_.alignment = PP_ALIGN.LEFT
            for r_ in p_.runs:
                rp = r_._r.get_or_add_rPr()
                if rp.find(qn("a:solidFill")) is None:
                    sf = etree.SubElement(rp, qn("a:solidFill"))
                    etree.SubElement(sf, qn("a:schemeClr")).set("val", "tx1")
                    rp.remove(sf)
                    rp.insert(0, sf)
        if dropped:
            NT.moved(s, "; ".join(d["text"] for d in dropped))
            self.remarks.append(f"slide {n}: {len(dropped)} lines did not fit under the table and went to the speaker notes")

    # -------------------------------------------------------------- source, footnotes, tracker
    def _common(self, s, sl, info, bypos, used, n, role):
        notes = [_clean(x if isinstance(x, str) else _txt(x)) for x in s.get("footnotes") or []]
        notes = [x for x in notes if x]
        src = s.get("source") if isinstance(s.get("source"), dict) else {}
        text = _clean(src.get("text"))
        prefix = self.rules.get("source_prefix") or "Source:"
        needs = role in ("chart", "table") or bool(text)
        fslot = info.one("footnote")
        sslot = info.one("source")
        if notes and fslot and fslot.idx in bypos:
            _write_paras(bypos[fslot.idx], [{"text": f"{i + 1}. {x}" if len(notes) > 1 else x} for i, x in enumerate(notes[:3])], False)
            used.add(fslot.idx)
            notes = []
        if sslot is not None and sslot.idx in bypos and (needs or notes):
            if text:
                if not re.match(r"(?i)^(source|sources|المصدر)\b", text):
                    text = ("المصدر: " if is_rtl(text) else prefix + " ") + text
            elif role in ("chart", "table"):
                text = prefix + " to be added"
                self.errors.append(f"slide {n}: no source was given for this {role}; the source line says it is to be added")
            if notes and text:
                text += "  Note: " + " ".join(notes)
            if text:
                _write_paras(bypos[sslot.idx], [{"text": text}], False)
                used.add(sslot.idx)
        elif notes:
            NT.moved(s, "; ".join(notes))
        tslot = info.one("tracker")
        if tslot is not None and tslot.idx in bypos and role not in ("cover", "section"):
            trail = _clean(s.get("tracker") or s.get("subsection") or "")
            parts = [p for p in (self.section, trail) if p]
            if parts:
                _write_paras(bypos[tslot.idx], [{"text": " > ".join(parts)}], False)
                used.add(tslot.idx)

    def _clean_empty(self, sl, used):
        for ph in list(sl.placeholders):
            idx = ph.placeholder_format.idx
            if idx in used:
                continue
            ph._element.getparent().remove(ph._element)

    # -------------------------------------------------------------- footers
    def _footers(self, sl, info, n):
        tree = sl.shapes._spTree
        nid = max([int(e.get("id", "0")) for e in tree.iter(qn("p:cNvPr"))] + [1])
        for role in ("dt", "ftr", "sldnum"):
            slot = info.one(role)
            if slot is None:
                continue
            sp = copy.deepcopy(slot.element)
            nid += 1
            sp.find(f".//{qn('p:cNvPr')}").set("id", str(nid))
            sppr = sp.find(qn("p:spPr"))
            for ch in list(sppr):
                sppr.remove(ch)                                  # the position is the layout's (and the master's)
            body = sp.find(qn("p:txBody"))
            bp = body.find(qn("a:bodyPr"))
            for k in list(bp.attrib):
                del bp.attrib[k]
            for ch in list(bp):
                bp.remove(ch)
            ls = body.find(qn("a:lstStyle"))
            for ch in list(ls):
                ls.remove(ch)
            if role == "dt":
                date = self.date_ar if slot.rtl else self.date
                for p in body.findall(qn("a:p")):
                    body.remove(p)
                p = etree.SubElement(body, qn("a:p"))
                r = etree.SubElement(p, qn("a:r"))
                etree.SubElement(r, qn("a:rPr"), lang="en-US")
                etree.SubElement(r, qn("a:t")).text = date
            elif role == "sldnum":
                for t in body.iter(qn("a:fld")):
                    t.find(qn("a:t")).text = str(n)
            tree.append(sp)


class _Ctx:
    """The part of the renderer's context the chart drawing (chartforms) needs, for a deck built on a company template:
    it writes each number a chart annotation shows into the deck's provenance map, as the renderer's own context does."""

    def __init__(self, deck):
        self.deck = deck
        self.slide_prov = None

    def track(self, n, text, prov):
        ids = [p for p in (prov or []) if p]
        if not text or not ids:
            return
        for raw, _, _ in number_tokens(re.sub(r"\*\*|\^\w+", "", str(text))):
            for i in dict.fromkeys(ids):
                self.deck.prov.setdefault(str(n), []).append({"text": raw, "prov": i})


def _graft(ph, gf) -> None:
    """The drawn chart becomes the placeholder's own frame: it takes the placeholder's identity and the placeholder goes."""
    nv = gf._element.nvGraphicFramePr.nvPr
    phe = ph._element.find(f".//{qn('p:ph')}")
    if phe is not None:
        nv.insert(0, copy.deepcopy(phe))
    ph._element.getparent().remove(ph._element)


def _unit_fmt(unit) -> tuple[str, str] | None:
    u = (unit or "").strip()
    if u in ("$", "$m", "$mm", "$bn", "£", "€", "£m", "€m"):
        return u[0], {"$m": "m", "$mm": "mm", "$bn": "bn", "£m": "m", "€m": "m"}.get(u, "")
    if u in ("%", "x", "pp"):
        return "", " pp" if u == "pp" else u
    return None


def _benchmark_charts(b: dict) -> list[dict]:
    """A benchmark slide's measures as bar charts (one per measure): the subject highlighted, the median as a line."""
    comps = [_clean(_txt(x)) for x in b.get("companies") or []]
    names = [comps[i] for i in b.get("highlight") or [] if isinstance(i, int) and 0 <= i < len(comps)]
    out = []
    for p in b.get("panels") or []:
        if not isinstance(p, dict):
            continue
        vals = p.get("values") or []
        keep = [j for j in range(min(len(comps), len(vals))) if isinstance(vals[j], (int, float)) and not isinstance(vals[j], bool)]
        if len(keep) < 2:
            continue
        unit = str(p.get("unit") or "")
        c = {"kind": "bar", "categories": [comps[j] for j in keep],
             "series": [{"name": _clean(p.get("title") or "Value"), "values": [vals[j] for j in keep]}],
             "unit": unit, "_title": _clean(p.get("title") or "")}
        if isinstance(p.get("decimals"), int):
            c["decimals"] = p["decimals"]
        if names:
            c["highlight_categories"] = [x for x in names if x in c["categories"]]
        med = p.get("median")
        if isinstance(med, (int, float)) and not isinstance(med, bool):
            dec = c.get("decimals", 0 if all(abs(v - round(v)) < 1e-9 for v in c["series"][0]["values"]) else 1)
            sfx = {"%": "%", "x": "x", "pp": " pp"}.get(unit.strip().lower(), "")
            c["value_line"] = {"value": med, "label": f"Median {med:,.{dec}f}{sfx}"}
        out.append(c)
    if out and out[0].get("_title"):
        out[0] = dict(out[0])
    return out


def _harvey_table(p: dict) -> dict:
    """A harvey grid (options against criteria, scored 0 to n) as a table: filled and empty discs, and the score."""
    crit = [_clean(x) for x in p.get("criteria") or []]
    rows = [r for r in p.get("rows") or [] if isinstance(r, dict)]
    top = max([int(v) for r in rows for v in r.get("scores") or [] if isinstance(v, (int, float))] + [4])
    out = []
    for r in rows:
        sc = [v for v in r.get("scores") or []]
        cells = [_clean(r.get("label") or "")]
        for j in range(len(crit)):
            v = sc[j] if j < len(sc) and isinstance(sc[j], (int, float)) else None
            cells.append("" if v is None else "\u25cf" * int(round(v)) + "\u25cb" * (top - int(round(v))) + f"  {int(round(v))}")
        out.append(cells)
    return {"columns": [""] + crit, "rows": out}


def _matrix_table(s: dict) -> dict:
    """A challenge matrix (a label and two or three cells a row) as a table with the matrix's own column headings."""
    cols = [_clean(c) for c in s.get("columns") or []]
    rows = []
    for r in s.get("rows") or []:
        if not isinstance(r, dict):
            continue
        cells = [_clean(r.get("label") or "")]
        for c in r.get("cells") or []:
            if isinstance(c, dict):
                bl = [_clean(_txt(x)) for x in c.get("bullets") or []]
                cells.append(_clean(c.get("lead") or "") + (" " + "; ".join(bl) if bl else ""))
        rows.append(cells)
    width = max([len(r) for r in rows] + [len(cols)])
    cols = (cols + [""] * width)[:width]
    return {"columns": cols, "rows": [(r + [""] * width)[:width] for r in rows]}


def _waterfall(ph, c: dict, rules: dict, ctx, n: int):
    """A real waterfall: floating bars on an invisible base, each bar spanning the running total before and after its
    step; start, subtotal and end bars stand on zero. Increases in the first accent, decreases in the template's colour
    for negatives, totals in the third accent, the highlighted step in the second; each bar labelled with its signed
    value. A native stacked column chart (editable data)."""
    from . import chartforms as CF
    from . import render as R
    series = [x for x in c.get("series") or [] if isinstance(x, dict)]
    cats = [_clean(x) for x in c.get("categories") or []]
    vals = [float(v or 0) for v in series[0]["values"]]
    totals, _ = R._wf_totals(vals)
    spans, run = [], 0.0
    for i, v in enumerate(vals):
        if i in totals:
            spans.append((min(0.0, v), max(0.0, v)))
            run = v if i < len(vals) - 1 else run
        else:
            spans.append((min(run, run + v), max(run, run + v)))
            run += v
    base, above, below = [], [], []
    for lo, hi in spans:
        if lo >= 0:
            base.append(lo), above.append(hi - lo), below.append(None)
        elif hi <= 0:
            base.append(hi), above.append(None), below.append(lo - hi)
        else:
            base.append(None), above.append(hi), below.append(lo)
    dec = c.get("decimals")
    dec = int(dec) if isinstance(dec, int) else (0 if all(abs(v - round(v)) < 1e-9 for v in vals) else 1)
    uf = c.get("_unit_fmt") or ("", "")
    cd = CategoryChartData(number_format="#,##0" + ("." + "0" * dec if dec else ""))
    cd.categories = cats
    cd.add_series("Base", base)
    cd.add_series("Value", above)
    cd.add_series("Value below zero", below)
    gf = ph.insert_chart(XL_CHART_TYPE.COLUMN_STACKED, cd)
    positive_axis_ids(gf.chart)
    ch = gf.chart
    ch.has_title = False
    ch.has_legend = False
    ch.font.size = Pt(max(12, float(rules.get("min_font") or 12)))
    plot = ch.plots[0]
    plot.gap_width = 45
    plot.overlap = 100
    plot.has_data_labels = False
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = False
    va.has_minor_gridlines = False
    ca.has_major_gridlines = False
    va.visible = False
    from pptx.enum.chart import XL_TICK_LABEL_POSITION
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ca.tick_labels.font.size = Pt(max(12, float(rules.get("min_font") or 12)))
    s_base, s_up, s_down = plot.series
    s_base.format.fill.background()
    s_base.format.line.fill.background()
    for se in (s_up, s_down):                              # labels are on for the series; each point carries its own text
        dls = se.data_labels
        dls.show_value = True
        dls.font.size = Pt(max(12, float(rules.get("min_font") or 12)))
        dls.position = XL_LABEL_POSITION.CENTER
    neg = rules.get("negative_accent")
    bad = not neg and MG.bridge_falls(c, getattr(ctx, "slide_head", None) or "")      # what pulled a profit down: red
    colours = {"up": THEME["accent1"], "down": MG.RED if bad else THEME[neg] if neg else THEME["accent6"], "total": THEME["accent3"],
               "hl": THEME["accent2"]}
    hl = {str(x) for x in c.get("highlight_categories") or []}
    size = max(12, float(rules.get("min_font") or 12))
    plot_h = 3.6
    top = max([hi for _, hi in spans] + [0.0])
    low = min([lo for lo, _ in spans] + [0.0])
    for j, v in enumerate(vals):
        tot = j in totals
        col = colours["hl"] if cats[j] in hl else colours["total"] if tot else colours["up"] if v >= 0 else colours["down"]
        lo, hi = spans[j]
        for se in (s_up, s_down):
            f = se.points[j].format
            MG.fill(f.fill, col)
        num = f"{uf[0]}{abs(v):,.{dec}f}{uf[1]}"
        text = ("\u2212" + num if v < 0 else num) if tot else ("+" if v >= 0 else "\u2212") + num
        lab_se = s_up if hi > 0 or lo == hi else s_down
        thin = (hi - lo) / max(1e-9, top - low) * plot_h < 0.32
        dark = thin or col in (colours["hl"], THEME["accent4"], THEME["accent6"])
        CF._point_text(lab_se.points[j], text, size, THEME["tx1"] if dark else THEME["bg1"], False, XL_LABEL_POSITION.CENTER)
        ctx.track(n, text, c.get("prov"))
    return gf


# ------------------------------------------------------------------------------------------------ charts
KINDS = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED, "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
         "stacked_bar": XL_CHART_TYPE.BAR_STACKED, "line": XL_CHART_TYPE.LINE_MARKERS, "area": XL_CHART_TYPE.AREA,
         "pie": XL_CHART_TYPE.PIE, "doughnut": XL_CHART_TYPE.DOUGHNUT, "waterfall": XL_CHART_TYPE.COLUMN_CLUSTERED,
         "stacked_area": XL_CHART_TYPE.AREA_STACKED}


def _num_format(unit: str, vals) -> str:
    u = (unit or "").strip()
    dec = "0" if all(abs(v - round(v)) < 1e-9 for v in vals) and (max((abs(v) for v in vals), default=0) >= 100 or not measured(u)) else "0.0"
    core = "#,##0" if dec == "0" else "#,##0.0"
    if u in ("$", "$m", "$mm", "$bn", "£", "€", "£m", "€m"):
        sym = u[0]
        suf = {"$m": "m", "$mm": "mm", "$bn": "bn", "£m": "m", "€m": "m"}.get(u, "")
        return f'"{sym}"{core}"{suf}"' if suf else f'"{sym}"{core}'
    if u in ("%", "x", "pp"):
        return f'{core}"{u}"'
    return core


def _add_chart(shape, c: dict, rules: dict, fit: Fit):
    kind = c.get("kind") or "column"
    ct = KINDS.get(kind, XL_CHART_TYPE.COLUMN_CLUSTERED)
    series = [x for x in c.get("series") or [] if isinstance(x, dict)]
    allv = [float(v) for x in series for v in x.get("values") or [] if v is not None]
    fmt = _num_format(c.get("unit") or "", allv)
    pie = kind in ("pie", "doughnut")
    stacked = "stacked" in kind
    look = MG.read(c, str(c.get("_head") or ""), str(c.get("_title") or ""))             # status words, losses, actual and plan
    if not stacked:
        look.mark = {}
    cd = CategoryChartData(number_format=fmt)
    cd.categories = [look.cat(j, _clean(x)) if pie else _clean(x) for j, x in enumerate(c.get("categories") or [])]
    for i, x in enumerate(series):
        vals = [None if v is None else float(v) for v in x.get("values") or []]
        cd.add_series(look.name(i, _clean(x.get("name") or "")), vals)
    gf = shape.insert_chart(ct, cd)
    positive_axis_ids(gf.chart)
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(max(12, float(rules.get("min_font") or 12)))
    ch.has_legend = len(series) > 1 or pie
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    plot = ch.plots[0]
    if rules.get("data_labels", True):
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = fmt
        dl.number_format_is_linked = False
        dl.font.size = Pt(12)
        if not (stacked or pie or kind in ("area", "stacked_area", "doughnut")):
            dl.position = XL_LABEL_POSITION.ABOVE if kind == "line" else XL_LABEL_POSITION.OUTSIDE_END
        elif stacked:
            dl.position = XL_LABEL_POSITION.CENTER
    neg = rules.get("negative_accent")
    order = [a for a in ACCENTS if a != neg] if neg else ["accent1", "accent2", "accent3", "accent4", "accent5", "accent6"]
    if not pie:
        for i, ser in enumerate(plot.series):
            acc = order[i % len(order)]
            if kind == "line":
                ser.format.line.color.theme_color = THEME[acc]
                ser.format.line.width = Pt(2.25)
                ser.smooth = False
                ser.marker.format.fill.solid()
                ser.marker.format.fill.fore_color.theme_color = THEME[acc]
                ser.marker.format.line.color.theme_color = THEME[acc]
            else:
                ser.format.fill.solid()
                ser.format.fill.fore_color.theme_color = THEME[acc]
                ser.invert_if_negative = False
            look.paint(ser, i)
            if stacked:                                     # a label inside the segment reads on its colour
                sd = ser.data_labels
                sd.show_value = True
                sd.number_format = f'{fmt}" {look.mark[i]}"' if i in look.mark else fmt
                sd.number_format_is_linked = False
                sd.position = XL_LABEL_POSITION.CENTER
                sd.font.size = Pt(12)
                sd.font.color.theme_color = THEME["bg1"] if acc in ("accent1", "accent3") else THEME["tx1"]
                if i in look.fill:
                    from .chartforms import ink
                    sd.font.color.theme_color = ink(look.fill[i])
            if neg and kind not in ("line", "area", "stacked_area"):
                vals = (series[i].get("values") or []) if i < len(series) else []
                for j, v in enumerate(vals):
                    if v is not None and float(v) < 0:
                        pt = ser.points[j]
                        pt.format.fill.solid()
                        pt.format.fill.fore_color.theme_color = THEME[neg]
    else:
        ser = plot.series[0]
        for j in range(len(c.get("categories") or [])):
            pt = ser.points[j]
            pt.format.fill.solid()
            pt.format.fill.fore_color.theme_color = THEME[order[j % len(order)]]
        look.paint(ser, 0)
    if not pie:
        va, ca = ch.value_axis, ch.category_axis
        if rules.get("no_gridlines", True):
            va.has_major_gridlines = False
            va.has_minor_gridlines = False
            ca.has_major_gridlines = False
        ca.tick_labels.font.size = Pt(12)
        if rules.get("data_labels", True):
            va.visible = False                                 # the labels carry the figures
        else:
            va.tick_labels.font.size = Pt(12)
        if kind in ("bar", "stacked_bar"):
            ca.reverse_order = True
    if pie and rules.get("data_labels", True):
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    return gf


# ------------------------------------------------------------------------------------------------ tables
def _fmt_cell(v: str, decimals: int | None) -> str:
    m = NUM_CELL.match(v or "")
    if not m or decimals is None:
        return v
    neg, cur, whole, frac, suf, close = m.groups()
    try:
        float(whole.replace(",", "") + (frac or ""))
    except ValueError:
        return v
    from decimal import ROUND_HALF_UP, Decimal                 # 241.85 to one place is 241.9, as on paper: a float
    q = Decimal(whole.replace(",", "") + (frac or "")).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    body = f"{q:,.{decimals}f}"                                # rounds it to 241.8
    return f"{neg}{cur}{body}{suf or ''}{close}"


def _add_table(shape, slot, t: dict, rules: dict, style: str | None, fit: Fit, rtl: bool, keep: float | None = None,
               head: tuple = ("", "")):
    cols = [_clean(x) for x in t.get("columns") or []]
    plain = [[_clean(x) for x in r] for r in t.get("rows") or []]
    rows, marks = MG.mark_cells(cols, plain, *head, known=t.get("_marks"))
    ncols = len(cols)
    airy = len(rows) <= 6 and ncols <= 5                    # a short table is set larger, not squeezed into a strip
    row_h = (0.62 if len(rows) <= 4 else 0.52) if airy else max(0.3, 12 * 1.2 / 72 + 0.14)
    room = slot.h if keep is None else max(row_h * 2, keep)
    cap = max(1, int(room // row_h) - 1)
    rows = rows[:cap]
    dec = rules.get("table_decimals")
    numeric = []
    for j in range(ncols):
        vals = [r[j] for r in rows if j < len(r) and r[j]]
        numeric.append(j > 0 and bool(vals) and sum(bool(NUM_CELL.match(v)) for v in vals) >= 0.7 * len(vals))
    unit = _clean(t.get("unit") or "")
    for j in range(ncols):
        if rules.get("units_in_header") and unit and numeric[j] and "(" not in cols[j]:
            cols[j] = f"{cols[j]} ({unit})"
    gf = shape.insert_table(len(rows) + 1, ncols)
    tbl = gf.table
    if style:
        sid = gf._element.find(f".//{qn('a:tableStyleId')}")
        if sid is not None:
            sid.text = style
    if rtl:
        gf._element.find(f".//{qn('a:tblPr')}").set("rtl", "1")
    total = slot.w
    weights = []
    for j in range(ncols):
        longest = max([len(cols[j])] + [len(r[j]) for r in rows if j < len(r)])
        weights.append(min(max(longest, 6), 34) * (1.0 if j else 1.6))
    sw = sum(weights)
    widths = [int(Emu(int(total * EMU * w / sw))) for w in weights]
    widths[-1] += int(total * EMU) - sum(widths)
    for j, col in enumerate(tbl.columns):
        col.width = Emu(widths[j])
    size = max(14.0 if airy else 12.0, float(rules.get("min_font") or 12))
    heights = []
    for i in range(len(rows) + 1):                          # a row is as tall as its longest cell wraps
        cell_lines = [fit.lines((cols[j] if i == 0 else (rows[i - 1][j] if j < len(rows[i - 1]) else "")),
                                widths[j] / EMU - 0.2, size) for j in range(ncols)]
        heights.append(max(row_h, max(cell_lines + [1]) * size * 1.2 / 72 + 0.14))
    while len(heights) > 2 and sum(heights) > room and keep is not None:        # fewer rows rather than a table over the words
        heights.pop()
        rows.pop()
    if keep is not None and len(rows) >= 1 and sum(heights) < room:      # the table fills the area it is given
        extra = min((room - sum(heights)) / len(rows), 0.6)
        heights = [heights[0]] + [h_ + extra for h_ in heights[1:]]
    for i in range(len(rows) + 1):
        tbl.rows[i].height = Emu(int(heights[i] * EMU))
        for j in range(ncols):
            txt = cols[j] if i == 0 else (rows[i - 1][j] if j < len(rows[i - 1]) else "")
            if i and numeric[j]:
                txt = _fmt_cell(txt, dec)
            cell = tbl.cell(i, j)
            tf = cell.text_frame
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = txt
            r.font.size = Pt(size)
            _theme_font(r)
            if numeric[j]:
                p.alignment = PP_ALIGN.RIGHT
            elif rtl:
                p.alignment = PP_ALIGN.RIGHT
            cell.vertical_anchor = 3                        # middle
    MG.paint_marks(tbl, marks)
    gf.height = Emu(sum(int(h_ * EMU) for h_ in heights[:len(rows) + 1]))
    return gf, *MG.carried(plain, marks, len(rows))


# ------------------------------------------------------------------------------------------------ entry point
def render_strict(slides: list[dict], out_path: str, template: str, rules: str | dict | None = None, date: str | None = None,
                  notes_words: int | None = None) -> dict:
    """Build `slides` (the forge slide dicts) on the template's own layouts. Same result dict as render()."""
    prs = open_pptx(template)
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    cat = MC.catalogue(prs)
    r = rules if isinstance(rules, dict) and "min_font" in rules else MC.parse_rules(rules if isinstance(rules, str) else (rules or {}).get("text"))
    if date is None:
        d = datetime.date.today()
        date = f"{d.day} {d.strftime('%B %Y')}"
    deck = Deck(prs, cat, r, date)
    queue = [s for s in slides if isinstance(s, dict)]
    prov: dict = deck.prov
    cites: dict = {}
    while queue:
        s = queue.pop(0)
        try:
            deck.add(s, queue)
        except Exception as e:                               # noqa: BLE001 - one bad slide must not lose the deck
            deck.errors.append(f"slide {deck.n}: could not be built ({type(e).__name__}: {e})")
            continue
        _track(prov, deck.n, s)
        cites[str(deck.n)] = cites_of(s)
    try:
        from .docmeta import set_core
        first = next((s0 for s0 in slides if isinstance(s0, dict) and s0.get("title")), {})
        set_core(prs.core_properties, title=_clean(first.get("title")))
    except Exception as e:  # noqa: BLE001
        deck.errors.append(f"document properties skipped: {type(e).__name__}")
    MG.light_forecasts(prs)
    prs.save(out_path)
    prov_path = str(Path(out_path).with_suffix("")) + ".provenance.json"
    Path(prov_path).write_text(json.dumps({"slides": prov, "cites": cites}, indent=1))
    from .integrity import sign as _sign
    _sign(prov_path, out_path)
    return {"slides": deck.n, "errors": deck.errors, "provenance": prov_path, "design": {}, "remarks": deck.remarks,
            "drawn_kinds": dict(getattr(deck, "drawn", {}))}


_NOT_SHOWN = {"prov", "title_prov", "notes", "calcs", "id", "node", "archetype", "layout", "look", "kind", "type"}


def _track(prov: dict, n: int, node, ids=None) -> None:
    """The provenance map the deck checker reads (P13: every number has a source), as render.Ctx.track writes it on
    meshpool's own path: each number in a text, value or cell is mapped to the first source id of the nearest part
    that carries one ("prov", or "title_prov" for the title). A number whose part carries no source stays unmapped,
    so the checker still flags a figure the model wrote without one. The template path wrote an empty map, so every
    sourced figure on a template deck was flagged."""
    from .common import numbers as number_tokens
    if isinstance(node, dict):
        own = node.get("prov")
        own = [own] if isinstance(own, str) else own
        here = [p for p in (own or []) if p] or ids
        for k, v in node.items():
            if k in _NOT_SHOWN:
                continue
            if k == "title":
                tp = node.get("title_prov")
                tp = [tp] if isinstance(tp, str) else tp
                _track(prov, n, v, [p for p in (tp or []) if p] or here)
            else:
                _track(prov, n, v, here)
    elif isinstance(node, list):
        for v in node:
            _track(prov, n, v, ids)
    elif isinstance(node, (str, int, float)) and not isinstance(node, bool) and ids:
        for raw, _, _ in number_tokens(re.sub(r"\*\*|\^\w+", "", str(node))):
            prov.setdefault(str(n), []).append({"text": raw, "prov": ids[0]})

