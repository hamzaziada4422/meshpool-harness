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
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
NOTES = "/notesSlide"

# "follow / like / same as / based on / mirror / replicate / model it on ... this deck, example, sample, template"
FOLLOW_WORDS = re.compile(
    r"(?i)\b(?:example|sample|exemplar|reference deck|precedent|blueprint)\b"
    r"|\b(?:follow|mirror|replicate|reproduce|copy|emulate|match|model(?:l?ed)? (?:it |this |them )?(?:on|after)|based on|"
    r"(?:do|the) same (?:for|again|with)|along the lines of|(?:using|use) (?:this|that|it|the attached)(?: \w+)? as|"
    r"same (?:as|structure|format|layout|style|look)|like (?:this|that|it|the attached|ours|our)|in the style of)\b"
    r"|\b(?:template|format|structure|layout)\b")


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
    """The attached deck to follow, when the request asks to follow it (or names it as a template, format or style)
    and it is a deck with content. None otherwise."""
    if not on():
        return None
    decks = [f for f in files or [] if str(f).lower().endswith(".pptx") and Path(f).is_file()]
    if not decks or not FOLLOW_WORDS.search(task or ""):
        return None
    return next((d for d in decks if is_example(d)), None)


# ---------- reading the example ----------------------------------------------------------------------------------

def _all_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6:                                    # a group: its members
            yield from _all_shapes(sh.shapes)
        else:
            yield sh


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
                              "categories": cats, "series": ser, "box": _box(sh)})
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
        words = sum(len(" ".join(s.get("sample") or []).split()) for s in slots if s["kind"] == "text" and not s["chrome"])
        rich = any(s["kind"] in ("chart", "table") for s in slots)
        role = ("cover" if i == 1 else "closing" if i == n_sl and words < 25 and not rich
                else "divider" if words < 10 and not rich else "content")
        out.append({"n": i, "layout": sl.slide_layout.name, "role": role, "slots": slots})
    return {"slides": out, "file": Path(path).name, "size": [round(prs.slide_width / EMU, 3), round(prs.slide_height / EMU, 3)]}


def slots_of(bp: dict, n: int) -> list[dict]:
    return next((s["slots"] for s in bp["slides"] if s["n"] == n), [])


def check(bp: dict, plan: dict) -> list[str]:
    """What the plan leaves the example's own content in: a non-chrome text slot, a table or a chart of a used slide
    that it neither fills nor clears. Plain lines, one per problem."""
    bad = []
    nums = {s["n"] for s in bp["slides"]}
    for k, ps in enumerate(plan.get("slides") or [], 1):
        src = ps.get("from")
        if src not in nums:
            bad.append(f"slide {k}: \"from\" must be an example slide number (1 to {len(nums)}), not {src!r}")
            continue
        for sl in slots_of(bp, src):
            sid = sl["id"]
            if sl["kind"] == "text" and not sl["chrome"] and sid not in (ps.get("texts") or {}):
                bad.append(f"slide {k} (example slide {src}): text {sid} is not filled (its example text: "
                           f"{' / '.join(sl['sample'])[:80]!r}); give its new text, or \"\" to leave it empty")
            elif sl["kind"] == "table" and sid not in (ps.get("tables") or {}):
                bad.append(f"slide {k}: table {sid} is not filled; give its rows, or null to remove it")
            elif sl["kind"] == "chart" and sl.get("categories") is not None and sid not in (ps.get("charts") or {}):
                bad.append(f"slide {k}: chart {sid} has no data; give categories and series, or null to remove it")
    return bad


_NUM = re.compile(r"(?<![\w.])([-+]?)(\$?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s?(%|[kKmMbB]n?\b)?")


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", "") + (d or "")) for _, _, n, d, _ in _NUM.findall(text or "")}


def _figures(text: str) -> set[float]:
    """The figures in a text: not small counts ("3 priorities") or years, but any amount, share or decimal."""
    out = set()
    for _, cur, n, d, unit in _NUM.findall(text or ""):
        x = float(n.replace(",", "") + (d or ""))
        if not (cur or d or unit) and x == int(x) and (x <= 12 or 1990 <= x <= 2100):
            continue
        out.add(x)
    return out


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


def unsupported(plan: dict, brief: str) -> list[str]:
    """Figures in the plan that the brief does not give and that the plan's "derived" map does not work out from given
    numbers: one plain line per slide. Small counts and years are left alone."""
    given = _numbers(brief)
    sums = []
    for k, e in (plan.get("derived") or {}).items():
        v = _worked(e, given)
        if v is not None:
            sums.append(v)
    def fine(x):
        return any(_near(x, g) for g in given) or any(_near(x, v) or _near(-x, v) for v in sums)
    out = []
    for k, ps in enumerate(plan.get("slides") or [], 1):
        found = []
        for sid, t in (ps.get("texts") or {}).items():
            found += [(sid, x) for x in _figures(" ".join(map(str, t)) if isinstance(t, list) else str(t or ""))]
        for sid, rows in (ps.get("tables") or {}).items():
            found += [(sid, x) for r in (rows or []) for c in (r or []) for x in _figures(str(c))]
        for sid, ch in (ps.get("charts") or {}).items():
            for se in (ch or {}).get("series") or []:
                found += [(sid, float(v)) for v in se.get("values") or [] if isinstance(v, (int, float)) and v is not True]
        bad = sorted({(sid, x) for sid, x in found if not fine(x)})
        for sid, t in (ps.get("texts") or {}).items():
            txt = " ".join(map(str, t)) if isinstance(t, list) else str(t or "")
            for m in _DATE.finditer(txt):
                if m.group(0).lower() not in brief.lower():
                    out.append(f"slide {k}: the date {m.group(0)!r} in {sid} is not in the brief; leave it out")
        if bad:
            out.append(f"slide {k}: " + ", ".join(f"{x:g} in {sid}" for sid, x in bad[:12]) + " not in the brief or "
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

def _paras(v) -> list[str]:
    if v is None:
        return [""]
    if isinstance(v, list):
        return [str(x) for x in v] or [""]
    return str(v).split("\n")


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


def _fill_frame(tf, paras: list[str], sample_chars: int | None = None):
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
    new_chars = len("\n".join(paras))
    if sample_chars and new_chars > sample_chars * 1.15:          # longer than the example: set smaller to stay in the box
        f = max(0.7, math.sqrt(sample_chars * 1.15 / new_chars))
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


def _fill_chart(gf, data: dict):
    from pptx.chart.data import CategoryChartData
    ch = gf.chart
    cd = CategoryChartData()
    cd.categories = [str(c) for c in data.get("categories") or []]
    for s in data.get("series") or []:
        cd.add_series(str(s.get("name") or ""), [None if v is None else float(v) for v in s.get("values") or []])
    ch.replace_data(cd)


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
        for sl in by_n[n]["slots"]:
            sh = shapes.get(int(sl["id"].split(".")[1]))
            if sh is None:
                continue
            sid = sl["id"]
            if sl["kind"] == "text":
                if sid in texts:
                    _fill_frame(sh.text_frame, _paras(texts[sid]), sl["chars"])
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
                    _fill_chart(sh, v)
                else:
                    sh._element.getparent().remove(sh._element)
                    removed.append(f"{made}:{sid}")
    for sl in srcs:
        _drop_slide(prs, sl)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return {"pptx": str(out), "slides": made, "cleared": cleared, "removed": removed, "skipped": skipped}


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
- Never invent a fact to fill a slot: no number, date, name, audience or trend the brief and its files do not give.
  A figure computed from given ones (a sum, a share, a prior year from a growth rate) is fine: list each in
  "derived" at the top level of the JSON, {"42.3": "48.2 / 1.14"}, using only given numbers. "Fell" or "rose"
  needs both figures. A cover line naming an audience or a date the brief does not give is "".
  A chart needs at least two given values: when the example's kind of data is not given, chart given figures of
  one kind (regions, segments, years) in its place. A chart category with no given value is left out, a table column with no given values is
  dropped (or its cells left ""), and a slot with nothing true to say is ""."""


def _compact(bp: dict) -> str:
    rows = []
    for s in bp["slides"]:
        rows.append(f"Example slide {s['n']} ({s['role']}, layout {s['layout']!r}):")
        for sl in s["slots"]:
            if sl["kind"] == "text":
                tag = " chrome" if sl["chrome"] else ""
                rows.append(f"  text {sl['id']}{tag}: {len(sl['sample'])} paragraph(s), {sl['chars']} chars, "
                            f"{sl['size'] or '?'} pt, box {sl['box']}: {json.dumps(sl['sample'])[:300]}")
            elif sl["kind"] == "table":
                rows.append(f"  table {sl['id']}: {sl['rows']}x{sl['cols']}, header {json.dumps(sl['sample'][0] if sl['sample'] else [])[:200]}")
            elif sl["kind"] == "chart":
                ser = sl.get("series") or []
                rows.append(f"  chart {sl['id']}: {sl['type']}, {len(sl.get('categories') or [])} categories, "
                            f"series {[x['name'] for x in ser]}" if sl.get("categories") is not None else
                            f"  chart {sl['id']}: {sl['type']} (kept as drawn)")
    return "\n".join(rows)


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
    bad = check(bp, plan) + unsupported(plan, brief)
    if bad:
        fix = user + "\n\nYOUR PLAN\n" + json.dumps(plan)[:30000] + "\n\nFix these and return the whole plan again:\n- " + "\n- ".join(bad[:60])
        try:
            plan2 = B._call(client, model, SYSTEM, fix, task_id + "-follow-fix", max_tokens=16000)
            if len(check(bp, plan2)) + len(unsupported(plan2, brief)) < len(bad):
                plan = plan2
        except Exception as e:  # noqa: BLE001 - the first plan is used; its gaps are emptied and reported
            print(f"follow: repair round failed: {type(e).__name__}: {e}", file=sys.stderr)
    out = Path(workdir) / "deck.pptx"
    res = fill(example, plan, str(out), bp)
    notes = [f"It follows {bp['file']} slide by slide: its layouts, shapes, colours and fonts, with the new content."]
    if res["removed"]:
        notes.append(f"{len(res['removed'])} chart(s) or table(s) of the example were left out: the brief had no data for them.")
    left = unsupported(plan, brief)
    if left:
        notes.append("Check these figures: they are not in what you gave me (" + "; ".join(left)[:400] + ").")
    if res["cleared"]:
        notes.append(f"{len(res['cleared'])} text box(es) of the example had nothing to say in the new deck and were left empty.")
    (Path(workdir) / "follow_plan.json").write_text(json.dumps({"example": str(example), "plan": plan, "result": res}, indent=1))
    return dict(res, notes=notes, blueprint=bp)
