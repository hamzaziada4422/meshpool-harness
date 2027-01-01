"""Found in use, 1 January 2027, ninth round: a file saved in its own program while its preview is open. Stand-ins, no network."""
import os
import time
from pathlib import Path

import openpyxl
import pytest
from test_ui_bugs018 import _code_chat, app, page  # noqa: F401 - fixtures

HEAD = "() => document.querySelector('#pvStage').innerText"


def _book(path, figure, rows=200):
    wb = openpyxl.Workbook()
    wb.active.title = "Costs"
    for i in range(rows):
        wb.active.append([f"Line {i}", i, None, None, None, None, None, None, None, "end"])
    wb.create_sheet("Plan").append(["Budget", figure])
    for i in range(rows):
        wb["Plan"].append([f"Step {i}", i])
    wb.save(path)


@pytest.fixture
def work(page):  # noqa: F811
    d = Path(page.app["work"]) / "alpha"
    cid = _code_chat(page, str(d))
    page.wait_for_function("id => S.cur?.id === id && S.cur.view", arg=cid)
    page.evaluate("""() => { window.asked = []; const f = window.fetch; window.fetch = (u, ...a) => { if (/fs.stat|api.preview/.test(u)) asked.push(String(u).replace(/[?].*/, '')); return f(u, ...a); };
        window.drawn = 0; }""")
    return d


def _open(page, name, want):  # noqa: F811
    page.evaluate("n => openPreview(curRoot(), n)", name)
    page.wait_for_function(f"w => ({HEAD})().includes(w)", arg=want)
    page.evaluate("() => { asked.length = 0; drawn = 0; new MutationObserver(() => drawn++).observe(document.querySelector('#pvStage'), {childList: true, subtree: true}); }")


def _back(page):  # noqa: F811
    """The person comes back to the window."""
    page.evaluate("() => { dispatchEvent(new Event('focus')); document.dispatchEvent(new Event('visibilitychange')); }")


def test_a_workbook_saved_outside_shows_its_new_figures(page, work):  # noqa: F811
    """Found in use 6.1-h13: the preview kept the old figures after the workbook was saved in Excel."""
    _book(work / "plan.xlsx", 41500)
    _open(page, "plan.xlsx", "Line 3")
    page.click("#pvTabs button:has-text('Plan')")
    page.wait_for_function(f"() => ({HEAD})().includes('Budget')")
    page.evaluate("() => { const w = document.querySelector('.pv-sheet'); w.scrollTop = 300; asked.length = 0; drawn = 0; }")
    _back(page)
    page.wait_for_function("() => asked.length")
    page.wait_for_timeout(400)
    assert set(page.evaluate("asked")) == {"/api/fs/stat"} and page.evaluate("drawn") == 0      # the same file: not read, not drawn again
    _book(work / "plan.xlsx", 52750)
    _back(page)
    page.wait_for_function(f"() => /52.?750/.test(({HEAD})())")
    assert page.evaluate("[PVX.sheet, document.querySelector('.pv-sheet').scrollTop]") == [1, 300] and page.errors == []


def test_half_written_damaged_and_deleted(page, work):  # noqa: F811
    f = work / "plan.xlsx"
    _book(f, 1)
    _open(page, "plan.xlsx", "Line 3")
    _book(work / "next.xlsx", 2, rows=3)
    whole = (work / "next.xlsx").read_bytes()
    f.write_bytes(whole[:len(whole) // 2])
    _back(page)
    page.wait_for_timeout(600)
    assert "Line 3" in page.evaluate(HEAD)                   # half of it: what was there stays meanwhile
    f.write_bytes(whole)
    page.wait_for_function("() => PVX.m?.sheets?.[0].rows.length === 3", timeout=8000)
    f.unlink()
    _back(page)
    page.wait_for_selector(".pv-note.gone", timeout=12000)
    assert page.evaluate("document.querySelector('#pvTabs').hidden")
    _book(f, 3, rows=5)                                      # and there again
    _back(page)
    page.wait_for_function("() => PVX.m?.sheets?.[0].rows.length === 5", timeout=8000)
    f.write_bytes(b"PK\x03\x04 broken")
    _back(page)
    page.wait_for_function("() => !PVX.m && document.querySelector('#pvStage > .pv-note:not(.busy)')", timeout=12000)
    assert page.errors == []


def test_another_file_or_none_opened_meanwhile(page, work):  # noqa: F811
    _book(work / "plan.xlsx", 1)
    (work / "other.csv").write_text("Item,EUR\nRent,900\n", encoding="utf-8")
    _open(page, "plan.xlsx", "Line 3")
    _book(work / "plan.xlsx", 2, rows=3)
    page.evaluate("() => { const f = window.fetch; window.fetch = async (...a) => { const r = await f(...a); if (/fs.stat/.test(a[0])) await new Promise(d => setTimeout(d, 500)); return r; }; dispatchEvent(new Event('focus')); openPreview(curRoot(), 'other.csv'); }")
    page.wait_for_timeout(1200)
    assert "Rent" in page.evaluate(HEAD) and page.evaluate("PVX.path") == "other.csv"
    page.evaluate("() => { dispatchEvent(new Event('focus')); closePreview(true); }")
    page.wait_for_timeout(1000)
    assert page.evaluate("document.querySelector('#pvp').hidden") and page.errors == []


def test_a_picture_and_words_not_saved_in_the_editor(page, work):  # noqa: F811
    from PIL import Image
    Image.new("RGB", (40, 20), "red").save(work / "sign.png")
    page.evaluate("() => openPreview(curRoot(), 'sign.png')")
    page.wait_for_selector("#pvStage img")
    Image.new("RGB", (80, 20), "blue").save(work / "sign.png")
    _back(page)
    page.wait_for_function("() => document.querySelector('#pvStage img')?.naturalWidth === 80")
    (work / "words.txt").write_text("first\n", encoding="utf-8")
    page.evaluate("() => openPreview(curRoot(), 'words.txt')")
    page.wait_for_selector("#edTa")
    page.fill("#edTa", "mine, not saved")
    time.sleep(.01)
    (work / "words.txt").write_text("theirs\n", encoding="utf-8")
    _back(page)
    page.wait_for_timeout(800)
    assert page.input_value("#edTa") == "mine, not saved" and page.evaluate("EDX.dirty") and page.errors == []
    page.evaluate("() => { EDX.dirty = false; closePreview(true); }")


@pytest.mark.skipif(os.name == "nt", reason="a PDF made by hand")
def test_a_pdf_stays_on_its_page(page, work):  # noqa: F811
    from reportlab.pdfgen import canvas

    def pdf(words, pages=4):
        c = canvas.Canvas(str(work / "terms.pdf"))
        for i in range(pages):
            c.drawString(80, 700, f"{words} {i}")
            c.showPage()
        c.save()
    pdf("old")
    page.evaluate("() => openPreview(curRoot(), 'terms.pdf')")
    page.wait_for_function("() => PVX.m?.pages === 4")
    page.evaluate("() => pvGo(2)")
    pdf("new", 6)
    _back(page)
    page.wait_for_function("() => PVX.m?.pages === 6 && JSON.stringify(PVX.m.words).includes('new 2')")
    assert page.evaluate("PVX.page") == 2 and page.errors == []
