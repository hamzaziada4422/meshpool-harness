"""Workbook truth (engines/sheets/truth.py): a financial model must be right, not just pass its own checks.

Each adversarial case below is a workbook that the earlier gates accepted (its own Checks tab green, no typed-number
rule tripped) and that the new rules refuse. `legacy()` is the earlier gate: the engine's workbook QA and the forge
workbook rules with the truth rules switched off. `gate()` is the gate as it is now."""
import copy
import shutil
import sys
import warnings
from pathlib import Path

import pytest
from openpyxl import load_workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
warnings.filterwarnings("ignore")

from engines.forge.validate_xlsx import validate  # noqa: E402
from engines.sheets import qa, truth  # noqa: E402
from engines.sheets import recipe_deal as R  # noqa: E402

HAS_LO = shutil.which("soffice") is not None or shutil.which("libreoffice") is not None
lo = pytest.mark.skipif(not HAS_LO, reason="LibreOffice needed for recalculation")
BLUE = Font(name="Calibri", color="000000FF")
BOLD = Font(name="Calibri", bold=True)


@pytest.fixture(autouse=True)
def _soffice(monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")


def gate(path):
    """(engine QA issue names, forge workbook rule failures that are errors) with every rule on."""
    q = qa.check(str(path))
    v = validate(str(path))
    errs = {(f["rule"], f["check"]) for f in v["failures"] if f["status"] == "fail" and f["severity"] == "error"}
    return {i["check"] for i in q["issues"]}, errs, q, v


def legacy(path, monkeypatch):
    """The gate before the truth rules: the same two checks with them switched off."""
    with monkeypatch.context() as m:
        m.setattr(truth, "findings", lambda *a, **k: {"findings": [], "compared": 0})
        q = qa.check(str(path), allow_hardcoded=True)        # what the engine passed for a model
        v = validate(str(path))
    errs = {(f["rule"], f["check"]) for f in v["failures"] if f["status"] == "fail" and f["severity"] == "error"}
    return {i["check"] for i in q["issues"]}, errs


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    import test_sheets_finance as F
    import test_sheets_statements as S
    d = tmp_path_factory.mktemp("truth")
    F.build(d / "dcf.xlsx")
    S.build_model(d / "stm.xlsx")
    import test_deal_structure as D
    res = R.build_from(copy.deepcopy(D.BASE), d, name="lbo.xlsx")
    return {"dir": d, "dcf": d / "dcf.xlsx", "stm": d / "stm.xlsx", "lbo": Path(res["path"])}


def edit(src, dst, fn):
    wb = load_workbook(src)
    fn(wb)
    wb.save(dst)
    return dst


def named_cell(wb, name):
    sh, _, cell = str(wb.defined_names[name].attr_text).rpartition("!")
    return wb[sh.strip("'")][cell.replace("$", "")]


# ------------------------------------------------------------------------------------------ honest models stay clean
@lo
@pytest.mark.parametrize("kind", ["dcf", "stm", "lbo"])
def test_honest_models_pass_every_rule_and_were_really_recomputed(models, kind):
    from engines.sheets.qa import recalc_values
    p = models[kind]
    r = truth.findings(load_workbook(p), recalc_values(str(p)), str(p))
    assert r["findings"] == []
    assert r["compared"] >= 6                       # headline figures were worked out again, not skipped


@lo
def test_the_base_lbo_still_reads_22_2_percent_and_2_73x(models):
    from engines.sheets.qa import recalc_values
    v = recalc_values(str(models["lbo"]))
    assert v["LBO"]["B53"].value == pytest.approx(0.222, abs=5e-4)
    assert v["LBO"]["B51"].value == pytest.approx(2.73, abs=5e-3)


def test_the_lbo_reference_matches_the_independent_deal_in_the_deal_tests():
    import test_deal_structure as D
    i = {"revenue_ltm": 500, "margin_ltm": .2, "growth_first": .08, "growth_last": .04, "margin_last": .24,
         "da_pct": .03, "capex_pct": .035, "nwc_pct": .1, "tax_rate": .25, "lbo_entry_multiple": 10,
         "lbo_fees_pct": .025, "lbo_exit_multiple": 10, "term_loan_b_x": 4, "term_loan_b_rate": .09,
         "term_loan_b_amort": .01, "senior_notes_x": 1.5, "senior_notes_rate": .11, "senior_notes_amort": 0,
         "min_cash": 0, "revolver_limit": 0, "revolver_rate": .08, "pik_x": 0, "pik_rate": .12, "recap_year": 0,
         "recap_amount": 0}
    irr, moic, xeq, eq, _ = D.ref()
    mine = truth.lbo_reference(i, 5)
    assert mine["irr"] == pytest.approx(irr, abs=1e-9) and mine["moic"] == pytest.approx(moic, abs=1e-9)
    # a revolver, PIK notes and a dividend recap: the same code path, still the deal tests' answer
    i.update(min_cash=20, revolver_limit=60, pik_x=0.5, recap_year=3, recap_amount=40)
    irr2, moic2, *_ = D.ref(min_cash=20, rev_limit=60, pik_x=0.5, recap_year=3, recap_amt=40)
    mine = truth.lbo_reference(i, 5)
    assert mine["irr"] == pytest.approx(irr2, abs=1e-7) and mine["moic"] == pytest.approx(moic2, abs=1e-9)


# ------------------------------------------------------------------------------------------ adversarial cases
@lo
def test_a_typed_bold_enterprise_value_on_the_dcf(models, tmp_path, monkeypatch):
    """Bold hid a typed number from the sheets QA, and the DCF tab was not even a calculation sheet to it."""
    def f(wb):
        c = named_cell(wb, "dcf_ev")
        c.value = 1234.5                              # typed, not calculated
        c.font = BOLD
    p = edit(models["dcf"], tmp_path / "dcf_typed_ev.xlsx", f)
    q_old, v_old = legacy(p, monkeypatch)
    assert "hardcoded_output" not in q_old and "hardcoded_number" not in q_old     # the old engine QA said nothing
    checks, errs, q, v = gate(p)
    assert "hardcoded_output" in checks and ("X1", "hardcoded_output") in errs
    msg = " ".join(i["detail"] for i in q["issues"])
    assert "enterprise value" in msg.lower() or "'dcf_ev'" in msg and ("recomputed from your inputs" in msg)


@lo
def test_a_typed_bold_figure_on_a_calculation_sheet_is_no_longer_exempt(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Calc"
    ws["A1"], ws["B1"] = "Revenue", "=Inputs!B1*2"
    ws["A2"], ws["B2"] = "Total", 99
    ws["B2"].font = BOLD
    wb.create_sheet("Inputs")["B1"] = 5
    wb.save(tmp_path / "bold.xlsx")
    assert "hardcoded_number" in {i["check"] for i in qa.check(str(tmp_path / "bold.xlsx"))["issues"]}


@lo
def test_a_balance_sheet_plug_under_another_name(models, tmp_path, monkeypatch):
    """'Other current liabilities' = assets less everything else: it balances, and no label says plug."""
    def f(wb):
        ws = wb["Model"]
        for col in "CDEFG":
            ws[f"{col}85"] = f"={col}83-{col}84-{col}86-{col}87-{col}88-{col}90"
    p = edit(models["stm"], tmp_path / "plug.xlsx", f)
    q_old, v_old = legacy(p, monkeypatch)
    assert not [e for e in v_old if e[0] == "X3"]                         # the label rule saw nothing wrong
    checks, errs, q, v = gate(p)
    assert "plug_line" in checks and ("X3", "plug_line") in errs
    assert "Other current liabilities" in " ".join(i["detail"] for i in q["issues"] if i["check"] == "plug_line")


@lo
def test_total_equity_defined_as_assets_less_liabilities(models, tmp_path):
    def f(wb):
        ws = wb["Model"]
        for col in "CDEFG":
            ws[f"{col}90"] = f"={col}83-{col}89"
    p = edit(models["stm"], tmp_path / "eq.xlsx", f)
    assert "plug_total" in gate(p)[0]


@lo
def test_a_check_that_cannot_fail(models, tmp_path, monkeypatch):
    """=IF(ABS(d)<1E+12,"OK") on the balance sheet check, while the sheet is out of balance."""
    def f(wb):
        wb["Model"]["D79"] = "=D38+25"                    # inventory $25m above its schedule: assets out of balance
        wb["Checks"]["C5"] = '=IF(ABS(B5)<1E+12,"OK")'
    p = edit(models["stm"], tmp_path / "hollow.xlsx", f)
    q_old, v_old = legacy(p, monkeypatch)
    assert "check_not_tying" not in q_old and "check_cannot_fail" not in q_old     # the Checks tab read OK
    checks, errs, q, v = gate(p)
    assert "check_cannot_fail" in checks and ("X12", "check_cannot_fail") in errs
    assert ("X3", "bs_imbalance") in errs or "bs_imbalance" in checks      # and the imbalance itself is now named


@lo
def test_loose_and_self_referencing_checks(models, tmp_path):
    def f(wb):
        wb["Checks"]["I3"] = 5000                         # tolerance of $5bn on a model of a few $bn of assets
        wb["Checks"]["B9"] = "=DCF!D67-DCF!D67"
    p = edit(models["stm"], tmp_path / "loose.xlsx", f)
    checks, errs, q, v = gate(p)
    assert "check_self" in checks
    assert any(w["check"] in ("check_tolerance_loose",) for w in q["warnings"]) or "check_cannot_fail" in checks


@lo
def test_an_lbo_irr_overwritten_with_25_percent(models, tmp_path, monkeypatch):
    """The IRR typed in blue, and the four grid cells that the Checks tab compares it with typed the same."""
    def f(wb):
        for sh, ref in (("LBO", "B53"), ("Returns", "D7"), ("Returns", "D23"), ("Returns", "D32"),
                        ("Returns", "D39")):
            c = wb[sh][ref]
            c.value = 0.25
            c.font = BLUE
    p = edit(models["lbo"], tmp_path / "irr.xlsx", f)
    q_old, v_old = legacy(p, monkeypatch)
    assert not q_old and not v_old                                          # accepted: every check still ties
    checks, errs, q, v = gate(p)
    assert "recompute_mismatch" in checks and ("X7", "recompute_mismatch") in errs
    detail = " ".join(i["detail"] for i in q["issues"] if i["check"] == "recompute_mismatch")
    assert "sponsor IRR" in detail and "25.00%" in detail and "recomputed from your inputs it is 22" in detail


@lo
def test_a_comps_multiple_typed_over_a_formula(models, tmp_path, monkeypatch):
    def f(wb):
        c = wb["Comps"]["K5"]                             # Alpha's EV / EBITDA
        c.value = 7.5
        c.font = BLUE
    p = edit(models["dcf"], tmp_path / "comps.xlsx", f)
    q_old, v_old = legacy(p, monkeypatch)
    assert not [e for e in v_old if e[0] in ("X1", "X7")]
    checks, errs, q, v = gate(p)
    assert "recompute_mismatch" in checks and ("X7", "recompute_mismatch") in errs
    detail = " ".join(i["detail"] for i in q["issues"] if i["check"] == "recompute_mismatch")
    assert "Alpha" in detail and "7.50x" in detail


@lo
def test_a_dcf_with_a_wrong_wacc_formula(models, tmp_path):
    def f(wb):
        c = named_cell(wb, "dcf_wacc")
        c.value = "=0.07"                                 # a formula, but not the build-up
    p = edit(models["dcf"], tmp_path / "wacc.xlsx", f)
    checks, errs, q, v = gate(p)
    assert "recompute_mismatch" in checks
    assert any("WACC" in i["detail"] for i in q["issues"])


@lo
def test_the_table_gate_leaves_data_tables_alone(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Price list"
    ws.append(["Item", "Qty", "Price", "Total"])
    for i in range(2, 6):
        ws.append([f"Item {i}", i, 10 + i, f"=B{i}*C{i}"])
    wb.save(tmp_path / "t.xlsx")
    assert qa.check(str(tmp_path / "t.xlsx"), allow_hardcoded=True)["issues"] == []


def test_the_plain_message_names_both_figures():
    c = truth._Cmp()
    c.add("DCF!B41", "enterprise value", "the DCF tab", 812.0, 798.0, "$")
    assert c.out[0]["detail"].startswith("The enterprise value on the DCF tab is $812.0m; recomputed from your "
                                         "inputs it is $798.0m")
