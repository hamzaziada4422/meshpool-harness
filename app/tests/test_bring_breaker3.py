"""Cases the scenario table did not have (review round 3): two slides in one call, unit lines in other words, and right files called wrong."""
from __future__ import annotations

import time

import pytest

from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(root), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "add a slide about pricing: Basic is EGP 900 a month, Pro 2,400", raising=False)
    O._PUT_IN.clear()
    O._TOLD_SAME.clear()
    return root


def _deck(p, line="Acme", at=(50, 22), n=4) -> None:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i in range(1, n + 1):
        for font, size, x, y, text in (("Helvetica-Bold", 30, 50, 470, f"Title of page {'abcdefgh'[i - 1]} says a thing"), ("Helvetica", 11, *at, line),
                                       ("Helvetica", 18, 50, 370, "Rent rose by 4 percent in the year"), ("Helvetica", 18, 50, 330, "Power fell after the new meters"),
                                       ("Helvetica", 10, 880, 20, str(i))):
            c.setFont(font, size)
            c.drawString(x, y, text)
        c.showPage()
    c.save()


def _notes(p) -> str:
    return "\n".join(x for x in str(docread.extract(p)).splitlines() if x.startswith("[Note"))


# ---------------------------------------------------------------- two slides in one call, one of them there already
ALPHA, BETA = "Alpha costs more now", "Beta costs less now"


@pytest.mark.parametrize("first, then", [
    ([(ALPHA, {"after": 2}), (BETA, {"after": 3})], [(ALPHA, {"slide": 3}), (BETA, {"slide": 5})]),      # both corrected
    ([(ALPHA, {"after": 2}), (BETA, {"after": 3})], [(ALPHA, {"slide": 3, "after": 4}), (BETA, {"slide": 5, "after": 5})]),      # one moved too
    ([(ALPHA, {"after": 2})], [(ALPHA, {"slide": 3}), (BETA, {})])])      # one corrected, one new
def test_a_slide_sent_again_together_with_another_keeps_both(proj, first, then):
    """The second one was written over the first: Alpha was gone, Beta stood twice, and the person was told both are new."""
    from pptx import Presentation
    _deck(proj / "board.pdf")
    for turn, call in enumerate((first, then)):
        O._PUT_IN.clear()
        said, failed = O.add_slides("board.pdf", "slides", new=[{"title": t, "body": [f"Point {turn} of {t.split()[0]}", "A second point"], **where} for t, where in call])
        assert not failed, said
    slides = [" ".join(s.text_frame.text for s in x.shapes if s.has_text_frame) for x in Presentation(str(proj / "board.pptx")).slides]
    assert [sum(t in s and f"Point 1 of {t.split()[0]}" in s for s in slides) for t in (ALPHA, BETA)] == [1, 1], [s[:40] for s in slides]


# ---------------------------------------------------------------- the unit of the old pages, in other words or at another place
@pytest.mark.parametrize("line, at", [
    ("(LE mn)", (760, 505)), ("CHF m", (760, 505)), ("INR crore", (760, 505)), ("FY 2025, EGP m", (760, 505)), ("Figures are in EGP million", (50, 22)),
    ("EGP million unless otherwise stated", (50, 22))])
def test_no_unit_of_the_old_pages_stands_on_a_slide_in_another_unit_without_a_word(proj, line, at):
    from meshpool_harness import pdfium_lock as PL
    _deck(proj / "board.pdf", line, at, 5)
    said, failed = O.add_slides("board.pdf", "a slide about pricing", new=[{
        "after": 2, "title": "Pro costs 2,400 a month", "body": ["Basic is for one branch"],
        "chart": {"kind": "column", "categories": ["Basic", "Pro"], "series": {"EGP a month": [900, 2400]}}}])
    assert not failed, said
    with PL.document(proj / "board (updated).pdf") as doc:
        tp = doc[2].get_textpage()
        text = " ".join(tp.get_text_bounded().split())
        tp.close()
    assert "Pro costs 2,400" in text
    assert line not in text or line in said, text


# ---------------------------------------------------------------- figures as text
def test_a_decimal_comma_beside_thousands_with_spaces_is_not_stated_as_thousands(proj):
    """A French workbook: "1 250 000" shows that a space parts the thousands, so 1,085 is a rate and not 1085."""
    BF._save(proj / "t.xlsx", {"S": [["Client", "Montant", "Taux"], ["A", "1 250 000", "1,085"], ["B", "3 400 000", "1,120"], ["C", "790 000", "1,045"]]})
    assert '"1,085" = 1085' not in _notes(proj / "t.xlsx")


@pytest.mark.parametrize("head", ["Coupon payments", "Yield kg"])
def test_a_heading_does_not_overrule_what_the_file_shows(proj, head):
    """125.000,00 shows that a point parts the thousands in this file: 1.250 is 1250, whatever word stands over it."""
    BF._save(proj / "t.xlsx", {"S": [["Bond", "Nominal", head], ["A", "125.000,00", "1.250"], ["B", "98.500,00", "3.400"], ["Total", None, "=SUM(C2:C3)"]]})
    assert '"1.250" = 1.25' not in _notes(proj / "t.xlsx")


# ---------------------------------------------------------------- totals and hidden rows
def test_a_grand_subtotal_does_not_hold_the_hidden_subtotal(proj):
    """SUBTOTAL leaves out other SUBTOTALs: 31 is 11 + 20, and the hidden row 4 adds nothing to it."""
    BF._save(proj / "t.xlsx", {"S": [["Item", "2025"], ["Rent", 11], ["Power", 20], ["Costs", "=SUBTOTAL(9,B2:B3)"], ["Total", "=SUBTOTAL(9,B2:B4)"]]},
             lambda wb: wb["S"].row_dimensions.__getitem__(4).__setattr__("hidden", True))
    BF.calculated(proj / "t.xlsx", {(1, "B4"): 31, (1, "B5"): 31})
    assert "include" not in _notes(proj / "t.xlsx")


@pytest.mark.parametrize("last, value", [("=B2/SUM(B2:B4)", 11 / 1030), ("=B2*(1+Rates!B1)", 11.55)])
def test_a_share_or_a_projection_is_not_called_a_total(proj, last, value):
    def hide(wb):
        wb["S"].row_dimensions[3].hidden = True
        wb["Rates"].sheet_state = "hidden"
    BF._save(proj / "t.xlsx", {"S": [["Item", "2025"], ["Rent", 11], ["Old", 999], ["Power", 20], ["Next", last]], "Rates": [["growth", 0.05]]}, hide)
    BF.calculated(proj / "t.xlsx", {(1, "B5"): value})
    assert "the total in B5" not in _notes(proj / "t.xlsx")


def test_twelve_months_with_one_hidden_row_each_are_read_in_time(proj):
    """=SUMIFS(B:B,A:A,A2) down 400 lines on 12 sheets: 18 s of processor time, 0.3 s before this branch."""
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    BF._save(proj / "t.xlsx", {m: [["Account", "Amount", "Of the account"], *([f"a{i % 50}", i % 7 + 1, f"=SUMIFS(B:B,A:A,A{i + 2})"] for i in range(400))] for m in months},
             lambda wb: [wb[m].row_dimensions.__getitem__(5).__setattr__("hidden", True) for m in months])
    t = time.process_time()
    docread.extract(proj / "t.xlsx")
    assert time.process_time() - t < 6


# ---------------------------------------------------------------- a closed quote
def test_a_table_pasted_into_the_first_cell_is_one_cell(proj):
    """The quote closes and the row then has its three cells. 4 rows on main; "never closed" and 7 rows here."""
    (proj / "t.csv").write_text('note,state,owner\n"a,b,c\n1,2,3\n4,5,6\nSource: ERP",open,Mona\nshort,closed,Ali\nother,closed,Ali\n')
    text = str(docread.extract(proj / "t.csv"))
    assert "4 rows x 3 columns" in text and "never closed" not in text, text[:300]
