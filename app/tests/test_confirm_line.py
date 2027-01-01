"""What is only unusual in a workbook stands in the line of checks under the answer, as a short count that opens to the sentences, and in no sentence of
the app's own in the answer (31 Dec 2026: in a blind comparison such a sentence was "a stray machine line I would have to delete before sending")."""
import json
import os
import time

import pytest

import audit_books as A
from engines.sheets import audit
from meshpool_harness import checks as CK
from meshpool_harness import filereply as FR
from meshpool_harness import office_finish as OF
from meshpool_harness.ui import agent_api


def _ask(where="Model!C3", level="question", said="33 is typed between formulas"):
    return {"rule": "typed", "kind": "typed over a formula", "level": level, "where": where, "said": said, "why": "the row has a formula", "should": "", "message": f"{where}, 'EBITDA': {said}.",
            "fix": None, "effect": None, "effect_why": "", "weight": 0.0}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    CK.begin("r1")
    yield "r1"
    CK.end("r1")


@pytest.mark.parametrize("lang, one, many, files", [
    ("en", "1 thing to confirm in plan.xlsx", "2 things to confirm in plan.xlsx", "3 things to confirm in 2 files"),
    ("ar", "نقطة للتأكيد في «plan.xlsx»", "نقاط للتأكيد في «plan.xlsx»: 2", "نقاط للتأكيد في أكثر من ملف: 3"),
    ("fr", "1 point à confirmer dans plan.xlsx", "2 points à confirmer dans plan.xlsx", "3 points à confirmer dans 2 fichiers")])
def test_the_count_in_three_languages(lang, one, many, files):
    a, b = _ask(), _ask("Model!D3")
    assert [FR.to_confirm(FR.questions(f, lang)[0]) for f in ([("plan.xlsx", [a])], [("plan.xlsx", [a, b])], [("plan.xlsx", [a, b]), ("b.xlsx", [a])], [("plan.xlsx", [_ask(level="fault")])])] == [one, many, files, ""]


def test_what_the_reply_names_is_not_in_the_line_and_a_cell_named_for_another_reason_is():
    said = "The model is in plan.xlsx. Is the 33 typed in Model!C3 meant? The row has a formula there. The total is in Model!D3."
    (g,), heard = FR.questions([("plan.xlsx", [_ask(), _ask("Model!D3")])], "en", said)
    assert g["n"] == 1 and "Model!D3" in g["lines"][0] and len(heard) == 2


def test_a_long_list_says_how_many_are_left_and_those_are_not_heard():
    many = [_ask(f"Model!C{r}") for r in range(3, 48)]
    (g,), heard = FR.questions([("plan.xlsx", many)])
    assert g["n"] == 45 and len(g["points"]) == len(heard) == 40 and g["lines"] == ["5 more are not listed here. Ask me to audit plan.xlsx to see them all."]


def test_two_files_of_one_name_are_told_apart():
    a, b = FR.questions([("north/plan.xlsx", [_ask()]), ("south/plan.xlsx", [_ask()])])[0]
    assert a["file"] == "north/plan.xlsx" and "south/plan.xlsx" in b["lines"][0]


def test_the_last_word_counts_and_nothing_is_called_good_over_an_open_question(run):
    g = FR.questions([("plan.xlsx", [_ask()])])[0]
    CK.unusual([])
    assert CK.confirm(run) == []
    CK.unusual(g)
    sm = CK.summary(run)
    assert CK.footer("", sm) == ("Checked", "") and CK.with_confirm("Checked", sm) == "Checked · 1 thing to confirm in plan.xlsx"      # nothing else was checked
    CK.passed("workbook_rules", "workbook rules", 9, "plan.xlsx")
    short, full = CK.footer("", CK.summary(run))
    assert short == "Checked" and "good" not in full and "C3" not in full
    CK.unusual([])
    assert "all good" in CK.footer("", CK.summary(run))[0]


def _event(monkeypatch, run, look=""):
    sm = CK.summary(run)
    return agent_api.Session._checks_line(*CK.footer(look, sm), sm, look, False)


def test_the_event_holds_the_sentences_and_is_kept(run, monkeypatch):
    CK.unusual(FR.questions([("plan.xlsx", [_ask()])], "ar")[0])
    ev = json.loads(json.dumps(_event(monkeypatch, run)))
    assert ev["text"] == "Checked · نقطة للتأكيد في «plan.xlsx»" and ev["head"] == "Checked" and ev["count"] == "نقطة للتأكيد في «plan.xlsx»"
    assert "Model!C3" in ev["confirm"][0]["lines"][0] and "checks_line" in agent_api._KEEP
    CK.unusual([])
    assert "confirm" not in _event(monkeypatch, run) and "head" not in _event(monkeypatch, run)


# ------------------------------------------------------------------------------------------------ a working file that is gone
def _failed_in(p):
    CK.fact("at", True, str(p))
    CK.rules_ran("workbook_rules", "workbook rules", {"X5": "fail"}, subject=p.name, names={"X5": "Rent!B4: evaluates to #REF!"})


def test_a_working_file_that_is_gone_is_told_of_nowhere(run, tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "points", lambda path, *a, **k: ([_ask(level="fault"), _ask("Model!D3")] if "scratch" in os.path.basename(path) else [], "", []))
    for n in ("scratch.xlsx", "model.xlsx"):
        A.small().save(tmp_path / n)
    _failed_in(tmp_path / "scratch.xlsx")
    g = OF.Gate(tmp_path, time.time() - 5, tmp_path / "s", request="Build a model in Excel", before=set())
    assert "scratch.xlsx" in g.step("The model is in model.xlsx.")
    (tmp_path / "scratch.xlsx").unlink()
    assert g.step("The model is in model.xlsx.") == "" and g.note == "" and g.asks == []
    sm = CK.summary(run)
    assert sm["failed"] == 0 and "scratch" not in json.dumps(sm), sm


def test_a_file_that_goes_after_the_check_is_told_of_nowhere_either(run, tmp_path):
    report = {"root": str(tmp_path), "files": [{"file": "scratch.xlsx", "tool": "", "fails": [], "tell": [_ask(level="fault"), _ask("Model!D3")], "unchecked": [], "error": ""}]}
    A.small().save(tmp_path / "scratch.xlsx")
    assert "Model!C3" in OF.answer_note(report) and OF.to_confirm(report)[0][0]["n"] == 1
    (tmp_path / "scratch.xlsx").unlink()
    assert OF.answer_note(report) == "" and OF.to_confirm(report)[0] == [] and CK.confirm(run) == []


def test_a_fault_in_a_file_that_is_there_or_delivered_from_elsewhere_stays(run, tmp_path):
    A.small().save(tmp_path / "model.xlsx")
    _failed_in(tmp_path / "model.xlsx")
    _failed_in(tmp_path / "build" / "plan.xlsx")                       # made in a folder of its own, and delivered under that name
    CK.failed("figures", "the figures", 3, "report.docx")              # nothing is known of where it lay
    CK.gone({"plan.xlsx"})
    assert CK.summary(run)["failed"] == 5


@pytest.mark.parametrize("reply, before", [("The model is in model.xlsx, the inputs in scratch.xlsx.", set()), ("The model is in model.xlsx.", {"scratch.xlsx"})], ids=["the answer names it", "the person's own"])
def test_a_file_that_is_no_working_file_is_put_back_and_told_of(reply, before, tmp_path, monkeypatch, run):
    monkeypatch.setattr(audit, "points", lambda path, *a, **k: ([_ask(level="fault")] if "scratch" in os.path.basename(path) else [], "", []))
    for n in ("scratch.xlsx", "model.xlsx"):
        A.small().save(tmp_path / n)
    g = OF.Gate(tmp_path, time.time() - 5, tmp_path / "s", request="Build a model in Excel", before=before)
    assert g.step(reply)
    (tmp_path / "scratch.xlsx").unlink()
    assert g.step(reply) == "" and (tmp_path / "scratch.xlsx").is_file() and "scratch.xlsx" in g.note


# ------------------------------------------------------------------------------------------------ the message to the model
def test_the_model_is_asked_to_settle_it_or_to_put_it_in_its_own_words():
    said = OF.tell_message({"files": [{"file": "plan.xlsx", "tool": "", "fails": [], "tell": [dict(_ask(), rule="logic:typed")], "unchecked": [], "error": ""}]}, "It is done.")
    assert "Settle each point yourself from the material" in said and "in your own words" in said and "never change it to make this note go away" in said and "Model!C3" in said
    assert not [w for w in ("Write ", "Repair", "would be") if w in said] and "source" not in said, said
    said = OF.tell_message({"files": [{"file": "plan.xlsx", "tool": "", "fails": [], "tell": [dict(_ask(), asks="source")], "unchecked": [], "error": ""}]}, "It is done.")
    assert "Where a figure has no source and the material gives one, write it in." in said


# ------------------------------------------------------------------------------------------------ the terminal, and where no line of checks is
class _Term:
    print_mode = False

    def __init__(self):
        self.out = []
        self.st = type("S", (), {"dim": staticmethod(lambda s: s)})()

    def p(self, s="", *a, **k):
        self.out.append(s)


def test_checks_in_the_terminal_shows_the_sentences_also_in_a_chat_opened_again(run, monkeypatch):
    from meshpool_harness.agent.tui_session import SharedCommands
    CK.unusual(FR.questions([("plan.xlsx", [_ask()])])[0])
    ev = _event(monkeypatch, run)
    t = SharedCommands.__new__(SharedCommands)
    t.term, t.s = _Term(), type("S", (), {"id": "r1", "t_turn": None, "events": [ev]})()
    t.cmd_checks("")
    assert "Model!C3" in t.term.out[0] and "1 thing to confirm" in t.term.out[0], t.term.out


def test_an_editor_over_acp_gets_the_count_and_the_sentences(run, monkeypatch):
    from meshpool_harness.agent import acp_server
    srv = next(c for c in vars(acp_server).values() if isinstance(c, type) and "_recorded" in vars(c))
    s, got = srv.__new__(srv), []
    s.on_event = lambda sid, ev: got.append(ev)
    CK.end(run)
    s._recorded("e1", lambda: CK.unusual(FR.questions([("plan.xlsx", [_ask()])])[0]))
    assert got[0]["type"] == "status" and got[0]["text"].startswith("Checked · 1 thing to confirm in plan.xlsx\n") and "Model!C3" in got[0]["text"]
    s._recorded("e1", lambda: None)
    assert len(got) == 1
