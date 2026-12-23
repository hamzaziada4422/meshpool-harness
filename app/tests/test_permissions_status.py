"""Settings > Permissions reads the status without making macOS ask (0.0.47: opening the page listed Desktop, Documents
and Downloads, so macOS asked for all three and the page said "Loading" until someone answered). The macOS side is
faked, so this runs everywhere: a listing that waits stands for the question macOS shows."""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness.ui import desktop as D

NAMES = ("Desktop", "Documents", "Downloads")


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """This computer as a Mac: the three folders are there, nothing was asked, and the system checks answer at once."""
    home = tmp_path / "home"
    for n in NAMES:
        (home / n).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    (tmp_path / "mh").mkdir()
    monkeypatch.setattr(D, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(D, "_mac_ax", lambda prompt: True)
    monkeypatch.setattr(D, "_mac_screen", lambda request: False)
    monkeypatch.setattr(D, "_mac_disk", lambda: None)
    monkeypatch.setattr(D, "notify", lambda *a: None)
    opened = []
    monkeypatch.setattr(D.subprocess, "Popen", lambda cmd, **kw: opened.append(cmd))
    if hasattr(D, "_PROBES"):
        monkeypatch.setattr(D, "_PROBES", {})
    return SimpleNamespace(home=home, opened=opened)


@pytest.fixture
def touched(mac, monkeypatch):
    """Every way to list or open one of the protected folders, recorded."""
    seen = []

    def guard(owner, name):
        real = getattr(owner, name)

        def fn(p=".", *a, **k):
            if isinstance(p, (str, os.PathLike)) and any(str(p).startswith(str(mac.home / n)) for n in NAMES):
                seen.append((name, str(p)))
            return real(p, *a, **k)
        monkeypatch.setattr(owner, name, fn)
    for owner, name in ((os, "listdir"), (os, "scandir"), (os, "open"), (io, "open"), (Path, "iterdir")):
        guard(owner, name)
    return seen


def _row(r, pid="folders"):
    return next(x for x in r["rows"] if x["id"] == pid)


def _wait(cond, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_reading_the_status_never_touches_the_protected_folders(mac, touched):
    for _ in range(3):
        row = _row(D.permissions())
        assert row["state"] == "not_asked" and row["ok"] is None, row
    assert touched == [], touched


def test_allow_asks_and_the_answer_is_remembered(mac, touched):
    row = _row(D.request_permission("folders"))
    assert {Path(p).name for _, p in touched} == set(NAMES), touched       # this is what makes macOS ask
    assert row["ok"] is True and row["state"] == "allowed_before", row
    touched.clear()
    D._PROBES.clear()                                                       # the app was opened again
    assert _row(D.permissions())["ok"] is True
    assert touched == [], touched


def test_a_no_is_remembered_and_a_second_allow_opens_system_settings(mac, monkeypatch):
    real = Path.iterdir

    def refuse(self):
        if self.name == "Documents":
            raise PermissionError(1, "Operation not permitted")
        return real(self)
    monkeypatch.setattr(Path, "iterdir", refuse)
    row = _row(D.request_permission("folders"))
    assert row["ok"] is False and row["state"] == "denied" and mac.opened == [], (row, mac.opened)
    D.request_permission("folders")                                          # macOS does not ask a second time
    assert _wait(lambda: mac.opened) and "Privacy_FilesAndFolders" in mac.opened[0][1], mac.opened


@pytest.mark.parametrize("pid", ["folders", "all"])
def test_allow_does_not_wait_for_the_answer_and_the_row_follows_it(mac, monkeypatch, pid):
    answer, real = threading.Event(), Path.iterdir

    def waits(self):
        if self.name in NAMES:
            answer.wait(20)
        return real(self)
    monkeypatch.setattr(Path, "iterdir", waits)
    t0 = time.monotonic()
    r = D.request_permission(pid)
    assert time.monotonic() - t0 < 2, "the page waited for the answer"
    assert r["asking"] is True and _row(r)["state"] == "asking", r
    before = threading.active_count()
    for _ in range(4):                                                       # pressed again, page opened again
        D.request_permission(pid)
        assert _row(D.permissions())["state"] == "asking"
    assert threading.active_count() <= before, "threads piled up"
    answer.set()
    assert _wait(lambda: not D.permissions()["asking"])
    assert _row(D.permissions())["ok"] is True


def test_one_check_that_hangs_costs_its_own_row_only(mac, monkeypatch):
    never = threading.Event()
    try:
        monkeypatch.setattr(D, "_mac_screen", lambda request: never.wait(30))
        monkeypatch.setattr(D, "_mac_disk", lambda: never.wait(30))
        for n in range(4):
            t0 = time.monotonic()
            r = D.permissions()
            assert time.monotonic() - t0 < 2, "the page waited for a check that hangs"
            assert _row(r, "screen")["state"] == _row(r, "disk")["state"] == "failed", r
            assert _row(r, "accessibility")["state"] == "allowed", r
            if n == 0:
                before = threading.active_count()
        assert threading.active_count() <= before, "a hung check started a new thread on each open"
    finally:
        never.set()


def test_a_check_that_fails_says_so(mac, monkeypatch):
    monkeypatch.setattr(D, "_mac_ax", lambda prompt: 1 / 0)
    assert _row(D.permissions(), "accessibility")["state"] == "failed"


def test_a_damaged_answer_file_reads_as_not_asked(mac):
    D._folders_file().write_text("{not json")
    assert _row(D.permissions())["state"] == "not_asked"


# ---------------------------------------------------------------------------------------------------------- the page
pytest.importorskip("playwright.sync_api")
from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)

WHY = "Lets agents read and save files in these folders."


def _reply(state, ok, asking=False):
    rows = [{"id": "folders", "name": "Desktop, Documents and Downloads", "ok": ok, "state": state, "why": WHY},
            {"id": "screen", "name": "Screen Recording", "ok": None, "state": "failed", "why": "See the screen."}]
    return json.dumps({"platform": "darwin", "rows": rows, "note": "", "asking": asking})


def test_the_page_says_not_asked_yet_and_follows_the_answer_after_allow(page):  # noqa: F811
    asked, polls = [], []

    def perms(route, request):
        body = json.loads(request.post_data or "{}")
        if body.get("id"):
            asked.append(body["id"])
            out = _reply("asking", None, True)
        elif not asked:
            out = _reply("not_asked", None)
        else:
            polls.append(1)
            out = _reply("allowed_before", True)
        route.fulfill(status=200, content_type="application/json", body=out)
    page.route(re.compile(r"/api/permissions$"), perms)
    page.evaluate("() => openSettings('permissions')")
    row = "#permRows li:has([data-perm=folders])"
    page.wait_for_selector(row)
    assert "Not asked yet." in page.inner_text(row) and page.inner_text("[data-perm=folders]") == "Allow"
    assert "Could not check." in page.inner_text("#permRows li:nth-child(2)")
    page.click("[data-perm=folders]")
    page.wait_for_selector("#permRows li[data-state=asking]:has-text('Waiting for your answer')")
    page.wait_for_selector("#permRows li[data-state=allowed_before]:has-text('Allowed')", timeout=8000)
    assert asked == ["folders"], asked
    page.wait_for_timeout(2200)
    assert len(polls) == 1, "it kept asking after the answer"
    assert page.errors == [], page.errors


def test_a_remembered_yes_can_be_checked_again(page):  # noqa: F811
    """Access taken away in System Settings later: the page only knows the last answer, so the row must offer to ask."""
    asked = []

    def perms(route, request):
        one = json.loads(request.post_data or "{}").get("id")
        asked.append(one) if one else None
        out = _reply("denied", False) if asked else _reply("allowed_before", True)
        route.fulfill(status=200, content_type="application/json", body=out)
    page.route(re.compile(r"/api/permissions$"), perms)
    page.evaluate("() => openSettings('permissions')")
    page.wait_for_selector("#permRows li[data-state=allowed_before]")
    assert page.inner_text("[data-perm=folders]") == "Check again"
    page.click("[data-perm=folders]")
    page.wait_for_selector("#permRows li[data-state=denied]:has-text('Not allowed yet.')")
    assert asked == ["folders"] and page.inner_text("[data-perm=folders]") == "Allow"
