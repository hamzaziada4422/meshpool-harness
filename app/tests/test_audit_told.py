"""What the check at the end of a turn does with a finding on a workbook: a fault goes back once with its repair, a fault that is left and every
question stand before the person, in their language, whatever the model does with the note (30 Dec 2026: a typed-over formula and a flipped sign were
only written to qa.json, and an edit of the person's own file wasn't checked for its logic at all). A fault stands in the answer, with its effect; a
question the answer leaves out stands in the line of checks under it, and never in the answer (31 Dec 2026).

The findings here are planted ones, in the shape audit.points returns; the last part runs the real checks."""
import json
import os
import re
import time

import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import audit
from meshpool_harness import office_finish as OF
from turn_step import step

BUILD = "Build me a three year model of the company in Excel"
EFFECT = [{"cell": "Summary!B1", "label": "Net 2027", "now": 21.0, "fixed": 23.475}]


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _finding(where="Model!D2", level="fault", rule="odd_one", weight=0.118, effect=EFFECT, fix=True, said="it grows B2, the row grows the year before"):
    return {"rule": rule, "kind": "wrong period", "level": level, "where": where, "said": said, "why": "the other years of the row take the year before", "should": "Take C2",
            "message": f"{where}, 'Revenue' (2027): {said}. The other years of the row take the year before. Take C2.", "fix": {"cell": where, "formula": "=C2*(1+Inputs!$B$2)"} if fix else None,
            "effect": effect, "effect_why": "" if effect else "the result can't be worked out here", "weight": weight if effect else 0.0}


class Note(str):
    """What the app adds to the answer; .line is what the line of checks under it opens to, the questions the answer left out."""
    line = ""


def _note(g) -> Note:
    from meshpool_harness.filereply import spelled
    note = Note(g.note)
    note.line = "\n".join(spelled(g.asks))
    return note


def _turn(tmp_path, monkeypatch, rounds, request=BUILD, reply="The model is in model.xlsx.", steps=6):
    """One turn: `rounds` holds what the checks find each time they look (the last one from then on). Returns (messages sent back, what is added to the answer)."""
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    since = time.time() - 2
    A.small().save(work / "model.xlsx")
    seen = []

    def check(path, *a, **k):
        seen.append(1)
        return [dict(f) for f in rounds[min(len(seen), len(rounds)) - 1]], "", []
    monkeypatch.setattr(audit, "points", check)
    g = OF.Gate(work, since, tmp_path / "session", request=request)
    sent = []
    for _ in range(steps):
        msg = g.step(reply)
        if not msg:
            break
        sent.append(msg)
        if len(sent) < len(rounds):                        # the repair that the next look finds; a file nobody touched is not looked at again
            wb = A.small()
            wb.properties.title = f"repair {len(sent)}"
            wb.save(work / "model.xlsx")
    else:
        raise AssertionError(f"the turn never ended: {len(sent)} messages")
    return sent, _note(g)


def _names(text, where) -> bool:
    return re.search(rf"(?<![A-Z]){where.rpartition('!')[2]}(?!\d)", text) is not None


# ------------------------------------------------------------------------------------------------ faults
def test_a_fault_goes_back_once_with_its_repair_and_its_effect(tmp_path, monkeypatch):
    sent, note = _turn(tmp_path, monkeypatch, [[_finding()], []])
    assert len(sent) == 1 and "Model!D2" in sent[0] and "=C2*(1+Inputs!$B$2)" in sent[0], sent
    assert "Net 2027" in sent[0] and "23.475" in sent[0].replace("23.48", "23.475").replace("23.5", "23.475"), sent[0]
    assert note == ""


def test_a_fault_that_is_left_is_in_the_answer_with_its_cell_and_its_effect(tmp_path, monkeypatch):
    sent, note = _turn(tmp_path, monkeypatch, [[_finding()]])
    assert len(sent) == 1, sent
    assert _names(note, "Model!D2") and "model.xlsx" in note and "Net 2027" in note and re.search(r"\b21\b", note), note


def test_what_the_figures_of_an_effect_do_not_show_is_said_with_them(tmp_path, monkeypatch):
    found = {**_finding(), "effect_why": "Covenant (Summary!B3) says Breach today and Pass with the repair"}
    sent, note = _turn(tmp_path, monkeypatch, [[found]])
    assert "Breach today" in sent[0] and "instead of 21. Covenant" in note, note


def test_a_fault_that_is_left_is_not_said_again_when_the_reply_says_it(tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding()]], reply="The model is in model.xlsx. Model!D2 still grows from 2025; with the right year Net 2027 is 23.475 and not 21.")
    assert not _names(note, "Model!D2"), note


# ------------------------------------------------------------------------------------------------ questions
@pytest.mark.parametrize("lang, request_", [("en", BUILD), ("ar", "ابن لي نموذجا ماليا لثلاث سنوات في إكسل"), ("fr", "Construis-moi un modèle financier sur trois ans dans Excel")])
@pytest.mark.parametrize("reply", ["The model is in model.xlsx.", ""], ids=["the note is ignored", "the turn stops early"])
def test_a_question_always_reaches_the_person_in_their_language_and_not_in_the_answer(lang, request_, reply, tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed")]], request=request_, reply=reply)
    assert note == "", note
    note = note.line
    assert _names(note, "Model!C3") and "Net 2027" not in note and "23" not in note, note      # nothing proves another figure (ruling of 31 Dec 2026)
    english = re.findall(r"\b(?:the|is|was|with|other|year|before|typed|row)\b", note)
    if lang == "en":
        assert english
    else:
        assert not english, note
        assert re.search("[\u0600-\u06ff]" if lang == "ar" else r"(?i)\b(?:le|la|les|dans|une?|est)\b", note), note


def test_a_question_is_never_told_as_a_mistake_to_mend(tmp_path, monkeypatch):
    sent, _ = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed")]])
    assert not [m for m in sent if "are not right yet" in m], sent


def test_a_question_the_reply_has_asked_already_is_not_asked_twice(tmp_path, monkeypatch):
    sent, note = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed")]],
                       reply="The model is in model.xlsx. One question: 33 is typed over the formula in Model!C3. With the formula Net 2027 is 23.475 instead of 21. Is that meant?")
    assert sent == [] and note == note.line == ""


def test_an_effect_that_is_not_known_is_said_as_not_known(tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed", effect=None)]])
    assert note == "" and _names(note.line, "Model!C3") and "23" not in note.line and "None" not in note.line, note.line


CELLS = {"Model!B9": 0.01, "Model!C9": 0.40, "Model!D9": 0.02, "Model!E9": 0.30, "Model!F9": 0.20}


def test_every_question_is_in_the_line_the_costliest_first(tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding(c, "question", "typed", weight=w, said=f"a number of its own in {c[-2:]}") for c, w in CELLS.items()]])
    assert note == "" and [x[2:10] for x in note.line.splitlines()[1:]] == sorted(CELLS, key=CELLS.get, reverse=True), note.line


def test_three_are_told_in_full_the_costliest_first_and_the_rest_are_counted(tmp_path, monkeypatch):
    cells = CELLS
    found = [_finding(c, weight=w, said=f"a number of its own in {c[-2:]}") for c, w in cells.items()]
    _, note = _turn(tmp_path, monkeypatch, [found])
    assert [c for c in cells if _names(note, c)] == ["Model!C9", "Model!E9", "Model!F9"], note
    assert note.index("C9") < note.index("E9") < note.index("F9")
    assert re.search(r"\b2\b|\btwo\b", note), note


def test_a_fault_and_a_question_in_one_file(tmp_path, monkeypatch):
    q = _finding("Model!C3", "question", "typed")
    sent, note = _turn(tmp_path, monkeypatch, [[_finding(), q], [q]])
    assert "Model!D2" in sent[0] and len(sent) == 1
    assert note == "" and _names(note.line, "Model!C3") and not _names(note.line, "Model!D2"), note.line


# ------------------------------------------------------------------------------------------------ right files, and the log
def test_a_right_file_gets_no_word_and_no_extra_round(tmp_path, monkeypatch):
    assert _turn(tmp_path, monkeypatch, [[]]) == ([], "")


def _entries(o):
    if isinstance(o, dict):
        if str(o.get("rule", "")).startswith("logic:"):
            yield o
        o = list(o.values())
    if isinstance(o, list):
        for x in o:
            yield from _entries(x)


def test_the_log_holds_level_and_effect(tmp_path, monkeypatch):
    _turn(tmp_path, monkeypatch, [[_finding(), _finding("Model!C3", "question", "typed")]])
    kept = list(_entries(json.loads((tmp_path / "session" / "qa.json").read_text(encoding="utf-8"))))
    assert {x.get("level") for x in kept} == {"fault", "question"} and all(x.get("effect") == EFFECT for x in kept), kept


# ------------------------------------------------------------------------------------------------ with the real checks
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _real(root, wb, request, was=None, reply="Done, it is in model.xlsx."):
    """A turn that left the workbook `wb`; `was` is the person's own file as it stood before the turn."""
    root.mkdir(exist_ok=True)
    p, since, old = root / "model.xlsx", time.time() - 2, None
    if was is not None:
        was.save(p)
        old = p.read_bytes()
    wb.save(p)
    g = OF.Gate(root, since, request=request, before={"model.xlsx"} if was is not None else set(), was=lambda q: old)
    sent = []
    while len(sent) < 6 and (msg := g.step(reply)):
        sent.append(msg)
    return sent, _note(g)


@needs_office
@pytest.mark.parametrize("name", A.SLIPS)
def test_no_slip_ends_in_the_log_only(name, tmp_path):
    sent, note = _real(tmp_path / "w", A.plant(A.small(), A.SLIPS[name]), BUILD)
    cell = A.SLIPS[name][1]
    assert any(_names(m, cell) for m in [*sent, note, note.line]), (sent, note)


@needs_office
def test_an_edit_that_adds_a_slip_is_sent_back(tmp_path):
    wb = A.plant(A.small(), A.SLIPS["total skips a line"], ("Inputs", "B2", 0.12))
    sent, _ = _real(tmp_path / "w", wb, "Set growth to 12% in model.xlsx", was=A.small())
    assert len(sent) >= 1 and "Model!D5" in sent[0], sent


@needs_office
def test_a_slip_that_was_there_before_the_edit_is_told_and_left_alone(tmp_path):
    slip = A.SLIPS["total skips a line"]
    sent, note = _real(tmp_path / "w", A.plant(A.small(), slip, ("Inputs", "B2", 0.12)), "Set growth to 12% in model.xlsx", was=A.plant(A.small(), slip))
    assert not [m for m in sent if "are not right yet" in m], sent
    assert _names(note, "Model!D5"), note


@needs_office
@pytest.mark.parametrize("name", ["small", "lender_case", "plan_clinic", "tracker"])
def test_an_edit_of_a_right_file_gets_no_word(name, tmp_path):
    make = A.SOUND[name]
    wb = make()
    wb.worksheets[0]["H1"] = "Checked by the finance team"
    sent, note = _real(tmp_path / "w", wb, "Add 'Checked by the finance team' in H1", was=make())
    assert (sent, note, note.line) == ([], "", "")


# ------------------------------------------------------------------------------------------------ the same ways to stay silent, with other inputs
LINK = ("Model", "C4", "='[Old plan.xlsx]Costs'!$C$4")
TYPED_RESULT = ("Summary", "B1", 23.475)
FRENCH, ARABIC = "Construis-moi un modèle financier sur trois ans dans Excel", "ابن لي نموذجا ماليا لثلاث سنوات في إكسل"


def _loop(says=True, on=True):
    wb = A.loop_on_purpose()
    if not says:
        wb["Inputs"]["A4"] = None
    wb.calculation.iterate = on
    return wb


@needs_office
@pytest.mark.parametrize("request_", [BUILD, FRENCH, ARABIC], ids=["en", "fr", "ar"])
@pytest.mark.parametrize("make, cell", [(lambda: A.plant(A.small(), LINK), "Model!C4"), (lambda: A.plant(A.small(), TYPED_RESULT), "Summary!B1"), (lambda: _loop(says=False), "Cash!B4")],
                         ids=["link to another file", "typed result", "circle nobody explains"])
def test_what_only_the_workbook_rules_see_is_asked(make, cell, request_, tmp_path):
    sent, note = _real(tmp_path / "w", make(), request_)
    note = note + note.line                              # a link is a question or a fault by where it leads
    assert _names(note, cell), note
    assert len(re.findall(rf"{cell}(?!\d)", note)) == 1, note
    assert not [m for m in sent if "are not right yet" in m and "refers back" in m], sent


@needs_office
def test_an_edit_that_types_over_a_formula_or_closes_a_circle_is_not_kept_quiet(tmp_path):
    _, note = _real(tmp_path / "a", A.plant(A.small(), A.SLIPS["typed over a formula"]), "Tidy model.xlsx", was=A.small())
    assert _names(note, "Model!C3"), note
    sent, note = _real(tmp_path / "b", A.plant(A.small(), ("Model", "B2", "=B7+50")), "Tidy model.xlsx", was=A.small())
    assert "Circular reference" in sent[0] and "are not right yet" in sent[0] and "refers back to itself" in note, (sent, note)


@needs_office
@pytest.mark.parametrize("slip", [A.SLIPS["typed over a formula"], LINK, TYPED_RESULT], ids=["typed over", "link", "typed result"])
def test_a_question_older_than_the_edit_is_asked_and_the_cell_left_alone(slip, tmp_path):
    sent, note = _real(tmp_path / "w", A.plant(A.small(), slip, ("Inputs", "B2", 0.12)), "Set growth to 12% in model.xlsx", was=A.plant(A.small(), slip))
    assert _names(note + note.line, f"{slip[0]}!{slip[1]}"), (note, note.line)
    assert len(sent) == 1 and "Leave it as it is in the file" in sent[0], sent


@needs_office
def test_a_figure_the_person_asked_for_goes_in_and_what_it_replaces_is_said_without_a_round(tmp_path):
    sent, note = _real(tmp_path / "w", A.plant(A.small(), A.SLIPS["typed over a formula"]), "Set EBITDA 2026 to 33 in model.xlsx", was=A.small())
    assert sent == [] and _names(note, "Model!C3") and "Is that meant?" not in note, (sent, note)


@needs_office
@pytest.mark.parametrize("name", list(A.SOUND))
def test_a_right_workbook_gets_no_word_new_or_edited(name, tmp_path):
    before = A.SOUND[name]()
    after = A.SOUND[name]()
    after.worksheets[0]["H1"] = "Checked by the finance team"
    _, note = _real(tmp_path / "edit", after, "Add 'Checked by the finance team' in H1", was=before)
    assert note == note.line == ""
    sent, note = _real(tmp_path / "new", A.SOUND[name](), BUILD)
    assert "!" not in note + note.line and not [m for m in sent if "refers back" in m or "is unusual" in m], (sent, note)


def test_a_file_nobody_can_compare_is_told_and_not_mended(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "points", lambda *a, **k: ([_finding()], "", []))
    A.small().save(tmp_path / "model.xlsx")
    g = OF.Gate(tmp_path, time.time() - 5, tmp_path / "s", request="Tidy it", before={"model.xlsx"}, was=lambda q: None)
    msg = g.step("Done.")
    assert "are not right yet" not in msg and "Model!D2" in msg
    assert g.step("Done.") == "" and _names(g.note, "Model!D2") and "before this change" not in g.note, g.note


def test_a_question_is_asked_once_in_a_chat_and_a_fault_until_it_is_right(tmp_path, monkeypatch):
    found = [_finding("Model!C3", "question", "typed"), _finding()]
    first, second = (_turn(tmp_path, monkeypatch, [found])[1] for _ in range(2))
    assert _names(first.line, "Model!C3") and _names(first, "Model!D2") and not _names(first, "Model!C3"), first
    assert second.line == "" and _names(second, "Model!D2"), second


@pytest.mark.parametrize("mended", [False, True])
def test_a_turn_that_ends_in_the_middle_of_a_repair_says_what_is_still_wrong_then(mended, tmp_path, monkeypatch):
    A.small().save(tmp_path / "model.xlsx")
    left = [_finding()]
    monkeypatch.setattr(audit, "points", lambda *a, **k: ([dict(f) for f in left], "", []))
    g = OF.Gate(tmp_path, time.time() - 5, tmp_path / "s", request=BUILD, before=set())
    assert "are not right yet" in g.step("The model is in model.xlsx.")
    if mended:
        left.clear()
        A.plant(A.small(), ("Inputs", "D1", "mended")).save(tmp_path / "model.xlsx")
    assert bool(_names(g.note, "Model!D2")) is not mended, g.note
    assert json.loads((tmp_path / "s" / "qa.json").read_text(encoding="utf-8"))["office_gate"]["rounds"] == 1


@pytest.mark.parametrize("final, there", [("The model is in model.xlsx.", True), ("The model is in model.xlsx. Is the 33 typed in Model!C3 meant? The row has a formula there.", False)])
def test_an_outside_harness_gives_the_same_note_and_not_twice(final, there, tmp_path, monkeypatch):
    A.small().save(tmp_path / "model.xlsx")
    monkeypatch.setattr(audit, "points", lambda *a, **k: ([_finding("Model!C3", "question", "typed")], "", []))
    since = time.time() - 5
    from meshpool_harness import checks as CK
    CK.begin("t1")
    try:
        note = OF.run(tmp_path, since, lambda m: None, tmp_path / "s", request=BUILD, before=set())
        assert note == "" and "Unusual in model.xlsx" in str(CK.confirm("t1"))
        out = OF.closing(final, [], tmp_path, since, BUILD, note)
        assert out == final and ("Unusual in model.xlsx" in str(CK.confirm("t1"))) is there
    finally:
        CK.end("t1")


@pytest.mark.parametrize("reply, told", [
    ("The answer is in Model!C3: 33.", False), ("EBITDA 2026 stands in C3.", False), ("Inputs!C3 is typed by hand.", False), ("The model has 21 lines and 23 notes.", False),
    ("The 33 in Model!C3 is typed over the formula.", True), ("In **`Model!$C$3`** a number is typed. Is that meant?", True), ("I typed 33 in Model!B3:D3, is that right?", True),
    ("Net 2027 would be 23.475 instead of 21.", True), ("Le résultat Net 2027 serait de 23,475 au lieu de 21.", True), ("الخلية Model!C3 فيها رقم مكتوب، هل هذا مقصود؟", True)])
def test_a_cell_named_for_another_reason_is_not_the_question_asked(reply, told):
    from meshpool_harness import filereply
    assert filereply.told(_finding("Model!C3", "question", "typed"), reply) is told


@pytest.mark.parametrize("said, lang", [
    (FRENCH, "fr"), ("Ajoute une colonne au classeur", "fr"), ("corrige la marge dans model.xlsx pour 2027", "fr"), (ARABIC, "ar"), (BUILD, "en"), ("Build a DCF for Les Mills in Excel", "en"),
    ("Haz un modelo de ventas para los tres años", "en"), ("Crea il modello con le vendite per anno", "en"), ("Erstelle ein Modell für die nächsten drei Jahre", "en"),
    ("Faça um modelo de vendas para três anos ou mais", "en"), ("", "en")])
def test_the_language_of_the_answer_is_the_persons(said, lang):
    from meshpool_harness import filereply
    assert filereply.language(said) == lang


def test_every_kind_has_its_words_in_three_languages():
    from meshpool_harness import filereply
    for kind, words in filereply._SAY.items():
        assert len(words) == 3 and all("{f}" in w and "—" not in w for w in words), kind
    assert all(len(w) == 3 for _, w in filereply._ODD) and all(len(w) == 3 for w in filereply._POINT_SAY.values())


def test_every_rule_of_the_audit_says_its_own_point_in_arabic_and_french():
    """No finding ends as "this cell does not fit the rest of the file", and a turned limit isn't told as a check that can't fail."""
    from engines.sheets.logic import KINDS
    from meshpool_harness import filereply
    said = {rule: filereply.odd({"rule": f"logic:{rule}", "kind": kind, "said": "English words"}, 2) for rule, kind in KINDS.items()}
    vague = filereply.odd({"rule": "", "kind": "", "said": ""}, 2)
    assert [r for r, w in said.items() if w == vague] == []
    for rule, word in (("verdict_turned", "sens"), ("roll_open", "ouverture"), ("roll_sign", "signe"), ("roll_misses", "oublie"), ("sum_period", "périodes"), ("stock_sum", "à tort"),
                       ("average_basis", "moyen"), ("date_swapped", "jour"), ("label_says", "libellé"), ("hidden_sum", "masquée")):
        assert word in said[rule], (rule, said[rule])


@pytest.mark.parametrize("lang, words", [("en", "it may be meant: Plan!B9: `=SUM(B4:B8)` takes in the hidden row 5, 900 of the total comes from there."), ("fr", "masquée, 900 du total viennent de là."), ("ar", "900")])
def test_a_hidden_row_is_asked_about_with_its_amount(lang, words):
    from meshpool_harness import filereply
    x = {"rule": "logic:hidden_sum", "kind": "hidden row or column in a sum", "level": "question", "where": "Plan!B9", "said": "=SUM(B4:B8) takes in the hidden row 5", "effect": None,
         "effect_why": "900 of the total comes from there", "amount": 900, "message": "Plan!B9: x."}
    text = filereply.point(x, "plan.xlsx", lang)
    assert words in text and "known" not in text and text.count("900") == 1, text


# ------------------------------------------------------------------------------------------------ a model that answers the note with nothing
def _played(tmp_path, monkeypatch, found, after, request="Change growth to 12% in model.xlsx"):
    """A whole turn of the agent: the model changes the workbook, answers, and from the check's note on gives the replies of `after`."""
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setattr(audit, "points", lambda path, *a, **k: ([dict(f) for f in found], "", []))
    work = tmp_path / "work"
    work.mkdir()
    events = []
    a = core.Agent(str(work), mode="auto", profile="work", emit=events.append)
    replies, asked = ["Growth is 12% now in model.xlsx.", *after], []

    def post(base, key, body, stream):
        if not asked:
            with step(a):
                A.small().save(work / "model.xlsx")
        asked.append(body["messages"][-1])
        text = replies.pop(0) if replies else ""
        return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    return a.send(request), events, asked


def test_a_model_that_answers_the_note_with_nothing_does_not_hide_the_fault(tmp_path, monkeypatch):
    out, events, asked = _played(tmp_path, monkeypatch, [_finding()], ["", "", "", ""])
    assert out.startswith("Growth is 12% now in model.xlsx.") and "Model!D2" in out and "Net 2027" in out, out
    assert not [e for e in events if e["type"] == "error"], events[-3:]
    assert [e for e in events if e["type"] == "reply_trim"][-1]["text"] == out
    assert len(asked) <= 6


def test_a_question_reaches_the_person_past_an_empty_reply(tmp_path, monkeypatch):
    from meshpool_harness import checks as CK
    CK.begin("t1")
    try:
        out, events, _ = _played(tmp_path, monkeypatch, [_finding("Model!C3", "question", "typed", said="33 is typed between formulas")], [])
    finally:
        CK.end("t1")
    assert out == "Growth is 12% now in model.xlsx." and not [e for e in events if e["type"] == "error"], out
    (ask,) = CK.confirm("t1")
    assert "Model!C3" in ask["lines"][0] and "it may be meant" in ask["lines"][0], ask


def test_an_empty_reply_with_nothing_to_tell_is_still_an_error(tmp_path, monkeypatch):
    from meshpool_harness.agent.core import Agent
    a = Agent.__new__(Agent)
    assert a._draft_stands({}) == "" and a._draft_stands({"drafts": [("Done.", set())]}) == ""


# ------------------------------------------------------------------------------------------------ names with the year in them
def _ratios(odd=False, years=range(2023, 2029)):
    """A tab of ratios whose formulas read names such as h_sales_2025, as a finance engine writes them; `odd`: 2027 takes the profit of 2026."""
    from openpyxl.workbook.defined_name import DefinedName
    ys = list(years)
    wb = A.book(Lines=[["EUR m", *ys], ["Sales", *[100 + 7 * k for k in range(len(ys))]], ["Profit", *[12 + k for k in range(len(ys))]], ["Tax rate", .25]],
                Ratios=[["Ratio", *ys], ["Net margin"], ["Growth", "n/a"]])
    wb.defined_names["tax_rate"] = DefinedName("tax_rate", attr_text="Lines!$B$4")
    for k, y in enumerate(ys, 2):
        for r, n in ((2, "sales"), (3, "profit")):
            wb.defined_names[f"h_{n}_{y}"] = DefinedName(f"h_{n}_{y}", attr_text=f"Lines!${A.L(k)}${r}")
        wb["Ratios"][f"{A.L(k)}2"] = f"=h_profit_{y - (odd and y == 2027)}*(1-tax_rate)/h_sales_{y}"
        if k > 2:
            wb["Ratios"][f"{A.L(k)}3"] = f"=h_sales_{y}/h_sales_{y - 1}-1"
    return wb


def _x8(tmp_path, wb) -> list:
    from engines.forge.validate_xlsx import validate
    p = tmp_path / "ratios.xlsx"
    wb.save(p)
    return [f["cells"] for f in validate(str(p))["failures"] if f["rule"] == "X8"]


def test_formulas_with_a_name_for_each_year_are_one_formula(tmp_path):
    assert _x8(tmp_path, _ratios()) == []


def test_a_name_of_the_wrong_year_is_still_unlike_its_row(tmp_path):
    assert _x8(tmp_path, _ratios(odd=True)) == [["F2"]]


# ------------------------------------------------------------------------------------------------ a turn that only looks
@pytest.fixture
def turn(tmp_path, monkeypatch):
    """turn(reply) after excel_audit read model.xlsx, which holds two slips: (what is added to the answer, the line under it)."""
    from engines.office_kits.tools import excel_audit
    from meshpool_harness import checks as CK
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    work = tmp_path / "work"
    work.mkdir()
    A.plant(A.small(), LEFT, A.SLIPS["total skips a line"]).save(work / "model.xlsx")
    os.utime(work / "model.xlsx", (time.time() - 900,) * 2)

    def play(reply, look="", request="What is wrong with model.xlsx?", audit=True):
        CK.begin("t1")
        try:
            since = time.time() - 2
            if audit:
                excel_audit(str(work / "model.xlsx"))
            g = OF.Gate(work, since, tmp_path / "s", request=request)
            assert g.step(reply) == ""
            return g.note, CK.footer(look, CK.summary("t1"), reply=reply + g.note)
        finally:
            CK.end("t1")
    return play


LEFT = A.SLIPS["growth from the wrong year"]


@needs_office
def test_what_the_audit_found_and_the_reply_leaves_out_is_told_under_it(turn):
    """"What's wrong with this?" got a reply that named one fault of two, and nobody heard of the other: only changed files were looked at."""
    where = {name: f"{s}!{c}" for name, (s, c, *_) in A.SLIPS.items()}
    other, left = where["total skips a line"], f"{LEFT[0]}!{LEFT[1]}"
    note, _ = turn(f"{other} leaves out a line, so the total is too low.")
    assert _names(note, left) and not _names(note, other), note
    note, _ = turn(f"{other} leaves out a line, which is not right, and {left} takes the wrong year.")
    assert note == "", note
    assert turn("It has three sheets.", audit=False)[0] == ""


@needs_office
def test_no_claim_of_no_problems_over_open_points_and_each_is_said_once(turn):
    look = "Checked: looked at model.xlsx; no problems found."
    note, (short, full) = turn("I looked at it.", look)
    assert "Model!" in note and "no problems found" not in full and "all good" not in short + full, (short, full)
    assert not [c for c in re.findall(r"Model![A-Z]+\d+", note) if c in full], (note, full)
    _, (short, full) = turn("It has three sheets.", look, audit=False)
    assert "no problems found" in full


@needs_office
def test_a_question_the_audit_put_to_the_person_is_not_asked_again_after_a_small_change(turn, tmp_path):
    turn("I looked at it.")
    p = tmp_path / "work" / "model.xlsx"
    was = p.read_bytes()
    from openpyxl import load_workbook
    wb = load_workbook(p)
    wb["Inputs"]["B2"] = 0.12
    wb.save(p)
    g = OF.Gate(tmp_path / "work", time.time() - 5, tmp_path / "s", request="Set growth to 12%, nothing else", before={"model.xlsx"}, was=lambda q: was)
    for _ in range(3):
        if not g.step("Growth is 12% now."):
            break
    assert "Model!" not in g.note, g.note
