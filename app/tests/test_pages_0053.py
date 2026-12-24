"""Artifacts, Scheduled tasks and Plugins, by keyboard and in Arabic (six people, December 2026). A file's name is a
button that opens it; a task says how its last run ended and opens that run; where meshpool cannot run tasks while it is
closed, the page says so; services that sign in directly come before the ones that need an IT person.
Real app, no model; skipped where no Chromium starts."""
from __future__ import annotations

import re
import time

import pytest
from f1_support import App, new_page, shot, sync_api

PORT = {"en": 21082, "ar": 21083}
ARABIC = re.compile("[\u0600-\u06ff]")
NOW = time.time()
TASK = {"id": "t1", "name": "Prices", "prompt": "Check the prices.", "enabled": True, "status": "Active", "error": "", "invalid": "",
        "skipped": "", "running": False, "schedule": "every day at 19:01", "when": "daily", "time": "19:01", "day": "mon", "minutes": 60,
        "at": "", "next_run": NOW + 90000, "last_thread": "run-1", "kind": "code", "project": "", "folder": "", "unread": False}


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    app = App(tmp_path_factory.mktemp("pages"), PORT[request.param], None, base_url="http://127.0.0.1:9/v1",
              extra_env={"MH_UI_LANG": request.param})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        pg.lang = request.param
        yield pg
        b.close()
    app.stop()


def _go(page, name):
    page.evaluate("(n) => goPage(n)", name)
    page.wait_for_selector(".gal .gh")


def test_a_file_opens_with_the_keyboard(page):
    page.route("**/api/hub/artifacts", lambda r: r.fulfill(json={"types": {"Sheets": 1}, "artifacts": [
        {"id": "a1", "name": "prices.csv", "path": "prices.csv", "root": "/tmp/nowhere", "ext": "csv", "type": "Sheets", "tint": "green",
         "size": 9, "updated": NOW, "session_id": "s1", "session_title": "Prices", "project_id": "", "kind": "cowork", "mime": ""}]}))
    _go(page, "artifacts")
    name = page.wait_for_selector(".gcard.art button.gname")
    shot(page, f"artifacts-{page.lang}")
    page.evaluate("() => { window.opened = []; window.openPreview = openPreview = (r, p) => opened.push(p); }")
    assert "prices.csv" in name.get_attribute("aria-label") and name.get_attribute("aria-label") != "prices.csv"
    assert page.get_attribute(".gcard.art", "tabindex") is None
    for key in ("Enter", "Space"):
        name.press(key)
    page.click(".gcard.art .gth")
    assert page.evaluate("() => opened") == ["prices.csv"] * 3
    assert "own app" not in page.inner_text(".gbanner")
    if page.lang == "ar":
        assert ARABIC.search(page.inner_text(".gbanner")) and ARABIC.search(page.inner_text(".mkrow"))


def _tasks(page, *states):
    page.unroute("**/api/hub/scheduled")
    left = list(states)

    def answer(route):
        state = left.pop(0) if len(left) > 1 else left[0]
        route.fulfill(json={"templates": [], "problem": "", "tasks": [dict(TASK, last={"at": NOW - 5, "state": state, "chat": "run-1"})]})
    page.route("**/api/hub/scheduled", answer)


@pytest.mark.parametrize("state, en, ar", [("done", "done", "اكتمل"), ("could not finish", "could not finish", "لم يكتمل"), ("needs you", "needs you", "بانتظارك")])
def test_the_last_run_is_one_line_that_opens_it(page, state, en, ar):
    page.unroute("**/api/scheduler")
    page.route("**/api/scheduler", lambda r: r.fulfill(json={"available": False, "installed": False}))
    _tasks(page, state)
    _go(page, "scheduled")
    line = page.wait_for_selector(".gcard.task .lastrun")
    page.wait_for_selector("#closedApp")
    shot(page, f"scheduled-{page.lang}-{en.split()[0]}")
    said = re.sub("[\u2066-\u2069]", "", line.inner_text())
    assert re.fullmatch((r"Last run (today|yesterday) \d\d:\d\d: " + en) if page.lang == "en" else (r"آخر تشغيل \S+ \d\d:\d\d: " + ar), said), said
    assert page.inner_text("#closedApp") == ("Tasks run only while meshpool is open." if page.lang == "en" else "تعمل المهام فقط عندما يكون meshpool مفتوحًا.")
    assert not page.query_selector("#closedApp input")
    page.evaluate("() => { window.opened = []; window.openThread = openThread = id => opened.push(id); }")
    line.press("Enter")
    assert page.evaluate("() => opened") == ["run-1"]


def test_a_running_task_changes_its_line_by_itself_and_keeps_the_keyboard(page):
    _tasks(page, "running", "done")
    _go(page, "scheduled")
    page.focus(".gcard.task .more")
    page.wait_for_function("() => /done|اكتمل/.test(document.querySelector('.lastrun')?.textContent || '')", timeout=15000)
    assert page.evaluate("() => document.activeElement.matches('.gcard.task .more')")
    page.unroute("**/api/hub/scheduled")


def test_services_that_sign_in_directly_come_first(page):
    _go(page, "plugins")
    page.wait_for_selector("[data-conn='google-gmail']", timeout=20000)
    page.locator("[data-conn='google-gmail']").scroll_into_view_if_needed()
    shot(page, f"plugins-{page.lang}")
    ids = page.eval_on_selector_all("[data-conn]", "l => l.map(x => x.dataset.conn)")
    assert ids[0] == "microsoft-365" or ids.index("microsoft-365") < ids.index("google-gmail"), ids
    mark = "يحتاج إلى إعداد" if page.lang == "ar" else "Needs setup by your IT person"
    for i in ("google-gmail", "google-calendar", "google-drive"):
        assert ids.index("notion") < ids.index(i) and mark in page.inner_text(f"[data-conn='{i}']")
    assert mark not in page.inner_text("[data-conn='notion']") and "few clicks" not in page.inner_text("#plBody")
    assert "Notion" in page.get_attribute("[data-conn='notion']", "aria-label")
    if page.lang == "ar":
        bare = [t for t in page.eval_on_selector_all("[data-conn] small", "l => l.map(x => x.textContent)") if not ARABIC.search(t)]
        assert not bare, bare
    assert not page.errors
