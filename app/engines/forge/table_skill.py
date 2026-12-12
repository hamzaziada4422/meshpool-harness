"""The table rules of the deck-tables skill for the slide writers, only where a slide holds a table.

The skill (defaults/skills/deck-tables/SKILL.md) is the one place the rules are written; its writer section, between
the "writer:start" and "writer:end" markers, is what the per-slide writer, its targeted retry, the repair rewrite, the
user's revision and the whole-deck writer are given. A slide with no table gets nothing, so a deck of charts pays no
prompt for tables. The checks behind the rules are table_check.py (P38-P41).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "defaults" / "skills" / "deck-tables" / "SKILL.md"
_SECTION = re.compile(r"<!--\s*writer:start\s*-->\s*(.*?)\s*<!--\s*writer:end\s*-->", re.S)
TABLE_ARCHETYPES = ("table_focus", "table_highlight")
# a failure the repair rewrite is sent for that is about a table: the rules go with it even if the slide's JSON
# no longer says "table" (the writer turned it into text, say)
_TABLE_TAGS = ("[P38]", "[P39]", "[P40]", "[P41]")


@lru_cache(maxsize=1)
def text() -> str:
    """The skill's writer section, or "" when the skill file is missing (an install without it writes as before)."""
    try:
        m = _SECTION.search(SKILL.read_text(encoding="utf-8"))
    except OSError:
        return ""
    return m.group(1).strip() if m else ""


def has_table(x) -> bool:
    """A planned slide (storyline entry with its _viz plan and grid parts) or a written slide JSON that holds a
    table."""
    if not isinstance(x, dict):
        return False
    if x.get("archetype") in TABLE_ARCHETYPES or isinstance(x.get("table"), dict):
        return True
    v = x.get("_viz") if isinstance(x.get("_viz"), dict) else {}
    if v.get("form") in ("table_panel", "table_heat") or v.get("family") == "table":
        return True
    g = x.get("grid") if isinstance(x.get("grid"), dict) else {}
    parts = x.get("parts") if isinstance(x.get("parts"), list) else g.get("parts")
    for p in parts or []:
        if p == "table" or (isinstance(p, dict) and (p.get("type") == "table" or isinstance(p.get("table"), dict))):
            return True
    return False


def block(*slides, failures=()) -> str:
    """The table rules as a prompt block ("\\n" + the rules) when any of the slides holds a table or a failure is
    about one, else ""."""
    if not (any(has_table(s) for s in slides) or any(str(m).startswith(_TABLE_TAGS) for m in failures or ())):
        return ""
    t = text()
    return "\n" + t if t else ""
