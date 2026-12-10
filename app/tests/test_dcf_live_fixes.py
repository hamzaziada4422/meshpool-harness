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
    assert "X5=fail" not in text and "X2=fail" not in text, text[:800]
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
