"""The deck-tables skill and the table checks behind it (P38-P41, engines/forge/table_check.py). Stub models only.

Owner, Dec 2026: "a PPT table skill ... zero bugs". The skill (defaults/skills/deck-tables/SKILL.md) states the rules a
consulting table follows; every rule it marks as checked is one of these checks, its writer section reaches the slide
writer only when a slide holds a table, and each check names the slide, the table, the row and the column.
"""
import copy
import json
import re
import sys
import threading
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import table_check as TC  # noqa: E402
from engines.forge import table_skill as TS  # noqa: E402
from engines.forge import writer_rules as WR  # noqa: E402

SKILL = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "deck-tables" / "SKILL.md"
TABLE_RULES = "TABLE RULES (skill deck-tables"


def _example() -> dict:
    """The table_focus slide the skill hands the writer as its example."""
    return json.loads(re.search(r"```json\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.S).group(1))


def _render(slides, path, density=None):
    from engines.forge.render import render
    r = render(copy.deepcopy(slides), str(path), fix_labels=False, density=density)
    return json.loads(Path(r["provenance"]).read_text())


def _validate(path, prov=None):
    from engines.forge.validate_pptx import validate
    return validate(str(path), provenance=prov, render=False)


def _table_fails(res) -> list[dict]:
    return [f for f in res["failures"] if f["rule"] in TC.RULES and f["status"] == "fail"]


def _msgs(res, rule) -> list[str]:
    return [f["message"] for f in res["failures"] if f["rule"] == rule and f["status"] == "fail"]


def _blank_deck(path: Path) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(path))
    return path


def _hand_table(path: Path, rows, align=None) -> Path:
    """A deck with one table drawn straight with python-pptx (as a hand edit or another tool would)."""
    prs = Presentation(str(_blank_deck(path)))
    tb = prs.slides[0].shapes.add_table(len(rows), len(rows[0]), Inches(0.6), Inches(1.4), Inches(12),
                                        Inches(0.3 * len(rows))).table
    for i, r in enumerate(rows):
        for j, c in enumerate(r):
            tb.cell(i, j).text = c
            if align is not None and j > 0:
                tb.cell(i, j).text_frame.paragraphs[0].alignment = align
    prs.save(str(path))
    return path


# ------------------------------------------------------------------------------------------------ the skill itself
def test_the_skill_is_well_formed_and_states_the_limits_the_checker_uses():
    from meshpool_harness import skills as SK
    meta, body = SK.parse(SKILL.read_text(encoding="utf-8"))
    assert meta["name"] == "deck-tables" and len(meta["description"]) >= 40
    for rule in ("P38", "P39", "P40", "P41"):
        assert rule in body
    lim, square = TC.limits(), TC.limits(10, 7.5)
    assert (lim["rows"], lim["columns"], square["columns"]) == (15, 8, 6)
    w = TS.text()
    assert w.startswith(TABLE_RULES) and "[P38]" in w and "[P39]" in w and "[P40]" in w
    assert f"at most {lim['rows']} body rows and {lim['columns']} columns ({square['columns']} on 4:3)" in w
    assert f"At most **{lim['rows']} body rows**" in body and f"**{lim['columns']} columns**" in body
    assert "Draft, never send" in body


def test_the_skill_names_only_fields_the_renderer_reads():
    """The fields the skill lists for "table" are the ones render._table and a_table_focus read."""
    src = (Path(__file__).resolve().parents[1] / "engines" / "forge" / "render.py").read_text(encoding="utf-8")
    body = SKILL.read_text(encoding="utf-8")
    listed = re.search(r"Fields the renderer reads on `table`: (.*?)\. On the slide", body, re.S).group(1)
    for field in re.findall(r"`([a-z_]+)`", listed):
        assert f'"{field}"' in src, field


def test_the_skill_example_draws_as_a_table_and_passes_every_table_check(tmp_path):
    from engines.forge.render import normalize, schema_errors
    ex = _example()
    assert schema_errors(normalize(ex)) == []
    assert not [m for m in WR.precheck(ex) if m.startswith(("[P38]", "[P39]", "[P40]"))]
    out = tmp_path / "ex.pptx"
    res = _validate(out, _render([ex], out))
    assert {r: res["rules"][r] for r in TC.RULES} == dict.fromkeys(TC.RULES, "pass"), _table_fails(res)
    assert res["rules"]["P24"] == "pass"
    tb = next(sh for sh in Presentation(str(out)).slides[0].shapes if getattr(sh, "has_table", False)
              and sh.has_table).table
    assert [c.text for c in tb.rows[0].cells] == ["Region", "2024 ($m)", "2025 ($m)", "Growth (%)"]
    for r in range(len(tb.rows)):                          # labels left, figures and their headings right
        assert tb.cell(r, 0).text_frame.paragraphs[0].alignment in (None, PP_ALIGN.LEFT)
        assert all(tb.cell(r, c).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT for c in (1, 2, 3))


# ------------------------------------------------------------------------------------------------ wiring
def test_only_a_slide_that_holds_a_table_gets_the_table_rules():
    rules = TS.text()
    assert TS.block({"archetype": "table_focus"}) == "\n" + rules
    assert TS.block({"archetype": "bar_takeaway", "_viz": {"form": "table_panel"}}) == "\n" + rules
    assert TS.block({"archetype": "grid", "grid": {"layout": "halves", "parts": ["chart", "table"]}})
    assert TS.block({"archetype": "grid", "parts": [{"type": "table", "table": {"columns": [], "rows": []}}]})
    assert TS.block({"archetype": "bar_takeaway", "chart": {"kind": "bar"}}) == ""
    assert TS.block({"archetype": "grid", "grid": {"layout": "halves", "parts": ["chart", "stats"]}}) == ""
    assert TS.block({"archetype": "argument_only"}, failures=["[P38] the table: ..."]) == "\n" + rules
    assert TS.block({"archetype": "argument_only"}, failures=["[P14] the chart"]) == ""
    assert TS.block() == ""


# a storyline of one table slide and one chart slide, and a writer that answers each as the skill says
_GOOD = _example()


class _Writer:
    """The deck's model calls: the storyline plans a table slide (1.1) and a chart slide (1.2); the slide writer
    answers with `table` for the table slide. Records every call's kind, node and system prompt."""

    def __init__(self, table=None, tidy=None):
        self.table, self.tidy = table or _GOOD, tidy
        self.calls: list[dict] = []
        self.lock = threading.Lock()

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[1]["content"]
        kind = ("story" if "engagement manager" in sys_ else "fix" if "Fix this one consulting slide" in sys_
                else "tidy" if sys_.startswith(WR.RETRY) else "slide" if "ONE consulting slide" in sys_ else "other")
        x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0]) if kind == "slide" else {}
        with self.lock:
            self.calls.append({"kind": kind, "node": str(x.get("node", "")), "arch": x.get("archetype"),
                               "system": sys_, "user": user})
        if kind == "story":
            out = {"slides": [{"node": "0", "title": "Northwind growth plan", "archetype": "cover"},
                              {"node": "1.1", "section": "Where we stand", "archetype": "table_focus",
                               "title": "North grew 18% in 2025, more than twice the rate of the other regions",
                               "evidence": []},
                              {"node": "1.2", "section": "Where we stand", "archetype": "bar_takeaway",
                               "title": "North carries most of the 2025 revenue", "evidence": []}]}
        elif kind == "slide" and x.get("archetype") == "cover":
            out = dict(x, subtitle="Board discussion", date="December 2026")
        elif kind == "slide" and x.get("node") == "1.1":
            out = dict(copy.deepcopy(self.table), node="1.1", section=x.get("section"))
        elif kind == "slide":
            out = dict(x, subtitle="Revenue by region, $m, 2025",
                       chart={"kind": "bar", "categories": ["North", "South", "East"],
                              "series": [{"name": "Revenue", "values": [495.6, 406.6, 318.0]}], "unit": "$m"},
                       takeaway={"text": "North carries the growth"}, bullets=[{"text": "North grew 18%"}],
                       source={"text": "Company annual report 2025"})
        elif kind == "tidy" and self.tidy is not None:
            out = dict(copy.deepcopy(self.tidy), node="1.1")
        elif kind in ("fix", "tidy"):
            out = json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
        else:
            out = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(out)}}]}

    def of(self, kind, node=None) -> list[dict]:
        return [c for c in self.calls if c["kind"] == kind and (node is None or c["node"] == node)]


BRIEF = ("Northwind revenue in 2025 was $495.6m in the North (2024: $420.0m), $406.6m in the South (2024: $380.0m) "
         "and $318.0m in the East (2024: $300.0m): $1,220.2m in all, up from $1,100.0m.")


@pytest.fixture()
def build(monkeypatch):
    import engines.forge.build as B
    from engines.forge import common, validate_pptx
    from engines.forge import timeline as TLN

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0", "MH_TODAY": "2026-12-11"}.items():
        monkeypatch.setenv(k, v)
    for k in ("MH_RESUME", "FORGE_START_FROM", "MH_DECK_MODE", "MH_DECK_PRECHECK"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(B, "_wait", lambda s: None)
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")

    def run(client, out, brief=BRIEF):
        B.build(brief, str(out), 3, client=client, task_id="t")
        return json.loads((out / "qa.json").read_text())
    return run


def _deck_tables(path) -> list[list[list[str]]]:
    return [[[c.text for c in r.cells] for r in sh.table.rows] for sl in Presentation(str(path)).slides
            for sh in sl.shapes if getattr(sh, "has_table", False) and sh.has_table]


def test_a_build_gives_the_table_rules_to_the_table_slide_only_and_its_table_passes(build, tmp_path):
    w = _Writer()
    qa = build(w, tmp_path)
    table, chart = w.of("slide", "1.1"), w.of("slide", "1.2")
    assert table and chart and table[0]["arch"] == "table_focus"
    assert TABLE_RULES in table[0]["system"]
    assert TABLE_RULES not in chart[0]["system"] and all(TABLE_RULES not in c["system"] for c in w.of("slide", "0"))
    assert len(table[0]["system"]) - len(chart[0]["system"]) >= len(TS.text())   # the rules, and only on that slide
    assert {r: qa["rules"][r] for r in TC.RULES} == dict.fromkeys(TC.RULES, "pass"), \
        [f for f in qa["failures"] if f["rule"] in TC.RULES]
    tabs = _deck_tables(tmp_path / "deck.pptx")
    assert ["Total", "1,100.0", "1,220.2", "10.9%"] in tabs[0], tabs


def test_a_wrong_total_is_caught_before_the_draw_and_the_one_retry_fixes_it(build, tmp_path):
    wrong = copy.deepcopy(_GOOD)
    wrong["table"]["rows"][3][2] = "1,230.2"               # 495.6 + 406.6 + 318.0 is 1,220.2
    w = _Writer(table=wrong, tidy=_GOOD)
    qa = build(w, tmp_path)
    tidy = w.of("tidy")
    assert len(tidy) == 1, [c["kind"] for c in w.calls]
    assert TABLE_RULES in tidy[0]["system"]
    assert ("[P38] the table: the total row 'Total' shows 1,230.2 under '2025 ($m)', but the rows it totals "
            "('North', 'South', 'East') sum to 1,220.2") in tidy[0]["user"]
    assert qa["rules"]["P38"] == "pass", [f for f in qa["failures"] if f["rule"] == "P38"]
    assert ["Total", "1,100.0", "1,220.2", "10.9%"] in _deck_tables(tmp_path / "deck.pptx")[0]


def test_a_build_that_breaks_the_table_rules_fails_each_with_the_slide_table_row_and_column(build, tmp_path,
                                                                                           monkeypatch):
    monkeypatch.setenv("MH_DECK_PRECHECK", "0")            # what the checker says of the table as written
    bad = copy.deepcopy(_GOOD)
    bad["table"]["columns"] = ["Region", "2024 ($m)", "2025 ($m)", "Growth (%)", "Stores", "Staff", "Sites",
                               "Brands", "Outlets"]
    bad["table"]["rows"] = [["North", "420.0", "495.6", "18.0%", "12", "340", "3", "2", "5"],
                            ["South", "0.38bn", "406.6", "7.0%", "10", "300", "3", "2", "4"],
                            ["East", "300.0", "318", "6.0%", "8", "210", "2", "1", "3"],
                            ["Total", "1,100.0", "1,230.2", "10.9%", "30", "850", "8", "5", "12"]]
    w = _Writer(table=bad)
    # the source itself states the total the table copies, so grounding keeps the row and the sum is what fails
    qa = build(w, tmp_path, BRIEF + " The group reported $1,230.2m of revenue for 2025.")
    fails = {(f["rule"], f["check"]): f["message"] for f in qa["failures"] if f["rule"] in TC.RULES
             and f["status"] == "fail"}
    n = next(f["slide"] for f in qa["failures"] if f["rule"] == "P38" and f["status"] == "fail")
    where = f"Slide {n}, table 'Table': "
    assert fails[("P38", "total_mismatch")].startswith(
        where + "the total row 'Total' shows 1,230.2 under '2025 ($m)', but the rows it totals ('North', 'South', "
        "'East') sum to 1,220.2."), fails
    assert fails[("P39", "mixed_units")].startswith(
        where + "the column '2024 ($m)' mixes units (plain numbers in rows 'North', 'East', 'Total'; numbers in bn "
        "in rows 'South')"), fails
    assert fails[("P39", "mixed_decimals")].startswith(
        where + "the column '2025 ($m)' shows figures to different decimals (0 decimals in rows 'East'; 1 decimal "
        "in rows 'North', 'South', 'Total')"), fails
    assert fails[("P40", "table_columns")].startswith(
        where + "9 columns; a slide this size holds at most 8 (the column 'Outlets' is past it)"), fails
    for r in ("P38", "P39", "P40"):
        assert qa["rules"][r] == "fail"
    assert qa["rules"]["P41"] == "pass"                    # the engine right-aligns every figure it draws


# ------------------------------------------------------------------------------------------------ P38 totals
def test_p38_fails_a_total_that_is_not_the_sum_of_its_rows(tmp_path):
    s = _example()
    s["table"]["rows"][3][1] = "1,110.0"
    out = tmp_path / "t.pptx"
    res = _validate(out, _render([s], out))
    assert res["rules"]["P38"] == "fail"
    assert _msgs(res, "P38") == [
        "Slide 1, table 'Table': the total row 'Total' shows 1,110.0 under '2024 ($m)', but the rows it totals "
        "('North', 'South', 'East') sum to 1,100.0. Correct the total or the rows so the total is their sum within "
        "the rounding shown, or label a row that is not their sum something other than 'Total'."]
    assert any(f["fix_scope"] == "content" and f["slide"] == 1 for f in res["failures"] if f["rule"] == "P38")


def test_p38_reads_subtotals_less_rows_shares_and_leaves_rates_and_averages_alone():
    g = TC.Grid(["Line", "2025 ($m)", "Share", "Margin (%)"],
                [["Product A", "60.0", "50.0%", "20.0%"], ["Product B", "40.0", "33.3%", "10.0%"],
                 ["Subtotal", "100.0", "83.3%", "16.0%"], ["Services", "20.0", "16.7%", "30.0%"],
                 ["Less: discounts", "10.0", "", ""], ["Total", "110.0", "100.0%", "18.3%"],
                 ["Peer average", "95.0", "", "12.0%"]])
    assert TC.totals(g) == []
    bad = TC.Grid(["Line", "2025 ($m)"], [["A", "60.0"], ["B", "40.0"], ["Subtotal", "90.0"], ["C", "20.0"],
                                         ["Total", "120.0"]])
    got = TC.totals(bad)
    assert [m for _, m in got][0].startswith("the subtotal row 'Subtotal' shows 90.0 under '2025 ($m)', but the rows "
                                             "it totals ('A', 'B') sum to 100.0"), got
    assert [m for _, m in got][1].startswith("the total row 'Total' shows 120.0 under '2025 ($m)', but the rows it "
                                             "totals ('Subtotal', 'C') sum to 110.0"), got   # the subtotal as given
    summary = TC.Grid(["Line", "2025 ($m)"], [["Cash", "10.0"], ["Receivables", "20.0"], ["Total assets", "95.0"]])
    assert TC.totals(summary) == []                        # "Total assets" is a line, not this table's total
    rounded = TC.Grid(["Region", "Revenue ($m)"], [["A", "33.3"], ["B", "33.3"], ["C", "33.3"], ["Total", "100.0"]])
    assert TC.totals(rounded) == []                        # within the rounding shown


def test_p38_leaves_a_figure_of_the_whole_alone_beside_a_column_that_adds_up():
    """The company has 7 layers, not 26: its managers add up, its layers are a maximum (brief item D2)."""
    rows = [["Claims", "7", "214"], ["Distribution", "7", "176"], ["Underwriting", "6", "128"], ["Corporate", "6", "94"]]
    s = {"archetype": "table_focus", "title": "t", "table": {"columns": ["Unit", "Layers", "Managers"], "total_row": True}}
    found = lambda last: [m for _w, g, _p in TC.slide_grids(dict(s, table=dict(s["table"], rows=rows + [last])))  # noqa: E731
                          for m in TC.totals(g)]
    assert found(["Total", "7", "612"]) == []
    assert len(found(["Total", "7", "640"])) == 1          # the managers are wrong, the layers are right as they are
    assert len(found(["Total", "31", "612"])) == 1         # more than any row, and not the sum


@pytest.mark.parametrize("columns,rows,wrong", [
    (["Cost line", "Budget ($m)", "Actual ($m)", "Variance ($m)"],
     [["Raw materials", "466", "486", "+20"], ["Packaging", "92", "87", "-5"], ["Labour", "174", "171", "-3"],
      ["Total", "732", "744", "+15"]], "Variance"),
    (["Region", "Revenue ($m)", "Staff"],
     [["West", "120", "300"], ["East", "40", "120"], ["North", "35", "80"], ["Total", "95", "500"]], "Revenue"),
    (["Region", "Revenue", "Staff"],
     [["West", "$120m", "300"], ["East", "$40m", "120"], ["North", "$35m", "80"], ["Total", "$95m", "500"]], "Revenue"),
    (["Site", "Level 1", "Level 2"],                       # staff at each level: a count, which adds
     [["Leeds", "40", "12"], ["York", "31", "9"], ["Hull", "22", "7"], ["Total", "39", "28"]], "Level 1"),
])
def test_p38_catches_a_wrong_total_that_is_no_larger_than_its_rows(columns, rows, wrong):
    """Another column of the row adding up says nothing about this one (brief item D2)."""
    s = {"archetype": "table_focus", "title": "t", "table": {"columns": columns, "total_row": True, "rows": rows}}
    found = [m for _w, g, _p in TC.slide_grids(s) for m in TC.totals(g)]
    assert len(found) == 1 and f"under '{wrong}" in found[0][1]


def test_p38_adds_the_rows_carried_from_the_slide_before_when_a_long_table_continues(tmp_path):
    rows = [[f"Store {i + 1:02d}", f"{10 + i}.0", f"{5 + i % 3}.0%"] for i in range(20)] + \
        [["Total", "390.0", "5.9%"]]
    s = {"archetype": "table_focus", "title": "Twenty stores carry the network's revenue of $390m in 2025",
         "subtitle": "Revenue by store, 2025",
         "table": {"columns": ["Store", "Revenue 2025 ($m)", "Margin (%)"], "rows": rows, "total_row": True},
         "takeaway": {"text": "Store 20 is the largest"}, "source": {"text": "Company accounts"}}
    out = tmp_path / "long.pptx"
    res = _validate(out, _render([s], out, density="read"))
    tabs = _deck_tables(out)
    assert len(tabs) == 2 and tabs[1][-1][0] == "Total" and all(len(t) - 1 <= 15 for t in tabs)
    assert res["rules"]["P38"] == "pass" and res["rules"]["P40"] == "pass", _table_fails(res)
    s["table"]["rows"][-1][1] = "400.0"
    out2 = tmp_path / "long2.pptx"
    msg = _msgs(_validate(out2, _render([s], out2, density="read")), "P38")
    assert msg and msg[0].startswith("Slide 2, table 'Table': the total row 'Total' shows 400.0 under 'Revenue 2025 "
                                     "($m)'") and f"rows carried from slide 1) sum to 390.0" in msg[0], msg


def test_density_never_cuts_rows_out_from_under_a_total(tmp_path):
    rows = [[f"Store {i + 1:02d}", f"{10 + i}.0"] for i in range(14)] + [["Total", "231.0"]]
    s = {"archetype": "table_focus", "title": "Fourteen stores make $231m of revenue in 2025",
         "table": {"columns": ["Store", "Revenue 2025 ($m)"], "rows": rows, "total_row": True},
         "takeaway": {"text": "Store 14 is the largest"}, "source": {"text": "Company accounts"}}
    out = tmp_path / "d.pptx"
    res = _validate(out, _render([s], out, density="present"))   # present shows 6 rows of a table with no total
    body = [r for t in _deck_tables(out) for r in t[1:]]
    assert [r[0] for r in body] == [f"Store {i + 1:02d}" for i in range(14)] + ["Total"]
    assert res["rules"]["P38"] == "pass", _msgs(res, "P38")


# ------------------------------------------------------------------------------------------------ P39 formats
def test_p39_fails_mixed_units_and_decimals_in_a_column(tmp_path):
    s = _example()
    s["table"]["rows"][1][1] = "0.38bn"
    s["table"]["rows"][2][3] = "6%"
    out = tmp_path / "t.pptx"
    res = _validate(out, _render([s], out))
    got = _msgs(res, "P39")
    assert ("Slide 1, table 'Table': the column '2024 ($m)' mixes units (plain numbers in rows 'North', 'East', "
            "'Total'; numbers in bn in rows 'South'). Give every figure in it one currency, scale and unit, and put "
            "the unit in the heading (\"Revenue ($m)\").") in got, got
    assert ("Slide 1, table 'Table': the column 'Growth (%)' shows figures to different decimals (0 decimals in "
            "rows 'East'; 1 decimal in rows 'North', 'South', 'Total'). Show every figure in it to 1 decimal "
            "(12.0%, not 12%, beside 8.5%).") in got, got


def test_p39_reads_a_period_table_by_row_and_a_key_figures_table_by_row():
    periods = TC.Grid(["$m", "2023A", "2024A", "2025E"],
                      [["Revenue", "100.0", "110.5", "121.6"], ["EBITDA margin", "20%", "21%", "22%"],
                       ["Net debt", "(4.2)", "(3.1)", "(2.0)"]])
    assert TC.formats(periods) == []                       # each row is one measure over time
    mixed = TC.Grid(["$m", "2023A", "2024A", "2025E"], [["Revenue", "100.0", "110.5", "122"]])
    assert [m for _, m in TC.formats(mixed)] == [
        "the row 'Revenue' shows figures to different decimals (0 decimals in columns '2025E'; 1 decimal in "
        "columns '2023A', '2024A'). Show every figure in it to 1 decimal (12.0%, not 12%, beside 8.5%)"]
    terms = TC.Grid(["Term", "Value"], [["Price", "$12.40"], ["Premium", "32%"], ["Multiple", "11.2x"]])
    assert TC.formats(terms) == []
    neg = TC.Grid(["Line", "2025 ($m)"], [["Revenue", "120.0"], ["Costs", "(80.0)"], ["Tax", "-10.0"]])
    assert [c for c, _ in TC.formats(neg)] == ["mixed_negatives"]


def test_the_writer_precheck_pads_decimals_in_code_and_states_the_rest_for_the_retry():
    s = _example()
    s["table"]["rows"][2][3] = "6%"
    fixed = WR.autofix(s)
    assert s["table"]["rows"][2][3] == "6.0%" and fixed == ["table decimals: East / Growth (%): 6% -> 6.0%"]
    s["table"]["rows"][1][1] = "0.38bn"
    found = WR.precheck(s)
    assert any(m.startswith("[P39] the table: the column '2024 ($m)' mixes units") for m in found), found
    assert WR.hard(found), found                           # a table problem triggers the writer's one retry


# ------------------------------------------------------------------------------------------------ P40 size
def test_p40_fails_a_table_with_more_columns_than_the_slide_holds(tmp_path):
    cols = ["Region"] + [f"{y} ($m)" for y in range(2017, 2026)]
    rows = [[r] + [f"{100 + i * j}.0" for j in range(9)] for i, r in enumerate(["North", "South", "East"])]
    s = {"archetype": "table_focus", "title": "North leads revenue in every year from 2017 to 2025",
         "table": {"columns": cols, "rows": rows}, "takeaway": {"text": "North leads"},
         "source": {"text": "Company accounts"}}
    out = tmp_path / "w.pptx"
    res = _validate(out, _render([s], out))
    assert _msgs(res, "P40") == [
        "Slide 1, table 'Table': 10 columns; a slide this size holds at most 8 (the columns '2024 ($m)', "
        "'2025 ($m)' are past it). Drop or merge columns, or move the detail to an appendix table."]
    assert any(m.startswith("[P40] the table: 10 columns") for m in WR.precheck(s))


def test_p40_fails_a_hand_made_table_with_more_rows_than_the_slide_holds(tmp_path):
    rows = [["Store", "Revenue ($m)"]] + [[f"Store {i}", f"{i}.0"] for i in range(1, 19)]
    out = _hand_table(tmp_path / "h.pptx", rows, PP_ALIGN.RIGHT)
    assert _msgs(_validate(out), "P40") == [
        "Slide 1, table 'Table 1': 18 body rows; a slide holds at most 15 (rows 'Store 16' to 'Store 18' are past "
        "it). Keep the rows that carry the message and group the rest as one 'Other' row, or split the table across "
        "two slides."]


def test_a_grid_table_part_never_draws_more_rows_than_the_limit(tmp_path):
    rows = [[f"Item {i + 1:02d}", f"{i + 1}.0"] for i in range(20)]
    s = {"archetype": "grid", "title": "Twenty items make up the cost base", "layout": "halves",
         "parts": [{"type": "table", "heading": "Cost by item", "table": {"columns": ["Item", "Cost ($m)"],
                                                                         "rows": rows, "size": 9}},
                   {"type": "text", "lead": "The first five items are half the cost", "bullets": ["Item 20 leads"]}],
         "source": {"text": "Company accounts"}}
    out = tmp_path / "g.pptx"
    res = _validate(out, _render([s], out, density="read"))
    assert all(len(t) - 1 <= TC.limits()["rows"] for t in _deck_tables(out))
    assert res["rules"]["P40"] == "pass", _msgs(res, "P40")
    assert any(m.startswith("[P40] the table of part 1: 20 body rows") for m in WR.precheck(s))


# ------------------------------------------------------------------------------------------------ P41 alignment
def test_p41_fails_figures_left_aligned_in_a_hand_made_table(tmp_path):
    rows = [["Region", "Revenue ($m)"], ["North", "420.0"], ["South", "380.0"], ["East", "300.0"]]
    out = _hand_table(tmp_path / "l.pptx", rows)
    res = _validate(out)
    assert res["rules"]["P41"] == "fail"
    assert _msgs(res, "P41") == [
        "Slide 1, table 'Table 1': figures are left-aligned in the column 'Revenue ($m)' (rows 'North', 'South', "
        "'East'). Right-align every figure in a column of numbers so the digits line up."]
    right = _hand_table(tmp_path / "r.pptx", rows, PP_ALIGN.RIGHT)
    assert _validate(right)["rules"]["P41"] == "pass"


def test_add_table_right_aligns_figures_and_names_the_table_problems(tmp_path, monkeypatch):
    from engines.forge import edits as E
    from meshpool_harness.agent import office_mcp_server as O
    rows = [["Region", "Revenue ($m)", "Note"], ["North", "420.0", "Leads"], ["South", "380.0", "Steady"],
            ["Total", "790.0", "All regions"]]
    got = E.add_table(str(_blank_deck(tmp_path / "a.pptx")), 1, rows, 0.6, 1.4, 12, 3)
    assert got["problems"] == ["the total row 'Total' shows 790.0 under 'Revenue ($m)', but the rows it totals "
                               "('North', 'South') sum to 800.0. Correct the total or the rows so the total is their "
                               "sum within the rounding shown, or label a row that is not their sum something other "
                               "than 'Total'"]
    res = _validate(tmp_path / "a.pptx")
    assert res["rules"]["P41"] == "pass" and res["rules"]["P38"] == "fail"
    tb = next(sh for sh in Presentation(str(tmp_path / "a.pptx")).slides[0].shapes if sh.has_table).table
    assert tb.cell(1, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT
    assert tb.cell(1, 2).text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    _blank_deck(tmp_path / "d.pptx")
    out, failed = O.add_table("d.pptx", 1, rows)
    assert not failed and "Table problems check_deck will fail: the total row 'Total' shows 790.0" in out, out


def test_the_code_mode_kit_right_aligns_figure_columns(tmp_path):
    from engines.forge import kit as K
    prs = Presentation(str(_blank_deck(tmp_path / "k.pptx")))
    K.table(prs.slides[0], 0.6, 1.4, 8, [3, 2], [["Region", "Revenue ($m)"], ["North", "420.0"],
                                                 ["South", "380.0"], ["East", "300.0"]])
    prs.save(str(tmp_path / "k.pptx"))
    assert _validate(tmp_path / "k.pptx")["rules"]["P41"] == "pass"


# ------------------------------------------------------------------------------------------------ the rest of the deck
def test_a_check_that_cannot_run_is_reported_not_passed(tmp_path, monkeypatch):
    out = tmp_path / "ex.pptx"
    prov = _render([_example()], out)

    def broken(*a, **k):
        raise RuntimeError("no table reader")
    monkeypatch.setattr(TC, "deck_failures", broken)
    res = _validate(out, prov)
    assert {r: res["rules"][r] for r in TC.RULES} == dict.fromkeys(TC.RULES, "not_run")


def test_the_table_rules_have_plain_names_everywhere_a_failure_is_shown():
    from engines.forge import critics
    from engines.forge.engine import plain_rules
    assert "table totals add up" in plain_rules(["P38"]).lower()
    assert "[P38]" in critics.CONTENT_BLOCKERS


def test_office_find_routes_a_table_request_to_the_skill():
    from engines.office_kits import route as RT
    got = RT.find("add a table with totals to a slide")
    assert got and got[0]["skill"] == "deck-tables", got


def test_grounding_that_takes_out_a_total_row_takes_its_total_mark_too():
    """trace.scrub drops a row stating a figure nothing traces; a total row that goes must not leave "total_row" on
    the table, or the row above it would be read (and checked) as the total."""
    from engines.forge.trace import scrub
    s = _example()
    s["table"]["rows"][3][2] = "1,230.2"
    s["table"]["highlight_rows"] = [2]
    slides = [s]
    assert scrub(slides, 1, ["1,230.2"])
    t = slides[0]["table"]
    assert [r[0] for r in t["rows"]] == ["North", "South", "East"] and t["total_row"] is False
    assert t["highlight_rows"] == [2]
    s2 = _example()
    s2["table"]["highlight_rows"] = [2]
    assert scrub([s2], 1, ["406.6"])                      # South goes: East is now row 1
    assert s2["table"]["highlight_rows"] == [1] and s2["table"]["total_row"] is True


# ---- a total has no owner --------------------------------------------------------------------------------------------
_ASKS = [["Step", "Days", "What we ask", "Owner"], ["Desk", "-5", "Two more desks", "Ward A"], ["Lab", "-8", "Night shift", "Lab lead"],
         ["Nurse", "-7", "Call list", "Matron"]]


_QUOTE = [["Item", "Pieces", "Price", "Sum"], ["Towel", "10", "€4", "€40"], ["Sheet", "5", "€8", "€40"], ["Rug", "1", "€30", "€30"]]


@pytest.mark.parametrize("rows, named", [
    (_ASKS + [["Total", "-20", "", ""]], "'Owner' has empty cells in row 4"),
    ([["البند", "المبلغ", "المسؤول"], ["إيجار", "٥٠٠", "ليلى"], ["كهرباء", "٢٠٠", "عمر"], ["الإجمالي", "٧٠٠", ""]], "'المسؤول'"),
    (_QUOTE + [["Net", "", "", "€110"], ["VAT 19%", "", "", "€20.90"], ["Total", "", "", "€130.90"]], "'Pieces' has empty cells in rows 4, 5, 6"),
    (_QUOTE + [["Total incl. VAT", "", "", "€130.90"]], "'Price' has empty cells in row 4"),
    ([["Region", "Sales", "Lead"], ["Total", "90", ""], ["North", "50", "Ana"], ["South", "40", "Ben"]], "'Lead' has empty cells in row 1"),
    (_ASKS[:2] + [["Lab", "", "Night shift", "Lab lead"]] + _ASKS[3:], "'Days' has empty cells in row 2"),      # a hole, perhaps
    ([["Site", "Budget", "Owner"], ["Cairo", "50", "Ana"], ["Giza", "40", "Ben"], ["Luxor", "30", ""]], "'Owner' has empty cells in row 3"),
])
def test_empty_cells_of_a_table_are_a_question_and_never_sent_back(tmp_path, rows, named):
    from engines.forge import visual_check as V
    from engines.forge.findings import report
    out = []
    V._p24(1, Presentation(str(_hand_table(tmp_path / "t.pptx", rows))).slides[0], out)
    said = [f for f in out if "table column" in f["message"]]
    assert len(said) == 1 and named in said[0]["message"] and said[0]["message"].endswith("Is that on purpose?") and "Fill it" not in said[0]["message"]
    assert said[0]["severity"] == "info"
    told = report({"rules": {"P24": "warn"}, "failures": said}, said)
    assert told.startswith("Nothing to put right.\nQuestions, no faults") and told.count("Is that on purpose?") == 1 and named in told


@pytest.mark.parametrize("any_maker", [True, False])
def test_the_question_about_an_empty_cell_reaches_the_writer_once_apart_from_the_faults(tmp_path, any_maker):
    """The last row lacks its owner. Main called it a fault; then it was told to nobody, in a deck a script drew not even found."""
    from engines.forge import tools as T
    from engines.forge import validate_pptx as V
    from engines.forge.findings import ASKS, counts
    from meshpool_harness import office_finish as OF
    p = str(_hand_table(tmp_path / "t.pptx", _ASKS[:3] + [["Nurse", "-7", "Call list", ""]]))
    res = V.validate(p, render=False, any_maker=any_maker)
    text = V.report_text(res)
    faults, _, questions = text.partition(ASKS)
    assert text.count("'Owner'") == 1 and "'Owner' has empty cells in row 3. Is that on purpose?" in questions and counts(text)["failed"] == 0
    assert res["rules"]["P24"] == "warn"
    out = {"fails": [], "unchecked": []}
    OF._forge(res, out)
    assert not [x for x in out["fails"] if x.get("check") == "empty_cell"]                    # nothing goes back for it at the end of the turn
    if any_maker:
        said, _bad = T.check_deck(p, render=False)
        assert said.startswith("Nothing to put right.\n" + ASKS) and said.count("'Owner'") == 1 and "to repair the file" not in said
