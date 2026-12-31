"""0.0.52: a tool call with bad arguments comes back as a sentence that names the argument. It never shows a Python
error, stops the server or leaves a file half changed (core/toolargs.py, agent/mcp_stdio.py, office_mcp_server.py)."""
import json
import random
import re

import openpyxl
import pytest
from docx import Document
from pptx import Presentation

from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.core.toolargs import fit_arguments
from meshpool_harness.core.tools import ToolError, validate
from tests.reply_damage_0052 import damage

pytestmark = pytest.mark.fast
PYTHON_WORDS = re.compile(r"Traceback|(?:Type|Attribute|Key|Index|Overflow|Unicode\w*|Recursion|IllegalCharacter)Error|"
                          r"\.py:\d+|object has no attribute|NoneType")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    for r in range(1, 8):
        wb.active.append([f"row {r}", r * 10, f"=B{r}*2"])
    wb.create_sheet("T")["A1"] = "hello"
    wb.save(tmp_path / "b.xlsx")
    d = Document()
    d.add_paragraph("Revenue grew 12% on strong demand.")
    d.add_paragraph("Costs fell.")
    d.save(tmp_path / "m.docx")
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Revenue doubled"
    p.save(tmp_path / "d.pptx")
    return tmp_path


def call(name, args):
    """(text, failed) of one call through the server's own request handler."""
    r = S.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    assert "result" in r, r
    return "\n".join(c.get("text", "") for c in r["result"]["content"]), r["result"]["isError"]


# ---- what each argument may be
def test_arguments_of_the_right_type_are_not_changed():
    schema = {"properties": {"s": {"type": "string"}, "i": {"type": "integer"}, "n": {"type": "number"},
                             "b": {"type": "boolean"}, "a": {"type": "array", "items": {"type": "string"}},
                             "o": {"type": "object"}, "any": {}}, "required": ["s"]}
    args = {"s": "x \U0001f600\n\t", "i": 3, "n": 2.5, "b": False, "a": ["p", ""], "o": {"k": [1, None]}, "any": [None]}
    assert fit_arguments("t", args, schema) == (args, "")


@pytest.mark.parametrize("given, want", [
    ({"i": "3"}, {"i": 3}), ({"i": 3.0}, {"i": 3}), ({"b": "true"}, {"b": True}), ({"a": "one.csv"}, {"a": ["one.csv"]}),
    ({"a": '["x", "y"]'}, {"a": ["x", "y"]}), ({"a": ["x", None, 5]}, {"a": ["x", "5"]}), ({"s": [1, 3]}, {"s": "1,3"}),
    ({"s": 7}, {"s": "7"}), ({"s": None, "i": None}, {}), ({"o": '{"k": 1}'}, {"o": {"k": 1}}), ({"s": "a\ud800"}, {"s": "a\ufffd"})])
def test_a_clear_slip_is_put_right(given, want):
    schema = {"properties": {"s": {"type": "string"}, "i": {"type": "integer"}, "b": {"type": "boolean"},
                             "a": {"type": "array", "items": {"type": "string"}}, "o": {"type": "object"}}}
    assert fit_arguments("t", given, schema) == (want, "")


@pytest.mark.parametrize("name, args, says", [
    ("make_document", {"markdown": ["# a", {"b": 1}]}, "make_document: `markdown` must be text, but it was a list"),
    ("make_document", {"markdown": True}, "`markdown` must be text"),
    ("make_document", {"markdown": None}, "markdown"),
    ("make_pdf", {"markdown": "x", "filename": {"a": 1}}, "`filename` must be text, but it was an object"),
    ("make_deck", {"request": "a deck", "slides": "many"}, "`slides` must be a whole number, but it was the text 'many'"),
    ("make_deck", {"request": "a deck", "files": [["a.csv"], {"b": 2}]}, "`files[1]` must be text"),
    ("read_document", {"path": ["b.xlsx", "m.docx"]}, "`path` must be text"),
    ("recalc_and_read", {"path": 5.5, "cells": [{"a": 1}]}, "`cells[0]` must be text"),
    ("fit_text", {"text": "a", "width_in": float("inf"), "height_in": 1}, "`width_in` must be a number"),
    ("place_on_grid", {"col": [{}], "span": 2}, "`col` must be a whole number"),
    ("deck_fill", {"path": "d.pptx"}, "`spec`"),
    ("deck_fill", {"path": "d.pptx", "spec": [1, 2]}, "`spec`: `slides[0]` must be an object, but it was a number"),
    ("deck_fill", {"path": "d.pptx", "spec": '{"slides": [{"slide": "one"}]}'}, "`slide entry.slide` must be a whole number"),
    ("edit_office_file", {"path": "b.xlsx", "operations": 5.5}, "`operations[0]` must be an object"),
    ("write_cells", {"path": "b.xlsx", "sheet": "S", "cells": [{"ref": "E1", "value": [1]}]}, "`value` must be a number, text"),
    ("write_cells", {"path": "b.xlsx", "sheet": "a/b", "cells": [{"ref": "E1", "value": 1}]}, "cannot name a sheet"),
    ("add_chart", {"deck": "d.pptx", "slide": 1, "kind": "bar", "categories": ["a"], "series": {"x": ["$4.2bn"]}},
     "`series['x'][0]` must be a number, but it was the text '$4.2bn'"),
    ("add_chart", {"deck": "d.pptx", "slide": 1, "kind": "scatter", "series": {"x": [1, 2]}}, "[x, y] pairs"),
    ("add_table", {"deck": "d.pptx", "slide": 1, "rows": [["A"], [{"b": 1}]]}, "`rows[1][0]` must be"),
    ("make_pdf", {"markdown": '```chart\n{"type": "bar", "labels": ["a"], "values": [null, "x"]}\n```'}, "`values[1]` must be a number"),
])
def test_a_bad_argument_is_named(proj, monkeypatch, name, args, says):
    monkeypatch.setattr(S, "HELPERS", S.HELPERS)
    monkeypatch.setattr(S, "TOOLS", {**S.TOOLS, **S.HELPERS})
    before = {f.name: f.read_bytes() for f in proj.iterdir() if f.is_file()}
    text, failed = call(name, args)
    assert failed and says in text and not PYTHON_WORDS.search(text), text
    assert {f.name: f.read_bytes() for f in proj.iterdir() if f.is_file()} == before


# ---- edit_office_file: a step that cannot run is named, the others run
def test_one_bad_step_does_not_cost_the_others(proj):
    steps = [
        {"op": "set_cell", "sheet": "S", "cell": "D1", "value": 7},
        {"op": "set_cell", "sheet": "S", "cell": "D2", "value": {"a": 1}},
        {"op": "set_cell", "sheet": "S", "value": 1},
        {"op": "set_cell", "sheet": "S", "cell": "A1:C3", "value": 1},
        {"op": "set_range", "sheet": "S", "start": "F1", "values": [[1, [2]]]},
        {"op": "add_sheet", "name": "x" * 40},
        {"op": "add_row", "sheet": "T", "values": [1, "x\x0b"]},
        {"op": "clear_cell", "sheet": "S", "range": "A:A"},
        {"op": "set_range", "sheet": "S", "range": "H1:I2", "values": [[1, 2], [3, None]]}]
    was = (proj / "b.xlsx").read_bytes()
    # one that would have moved cells costs the call: the steps after it name cells as if it had been done
    text, failed = call("edit_office_file", {"path": "b.xlsx", "operations": steps[:5] + [{"op": "delete_rows", "sheet": "S", "row": "soon"}] + steps[5:]})
    assert failed and "step 6 (delete_rows)" in text and "`row` must be a whole number" in text and not PYTHON_WORDS.search(text), text
    assert (proj / "b.xlsx").read_bytes() == was
    text, failed = call("edit_office_file", {"path": "b.xlsx", "operations": steps})
    assert not failed and not PYTHON_WORDS.search(text), text
    for said in ("step 2 (set_cell) not run: `value`", "step 3 (set_cell) not run: it needs `cell`", "step 4", "values[0][1]",
                 "cannot name a sheet"):
        assert said in text, (said, text)
    wb = openpyxl.load_workbook(proj / "b.xlsx")
    s = wb["S"]
    assert s["D1"].value == 7 and s["A1"].value is None and s["C1"].value == "=B1*2" and s["I1"].value == 2
    assert [c.value for c in wb["T"][2]][:2] == [1, "x"]


@pytest.mark.parametrize("step, says", [
    ({"op": ["set_formula"], "cell": "ab", "formula": "=1"}, "`cell` must be one cell like B28"),
    ({"op": "set_range", "start": True, "values": [[1]]}, "`start` must be the first cell"),
    ({"op": "set_range", "start": 10 ** 9, "values": [[1]]}, "`start` must be the first cell")])
def test_a_step_that_names_no_cell(step, says, proj):
    text, _ = call("edit_office_file", {"path": "b.xlsx", "operations": [{"sheet": "S", **step}]})
    assert says in text and not PYTHON_WORDS.search(text), text


@pytest.mark.parametrize("field, says", [
    ({"cells": [1, "A2"]}, "write it as 1:1"), ({"range": "B"}, "write it as B:B"), ({"cells": ["0"]}, "'0' is not a cell"),
    ({"cell": "A0"}, "is not a cell or range"), ({"range": "A1:XFE2"}, "is not a cell or range")])
def test_a_row_or_a_column_is_cleared_only_when_it_is_named_as_one(field, says, proj):
    before = (proj / "b.xlsx").read_bytes()
    text, _ = call("edit_office_file", {"path": "b.xlsx", "operations": [{"op": "clear_cell", "sheet": "S", **field}]})
    assert says in text and not PYTHON_WORDS.search(text), text
    assert (proj / "b.xlsx").read_bytes() == before


def test_word_and_powerpoint_steps(proj):
    text, failed = call("edit_office_file", {"path": "m.docx", "operations": [
        {"op": "append_paragraph", "text": "End", "style": "No Such Style"}, {"op": "replace_text", "find": ["Costs"], "replace": "Expenses"},
        {"op": "replace_text", "find": {"a": 1}, "replace": "x"}, 5, {"op": "append_paragraph", "text": "Last\x00 \ud800"}]})
    assert "operations[3]" in text and failed                         # the list itself holds something that is no step
    text, failed = call("edit_office_file", {"path": "m.docx", "operations": [
        {"op": "append_paragraph", "text": "End", "style": "No Such Style"}, {"op": "replace_text", "find": ["Costs"], "replace": "Expenses"},
        {"op": "replace_text", "find": {"a": 1}, "replace": "x"}, {"op": "append_paragraph", "text": "Last\x00 \ud800"}]})
    assert not failed and "no paragraph style 'No Such Style'" in text and "step 3 (replace_text) not run: `find`" in text
    assert [p.text for p in Document(proj / "m.docx").paragraphs] == ["Revenue grew 12% on strong demand.", "Expenses fell.", "Last \ufffd"]
    text, failed = call("edit_office_file", {"path": "d.pptx", "operations": [
        {"op": "set_notes", "slide": "1", "text": "say this"}, {"op": "set_notes", "slide": [], "text": "x"}]})
    assert not failed and "step 2 (set_notes) not run: `slide`" in text
    assert Presentation(proj / "d.pptx").slides[0].notes_slide.notes_text_frame.text == "say this"


def test_a_document_is_saved_whatever_characters_its_text_holds(proj):
    text, failed = call("make_document", {"markdown": "# Plan\x0b\n\nHalf an emoji \ud83d here, a whole one \U0001f600.", "filename": "p.docx"})
    assert not failed, text
    assert any("a whole one \U0001f600." in p.text for p in Document(proj / "p.docx").paragraphs)


VALID = {
    "edit_office_file": [
        {"path": "b.xlsx", "operations": [{"op": "set_cell", "sheet": "S", "cell": "D1", "value": 7},
                                          {"op": "clear_cell", "sheet": "S", "range": "A4:A5"},
                                          {"op": "delete_rows", "sheet": "S", "row": 2, "count": 1},
                                          {"op": "set_range", "sheet": "S", "start": "F1", "values": [[1, 2], [3, 4]]},
                                          {"op": "add_sheet", "name": "N"}, {"op": "freeze_panes", "sheet": "S", "cell": "A2"},
                                          {"op": "set_column_width", "sheet": "S", "column": "B", "width": 20},
                                          {"op": "add_row", "sheet": "T", "values": [1, "x"]},
                                          {"op": "add_sensitivity", "fcf_sheet": "S", "wacc": "B1", "wacc_step": 0.01},
                                          {"op": "add_comment", "sheet": "S", "cell": "A1", "text": "c"}], "in_place": True},
        {"path": "m.docx", "operations": [{"op": "replace_text", "find": "Costs", "replace": "Expenses"},
                                          {"op": "tracked_replace", "find": "Revenue", "replace": "Sales"},
                                          {"op": "tracked_delete", "find": "fell"},
                                          {"op": "append_paragraph", "text": "End", "style": "Normal"},
                                          {"op": "add_comment", "find": "grew", "text": "why?"}]},
        {"path": "d.pptx", "operations": [{"op": "replace_text", "find": "doubled", "replace": "tripled"},
                                          {"op": "set_notes", "slide": 1, "text": "say this"}]}],
    "write_cells": [{"path": "b.xlsx", "sheet": "S", "cells": [{"ref": "E1", "value": 5, "role": "input", "format": "usd"},
                                                              {"ref": "E2", "value": "=E1*2", "role": "formula"}]}],
    "add_chart": [{"deck": "d.pptx", "slide": 1, "kind": "bar", "categories": ["a", "b"], "series": {"x": [1, 2]},
                   "title": "T", "col": 1, "span": 12, "top_in": 1.5, "height_in": 4}],
    "add_table": [{"deck": "d.pptx", "slide": 1, "rows": [["A", "B"], ["x", 1]], "header": True, "col": 1, "span": 12}],
    "make_document": [{"markdown": "# R\n\n| A | B |\n|---|---|\n| 1 | 2 |", "filename": "r.docx", "title": "R", "paper": "A4"}],
    "read_document": [{"path": "b.xlsx", "sheet": "S", "range": "A1:C3"}, {"path": "m.docx"}],
    "fit_text": [{"text": "Revenue grew", "width_in": 4, "height_in": 1, "bold": True, "max_pt": 28}],
}


def test_valid_calls_reach_the_tool_unchanged():
    from meshpool_harness.core.reply import clean_text
    schemas = {k: v[2] for k, v in {**S.TOOLS, **S.HELPERS}.items()}
    for name, calls in VALID.items():
        for args in calls:
            assert json.dumps(clean_text(fit_arguments(name, args, {"properties": schemas[name]})[0])) == json.dumps(args)
            for key, fields in (("operations", S._STEP), ("cells", S._CELL)):
                if key in args:
                    assert S._fit_steps(args[key], fields, args["path"][-5:]) == (args[key], [])


def test_hundreds_of_damaged_calls(proj, monkeypatch):
    monkeypatch.setattr(S, "TOOLS", {**S.TOOLS, **S.HELPERS})
    monkeypatch.setattr(S, "_workbook_scan", lambda p: "")
    monkeypatch.setattr("meshpool_harness.xl_values.fill", lambda p: None)
    first = {f.name: f.read_bytes() for f in proj.iterdir() if f.is_file()}
    rnd = random.Random(52)
    for i in range(420):
        name = rnd.choice([n for n in VALID for _ in range(3 if n == "edit_office_file" else 1)])
        args = damage(rnd.choice(VALID[name]), rnd)
        text, _ = call(name, args)
        assert not PYTHON_WORDS.search(text), (name, args, text)
        for f in proj.iterdir():
            assert ".part" not in f.name, (name, args)
            if f.is_file() and f.name not in first:
                f.unlink()
        for f, data in first.items():
            (proj / f).write_bytes(data)


# ---- the built-in tools of the agent loop
@pytest.mark.parametrize("name, args, says", [
    ("finish", {"answer": "x", "evidence": [["pytest"], {"a": 1}]}, "`evidence[1]` must be text"),
    ("bash", {"command": "echo a\x00b"}, "`command` holds a NUL"),
    ("read_file", {"path": "a\x00"}, "`path` holds a NUL"),
    ("bash", {"command": {"cmd": "ls"}}, "`command` must be text")])
def test_built_in_tools(name, args, says):
    with pytest.raises(ToolError, match=re.escape(says)):
        validate(name, args, [name])


def test_valid_fill_specs_are_read_as_before():
    from engines.office_kits.tools import normalize_spec
    s = {"slides": [{"slide": 2, "text": {"5": "new"}, "table": {"7": [["a", "b"]]}, "delete": [3],
                     "chart": {"9": {"categories": ["a"], "series": {"x": [1]}}}}]}
    assert normalize_spec(s) == s and normalize_spec(s["slides"]) == s
    assert normalize_spec([{"index": 2, "shapes": [{"id": 5, "text": "new"}]}]) == {"slides": [{"slide": 2, "text": {"5": "new"}}]}


def test_a_number_among_the_evidence_is_text():
    assert validate("finish", {"answer": "x", "evidence": ["pytest", 5, None]}, ["finish"])["evidence"] == ["pytest", "5"]


def test_a_file_name_in_brackets_is_a_file_in_the_project(proj, tmp_path_factory, monkeypatch):
    """Only `spec` may be JSON written inline. Any other path that began with a bracket was taken for JSON: it was not
    looked for in the project, and an output was written to the folder the server runs in."""
    monkeypatch.chdir(tmp_path_factory.mktemp("server"))
    (proj / "b.xlsx").rename(proj / "[Draft] b.xlsx")
    text, failed = call("excel_style", {"path": "[Draft] b.xlsx", "output": "[Draft] style.json"})
    assert not failed, text
    assert (proj / "[Draft] style.json").is_file()
    text, failed = call("excel_style", {"path": "[Draft] b.xlsx", "output": "[x]/../../../out.json"})
    assert failed and "outside the project" in text
