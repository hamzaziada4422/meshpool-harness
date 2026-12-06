"""Polish brief, Phase 4: what an axe-core WCAG 2.1 AA run found on home, a chat, the model and + menus, Settings and
Code home, in both themes (docs/plan/POLISH_AUDIT.md). These hold the fixes without needing axe here."""
from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def test_the_settings_sections_mark_the_open_one_with_aria_current():
    # aria-selected belongs to tabs and options; these are plain buttons in a nav (axe aria-allowed-attr)
    js = (UI / "settings2.js").read_text(encoding="utf-8")
    nav = [ln for ln in js.splitlines() if ("<button data-g=" in ln or '".mnav [data-g]")' in ln) and "aria-" in ln]
    assert len(nav) == 2 and all("aria-selected" not in ln and "aria-current" in ln for ln in nav), nav
    css = (UI / "app.css").read_text(encoding="utf-8") + (UI / "shell.css").read_text(encoding="utf-8")
    assert '.mnav button[aria-current="page"]' in css and '.mnav button[aria-selected' not in css


def test_muted_text_on_a_hovered_menu_row_steps_up_to_secondary():
    # dark: --ink-3 on --hover-raise is 4.15:1, under AA for 12 px text
    css = (UI / "shell.css").read_text(encoding="utf-8")
    assert re.search(r'\.ctx \.mi:is\(:hover,:focus[^)]*\) :is\(small,kbd\)\{color:var\(--ink-2\)\}', css)
