"""The edit helpers (engines/forge/edits.py and the office tools on top of them): what an agent changing a deck or a
workbook itself uses, measured and coloured the way the checks measure and colour, so a hand edit passes them."""

import shutil
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.forge import edits as E  # noqa: E402
from engines.forge.common import font_file, load_rules, wrap_lines  # noqa: E402


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


def _deck(path: Path, layout: int = 6):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[layout])
    if layout == 5:
        s.shapes.title.text = "Revenue doubled in 2024"
    prs.save(path)
    return path


# ---------------------------------------------------------------- text fit
def test_fit_text_is_the_largest_half_point_size_that_fits_by_the_rules_measure():
    tf = load_rules()["pptx"]["text_fit"]
    text = "Revenue grew 12% to $4.2m on the back of strong enterprise demand"
    r = E.fit_text(text, 4.0, 1.0)
    assert r["fits"] and r["size_pt"] >= tf["min_body_pt"]
    path = font_file("Calibri")[0]

    def height(pt):
        return wrap_lines(text, 4.0, pt, path, tf["wrap_safety"]) * pt * tf["line_height"] / 72
    assert height(r["size_pt"]) <= 1.0 < height(r["size_pt"] + 0.5)


def test_fit_text_never_goes_below_the_floor():
    tf = load_rules()["pptx"]["text_fit"]
    r = E.fit_text("word " * 400, 2.0, 0.5)
    assert not r["fits"] and r["size_pt"] == tf["min_body_pt"]
    assert E.fit_text("word " * 400, 2.0, 0.5, title=True)["size_pt"] == tf["min_title_pt"]


# ---------------------------------------------------------------- grid
def test_place_on_grid_lands_on_the_edges_the_check_accepts():
    g = E.grid()
    L = load_rules()["pptx"]["layout"]
    assert g["columns"] == L["grid_columns"] and g["left"] == L["margin_in"]
    for col, span in ((1, 24), (1, 12), (13, 12), (5, 7)):
        r = E.place_on_grid(col, span, g=g)
        for x in (r["left_in"], r["left_in"] + r["width_in"]):
            assert abs(E.snap(x, g) - x) <= L["snap_tolerance_in"], (col, span, x)
    full = E.place_on_grid(1, 24, g=g)
    assert abs(full["left_in"] + full["width_in"] - g["right"]) < 0.01
    with pytest.raises(ValueError):
        E.place_on_grid(20, 6, g=g)


def test_the_grid_follows_the_deck_size(tmp_path):
    from pptx import Presentation
    p = tmp_path / "four-three.pptx"
    Presentation().save(p)                                  # python-pptx's default: 10 in wide
    g = E.grid(str(p))
    assert g["slide_w_in"] == 10 and g["right"] <= 10


# ---------------------------------------------------------------- native chart and table
def test_chart_and_table_are_native_and_pass_the_deck_checks_they_touch(tmp_path):
    from pptx import Presentation
    from engines.forge import validate_pptx as V
    p = _deck(tmp_path / "a.pptx", layout=5)
    g = E.grid(str(p))
    a, b = E.place_on_grid(1, 12, g=g), E.place_on_grid(13, 12, g=g)
    E.add_chart(str(p), 1, "column", ["2023", "2024"], {"Revenue": [2.1, 4.2]}, a["left_in"], 1.75, a["width_in"], 4,
                number_format="$#,##0.0")
    t = E.add_table(str(p), 1, [["Metric", "2024"], ["Revenue", "$4.2m"], ["Margin", "18%"]], b["left_in"], 1.75,
                    b["width_in"], 4)
    assert t["fits"] and t["height_in"] < 4
    shapes = Presentation(p).slides[0].shapes
    chart = next(s for s in shapes if s.has_chart)
    assert list(chart.chart.plots[0].categories) == ["2023", "2024"]
    assert chart._element.nvGraphicFramePr.cNvPr.get("descr")              # alt text (P18)
    assert all(int(e.get("val")) > 0 for e in chart.chart._chartSpace.iter(
        "{http://schemas.openxmlformats.org/drawingml/2006/chart}axId"))  # positive axis ids
    assert next(s for s in shapes if s.has_table).table.cell(2, 1).text == "18%"
    fails = V.validate(str(p), render=False)["failures"]
    mine = [f for f in fails if f.get("status") == "fail" and ("Chart" in f["message"] or "Table" in f["message"])]
    assert not mine, mine
    assert not [f for f in fails if f.get("check") in ("alt_text", "stretched_rows", "grid", "off_grid")
                and f.get("status") == "fail"]


def test_a_table_too_long_for_its_box_says_so_at_the_dense_floor(tmp_path):
    p = _deck(tmp_path / "a.pptx")
    rows = [["Item", "Note"]] + [[f"Line {i}", "a longer note that wraps over more than one line " * 2] for i in range(30)]
    r = E.add_table(str(p), 1, rows, 0.5, 1.0, 6, 2)
    assert not r["fits"] and r["size_pt"] == load_rules()["pptx"]["text_fit"]["min_dense_pt"]


def test_bad_chart_input_is_refused_in_words(tmp_path):
    p = _deck(tmp_path / "a.pptx")
    with pytest.raises(ValueError, match="categories"):
        E.add_chart(str(p), 1, "column", ["a", "b"], {"S": [1]}, 0.5, 1, 6, 4)
    with pytest.raises(ValueError, match="no slide 3"):
        E.add_chart(str(p), 3, "column", ["a"], {"S": [1]}, 0.5, 1, 6, 4)
    with pytest.raises(ValueError, match="unknown chart kind"):
        E.add_chart(str(p), 1, "radar3d", ["a"], {"S": [1]}, 0.5, 1, 6, 4)


# ---------------------------------------------------------------- workbook cells
def test_write_cells_uses_the_model_colours_and_keeps_formulas(tmp_path):
    from openpyxl import load_workbook
    from engines.forge import validate_xlsx as VX
    x = tmp_path / "m.xlsx"
    E.write_cells(str(x), "Model", [{"ref": "A2", "value": "Revenue"}, {"ref": "B2", "value": 100, "format": "usd"},
                                    {"ref": "B3", "value": "=B2*1.1", "format": "usd"}])
    r = E.write_cells(str(x), "Summary", [{"ref": "B2", "value": "=Model!B3", "format": "usd"}])
    assert r == {"sheet": "Summary", "written": 1, "input": 0, "formula": 0, "link": 1, "label": 0}
    wb = load_workbook(x)
    m, s = wb["Model"], wb["Summary"]
    X = load_rules()["xlsx"]["formatting"]
    assert m["B2"].font.color.rgb in X["input_font_colors"] and m["B2"].fill.fgColor.rgb.endswith("FFF7D6")
    assert m["B3"].value == "=B2*1.1" and m["B3"].font.color.rgb.endswith("000000")
    assert s["B2"].font.color.rgb.endswith(("008000", "007A33"))
    assert m["B2"].number_format.startswith("$#,##0")
    fails = [f for f in VX.validate(str(x))["failures"]
             if f.get("status") == "fail" and f.get("rule") == "X10"]
    assert not fails, fails


def test_write_cells_refuses_a_typed_result_for_a_formula_and_an_unknown_format(tmp_path):
    x = tmp_path / "m.xlsx"
    with pytest.raises(ValueError, match="formula"):
        E.write_cells(str(x), "S", [{"ref": "B2", "value": 110, "role": "formula"}])
    with pytest.raises(ValueError, match="number format"):
        E.write_cells(str(x), "S", [{"ref": "B2", "value": 1, "format": "num3"}])
    with pytest.raises(ValueError, match="cell reference"):
        E.write_cells(str(x), "S", [{"ref": "row 2", "value": 1}])


def _no_libreoffice(monkeypatch):
    """office_runtime as on a computer without LibreOffice: Unavailable carries the install advice."""
    from engines.sheets import qa as Q
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(OR, "unavailable_reason", lambda: "LibreOffice is not installed")
    monkeypatch.setattr(OR, "missing_reason", lambda: "install it from https://www.libreoffice.org/download/")

    def none(*a, **k):
        raise OR.Unavailable()
    monkeypatch.setattr(Q, "recalc", none)


def test_recalc_without_libreoffice_reports_values_not_checked_and_how_to_get_it(tmp_path, monkeypatch):
    import subprocess
    from engines.sheets import qa as Q
    from meshpool_harness.lo_run import RunFailed
    x = tmp_path / "m.xlsx"
    E.write_cells(str(x), "S", [{"ref": "B2", "value": 2}, {"ref": "B3", "value": "=B2*2"}])
    _no_libreoffice(monkeypatch)
    r = E.recalc_and_read(str(x), ["S!B3"])
    assert r["checked"] is False and r["values"] == {"S!B3": None}
    assert "libreoffice.org" in r["why"] and "not checked" in r["why"]

    def broke(*a, **k):
        raise RunFailed(subprocess.CompletedProcess(["soffice"], 1, "", "it crashed"), "soffice")
    monkeypatch.setattr(Q, "recalc", broke)
    r = E.recalc_and_read(str(x), ["S!B3"])
    assert r["checked"] is False and "not checked" in r["why"]


@pytest.mark.skipif(not shutil.which("soffice") and not shutil.which("libreoffice"), reason="needs LibreOffice")
def test_recalc_reads_back_the_computed_values(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")     # a dev machine or CI without the bundled LibreOffice
    x = tmp_path / "m.xlsx"
    E.write_cells(str(x), "Model", [{"ref": "B2", "value": 100}, {"ref": "B3", "value": "=B2*1.1"},
                                    {"ref": "B4", "value": "=B2/0"}])
    E.write_cells(str(x), "Summary", [{"ref": "B2", "value": "=Model!B3"}])
    before = x.read_bytes()
    r = E.recalc_and_read(str(x), ["Model!B3", "Summary!B2", "Model!B4"])
    assert r["checked"] and abs(r["values"]["Model!B3"] - 110) < 1e-9 and abs(r["values"]["Summary!B2"] - 110) < 1e-9
    assert r["errors"] == ["Model!B4"]
    assert x.read_bytes() == before                        # recalculated in a temporary folder


# ---------------------------------------------------------------- the office tools
def test_the_helpers_are_office_tools_offered_to_an_editing_agent(monkeypatch):
    """They come with the edit set (an agent asked to change a file); the full set, with the engines that build new
    files, stays within its schema budget (test_ws20_layer) without them."""
    import json
    from meshpool_harness.agent import office_mcp_server as O
    names = ("fit_text", "place_on_grid", "add_chart", "add_table", "write_cells", "recalc_values")
    assert set(names) <= set(O.EDIT_TOOLS) and set(names) == set(O.HELPERS)
    monkeypatch.setenv("MH_OFFICE_TOOLS", "edit")
    edit = O.tools()
    assert set(names) <= set(edit) and "make_deck" not in edit
    size = sum(len(json.dumps({"name": n, "description": t.description, "parameters": t.schema["properties"]}))
               for n, t in edit.items())
    assert size <= 10620          # with the seven tools for reading, tracing and filling (31 Dec 2026); the full set has 17,040 in test_ws20_layer
    for _f, desc, _p, _r in O.HELPERS.values():
        assert len(desc) <= 400
    monkeypatch.delenv("MH_OFFICE_TOOLS")
    assert not set(names) & set(O.tools())


def test_tools_change_the_file_in_place_and_answer_in_words(proj):
    from pptx import Presentation
    from meshpool_harness.agent import office_mcp_server as O
    _deck(proj / "d.pptx")
    out, failed = O.add_chart("d.pptx", 1, "bar", ["North", "South"], {"Sales": [120, 80]}, col=1, span=12)
    assert not failed and "Changed" in out and "native bar chart" in out, out
    out, failed = O.add_table("d.pptx", 1, [["Region", "Sales"], ["North", "120"]], col=13, span=12)
    assert not failed and "native table" in out, out
    assert sum(1 for s in Presentation(proj / "d.pptx").slides[0].shapes if s.has_chart or s.has_table) == 2
    assert not list(proj.glob(".*part*")) and not list(proj.glob("* (edited).pptx"))
    out, failed = O.fit_text("Revenue grew 12%", 3, 0.6)
    assert not failed and "pt fits" in out
    out, failed = O.place_on_grid(13, 12, deck="d.pptx")
    assert not failed and "left_in" in out
    out, failed = O.write_cells("new.xlsx", "Model", [{"ref": "B2", "value": 5}, {"ref": "B3", "value": "=B2*2"}])
    assert not failed and (proj / "new.xlsx").is_file() and "1 input" in out and "1 formula" in out, out


def test_a_file_open_in_office_gets_a_copy_and_a_failed_edit_leaves_the_file_alone(proj):
    from meshpool_harness.agent import office_mcp_server as O
    p = _deck(proj / "d.pptx")
    before = p.read_bytes()
    out, failed = O.add_chart("d.pptx", 4, "bar", ["a"], {"S": [1]})
    assert failed and "no slide 4" in out and p.read_bytes() == before
    assert not list(proj.glob(".*part*"))
    (proj / "~$d.pptx").write_bytes(b"lock")
    out, failed = O.add_chart("d.pptx", 1, "bar", ["a"], {"S": [1]})
    assert not failed and "open in" in out and (proj / "d (edited).pptx").is_file() and p.read_bytes() == before


def test_a_file_outside_the_project_is_not_read(proj, tmp_path_factory):
    from meshpool_harness.agent import office_mcp_server as O
    other = tmp_path_factory.mktemp("elsewhere") / "x.xlsx"
    E.write_cells(str(other), "S", [{"ref": "A1", "value": 1}])
    out, failed = O.recalc_values(str(other), ["S!A1"])
    assert failed and "project" in out


def test_recalc_tool_says_values_were_not_checked_without_libreoffice(proj, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    E.write_cells(str(proj / "m.xlsx"), "S", [{"ref": "B2", "value": 2}])
    _no_libreoffice(monkeypatch)
    out, failed = O.recalc_values("m.xlsx", ["S!B2"])
    assert not failed and out.startswith("Values not checked") and "libreoffice.org" in out.lower()


def test_measuring_tools_run_without_asking_and_writers_ask_like_edit_office_file():
    from meshpool_harness.agent.core import PLAN_MCP
    from meshpool_harness.harnesses.safe_tools import SAFE_MCP
    for t in ("fit_text", "place_on_grid", "recalc_values"):
        assert f"mcp__meshpool_office__{t}" in SAFE_MCP and f"mcp__meshpool_office__{t}" in PLAN_MCP
    for t in ("add_chart", "add_table", "write_cells"):
        assert f"mcp__meshpool_office__{t}" not in SAFE_MCP


def test_the_skill_names_the_helpers():
    text = (APP / "defaults" / "skills" / "office-edit-helpers" / "SKILL.md").read_text(encoding="utf-8")
    for t in ("place_on_grid", "fit_text", "add_chart", "add_table", "write_cells", "recalc_values", "check_deck",
              "check_workbook", "make_deck"):
        assert t in text, t
