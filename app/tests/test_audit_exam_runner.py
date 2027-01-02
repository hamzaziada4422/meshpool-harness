"""testkit/audit_exam.py, the runner that counts what the audit finds: a fault named at another cell is missed, and any fault on a sound file is a false
alarm. The cases here are made up; the real ones are kept outside the repository and nobody who builds the audit reads them.

A folder of cases holds the workbooks and cases.json: [{"file": "a.xlsx", "sound": true}, {"file": "b.xlsx", "kind": "wrong period",
"where": ["Model!D2"], "fault": "one line on it"}]. run(folder) -> {"kinds": {kind: {"found": n, "missed": n}}, "missed": [{"file", "kind", ...}],
"false_alarms": [{"file", "where", "kind", "message"}], "questions_on_sound": [...], "sound": n}; table(result) -> str."""
import json
import re
from pathlib import Path

import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import shake

APP = Path(__file__).resolve().parents[1]
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _finding(where, level="fault", kind="wrong period"):
    return {"rule": "odd_one", "kind": kind, "level": level, "where": where, "said": "s", "why": "w", "should": "d", "message": f"{where}: s. w. d.", "fix": None, "effect": None,
            "effect_why": "not worked out", "weight": 0.0}


def _folder(tmp_path) -> Path:
    d = tmp_path / "cases"
    d.mkdir()
    for n in ("sound.xlsx", "right.xlsx", "elsewhere.xlsx", "nothing.xlsx", "asked.xlsx"):
        A.small().save(d / n)
    cases = [{"file": "sound.xlsx", "sound": True}] + [{"file": f"{n}.xlsx", "kind": "wrong period", "where": ["Model!D2"], "fault": "grows from 2025"} for n in ("right", "elsewhere", "nothing", "asked")]
    (d / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    return d


FOUND = {"right": [_finding("Model!D2")], "elsewhere": [_finding("Model!B7")], "nothing": [], "asked": [_finding("Model!D2", "question")], "sound": []}


@pytest.fixture
def run(monkeypatch, tmp_path):
    def go(found=None):
        look = shake.examine

        def examine(path, *a, **k):                               # the gate and excel_audit both start from here
            seen = look(path, *a, **k)
            seen.found = [dict(f) for f in {**FOUND, **(found or {})}[Path(path).stem]]
            return seen
        monkeypatch.setattr(shake, "examine", examine)
        return A.kit("audit_exam").run(_folder(tmp_path))
    return go


def test_a_wrong_cell_is_missed_and_the_right_cell_is_found(run):
    got = run()
    assert got["kinds"]["wrong period"] == {"found": 2, "missed": 2} or (got["kinds"]["wrong period"]["found"], got["kinds"]["wrong period"]["missed"]) == (2, 2), got
    assert {x["file"] for x in got["missed"]} == {"elsewhere.xlsx", "nothing.xlsx"}
    assert got["false_alarms"] == [] and got["sound"] == 1


def test_any_fault_on_a_sound_file_is_a_false_alarm(run):
    got = run({"sound": [_finding("Model!C4")]})
    assert [(x["file"], x["where"]) for x in got["false_alarms"]] == [("sound.xlsx", "Model!C4")]


def test_a_question_on_a_sound_file_is_counted_apart(run):
    got = run({"sound": [_finding("Model!C4", "question")]})
    assert got["false_alarms"] == [] and len(got["questions_on_sound"]) == 1


def test_the_table_gives_the_counts_by_kind(run):
    text = A.kit("audit_exam").table(run({"sound": [_finding("Model!C4")]}))
    line = next(x for x in text.splitlines() if "wrong period" in x)
    assert re.findall(r"\d+", line)[:2] == ["2", "2"] and re.search(r"(?i)false alarms?\D*1\b", text), text


def test_a_case_that_can_not_be_read_is_said_and_not_dropped(run, tmp_path):
    got = run()
    assert sum(k["found"] + k["missed"] for k in got["kinds"].values()) == 4
    d = tmp_path / "cases"
    (d / "nothing.xlsx").unlink()
    again = A.kit("audit_exam").run(d)
    assert sum(k["found"] + k["missed"] for k in again["kinds"].values()) == 4 and any(x["file"] == "nothing.xlsx" for x in again["missed"])


@needs_office
def test_appendix_b_is_built_in_small_and_large(tmp_path):
    got = A.kit("audit_exam").appendix_b(tmp_path)
    assert got["sound"] == 2 and sum(k["found"] + k["missed"] for k in got["kinds"].values()) >= 12
    assert got["false_alarms"] == [] and got["missed"] == [], got


def test_the_head_of_the_runner_explains_the_format():
    doc = A.kit("audit_exam").__doc__ or ""
    assert all(w in doc for w in ("cases.json", "file", "sound", "kind", "where"))


# ------------------------------------------------------------------------------------------------ the ways a count can be wrong
def _cases(tmp_path, *cases) -> Path:
    d = tmp_path / "more"
    d.mkdir()
    for c in cases:
        if not (d / c["file"]).exists():
            A.small().save(d / c["file"])
    (d / "cases.json").write_text(json.dumps(list(cases)), encoding="utf-8")
    return d


def _case(file="a.xlsx", kind="wrong period", *where, **more):
    return {"file": file, "kind": kind, "where": list(where) or ["Model!D2"], **more}


@pytest.fixture
def says(monkeypatch):
    """Both readers say these findings of every workbook."""
    def set_(*gate, audit=(), error=""):
        X = A.kit("audit_exam")
        monkeypatch.setattr(X, "_gate", lambda root, rel: ([X._short(x, x["level"]) for x in gate], error))
        monkeypatch.setattr(X, "_audit", lambda root, rel: ([X._short(x, x["level"]) for x in audit], error))
        return X
    return set_


@pytest.mark.parametrize("where, said, hit", [
    ("Model!B5:D5", "Model!C5", True), ("Costs!7:7", "Costs!B7", True), ("Costs!F:F", "Costs!F12", True), ("'Unit 2'!K8", "Unit 2!K8", True), ("Unit 2!K8", "'Unit 2'!K8", True),
    ("Q1's P&L!B2", "'Q1''s P&L'!B2", True), ("model!$d$2", "Model!D2", True), ("Model!D2", "Costs!D2", False), ("Model!D2", "Model!D20", False), ("Model!B5:D5", "Model!E5", False),
    ("Costs!7:7", "Costs!B8", False)])
def test_the_right_place_can_be_a_cell_a_range_a_row_or_a_column(says, tmp_path, where, said, hit):
    got = says(_finding(said)).run(_cases(tmp_path, _case("a.xlsx", "wrong period", where)))
    assert got["kinds"]["wrong period"] == {"found": int(hit), "missed": int(not hit)}


def test_a_cell_that_is_only_mentioned_is_not_the_cell_that_was_named(says, tmp_path):
    """"Model!C2: =B2*2 is not like D2" names C2. That D2 stands in the sentence finds nothing at D2."""
    f = {**_finding("Model!C2"), "message": "Model!C2: =B2*2 is not like the formula in Model!D2. D2 grows."}
    assert says(f).run(_cases(tmp_path, _case()))["missed"][0]["why"] == "another cell was named"


@pytest.mark.parametrize("more", [{"also": ["D2"]}, {"cells": ["Model!C2", "Model!D2"]}, {"message": "Model!C2: s. The same in 3 more: Model!D2, Model!E2."}])
def test_a_finding_that_says_the_same_of_several_cells_names_them_all(says, tmp_path, more):
    assert says({**_finding("Model!C2"), **more}).run(_cases(tmp_path, _case()))["kinds"]["wrong period"]["found"] == 1


@pytest.mark.parametrize("message, hit", [("Model!B2:D2: 3 cell(s) evaluate to #DIV/0!", True), ("The balance does not tie (Model!D2)", True), ("Model!C2: it reads Model!D2 twice", False)])
def test_a_rule_without_a_cell_of_its_own_names_the_one_in_its_sentence(says, tmp_path, message, hit):
    got = says({"rule": "X5", "level": "fault", "message": message}).run(_cases(tmp_path, _case()))
    assert got["kinds"]["wrong period"]["found"] == int(hit)


def test_what_ends_in_the_log_is_missed(says, tmp_path):
    got = says(_finding("Model!D2", "log")).run(_cases(tmp_path, _case(), {"file": "s.xlsx", "sound": True}))
    assert got["missed"][0]["why"] == "found, but it stays in the log" and got["false_alarms"] == got["questions_on_sound"] == []


def test_the_gate_reads_a_style_finding_as_one_that_stays_in_the_log(monkeypatch, tmp_path):
    from meshpool_harness import office_finish as OF
    monkeypatch.setattr(OF, "check_file", lambda *a, **k: {"fails": [{**_finding("Model!D2", "style")}], "tell": [], "error": ""})
    assert A.kit("audit_exam").run(_cases(tmp_path, _case()))["missed"][0]["why"] == "found, but it stays in the log"


def test_the_audit_tool_is_counted_beside_the_gate_and_its_false_alarms_too(says, tmp_path):
    X = says(audit=[_finding("Model!D2")])
    got = X.run(_cases(tmp_path, _case(), {"file": "s.xlsx", "sound": True}))
    assert got["kinds"]["wrong period"]["missed"] == 1 and got["audit"]["kinds"]["wrong period"]["found"] == 1
    assert got["false_alarms"] == [] and len(got["audit"]["false_alarms"]) == 1 and not X.passed(got) and "excel_audit 1 on 1 of 1" in X.table(got)


def test_the_right_cell_under_another_name_is_found_and_put_up_for_reading(says, tmp_path):
    X = says(_finding("Model!D2", kind="wrong sign"))
    got = X.run(_cases(tmp_path, _case()))
    assert got["kinds"]["wrong period"]["found"] == 1 and got["other_words"] and "in other words" in X.table(got)


def test_two_faults_in_one_workbook_are_two_entries_and_one_reading(says, tmp_path):
    X = says(_finding("Model!D2"))
    got = X.run(_cases(tmp_path, _case(), _case("a.xlsx", "wrong sign", "Model!D6")))
    assert got["files"] == 1 and got["kinds"] == {"wrong period": {"found": 1, "missed": 0}, "wrong sign": {"found": 0, "missed": 1}}


def test_a_sound_workbook_that_was_not_read_is_not_counted_as_left_alone(says, tmp_path):
    X = says(error="the file is damaged and can't be opened")
    got = X.run(_cases(tmp_path, {"file": "s.xlsx", "sound": True}, _case()))
    assert got["sound"] == 0 and got["not_checked"] and got["missed"][0]["why"].startswith("not checked") and not X.passed(got) and "damaged" in X.table(got)


def test_a_damaged_workbook_for_real_is_missed_with_its_reason(tmp_path):
    d = _cases(tmp_path, _case())
    (d / "a.xlsx").write_bytes(b"PK\x03\x04 broken")
    got = A.kit("audit_exam").run(d)
    assert got["missed"] and got["audit"]["missed"][0]["why"].startswith("not checked: ")


@pytest.mark.parametrize("cases, word", [
    ([], "at least one"), ({"file": "a.xlsx"}, "list"), ([{"sound": True}], "entry 1 has no file"), ([{"file": "a.xlsx", "kind": "x"}], "where"), ([{"file": "a.xlsx", "where": ["Model!D2"]}], "kind"),
    ([{"file": "a.xlsx", "kind": "x", "where": ["D2"]}], "names no sheet"), ([{"file": "a.xlsx", "kind": "x", "where": ["Model!somewhere"]}], "no cell"), ([{"file": "../a.xlsx", "sound": True}], "outside the folder"),
    ([{"file": "a.xlsx", "sound": True, "kind": "x"}], "sound and has a fault"), ([{"file": "a.xlsx", "sound": True}, {"file": "a.xlsx", "kind": "x", "where": ["Model!D2"]}], "sound and with a fault")])
def test_a_list_that_can_not_be_used_is_refused_before_the_first_workbook(tmp_path, capsys, cases, word):
    X = A.kit("audit_exam")
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    with pytest.raises(X.BadList, match=re.escape(word)):
        X.run(tmp_path)
    assert X.main([str(tmp_path)]) == 2 and "The exam was not run" in capsys.readouterr().err


def test_cases_inside_the_repository_are_refused():
    X = A.kit("audit_exam")
    with pytest.raises(X.BadList, match="inside the repository"):
        X.run(APP / "tests")


def test_the_workbooks_of_the_exam_are_left_as_they_are(says, tmp_path):
    d = _cases(tmp_path, _case())
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    A.kit("audit_exam").run(d)
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before


# ------------------------------------------------------------------------------------------------ the words the agent works by
SKILLS = {"finance-model-check": None, "excel-model-edit": None, "excel-model": r"(?ms)^## 6\..*?(?=^## |\Z)"}


def _skill(name) -> str:
    text = (APP / "defaults" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(SKILLS[name], text) if SKILLS[name] else None
    return m[0] if m else text


def _tools() -> set:
    src = "\n".join(p.read_text(encoding="utf-8", errors="replace") for d in ("meshpool_harness", "engines") for p in (APP / d).rglob("*.py"))
    return set(re.findall(r"""["'](?:mcp__office__)?((?:excel|office|check|recalc|deck|sheet|make|revise)_[a-z_]+)["']""", src)) | set(re.findall(r"def ((?:excel|office|check|recalc|deck|sheet|make|revise)_[a-z_]+)\(", src))


@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_names_only_tools_that_exist(name):
    named = set(re.findall(r"`((?:excel|office|check|recalc|deck|sheet|make|revise)_[a-z_]+)`", _skill(name)))
    assert named - _tools() == set()


@pytest.mark.parametrize("name", ["finance-model-check", "excel-model-edit"])
def test_a_check_of_somebodys_model_starts_from_excel_audit(name):
    text = _skill(name)
    assert "excel_audit" in text, f"{name} never names excel_audit"
    part = text[text.index("excel_audit") - 1500 if text.index("excel_audit") > 1500 else 0:]
    assert re.search(r"(?i)change nothing|nothing is changed|leave the file", part) and re.search(r"(?i)\bquestions?\b", part), part[:400]
    assert re.search(r"(?i)nothing wrong found", text), f"{name} does not say what a sound model gets"


def test_finance_model_check_names_the_audit_before_reading_by_hand():
    text = _skill("finance-model-check")
    assert "excel_audit" in text and text.index("excel_audit") < text.index("openpyxl")


def test_the_skills_use_the_words_of_the_audit(tmp_path):
    """What excel_audit prints and what the skills ask for go by the same names, so a weak model has nothing to translate."""
    from engines.sheets import audit
    A.plant(A.small(), A.SLIPS["growth from the wrong year"]).save(tmp_path / "m.xlsx")
    A.small().save(tmp_path / "sound.xlsx")
    said, right = (audit.words(audit.report(tmp_path / n)) for n in ("m.xlsx", "sound.xlsx"))
    assert all(w in said for w in ("Faults", "Fix:", "Why:", "Effect", "Checked")) and right.startswith("Nothing wrong found")
    for name in ("finance-model-check", "excel-model-edit"):
        text = _skill(name).lower()
        assert all(w in text for w in ("faults", "questions", "effect", "fix", "checked and what wasn't", "nothing wrong found")), name


def test_no_guide_names_a_line_that_the_audit_no_longer_prints():
    texts = [*(APP / "defaults" / "skills").rglob("*.md"), *(APP / "engines" / "office_kits").rglob("*.md")]
    old = re.compile(r"BROKEN ROW|issue\(s\) to fix|no broken rows|checks flag 1")
    assert [str(p.relative_to(APP)) for p in texts if old.search(p.read_text(encoding="utf-8"))] == []
