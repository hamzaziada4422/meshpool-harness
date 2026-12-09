import json
from pathlib import Path

D = Path(__file__).resolve().parents[2] / "testkit" / "golden_cases" / "mads_events"


def test_the_mads_golden_case_is_complete_and_its_input_matches_the_expected_figures():
    from docx import Document
    case = json.loads((D / "case.json").read_text())
    assert case["expect"]["slides"] == [6, 8] and "template" in case["prompt"]
    doc = Document(str(D / "Report1_reconstructed.docx"))
    rows = [[c.text for c in r.cells] for r in doc.tables[0].rows][1:]
    assert len(rows) == case["expect"]["figures"]["events"]
    total = sum(int("".join(ch for ch in r[2] if ch.isdigit())) for r in rows if r[2][:1].isdigit())
    assert total == case["expect"]["figures"]["recorded_attendance_total"]
