"""Every file the app makes, checked against the file formats' own rules and by a second program: the ISO 29500 schemas
(where they are on this computer, see SCHEMAS), the package's own order, LibreOffice, and python-pptx / openpyxl / docx.
Charts have to be charts with their numbers behind them, formulas formulas with their results.

python testkit/technical.py office --app DIR [--only FOLDER]    FOLDER: check the files that are in there instead"""
from __future__ import annotations

import io
import os
import posixpath
import re
import subprocess
import zipfile
from pathlib import Path

from .lab import App

SCHEMAS = next((p for p in (Path("/mnt/skills/public/docx/scripts/office/schemas"), Path(__file__).with_name("schemas")) if p.is_dir()), None)
ISO = "ISO-IEC29500-4_2016"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
STRICT = {"http://schemas.openxmlformats.org/wordprocessingml/2006/main": "wml.xsd", "http://schemas.openxmlformats.org/spreadsheetml/2006/main": "sml.xsd",
          "http://schemas.openxmlformats.org/presentationml/2006/main": "pml.xsd", "http://schemas.openxmlformats.org/drawingml/2006/chart": "dml-chart.xsd",
          "http://schemas.openxmlformats.org/drawingml/2006/main": "dml-main.xsd"}
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_sch: dict = {}


def schema(ns):
    from lxml import etree
    if ns not in _sch:
        _sch[ns] = None
        if SCHEMAS and ns in STRICT:
            _sch[ns] = etree.XMLSchema(etree.parse(str(SCHEMAS / ISO / STRICT[ns])))
    return _sch[ns]


def plain(root):
    """The part as a reader sees it that knows only the standard: what is marked as ignorable goes, a choice becomes its
    fallback, and extension lists are empty."""
    from lxml import etree
    skip = set()
    for e in root.iter():
        if isinstance(e.tag, str) and e.get(MC + "Ignorable"):
            skip |= {e.nsmap.get(p) for p in e.get(MC + "Ignorable").split()}
    for e in list(root.iter()):
        if not isinstance(e.tag, str):
            if e.getparent() is not None:
                e.getparent().remove(e)
            continue
        for a in list(e.attrib):
            if a.startswith(MC) or a.startswith("{") and a[1:].split("}")[0] in skip:
                del e.attrib[a]
        q = etree.QName(e)
        if q.namespace in skip and e.getparent() is not None:
            e.getparent().remove(e)
        elif e.tag == MC + "AlternateContent":
            p, at = e.getparent(), e.getparent().index(e)
            for c in (e.findall(MC + "Fallback") or [[]])[0]:
                p.insert(at, c)
                at += 1
            p.remove(e)
        elif q.localname == "extLst" and e.getparent() is not None:
            e.getparent().remove(e)
    return etree.fromstring(etree.tostring(root))


def package(p: Path) -> list[str]:
    """What Office would repair or refuse in this .docx, .xlsx or .pptx."""
    from lxml import etree
    bad: list[str] = []
    try:
        z = zipfile.ZipFile(p)
    except Exception as e:  # noqa: BLE001
        return [f"no zip: {e}"]
    names = [i.filename for i in z.infolist()]
    low = [n.lower() for n in names]
    if len(set(low)) != len(low):
        bad.append(f"two parts with one name: {sorted({n for n in low if low.count(n) > 1})[:3]}")
    if z.testzip():
        bad.append(f"damaged part {z.testzip()}")
    if "[Content_Types].xml" not in names:
        return bad + ["no [Content_Types].xml"]
    ct = etree.fromstring(z.read("[Content_Types].xml"))
    defaults = {e.get("Extension").lower() for e in ct if e.tag.endswith("Default")}
    over = [e.get("PartName") for e in ct if e.tag.endswith("Override")]
    for n in names:
        if n != "[Content_Types].xml" and not n.endswith("/") and "/" + n not in over and n.rsplit(".", 1)[-1].lower() not in defaults:
            bad.append(f"{n} has no content type")
    bad += [f"{n} is listed and not there" for n in over if n.lstrip("/") not in names]
    seen = {}
    for n in names:
        if n.endswith(".rels"):
            base = posixpath.dirname(posixpath.dirname(n))
            ids = set()
            for r in etree.fromstring(z.read(n)):
                if r.get("Id") in ids:
                    bad.append(f"{n}: {r.get('Id')} twice")
                ids.add(r.get("Id"))
                if r.get("TargetMode") != "External":
                    t = r.get("Target")
                    full = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t))
                    if full not in names and not t.startswith("#"):
                        bad.append(f"{n}: {r.get('Id')} leads to {full}, which is not there")
            seen[posixpath.join(base, posixpath.basename(n)[:-5])] = ids
    for n in names:
        if not n.endswith((".xml", ".vml")) or n == "[Content_Types].xml":
            continue
        try:
            root = etree.fromstring(z.read(n))
        except etree.XMLSyntaxError as e:
            bad.append(f"{n} is not XML: {e}")
            continue
        used = {v for e in root.iter() if isinstance(e.tag, str) for a, v in e.attrib.items() if a.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}")}
        lost = {u for u in used if u and u not in seen.get(n, set())}
        if lost:
            bad.append(f"{n} uses {sorted(lost)[:3]}, which its relationships do not hold")
        ns = etree.QName(root).namespace
        if ns in STRICT and (s := schema(ns)) is not None:
            r = plain(root)
            if not s.validate(r):
                kinds: dict[str, int] = {}
                for e in s.error_log:
                    m = re.sub(r"\{[^}]*\}", "", e.message)
                    if "'zoom'" in m and "'percent'" in m:      # Word's own old templates leave it out, and Word opens them without a word
                        continue
                    kinds[m[:230]] = kinds.get(m[:230], 0) + 1
                bad += [f"{n}: {m}" + (f" ({k} times)" if k > 1 else "") for m, k in sorted(kinds.items(), key=lambda x: -x[1])[:4]]
        if n.startswith("ppt/slides/slide"):
            ids = [e.get("id") for e in root.iter() if isinstance(e.tag, str) and e.tag.endswith("}cNvPr")]
            if len(set(ids)) != len(ids):
                bad.append(f"{n}: two shapes with one id")
        if n.startswith("word/document"):
            ids = [e.get(f"{{{W}}}id") for e in root.iter(f"{{{W}}}bookmarkStart")]
            if len(set(ids)) != len(ids):
                bad.append(f"{n}: two bookmarks with one id")
    return bad


def alive(p: Path) -> tuple[list[str], dict]:
    """Charts with numbers behind them, formulas with results."""
    bad, n = [], {}
    if p.suffix == ".pptx":
        from pptx import Presentation

        def shapes(ss):
            for s in ss:
                yield s
                if s.shape_type == 6:
                    yield from shapes(s.shapes)
        n["charts"] = n["tables"] = 0
        for i, sl in enumerate(Presentation(str(p)).slides, 1):
            for s in shapes(sl.shapes):
                if getattr(s, "has_table", False) and s.has_table:
                    n["tables"] += 1
                if getattr(s, "has_chart", False) and s.has_chart:
                    n["charts"] += 1
                    c = s.chart
                    vals = [v for pl in c.plots for se in pl.series for v in se.values]
                    if not any(v is not None for v in vals):
                        bad.append(f"slide {i}: the chart holds no numbers")
                    wp = c.part.chart_workbook.xlsx_part
                    if wp is None:
                        bad.append(f"slide {i}: 'Edit data' has no workbook behind the chart")
                    else:
                        import openpyxl
                        wb = openpyxl.load_workbook(io.BytesIO(wp.blob))
                        cells = {round(float(c.value), 6) for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float))}
                        off = [v for v in vals if v is not None and round(float(v), 6) not in cells]
                        if off:
                            bad.append(f"slide {i}: the workbook behind the chart does not hold {off[:3]}")
    if p.suffix in (".xlsx", ".xlsm"):
        import openpyxl
        f, v = openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True)
        n = {"formulas": 0, "charts": 0}
        empty, err = [], []
        for ws in f.worksheets:
            n["charts"] += len(ws._charts)
            for row in ws.iter_rows():
                for c in row:
                    if c.data_type == "f":
                        n["formulas"] += 1
                        x = v[ws.title][c.coordinate].value
                        if x is None:
                            empty.append(f"{ws.title}!{c.coordinate}")
                        elif isinstance(x, str) and x.startswith("#"):
                            err.append(f"{ws.title}!{c.coordinate} {x}")
        if empty:
            bad.append(f"{len(empty)} of {n['formulas']} formulas have no stored result, a preview or a phone shows them empty: {empty[:3]}")
        if err:
            bad.append(f"{len(err)} formulas show an error: {err[:3]}")
    return bad, n


def second(p: Path, work: Path) -> list[str]:
    """Does LibreOffice open it, and how many pages are there?"""
    out = work / "second"
    out.mkdir(exist_ok=True)
    r = subprocess.run(["soffice", f"-env:UserInstallation=file://{work}/lo", "--headless", "--convert-to", "pdf", "--outdir", str(out), str(p)], capture_output=True, text=True, timeout=300)
    pdf = out / (p.stem + ".pdf")
    if not pdf.exists():
        return [f"LibreOffice does not open it: {(r.stderr or r.stdout)[-160:]}"]
    pdf.unlink()
    return []


def check(p: Path, work: Path) -> dict:
    if p.suffix == ".pdf":
        import pypdfium2
        from pypdf import PdfReader
        bad = []
        try:
            r = PdfReader(str(p), strict=True)
            t = "".join(x.extract_text() for x in r.pages)
            if not t.strip():
                bad.append("no text in it")
            for x in r.pages:
                for f in ((x.get("/Resources") or {}).get("/Font") or {}).values():
                    fo = f.get_object()
                    de = fo.get("/FontDescriptor") or (fo.get("/DescendantFonts") or [{}])[0]
                    de = de.get_object() if hasattr(de, "get_object") else de
                    de = de.get("/FontDescriptor", de)
                    de = de.get_object() if hasattr(de, "get_object") else de
                    if not any(k in de for k in ("/FontFile", "/FontFile2", "/FontFile3")) and not re.match(r"/(Helvetica|Times|Courier|Symbol|ZapfDingbats)", str(fo.get("/BaseFont"))):      # those every reader has
                        bad.append(f"font {fo.get('/BaseFont')} is not in the file")
            doc = pypdfium2.PdfDocument(str(p))
            for i in range(len(doc)):
                doc[i].render(scale=.3)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{type(e).__name__}: {e}"[:200])
        return {"file": p.name, "bad": sorted(set(bad))}
    bad = package(p)
    try:
        b, n = alive(p)
    except Exception as e:  # noqa: BLE001
        b, n = [f"the second reader stops: {type(e).__name__}: {e}"[:200]], {}
    return {"file": p.name, "bad": bad + b + second(p, work), **n}


MD = """# Rent review

The rent rose by 4.2% in June [1].

## Figures

| Store | Rent | Margin |
|---|---:|---:|
| North | 1,250 | 31.5% |
| South | 980 | 27.3% |

- first point
- second point
  1. inside
  2. inside again

> A quote from the lender.

```chart
{"type": "bar", "title": "Rent by store", "labels": ["North", "South"], "values": [1250, 980]}
```

إيجار الشهر مرتفع. Loyer élevé à l’été.

[1]: https://example.com/rent
"""


def makers() -> list[tuple[str, list]]:
    ed = lambda p, *ops: ["edit_office_file", {"path": p, "operations": list(ops)}]
    kinds = ("column", "bar", "line", "pie", "area", "scatter", "doughnut", "stacked", "combo", "waterfall")
    out = [("a document", ["make_document", {"markdown": MD, "filename": "review.docx"}]),
           ("a document with a brand", ["make_document", {"markdown": MD, "filename": "brand.docx", "brand": "navy #14304F, amber #E8A33D, Georgia headings, footer 'Ridge | Confidential'"}]),
           ("a PDF", ["make_pdf", {"markdown": MD, "filename": "review.pdf"}]),
           ("a new workbook with formulas", ["write_cells", {"path": "new.xlsx", "sheet": "Plan", "cells": [{"ref": "A1", "value": "Rent"}, {"ref": "B1", "value": 1250}, {"ref": "B2", "value": "=B1*1.05"}, {"ref": "B3", "value": "=SUM(B1:B2)"}]}]),
           ("cells, rows, sheets", ed("plan.xlsx", {"op": "set_cell", "sheet": "Plan", "cell": "B5", "value": 4242}, {"op": "insert_rows", "sheet": "Plan", "row": 3, "count": 2}, {"op": "add_sheet", "name": "More"}, {"op": "rename_sheet", "sheet": "Notes", "name": "Remarks & more"}, {"op": "freeze_panes", "sheet": "Plan", "cell": "A2"}, {"op": "set_format", "sheet": "Plan", "range": "B1:B9", "format": "#,##0"}, {"op": "add_comment", "sheet": "Plan", "cell": "B2", "text": "checked"})),
           ("text in a document", ed("Reports 2026/memo.docx", {"op": "append_paragraph", "text": "At the end"}, {"op": "insert_after", "find": "Paragraph 2", "text": "In between"}, {"op": "replace_text", "find": "Paragraph 3", "replace": "Third part"})),
           ("tracked text", ed("Reports 2026/memo.docx", {"op": "replace_text", "find": "Paragraph 5", "replace": "Fifth part", "tracked": True}, {"op": "delete_paragraph", "find": "Paragraph 7", "tracked": True})),
           ("slides", ed("board.pptx", {"op": "set_title", "slide": 2, "text": "Rent is up"}, {"op": "duplicate_slide", "slide": 2}, {"op": "move_slide", "slide": 1, "to": 3}, {"op": "set_notes", "slide": 1, "text": "say this"}, {"op": "delete_slide", "slide": 4}))]
    for i, k in enumerate(kinds):
        out.append((f"a {k} chart", ["add_chart", {"deck": "charts.pptx", "slide": i + 1, "kind": k, "categories": ["Q1", "Q2", "Q3"], "series": {"Rent": [10, 12.5, 14], "Plan": [9, 11, 13]} if k not in ("pie", "doughnut", "waterfall") else {"Rent": [10, 12.5, 14]}, "title": "Rent"}]))
    out += [("a table on a slide", ["add_table", {"deck": "charts.pptx", "slide": 11, "rows": [["Store", "Rent"], ["North", "1,250"], ["South", "980"]]}]),
            ("a text file to Word", ["convert_document", {"path": "notes.md", "to": "docx"}]), ("Word to PDF", ["convert_document", {"path": "review.docx", "to": "pdf"}]),
            ("a sheet to PDF", ["convert_document", {"path": "plan.xlsx", "to": "pdf"}]), ("a deck to PDF", ["convert_document", {"path": "charts.pptx", "to": "pdf"}])]
    return out


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 1, only: str = "", say=print) -> dict:
    rows = []
    if only:
        files = [p for p in sorted(Path(only).rglob("*")) if p.suffix in (".docx", ".xlsx", ".xlsm", ".pptx", ".pdf") and not p.name.startswith("~")]
        said = []
    else:
        import random

        from pptx import Presentation

        from .undo import fixture, snap
        d = work / "made"
        d.mkdir()
        fixture(d, random.Random(seed))
        (d / "big.csv").unlink()
        p = Presentation()
        for _ in range(12):
            p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Rent"
        p.save(d / "charts.pptx")
        for f in d.rglob("*.*"):                          # what was there before must be right, or the finding would be ours
            if f.suffix in (".docx", ".xlsx", ".pptx") and package(f):
                say(f"note: {f.name} was not right before: {package(f)}")
        was, app, said = snap(d), App(app_dir, work), []
        app.model.last_len = 20_000
        try:
            app.project(d)
            sid = app.chat(d)
            for what, call in makers():
                n, before = len(app.model.seen), snap(d)
                app.send(sid, "Go on, please", [{"calls": [call]}, {"text": "It is made."}])
                app.wait(sid, 200)
                got = next((r["last"] for r in app.model.seen[n:] if r["main"] and r["step"] == 1), "")
                same = snap(d) == before
                said.append({"what": what, "made": not same, "said": got[:300]})
                if same:
                    say(f"note: '{what}' made nothing: {got[:200]!r}")
        finally:
            app.close()
        now = snap(d)
        files = [d / f for f in sorted(now) if now[f] != was.get(f) and Path(f).suffix in (".docx", ".xlsx", ".pptx", ".pdf")]
    for p in files:
        r = check(p, work)
        rows.append(r)
        say(f"{'FIND' if r['bad'] else 'ok  '} {p.name} {({k: v for k, v in r.items() if k not in ('file', 'bad')} or '')}" + "".join(f"\n       {b}" for b in r["bad"][:8]))
    bad = [r for r in rows if r["bad"]]
    none = [s["what"] for s in said if not s["made"]]
    return {"said": f"{len(rows) - len(bad)} of {len(rows)} files are clean" + ("" if SCHEMAS else ", without the schemas (NOT RUN: they are not on this computer)") + (f"; not made: {', '.join(none)}" if none else ""),
            "files": rows, "steps": said, "faults": bad, "pass": bool(rows) and not bad and bool(SCHEMAS)}
