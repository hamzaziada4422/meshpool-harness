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
