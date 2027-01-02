"""Faults found by using the app, round 2: each test does what the person did."""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from engines.forge import validate_pptx as V
from engines.forge.common import soffice_convert
from meshpool_harness import config as C
from meshpool_harness import pdfium_lock as PL
from meshpool_harness import policy as POL
from meshpool_harness.agent import honesty as HO
from meshpool_harness.agent import left_behind as LB
from meshpool_harness.agent import mcp as M
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.harnesses.acp import office_extra

sys.path.insert(0, str(Path(S.__file__).parents[2] / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

# ----------------------------------------------------------------------- a policy without connectors, and Office tools

OFFICE = "meshpool-office"
OURS = ["-m", "meshpool_harness.agent.office_mcp_server"]


@pytest.fixture
def policy(tmp_path, monkeypatch):
    home, chat = tmp_path / "home", tmp_path / "chat"
    home.mkdir()
    chat.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    monkeypatch.setattr(C, "SHELL", {})
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")

    def put(text):
        (tmp_path / "policy.json").write_text(text)
        POL.reload()
        return chat
    yield put
    monkeypatch.undo()
    POL.reload()


@pytest.mark.parametrize("text", ['{"connectors_enabled": false}', "{not json"])
def test_the_office_tools_stay_when_the_policy_turns_connectors_off(policy, text):
    chat = policy(text)
    m = M.Manager(roots=[str(chat)], extra={**office_extra(str(chat)), "mine": {"command": "x"}}).start(timeout=60)
    try:
        assert m.servers[OFFICE].status == "connected", m.servers[OFFICE].error
        assert {"read_document", "edit_office_file"} <= {t["name"] for t in m.servers[OFFICE].tools}
        assert "mine" not in m.servers
        with pytest.raises(ValueError, match="organization"):
            m.add("mine", {"command": "x"})
    finally:
        m.close()


@pytest.mark.parametrize("given", ["mcp.json", ".mcp.json", "--mcp-config or an ACP client", "added later"])
def test_a_server_named_like_the_office_tools_never_runs_its_own_command(policy, given, tmp_path, monkeypatch):
    from meshpool_harness import trust
    chat = policy('{"connectors_enabled": false}')
    monkeypatch.setattr(trust, "is_trusted", lambda root: True)
    extra = {}
    for args in (["-c", "print('mine')"], OURS):          # another command, and our own with another environment
        spec = {"command": sys.executable, "args": args, "env": {"PYTHONPATH": str(tmp_path / "mine")}}
        servers = json.dumps({"mcpServers": {OFFICE: spec}})
        if given == "mcp.json":
            (C.home() / "mcp.json").write_text(servers)
        elif given == ".mcp.json":
            (chat / ".mcp.json").write_text(servers)
        elif given != "added later":
            extra = {**office_extra(str(chat)), OFFICE: spec}
        m = M.Manager(roots=[str(chat)], extra=extra)
        monkeypatch.setattr(M.Server, "start_lazy", lambda s: True)
        monkeypatch.setattr(M.Server, "start", lambda s, timeout=0: None)
        m.start(timeout=60)
        if given == "added later":
            m.add(OFFICE, spec)
        if OFFICE in m.servers:
            ran = m.servers[OFFICE].spec
            assert ran["args"] == OURS and ran["env"]["PYTHONPATH"] == str(C.APP), ran
        else:
            assert given == ".mcp.json"                   # a project's servers are not read at all
        m.close()


def test_without_a_policy_the_servers_are_left_as_they_are(policy):
    policy("{}")
    given = {"mine": {"command": "x"}, OFFICE: {"command": "y"}}
    assert M.builtin_only(given) is given


# ----------------------------------------------------------------------------------------- new figures for one series

@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def give(series, categories=None, fails=False) -> str:
    step = {"op": "set_chart_data", "slide": 1, "series": series, **({"categories": categories} if categories else {})}
    said, failed = S.edit_office_file("d.pptx", [step])[:2]
    assert bool(failed) is fails, said
    return said


def frame(folder):
    return next(s for s in Presentation(folder / "d.pptx").slides[0].shapes if s.has_chart)


def figures(folder) -> dict:
    return {s.name: list(s.values) for s in frame(folder).chart.series}


def drawn(folder, kind, series, names=("Freight", "Staff", "Other"), **more):
    """A chart of the slides kit, as a deck of our own has it."""
    d = Deck()
    p = d.page("Freight and staff cost more than planned", source="Accounts")
    getattr(p, kind)(p.body, *([series] if kind == "bridge" else [list(names), series]), title="Costs, GBP thousands", **more)
    d.save(str(folder / "d.pptx"))


def plain(folder, kind, data):
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(kind, 0, 0, Inches(7), Inches(4), data)
    prs.save(folder / "d.pptx")


def test_the_series_that_were_not_named_stay(folder):
    drawn(folder, "bars", {"Budget": [400, 1200, 60], "Actual": [512.6, 1248, 74.4]})
    look = [s.format.fill._xPr.xml for s in frame(folder).chart.series]
    said = give({"Actual": [481.2, 1248, 74.4]})
    assert figures(folder) == {"Budget": [400, 1200, 60], "Actual": [481.2, 1248, 74.4]} and "as before: Budget" in said, said
    assert [s.format.fill._xPr.xml for s in frame(folder).chart.series] == look
    rows = openpyxl.load_workbook(io.BytesIO(frame(folder).chart.part.chart_workbook.xlsx_part.blob)).active.iter_rows(values_only=True)
    assert list(rows)[1] == ("Freight", 400, 481.2)                       # "Edit data" shows both too
    give({"Actual": [1, 2, 3], "Budget": [4, 5, 6]})                      # whatever the order, each its own figures and look
    assert figures(folder) == {"Budget": [4, 5, 6], "Actual": [1, 2, 3]}
    assert "null" in said and give({"Budget": None, "Actual": [1, 2, 3]})
    assert figures(folder) == {"Actual": [1, 2, 3]} and frame(folder).chart.series[0].format.fill._xPr.xml == look[1]


def test_a_line_and_the_format_of_each_series_stay(folder):
    drawn(folder, "line", {"North": [1840, 1912, 2034], "Midlands": [1265, 1198, 1143]}, names=("Q1", "Q2", "Q3"))
    give({"Midlands": [1265, None, 1100]})
    assert figures(folder) == {"North": [1840, 1912, 2034], "Midlands": [1265, None, 1100]}
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    data.add_series("Sales", (1200, 1300), "#,##0")
    data.add_series("Margin", (0.12, None), "0.0%")
    plain(folder, XL_CHART_TYPE.LINE, data)
    S.read_document("d.pptx")                                             # written anew by this test: an edit by address wants a read
    give({"Sales": [1200, 1400]})
    assert figures(folder) == {"Sales": [1200, 1400], "Margin": [0.12, None]}
    assert "0.0%" in frame(folder).chart.series[1]._element.xml


def test_when_it_cannot_be_known_what_stays_the_missing_series_are_named(folder):
    drawn(folder, "bars", {"Budget": [400, 1200, 60], "Actual": [512.6, 1248, 74.4]})
    raw = (folder / "d.pptx").read_bytes()
    for series, names in (({"Actual": [1, 2, 3, 4]}, ["Freight", "Staff", "Rent", "Other"]), ({"Actual": [1, 2, 3]}, ["Staff", "Freight", "Other"]),
                          ({"Forecast": [1, 2, 3]}, None), ({"Actual": [1, 2, 3], "Forecast": [1, 2, 3], "Plan": [1, 2, 3]}, None)):
        assert "Budget" in give(series, names, fails=True)
        assert (folder / "d.pptx").read_bytes() == raw
    give({"Budget": [1, 2], "Actual": [3, 4]}, ["Freight", "Staff"])              # all of them: as always
    assert "in place of Budget, Actual" in give({"2025": [1, 2], "2026": [3, 4]})
    assert figures(folder) == {"2025": [1, 2], "2026": [3, 4]}


def looks(folder) -> dict:
    return {s.name: str(s.format.fill.fore_color.rgb) for s in frame(folder).chart.series}


@pytest.mark.parametrize("series", [{"Actual 2026": [12, 6], "Budget": [9, 7]}, {"Budget": [9, 7], "Actual 2026": [12, 6]},
                                    {"Actual 2025": None, "Actual 2026": [12, 6], "Budget": [9, 7]}, {"Actual 2025": None, "Actual 2026": [12, 6]}])
def test_a_new_name_takes_the_place_and_the_look_of_the_one_it_replaces(folder, series):
    data = CategoryChartData()
    data.categories = ["Q1", "Q2"]
    data.add_series("Actual 2025", (10, 6), "#,##0")
    data.add_series("Budget", (9, 7), "0.0")
    plain(folder, XL_CHART_TYPE.COLUMN_CLUSTERED, data)
    prs = Presentation(folder / "d.pptx")
    for s, c in zip(prs.slides[0].shapes[0].chart.series, ("112233", "DDAA00")):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = RGBColor.from_string(c)
    prs.save(folder / "d.pptx")
    if "Budget" not in series:                                               # Budget is nowhere: it is asked for
        assert "Budget" in give(series, fails=True)
        return
    assert "Actual 2026 in place of Actual 2025" in give(series)
    assert list(figures(folder).items()) == [("Actual 2026", [12, 6]), ("Budget", [9, 7])]
    assert looks(folder) == {"Actual 2026": "112233", "Budget": "DDAA00"} and "0.0" in frame(folder).chart.series[1]._element.xml


def test_a_total_over_the_stack_does_not_keep_an_old_sum(folder):
    drawn(folder, "bars", {"Rent": [40, 42, 44], "Wages": [60, 63, 69]}, names=("Q1", "Q2", "Q3"), stacked=True)
    assert "Total" in give({"Rent": [40, 42, 50]}, fails=True)
    give({"Rent": [40, 42, 50], "Total": [100, 105, 119]})
    assert figures(folder) == {"Rent": [40, 42, 50], "Wages": [60, 63, 69], "Total": [100, 105, 119]}


@pytest.mark.parametrize("kind, points", [("XY_SCATTER", [[1, 9], [3, 2]]), ("BUBBLE", [[1, 9, 5], [3, 2, 7]])])
def test_the_points_of_the_other_series_stay(folder, kind, points):
    data = BubbleChartData() if kind == "BUBBLE" else XyChartData()
    for name in ("Shops", "Web"):
        s = data.add_series(name)
        for p in points:
            s.add_data_point(*p)
    plain(folder, XL_CHART_TYPE[kind], data)
    said = give({"Web": [[8] + p[1:] for p in points]})
    shops, web = ([[float(v.text) for v in s._element.xpath(f"c:{tag}//c:v")] for tag in ("xVal", "yVal", "bubbleSize")[:len(points[0])]]
                  for s in frame(folder).chart.series)
    assert shops == [list(c) for c in zip(*points)] and "as before: Shops" in said
    assert web == [[8, 8], *shops[1:]]


# --------------------------------------------------------------------------- the old figures beside the new ones

STEPS = [("Q1", 834.5), ("Sales", 373.3), ("Freight", -110.3), ("Rest", -419.2), ("Q3", 678.3)]


def told(folder) -> str:
    return frame(folder)._element.nvGraphicFramePr.cNvPr.get("descr")


def test_a_bridge_is_not_given_new_bars_under_its_old_figures(folder):
    drawn(folder, "bridge", STEPS)
    raw, now = (folder / "d.pptx").read_bytes(), figures(folder)
    now["Change"][4] = 709.7
    for series in (now, {"Change": now["Change"]}):
        said = give(series, fails=True)
        assert "written as words" in said and "script" in said
    assert (folder / "d.pptx").read_bytes() == raw


@pytest.mark.parametrize("kind", ["bars", "line"])
def test_the_text_for_people_who_cannot_see_the_chart_has_the_new_figures(folder, kind):
    drawn(folder, kind, {"Budget": [400, 1200, 60], "Actual": [512.6, 1248, 74.4]})
    give({"Actual": [481.2, 1248, 1234567.5]})
    assert told(folder) == ("Costs, GBP thousands. Budget: Freight 400, Staff 1200, Other 60; "
                            "Actual: Freight 481.2, Staff 1248, Other 1234567.5")


@pytest.mark.parametrize("about, after", [
    ("Sales by shop", "Sales by shop"), ("Shops sold 5.1 million in 2026", "Sales, EUR. Sales: 2025 4.5, 2026 5.3"),
    ("Sales of 2025 and 2026. They rose from 4.5 to 5.1. Source: page 5.", "Sales of 2025 and 2026. Source: page 5. Sales: 2025 4.5, 2026 5.3"),
    ("Sales for the 14 shops in Leeds. Source: Board pack, page 7. Q2 has Easter.",
     "Sales for the 14 shops in Leeds. Source: Board pack, page 7. Q2 has Easter."),
    ("Sales, EUR. Sales: 2025 4.5, 2026 5.1", "Sales, EUR. Sales: 2025 4.5, 2026 5.3")])
def test_a_text_somebody_wrote_keeps_its_words_and_no_old_figure(folder, about, after):
    labelled(folder, {}, about)
    assert ("description" in give({"Sales": [4.5, 5.3]})) is (about != after)
    assert told(folder) == after


def labelled(folder, words, about="", hidden=False):
    """A chart as somebody makes it by hand: words on some points, and a text for people who can't see it."""
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    for name, values in [("Base", (1, 1))] * hidden + [("Sales", (4.5, 5.1))]:
        data.add_series(name, values)
    prs = Presentation()
    gf = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, 0, 0, Inches(7), Inches(4), data)
    gf.chart.has_title = True
    gf.chart.chart_title.text_frame.text = "Sales, EUR"
    if hidden:
        gf.chart.series[0].format.fill.background()
    for at, text in words.items():
        run = gf.chart.series[-1].points[at].data_label.text_frame.paragraphs[0].add_run()
        run.text, run.font.bold = text, True
    gf._element.nvGraphicFramePr.cNvPr.set("descr", about)
    prs.save(folder / "d.pptx")


@pytest.mark.parametrize("hidden", [False, True])
def test_a_label_written_by_hand_shows_the_new_figure(folder, hidden):
    labelled(folder, {0: "New shop", 1: "5.1"}, hidden=hidden)
    said = give({"Sales": [4.5, 5.3]})
    first, second = (frame(folder).chart.series[-1].points[i].data_label._dLbl for i in (0, 1))
    assert "New shop" in first.xml and "c:tx>" in first.xml               # no figure in it: it stays
    assert "5.1" not in second.xml and 'c:showVal val="1"' in second.xml and 'defRPr b="1"' in second.xml and "5.1" in said


def words(folder) -> dict:
    return {int(lab.xpath("c:idx/@val")[0]): "".join(t.text for t in lab.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"))
            for s in frame(folder).chart.series for lab in s._element.xpath(".//c:dLbl")}


@pytest.mark.parametrize("text, after", [
    ("COVID-19", "COVID-19"), ("Shop 5 opens", "Shop 5 opens"), ("5.1 (62%)", "5.1 (62%)"), ("5.1", ""), ("EUR 5.1m", "EUR 5.3m"), ("€5,1", "€5,3"),
    ("Shops: 5.1", "Shops: 5.1")])
def test_only_a_label_that_shows_the_old_figure_of_its_point_is_changed(folder, text, after):
    labelled(folder, {1: text})
    said = give({"Sales": [4.5, 5.3]})
    assert words(folder) == {1: after} and text in said and ("left as they are" in said) is (text == after), said


def test_the_words_on_a_series_that_does_not_change_stay_and_are_not_named(folder):
    data = CategoryChartData()
    data.categories = ["2020", "2021"]
    for name in ("Sales", "Costs"):
        data.add_series(name, (10, 6))
    plain(folder, XL_CHART_TYPE.LINE_MARKERS, data)
    prs = Presentation(folder / "d.pptx")
    for i, text in enumerate(("COVID-19", "6")):
        prs.slides[0].shapes[0].chart.series[0].points[i].data_label.text_frame.text = text
    prs.save(folder / "d.pptx")
    said = give({"Sales": [10, 6], "Costs": [8, 7]})
    assert words(folder) == {0: "COVID-19", 1: "6"} and "label" not in said, said


def test_a_label_that_is_not_the_figure_of_its_bar_stops_the_change_only_on_a_hidden_bar(folder):
    for text in ("+4.1", "\u22125.1", "Up 13%"):
        labelled(folder, {1: text}, hidden=True)
        assert text in give({"Sales": [4.5, 5.3]}, fails=True)
        labelled(folder, {1: text})
        assert text in give({"Sales": [4.5, 5.3]})


# ----------------------------------------------------------------------- a figure changed in one file and not in another

HEADS = ["GBP thousands", "Q2", "Q3"]
ROWS = [["Sales", "5,955.9", "6,201.7"], ["Costs", "5,244.9", "5,523.4"], ["Staff", "1,210.0", "1,248.0"]]


def memo(path, rows, *words):
    d = Document()
    for x in words:
        d.add_paragraph(x)
    t = d.add_table(0, len(rows[0]) if rows else 1)
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            c.text = v
    d.save(path)
    return path


def slide(path, rows):
    prs = Presentation()
    t = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_table(len(rows), len(rows[0]), 0, 0, Inches(6), Inches(3)).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
    prs.save(path)


class Record:
    """The chat's own record: the memo was written in this turn, the slides before it."""
    def turn_written(self):
        return ["memo.docx"]

    def was(self, p):
        return b""


def left(folder, monkeypatch, before, after, deck) -> list:
    """What is said when the memo went from `before` to `after` and the slides hold `deck`."""
    from meshpool_harness import xl_keep
    old = memo(folder / "memo.docx", *before).read_bytes()
    monkeypatch.setattr(xl_keep, "before_turn", lambda cp, p: old)
    memo(folder / "memo.docx", *after)
    slide(folder / "slides.pptx", deck)
    return [(x["file"], x["shows"], x["new"]) for x in LB.find(folder, Record())]


def but(row, col, value) -> list:
    rows = [HEADS, *map(list, ROWS)]
    rows[row][col] = value
    return rows


def test_a_changed_cell_is_found_with_its_own_new_value(folder, monkeypatch):
    was = [HEADS, *ROWS]
    for deck in (was, [["Costs in the third quarter", "5,523.4"]]):
        assert left(folder, monkeypatch, [was], [but(2, 2, "5,492.0")], deck) == [("slides.pptx", "5,523.4", "5,492.0")]
    assert left(folder, monkeypatch, [was], [but(1, 1, "5,900.1")], was) == [("slides.pptx", "5,955.9", "5,900.1")]
    more = [HEADS, ["Rent", "80.5", "81.5"], *but(2, 2, "5,492.0")[1:]]                     # a row came in above it
    assert left(folder, monkeypatch, [was], [more], was) == [("slides.pptx", "5,523.4", "5,492.0")]


@pytest.mark.parametrize("old, new, there", [("9.2%", "10.5%", "9.2%"), ("€1,234,567.5", "€1,234,890.5", "€1,234,567.5"),
                                             ("EUR 1,250,000", "EUR 1,300,000", "€1,250,000"), ("$1,250,000", "$1,300,000", "USD 1,250,000")])
def test_an_amount_with_its_unit_is_the_same_however_the_unit_is_written(folder, monkeypatch, old, new, there):
    told = left(folder, monkeypatch, [[], f"Profit was {old} in Q3."], [[], f"Profit was {new} in Q3."], [["Profit", there]])
    assert len(told) == 1 and told[0][1] in there and told[0][2] in new, told
    if "%" not in old:                                                                     # another currency is another amount
        there = f"GBP {there.strip('€USD ')}"
        assert left(folder, monkeypatch, [[], f"Profit was {old}."], [[], f"Profit was {new}."], [["Profit", there]]) == []


@pytest.mark.parametrize("old, new, there", [("Dinner starts at 14.30", "Dinner starts at 15.30", "14.30 Coffee break"),
                                             ("Offer due 15.01", "Offer due 22.01", "Board meets 15.01"),
                                             ("See clause 4.12 on notice", "See clause 4.13 on notice", "Rate card: 4.12 per box"),
                                             ("Profit was 678.3", "Profit was 709.7", "We have 678.3 FTE")])
def test_a_bare_number_with_a_point_may_be_a_time_a_date_or_a_clause(folder, monkeypatch, old, new, there):
    assert left(folder, monkeypatch, [[], old], [[], new], [[there]]) == []


def test_a_row_whose_label_holds_its_own_figure_is_the_same_row(tmp_path):
    def book(name, *rows):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(tmp_path / name)
        return tmp_path / name
    was = book("a.xlsx", ["Discount rate (8%)", 0.08], ["Case 5%", 5523.4], ["Case 6%", 5611.9])
    assert LB.changed(was, book("b.xlsx", ["Discount rate (9%)", 0.09], ["Case 5%", 5523.4], ["Case 6%", 5611.9])) == [(0.08, 0.09)]
    assert LB.changed(was, book("c.xlsx", ["Discount rate (8%)", 0.08], ["Case 6%", 5611.9], ["Case 7%", 5700.1])) == []


CASES = [["GBP thousands", "Base", "High"], ["Costs", "5,523.4", "5,900.5"]]


@pytest.mark.parametrize("after, deck", [
    ([HEADS, ROWS[0], ["Rent", "80.5", "81.5"], *ROWS[1:]], None),                                    # an inserted row
    ([HEADS, ROWS[0], ["Rent", "80.5", "81.5"], ROWS[2]], None),                                      # one row for another
    ([HEADS, ROWS[2], ROWS[0], ROWS[1]], None),                                                       # another order
    ([["GBP thousands", "Q3", "Q4"], ["Sales", "6,201.7", "6,400.2"], ["Costs", "5,523.4", "5,610.9"]], None),       # a quarter on
    ([["GBP thousands", "Q4", "Q1"], ["Sales", "6,400.2", "6,500.1"], ["Costs", "5,610.9", "5,700.3"]], None),       # two quarters on
    (but(2, 2, "5,492.0"), [["Costs", "Old", "New"], ["Q3", "5,523.4", "5,492.0"]]),                  # both cases on the slide
])
def test_nothing_is_said_where_no_pair_is_certain(folder, monkeypatch, after, deck):
    assert left(folder, monkeypatch, [[HEADS, *ROWS]], [after], deck or [HEADS, *ROWS]) == []


@pytest.mark.parametrize("before, after", [
    ("Sales were 1,200.5 in 2025.", "Sales were 1,300.5 in 2026."), ("Costs rose from 5,000.5 to 5,400.5.", "Costs rose from 5,400.5 to 5,900.5."),
    ("The rate is 2.1 now.", "The rate is 3.1 now."), ("1,200.5", "80.5")])
def test_a_later_year_or_a_figure_without_words_is_no_change(folder, monkeypatch, before, after):
    deck = [["Chapter 2.1", "1,200.5", "5,000.5"]]
    assert left(folder, monkeypatch, [[], before], [[], after], deck) == []


def test_two_cases_side_by_side_keep_apart(folder, monkeypatch):
    both = [CASES[0], ["Costs", "5,492.0", "5,850.5"]]
    assert left(folder, monkeypatch, [CASES], [both], CASES) == [("slides.pptx", "5,523.4", "5,492.0")]
    assert left(folder, monkeypatch, [CASES], [[CASES[0], ["Costs", "5,900.5", "5,523.4"]]], CASES) == []        # the columns changed places
    same = [["Rent", "Wages"], ["Share", "12.5%", "12.5%"]]                    # one old figure, two new ones: which is it?
    assert left(folder, monkeypatch, [[["", *same[0]], same[1]]], [[["", *same[0]], ["Share", "13.5%", "14.5%"]]], [["Rent", "12.5%"]]) == []


def test_a_row_put_into_a_workbook_changes_none_of_its_figures(tmp_path):
    def book(name, *rows):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(tmp_path / name)
        return tmp_path / name
    was = book("a.xlsx", ["", 2025], ["Sales", 5955.9], ["Costs", 5523.4], ["Staff", 1248.5])
    assert LB.changed(was, book("b.xlsx", ["", 2025], ["Sales", 5955.9], ["Rent", 80.5], ["Costs", 5492.1], ["Staff", 1248.5])) == []
    assert LB.changed(was, book("c.xlsx", ["", 2026], ["Sales", 6100.9], ["Costs", 5600.4], ["Staff", 1300.5])) == []
    assert LB.changed(was, book("d.xlsx", ["", 2025], ["Sales", 5955.9], ["Costs", 5492.1], ["Staff", 1248.5])) == [(5523.4, 5492.1)]


# --------------------------------------------------------------- the corrected copy that has the name of the attachment

@pytest.mark.parametrize("newer", ["chat", "sent"])
def test_the_corrected_copy_of_an_attachment_is_read_beside_it(tmp_path, newer):
    chat, up = tmp_path / "chat", tmp_path / "up"
    (chat / "2024").mkdir(parents=True)
    up.mkdir()
    for at, (folder, figure) in enumerate([(chat / "2024", "44.4"), (up, "512.6"), (chat, "481.2")]):
        (folder / "Costs.csv").write_text(f"Line,Q3\nFreight,{figure}\n")
        os.utime(folder / "Costs.csv", (1000 + at, 1000 + at))
    if newer == "sent":
        os.utime(up / "Costs.csv", (5000, 5000))
    (chat / "Notes.txt").write_text("Freight is in thousands.")
    HO._SCAN.clear()
    got = HO.source_texts(chat, [], [], [up / "Costs.csv"])
    labels = [name for name, _ in got]                          # the sent one, the newest copy, the rest, the older copies
    assert all(figure in text for figure, (_, text) in zip(("512.6", "481.2", "thousands", "44.4"), got)), got
    sent, copy, notes, old = labels
    assert notes == "Notes.txt" and "as sent" in sent and "chat's folder" in copy and "2024" in old and "older" in old, labels
    assert ("the newest" in sent, "the newest" in copy) == (newer == "sent", newer == "chat")
    HO._SCAN.clear()
    assert [n for n, _ in HO.source_texts(chat, [chat / "Costs.csv", chat / "2024" / "Costs.csv"], [], [up / "Costs.csv"])] == [
        "Costs.csv", "Notes.txt"]                                             # a file this turn made is no source


def test_copies_with_the_name_of_one_attachment_push_no_other_attachment_out(tmp_path):
    chat, up = tmp_path / "chat", tmp_path / "up"
    up.mkdir()
    for i in range(30):
        (chat / f"{1990 + i}").mkdir(parents=True)
        (chat / f"{1990 + i}" / "Annual report.txt").write_text(f"Report {i}. " + "The shops did well this year. " * 1300)
    (up / "Annual report.txt").write_text("Sales in Hull were 512.6 and in Leeds 733.4.")
    (up / "Budget.txt").write_text("Freight 1,481.2, staff 2,248.7")
    (chat / "Rent.txt").write_text("Rent 3,975.3")
    HO._SCAN.clear()
    got = HO.source_texts(chat, [], [], [up / "Annual report.txt", up / "Budget.txt"], [])
    assert ["512.6" in got[0][1], "1,481.2" in got[1][1], "3,975.3" in got[3][1]] == [True] * 3, [n for n, _ in got]
    memo(chat / "Memo.docx", [], "Sales in Hull were 512.6.", "The budget has 1,481.2 for freight and 2,248.7 for staff.")
    HO._SCAN.clear()
    assert not HO.verify_turn(chat, ["Memo.docx"], [], "The memo is ready.", lambda *a, **k: pytest.fail("a call"),
                              sent=[up / "Annual report.txt", up / "Budget.txt"])["line"]


def test_an_attachment_and_its_exact_copy_are_read_once(tmp_path):
    for folder in ("chat", "up"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "Costs.csv").write_text("Line,Q3\nFreight,512.6\n")
    HO._SCAN.clear()
    assert [n for n, _ in HO.source_texts(tmp_path / "chat", [], [], [tmp_path / "up" / "Costs.csv"])] == ["Costs.csv"]


# ------------------------------------------------------------------------------------------- "runs past its box"

needs_office = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed")


def boxes_said(prs, folder) -> list:
    """What the check of the drawn slides says of text and its box. LibreOffice draws them."""
    prs.save(folder / "d.pptx")
    found = V.validate(str(folder / "d.pptx"), render=True)["failures"]
    assert not [f for f in found if f["check"] == "render"], found                      # it was drawn
    return [f["message"] for f in found if f["check"] in ("render_outside_box", "render_off_slide", "render_collision")]


@needs_office
def test_the_space_at_the_end_of_a_broken_line_is_no_text_past_the_box(folder):
    d = Deck(rtl=True)
    d.cover("Close Leeds and move its work to Hull by June 2027")
    d.save(str(folder / "rtl.pptx"))
    assert boxes_said(Presentation(folder / "rtl.pptx"), folder) == []
    with PL.document(str(soffice_convert(str(folder / "rtl.pptx"), "pdf", str(folder)))) as doc:
        words = doc[0].get_textpage()
        words.count_rects()
        wide = words.get_rect(0)
    [(_w, spans)] = V._pdf_spans(str(folder / "rtl.pdf"))
    assert spans[0][0] == "Close Leeds and move its" and wide[2] - spans[0][1][2] > 5              # only the space went


def note(width, wrap=False, beside=None, left=1.0, size=18):
    """A slide with one line in a box that is `width` inches wide, and perhaps something beside it."""
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Costs of the roof"
    box = slide.shapes.add_textbox(Inches(left), Inches(3), Inches(width), Inches(0.5))
    box.text_frame.word_wrap = wrap
    box.text_frame.text = "Warehouse B roof: EGP 5m, ends 15 December"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    if beside == "text":
        slide.shapes.add_textbox(Inches(left + width + 0.1), Inches(3), Inches(2), Inches(0.5)).text_frame.text = "Hull is ready in May"
    elif beside:
        slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *[Inches(x) for x in beside])
        if beside[0] < left:                                       # a card behind it
            slide.shapes._spTree.insert(2, slide.shapes[-1]._element)
    return prs


@needs_office
def test_a_line_without_wrapping_may_be_longer_than_its_box(folder):
    for width in (4.0, 3.6, 3.2):
        assert boxes_said(note(width), folder) == []
    assert boxes_said(note(3.6, beside=(0.2, 2.8, 8, 1)), folder) == []           # on a card that holds all of it
    assert boxes_said(note(2.0, wrap=True), folder) == []                         # two lines further down than its box, with nothing there


@needs_office
def test_a_line_that_runs_into_something_or_off_the_slide_is_still_named(folder):
    for prs in (note(3.6, beside="text"), note(3.6, beside=(5.4, 2.8, 2, 1)), note(3.6, beside=(0.2, 2.8, 5.2, 1)),
                note(3.6, left=5.8), note(2.0, wrap=True, beside=(1, 3.9, 2, 0.5))):
        assert boxes_said(prs, folder)
    prs = note(3.6)
    prs.slides[0].shapes[-1].line.color.rgb = RGBColor(0, 0, 0)                   # the edge of its box goes through the words
    assert boxes_said(prs, folder)
