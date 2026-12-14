"""A memo written beside a workbook that is not ready to send names that and its open points (0.0.33; a live
Oriental Weavers run delivered a memo that said neither, while the workbook's Cover listed ten)."""
import time

from meshpool_harness.agent import core as K


def _pair(tmp_path, memo_text):
    from docx import Document
    from engines.sheets import builder as B
    from engines.sheets import scanned as SN
    wb = B.banker_workbook("X DCF", "A DCF", "meshpool", "10 Dec 2026")
    SN._cover_points(wb["Cover"], {"status": "blocked", "passed": False, "review": [], "block": [
        {"code": "review", "message": "Peers are not named in the comparables table."},
        {"code": "inputs", "message": "Working capital uses the industry level until the payables are read."}]})
    wb.save(tmp_path / "X_DCF.xlsx")
    d = Document()
    d.add_paragraph(memo_text)
    d.save(tmp_path / "X memo.docx")
    a = K.Agent.__new__(K.Agent)
    a.root = str(tmp_path)
    a.ws = type("W", (), {"turn_files": {"X_DCF.xlsx", "X memo.docx"}})()
    return a, {"t0": time.time() - 30}


def test_a_memo_silent_on_the_open_points_is_sent_back(tmp_path):
    a, g = _pair(tmp_path, "We value X at 15 a share and recommend buying.")
    note = a._memo_open_points_note(g)
    assert "X memo.docx" in note and "1. Peers are not named" in note and "do not rebuild" in note


def test_a_memo_that_names_them_passes(tmp_path):
    a, g = _pair(tmp_path, "The model is not ready to send. Open points: peers are not named in the comparables "
                           "table; working capital uses the industry level until the payables are read.")
    assert a._memo_open_points_note(g) == ""


def test_capex_by_year_becomes_the_capex_share_the_build_reads():
    """Oriental Weavers rm12: capex_history was dropped as "not read" and a placeholder capex share shipped."""
    from engines.valuation.answers import clean_answers

    class F:
        scale = 1e6
        years = [2023, 2024, 2025]

        def value(self, k, y):
            return {2023: 10_000.0, 2024: 20_000.0, 2025: 25_000.0}.get(y) if k == "revenue" else None
    out, issues = clean_answers({"capex_history": {"2023": 670, "2024": 3100, "2025": 2350},
                                 "capex_history_source": "Annual reports 2023-2025"}, F())
    assert abs(out["capex_end"] - round((0.067 + 0.155 + 0.094) / 3, 4)) < 1e-4, out
    assert not [i for i in issues if i["key"] == "capex_history"], issues
