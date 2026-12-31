"""No tool of the office kits replaces or deletes a file that it did not make (31 Dec 2026: excel_template, with one value that found no cell, deleted
the workbook that stood under the name asked for; a file with the default name was written over without a word)."""
import json
import zipfile

import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT
from meshpool_harness.agent import office_mcp_server as S

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _plan(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["Line", 2026, 2027], ["Sales", 100, None], ["Growth", "=B2*2", "=C2*2"]):
        ws.append(r)
    wb.save(path)
    return path


def _mine(path):
    wb = Workbook()
    wb.active["A1"] = "my own work"
    wb.save(path)
    return path.read_bytes()


def _filled(folder) -> list:
    return sorted(p.name for p in folder.glob("*.xls*") if load_workbook(p).sheetnames == ["Plan"] and load_workbook(p)["Plan"]["C2"].value == 7)


def test_a_value_without_a_cell_leaves_the_file_of_that_name_alone(tmp_path):
    _plan(tmp_path / "T.xlsx")
    mine = _mine(tmp_path / "mine.xlsx")
    text, bad = D.office("excel_template", tmp_path, path="T.xlsx", values={"Plan!B3": 7}, output="mine.xlsx")
    assert bad and "nothing was saved" in text and (tmp_path / "mine.xlsx").read_bytes() == mine
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["T.xlsx", "mine.xlsx"]


@pytest.mark.parametrize("name, output", [("T_filled.xlsx", None), ("mine.xlsx", "mine.xlsx")], ids=["the default name", "a name asked for"])
def test_a_filled_template_takes_a_free_name(name, output, tmp_path):
    _plan(tmp_path / "T.xlsx")
    mine = _mine(tmp_path / name)
    text, bad = D.office("excel_template", tmp_path, path="T.xlsx", values={"Plan!C2": 7}, **({"output": output} if output else {}))
    assert not bad and (tmp_path / name).read_bytes() == mine
    made = _filled(tmp_path)
    assert len(made) == 1 and made[0] in text and f"{name} was there already" in text, text


def test_a_free_name_is_used_as_it_is(tmp_path):
    _plan(tmp_path / "T.xlsx")
    text, bad = D.office("excel_template", tmp_path, path="T.xlsx", values={"Plan!C2": 7}, output="new/Plan 2027.xlsx")
    assert not bad and load_workbook(tmp_path / "new" / "Plan 2027.xlsx")["Plan"]["C2"].value == 7 and "already" not in text, text


def test_a_second_try_for_the_same_ask_goes_into_the_same_file(tmp_path):
    _plan(tmp_path / "T.xlsx")
    for v in (5, 7):
        D.office("excel_template", tmp_path, path="T.xlsx", values={"Plan!C2": v}, output="Plan 2027.xlsx", _asked="fill in our plan", _chat="c1")
    assert _filled(tmp_path) == ["Plan 2027.xlsx"] and not (tmp_path / "Plan 2027 (2).xlsx").exists()
    D.office("excel_template", tmp_path, path="T.xlsx", values={"Plan!C2": 9}, output="Plan 2027.xlsx", _asked="now with nine", _chat="c1")
    assert _filled(tmp_path) == ["Plan 2027.xlsx"], "a file of an earlier message was replaced"


def test_a_try_that_places_nothing_keeps_the_file_made_before(tmp_path):
    _plan(tmp_path / "T.xlsx")
    ask = {"path": "T.xlsx", "output": "Plan 2027.xlsx", "_asked": "fill in our plan", "_chat": "c2"}
    D.office("excel_template", tmp_path, values={"Plan!C2": 7}, **ask)
    assert D.office("excel_template", tmp_path, values={"Plan!B3": 7}, **ask)[1]
    assert _filled(tmp_path) == ["Plan 2027.xlsx"]


@needs_office
def test_the_cases_and_a_what_if_take_a_free_name(tmp_path):
    _plan(tmp_path / "T.xlsx")
    mine = {n: _mine(tmp_path / n) for n in ("T_cases.xlsx", "T_whatif.xlsx")}
    cases, bad = D.office("excel_cases", tmp_path, path="T.xlsx", result="Plan!B3", cases=[{"input": "Plan!B2", "low": 90, "high": 120, "reason": "two offers"}])
    what, worse = D.office("excel_whatif", tmp_path, path="T.xlsx", sets=["Plan!B2=120"])
    assert not bad and not worse, cases + what
    assert {n: (tmp_path / n).read_bytes() for n in mine} == mine
    assert len(list(tmp_path.glob("*.xlsx"))) == 5 and "T_cases (2).xlsx" in cases and "T_whatif (2).xlsx" in what


@needs_office
def test_another_ending_does_not_lead_back_to_the_file_itself(tmp_path):
    """m.csv becomes m.xlsx, and that is the workbook asked about."""
    was = _plan(tmp_path / "m.xlsx").read_bytes()
    for tool, kw in (("excel_whatif", {"sets": ["Plan!B2=120"]}), ("excel_template", {"values": {"Plan!C2": 7}}),
                     ("excel_cases", {"result": "Plan!B3", "cases": [{"input": "Plan!B2", "low": 90, "high": 120, "reason": "two offers"}]})):
        text, bad = D.office(tool, tmp_path, path="m.xlsx", output="m.csv", **kw)
        assert bad and "input file" in text and (tmp_path / "m.xlsx").read_bytes() == was, text


def test_the_other_kits_leave_a_file_alone_too(tmp_path, monkeypatch):
    """A stand-in for the kit programs writes where they are told to."""
    def program(script, args, **kw):
        from pathlib import Path
        Path(args[args.index("-o") + 1]).write_bytes(b"made")
        return "ok", 0
    monkeypatch.setattr(KT, "_run", program)
    _plan(tmp_path / "T.xlsx")
    (tmp_path / "style.json").write_text(json.dumps({"font": {"name": "Arial", "size": 10}}))
    (tmp_path / "T_restyled.xlsx").write_bytes(b"theirs")
    text, bad = D.office("excel_restyle", tmp_path, path="T.xlsx", style="style.json")
    assert not bad and "T_restyled (2).xlsx" in text and (tmp_path / "T_restyled.xlsx").read_bytes() == b"theirs"
    (tmp_path / "notes.json").write_text("theirs")
    text, bad = D.office("excel_style", tmp_path, path="T.xlsx", output="notes.json")
    assert not bad and "notes (2).json" in text and (tmp_path / "notes.json").read_text() == "theirs"
    for _ in range(2):                                                         # a working file of the app's own is written anew
        D.office("excel_style", tmp_path, path="T.xlsx")
    assert len(list((tmp_path / ".meshpool" / "kits").iterdir())) == 1


def _stand_in(monkeypatch):
    """A kit program that writes its own arguments where it is told to."""
    def program(script, args, **kw):
        from pathlib import Path
        Path(args[args.index("-o") + 1]).write_text(" ".join(map(str, args)))
        return "ok", 0
    monkeypatch.setattr(KT, "_run", program)
    monkeypatch.setattr(KT, "_lost", lambda *a: "")


def _calls(folder):
    (folder / "style.json").write_text("{}")
    return {"T_whatif": lambda k, **c: D.office("excel_whatif", folder, path="T.xlsx", sets=[f"Plan!B2=12{k}"], **c),
            "T_restyled": lambda k, **c: D.office("excel_restyle", folder, path="T.xlsx", style="style.json", **c)}


@pytest.mark.parametrize("stem", ["T_whatif", "T_restyled"])
@pytest.mark.parametrize("taken", [False, True], ids=["free", "the person's file stands there"])
def test_many_calls_of_one_ask_leave_one_unnamed_file(stem, taken, tmp_path, monkeypatch):
    _stand_in(monkeypatch)
    _plan(tmp_path / "T.xlsx")
    call = _calls(tmp_path)[stem]
    if taken:
        (tmp_path / f"{stem}.xlsx").write_text("theirs")
    ask = {"_asked": f"try some values, {stem} {taken}", "_chat": "c5"}
    for k in range(5):
        text, bad = call(k, **ask)
        assert not bad, text
    made = f"{stem} (2).xlsx" if taken else f"{stem}.xlsx"
    assert sorted(p.name for p in tmp_path.glob("T_*")) == sorted({made, f"{stem}.xlsx"}) and made in text
    if taken:
        assert (tmp_path / f"{stem}.xlsx").read_text() == "theirs"
    before = (tmp_path / made).read_text()
    call(9, _asked="and now something else", _chat="c5")
    call(9, _asked=ask["_asked"], _chat="c6")
    assert (tmp_path / made).read_text() == before, "a file of an earlier message or of another chat was replaced"
    assert len(list(tmp_path.glob("T_*"))) == 3 + taken


def test_an_unnamed_file_replaces_only_what_the_same_tool_made_from_the_same_source(tmp_path, monkeypatch):
    _stand_in(monkeypatch)
    _plan(tmp_path / "T.xlsx")
    ask = {"_asked": "what if sales are higher?", "_chat": "c7"}
    call = _calls(tmp_path)["T_whatif"]
    call(1, output="T_whatif.xlsx", **ask)                                     # a name the ask gave
    named = (tmp_path / "T_whatif.xlsx").read_text()
    call(2, **ask)
    assert (tmp_path / "T_whatif.xlsx").read_text() == named and (tmp_path / "T_whatif (2).xlsx").exists()
    _plan(tmp_path / "P.xlsx")
    (tmp_path / "P.xltx").write_bytes((tmp_path / "P.xlsx").read_bytes())       # both would be filled in as P_filled.xlsx
    for src in ("P.xlsx", "P.xltx", "P.xlsx"):
        text, bad = D.office("excel_template", tmp_path, path=src, values={"Plan!C2": 7}, **ask)
        assert not bad, text
    assert sorted(p.name for p in tmp_path.glob("P_*")) == ["P_filled (2).xlsx", "P_filled.xlsx"]


def test_a_deck_that_is_not_the_chats_is_neither_replaced_nor_taken_for_its_own(tmp_path, monkeypatch):
    def program(script, args, **kw):
        from pathlib import Path
        Path(args[args.index("-o") + 1]).write_bytes(b"made")
        return "ok", 0
    monkeypatch.setattr(KT, "_run", program)
    monkeypatch.setattr(KT, "_outline", lambda deck: "")
    (tmp_path / "a.pptx").write_bytes(b"template")
    (tmp_path / "board.pptx").write_bytes(b"theirs")
    text, bad = D.office("deck_structure", tmp_path, path="a.pptx", order="1", output="board.pptx", _chat="c3")
    assert bad and "board (2).pptx" in text and (tmp_path / "board.pptx").read_bytes() == b"theirs", text
    text, bad = D.office("deck_fill", tmp_path, path="board.pptx", spec='{"slides": []}', _chat="c3")
    assert not bad and "in place" not in text and (tmp_path / "board.pptx").read_bytes() == b"theirs", text
    text, bad = D.office("deck_structure", tmp_path, path="a.pptx", order="1", output="board (2).pptx", _chat="c3")
    assert not bad, text
    text, bad = D.office("deck_structure", tmp_path, path="a.pptx", order="1,2", output="board (2).pptx", _chat="c3")
    assert not bad and not (tmp_path / "board (2) (2).pptx").exists(), "a deck this chat made goes into its own file again"


CASES = {"result": "Plan!B3", "cases": [{"input": "Plan!B2", "low": 90, "high": 120, "reason": "two offers"}]}


@needs_office
def test_the_cases_of_a_chat_go_into_their_own_file_again_in_a_later_message(tmp_path):
    """The second run went to "cases (2).xlsx", and the next step moved the first, old one over the model."""
    def run(sales, asked, **kw):
        wb = load_workbook(_plan(tmp_path / "T.xlsx"))
        wb["Plan"]["B2"] = sales
        wb.save(tmp_path / "T.xlsx")
        text, bad = D.office("excel_cases", tmp_path, path="T.xlsx", _asked=asked, **{"_chat": "c21", "output": "cases.xlsx", **CASES, **kw})
        assert not bad, text
        return text
    run(100, "make the model")
    text = run(110, "your answer needs one more look")
    assert load_workbook(tmp_path / "cases.xlsx")["Plan"]["B2"].value == 110 and not (tmp_path / "cases (2).xlsx").exists(), text
    S._WROTE.clear()                                                           # a restarted server
    text = run(115, "and now again")
    assert load_workbook(tmp_path / "cases.xlsx")["Plan"]["B2"].value == 115 and not (tmp_path / "cases (2).xlsx").exists(), text
    wb = load_workbook(tmp_path / "cases.xlsx")
    wb["Plan"]["A9"] = "my own remark"
    wb.save(tmp_path / "cases.xlsx")
    text = run(120, "once more")
    assert load_workbook(tmp_path / "cases.xlsx")["Plan"]["A9"].value == "my own remark", "a file the person worked in was replaced"
    assert load_workbook(tmp_path / "cases (2).xlsx")["Plan"]["B2"].value == 120 and "the new file is cases (2).xlsx" in text, text
    text = run(125, "and again")                                               # the second name is its own file now
    assert load_workbook(tmp_path / "cases (2).xlsx")["Plan"]["B2"].value == 125 and not (tmp_path / "cases (3).xlsx").exists() and "cases (2).xlsx" in text, text
    text = run(130, "make cases", _chat="c22")
    assert load_workbook(tmp_path / "cases (2).xlsx")["Plan"]["B2"].value == 125 and "cases (3).xlsx" in text, "another chat's file was replaced"


@needs_office
def test_the_cases_of_another_workbook_do_not_replace_the_first(tmp_path):
    for name in ("T.xlsx", "U.xlsx"):
        _plan(tmp_path / name)
        text, bad = D.office("excel_cases", tmp_path, path=name, output="cases.xlsx", _asked=f"cases of {name}", _chat="c23", **CASES)
        assert not bad, text
    assert (tmp_path / "cases (2).xlsx").exists() and "cases (2).xlsx" in text
