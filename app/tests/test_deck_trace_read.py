"""What a reader sees as a figure in a finished deck, and what a source says of it (the tracing section of defaults/skills/
slides/deck.py): _slide_items() and the facts _trace() finds, whoever made the deck and whatever kind of file the source is."""
import datetime
import time
import zipfile

import openpyxl
import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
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


def test_forty_slides_and_a_hundred_thousand_rows_in_seven_seconds(tmp_path):
    """Seven seconds of work, not of waiting: beside other programs on a busy machine the clock on the wall says nothing."""
    _wide_book(tmp_path / "sales.xlsx")
    prs = Presentation()
    for k in range(40):
        rows = range(2 + 2400 * k, 6 + 2400 * k)
        _table(_slide(prs, "Sales by shop"), [["Shop, EUR", "2025", "2026"], *([f"Shop {i - 1}"] + [f"{(i * 7919 + c * 104729) % 900000 + 1000:,}" for c in (3, 4)] for i in rows)])
    at = time.process_time()
    t = D._trace(prs, [D._Source(name="sales.xlsx", path=str(tmp_path / "sales.xlsx"))])
    took = time.process_time() - at
    assert not t.wrong and not t.unread and len(t.traced) >= 320
    assert took < 7, f"{took:.1f} s"


# ------------------------------------------------------------------------------- the deck, other ways to break it
def _seen(prs):
    return [(x.label, x.shown, x.unit, x.cur, x.period) for x in D._slide_items(prs)]


@pytest.mark.parametrize("text", [
    "Meet at 10:30 in room 4, 3rd floor", "Version 2.1 runs on Windows 11", "IBAN EG38 0019 0005 0000 0000 2631 8000 2", "+20 100 123 4567", "We work 24/7", "Three options: 1, 2 or 3",
    "Top 5 customers and 1 in 3 orders", "We sign a 10-year lease", "1. Market\n2. Plan 2027\n3. Next steps", "COVID-19 and the G20", "From 14.03.2026 to 2026-06-30", "عام ٢٠٢٦ والربع الثالث",
])
def test_more_names_dates_and_numbers_of_things_are_no_figures(text):
    prs = Presentation()
    _words(_slide(prs, "What comes next").shapes, text)
    assert _seen(prs) == []


@pytest.mark.parametrize("text,want", [
    ("45 shops today and 60 by 2028", [("45", "", ""), ("60", "", "2028")]),
    ("Revenue rose 17% to EUR 8.9m in 2026, from EUR 7.6m in 2025", [("17%", "%", "2026"), ("EUR 8.9m", "", "2026"), ("EUR 7.6m", "", "2025")]),
    ("Market share: 2025 12%, 2026 14%", [("12%", "%", "2025"), ("14%", "%", "2026")]),
    ("EBITDA margin was 18.3% (2025: 15.8%)", [("18.3%", "%", ""), ("15.8%", "%", "2025")]),
    ("Payback is 3.2 years after 14 March 2026", [("3.2 years", "year", "")]),
    ("بلغت الإيرادات ٨٫٩ مليون يورو في ٢٠٢٦", [("٨٫٩ مليون يورو", "", "2026")]),
])
def test_the_figures_of_a_sentence_keep_their_unit_and_their_year(text, want):
    prs = Presentation()
    _words(_slide(prs, "The year held up").shapes, text)
    got = [(x.shown, x.unit, x.period) for x in D._slide_items(prs)]
    if "after 14 March" in text:
        got = [(a, b, "") for a, b, _ in got]
    assert got == want


def test_a_level_after_a_growth_is_not_called_growth():
    prs = Presentation()
    _words(_slide(prs, "The year held up").shapes, "Revenue rose 17% to EUR 8.9m")
    growth, level = D._slide_items(prs)
    assert "growth" in growth.words and growth.value == 17 and "growth" not in level.words and level.value == 8.9e6


def test_a_headline_figure_takes_its_name_and_unit_from_the_words_beside_it():
    prs = Presentation()
    s = _slide(prs)
    _words(s.shapes, "8.9", y=3)
    _words(s.shapes, "Revenue, EUR m, 2026", y=4)
    x, = D._slide_items(prs)
    assert (x.value, x.cur, x.period, x.group) == (8.9e6, "EUR", "2026", "1/headline1/0") and x.words == {"revenue"}
    prs = Presentation()
    _words(_slide(prs).shapes, "Revenue\nEUR 8.9m\nMargin\n39%")                   # name and figure on lines of their own
    assert [(x.label, x.shown) for x in D._slide_items(prs)] == [("Revenue", "EUR 8.9m"), ("Margin", "39%")]


def test_a_page_number_typed_by_hand_is_no_figure_but_a_figure_low_on_the_page_is():
    prs = Presentation()
    s = _slide(prs)
    _words(s.shapes, "12", y=7)
    assert _seen(prs) == []
    _words(s.shapes, "EUR 2.4m", y=7)
    assert [x.shown for x in D._slide_items(prs)] == ["EUR 2.4m"]


def test_what_is_hidden_in_a_group_or_drawn_without_colour():
    prs = Presentation()
    s = _slide(prs)
    outer = s.shapes.add_group_shape()
    inner = outer.shapes.add_group_shape()
    _words(inner.shapes, "Costs were EUR 2.4m")
    gone = _words(outer.shapes, "Costs were EUR 6.6m")
    gone._element.nvSpPr.cNvPr.set("hidden", "1")
    assert [x.shown for x in D._slide_items(prs)] == ["EUR 2.4m"]


def test_the_format_of_a_label_is_what_a_reader_sees():
    prs = Presentation()
    ch = _chart(_slide(prs), T.COLUMN_CLUSTERED, ["Q1 2026", "Q2 2026"], {"Margin": [0.1834, 0.191]}, "Margin")
    labels = ch.plots[0]
    labels.has_data_labels = True
    labels.data_labels.number_format, labels.data_labels.number_format_is_linked, labels.data_labels.show_value = "0.0%", False, True
    a, b = D._slide_items(prs)
    assert (a.shown, a.unit, a.period, a.step) == ("18.3%", "%", "2026 Q1", 0.1) and b.shown == "19.1%"


def test_a_pie_of_parts_of_one_is_in_per_cent_and_a_gap_in_a_line_is_no_nought():
    prs = Presentation()
    _chart(_slide(prs), T.PIE, ["Retail", "Online"], {"Share": [0.62, 0.38]}, "Sales by channel")
    _chart(_slide(prs), T.LINE, ["2024", "2025", "2026"], {"Sales": [3.1, None, 3.9], "Target": [3.5, 3.5, 3.5]}, "Sales, EUR m")
    got = D._slide_items(prs)
    assert [(x.value, x.unit) for x in got[:2]] == [(62, "%"), (38, "%")]
    assert [(x.value, x.period) for x in got[2:]] == [(3.1e6, "2024"), (3.9e6, "2026"), (3.5e6, "")]


def test_a_cloud_of_points_gives_both_figures_of_a_point():
    prs = Presentation()
    data = XyChartData()
    row = data.add_series("Shops")
    row.add_data_point(1.5, 20)
    row.add_data_point(2.5, 30)
    ch = _slide(prs).shapes.add_chart(T.XY_SCATTER, Inches(1), Inches(2), Inches(6), Inches(4), data).chart
    ch.category_axis.axis_title.text_frame.text = "Rent, EUR m"
    ch.value_axis.axis_title.text_frame.text = "Margin, %"
    got = {(x.value, x.unit, x.cur, "margin" in x.words, "rent" in x.words) for x in D._slide_items(prs)}
    assert got == {(20, "%", "", True, False), (30, "%", "", True, False), (1.5e6, "", "EUR", False, True), (2.5e6, "", "EUR", False, True)}


def test_the_waterfall_powerpoint_draws_itself_is_read():
    from lxml import etree
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    cx = "http://schemas.microsoft.com/office/drawing/2014/chartex"
    pts = lambda row: "".join(f'<cx:pt idx="{i}">{v}</cx:pt>' for i, v in enumerate(row))
    xml = (f'<cx:chartSpace xmlns:cx="{cx}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><cx:chartData><cx:data id="0"><cx:strDim type="cat"><cx:lvl ptCount="3">{pts(["Budget", "Price", "Actual"])}</cx:lvl></cx:strDim>'
           f'<cx:numDim type="val"><cx:lvl ptCount="3" formatCode="0.0">{pts([10.5, -1.6, 8.9])}</cx:lvl></cx:numDim></cx:data></cx:chartData><cx:chart><cx:title><cx:tx><cx:rich><a:p><a:r><a:t>EBITDA, EUR m</a:t></a:r></a:p></cx:rich></cx:tx></cx:title>'
           '<cx:plotArea><cx:plotAreaRegion><cx:series layoutId="waterfall"><cx:dataId val="0"/></cx:series></cx:plotAreaRegion></cx:plotArea></cx:chart></cx:chartSpace>')
    prs = Presentation()
    s = _slide(prs)
    part = Part(PackURI("/ppt/charts/chartEx1.xml"), "application/vnd.ms-office.chartex+xml", s.part.package, xml.encode())
    rid = s.part.relate_to(part, "http://schemas.microsoft.com/office/2014/relationships/chartEx")
    s.shapes._spTree.append(etree.fromstring(
        f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice Requires="cx1" xmlns:cx1="http://schemas.microsoft.com/office/drawing/2015/9/8/chartex"><cx:chart xmlns:cx="{cx}" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/></mc:Choice></mc:AlternateContent>'))
    assert [(x.label, x.value, x.cur) for x in D._slide_items(prs)] == [("Budget", 10.5e6, "EUR"), ("Price", -1.6e6, "EUR"), ("Actual", 8.9e6, "EUR")]


# ------------------------------------------------------------------------------- the sources, other ways to write them
def _facts(tmp_path, name, body):
    path = tmp_path / name
    if callable(body):
        body(path)
    else:
        path.write_text(body, encoding="utf-8")
    facts, why, _ = D._facts(D._Source(name=name, path=str(path)))
    assert not why, why
    return facts


def _said(facts, *words):
    got = [f for f in facts if set(words) <= f.words]
    assert len(got) == 1, (words, [(sorted(f.words), f.value) for f in facts])
    return got[0]


def test_the_facts_of_the_owners_notes(tmp_path):
    facts = _facts(tmp_path, "facts.md", FACTS)
    for words, value, unit, period, line in [(("gross", "margin", "private", "label"), 38, "%", "2025", 3), (("gross", "margin", "national", "brand"), 29, "%", "2025", 3), (("snack", "share"), 0, "%", "2025", 6),
                                             (("dairy", "share"), 31, "%", "2025", 6), (("average", "grocery"), 26, "%", "2025", 2), (("private", "label", "growth"), 9, "%", "2022-2025", 4)]:
        f = _said(facts, *words)
        assert (f.value, f.unit, f.period, f.place) == (value, unit, period, f"line {line}") and f.quote in FACTS


def _book(rows, formats=(), sheet="Accounts", change=None):
    def make(path):
        wb = openpyxl.Workbook()
        wb.active.title = sheet
        for r in rows:
            wb.active.append(r)
        for cell, code in dict(formats).items():
            wb.active[cell].number_format = code
        if change:
            change(wb)
        wb.save(path)
    return make


def test_the_number_format_of_a_cell_says_what_is_shown(tmp_path):
    facts = _facts(tmp_path, "a.xlsx", _book([["", "2025", "2026"], ["Gross margin", 0.392, 0.401], ["Revenue, EUR", 7620000, 8940000], ["Result", -1250, 1300], ["Fee", 12.5, 13]],
                                             {"B2": "0.0%", "C2": "0%", "B3": "#,##0,", "C3": '#,##0.0,,"m"', "B4": "#,##0;(#,##0)", "B5": "[$€-407] #,##0.00", "C5": '"USD" 0'}))
    got = {f.place: (f.value, f.unit, f.cur, f.period) for f in facts}
    assert got["Accounts!B2"] == (39.2, "%", "", "2025") and got["Accounts!C2"] == (40.1, "%", "", "2026")
    assert got["Accounts!C3"] == (8.94e6, "", "EUR", "2026") and got["Accounts!B4"] == (-1250, "", "", "2025")
    assert got["Accounts!B5"][::2] == (12.5, "EUR") and got["Accounts!C5"][::2] == (13, "USD")


@pytest.mark.parametrize("mac", [False, True])
def test_days_and_months_in_a_workbook_are_periods(mac, tmp_path):
    def epoch(wb):
        if mac:
            wb.epoch = openpyxl.utils.datetime.CALENDAR_MAC_1904
    facts = _facts(tmp_path, "a.xlsx", _book([["Month", "Orders", "Value, EUR k"], [datetime.date(2026, 1, 31), 120, 12.5], [datetime.date(2026, 2, 28), 130, 13.5]], change=epoch))
    assert [(f.value, f.unit, f.cur, f.period) for f in facts] == [(120, "", "", "2026-01"), (12500, "", "EUR", "2026-01"), (130, "", "", "2026-02"), (13500, "", "EUR", "2026-02")]


def test_two_rows_of_headings_a_title_with_the_unit_and_a_section(tmp_path):
    facts = _facts(tmp_path, "a.xlsx", _book([["Accounts of the group, EUR k"], [], ["", 2025, None, 2026, None], [None, "Budget", "Actual", "Budget", "Actual"], ["Revenue", 7500, 7620, 8800, 8940], ["Assets"], ["Cash", 300, 310, 400, 410]]))
    assert len(facts) == 8
    budget = next(f for f in facts if "budget" in f.words and "revenue" in f.words and f.period == "2026")
    actual = next(f for f in facts if "budget" not in f.words and "revenue" in f.words and f.period == "2026")
    assert (budget.value, actual.value, actual.cur, actual.place) == (8.8e6, 8.94e6, "EUR", "Accounts!E5")


def test_long_tables_ids_and_two_tables_on_one_sheet(tmp_path):
    facts = _facts(tmp_path, "long.xlsx", _book([["Region", "Year", "Metric", "Value", "Unit"], ["North", 2026, "Revenue", 8.94, "EUR m"], ["North", 2026, "Margin", 39.2, "%"]]))
    assert [(f.value, f.unit, f.cur, f.period) for f in facts] == [(8.94e6, "", "EUR", "2026"), (39.2, "%", "", "2026")]
    facts = _facts(tmp_path, "ids.xlsx", _book([["No", "Customer ID", "Customer", "Founded", "Phone", "Sales, USD"], [1, 40012, "Alder", 1998, "+44 20 7946 0958", 12000], [2, 40013, "Birch", 2004, "0912345678", 13500]]))
    assert [(f.words, f.value, f.cur) for f in facts] == [({"alder", "sale"}, 12000, "USD"), ({"birch", "sale"}, 13500, "USD")]
    facts = _facts(tmp_path, "two.xlsx", _book([["Region", "Sales, EUR m"], ["North", 3.4], [], ["Product", "Units"], ["Chairs", 1200]]))
    assert (_said(facts, "north").value, _said(facts, "chair").value, _said(facts, "chair").cur) == (3.4e6, 1200, "")


@pytest.mark.parametrize("name,body,want", [
    ("semi.csv", "EUR m;2025;2026\nUmsatz;7,62;8,94\nNettoschuld;(3,1);2,8\n", [7.62e6, 8.94e6, -3.1e6, 2.8e6]),
    ("quoted.csv", 'Region,"Sales, EUR",Share\n"North, coast","1,200,000",12%\n', [1.2e6, 12]),
    ("t.tsv", "Shop\t2026\nAlder\t120\n", [120]),
    ("lakh.csv", "INR lakh,FY25,FY26\nRevenue,450,520\n", [45e6, 52e6]),
    ("crore.txt", "Revenue reached ₹5.2 crore in FY26.\n", [52e6]),
    ("arabic.csv", "مليون يورو,٢٠٢٥,٢٠٢٦\nالإيرادات,٧٫٦٢,٨٫٩٤\n", [7.62e6, 8.94e6]),
    ("table.md", "# Shops, 2025\n\n| Region | Sales, EUR m |\n|---|---:|\n| North | **3.4** |\n\nShare by category:\n- Dairy: 31%\n- Snacks: 0%\n", [3.4e6, 31, 0]),
    ("aligned.txt", "EUR m          2025    2026\nRevenue        7.62    8.94\nNet debt       3.08    2.79\n", [7.62e6, 8.94e6, 3.08e6, 2.79e6]),
    ("page.html", "<h2>Accounts 2026</h2><p>Revenue reached <b>EUR 8.94m</b>.</p><table><caption>EUR m</caption><tr><th></th><th>2025</th></tr><tr><td>Costs</td><td>7.62</td></tr></table><script>var x=999</script>", [8.94e6, 7.62e6]),
    ("d.json", '{"shops": [{"name": "Alder", "sales_eur_k": 120}]}', [120e3]),
])
def test_other_ways_to_write_a_number(name, body, want, tmp_path):
    assert [round(f.value, 6) for f in _facts(tmp_path, name, body)] == want


def test_an_old_export_in_the_letters_of_western_europe(tmp_path):
    (tmp_path / "a.csv").write_bytes("Mio. €;2026\nErlöse;8,94\n".encode("cp1252"))
    (tmp_path / "b.csv").write_bytes("EUR m\t2026\nErlöse\t8.94\n".encode("utf-16"))
    for n in ("a.csv", "b.csv"):
        (f,), why, _ = D._facts(D._Source(name=n, path=str(tmp_path / n)))
        assert (f.words, f.value, f.period, why) == ({"erlose"}, 8.94e6, "2026", "")


# ------------------------------------------------------------------------------- what cannot be read
def _cut_short(path):
    _wide_book(path, 300)
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"][:9000]
    with zipfile.ZipFile(path, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)


def _locked_pdf(path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(path), encrypt="secret")
    c.drawString(72, 700, "Revenue 8.94")
    c.save()


def _scan(path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(path))
    c.rect(72, 72, 100, 100, fill=1)
    c.save()


@pytest.mark.parametrize("name,make,why", [
    ("locked.xlsx", lambda p: p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600)), "password"),
    ("locked.docx", lambda p: p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600)), "password"),
    ("cut.xlsx", _cut_short, "damaged"), ("cut.docx", lambda p: p.write_bytes(b"PK\x03\x04"), "damaged"), ("locked.pdf", _locked_pdf, "password"), ("scan.pdf", _scan, "no text"),
    ("folder.csv", lambda p: p.mkdir(), "folder"), ("photo.heic", lambda p: p.write_bytes(b"x" * 40), "kind"), ("bytes.csv", lambda p: p.write_bytes(bytes(200)), "damaged"),
])
def test_why_a_source_cannot_be_read_is_said_and_nothing_of_it_is_used(name, make, why, tmp_path):
    make(tmp_path / name)
    facts, said, sure = D._facts(D._Source(name=name, path=str(tmp_path / name)))
    assert facts == [] and why in said and not sure


@pytest.mark.parametrize("sub", ["plain", "html"])
def test_a_saved_mail_is_a_source_like_any_other(tmp_path, monkeypatch, sub):
    """d.given("mail.eml") said the mail "is missing or cannot be read", and no figure was called unknown any more."""
    from email.message import EmailMessage
    say = ["Revenue in 2026 was EUR 8.94m.", "Gross margin was 29% in 2026."]
    mail = EmailMessage()
    mail["Subject"] = "The year"
    mail.set_content("\n".join(say) if sub == "plain" else "".join(f"<p>{x}</p>" for x in say), subtype=sub)
    mail.add_attachment(b"1,2", maintype="text", subtype="csv", filename="other.csv")
    (tmp_path / "mail.eml").write_bytes(bytes(mail))
    facts, why, sure = D._facts(D._Source("mail.eml", str(tmp_path / "mail.eml")))
    assert (why, sure) == ("", True) and {(round(x.value), x.unit) for x in facts} == {(8940000, ""), (29, "%")}
    monkeypatch.chdir(tmp_path)
    assert D._read_given(["mail.eml"])[1] == [] and "8.94" in D._read_given(["mail.eml"])[0]


def test_a_mail_that_holds_only_attachments_is_named(tmp_path):
    from email.message import EmailMessage
    mail = EmailMessage()
    mail.add_attachment(b"Revenue,8.94", maintype="application", subtype="octet-stream", filename="a.bin")
    (tmp_path / "mail.eml").write_bytes(bytes(mail))
    facts, why, sure = D._facts(D._Source("mail.eml", str(tmp_path / "mail.eml")))
    assert facts == [] and why and not sure


def test_a_workbook_with_macros_is_read_by_both_checks(tmp_path, monkeypatch):
    """The trace read model.xlsm, and the check of the material called the same file missing."""
    _book([HEAD, *([r[0], *map(float, r[1:])] for r in ROWS)])(tmp_path / "model.xlsm")
    monkeypatch.chdir(tmp_path)
    text, bad = D._read_given(["model.xlsm"])
    assert bad == [] and "Revenue" in text and D._facts(D._Source("model.xlsm", "model.xlsm"))[0]


def test_a_sheet_too_large_is_named_and_the_small_one_is_still_read(tmp_path, monkeypatch):
    def more(wb):
        big = wb.create_sheet("Ledger")
        for i in range(400):
            big.append([f"Entry {i}", i * 3])
    _book([HEAD, *([r[0], *map(float, r[1:])] for r in ROWS)], change=more)(tmp_path / "a.xlsx")
    monkeypatch.setattr(D, "_BOOK_MAX", 9000)
    t = D._trace(_hand(), [D._Source(name="a.xlsx", path=str(tmp_path / "a.xlsx"))])
    assert len(t.traced) == 8 and len(t.unread) == 1 and "too large" in t.unread[0][1] and "Ledger" in t.unread[0][1]


def test_a_formula_with_a_stored_result_is_read_and_one_without_is_said(tmp_path):
    path = tmp_path / "a.xlsx"
    _book([["", "2026"], ["Revenue, EUR m", "=4+4.94"]])(path)
    facts, why, sure = D._facts(D._Source(name="a.xlsx", path=str(path)))
    assert facts == [] and "formulas without stored results" in why and not sure
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    sheet = parts["xl/worksheets/sheet1.xml"]
    assert b"<v></v>" in sheet or b"<v/>" in sheet or b"<v />" in sheet
    for empty in (b"<v></v>", b"<v/>", b"<v />"):
        sheet = sheet.replace(empty, b"<v>8.94</v>")
    with zipfile.ZipFile(path, "w") as z:
        for n, b in {**parts, "xl/worksheets/sheet1.xml": sheet}.items():
            z.writestr(n, b)
    (f,), why, sure = D._facts(D._Source(name="a.xlsx", path=str(path)))
    assert (f.value, f.period, why, sure) == (8.94e6, "2026", "", True)


def test_what_was_said_in_the_chat_is_a_source_that_accuses_nobody():
    prs = Presentation()
    _table(_slide(prs), [["", "2026"], ["Revenue, EUR m", "8.8"]])
    t = D._trace(prs, [D._Source(name="the chat", text="Revenue was EUR 8.9m in 2026.", kind="chat")])
    assert not t.wrong and len(t.untraced) == 1
    prs.slides[0].shapes[1].table.cell(1, 1).text = "8.9"
    t = D._trace(prs, [D._Source(name="the chat", text="Revenue was EUR 8.9m in 2026.", kind="chat")])
    assert [x.fact.place for x in t.traced] == ["the chat, line 1"]


@pytest.mark.parametrize("line,want", [
    ("Revenue reached EUR 8.94m in 2026, up from EUR 7.62m a year earlier.", [(8.94e6, "2026"), (7.62e6, "2025")]),
    ("In 2026, revenue was EUR 8.94m compared with EUR 7.62m the previous year.", [(8.94e6, "2026"), (7.62e6, "2025")]),
    ("Revenue rose from EUR 7.62m to EUR 8.94m in 2026.", [(7.62e6, ""), (8.94e6, "2026")]),
    ("Revenue was EUR 8.94m in 2026 against EUR 7.62m.", [(8.94e6, "2026"), (7.62e6, "")]),
    ("Revenue rose from EUR 7.62m in 2025 to EUR 8.94m in 2026.", [(7.62e6, "2025"), (8.94e6, "2026")]),
])
def test_the_figure_a_year_is_compared_with_is_not_of_that_year(line, want, tmp_path):
    facts = _facts(tmp_path, "a.md", line + "\n")
    assert [(round(f.value), f.period) for f in facts] == want and {f.words for f in facts} == {frozenset({"revenue"})}


def test_a_clause_without_a_figure_lends_no_words_to_the_next(tmp_path):
    a, b = _facts(tmp_path, "a.md", "Revenue reached EUR 8.94m, because the northern shops opened early, while net debt fell to EUR 2.79m.\n")
    assert (a.words, b.words) == ({"revenue"}, {"net", "debt"})


def test_a_report_as_word_file_and_as_pdf(tmp_path):
    import docx
    doc = docx.Document()
    doc.add_heading("Annual report 2026", 1)
    doc.add_paragraph("Revenue reached EUR 8.94m, up 17%.")
    doc.add_paragraph("Share of sales by category:")
    doc.add_paragraph("Dairy: 31%", style="List Bullet")
    doc.add_paragraph("Snacks: 0%", style="List Bullet")
    doc.save(tmp_path / "r.docx")
    facts, why, _ = D._facts(D._Source(name="r.docx", path=str(tmp_path / "r.docx")))
    assert not why and [(f.value, f.unit, f.period, f.place) for f in facts] == [
        (8.94e6, "", "2026", "paragraph 2"), (17, "%", "2026", "paragraph 2"), (31, "%", "2026", "paragraph 4"), (0, "%", "2026", "paragraph 5")]
    assert {"snack", "share"} <= facts[3].words
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(tmp_path / "r.pdf"))
    c.drawString(72, 780, "Revenue reached EUR 8.94m in 2026 because the shops in the north and on the")
    c.drawString(72, 766, "coast opened early, while net debt fell to EUR 2.79m.")
    c.showPage()
    c.drawString(72, 780, "Churn is 4.1%.")
    c.save()
    facts, why, _ = D._facts(D._Source(name="r.pdf", path=str(tmp_path / "r.pdf")))
    assert not why and [(f.value, f.period, f.place) for f in facts] == [(8.94e6, "2026", "page 1"), (2.79e6, "2026", "page 1"), (4.1, "", "page 2")]


def test_a_file_still_in_the_cloud_is_not_fetched(tmp_path, monkeypatch):
    import os
    import pathlib
    (tmp_path / "accounts.csv").write_text(CSV, encoding="utf-8")
    real = pathlib.Path.stat

    class Cloud:
        def __init__(self, st):
            self.st_mode, self.st_size, self.st_file_attributes = st.st_mode, st.st_size, 0x400000
    monkeypatch.setattr(pathlib.Path, "stat", lambda p, **kw: Cloud(real(p, **kw)) if p.name == "accounts.csv" else real(p, **kw))
    monkeypatch.setattr(D, "_decoded", lambda p: pytest.fail("the file was opened"))
    facts, why, _ = D._facts(D._Source(name="accounts.csv", path=os.fspath(tmp_path / "accounts.csv")))
    assert facts == [] and "in the cloud" in why


@pytest.mark.parametrize("text", ["1 " * 6000, "5% " * 6000, "@1" * 6000, "(5)" * 5000, " " * 20000 + "5%", "a, " * 6000 + "5%", "(" * 6000 + "5%" + ")" * 6000])
def test_a_text_without_sentences_is_read_in_a_moment(text, tmp_path):
    (tmp_path / "a.txt").write_text(text, encoding="utf-8")
    at = time.process_time()
    D._facts(D._Source(name="a.txt", path=str(tmp_path / "a.txt")))
    assert time.process_time() - at < 5


def test_a_long_csv_gives_the_rows_the_deck_speaks_of(tmp_path):
    (tmp_path / "sales.csv").write_text("Shop,2025,2026\n" + "".join(f"Shop {i},{i * 7 % 900},{i * 3 % 800}\n" for i in range(1, 30001)), encoding="utf-8")
    prs = Presentation()
    _table(_slide(prs), [["Shop", "2025", "2026"], ["Shop 29000", 29000 * 7 % 900, 29000 * 3 % 800], ["Shop 12345", 12345 * 7 % 900, "1"]])
    t = D._trace(prs, [D._Source(name="sales.csv", path=str(tmp_path / "sales.csv"))])
    assert [x.state for x in t.found] == ["traced", "traced", "traced", "differs"] and t.wrong[0].fact.place == "line 12346"


def test_plant_a_is_not_plant_b(tmp_path):
    (tmp_path / "plants.csv").write_text("Plant,Output 2026\nPlant A,30\nPlant B,20\n", encoding="utf-8")
    prs = Presentation()
    _table(_slide(prs), [["Plant", "Output 2026"], ["Plant A", "20"], ["Plant B", "20"], ["Plant C", "31"]])
    t = D._trace(prs, [D._Source(name="plants.csv", path=str(tmp_path / "plants.csv"))])
    assert [(x.item.label, x.state) for x in t.found] == [("Plant A, Output 2026", "differs"), ("Plant B, Output 2026", "traced"), ("Plant C, Output 2026", "untraced")]
    _words(_slide(prs).shapes, "A loss of EUR 2m")
    assert D._slide_items(prs)[-1].words == {"loss"}


def test_the_numbers_of_steps_are_no_figures_but_a_labelled_count_is():
    prs = Presentation()
    s = _slide(prs)
    for i, name in enumerate(("Listen", "Plan", "Build")):
        _words(s.shapes, str(i + 1), y=2 + i).width = Inches(0.6)
        _words(s.shapes, name, y=2 + i).left = Inches(1.7)
    assert _seen(prs) == []
    s = _slide(prs)
    _words(s.shapes, "02", y=1.6)
    assert _seen(prs) == []
    s = _slide(prs)
    _words(s.shapes, "7", y=3)
    _words(s.shapes, "new shops", y=4)
    assert [(x.label, x.value) for x in D._slide_items(prs)] == [("new shops", 7)]


def test_a_chart_whose_part_is_gone_does_not_stop_the_rest(monkeypatch):
    from pptx.shapes.graphfrm import GraphicFrame
    prs = Presentation()
    s = _slide(prs, "Revenue was EUR 8.9m")
    _chart(s, T.LINE, ["2025", "2026"], {"Sales": [1, 2]}, "Sales")
    monkeypatch.setattr(GraphicFrame, "chart", property(lambda self: {}["rId2"]))
    assert [x.shown for x in D._slide_items(prs)] == ["EUR 8.9m"]


def test_a_pdf_with_pages_that_are_pictures_is_used_and_the_pages_are_named(tmp_path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(tmp_path / "r.pdf"))
    c.drawString(72, 780, "Churn is 4.1%.")
    c.showPage()
    c.rect(72, 72, 100, 100, fill=1)
    c.save()
    facts, why, _ = D._facts(D._Source(name="r.pdf", path=str(tmp_path / "r.pdf")))
    assert [f.value for f in facts] == [4.1] and "without text" in why and "(2)" in why


@pytest.mark.parametrize("cell", ["(1,250)", "1,250-", "-1,250", "−1,250", "EUR (1,250)", "(EUR 1,250)"])
def test_the_ways_accounts_write_a_loss(cell, tmp_path):
    f, = _facts(tmp_path, "a.csv", f'Item;2026\nResult, EUR;"{cell}"\n')
    assert (f.value, f.cur, f.words) == (-1250, "EUR", {"result"})
