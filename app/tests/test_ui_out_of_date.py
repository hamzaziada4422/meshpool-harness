"""Task 6: the workbook was changed, also outside the app, and the memo still says the old figure. The chat says which input changed, which files are out
of date and offers to update them; the old figure is marked on its page; after the update nothing is out of date."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.job_record import figure, file, write_book, write_job
from tests.ui_rig import IDLE, rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("out_of_date")
FIGS = [figure("Inputs!B4", "Interest rate", 0.09, "%", format="0%"), figure("Scenarios!C4", "Debt service cover", 1.22, "x", format="0.00", case="Base")]
CHANGE = {"inputs": [{"id": "Inputs!B4", "name": "Interest rate", "old": "8%", "new": "9%"}], "words": [],
          "moved": [{"id": "Scenarios!C4", "name": "Debt service cover", "case": "Base", "old": "1.31x", "new": "1.22x", "files": ["memo.pdf"]}]}


def test_out_of_date_is_said_and_can_be_updated(rig):
    from reportlab.pdfgen.canvas import Canvas
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 860)
        rig.new(pg)
        cid = rig.say(pg, rig.tools([rig.sh("printf x > memo.pdf; printf x > model.xlsx")]))
        d = Canvas(str(Path(pg.evaluate("() => curRoot()")) / "memo.pdf"), pagesize=(600, 800))
        d.drawString(60, 700, "Cover is 1.31x in the base case.")
        d.save()
        write_job(rig.mh, cid, files=[file("f1", "document", "Credit memo", limit=2, path="memo.pdf", state="made", length=1)])
        used = [{"file": "memo.pdf", "where": "p1", "id": "Scenarios!C4", "text": "1.31x"}]
        write_book(rig.mh, cid, figures=FIGS, used=used)
        pg.evaluate("() => poll(S.cur)")
        assert pg.locator(".jobold").count() == 0 and "1 page, the limit is 2" in pg.inner_text(".pvcards")
        write_book(rig.mh, cid, change=CHANGE)
        pg.wait_for_selector(".jobold", timeout=30000)                             # by itself: nobody asked
        t = pg.inner_text(".jobold")
        assert "Interest rate is now 9% in the workbook." in t and "memo.pdf still says" in t and "1 figure differs" in t, t
        assert "Out of date" in pg.locator(".pvcards .pvcard").filter(has_text="memo").inner_text() and pg.locator(".pvcm small.stale").count() == 1
        pg.evaluate("() => { openPreview(curRoot(), 'memo.pdf'); }")
        pg.click(".fg-spot.old")
        pg.wait_for_selector(".fg-pop")
        assert "1.31x, out of date" in " ".join(pg.inner_text(".fg-pop").split()) and "1.22x" in pg.inner_text(".fg-v")
        pg.keyboard.press("Escape")
        pg.click(".jobold button")
        pg.wait_for_function("() => /up to date with the workbook: memo.pdf/.test([...document.querySelectorAll('.msg-user')].pop().innerText)")
        write_book(rig.mh, cid, used=[{**used[0], "text": "1.22x"}])
        pg.wait_for_function(IDLE)
        pg.wait_for_function("() => !document.querySelector('.jobold') && !document.querySelector('.pvcm small.stale')", timeout=30000)
        assert pg.errors == []
