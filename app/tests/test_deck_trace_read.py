"""What a reader sees as a figure in a finished deck, and what a source says of it (the tracing section of defaults/skills/
slides/deck.py): _slide_items() and the facts _trace() finds, whoever made the deck and whatever kind of file the source is."""
import time
import zipfile

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE as T
from pptx.util import Inches
from trace_fixture import BUILD, CSV, FACTS, HEAD, ROWS, SLIDES, book, saved

import deck as D  # noqa: E402 - trace_fixture shows the way to it


def _slide(prs, title="The year held up"):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = title
    return s


def _words(shapes, text, y=5.5):
    box = shapes.add_textbox(Inches(1), Inches(y), Inches(8), Inches(1))
    box.text_frame.text = text
    return box


def _table(s, rows):
    t = s.shapes.add_table(len(rows), len(rows[0]), Inches(1), Inches(1.6), Inches(8), Inches(2.5)).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.cell(i, j).text = str(v)


def _chart(s, kind, names, series, title):
    data = CategoryChartData()
    data.categories = names
    for n, v in series.items():
        data.add_series(n, v)
    ch = s.shapes.add_chart(kind, Inches(1), Inches(1.6), Inches(8), Inches(3.8), data).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = title
    return ch


def _shown(prs):
    return [x.shown for x in D._slide_items(prs)]


def _item(prs, *words):
    got = [x for x in D._slide_items(prs) if all(w.lower() in f"{x.label} {x.period}".lower() for w in words)]
    assert len(got) == 1, (words, [(x.label, x.period, x.shown) for x in D._slide_items(prs)])
    return got[0]


# ------------------------------------------------------------------------------- the deck
@pytest.fixture(scope="module")
def owners(tmp_path_factory):
    import subprocess
    import sys
    d = tmp_path_factory.mktemp("owner")
    (d / "deck.py").write_bytes((SLIDES / "deck.py").read_bytes())
    (d / "facts.md").write_text(FACTS, encoding="utf-8")
    (d / "build.py").write_text(BUILD, encoding="utf-8")
    for more in ([], ["bad"]):
        subprocess.run([sys.executable, "build.py", *more], cwd=d, check=True, capture_output=True)
    return d


def test_the_figures_of_the_owners_deck(owners):
    prs = Presentation(owners / "good.pptx")
    snacks = _item(prs, "snacks")
    assert (snacks.slide, snacks.value, snacks.unit) == (2, 0, "%") and "Share by category" in snacks.where
    nb = _item(prs, "national brands", "gross margin")
    assert (nb.slide, nb.value, nb.unit) == (3, 29, "%")
    point = _item(prs, "private label", "2030")
    assert (point.slide, point.value, point.unit) == (4, 25.5, "%")
    assert _item(Presentation(owners / "bad.pptx"), "private label", "2030").value == 28.5
    assert sum(x.slide == 4 and "US average" in x.label for x in D._slide_items(prs)) == 1        # a limit that never moves counts once
    head = next(x for x in D._slide_items(prs) if x.slide == 2 and x.shown == "26%" and "grocery" in x.label)
    assert head.period == "2025"


def test_a_deck_made_by_hand_with_groups_and_a_hidden_slide():
    prs = Presentation()
    s = _slide(prs)
    _table(s, [HEAD, *ROWS])
    g = s.shapes.add_group_shape()
    _words(g.shapes, "Staff costs were EUR 2.4m in 2026")
    _slide(prs, "Old draft: EUR 6.6m")._element.set("show", "0")
    revenue = _item(prs, "revenue", "2026")
    assert (revenue.slide, revenue.value, revenue.shown, revenue.cur) == (1, 8.9e6, "8.9", "EUR")
    assert _item(prs, "staff costs").value == 2.4e6
    assert "EUR 6.6m" not in _shown(prs) and len(_shown(prs)) == 9


@pytest.mark.parametrize("text", [
    "ISO 27001 was renewed on 14 March 2026", "Call +44 20 7946 0958 or 02 2736 1234", "See page 12 and section 4.1", "Between 2024 and 2026, in Q3 and H1 2025",
    "Board meeting, 30/06/2026", "IFRS 16 and Basel 3 apply", "Phase 2 starts on 1 July",
])
def test_years_dates_phones_and_names_are_no_figures(text):
    prs = Presentation()
    _words(_slide(prs, "What comes next").shapes, text)
    assert _shown(prs) == []


def test_axis_labels_source_line_notes_and_slide_numbers_are_no_figures(tmp_path):
    d = D.Deck()
    p = d.page("On time held up", source="Service log, 4,512 orders", notes="An old draft said 91.1%.")
    p.line(p.body, ["2024", "2025", "2026"], {"On time": [95.1, 96.4, 97.2]}, title="Orders on time, %")
    saved(d, tmp_path / "axis.pptx")
    assert sorted(x.value for x in D._slide_items(Presentation(tmp_path / "axis.pptx"))) == [95.1, 96.4, 97.2]


def test_a_hidden_series_and_the_helpers_of_a_bridge_are_not_counted(tmp_path):
    prs = Presentation()
    ch = _chart(_slide(prs), T.COLUMN_STACKED, ["Budget", "Actual"], {"Base": [3.3, 4.4], "Sales": [7.6, 8.9]}, "Sales, EUR m")
    ch.plots[0].series[0].format.fill.background()
    assert sorted(x.value for x in D._slide_items(prs)) == [7.6e6, 8.9e6]
    d = D.Deck()
    p = d.page("Lower prices took the result down", source="Accounts")
    p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="EBITDA, EUR m")
    saved(d, tmp_path / "bridge.pptx")
    assert sorted(x.value for x in D._slide_items(Presentation(tmp_path / "bridge.pptx"))) == [-1.6e6, 8.9e6, 10.5e6]


# ------------------------------------------------------------------------------- the sources
def _as_docx(path):
    import docx
    doc = docx.Document()
    t = doc.add_table(rows=0, cols=3)
    for line in CSV.splitlines():
        for c, v in zip(t.add_row().cells, line.split(",")):
            c.text = v
    doc.save(path)


def _as_pptx(path):
    prs = Presentation()
    _table(_slide(prs), [line.split(",") for line in CSV.splitlines()])
    prs.save(path)


def _as_pdf(path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(path))
    for i, line in enumerate(CSV.splitlines()):
        for j, v in enumerate(line.split(",")):
            c.drawString(72 + 160 * j, 760 - 20 * i, v)
    c.save()


def _as_xlsx(path):
    book(path, [[r[0], *(int(x) if x.isdigit() else float(x) for x in r[1:])] for r in (line.split(",") for line in CSV.splitlines())], "0.00")


MADE = {"accounts.csv": lambda p: p.write_text(CSV, encoding="utf-8"), "accounts.xlsx": _as_xlsx, "accounts.docx": _as_docx,
        "accounts.pptx": _as_pptx, "accounts.pdf": _as_pdf}


def _hand(rows=ROWS, head=HEAD):
    prs = Presentation()
    _table(_slide(prs), [head, *rows])
    return prs


@pytest.mark.parametrize("name", MADE)
def test_one_table_gives_the_same_facts_from_every_kind_of_file(name, tmp_path):
    MADE[name](tmp_path / name)
    t = D._trace(_hand(), [D._Source(name=name, path=str(tmp_path / name))])
    assert (len(t.traced), t.total, t.unread) == (8, 8, []), [(x.item.label, x.item.shown, x.state, x.why) for x in t.found]
    f = next(x.fact for x in t.found if "Revenue" in x.item.label and "2026" in x.item.period)
    assert (round(f.value), f.cur, f.file) == (8_940_000, "EUR", name) and "2026" in f.period and "8.94" in f.quote and f.place
    if name.endswith(".xlsx"):
        assert f.place.endswith("C2")


def test_a_wrong_figure_is_caught_from_every_kind_of_file(tmp_path):
    bad = [["Revenue", "7.6", "8.8"], *ROWS[1:]]
    for name, make in MADE.items():
        make(tmp_path / name)
        t = D._trace(_hand(bad), [D._Source(name=name, path=str(tmp_path / name))])
        assert [x.item.shown for x in t.wrong] == ["8.8"], name


@pytest.mark.parametrize("line,label,value,unit", [
    ("Gross margin: private label 38%, national brands 29%.", "national brands", 29, "%"),
    ("Private label share by category: dairy 31%, snacks 0%, frozen 0%.", "snacks", 0, "%"),
    ("هامش الربح ١٨٪ في ٢٠٢٦", "هامش الربح", 18, "%"),
])
def test_a_list_in_a_sentence_gives_each_item_its_own_figure(line, label, value, unit, tmp_path):
    prs = Presentation()
    head = line.split(":")[0] if ":" in line else line.split("١")[0]
    _table(_slide(prs, head), [["Item", head], [label, f"{value}{unit}"]])
    (tmp_path / "facts.md").write_text(line + "\n", encoding="utf-8")
    t = D._trace(prs, [D._Source(name="facts.md", path=str(tmp_path / "facts.md"))])
    assert [(x.state, x.fact.value) for x in t.found] == [("traced", value)] and "line 1" in t.found[0].fact.place


@pytest.mark.parametrize("name,make", [
    ("damaged.xlsx", lambda p: p.write_bytes(b"PK\x03\x04 not a workbook")),
    ("empty.csv", lambda p: p.write_text("")),
    ("misnamed.pdf", lambda p: p.write_text("EUR m,2026\nRevenue,8.94\n")),
    ("gone.md", lambda p: None),
    ("formulas.xlsx", lambda p: book(p, [HEAD, ["Revenue", "=3+4", "=4+5"]])),
])
def test_a_source_that_cannot_be_read_is_named(name, make, tmp_path):
    make(tmp_path / name)
    (tmp_path / "accounts.csv").write_text(CSV, encoding="utf-8")
    t = D._trace(_hand(), [D._Source(name=n, path=str(tmp_path / n)) for n in ("accounts.csv", name)])
    assert [n for n, why in t.unread if why] == [name] and len(t.traced) == 8 and not t.wrong


def _wide_book(path, rows=100_000):
    """100,000 rows of 6, written as XML by hand: a library needs longer to write it than the trace has to read it."""
    col = "ABCDEF"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sales" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        with z.open("xl/worksheets/sheet1.xml", "w") as out:
            out.write(b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>')
            head = ["Shop, EUR", "2022", "2023", "2024", "2025", "2026"]
            out.write(('<row r="1">' + "".join(f'<c r="{c}1" t="inlineStr"><is><t>{h}</t></is></c>' for c, h in zip(col, head)) + "</row>").encode())
            for i in range(2, rows + 2):
                cells = "".join(f'<c r="{c}{i}"><v>{(i * 7919 + k * 104729) % 900000 + 1000}</v></c>' for k, c in enumerate(col[1:]))
                out.write(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>Shop {i - 1}</t></is></c>{cells}</row>'.encode())
            out.write(b"</sheetData></worksheet>")
    return path


def test_forty_slides_and_a_hundred_thousand_rows_in_ten_seconds(tmp_path):
    _wide_book(tmp_path / "sales.xlsx")
    prs = Presentation()
    for k in range(40):
        rows = range(2 + 2400 * k, 6 + 2400 * k)
        _table(_slide(prs, "Sales by shop"), [["Shop, EUR", "2025", "2026"], *([f"Shop {i - 1}"] + [f"{(i * 7919 + c * 104729) % 900000 + 1000:,}" for c in (3, 4)] for i in rows)])
    at = time.monotonic()
    t = D._trace(prs, [D._Source(name="sales.xlsx", path=str(tmp_path / "sales.xlsx"))])
    took = time.monotonic() - at
    assert not t.wrong and not t.unread and len(t.traced) >= 320
    assert took < 10, f"{took:.1f} s"
