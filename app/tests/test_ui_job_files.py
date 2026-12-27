"""Task 3: the files are ready and inside their limits. The card of a file says how long it is and how long it may be, in the order the files
were asked for; a longer one says by how much, with the two things to do about it; one that was not made has a card too."""
from __future__ import annotations

import re

import pytest

from tests.job_record import file, read_job, write_job
from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("job_files")
MAKE = "printf 'x' > memo.docx; printf 'x' > slide.pptx; printf 'x' > model.xlsx"


def _made(rig, pg, **over) -> str:
    rig.new(pg)
    cid = rig.say(pg, rig.tools([rig.sh(MAKE)]))
    f = [file("f1", "document", "Credit memo", limit=2, path="memo.docx", state="made", length=2),
         file("f2", "deck", "Slide", limit=1, path="slide.pptx", state="made", length=1),
         file("f3", "workbook", "Model", path="model.xlsx", state="made", length=4)]
    for k, v in over.items():
        next(x for x in f if x["id"] == k).update(v)
    write_job(rig.mh, cid, files=f)
    pg.evaluate("() => poll(S.cur)")
    return cid


def _cards(pg) -> list[str]:
    return [re.sub(r"\s*\n\s*", " | ", t.strip()) for t in pg.locator(".pvcards .pvcard .pvcm").all_inner_texts()]


def test_the_cards_say_the_length_and_keep_the_order_asked_for(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        _made(rig, pg)
        pg.wait_for_function("() => /the limit is 2/.test(document.querySelector('.pvcards')?.innerText || '')")
        got = _cards(pg)
        assert [c.split(" | ")[1] for c in got] == ["2 pages, the limit is 2", "1 slide, the limit is 1", "4 sheets"], got
        assert [c.split(" | ")[0].split(".")[0] for c in got] == ["memo", "slide", "model"], got
        assert pg.locator(".jobover").count() == 0 and pg.errors == []


def test_a_chat_without_a_sheet_looks_as_before(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, rig.tools([rig.sh(MAKE)]))
        got = _cards(pg)
        assert len(got) == 3 and all("limit" not in c and "." in c.split(" | ")[1] for c in got), got
        assert pg.evaluate("() => S.cur.view.job") is None and pg.errors == []


def test_too_long_can_be_cut_or_allowed(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        cid = _made(rig, pg, f1={"length": 3})
        pg.wait_for_selector(".jobover")
        assert "3 pages, 1 over the limit" in _cards(pg)[0]
        assert "Credit memo is 1 page over your limit." in pg.inner_text(".jobover")
        pg.click(".jobover button:has-text('Allow 3 pages')")
        pg.wait_for_selector(".jobover", state="detached")
        assert "3 pages, the limit is 3" in _cards(pg)[0]
        assert read_job(rig.mh, cid)["files"][0]["limit"] == 3
        write_job(rig.mh, cid, files=[dict(read_job(rig.mh, cid)["files"][0], limit=2), *read_job(rig.mh, cid)["files"][1:]])
        pg.evaluate("() => poll(S.cur)")
        pg.wait_for_selector(".jobover")
        pg.click(".jobover button:has-text('Cut it to 2 pages')")
        pg.wait_for_function("() => [...document.querySelectorAll('.msg-user')].some(x => /Cut .*memo.docx.* to 2 pages/.test(x.innerText))")
        assert pg.errors == []


def test_a_file_that_was_not_made_has_a_card_and_a_reason(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        cid = _made(rig, pg, f2={"state": "failed", "path": "", "length": None, "why": "connection"})
        pg.wait_for_selector(".pvcard.none")
        assert _cards(pg)[1] == "Slide | Not made"
        said = pg.inner_text(".jobfail")
        assert "Slide was not made, because the connection was lost." in said and "model stopped" not in said, said
        pg.click(".jobfail button:has-text('Make it')")
        pg.wait_for_function("() => [...document.querySelectorAll('.msg-user')].some(x => /Make the file that is still missing: Slide/.test(x.innerText))")
        assert read_job(rig.mh, cid)["files"][1]["state"] in ("asked", "failed") and pg.errors == []
