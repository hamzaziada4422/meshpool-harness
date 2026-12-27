"""What a reply did to the files, and what Undo will do, are said as they are (docs/plan/finance/ux/old_faults.md)."""
from __future__ import annotations

import pytest

from tests.ui_rig import Rig, rig_fixture
from tests.uiwait import wait_js

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_undo")


def test_undo_names_every_file_and_the_open_panel_follows(rig):
    d = rig.folder("Lease desk")
    (d / "budget.csv").write_text("Item,Cost\nRent,100\n")
    (d / "lease.txt").write_text("Rent is 100.\n")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg, d)
        rig.say(pg, Rig.tools([Rig.sh("printf 'Item,Cost\\nRent,120\\n' > budget.csv; rm lease.txt; printf 'New\\n' > summary.md; printf 'x\\n' > notes.txt")]))
        foot = pg.inner_text("#col .turnfoot")
        assert "2 made, 1 changed, 1 deleted" in foot, foot
        assert not pg.locator(".pvmiss").count()
        (d / "notes.txt").write_text("mine now\n")
        pg.evaluate("() => { if (S.panel !== 'progress') togglePanel('progress'); }")
        wait_js(pg, "() => $('#pbody').innerText.includes('summary.md')")
        pg.click("#col [data-undo]")
        pg.wait_for_selector(".dlg li")
        said = [x.replace("\u2068", "").replace("\u2069", "") for x in pg.locator(".dlg li").all_inner_texts()]
        assert sorted(said) == ["budget.csv goes back to how it was before", "lease.txt comes back",
                                "notes.txt stays as it is, because it changed after this reply", "summary.md is removed"], said
        pg.click(".dlg [data-a='1']")
        wait_js(pg, "() => $('#col').innerText.includes('Undone.')")
        assert (d / "budget.csv").read_text().endswith("100\n") and (d / "lease.txt").is_file() and not (d / "summary.md").exists()
        assert (d / "notes.txt").read_text() == "mine now\n"
        wait_js(pg, "() => !$('#pbody').innerText.includes('summary.md')")
        assert pg.errors == []


def test_a_reply_that_deleted_one_of_its_own_files_keeps_its_undo_after_a_reload(rig):
    d = rig.folder("Drafts")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg, d)
        cid = rig.say(pg, Rig.tools([Rig.sh("printf 'a\\n' > memo.md; echo Saved memo.md"), Rig.sh("printf 'b\\n' > 'memo check.pdf'; echo Saved: 'memo check.pdf'"),
                                     Rig.sh("rm 'memo check.pdf'")]))
        assert pg.locator("#col [data-undo]").count() == 1
        pg.reload()
        pg.wait_for_function("() => typeof S === 'object' && S.booted")
        pg.evaluate("id => { openThread(id, false); }", cid)
        pg.wait_for_selector("#col .turnfoot")
        pg.wait_for_timeout(500)
        assert pg.locator("#col [data-undo]").count() == 1 and "1 file made" in pg.inner_text("#col .turnfoot")
