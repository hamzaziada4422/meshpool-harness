"""Task 1: what will be made, seen and changed before and during the work. The card stands under the message that began the job, folds by itself
once it was there to read, and never while somebody uses it."""
from __future__ import annotations

import pytest

from tests.job_record import decision, file, read_job, write_job
from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("job_sheet")
WAIT = "for i in $(seq 1 1200); do [ -e go ] && break; sleep 0.1; done"
SHEET = dict(
    files=[file("f1", "document", "Credit memo", limit=2), file("f2", "deck", "Slide", limit=1), file("f3", "workbook", "Model", state="making")],
    decisions=[decision("d1", "Lend the $40m to Northfield?"), decision("d2", "What should the lender ask for first?")],
    dropped=[{"what": "Credit memo: 4 pages", "why": "your message says 2", "source": "brief.docx", "quote": "four pages"}],
    assumed=[{"what": "Repayment", "value": "equal payments over 25 years", "why": "not in your files"}, {"what": "Currency", "value": "US dollars", "why": "the brief uses $"},
             {"what": "Start date", "value": "1 January 2027", "why": "not in your files"}])


def _start(rig, pg, name: str, **sheet) -> tuple:
    d = rig.folder(name)
    rig.new(pg, d)
    cid = rig.send(pg, rig.tools([rig.sh(WAIT)], "Memo, slide and model on Northfield for tomorrow's committee."))
    pg.wait_for_selector("#working")
    write_job(rig.mh, cid, **{**SHEET, **sheet})
    return d, cid


def _end(d, pg):
    (d / "go").write_text("x")
    pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=60000)


def test_it_shows_all_of_it_and_fits_a_low_window(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 760)
        d, _ = _start(rig, pg, "fits")
        pg.wait_for_selector(".sheet")
        words = pg.inner_text(".sheet")
        for w in ("Credit memo", "2 pages at most", "1 slide at most", "No limit", "Questions it will answer", "Lend the $40m to Northfield?", "Credit memo: 4 pages",
                  "Not used: your message says 2", "Repayment: equal payments over 25 years", "2 more"):
            assert w in words, (w, words)
        assert "Start date" not in words
        box, comp = pg.locator(".sheet").bounding_box(), pg.locator(".composer").bounding_box()
        assert box["y"] >= 44 and box["y"] + box["height"] <= comp["y"], (box, comp)
        assert pg.evaluate("() => getComputedStyle(document.querySelector('.sheet .pen')).opacity") == "0"
        pg.click(".sheet [data-more]")
        assert "Start date" in pg.inner_text(".sheet")
        _end(d, pg)
        assert pg.errors == []


def test_a_line_is_changed_with_the_keyboard_while_it_works(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "keys")
        pg.focus(".sheet [data-line=ff1]")
        assert pg.evaluate("() => document.activeElement.getAttribute('aria-label')") == "Change: Credit memo"
        pg.keyboard.press("Enter")
        pg.wait_for_selector(".sheet .edit")
        assert pg.evaluate("() => document.activeElement.dataset.e") == "limit"
        pg.keyboard.press("Escape")                                       # leaves the line; the work goes on
        assert pg.locator(".sheet .edit").count() == 0 and pg.evaluate("() => document.activeElement.dataset.line") == "ff1"
        pg.wait_for_timeout(600)
        assert pg.evaluate("() => S.cur.view.state") == "working"
        pg.keyboard.press("Enter")
        pg.keyboard.type("1")
        pg.keyboard.press("Enter")
        pg.wait_for_function("() => /1 page at most/.test(document.querySelector('.sheet').innerText)")
        assert "Changed. The work follows it." in pg.inner_text(".sheet header")
        assert read_job(rig.mh, cid)["files"][0]["limit"] == 1
        assert "[meshpool" not in pg.inner_text("#col") and pg.locator(".msg-user").count() == 1      # the agent hears of it, the chat does not show it as said
        pg.click(".sheet [data-fold]")
        pg.wait_for_selector("#jobNow")                                   # still the same job
        _end(d, pg)
        assert "Credit memo, at most 1 page (it was: Credit memo, at most 2 pages)" in (rig.mh / "runs" / "sessions" / cid / "session.json").read_text("utf-8")       # the agent read it
        assert pg.errors == []


def test_leave_out_put_back_add_and_settle(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "lines")
        pg.click(".sheet [data-line=ff2]")
        pg.click(".sheet [data-drop]")
        pg.wait_for_selector(".sheet [data-undrop]")
        assert read_job(rig.mh, cid)["files"][1]["state"] == "dropped" and "Slide is left out." in pg.inner_text(".sheet header")
        assert pg.locator(".sheet [data-line=ff2]").count() == 0
        pg.click(".sheet [data-undrop]")
        pg.wait_for_selector(".sheet [data-line=ff2]")
        assert read_job(rig.mh, cid)["files"][1]["state"] == "asked" and all(x["why"] != "the person took it back" for x in read_job(rig.mh, cid)["dropped"])
        pg.click(".sheet footer [data-line='+f']")
        pg.fill(".sheet [data-e=what]", "Email to the borrower")
        pg.fill(".sheet [data-e=limit]", "150")
        pg.select_option(".sheet [data-e=kind]", "email")
        pg.click(".sheet [type=submit]")
        pg.wait_for_function("() => /150 words at most/.test(document.querySelector('.sheet').innerText)")
        pg.click(".sheet [data-line=a0]")
        pg.fill(".sheet [data-e=what]", "interest only for 2 years")
        pg.click(".sheet [type=submit]")
        pg.wait_for_function("() => !/Repayment/.test(document.querySelector('.sheet').innerText)")
        j = read_job(rig.mh, cid)
        assert j["terms"][-1]["value"] == "interest only for 2 years" and [a["what"] for a in j["assumed"]] == ["Currency", "Start date"]
        _end(d, pg)
        assert pg.errors == []


def test_it_folds_by_itself_but_not_in_use(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "folds")
        pg.wait_for_selector(".sheet")
        assert pg.locator("#jobNow").count() == 0 and pg.locator("#working").count() == 1       # one thing at a time
        pg.focus(".sheet [data-line=ff1]")
        pg.evaluate("() => { document.querySelector('.jobat')._until = Date.now() - 1 }")
        pg.wait_for_timeout(1500)
        assert pg.locator(".sheet").count() == 1
        pg.focus("#input")
        pg.mouse.move(5, 5)
        pg.wait_for_selector(".jobline")
        assert pg.inner_text(".jobline") == "3 files and 2 questions, as you asked" and pg.locator("#jobNow").count() == 1
        pg.click(".jobline")
        pg.wait_for_selector(".sheet")
        pg.click(".sheet [data-fold]")
        assert pg.evaluate("() => document.activeElement.className") == "jobline"
        _end(d, pg)
        pg.reload()                                                       # later it is one line, in its place
        pg.wait_for_function("() => S.booted")
        pg.evaluate("id => openThread(id)", cid)
        pg.wait_for_selector(".msg-user + .jobat .jobline")
        assert pg.locator(".sheet").count() == 0 and pg.errors == []


def test_one_file_with_nothing_to_decide_has_no_card(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, _ = _start(rig, pg, "one", files=SHEET["files"][:1], decisions=[], assumed=[], dropped=[])
        pg.wait_for_function("() => S.cur.view.job", timeout=15000)
        pg.wait_for_timeout(1000)
        assert pg.locator(".sheet:visible, .jobline:visible, #jobNow").count() == 0 and pg.locator("#working").count() == 1
        _end(d, pg)
        assert pg.errors == []
