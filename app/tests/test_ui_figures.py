"""Task 4: from a figure in the reply or on a page to its cell. The card stands beside the sentence it explains, never over it; the cell opens and is
the selected one; everything works with the keyboard; a chat without a figure book has no marks."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.job_record import figure, write_book
from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("figures")
FIGS = [figure("Sales!B4", "Revenue", 4.2, "$M", format="0.0", case="Base", date="Q3", made_from=[{"name": "North", "text": "$1.9M"}, {"name": "South", "text": "$2.3M"}]),
        figure("Sales!B9", "Growth", 0.12, "%", format="0%", **{"from": "reported"}, source="Board pack, page 3"),
        figure("Inputs!C40", "Churn", 0.021, "%", format="0.0%", **{"from": "assumed"})]
USED = [{"file": "memo.pdf", "where": "p1", "id": "Sales!B4", "text": "$4.2M"}, {"file": "memo.pdf", "where": "p1", "id": "Sales!B9", "text": "12%"}]
OVER = """() => { const d = document.querySelector('.fg-pop').getBoundingClientRect(), s = figSentence(document.querySelector('.fg-on'));
  return Math.max(0, Math.min(d.right, s.right) - Math.max(d.left, s.left)) * Math.max(0, Math.min(d.bottom, s.bottom) - Math.max(d.top, s.top)); }"""


def _chat(rig, pg) -> tuple[str, Path]:
    from openpyxl import Workbook
    from reportlab.pdfgen.canvas import Canvas
    rig.new(pg)
    cid = rig.say(pg, "markdown demo")
    root = Path(pg.evaluate("() => curRoot()"))
    w = Workbook()
    w.active.title = "Sales"
    w.active["A4"], w.active["B4"] = "Revenue", 4.2
    c = w.create_sheet("Inputs")
    for i in range(1, 60):
        c.cell(i, 1, f"Line {i}")
        c.cell(i, 3, i / 100)
    w.save(root / "Model.xlsx")
    d = Canvas(str(root / "memo.pdf"), pagesize=(600, 800))
    d.drawString(60, 700, "Revenue grew 12% to $4.2M.")
    d.save()
    return cid, root


def _marked(rig, pg):
    cid, root = _chat(rig, pg)
    write_book(rig.mh, cid, figures=FIGS, used=USED)
    pg.evaluate("() => poll(S.cur)")
    pg.wait_for_selector(".msg-ai .fg-n")
    return cid, root


def test_no_book_no_marks(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        _chat(rig, pg)
        pg.wait_for_timeout(1500)
        assert pg.locator(".fg-n").count() == 0 and pg.errors == []


def test_a_figure_in_the_reply_says_where_it_comes_from_and_opens_its_cell(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 860)
        _marked(rig, pg)
        before = pg.evaluate("() => S.cur.lastText")
        assert pg.locator(".fg-n").all_inner_texts() == ["12%", "$4.2M", "2.1%"]
        pg.focus(".fg-n >> nth=1")
        pg.keyboard.press("Enter")
        pg.wait_for_selector(".fg-pop")
        t = pg.inner_text(".fg-pop")
        assert all(x in t for x in ("$4.2M", "Revenue", "Q3", "Base", "Sales!B4", "Model.xlsx", "North", "South", "memo.pdf", "Ask about this")), t
        assert pg.evaluate(OVER) == 0
        pg.keyboard.press("Escape")
        assert pg.locator(".fg-pop").count() == 0 and pg.evaluate("() => document.activeElement.textContent") == "$4.2M"
        pg.click(".fg-n >> nth=2")
        assert "meshpool assumed this" in pg.inner_text(".fg-pop")
        pg.click(".fg-pop button >> nth=0")
        pg.wait_for_selector(".pv-sheet td.pv-at")
        assert pg.inner_text(".pv-fxbar").startswith("C40") and pg.evaluate("() => S.cur.lastText") == before
        box = pg.evaluate("() => { const a = document.querySelector('.pv-at').getBoundingClientRect(), w = document.querySelector('.pv-sheet').getBoundingClientRect(); return a.top >= w.top && a.bottom <= w.bottom }")
        assert box and pg.errors == []


def test_another_figure_is_written_into_the_message_and_nothing_is_lost(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 760)
        _marked(rig, pg)
        pg.fill("#input", "One more thing.")
        pg.click(".fg-n >> nth=2")
        pg.click(".fg-pop button >> nth=1")
        got = pg.input_value("#input")
        assert got.startswith("One more thing.\n") and "Inputs!C40" in got and "2.1%" in got and pg.errors == []


def test_a_figure_on_a_page_of_a_file(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 860)
        _marked(rig, pg)
        pg.evaluate("() => { openPreview(curRoot(), 'memo.pdf'); }")
        pg.wait_for_selector(".fg-spot")
        assert pg.locator(".fg-spot").count() == 2
        pg.click(".fg-spot >> nth=0")
        pg.wait_for_selector(".fg-pop")
        assert pg.evaluate(OVER) == 0 and pg.errors == []
