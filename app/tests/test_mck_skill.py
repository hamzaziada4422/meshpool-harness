"""The hire-your-mck skill ships with Meshpool and its rules are preloaded in every deck build's writer prompts."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import mck_skill as M  # noqa: E402


def test_the_skill_ships_with_its_license_and_notice():
    d = M.SKILL_DIR
    assert (d / "SKILL.md").is_file() and (d / "LICENSE").is_file() and (d / "NOTICE.md").is_file()
    assert "MIT License" in (d / "LICENSE").read_text()
    from meshpool_harness import skills
    meta, _body = skills.parse((d / "SKILL.md").read_text())
    assert meta.get("name") == "hire-your-mck" and "Meshpool overrides" in (d / "SKILL.md").read_text()


def test_its_rules_are_in_every_writer_prompt_of_the_slides_engine():
    from engines.forge import build as B
    b = M.block()
    assert "B-07" in b and "implication, not a readout" in b and "percentage points" in b
    assert "Decision audit" in b and "Strongest alternative" in b
    assert b in B.CONSULTING_BASE                       # the house style every storyline, slide and revision prompt uses
    # what belongs to the skill's own checker and renderer is left out
    for gone in ("check.py", "verify.py", "Checkpoint", "QA (LLM)", "themes.json"):
        assert gone not in b, gone


def test_it_can_be_turned_off(monkeypatch):
    M.block.cache_clear()
    monkeypatch.setenv("MH_MCK_SKILL", "0")
    try:
        assert M.block() == ""
    finally:
        monkeypatch.delenv("MH_MCK_SKILL")
        M.block.cache_clear()
    assert M.block()
