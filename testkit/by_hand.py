"""What a person does with a file outside meshpool: look at it as Word, PowerPoint or Excel would show it, and change it.
testkit/user_session.py uses it; it also runs alone, for the reader of the files.

    python testkit/by_hand.py draw FILE OUT_DIR                       each page as a picture at normal size, and what is where
    python testkit/by_hand.py cell FILE "Inputs!C5" 10%               type into a cell; every formula is worked out again
    python testkit/by_hand.py words FILE "old words" "new words"      change words in a memo or on a slide
    python testkit/by_hand.py add FILE "after this paragraph" "..."   a new paragraph after the one with these words
    python testkit/by_hand.py cut FILE "words of the paragraph"       take the paragraph out

A sheet is drawn as the grid with its letters and row numbers, one picture for each screen of it, not as it would print.
A changed file keeps everything else byte for byte as far as it can: only the cell and the worked-out values, or only the
words, are written.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
SHEETS, WORDS, SLIDES = (".xlsx", ".xlsm", ".xls", ".csv", ".ods"), (".docx", ".doc", ".rtf", ".odt", ".dotx"), (".pptx", ".ppt", ".potx")
PICTURES, PLAIN = (".png", ".jpg", ".jpeg", ".gif", ".webp"), (".txt", ".eml", ".md", ".html", ".json", ".xml", ".ics")
MOST = 80                                # pictures of one file; a person does not scroll through 200,000 rows
# After which children of <worksheet> the page settings stand, in the order the file format asks for.
BEFORE_PRINT = ["sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr", "sheetProtection", "protectedRanges",
                "scenarios", "autoFilter", "sortState", "dataConsolidate", "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting",
                "dataValidations", "hyperlinks"]


def app_of(p: Path) -> str:
    s = p.suffix.lower()
    return "Excel" if s in SHEETS else "Word" if s in WORDS else "PowerPoint" if s in SLIDES else "the PDF viewer" if s == ".pdf" else "the picture viewer" if s in PICTURES else "a text window"


def convert(src: Path, to: str, out: Path, timeout: int = 85) -> Path:
    """One run of LibreOffice with a profile of its own, so nothing is shared with the app and nothing stays behind."""
    with tempfile.TemporaryDirectory(prefix="us-lo-") as d:
        r = subprocess.run(["soffice", f"-env:UserInstallation=file://{d}/u", "--headless", "--norestore", "--convert-to", to, "--outdir", str(out), str(src)],
                           capture_output=True, text=True, timeout=timeout)
    got = out / f"{src.stem}.{to.split(':')[0]}"
    if not got.exists():
        raise ValueError(f"{src.name} can't be opened: {(r.stderr or r.stdout).strip()[:200] or 'the program gives no reason'}")
    return got


# --------------------------------------------------------------------------------------------------------- as Excel shows it
def _xml(data: bytes):
    from lxml import etree
    return etree.fromstring(data, etree.XMLParser(huge_tree=True, resolve_entities=False))


def _bytes(root) -> bytes:
    from lxml import etree
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def sheet_parts(z: zipfile.ZipFile) -> list[tuple[str, str, bool]]:
    """(name of the tab, file in the zip, hidden), in the order of the tabs."""
    book, rels = _xml(z.read("xl/workbook.xml")), _xml(z.read("xl/_rels/workbook.xml.rels"))
    where = {r.get("Id"): r.get("Target") for r in rels}
    out = []
    for s in book.iter(f"{{{NS}}}sheet"):
        t = where.get(s.get(RID)) or ""
        out.append((s.get("name"), t.lstrip("/") if t.startswith("/") else "xl/" + t, s.get("state") in ("hidden", "veryHidden")))
    return out


def screen_copy(src: Path, out: Path) -> list[str]:
    """A copy whose pages are screens: letters and row numbers shown, true size, no print area and no page breaks of its own."""
    from lxml import etree
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        parts = sheet_parts(z)
        pages = {p for _, p, _ in parts if "/worksheets/" in p}
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename == "xl/workbook.xml":
                root = _xml(data)
                for d in list(root.iter(f"{{{NS}}}definedName")):
                    if d.get("name") in ("_xlnm.Print_Area", "_xlnm.Print_Titles"):
                        d.getparent().remove(d)
                data = _bytes(root)
            elif item.filename in pages:
                root = _xml(data)
                for tag in ("printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks", "colBreaks"):
                    for e in root.findall(f"{{{NS}}}{tag}"):
                        root.remove(e)
                for e in root.iter(f"{{{NS}}}pageSetUpPr"):
                    e.attrib.pop("fitToPage", None)
                at = max([i for i, e in enumerate(root) if isinstance(e.tag, str) and etree.QName(e).localname in BEFORE_PRINT], default=-1) + 1
                new = [("printOptions", {"headings": "1", "gridLines": "1", "gridLinesSet": "1"}),
                       ("pageMargins", {"left": "0.1", "right": "0.1", "top": "0.35", "bottom": "0.1", "header": "0.08", "footer": "0"}),
                       ("pageSetup", {"paperSize": "8", "orientation": "landscape", "scale": "100", "pageOrder": "downThenOver"}), ("headerFooter", {})]
                for k, (tag, at_) in enumerate(new):
                    e = etree.Element(f"{{{NS}}}{tag}", at_)
                    if tag == "headerFooter":
                        etree.SubElement(e, f"{{{NS}}}oddHeader").text = '&L&"Arial,Bold"&9Sheet: &A'
                    root.insert(at + k, e)
                data = _bytes(root)
            w.writestr(item, data)
    return [n for n, _, hidden in parts if not hidden]


# ------------------------------------------------------------------------------------------------------------------ draw
def draw(src: Path, out: Path) -> dict:
    """Pages as pictures. {"app", "pages": [{"file", "on"}], "sheets", "notes", "text"}; raises ValueError when it can't be opened."""
    src, out = Path(src).resolve(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    app, ext = app_of(src), src.suffix.lower()
    if ext in PICTURES:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        im.thumbnail((1400, 1400))
        im.save(out / "page-01.png")
        return {"app": app, "pages": [{"file": str(out / "page-01.png"), "on": ""}]}
    if ext in PLAIN:
        return {"app": app, "pages": [], "text": src.read_text(encoding="utf-8", errors="replace")}
    if ext not in (*SHEETS, *WORDS, *SLIDES, ".pdf"):
        raise ValueError(f"no program on this computer opens {ext or 'such'} files")
    sheets, notes = [], []
    with tempfile.TemporaryDirectory(prefix="us-draw-") as tmp:
        t = Path(tmp)
        if ext == ".pdf":
            pdf = src
        elif app == "Excel":
            book = src if ext in (".xlsx", ".xlsm") else convert(src, "xlsx:Calc MS Excel 2007 XML", t / "x")
            try:
                sheets = screen_copy(book, t / "screens.xlsx")
            except (zipfile.BadZipFile, KeyError) as e:
                raise ValueError(f"{src.name} is damaged, Excel can't open it ({type(e).__name__})") from None
            pdf = convert(t / "screens.xlsx", 'pdf:calc_pdf_Export:{"PageRange":{"type":"string","value":"1-%d"}}' % MOST, t)
        else:
            pdf = convert(src, "pdf", t)
        r = subprocess.run(["pdftoppm", "-r", "96", "-l", str(MOST), "-png", str(pdf), str(out / "page")], capture_output=True, text=True, timeout=85)
        files = sorted(out.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[1]))
        if not files:
            raise ValueError(f"{src.name} can't be opened: {r.stderr.strip()[:200]}")
        on = [""] * len(files)
        if app == "Excel":                                   # which tab each screen is of: the first line of its page
            said = subprocess.run(["pdftotext", "-layout", "-l", str(MOST), str(pdf), "-"], capture_output=True, text=True, timeout=60).stdout.split("\f")
            now = ""
            for i in range(len(files)):
                m = re.search(r"^\s*Sheet: (.+?)\s*$", said[i] if i < len(said) else "", re.M)
                now = m[1] if m else now
                on[i] = now
    if ext == ".pptx":
        from pptx import Presentation
        notes = [s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide and s.notes_slide.notes_text_frame else "" for s in Presentation(src).slides]
    return {"app": app, "pages": [{"file": str(f), "on": o} for f, o in zip(files, on, strict=True)], "sheets": sheets, "notes": notes if any(notes) else []}


# ------------------------------------------------------------------------------------------------------------- by hand: Excel
def _typed(v: str):
    """What Excel makes of what was typed: a number, a percentage, a formula, or words."""
    s = v.strip()
    if s.startswith("="):
        return "f", s[1:]
    m = re.fullmatch(r"\(?(-?[\d,]*\.?\d+)\)?(%?)", s)
    if m and re.search(r"\d", m[1]):
        x = float(m[1].replace(",", "")) / (100 if m[2] else 1)
        return "n", repr(-x if s.startswith("(") else x)
    return "s", v


def _col(ref: str) -> int:
    n = 0
    for c in re.match(r"[A-Z]+", ref)[0]:
        n = n * 26 + ord(c) - 64
    return n


def set_cell(path: Path, where: str, value: str) -> str:
    """Types value into Sheet!B4 and works the whole workbook out again, as Excel does. Returns what the cell held before."""
    from lxml import etree
    from openpyxl import load_workbook
    path = Path(path)
    tab, _, ref = where.rpartition("!")
    ref, tab = ref.replace("$", "").upper(), tab.strip("'")
    if not re.fullmatch(r"[A-Z]{1,3}\d+", ref):
        raise ValueError(f"{where} is not a cell. Say it as Sheet!B4")
    with zipfile.ZipFile(path) as z:
        parts = sheet_parts(z)
        tab = tab or parts[0][0]
        part = next((p for n, p, _ in parts if n == tab), None)
        if part is None:
            raise ValueError(f"There is no sheet {tab!r}. There are: {', '.join(n for n, _, h in parts if not h)}")
        items = {i.filename: z.read(i.filename) for i in z.infolist()}
        order = z.infolist()
    before = load_workbook(path, read_only=False)[tab][ref].value
    q = lambda t: f"{{{NS}}}{t}"  # noqa: E731
    root = _xml(items[part])
    data, row_n = root.find(q("sheetData")), int(re.search(r"\d+", ref)[0])
    row = next((r for r in data if r.get("r") == str(row_n)), None)
    if row is None:
        row = etree.Element(q("row"), r=str(row_n))
        data.insert(sum(int(r.get("r")) < row_n for r in data), row)
    c = next((x for x in row if x.get("r") == ref), None)
    if c is None:
        c = etree.Element(q("c"), r=ref)
        row.insert(sum(_col(x.get("r")) < _col(ref) for x in row), c)
    for e in list(c):
        c.remove(e)
    c.attrib.pop("t", None)
    kind, v = _typed(value)
    if kind == "s":
        c.set("t", "inlineStr")
        t = etree.SubElement(etree.SubElement(c, q("is")), q("t"))
        t.text = v
    else:
        etree.SubElement(c, q("f" if kind == "f" else "v")).text = v
    items[part] = _bytes(root)
    if "xl/calcChain.xml" in items:                          # the list of formulas in the order of working out: Excel makes it again
        del items["xl/calcChain.xml"]
        items["xl/_rels/workbook.xml.rels"] = re.sub(rb"<Relationship [^>]*calcChain[^>]*/>", b"", items["xl/_rels/workbook.xml.rels"])
        items["[Content_Types].xml"] = re.sub(rb"<Override [^>]*calcChain[^>]*/>", b"", items["[Content_Types].xml"])

    def save(to: Path, parts_):
        with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as w:
            for i in order:
                if i.filename in parts_:
                    w.writestr(i, parts_[i.filename])
    trees = {p: _xml(items[p]) for _, p, _ in parts if "/worksheets/" in p}
    with tempfile.TemporaryDirectory(prefix="us-calc-") as tmp:
        empty = dict(items)
        for p, r in trees.items():                           # no kept values: the program has to work them all out
            for x in r.iter(q("c")):
                if x.find(q("f")) is not None and x.find(q("v")) is not None:
                    x.remove(x.find(q("v")))
            empty[p] = _bytes(r)
        ext = path.suffix.lower()
        save(Path(tmp) / f"in{ext}", empty)
        done = load_workbook(convert(Path(tmp) / f"in{ext}", "xlsx:Calc MS Excel 2007 XML", Path(tmp) / "o"), data_only=True)
        for n, p, _ in parts:
            if p not in trees:
                continue
            for x in trees[p].iter(q("c")):
                if x.find(q("f")) is None:
                    continue
                got = done[n][x.get("r")].value
                x.attrib.pop("t", None)
                if got is None:
                    continue
                if isinstance(got, bool):
                    x.set("t", "b")
                elif isinstance(got, str):
                    x.set("t", "e" if got.startswith("#") else "str")
                elif not isinstance(got, (int, float)):      # a date
                    from openpyxl.utils.datetime import to_excel
                    got = to_excel(got)
                etree.SubElement(x, q("v")).text = str(int(got)) if isinstance(got, bool) else repr(got) if isinstance(got, float) else str(got)
            items[p] = _bytes(trees[p])
        new = Path(tmp) / "new"
        save(new, items)
        shutil.copyfile(new, path)
    return "" if before is None else str(before)


# ------------------------------------------------------------------------------------------------- by hand: Word and PowerPoint
def _paragraphs(path: Path):
    """The opened file and all its paragraphs, also those in tables and boxes."""
    if path.suffix.lower() == ".docx":
        from docx import Document
        from docx.text.paragraph import Paragraph
        d = Document(path)
        return d, [Paragraph(p, d.element.body) for p in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p")]
    if path.suffix.lower() == ".pptx":
        from pptx import Presentation
        from pptx.text.text import _Paragraph
        d, out = Presentation(path), []
        for s in d.slides:
            out += [_Paragraph(p, None) for p in s._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}p")]
        return d, out
    raise ValueError(f"{path.name}: only a Word file (.docx) or slides (.pptx) can be changed this way")


def _find(path: Path, words: str):
    d, ps = _paragraphs(Path(path))
    same = lambda t: re.sub(r"\s+", " ", t.replace("\u00a0", " "))  # noqa: E731
    got = [p for p in ps if same(words) in same("".join(r.text for r in p.runs))]
    if len(got) != 1:
        raise ValueError(f"{'No place' if not got else f'{len(got)} places'} in {Path(path).name} {'has' if not got else 'have'} these words: {words[:80]!r}" + (". Give more of the sentence." if got else ""))
    return d, got[0]


def set_words(path: Path, old: str, new: str) -> None:
    d, p = _find(path, old)
    runs = [r for r in p.runs if r.text]
    text = "".join(r.text for r in runs)
    flat = re.search(r"\s+".join(map(re.escape, old.split())), text.replace("\u00a0", " "))
    a, b, at = flat.start(), flat.end(), 0
    first = True
    for r in runs:                                           # the new words take the look of the first old one
        t, s, e = r.text, max(a - at, 0), min(b - at, len(r.text))
        at += len(t)
        if s < e:
            r.text = t[:s] + (new if first else "") + t[e:]
            first = False
    d.save(path)


def add_after(path: Path, words: str, new: str) -> None:
    import copy
    d, p = _find(path, words)
    e = copy.deepcopy(p._p)
    p._p.addnext(e)
    twin = type(p)(e, None)
    runs = list(twin.runs)
    runs[0].text = new
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    d.save(path)


def cut(path: Path, words: str) -> None:
    d, p = _find(path, words)
    box = p._p.getparent()
    if len([x for x in box if x.tag == p._p.tag]) > 1:
        box.remove(p._p)
    else:                                                    # a cell or a box keeps one empty paragraph
        for r in p.runs:
            r.text = ""
    d.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("draw", "cell", "words", "add", "cut"))
    ap.add_argument("file", type=Path)
    ap.add_argument("rest", nargs="*")
    a = ap.parse_args(argv)
    if a.do == "draw":                                 # draw FILE OUT [FILE OUT ...], a line and a pages.json for each
        some = [str(a.file), *a.rest]
        for f, out in zip(some[::2], some[1::2], strict=True):
            try:
                got = draw(Path(f), Path(out))
            except (ValueError, OSError, subprocess.TimeoutExpired) as e:
                got = {"error": str(e)[:400]}
                Path(out).mkdir(parents=True, exist_ok=True)
            (Path(out) / "pages.json").write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps(got, ensure_ascii=False), flush=True)
        return int("error" in got)
    try:
        r = {"cell": set_cell, "words": set_words, "add": add_after, "cut": cut}[a.do](a.file, *a.rest)
        print(json.dumps({"before": r}, ensure_ascii=False))
    except (ValueError, OSError, subprocess.TimeoutExpired) as e:
        print(json.dumps({"error": str(e)[:400]}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
