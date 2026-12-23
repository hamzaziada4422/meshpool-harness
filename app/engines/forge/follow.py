"""Follow an example deck to a T (0.0.43).

A deck the user gives as the example ("make one like this for Q4", "follow the attached deck", "use this as the
model") is not a look to borrow but the deck to copy: its slides, in its order, with its layouts, shapes, colours,
fonts, charts, tables, pictures and chrome, and only the content changed. The engine's own compositions (and their
rotation, parts.insight_forms) are for decks with no example.

    bp = blueprint("example.pptx")        # every slide's slots: text boxes, tables, charts (sample text and size)
    plan = {"slides": [{"from": 1, "texts": {...}, "tables": {...}, "charts": {...}}, ...]}
    missing = check(bp, plan)             # slots of a used slide the plan does not fill (the example's words would stay)
    fill("example.pptx", plan, "deck.pptx", bp)   # the deck: example slides cloned in plan order, content replaced

How a slide is copied: a new slide on the example slide's own layout gets a deep copy of its shape tree and
background; its pictures and media point at the same parts, its charts get their own copy of the chart part (so new
data on one slide never changes another), and every relationship id in the copy is rewritten. The example's own slides
are then removed, so a slide can be used twice (two chart pages from one example page) or left out.

How content goes in: a paragraph keeps the formatting of the example paragraph in its place (bullet level, size,
colour, the first run's font), a table keeps its cell formatting (rows added copy the last row), a chart keeps its
type and styling and gets new categories and series (chart.replace_data). Text longer than the example's is set
smaller, to 70% at most, so it stays in its box. Chrome (footers, slide numbers, a confidentiality line or a company
name repeated on most slides) keeps the example's words unless the plan changes them. Nothing of the example's own
content stays by accident: a slot the plan leaves out is emptied and reported, and a chart with no data in the brief
is removed rather than kept with the example's numbers.

MH_FOLLOW_EXAMPLE=0 turns this off (an attached deck then only lends its look, as before 0.0.43).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.util import Emu, Pt

EMU = 914400
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
NOTES = "/notesSlide"

# "follow / like / same as / based on / mirror / replicate / model it on ... this deck, example, sample, template"
FOLLOW_WORDS = re.compile(
    r"(?i)\b(?:example|sample|exemplar|reference deck|precedent|blueprint)\b"
    r"|\b(?:follow|mirror|replicate|reproduce|copy|emulate|match|model(?:l?ed)? (?:it |this |them )?(?:on|after)|based on|"
    r"(?:do|the) same (?:for|again|with)|along the lines of|(?:using|use) (?:this|that|it|the attached)(?: \w+)? as|"
    r"same (?:as|structure|format|layout|style|look)|like (?:this|that|it|the attached|ours|our)|in the style of)\b"
    r"|\b(?:template|format|structure|layout)\b")


# A client's template lends its layouts and look; its few sample slides are not pages to copy. The file is one when its
# name says so or the request calls it a template ("use our template", "follow the attached template"). "Use last
# quarter's deck as a template", or any word that means the pages themselves, still follows it slide by slide.
TEMPLATE_NAME = re.compile(r"(?i)template|vorlage|plantilla|mod[e\u00e8]le|(?<![a-z])master(?![a-z])|\u0642\u0627\u0644\u0628")
TEMPLATE_ASK = re.compile(r"(?i)\btemplates?\b|\bslide master\b|\u0642\u0627\u0644\u0628")
AS_TEMPLATE = re.compile(r"(?i)\bas (?:a|the|our|my|your) template\b")
PAGES_WORDS = re.compile(r"(?i)\b(?:example|sample|exemplar|reference deck|precedent|blueprint)\b|\bslide by slide\b"
                         r"|\bsame (?:structure|storyline|flow|slides|pages|order)\b|\b(?:do|the) same (?:for|again|with)\b")


def is_template(task: str, path: str) -> bool:
    """The attached deck is the client's template: used for its look and layouts, never copied slide by slide."""
    name = Path(path).name
    words = (task or "").replace(name, " ").replace(Path(name).stem, " ")
    if PAGES_WORDS.search(words):
        return False
    return bool(TEMPLATE_NAME.search(name)) or bool(TEMPLATE_ASK.search(AS_TEMPLATE.sub(" ", words)))


def on() -> bool:
    return os.environ.get("MH_FOLLOW_EXAMPLE", "1") != "0"


def _words(sh) -> int:
    return len(sh.text_frame.text.split()) if getattr(sh, "has_text_frame", False) and sh.has_text_frame else 0


def is_example(path: str) -> bool:
    """A deck with content to copy, not an empty template: at least two slides with a chart, a table or 25 words."""
    try:
        prs = Presentation(str(path))
    except Exception:  # noqa: BLE001 - an unreadable file is not an example
        return False
    full = 0
    for sl in prs.slides:
        words, rich = 0, False
        for sh in _all_shapes(sl.shapes):
            words += _words(sh)
            rich = rich or bool(getattr(sh, "has_chart", False) and sh.has_chart) or bool(getattr(sh, "has_table", False) and sh.has_table)
        full += rich or words >= 25
    return full >= 2


def example_in(task: str, files: list[str] | None) -> str | None:
    """The attached deck to follow, when the request asks to follow it (or names it as a format or style) and it is a
    deck with content, not the client's template. None otherwise."""
    if not on():
        return None
    decks = [f for f in files or [] if str(f).lower().endswith(".pptx") and Path(f).is_file()]
    if not decks or not FOLLOW_WORDS.search(task or ""):
        return None
    return next((d for d in decks if not is_template(task, d) and is_example(d)), None)


# ---------- reading the example ----------------------------------------------------------------------------------

def _all_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6:                                    # a group: its members
            yield from _all_shapes(sh.shapes)
        else:
            yield sh


_LABEL = re.compile(r"^[\s(+\-−–$€£]*\d[\d.,]*\s*(?:%|pts?|pp|[kmbKMB]n?)?\)?\s*$")


def _hidden_series(ch):
    """The index of a stacked bar chart's invisible series (no fill): the base a waterfall (bridge) floats its bars on.
    None for any other chart."""
    try:
        if "STACKED" not in str(ch.chart_type) or "100" in str(ch.chart_type):
            return None
        for k, ser in enumerate(ch.plots[0].series):
            sp = ser._element.find("{%s}spPr" % C_NS)
            if sp is not None and sp.find("{%s}noFill" % A_NS) is not None:
                return k
    except Exception:  # noqa: BLE001 - not a chart this can read: treated as a plain chart
        return None
    return None


def _mark_chart_labels(slots: list):
    """A number drawn as a text box over a chart (a total above a stack, a step of a bridge) sits where the example's
    bar ended: it is marked with its chart, so the new chart's own labels take its place."""
    charts = [c for c in slots if c["kind"] == "chart" and c.get("categories") is not None]
    for t in slots:
        if t["kind"] != "text" or len(t["sample"]) != 1 or not _LABEL.match(t["sample"][0] or ""):
            continue
        x, y, w, h = t["box"]
        cx, cy = x + w / 2, y + h / 2
        for c in charts:
            X, Y, W, H = c["box"]
            if X <= cx <= X + W and Y <= cy <= Y + H:
                t["on_chart"] = c["id"]
                break


def _box(sh) -> list:
    try:
        return [round((sh.left or 0) / EMU, 2), round((sh.top or 0) / EMU, 2), round((sh.width or 0) / EMU, 2),
                round((sh.height or 0) / EMU, 2)]
    except Exception:  # noqa: BLE001 - a shape with no position (inherited from its layout)
        return []


def _size(sh) -> float | None:
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                return round(r.font.size.pt, 1)
    return None


def _ph(sh) -> str:
    try:
        return str(sh.placeholder_format.type).split(".")[-1].split(" ")[0].lower() if sh.is_placeholder else ""
    except Exception:  # noqa: BLE001
        return ""


CHROME_PH = ("footer", "slide_number", "date")


def blueprint(path: str) -> dict:
    """{"slides": [{"n", "layout", "role", "slots": [...]}]}. A slot: {"id": "<slide>.<shape id>", "kind": text | table
    | chart, "box": [x, y, w, h] in, ...}; text: "sample" (its paragraphs), "size", "chars", "chrome"; table: "rows",
    "cols", "sample" (cells); chart: "type", "categories", "series" (name and values)."""
    prs = Presentation(str(path))
    texts_on = {}
    for sl in prs.slides:
        for t in {sh.text_frame.text.strip() for sh in _all_shapes(sl.shapes) if _words(sh)}:
            texts_on[t] = texts_on.get(t, 0) + 1
    n_sl = len(prs.slides)
    out = []
    for i, sl in enumerate(prs.slides, 1):
        slots = []
        for sh in _all_shapes(sl.shapes):
            sid = f"{i}.{sh.shape_id}"
            if getattr(sh, "has_chart", False) and sh.has_chart:
                ch = sh.chart
                try:
                    cats = [str(c) for c in ch.plots[0].categories]
                    ser = [{"name": s.name, "values": [None if v is None else round(float(v), 4) for v in s.values]}
                           for s in ch.plots[0].series]
                except Exception:  # noqa: BLE001 - an XY or bubble chart has no categories: kept as it is
                    cats, ser = None, None
                slots.append({"id": sid, "kind": "chart", "type": str(ch.chart_type).split(".")[-1].split(" ")[0],
                              "categories": cats, "series": ser, "box": _box(sh),
                              **({"bridge": _hidden_series(ch)} if cats is not None and _hidden_series(ch) is not None else {})})
            elif getattr(sh, "has_table", False) and sh.has_table:
                cells = [[c.text for c in r.cells] for r in sh.table.rows]
                slots.append({"id": sid, "kind": "table", "rows": len(cells), "cols": len(cells[0]) if cells else 0,
                              "sample": cells, "box": _box(sh)})
            elif _words(sh) or (sh.has_text_frame if hasattr(sh, "has_text_frame") else False) and sh.text_frame.text.strip():
                t = sh.text_frame.text.strip()
                chrome = _ph(sh) in CHROME_PH or (n_sl >= 4 and texts_on.get(t, 0) >= max(3, n_sl // 2))
                slots.append({"id": sid, "kind": "text", "sample": [p.text for p in sh.text_frame.paragraphs],
                              "chars": len(t), "size": _size(sh), "box": _box(sh), "chrome": chrome,
                              **({"placeholder": _ph(sh)} if _ph(sh) else {})})
        _mark_chart_labels(slots)
        words = sum(len(" ".join(s.get("sample") or []).split()) for s in slots if s["kind"] == "text" and not s["chrome"])
        rich = any(s["kind"] in ("chart", "table") for s in slots)
        role = ("cover" if i == 1 else "closing" if i == n_sl and words < 25 and not rich
                else "divider" if words < 10 and not rich else "content")
        out.append({"n": i, "layout": sl.slide_layout.name, "role": role, "slots": slots})
    return {"slides": out, "file": Path(path).name, "size": [round(prs.slide_width / EMU, 3), round(prs.slide_height / EMU, 3)]}


def slots_of(bp: dict, n: int) -> list[dict]:
    return next((s["slots"] for s in bp["slides"] if s["n"] == n), [])


def _too_long(sample: list[str], text) -> int:
    """The new text's length when it is far longer (over 30%) than the example's sentence in that box, else 0."""
    old = len("\n".join(sample or []))
    new = len("\n".join(map(str, text)) if isinstance(text, list) else str(text or ""))
    return new if old >= 30 and new > old * 1.3 else 0


def check(bp: dict, plan: dict, brief: str = "") -> list[str]:
    """What the plan leaves the example's own content in: a non-chrome text slot, a table or a chart of a used slide
    that it neither fills nor clears, or fills with far more text than its box held. Plain lines, one per problem."""
    bad = []
    nums = {s["n"] for s in bp["slides"]}
    for k, ps in enumerate(plan.get("slides") or [], 1):
        src = ps.get("from")
        if src not in nums:
            bad.append(f"slide {k}: \"from\" must be an example slide number (1 to {len(nums)}), not {src!r}")
            continue
        for sl in slots_of(bp, src):
            sid = sl["id"]
            if sl["kind"] == "text" and not sl["chrome"] and not sl.get("on_chart") and sid not in (ps.get("texts") or {}):
                bad.append(f"slide {k} (example slide {src}): text {sid} is not filled (its example text: "
                           f"{' / '.join(sl['sample'])[:80]!r}); give its new text, or \"\" to leave it empty")
            elif sl["kind"] == "text" and not sl["chrome"] and (n := _too_long(sl["sample"], (ps.get("texts") or {}).get(sid))):
                bad.append(f"slide {k}: text {sid} is {n} characters, the example's {sl['chars']}; cut it to about "
                           f"{sl['chars']} so it fits its box")
            elif sl["kind"] == "table" and sid not in (ps.get("tables") or {}):
                bad.append(f"slide {k}: table {sid} is not filled; give its rows, or null to remove it")
            elif sl["kind"] == "chart" and sl.get("categories") is not None and sid not in (ps.get("charts") or {}):
                bad.append(f"slide {k}: chart {sid} has no data; give categories and series, or null to remove it")
    return bad


_QTR = re.compile(r"\bQ([1-4])\s*['\u2019]?\s*((?:19|20)?\d{2})\b", re.I)
_YR = re.compile(r"^\s*(?:FY\s?)?((?:19|20)\d{2})\s*[AEFB]?\s*$", re.I)


def _year(y: str) -> int:
    return int(y) + 2000 if len(y) == 2 else int(y)


def _period(cat: str) -> tuple | None:
    """("q", year, quarter) for "Q4 2026", "Q3 26", "Q2'25"; ("y", year, 0) for "2026", "FY2025", "2027E"."""
    m = _QTR.search(str(cat))
    if m:
        return ("q", _year(m.group(2)), int(m.group(1)))
    m = _YR.match(str(cat))
    return ("y", int(m.group(1)), 0) if m else None


def stale_periods(plan: dict, brief: str) -> list[str]:
    """Charts over time that stop before the latest period the brief gives: a Q4 deck charting Q1 to Q3 because the
    example had three points. One line per chart."""
    latest: dict[str, tuple] = {}
    for m in _QTR.finditer(brief or ""):
        p = ("q", _year(m.group(2)), int(m.group(1)))
        latest["q"] = max(latest.get("q", p), p)
    for m in re.finditer(r"\b((?:19|20)\d{2})\b", brief or ""):
        p = ("y", int(m.group(1)), 0)
        latest["y"] = max(latest.get("y", p), p)
    bad = []
    for k, ps in enumerate(plan.get("slides") or [], 1):
        for sid, v in (ps.get("charts") or {}).items():
            cats = (v or {}).get("categories") or []
            per = [_period(c) for c in cats]
            if "q" in latest and all(re.fullmatch(r"\s*Q[1-4]\s*", str(c), re.I) for c in cats):
                per = [("q", latest["q"][1], int(str(c).strip()[1])) for c in cats]   # bare quarters: the brief's year
            if len(per) < 2 or None in per or len({p[0] for p in per}) != 1:
                continue
            top, kind = max(per), per[0][0]
            if kind in latest and top < latest[kind]:
                want = f"Q{latest[kind][2]} {latest[kind][1]}" if kind == "q" else str(latest[kind][1])
                bad.append(f"slide {k}: chart {sid} ends at {cats[per.index(top)]} but the brief gives {want}; "
                           f"a chart over time ends at the latest period (drop the oldest to keep the count)")
    return bad


_NUM = re.compile(r"(?<![\w.])([-+]?)(\$?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s?(%|[kKmMbB]n?\b)?")


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", "") + (d or "")) for _, _, n, d, _ in _NUM.findall(text or "")}


def _figure_tokens(text: str) -> list[tuple[float, str]]:
    """The figures in a text with their words ("$2.3m", "61%"): not small counts ("3 priorities") or years, but any
    amount, share or decimal."""
    out = []
    for m in _NUM.finditer(text or ""):
        _, cur, n, d, unit = m.groups()
        x = float(n.replace(",", "") + (d or ""))
        if not (cur or d or unit) and x == int(x) and (x <= 12 or 1990 <= x <= 2100):
            continue
        out.append((x, m.group(0).strip()))
    return out


def _figures(text: str) -> set[float]:
    return {x for x, _ in _figure_tokens(text)}


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, abs(b) * 0.006)


def _worked(expr: str, given: set[float]) -> float | None:
    """The value of a sum the model says gave a figure ("48.2 / 1.14"), if it is plain arithmetic on given numbers
    (1 and 100 allowed as constants); else None."""
    import ast
    try:
        tree = ast.parse(str(expr).replace(",", "").replace("%", "").replace("x", "*").replace("×", "*"), mode="eval")
    except SyntaxError:
        return None
    ok = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd, ast.Constant)
    for node in ast.walk(tree):
        if not isinstance(node, ok):
            return None
        if isinstance(node, ast.Constant) and not (isinstance(node.value, (int, float)) and
                                                   (node.value in (1, 2, 4, 12, 100) or any(_near(node.value, g) or _near(node.value, 1 + g / 100) or
                                                    _near(node.value, 1 - g / 100) or _near(node.value, g / 100) for g in given))):
            return None
    try:
        return float(eval(compile(tree, "<sum>", "eval"), {"__builtins__": {}}))  # noqa: S307 - checked above: numbers and + - * / only
    except (ZeroDivisionError, OverflowError, ValueError):
        return None


_DATE = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(?:\d{1,2},?\s+)?\d{4}\b")


def _same_sentence_percents(brief: str) -> list[float]:
    """Every percent change and share between two figures of one sentence of the brief, as positive numbers."""
    out = []
    for part in re.split(r"\n|(?<=[.;])\s", brief or ""):
        nums = sorted(_numbers(part))
        for a in nums:
            for b in nums:
                if a != b and b:
                    out += [abs(100 * (a - b) / b), 100 * a / b]
    return out


def unsupported(plan: dict, brief: str, for_user: bool = False) -> list[str]:
    """Figures in the plan that the brief does not give and that the plan's "derived" map does not work out from given
    numbers: one plain line per slide, worded for the repair round, or with for_user for the reply ("slide 2: 7%").
    Small counts and years are left alone; a sign is not a new figure (-$0.2m is the brief's 0.2)."""
    given = _numbers(brief)
    sums = []
    for k, e in (plan.get("derived") or {}).items():
        v = _worked(e, given)
        if v is not None:
            sums.append(v)
    rel = _same_sentence_percents(brief)
    def fine(x, w=""):
        if any(_near(abs(x), g) for g in given) or any(_near(x, v) or _near(-x, v) for v in sums):
            return True
        if w.endswith("%"):                     # a change or share of two figures given together: 36.2 on 33.9 is +7%
            tol = 0.05 if "." in w else 0.5
            return any(abs(abs(x) - r) <= tol for r in rel)
        return False
    out = []
    for k, ps in enumerate(plan.get("slides") or [], 1):
        found = []
        for sid, t in (ps.get("texts") or {}).items():
            found += [(sid, x, w) for x, w in _figure_tokens(" ".join(map(str, t)) if isinstance(t, list) else str(t or ""))]
        for sid, rows in (ps.get("tables") or {}).items():
            found += [(sid, x, w) for r in (rows or []) for c in (r or []) for x, w in _figure_tokens(str(c))]
        for sid, ch in (ps.get("charts") or {}).items():
            for se in (ch or {}).get("series") or []:
                found += [(sid, float(v), f"{v:g}") for v in se.get("values") or [] if isinstance(v, (int, float)) and v is not True]
        bad = sorted({(sid, x, w) for sid, x, w in found if not fine(x, w)})
        for sid, t in (ps.get("texts") or {}).items():
            txt = " ".join(map(str, t)) if isinstance(t, list) else str(t or "")
            for m in _DATE.finditer(txt):
                if m.group(0).lower() not in brief.lower():
                    out.append(f"slide {k}: {m.group(0)}" if for_user else
                               f"slide {k}: the date {m.group(0)!r} in {sid} is not in the brief; leave it out")
        if bad and for_user:
            out.append(f"slide {k}: " + ", ".join(dict.fromkeys(w for _, _, w in bad[:12])))
        elif bad:
            out.append(f"slide {k}: " + ", ".join(f"{x:g} in {sid}" for sid, x, _ in bad[:12]) + " not in the brief or "
                       "its files; use only given figures, or add each computed one to \"derived\" with its sum")
    return out


# ---------- copying slides -----------------------------------------------------------------------------------------

def _rid_attrs(el):
    for node in el.iter():
        for k in list(node.attrib):
            if k.startswith("{%s}" % R_NS):
                yield node, k


def _clone_part(part, pkg, tmpl: str):
    """A copy of a part (and, below it, the parts it owns), at a new name: a chart and its workbook, colours, style."""
    from pptx.opc.package import Part, XmlPart
    from pptx.parts.chart import ChartPart
    from pptx.parts.embeddedpackage import EmbeddedXlsxPart
    name = pkg.next_partname(tmpl)
    if isinstance(part, ChartPart):
        new = ChartPart.load(name, part.content_type, pkg, part.blob)
    elif isinstance(part, EmbeddedXlsxPart):
        new = EmbeddedXlsxPart.load(name, part.content_type, pkg, part.blob)
    elif isinstance(part, XmlPart):
        new = XmlPart.load(name, part.content_type, pkg, part.blob)
    else:
        new = Part.load(name, part.content_type, pkg, part.blob)
    rmap = {}
    for rel in list(part.rels.values()):
        if rel.is_external:
            rmap[rel.rId] = new.relate_to(rel.target_ref, rel.reltype, is_external=True)
            continue
        t = rel.target_part
        ext = Path(str(t.partname)).suffix
        stem = re.sub(r"\d+$", "", Path(str(t.partname)).stem)
        sub = _clone_part(t, pkg, f"{Path(str(t.partname)).parent.as_posix()}/{stem}%d{ext}")
        rmap[rel.rId] = new.relate_to(sub, rel.reltype)
    if rmap and hasattr(new, "_element"):
        for node, k in _rid_attrs(new._element):
            if node.attrib[k] in rmap:
                node.attrib[k] = rmap[node.attrib[k]]
    return new


def _dup(prs, src):
    """A copy of slide src at the end of the deck: its layout, background and shapes, its own copy of each chart."""
    dst = prs.slides.add_slide(src.slide_layout)
    tree = dst.shapes._spTree
    for el in list(tree):
        if el.tag.split("}")[1] not in ("nvGrpSpPr", "grpSpPr"):
            tree.remove(el)
    pkg = prs.part.package
    rmap = {}
    for rel in list(src.part.rels.values()):
        if rel.reltype.endswith("/slideLayout") or rel.reltype.endswith(NOTES):
            continue
        if rel.is_external:
            rmap[rel.rId] = dst.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
        elif rel.reltype.endswith("/chart"):
            rmap[rel.rId] = dst.part.relate_to(_clone_part(rel.target_part, pkg, "/ppt/charts/chart%d.xml"), rel.reltype)
        else:                                                     # pictures, media, diagrams: shared, never changed
            rmap[rel.rId] = dst.part.relate_to(rel.target_part, rel.reltype)
    s_cs, d_cs = src._element.cSld, dst._element.cSld
    bg = s_cs.find("{%s}bg" % P_NS)
    if bg is not None:
        d_cs.insert(0, copy.deepcopy(bg))
    for el in src.shapes._spTree:
        if el.tag.split("}")[1] in ("nvGrpSpPr", "grpSpPr"):
            continue
        new = copy.deepcopy(el)
        for node, k in _rid_attrs(new):
            if node.attrib[k] in rmap:
                node.attrib[k] = rmap[node.attrib[k]]
        tree.append(new)
    return dst


def _drop_slide(prs, sl):
    lst = prs.slides._sldIdLst
    for sid in list(lst):
        if prs.part.related_part(sid.rId) is sl.part:
            prs.part.drop_rel(sid.rId)
            lst.remove(sid)
            return


# ---------- putting the content in ---------------------------------------------------------------------------------

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


def _clean(t) -> str:
    """Text a slide can hold: a soft line break (\\v, how PowerPoint's own line breaks read) becomes a space, and other
    control characters, which XML refuses and which would stop the whole deck, are dropped."""
    if t is None:
        return ""
    return re.sub(r"(?<=\S) {2,}(?=\S)", " ", _CTRL.sub("", str(t).replace("\v", " ").replace("\r", ""))).strip(" ")


def _paras(v) -> list[str]:
    if v is None:
        return [""]
    if isinstance(v, list):
        return [_clean(x) for x in v] or [""]
    return [_clean(x) for x in str(v).split("\n")]


def _set_para(p_el, text: str):
    runs = p_el.findall("{%s}r" % A_NS)
    keep = runs[0] if runs else None
    for el in list(p_el):
        if el.tag in ("{%s}r" % A_NS, "{%s}br" % A_NS, "{%s}fld" % A_NS):
            if el is not keep:
                p_el.remove(el)
    if keep is None:
        keep = etree.SubElement(p_el, "{%s}r" % A_NS)
        end = p_el.find("{%s}endParaRPr" % A_NS)
        if end is not None:
            p_el.remove(keep)
            end.addprevious(keep)
            rpr = copy.deepcopy(end)
            rpr.tag = "{%s}rPr" % A_NS
            keep.insert(0, rpr)
    t = keep.find("{%s}t" % A_NS)
    if t is None:
        t = etree.SubElement(keep, "{%s}t" % A_NS)
    t.text = text


def _wrap(text: str, per: int) -> int:
    """Lines a paragraph takes when its words are wrapped at `per` characters (a word longer than a line takes its own)."""
    lines, cur = 1, 0
    for w in str(text).split():
        if cur and cur + 1 + len(w) > per:
            lines, cur = lines + 1, len(w)
        else:
            cur += (1 if cur else 0) + len(w)
    return lines


def _lines(paras: list[str], width_in: float, pt) -> float:
    """About how much height the paragraphs take in a box this wide, in lines of the first paragraph's size: words
    wrapped at the characters a line holds (an average character of a sans text is a little under half an em). `pt`
    is one size or one per paragraph (the last repeats)."""
    sizes = list(pt) if isinstance(pt, (list, tuple)) else [pt]
    first = float(sizes[0]) if sizes else 12.0
    total = 0.0
    for k, t in enumerate(paras):
        sz = float(sizes[min(k, len(sizes) - 1)]) if sizes else first
        per = max(4, int((width_in - 0.2) * 72 / (sz * 0.47)))
        total += _wrap(t, per) * sz / first
    return total


def _fit_factor(paras: list[str], sample: list[str], width_in: float, pt) -> float:
    """The size factor (no smaller than 0.7) that keeps the new text to the height the example's text took in the
    same box, so it does not run into what sits below it. `pt`: one size, or one per paragraph of the example."""
    room = _lines(sample, width_in, pt) + 0.01
    sizes = list(pt) if isinstance(pt, (list, tuple)) else [pt]
    f = 1.0
    while f > 0.7 and _lines(paras, width_in, [x * f for x in sizes]) * f > room:
        f = round(f - 0.05, 2)
    return max(0.7, f)


def _para_sizes(paras, default: float) -> list[float]:
    """The point size each paragraph of the example is set in: its first sized run, else its end mark, else default."""
    out = []
    for p in paras:
        sz = next((r.get("sz") for r in p.iter("{%s}rPr" % A_NS, "{%s}endParaRPr" % A_NS, "{%s}defRPr" % A_NS)
                   if r.get("sz")), None)
        out.append(int(sz) / 100 if sz else default)
    return out


def _frame_fit(tf, paras: list[str], sample_chars: int | None = None, slot: dict | None = None) -> float:
    """The size factor that keeps the new paragraphs in the room the example's text took (1.0 when they fit)."""
    old = tf._txBody.findall("{%s}p" % A_NS)
    new_chars = len("\n".join(paras))
    f = 1.0
    if slot and slot.get("size") and slot.get("box") and slot.get("sample"):
        sizes = _para_sizes(old, float(slot["size"]))
        f = _fit_factor(paras, slot["sample"], slot["box"][2], sizes)
        r = new_chars / max(1, len("\n".join(slot["sample"])))
        if r > 1.05 and len("\n".join(slot["sample"])) >= 40:                            # a margin for wide glyphs the estimate misses: a little smaller per 10% more text
            f = min(f, max(0.7, math.floor(math.sqrt(1.05 / r) * 20) / 20))
    elif sample_chars and new_chars > sample_chars * 1.15:        # longer than the example: set smaller to stay in the box
        f = max(0.7, math.sqrt(sample_chars * 1.15 / new_chars))
    return f


def _fill_frame(tf, paras: list[str], sample_chars: int | None = None, slot: dict | None = None, fit: float | None = None):
    f = _frame_fit(tf, paras, sample_chars, slot) if fit is None else fit
    body = tf._txBody
    old = body.findall("{%s}p" % A_NS)
    for k, text in enumerate(paras):
        base = old[min(k, len(old) - 1)]
        if k < len(old):
            _set_para(old[k], text)
        else:
            new = copy.deepcopy(base)
            _set_para(new, text)
            body.findall("{%s}p" % A_NS)[-1].addnext(new)
    for el in old[len(paras):]:
        body.remove(el)
    if f < 1.0:
        sizes = [r for r in body.iter("{%s}rPr" % A_NS) if r.get("sz")] + [r for r in body.iter("{%s}defRPr" % A_NS) if r.get("sz")]
        for r in sizes:
            r.set("sz", str(max(800, int(int(r.get("sz")) * f / 50) * 50)))
        if not sizes:
            bp = body.find("{%s}bodyPr" % A_NS)
            if bp is not None and bp.find("{%s}normAutofit" % A_NS) is None:
                for el in list(bp):
                    if el.tag in ("{%s}spAutoFit" % A_NS, "{%s}noAutofit" % A_NS):
                        bp.remove(el)
                etree.SubElement(bp, "{%s}normAutofit" % A_NS, fontScale=str(int(f * 100000)))


def _fill_table(gf, rows: list[list]):
    tbl = gf.table
    tr_els = tbl._tbl.findall("{%s}tr" % A_NS)
    while len(tr_els) < len(rows):
        new = copy.deepcopy(tr_els[-1])
        tr_els[-1].addnext(new)
        tr_els = tbl._tbl.findall("{%s}tr" % A_NS)
    for el in tr_els[len(rows):]:
        h = el.get("h")
        tbl._tbl.remove(el)
        if h and gf.height:
            gf.height = Emu(max(int(gf.height) - int(h), int(Emu(Pt(12)))))
    for r, vals in zip(tbl.rows, rows):
        cells = list(r.cells)
        for c, cell in enumerate(cells):
            v = vals[c] if c < len(vals) else ""
            _fill_frame(cell.text_frame, _paras("" if v is None else v))
    _drop_empty_columns(tbl, rows)


def _drop_empty_columns(tbl, rows: list[list]):
    """A column the new content leaves empty under its header is taken out, and its width shared among the columns
    left, so the table keeps the example's frame without a blank column."""
    ncol = len(tbl.columns)
    body = rows[1:]
    if not body or ncol < 2:
        return
    def blank(v):
        return v is None or not str(v).strip()
    empty = [c for c in range(ncol) if all(blank(r[c] if c < len(r) else "") for r in body)]
    if not empty or len(empty) >= ncol:
        return
    grid = tbl._tbl.tblGrid
    cols = grid.findall("{%s}gridCol" % A_NS)
    freed = sum(int(cols[c].get("w") or 0) for c in empty)
    for el in tbl._tbl.findall("{%s}tr" % A_NS):
        tcs = el.findall("{%s}tc" % A_NS)
        for c in sorted(empty, reverse=True):
            if c < len(tcs):
                el.remove(tcs[c])
    for c in sorted(empty, reverse=True):
        grid.remove(cols[c])
    keep = grid.findall("{%s}gridCol" % A_NS)
    total = sum(int(g.get("w") or 0) for g in keep) or 1
    for g in keep:
        w = int(g.get("w") or 0)
        g.set("w", str(w + round(freed * w / total)))


def _bridge(values: list) -> tuple[list, list, list]:
    """A waterfall's three series from its signed values (start total, steps, end total): the invisible base, the
    rises and the falls, so every bar floats where the running total puts it."""
    v = [float(x or 0) for x in values]
    base, up, down = [None], [v[0]], [None]
    run = v[0]
    for d in v[1:-1]:
        if d >= 0:
            base.append(run); up.append(d); down.append(None)
            run += d
        else:
            run += d
            base.append(run); up.append(None); down.append(-d)
    if len(v) > 1:
        base.append(None); up.append(v[-1]); down.append(None)
    return base, up, down


def _signed(data: dict, hidden_name: str) -> list:
    """One signed series from what the plan gave for a bridge: its one series, or its visible ones (a fall series
    counted negative) when it sent the example's three."""
    ser = [x for x in data.get("series") or [] if str(x.get("name") or "") != hidden_name]
    if len(ser) == 1:
        return list(ser[0].get("values") or [])
    up = ser[0].get("values") or []
    dn = ser[1].get("values") if len(ser) > 1 else []
    return [(u or 0) - (dn[k] or 0 if k < len(dn) else 0) for k, u in enumerate(up)]


def _bridge_peak_low(series: list, hidden: int) -> tuple[float, float] | None:
    """A waterfall's highest and lowest running total: where its floating bars start and end."""
    cols = [s.get("values") if isinstance(s, dict) else s for s in series]
    if not cols or hidden >= len(cols):
        return None
    n = max(len(c or []) for c in cols)
    tops, lows = [], []
    for k in range(n):
        base = cols[hidden][k] if k < len(cols[hidden] or []) else None
        vis = [c[k] for j, c in enumerate(cols) if j != hidden and c and k < len(c) and isinstance(c[k], (int, float))]
        b = base if isinstance(base, (int, float)) else 0.0
        if vis:
            tops.append(b + sum(vis))
            lows.append(b if isinstance(base, (int, float)) and base else b + sum(vis))
    return (max(tops), min(lows)) if tops else None


def _peak_low(series: list, stacked: bool) -> tuple[float, float] | None:
    cols = [[v for v in (s.get("values") if isinstance(s, dict) else s) or []] for s in series]
    vals = [v for c in cols for v in c if isinstance(v, (int, float))]
    if not vals:
        return None
    if stacked:
        n = max(len(c) for c in cols)
        sums = [sum(c[k] for c in cols if k < len(c) and isinstance(c[k], (int, float)) and c[k] > 0) for k in range(n)]
        return max(sums + vals), min(vals)
    return max(vals), min(vals)


def _rescale(ch, old: list, new: list, stacked: bool, hidden: int | None = None):
    """The example fixed its value axis around its own numbers (a line from 54%): the same headroom around the new
    ones, so new values never fall off the chart."""
    if hidden is not None:
        a, b = _bridge_peak_low(old, hidden), _bridge_peak_low(new, hidden)
    else:
        a, b = _peak_low(old, stacked), _peak_low(new, stacked)
    if not a or not b:
        return
    (op, ol), (np_, nl) = a, b
    for ax in ch._chartSpace.findall(".//{%s}valAx" % C_NS):
        sc = ax.find("{%s}scaling" % C_NS)
        if sc is None:
            continue
        mx, mn = sc.find("{%s}max" % C_NS), sc.find("{%s}min" % C_NS)
        omax = float(mx.get("val")) if mx is not None else None
        omin = float(mn.get("val")) if mn is not None else None
        if mx is not None:
            mx.set("val", repr(round(omax * np_ / op, 6)) if op > 0 and np_ > 0 else mx.get("val"))
            if op <= 0 or np_ <= 0:
                sc.remove(mx)
        if mn is not None:
            if omin == 0 and nl >= 0:
                continue
            orng, nrng = (op - ol) or abs(op) or 1, (np_ - nl) or abs(np_) or 1
            val = nl - (ol - omin) * nrng / orng
            if val >= nl or (omin >= 0 and val < 0 <= nl):
                val = 0.0 if nl >= 0 else nl - 0.1 * nrng
            mn.set("val", repr(round(val, 6)))


def _labels_on(gf):
    """Value labels on a chart's visible series, in the example's own label style where it has one: the points the
    example labelled with text boxes instead (now taken out) get theirs back."""
    for ser in gf.chart._chartSpace.findall(".//{%s}ser" % C_NS):
        sp = ser.find("{%s}spPr" % C_NS)
        if sp is not None and sp.find("{%s}noFill" % A_NS) is not None:
            continue
        for one in ser.findall("{%s}dLbls/{%s}dLbl" % (C_NS, C_NS)):
            d = one.find("{%s}delete" % C_NS)
            if d is not None and d.get("val") in ("1", "true"):
                one.getparent().remove(one)
        dl = ser.find("{%s}dLbls" % C_NS)
        if dl is None:
            dl = etree.SubElement(ser, "{%s}dLbls" % C_NS)
            anchor = ser.find("{%s}cat" % C_NS)
            if anchor is not None:
                ser.remove(dl)
                anchor.addprevious(dl)
            for tag, val in (("showLegendKey", "0"), ("showVal", "1"), ("showCatName", "0"), ("showSerName", "0"),
                             ("showPercent", "0"), ("showBubbleSize", "0")):
                etree.SubElement(dl, "{%s}%s" % (C_NS, tag)).set("val", val)
        else:
            v = dl.find("{%s}showVal" % C_NS)
            if v is not None:
                v.set("val", "1")


def _axis_span(ch) -> float | None:
    sc = ch._chartSpace.find(".//{%s}valAx/{%s}scaling" % (C_NS, C_NS))
    if sc is None:
        return None
    mx, mn = sc.find("{%s}max" % C_NS), sc.find("{%s}min" % C_NS)
    if mx is None:
        return None
    return float(mx.get("val")) - (float(mn.get("val")) if mn is not None else 0.0)


def _lift_small_labels(gf):
    """A value too small for its label to fit inside its bar (a 0.4 step of a bridge) gets its label just above the
    bar, in dark text, where the example had drawn it by hand."""
    ch = gf.chart
    span = _axis_span(ch)
    if not span or span <= 0:
        return
    for ser in ch._chartSpace.findall(".//{%s}ser" % C_NS):
        sp = ser.find("{%s}spPr" % C_NS)
        dls = ser.find("{%s}dLbls" % C_NS)
        if dls is None or (sp is not None and sp.find("{%s}noFill" % A_NS) is not None):
            continue
        ll = dls.find("{%s}showLeaderLines" % C_NS)
        if ll is not None:
            ll.set("val", "0")
        pts = ser.findall("{%s}val//{%s}pt" % (C_NS, C_NS))
        for pt in pts:
            try:
                v, k = float(pt.findtext("{%s}v" % C_NS)), int(pt.get("idx"))
            except (TypeError, ValueError):
                continue
            if abs(v) >= 0.08 * span:
                continue
            for old in [d for d in dls.findall("{%s}dLbl" % C_NS) if d.findtext("{%s}idx" % C_NS) is None
                        and d.find("{%s}idx" % C_NS) is not None and d.find("{%s}idx" % C_NS).get("val") == str(k)]:
                dls.remove(old)
            one = etree.fromstring(
                '<c:dLbl xmlns:c="%s" xmlns:a="%s"><c:idx val="%d"/><c:layout><c:manualLayout><c:x val="0"/>'
                '<c:y val="-0.06"/></c:manualLayout></c:layout><c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr>'
                '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p>'
                '</c:txPr><c:dLblPos val="ctr"/><c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/>'
                '<c:showSerName val="0"/><c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbl>' % (C_NS, A_NS, k))
            src = dls.find("{%s}txPr//{%s}defRPr" % (C_NS, A_NS))
            if src is not None and src.get("sz"):
                one.find(".//{%s}defRPr" % A_NS).set("sz", src.get("sz"))
            dls.insert(0, one)


def _plain_labels(ch, npts: int):
    """Data labels the example typed in by hand show the example's numbers whatever the data: they show the value now,
    and labels for points the new data has no longer exist."""
    for dl in ch._chartSpace.findall(".//{%s}dLbl" % C_NS):
        idx = dl.find("{%s}idx" % C_NS)
        if idx is not None and int(idx.get("val") or 0) >= npts:
            dl.getparent().remove(dl)
            continue
        tx = dl.find("{%s}tx" % C_NS)
        if tx is not None:
            rpr = tx.find(".//{%s}rPr" % A_NS)           # the hand-typed label's own look (white on a dark bar)
            dl.remove(tx)
            if rpr is not None and dl.find("{%s}txPr" % C_NS) is None:
                txpr = etree.fromstring('<c:txPr xmlns:c="%s" xmlns:a="%s"><a:bodyPr/><a:lstStyle/><a:p><a:pPr>'
                                        '<a:defRPr/></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>' % (C_NS, A_NS))
                d = txpr.find(".//{%s}defRPr" % A_NS)
                for k, v in rpr.attrib.items():
                    if k in ("sz", "b", "i"):
                        d.set(k, v)
                for child in rpr:
                    d.append(copy.deepcopy(child))
                after = [dl.find("{%s}%s" % (C_NS, t)) for t in ("dLblPos", "showLegendKey")]
                anchor = next((a for a in after if a is not None), None)
                if anchor is not None:
                    anchor.addprevious(txpr)
                else:
                    dl.append(txpr)
            sv = dl.find("{%s}showVal" % C_NS)
            if sv is None:
                etree.SubElement(dl, "{%s}showVal" % C_NS).set("val", "1")
            else:
                sv.set("val", "1")


def _drop_connectors(slide, gf):
    """Short flat lines drawn over a waterfall between its bars, at the example's running totals: taken out, since
    the new bars float at other heights."""
    X, Y, W, H = int(gf.left), int(gf.top), int(gf.width), int(gf.height)
    for sh in list(slide.shapes):
        if sh is gf or sh.shape_type != 9:             # MSO_SHAPE_TYPE.LINE
            continue
        x, y, w, h = int(sh.left), int(sh.top), int(sh.width), int(sh.height)
        if h <= 12700 and X <= x and x + w <= X + W and Y <= y <= Y + H and w < W / 3:
            sh._element.getparent().remove(sh._element)


def _fill_chart(gf, data: dict, slot: dict | None = None):
    from pptx.chart.data import CategoryChartData
    ch = gf.chart
    slot = slot or {}
    cats = [_clean(c) for c in data.get("categories") or []]
    stacked = "STACKED" in str(ch.chart_type)
    old = slot.get("series") or []
    cd = CategoryChartData()
    cd.categories = cats
    hidden = slot.get("bridge")
    if hidden is not None and old:
        names = [x["name"] for x in old]
        base, up, down = _bridge(_signed(data, names[hidden]))
        vis = [k for k in range(len(names)) if k != hidden]
        cols = {hidden: base, vis[0]: up}
        if len(vis) > 1:
            cols[vis[1]] = down
        else:
            up = [u if u is not None else d for u, d in zip(up, down)]
            cols[vis[0]] = up
        new = []
        for k, nm in enumerate(names):
            vals = cols.get(k, [None] * len(cats))
            cd.add_series(nm, vals, number_format="(#,##0.0)" if len(vis) > 1 and k == vis[1] else None)
            new.append({"values": vals})
    else:
        new = []
        for s in data.get("series") or []:
            vals = [None if v is None else float(v) for v in s.get("values") or []]
            cd.add_series(_clean(s.get("name") or ""), vals)
            new.append({"values": vals})
    ch.replace_data(cd)
    _rescale(ch, old, new, stacked, hidden if hidden is not None and old else None)
    _plain_labels(ch, len(cats))
    if hidden is None and len(new) == 1 and len(old) > 1 and ch.has_legend:
        ch.has_legend = False                   # one series where the example had several: its legend says nothing


def _sibling_fits(slots: list[dict], shapes: dict, texts: dict) -> dict:
    """The size factor of each filled text slot, the smallest of its siblings (boxes of one size and type size on the
    slide: a row of columns, a stack of cards), so one long text does not leave its column smaller than the rest."""
    own, keys = {}, {}
    for sl in slots:
        sh = shapes.get(int(sl["id"].split(".")[1]))
        if sl["kind"] != "text" or sl.get("on_chart") or sl["id"] not in texts or sh is None or not sh.has_text_frame:
            continue
        own[sl["id"]] = _frame_fit(sh.text_frame, _paras(texts[sl["id"]]), sl["chars"], sl)
        b = sl.get("box") or [0, 0, 0, 0]
        keys[sl["id"]] = [("row", round(b[1], 1), round(b[3], 1), sl.get("size")),          # columns side by side
                          ("stack", round(b[0], 1), round(b[2], 1), round(b[3], 1), sl.get("size"))]  # cards in a stack
    low = {}
    for sid, f in own.items():
        for k in keys[sid]:
            low[k] = min(low.get(k, 1.0), f)
    return {sid: min(low[k] for k in keys[sid]) for sid in own}


def fill(example: str, plan: dict, out: str, bp: dict | None = None) -> dict:
    """Write the deck: {"pptx", "slides", "cleared": [slot ids emptied because the plan left them out], "removed":
    [charts or tables removed for want of data], "skipped": [plan entries that named no example slide]}."""
    bp = bp or blueprint(example)
    prs = Presentation(str(example))
    srcs = list(prs.slides)
    by_n = {s["n"]: s for s in bp["slides"]}
    cleared, removed, skipped, made = [], [], [], 0
    for k, ps in enumerate(plan.get("slides") or [], 1):
        n = ps.get("from")
        if n not in by_n:
            skipped.append(k)
            continue
        dst = _dup(prs, srcs[n - 1])
        made += 1
        texts, tables, charts = ps.get("texts") or {}, ps.get("tables") or {}, ps.get("charts") or {}
        shapes = {sh.shape_id: sh for sh in _all_shapes(dst.shapes)}
        fits = _sibling_fits(by_n[n]["slots"], shapes, texts)
        for sl in by_n[n]["slots"]:
            sh = shapes.get(int(sl["id"].split(".")[1]))
            if sh is None:
                continue
            sid = sl["id"]
            if sl["kind"] == "text":
                if sl.get("on_chart"):
                    continue                            # handled with its chart
                if sid in texts:
                    _fill_frame(sh.text_frame, _paras(texts[sid]), sl["chars"], sl, fits.get(sid))
                elif not sl["chrome"]:
                    _fill_frame(sh.text_frame, [""])
                    cleared.append(f"{made}:{sid}")
            elif sl["kind"] == "table":
                v = tables.get(sid)
                if v:
                    _fill_table(sh, v)
                else:
                    sh._element.getparent().remove(sh._element)
                    removed.append(f"{made}:{sid}")
            elif sl["kind"] == "chart" and sl.get("categories") is not None:
                v = charts.get(sid)
                if v and v.get("categories") and v.get("series"):
                    _fill_chart(sh, v, sl)
                    drawn = False
                    for t in by_n[n]["slots"]:          # numbers drawn over the old bars: the chart labels itself now
                        if t.get("on_chart") == sid and (lab := shapes.get(int(t["id"].split(".")[1]))) is not None:
                            lab._element.getparent().remove(lab._element)
                            drawn = True
                    if drawn:
                        _labels_on(sh)
                        _lift_small_labels(sh)
                    if sl.get("bridge") is not None:   # the example's step connectors sit at its old totals
                        _drop_connectors(dst, sh)
                else:
                    sh._element.getparent().remove(sh._element)
                    removed.append(f"{made}:{sid}")
    for sl in srcs:
        _drop_slide(prs, sl)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return {"pptx": str(out), "slides": made, "cleared": cleared, "removed": removed, "skipped": skipped}


FACTS = """You check a new deck's words against the brief it was written from. The deck follows an example deck,
and the writer tends to carry over the example's story. List every statement the brief does not support:
- a fact, cause, consequence, plan, audience, comparison, trend or time reference the brief does not give;
- a number not in the brief, or one worked out from figures that do not mean what the text says (0.7 - 0.4 is
  not "a year ago"); a wrong sign or direction (a fall written as a gain);
- words that only make sense for the example (its period, company, product or story), not for the brief.
These are fine, do not list them:
- rephrasing a given fact; short labels, headers and units;
- a figure worked out from given ones that means what the text says, even if the brief does not state it: a change
  (36.2 - 33.9 = $2.3m added), a percent change (2.8% to 2.6% is a 7% relative fall), a share, a change in points
  ("-0.2 pts" is a fall of 0.2 points), a count of periods;
- a plain reading of the given figures: "the largest step" for the biggest value, "growth sped up" when each
  increase is larger than the one before, "carried the quarter" for the biggest contributor.
Check each claim against all the figures: "rose every quarter" is wrong if one quarter was flat. Do not judge style.

For each statement you doubt, first work it out in "check": quote the brief's words or figures it rests on and do
the sum (2.8 to 2.6 is a fall of 0.2 points: "-0.2 pts" is right). Then decide.

Return JSON: {"items": [{"slide": <number>, "slot": "<slot id>", "says": "<the words>", "check": "<the brief's
words and your sum>", "supported": true or false, "why": "<what the brief does or does not say>"}]}, an empty list
when you doubt nothing."""


def fact_check(brief: str, plan: dict, bp: dict, client, model: str, task_id: str = "follow") -> list[dict]:
    """Statements of the plan the brief does not support ({"slide", "slot", "says", "why"}); [] when the check cannot
    run."""
    from engines.forge import build as B
    rows = []
    for k, ps in enumerate(plan.get("slides") or [], 1):
        for sid, t in (ps.get("texts") or {}).items():
            txt = " / ".join(map(str, t)) if isinstance(t, list) else str(t or "")
            if txt.strip():
                rows.append(f"slide {k} text {sid}: {txt[:400]}")
        for sid, tb in (ps.get("tables") or {}).items():
            for r in (tb or [])[:20]:
                rows.append(f"slide {k} table {sid}: {' | '.join(map(str, r or []))[:300]}")
    if not rows:
        return []
    user = f"BRIEF\n{brief}\n\nWORKED FIGURES THE WRITER GAVE\n{json.dumps(plan.get('derived') or {})[:2000]}\n\nTHE DECK\n" + "\n".join(rows)
    try:
        res = B._call(client, model, FACTS, user, task_id + "-facts", max_tokens=6000)
    except Exception as e:  # noqa: BLE001 - the deck is still built; the figure guard still runs
        print(f"follow: fact check failed: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    items = res.get("items") if "items" in res else res.get("problems")
    return [p for p in items or [] if isinstance(p, dict) and p.get("says") and p.get("supported") is not True][:30]


REWRITE = """You fix statements in a deck that the brief does not support. For each listed text, write a new one that
says only what the brief gives, or what its figures plainly show (a change, a share, the trend over the periods).
Keep its form: about the same length, a label stays a label, a title stays a full sentence, and a text given as
"part / part" keeps the same number of parts, in the same order. Never write about the brief itself. Never add a
figure the brief does not give, unless it is a plain sum of given figures that means what the text says.

Return JSON: {"fixes": [{"slide": <number>, "slot": "<slot id>", "text": "new text" or ["part", ...]}]}."""


def rewrite(brief: str, plan: dict, claims: list[dict], client, model: str, task_id: str = "follow") -> dict:
    """The plan with only the slots the fact check flagged rewritten from the brief; the plan as it was when the
    rewrite cannot run. Each slot keeps its number of paragraphs."""
    from engines.forge import build as B
    slides = plan.get("slides") or []
    want, rows = {}, []
    for c in claims:
        try:
            k, sid = int(c.get("slide")), str(c.get("slot"))
        except (TypeError, ValueError):
            continue
        texts = (slides[k - 1].get("texts") or {}) if 0 < k <= len(slides) else {}
        if sid not in texts or (k, sid) in want:
            continue
        cur = texts[sid]
        want[(k, sid)] = len(cur) if isinstance(cur, list) else 1
        shown = " / ".join(map(str, cur)) if isinstance(cur, list) else str(cur)
        rows.append(f"slide {k} slot {sid} ({want[(k, sid)]} part(s)): {shown[:400]}\n  problem: {str(c.get('why'))[:200]}")
    if not rows:
        return plan
    user = f"BRIEF\n{brief}\n\nTEXTS TO FIX\n" + "\n".join(rows)
    try:
        res = B._call(client, model, REWRITE, user, task_id + "-rewrite", max_tokens=6000)
    except Exception as e:  # noqa: BLE001 - the plan stands; what is left is in the notes
        print(f"follow: rewrite failed: {type(e).__name__}: {e}", file=sys.stderr)
        return plan
    out = copy.deepcopy(plan)
    for f in res.get("fixes") or []:
        try:
            k, sid = int(f.get("slide")), str(f.get("slot"))
        except (TypeError, ValueError, AttributeError):
            continue
        n, t = want.get((k, sid)), f.get("text")
        if n is None or t is None:
            continue
        parts = [str(x) for x in t] if isinstance(t, list) else [x.strip() for x in str(t).split(" / ")] if n > 1 else [str(t)]
        if len(parts) != n:
            continue                            # a slot's parts are its paragraphs: a different count would misplace them
        out["slides"][k - 1]["texts"][sid] = parts if n > 1 else parts[0]
    return out


def _claim_lines(claims: list[dict]) -> list[str]:
    return [f"slide {p.get('slide')}: {p.get('slot') or 'text'} says {str(p['says'])[:160]!r}, but "
            f"{str(p.get('why') or 'the brief does not say so')[:200]}; rewrite it from the brief only, or \"\""
            for p in claims]


# ---------- the writer ---------------------------------------------------------------------------------------------

SYSTEM = """You write a new deck that follows an example deck to a T. The example's slides, their order, layouts,
shapes and styling are kept exactly; you replace only the content, slot by slot.

Return JSON: {"slides": [{"from": <example slide number>, "texts": {"<slot id>": "text" or ["paragraph", ...]},
"tables": {"<slot id>": [["cell", ...], ...] or null}, "charts": {"<slot id>": {"categories": [...],
"series": [{"name": "...", "values": [numbers]}]} or null}}]}

Rules:
- One entry per slide of the new deck, in order. By default use every example slide once, in the example's order.
  Use a slide again (or leave one out) only when the new content needs more or fewer pages of that kind, or the
  user asked for a different number of slides.
- Fill EVERY text slot of each slide you use (not the ones marked chrome, unless their words must change: a date,
  a client name). Use "" for a slot the new content has nothing for. Never leave the example's own words.
- Keep each slot's shape: about the same length as its example text (within 20%), the same number of paragraphs or
  bullets, the same kind of words (a title stays a full-sentence title if the example's is, a label stays a label,
  a number stays a number with its unit).
- Tables: the example's columns; as many rows as the content needs. Charts: the example's kind of data (same number
  of series where the content has them); every number from the brief or its files, never invented. No data for a
  chart or a table: null, and it is removed.
- Content comes from the brief and its files. The example deck's text is there only to show the shape of each slot.
- The example's sentences are NOT facts about the new subject: never carry over its causes, cohorts, plans,
  outlook, comparisons or periods with the figures swapped. Where the brief has fewer facts than the example has
  slots, restate given facts another way (a figure, the trend over the periods, a step of the bridge, the
  recommendation) or use "". Never write about the brief itself ("the brief gives ...").
- Never invent a fact to fill a slot: no number, date, name, audience or trend the brief and its files do not give.
  A figure computed from given ones (a sum, a share, a prior year from a growth rate) is fine: list each in
  "derived" at the top level of the JSON, {"42.3": "48.2 / 1.14"}, using only given numbers. "Fell" or "rose"
  needs both figures. A cover line naming an audience or a date the brief does not give is "".
  A chart needs at least two given values: when the example's kind of data is not given, chart given figures of
  one kind (regions, segments, years) in its place. A chart category with no given value is left out, a table column with no given values is
  dropped (or its cells left ""), and a slot with nothing true to say is "".
- A chart over time ends at the latest period the brief gives. Keep the example's number of points by dropping the
  oldest periods, never the newest: a Q4 deck charts Q2 to Q4, not Q1 to Q3."""


def _compact(bp: dict) -> str:
    rows = []
    for s in bp["slides"]:
        rows.append(f"Example slide {s['n']} ({s['role']}, layout {s['layout']!r}):")
        for sl in s["slots"]:
            if sl["kind"] == "text" and sl.get("on_chart"):
                continue                                # a value label of a chart: the chart's own labels replace it
            if sl["kind"] == "text":
                tag = " chrome" if sl["chrome"] else ""
                rows.append(f"  text {sl['id']}{tag}: {len(sl['sample'])} paragraph(s), {sl['chars']} chars, "
                            f"{sl['size'] or '?'} pt, box {sl['box']}: {json.dumps(sl['sample'])[:300]}")
            elif sl["kind"] == "table":
                rows.append(f"  table {sl['id']}: {sl['rows']}x{sl['cols']}, header {json.dumps(sl['sample'][0] if sl['sample'] else [])[:200]}")
            elif sl["kind"] == "chart" and sl.get("bridge") is not None:
                rows.append(f"  chart {sl['id']}: waterfall (bridge), categories {sl['categories']}. Give ONE series: "
                            "the start total, each signed step (negative for a fall), the end total, in category order; "
                            "the floating bars are worked out for you")
            elif sl["kind"] == "chart":
                ser = sl.get("series") or []
                rows.append(f"  chart {sl['id']}: {sl['type']}, {len(sl.get('categories') or [])} categories, "
                            f"series {[x['name'] for x in ser]}" if sl.get("categories") is not None else
                            f"  chart {sl['id']}: {sl['type']} (kept as drawn)")
    return "\n".join(rows)


def _rounds() -> int:
    """Rounds of rewriting the statements the fact check finds (MH_FOLLOW_ROUNDS, default 2, at most 3): each costs a
    rewrite and a fact check."""
    try:
        return max(0, min(3, int(os.environ.get("MH_FOLLOW_ROUNDS", "2"))))
    except ValueError:
        return 2


def build(brief: str, example: str, workdir: str, client, task_id: str = "follow", model: str | None = None,
          slides: int | None = None) -> dict:
    """The deck that follows the example: blueprint, the model's plan, one repair round for slots it missed, the file.
    {"pptx", "slides", "notes": [plain sentences for the reply], "cleared", "removed"}."""
    from engines.forge import build as B
    model = model or B.MODEL
    bp = blueprint(example)
    count = f"The new deck has exactly {slides} slides." if slides else \
        f"The new deck has {len(bp['slides'])} slides, like the example, unless the content clearly needs another number."
    user = f"BRIEF\n{brief}\n\n{count}\n\nTHE EXAMPLE ({bp['file']}), slot by slot:\n{_compact(bp)}"
    plan = B._call(client, model, SYSTEM, user, task_id + "-follow", max_tokens=16000)
    def problems(p):
        return check(bp, p, brief) + unsupported(p, brief) + stale_periods(p, brief)
    bad = problems(plan)
    if bad:                                     # slots missed, figures not given, charts stopping early: a whole new plan
        fix = user + "\n\nYOUR PLAN\n" + json.dumps(plan)[:30000] + "\n\nFix these and return the whole plan again:\n- " + "\n- ".join(bad[:60])
        try:
            plan2 = B._call(client, model, SYSTEM, fix, task_id + "-follow-fix", max_tokens=16000)
            if len(problems(plan2)) < len(bad):
                plan = plan2
        except Exception as e:  # noqa: BLE001 - the first plan is used; its gaps are emptied and reported
            print(f"follow: repair round failed: {type(e).__name__}: {e}", file=sys.stderr)
    claims = fact_check(brief, plan, bp, client, model, task_id)
    for rnd in range(1, _rounds() + 1):         # statements the brief does not support: only those slots are rewritten
        if not claims:
            break
        plan = rewrite(brief, plan, claims, client, model, f"{task_id}-{rnd}")
        claims = fact_check(brief, plan, bp, client, model, f"{task_id}-{rnd}")
    out = Path(workdir) / "deck.pptx"
    res = fill(example, plan, str(out), bp)
    notes = [f"It follows {bp['file']} slide by slide: its layouts, shapes, colours and fonts, with the new content."]
    if res["removed"]:
        notes.append(f"{len(res['removed'])} chart(s) or table(s) of the example were left out: the brief had no data for them.")
    left = unsupported(plan, brief, for_user=True)
    if left:
        notes.append("Check these figures; I could not trace them to what you gave me: " + "; ".join(left)[:400] + ".")
    if claims:
        notes.append("Check these words; I could not find them in what you gave me: " +
                     "; ".join(f"slide {p.get('slide')}: \u201c{str(p['says'])[:90]}\u201d" for p in claims[:6]) + ".")
    if res["cleared"]:
        notes.append(f"{len(res['cleared'])} text box(es) of the example had nothing to say in the new deck and were left empty.")
    (Path(workdir) / "follow_plan.json").write_text(json.dumps({"example": str(example), "plan": plan, "result": res}, indent=1))
    return dict(res, notes=notes, blueprint=bp)
