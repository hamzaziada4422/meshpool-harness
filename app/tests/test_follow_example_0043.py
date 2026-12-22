"""Follow an example to a T (0.0.43): a deck or a model the user gives as the example is copied, and only its content
changes (engines/forge/follow.py, engines/sheets/follow.py)."""
from __future__ import annotations

import json

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

from engines.forge import follow as FD
from engines.sheets import follow as FS

pytestmark = pytest.mark.fast

FOOT = "Acme Partners | Strictly confidential"


def _example(path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    lay_t, lay_o = prs.slide_layouts[0], prs.slide_layouts[5]

    def foot(sl):
        tb = sl.shapes.add_textbox(Inches(0.5), Inches(7.0), Inches(4), Inches(0.3))
        tb.text_frame.text = FOOT
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(9)

    s = prs.slides.add_slide(lay_t)
    s.shapes.title.text = "Q3 2026 portfolio review"
    s.placeholders[1].text = "Board of directors, October 2026"
    s = prs.slides.add_slide(lay_o)
    s.shapes.title.text = "Revenue grew 14% as the new plan took share in the North"
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3"]
    cd.add_series("Revenue", (3.1, 3.6, 4.2))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.6), Inches(7.5), Inches(5), cd)
    box = s.shapes.add_shape(1, Inches(8.4), Inches(1.6), Inches(4.4), Inches(5))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor(0x0A, 0x25, 0x40)
    tf = box.text_frame
    tf.text = "Three new customers signed"
    tf.add_paragraph().text = "Churn fell to 2.1%"
    tf.add_paragraph().text = "Hiring is on track"
    for p in tf.paragraphs:
        p.runs[0].font.size = Pt(16)
        p.runs[0].font.color.rgb = RGBColor(255, 255, 255)
    foot(s)
    s = prs.slides.add_slide(lay_o)
    s.shapes.title.text = "The South still leads on revenue but grows slower"
    t = s.shapes.add_table(3, 3, Inches(0.5), Inches(1.6), Inches(12), Inches(2)).table
    for r, row in enumerate([["Region", "Revenue", "Change"], ["North", "$1.9M", "+14%"], ["South", "$2.3M", "+10%"]]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    foot(s)
    s = prs.slides.add_slide(lay_o)
    s.shapes.title.text = "Next steps"
    tb = s.shapes.add_textbox(Inches(0.5), Inches(1.6), Inches(12), Inches(3))
    tb.text_frame.text = "Close the Q4 deals before 15 December"
    tb.text_frame.add_paragraph().text = "Ship the billing update"
    foot(s)
    prs.save(path)
    return str(path)


PLAN = {"slides": [
    {"from": 1, "texts": {"1.2": "Q4 2026 portfolio review", "1.3": "Board of directors, January 2027"}},
    {"from": 2, "texts": {"2.2": "Revenue reached $5.0M as enterprise deals closed",
                          "2.4": ["Five enterprise customers signed", "Churn held at 2.0%", "Two senior hires joined"]},
     "charts": {"2.3": {"categories": ["Q2", "Q3", "Q4"], "series": [{"name": "Revenue", "values": [3.6, 4.2, 5.0]}]}}},
    {"from": 2, "texts": {"2.2": "Margin widened by 3 points on pricing", "2.4": ["Price rise held", "Costs flat", "Mix improved"]},
     "charts": {"2.3": {"categories": ["Q2", "Q3", "Q4"], "series": [{"name": "Margin %", "values": [21, 22, 25]}]}}},
    {"from": 3, "texts": {"3.2": "The North overtook the South in Q4"},
     "tables": {"3.3": [["Region", "Revenue", "Change"], ["North", "$2.6M", "+37%"], ["South", "$2.4M", "+4%"], ["West", "$0.4M", "new"]]}},
    {"from": 4, "texts": {"4.2": "Next steps", "4.3": ["Integrate the West office by March"]}},
]}


def _read(path):
    out = []
    for sl in Presentation(path).slides:
        row = {"layout": sl.slide_layout.name, "texts": [], "charts": [], "tables": []}
        for sh in sl.shapes:
            if sh.has_chart:
                row["charts"].append((list(sh.chart.plots[0].categories), [list(s.values) for s in sh.chart.plots[0].series],
                                      str(sh.chart.part.partname)))
            elif sh.has_table:
                row["tables"].append([[c.text for c in r.cells] for r in sh.table.rows])
            elif sh.has_text_frame:
                row["texts"].append(sh.text_frame.text)
        out.append(row)
    return out


@pytest.fixture()
def ex(tmp_path):
    return _example(tmp_path / "board_example.pptx")


def test_a_deck_with_content_named_as_the_example_is_followed(ex, tmp_path):
    assert FD.example_in("Make the Q4 deck following the attached example", [ex]) == ex
    assert FD.example_in("Same structure as this one, for Q4", [ex]) == ex
    for t in ("Here's last quarter's board deck, do the same for Q4", "A 6 slide update modelled on the attached",
              "Use the attached deck as a guide", "Make a deck for Contoso like this one"):
        assert FD.example_in(t, [ex]) == ex, t
    assert FD.example_in("Summarise what this deck says", [ex]) is None
    empty = Presentation()
    empty.slides.add_slide(empty.slide_layouts[0]).shapes.title.text = "Title"
    empty.save(tmp_path / "template.pptx")
    assert not FD.is_example(str(tmp_path / "template.pptx"))      # an empty template only lends its look


def test_blueprint_lists_every_slot_and_marks_the_chrome(ex):
    bp = FD.blueprint(ex)
    assert [s["role"] for s in bp["slides"]] == ["cover", "content", "content", "closing"]
    s2 = {sl["id"]: sl for sl in FD.slots_of(bp, 2)}
    assert s2["2.3"]["kind"] == "chart" and s2["2.3"]["categories"] == ["Q1", "Q2", "Q3"]
    assert s2["2.4"]["sample"] == ["Three new customers signed", "Churn fell to 2.1%", "Hiring is on track"]
    assert s2["2.5"]["chrome"] and not s2["2.4"]["chrome"]
    assert FD.check(bp, PLAN) == []
    gaps = FD.check(bp, {"slides": [{"from": 2, "texts": {"2.2": "x"}}, {"from": 9}]})
    assert any("2.4" in g for g in gaps) and any("chart 2.3" in g for g in gaps) and any("not 9" in g for g in gaps)


def test_fill_copies_the_example_slides_and_changes_only_the_content(ex, tmp_path):
    out = str(tmp_path / "deck.pptx")
    res = FD.fill(ex, PLAN, out)
    assert res["slides"] == 5 and not res["cleared"] and not res["removed"]
    got = _read(out)
    assert [g["layout"] for g in got] == ["Title Slide", "Title Only", "Title Only", "Title Only", "Title Only"]
    assert got[0]["texts"] == ["Q4 2026 portfolio review", "Board of directors, January 2027"]
    assert got[1]["charts"][0][:2] == (["Q2", "Q3", "Q4"], [[3.6, 4.2, 5.0]])
    assert got[2]["charts"][0][:2] == (["Q2", "Q3", "Q4"], [[21.0, 22.0, 25.0]])
    assert got[1]["charts"][0][2] != got[2]["charts"][0][2]        # a slide used twice has charts of its own
    assert got[3]["tables"][0][-1] == ["West", "$0.4M", "new"]
    assert all(FOOT in g["texts"] for g in got[1:])                # the chrome stays
    # the formatting of each paragraph is the example's: white 16 pt in the dark box
    prs = Presentation(out)
    box = [sh for sh in prs.slides[1].shapes if sh.has_text_frame and "Five enterprise" in sh.text_frame.text][0]
    run = box.text_frame.paragraphs[1].runs[0]
    assert 14 <= run.font.size.pt <= 16 and str(run.font.color.rgb) == "FFFFFF"   # a little longer: a little smaller
    assert box.fill.fore_color.rgb == RGBColor(0x0A, 0x25, 0x40)
    # nothing of the example's own words is left
    flat = json.dumps(got)
    for old in ("Q3 2026 portfolio review", "Three new customers", "$1.9M", "Ship the billing update"):
        assert old not in flat


def test_a_slot_left_out_is_emptied_and_a_chart_without_data_removed(ex, tmp_path):
    out = str(tmp_path / "deck.pptx")
    res = FD.fill(ex, {"slides": [{"from": 2, "texts": {"2.2": "A new title"}}]}, out)
    assert res["cleared"] == ["1:2.4"] and res["removed"] == ["1:2.3"]
    got = _read(out)
    assert got[0]["charts"] == [] and "Three new customers signed" not in json.dumps(got)


def test_longer_text_is_set_smaller_to_stay_in_its_box(ex, tmp_path):
    out = str(tmp_path / "deck.pptx")
    long = ["Five enterprise customers signed in the quarter, two of them in new regions, " * 2] * 3
    FD.fill(ex, {"slides": [{"from": 2, "texts": {"2.2": "T", "2.4": long},
                             "charts": {"2.3": {"categories": ["a"], "series": [{"name": "s", "values": [1]}]}}}]}, out)
    box = [sh for sh in Presentation(out).slides[0].shapes if sh.has_text_frame and "enterprise" in sh.text_frame.text][0]
    sz = box.text_frame.paragraphs[0].runs[0].font.size.pt
    assert 11 <= sz < 16


BRIEF = "Q4 revenue $48.2M (+14% YoY), EBITDA $9.1M. North America $26.0M, Europe $14.5M, APAC $7.7M."


def test_figures_not_in_the_brief_are_caught_unless_worked_out_from_it():
    plan = {"slides": [{"texts": {"2.2": ["Revenue reached $48.2M", "3 priorities for 2027"]},
                        "tables": {"3.3": [["Region", "Revenue", "Share"], ["APAC", "$7.7M", "16%"]]},
                        "charts": {"2.3": {"categories": ["Q4 2025", "Q3 2026", "Q4 2026"],
                                           "series": [{"name": "Revenue", "values": [42.3, 45.0, 48.2]}]}}}]}
    bad = FD.unsupported(plan, BRIEF)
    assert len(bad) == 1 and "42.3 in 2.3" in bad[0] and "45 in 2.3" in bad[0] and "16 in 3.3" in bad[0]
    assert "48.2" not in bad[0] and " 3 in" not in bad[0] and "2027" not in bad[0]
    plan["derived"] = {"42.3": "48.2 / 1.14", "16": "7.7 / 48.2 * 100", "45": "__import__('os').getcwd()"}
    bad = FD.unsupported(plan, BRIEF)
    assert len(bad) == 1 and "45 in 2.3" in bad[0] and "42.3" not in bad[0] and "16 in" not in bad[0]


def test_a_date_the_brief_does_not_give_is_caught():
    plan = {"slides": [{"texts": {"1.3": "Board of directors, January 2027"}}]}
    assert FD.unsupported(plan, BRIEF) == ["slide 1: the date 'January 2027' in 1.3 is not in the brief; leave it out"]
    assert FD.unsupported(plan, BRIEF + " Board meeting January 2027.") == []


def test_a_table_column_left_empty_is_taken_out_and_its_width_shared(ex, tmp_path):
    out = str(tmp_path / "deck.pptx")
    rows = [["Region", "Revenue", "Change"], ["North America", "$26.0M", ""], ["APAC", "$7.7M", None]]
    FD.fill(ex, {"slides": [{"from": 3, "texts": {"3.2": "North America leads"}, "tables": {"3.3": rows}}]}, out)
    gf = [sh for sh in Presentation(out).slides[0].shapes if sh.has_table][0]
    assert [c.text for c in gf.table.rows[0].cells] == ["Region", "Revenue"]
    assert abs(sum(int(c.width) for c in gf.table.columns) - int(gf.width)) < 10


class _Plan:
    """A model that answers with a fixed JSON plan."""

    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": json.dumps(self.plan)}, "finish_reason": "stop"}]}


def test_the_deck_engine_follows_an_attached_example(ex, tmp_path, monkeypatch):
    from engines.forge import engine as E
    work = tmp_path / "work"
    work.mkdir()
    c = _Plan(PLAN)
    r = E.solve("Build the Q4 board deck following the attached example", workdir=str(work), task_id="t1", client=c,
                files=[ex])
    assert r["ok"] and r["followed"] == "board_example.pptx" and r["artifacts"] == [str(work / "deck.pptx")]
    assert "follows board_example.pptx slide by slide" in r["answer"]
    assert "Example slide 2" in c.calls[0]["messages"][1]["content"]
    assert len(Presentation(r["artifacts"][0]).slides) == 5


def test_follow_off_switch(ex, monkeypatch):
    monkeypatch.setenv("MH_FOLLOW_EXAMPLE", "0")
    assert FD.example_in("following the attached example", [ex]) is None


# ---------- models ----------

def _model(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["A1"] = "Northwind Ltd - operating model"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A3"], ws["B3"] = "Revenue 2025", 1000
    ws["A4"], ws["B4"] = "Growth", 0.08
    ws["B4"].number_format = "0.0%"
    ws["A5"], ws["B5"] = "EBITDA margin", 0.22
    ws["A6"], ws["B6"] = "Tax rate", 0.25
    m = wb.create_sheet("Model")
    m["A1"], m["A2"], m["A3"], m["A4"] = "Year", "Revenue", "EBITDA", "NOPAT"
    for i, col in enumerate("BCDEF"):
        m[f"{col}1"] = 2026 + i
        m[f"{col}2"] = "=Inputs!B3*(1+Inputs!B4)" if col == "B" else f"={chr(ord(col) - 1)}2*(1+Inputs!$B$4)"
        m[f"{col}3"] = f"={col}2*Inputs!B5"
        m[f"{col}4"] = f"={col}3*(1-Inputs!B6)"
        m[f"{col}2"].fill = PatternFill("solid", fgColor="DDEBF7")
    wb.save(path)
    return str(path)


def test_model_blueprint_finds_the_inputs_the_formulas_read(tmp_path):
    ex = _model(tmp_path / "model_example.xlsx")
    assert FS.example_in("build the same model for Contoso", [ex]) == ex
    assert FS.example_in("what is the 2028 revenue", [ex]) is None
    bp = FS.blueprint(ex)
    assert [i["cell"] for i in bp["inputs"]] == ["Inputs!B3", "Inputs!B4", "Inputs!B5", "Inputs!B6"]
    assert bp["inputs"][1]["label"] == "Growth" and bp["inputs"][1]["format"] == "0.0%"
    assert {"cell": "Model!B1", "text": 2026} in bp["labels"]


def test_model_fill_keeps_formulas_and_formats(tmp_path):
    ex = _model(tmp_path / "model_example.xlsx")
    out = str(tmp_path / "new.xlsx")
    r = FS.fill(ex, {"inputs": {"Inputs!B3": 2500, "Inputs!B4": "12%", "Model!C2": 9},
                     "labels": {"Inputs!A1": "Contoso plc - operating model", "Model!B1": "2027"}}, out)
    assert r["inputs"] == 2 and r["labels"] == 2 and r["unknown"] == ["Model!C2"]     # a formula is never overwritten
    wb = load_workbook(out)
    assert wb["Inputs"]["B4"].value == 0.12 and wb["Inputs"]["B4"].number_format == "0.0%"
    assert wb["Model"]["C2"].value == "=B2*(1+Inputs!$B$4)" and wb["Model"]["B1"].value == 2027
    assert wb["Model"]["B2"].fill.fgColor.rgb.endswith("DDEBF7") and wb["Inputs"]["A1"].font.b


def test_the_sheets_engine_follows_an_attached_model(tmp_path, monkeypatch):
    from engines.sheets import engine as SE
    ex = _model(tmp_path / "model_example.xlsx")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(FS, "errors_after", lambda p: [])
    c = _Plan({"inputs": {"Inputs!B3": 2500}, "labels": {"Inputs!A1": "Contoso plc - operating model"},
               "notes": ["Tax rate kept at 25%: the brief gives none."]})
    r = SE.solve("Build the same model for Contoso: 2025 revenue 2,500", workdir=str(work), task_id="t1", client=c,
                 files=[ex])
    assert r["ok"] and r["followed"] == "model_example.xlsx"
    assert load_workbook(r["artifacts"][0])["Inputs"]["B3"].value == 2500
    assert "Tax rate kept" in r["answer"] and "Inputs!B3 = 1000 | Revenue 2025" in c.calls[0]["messages"][1]["content"]


def test_a_worked_sum_in_a_model_input_is_computed_not_trusted():
    assert FS._sum("12%") == 0.12 and FS._sum("1,250") == 1250 and FS._sum("2400 * (1 + 0.06)") == 2544
    assert FS._sum("__import__('os')") is None and FS._sum("ten") is None


class _Plans(_Plan):
    """A model that answers with each plan in turn."""

    def __init__(self, *plans):
        super().__init__(None)
        self.plans = list(plans)

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": json.dumps(self.plans.pop(0))}, "finish_reason": "stop"}]}


def test_moving_the_years_moves_the_base_year_and_works_its_value_forward(tmp_path, monkeypatch):
    ex = _model(tmp_path / "model_example.xlsx")
    monkeypatch.setattr(FS, "errors_after", lambda p: [])
    years = {"Model!B1": 2027, "Model!C1": 2028, "Model!D1": 2029, "Model!E1": 2030, "Model!F1": 2031}
    brief = "Same model for Contoso: 2025 revenue 2,400, growth 6%. Start the projection in 2027."
    bp = FS.blueprint(ex)
    assert "still the base" in FS.period_gap(bp, {"labels": years}, brief)
    wrong = {"inputs": {"Inputs!B3": 2400}, "labels": dict(years, **{"Inputs!A3": "Revenue 2026"})}
    assert "gives no 2026 figure" in FS.period_gap(bp, wrong, brief)
    right = {"inputs": {"Inputs!B3": "2400 * (1 + 0.06)", "Inputs!B4": 0.06}, "labels": wrong["labels"]}
    assert FS.period_gap(bp, right, brief) is None
    c = _Plans(wrong, right)
    r = FS.build(brief, ex, str(tmp_path), c, model="m")
    assert len(c.calls) == 2 and "gives no 2026 figure" in c.calls[1]["messages"][1]["content"]
    wb = load_workbook(r["xlsx"])
    assert wb["Inputs"]["A3"].value == "Revenue 2026" and wb["Inputs"]["B3"].value == 2544
    assert wb["Model"]["B2"].value == "=Inputs!B3*(1+Inputs!B4)" and not any("Check the years" in n for n in r["notes"])


def test_a_clients_template_with_sample_slides_lends_its_look_and_is_not_copied(ex, tmp_path):
    """"Use this template" with the client's template attached copied its sample slides one by one: a deck of the
    template's own six sample pages, whatever was asked for."""
    import shutil
    tpl = str(tmp_path / "Acme template.pptx")
    shutil.copy(ex, tpl)
    for t in ("Use this template. Make a nine slide board deck", "Make the board deck, follow the attached template",
              "Make a deck in the style of Acme template.pptx", "Build the deck based on this template"):
        assert FD.example_in(t, [tpl]) is None, t
    assert FD.example_in("Use our template for the board deck", [ex]) is None
    assert FD.example_in("Use last quarter's deck as a template for Q4", [ex]) == ex
    assert FD.example_in("Same structure as this one, for Q4", [tpl]) == tpl
