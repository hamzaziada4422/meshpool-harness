"""Cases the scenario table did not have (review round 4): Latin names in an Arabic deck, a round gradient behind a deck, a report whose band
names the chapter, and right files called wrong. The two decks are printed by Chromium when the tests run (bring_files.printed)."""
from __future__ import annotations

import datetime as dt
import unicodedata

import pytest

from meshpool_harness import docread
from meshpool_harness import docread_more as M
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF

needs_office = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(root), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "add a slide about funding", raising=False)
    O._PUT_IN.clear()
    O._TOLD_SAME.clear()
    return root


# ---------------------------------------------------------------- a Latin name in an Arabic line
LATIN = ["EBITDA", "USD", "IFRS", "Q3", "2.6x", "A12B", "1Q26"]


@needs_office
def test_a_latin_name_in_an_arabic_deck_is_not_turned_round(tmp_path):
    """EBITDA was ADTIBE on the slide, Q3 was 3Q and 2.6x was x2.6, and the person was told that the other slides are as they were."""
    from pptx import Presentation

    from meshpool_harness import pdf_deck as PD
    out = tmp_path / "new.pptx"
    made = PD.make(BF.printed(tmp_path / "deck.pdf", "arabic with latin names"), out)
    wrong = []
    for i, (name, slide) in enumerate(zip(LATIN, Presentation(str(out)).slides), 1):
        said = unicodedata.normalize("NFKC", " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame))
        if i not in made.pictures and name not in said.split():
            wrong.append((i, name, said))
    assert not wrong


# ---------------------------------------------------------------- a gradient is no side panel
@needs_office
def test_a_round_gradient_does_not_push_the_new_slide_to_the_right(proj):
    """The rings LibreOffice makes of it were taken for a panel down the left side: the title began at 401 of 960 points, the others at 48."""
    from meshpool_harness import pdfium_lock as PL
    BF.printed(proj / "board.pdf", "round gradient")
    title = "A new line covers March"
    said, failed = O.add_slides("board.pdf", "slides", new=[{"after": 3, "title": title, "body": ["Bank A gives the first half", "Bank B gives the rest"]}])
    assert not failed, said
    left = []
    with PL.document(proj / "board (updated).pdf") as doc:
        for i, first in ((2, "Freight"), (3, "A new line")):
            tp = doc[i].get_textpage()
            at = tp.search(first).get_next()[0]
            left.append(tp.get_charbox(at)[0])
            tp.close()
    assert abs(left[0] - left[1]) < 20, left


# ---------------------------------------------------------------- a page put into a report whose band names the chapter
@pytest.mark.parametrize("band, ink", [((.05, .2, .4), (1, 1, 1)), ((.9, .9, .9), (0, 0, 0))])
def test_a_new_page_does_not_write_its_heading_on_the_band(proj, band, ink):
    """The text in the band differs from page to page, so it was taken for the top of the text: a black heading on the dark blue band."""
    from reportlab.pdfgen import canvas

    from meshpool_harness import pdfium_lock as PL
    c = canvas.Canvas(str(proj / "lease.pdf"), pagesize=(595, 842))
    for i, chapter in enumerate(("Definitions", "Rent", "Repairs", "Notices", "Costs"), 1):
        c.setFillColorRGB(*band)
        c.rect(0, 782, 595, 60, stroke=0, fill=1)
        c.setFillColorRGB(*ink)
        c.setFont("Times-Roman", 10)
        c.drawString(72, 804, chapter)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Times-Bold", 14)
        c.drawString(72, 712, f"{i}. Clause {i}")
        c.setFont("Times-Roman", 11)
        for k in range(30):
            c.drawString(72, 687 - k * 15, "The tenant pays the rent on the first day of each month by bank transfer.")
        c.showPage()
    c.save()
    said, failed = O.make_pdf("# Insurance\n\nThe landlord insures the building.\n\n- Fire\n- Flood", insert_into="lease.pdf", after=2)
    assert not failed, said
    with PL.document(proj / "lease (updated).pdf") as doc:
        tp = doc[2].get_textpage()
        top = tp.get_charbox(tp.search("Insurance").get_next()[0])[3]
        tp.close()
        dark = doc[2].render(scale=1).to_pil().convert("L").getpixel((300, 8)) < 245
    assert top < 782 or not dark, f"the heading ends at {top:.0f}, inside the band that starts at 782"
    assert not (dark and "strip" in said and "not on the new page" in said), said


@pytest.mark.parametrize("ground, light", [((.953, .937, .902), True), ((.1, .15, .2), False)])
def test_the_colour_behind_the_other_pages_is_taken_over_or_said_to_be_missing(proj, ground, light):
    """A white page between cream ones, and nobody said so. On a dark one black words can't be read, so there it stays white."""
    from reportlab.pdfgen import canvas

    from meshpool_harness import pdfium_lock as PL
    c = canvas.Canvas(str(proj / "lease.pdf"), pagesize=(595, 842))
    for i in range(1, 6):
        c.setFillColorRGB(*ground)
        c.rect(0, 0, 595, 842, stroke=0, fill=1)
        c.setFillColorRGB(*((0, 0, 0) if light else (1, 1, 1)))
        c.setFont("Times-Roman", 11)
        for k in range(30):
            c.drawString(72, 687 - k * 15, f"The tenant of house {i} pays the rent on the first day of each month.")
        c.showPage()
    c.save()
    said, failed = O.make_pdf("# Insurance\n\nThe landlord insures the building.", insert_into="lease.pdf", after=2)
    assert not failed, said
    with PL.document(proj / "lease (updated).pdf") as doc:
        new, old = (doc[i].render(scale=1).to_pil().convert("RGB").getpixel((300, 700)) for i in (2, 1))
    assert (new == old) is light and ("The other pages have a colour behind them, and the new page is white." in said) is not light, said


# ---------------------------------------------------------------- right files
def test_a_due_date_and_a_variance_are_not_called_totals(proj):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Invoice", "Issued", "Days", "Due"])
    for r in range(2, 5):
        ws.append([f"INV-{r}", dt.date(2026, 3, r), 30, f"=B{r}+C{r}"])
    ws.column_dimensions["C"].hidden = True
    wb.save(proj / "due.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Cost", "Actual", "Budget", "Over"])
    for r, (name, a, b) in enumerate((("Rent", 120, 100), ("Power", 80, 90), ("Staff", 640, 600)), 2):
        ws.append([name, a, b, f"=B{r}-C{r}"])
    ws.column_dimensions["C"].hidden = True
    wb.save(proj / "over.xlsx")
    for name in ("due.xlsx", "over.xlsx"):
        said = str(docread.extract(proj / name))
        assert "the total" not in said, said


@pytest.mark.parametrize("name, page", [
    ("names.xls", "<form id='aspnetForm'><table><tr><th>Site</th></tr><tr><td>Cairo</td></tr><tr><td>Giza</td></tr></table></form>"),
    ("staff.xls", "<form id='aspnetForm'><table><tr><th>Name</th><th>Role</th></tr><tr><td>Mona</td><td>Head</td></tr></table></form>"),
    ("sites.xlsx", "<table><tr><td>Site</td></tr><tr><td>Cairo</td></tr><tr><td>Giza</td></tr><tr><td>Tanta</td></tr></table>")])
def test_a_short_export_is_not_called_a_failed_download(proj, name, page):
    """Main read all three as a table; now the person is told to download the file again."""
    p = proj / name
    p.write_text(f"<html><body>{page}</body></html>")
    assert "All the words in it were read" not in " ".join(str(x) for x in M.for_person(p, True))
    assert "| Cairo |" in str(docread.extract(p)) or "| Mona | Head |" in str(docread.extract(p))
