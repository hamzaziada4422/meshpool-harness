"""testkit/edit_exam.py, the exam of the edit tool: a clean change passes, one planted fault of any kind fails it, a list that can't be used is refused, and its own rules
for moving addresses are Excel's. The clean change is made here by hand in the file's XML, so these tests say nothing of the tool and hold whatever saves the file."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "testkit"))
import edit_exam as X  # noqa: E402

from tests import edit_books as EB  # noqa: E402
from tests import edit_cases  # noqa: E402

no_office = pytest.mark.skipif(bool(X.no_libreoffice()), reason="needs LibreOffice and its Python")


# ---------------------------------------------------------------- the visible set
def test_the_visible_set_is_sixty_changes_with_every_operation():
    from meshpool_harness.agent import office_mcp_server as OM
    cases = edit_cases.cases()
    assert len(cases) == 60 and {c["id"].rpartition(" ")[0] for c in cases} == set(EB.BOOKS) and len({c["id"] for c in cases}) == 60
    assert {o["op"] for c in cases for o in c["operations"]} == set(OM.XLSX_OPS.split(", "))
    assert not [w for n, c in enumerate(cases, 1) for w in X.check_entry(c, n)]


# ---------------------------------------------------------------- one fault is enough
CASE = {"file": "appendix.xlsx", "kind": "change a label", "operations": [{"op": "set_cell", "sheet": "Summary", "cell": "A2", "value": "Total"}], "cells": {"Summary!A2": "Total"}}


def in_part(p, title, old, new):
    x, n = EB.parts(p), EB.sheet_part(p, title)
    s = x[n].decode()
    assert len(re.findall(old, s)) >= 1, (title, old)
    x[n] = re.sub(old, new, s, count=1).encode()
    EB.write(p, x)


def clean(p, steps, in_place=True):
    in_part(p, "Summary", r'<c r="A2"([^>]*?) t="s"><v>\d+</v></c>', r'<c r="A2"\1 t="inlineStr"><is><t>Total</t></is></c>')
    return "Summary!A2 set", False


def other_part(name, change):
    def plant(p):
        x = EB.parts(p)
        x[name] = change(x[name])
        EB.write(p, x)
    return plant


FAULTS = {
    "one formula": (lambda p: in_part(p, "Model", r"<f>C2\*Inputs!\$B\$3</f>", "<f>B2*Inputs!$B$3</f>"), "Model!C3"),
    "one figure": (lambda p: in_part(p, "Model", r"(<c r=\"C4\"[^>]*><v>)-5", r"\1-6"), "Model!C4"),
    "one style": (lambda p: in_part(p, "Model", r'<c r="C4" s="\d+"', '<c r="C4"'), "look Model!C4"),
    "one result": (lambda p: in_part(p, "Model", r'(<c r="D7"[^>]*><f>[^<]*</f><v>)[^<]*', r"\g<1>99"), "Model!D7: the file shows"),
    "one lost result": (lambda p: in_part(p, "Model", r'(<c r="D7"[^>]*><f>[^<]*</f>)<v>[^<]*</v>', r"\1"), "no result is stored for 1"),
    "a width": (lambda p: in_part(p, "Model", r'width="22"', 'width="12"'), "column Model!A"),
    "a colour rule": (lambda p: in_part(p, "Model", r'<conditionalFormatting sqref="B7:D7"', '<conditionalFormatting sqref="B7:C7"'), "colour rules of Model"),
    "a drop-down": (lambda p: in_part(p, "Inputs", r"<dataValidations.*?</dataValidations>", ""), "drop-downs of Inputs"),
    "the panes": (lambda p: in_part(p, "Model", r"<pane [^>]*/>", ""), "panes of Model"),
    "a name": (other_part("xl/workbook.xml", lambda b: b.replace(b"$B$7:$D$7", b"$B$7:$C$7")), "name net"),
    "the print area": (other_part("xl/workbook.xml", lambda b: b.replace(b"$A$1:$D$7", b"$A$1:$D$6")), "print area of Model"),
    "a chart": (other_part("xl/charts/chart1.xml", lambda b: b.replace(b"$B$2:$D$2", b"$B$2:$C$2")), "xl/charts/chart1.xml"),
    "one part's bytes": (other_part("xl/theme/theme1.xml", lambda b: b + b" "), "xl/theme/theme1.xml"),
    "the calculation chain": (other_part("xl/calcChain.xml", lambda b: b.replace(b'r="D7"', b'r="D9"')), "calculation chain"),
}


def lost_part(p):
    x = EB.parts(p)
    del x["xl/drawings/drawing1.xml"]
    EB.write(p, x)


FAULTS["a lost part"] = lost_part, "xl/drawings/drawing1.xml"


@no_office
def test_a_clean_change_passes_and_each_planted_fault_fails(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setattr(OM, "edit_office_file", clean)
    EB.make("appendix", tmp_path)
    (tmp_path / "cases.json").write_text(json.dumps([{**CASE, "id": "clean"}, *[{**CASE, "id": k} for k in FAULTS]]))
    got = X.run(tmp_path, after=lambda c, p: FAULTS[c["id"]][0](p) if c["id"] in FAULTS else None)
    wrong = {c["id"]: c["wrong"] for c in got["cases"]}
    assert wrong.pop("clean") == [] and got["right"] == 1
    for k, said in wrong.items():
        assert any(FAULTS[k][1] in w for w in said), (k, said)
        assert len(said) <= 6, (k, said)                                # one fault, and the results that follow from it


@no_office
def test_the_exit_code_and_the_table(tmp_path, monkeypatch, capsys):
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setattr(OM, "edit_office_file", clean)
    EB.make("appendix", tmp_path)
    (tmp_path / "cases.json").write_text(json.dumps([CASE]))
    assert X.main([str(tmp_path)]) == 0 and "1 of 1 changes are right" in capsys.readouterr().out
    (tmp_path / "cases.json").write_text(json.dumps([CASE, {**CASE, "kind": "another", "cells": {"Summary!A2": "Sum total"}}, {**CASE, "cells": {}, "refused": True}]))
    assert X.main([str(tmp_path), "--json", str(tmp_path / "out.json")]) == 1
    out = capsys.readouterr().out
    assert "1 of 3 changes are right" in out and "should be Sum total, is Total" in out and "it should have been refused" in out
    assert json.loads((tmp_path / "out.json").read_text())["kinds"]["another"] == {"right": 0, "wrong": 1}
    assert X.main([str(tmp_path), "--part", "1/3"]) == 0


# ---------------------------------------------------------------- the list
@pytest.mark.parametrize(("entry", "said"), [({}, "no file"), ({**CASE, "cells": {}}, "nothing is listed"), ({**CASE, "cells": {"A2": 1}}, "is no cell"), ({**CASE, "refused": True}, "refused and lists"),
                                            ({**CASE, "operations": []}, "operations"), ({**CASE, "moves": [["Model", "col"]]}, "can't be read"), ({**CASE, "file": "none.xlsx"}, "not in the folder"),
                                            ({**CASE, "file": "../x.xlsx"}, "outside"), ({**CASE, "cells": []}, "must be a dict"), ("text", "no object"), ({**CASE, "kind": ""}, "no kind")])
def test_a_list_that_cant_be_used_is_refused(tmp_path, capsys, entry, said):
    (tmp_path / "appendix.xlsx").write_bytes(b"")
    (tmp_path / "cases.json").write_text(json.dumps([entry]))
    assert X.main([str(tmp_path)]) == 2 and said in capsys.readouterr().err


def test_cases_inside_the_repository_are_refused(capsys):
    assert X.main([str(ROOT / "testkit")]) == 2 and "inside the repository" in capsys.readouterr().err


# ---------------------------------------------------------------- addresses, by the exam's own rules
@pytest.mark.parametrize(("move", "home", "text", "want"), [
    (["Model", "col", 4, 1], "S", "=SUM(Model!B5:D5)+Inputs!$D$2+'Model'!$D$1", "=SUM(Model!B5:E5)+Inputs!$D$2+'Model'!$E$1"),
    (["Model", "col", 4, 1], "Model", "=SUM(B5:C5)+D5+$A5", "=SUM(B5:C5)+E5+$A5"),
    (["Model", "row", 3, -1], "Model", "=SUM(B3:B4)+B3+LOG10(B4)", "=SUM(B3:B3)+#REF!+LOG10(B3)"),
    (["Model", "row", 3, -2], "S", "=SUM(Model!B1:B9)+Model!B3", "=SUM(Model!B1:B7)+Model!#REF!"),
    (["Model", "col", 2, 1], "Model", "=SUM(A:C)+SUM(3:3)", "=SUM(A:D)+SUM(3:3)"),
    (["Model", "row", 2, 1], "Model", '="B2"&B2&Orders[[#This Row],[B2]]&[1]Model!B2&Q1_B2', '="B2"&B3&Orders[[#This Row],[B2]]&[1]Model!B2&Q1_B2'),
    (["Model", "rename", "Plan 26"], "S", "=Model!B2+SUM('Model'!A:A)+Model2!B2", "='Plan 26'!B2+SUM('Plan 26'!A:A)+Model2!B2"),
    (["Model", "delete"], "S", "=Model!B2+B2", "=#REF!+B2")])
def test_a_move_changes_addresses_as_excel_does(move, home, text, want):
    assert X.Move(move).formula(text, home) == want


def test_what_a_workbook_holds_moves_with_it(tmp_path):
    p = EB.make("appendix", tmp_path)
    was = X.facts(p)
    now = X.expected(was, {"id": "1", "moves": [["Model", "col", 3, 1]]}, X.File(p).owner)
    assert was["file is whole"] == [] and now["name net"] == "Model!$B$7:$E$7" and now["print area of Model"] == "Model!$A$1:$E$7" and now["panes of Model"] == "B2"
    assert now["colour rules of Model"][0]["on"] == "B7:E7" and now["look Model!C4"] == was["look Model!B4"] and now["Model!E5"] == "=SUM(E3:E4)"
    assert X.compare(was, was, False, set()) == [] and X.compare(now, was, True, set())


def test_what_a_pivot_table_reads_moves_with_the_sheet_it_names(tmp_path):
    p = EB.make("pivot", tmp_path)
    was, k = X.facts(p), "addresses in xl/pivotCache/pivotCacheDefinition1.xml"
    assert was[k] == [["source", "Sales!A1:C5"]]
    for move, want in ((["Sales", "row", 3, 1], "Sales!A1:C6"), (["Sales", "col", 1, 1], "Sales!B1:D5"), (["Summary", "row", 1, 1], "Sales!A1:C5"), (["Sales", "rename", "All sales"], "'All sales'!A1:C5")):
        assert X.expected(was, {"id": "1", "moves": [move]}, X.File(p).owner)[k] == [["source", want]]


def test_figures_an_array_formula_fills_are_results_and_no_inputs(tmp_path):
    was = X.facts(EB.make("arrays", tmp_path))
    assert was["S!F2"].startswith("array F2:F4") and "S!F3" not in was and was["result S!F3"] == 18 and "S!B10" not in was and was["result S!B10"] == 50


def test_the_text_of_a_merged_cell_may_stay_when_its_first_column_goes(tmp_path):
    p = EB.make("merged", tmp_path)
    now = X.expected(X.facts(p), {"id": "1", "moves": [["Plan", "col", 1, -1]]}, X.File(p).owner)
    assert X.same(now["Plan!A1"], "Hotel plan") and X.same(now["Plan!A1"], None) and not X.same(now["Plan!A1"], "Hotel")


@no_office
def test_the_folder_of_the_cases_stays_as_it_is_and_one_file_can_serve_many_cases(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setattr(OM, "edit_office_file", lambda p, steps, in_place=True: ("nothing", False))
    p = EB.make("appendix", tmp_path)
    opened = []
    theirs = X.by_libreoffice
    monkeypatch.setattr(X, "by_libreoffice", lambda jobs, folder: (opened.extend(str(a) for a, _, _ in jobs), theirs(jobs, folder)))
    case = {"file": p.name, "kind": "a column", "operations": [{"op": "insert_columns"}], "moves": [["Model", "col", 3, 1]]}
    (tmp_path / "cases.json").write_text(json.dumps([case, case]))
    got = X.run(tmp_path)
    assert got["right"] == 0 and not [w for c in got["cases"] for w in c["wrong"] if "could not make" in w]
    assert opened and not [x for x in opened if Path(x).parent == tmp_path] and sorted(x.name for x in tmp_path.iterdir()) == ["appendix.xlsx", "cases.json"]


@pytest.mark.parametrize(("key", "want", "right", "wrong"), [
    ("addresses in xl/drawings/commentsDrawing1.vml", [["Row", "1"], ["Column", ""], ["Row", "4"], ["Column", "2"]], [["Row", "4"], ["Column", "2"]], [["Row", "1"], ["Column", "1"], ["Row", "4"], ["Column", "2"]]),
    ("addresses in xl/threadedComments/threadedComment1.xml", [["ref", ""], ["ref", "B2"]], [["ref", "B2"]], []),
    ("addresses in xl/charts/chart1.xml", [["f", "M!#REF!"], ["f", "M!$A$1"]], [["f", "M!$A$1"]], [["f", "M!$A$2"]]),
    ("extra of M, sparklineGroups", [["f", "M!#REF!"], ["sqref", ""], ["f", "M!B3:D3"], ["sqref", "E3"]], [["f", "M!B3:D3"], ["sqref", "E3"]], [["f", "M!B3:D3"], ["sqref", "E4"]])])
def test_what_stood_on_a_deleted_line_may_go_with_it_and_nothing_else(key, want, right, wrong):
    rest = "rest of " + key if key.startswith("extra") else "part " + key.removeprefix("addresses in ")

    def told(want, part, got, now):
        return X.compare({key: want, rest: part, "file is whole": []}, {key: got, rest: now, "file is whole": []}, True, set())
    assert told(want, "aaa", right, "bbb") == [] and told(want, "aaa", wrong, "bbb")
    assert told(right, "aaa", right, "bbb"), "nothing went out, so the rest has to be the same"
