"""An annual report laid out in two-page spreads whose statement figures are pictures inside text pages (Oriental
Weavers 2023, EGX: ORWE): the balance sheet (printed page 67) and the income statement (68) share one landscape PDF page
whose text layer holds only the titles and a few labels. The reader skipped that page, read no revenue, and the DCF
raised "revenue was not read for the last year" twice. The fixture is that PDF page, its pictures shrunk; the page
reader is a stub that answers with the figures printed on each half (no model is called)."""
from __future__ import annotations

from pathlib import Path

import pytest

from engines.sheets import scanned as SN
from meshpool_harness import pdfpages as PP
from meshpool_harness import scanread as SR

SPREAD = Path(__file__).parent / "fixtures" / "egx" / "orwe_ar2023_p67_68_spread.pdf"
COLS = ["31/12/2023", "31/12/2022"]

BS = [("Fixed assets", "6 374 016 607", "5 584 443 999"), ("Right of use assets", "455 071 409", "371 454 730"),
      ("Total non current assets", "7 747 531 175", "6 955 282 984"), ("Inventory", "6 927 440 585", "6 030 835 914"),
      ("Trades and notes receivable", "3 162 570 053", "2 427 736 573"),
      ("Cash at banks and on hand", "1 799 725 616", "1 419 848 056"),
      ("Total current assets", "15 360 460 783", "12 219 850 543"), ("Total assets", "23 107 991 958", "19 175 133 527"),
      ("Total equity", "14 170 890 031", "11 255 252 449"), ("Long term loans", "246 047 654", "391 648 532"),
      ("Banks-Credit accounts", "4 190 742 160", "4 610 032 366"),
      ("Trades and notes payable", "2 161 616 663", "1 016 636 587"),
      ("Total liabilities", "8 937 101 927", "7 919 881 078"),
      ("Total equity and liabilities", "23 107 991 958", "19 175 133 527")]
PL = [("Net sales", "17 658 543 016", "13 255 653 997"), ("Cost of sales", "15 108 838 958", "11 999 575 090"),
      ("Gross profit", "2 549 704 058", "1 256 078 907"), ("Finance expenses", "(459 366 283)", "(304 052 060)"),
      ("Net profit for the year before income tax", "2 085 613 587", "1 142 737 084"),
      ("Income tax for the year", "(193 631 564)", "(198 563 579)"),
      ("Net profit for the year after income tax", "1 891 982 023", "944 173 505")]


def _page(index, kind, title, rows, part):
    p = SR.PageData(index=index, kind=kind, title=title, units="(All amounts are in Egyptian Pounds)", columns=list(COLS),
                    method="vision", part=part)
    p.rows = [SR.RowData(lab, [SR.Cell({"vision": a}, a, "single"), SR.Cell({"vision": b}, b, "single")])
              for lab, a, b in rows]
    return p


@pytest.fixture
def stub_reader(monkeypatch):
    seen = []

    def read_one(path, index, info, opts, fhash, image=None, crop=None, doc=None, part=""):
        img = PP.render(path, index, crop=crop, doc=doc, long_side=2 * PP.LONG_SIDE if part else PP.LONG_SIDE)
        seen.append((index, part, img.size))
        if part == "left":
            return _page(index, "bs", "CONSOLIDATED STATEMENT OF FINANCIAL POSITION AS OF DECEMBER 31, 2023", BS, part)
        if part == "right":
            return _page(index, "pl", "CONSOLIDATED STATEMENT OF INCOME FOR THE FINANCIAL YEAR ENDED DECEMBER 31, 2023",
                         PL, part)
        return SR.PageData(index=index, kind="other", part=part)
    monkeypatch.setattr(SR, "read_one", read_one)
    monkeypatch.setattr(SR, "default_opts", lambda: {"vision": True, "local": False, "second": False})
    return seen


def test_the_spread_page_is_found_by_its_titles_although_its_figures_are_pictures():
    info = PP.classify(SPREAD)[0]
    assert info.kind == "text" and info.images                     # a text page to the classifier...
    assert SR.statement_titles(info.text) == ["bs", "pl"]           # ...whose layer names two statements
    assert SR.is_spread(info)


def test_a_spread_of_two_statements_is_read_as_two_pages_and_revenue_is_found(stub_reader):
    fin = SN.read_financials(SPREAD)
    parts = sorted(p for _, p, _ in stub_reader)
    assert parts == ["left", "right"]                               # each half read on its own, as a page
    for _, _, (w, h) in stub_reader:
        assert h > w                                                # a half is an upright page
    assert fin.years[-1] == 2023
    assert fin.value("revenue", 2023) == pytest.approx(17_658_543_016)
    assert fin.value("cash", 2023) == pytest.approx(1_799_725_616)
    assert fin.value("revenue", 2022) == pytest.approx(13_255_653_997)


def test_a_note_that_mentions_a_statement_is_not_a_title():
    text = ("The consolidated statement of financial position is prepared on the historical cost basis, except for "
            "financial assets measured at fair value.\nNotes to the consolidated financial statements")
    assert SR.statement_titles(text) == []
    assert SR.statement_titles("CONSOLIDATED STATEMENT OF CASH FLOWS\nFor the year") == ["cf"]


def test_a_portrait_page_or_a_wide_table_is_not_a_spread():
    portrait = PP.PageInfo(index=0, text="CONSOLIDATED STATEMENT OF INCOME\nBALANCE SHEET\n12 . Report . 13",
                           width=595, height=842)
    wide = PP.PageInfo(index=0, text="STATEMENT OF CHANGES IN EQUITY\n2023 2022", width=842, height=595)
    assert not SR.is_spread(portrait) and not SR.is_spread(wide)
    folio = PP.PageInfo(index=0, text="Cash flow\n71 . Oriental Weavers . Annual Report 2023 Annual Report 2023 . 72",
                        width=1190, height=842)
    assert SR.is_spread(folio)


def test_a_page_named_as_a_statement_is_read_even_when_the_title_strip_says_otherwise(monkeypatch, tmp_path):
    infos = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(14)]
    infos[9].hint = "pl"
    monkeypatch.setattr(SR, "find_statement_pages", lambda path, todo, opts: {i.index: "other" for i in todo})
    monkeypatch.setattr(SR, "default_opts", lambda: {"vision": True, "local": False, "second": False})
    monkeypatch.setattr(PP, "file_hash", lambda path: "x" * 64)
    monkeypatch.setattr(PP, "opened", lambda path: __import__("contextlib").nullcontext(None))
    read = []
    monkeypatch.setattr(SR, "read_one", lambda path, index, *a, **k: read.append(index) or SR.PageData(index=index))
    SR.read_pdf(tmp_path / "x.pdf", infos=infos, want_pictures=False)
    assert read == [9]
