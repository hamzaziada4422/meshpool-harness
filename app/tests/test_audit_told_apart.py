"""What stands wrong in the person's own file, what is only unusual, and what a check after an edit may cost (31 Dec 2026)."""
import os
import time
import zipfile

import openpyxl
import pytest

from engines.forge import tools
from engines.forge.common import find_soffice
from engines.sheets import audit
from meshpool_harness import checks as CK
from meshpool_harness import filereply as FR
from meshpool_harness import office_finish as OF

office = pytest.mark.skipif(not find_soffice(), reason="needs LibreOffice")


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    for k, v in {"MH_OFFICE_FINISH_GATE": "1", "MH_OFFICE_GATE_RENDER": "0", "MESHPOOL_HOME": str(tmp_path / "home"), "MH_CHECK_ROUNDS": "0"}.items():
        monkeypatch.setenv(k, v)


def assets(skip="D", note=None):
    """Current assets of three years; one of them can leave out the inventory."""
    wb = openpyxl.Workbook()
    w = wb.active
    w.title = "Model"
    w.append(["", 2025, 2026, 2027, 2028])
    for name, first in (("Cash", 40), ("Receivables", 60), ("Inventory", 30)):
        w.append([name, first, *[f"={c}{w.max_row + 1}*1.05" for c in "BCD"]])
    w.append(["Current assets", *[f"=SUM({c}2:{c}{3 if c == skip else 4})" for c in "BCDE"]])
    w.append(["Fixed assets", 100, "=B6*1.02", "=C6*1.02", "=D6*1.02"])
    w.append(["Total assets", *[f"={c}5+{c}6" for c in "BCDE"]])
    if note:
        w["A10"] = note
    return wb


# ---------- check_workbook and the person's own cells
@office
def test_check_workbook_gives_no_order_to_repair_what_stood_in_the_file_they_sent(tmp_path):
    (tmp_path / "sent").mkdir()
    own, mine = tmp_path / "sent" / "Model.xlsx", tmp_path / "Model.xlsx"
    assets().save(own)
    assets(note="Prepared for the board").save(mine)
    text = tools.check_workbook(str(mine), sent=[str(own)])[0]
    assert "Model!D5" in text and "the person's own file" in text and "Leave the cells as they are" in text and "=SUM(D2:D4)" in text
    assert "to put right in the formulas" not in text and "Repair these" not in text and "look again before you deliver" not in text


@office
def test_check_workbook_parts_a_new_fault_from_theirs(tmp_path):
    (tmp_path / "sent").mkdir()
    own, mine = tmp_path / "sent" / "Model.xlsx", tmp_path / "Model.xlsx"
    assets().save(own)
    wb = assets()
    wb["Model"]["C7"] = "=C5+B6"
    wb.save(mine)
    ours, _, theirs = tools.check_workbook(str(mine), sent=[str(own)])[0].partition("These stand the same way")
    assert "Model!C7" in ours and "Repair these" in theirs and "Model!D5" in theirs.partition("Repair these")[0] and "Model!D5" not in ours


@office
def test_check_workbook_orders_no_repair_of_old_cells_when_it_knows_no_earlier_file(tmp_path):
    assets().save(tmp_path / "Model.xlsx")
    text = tools.check_workbook(str(tmp_path / "Model.xlsx"))[0]
    assert "Model!D5" in text and "Repair those that you wrote or changed yourself" in text and "leave it as it is" in text


# ---------- a question
_ASK = {"rule": "odd_one", "kind": "formula unlike the rest of its row", "level": "question", "where": "Group!E5", "said": "=-E3 is not worked out like E4 and E6 beside it", "why": "E4 is =E2+E3",
        "should": "Write =E3+E4, or say why this one differs", "message": "Group!E5, 'Cost of sales': =-E3 is not worked out like E4 and E6 beside it. E4 is =E2+E3. Write =E3+E4, or say why this one differs.",
        "fix": {"cell": "Group!E5", "formula": "=E3+E4"}, "effect": [{"cell": "Group!F8", "label": "Operating profit", "now": 4200.0, "fixed": -300.0}], "effect_why": "", "weight": 1.0}
NOT_IN_A_QUESTION = ("Write", "Repair", "would be", "expected", "instead of", "not right", "before you use", "E3+E4", "4,200")


def test_a_question_holds_no_repair_and_no_other_figure_for_anybody():
    f = dict(_ASK)
    audit._only_asks(f)
    assert f["fix"] is None and f["effect"] is None and f["message"].endswith("E4 is =E2+E3.")
    x = OF.entry("odd_one", f, f["message"])
    report = {"files": [{"file": "consol.xlsx", "tool": "", "fails": [], "tell": [x], "unchecked": [], "error": ""}]}
    whole = audit.words({"file": "consol.xlsx", "findings": [f], "checked": [], "not_checked": [], "style": [], "formulas": 9})
    assert OF.answer_note(report, "en", "It is done.") == ""
    under = "\n".join(FR.spelled(OF.to_confirm(report, "en", "It is done.")[0]))
    for text in (OF._line(x), OF.tell_message(report, "It is done."), under, whole.partition("\nChecked")[0]):
        assert "Group!E5" in text and "is not worked out like" in text
        assert not [w for w in NOT_IN_A_QUESTION if w in text], text


@pytest.mark.parametrize("lang, word", [("en", "Unusual in b.xlsx, and it may be meant"), ("ar", "غير معتاد"), ("fr", "Inhabituel dans b.xlsx")])
def test_questions_stand_apart_from_the_faults_and_not_in_the_answer(lang, word):
    ask, two = dict(_ASK), dict(_ASK, where="Group!E7", message=_ASK["message"].replace("E5", "E7"))
    for f in (ask, two):
        audit._only_asks(f)
    fault = dict(_ASK, level="fault", where="Group!B9", message=_ASK["message"].replace("E5", "B9"))
    first = FR.points([("b.xlsx", [fault, ask, two])], lang)[0]
    (group,), heard = FR.questions([("b.xlsx", [fault, ask, two])], lang)
    second = "\n".join(FR.spelled([group]))
    assert "Group!B9" in first and "Group!E" not in first.replace("=E", "") and group["n"] == 2 and heard == [ask, two]
    assert word in group["lead"] and "Group!E5" in second and "Group!E7" in second and "Group!B9" not in second


def test_a_question_is_no_point_that_failed_under_the_answer(tmp_path):
    f = dict(_ASK)
    audit._only_asks(f)
    asks = [dict(OF.entry("odd_one", f, f["message"].replace("E5", f"E{n}")), where=f"Group!E{n}") for n in range(5, 10)]
    run = "run-1"
    CK.begin(run)
    try:
        CK.passed("workbook_rules", "workbook rules", 9, "b.xlsx")
        report = {"files": [{"file": "b.xlsx", "tool": "", "fails": [], "tell": asks, "unchecked": [], "error": ""}]}
        OF.to_footer(report)
        OF.to_confirm(report)
        got = CK.summary(run)
    finally:
        CK.end(run)
    assert got["failed"] == 0 and "to look at" not in got["line"] and "nusual" not in got["line"] + str(got["details"])
    assert CK.with_confirm("Checked", got) == "Checked · 5 things to confirm in b.xlsx" and "Group!E9" in FR.spelled(got["confirm"])[5]
    assert "all good" not in " ".join(CK.footer("", got)) + " ".join(CK.footer("Checked: looked at b.xlsx; no problems found.", got))


def test_a_long_formula_is_never_cut_inside_a_sheet_name():
    f = "=SUM('Operating costs of the region'!B2:B9)+SUM('Operating costs of the group'!B2:B9)-Inputs!B4"
    assert audit._neat(f, 60) == "=SUM('Operating costs of the region'!B2:B9)+SUM(..."


@pytest.mark.parametrize("slip, level", [("+'Western region costs'!{c}{r}", "fault"), ("+'Western region costs'!{c}{r}+'Central services costs'!{c}{r}+250", "question")])
def test_a_long_formula_is_quoted_by_whole_parts_and_its_repair_in_full(slip, level, tmp_path):
    from openpyxl import Workbook
    wb, names = Workbook(), ("Northern region costs", "Southern region costs", "Western region costs", "Central services costs")
    g = wb.active
    g.title = "Group"
    for k, n in enumerate(names):
        w = wb.create_sheet(n)
        for row in (["EUR", 2027, 2028, 2029, 2030], ["Staff", *[100 + 9 * k + 4 * c for c in range(4)]], ["Rent", *[40 + 3 * k + 2 * c for c in range(4)]]):
            w.append(row)
    g.append(["EUR", 2027, 2028, 2029, 2030])
    for r, n in ((2, "Staff, all"), (3, "Rent, all")):
        g.append([n, *["=" + "+".join(f"'{s}'!{c}{r}" for s in names) for c in "BCDE"]])
    right, g["D2"] = g["D2"].value, f"='{names[0]}'!D2+'{names[1]}'!D2" + slip.format(c="D", r=2)
    wb.save(tmp_path / "long.xlsx")
    f, = [f for f in audit.report(tmp_path / "long.xlsx")["findings"] if f["where"] == "Group!D2"]
    assert f["level"] == level and f["said"].startswith("='Northern region costs'!D2+'Southern region costs'!D2... "), f
    assert g["D2"].value not in f["message"].replace(right, "") and (level == "question" or f["fix"]["formula"] == right and f"Write {right}" in f["message"]), f
    x = OF.entry("odd_one", f, f["message"])
    told = FR.points([("long.xlsx", [x])])[0] if level == "fault" else FR.questions([("long.xlsx", [x])])[0][0]["lines"][0]
    assert "`='Northern region costs'!D2+'Southern region costs'!D2...` " in told, told


def test_a_proven_fault_of_unknown_age_is_not_called_only_unusual():
    fault = dict(OF.entry("odd_one", dict(_ASK, level="fault"), _ASK["message"]), keep=True, unsure=True)
    text = OF.tell_message({"files": [{"file": "b.xlsx", "tool": "", "fails": [], "tell": [fault], "unchecked": [], "error": ""}]}, "It is done.")
    assert "put it right" in text and "=E3+E4" in text and "may well be right" not in text


# ---------- a repair beside a finding that stays
def test_a_real_repair_is_kept_when_another_finding_stays(tmp_path, monkeypatch):
    p, since = tmp_path / "Model.xlsx", time.time() - 2
    assets().save(p)
    stays = dict(_ASK, level="fault", where="Model!E5", message=_ASK["message"].replace("Group!E5", "Model!E5"))
    monkeypatch.setattr(audit, "points", lambda path, *a, **k: ([dict(stays)], "", []))
    g = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set())
    assert "Model!E5" in g.step("Here is the model.")
    assets(skip=None).save(p)
    mended = p.read_bytes()
    g.step("Here is the model, current assets take the inventory in every year.")
    assert p.read_bytes() == mended and not g.report["kept"]


# ---------- an edit of a large workbook
def test_after_an_edit_of_a_large_workbook_nobody_waits_for_its_logic_and_it_is_said(tmp_path, monkeypatch):
    from engines.sheets import qa
    p = tmp_path / "Model.xlsx"
    assets().save(p)
    old = p.read_bytes()
    os.utime(p, (1, 1))
    since = time.time() - 1
    assets(note="Prepared for the board").save(p)
    asked = []
    monkeypatch.setattr(audit, "points", lambda *a, **k: asked.append(1) or ([], "", []))
    monkeypatch.setattr(qa, "check", lambda *a, **k: {"issues": [], "stats": {"formulas": OF.EDIT_FORMULAS + 1}})
    g = OF.Gate(tmp_path, since, request="Add a line for the board", before={"Model.xlsx"}, was=lambda q: old)
    assert g.step("The line is in.") == "" and not asked
    assert "checked in part: the logic of each formula was not tested after this change, because it is a large workbook. No fault was found in the rest." in g.note
    monkeypatch.setattr(qa, "check", lambda *a, **k: {"issues": [], "stats": {"formulas": 20}})
    g = OF.Gate(tmp_path, since, request="Add a line for the board", before={"Model.xlsx"}, was=lambda q: old)
    assert g.step("The line is in.") == "" and asked and "large" not in g.note


# ---------- a large workbook made in this turn
@office
def test_the_look_at_a_new_workbook_ends_in_time_and_says_what_it_did_not_look_at(tmp_path, monkeypatch):
    from engines.sheets.logic import Logic
    p, since = tmp_path / "Model.xlsx", time.time() - 2
    assets().save(p)
    looks, real = [], Logic.run
    monkeypatch.setattr(Logic, "run", lambda self: looks.append(1) or real(self))
    monkeypatch.setattr(OF, "LOOK_SECONDS", 0.0)
    g = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set())
    assert "Model!D5" not in g.step("Here is the model.")
    n = len(looks)
    while g.step("Here is the model."):
        assert g.rounds < 4
    assert "checked in part: the logic of its formulas was not fully tested" in g.note and "the time for it ran out" in g.note and "after this change" not in g.note
    assert len(looks) == n                                     # nobody touched it since: it is not waited for again
    monkeypatch.setattr(OF, "LOOK_SECONDS", 60.0)
    g = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set())
    assert "Model!D5" in g.step("Here is the model.") and "ran out" not in g.note


@office
def test_no_part_of_the_check_keeps_the_answer_waiting_and_a_second_look_does_not_begin_anew(tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    p, since = tmp_path / "Model.xlsx", time.time() - 2
    assets().save(p)
    made, looks = p.read_bytes(), []
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: looks.append(1) or [time.sleep(0.1) for _ in range(300)])      # 30 seconds
    monkeypatch.setattr(OF, "CHECK_SECONDS", 1.0)
    monkeypatch.setattr(OF, "AGAIN_SECONDS", 1.0)
    g, began = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set()), time.monotonic()
    assert g.step("Here is the model.") == "" and time.monotonic() - began < 10 and p.read_bytes() == made
    assert g.note.startswith("Model.xlsx was checked in part: its results and the logic of its formulas were not tested, because the time for it ran out.")
    g._look()
    assert len(looks) == 1
    assert OF.answer_note(g.report, "ar").startswith("تم فحص الملف «Model.xlsx» جزئيًا: لم تُختبر نتائجه ولا منطق معادلاته")


def test_a_recalculation_ends_with_the_check_that_waits_for_it(tmp_path, monkeypatch):
    from engines.sheets import qa
    from meshpool_harness import lo_session, office_runtime
    got = []
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: "soffice")
    monkeypatch.setattr(lo_session, "convert", lambda exe, src, to, out, timeout, **k: got.append(timeout) or p)
    p = tmp_path / "Model.xlsx"
    assets().save(p)
    token = qa.UNTIL.set(time.monotonic() + 20)
    try:
        qa.recalc(str(p), str(tmp_path / "out"))
    finally:
        qa.UNTIL.reset(token)
    assert 5 <= got[0] <= 20


@pytest.mark.parametrize("edit", [False, True])
def test_a_workbook_with_too_many_cells_is_not_opened_and_what_was_not_tested_stands_first(edit, tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    from engines.sheets import graph, qa
    p = tmp_path / "Model.xlsx"
    assets().save(p)
    old, since = p.read_bytes(), time.time() - 2
    for m, name in ((validate_xlsx, "validate"), (qa, "check"), (audit, "points")):
        monkeypatch.setattr(m, name, lambda *a, **k: pytest.fail("opened"))
    monkeypatch.setattr(graph, "MAX_CELLS", 10)
    about = dict(request="Add a line", before={"Model.xlsx"}, was=lambda q: old) if edit else dict(request="Build me a model of the assets in Excel", before=set())
    g = OF.Gate(tmp_path, since, **about)
    assert g.step("Here is the model.") == "" and not g.report["files"][0]["error"]
    assert g.note == "Model.xlsx was checked in part: its results and the logic of its formulas were not tested, because it has too many cells. No fault was found in the rest."
    assert OF.answer_note(g.report, "ar") == "تم فحص الملف «Model.xlsx» جزئيًا: لم تُختبر نتائجه ولا منطق معادلاته لأن عدد خلاياه كبير جدًا. ولم يُعثر على خطأ في بقية ما فُحص."
    wb = assets()
    wb.active["Z9"] = "#REF!"
    wb.save(p)
    g = OF.Gate(tmp_path, since, **about)
    assert "!Z9 shows #REF!" in g.step("Here is the model.")


@office
def test_the_audit_and_the_check_of_a_workbook_with_too_many_cells_say_first_what_they_left_out(tmp_path, monkeypatch):
    from engines.sheets import graph
    p = tmp_path / "Model.xlsx"
    assets().save(p)
    monkeypatch.setattr(graph, "MAX_CELLS", 10)
    text = audit.words(audit.report(p))
    assert text.startswith("Checked in part: the figures, the logic and the checks in Model.xlsx were not tested, because the workbook holds too many cells. No fault found in the rest."), text
    text = tools.check_workbook(str(p))[0]
    assert text.startswith("Checked in part: the figures, the logic and the checks in Model.xlsx were not tested, because the workbook holds too many cells. No fault found"), text


def test_a_workbook_that_is_too_large_by_empty_formatted_cells_is_not_said_to_be_full(tmp_path, monkeypatch):
    """One of 2,393,515 cells held a value in 133,355: "too many cells" was not the reason the person could do something about."""
    from openpyxl.styles import PatternFill

    from engines.sheets import graph
    p, since = tmp_path / "Model.xlsx", time.time() - 2
    wb = assets()
    filled = sum(c.value not in (None, "") for ws in wb.worksheets for c in ws._cells.values())
    bare = sum(len(ws._cells) for ws in wb.worksheets) - filled + 300
    for r in range(100, 400):
        wb.active.cell(r, 2).fill = PatternFill("solid", fgColor="FFFFEE")
    wb.save(p)
    with zipfile.ZipFile(p) as z:                                  # the count doesn't depend on where a piece of the file ends
        part = z.getinfo("xl/worksheets/sheet1.xml")
        whole = graph._count(z, part)
        for size in (64, 97, 1000):
            monkeypatch.setattr(z, "open", lambda *a, real=zipfile.ZipFile.open, size=size: _Small(real(z, *a), size), raising=False)
            assert graph._count(z, part) == whole
    monkeypatch.setattr(graph, "MAX_CELLS", filled + 50)
    n = filled + bare
    assert graph.cells_in(p) == n and graph.formatted_in(p) == (n, bare)
    text = audit.words(audit.report(p))
    assert f"were not tested, because the workbook holds {n:,} cells, {bare} of them empty but formatted; without that formatting it could be tested. No fault" in text, text
    g = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set())
    g.step("Here is the model.")
    assert f"were not tested, because it has {n:,} cells, {bare} of them empty but formatted." in g.note and "too many" not in g.note, g.note
    assert f"{bare} فارغة لكنها منسّقة" in OF.answer_note(g.report, "ar") and f"dont {bare} vides mais mises en forme" in OF.answer_note(g.report, "fr")
    monkeypatch.setattr(graph, "MAX_CELLS", 10)                     # too many without the empty ones as well
    assert "holds too many cells." in audit.words(audit.report(p))


class _Small:
    """A file that is read in small pieces."""

    def __init__(self, src, size):
        self.src, self.size = src, size

    def read(self, _n):
        return self.src.read(self.size)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.src.close()


def test_a_question_alone_sends_an_answer_back_once_at_most(tmp_path, monkeypatch):
    p, since = tmp_path / "Model.xlsx", time.time() - 2
    assets().save(p)
    ask = dict(_ASK, where="Assets!B2", message=_ASK["message"].replace("Group!E5", "Assets!B2"))
    monkeypatch.setattr(audit, "points", lambda *a, **k: ([dict(ask, cells=["Assets!B2"], fix=None)], "", []))
    monkeypatch.setattr(OF, "_expert", lambda *a, **k: None)
    monkeypatch.setattr(OF, "_forge", lambda *a, **k: None)
    g = OF.Gate(tmp_path, since, request="Build me a model of the assets in Excel", before=set())
    assert "Assets!B2" in g.step("Here is the model.")
    wb = openpyxl.load_workbook(p)
    wb.active["A40"] = "A note"
    wb.save(p)
    assert g.step("Here is the model.") == "" and g.rounds == 1 and g.note == ""
    assert [q["n"] for q in g.asks] == [1] and "Assets!B2" in g.asks[0]["lines"][0]       # one to confirm in the line of checks
