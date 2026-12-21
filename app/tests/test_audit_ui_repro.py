"""Repros for the UI/UX audit (AUDIT_RESULTS_UI.md). Each test fails on the tree that was audited.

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
    """0.0.36 (owner, Dec 2026): "remove any USD limit or any token limit for any run". No cap by default; the field
    says so and how to set one."""
    row = next(r for r in C.FIELDS if r[0] == "MH_BUDGET_USD")
    assert float(row[2]) == 0 and "no spending limit" in row[3] and "Type an amount" in row[3]


def test_web_onboarding_opens_the_folder_step_it_counts():
    """The key card says step 1 of 2. Continuing with a working key must open the folder step."""
    src = APP_JS.read_text(encoding="utf-8")
    finish = src.split("const finish = async", 1)[1][:600]
    end = src.split("function endOnboarding", 1)[1].split("\nfunction ", 1)[0]
    assert "permStep(" in finish or "permStep(" in end, (
        "finish() calls endOnboarding(), which removes the card. permStep (where meshpool can work) "
        "is never called, so the promised step 2 never appears."
    )


def test_folder_step_aria_label_is_a_real_attribute():
    """The folder step's radio group must not drop its accessible name."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "aria-label=T(" not in src, (
        "permStep writes aria-label=T('...') with no quotes, so the accessible name is only the first word."
    )


def test_cli_setup_offers_another_providers_key():
    """`meshpool setup` must offer another provider's key without a hidden flag."""
    src = ONBOARD_PY.read_text(encoding="utf-8")
    body = src.split("def provider_step", 1)[1].split("def _where_step", 1)[0]
    assert 'o[0] == "custom"' in body or '"custom"' in body.split("opts = [o for o", 1)[1].split("\n", 1)[0], (
        "provider_step keeps only the meshpool key unless sign-ins are already on, "
        "so a person with their own key never sees that choice."
    )


def test_key_page_does_not_say_no_key_when_one_is_saved():
    """Settings must not tell a connected user to sign up, for any provider."""
    src = SETTINGS_JS.read_text(encoding="utf-8")
    line = next(l for l in src.splitlines() if "T('signin.no_account')" in l)      # "No account yet?", in the strings file since 0.0.52
    assert "signedIn" in line, (
        "The Key page always prints 'No key yet? Sign up', including when a key is already saved: "
        + line.strip()[:180]
    )
    assert "isMesh && cur.key_set" not in src, (
        "A saved key is shown only when the host is meshpool.ai. Any other working key looks unset."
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


def test_uninstall_is_a_real_command():
    """`meshpool uninstall` must remove the command, not start a chat that asks for a key."""
    from meshpool_harness.cli import COMMANDS
    assert "uninstall" in COMMANDS, (
        "uninstall is not a command, so `meshpool uninstall` is read as a chat request and answers "
        "'No API key'."
    )
