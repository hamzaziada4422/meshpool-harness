"""Found in use 10.2-h5, 1 January 2027: search said "Nothing matches" for a chat that is in the archive. Made-up chats, no network. B10_PICS=folder
keeps the picture; MH_TEST_UI_LANG=ar draws the Arabic page."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_search_by_meaning import _chat, _items  # noqa: E402
from test_search_daily import home  # noqa: E402,F401 - fixture
from test_ux018 import app, page, sync_api  # noqa: E402,F401 - fixtures

from meshpool_harness.ui import agent_api as A  # noqa: E402
from meshpool_harness.ui import hub as HUB  # noqa: E402

ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"


def _found(q, tab="all"):
    _items(q)                                                                  # read first
    return [(g["key"], [i["id"] for i in g["items"]]) for g in HUB.search(q, tab)["groups"]]


def test_a_chat_in_the_archive_is_found_when_nothing_else_is(home):  # noqa: F811
    now = time.time()
    _chat("c-open", "Trip", "x", "The ferry leaves at noon.", updated=now - 10 ** 6)
    _chat("c-old", "Oven repair", "Who mends the oven?", "The oven is mended by Fennimore.", archived=True)
    _chat("c-code", "Fennimore script", "Write it.", "Fennimore's hours, added up.", archived=True, kind="code", code_mode=True)
    _chat("c-secret", "Fennimore's pay", "x", "Fennimore gets a raise.", archived=True, incognito=True)
    _chat("c-gone", "Fennimore's leave", "x", "Fennimore is away in May.", archived=True, deleted=True, deleted_at=now)
    key, got = _found("Fennimore")[0]
    assert key == "archived" and sorted(got) == ["c-code", "c-old"]
    assert _found("Fennimore", "sessions") == [("archived", ["c-old"])]
    assert _found("Fennimore", "code") == [("archived", ["c-code"])]
    for tab in ("projects", "artifacts", "scheduled"):
        assert _found("Fennimore", tab) == []
    assert _found("zeppelin timetable") == []
    assert all(i["id"] != "c-old" for g in HUB.search("")["groups"] for i in g["items"])           # the list before anything is typed


def test_an_open_chat_comes_alone(home):  # noqa: F811
    """Also when the archived one has the very name that was typed: Enter opens the first row."""
    now = time.time()
    _chat("c-open", "Kitchen", "x", "The oven repair costs 140.", updated=now - 10 ** 6)
    _chat("c-old", "Oven repair", "Oven repair", "The oven repair is done.", updated=now, archived=True)
    assert _found("oven repair") == [("sessions", ["c-open"])]
    A.write_meta("c-old", archived=False)
    A.list_dirty()
    assert _found("oven repair")[0][1][0] == "c-old"


def test_the_hit_opens_on_the_page(app, page):  # noqa: F811
    sessions = Path(app["log"]).parent / "mh" / "runs" / "sessions" / "20261201-100000-oven"
    sessions.mkdir(parents=True)
    (sessions / "session.json").write_text(json.dumps({"id": sessions.name, "title": "Oven repair", "workdir": str(app["work"]), "updated": time.time(), "kind": "cowork", "harness": "meshpool-work",
                                                       "model": "m", "messages": [{"role": "user", "content": "Who mends the oven?"}, {"role": "assistant", "content": "Fennimore mends it."}]}), encoding="utf-8")
    (sessions / "meta.json").write_text(json.dumps({"kind": "cowork", "title": "Oven repair", "archived": True}), encoding="utf-8")
    page.reload()
    page.wait_for_selector("#input")
    # written behind the app's back: it keeps its list of chats for two seconds
    page.wait_for_function("() => api('/api/hub/search?q=Fennimore&tab=all').then(r => r.groups.some(g => g.key === 'archived'))", polling=300)
    page.evaluate("() => openSearch()")
    page.fill("#srchIn", "Fennimore")
    page.wait_for_selector("#srchList .sres[data-i]:has-text('Oven repair')")
    head = page.inner_text("#srchList .sgrp")
    assert head == ("المؤرشفة" if ARABIC else "Archived")
    if os.environ.get("B10_PICS"):
        page.screenshot(path=f"{os.environ['B10_PICS']}/archive{'-ar' if ARABIC else ''}.png")
    page.click("#srchList .sres[data-i]")
    page.wait_for_function("() => S.cur?.view?.title === 'Oven repair'")
    assert page.errors == []
