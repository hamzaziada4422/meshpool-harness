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


def test_the_first_message_of_a_chat_goes_again_when_its_answer_was_lost(rig, page, tmp_path):
    _with_file(page, tmp_path, "ledger.csv")
    lost = []

    def lose(route):
        if lost:
            route.continue_()
        else:
            lost.append(1)
            route.fetch()
            route.abort()
    page.route("**/send", lose)
    page.fill("#input", "Read the ledger")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length && S.attachments.length && document.querySelector('#input').value", timeout=20000)
    page.press("#input", "Enter")
    page.wait_for_timeout(4000)
    assert "no longer has" not in _said(page)
