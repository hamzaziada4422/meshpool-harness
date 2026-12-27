"""The chat list, faults of the study of 23 December that were still there (docs/plan/finance/ux/old_faults.md): what
goes with a deleted chat is said first, and a job that a closed app cut off is marked in the list."""
from __future__ import annotations

import signal

import pytest

from tests.ui_rig import Rig, rig_fixture
from tests.uiwait import wait_js

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_chats")
ROW = "id => { const l = document.querySelector(`.th[data-id=\"${id}\"]`), d = l?.querySelector('.dot'); return l && {dot: d.className, says: d.getAttribute('aria-label') || ''}; }"


def _delete(pg, cid):
    pg.evaluate("id => { confirmDelete(id); }", cid)
    pg.wait_for_selector(".dlg")
    return pg.inner_text(".dlg p")


def test_delete_says_which_files_go_and_which_stay(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        cid = rig.say(pg, Rig.tools([Rig.sh("printf 'Month,Sales\\nJan,10\\n' > 'Shop sales.csv'")]))
        own = pg.evaluate("() => S.cur.view.workdir")
        said = _delete(pg, cid)
        assert "Shop sales.csv" in said and "deleted too" in said and "stay" not in said, said
        pg.click(".dlg [data-a='1']")
        pg.wait_for_selector("#toasts .toast >> text=Chat and 1 file deleted")
        pg.click("#toasts .toast >> text=Undo")
        wait_js(pg, "id => S.threads.some(t => t.id === id) && !S.pendingDelete.has(id)", cid)
        from pathlib import Path
        assert (Path(own) / "Shop sales.csv").is_file()

        real = rig.folder("Bakery")
        rig.new(pg, real)
        cid = rig.say(pg, Rig.tools([Rig.sh("printf 'x\\n' > prices.csv")]))
        said = _delete(pg, cid)
        assert "stay in the folder" in said and "Bakery" in said and "deleted too" not in said, said
        pg.click(".dlg [data-a='1']")
        pg.wait_for_selector("#toasts .toast >> text='Chat deleted'")
        assert (real / "prices.csv").is_file()

        rig.new(pg)
        cid = rig.say(pg, "hi there")
        said = _delete(pg, cid)
        assert "file" not in said, said                              # a chat without files says nothing about files
        assert pg.errors == []


@pytest.mark.parametrize("sig", [signal.SIGKILL, signal.SIGTERM])
def test_a_job_that_a_closed_app_cut_off_is_marked_until_it_is_opened(rig, sig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        done = rig.say(pg, "hi there")
        rig.new(pg)
        cut = rig.send(pg, Rig.tools([Rig.sh("sleep 50")], f"A slow job {sig}"))
        pg.wait_for_selector(".step, .work")
        pg.wait_for_timeout(1500)
        pg.context.browser.close()                                   # the window goes with the app
        rig.restart(sig)
        pg = rig.page(pw)
        pg.evaluate("() => { newThread(); }")
        row = wait_js(pg, ROW, cut)
        assert "wait" in row["dot"] and "closed" in row["says"], row
        assert "wait" not in pg.evaluate(ROW, done)["dot"]
        pg.click(f".th[data-id='{cut}']")
        pg.wait_for_selector("text=meshpool closed while this was running")
        pg.evaluate("() => { newThread(); }")
        wait_js(pg, "async id => { await loadThreads(); return !document.querySelector(`.th[data-id=\"${id}\"] .dot`).classList.contains('wait'); }", cut)
