"""A file the person brings, or one a script wrote on its own, is drawn from a copy where LibreOffice would draw it wrongly: a
loss as a profit, because its chart does not say that a negative value keeps its side (28 Dec 2026). The file itself stays."""
import subprocess
import zipfile
from pathlib import Path

import pytest

A, B = "Dublin", "Cork"


def deck(path, asked=None, values=(1310, -640)):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.oxml.ns import qn
    prs = Presentation()
    data = CategoryChartData()
    data.categories = [A, B]
    data.add_series("Result", values)
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 5000000, 4000000, data).chart
    s = ch.plots[0].series[0]
    s.points[1].format.fill.solid()
    own = s._element.find(qn("c:invertIfNegative"))
    if own is not None:
        s._element.remove(own)
    if asked is not None:
        s.invert_if_negative = asked
    prs.save(str(path))
    return path


def book(path, values=(1310, -640)):
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["Shop", "Result"], [A, values[0]], [B, values[1]]):
        ws.append(row)
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(ch, "D2")
    wb.save(path)
    return path


def sides(path):
    import re
    with zipfile.ZipFile(path) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if re.search(r"charts/chart\d+\.xml$", n))
    return re.findall(r"invertIfNegative val=\"(\w+)\"", xml)


@pytest.mark.parametrize("make, name, wanted", [
    (deck, "Board.pptx", ["0", "0"]), (book, "Budget.xlsx", ["0"]),
    (lambda p: deck(p, asked=True), "Board.pptx", ["0", "0"]),
])
def test_a_loss_keeps_its_side_in_the_copy_and_the_file_stays(tmp_path, make, name, wanted):
    from engines.forge.drawn_copy import for_libreoffice
    f = make(tmp_path / name)
    was = f.read_bytes()
    (tmp_path / "x").mkdir()
    drawn = for_libreoffice(f, tmp_path / "x")
    assert drawn != f and drawn.name == f.name and sides(drawn) == wanted
    assert f.read_bytes() == was
    with zipfile.ZipFile(f) as a, zipfile.ZipFile(drawn) as b:
        assert a.namelist() == b.namelist()
        assert [n for n in a.namelist() if a.read(n) != b.read(n)] == [n for n in a.namelist() if n.endswith("chart1.xml") or "/charts/chart" in n and n.endswith(".xml")]


@pytest.mark.parametrize("make, name", [
    (lambda p: deck(p, values=(1310, 640)), "Board.pptx"),                      # nothing under zero
    (lambda p: p.write_text("Shop,Result\nCork,-640\n") and p, "table.csv"),
    (lambda p: p.write_bytes(b"PK, but no office file") and p, "broken.pptx"),
])
def test_any_other_file_is_drawn_as_it_is(tmp_path, make, name):
    from engines.forge.drawn_copy import for_libreoffice
    f = make(tmp_path / name)
    (tmp_path / "x").mkdir()
    assert for_libreoffice(f, tmp_path / "x") == Path(f)


def _seen(monkeypatch):
    """What LibreOffice is handed, without LibreOffice."""
    from meshpool_harness import lo_run, lo_session, lo_shared, office_runtime
    seen = []

    def run(cmd, timeout):
        files = [c for c in cmd if str(c).endswith((".pptx", ".xlsx"))]
        out = Path(cmd[cmd.index("--outdir") + 1])
        for f in files:
            seen.append((Path(f).name, sides(f)))
            (out / (Path(f).stem + "." + cmd[cmd.index("--convert-to") + 1])).write_bytes(b"%PDF-1.4")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: "/opt/soffice")
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: None)
    monkeypatch.setattr(lo_shared, "run", lambda *a, **k: False)
    monkeypatch.setattr(lo_run, "run_soffice", run)
    return seen


@pytest.mark.parametrize("make, name", [(deck, "Board.pptx"), (book, "Budget.xlsx")])
def test_each_way_to_a_picture_draws_the_copy(tmp_path, monkeypatch, make, name):
    from engines.forge import common
    from meshpool_harness import office_guard, office_runtime, soffice_cli
    seen = _seen(monkeypatch)
    monkeypatch.setattr(common, "find_soffice", lambda *a, **k: "/opt/soffice")
    f = make(tmp_path / name)
    was = f.read_bytes()
    out = tmp_path / "out"
    out.mkdir()
    common.soffice_convert(str(f), "pdf", str(out))
    assert office_guard.convert(f)[0] == f.with_suffix(".pdf")
    monkeypatch.chdir(tmp_path)
    from meshpool_harness import lo_run
    assert soffice_cli._main(["soffice", "--headless", "--convert-to", "pdf", "--outdir", "out", name], lo_run, office_runtime) == 0
    assert (out / (f.stem + ".pdf")).is_file()
    assert [n for n, _ in seen] == [name] * 3 and all(s and set(s) == {"0"} for _, s in seen), seen
    assert f.read_bytes() == was


def test_a_new_workbook_or_deck_is_made_from_the_file_itself(tmp_path, monkeypatch):
    """Saved as another office file it is no picture: what the person asked of the chart stays."""
    from meshpool_harness import lo_run, office_runtime, soffice_cli
    seen = _seen(monkeypatch)
    book(tmp_path / "Budget.xlsx")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "out").mkdir()
    soffice_cli._main(["soffice", "--convert-to", "xlsx", "--outdir", "out", "Budget.xlsx"], lo_run, office_runtime)
    assert seen == [("Budget.xlsx", [])]


def test_a_file_that_needs_no_copy_keeps_the_name_the_command_gave(tmp_path, monkeypatch):
    """Without its ./ LibreOffice takes "- Draft.pptx" for an option."""
    from meshpool_harness.soffice_cli import drawn_from
    monkeypatch.chdir(tmp_path)
    deck(tmp_path / "- Draft.pptx", values=(1310, 640))
    args = ["--convert-to", "pdf", "--outdir", "out", "./- Draft.pptx"]
    assert drawn_from(args)[0] == args


@pytest.mark.parametrize("to, link, copied", [
    ("pdf", "support.pdf", True), ("pdf:calc_pdf_Export", "support.pdf", True), ("pdf:calc_pdf_Export:{}", "support.pdf", True),
    ('pdf:calc_pdf_Export:{"PageRange":{"type":"string","value":"1"}}', "support.pdf", False),
    ('pdf:calc_pdf_Export:{"PageRange":{"type":"string","value":"1"}}', "https://example.com/x", True),
])
def test_a_link_beside_the_file_still_leads_there(tmp_path, to, link, copied):
    """With options LibreOffice can write the full address of a link, and from a copy that leads into the folder of the copy. Such
    an export is made from the file itself, as before."""
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from engines.forge.drawn_copy import for_libreoffice
    f = book(tmp_path / "Budget.xlsx")
    wb = openpyxl.load_workbook(f)
    ws = wb.active
    ws["H1"] = "see"
    ws["H1"].hyperlink = link
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(ch, "D2")
    wb.save(f)
    (tmp_path / "x").mkdir()
    copy = for_libreoffice(f, tmp_path / "x", to)
    assert (copy != f) is copied
    assert openpyxl.load_workbook(copy).active["H1"].hyperlink.target == link


def test_a_kept_title_is_no_kept_figure(tmp_path):
    """The chart keeps the name of its row and not the figures: nobody knows whether one is under zero."""
    from engines.forge.drawn_copy import _repair
    head, foot = b'<c:barChart xmlns:c="x"><c:ser><c:tx><c:strCache><c:pt><c:v>Result</c:v></c:pt></c:strCache></c:tx><c:val>', b"</c:val></c:ser></c:barChart>"
    figure = b"<c:numRef><c:numCache><c:pt><c:v>640</c:v></c:pt></c:numCache></c:numRef>"
    assert _repair("xl/charts/chart1.xml", head + b"<c:numRef><c:f>A1</c:f></c:numRef>" + foot)
    assert _repair("xl/charts/chart1.xml", head + figure + foot) is None


@pytest.mark.parametrize("tells", ["footer", "formula", "link"])
def test_a_workbook_that_prints_where_it_lies_is_drawn_from_itself(tmp_path, tells):
    """The file path in a footer, or in a cell, came out as the path of the copy."""
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from engines.forge.drawn_copy import for_libreoffice
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["Shop", "Result"], [A, 1310], [B, -640]):
        ws.append(row)
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(ch, "D2")
    if tells == "footer":
        ws.oddFooter.left.text = "&Z&F"
    else:
        ws["A9"] = '=CELL("filename")' if tells == "formula" else '=HYPERLINK("support.pdf","see")'
    f = tmp_path / "Weekly sales.xlsx"
    wb.save(f)
    (tmp_path / "x").mkdir()
    assert (for_libreoffice(f, tmp_path / "x") == f) is (tells != "link")
    assert for_libreoffice(f, tmp_path / "x", 'pdf:calc_pdf_Export:{"PageRange":{"type":"string","value":"1"}}') == f


def test_a_table_from_the_right_is_turned_in_any_export(tmp_path):
    from pptx import Presentation
    from engines.forge.drawn_copy import for_libreoffice
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tbl = s.shapes.add_table(2, 2, 0, 0, 5000000, 1000000).table
    tbl.cell(0, 0).text, tbl.cell(0, 1).text = "FIRST", "SECOND"
    tbl._tbl.tblPr.set("rtl", "1")
    r = s.shapes.add_textbox(0, 2000000, 1000000, 500000).text_frame.paragraphs[0].add_run()
    r.text, r.hyperlink.address = "see", "support.pdf"
    f = tmp_path / "Board.pptx"
    prs.save(str(f))
    (tmp_path / "x").mkdir()
    copy = for_libreoffice(f, tmp_path / "x", 'pdf:impress_pdf_Export:{"PageRange":{"type":"string","value":"1"}}')
    assert copy != f and Presentation(str(copy)).slides[0].shapes[0].table.cell(0, 0).text == "SECOND"


@pytest.mark.parametrize("part, xml, tells", [
    ("xl/worksheets/sheet1.xml", "<oddFooter>&amp;L&amp;Z&amp;F</oddFooter>", True),
    ("xl/worksheets/sheet1.xml", "<x:evenHeader>&#38;Z&#x26;F</x:evenHeader>", True),
    ("xl/worksheets/sheet1.xml", "<f>A1&amp;Z1</f><oddFooter>&amp;F, page &amp;P</oddFooter>", False),
    ("xl/worksheets/sheet1.xml", '<f>MID(CELL(&quot;filename&quot;,A1),1,9)</f>', True),
    ("xl/workbook.xml", '<definedName name="Place">CELL("filename")</definedName>', True),
    ("word/footer1.xml", r"<w:instrText> FILENAME \\p </w:instrText>", True),
    ("word/footer1.xml", r"<w:instrText> FILE</w:instrText></w:r><w:r><w:instrText>NAME </w:instrText></w:r><w:r><w:instrText>\\p </w:instrText>", True),
    ("word/footer1.xml", "<w:instrText> PAGE </w:instrText>", False),
])
def test_a_path_in_the_picture_is_seen_however_it_is_written(tmp_path, part, xml, tells):
    from engines.forge.drawn_copy import _tells_its_place
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr(part, xml)
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert _tells_its_place(z, "pdf") is tells
