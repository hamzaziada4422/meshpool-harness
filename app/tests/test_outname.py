"""File names a user sees (meshpool_harness/outname.py): descriptive, in the folder's style, never a clash."""
import os

import pytest

from meshpool_harness import outname as ON


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


@pytest.mark.parametrize("n", ["model.xlsx", "deck.pptx", "output.docx", "Book1.xlsx", "model (2).xlsx", "final_v3.pptx",
                               "Presentation1.pptx", "dcf.xlsx", "report.docx", "my_model_final.xlsx", ""])
def test_generic_names_are_recognised(n):
    assert ON.is_generic(n)


@pytest.mark.parametrize("n", ["Edita DCF valuation.xlsx", "Water cycle explainer.pptx", "Q3 board deck.pptx", "Cafe budget.xlsx"])
def test_real_names_are_kept(n):
    assert not ON.is_generic(n)


def test_a_generic_name_becomes_the_subject_and_the_kind(tmp_path):
    p, note = ON.choose(tmp_path, "model.xlsx", ".xlsx", "Build a DCF for Edita Food Industries", hint="DCF valuation")
    assert p.name == "Edita Food Industries DCF valuation.xlsx" and "Saved as" in note
    p, _ = ON.choose(tmp_path, "deck.pptx", ".pptx", "Make a PowerPoint about the water cycle")
    assert p.name == "Water cycle deck.pptx" or "ater cycle" in p.name
    assert not ON.is_generic(p.name)


def test_a_taken_name_gets_the_next_version_not_an_overwrite(tmp_path):
    (tmp_path / "Edita DCF valuation.xlsx").write_text("x")
    p, note = ON.choose(tmp_path, "Edita DCF valuation.xlsx", ".xlsx")
    assert p.name == "Edita DCF valuation v2.xlsx" and "taken" in note
    p.write_text("x")
    assert ON.choose(tmp_path, "Edita DCF valuation.xlsx", ".xlsx")[0].name == "Edita DCF valuation v3.xlsx"


def test_the_folders_own_style_is_followed(tmp_path):
    for n in ("2026-11-02_board_pack.pptx", "2026-11-09_budget.xlsx", "2026-11-20_plan_v2.docx"):
        (tmp_path / n).write_text("x")
    p, _ = ON.choose(tmp_path, "model.xlsx", ".xlsx", "Cafe budget")
    assert p.name.startswith(__import__("time").strftime("%Y-%m-%d") + "_") and "_" in p.name and " " not in p.name


def test_a_file_in_another_folder_or_one_that_is_gone_takes_no_name(tmp_path, monkeypatch):
    """The first letter in a new folder was called "v5", then "v7" (UXFILES 1): names were counted over every folder
    and over deleted files."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(S, "_WROTE", {})
    for n in ("one", "two", "three"):
        d = tmp_path / n
        d.mkdir()
        monkeypatch.setattr(S, "_project", lambda d=d: d)
        S._CALL.asked = f"write a letter to my landlord, {n}"
        try:
            p = S._dest("Letter to landlord.docx", "document.docx", ".docx")
            assert p == d / "Letter to landlord.docx"
            p.write_text("x")
            p.unlink()                                               # deleted or undone: its name is free again
            S._CALL.asked += " again"
            assert S._dest("Letter to landlord.docx", "document.docx", ".docx") == p
        finally:
            S._CALL.asked = None


def test_a_file_is_not_named_like_its_own_folder(tmp_path):
    d = tmp_path / "Cafe budget"
    d.mkdir()
    assert ON.choose(d, "Cafe budget.xlsx", ".xlsx")[0].stem != "Cafe budget"


def test_the_status_line_never_says_model_xlsx():
    assert ON.friendly("model.xlsx") == "the Excel workbook" and ON.friendly("deck.pptx") == "the presentation"
    assert ON.friendly("Edita DCF valuation.xlsx") == "Edita DCF valuation.xlsx"


def test_the_office_server_names_a_generic_request_after_the_subject(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    S._CALL.asked = "Make an Excel budget for a small cafe"
    try:
        p = S._dest("model.xlsx", "spread.xlsx", ".xlsx", subject="small cafe budget")
        assert not ON.is_generic(p.name) and "afe" in p.name
        S._CALL.asked = "save it as model.xlsx"            # the user's own name is theirs, exactly
        assert S._dest("model.xlsx", "spread.xlsx", ".xlsx").name == "model.xlsx"
    finally:
        S._CALL.asked = None


@pytest.mark.parametrize("tool,args", [("make_spreadsheet", '{"filename": "model.xlsx"}'), ("make_deck", '{"filename": "deck.pptx"}'),
                                       ("office_task", "Use the office tool build a DCF on model.xlsx")])
def test_no_generic_file_name_reaches_the_status_line(tool, args):
    from meshpool_harness.agent import core
    r = core.plain_step(tool, args)
    for line in (r["base"], r["run"], r["done"]):
        assert "model.xlsx" not in line and "deck.pptx" not in line, line


def test_a_file_a_script_wrote_under_a_generic_name_is_renamed_and_the_agent_told(tmp_path):
    import time

    from meshpool_harness.agent import core

    class A:
        root = tmp_path
        _asked_text = "Make an Excel budget for a small cafe"
    (tmp_path / "model.xlsx").write_bytes(b"old")                  # there before the command: not ours to rename
    pre = core._generic_office_before(A, "bash", '{"command": "python build.py  # saves model.xlsx and deck.pptx"}')
    assert core._generic_office_before(A, "read_file", "x.xlsx") is None and pre == {str(tmp_path / "model.xlsx")}
    t0 = time.time()
    (tmp_path / "deck.pptx").write_bytes(b"new")
    (tmp_path / "model.xlsx").write_bytes(b"changed")
    note = core._rename_generic_outputs(A, t0, pre)
    assert "deck.pptx is now" in note and "model.xlsx" not in note
    assert (tmp_path / "model.xlsx").read_bytes() == b"changed" and not (tmp_path / "deck.pptx").exists()
    assert [p.name for p in tmp_path.glob("*.pptx")] and not ON.is_generic(next(tmp_path.glob("*.pptx")).name)
    A._asked_text = "save it as report.docx"                       # the user's own name stays
    (tmp_path / "report.docx").write_bytes(b"x")
    (tmp_path / "model.xlsx").unlink()
    assert core._rename_generic_outputs(A, 0, set()) == "" and (tmp_path / "report.docx").exists()


def test_a_delivered_deck_is_named_from_the_users_words_not_the_agents_brief(tmp_path):
    """0.0.36 gate: "An investment committee deck answering one.pptx" came from the brief the agent wrote."""
    from meshpool_harness.agent import office_jobs as OJ
    brief = ("An investment committee deck answering one question: should we own Autodesk (ADSK)? Our verdict: do "
             "not buy at today's price.")
    j = {"scope": "s-name", "request": brief, "asked": "Deck on Autodesk for our investment committee: should we own the stock?"}
    got = OJ._described(j, tmp_path / "deck.pptx", tmp_path)
    assert "Autodesk" in got.name and "answering" not in got.name, got.name
    j2 = {"scope": "s-name2", "request": brief, "asked": ""}
    assert "answering" not in OJ._described(j2, tmp_path / "deck.pptx", tmp_path).name
