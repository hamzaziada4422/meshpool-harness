"""Banker pages computed from a finished workbook: football field (native floating bars), comps, precedents, DCF bridge
and sensitivities, scenarios, method weighting and the three-statement summary. Numbers on the pages equal the
recalculated workbook; the pages pass the deck rules; build() inserts them untouched; the forge engine finds the
model workbook on its own."""
import re
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

# a source checkout recalculates with the system LibreOffice (the full run gets this from test_visual_qa's import;
# run alone, the workbook was never recalculated and every page table came out blank)
import os  # noqa: E402
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
HAS_LO = shutil.which("soffice") is not None or shutil.which("libreoffice") is not None
lo = pytest.mark.skipif(not HAS_LO, reason="LibreOffice needed")


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    import test_sheets_finance as TF
    import test_sheets_statements as TS
    d = tmp_path_factory.mktemp("pages")
    TS.build_model(d / "model.xlsx")
    TF.build(d / "val.xlsx")
    return d


def test_fmt_value_and_range_checks():
    from engines.forge.render import chart_problems, fmt_value
    assert [fmt_value(24.37, "$"), fmt_value(12.46, "x"), fmt_value(38, "%"), fmt_value(-4.2, "$m"),
            fmt_value(None, "x")] == ["$24.37", "12.5x", "38.0%", "($4.2m)", "NM"]
    ok = {"kind": "range", "categories": ["A", "B", "C"], "series": [{"name": "Low", "values": [1, 2, 2]},
                                                                       {"name": "High", "values": [3, 4, 5]}]}
    assert chart_problems(ok) == []
    assert any(">= 3 methods" in p for p in chart_problems(dict(ok, categories=["A", "B"], series=[
        {"name": "Low", "values": [1, 2]}, {"name": "High", "values": [3, 4]}])))
    bad = dict(ok, series=[{"name": "Low", "values": [5, 2, 2]}, {"name": "High", "values": [3, 4, 5]}])
    assert "low above high for A" in chart_problems(bad)[0]
    from engines.forge.finance_pages import _a                 # "The DCF puts the shares at $109 at an 8.8% WACC"
    assert [_a(w) for w in ("8.8%", "9.5%", "11.0%", "18.2%", "80.1%", "10.5%", "110%")] == \
        ["an", "a", "an", "an", "an", "a", "a"]


@lo
def test_pages_carry_the_workbook_numbers(books):
    from openpyxl import load_workbook
    from engines.forge.finance_pages import pages_from_workbook
    from engines.sheets import qa
    pages, facts = pages_from_workbook(str(books / "model.xlsx"))
    kinds = [p["archetype"] for p in pages]
    assert kinds[:2] == ["grid", "football_field"] and "bar_takeaway" in kinds
    assert {"waterfall_bridge", "grid"} <= set(kinds) and kinds.count("grid") >= 3  # different visuals, not one table
    wb = load_workbook(qa.recalc(str(books / "model.xlsx"), str(books / "rc")), data_only=True)

    def named(n):
        sh, _, c = str(wb.defined_names[n].attr_text).rpartition("!")
        return wb[sh.strip("'")][c.replace("$", "")].value
    ff = next(p for p in pages if p["archetype"] == "football_field")
    assert ff["chart"]["kind"] == "range" and ff["chart"]["marker"]["value"] == pytest.approx(36.0)
    assert f"${named('weighted_value_per_share'):,.2f}" in ff["title"]
    dcf = next(p for p in pages if p["title"].startswith("The DCF puts"))
    assert f"${named('dcf_per_share'):,.2f}" in dcf["title"]
    wf = dcf["chart"]["series"][0]["values"]                                        # waterfall to equity value
    assert dcf["archetype"] == "waterfall_bridge" and wf[-1] == pytest.approx(named("dcf_equity"))
    assert wf[0] + sum(wf[1:-1]) == pytest.approx(wf[-1])                             # the bridge adds up
    sens = next(p for p in pages if p["title"].startswith("Value per share runs"))
    assert sens["archetype"] == "grid" and sens["layout"] == "halves"               # the two grids side by side
    g_, x_ = (pt["table"] for pt in sens["parts"])
    assert g_["rows"][2][3] == f"${named('dcf_per_share'):,.2f}"                    # grid centre = base value
    assert len(g_["rows"]) == len(x_["rows"]) == 5                                  # each grid on its own
    assert [g["label"] for t_ in (g_, x_) for g in t_["groups"]] == ["Terminal growth rate", "Exit EV / EBITDA multiple"]
    hg = g_["heat_grid"]                                                             # heat map around each base
    assert hg[0]["center"] == pytest.approx(named("dcf_per_share")) and hg[0]["base"] == [2, 3]
    assert x_["heat_grid"][0]["center"] == pytest.approx(named("dcf_per_share_exit"))
    wt = next(p for p in pages if p["title"].startswith("Weighting the methods"))
    assert [pt["type"] for pt in wt["parts"]] == ["harvey", "chart"]
    sc = next(p for p in pages if p["archetype"] == "bar_takeaway")
    assert sc["chart"]["series"][0]["values"] == pytest.approx(
        [named("bear_value_per_share"), named("base_value_per_share"), named("bull_value_per_share")])
    assert all(f["source"].startswith("model.xlsx") for f in facts) and len(facts) >= len(pages)   # audit trail
    p2, _ = pages_from_workbook(str(books / "val.xlsx"))
    comps = next(p for p in p2 if p["title"].startswith("Peers are valued"))
    assert comps["archetype"] == "benchmark"
    ev = next(pn for pn in comps["benchmark"]["panels"] if pn["title"].startswith("EV / EBITDA"))
    assert ev["median"] == pytest.approx(named_val(books / "val.xlsx", "comps_ev_ebitda_median"))
    assert ev["values"][3] is None and len(ev["values"]) == len(comps["benchmark"]["companies"])   # Delta: NM
    assert any(b["text"].startswith("NM") for b in comps["bullets"])
    prec = next(p for p in p2 if p["title"].startswith("Precedent deals"))      # short labels, buyers footnoted
    assert prec["benchmark"]["companies"][0] == "Tgt1 (2025)" and "Tgt1: BuyCo" in prec["footnotes"][0]
    assert any(p["title"].startswith("Precedent deals paid") for p in p2)


def named_val(path, name):
    from openpyxl import load_workbook
    from engines.sheets import qa
    wb = qa.recalc_values(str(path))
    sh, _, c = str(wb.defined_names[name].attr_text).rpartition("!")
    return wb[sh.strip("'")][c.replace("$", "")].value


@lo
def test_pages_render_and_pass_the_deck_rules(books, tmp_path):
    from pptx import Presentation
    from engines.forge.finance_pages import pages_from_workbook
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    from engines.forge.validate_xlsx import load_rules
    pages, _ = pages_from_workbook(str(books / "model.xlsx"))
    p2, _ = pages_from_workbook(str(books / "val.xlsx"))
    pages += [p for p in p2 if p["title"].startswith(("Peers", "Precedent"))]
    out = tmp_path / "pages.pptx"
    r = render(pages, str(out), density="balanced")
    assert r["errors"] == []
    res = validate(str(out), load_rules(), render=True)
    hard = [f for f in res["failures"] if f["status"] == "fail" and f["rule"] != "P20"]
    assert not hard, [f["message"] for f in hard]
    assert sum(f["rule"] == "P20" for f in res["failures"] if f["status"] == "fail") <= 1
    prs = Presentation(str(out))
    ff = prs.slides[1]
    chart = next(s for s in ff.shapes if s.has_chart).chart
    assert [s.name for s in chart.plots[0].series] == ["Low", "Range"]                # native, editable bars
    assert any(re.fullmatch(r"ov_Marker\d+", s.name) for s in ff.shapes)                 # numbered reference lines


def test_build_inserts_fixed_pages_before_the_closing(monkeypatch, tmp_path):
    from engines.forge import build as BLD, clarity
    seen = {}

    def fake_call(client, model, system, user, task_id, max_tokens=12000):
        if task_id.endswith("-story"):
            seen["story"] = system
            return {"slides": [{"node": "1", "title": "Demand drives the growth story", "archetype": "argument_only"},
                               {"node": "2", "title": "Act now to secure the deal", "archetype": "closing"}]}
        item = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
        return {"archetype": item["archetype"], "node": item["node"], "title": item["title"]}
    monkeypatch.setattr(BLD, "_call", fake_call)
    monkeypatch.setattr(clarity, "review", lambda *a, **k: {})
    rendered = {}

    def fake_render(slides, path, **kw):
        rendered["slides"] = [dict(s) for s in slides]
        Path(path).write_bytes(b"")
        prov = Path(path).with_suffix(".provenance.json")
        prov.write_text("{}")
        return {"provenance": str(prov), "errors": []}
    monkeypatch.setattr(BLD, "render", fake_render)
    monkeypatch.setattr(BLD, "validate", lambda *a, **k: {"rules": {}, "failures": []})
    monkeypatch.setattr(BLD, "number_checks", lambda *a, **k: {})
    monkeypatch.setattr(BLD, "fill_checks", lambda *a, **k: {})
    monkeypatch.setattr(BLD, "chart_checks", lambda *a, **k: {})
    page = {"archetype": "table_focus", "title": "Peers trade at a median 12.1x EV/EBITDA", "node": "W1",
            "table": {"columns": ["a", "b"], "rows": [["x", "1"], ["y", "2"], ["z", "3"]]}}
    BLD.build("Brief", str(tmp_path), 3, client=object(), fixed_pages=[page],
              extra_facts=[{"id": "W1", "text": "Peers median 12.1x", "source": "Meshpool model"}])
    titles = [s["title"] for s in rendered["slides"]]
    assert titles == ["Demand drives the growth story", page["title"], "Act now to secure the deal"]
    assert rendered["slides"][1]["fixed"]
    # 3 slides asked, one of them the fixed page: 2 narrative slides (the brief's count is the count, P16)
    assert "do NOT plan slides that repeat them" in seen["story"] and "Exactly 2 slides" in seen["story"]
    assert json.loads((tmp_path / "facts.json").read_text())[-1]["id"] == "W1"


@lo
def test_forge_engine_finds_the_model_workbook(books, monkeypatch, tmp_path):
    from engines.forge import build as BLD
    from engines.forge import engine as FE
    got = {}

    def fake_build(brief, out_dir, slides_wanted, **kw):
        got.update(kw, slides_wanted=slides_wanted)
        from pptx import Presentation
        from pptx.util import Inches
        prs = Presentation()
        for pg in kw.get("fixed_pages") or []:          # the computed pages, as the renderer would title them
            prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(
                Inches(1), Inches(1), Inches(8), Inches(1)).text_frame.text = pg["title"]
        p = Path(out_dir) / "deck.pptx"
        prs.save(p)
        return {"pptx": str(p), "rules": {}, "unresolved": {}, "calls": 1}
    monkeypatch.setattr(BLD, "build", fake_build)
    shutil.copy(books / "model.xlsx", tmp_path / "model.xlsx")
    out = FE.solve("Build an 8-slide board deck on the valuation", workdir=str(tmp_path), task_id="t",
                   client=object())
    # the computed pages count inside the 8 slides asked for; the model still writes at least 3
    assert got["fixed_pages"] and got["slides_wanted"] == 8 and len(got["fixed_pages"]) <= 5
    assert "drawn straight from model.xlsx" in out["answer"] and "football field" in out["answer"]


def test_comps_page_needs_recalculated_medians(books, monkeypatch):
    from openpyxl import load_workbook
    from engines.forge import finance_pages as FP
    path = str(books / "val.xlsx")                     # written by openpyxl: no cached values without recalculation
    monkeypatch.setattr(FP, "_recalc", lambda p: (load_workbook(p, data_only=True), load_workbook(p)))
    bk = FP.Book(path)
    assert bk.names.get("comps_ev_ebitda_median") and bk.name("comps_ev_ebitda_median") is None
    assert FP.comps(bk) is None                        # no page of NM


def test_dcf_bridge_finds_labelled_rows_and_never_draws_a_bridge_that_does_not_add_up(tmp_path):
    """The MD caught it live: a model labelled 'Sum of PV of free cash flow, 2027E-2031E ($m)' lost that step, and
    the bridge showed PV of TV less debt as equity, which does not add up."""
    import openpyxl
    from openpyxl.workbook.defined_name import DefinedName
    from engines.forge.finance_pages import Book, dcf_outputs
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DCF"
    rows = [("Sum of PV of free cash flow, 2027E-2031E ($m)", -46369), ("PV of terminal value ($m)", 118212),
            ("Enterprise value ($m)", 71843), ("Less: total debt ($m)", -47000), ("Plus: cash ($m; GAP, 0)", 0),
            ("Equity value ($m)", 24843), ("DCF value per share ($/share)", 45.09)]
    for i, (k, v) in enumerate(rows, 1):
        ws.cell(row=i, column=1, value=k)
        ws.cell(row=i, column=2, value=v)
    wb.defined_names["dcf_per_share"] = DefinedName("dcf_per_share", attr_text="DCF!$B$7")
    wb.save(tmp_path / "m.xlsx")
    p = dcf_outputs(Book(str(tmp_path / "m.xlsx")))
    v = p["chart"]["series"][0]["values"]
    assert p["chart"]["categories"][0] == "PV of free cash flow" and abs(sum(v[:-1]) - v[-1]) < 2
    ws.cell(row=6, column=2, value=99999)                    # an equity value the steps do not reach
    wb.save(tmp_path / "bad.xlsx")
    assert dcf_outputs(Book(str(tmp_path / "bad.xlsx"))) is None


def test_a_script_saved_model_is_read_without_libreoffice(monkeypatch):
    """0.0.39: a workbook saved by openpyxl stores no formula results. With no LibreOffice (the terminal install), the
    pages drew "NM" and "Calculated" in place of the WACC and the cash flows. meshpool's own calculator now works them
    out: defined names, array maths in SUMPRODUCT, EXP and LN, dates, ROW, INDEX, MATCH and a 40-row solver."""
    from pathlib import Path

    from engines.forge import finance_pages as FP
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda p: (None, "no LibreOffice here"))
    model = Path(__file__).resolve().parents[2] / "audit_samples" / "dcf" / "Harbor_Tools_DCF.xlsx"
    v, f = FP._recalc(str(model))
    blank = [(ws.title, c.coordinate) for ws in f.worksheets for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("=") and v[ws.title][c.coordinate].value is None]
    assert not blank, blank[:5]
    assert round(v["DCF"]["B34"].value, 4) == 0.1133          # WACC
    assert round(v["DCF"]["B72"].value, 2) == 23.39           # value per share, Gordon
    assert round(v["DCF"]["B73"].value, 2) == 75.43           # value per share, exit multiple
    assert v["Checks"]["F3"].value == "OK"
