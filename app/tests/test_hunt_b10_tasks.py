"""Found in use, 1 January 2027, tenth round: the scheduled task window. Stand-ins, no network.
B10_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ux018 import _chats, app, page, sync_api  # noqa: E402,F401 - fixtures

from meshpool_harness.ui import hub  # noqa: E402

pytest.importorskip("playwright.sync_api")
ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"


def _tasks(app):  # noqa: F811
    p = Path(app["log"]).parent / "mh" / "schedules.json"
    return json.loads(p.read_text()) if p.exists() else []


@pytest.fixture
def tasks(app, page):  # noqa: F811
    (Path(app["log"]).parent / "mh" / "schedules.json").unlink(missing_ok=True)
    page.evaluate("() => goPage('scheduled')")
    page.wait_for_selector("#tkNew")
    return page


def _new(page, when, **fields):  # noqa: F811
    page.click("#tkNew")
    page.fill("#tkName", "Returns")
    page.fill("#tkPrompt", "A long description of the work")
    page.select_option("#tkWhen", when)
    for k, v in fields.items():
        page.fill("#" + k, v)
    page.click(".dlg [data-a='1']")


def _said(page):  # noqa: F811
    page.wait_for_selector("#tkErr:not([hidden])")
    assert page.input_value("#tkPrompt") == "A long description of the work" and page.input_value("#tkName") == "Returns"
    return page.inner_text("#tkErr")


def _cancel(page):  # noqa: F811
    page.click(".dlg [data-a='0']")
    assert page.query_selector("#tkPrompt") is None


def test_a_refused_task_keeps_what_was_typed_and_says_why_in_the_window(app, tasks):  # noqa: F811
    """Found in use 10.2-h2: the window closed before the server answered, and name and description had to be typed again."""
    page = tasks  # noqa: F811
    _new(page, "once", tkAt="2020-01-01T09:00")
    page.evaluate("p => { window.pickProject = async () => ({picked: p}); }", app["work"])
    assert "already passed" in _said(page)
    if os.environ.get("B10_PICS"):
        page.screenshot(path=f"{os.environ['B10_PICS']}/task{'-ar' if ARABIC else ''}.png")
    page.fill("#tkAt", "")
    page.click(".dlg [data-a='1']")
    page.wait_for_function("() => $('#tkErr').textContent.includes('Give the date and time')")
    page.select_option("#tkFolder", "?")                                       # a folder picked before the refusal is kept too
    page.wait_for_function("() => $('#tkFolder').value !== '?'")
    page.select_option("#tkWhen", "cron")
    page.fill("#tkCron", "30 8 * *")
    page.click(".dlg [data-a='1']")
    page.wait_for_function("() => $('#tkErr').textContent.includes('five fields')")
    assert _tasks(app) == []
    page.fill("#tkCron", "30 8 * * 1-5")                                       # and it is taken after a refusal
    page.click(".dlg [data-a='1']")
    page.wait_for_selector("#tkPrompt", state="detached")
    page.wait_for_selector(".gcard.task")
    t, = _tasks(app)
    assert (t["cron"], t["folder"], t["prompt"]) == ("30 8 * * 1-5", app["work"], "A long description of the work")
    page.click(".gcard.task")                                                  # the same when a task is changed
    page.select_option("#tkWhen", "once")
    page.fill("#tkAt", "2020-01-01T09:00")
    page.click(".dlg [data-a='1']")
    assert "already passed" in _said(page) and _tasks(app)[0]["when"] == "cron"
    _cancel(page)
    page.click("[data-gtab='templates'], .gtabs button:nth-child(2)")
    page.click(".gcard.tpl")
    page.fill("#tkTime", "")
    page.click(".dlg [data-a='1']")
    page.wait_for_selector("#tkErr:not([hidden])")
    assert len(_tasks(app)) == 1 and page.errors == []


def test_a_value_the_app_would_change_is_asked_for_again(app, tasks):  # noqa: F811
    """5 minutes became 15, an emptied time 09:00 and -3 hours 0.1, each without a word."""
    page = tasks  # noqa: F811
    for when, fields, word in (("every", {"tkMin": "5"}, "15"), ("every", {"tkMin": ""}, "15"), ("every", {"tkMin": "20.5"}, "15"), ("weekly", {"tkTime": ""}, "time"), ("daily", {"tkSkip": "-3"}, "hours")):
        _new(page, when, **fields)
        said = _said(page)
        assert ARABIC or word in said, (when, fields, said)
        _cancel(page)
    assert _tasks(app) == []
    for when, fields, want in (("every", {"tkMin": "20"}, ("minutes", 20)), ("daily", {"tkSkip": "0.5"}, ("skip_if_missed_h", 0.5)), ("daily", {"tkSkip": "0"}, ("skip_if_missed_h", None))):
        _new(page, when, **fields)
        page.wait_for_selector("#tkPrompt", state="detached")
        assert _tasks(app)[-1][want[0]] == want[1], fields
    assert page.errors == []


def test_pressed_twice_closed_meanwhile_and_no_server(app, tasks):  # noqa: F811
    page = tasks  # noqa: F811
    held = []
    page.route("**/api/assistant", lambda r: held.append(r))
    _new(page, "daily")
    page.click(".dlg [data-a='1']")
    page.click(".dlg [data-a='1']")
    page.wait_for_timeout(200)
    assert len(held) == 1                                                      # pressed three times: asked once
    page.keyboard.press("Escape")                                              # closed while it is being saved: what came of it is said and shown
    assert page.query_selector("#tkPrompt") is None
    held.pop().continue_()
    page.wait_for_selector(".gcard.task")
    assert len(_tasks(app)) == 1
    page.unroute("**/api/assistant")
    page.route("**/api/assistant", lambda r: r.abort())                        # meshpool is gone
    _new(page, "daily")
    assert _said(page)
    page.unroute("**/api/assistant")
    page.click(".dlg [data-a='1']")
    page.wait_for_selector("#tkPrompt", state="detached")
    assert len(_tasks(app)) == 2
    page.evaluate("() => { runInsightAction({kind: 'schedule', payload: {name: 'Returns', prompt: 'A long description of the work', when: 'once'}}); }")      # the card in a chat
    page.click(".dlg [data-a='1']")
    assert "Give the date and time" in _said(page)
    page.select_option("#tkWhen", "daily")
    page.click(".dlg [data-a='1']")
    page.wait_for_selector("#tkPrompt", state="detached")
    page.wait_for_function("() => /Task created/.test(document.querySelector('#toast, .toast')?.innerText || '')")
    assert len(_tasks(app)) == 3 and page.errors == []


def test_a_task_whose_last_run_was_deleted_opens_the_task(app, tasks):  # noqa: F811
    """Found in use 10.2-h13 (a): the click opened an empty page, 'This chat is gone.'"""
    page = tasks  # noqa: F811
    cid = _chats(app, page, 1)[0]
    _new(page, "daily")
    page.wait_for_selector(".gcard.task")
    p = Path(app["log"]).parent / "mh" / "schedules.json"

    def last(tid, **more):
        p.write_text(json.dumps([{**_tasks(app)[0], "last_thread": tid, "last_run": 1.0, **more}]))
        page.evaluate("() => goPage('scheduled')")
        page.wait_for_timeout(400)
        page.click(".gcard.task")
        page.wait_for_function("() => $('#tkPrompt') || S.cur")
        if page.query_selector("#tkPrompt"):
            return page.input_value("#tkPrompt")
        return page.evaluate("S.cur.id")
    assert last("20260101-000000-gone") == "A long description of the work"
    _cancel(page)
    assert last(cid) == cid
    page.evaluate("async id => { await post(`/api/threads/${id}`, {action: 'archive'}); }", cid)
    assert last(cid) == cid                                                    # archived: still there
    now = {"id": "x", "when": "daily", "last_thread": "new", "lease": {"until": time.time() + 99}}
    assert hub._task_row(now, {}, {})["last_thread"] == "new"                     # running: its chat may not be listed yet
    assert page.errors == []
