"""Reads a company slide master the way a designer would, so a deck can be built ON it exactly.

`catalogue(prs)` walks every slide master (not only the first) and every visible layout, and says for each one:
which role it plays (cover, agenda, section divider, text, two columns, chart with takeaway, table, KPI strip, picture,
quote, disclaimer), which way it reads (left to right or right to left), and which placeholder is which (title, body,
chart, table, source line, tracker, footers...). The role comes from the placeholder kinds first, then their names and
their position on the page: company templates name things as they like.

`wants_strict(prs)` says whether a master is rich enough that meshpool should follow it exactly instead of drawing its
own page on a copy of it. `parse_rules(text)` reads the house rules that come with a template.
All lengths are inches.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
P15 = "http://schemas.microsoft.com/office/powerpoint/2012/main"
NS = {"a": A, "p": P, "p15": P15}
EMU = 914400.0

ROLES = ("cover", "agenda", "section", "text", "twocol", "chart", "table", "kpi", "picture", "quote", "disclaimer")
_RTL_NAME = re.compile(r"(?i)(^|[^a-z])(ar|arabic|rtl)([^a-z]|$)")


@dataclass
class Slot:
    role: str                    # title, body, left, right, chart, table, picture, takeaway, source, footnote, tracker, kpi,
    idx: int                     # subtitle, dateline, secno, agenda, quote, attrib, legal, dt, ftr, sldnum
    kind: str                    # the placeholder type as written in the file: title, body, obj, chart, tbl, pic, dt...
    name: str
    x: float
    y: float
    w: float
    h: float
    size: float                  # effective first-level font size in points
    rtl: bool = False
    numbered: bool = False
    element: object = None       # the layout's <p:sp> (footers are copied from it)

    @property
    def box(self):
        return (self.x, self.y, self.x + self.w, self.y + self.h)


@dataclass
class LayoutInfo:
    master_no: int
    layout: object
    name: str
    hidden: bool
    role: str | None
    rtl: bool
    slots: list = field(default_factory=list)
    shows_master: bool = True

    def get(self, role: str) -> list:
        return [s for s in self.slots if s.role == role]

    def one(self, role: str):
        r = self.get(role)
        return r[0] if r else None


@dataclass
class Catalogue:
    layouts: list
    size: tuple
    guides_x: list
    guides_y: list
    table_style: str | None
    fonts: dict
    masters: int

    def of_role(self, role: str, rtl: bool | None = None) -> list:
        out = [lay for lay in self.layouts if lay.role == role and not lay.hidden]
        if rtl is not None:
            exact = [lay for lay in out if lay.rtl == rtl]
            if exact:
                return exact
        return out

    @property
    def has_rtl(self) -> bool:
        return any(lay.rtl for lay in self.layouts if not lay.hidden)


# ------------------------------------------------------------------------------------------------ helpers
def _ph(sp):
    return sp.find(f".//{{{P}}}nvPr/{{{P}}}ph")


def _is_rtl_style(root) -> bool:
    for el in root.iter(f"{{{A}}}lvl1pPr"):
        if el.get("rtl") == "1":
            return True
    return False


def _size(sp, master_el, kind: str) -> float:
    """First-level font size of a placeholder: its own list style, else the master's style for that kind."""
    d = sp.find(f".//{{{A}}}lstStyle/{{{A}}}lvl1pPr/{{{A}}}defRPr")
    if d is not None and d.get("sz"):
        return int(d.get("sz")) / 100
    style = "titleStyle" if kind in ("title", "ctrTitle") else "bodyStyle" if kind in ("body", "obj", "subTitle", None) else "otherStyle"
    d = master_el.find(f".//{{{P}}}txStyles/{{{P}}}{style}/{{{A}}}lvl1pPr/{{{A}}}defRPr")
    return int(d.get("sz")) / 100 if d is not None and d.get("sz") else 12.0


def _theme_fonts(master) -> dict:
    try:
        part = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
        x = etree.fromstring(part.blob)
        return {"major": x.find(".//a:majorFont/a:latin", NS).get("typeface"), "minor": x.find(".//a:minorFont/a:latin", NS).get("typeface")}
    except Exception:  # noqa: BLE001
        return {"major": "Calibri", "minor": "Calibri"}


def _guides(prs) -> tuple[list, list]:
    xs, ys = [], []
    roots = [m._element for m in prs.slide_masters]
    try:
        roots.append(etree.fromstring(next(r.target_part for r in prs.part.rels.values() if r.reltype.endswith("/presProps")).blob))
    except Exception:  # noqa: BLE001, S110 - a deck without presentation guides
        pass
    for root in roots:
        for g in root.iter(f"{{{P15}}}guide"):
            v = int(g.get("pos", "0")) / 576.0            # master units: 1/576 in
            (ys if g.get("orient") == "horz" else xs).append(round(v, 3))
    return sorted(set(xs)), sorted(set(ys))


def _table_style(prs) -> str | None:
    try:
        blob = next(r.target_part for r in prs.part.rels.values() if r.reltype.endswith("/tableStyles")).blob
        x = etree.fromstring(blob)
        st = x.find(f"{{{A}}}tblStyle")
        return (x.get("def") if x.find(f"{{{A}}}tblStyle[@styleId='{x.get('def')}']") is not None else None) or (st.get("styleId") if st is not None else None)
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ roles
_NAME_ROLE = [
    ("source", r"source"), ("tracker", r"tracker|breadcrumb|crumb"), ("footnote", r"foot ?note|^note"),
    ("takeaway", r"take ?away|call ?out|so ?what|key message|commentary"), ("kpi", r"kpi|metric|key figure"),
    ("subtitle", r"sub ?title"), ("dateline", r"date line|dateline"), ("secno", r"section (no|num)|number$"),
    ("agenda", r"agenda|contents|toc"), ("quote", r"quote"), ("attrib", r"attribution|author|by-?line"),
    ("legal", r"legal|disclaimer|disclosure"), ("left", r"^left|left col|column 1|col ?1"), ("right", r"^right|right col|column 2|col ?2"),
]


def _slot_role(kind: str, name: str, geo, slide_h: float, title_top: float | None, numbered: bool) -> str:
    if kind in ("title", "ctrTitle"):
        return "title"
    if kind == "dt":
        return "dt"
    if kind == "ftr":
        return "ftr"
    if kind == "sldNum":
        return "sldnum"
    if kind == "chart":
        return "chart"
    if kind == "tbl":
        return "table"
    if kind == "pic":
        return "picture"
    if kind in ("media", "clipArt", "dgm"):
        return "other"
    nm = name.lower()
    for role, pat in _NAME_ROLE:
        if re.search(pat, nm):
            return role
    x, y, w, h = geo
    if numbered:
        return "agenda"
    if y > slide_h * 0.84 and h < slide_h * 0.12:
        return "source"
    if title_top is not None and y + h <= title_top + 0.05 and h < 0.6:
        return "tracker"
    return "body"


def _info(prs, master, mno: int, layout, master_rtl: bool, size) -> LayoutInfo:
    el = layout._element
    sw, sh = size
    hidden = el.get("show") == "0"
    name = layout.name or ""
    rtl = master_rtl or bool(_RTL_NAME.search(name)) or _is_rtl_style(el)
    info = LayoutInfo(mno, layout, name, hidden, None, rtl, shows_master=el.get("showMasterSp") != "0")
    title_top = None
    for ph in layout.placeholders:
        k = (_ph(ph._element).get("type") or "body")
        if k in ("title", "ctrTitle") and ph.top is not None:
            title_top = ph.top / EMU
    raw = []
    for ph in layout.placeholders:
        pe = _ph(ph._element)
        kind = pe.get("type") or "obj"                    # no type = the content placeholder
        try:
            geo = (ph.left / EMU, ph.top / EMU, ph.width / EMU, ph.height / EMU)
        except Exception:  # noqa: BLE001 - no position anywhere: skip
            continue
        numbered = ph._element.find(f".//{{{A}}}lstStyle//{{{A}}}buAutoNum") is not None
        role = _slot_role(kind, ph.name or "", geo, sh, title_top, numbered)
        raw.append(Slot(role, int(pe.get("idx", "0")), kind, ph.name or "", *geo, _size(ph._element, master._element, kind),
                        rtl=rtl or _is_rtl_style(ph._element), numbered=numbered, element=ph._element))
    # unnamed body boxes: a row of 3+ similar small boxes is a KPI strip, two side by side are two columns, a body beside a chart
    # is its takeaway
    body = [s for s in raw if s.role == "body"]
    chart = next((s for s in raw if s.role == "chart"), None)
    if chart is not None:
        for s in body:
            if s.x >= chart.x + chart.w - 0.05 or s.x + s.w <= chart.x + 0.05:
                s.role = "takeaway"
        body = [s for s in raw if s.role == "body"]
    if len(body) >= 3 and len({round(s.y, 1) for s in body}) == 1 and len({round(s.w, 1) for s in body}) == 1:
        for s in body:
            s.role = "kpi"
    elif len(body) == 2 and abs(body[0].y - body[1].y) < 0.1 and abs(body[0].h - body[1].h) < 0.2 and \
            (body[0].x + body[0].w <= body[1].x + 0.05 or body[1].x + body[1].w <= body[0].x + 0.05):
        a, b = sorted(body, key=lambda s: s.x)
        a.role, b.role = ("right", "left") if rtl else ("left", "right")
    info.slots = raw
    # reading order of repeated roles
    for role in ("kpi",):
        grp = sorted(info.get(role), key=lambda s: -s.x if rtl else s.x)
        rest = [s for s in info.slots if s.role != role]
        info.slots = rest + grp
    kinds = {s.role for s in raw}
    nm = name.lower()
    types = {s.kind for s in raw}
    role = None
    if "ctrTitle" in types or re.search(r"cover|title slide", nm):
        role = "cover"
    elif "picture" in kinds:
        role = "picture"
    elif "chart" in kinds:
        role = "chart"
    elif "table" in kinds:
        role = "table"
    elif "kpi" in kinds:
        role = "kpi"
    elif "legal" in kinds or re.search(r"disclaimer|legal", nm):
        role = "disclaimer"
    elif "agenda" in kinds or re.search(r"agenda|contents", nm):
        role = "agenda"
    elif "secno" in kinds or re.search(r"section|divider", nm):
        role = "section"
    elif "quote" in kinds or ("title" not in kinds and "body" in kinds):
        role = "quote" if ("title" not in kinds) else None
    elif {"left", "right"} <= kinds:
        role = "twocol"
    elif "body" in kinds and "title" in kinds:
        role = "text"
    if role == "quote" and "body" in kinds and "quote" not in kinds:
        body0 = max((s for s in raw if s.role == "body"), key=lambda s: s.w * s.h)
        body0.role = "quote"
    info.role = role
    return info


def catalogue(prs) -> Catalogue:
    size = (prs.slide_width / EMU, prs.slide_height / EMU)
    lays = []
    fonts = {}
    for mno, m in enumerate(prs.slide_masters, 1):
        mrtl = _is_rtl_style(m._element.find(f".//{{{P}}}txStyles")) if m._element.find(f".//{{{P}}}txStyles") is not None else False
        if mno == 1:
            fonts = _theme_fonts(m)
        for lay in m.slide_layouts:
            try:
                lays.append(_info(prs, m, mno, lay, mrtl, size))
            except Exception:  # noqa: BLE001 - one odd layout never hides the others
                continue
    gx, gy = _guides(prs)
    return Catalogue(lays, size, gx, gy, _table_style(prs), fonts, len(prs.slide_masters))


def wants_strict(prs) -> bool:
    """Follow the master exactly when it is a designed master: more than one slide master, or content layouts (3 or more)
    with chart or table placeholders, custom placeholder numbers or named roles such as a source line or tracker. A bare
    'Title Only' master, or the stock Office layouts, keep the existing way of building."""
    if len(prs.slide_masters) > 1:
        return True
    n, designed = 0, False
    for m in prs.slide_masters:
        for lay in m.slide_layouts:
            if lay._element.get("show") == "0":
                continue
            kinds = []
            for ph in lay.placeholders:
                pe = _ph(ph._element)
                k = pe.get("type") or "obj"
                if k in ("title", "ctrTitle", "dt", "ftr", "sldNum", "hdr"):
                    continue
                kinds.append(k)
                if k in ("chart", "tbl") or int(pe.get("idx", "0")) >= 13 or re.search(r"(?i)source|tracker|kpi|take ?away|foot ?note", ph.name or ""):
                    designed = True
            if set(kinds) & {"chart", "tbl", "pic"} or len(kinds) >= 2:
                n += 1
    return n >= 3 and designed


# ------------------------------------------------------------------------------------------------ rules
DEFAULT_RULES = {"title_max_lines": 2, "title_no_period": True, "title_no_caps": True, "chart_accents": True,
                 "negative_accent": None, "no_gridlines": True, "data_labels": True, "table_right_align": True,
                 "table_decimals": None, "units_in_header": False, "min_font": 12.0, "arabic_on_ar": True,
                 "source_prefix": "Source:", "text": ""}


def parse_rules(text: str | None) -> dict:
    """The checkable house rules in a template's rules text (.md, .txt or the text of a .docx)."""
    r = dict(DEFAULT_RULES)
    t = text or ""
    r["text"] = t.strip()
    low = t.lower()
    m = re.search(r"(?:at most|max(?:imum)?(?: of)?|no more than)\s+(\d)\s+lines?", low)
    if m:
        r["title_max_lines"] = int(m.group(1))
    if re.search(r"no (?:trailing |final )?(?:full stop|period)", low):
        r["title_no_period"] = True
    if re.search(r"brick|accent5|accent 5", low) and re.search(r"negative", low):
        r["negative_accent"] = "accent5"
    m = re.search(r"(\d)\s+decimal", low)
    if m:
        r["table_decimals"] = int(m.group(1))
    if re.search(r"units?\s+(?:go |goes |are |is )?in (?:the )?(?:column )?header", low):
        r["units_in_header"] = True
    m = re.search(r"(?:at least|>=|min(?:imum)?)\s*(\d{1,2})\s*pt", low)
    if m:
        r["min_font"] = float(m.group(1))
    m = re.search(r'starts? with\s+["“]([^"”]+)["”]', t)
    if m:
        r["source_prefix"] = m.group(1)
    return r


def read_rules_file(path: str) -> str:
    from pathlib import Path
    p = Path(path)
    try:
        if p.suffix.lower() == ".docx":
            import docx
            return "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
        return p.read_text(encoding="utf-8", errors="replace")[:20000]
    except Exception:  # noqa: BLE001
        return ""


def sibling_rules(template_path: str) -> tuple[str, str]:
    """(text, file name) of a rules file that sits next to a template: *rules*.md / .txt / .docx."""
    from pathlib import Path
    p = Path(template_path)
    for f in sorted(p.parent.glob("*")):
        if f.is_file() and re.search(r"(?i)rules", f.name) and f.suffix.lower() in (".md", ".txt", ".docx"):
            t = read_rules_file(str(f))
            if t.strip():
                return t, f.name
    return "", ""
