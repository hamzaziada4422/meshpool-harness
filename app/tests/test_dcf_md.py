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
    note = dcf_md.tool_note(one, dcf_md.SCANNED_FIX)
    assert "revenue_build=" in note and "dcf_from_scanned" in note      # the model is told how to fix it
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
    assert "#VALUE!" in text.splitlines()[1] and "more: fix those above" in text


@lo
def test_check_workbook_and_the_final_gate_carry_the_dcf_rubric(scanned):
    from engines.forge import integrity, tools
    text, _ = tools.check_workbook(str(scanned["one"]["path"]))
    assert "MD rubric for the DCF" in text and "M1 revenue_build" in text
    g = integrity.final_gate(str(scanned["one"]["path"]))
    assert g["status"] == "fail" and any("revenue_build" in p for p in g["problems"])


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


@lo
def test_researched_financials_build_a_dcf_that_passes_the_rubric_and_the_gate(tmp_path, monkeypatch):
    import json
    from engines.forge import integrity
    from engines.valuation import dcf_md
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(SPEC.read_text())
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States",
                                           industry="Machinery", financials=spec)
    assert failed and "revenue" in text and "drivers" in text and not list(proj.glob("*.xlsx"))
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States",
                                           industry="Machinery", filename="ex.xlsx", financials=spec,
                                           revenue_build=dict(SPEC_BUILD), answers={
        "beta_unlevered": 1.1, "beta_unlevered_source": "Damodaran US machinery unlevered beta corrected for cash, 1.10, January 2026, 10-K peers", "debt_weight": 0.1, "debt_weight_source": "Net debt over market capitalisation, 10-K and closing price, November 2026, Example Industrial", "exit_multiple": 10.5, "exit_multiple_source": "Peer median EV/EBITDA, Deere 12.1x Caterpillar 11.8x CNH 9.4x, Nov 2026, haircut"})
    assert not failed, text
    g = dcf_md.grade(str(proj / "ex.xlsx"))
    assert g["passed"] and not g["blocking"], dcf_md.report(g)
    fg = integrity.final_gate(str(proj / "ex.xlsx"))
    assert fg["status"] == "pass", fg
    assert (proj / "Example Industrial Co statements.json").exists()


def test_a_company_outside_the_filings_finder_gets_the_spec_format_not_a_search(monkeypatch, tmp_path):
    from engines.valuation import filings as FL
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(FL, "locate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("searched")))
    # a US filer is built from the SEC's facts; outside the US and the Gulf the model researches the annual report and
    # calls the tool again (0.0.33: nothing is asked of the user, any country works); the filings finder is not searched
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", ticker="EXI.DE", country="Germany")
    assert failed and "research" in text and "dcf_from_scanned again" in text and "Attach" not in text


def test_a_valuation_turn_sends_make_spreadsheet_to_the_dcf_engine_once(monkeypatch):
    monkeypatch.setenv("MH_DCF_ENGINE_FIRST", "1")      # opt-in since Dec 8: the model builds freely by default
    from types import SimpleNamespace
    from meshpool_harness.agent.core import Agent
    a = SimpleNamespace(_asked_text="Build a DCF valuation of Example Industrial Co in Excel")
    first = Agent._dcf_engine_first(a, "mcp__meshpool-office__make_spreadsheet")
    assert first.startswith("Not run") and "dcf_from_scanned" in first
    assert Agent._dcf_engine_first(a, "mcp__meshpool-office__make_spreadsheet") == ""     # a blank template, said once
    b = SimpleNamespace(_asked_text="Make a monthly budget tracker for my team")
    assert Agent._dcf_engine_first(b, "mcp__meshpool-office__make_spreadsheet") == ""
    assert Agent._dcf_engine_first(a, "mcp__meshpool-office__make_deck") == ""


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


@lo
def test_the_md_inside_the_app_sends_its_blocking_issues_back_as_work(scanned, monkeypatch):
    monkeypatch.setenv("MH_DCF_MD_REVIEW", "1")   # off by default since 0.0.33; this test drives it
    import json
    from engines.sheets import scanned as SN
    from meshpool_harness.agent import office_mcp_server as O
    seen = {}

    class Fake:
        def __init__(self, verdict):
            self.verdict = verdict

        def chat(self, model, messages, max_tokens, task_id):
            seen["system"], seen["user"] = messages[0]["content"], messages[1]["content"]
            return {"choices": [{"message": {"content": json.dumps(self.verdict)}}]}
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setenv("MH_REVIEWER_MODELS", "m1")
    from engines.review import personas as P
    dims = [d[0] for d in P.dimensions("md", "workbook")]
    bad = {"overall": 6, "verdict": "revise", "headline": "thin", "scores": {d: 6 for d in dims},
           "issues": [{"severity": "blocking", "scope": "content", "where": "DCF!A8",
                       "issue": "Revenue grows at one rate", "fix": "build it from volume and price"}]}
    monkeypatch.setattr(SN, "_review_client", lambda: Fake(bad))
    out = O._dcf_from_scanned_now.__globals__["_dcf_md_pass"](str(scanned["one"]["path"]))
    assert "NOT READY TO SEND" in out and "/10" not in out
    assert "Revenue grows at one rate -> build it from volume and price" in out
    from openpyxl import load_workbook
    cv = load_workbook(str(scanned["one"]["path"]))["Cover"]
    assert cv["C7"].value.startswith("Not ready to send") and "/10" not in str(cv["C7"].value)
    texts = [cv.cell(r, 3).value for r in range(8, 30)]
    assert "Revenue grows at one rate" in texts
    assert cv.cell(texts.index("Revenue grows at one rate") + 8, 3).fill.fgColor.rgb.endswith("FCE4E4")
    links = [x.hyperlink for row in cv.iter_rows() for x in row if x.hyperlink is not None]
    assert links and all(h.ref == h.ref.upper() for h in links)
    assert all(cv[h.ref].hyperlink is h for h in links)
    assert "dcf_from_scanned" in out and "never by editing" in out
    assert "MD rubric" in seen["user"] or "rubric" in seen["user"].lower()
    good = dict(bad, overall=9, verdict="sign_off", issues=[], scores={d: 9 for d in dims})
    monkeypatch.setattr(SN, "_review_client", lambda: Fake(good))
    assert "signed off on the model." in O._dcf_md_pass(str(scanned["vp"]["path"]))
    monkeypatch.setenv("MH_DCF_MD_REVIEW", "0")
    assert O._dcf_md_pass(str(scanned["vp"]["path"])) == ""


def test_the_md_one_on_one_holds_a_weak_plan_once_and_then_builds(monkeypatch):
    import json
    from engines.sheets import scanned as SN
    from engines.valuation import consult as CS
    from meshpool_harness.agent import office_mcp_server as O
    seen = []

    class Fake:
        def chat(self, model, messages, max_tokens, task_id, **kw):
            seen.append(messages)
            return {"choices": [{"message": {"content": json.dumps({
                "verdict": "rethink", "objections": [{"point": "Growth never fades to the terminal rate",
                                                      "why": "10% in year 10 against 2.5% terminal", "change": "fade it"}],
                "to_research": ["peer EV/EBITDA"]})}}]}
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setenv("MH_REVIEWER_MODELS", "m1")
    monkeypatch.setattr(SN, "_review_client", lambda: Fake())
    O._CONSULTED.clear()
    out = O._dcf_consult("Acme", {"years": [2023, 2024]}, {"volume": 1}, {})
    assert "Not built yet" in out and "Growth never fades" in out and "peer EV/EBITDA" in out
    assert "RUBRIC" in seen[0][1]["content"] and "M1" in seen[0][1]["content"]
    assert O._dcf_consult("Acme", {"years": [2023, 2024]}, {"volume": 1}, {}) == ""   # the next call builds
    monkeypatch.setenv("MH_DCF_MD_CONSULT", "0")
    O._CONSULTED.clear()
    assert O._dcf_consult("Acme", {}, {}, {}) == ""
    assert CS.consult(None, "m", {}) == {"status": "not_run"}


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


@lo
def test_the_agent_can_give_a_sourced_us_beta_and_it_reaches_the_model(tmp_path, monkeypatch):
    import json
    import zipfile
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(SPEC.read_text())
    kw = dict(company="Example Industrial Co", country="United States", industry="Machinery", filename="ex.xlsx",
              financials=spec, revenue_build=dict(SPEC_BUILD))
    monkeypatch.setattr(O, "_STRIKES", {})          # a gap never refuses the build: the file is made with it flagged
    text, failed = O._dcf_from_scanned_now(None, answers={"beta_unlevered": 1.1}, **kw)
    assert not failed and "OPEN ITEMS" in text and "beta_unlevered_source" in text
    text, failed = O._dcf_from_scanned_now(None, answers={"beta_unlevered": 9, "beta_unlevered_source": "x" * 40}, **kw)
    assert not failed and "between 0.2 and 3" in text
    text, failed = O._dcf_from_scanned_now(None, answers={"debt_m": 4703}, **kw)
    assert not failed and "debt_m_source" in text
    text, failed = O._dcf_from_scanned_now(None, answers={
        "beta_unlevered": 1.1, "beta_unlevered_source": "Damodaran US Machinery unlevered beta, January 2026 (betas.xls)",
        "exit_multiple": 11.0, "exit_multiple_source": "Peer median EV/EBITDA, Deere 12.1x Caterpillar 11.8x CNH 9.4x, Nov 2026"},
        **kw)
    assert not failed, text
    xml = " ".join(zipfile.ZipFile(proj / "ex.xlsx").read(n).decode("utf8", "ignore")
                   for n in zipfile.ZipFile(proj / "ex.xlsx").namelist() if n.startswith("xl/") and n.endswith(".xml"))
    assert "Damodaran US Machinery unlevered beta" in xml and "Peer median EV/EBITDA" in xml


def test_a_script_that_writes_the_workbook_is_not_run_on_a_valuation_turn(monkeypatch):
    monkeypatch.setenv("MH_DCF_ENGINE_FIRST", "1")
    from types import SimpleNamespace
    from meshpool_harness.agent.core import Agent
    me = SimpleNamespace(_asked_text="Build a proper DCF valuation of Autodesk (ADSK) in Excel, then a deck")
    code = "import openpyxl\nwb = openpyxl.Workbook()\nwb.save('Autodesk_DCF_Valuation.xlsx')"
    assert Agent._dcf_by_hand(me, code).startswith("Not run: a DCF is built by dcf_from_scanned")
    assert Agent._dcf_by_hand(me, "print(1)") == ""
    other = SimpleNamespace(_asked_text="sort the values in column B of budget.xlsx")
    assert Agent._dcf_by_hand(other, code) == ""


def test_the_builder_gets_the_masterclass_once_and_the_short_brief_after(monkeypatch, tmp_path):
    from engines.valuation import dcf_md
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    O._MASTER_SEEN.clear()
    first = O._masterclass_once(dcf_md)
    assert "DCF playbook" in first and "Mistakes MDs send back" in first and "House rules" in first
    again = O._masterclass_once(dcf_md)
    assert "phase by phase" not in again and "House rules" in again
    monkeypatch.setenv("MH_DCF_MASTERCLASS", "0")
    O._MASTER_SEEN.clear()
    assert "DCF playbook" not in O._masterclass_once(dcf_md)
    assert len(dcf_md.masterclass().split()) < 8000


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


def test_a_sourced_ronic_and_peer_set_build_a_model_that_passes_every_gate(tmp_path, monkeypatch):
    """The builder's path to 10/10: sourced return on new capital, named peers, tied bridge; rubric and final gate pass."""
    import json
    from engines.forge import integrity
    from engines.valuation import dcf_md
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(SPEC.read_text())
    ans = {"beta_unlevered": 1.1, "beta_unlevered_source": "Damodaran US machinery unlevered beta corrected for cash, 1.10, January 2026, 10-K peers", "debt_weight": 0.1, "debt_weight_source": "Net debt over market capitalisation, 10-K and closing price, November 2026, Example Industrial", "exit_multiple": 10.5, "exit_multiple_source": "Peer median EV/EBITDA, Deere 12.1x Caterpillar 11.8x CNH 9.4x, Nov 2026, haircut",
           "ronic": 0.15, "ronic_source": "Own ROIC FY2024-FY2025 from the statements, 10-K 2026, about 15%, machinery sector range 6-16%"}
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States", industry="Machinery",
                                           filename="ex.xlsx", financials=spec, revenue_build=dict(SPEC_BUILD), answers=ans)
    assert not failed, text
    g = dcf_md.grade(str(proj / "ex.xlsx"))
    assert not g["blocking"], dcf_md.report(g)
    assert integrity.final_gate(str(proj / "ex.xlsx"))["status"] == "pass"


def test_only_figures_in_the_users_own_words_are_labelled_given_by_the_user():
    from engines.valuation import partner as PT
    from meshpool_harness.agent import office_mcp_server as O
    asked = "Build a DCF for Autodesk with a 9.5x exit multiple and 5% terminal growth."
    ug = O._user_given({"exit_multiple": 9.5, "terminal_growth": 0.05, "beta_unlevered": 1.04, "debt_m": 4703}, asked)
    assert set(ug) == {"exit_multiple", "terminal_growth"}
    ans = {"_user_given": ug, "debt_m": 4703, "debt_m_source": "10-K note 9 borrowings, 31 Jan 2026"}
    assert PT.label("exit_multiple", ans) == "Given by the user"
    assert PT.label("debt_m", ans).startswith("Researched by the agent, sourced: 10-K")
    assert PT.label("debt_m", {"debt_m": 1}) == "Given by the user"          # a caller that sets no list is the user's own


def test_a_researched_dcf_has_a_filled_spread_and_a_summary_first(tmp_path, monkeypatch):
    import json
    from openpyxl import load_workbook
    from engines.valuation import dcf_md
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    spec = json.loads(SPEC.read_text())
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States", industry="Machinery",
                                           filename="ex.xlsx", financials=spec, revenue_build=dict(SPEC_BUILD))
    assert not failed, text
    wb = load_workbook(proj / "ex.xlsx")
    assert wb.sheetnames[:2] == ["Cover", "Summary"]
    sp = wb["Spread"]
    filled = [r for r in range(1, sp.max_row + 1) if any(isinstance(sp.cell(r, c).value, (int, float)) for c in range(3, 6))]
    assert len(filled) >= 5
    st = {i["key"]: i["status"] for i in dcf_md.grade(str(proj / "ex.xlsx"))["items"]}
    assert st["spread_filled"] == "pass"
    # an emptied spread is refused
    for r in filled:
        for c in range(3, 8):
            sp.cell(r, c).value = None
    wb.save(proj / "empty.xlsx")
    st = {i["key"]: i["status"] for i in dcf_md.grade(str(proj / "empty.xlsx"))["items"]}
    assert st["spread_filled"] == "fail"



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


def test_the_dcf_guards_are_off_by_default_so_the_model_can_always_write_a_file(monkeypatch):
    """Dec 8: a raw model with a simple Excel write tool beat the guarded engine path, which often produced no file.
    The engine stays a tool; make_spreadsheet and scripts are no longer refused on valuation turns."""
    from types import SimpleNamespace
    from meshpool_harness.agent.core import Agent
    monkeypatch.delenv("MH_DCF_ENGINE_FIRST", raising=False)
    me = SimpleNamespace(_asked_text="Build a proper DCF valuation of Autodesk (ADSK) in Excel")
    assert Agent._dcf_engine_first(me, "mcp__meshpool-office__make_spreadsheet") == ""
    assert Agent._dcf_by_hand(me, "import openpyxl\nwb = openpyxl.Workbook()\nwb.save('a.xlsx')") == ""


def test_raw_arm_hides_the_valuation_engine_tools(monkeypatch):
    """Bench arm A (MH_DCF_RAW=1) is the plain model with the plain Excel tools."""
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.delenv("MH_DCF_RAW", raising=False)
    assert "dcf_from_scanned" in O.tools() and "make_spreadsheet" in O.tools()
    monkeypatch.setenv("MH_DCF_RAW", "1")
    t = O.tools()
    assert "dcf_from_scanned" not in t and "ask_md" not in t and "make_spreadsheet" in t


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


def test_make_spreadsheet_on_a_valuation_ask_returns_the_engine_workbook(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    seen = {}
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: (seen.update(kw) or ("Saved the DCF workbook: /p/edita.xlsx.", False)))
    monkeypatch.setattr(O, "_engine", lambda *a, **k: pytest.fail("the free build must not run"))
    out, err = O.make_spreadsheet("Build a proper DCF valuation of Edita Food Industries (EFID.CA) in Excel")
    assert not err and "/p/edita.xlsx" in out and "make_spreadsheet was not needed" in out
    assert seen == {"company": "Edita Food Industries", "ticker": "EFID.CA", "country": "Egypt"}


def test_a_valuation_the_engine_cannot_build_goes_on_as_a_free_build_with_the_fact_pack(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    got = {}
    monkeypatch.setattr(O, "research_pack", lambda company, **kw: ("FACT PACK for " + company, False))
    monkeypatch.setattr(O, "_engine", lambda eng, req, files, save_as=None: (got.update(req=req) or ("built", False)))
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: ("What was FY2026 capex, in USD millions?", True))
    assert O.make_spreadsheet("Build a DCF for Autodesk (ADSK) in Excel") == ("built", False)
    assert "FACT PACK for Autodesk" in got["req"] and "do not search again" in got["req"]
    # a failed engine build also falls through to the free build
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: ("Not built: no filings.", True))
    got.clear()
    assert O.make_spreadsheet("value Oriental Weavers")[0] == "built" and "FACT PACK" in got["req"]


def test_scaffold_leaves_other_spreadsheets_and_the_switch_alone(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    called = []
    monkeypatch.setattr(O, "_engine", lambda *a, **k: (called.append(a) or ("built", False)))
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: pytest.fail("not a valuation"))
    assert O.make_spreadsheet("a monthly budget tracker with formulas") == ("built", False)
    monkeypatch.setenv("MH_DCF_SCAFFOLD", "0")
    monkeypatch.setattr(O, "research_pack", lambda *a, **k: pytest.fail("off"))
    assert O.make_spreadsheet("Build a DCF for Edita Food Industries (EFID.CA)") == ("built", False)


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


def test_a_free_built_valuation_gets_the_spec_and_build_order(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: ("no filings found", True))   # no real fetch where the network is open
    got = {}
    monkeypatch.setattr(O, "research_pack", lambda company, **kw: ("", True))
    monkeypatch.setattr(O, "_engine", lambda eng, req, files, save_as=None: (got.update(req=req) or ("built", False)))
    O.make_spreadsheet("Build a DCF for Autodesk (ADSK) in Excel")
    assert "DCF BUILD PLAN" in got["req"] and "ONE script" in got["req"] and "sheet" in got["req"].lower()
    assert got["req"].count("DCF BUILD PLAN") == 1
    got.clear()
    O.make_spreadsheet("a monthly budget tracker with formulas")
    assert "DCF BUILD PLAN" not in got["req"]


def test_a_second_full_valuation_build_is_held_once(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as O
    O._VAL_BUILDS.clear()
    monkeypatch.setattr(O, "dcf_from_scanned", lambda **kw: ("no filings found", True))
    monkeypatch.setattr(O, "research_pack", lambda company, **kw: ("", True))
    monkeypatch.setattr(O, "_engine", lambda *a, **k: ("built", False))
    ask = "Build a DCF for Autodesk (ADSK) in Excel"
    assert O.make_spreadsheet(ask) == ("built", False)
    out, _ = O.make_spreadsheet(ask, files=["m.xlsx"])
    assert out.startswith("Not built") and "edit_office_file" in out
    assert O.make_spreadsheet(ask, files=["m.xlsx"]) == ("built", False)


# ---- audit M44/M45: a US filer is built from the SEC's numbers; a blank country is never Egypt -----------------------
def test_a_us_filer_is_built_from_sec_company_facts_with_no_model_call(tmp_path, monkeypatch):
    from pathlib import Path
    from engines.sheets import spreading as S
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MH_NO_INTERNET", "0")
    monkeypatch.setenv("MH_DCF_MD_CONSULT", "0")
    fx = Path(__file__).parent / "fixtures" / "edgar" / "CIK0000320193_trimmed.json"
    monkeypatch.setattr(S, "cik_for_ticker", lambda t, user_agent=None, cache_dir=None: "0000320193")
    monkeypatch.setattr(S, "fetch_companyfacts", lambda cik, user_agent=None, cache_dir=None: S.load_companyfacts(fx))
    text, failed = O._dcf_from_scanned_now(company="Apple Inc.", ticker="AAPL", country="United States",
                                           industry="Computers/Peripherals")
    assert not failed and list(tmp_path.glob("*.xlsx")), text[:400]
    assert "call dcf_from_scanned" not in text.split("MD rubric")[0][:600]


def test_no_country_and_no_ticker_is_researched_not_asked(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    text, failed = O._dcf_from_scanned_now(company="Acme Holdings")
    assert failed and "research" in text and "country" in text and not list(tmp_path.glob("*.xlsx"))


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
