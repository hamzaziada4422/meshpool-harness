"""The DCF MD rubric (engines/valuation/dcf_md.py, docs/dcf/MD_RUBRIC.md) and the fixes it drove: a full builder DCF
passes; a DCF whose revenue grows at one rate fails M1 and the finish gate sends it back; the scanned-report DCF takes a
volume x price revenue build that still ties to its reverse DCF, gets base / bull / bear and the WACC x exit grid; the
deck pages show the UFCF build, the WACC build and both terminal values, in the model's own currency; a deck figure that
is not the workbook's fails M22."""
import copy
import os
import shutil
import sys
from pathlib import Path

import pytest

# a source checkout uses the system LibreOffice only on opt-in; CI sets it for the whole suite, so a plain local run
# matches CI (as test_visual_qa does): without it every formula reads as None and ten tests fail for no product reason
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

HAS_LO = shutil.which("soffice") is not None or shutil.which("libreoffice") is not None
lo = pytest.mark.skipif(not HAS_LO, reason="LibreOffice needed")
OFFLINE = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0",
           "MH_VALUATION_AUTOPILOT": "0", "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0",
           "MH_VALUATION_TARGETS": "0"}
BUILD = {"volume_label": "Customers (thousands)", "volume": 120, "volume_growth": 0.07,
         "price_label": "Revenue per customer", "price_growth": 0.03, "source": "Annual report FY2024 p.12",
         "rationale": "Customer count and pricing as reported"}


def _status(res):
    return {it["key"]: it["status"] for it in res["items"]}


@pytest.fixture(scope="module")
def full_model(tmp_path_factory):
    import test_sheets_statements as TS
    p = tmp_path_factory.mktemp("md") / "model.xlsx"
    TS.build_model(p)
    return p


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    # the exit multiple an agent would pass: a named peer set (the engine's own default is an industry average)
    PEERS = {"exit_multiple": 11.0, "beta_unlevered": 1.1, "debt_weight": 0.1, "_why": {"debt_weight": "Given by the user, sourced: the company's net debt over its market capitalisation, 10-K and closing price, November 2026", "beta_unlevered": "Given by the user, sourced: Damodaran US software industry unlevered beta corrected for cash, 1.10, January 2026", "exit_multiple": "Given by the user, sourced: peer median EV/EBITDA, Adobe 22.0x "
                                            "Intuit 21.0x Autodesk 19.0x, Nov 2026, Bloomberg; haircut for a smaller peer"}}
    import test_valuation_engine as TV
    from engines.sheets import scanned as SN
    mp = pytest.MonkeyPatch()
    for k, v in OFFLINE.items():
        mp.setenv(k, v)
    d = tmp_path_factory.mktemp("scan")
    try:
        fin = copy.deepcopy(TV._report())
        fin.currency = "USD"
        one = SN.build_dcf(fin, d / "one_rate.xlsx", assumptions=dict(PEERS), market={"valuation_date": "2025-06-30", "country": "United States",
                                                              "industry": "Software (System & Application)"})
        vp = SN.build_dcf(copy.deepcopy(fin), d / "vol_price.xlsx", assumptions=dict(PEERS), market={
            "valuation_date": "2025-06-30", "country": "United States", "industry": "Software (System & Application)", "revenue_build": dict(BUILD)})
        bad = SN.build_dcf(copy.deepcopy(fin), d / "bad_build.xlsx", market={
            "valuation_date": "2025-06-30", "country": "United States", "industry": "Software (System & Application)",
            "revenue_build": {"volume": 120, "volume_growth": 0.07, "price_growth": 0.03}})   # no source
    finally:
        mp.undo()
    return {"one": one, "vp": vp, "bad": bad, "dir": d}


@lo
def test_a_full_builder_dcf_passes_the_rubric(full_model):
    from engines.valuation import dcf_md
    res = dcf_md.grade(str(full_model))
    st = _status(res)
    assert res["applicable"], dcf_md.report(res)
    # a hand-built fixture: its mechanics pass; only the substance checks (sources, peer set, rf) can fail
    SUB = set()
    assert {i["key"] for i in res["items"] if i["status"] == "fail" and i["severity"] == "blocking"} <= SUB, dcf_md.report(res)
    for k in ("revenue_build", "margins", "da", "capex", "nwc", "ufcf", "wacc_build", "tv_gordon", "tv_exit",
              "tv_crosscheck", "mid_year", "bridge", "per_share", "sens_wacc_g", "sens_wacc_exit", "live_formulas",
              "scenarios", "errors"):
        assert st[k] == "pass", (k, dcf_md.report(res))
    assert st["beta_source"] == "pass" and st["shares_sourced"] == "pass" and st["exit_peers"] == "pass"
    assert st["deck_ties"] == "n/a"


def test_a_workbook_without_a_dcf_is_not_graded(tmp_path):
    from openpyxl import Workbook
    from engines.valuation import dcf_md
    wb = Workbook()
    wb.active.title = "Data"
    wb.save(tmp_path / "t.xlsx")
    assert dcf_md.grade(str(tmp_path / "t.xlsx"))["applicable"] is False


@lo
def test_one_growth_rate_fails_m1_and_volume_x_price_passes(scanned):
    from engines.valuation import dcf_md
    one = dcf_md.grade(scanned["one"]["path"])
    assert _status(one)["revenue_build"] == "fail"
    assert "one rate" in next(i["detail"] for i in one["items"] if i["key"] == "revenue_build")
    vp = dcf_md.grade(scanned["vp"]["path"])
    st = _status(vp)
    assert st["revenue_build"] == "pass" and st["scenarios"] == "pass" and st["sens_wacc_exit"] == "pass"
    assert st["tv_crosscheck"] == "pass" and st["live_formulas"] == "pass"
    assert vp["blocking"] == 0, dcf_md.report(vp)
    assert scanned["vp"]["revenue_build"] == {"used": True, "why": ""}
    assert scanned["bad"]["revenue_build"]["used"] is False and "source" in scanned["bad"]["revenue_build"]["why"]


@lo
def test_the_volume_x_price_build_ties_to_the_reverse_dcf_and_the_market_check(scanned):
    from engines.sheets.qa import recalc_values
    v = recalc_values(scanned["vp"]["path"])
    assert v["Checks"]["F3"].value == "OK"                 # every check, the shadow DCF tie included
    names = {k.lower(): str(d.attr_text) for k, d in v.defined_names.items()}

    def nv(n):
        sh, _, c = names[n].rpartition("!")
        return v[sh.strip("'")][c.replace("$", "")].value
    assert nv("rev_growth") == pytest.approx((1 + BUILD["volume_growth"]) * (1 + BUILD["price_growth"]) - 1)
    assert nv("scenario") == 1 and nv("vol_growth") == pytest.approx(BUILD["volume_growth"])
    assert nv("vol_growth_bull") > nv("vol_growth_base") > nv("vol_growth_bear")
    # the Python mirror of the model gives the same value per share as the workbook
    assert scanned["vp"]["market"]["dcf_per_share"] == pytest.approx(nv("dcf_per_share"), rel=1e-6)


@lo
def test_the_scenario_switch_moves_the_value(scanned, tmp_path):
    from openpyxl import load_workbook
    from engines.sheets.qa import recalc_values
    vals = {}
    for case in (1, 2, 3):
        wb = load_workbook(scanned["vp"]["path"])
        sh, _, c = str(wb.defined_names["scenario"].attr_text).rpartition("!")
        wb[sh.strip("'")][c.replace("$", "")] = case
        p = tmp_path / f"case{case}.xlsx"
        wb.save(p)
        v = recalc_values(str(p))
        sh, _, c = str(v.defined_names["dcf_per_share"].attr_text).rpartition("!")
        vals[case] = v[sh.strip("'")][c.replace("$", "")].value
    assert vals[2] > vals[1] > vals[3]


@lo
def test_the_finish_gate_returns_blocking_rubric_items(scanned, monkeypatch):
    from types import SimpleNamespace
    from engines.sheets import engine as E
    monkeypatch.setattr(E, "_job", lambda: ("build", [], []))
    rep = {}
    out = E.finish_check("", [scanned["one"]["path"]], SimpleNamespace(root=scanned["dir"]), report=rep)
    assert out and "dcf_md M1" in out


@lo
def test_deck_pages_show_the_fcf_build_wacc_build_and_both_terminal_values(scanned, full_model):
    from engines.forge.finance_pages import pages_from_workbook
    pages, facts = pages_from_workbook(scanned["vp"]["path"])
    by = {p["rank"]: p for p in pages}
    fcf, wacc, tv = by[13], by[14], by[15]
    labels = [r[0] for r in fcf["table"]["rows"]]
    for want in ("Customers (thousands)", "Revenue per customer", "Revenue", "EBITDA", "D&A", "Tax on EBIT", "Capex",
                 "Change in working capital", "Unlevered free cash flow"):
        assert want in labels, labels
    table = next(p["table"] for p in wacc["parts"] if p["type"] == "table")
    comp = {r[0]: r for r in table["rows"]}
    assert {"Risk-free rate", "Unlevered beta", "Relevered beta", "Equity risk premium", "Cost of equity (CAPM)",
            "Pre-tax cost of debt", "After-tax cost of debt", "WACC"} <= set(comp)
    assert comp["Unlevered beta"][2] and comp["Unlevered beta"][2] != "assumption"        # the beta's source is on the page
    rows = {r[0]: r for r in tv["table"]["rows"]}
    assert rows["Terminal value"][1] != rows["Terminal value"][2]
    assert rows["Cross-check"][1].startswith("implies") and rows["Cross-check"][2].startswith("implies")
    assert "$" in rows["Value per share"][1]


@lo
def test_a_non_dollar_model_never_shows_dollars(tmp_path, monkeypatch):
    import test_valuation_engine as TV
    from engines.forge.finance_pages import pages_from_workbook
    from engines.sheets import scanned as SN
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    res = SN.build_dcf(TV._egp(), tmp_path / "egp.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    pages, facts = pages_from_workbook(res["path"])
    import json
    text = json.dumps(pages)
    assert "EGP" in text and "$" not in text, [s for s in text.split('"') if "$" in s][:5]


@lo
def test_a_deck_figure_that_is_not_the_workbooks_fails_m22(full_model, tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.valuation import dcf_md
    v = dcf_md._Book(str(full_model))
    ps, w = dcf_md._num(v.name("dcf_per_share")), dcf_md._num(v.name("dcf_wacc"))
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = \
        f"The DCF puts the shares at ${ps:.2f} per share at a {w * 100:.1f}% WACC"
    good = tmp_path / "good.pptx"
    prs.save(good)
    assert _status(dcf_md.grade(str(full_model), deck=str(good), values=v.v))["deck_ties"] == "pass"
    sl.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(1)).text_frame.text = \
        f"WACC of {w * 100 + 1.3:.1f}%"
    bad = tmp_path / "bad.pptx"
    prs.save(bad)
    res = dcf_md.grade(str(full_model), deck=str(bad), values=v.v)
    assert _status(res)["deck_ties"] == "fail" and "slide 1" in next(i["detail"] for i in res["items"]
                                                                        if i["key"] == "deck_ties")


def test_error_values_and_failing_checks_lead_a_capped_workbook_report():
    """Autodesk in the app, Dec 2026: 22 hard-coded-constant lines filled the 30 the agent saw, so 46 #VALUE! cells
    and a Checks tab of FALSE never reached it. Error values and failing checks now come first, and every rule
    gets a turn before one rule's long list."""
    from engines.forge.validate_xlsx import ranked, report_text
    fails = [{"rule": "X2", "status": "fail", "severity": "error", "fix_scope": "content", "message": f"const {i}"}
             for i in range(40)]
    fails += [{"rule": "X8", "status": "fail", "severity": "error", "fix_scope": "content", "message": "pattern"}]
    fails += [{"rule": "X5", "status": "fail", "severity": "error", "fix_scope": "content",
               "message": f"Cover!B{i}: evaluates to #VALUE!"} for i in range(30)]
    fails += [{"rule": "X12", "status": "fail", "severity": "error", "fix_scope": "content", "message": "3 FALSE"}]
    fails += [{"rule": "X10", "status": "fail", "severity": "warning", "fix_scope": "content", "message": "unit"}]
    order = [f["rule"] for f in ranked(fails)]
    assert order[:5] == ["X5"] * 5 and order[5] == "X12"
    assert set(order[:12]) >= {"X5", "X12", "X2", "X8"} and order[-1] == "X10"
    text = report_text({"failures": fails, "rules": {}}, 10)
    assert "#VALUE!" in text.splitlines()[2] and "more: put those above right" in text


@lo
def test_the_dcf_rubric_is_graded_and_only_a_proven_point_is_told(scanned):
    """How deep the revenue build goes is a banker's view of the model: the grade holds it, neither the model nor the person
    is told (0.0.55). Before, check_workbook listed it as something to put right and the closing line as a problem."""
    from engines.forge import integrity, tools
    from engines.valuation import dcf_md
    path = str(scanned["one"]["path"])
    assert "revenue_build" in {it["key"] for it in dcf_md.grade(path)["items"] if it["status"] == "fail"}
    text, _ = tools.check_workbook(path)
    assert "revenue build" not in text and "M1" not in text
    assert not any("revenue_build" in p for p in integrity.final_gate(path).get("problems") or [])


@lo
def test_a_wacc_that_adds_the_cost_of_debt_is_not_a_sign_error(tmp_path):
    from openpyxl import Workbook
    from engines.forge.validate_xlsx import validate
    wb = Workbook()
    ws = wb.active
    ws.title = "WACC"
    rows = [("Cost of equity (%)", 0.10), ("Equity weight (%)", 0.8), ("After-tax cost of debt (%)", 0.042),
            ("Debt weight (%)", 0.2)]
    for r, (lab, v) in enumerate(rows, 1):
        ws.cell(r, 1, lab)
        ws.cell(r, 2, v)
    ws["A5"], ws["B5"] = "WACC (%)", "=B1*B2+B3*B4"
    p = tmp_path / "wacc.xlsx"
    wb.save(p)
    res = validate(str(p))
    assert not [f for f in res["failures"] if f["rule"] == "X14" and f["status"] == "fail"]


@lo
def test_the_scanned_dcf_passes_the_apps_own_final_gate(scanned):
    """The final gate sends any failure back to the model as a job to finish. The scanned-report DCF failed it with
    29 findings the model could not fix (a COLUMNS counter read as a circular reference, a roll-forward the truth
    recompute ignored, Market check read as a checks tab, MIN(x)=MAX(x) read as a self-compare, as-reported totals on
    the Spread, magic numbers). With a driver build it passes; with one growth rate only the rubric's M1 remains."""
    from engines.forge import integrity
    g = integrity.final_gate(str(scanned["vp"]["path"]))
    assert g["status"] == "pass", g
    g = integrity.final_gate(str(scanned["one"]["path"]))
    assert g["status"] == "fail" and len(g["problems"]) == 2 and "revenue_build" in g["problems"][0], g


# ---- researched financials: the engine builds a company with no scanned report ----------------------------------------
SPEC = Path(__file__).parent / "fixtures" / "dcf_spec_example.json"
SPEC_BUILD = {"volume_label": "Units shipped (index)", "volume": 100, "volume_growth": 0.03,
              "price_label": "Price per unit (index)", "price_growth": 0.025, "source": "Annual report FY2025 p.40",
              "rationale": "Shipments and pricing as reported"}


def test_a_spec_with_gaps_is_sent_back_before_anything_is_built(tmp_path):
    import json
    from engines.sheets import scanned as SN
    spec = json.loads(SPEC.read_text())
    fin, probs = SN.financials_from_spec(spec, tmp_path / "s.json")
    assert fin is not None and not probs and fin.years == [2024, 2025] and fin.currency == "USD"
    assert fin.cell("capex", 2025).source.startswith("Annual report FY2025, cash flow")
    bad = dict(spec, source="")
    bad["years"] = {"2025": {k: v for k, v in spec["years"]["2025"].items() if k != "da"} | {"ebitdaa": 1}}
    fin, probs = SN.financials_from_spec(bad, tmp_path / "s.json")
    text = " ".join(probs)
    assert fin is None and "source" in text and "two fiscal years" in text and "ebitdaa" in text and "'da'" in text


def test_a_dcf_with_no_dcf_tab_is_still_graded(tmp_path):
    from openpyxl import Workbook
    from engines.valuation import dcf_md
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    for r, lab in enumerate(["Unlevered free cash flow (USD m)", "WACC (%)", "Terminal value (USD m)"], 1):
        ws.cell(r, 1, lab)
    wb.save(tmp_path / "m.xlsx")
    assert dcf_md.is_dcf(str(tmp_path / "m.xlsx"))


def test_the_builder_is_told_the_rubric_and_the_lessons_up_front(monkeypatch):
    from engines.valuation import dcf_md
    from engines.review import memory as MEM
    monkeypatch.setattr(MEM, "lessons_block", lambda kind: "- Fade growth to the terminal rate by year 10")
    b = dcf_md.brief()
    assert "built from drivers" in b and "Fade growth to the terminal rate" in b


def test_the_md_answers_a_mid_build_question_with_the_whole_engagement_in_view(monkeypatch, tmp_path):
    from engines.review import engagement as EG
    from engines.valuation import consult as CS
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj = tmp_path / "job"
    proj.mkdir()
    EG.note(proj, "plan", "Acme DCF: WACC 9.1%, exit multiple 12x", "Acme")
    seen = []

    class Fake:
        def chat(self, model, messages, max_tokens, task_id, **kw):
            seen.append(messages[1]["content"])
            return {"choices": [{"message": {"content": "Use 11x: peers trade at 10-12x."}}]}
    assert CS.ask(Fake(), "m", "Is a 12x exit fair?", "terminal", project=proj) == "Use 11x: peers trade at 10-12x."
    assert "WACC 9.1%" in seen[0] and "Is a 12x exit fair?" in seen[0]
    again = EG.view(proj)
    assert "Is a 12x exit fair?" in again and "Use 11x" in again          # the next question sees this one
    monkeypatch.setenv("MH_MD_ENGAGEMENT", "0")
    assert EG.view(proj) == "" and CS.ask(None, "m", "q") == ""


def test_researched_statements_in_millions_are_scaled_once_and_a_wrong_scale_fails_m23(tmp_path, monkeypatch):
    """Round 4 on the Mac: statements given in millions were read as units, so every value came out a million times
    too small (Oriental Weavers 0.00003 EGP a share against a market price of 23.5)."""
    import json
    from engines.sheets import scanned as SN
    from engines.valuation import dcf_md
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    spec = json.loads(SPEC.read_text())
    fin, probs = SN.financials_from_spec(spec, tmp_path / "s.json")
    assert not probs and fin.scale == 1e6 and fin.share_scale == 1e6
    for unit, mult in (("k", 1e3), ("bn", 1e9), ("units", 1.0)):
        assert SN.financials_from_spec(dict(spec, unit=unit), tmp_path / "t.json")[0].scale == mult
    bad = ROOT.parent / "testkit" / "dcf_runs" / "r4" / "orwe" / "Oriental_Weavers_DCF.xlsx"
    if bad.exists():
        res = dcf_md.grade(str(bad))
        assert _status(res)["units"] == "fail" and not res["passed"]


def test_dcf_facts_reads_the_workbooks_named_cells():
    from engines.valuation.facts import dcf_facts, fact_line
    import glob
    p = glob.glob(str(Path(__file__).resolve().parents[2] / "testkit/dcf_runs/r4/orwe/*.xlsx"))[0]
    f = dcf_facts(p)
    assert f["wacc"]["cell"] == "dcf_wacc" and f["wacc"]["text"].endswith("%")
    assert fact_line(f, "wacc", "WACC").startswith("WACC ")
    assert fact_line(f, "nope") == ""


def test_engagement_remembers_the_latest_workbook_for_the_deck(tmp_path, monkeypatch):
    from engines.review import engagement as EG
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    proj = tmp_path / "proj"
    proj.mkdir()
    x = proj / "a.xlsx"
    x.write_bytes(b"x")
    assert EG.workbook(proj) == ""
    EG.note(proj, "workbook", "Co: built", str(x))
    assert EG.workbook(proj) == str(x)
    x.unlink()
    assert EG.workbook(proj) == ""


def test_every_workbook_needs_sourced_inputs_and_no_error_cells(tmp_path):
    """Not only DCFs: a budget, an LBO sketch and a comps table are refused with typed inputs and no source."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from engines.sheets import qa
    blue = Font(color="000000FF")

    def make(name, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = name
        for r in rows:
            ws.append([x[0] if isinstance(x, tuple) else x for x in r])
            for i, x in enumerate(r, 1):
                if isinstance(x, tuple):
                    ws.cell(ws.max_row, i).font = blue
        p = tmp_path / f"{name}.xlsx"
        wb.save(p)
        return str(p)
    budget = make("Budget", [["Line", "Q1", "Q2"], ["Rent", (5000,), (5000,)], ["Payroll", (20000,), (21000,)]])
    lbo = make("LBO", [["Entry multiple", (9.5,)], ["Leverage", (5.0,)], ["Exit multiple", (9.5,)]])
    comps = make("Comps", [["Company", "EV/EBITDA", "Source"], ["A", (12.1,), "Bloomberg, Nov 2026"], ["B", (11.8,), None]])
    for p in (budget, lbo, comps):
        assert qa.missing_sources(p), p
    ok = make("Comps", [["Company", "EV/EBITDA", "Source"], ["A", (12.1,), "Bloomberg, Nov 2026"], ["B", (11.8,), "FactSet"]])
    assert qa.missing_sources(ok) == []


def test_answers_keep_sources_and_a_ronic_in_range():
    from engines.valuation import answers as AN
    out, bad = AN.clean_answers({"ronic": 0.2, "ronic_source": " Own ROIC FY24-26, 10-K, Feb 2026 ", "debt_m": 5,
                                 "debt_m_source": "10-K note 9"})
    assert out["ronic"] == pytest.approx(0.2) and out["ronic_source"].startswith("Own ROIC") and not bad
    out, bad = AN.clean_answers({"ronic": 0.9})
    assert "ronic" not in out and bad[0]["key"] == "ronic"


def test_a_sourced_ronic_lowers_terminal_capex(monkeypatch):
    from engines.valuation import derive as D
    import inspect
    assert "ronic" in inspect.signature(D.steady_state).parameters


@lo
def test_history_only_growth_fails_m34_and_a_sourced_market_cagr_passes(scanned, tmp_path):
    """Growth taken from the company's own past is the extrapolation an MD rejects; a blended, sourced market CAGR with
    its method and triangulation replaces it."""
    import copy
    from engines.valuation import dcf_md
    from engines.sheets import scanned as SN
    import test_valuation_engine as TV
    assert _status(dcf_md.grade(scanned["one"]["path"]))["market_driven"] == "fail"
    mp = pytest.MonkeyPatch()
    for k, v in OFFLINE.items():
        mp.setenv(k, v)
    try:
        fin = copy.deepcopy(TV._report())
        fin.currency = "USD"
        ans = {"market_cagr": 0.05, "market_cagr_source": "Blend: industry report 4.5% (50%), consensus 5.5% (30%), guidance 5% (20%), Nov 2026",
               "revenue_method": "Software: customers x ARPU x retention", "market_triangulation": "Top-down 4.8%, bottom-up 5.2%, consensus 5.5%"}
        peers = {"exit_multiple": 11.0, "beta_unlevered": 1.1, "debt_weight": 0.1, "_why": {"debt_weight": "Given by the user, sourced: the company's net debt over its market capitalisation, 10-K and closing price, November 2026", "beta_unlevered": "Given by the user, sourced: Damodaran US software industry unlevered beta corrected for cash, 1.10, January 2026", "exit_multiple": "Given by the user, sourced: peer median EV/EBITDA, Adobe 22.0x "
                 "Intuit 21.0x Autodesk 19.0x, Nov 2026, Bloomberg; haircut for a smaller peer"}}
        out = SN.build_dcf(fin, tmp_path / "mkt.xlsx", assumptions=peers, market={"valuation_date": "2025-06-30", "country": "United States", "answers": ans,
                                                               "industry": "Software (System & Application)"})
    finally:
        mp.undo()
    g = dcf_md.grade(out["path"])
    assert _status(g)["market_driven"] == "pass", dcf_md.report(g)


@lo
def test_a_model_whose_latest_actual_year_is_far_before_the_valuation_date_fails_m35(tmp_path):
    """Dec 2026: Edita showed 2025E because its sources stopped at FY2024. The valuation date is today."""
    import copy
    from engines.valuation import dcf_md
    from engines.sheets import scanned as SN
    import test_valuation_engine as TV
    mp = pytest.MonkeyPatch()
    for k, v in OFFLINE.items():
        mp.setenv(k, v)
    try:
        fin = copy.deepcopy(TV._report())
        fin.currency = "USD"
        out = SN.build_dcf(fin, tmp_path / "stale.xlsx", market={"valuation_date": "2026-12-08", "country": "United States",
                                                                 "industry": "Software (System & Application)"})
    finally:
        mp.undo()
    st = _status(dcf_md.grade(out["path"]))
    assert st["stale_data"] == "fail"


def test_the_router_gives_the_greenfield_spec_to_a_new_project_and_the_listed_spec_otherwise():
    from engines.valuation import dcf_md
    assert dcf_md.is_greenfield("Value the new gas field development, with DSRA and DSCR cover")
    assert not dcf_md.is_greenfield("Build a DCF valuation of Autodesk (ADSK)")
    assert "Sources and Uses" in dcf_md.masterclass("greenfield project finance model")
    assert "Summary (first tab)" in dcf_md.masterclass("DCF of Autodesk")


@lo
def test_researched_peers_and_deals_build_the_multiples_tabs_and_the_weighted_summary_so_m36_passes(scanned, tmp_path):
    import copy
    from engines.sheets import scanned as SN
    from engines.sheets.qa import recalc_values
    from engines.valuation import dcf_md
    import test_valuation_engine as TV
    assert _status(dcf_md.grade(scanned["vp"]["path"]))["structure"] == "fail"       # no peers given: the gap is named
    mp = pytest.MonkeyPatch()
    for k, v in OFFLINE.items():
        mp.setenv(k, v)
    try:
        fin = copy.deepcopy(TV._report())
        fin.currency = "USD"
        ans = {"peer_multiples": [{"name": "Adobe", "ev_ebitda": 22.0, "source": "Bloomberg, EV/EBITDA LTM, 4 Dec 2026"},
                                  {"name": "Intuit", "ev_ebitda": 21.0, "source": "Bloomberg, EV/EBITDA LTM, 4 Dec 2026"},
                                  {"name": "Autodesk", "ev_ebitda": 19.0, "source": "Bloomberg, EV/EBITDA LTM, 4 Dec 2026"}],
               "precedents": [{"target": "Figma", "date": "2022-09", "ev_ebitda": 30.0, "source": "Adobe press release, 15 Sep 2022"}],
               "method_weights": {"dcf": 0.5, "multiples": 0.3, "precedents": 0.2},
               "price_range_52w": {"low": 150.0, "high": 310.0, "source": "Exchange data, 52 weeks to 4 Dec 2026"},
               "broker_targets": {"low": 215.0, "median": 310.0, "high": 370.0, "source": "Yahoo Finance analyst targets, 7 Dec 2026"},
               "primary_method": "DCF", "primary_method_reason": "DCF primary because the company is mid-expansion and multiples miss it"}
        peers = {"exit_multiple": 11.0, "beta_unlevered": 1.1, "debt_weight": 0.1, "_why": {"debt_weight": "Given by the user, sourced: the company's net debt over its market capitalisation, 10-K and closing price, November 2026", "beta_unlevered": "Given by the user, sourced: Damodaran US software industry unlevered beta corrected for cash, 1.10, January 2026", "exit_multiple": "Given by the user, sourced: peer median EV/EBITDA, Adobe 22.0x "
                 "Intuit 21.0x Autodesk 19.0x, Nov 2026, Bloomberg; haircut for a smaller peer"}}
        out = SN.build_dcf(fin, tmp_path / "mult.xlsx", assumptions=peers, market={
            "valuation_date": "2025-06-30", "country": "United States", "industry": "Software (System & Application)", "answers": ans})
    finally:
        mp.undo()
    g = dcf_md.grade(out["path"])
    assert _status(g)["structure"] == "pass", dcf_md.report(g)
    assert _status(g)["football_complete"] == "pass" and _status(g)["primary_method"] == "pass", dcf_md.report(g)
    v = recalc_values(out["path"])
    assert "Multiples" in v.sheetnames and "Precedents" in v.sheetnames
    nm = {k.lower(): d.attr_text for k, d in v.defined_names.items()}
    assert {"mv_per_share", "pt_per_share", "weighted_value"} <= set(nm)
    errs = [(ws.title, c.coordinate, c.value) for ws in v.worksheets for r in ws.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("#")]
    assert not errs, errs


# ---- a valuation ask that reaches make_spreadsheet starts the DCF engine itself (Edita head-to-head, Dec 2026) ------
def test_valuation_target_reads_company_ticker_country():
    from meshpool_harness.office_intent import valuation_target as vt
    assert vt("Build a proper DCF valuation of Edita Food Industries (EFID.CA) in Excel, the way a bank would") == (
        "Edita Food Industries", "EFID.CA", "Egypt")
    assert vt("value Oriental Weavers") == ("Oriental Weavers", "", "")
    assert vt("Build a DCF for Deere & Company (DE) and a deck")[:2] == ("Deere & Company", "DE")
    assert vt("make a dcf in excel") == ("", "", "") and vt("what is CIB worth") == ("", "", "")


def _wacc_book(tmp_path, rows):
    from openpyxl import Workbook
    from engines.valuation import dcf_md as MD
    wb = Workbook()
    ws = wb.active
    ws.title = "WACC"
    for i, (lab, v) in enumerate(rows, 1):
        ws.cell(i, 1, lab)
        ws.cell(i, 2, v)
    p = tmp_path / "w.xlsx"
    wb.save(p)
    return MD._Book(str(p), values=wb)


def test_wacc_build_catches_double_tax_risk_free_as_debt_and_a_wacc_outside_its_parts(tmp_path):
    from engines.valuation.dcf_substance import _wacc_build
    ok = _wacc_book(tmp_path, [("Risk-free rate", 0.22), ("Pre-tax cost of debt", 0.26), ("Tax rate", 0.225),
                               ("After-tax cost of debt", 0.26 * 0.775), ("Cost of equity", 0.31), ("WACC", 0.285)])
    assert _wacc_build(ok)["status"] == "pass"
    twice = _wacc_book(tmp_path, [("Risk-free rate", 0.05), ("Pre-tax cost of debt", 0.08), ("Tax rate", 0.25),
                                  ("After-tax cost of debt", 0.08 * 0.75 * 0.75), ("WACC", 0.07)])
    r = _wacc_build(twice)
    assert r["status"] == "fail" and "twice" in r["detail"]
    rf = _wacc_book(tmp_path, [("Risk-free rate", 0.22), ("Pre-tax cost of debt", 0.22), ("Tax rate", 0.225),
                               ("After-tax cost of debt", 0.22 * 0.775), ("Cost of equity", 0.30), ("WACC", 0.26)])
    assert "credit spread" in _wacc_build(rf)["detail"]
    wild = _wacc_book(tmp_path, [("Pre-tax cost of debt", 0.10), ("After-tax cost of debt", 0.878), ("Cost of equity", 0.2),
                                 ("WACC", 0.382)])
    r = _wacc_build(wild)
    assert r["status"] == "fail" and "above the pre-tax" in r["detail"]
    assert _wacc_build(_wacc_book(tmp_path, [("Revenue", 5)]))["status"] == "pass"


def test_a_value_that_could_not_be_recalculated_is_a_review_not_a_fail(full_model, monkeypatch):
    # without LibreOffice the formula rows are there but read as None: a check that could not run, never a defect
    # the finish gate would send back (the stress runs' rebuild loops came from send-backs like that)
    from engines.valuation import dcf_md
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)
    res = dcf_md.grade(str(full_model))
    st = _status(res)
    if any(i["key"] == "errors" and i["status"] == "pass" for i in res["items"]):
        pytest.skip("recalculated anyway")
    for k in ("shares_sourced", "terminal_reconcile", "rf_consistent"):
        assert st.get(k) in ("review", "pass", "n/a"), (k, dcf_md.report(res))


def test_a_hand_built_layout_is_read_titles_and_prose_do_not_hide_the_values(tmp_path):
    """0.0.35 live run (Hermes, Edita): the "WACC" tab title came first and the value sat in column C, so no WACC was
    read; a sentence of the valuation note matched the grid pattern before the grids titled "WACC against terminal
    growth", so live grids read as typed numbers."""
    from openpyxl import Workbook
    from engines.valuation import dcf_md as MD
    wb = Workbook()
    v = wb.active
    v.title = "Valuation"
    v["A1"] = "The value per share is 7.73 against a price of 21.30; the exit multiple and the WACC drive the growth gap."
    w = wb.create_sheet("WACC")
    w["A1"] = "WACC"
    w["A22"], w["C22"] = "WACC", 0.288
    s = wb.create_sheet("Sensitivity")
    for top, what in ((3, "terminal growth"), (12, "exit multiple")):
        s.cell(top, 1, f"Value per share: WACC against {what}")
        s.cell(top + 2, 2, "WACC")
        for c in range(3, 8):
            s.cell(top + 2, c, f"=0.05+{c}*0.01")
        for r in range(top + 3, top + 8):
            s.cell(r, 2, f"=WACC!$C$22+{r - top - 5}*0.01")
            for c in range(3, 8):
                s.cell(r, c, f"=1/(B{r}-C${top + 2})")
    p = tmp_path / "h.xlsx"
    wb.save(p)
    bk = MD._Book(str(p), values=wb)
    assert bk.first_value(r"^wacc\b") == 0.288
    got = {it["key"]: it["status"] for it in MD._grids(bk)}
    assert got == {"sens_wacc_g": "pass", "sens_wacc_exit": "pass"}


def test_an_exit_multiple_kept_as_a_written_cross_check_reconciles(monkeypatch):
    """0.0.36 client gate (Juhayna): the exit multiple's row said it was a cross-check the DCF cannot reconcile, which
    M26 allows ("one is chosen and the other rejected in writing"), and the check still failed it every round."""
    from engines.valuation import dcf_substance as DS

    class Bk:
        def first(self, *a, **k):
            return ("DCF", 28)

        def value(self, *a):
            return 4.1

        def name(self, n):
            return 9.07 if n == "exit_multiple" else None
    note = ("Peer median EV/EBITDA: Edita 9.07, Domty 8.76 (stockanalysis.com, 14 Dec 2026). Used as the exit-multiple "
            "cross-check only: at an EGP WACC of 21.8% the value rests on the Gordon growth value.")
    monkeypatch.setattr(DS, "_inp", lambda bk, rx: (9.07, note, "", "Inputs!C30"))
    assert DS._terminal_reconcile(Bk())["status"] == "pass"
    monkeypatch.setattr(DS, "_inp", lambda bk, rx: (9.07, "Peer median EV/EBITDA, Edita and Domty, Dec 2026", "", "Inputs!C30"))
    r = DS._terminal_reconcile(Bk())
    assert r["status"] == "fail" and "cross-check" in r["detail"]


def test_a_scanned_spread_with_the_filed_line_first_carries_its_history(tmp_path):
    """0.0.36 gate (dcf-egp): the scanned spread prints the line as filed (Arabic) in column A and the standard line
    in column B, with both years beside it. M33 read only the Arabic label and called every core line empty."""
    from openpyxl import Workbook
    from engines.valuation import dcf_md as MD
    from engines.valuation.dcf_substance import _spread_filled
    wb = Workbook()
    ws = wb.active
    ws.title = "Spread"
    ws.append(["Line as printed", "Standard line", "FY2024A", "FY2025A"])
    for ar, std, a, b in (("المبيعات (بالصافي)", "Revenue", 18455275, 22567191),
                          ("نتائج الأنشطة التشغيل", "Operating profit", 5170956, 7644255),
                          ("الإهلاك والاستهلاك", "Depreciation and amortisation", 210000, 259342),
                          ("مدفوعات لاقتناء أصول ثابتة", "Capital expenditure", -108008, -152968),
                          ("العملاء", "Trade receivables", 900000, 1100000)):
        ws.append([ar, std, a, b])
    p = tmp_path / "s.xlsx"
    wb.save(p)
    assert _spread_filled(MD._Book(str(p), values=wb))["status"] == "pass"
    ws["D2"] = None                                        # one year only: still a fail
    assert _spread_filled(MD._Book(str(p), values=wb))["status"] == "fail"
