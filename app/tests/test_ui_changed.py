"""Task 5: "what if" shows what it moved, before and now, in one table under the answer, and each input can be put back, or all of them. The table of an
earlier turn stays and can no longer be put back; a turn that changed no figure has none; it is there again after a restart."""
from __future__ import annotations

import pytest

from tests.job_record import figure, write_book
from tests.ui_rig import IDLE, rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("changed")
FIGS = [figure("Inputs!B4", "Interest rate", 0.09, "%", format="0%"), figure("Scenarios!C4", "Debt service cover", 1.35, "x", format="0.00", case="Base")]
MOVED = [{"id": "Scenarios!C4", "name": "Debt service cover", "case": "Base", "old": "1.31x", "new": "1.35x", "files": ["Memo.docx", "Slide.pptx"]}]
INPUTS = [{"id": "Inputs!B4", "name": "Interest rate", "old": "8%", "new": "9%"}, {"id": "Inputs!B3", "name": "Loan", "old": "$40m", "new": "$36m"}]
WORDS = [{"file": "Memo.docx", "place": "Page 1", "old": "Lend, with conditions.", "new": "Lend a smaller amount."}]


def _what_if(rig, pg, **change) -> str:
    n = pg.locator(".turnfoot").count()
    cid = rig.send(pg, rig.tools([rig.sh("sleep 3")], "What if the rate is 9%?"))
    pg.wait_for_selector("#working")
    pg.wait_for_timeout(800)
    write_book(rig.mh, cid, figures=FIGS, change={"inputs": INPUTS, "moved": MOVED, "words": WORDS, **change})
    pg.wait_for_function("n => document.querySelectorAll('.turnfoot').length > n", arg=n, timeout=60000)
    pg.wait_for_function(IDLE)
    return cid


def _rows(pg) -> list[str]:
    return [" | ".join(t.split()) for t in pg.locator(".wasnow >> nth=-1").locator("tr").all_inner_texts()]


def test_before_and_now_for_inputs_results_and_words(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _what_if(rig, pg)
        pg.wait_for_selector(".wasnow")
        t = "\n".join(_rows(pg)).replace(" | ", " ")
        assert "Before Now" in t and "Interest rate 8% 9% Put back" in t and "What moved with it, in Memo.docx, Slide.pptx" in t and "Debt service cover Base 1.31x 1.35x" in t and "Lend a smaller amount." in t, t
        assert pg.locator(".wasnow thead th[scope=col]").all_inner_texts() == ["Before", "Now"] * 2
        after = pg.evaluate("() => { const w = document.querySelector('.wasnow'), a = [...document.querySelectorAll('#col .msg-ai')].pop(), f = document.querySelector('.turnfoot'); return !!(a.compareDocumentPosition(w) & 4) && !!(w.compareDocumentPosition(f) & 4) }")
        assert after, "the table stands under the answer and over the line with the buttons"
        # the value that is there now leads to its cell
        pg.click(".wasnow .fg-n >> nth=0")
        assert "Inputs!B4" in pg.inner_text(".fg-pop")
        pg.keyboard.press("Escape")
        # put one input back: said in the chat, with the cell and the value it goes back to
        pg.fill("#input", "half a thought")
        pg.click("[data-back='Inputs!B4']")
        pg.wait_for_function("() => /Put this back: Interest rate \\(Inputs!B4\\) to 8%/.test([...document.querySelectorAll('.msg-user')].pop().innerText)")
        assert pg.input_value("#input") == "half a thought"
        pg.wait_for_function(IDLE)
        pg.wait_for_timeout(500)
        assert pg.locator(".wasnow").count() == 1, "a turn that changed no figure has no table"
        assert pg.errors == []


def test_only_the_last_change_can_be_put_back_and_it_is_there_after_a_restart(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        cid = _what_if(rig, pg)
        _what_if(rig, pg, inputs=[{**INPUTS[0], "old": "9%", "new": "10%"}, INPUTS[1]],
                 moved=[{**MOVED[0], "id": f"Scenarios!C{i}", "case": f"Case {i}"} for i in range(4, 13)])
        assert pg.locator(".wasnow").count() == 2 and pg.locator("[data-back]").count() == 2 and pg.locator("[data-all]").count() == 1
        rig.restart()
        pg = rig.page(pw)
        pg.evaluate("id => openThread(id)", cid)
        pg.wait_for_selector(".wasnow >> nth=1")
        assert pg.locator("[data-back]").count() == 2 and pg.locator(".wasnow .more:visible").count() == 0
        pg.click("[data-more]")
        assert pg.locator(".wasnow .more:visible").count() == 3
        pg.click("[data-all]")
        pg.wait_for_function("() => /Put everything back: Interest rate .*9%, Loan .*\\$40m/.test([...document.querySelectorAll('.msg-user')].pop().innerText)")
        assert pg.errors == []
