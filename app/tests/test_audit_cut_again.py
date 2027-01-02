"""What the first look of a turn proved stays told when the look after the repair runs out of time, as long as nothing it rests on has changed."""
from __future__ import annotations

import time
from pathlib import Path

import openpyxl
import pytest

from engines.sheets import still
from meshpool_harness import checks as CK, office_finish as OF, office_runtime

office = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
ASK = "Build me a plan of the sales and the commission in Excel, as plan.xlsx"


def plan(path: Path, **cells) -> Path:
    """Plan!E5 multiplies the discounts by the rate, where its row multiplies the sales. cells: what is different in this version, B2=910."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["USD", 2026, 2027, 2028, 2029, 2030], ["Sales", 900, 930, 960, 990, 1020], ["Discounts", -20, -21, -22, -23, -24], ["Commission rate", *[0.05] * 5],
              ["Commission", "=B2*B4", "=C2*C4", "=D2*D4", "=E3*E4", "=F2*F4"], ["Net", *(f"={c}2+{c}3-{c}5" for c in "BCDEF")],
              [], ["Hours", 10, 11, 12, 13, 14], ["Price of an hour", 30, 30, 30, 30, 30], ["Hours cost", *(f"={c}8*{c}9" for c in "BCDEF")]):
        ws.append(r)
    for at, v in cells.items():
        ws[at] = v
    wb.save(path)
    return path


def second_look(tmp_path, monkeypatch, **cells):
    """The gate after a first look in full, the workbook saved again, and a second look that is cut."""
    from engines.forge import validate_xlsx
    since = time.time() - 2
    plan(tmp_path / "plan.xlsx")
    g = OF.Gate(tmp_path, since, request=ASK, before=set())
    assert "Plan!E5" in g.step("Here is the plan.")
    plan(tmp_path / "plan.xlsx", **{"J30": "v2", **cells})
    for name in ("CHECK_SECONDS", "AGAIN_SECONDS"):
        monkeypatch.setattr(OF, name, 6.0)
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: [time.sleep(0.1) for _ in range(300)])
    while g.step("Here is the plan."):
        assert g.rounds < 4
    assert "was checked in part" in g.note
    return g


@office
def test_a_slip_that_was_not_repaired_stays_told_when_the_second_look_is_cut(tmp_path, monkeypatch):
    CK.begin("cut-again")
    try:
        g = second_look(tmp_path, monkeypatch)
        assert "Plan!E5" in g.note and "`=E2*E4`" in g.note and "No fault was found" not in g.note, g.note
        short = CK.footer("", CK.summary("cut-again"))[0]
        assert short.startswith("Checked in part") and "all good" not in short, short
    finally:
        CK.end("cut-again")


@office
def test_a_slip_that_was_repaired_is_not_told_again(tmp_path, monkeypatch):
    assert "E5" not in second_look(tmp_path, monkeypatch, E5="=E2*E4").note


@pytest.mark.parametrize("cells, holds", [
    ({}, True), ({"B30": "ready"}, True), ({"B10": "=B8*B9*1"}, True), ({"E2": 995}, True),                       # elsewhere, or another number only
    ({"E5": "=E2*E4"}, False), ({"D5": "=D3*D4"}, False), ({"E1": "Total"}, False), ({"E4": "=E9"}, False),       # the cell, its row, its heading, what it reads
    ({"H20": "=E5*2"}, False), ({"H20": "=SUM(A:F)"}, False), ({"H20": "=Rate*2"}, False),                        # who reads it, or nobody can say
    ({"H20": "In 2029 no commission is paid on the sales"}, False),
])
def test_a_finding_holds_only_while_nothing_it_rests_on_has_changed(tmp_path, cells, holds):
    was = plan(tmp_path / "a.xlsx").read_bytes()
    kept, moved = still.standing(was, plan(tmp_path / "b.xlsx", **cells), [(["Plan!E5"], True)])
    assert (kept == [0], moved) == (holds, bool(cells))


def test_a_result_holds_only_with_the_same_numbers_and_a_comment_or_a_hidden_row_counts(tmp_path):
    was = plan(tmp_path / "a.xlsx").read_bytes()
    assert still.standing(was, plan(tmp_path / "b.xlsx", E2=995), [(["Plan!E6"], False), (["Plan!C10"], False)]) == ([1], True)
    for change in (lambda ws: setattr(ws["A9"], "comment", openpyxl.comments.Comment("as agreed", "me")), lambda ws: setattr(ws.row_dimensions[3], "hidden", True)):
        wb = openpyxl.load_workbook(tmp_path / "a.xlsx")
        change(wb["Plan"])
        wb.save(tmp_path / "c.xlsx")
        assert still.standing(was, tmp_path / "c.xlsx", [(["Plan!E5"], True)]) == ([], True)


@pytest.mark.parametrize("size, large", [(10, True), (10 ** 9, False)])
def test_the_answer_and_its_line_say_the_same_of_a_check_that_was_cut(size, large, tmp_path, monkeypatch):
    """"Checked · all good" stood under "its logic was not fully tested", and a small workbook on a slow computer was called a large one."""
    from engines.forge import validate_xlsx
    from meshpool_harness import end_time
    monkeypatch.setattr(end_time, "LARGE_BYTES", size)
    for name in ("CHECK_SECONDS", "AGAIN_SECONDS"):
        monkeypatch.setattr(OF, name, 1.0)
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: [time.sleep(0.1) for _ in range(300)])
    since = time.time() - 2
    plan(tmp_path / "plan.xlsx")
    CK.begin("in-part")
    try:
        CK.passed("workbook_rules", "workbook rules", 12, "plan.xlsx")
        g = OF.Gate(tmp_path, since, request=ASK, before=set())
        g.step("Here is the plan.")
        assert "the time for it ran out" in g.note and ("large" in g.note) is large
        assert ("كبير" in OF.answer_note(g.report, "ar"), "est grand" in OF.answer_note(g.report, "fr")) == (large, large)
        for look in ("", "Checked as a finance director: found nothing to fix."):
            short, full = CK.footer(look, CK.summary("in-part"))
            assert short == "Checked in part" and "the formulas in part" in full and "all good" not in full, (short, full)
        OF.to_footer({"files": []})                           # a later look that was not cut takes it back
        assert CK.footer("", CK.summary("in-part"))[0] == "Checked · all good"
    finally:
        CK.end("in-part")


def test_after_a_cut_the_answer_says_only_what_was_looked_at():
    """"No fault was found in the rest" stood right above the line that named three #DIV/0!."""
    from meshpool_harness.filereply import problems
    for what, looked in ((OF.LATE, True), (OF.OVER, False)):
        for lang, rest, at in (("en", "No fault", "What was looked at: whether it opens, its totals and its error values."), ("ar", "ولم يُعثر", "ما فُحص هو"), ("fr", "Aucune erreur", "Ce qui a été regardé")):
            said = problems({"files": [{"file": "plan.xlsx", "unchecked": [what], "fails": [], "points": []}]}, lang)
            assert rest not in said and (at in said) is looked, said
    assert "No fault was found in the rest." in problems({"files": [{"file": "plan.xlsx", "unchecked": [OF.LARGE], "fails": [], "points": []}]})      # that look was made to its end


@office
def test_an_edit_that_was_cut_before_its_error_values_were_looked_at_does_not_claim_them(tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    plan(tmp_path / "plan.xlsx")
    old, since = (tmp_path / "plan.xlsx").read_bytes(), time.time() - 2
    plan(tmp_path / "plan.xlsx", H3="=B2/0")
    for name in ("CHECK_SECONDS", "AGAIN_SECONDS"):
        monkeypatch.setattr(OF, name, 6.0)
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: [time.sleep(0.1) for _ in range(300)])
    g = OF.Gate(tmp_path, since, request="Add a line", before={"plan.xlsx"}, was=lambda q: old)
    g.step("The line is in.")
    assert "its results and the logic of its formulas were not tested" in g.note and "looked at" not in g.note, g.note


def test_after_a_stop_no_time_ran_out(tmp_path, monkeypatch):
    """Stopped after 3 seconds, the answer said "because it is a large workbook and the time for it ran out"."""
    from engines.forge import validate_xlsx
    from meshpool_harness.filereply import problems
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    pressed, since = [], time.time() - 2
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: pressed.append(1) or [time.sleep(0.1) for _ in range(300)])
    plan(tmp_path / "plan.xlsx")
    note = OF.run(tmp_path, since, lambda msg: None, render=False, request="Build me a plan as plan.xlsx", before=set(), stopped=lambda: bool(pressed))
    assert "were not tested, because the check was stopped." in note and "ran out" not in note and "large" not in note, note
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: {"failures": []})
    assert not OF.check_file(tmp_path, "plan.xlsx", render=False)["unchecked"]                # that Stop is not the next check's
    for cut in (OF.LATE, OF.OVER):
        for lang, why, time_ in (("en", "the check was stopped", "ran out"), ("ar", "الفحص أُوقف", "الوقت"), ("fr", "a été arrêtée", "écoulé")):
            said = problems({"files": [{"file": "plan.xlsx", "unchecked": [OF.STOPPED[cut]], "fails": [], "points": [], "large": True}]}, lang)
            assert why in said and time_ not in said, said
