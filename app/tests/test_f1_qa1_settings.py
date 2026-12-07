"""qa1-009, -010, -015: the settings pages and the sample prompts speak to bankers and analysts first. Engineering wording
(agent engines, benchmark claims, model addresses, tool commands, software skills) sits behind "Show developer details".
Ports 9022 and 9023."""
from __future__ import annotations

import re

import pytest

from f1_support import App, new_page, shot, sync_api

PORT_UI, PORT_MOCK = 9022, 9023
ENGINEERING = ("SWE-bench", "Codex", "Pi ", "Hermes", "127.0.0.1", "OpenAI-compatible", "npx", "uvx", "Base URL")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("f1settings"), PORT_UI, PORT_MOCK)
    yield a
    a.stop()


@pytest.fixture()
def page(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.evaluate("localStorage.removeItem('mp_dev')")
        yield pg
        b.close()


def _section_text(pg, sec):
    pg.evaluate("sec => openSettings(sec)", sec)
    pg.wait_for_selector("#mbody h3, #mbody .sr-h", timeout=15000)
    pg.wait_for_timeout(1200)
    return pg.inner_text("#mbody")


def _no_engineering(text, allow=()):
    bad = [w for w in ENGINEERING if w in text and w not in allow]
    if re.search(r"\d\s*context", text):
        bad.append("context size")
    assert not bad, (bad, text[:1500])


def test_agents_page_is_plain_by_default_and_shows_engines_under_developer_details(page):
    text = _section_text(page, "harnesses")
    shot(page, "qa1-009_agents_after")
    _no_engineering(text)
    assert "meshpool auto" in text and "meshpool work" in text and "Show developer details" in text
    assert "Default for Code" not in text and "drop an agent" not in text
    page.evaluate("localStorage.setItem('mp_dev','1')")
    dev = _section_text(page, "harnesses")
    assert "Default for Code" in dev and "Codex" in dev                      # still all there, one switch away
    assert page.errors == [], page.errors


def test_the_switch_turns_developer_details_on_and_back_off(page):
    _section_text(page, "harnesses")
    page.locator("#devSw").evaluate("e => e.click()")
    page.wait_for_function("() => document.querySelector('#mbody').innerText.includes('Default for Code')", timeout=10000)
    assert page.evaluate("localStorage.getItem('mp_dev')") == "1"
    page.locator("#devSw").evaluate("e => e.click()")
    page.wait_for_function("() => !document.querySelector('#mbody').innerText.includes('Default for Code')", timeout=10000)


def test_models_page_has_no_addresses_or_context_sizes(page):
    text = _section_text(page, "models")
    shot(page, "qa1-009_models_after")
    _no_engineering(text)
    assert "http" not in text
    page.evaluate("localStorage.setItem('mp_dev','1')")
    assert re.search(r"\d\s*context", _section_text(page, "models"))


def test_tools_page_hides_raw_commands_and_software_tools(page):
    text = _section_text(page, "mcp")
    shot(page, "qa1-010_tools_after")
    _no_engineering(text)
    assert "MCP" not in text and "Playwright" not in text and "SEC" in text.upper()
    page.evaluate("localStorage.setItem('mp_dev','1')")
    dev = _section_text(page, "mcp")
    assert "npx" in dev or "uvx" in dev


def test_skills_page_hides_software_skills_by_default(page):
    page.evaluate("localStorage.removeItem('mp_dev')")
    page.evaluate("sec => openSettings(sec)", "skills")
    page.wait_for_selector("#skl li", timeout=15000)
    page.wait_for_timeout(800)
    kinds = page.evaluate("() => S.skills.map(s => [s.name, skillKind(s)])")
    shown = page.evaluate("() => [...document.querySelectorAll('#skl li b')].map(b => b.textContent.replace(/^\\$/, ''))")
    shot(page, "qa1-010_skills_after")
    assert not [n for n, k in kinds if k == "dev" and n in shown], (kinds, shown)
    hidden = [n for n, k in kinds if k == "dev"]
    if hidden:
        assert "hidden" in page.inner_text("#skl")
        page.evaluate("localStorage.setItem('mp_dev','1')")
        page.evaluate("sec => openSettings(sec)", "skills")
        page.wait_for_selector("#skl li", timeout=15000)
        page.wait_for_timeout(500)
        assert page.locator("#skl li b").count() >= len(kinds)


def test_starter_prompts_are_for_finance_work(page):
    # A first launch shows three starters on bundled samples (polish 2026-12, test_firstrun*); after it, these.
    page.evaluate("() => store('firstrun_done', true)")
    page.click("#newThread")
    page.wait_for_selector(".starters button", timeout=10000)
    labels = page.eval_on_selector_all(".starters button", "els => els.map(e => e.textContent + ' | ' + (e.dataset.s || ''))")
    shot(page, "qa1-015_home_after")
    joined = " ".join(labels).lower()
    assert "engineering" not in joined and "write or fix code" not in joined and "ai spend" not in joined, labels
    assert "investment committee" in joined


def test_empty_project_name_keeps_the_dialog_and_says_what_is_missing(page):
    """qa1-002: Create project with an empty name used to close the dialog without a word."""
    page.evaluate("() => { newProjectFlow(); }")
    page.wait_for_selector("#dlgIn", timeout=10000)
    page.click("[data-a='1']")
    page.wait_for_selector(".dlgerr", timeout=5000)
    assert "Give the project a name" in page.inner_text(".dlgerr")
    assert page.locator("#dlgIn").count() == 1                      # the dialog is still open
    shot(page, "qa1-002_after")
    page.fill("#dlgIn", "Acme deal")
    page.click("[data-a='1']")
    page.wait_for_selector("#dlgIn", state="detached", timeout=10000)
