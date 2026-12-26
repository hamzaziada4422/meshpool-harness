"""The exhibits of the decision pages in a Word file: charts Word can edit, one across the page or two beside each other, each headed
by what it shows. In Markdown they are a fence:

    ```exhibits
    [{"kind": "cases", "head": "...", "unit": "...", "rows": [{"label": "...", "value": "..."}], "line": {...}}, {...}]
    ```

read(text)                  (the exhibits, what is wrong with them in plain words)
write(doc, exs, room, ...)  puts them at the end of the document; room in points
"""
from __future__ import annotations

import json
import re

from . import amount as A, exhibits as X

LOOK = {"main": "2F5D8C", "dark": "1F3A5F", "quiet": "A9B7C6", "bad": X.RED, "line": "222222", "text": "222222", "muted": "5F6B7A", "ground": "FFFFFF",
        "size": 10, "font": "Calibri"}
FENCES = ("exhibit", "exhibits")
_CT = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
FENCE = re.compile(r"(?ms)^[ \t]*```[ \t]*exhibits?[ \t]*\n(.*?)^[ \t]*```[ \t]*$")
HIGH = {1: 2.0, 2: 1.95}                                   # inches a chart is high, alone or beside another


_LANG = re.compile(r'"lang"\s*:\s*"([A-Za-z]{2})')
_COMMA = re.compile(r'"[^"\d]{0,4}\d[\d .\u00a0\u202f]*,\d{1,2}(?!\d)[^"\d]{0,14}"')            # "8,9 %", "41,5 M€"


def _tongue(text: str, exs: list[dict]) -> str:
    """The language the document is written in: what its writer says, what was asked for, else what the block itself shows. "xx" for figures with
    a decimal comma in a language nobody named: they are written that way, and no word of ours stands beside them."""
    from .common import is_rtl
    from . import record as REC
    said = next((str(e["lang"]) for e in exs if e.get("lang")), "") or next(iter(_LANG.findall(text)), "") or next((str(f["lang"]) for f in (REC.sheet() or {}).get("files") or [] if f.get("kind") == "document" and f.get("lang")), "")
    return said.lower()[:2] or ("ar" if any(is_rtl(X.text(e.get("head"))) for e in exs) else "xx" if _COMMA.search(text) else "en")


def read(text: str, whole: str = "") -> tuple[list[dict], list[str]]:
    """The exhibits of one block. whole: all blocks of the document, which is in one language whatever one block alone shows."""
    try:
        got = json.loads(text)
    except ValueError as e:
        return [], [f"an exhibits block is no valid JSON ({str(e)[:80]})"]
    exs = [e for e in (got if isinstance(got, list) else [got]) if isinstance(e, dict)]
    lang = _tongue(whole or text, exs)
    exs = [X.settle(dict(e, lang=lang)) for e in exs]
    said = [f"the exhibit \"{e.get('head', '')[:60]}\": {f}" for e in exs for f in X.faults(e)]
    if lang == "xx":
        said.append('say in each exhibit which language the document is in, with two letters ("lang": "fr"): its figures and the words around them are written that way')
    if not exs:
        said.append("an exhibits block holds no exhibit")
    if len(exs) > 2:
        said.append("an exhibits block holds one exhibit, or two that stand beside each other")
    for e in exs:
        if e["kind"] in X.CHARTS and drawable(e) and (long_ := X.long_labels(e, 3.0 if len(exs) > 1 else 6.2, 2 if len(exs) > 1 and _rtl(e) else 3)):
            said.append(f"the exhibit \"{e['head'][:60]}\" has labels too long for their place: {', '.join(long_)}. Say each in two or three words")
    return exs, said


def _rtl(ex) -> bool:
    from .common import is_rtl
    return is_rtl(ex.get("head") or "")


def drawable(ex: dict) -> bool:
    if ex["kind"] not in X.CHARTS:
        return False
    try:
        cats, series, _way = X._series(ex, LOOK)
        return len(cats) > 1 and any(v is not None for s in series for v in s["values"])
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return False


def as_rows(ex: dict) -> list[list[str]]:
    """An exhibit that is no chart, or cannot be drawn as one: the table a reader still gets its figures from."""
    from .decision_page import _table_rows
    if ex["kind"] == "flow":
        return [[A.word(k, ex.get("lang") or "") for k in ("from", "to", "paid")], *[[X.text(p.get(k)) for k in ("from", "to", "what")] for p in ex.get("payments") or [] if isinstance(p, dict)]]
    if ex["kind"] in ("table", "grid"):
        try:
            return _table_rows(ex)[0]
        except (KeyError, TypeError, IndexError):
            return []
    pts = [p for p in [ex.get("start"), *(ex.get("steps") or []), ex.get("end"), *(ex.get("rows") or [])] if isinstance(p, dict)]
    said = lambda p: X.show(ex, p["value"]) if p.get("value") is not None else A.word("until", ex.get("lang") or "", *(X.show(ex, p[k]) for k in ("low", "high"))) if None not in (p.get("low"), p.get("high")) else ""  # noqa: E731
    return [[A.word("case" if ex["kind"] == "cases" else "item", ex.get("lang") or ""), A.word("value", ex.get("lang") or "")], *[[p["label"], said(p)] for p in pts]] if pts else []


def _chart(doc, par, ex: dict, w: float, h: float, look: dict, no: int) -> None:
    """A chart Word can edit, with its own small workbook, in the paragraph."""
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml
    from .decision_page import alt
    xml, xlsx = X.chart_parts(ex, w, h, look)
    pkg, n = doc.part.package, 1
    names = {str(p.partname) for p in pkg.iter_parts()}
    while f"/word/charts/chart{n}.xml" in names:
        n += 1
    book = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{n}.xlsx"), _XLSX, xlsx, pkg)
    part = Part(PackURI(f"/word/charts/chart{n}.xml"), _CT, xml, pkg)
    rid = part.relate_to(book, _REL + "package")
    part._blob = re.sub(rb'(<c:externalData[^>]*r:id=")[^"]*(")', lambda m: m.group(1) + rid.encode() + m.group(2), xml)
    rel, emu = doc.part.relate_to(part, _REL + "chart"), lambda v: int(v * 914400)
    from xml.sax.saxutils import quoteattr
    par.add_run()._r.append(parse_xml(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{emu(w)}" cy="{emu(h)}"/><wp:docPr id="{9000 + n}" name="Exhibit {no}" descr={quoteattr(alt(ex))}/>'
        '<wp:cNvGraphicFramePr/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        f'<c:chart r:id="{rel}"/></a:graphicData></a:graphic></wp:inline></w:drawing>'))


def write(doc, exs: list[dict], room: float, first: int = 1, font: str | None = None, table=None) -> int:
    from . import exhibits as X
    face = X.FACE.set(font or LOOK["font"])                # its words are measured in the document's own typeface
    try:
        return _write(doc, exs, room, first, font, table)
    finally:
        X.FACE.reset(face)


def _write(doc, exs: list[dict], room: float, first: int, font: str | None, table) -> int:
    """The exhibits at the end of the document, numbered from `first`; the next number. `table(rows)` writes a table in the
    document's own look, for an exhibit that is one."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    from meshpool_harness import rtl as RTL
    from .decision_page import unit_line
    no, charts = first, [e for e in exs[:2] if drawable(e)]
    rtl = any(RTL.is_rtl(e["head"]) for e in exs)
    look = {**LOOK, "font": font or LOOK["font"], "rtl": rtl}

    def head(par, ex, k):
        par.paragraph_format.space_after, par.paragraph_format.keep_with_next = Pt(0), True
        r = par.add_run(f"{k}  {ex['head']}")
        r.bold = True
        if said := unit_line(ex):
            r2 = par.add_run()
            r2.add_break()
            r2 = par.add_run(said)
            r2.font.size, r2.font.color.rgb = Pt(10), RGBColor.from_string(LOOK["muted"])

    if len(charts) == 2:
        t = doc.add_table(rows=2, cols=2)                  # heads on one line, whatever their length
        pr = t._tbl.tblPr
        mar = OxmlElement("w:tblCellMar")
        for side, v in (("left", 80), ("right", 80)):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:w"), str(v))
            el.set(qn("w:type"), "dxa")
            mar.append(el)
        at = pr.find(qn("w:tblLook"))
        at.addprevious(mar) if at is not None else pr.append(mar)
        half = room / 2
        for k, e in enumerate(charts):
            for r in t.rows:
                r.cells[k].width = Pt(half)
            head(t.rows[0].cells[k].paragraphs[0], e, no + k)
            p = t.rows[1].cells[k].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            _chart(doc, p, e, half / 72 - 0.12, HIGH[2], look, no + k)
        for r in t.rows:
            r._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        if rtl:
            pr.get_or_add_bidiVisual()
        no += 2
    elif charts:
        head(doc.add_paragraph(), charts[0], no)
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        _chart(doc, p, charts[0], room / 72, HIGH[1], look, no)
        no += 1
    for e in exs:
        if any(e is c for c in charts):
            continue
        rows = as_rows(e)
        if rows and table:
            head(doc.add_paragraph(), e, no)
            table(rows)
            no += 1
    src = list(dict.fromkeys(e["source"] for e in exs if e.get("source")))
    tongue = next((e["lang"] for e in exs if e.get("lang")), "")
    line = A.word("rounded", tongue) if any(X.rounded(e) for e in exs) else ""
    if src or line:
        p = doc.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(2), Pt(8)
        word = A.word("source", tongue)
        said = ("" if word and src[0].casefold().startswith(word.strip(" :\u00a0").casefold()) else word) + "; ".join(src) if src else ""
        r = p.add_run(" ".join(t for t in (said + "." if said and line and said[-1] != "." else said, line) if t))
        r.font.size, r.font.color.rgb = Pt(10), RGBColor.from_string(LOOK["muted"])
    return no

