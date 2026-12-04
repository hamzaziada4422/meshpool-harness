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
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from . import master_catalog as MC
from . import notes as NT
from .common import font_file, is_rtl, open_pptx, wrap_lines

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
        for x in call.get("bullets") or []:
            add(_txt(x))
    for r in s.get("rows") or []:
        if isinstance(r, dict):
            for c in r.get("cells") or []:
                if isinstance(c, dict):
                    add(c.get("lead"), 0, True)
                    for x in c.get("bullets") or []:
                        add(_txt(x), 1)
    return out


def _runs(p, text: str, bold: bool = False, size: float | None = None):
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
        _runs(p, d["text"], d.get("bold", False), size)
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
        if c and c.get("kind") not in ("stats", "bubble", "range") and c.get("categories") and c.get("series"):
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
        role = self.role_of(s)
        words = " ".join([str(s.get("title") or ""), " ".join(d["text"] for d in _paras(s)), _txt(s.get("takeaway"))])
        rtl = bool(self.rules.get("arabic_on_ar", True)) and is_rtl(words)
        info, got = self.pick(role, rtl, n)
        role = got
        if rtl and not info.rtl:
            self.remarks.append(f"slide {n}: Arabic text, but the template has no right-to-left {role} layout")
        sl = self.prs.slides.add_slide(info.layout)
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
                _write_paras(bypos[slot.idx], [{"text": _clean(m.get("value")), "level": 0}, {"text": _clean(m.get("label") or ""), "level": 1}], rtl_para)
                used.add(slot.idx)
        if len(mets) > len(slots):
            self.remarks.append(f"slide {n}: only {len(slots)} figures fit the layout; {len(mets) - len(slots)} left out")
        self._more(s, self._body_into(info.one("body"), _paras(s), bypos, used, n, queue, s, rtl_para), queue, n)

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
        c = s["chart"]
        if slot and slot.idx in bypos:
            gf = _add_chart(bypos[slot.idx], c, self.rules, self.fit)
            k_ = c.get("kind") or "column"                    # the kind really drawn (waterfall is a clustered column here)
            self.drawn = getattr(self, "drawn", {})
            self.drawn.setdefault(str(n), []).append(k_ if k_ in KINDS and k_ != "waterfall" else "column")
            gf._element.nvGraphicFramePr.cNvPr.set("descr", f"Chart: {_clean(s.get('title'))}")
            used.add(slot.idx)
        paras = _paras(s)
        tk = _txt(s.get("takeaway"))
        if tk.strip():
            paras = [{"text": _clean(tk), "level": 0, "bold": True}] + paras
        tslot = info.one("takeaway") or info.one("body")
        rest = self._body_into(tslot, paras, bypos, used, n, queue, s, rtl_para)
        if rest:
            NT.moved(s, "; ".join(d["text"] for d in rest))
            self.remarks.append(f"slide {n}: {len(rest)} lines did not fit beside the chart and went to the speaker notes")

    def _fill_table(self, s, sl, info, bypos, used, n, queue, rtl_para):
        t = s["table"]
        slot = info.one("table")
        if slot and slot.idx in bypos:
            gf, left = _add_table(bypos[slot.idx], slot, t, self.rules, self.cat.table_style, self.fit, rtl_para or info.rtl)
            gf._element.nvGraphicFramePr.cNvPr.set("descr", f"Table: {_clean(s.get('title'))}")
            used.add(slot.idx)
            if left and len(queue) < 40:
                cont = dict(s, title=(_clean(s.get("title")) if "(continued)" in _clean(s.get("title")) else _clean(s.get("title")) + " (continued)"),
                            table=dict(t, rows=left), notes="")
                queue.insert(0, cont)
                self.errors.append(f"slide {n}: rows carried to a continuation slide (content longer than one slide)")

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


# ------------------------------------------------------------------------------------------------ charts
KINDS = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED, "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
         "stacked_bar": XL_CHART_TYPE.BAR_STACKED, "line": XL_CHART_TYPE.LINE_MARKERS, "area": XL_CHART_TYPE.AREA,
         "pie": XL_CHART_TYPE.PIE, "doughnut": XL_CHART_TYPE.DOUGHNUT, "waterfall": XL_CHART_TYPE.COLUMN_CLUSTERED,
         "stacked_area": XL_CHART_TYPE.AREA_STACKED}


def _num_format(unit: str, vals) -> str:
    u = (unit or "").strip()
    dec = "0" if all(abs(v - round(v)) < 1e-9 for v in vals) and max((abs(v) for v in vals), default=0) >= 100 else "0.0"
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
    cd = CategoryChartData(number_format=fmt)
    cd.categories = [_clean(x) for x in c.get("categories") or []]
    for x in series:
        vals = [None if v is None else float(v) for v in x.get("values") or []]
        cd.add_series(_clean(x.get("name") or ""), vals)
    gf = shape.insert_chart(ct, cd)
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(max(12, float(rules.get("min_font") or 12)))
    pie = kind in ("pie", "doughnut")
    stacked = "stacked" in kind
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
            if stacked:                                     # a label inside the segment reads on its colour
                sd = ser.data_labels
                sd.show_value = True
                sd.number_format = fmt
                sd.number_format_is_linked = False
                sd.position = XL_LABEL_POSITION.CENTER
                sd.font.size = Pt(12)
                sd.font.color.theme_color = THEME["bg1"] if acc in ("accent1", "accent3") else THEME["tx1"]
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
        num = float(whole.replace(",", "") + (frac or ""))
    except ValueError:
        return v
    body = f"{num:,.{decimals}f}"
    return f"{neg}{cur}{body}{suf or ''}{close}"


def _add_table(shape, slot, t: dict, rules: dict, style: str | None, fit: Fit, rtl: bool):
    cols = [_clean(x) for x in t.get("columns") or []]
    rows = [[_clean(x) for x in r] for r in t.get("rows") or []]
    ncols = len(cols)
    row_h = max(0.3, 12 * 1.2 / 72 + 0.14)
    cap = max(1, int(slot.h // row_h) - 1)
    left = rows[cap:] if len(rows) > cap else []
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
    size = max(12.0, float(rules.get("min_font") or 12))
    for i in range(len(rows) + 1):
        tbl.rows[i].height = Emu(int(row_h * EMU))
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
            if numeric[j]:
                p.alignment = PP_ALIGN.RIGHT
            elif rtl:
                p.alignment = PP_ALIGN.RIGHT
            cell.vertical_anchor = 3                        # middle
    gf.height = Emu(int(row_h * EMU) * (len(rows) + 1))
    return gf, left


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
    prov: dict = {}
    while queue:
        s = queue.pop(0)
        try:
            deck.add(s, queue)
        except Exception as e:                               # noqa: BLE001 - one bad slide must not lose the deck
            deck.errors.append(f"slide {deck.n}: could not be built ({type(e).__name__}: {e})")
            continue
        _track(prov, deck.n, s)
    try:
        from .docmeta import set_core
        first = next((s0 for s0 in slides if isinstance(s0, dict) and s0.get("title")), {})
        set_core(prs.core_properties, title=_clean(first.get("title")))
    except Exception as e:  # noqa: BLE001
        deck.errors.append(f"document properties skipped: {type(e).__name__}")
    prs.save(out_path)
    prov_path = str(Path(out_path).with_suffix("")) + ".provenance.json"
    Path(prov_path).write_text(json.dumps({"slides": prov}, indent=1))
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

