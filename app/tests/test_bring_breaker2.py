"""Cases the scenario table did not have (review round 2): what the repairs of round 1 say about files and requests that are right."""
from __future__ import annotations

import io
import re
import zipfile

import pytest

from meshpool_harness import docread
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import toolset as TS
from tests import bring_files as BF

LABEL = "\n\nAttached files (in this chat's folder): "
ROWS = [["Item", "2025"], ["Rent", 11], ["Old", 999], ["Power", 20]]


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


# ---------------------------------------------------------------- a new slide in a deck with one unit line on every page
def _unit_deck(p, unit="EGP m", n=5) -> None:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i in range(1, n + 1):
        for font, size, y, text in (("Helvetica-Bold", 30, 470, f"Title of page {'abcdefgh'[i - 1]} says a thing"), ("Helvetica", 16, 440, unit),
                                    ("Helvetica", 18, 370, "Rent rose by 4 percent in the year"), ("Helvetica", 18, 330, "Power fell after the new meters")):
            c.setFont(font, size)
            c.drawString(50, y, text)
        c.setFont("Helvetica", 10)
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()


@pytest.mark.parametrize("subtitle", ["", "EGP a month"])
def test_the_unit_of_the_old_pages_is_not_put_over_figures_in_another_unit(proj, subtitle):
    """Every page says "EGP m" under its title. Copied without a word onto prices in EGP a month, it is wrong by a million."""
    from meshpool_harness import pdfium_lock as PL
    _unit_deck(proj / "board.pdf")
    new = {"after": 2, "title": "Pro costs 2,400 a month", "body": ["Basic is for one branch"],
           "chart": {"kind": "column", "categories": ["Basic", "Pro"], "series": {"EGP a month": [900, 2400]}}, **({"subtitle": subtitle} if subtitle else {})}
    said, failed = O.add_slides("board.pdf", "a slide about pricing", new=[new])
    assert not failed, said
    with PL.document(proj / "board (updated).pdf") as doc:
        tp = doc[2].get_textpage()
        text = tp.get_text_bounded()
        tp.close()
    assert "Pro costs 2,400" in text
    assert not re.search(r"EGP m\b", text) or "EGP m" in said.replace(str(proj), ""), text


# ---------------------------------------------------------------- figures and dates
def test_european_thousands_beside_a_rate_with_a_decimal_comma_are_not_stated_as_decimals(proj):
    """1.250 is 1250 here and 1,085 is 1.085. Nothing settles it, so nothing may be stated as a fact."""
    BF._save(proj / "t.xlsx", {"S": [["Client", "Montant", "Taux"], ["A", "1.250", "1,085"], ["B", "3.400", "1,120"], ["C", "7.900", "1,045"]]})
    text = str(docread.extract(proj / "t.xlsx"))
    assert '"1.250" = 1.25;' not in text and '"1,085" = 1085' not in text, text[:500]


@pytest.mark.parametrize("title", ["Q1 results", "Statement of account", "Version 3", "Payment records"])
def test_a_title_line_does_not_silence_the_dates_below_it(proj, title):
    BF._save(proj / "t.xlsx", {"S": [[title], ["Date", "Amount"], ["03/04/2026", 5], ["05/06/2026", 6], ["07/08/2026", 9]]})
    assert "day or the month first" in str(docread.extract(proj / "t.xlsx"))


@pytest.mark.parametrize("last, value", [("=-SUM(B2:B4)", -1030), ("=IFERROR(-1*SUM(B2:B4),0)", -1030)])
def test_a_total_of_costs_written_as_a_negative_still_has_the_hidden_row_in_it(proj, last, value):
    BF._save(proj / "t.xlsx", {"S": [*ROWS, ["Total costs", last]]}, lambda wb: wb["S"].row_dimensions.__getitem__(3).__setattr__("hidden", True))
    BF.calculated(proj / "t.xlsx", {(1, "B5"): value})
    assert any(x.startswith("[Note: the total") and "B5" in x for x in str(docread.extract(proj / "t.xlsx")).splitlines())


def test_a_closed_quote_that_holds_a_pasted_table_is_one_cell(proj):
    (proj / "t.csv").write_text('id,note,state\n1,"' + "\n".join(f"{i},{i * 2},{i * 3}" for i in range(700)) + '",open\n2,short,closed\n')
    text = str(docread.extract(proj / "t.csv"))
    assert "3 rows x 3 columns" in text and "never closed" not in text, text[:300]


# ---------------------------------------------------------------- pages that are no sign-in page, and a Word file inside a Word file
def _html(title: str, body: str) -> str:
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


_TABLE = "<table><tr><td>Date</td><td>Amount</td></tr><tr><td>1 March</td><td>1,250.00</td></tr><tr><td>2 March</td><td>980.00</td></tr></table>"


@pytest.mark.parametrize("name, page, holds", [
    ("Login history.xls", _html("Login history", _TABLE), "1,250.00"),
    ("statement.xls", _html("Statement", '<form action="/x">Session ended. Log in again</form>' + _TABLE), "1,250.00"),
    ("Authentication policy.doc", _html("Authentication policy", "<h1>Authentication policy</h1><p>The key costs EGP 400 a month.</p>"), "EGP 400")])
def test_a_short_export_that_mentions_a_login_is_read(proj, name, page, holds):
    (proj / name).write_text(page)
    text = str(docread.extract(proj / name))
    assert holds in text and "not the file itself" not in text, text


def test_a_word_file_put_into_a_word_file_the_way_office_tools_write_it_is_read(proj):
    """Its part has the content type of a main document, as the Open XML tools give it, not one made up for a test."""
    from docx import Document
    inner, outer, out = io.BytesIO(), io.BytesIO(), io.BytesIO()
    d = Document()
    d.add_paragraph("The fee is EGP 40,000 a month.")
    d.save(inner)
    Document().save(outer)
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(outer) as z, zipfile.ZipFile(out, "w") as o:
        for n in z.namelist():
            x = z.read(n)
            if n == "word/document.xml":
                x = x.replace(b"<w:body>", f'<w:body><w:altChunk xmlns:r="{rel}" r:id="rId99"/>'.encode())
            elif n == "word/_rels/document.xml.rels":
                x = x.replace(b"</Relationships>", f'<Relationship Id="rId99" Type="{rel}/aFChunk" Target="afchunk.docx"/></Relationships>'.encode())
            elif n == "[Content_Types].xml":
                x = x.replace(b"</Types>", b'<Override PartName="/word/afchunk.docx" ContentType="application/vnd.openxmlformats-officedocument.'
                              b'wordprocessingml.document.main+xml"/></Types>')
            o.writestr(n, x)
        o.writestr("word/afchunk.docx", inner.getvalue())
    (proj / "contract.docx").write_bytes(out.getvalue())
    text = str(docread.extract(proj / "contract.docx"))
    assert "EGP 40,000" in text and "damaged" not in text, text


# ---------------------------------------------------------------- the words
@pytest.mark.parametrize("file", ["deck.pdf", "deck.pptx"])
@pytest.mark.parametrize("ask", ["add a slide on costs cut last year", "Add a slide with revenue out to 2030", "add a slide about staff moved to Cairo",
                                 "add a slide on prices updated for 2026", "insert a slide with sales off 20%"])
def test_what_the_new_slide_is_about_does_not_make_it_an_old_one(ask, file):
    assert "deck add" in TS.kinds(ask + LABEL + file)


@pytest.mark.parametrize("ask", ["The deck must have two slides at most", "there could be a slide missing", "the deck should have a clearer first slide",
                                 "open the deck with a different first slide"])
def test_a_remark_on_the_slides_there_are_asks_for_no_new_one(ask):
    from meshpool_harness import office_intent as OI
    assert not OI.new_slides(ask) and "deck edit" in TS.kinds(ask + LABEL + "deck.pdf")
