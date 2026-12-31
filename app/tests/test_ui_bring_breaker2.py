"""Review round 2, in the running page: ways to leave a chat with a file in the box, and an answer lost on the first message."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bring_uploads import SEEN, _attach, _pick, _said, _until, _uploads  # noqa: E402
from ui_rig import rig_fixture  # noqa: E402

rig = rig_fixture("bringbr2")


@pytest.fixture()
def page(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        pg.evaluate(SEEN)
        yield pg
        pg.context.browser.close()


def _with_file(page, tmp_path, name):
    (tmp_path / name).write_text("a,b\n1,2\n")
    _pick(page, [tmp_path / name])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=20000)


def test_a_page_opened_with_a_file_in_the_box_says_it_was_not_sent(rig, page, tmp_path):
    """New chat says so since round 1. The Memory page empties the box too, in silence, and the copy stays."""
    before = _uploads(rig)
    _with_file(page, tmp_path, "plan.csv")
    page.evaluate("goPage('memory')")
    page.wait_for_timeout(1500)
    kept = page.evaluate("S.attachments.length")
    assert kept or ("plan.csv" in _said(page) and _until(lambda: _uploads(rig) == before))


@pytest.mark.parametrize("names", [["plan.csv"], ["plan.csv", "staff.csv"]])
def test_a_project_opened_with_files_in_the_box_says_so_too(rig, page, tmp_path, names):
    """The words fit what was done: nobody started a new chat."""
    before = _uploads(rig)
    pid = page.evaluate("async () => { const r = await post('/api/pj', {action: 'create', name: 'Loans'}); await loadPj(); return r.id || r.project?.id || S.pj[0].id; }")
    for n in names:
        (tmp_path / n).write_text("a,b\n1,2\n")
    _pick(page, [tmp_path / n for n in names])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=20000)
    page.evaluate("pid => openProject(pid)", pid)
    page.wait_for_function("() => window.__toasts.length", timeout=10000)
    said = _said(page)
    assert all(n in said for n in names) and "new chat" not in said and "left the message" in said
    assert _until(lambda: _uploads(rig) == before)


def test_a_page_opened_with_an_empty_box_says_nothing(rig, page):
    page.evaluate("goPage('memory')")
    page.wait_for_timeout(500)
    assert not page.evaluate("window.__toasts.length")


def _lose_the_first(page, reach=True):
    """The answer to the first message is lost: after it reached meshpool, or before."""
    lost = []

    def lose(route):
        if lost:
            return route.continue_()
        lost.append(1)
        if reach:
            route.fetch()
        route.abort()
    page.route("**/send", lose)


@pytest.mark.parametrize("quick", [True, False])
def test_a_first_message_whose_answer_was_lost_is_shown_and_not_sent_twice(rig, page, tmp_path, quick):
    """meshpool had the message; the page made another chat for it, without the file, and said "no longer has"."""
    name = f"ledger{int(quick)}.csv"
    _with_file(page, tmp_path, name)
    _lose_the_first(page)
    page.fill("#input", "Read the ledger")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length", timeout=20000)
    if quick:                                         # Send again at once, before the page knows
        page.press("#input", "Enter")
    page.wait_for_function("() => S.cur && !S.unsent && !S.attachments.length && !document.querySelector('#input').value", timeout=20000)
    page.wait_for_function("n => document.querySelector('#col').textContent.includes(n)", arg=name, timeout=20000)
    assert "no longer has" not in _said(page) and "did go" in _said(page)
    page.wait_for_timeout(1500)
    assert page.evaluate("document.querySelectorAll('#col .msg-user').length") == 1 and not page.input_value("#input")
    page.evaluate("newThread()")
    assert not page.input_value("#input"), "not kept as a draft of the next chat either"


def test_words_typed_since_stay_in_the_box(rig, page, tmp_path):
    _with_file(page, tmp_path, "ledger2.csv")
    _lose_the_first(page)
    page.evaluate("() => { const real = window.api; window.api = async (p, ...a) => { if (/threads\\/.*/.test(p) && (a[0]?.body || '').includes('discard')) { document.querySelector('#input').value += ' and the notes'; } return real(p, ...a); }; }")
    page.fill("#input", "Read the ledger")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.some(t => /did go/.test(t.text || t))", timeout=20000)
    assert page.input_value("#input") == "Read the ledger and the notes" and not page.evaluate("S.attachments.length")


def test_a_first_message_that_did_not_arrive_goes_when_sent_again(rig, page, tmp_path):
    _with_file(page, tmp_path, "ledger3.csv")
    _lose_the_first(page, reach=False)
    page.fill("#input", "Read the ledger")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length && S.attachments.length && document.querySelector('#input').value", timeout=20000)
    page.press("#input", "Enter")
    page.wait_for_function("() => S.cur && document.querySelector('#col').textContent.includes('ledger3.csv') && !S.attachments.length", timeout=20000)
    assert "no longer has" not in _said(page) and "did go" not in _said(page)
