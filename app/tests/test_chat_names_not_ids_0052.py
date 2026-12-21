"""A chat without a folder works in a private one named by an id ("4b96a5bcf150"). The Artifacts page showed that id
("in 4b96a5bcf150"), and so did Recap, the Files panel and the folder pane. People see the chat's title, and on the
Artifacts page it opens the chat. A real app on the mock model; skipped where no Chromium starts."""
from __future__ import annotations

import re
import socket
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("names52"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.fill("#input", "hello there")
        pg.keyboard.press("Enter")
        pg.wait_for_function("() => S.cur && S.cur.view && S.cur.view.workdir && S.cur.view.state === 'idle' && S.cur.log.length", timeout=90000)
        pg.cid = pg.evaluate("() => S.cur.id")
        pg.root = pg.evaluate("() => S.cur.view.workdir")
        assert re.fullmatch(r"[0-9a-f]{12}", Path(pg.root).name) and pg.evaluate("() => !!S.cur.view.scratch")
        Path(pg.root, "Plan.md").write_text("# Plan", encoding="utf-8")
        pg.evaluate("id => post('/api/threads/' + id, {action: 'rename', title: 'Launch plan'}).then(loadThreads)", pg.cid)
        yield pg
        b.close()
    app.stop()


def _row(page, i, title, sid=None, root=None, path="Plan.md"):
    return {"id": f"a{i}", "name": Path(path).name, "path": path, "root": root or page.root, "ext": "md", "type": "Docs", "tint": "blue",
            "size": 6, "updated": 1700000000 + i, "session_id": sid or page.cid, "session_title": title, "project_id": "", "kind": "cowork", "mime": ""}


def _artifacts(page, rows):
    page.unroute("**/api/hub/artifacts")
    page.route("**/api/hub/artifacts", lambda r: r.fulfill(json={"artifacts": rows, "types": {"Docs": len(rows)}}))
    page.evaluate("() => { G.art = null; goPage('artifacts'); }")
    page.wait_for_selector(".gcard.art")


def test_an_artifact_names_its_chat_and_opens_it(page):
    _artifacts(page, [_row(page, 0, "Launch plan")])
    txt = page.inner_text(".gcard.art")
    assert "Launch plan" in txt and Path(page.root).name not in txt
    assert Path(page.root).name not in page.evaluate("() => document.querySelector('#gart').innerHTML.replace(/data-chat=\"[^\"]*\"/g, '')")   # tooltips too
    page.click(".gcard.art .gchat")
    page.wait_for_function("id => S.view === 'chat' && S.cur && S.cur.id === id", arg=page.cid)
    assert not page.evaluate("() => PVX.open")                      # the link opens the chat, not the file under it
    page.evaluate("() => goPage('artifacts')")
    page.wait_for_selector(".gcard.art .gchat")
    page.focus(".gcard.art .gchat")
    page.keyboard.press("Enter")                                      # and from the keyboard
    page.wait_for_function("id => S.view === 'chat' && S.cur && S.cur.id === id", arg=page.cid)
    assert not page.evaluate("() => PVX.open")


def test_a_file_in_a_folder_keeps_its_folder_beside_the_chat(page):
    _artifacts(page, [_row(page, 0, "Launch plan", root="/home/sam/Acme", path="decks/Plan.md"), _row(page, 1, "Launch plan", root="/home/sam/Acme")])
    assert page.eval_on_selector_all(".gwhere", "e => e.map(x => x.textContent)") == ["in decks", "in Acme"]
    assert page.eval_on_selector_all(".gchat", "e => e.map(x => x.textContent)") == ["Launch plan", "Launch plan"]


def test_an_untitled_or_deleted_chat_reads_as_words(page):
    _artifacts(page, [_row(page, 0, "New chat"), _row(page, 1, "")])
    assert page.eval_on_selector_all(".gchat", "e => e.map(x => x.textContent)") == ["an untitled chat"] * 2
    page.evaluate("id => { S.pendingDelete = new Set([id]); }", page.cid)
    try:
        _artifacts(page, [_row(page, 0, "Launch plan")])
        assert not page.query_selector(".gcard.art .gchat") and "from a deleted chat" in page.inner_text(".gcard.art")
    finally:
        page.evaluate("() => { S.pendingDelete = new Set(); }")


def test_recap_files_panel_and_folder_pane_use_the_title_too(page):
    rid = Path(page.root).name
    assert page.evaluate("r => projName(r)", page.root) == "Launch plan"
    assert page.evaluate("r => projName(r)", str(Path(page.root).parent / "0123456789ab")) == "a chat's own folder"      # a chat no longer listed
    assert page.evaluate("() => projName('/home/sam/Acme')") == "Acme"
    page.evaluate("r => edFolderPane(r, '')", page.root)
    page.wait_for_selector("#pvp .pv-name")
    assert rid not in page.inner_text("#pvp")
    page.evaluate("() => closePreview(true)")
    data = {"empty": False, "range": 3, "totals": {"chats": 1, "turns": 1, "deliverables": 1}, "usage": {"tokens": 1, "measured_turns": 1, "note": "n"},
            "topics": [], "kinds": [], "agents": [], "models": [], "when": {"hour": [0] * 24, "busiest_hour": None, "busiest_weekday": ""},
            "gallery": [{"name": "Plan.md", "path": "Plan.md", "root": page.root, "type": "Docs", "updated": 1, "title": "Launch plan", "chat_id": page.cid}],
            "skills": [], "connectors": [], "taught": [], "suggestions": [], "privacy": "p"}
    page.route(re.compile(r".*/api/work\?.*"), lambda r: r.fulfill(json=data))
    page.evaluate("() => goPage('work')")
    page.wait_for_selector(".mw-file")
    assert page.inner_text(".mw-file .mw-dir") == "in Launch plan"
    assert rid not in page.evaluate("() => document.querySelector('.mw-file').outerHTML")
    assert page.errors == [], page.errors


def test_deleting_the_chat_takes_its_files_off_the_open_page(page):
    page.unroute("**/api/hub/artifacts")
    rows = [_row(page, 0, "Launch plan")]
    page.route("**/api/hub/artifacts", lambda r: r.fulfill(json={"artifacts": rows, "types": {"Docs": len(rows)} if rows else {}}))
    page.evaluate("() => { G.art = null; goPage('artifacts'); }")
    page.wait_for_selector(".gcard.art")
    rows.clear()                                                      # what the server answers once the chat is deleted
    page.evaluate("id => threadAct(id, 'delete')", page.cid)
    page.wait_for_selector(".gcard.art", state="detached", timeout=10000)
