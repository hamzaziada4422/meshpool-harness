"""Found in use, 1 January 2027, ninth round, on the page. Stand-ins, no network.
B9_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401 - fixtures

ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"


def _picture(page, name):  # noqa: F811
    if os.environ.get("B9_PICS"):
        page.screenshot(path=f"{os.environ['B9_PICS']}/{name}{'-ar' if ARABIC else ''}.png")


# ---------- what the import from another app leaves behind ------------------------------------------------------------
@pytest.fixture
def claude(app):  # noqa: F811
    d = Path(app["work"]).parent / "home/.claude"
    (d / "commands").mkdir(parents=True)
    (d / "agents").mkdir()
    yield d
    shutil.rmtree(d)


def _left(page):  # noqa: F811
    page.evaluate("() => { document.querySelector('#impT')?.remove(); const b = document.createElement('div'); b.id = 'impT'; b.style.cssText = 'position:fixed;inset:40px 200px;z-index:99;background:var(--bg);overflow:auto'; document.body.appendChild(b); window.__done = importPanel(b); }")
    page.evaluate("() => window.__done")
    return page.evaluate("[...document.querySelectorAll('#impT .impleft')].map(x => x.innerText.replace(/\\s+/g, ' '))")


def test_the_import_list_names_what_stays_behind(page, claude):  # noqa: F811
    """Found in use 6.2-h19: `git push` was denied in Claude Code, and after the import nobody heard that meshpool doesn't hold it."""
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(git push:*)", "Read(<img src=x onerror=window.bad=1>\")"], "ask": ["WebFetch"]}}))
    (claude / "commands/month-end.md").write_text("Close the month.")
    (claude / "agents/clerk.md").write_text("You file papers.")
    said = _left(page)                                       # an agent that has only such things is shown too, with nothing to press
    _picture(page, "import-only")
    assert len(said) == 1 and all(x in said[0] for x in ("Claude Code", "Bash(git push:*)", "<img src=x onerror=window.bad=1>\")", "WebFetch", "month-end", "clerk"))
    assert page.query_selector("#impT #impGo") is None
    if not ARABIC:
        assert said[0].startswith("Not taken over from Claude Code. Rules that never allow: Bash(git push:*), Read(") and "Commands: month-end. Sub-agents: clerk. The rules do not hold in meshpool." in said[0]
    (claude / "skills/tidy-desk").mkdir(parents=True)
    (claude / "skills/tidy-desk/SKILL.md").write_text("---\nname: tidy-desk\ndescription: Tidies the desk\n---\nWrite it.")
    assert _left(page) == said
    page.click("#impT [data-key]")
    _picture(page, "import")
    page.click("#impT #impGo")
    page.wait_for_selector("#impT #impRes.ok")
    assert page.evaluate("document.querySelector('#impT .impleft').innerText.includes('git push')")      # and it still stands there after the import
    assert page.evaluate("window.bad") is None and page.errors == []


def test_the_import_list_is_short_about_many_rules_and_silent_about_none(page, claude):  # noqa: F811
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": [f"Bash(tool{i:02d}:*)" for i in range(30)]}}))
    said = _left(page)[0]
    assert "tool19" in said and "tool20" not in said and "10" in said.split("tool19")[1]
    (claude / "settings.json").write_text("{}")
    assert _left(page) == [] and page.query_selector("#impT h3") is None
    (claude / "CLAUDE.md").write_text("Use tabs.")
    assert _left(page) == [] and page.query_selector("#impT #impGo") and page.errors == []


# ---------- Files and outputs in a folder that two chats share --------------------------------------------------------
def test_files_and_outputs_leave_out_what_another_chat_wrote(page):  # noqa: F811
    """Found in use 3.2-h16: this chat answered a question, another changed the workbook meanwhile, and the panel listed it here."""
    _fake_chat(page)
    def outs(turns, *events):
        return page.evaluate("""([turns, events]) => { S.cur.view = {...S.cur.view, turns}; S.cur.log = events; return outputFiles().map(o => o.path); }""", [turns, list(events)])
    def files(*paths, theirs=None):
        return {"type": "files", "files": [{"path": p, "inside": True, "new": True} for p in paths], **({} if theirs is None else {"shared": {"theirs": theirs, "ours": [], "unsure": []}})}
    book, cafe = "Invoices by supplier.xlsx", "عروض/Café.xlsx"
    assert outs([], files(book, theirs=[book])) == []
    assert outs([], files(book, "Memo.docx", theirs=[book])) == ["Memo.docx"]
    assert outs([], files(cafe, theirs=[unicodedata.normalize("NFD", cafe)])) == []
    assert outs([], files(book, theirs=[]), files(book, theirs=[book])) == [book]                            # made here, changed there later
    assert outs([], files(book, theirs=[book]), files(book, theirs=[])) == [book]                            # and the other way round
    assert outs([{"n": 1, "changed": [{"path": book, "status": "modified"}]}], files(book, theirs=[book])) == [book]     # both did
    assert outs([], files(book)) == [book] and page.errors == []                                             # a chat of an older version
