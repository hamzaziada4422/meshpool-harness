"""The deck-library skill: front matter that triggers on deck work, a short SKILL.md, and scripts that start."""
import subprocess
import sys
from pathlib import Path

import pytest

from meshpool_harness import skills as SK

APP = Path(__file__).resolve().parents[1]
SKILL = APP / "defaults" / "skills" / "deck-library"
SCRIPTS = ["registry_build", "lookup", "adapt_place", "icon_get", "picture_get", "deck_check_look"]
REFERENCE = ["registry", "anchors", "adapt", "icons", "pictures", "licensing"]


def test_front_matter_names_the_skill_and_triggers_on_deck_work():
    meta, body = SK.parse((SKILL / "SKILL.md").read_text(encoding="utf-8"))
    assert meta.get("name") == "deck-library"
    desc = meta.get("description", "")
    assert 40 <= len(desc) <= 1024
    for word in ("deck", "slides", "pptx", "template", "layout", "visual", "icon", "image", "picture"):
        assert word in desc.lower(), word
    assert body.strip()


def test_skill_is_short_and_points_at_its_files():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 500
    for name in SCRIPTS:
        assert f"scripts/{name}.py" in text and (SKILL / "scripts" / f"{name}.py").is_file(), name
    for name in REFERENCE:
        assert f"reference/{name}.md" in text and (SKILL / "reference" / f"{name}.md").is_file(), name
    assert "job|count|density|visual|data|scope|slots|aspect" in text
    assert chr(0x2014) not in text


@pytest.mark.parametrize("name", SCRIPTS)
def test_every_script_prints_its_help(name):
    r = subprocess.run([sys.executable, str(SKILL / "scripts" / f"{name}.py"), "--help"], capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "usage" in r.stdout.lower()
