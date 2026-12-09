"""M58-M62 regressions: the deck tie-out, LibreOffice silent failure, plain-cell DCF workbooks, routing, currency
marks and the discount-as-share-of-price gate."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from openpyxl import Workbook


def _deck(tmp_path, texts):
    from pptx import Presentation
    prs = Presentation()
    for title, body in texts:
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = title
        tb = sl.shapes.add_textbox(0, 0, 100, 100)
        tb.text_frame.text = body
    out = tmp_path / "d.pptx"
    prs.save(out)
    return out


def _plain_book(path, with_wacc=True):
    wb = Workbook()
    ws = wb.active
    ws.title = "DCF"
    ws["A1"], ws["B1"] = "Revenue", 1200.5
    if with_wacc:
        ws["A2"], ws["B2"] = "WACC", 0.095
    ws["A3"], ws["B3"] = "Value per share", 101.25
    wb.save(path)
    return str(path)


def test_wacc_pattern_does_not_cross_a_newline():
    from engines.valuation.dcf_md import _DECK_FIGS
    rx = next(r for k, r, _ in _DECK_FIGS if k == "wacc")
    assert not re.search(rx, "EBITDA margin | 34.0% | 58.8%\nWACC | 9.6% | 5.7%")


def test_a_slide_that_really_says_wacc_58_still_matches():
    from engines.valuation.dcf_md import _DECK_FIGS
    rx = next(r for k, r, _ in _DECK_FIGS if k == "wacc")
    assert re.search(rx, "WACC 58.8% on this case") and re.search(rx, "a 58.8% WACC")


def test_recalc_raises_runfailed_when_soffice_writes_nothing(tmp_path, monkeypatch):
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setenv("MH_SOFFICE", str(fake))
    monkeypatch.delenv("MH_ALLOW_SYSTEM_SOFFICE", raising=False)
    from engines.sheets.qa import values_or_why
    wb, why = values_or_why(_plain_book(tmp_path / "m.xlsx"))
    assert wb is None and why


def test_plain_workbook_is_a_finance_workbook(tmp_path):
    from engines.forge.finance_pages import finance_workbook
    p = _plain_book(tmp_path / "m.xlsx")
    assert finance_workbook([p]) == p


def test_plain_workbook_gives_three_figures_without_a_model(tmp_path):
    from engines.forge.finance_pages import pages_from_workbook
    pages, facts = pages_from_workbook(_plain_book(tmp_path / "m.xlsx"))
    blob = str(pages)
    assert len(pages) == 1 and "1,200.5" in blob and "9.5%" in blob and "101.25" in blob
    assert len(facts) == 3 and all("m.xlsx" in f["source"] for f in facts)


def test_plain_workbook_missing_wacc_explains_in_one_line(tmp_path):
    from engines.forge.finance_pages import finance_workbook, labelled_dcf_page
    p = _plain_book(tmp_path / "m.xlsx", with_wacc=False)
    pages, facts, why = labelled_dcf_page(p)
    assert not pages and "WACC" in why and "\n" not in why
    assert finance_workbook([p]) is None


def test_deck_from_attached_xlsx_routes_to_slides_only(tmp_path):
    from meshpool_harness.router.rules import decide
    x = tmp_path / "Autodesk_DCF_Valuation.xlsx"
    x.write_bytes(b"")
    chain, _c, _r = decide("turn this DCF into an investment memo deck", [str(x)])
    assert chain == ["slides"]


def test_new_workbook_asked_for_keeps_sheets_first(tmp_path):
    from meshpool_harness.router.rules import decide
    x = tmp_path / "a.xlsx"
    x.write_bytes(b"")
    chain, _c, _r = decide("build a new excel workbook with a DCF and make a deck", [str(x)])
    assert chain == ["sheets", "slides"]


def test_currency_prefix_is_normalised():
    from engines.forge.render import normalise_currency
    got = normalise_currency({"title": "No assumption justifies the USD $237.82 price", "x": ["$ USD 5", "USD 7"]})
    assert "USD $" not in str(got) and "USD 237.82" in got["title"] and got["x"] == ["USD 5", "USD 7"]


def test_rendered_deck_has_no_usd_dollar(tmp_path):
    from engines.forge.render import render
    from engines.forge.gates import texts
    from pptx import Presentation
    out = tmp_path / "c.pptx"
    render([{"archetype": "statement", "title": "The market price of USD $237.82 is not justified",
             "body": "Price USD $237.82 per share"}], str(out), carry=False, fix_labels=False)
    assert "USD $" not in "\n".join(texts(Presentation(str(out))))


def test_discount_reported_as_share_of_price():
    from engines.forge.gates import discount_as_share_of_price
    page = ("The DCF value is 57.7% of the market price, and WACC explains most of the gap\n"
            "DCF value per share | 100.65\nMarket price | 237.82")
    assert discount_as_share_of_price([page])


def test_correct_ratio_and_below_titles_pass_the_discount_gate():
    from engines.forge.gates import discount_as_share_of_price
    ok = ("The DCF value is 42.3% of the market price\nDCF value per share | 100.65\nMarket price | 237.82")
    below = ("The DCF is 57.7% below the market price\nDCF value per share | 100.65\nMarket price | 237.82")
    assert not discount_as_share_of_price([ok, below])


def test_gate_runs_inside_check(tmp_path):
    from engines.forge.gates import check
    from pptx import Presentation
    p = _deck(tmp_path, [("The DCF value is 57.7% of the market price",
                          "DCF value per share | 100.65\nMarket price | 237.82")])
    assert any("discount" in m for _n, m in check(Presentation(str(p))))


def test_a_deck_that_fails_a_hard_check_is_a_draft_not_the_result(tmp_path):
    from engines.forge import engine as E
    f = tmp_path / "deck.pptx"
    f.write_bytes(b"x")
    pptx, answer, hard = E.mark_draft(str(f), ["P14", "P20"], 9, 10, "Built deck.pptx.")
    assert hard == ["P14"] and pptx.endswith("(DRAFT, failed checks).pptx") and not f.exists()
    assert answer.startswith("NOT READY TO SEND") and "figure" in answer
    h = tmp_path / "short.pptx"
    h.write_bytes(b"x")
    pptx, answer, hard = E.mark_draft(str(h), ["P16"], 9, 10, "Built.")     # a different count is a note, not a refusal
    assert hard == [] and h.exists() and pptx == str(h) and answer.startswith("Note: the deck has 9 slides")
    g = tmp_path / "ok.pptx"
    g.write_bytes(b"x")
    assert E.mark_draft(str(g), ["P20"], 10, 10, "Built.")[2] == [] and g.exists()


def test_the_bridge_and_the_per_share_value_must_tie():
    from engines.forge import gates as G
    ok = ["Enterprise value 5,977; net debt 2,595; equity value 3,382; shares outstanding 1,000; value per share 3.38"]
    assert G.bridge_ties(ok) == []
    bad = ["Enterprise value 5,977; net debt 2,595; equity value 3,900; shares outstanding 1,000; value per share 5.94"]
    msgs = " ".join(m for _, m in G.bridge_ties(bad))
    assert "not the equity value" in msgs and "per share shown" in msgs


def test_a_stale_or_undated_price_is_flagged():
    import datetime as dt
    from engines.forge import gates as G
    today = dt.date(2026, 12, 8)
    assert G.stale_price(["Market price EUR 5.65 on 8 December 2026"], today) == []
    assert "no date" in G.stale_price(["The market price is EUR 5.65"], today)[0][1]
    assert "old" in G.stale_price(["Close at EUR 5.65 on 20 October 2026"], today)[0][1]
