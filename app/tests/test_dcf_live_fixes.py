"""Failures of the live DCF run (Dec 2026, "Value Apple with a DCF in Excel"), each pinned."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def _offline(monkeypatch):
    from engines.valuation import fetchers as F

    def off(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(F, "get", off)
    monkeypatch.setattr(F, "rendered", off)


def test_a_developed_market_dcf_with_no_peer_multiple_passes_its_own_check(tmp_path, monkeypatch):
    """The exit multiple input read the name impl_mult, which was never defined, with a bare 8 in the formula: the
    engine's first build failed meshpool's own check (X5, X2) and the agent spent seven minutes rebuilding it."""
    _offline(monkeypatch)
    import test_valuation_engine as TV
    from openpyxl import load_workbook
    from engines.forge.tools import check_workbook
    from engines.sheets import scanned as SN
    p = tmp_path / "us.xlsx"
    SN.build_dcf(TV._egp(), p, market={"country": "United States", "industry": "Electronics (Consumer & Office)"})
    text, _ = check_workbook(str(p))
    assert "error values, broken formulas" not in text and "typed inside a formula" not in text.split("Smaller")[0], text[:800]
    wb = load_workbook(p)
    assert "exit_multiple" not in {n.lower() for n in wb.defined_names}     # 0.0.33: no exit method unless asked
    monkeypatch.setenv("MH_EXIT_MULTIPLE", "1")
    SN.build_dcf(TV._egp(), p, market={"country": "United States", "industry": "Electronics (Consumer & Office)"})
    text, _ = check_workbook(str(p))
    assert "error values, broken formulas" not in text and "typed inside a formula" not in text.split("Smaller")[0], text[:800]
    wb = load_workbook(p)
    f = next(c.value for row in wb["Inputs"].iter_rows() for c in row
             if isinstance(c.value, str) and "impl_mult" in c.value)
    for nm in ("dcf_impl_mult", "exit_multiple_fallback"):
        assert nm in f and nm in wb.defined_names, (nm, f)


def test_malformed_inputs_are_set_aside_not_crashes(tmp_path, monkeypatch):
    """A fuzz of build_dcf: answers or _by_model that are not key: value pairs, and cost-of-capital inputs that are true,
    a list or impossible (terminal growth -500%) crashed the build. Each is now set aside with the reason."""
    _offline(monkeypatch)
    import test_valuation_engine as TV
    from engines.sheets import scanned as SN
    a, bad = SN._clean_assumptions({"terminal_growth": True, "exit_multiple": [1, 2], "wacc_step": -5,
                                    "beta_unlevered": "0.9", "risk_free": "4.5%", "other": [1]})
    assert a == {"beta_unlevered": 0.9, "risk_free": 0.045, "other": [1]}
    assert {b["key"] for b in bad} == {"terminal_growth", "exit_multiple", "wacc_step"}
    for i, kw in enumerate(({"market": {"country": "Egypt", "answers": True}},
                            {"market": {"country": "Egypt", "answers": {"_by_model": "abc"}}},
                            {"market": {"country": "Egypt"}, "assumptions": {"terminal_growth": -5}},
                            {"market": {"country": "Egypt"}, "assumptions": {"terminal_growth": [1, 2]}})):
        SN.build_dcf(TV._egp(), tmp_path / f"f{i}.xlsx", **kw)
        assert (tmp_path / f"f{i}.xlsx").exists()


def test_the_market_check_tab_reading_its_own_inputs_is_not_a_hollow_check():
    """The Market check tab sets the model against a price the user types on that tab: a live DCF was sent back four
    times for 16 'check reads only its own typed values' failures there. A Checks tab is still judged."""
    from openpyxl import Workbook
    from engines.sheets import qa
    wb = Workbook()
    for title in ("Market check", "Checks"):
        ws = wb.create_sheet(title)
        ws["B3"] = 342.56
        ws["B4"] = "=IF(ISNUMBER(B3),B3,\"NOT GIVEN\")"
    hits = qa.hollow_checks(wb)
    assert [h["cell"] for h in hits] == ["Checks!B4"]


def test_figures_check_skips_formula_cells_and_self_sourced_input_rows(tmp_path, monkeypatch):
    """A live DCF: 58 of 60 'untraced figures' were formula results or input rows that name their own source."""
    from meshpool_harness.agent import honesty as H
    rows = ["| Value per share, Gordon growth | 196.106370067539 [=dcf_per_share] |  |",
            "| Revenue growth, first forecast year | 0.1074 | statements, median of FY2025-FY2026 | Retain 10.7% |",
            "| Beta | 0.83 | Damodaran, NYU Stern, 2026-01-05 |",
            "| Synergies | 1,250 |  |",
            "[238 formulas shown in brackets after their values]"]
    monkeypatch.setattr(H, "read_text", lambda path, cap=60000: "\n".join(rows))
    figs = H.figures([tmp_path / "m.xlsx"])
    assert [f["line"] for f in figs] == ["| Synergies | 1,250 |  |"]
