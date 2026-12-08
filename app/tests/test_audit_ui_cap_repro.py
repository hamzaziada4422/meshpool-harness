"""The spend-cap tests of the UI/UX audit (AUDIT_RESULTS_UI.md, M05 and M08), copied unchanged from
cursor/ui-ux-audit-db38 app/tests/test_audit_ui_repro.py. The rest of that file belongs to other findings.

They describe the behaviour a first-time user was promised: a short setup, a folder choice that
actually appears, a small spending cap that can be found, a key screen that matches the saved key,
and an uninstall command. They do not start a browser.
"""
from __future__ import annotations

import re
from pathlib import Path

from meshpool_harness import config as C

REPO = Path(__file__).resolve().parents[2]
APP_JS = REPO / "app" / "meshpool_harness" / "ui" / "app.js"
SETTINGS_JS = REPO / "app" / "meshpool_harness" / "ui" / "settings.js"
ONBOARD_PY = REPO / "app" / "meshpool_harness" / "agent" / "onboard.py"


def test_default_task_spend_cap_is_small_and_on():
    """A new install must stop a task at a small default, not run with no limit."""
    row = next(r for r in C.FIELDS if r[0] == "MH_BUDGET_USD")
    default = float(row[2])
    assert 0 < default <= 5, (
        f"MH_BUDGET_USD default is {row[2]!r} ({row[3][:80]}). "
        "A finance user never sees a cap, and 0 means the task does not stop."
    )


def test_settings_search_finds_the_spending_limit():
    """Searching settings for the spending limit must land on the control, not a billing blurb."""
    src = SETTINGS_JS.read_text(encoding="utf-8")
    m = re.search(r'advanced:\s*"([^"]*)"', src)
    assert m, "advanced settings search words missing"
    words = m.group(1).lower()
    assert "budget" in words or "spend" in words, (
        f"Advanced search words are {m.group(1)!r}. "
        "The spending limit lives on More options and a search for budget does not open it."
    )
