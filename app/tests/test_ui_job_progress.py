"""Task 2: how far is it, file by file, without a percentage. The card stands where the working line does, in the turn that began the job; stopped, it
stays with what is kept and the way to go on. The times come from finished jobs like this one on the same computer, and only from three on."""
from __future__ import annotations

import json
import re

import pytest

from tests.job_record import decision, file, write_job
from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("job_progress")
WAIT = "for i in $(seq 1 1200); do [ -e go ] && break; sleep 0.1; done; printf 'x' > model.xlsx"


def _files(**state) -> list[dict]:
    f = [file("f1", "document", "Credit memo", limit=2), file("f2", "deck", "Slide", limit=1), file("f3", "workbook", "Model")]
    for x in f:
        x.update(state.get(x["id"], {}))
    return f


def _start(rig, pg, name: str, **state) -> tuple:
    d = rig.folder(name)
    rig.new(pg, d)
    cid = rig.send(pg, rig.tools([rig.sh(WAIT)], "Memo, slide and model on Northfield."))
    pg.wait_for_selector("#working")
    write_job(rig.mh, cid, files=_files(**state), decisions=[decision("d1", "Lend the $40m?")])
    pg.click("[data-fold]")                                              # what it will make is read first (test_ui_job_sheet)
    pg.wait_for_selector("#jobNow")
    return d, cid


def _rows(pg) -> list[str]:
    return [re.sub(r"\s*\n\s*", " | ", t.strip()) for t in pg.locator("#jobNow li").evaluate_all("a => a.map(x => x.querySelector('.nm').innerText + '\\n' + x.querySelector('.rt').innerText)")]


def test_each_file_says_where_it_is(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "north", f3={"state": "making"})
        got = _rows(pg)
        assert got[0] == "Credit memo | After the workbook" and got[1] == "Slide | After the workbook" and got[2].startswith("Model | "), got
        assert "Not started" not in got[2] and pg.locator("#jobNow li .dot.run").count() == 1
        assert pg.inner_text("#jobNow header b") == "Working on 3 files" and "no time to go by" in pg.inner_text("#jobNow footer")
        assert pg.locator("#working").count() == 0 and "%" not in pg.inner_text("#jobNow")
        write_job(rig.mh, cid, files=_files(f3={"state": "made", "length": 4, "path": "model.xlsx"}, f1={"state": "making"}))
        pg.wait_for_function("() => /Done, 4 sheets/.test(document.querySelector('#jobNow')?.innerText || '')", timeout=15000)
        assert _rows(pg)[1] == "Slide | Not started"
        write_job(rig.mh, cid, files=_files(f1={"state": "made", "length": 2}, f2={"state": "made", "length": 1}, f3={"state": "made", "length": 4, "path": "model.xlsx"}))
        (d / "go").write_text("x")
        pg.wait_for_selector(".turnfoot", timeout=60000)
        pg.wait_for_selector("#jobNow", state="detached")
        assert pg.errors == []


def test_stopped_keeps_what_is_done_and_goes_on(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "south", f1={"state": "making"}, f3={"state": "made", "length": 4})
        pg.click("#jobNow button:has-text('Stop')")
        pg.wait_for_selector("#jobNow.off")
        assert _rows(pg) == ["Credit memo | Not finished", "Slide | Not started", "Model | Done and kept"], _rows(pg)
        assert pg.inner_text("#jobNow header b") == "Stopped" and pg.locator(".note:visible:has-text('Stopped.')").count() == 0
        pg.reload()                                                     # the same after the window is opened again
        pg.wait_for_function("() => S.booted")
        pg.evaluate("id => openThread(id)", cid)
        pg.wait_for_selector("#jobNow.off")
        (d / "go").write_text("x")
        pg.click("#jobNow button:has-text('Go on')")
        pg.wait_for_function("() => /Continue|Picking up/.test(document.querySelector('#col').innerText) && !document.querySelector('#jobNow.off')")
        assert pg.errors == []


def test_a_later_question_has_the_plain_working_line(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "west", f1={"state": "making"})
        write_job(rig.mh, cid, files=_files(f1={"state": "made"}, f2={"state": "made"}, f3={"state": "made"}))
        (d / "go").write_text("x")
        pg.wait_for_selector(".turnfoot", timeout=60000)
        pg.wait_for_function("() => S.cur.view.state === 'idle'")
        (d / "go").unlink()
        rig.send(pg, rig.tools([rig.sh(WAIT)], "Thanks. What is in it?"))
        pg.wait_for_selector("#working")
        pg.wait_for_timeout(1500)
        assert pg.locator("#jobNow").count() == 0
        (d / "go").write_text("x")
        pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=60000)
        assert pg.errors == []


def test_the_time_comes_from_three_jobs_like_it(rig):
    times = rig.mh / "runs" / "job_times.json"
    times.write_text(json.dumps({"deck+document+workbook": [540, 700, 840]}), "utf-8")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        d, cid = _start(rig, pg, "east", f1={"state": "making"})
        assert "Jobs like this one took 9 to 14 min here." in pg.inner_text("#jobNow footer")
        write_job(rig.mh, cid, files=_files(f1={"state": "made", "took": 60}, f2={"state": "made", "took": 60}, f3={"state": "made", "took": 60}))
        (d / "go").write_text("x")
        pg.wait_for_selector(".turnfoot", timeout=60000)
        pg.wait_for_timeout(500)
        assert json.loads(times.read_text("utf-8"))["deck+document+workbook"][-1] == 180 and pg.errors == []
