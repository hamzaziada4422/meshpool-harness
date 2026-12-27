"""A memo beside a workbook with open points. 0.0.33 sent the memo back when it did not name them, by looking for their words in it.
What a memo should say is the author's choice and the words are no proof, so 0.0.55 took that message out: the points stand
on the workbook's own Cover and the app sends nothing."""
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


def test_a_memo_silent_on_the_open_points_is_not_sent_back(tmp_path, monkeypatch):
    a, g = _pair(tmp_path, "We value X at 15 a share and recommend buying.")
    a.messages, a.plan, a._pace_wrapped = [{"role": "user", "content": "value X"}, {"role": "assistant", "content": "Both files are ready."}], False, False
    a.emit, a._trace_note = (lambda e: None), (lambda *x: None)
    monkeypatch.setattr(a, "_office_finish_gate", lambda g, final, off: (False, final), raising=False)
    monkeypatch.setattr(a, "_file_look", lambda g, final, turn: (False, final), raising=False)
    assert a._finish_faults(g, "Both files are ready.", {}, False) == (False, "Both files are ready.") and len(a.messages) == 2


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
