"""The check-in after ten minutes without an answer, in the page of the real app, in English and in Arabic: the card says what was tried and what is
in the way, the work goes on under it, each choice does its part, and a page that is loaded again shows the same card."""
from __future__ import annotations

import json
import re

import pytest

from f1_support import App, new_page, shot, sync_api
from test_arabic_main_path_0052 import _left, _port
from test_stop_now import UI
from test_stop_now_page import HANGS
from test_ws09_turns import wait_for

SOON = HANGS + """
try:
    from meshpool_harness.agent import check_in
    check_in.AFTER_S, check_in.AGAIN_S = 4, 6
except ImportError:
    pass
"""
ASK = {"en": "read the pdf, then change cell B4 in plan.xlsx to 120", "ar": "read the pdf ثم عدّل الخلية B4 في plan.xlsx إلى 120"}
CARD = "#col .checkin"


@pytest.fixture(scope="module", params=["en", "ar"])
def running(request, tmp_path_factory):
    from openpyxl import Workbook
    tmp = tmp_path_factory.mktemp("checkin")
    (tmp / "first").mkdir()
    (tmp / "first" / "sitecustomize.py").write_text(SOON)
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param, "MH_AGENT_PERMISSIONS": "skip", "MH_STALL_S": "120"},
              pythonpath_first=tmp / "first")
    proj = tmp / ("مجلد العمل" if request.param == "ar" else "work folder")
    proj.mkdir()
    (proj / "report.pdf").write_bytes(b"%PDF-1.4 /Type /Page ")
    Workbook().save(proj / "plan.xlsx")
    (proj / "plan.xlsx").rename(proj / ".plan.xlsx.icloud")      # the name is there, the file is in the cloud
    app.api("/api/projects", {"action": "add", "path": str(proj)})
    yield app, proj, request.param
    app.stop()


def _open(pg, n):
    pg.wait_for_function("n => $$('#col .checkin').length === n && $$('#col .checkin')[n - 1].querySelector('.row button')", arg=n, timeout=50000)
    pg.evaluate("() => { const c = document.querySelector('#conv'); if (c) c.scrollTop = c.scrollHeight; }")


def test_the_card_and_its_choices(running):
    from openpyxl import Workbook
    app, proj, lang = running
    said = json.loads((UI / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        asked = []
        pg.on("request", lambda r: asked.append(r.post_data_json) if r.url.endswith("/checkin") else None)
        pg.evaluate("d => { $('#onb') && ($('#onb').hidden = true); S.draft.project = d; }", str(proj))
        pg.fill("#input", ASK[lang])
        pg.click("#sendBtn")
        _open(pg, 1)
        text = pg.inner_text(CARD)
        assert "plan.xlsx" in text and all(said[f"checkin.{k}"] in text for k in ("keep", "have", "stop"))
        assert said["checkin.in_cloud"].split("{name}")[1].strip()[:20] in text
        assert pg.evaluate("() => S.cur.view.state") == "working"
        if lang == "ar":
            assert not _left([text.replace("plan.xlsx", "").replace("Word", "").replace("Excel", "")]), text
        assert not pg.query_selector(f"{CARD} .flink")            # nothing is saved, so there is nothing to open
        assert not re.search(r"[—–]|checkin\.|undefined|\{", text), text
        shot(pg, f"check-in-{lang}-1-card")
        pg.set_viewport_size({"width": 390, "height": 844})
        assert pg.evaluate("() => { const c = document.querySelector('#col .checkin'); return c.scrollWidth <= c.clientWidth + 1; }")
        shot(pg, f"check-in-{lang}-2-narrow")
        pg.set_viewport_size({"width": 1440, "height": 900})
        chat = "/api/agent/" + pg.evaluate("() => S.cur.id")
        first = [e for e in app.api(chat + "?since=0")["events"] if e["type"] == "checkin"][0]["id"]

        pg.reload()                                              # the same card, still open
        pg.wait_for_function("() => typeof S !== 'undefined' && S.booted", timeout=20000)
        pg.evaluate("id => { $('#onb') && ($('#onb').hidden = true); openThread(id); }", chat.rsplit("/", 1)[1])
        _open(pg, 1)
        pg.click(f'{CARD} [data-ci="keep"]')
        pg.wait_for_function("() => !document.querySelector('#col .checkin .row')", timeout=5000)
        assert said["checkin.kept"] in pg.inner_text(CARD) and asked[-1] == {"id": first, "choice": "keep"}
        assert pg.evaluate("() => S.cur.view.state") == "working"

        _open(pg, 2)                                             # after the longer time, once more
        pg.locator(f'{CARD} [data-ci="have"]:visible').click()
        (proj / "answers").write_text("")                        # the step it was in ends
        pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=30000)
        assert said["checkin.asked"] in pg.inner_text("#col") and not pg.query_selector(f"{CARD} .row")
        evs = app.api(chat + "?since=0")["events"]
        assert not [e for e in evs if e["type"] == "interrupted"]
        assert [e for e in evs if e["type"] == "assistant"][-1]["text"].strip()
        pg.evaluate("""() => applyEv({type: 'stopped_part', job: 'copy-0a1b2c3d', what: 'plan.xlsx', copy: true})""")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { const c = document.querySelector('#conv'); if (c) c.scrollTop = c.scrollHeight; }")
        assert said["checkin.copy"].split("{name}")[1].strip()[:20] in pg.inner_text("#col")
        assert not re.search("in your folder|في مجلدك", said["checkin.copy"])       # the same copy may be in dist, or in another folder of the chat
        shot(pg, f"check-in-{lang}-3-answer")

        (proj / "answers").unlink()                              # and once more, to stop it
        pg.fill("#input", ASK[lang])
        pg.click("#sendBtn")
        _open(pg, 3)
        pg.locator(f'{CARD} [data-ci="stop"]:visible').click()
        (proj / "answers").write_text("")
        wait_for(lambda: [e for e in app.api(chat + "?since=0")["events"] if e["type"] == "interrupted"], 20, "the stop")
        pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=8000)
        assert said["checkin.stopped"] in pg.inner_text("#col")
        shot(pg, f"check-in-{lang}-4-stopped")

        Workbook().save(proj / "Q3 rows.xlsx")                   # a file is saved and work goes on: named, and it opens
        pg.evaluate("""() => { applyEv({type: 'checkin', id: 'ci-0a1b2c3d', mins: 10, tried: [], blocked: '', file: 'Q3 rows.xlsx', path: 'Q3 rows.xlsx'});
            const c = document.querySelector('#conv'); if (c) c.scrollTop = c.scrollHeight; }""")
        card = pg.locator(CARD).last
        assert said["checkin.tried"] not in card.inner_text()        # no head over an empty list
        assert "Q3 rows.xlsx" in card.inner_text() and card.locator(".flink").inner_text().strip() == said["checkin.show"]
        shot(pg, f"check-in-{lang}-5-saved")
        card.locator(".flink").click()
        pg.wait_for_function("() => document.querySelector('#app.pvopen') && document.querySelector('#pvName').textContent === 'Q3 rows.xlsx'", timeout=8000)
        assert not pg.errors
        b.close()
