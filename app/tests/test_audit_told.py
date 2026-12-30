"""What the check at the end of a turn does with a finding on a workbook: a fault goes back once with its repair, a fault that is left and every
question stand in the answer, with the effect and in the person's language, whatever the model does with the note (30 Dec 2026: a typed-over formula
and a flipped sign were only written to qa.json, and an edit of the person's own file wasn't checked for its logic at all).

The findings here are planted ones, in the shape shake.check returns; the last part runs the real checks."""
import json
import re
import time

import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import shake
from meshpool_harness import office_finish as OF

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


def _turn(tmp_path, monkeypatch, rounds, request=BUILD, reply="The model is in model.xlsx.", steps=6):
    """One turn: `rounds` holds what the checks find each time they look (the last one from then on). Returns (messages sent back, what is added to the answer)."""
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    since = time.time() - 2
    A.small().save(work / "model.xlsx")
    seen = []

    def check(path, *a, **k):
        seen.append(1)
        return [dict(f) for f in rounds[min(len(seen), len(rounds)) - 1]], ""
    monkeypatch.setattr(shake, "check", check)
    g = OF.Gate(work, since, tmp_path / "session", request=request)
    sent = []
    for _ in range(steps):
        msg = g.step(reply)
        if not msg:
            break
        sent.append(msg)
    else:
        raise AssertionError(f"the turn never ended: {len(sent)} messages")
    return sent, g.note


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


def test_a_fault_that_is_left_is_not_said_again_when_the_reply_says_it(tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding()]], reply="The model is in model.xlsx. Model!D2 still grows from 2025; with the right year Net 2027 is 23.475 and not 21.")
    assert not _names(note, "Model!D2"), note


# ------------------------------------------------------------------------------------------------ questions
@pytest.mark.parametrize("lang, request_", [("en", BUILD), ("ar", "ابن لي نموذجا ماليا لثلاث سنوات في إكسل"), ("fr", "Construis-moi un modèle financier sur trois ans dans Excel")])
@pytest.mark.parametrize("reply", ["The model is in model.xlsx.", ""], ids=["the note is ignored", "the turn stops early"])
def test_a_question_is_always_in_the_answer_in_the_persons_language(lang, request_, reply, tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed")]], request=request_, reply=reply)
    assert _names(note, "Model!C3") and "Net 2027" in note and re.search(r"23[.,]4?[5-8]", note), note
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
    assert sent == [] and note == ""


def test_an_effect_that_is_not_known_is_said_as_not_known(tmp_path, monkeypatch):
    _, note = _turn(tmp_path, monkeypatch, [[_finding("Model!C3", "question", "typed", effect=None)]])
    assert _names(note, "Model!C3") and "23" not in note and "None" not in note, note


def test_three_are_told_in_full_the_costliest_first_and_the_rest_are_counted(tmp_path, monkeypatch):
    cells = {"Model!B9": 0.01, "Model!C9": 0.40, "Model!D9": 0.02, "Model!E9": 0.30, "Model!F9": 0.20}
    found = [_finding(c, "question", "typed", weight=w, said=f"a number of its own in {c[-2:]}") for c, w in cells.items()]
    _, note = _turn(tmp_path, monkeypatch, [found])
    assert [c for c in cells if _names(note, c)] == ["Model!C9", "Model!E9", "Model!F9"], note
    assert note.index("C9") < note.index("E9") < note.index("F9")
    assert re.search(r"\b2\b|\btwo\b", note), note


def test_a_fault_and_a_question_in_one_file(tmp_path, monkeypatch):
    q = _finding("Model!C3", "question", "typed")
    sent, note = _turn(tmp_path, monkeypatch, [[_finding(), q], [q]])
    assert "Model!D2" in sent[0] and len(sent) == 1
    assert _names(note, "Model!C3") and not _names(note, "Model!D2"), note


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
    return sent, g.note


@needs_office
@pytest.mark.parametrize("name", A.SLIPS)
def test_no_slip_ends_in_the_log_only(name, tmp_path):
    sent, note = _real(tmp_path / "w", A.plant(A.small(), A.SLIPS[name]), BUILD)
    cell = A.SLIPS[name][1]
    assert any(_names(m, cell) for m in [*sent, note]), (sent, note)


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
    assert _real(tmp_path / "w", wb, "Add 'Checked by the finance team' in H1", was=make()) == ([], "")


# ------------------------------------------------------------------------------------------------ languages
FRENCH, ARABIC = "Construis-moi un modèle financier sur trois ans dans Excel", "ابن لي نموذجا ماليا لثلاث سنوات في إكسل"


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
