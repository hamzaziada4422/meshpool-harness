"""Found in use, 1 January 2027, tenth round, on the page. Stand-ins, no network.
B10_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hunt_a7_page import CID, OPENED, chat  # noqa: E402,F401 - fixtures
from test_ux018 import _chats, _fake_chat, app, page, sync_api  # noqa: E402,F401 - fixtures

pytest.importorskip("playwright.sync_api")


def _mh(app):  # noqa: F811
    return Path(app["log"]).parent / "mh"


def _picture(page, name):  # noqa: F811
    if os.environ.get("B10_PICS"):
        page.screenshot(path=f"{os.environ['B10_PICS']}/{name}.png")


def _saved(page, act):  # noqa: F811
    with page.expect_download(timeout=20000) as d:
        act()
    return d.value.suggested_filename, Path(d.value.path()).read_bytes()


# ---------- saving what the page made ---------------------------------------------------------------------------------
def test_export_my_data_saves_the_zip_and_says_so_only_then(app, page):  # noqa: F811
    """Found in use 10.2-h6: 'Exported. Check your downloads.' stood there and no file came; 'Delete all chats' is right below it."""
    page.evaluate("() => openSettings('data')")
    page.wait_for_selector("#dExport")
    name, data = _saved(page, lambda: page.click("#dExport"))                                                 # no chat at all
    assert re.fullmatch(r"meshpool-export-\d{4}-\d\d-\d\d\.zip", name) and zipfile.ZipFile(io.BytesIO(data)).testzip() is None
    page.wait_for_selector("#dRes.ok")
    d = _mh(app) / "runs" / "sessions" / "20270101-000000-b10a"
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({"id": d.name, "title": "خبز / bread", "messages": []}))
    (_mh(app) / "projects/p_big").mkdir(parents=True)
    (_mh(app) / "projects/p_big/icon.bin").write_bytes(os.urandom(6_000_000))
    name, data = _saved(page, lambda: page.click("#dExport"))                                                 # some MB, every byte of it
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None and z.read("projects/p_big/icon.bin") == (_mh(app) / "projects/p_big/icon.bin").read_bytes()
    assert f"chats/{d.name}/session.json" in z.namelist()
    page.wait_for_selector("#dRes.ok")
    page.route("**/api/data", lambda r: r.fulfill(status=500, content_type="application/json", body='{"error": "The disk is full."}') if "export" in (r.request.post_data or "") else r.continue_())
    got = []
    page.on("download", lambda d: got.append(d))
    page.click("#dExport")
    page.wait_for_selector("#dRes.bad")
    assert page.inner_text("#dRes") == "The disk is full." and not got and page.is_enabled("#dExport") and page.errors == []


def test_log_saves_the_log_of_the_chat(app, page):  # noqa: F811
    """Found in use 10.2-h7: /log said 'not found'."""
    cid = _chats(app, page, 1)[0]
    empty = page.evaluate("async w => (await post('/api/agent', {workdir: w, kind: 'cowork', task: 'طلبات / orders'})).id", app["work"])
    for c, want in ((cid, "## Turn 1"), (empty, "")):
        page.evaluate("id => openThread(id)", c)
        page.wait_for_function("id => S.cur && S.cur.id === id && !S.cur.stage", arg=c)
        name, data = _saved(page, lambda: page.evaluate("() => runSlash('/log')"))
        assert name == f"Chat log {c}.md" and want in data.decode("utf-8") and data, c
    assert page.errors == []


def test_a_data_link_in_an_answer_still_does_nothing(page):  # noqa: F811
    _fake_chat(page)
    page.evaluate("() => { const a = document.createElement('a'); a.id = 'dl'; a.href = 'data:text/plain,x'; a.download = 'x.txt'; a.textContent = 'x'; document.querySelector('#col').append(a); }")
    got = []
    page.on("download", lambda d: got.append(d))
    page.click("#dl")
    page.wait_for_timeout(500)
    assert got == []


# ---------- the changed copy of an attached file ----------------------------------------------------------------------
def test_the_changed_copy_of_an_attachment_opens_from_the_answer(chat):  # noqa: F811
    """Found in use 10.1-h1: 'Brackley sales ledger (edited).xlsx' lay beside the attachment, and the link to it said 'was moved, renamed or deleted'."""
    page, runs, work, box = chat  # noqa: F811
    nfd = unicodedata.normalize("NFD", "Café (edited).csv")
    copies = ["Till report (edited).csv", "Till report (edited) (2).csv", "تقرير المبيعات (edited).csv", "Plan [v2] 50% (edited).csv", nfd]
    for n in copies:
        (box / n).write_text("a,b\n1,3\n", encoding="utf-8")
    other = box.parent / "chat-20261231-211731-ffff"
    other.mkdir(exist_ok=True)
    (other / "theirs (edited).csv").write_text("a\n")
    at = f"_uploads/chat-{CID}/"
    for n in copies[:4]:
        assert page.evaluate(OPENED, [f"It is in [the ledger](<{n}>).", ""]) == [runs, at + n], n
        assert page.evaluate(OPENED, [f"It is in [the ledger](<{box / n}>).", ""]) == [runs, at + n], n                # by its full path
    assert page.evaluate(OPENED, ["See [it](<Café (edited).csv>).", ""]) == [runs, at + nfd]                          # as a Mac writes it
    assert page.evaluate(OPENED, ["From [it](<Till report.csv>).", ""]) == [runs, at + "Till report.csv"]             # the original is still the attachment
    assert page.evaluate(OPENED, ["See [it](<theirs (edited).csv>).", ""]) == [work, "theirs (edited).csv"]           # never another chat's
    (box / copies[1]).unlink()
    assert page.evaluate(OPENED, [f"See [it](<{copies[1]}>).", ""]) == [work, copies[1]]                              # really gone: said as before
    (Path(work) / copies[0]).write_text("a,b\n7,7\n")
    assert page.evaluate(OPENED, [f"See [it](<{copies[0]}>).", ""]) == [work, copies[0]]                              # the folder's own file wins
    page.evaluate("t => { applyEv({type: 'assistant', text: t, i: 30}); S.cur.lastAi.querySelector('.flink').click(); }", f"See [it](<{copies[3]}>).")
    page.wait_for_function("() => document.querySelector('#pvName')?.textContent.includes('50% (edited)') && document.querySelector('#pvStage')?.innerText.includes('3')")
    with page.expect_response("**/api/fs/save_downloads") as r:                                                       # and it can be saved from there
        page.click("#pvDl")
    assert Path(r.value.json()["path"]).read_bytes() == b"a,b\n1,3\n"
    _picture(page, "copy")
    page.evaluate("() => { S.cur.id = 'another-chat'; }")
    assert page.evaluate(OPENED, [f"See [it](<{copies[3]}>).", ""]) == [work, copies[3]]
    assert page.errors == []
