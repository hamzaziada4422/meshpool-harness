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
        monkeypatch.setattr(shake, "check", lambda path, *a, **k: ([dict(f) for f in {**FOUND, **(found or {})}[Path(path).stem]], ""))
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
