"""excel_audit gives the same findings as the check at the end of a turn, the largest effect first, and says of a sound model that nothing wrong was
found (30 Dec 2026: it named none of the slips it was given, and told a person whose model was sound of "11 issue(s) to fix", all of them
colours). What it could not check it says, in one plain sentence."""
import json
import re

import pytest
from openpyxl.styles import Font

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
FAULT_WORDS = r"(?i)\bissue\(?s?\)?\b.*\bfix|findings to fix|must fix|AUDIT FOUND"


def _audit(tmp_path, wb, name="Model.xlsx") -> str:
    wb.save(tmp_path / name)
    text, bad = KT.excel_audit(str(tmp_path / name))
    assert not bad, text
    return text


@needs_office
@pytest.mark.parametrize("name", A.SLIPS)
def test_each_slip_is_named_with_its_cell_and_its_repair(name, tmp_path):
    sheet, cell, _, repair = A.SLIPS[name]
    text = _audit(tmp_path, A.plant(A.small(), A.SLIPS[name]))
    text = "\n".join(x for x in text.splitlines() if not re.search(r"General format|in green|in blue", x))      # a list of looks names every cell
    want = str(repair).lstrip("=").replace("$", "")
    after = [text[m.end():m.end() + 400].replace("$", "") for m in re.finditer(rf"{sheet}!{cell}(?!\d)", text)]
    assert after, text
    assert any(want in x for x in after), (want, text)


@needs_office
def test_all_slips_come_with_the_largest_effect_first(tmp_path):
    text = _audit(tmp_path, A.plant(A.small(), *A.SLIPS.values()))
    places = {n: re.search(rf"{s[0]}!{s[1]}(?!\d)", text) for n, s in A.SLIPS.items()}
    assert [n for n, m in places.items() if not m] == [], text
    from engines.sheets import audit
    weights = [f["weight"] for f in audit.report(str(tmp_path / "Model.xlsx"))["findings"]]
    assert len(weights) >= 6 and weights == sorted(weights, reverse=True)
    assert places["10 typed for 10%"].start() < places["label says 2027, cell takes 2026"].start()      # 10 for 10% moves every figure


@needs_office
def test_the_effect_is_in_the_text_with_the_result_it_changes(tmp_path):
    text = _audit(tmp_path, A.plant(A.small(), A.SLIPS["total skips a line"]))
    assert "Net 2027" in text and re.search(r"23\.4\d|23\.5", text) and re.search(r"27\.2", text), text


@needs_office
def test_the_same_findings_as_at_the_end_of_a_turn(tmp_path):
    from engines.sheets import audit, shake
    A.plant(A.small(), *list(A.SLIPS.values())[:3]).save(tmp_path / "m.xlsx")
    found, _ = shake.check(str(tmp_path / "m.xlsx"))
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert found and {(f["rule"], f["where"]) for f in got["findings"]} == {(f["rule"], f["where"]) for f in found}


# ------------------------------------------------------------------------------------------------ sound workbooks
@needs_office
@pytest.mark.parametrize("name", ["small", "lender_case", "average_interest", "two_currencies", "tracker", "plan_bakery", "plan_clinic"])
def test_a_sound_workbook_has_nothing_wrong(name, tmp_path):
    text = _audit(tmp_path, A.SOUND[name]())
    assert "nothing wrong found" in text.lower(), text
    assert not re.search(FAULT_WORDS, text), text


@needs_office
def test_looks_are_said_last_and_never_counted_as_wrong(tmp_path):
    """Blue inputs in one place and black in another is a matter of looks."""
    wb = A.plant(A.lender_case(), ("Model", "D7", 80))
    wb["Inputs"]["B2"].font = Font(color="FF0000FF")
    text = _audit(tmp_path, wb)
    slip, looks = re.search(r"Model!D7(?!\d)", text), re.search(r"(?i)colou?r|looks|layout|blue", text)
    assert slip, text
    assert not looks or slip.start() < looks.start(), text
    count = re.search(r"(?i)\b(\d+)\s+(?:fault|finding|issue|problem|thing)", text)
    assert not count or int(count[1]) == 1, text


# ------------------------------------------------------------------------------------------------ what was not checked
@needs_office
def test_hidden_sheets_are_audited_and_named_as_hidden(tmp_path):
    wb = A.plant(A.small(), A.SLIPS["total skips a line"])
    wb["Model"].sheet_state = "hidden"
    text = _audit(tmp_path, wb)
    assert re.search(r"Model!D5(?!\d)", text) and re.search(r"(?i)hidden[^.\n]*\bModel\b|\bModel\b[^.\n]*hidden", text), text


def _no_office(monkeypatch):
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda path: (None, "LibreOffice is not installed"))
    monkeypatch.setattr(KT, "_run", lambda *a, **k: ("  recalculation did not run: LibreOffice is not installed\nERRORS       1", 1))


def test_without_libreoffice_it_says_so_in_one_sentence_and_blames_no_file(tmp_path, monkeypatch):
    A.small().save(tmp_path / "m.xlsx")
    _no_office(monkeypatch)
    text, bad = KT.excel_audit(str(tmp_path / "m.xlsx"))
    assert not bad and re.search(r"(?i)not (?:be )?recalculated|could not recalculate", text), text
    assert "nothing wrong found" not in text.lower() and "Traceback" not in text
    from engines.sheets import audit
    assert audit.report(str(tmp_path / "m.xlsx"))["not_checked"]


@pytest.mark.parametrize("what", ["damaged", "not a workbook"])
def test_a_file_that_does_not_open_gets_one_plain_sentence(what, tmp_path):
    p = tmp_path / "m.xlsx"
    A.small().save(p)
    data = p.read_bytes()
    p.write_bytes(data[: len(data) // 2] if what == "damaged" else b"name;amount\nrent;12\n")
    text, _ = KT.excel_audit(str(p))
    assert "Traceback" not in text and "Error:" not in text and len(text) < 400, text
    assert re.search(r"(?i)(?:not|n't) (?:be )?open|damaged|can(?:no|')t (?:be )?read", text), text


@needs_office
def test_a_workbook_that_is_too_large_says_what_was_left_out(tmp_path, monkeypatch):
    from engines.sheets import audit, graph
    monkeypatch.setattr(graph, "MAX_CELLS", 20)
    A.small().save(tmp_path / "m.xlsx")
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert any(re.search(r"(?i)too (?:many|large)", f"{x['what']} {x['why']}") for x in got["not_checked"]), got["not_checked"]
    assert "nothing wrong found" not in audit.words(got).lower()


@needs_office
def test_the_report_holds_its_parts_and_can_be_kept(tmp_path):
    from engines.sheets import audit, logic
    A.lender_case().save(tmp_path / "m.xlsx")
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert {"findings", "outputs", "checked", "not_checked", "style"} <= set(got)
    assert got["findings"] == [] and set(got["checked"]) <= set(logic.KINDS.values()) and len(got["checked"]) >= 15
    json.dumps(got, default=str)


@needs_office
def test_the_audit_changes_nothing_in_the_file(tmp_path):
    p = tmp_path / "m.xlsx"
    A.plant(A.small(), A.SLIPS["total skips a line"]).save(p)
    before = p.read_bytes()
    assert not KT.excel_audit(str(p))[1]
    assert p.read_bytes() == before
