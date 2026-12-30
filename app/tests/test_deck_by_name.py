"""The safest figure is one nobody typed: a figure straight from a cell, and charts, tables and words that take it by its name
in d.figures() (defaults/skills/slides/deck.py). Every form a script uses today keeps working."""
import json
import re
import sys
import tempfile
from pathlib import Path

import pytest
from pptx import Presentation
from trace_fixture import WORDS, Deck, book, saved

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def here(tmp_path, monkeypatch):
    work, temp = tmp_path / "work", tmp_path / "temp"
    work.mkdir()
    temp.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Valuation"
    for r in (["EUR m", "2025", "2026"], ["Revenue", 7.62, 8.94], ["EBITDA", 1.21, 1.63], ["EBITDA margin", 0.158, 0.183], ["Loads", 11250, 12480], ["Backlog", None, "=C2*2"]):
        ws.append(r)
    for cell, fmt in {"B2": '"EUR "0.0"m"', "C2": '"EUR "0.0"m"', "B3": "0.0", "C3": "0.0", "B4": "0.0%", "C4": "0.0%", "B5": "#,##0", "C5": "#,##0"}.items():
        ws[cell].number_format = fmt
    wb.save("model.xlsx")
    return work


def _chart_values(path):
    return [[list(s.values) for s in sh.chart.plots[0].series] for sl in Presentation(path).slides for sh in sl.shapes if sh.has_chart]


def _texts(path):
    out = []
    for sh in Presentation(path).slides[0].shapes:
        out += [sh.text_frame.text] if sh.has_text_frame else [c.text for c in sh.table.iter_cells()] if sh.has_table else []
    return out


def test_a_figure_comes_straight_from_a_cell(here):
    f = Deck().figures({"revenue": ("model.xlsx", "Valuation!C2"), "margin": ("model.xlsx", "Valuation!C4"), "loads": ("model.xlsx", "Valuation!C5"),
                        "short margin": ("model.xlsx", "Valuation!C4", "0%")})
    assert dict(f) == {"revenue": "EUR 8.9m", "margin": "18.3%", "loads": "12,480", "short margin": "18%"}
    assert all(isinstance(v, str) for v in f.values())


def test_a_pair_of_text_and_sum_is_still_a_pair(here):
    f = Deck().figures({"gap": ("8 points", "26 - 18"), "rent": ("EUR 40k", "assumed"), "staff": "120", "sites": 45})
    assert dict(f) == {"gap": "8 points", "rent": "EUR 40k", "staff": "120", "sites": "45"}


@pytest.mark.parametrize("cell,says", [
    (("missing.xlsx", "Valuation!C2"), "missing.xlsx"), (("model.xlsx", "Budget!C2"), "Budget"), (("model.xlsx", "Valuation!B6"), "B6"),
    (("model.xlsx", "Valuation!C6"), "C6"), (("model.xlsx", "Valuation!nowhere"), "nowhere")],
    ids=["no file", "no sheet", "an empty cell", "a formula without a result", "no cell"])
def test_a_cell_that_gives_nothing_is_one_clear_error(here, cell, says):
    """("model.xlsx", "Valuation!C2") used to put the words "model.xlsx" on the slide, without a word."""
    with pytest.raises(Exception) as e:
        Deck().figures({"revenue": cell})
    assert says in str(e.value) and "revenue" in str(e.value) and len(str(e.value)) < 300


def test_charts_take_a_figure_a_name_or_a_text(here):
    d = Deck()
    f = d.figures({"now": ("model.xlsx", "Valuation!C2"), "before": ("model.xlsx", "Valuation!B2"), "small": "EUR 900k", "margin": ("model.xlsx", "Valuation!C4")})
    p = d.page("Revenue grew while the margin held", source="Model")
    a, b, c = p.body.cols(1, 1, 1)
    p.bars(a, ["2025", "2026", "New shop"], {"Revenue": [f["before"], "now", "small"]}, title="Revenue, EUR m")
    p.bars(b, ["Margin", "Goal"], {"Margin": [f["margin"], "20%"]}, title="EBITDA margin, %")
    p.line(c, ["2025", "2026"], {"Margin": ["15.8%", "margin"]}, title="EBITDA margin", fmt="0%")
    saved(d, "charts.pptx")
    got = _chart_values("charts.pptx")
    assert got[0][0] == pytest.approx([7.62, 8.94, 0.9]) and got[1][0] == pytest.approx([18.3, 20]) and got[2][0] == pytest.approx([0.158, 0.183])


def test_a_bridge_takes_figures_by_name(here):
    d = Deck()
    d.figures({"start": "EUR 10.5m", "price": "EUR -1.6m", "end": "EUR 8.9m"})
    p = d.page("Lower prices took the result down", source="Model")
    p.bridge(p.body, [("Budget", "start"), ("Price", "price"), ("Actual", "end")], title="EBITDA, EUR m")
    faults, _ = saved(d, "bridge.pptx")
    assert not [w for _, w in faults if "add up" in w] and _chart_values("bridge.pptx")[0][0] == pytest.approx([0, 8.9, 0])


def test_a_word_that_is_no_figure_is_a_clear_error_in_a_chart(here):
    d = Deck()
    d.figures({"now": "EUR 8.9m"})
    p = d.page("Revenue", source="Model")
    with pytest.raises(Exception) as e:
        p.bars(p.body, ["2025", "2026"], {"Revenue": ["then", "now"]}, title="Revenue, EUR m")
    assert "then" in str(e.value) and "could not convert string to float" not in str(e.value)


def test_words_and_cells_take_a_name_in_braces(here):
    d = Deck()
    d.figures({"revenue": ("model.xlsx", "Valuation!C2"), "loads": "12,480"})
    p = d.page("Revenue reached {revenue} in 2026", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Item", "2026"], ["revenue", "{revenue}"], ["loads", "{loads}"], ["Code", "{other}"]], title="Key figures")
    p.bullets(b, "**Demand:** {revenue} from {loads} loads, and {a set, or b} stays as it is written", *WORDS[1:], head="What moved")
    saved(d, "braces.pptx")
    said = _texts("braces.pptx")
    assert "Revenue reached EUR 8.9m in 2026" in said
    assert any("EUR 8.9m from 12,480 loads, and {a set, or b} stays" in x for x in said)
    assert [x for x in said if x in ("revenue", "loads", "EUR 8.9m", "12,480", "{other}")] == ["revenue", "EUR 8.9m", "loads", "12,480", "{other}"]     # a row's name is not its figure


def test_a_deck_without_one_typed_figure_holds_the_cells(here):
    d = Deck()
    d.given("model.xlsx")
    f = d.figures({f"{n} {y}": ("model.xlsx", f"Valuation!{c}{r}") for r, n in ((2, "revenue"), (3, "ebitda"), (4, "margin"), (5, "loads")) for c, y in (("B", 2025), ("C", 2026))})
    p = d.page("Revenue reached {revenue 2026} in 2026", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Item", "2025", "2026"], *([n.capitalize(), f[f"{n} 2025"], f[f"{n} 2026"]] for n in ("revenue", "ebitda", "margin", "loads"))], title="Key figures")
    p.bars(b, ["2025", "2026"], {"Revenue": [f["revenue 2025"], f["revenue 2026"]]}, title="Revenue, EUR m")
    faults, _ = saved(d, "typed.pptx")
    assert faults == [] and _chart_values("typed.pptx")[0][0] == pytest.approx([7.62, 8.94])
    assert {"EUR 8.9m", "18.3%", "12,480"} <= set(_texts("typed.pptx"))


def test_the_script_hands_its_claims_to_the_app_outside_the_folder(here):
    d = Deck()
    d.given("model.xlsx")
    d.figures({"revenue": ("model.xlsx", "Valuation!C2"), "gap": ("8 points", "26 - 18")})
    p = d.page("Revenue held", source="Model")
    p.text(p.body, "The gap is 8 points.")
    before = {x.name for x in here.iterdir()}
    saved(d, "claims.pptx")
    assert {x.name for x in here.iterdir()} - before == {"claims.pptx"}
    files = list((Path(tempfile.gettempdir()) / "meshpool-figures").glob("*.json"))
    assert len(files) == 1
    said = files[0].read_text(encoding="utf-8")
    json.loads(said)
    assert all(x in said for x in ("revenue", "Valuation!C2", "26 - 18", "model.xlsx"))
    claims = {c["name"]: c for c in d._claims()}
    assert set(claims["revenue"]) >= {"name", "text", "how", "file", "cell", "value"}
    assert claims["revenue"]["value"] == pytest.approx(8.94) and claims["gap"]["how"] == "26 - 18" and claims["gap"]["cell"] is None


def test_a_temp_folder_that_cannot_be_written_never_stops_a_save(here, monkeypatch):
    (Path(tempfile.gettempdir()) / "meshpool-figures").write_text("a file stands where the folder belongs")
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    p = d.page("Revenue held", source="Model")
    p.text(p.body, "Revenue came to EUR 8.9m.")
    saved(d, "still.pptx")
    assert Path("still.pptx").is_file() and callable(getattr(d, "_hand_over", None))


def test_the_guide_of_the_last_two_releases_is_replaced_by_this_one():
    """An installed slides folder is renewed only when the hash of its SKILL.md is known: without these two no install got this deck.py."""
    from meshpool_harness import skills as SK
    assert {"ec550e74aa6ce59a0fc58b9aa2e37a86bfecf721b5903d29a68aa7ba7bcd85fa",                  # at a29a50e5
            "0ad5db6fd0dffc13034f2b05e4cbbc3994e5a985ecc1a942f6190aa538a01eda"} <= SK.REFRESHED_DEFAULTS["slides"]      # at 3ed64b6c


def test_the_guide_shows_a_cell_and_a_name():
    guide = (Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides" / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r'\("[\w ]+\.xlsx", "\w+![A-Z]+\d+"\)', guide)
