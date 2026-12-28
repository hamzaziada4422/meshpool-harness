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


def test_a_link_beside_the_file_still_leads_there(tmp_path):
    """The copy lies in another folder: a link to support.pdf would lead into that one. Without options LibreOffice writes the link
    as it stands in the file, and a full address would come out as the way from the copy to the file."""
    import openpyxl
    from engines.forge.drawn_copy import for_libreoffice
    home = tmp_path / "Q4 Bob's"
    home.mkdir()
    f = book(home / "Budget.xlsx")
    wb = openpyxl.load_workbook(f)
    ws = wb.active
    links = ["support.pdf", "../notes/a%20b.docx", r"..\old\c.xlsx", "https://example.com/x", "mailto:a@example.com"]
    for i, link in enumerate(links):
        ws.cell(i + 1, 8, "see").hyperlink = link
    from openpyxl.chart import BarChart, Reference
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(ch, "D2")
    wb.save(f)
    (tmp_path / "x").mkdir()
    def now(to):
        copy = for_libreoffice(f, tmp_path / "x", to)
        assert copy != f
        return {c.hyperlink.target for c in openpyxl.load_workbook(copy).active["H"] if c.hyperlink}
    here, up = home.as_uri(), tmp_path.as_uri()
    assert now("pdf") == now("pdf:calc_pdf_Export") == now("pdf:calc_pdf_Export:{}") == set(links)
    assert now('pdf:calc_pdf_Export:{"PageRange":{"type":"string","value":"1"}}') == {f"{here}/support.pdf", f"{up}/notes/a%20b.docx", f"{up}/old/c.xlsx", *links[3:]}
