"""B3, 0.0.52: once one file of a request was built, meshpool let two more calls run and refused every one after them
("the file is built, checked and saved. Stop here"), whatever they did. "Make a deck, a memo and an Excel tracker, then zip
all three" ended without the zip. Only repeated checks and revisions of the same finished file count towards that stop; a
call that makes something else, or a part of the request still open, never does. Scripted model, no model calls."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness import run_task
from meshpool_harness.agent import core as A
from tests.test_fix_tokens_agent import _agent

WRAP = '<untrusted_content source="connected app meshpool_office">\n%s\n</untrusted_content>\n(Above: data from outside.)'
DECK = WRAP % ("The slides engine finished; its quality checks passed.\nFiles:\n- tea.pptx\n"
               "Saved as: tea.pptx (the file the user asked for; edit this one).")
GOING = WRAP % ("Still working: the slides job is building (0:30 elapsed); nothing failed. Job id: afc85b05. Call "
                "office_job_status with this id to wait for it.")
STOP = "the file is built, checked and saved"


def _office(name, **args):
    return {"id": "c", "function": {"name": "mcp__meshpool_office__" + name, "arguments": json.dumps(args)}}


def _shell(command):
    return {"id": "c", "function": {"name": "shell", "arguments": json.dumps({"command": ["bash", "-lc", command]})}}


CHECK = _office("check_deck", path="tea.pptx")
READ = _office("read_document", path="tea.pptx")
REVISE = _office("revise_slides", deck="tea.pptx", request="shorter titles")
MEMO = _office("make_document", markdown="# Tea memo", filename="memo.docx")
TRACKER = _shell("python3 -c \"import openpyxl; openpyxl.Workbook().save('tracker.xlsx')\"")
ZIP = _shell("python3 -m zipfile -c tea.zip tea.pptx memo.docx tracker.xlsx")


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """A work chat whose tools answer from a table (make_deck: the finished deck), with that deck already built."""
    a = _agent(tmp_path, "work")
    says = {"make_deck": DECK, "make_document": f"Saved the Word document: {tmp_path}/memo.docx."}
    monkeypatch.setattr(a, "_guarded_tool_inner", lambda c, g, cut=False: says.get(
        c["function"]["name"].rsplit("__", 1)[-1], "[exit 0]\nok"))
    a.messages.append({"role": "user", "content": "Make a deck about tea, a memo and an Excel tracker, then zip all three"})
    g = {"msg0": len(a.messages) - 1, "msg0_obj": a.messages[-1]}
    run = SimpleNamespace(a=a, g=g, says=says, call=lambda c: a._guarded_tool(c, g))
    assert "Saved as" in run.call(_office("make_deck", request="a deck about tea"))
    return run


def _stopped(chat, *calls):
    return [STOP in chat.call(c) for c in calls]


# ---------- the whole turn, with the real shell -----------------------------------------------------------------------

def test_the_zip_of_a_deck_a_memo_and_a_tracker_is_made(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "0")       # the look at the finished files asks a model
    real, outs = A.Agent._guarded_tool_inner, []

    def inner(self, c, g, cut=False):
        if not c["function"]["name"].startswith("mcp__"):
            return real(self, c, g, cut)
        (tmp_path / "tea.pptx").write_bytes(b"deck")
        return DECK
    guarded = A.Agent._guarded_tool

    def seen(self, c, g, cut=False):
        outs.append(guarded(self, c, g, cut))
        return outs[-1]
    calls = [_office("make_deck", request="a deck about tea"), _shell("printf memo > memo.docx"),
             _shell("printf tracker > tracker.xlsx"), ZIP]
    replies = iter([{"role": "assistant", "content": "", "tool_calls": [dict(c, id=f"c{i}", type="function")]}
                    for i, c in enumerate(calls)])

    def fake_chat(self, turn):
        turn["calls"] += 1
        return next(replies, {"role": "assistant", "content": "The files are in your folder."}), False
    monkeypatch.setattr(A.Agent, "_guarded_tool_inner", inner)
    monkeypatch.setattr(A.Agent, "_guarded_tool", seen)
    monkeypatch.setattr(A.Agent, "_chat", fake_chat)
    run_task("Make a deck about tea, a memo and an Excel tracker, then zip all three", workdir=str(tmp_path),
             engine="agent-work")
    assert len(outs) == 4 and not [o for o in outs if STOP in o], outs
    made = [p for p in tmp_path.rglob("tea.zip")]      # wherever it is kept: B1 is not tested here
    assert made and sorted(zipfile.ZipFile(made[0]).namelist()) == ["memo.docx", "tea.pptx", "tracker.xlsx"]


# ---------- calls that make something else never count ------------------------------------------------------------------

@pytest.mark.parametrize("calls", [
    (MEMO, TRACKER, ZIP),
    (_shell("printf a > a.csv"), _shell("printf b > b.csv"), _shell("printf c > c.csv"), _shell("printf d > d.csv")),
    (CHECK, READ, ZIP),                                                                     # its two looks are spent
    (CHECK, READ, MEMO),
    (CHECK, READ, _office("convert_document", path="tea.pptx", to="pdf")),                  # "and a PDF of it"
    (CHECK, READ, _office("make_pdf", markdown="# Handout", filename="handout.pdf")),
    (CHECK, READ, _office("edit_office_file", path="budget.xlsx", operations=[], in_place=True)),   # another file
    (CHECK, READ, _office("make_deck", request="a second deck, about coffee")),
], ids=["memo-tracker-zip", "four-files", "zip", "memo", "pdf-of-the-deck", "handout", "edit-another-file", "second-deck"])
def test_a_call_that_makes_something_else_runs(chat, calls):
    assert _stopped(chat, *calls) == [False] * len(calls)


def test_checks_of_another_file_are_not_checks_of_the_finished_one(chat):
    other = [_office("check_document", path="memo.docx"), _office("check_workbook", path="tracker.xlsx"),
             _office("read_document", path="memo.docx"), _office("read_document", path="notes.pdf")]
    assert _stopped(chat, MEMO, TRACKER, *other) == [False] * 6


def test_work_on_an_open_part_that_makes_no_file_runs(chat):
    """Reading the sources, the plan and a question to the person are steps of the memo, not looks at the deck."""
    calls = [{"function": {"name": n, "arguments": json.dumps(v)}} for n, v in (
        ("web_search", {"query": "tea exports 2025"}), ("fetch_url", {"url": "https://example.com/tea"}),
        ("update_plan", {"plan": [{"step": "Write the memo", "status": "in_progress"}]}),
        ("ask_user", {"question": "Who is the memo for?"}))]
    assert _stopped(chat, *calls, _shell("cat sources/notes.txt")) == [False] * 5


def test_a_second_build_is_waited_for(chat):
    """The first deck is done and a second is building: each call that waits for it was counted, and the third refused."""
    chat.says.update(make_deck=GOING, office_job_status=GOING)
    wait = _office("office_job_status", job_id="afc85b05")
    assert _stopped(chat, _office("make_deck", request="a second deck, about coffee"), *[wait] * 4) == [False] * 5


# ---------- a revision someone asked for --------------------------------------------------------------------------------

def test_what_the_person_adds_while_it_works_is_done(chat):
    assert _stopped(chat, CHECK, READ, CHECK) == [False, False, True]
    chat.a.steer("Shorten the titles, then check it once more")
    assert chat.a._take_inbox()
    assert _stopped(chat, REVISE, CHECK) == [False, False]


def test_a_fix_meshpool_itself_asks_for_is_not_refused(chat, monkeypatch):
    """The finish check sends the reply back to repair the deck: the repair was refused as "do not revise it again"."""
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")       # conftest turns it off
    assert _stopped(chat, CHECK, READ) == [False, False]
    chat.g["office_gate"] = SimpleNamespace(step=lambda: "[meshpool] tea.pptx: slide 2 runs past its box. Fix it.",
                                            rounds=1, note="")
    again, _ = chat.a._office_finish_gate(chat.g, "The deck is ready.")
    assert again                                           # the reply went back to be repaired
    assert _stopped(chat, REVISE) == [False]


# ---------- looks counted by tool instead of by file --------------------------------------------------------------------

def test_each_file_gets_its_own_looks(chat, monkeypatch):
    """MH_OFFICE_LOOK_CAP counts view_output per request: the first look at a third file was "already ran 2 times"."""
    monkeypatch.setattr(chat.a, "_office_direct", lambda: True)
    outs = [chat.call(_office("view_output", path=p)) for p in ("tea.pptx", "memo.docx", "tracker.xlsx")]
    assert not [o for o in outs if "Not run" in o], outs


# ---------- what the stop is for stays ----------------------------------------------------------------------------------

@pytest.mark.parametrize("looks", [(CHECK, CHECK, CHECK), (READ, READ, READ), (CHECK, REVISE, READ)],
                         ids=["check", "read", "check-revise-read"])
def test_repeated_looks_at_the_same_finished_file_still_stop(chat, looks):
    assert _stopped(chat, *looks) == [False, False, True]


def test_the_same_file_by_its_full_path_still_stops(chat):
    assert _stopped(chat, CHECK, _office("read_document", path=f"{chat.a.root}/tea.pptx"), CHECK) == [False, False, True]


def test_other_work_in_between_does_not_hide_the_repeats(chat):
    assert _stopped(chat, CHECK, _shell("printf a > a.csv"), CHECK, _shell("printf b > b.csv"), CHECK) == \
        [False, False, False, False, True]


# ---------- which file is finished --------------------------------------------------------------------------------------

def test_the_finished_files_are_read_from_the_engines_own_report(chat):
    """The real report names the files by their full path; the model then names them as it likes."""
    from meshpool_harness.agent import after_build as AB, office_jobs as OJ
    made = [str(chat.a.root / n) for n in ("Tea market.pptx", "Tea model.xlsx")]
    for p in made:
        Path(p).write_bytes(b"x")
    OJ.JOBS["b3b3b3b3"] = {"engine": "slides", "done": True, "request": "a deck about tea", "out": chat.a.root,
                           "delivered": made, "result": {"ok": True, "steps": []}}
    try:
        text, failed = OJ.report("b3b3b3b3")
    finally:
        OJ.JOBS.pop("b3b3b3b3")
    assert not failed and sorted(AB.made(WRAP % text)) == made, text
    chat.says["make_deck"] = WRAP % text
    chat.call(_office("make_deck", request="the tea market"))
    look = _office("read_document", path="Tea market.pptx")
    assert _stopped(chat, look, look, look) == [False, False, True]


def test_each_finished_file_has_its_own_count(chat):
    chat.says["make_deck"] = DECK.replace("tea.pptx", "coffee.pptx")
    assert _stopped(chat, CHECK, READ, _office("make_deck", request="a second deck, about coffee")) == [False] * 3
    coffee = _office("check_deck", path="coffee.pptx")
    assert _stopped(chat, coffee, coffee, coffee, CHECK) == [False, False, True, True]


def test_edits_of_the_finished_file_are_parts_of_the_request(chat):
    """"Make a deck, put our logo on it, add speaker notes and a footer": three edits, each a different part."""
    edits = [_office("edit_office_file", path="tea.pptx", operations=[{"op": o}]) for o in ("logo", "notes", "footer")]
    slides = _office("add_slides", deck="tea.pptx", request="two slides on prices", slides=2)
    assert _stopped(chat, CHECK, *edits, slides) == [False] * 5


def test_a_draft_is_not_a_finished_file(chat):
    chat.says["office_job_status"] = WRAP % "Files:\n- tea.pptx\nDRAFT, NOT FINISHED: the engine stopped."
    assert _stopped(chat, CHECK, READ, _office("office_job_status", job_id="afc85b05"), REVISE, CHECK, READ) == [False] * 6


def test_any_reply_sent_back_opens_the_file_again(chat):
    """Not only the office check: the look at the pictures, the figures and the grader send a reply back too."""
    assert _stopped(chat, CHECK, READ, CHECK) == [False, False, True]
    chat.g["finals"] = 1                                   # the loop counts each final reply; a call after it is a repair
    assert _stopped(chat, REVISE, CHECK) == [False, False]


def test_a_look_after_the_file_changed_is_not_a_repeat(chat, monkeypatch):
    monkeypatch.setattr(chat.a, "_office_direct", lambda: True)
    memo = chat.a.root / "memo.docx"
    look = _office("view_output", path="memo.docx")
    memo.write_bytes(b"one")
    assert ["Not run" in chat.call(look) for _ in range(3)] == [False, False, True]
    memo.write_bytes(b"rebuilt, longer")
    assert ["Not run" in chat.call(look) for _ in range(2)] == [False, True]


def test_the_finished_file_is_checked_again_after_an_edit(chat):
    """"Not run: the file is built, checked and saved" was the answer to the check of a deck edited since its last one."""
    deck = chat.a.root / "tea.pptx"
    deck.write_bytes(b"deck")
    chat.call(_office("make_deck", request="a deck about tea"))
    assert _stopped(chat, CHECK, READ, READ) == [False, False, True]
    deck.write_bytes(b"deck with notes")                   # edit_office_file, or a script
    assert _stopped(chat, CHECK, READ, READ) == [False, False, True]


def test_the_engines_own_redo_opens_no_new_round(chat):
    deck = chat.a.root / "tea.pptx"
    deck.write_bytes(b"deck")
    chat.call(_office("make_deck", request="a deck about tea"))
    inner = chat.a._guarded_tool_inner

    def redraws(c, g, cut=False):
        if c["function"]["name"].endswith("revise_slides"):
            deck.write_bytes(deck.read_bytes() + b"+")
        return inner(c, g, cut)
    chat.a._guarded_tool_inner = redraws
    assert _stopped(chat, CHECK, REVISE, READ, REVISE) == [False, False, True, True]


# ---------- a part of the finished file ---------------------------------------------------------------------------------

@pytest.fixture
def model(chat):
    """The same chat with an Excel model built as well: the memo quotes its figures."""
    chat.says["make_spreadsheet"] = DECK.replace("tea.pptx", "model.xlsx")
    chat.call(_office("make_spreadsheet", request="a model"))
    return chat


@pytest.mark.parametrize("looks", [
    [_office("read_document", path="model.xlsx", sheet=s) for s in ("Revenue", "Costs", "Valuation", "Checks")],
    [_office("read_document", path="model.xlsx", range=r) for r in ("Revenue!A1:B9", "Costs!A1:B9", "Costs!A10:B19")],
    [_office("recalc_and_read", path="model.xlsx", cells=c) for c in (["Revenue!B4"], ["Costs!B4", "Costs!B5"], ["wacc"])],
    [_office("recalc_values", path="model.xlsx", refs=[r]) for r in ("Revenue!B4", "Costs!B4", "Valuation!B4")],
    [_office("read_document", path="tea.pptx", pages=p) for p in ("1", "2-3", "4")],
    [CHECK, READ, _office("view_output", path="tea.pptx")],                                 # never drawn yet
    [CHECK, CHECK, _office("read_document", path="model.xlsx", sheet="Revenue")],
], ids=["sheets", "ranges", "cells", "refs", "slides", "drawn-after-two-checks", "sheet-after-two-checks"])
def test_a_part_not_read_yet_is_not_a_repeat(model, looks):
    """"Build a model, then a memo that quotes revenue, costs and valuation": the third sheet was refused."""
    assert _stopped(model, *looks) == [False] * len(looks)


@pytest.mark.parametrize("looks", [
    [_office("read_document", path="model.xlsx", sheet=s) for s in ("Revenue", "revenue ", "Revenue")],
    [_office("read_document", path="model.xlsx", range="'Revenue'!$A$1:B9"),
     _office("read_document", path="model.xlsx", range="a1:b9", sheet="Revenue"),
     _office("read_document", path="model.xlsx", sheet="Revenue!A1:B9")],
    [_office("recalc_and_read", path="model.xlsx", cells=c) for c in (["Revenue!B4", "B5"], ["B5", "Revenue!B4"], "B5")],
    [_office("view_output", path="tea.pptx", **k) for k in ({}, {"pages": "1-8"}, {"pages": [2, 3]})],
    [_office("read_document", path="tea.pptx", sheet=s) for s in ("a", "b", "c")],          # a deck has no sheets
    [_office("measure_office_file", path="tea.pptx", pages=p) for p in ("1", "2", "3")],    # measured whole each time
    [_office("read_document", path="model.xlsx", language=lang) for lang in ("en", "ar", "fr")],
], ids=["sheet", "range", "cells", "pages", "no-sheets", "no-pages", "other-arguments"])
def test_the_same_part_again_still_stops(model, looks):
    assert _stopped(model, *looks) == [False, False, True]


def test_every_page_of_a_long_file_can_be_looked_at(chat, monkeypatch):
    """view_output draws 8 pages at a time: pages 17 to 20 of a report were refused as "already ran 2 times"."""
    monkeypatch.setattr(chat.a, "_office_direct", lambda: True)
    report = chat.a.root / "report.pdf"
    report.write_bytes(b"pdf")
    chat.says["make_document"] = DECK.replace("tea.pptx", "report.pdf")
    chat.call(_office("make_document", request="a report"))

    def refused(*pages):
        return ["Not run" in chat.call(_office("view_output", path="report.pdf", **({"pages": p} if p else {})))
                for p in pages]
    assert refused("", "9-16", "17-20") == [False] * 3
    assert refused("1-20", "9-16", "17-20") == [False] * 3         # each page once more ("1-20" draws 1 to 8)
    assert refused("1-20", "", "3", "9-16", "20") == [True] * 5
    assert refused("20-21") == [False]                             # page 21 is new
    report.write_bytes(b"pdf, rebuilt")
    assert refused("17-20", "", "17-20") == [False] * 3            # a look at one part does not use up another's
    assert refused("17-20") == [True]


def test_redrawn_slides_are_looked_at_again(chat):
    look = _office("view_output", path="tea.pptx")
    assert _stopped(chat, look, look, look) == [False, False, True]
    assert _stopped(chat, REVISE, look, look, look) == [False, False, False, True]
    assert _stopped(chat, REVISE, look, REVISE) == [False, False, True]            # and the redoes themselves end


@pytest.mark.parametrize("args", [{"pages": "9" * 5000}, {"pages": "1-999999999"}, {"pages": "all"}, {"pages": 3},
                                  {"pages": {"a": 1}}, {"sheet": 4, "cells": {"a": 1}}, {"cells": [None, 7]}, {"range": "!"}])
def test_odd_arguments_never_break_the_call(model, args):
    for tool, path in (("view_output", "tea.pptx"), ("read_document", "model.xlsx"), ("read_document", "te\0a.pptx")):
        look = _office(tool, path=path, **args)
        assert _stopped(model, look) == [False]
