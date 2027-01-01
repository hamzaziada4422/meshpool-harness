"""Faults the standing hunt found, round 8: each test does what the person did."""
from __future__ import annotations

import json

import docx
import pytest
from docx.oxml.ns import qn
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness import agent_import as AI
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent import word_edit as WE


def letter(folder, *lines, name="Contract.docx"):
    d = docx.Document()
    for t in lines:
        d.add_paragraph(t)
    d.save(folder / name)
    return folder / name


def reads(f):
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in docx.Document(f).element.body.iter(qn("w:p"))]


# ---------- a tracked insertion says where it landed ----------

@pytest.mark.parametrize("first,find,new,now", [
    ("2. Term. The term is two years.", "2. Term.", "2a. Notice. Either party may leave.",
     "2. Term.2a. Notice. Either party may leave. The term is two years."),
    ("The fee is 200 per month.", "per month", " (excluding VAT)", "The fee is 200 per month (excluding VAT)."),
    ("المادة الثانية: السعر ٥٠٠ جنيه.", "المادة الثانية", " مكرر", "المادة الثانية مكرر: السعر ٥٠٠ جنيه."),
])
def test_a_tracked_insertion_inside_a_paragraph_is_shown_as_it_reads(shared, first, find, new, now):  # noqa: F811
    f = letter(shared, first, "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": find, "text": new}])
    assert not bad and reads(f) == [now, "3. Fees are EUR 500."]
    assert f"now reads {now!r}" in said and "begins with a line break" in said


@pytest.mark.parametrize("br", ["\n", "\r\n", " \n"])
def test_a_tracked_text_after_a_line_break_is_its_own_paragraph(shared, br):  # noqa: F811
    f = letter(shared, "2. Term. The term is two years.", "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "2. Term.", "text": br + "2a. Notice."}])
    assert not bad and reads(f) == ["2. Term. The term is two years.", "2a. Notice.", "3. Fees are EUR 500."]
    assert "now reads" not in said and "begins with a line break" in WE.OPS


def test_a_long_tracked_insertion_shows_both_of_its_ends(shared):  # noqa: F811
    f = letter(shared, "A" * 90 + " here. " + "B" * 90)
    said, _ = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "here.", "text": " Start" + " word" * 80 + " end."}])
    assert "here. Start word" in said and "word end. BBB" in said and len(said) < 900


# ---------- what `meshpool import agents` leaves behind ----------

@pytest.fixture()
def claude(tmp_path, monkeypatch):
    """The home of somebody who used Claude Code, without anything of it that meshpool can't take."""
    home = tmp_path / "user"
    (home / ".claude").mkdir(parents=True)
    for k in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(k, str(home))
    (home / ".claude/CLAUDE.md").write_text("Always answer in British English.")
    return home / ".claude"


@pytest.mark.parametrize("how", [["--dry-run"], ["--yes"], []])
def test_import_says_which_deny_rules_commands_and_sub_agents_stay_behind(claude, capsys, how):
    (claude / "commands/team").mkdir(parents=True)
    (claude / "agents").mkdir()
    (claude / "commands/month-end.md").write_text("Close the month")
    (claude / "commands/team/rotate-token.md").write_text("x")
    (claude / "agents/clerk.md").write_text("You are a clerk")
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(git push:*)", "Read(./.env)", 7]}}))
    (claude / "settings.local.json").write_text(json.dumps({"permissions": {
        "deny": ["Bash(git push:*)", "Bash(curl -H sk-live-abcdefgh12345678)"], "ask": ["WebFetch"]}}))
    assert AI.cli(how) == 0
    said = [x for x in capsys.readouterr().out.splitlines() if x.startswith("Not taken over from Claude Code: ")]
    assert [x.split("Code: ")[1].split(". ")[0].rstrip(".") for x in said] == [
        "3 deny rules: Bash(git push:*), Read(./.env), (one with a key in it)", "1 ask rule: WebFetch",
        "2 commands: month-end, rotate-token", "1 sub-agent: clerk"]
    assert "They do not hold in meshpool" in said[0] and "It does not hold" in said[1] and "abcdefgh" not in "".join(said)


@pytest.mark.parametrize("settings", [None, "{broken", "[]", '{"permissions": []}', '{"permissions": {"deny": "Bash"}}', '{"permissions": {"deny": []}}'])
def test_import_says_nothing_of_what_is_not_there(claude, capsys, settings):
    (claude / "commands").mkdir()
    (claude.parent / ".codex").mkdir()
    (claude.parent / ".codex/AGENTS.md").write_text("Use tabs.")
    if settings:
        (claude / "settings.json").write_text(settings)
    assert AI.cli(["--dry-run"]) == 0
    assert "Not taken over" not in capsys.readouterr().out
    assert [a["not_taken"] for a in AI.scan()["agents"]] == [[], []]
