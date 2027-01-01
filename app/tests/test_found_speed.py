"""Work that grew with the square of the rows, points, chats or files. Two sizes are compared, by the steps where they can be counted."""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import pytest

from meshpool_harness.agent import left_behind as LB

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ws09_turns import A  # noqa: E402,F401


def busy(do) -> float:
    """The processor time of a call, the best of five: only ever compared with the same call on less."""
    out = []
    for _ in range(5):
        began = time.process_time()
        do()
        out.append(time.process_time() - began)
    return min(out)


def steps(module, do) -> int:
    """How many lines of this module run in do(), each round of a loop counted."""
    n, before = 0, sys.gettrace()

    def line(_frame, event, _arg):
        nonlocal n
        n += event == "line"
        return line
    sys.settrace(lambda frame, _event, _arg: line if frame.f_code.co_filename == module.__file__ else None)
    try:
        do()
    finally:
        sys.settrace(before)
    return n


# ------------------------------------------------------------------- the note about files left behind, in a long workbook

def _typed(monkeypatch, **books):
    """Workbooks as {(sheet, cell): what is typed there}, without the files."""
    from engines.forge import own_layout
    monkeypatch.setattr(own_layout, "raw_cells", lambda path: dict(books[str(path).partition(".")[0]]))


@pytest.mark.parametrize("more", [0, 0.3])                   # one rate is another, or every price too
def test_the_look_for_changed_figures_grows_with_the_rows_and_no_faster(monkeypatch, more):
    def book(rows, rate, add):
        out = {("P", "A1"): "Discount rate", ("P", "B1"): rate, ("P", "A2"): "Item", ("P", "B2"): "Price", ("P", "C2"): "Cost"}
        for i in range(rows):
            out |= {("P", f"A{i + 3}"): f"Item {i}", ("P", f"B{i + 3}"): 100.5 + i + add, ("P", f"C{i + 3}"): 5000.25 + i}
        return out

    def work(rows):
        _typed(monkeypatch, old=book(rows, 0.08, 0), new=book(rows, 0.09, more))
        return steps(LB, lambda: got.append(LB.changed("old.xlsx", "new.xlsx")))
    got = []
    assert work(400) < 2.3 * work(200)
    assert got == [[], []] if more else [[(0.08, 0.09)]] * 2      # more than twelve are new data


def test_a_figure_stands_under_the_nearest_words_above_it_and_beside_the_nearest_on_its_left(monkeypatch):
    from openpyxl.utils.cell import get_column_letter
    rnd = random.Random(4)
    for _ in range(150):
        at = {(s, r, c): rnd.choice(["Rent", "Rate (8%)", "", True, 2025, 1899, "=A1", 0.08, 5.5, 1250.75, 12, -3.5])
              for s in ("Two", "One") for r in range(1, 7) for c in range(1, 5) if rnd.random() < 0.7}
        cell = {k: (k[0], f"{get_column_letter(k[2])}{k[1]}") for k in at}
        _typed(monkeypatch, one={cell[k]: v for k, v in at.items()})
        figures = {k: v for k, v in at.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        words = {k: v for k, v in at.items() if k not in figures and not str(v).startswith("=") or v in range(1900, 2101)}
        want = {cell[s, r, c]: (v, next((words[s, r, i] for i in range(c - 1, 0, -1) if (s, r, i) in words), None),
                                next((words[s, i, c] for i in range(r - 1, 0, -1) if (s, i, c) in words), None))
                for (s, r, c), v in figures.items()}
        assert LB._heads("one.xlsx") == want and list(LB._heads("one.xlsx")) == list(want)


# --------------------------------------------------------------------------------------------- new figures for a long chart

def _chart(points: int, series: int, parts: int = 1):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    data = CategoryChartData()
    for i in range(points // parts):
        top = data.add_category(f"Week {i}")
        for day in range(parts if parts > 1 else 0):
            top.add_sub_category(f"Day {day}")
    for k in range(series):
        data.add_series(f"Line {k}", [None if i == 1 else i + k + 0.5 for i in range(points)])
    deck = Presentation()
    frame = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.LINE, 0, 0, 5000000, 3000000, data)
    return deck, frame.chart


@pytest.mark.parametrize("small, large", [((40, 2), (80, 2)), ((40, 2, 2), (80, 2, 2))])
def test_new_figures_for_one_line_take_no_look_through_the_chart_for_every_point(monkeypatch, small, large):
    """Two lines of 1,250 days took 5 s: each point was looked up in the whole line again."""
    from pptx.oxml.chart.series import CT_NumDataSource

    from meshpool_harness.agent import slide_ops as SO
    asked, real = [0], CT_NumDataSource.pt_v
    monkeypatch.setattr(CT_NumDataSource, "pt_v", lambda self, i: asked.__setitem__(0, asked[0] + 1) or real(self, i))

    def work(points, series, parts=1):
        deck, chart = _chart(points, series, parts)
        kept = chart.plots[0].series[1].values
        asked[0] = 0
        n = steps(SO, lambda: SO._set_chart_data(deck, {"slide": 1, "series": {"Line 0": [7] * points}}, {}))
        assert asked == [0]
        got = [s.values for s in chart.plots[0].series]
        assert got[:2] == [(7.0,) * points, kept] and len(got) == series
        assert [c.label for c in chart.plots[0].categories] == (
            [f"Week {i}" for i in range(points)] if parts == 1 else [f"Day {i % parts}" for i in range(points)])
        return n
    assert work(*large) < 2.5 * work(*small)


def test_each_line_of_a_chart_is_read_a_few_times_however_many_there_are(monkeypatch):
    from meshpool_harness.agent import slide_ops as SO
    read, real = [], SO.series_values
    monkeypatch.setattr(SO, "series_values", lambda s: read.append(s.name) or real(s))
    SO._set_chart_data(_chart(12, 15)[0], {"slide": 1, "series": {"Line 0": [7] * 12}}, {})
    assert len(read) <= 4 * 15


def test_the_values_of_a_series_are_the_ones_python_pptx_gives():
    from pptx import Presentation
    from pptx.chart.data import XyChartData
    from pptx.enum.chart import XL_CHART_TYPE

    from meshpool_harness.figures_match import series_values
    data = XyChartData()
    for x, y in ((1, 2.5), (2, -4), (5, 0)):
        (data[0] if len(data) else data.add_series("S")).add_data_point(x, y)
    deck = Presentation()
    dots = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, 0, 0, 5000000, 3000000, data).chart
    for s in [*_chart(6, 2)[1].plots[0].series, *dots.plots[0].series]:
        assert series_values(s) == list(s.values) and len(s.values) > 2


# ------------------------------------------------------------------------------------------------------ many chats deleted

@pytest.mark.parametrize("way", ["Clear all chats", "deleted before a restart", "older than they are kept"])
def test_many_chats_go_without_a_look_at_all_of_them_for_each(A, monkeypatch, way):  # noqa: F811
    """"Clear all chats" with 1,000 chats was 88 s of work: each deletion went over all the other chats."""
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui import account_api
    looked, real = [], A._uploads_of
    monkeypatch.setattr(A, "_uploads_of", lambda sid: looked.append(sid) or real(sid))

    def work(chats: int) -> int:
        folders = [Path(PS.new_scratch()) for _ in range(chats)]
        for i, wd in enumerate(folders):
            sid = f"c{chats}x{i}"
            (A.SESSIONS / sid).mkdir(parents=True)
            (A.SESSIONS / sid / "session.json").write_text(json.dumps({"id": sid, "workdir": str(wd), "messages": []}))
            (A.SESSIONS / sid / "meta.json").write_text(json.dumps({"scratch": True, **({"deleted": True, "deleted_at": 1} if "restart" in way else {})}))
        del looked[:]
        gone = (account_api.clear_chats() if way == "Clear all chats" else len(A.purge_due()) if "restart" in way
                else len(A.prune_old_chats(1, now=time.time() + 9e6)))
        assert gone == chats and not any(f.exists() for f in folders) and not any(A.SESSIONS.glob("c*"))
        return len(looked)
    assert work(20) < 2.5 * work(10)


# ------------------------------------------------------------------------------- the page of a chat from an older version

def test_the_page_looks_for_the_files_an_old_message_names_once(tmp_path, monkeypatch):
    """100 messages of an older version in a folder with 4,000 files: 0.34 s for every request of the page, and it asks at each step."""
    from meshpool_harness.ui import workbench as WB
    folder = tmp_path / "work"
    turns = [{"n": i, "title": f"Make a PDF of Prices.xlsx. Is it {i}?", "changed": []} for i in range(12)]
    assert all("there" not in t for t in WB.own_changes(turns, folder))          # the disk is not connected yet
    folder.mkdir()
    (folder / "Prices.xlsx").write_bytes(b"x")
    looked, real = [], WB.named_there
    monkeypatch.setattr(WB, "named_there", lambda said, root: looked.append(said) or real(said, root))
    for _ in range(3):
        assert [t["there"] for t in WB.own_changes(turns, folder)] == [["Prices.xlsx"]] * 12
    assert len(looked) == 12


# ------------------------------------------------------------------------------- "Only tell me when something changed"

def test_one_endless_word_in_a_report_is_gone_through_once():
    """A word of 200,000 figures that starts with a bracket took 97 s. Four times the letters: four times the work, not sixteen."""
    from meshpool_harness import away
    assert busy(lambda: away._facts("Received (" + "1" * 32000)) < 9 * busy(lambda: away._facts("Received (" + "1" * 8000))
    assert [away._facts(f"Paid {x} today") for x in ("(300)", "[300]", "(see)", "(300", "(Ann)")] == ["(300)", "300", "", "300", "Ann"]


# ------------------------------------------------------------------------------------------------------ many files at once

def test_the_words_about_many_files_undo_leaves_take_one_look_through_its_reasons():
    """4,000 files that Undo leaves: the reasons and the files that are gone were gone through again for each of them, 6 s."""
    from meshpool_harness import checkpoints as CP
    from meshpool_harness.ui import agent_api as AP

    def left(files: int) -> dict:
        paths = [f"data/part {i}.csv" for i in range(files)]
        return {"kept": paths, "gone": paths[::2], "notes": [f"{p}: {CP.CHANGED_AFTER if i % 2 else CP.GONE_AFTER}" for i, p in enumerate(paths)]}
    for words in (AP.undo_words, AP.undo_message, AP.undo_note):
        few, many = left(500), left(2000)
        assert busy(lambda: words(many)) < 9 * busy(lambda: words(few)), words.__name__
    odd = {"kept": ["a: b.txt", "a"], "gone": ["a"], "notes": [f"a: b.txt: {CP.AMBIGUOUS_NOTE}", f"a: {CP.GONE_AFTER}"]}
    assert AP.undo_words(odd)["a: b.txt"] == "stays_shared"


def test_a_long_script_is_read_once_for_all_the_files_it_wrote():
    """A script of 2,000 lines that writes 2,000 files: 3.8 s at the end of the turn."""
    from meshpool_harness.agent import core as C

    def look(files: int):
        script = "python - <<'E'\n" + "\n".join(f"write('out/part{i}.csv', rows[{i}])" for i in range(files)) + "\nE"
        assert all(C._names_file(script, f"out/part{i}.csv") for i in range(files)) and not C._names_file(script, "out/other.csv")
    assert busy(lambda: look(800)) < 9 * busy(lambda: look(200))
