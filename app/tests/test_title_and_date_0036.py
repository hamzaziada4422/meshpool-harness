"""After the 0.0.35 live DCF: the summary PDF printed its title twice (a title over a level-1 heading that said the
same thing in other words), and the Cover's valuation date (typed, 31 Dec 2026) differed from the Valuation tab's
(14 Dec 2026)."""
import datetime as dt
import types

from openpyxl import Workbook

from engines.valuation import dcf_md, dcf_substance as S
from meshpool_harness.agent import office_mcp_server as O

MD = "# Edita Food Industries: DCF valuation summary\n\n**EFID, EGP millions.**\n\n## Answer\n\nBody.\n"


def test_a_title_over_the_same_heading_in_other_words_is_printed_once():
    for title in ("Edita Food Industries: DCF valuation summary", "Edita Food Industries (EFID) DCF valuation summary",
                  "Edita DCF valuation summary"):
        out = O._drop_title_heading(MD, title)
        assert not out.lstrip().startswith("# "), title
        assert "## Answer" in out and "**EFID, EGP millions.**" in out


def test_a_different_heading_or_a_section_heading_stays():
    assert O._drop_title_heading(MD, "Board pack for the March meeting").startswith("# Edita")
    assert O._drop_title_heading("# Summary\n\nBody.\n", "Project summary").startswith("# Summary")   # one word
    sub = "## Edita Food Industries DCF valuation\n\nBody.\n"
    assert O._drop_title_heading(sub, "Edita Food Industries (EFID) DCF valuation summary") == sub   # level 2: exact only
    assert O._drop_title_heading(MD, None) == MD


def test_make_pdf_prints_the_title_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    msg, err = O.make_pdf(MD, "Edita summary.pdf", title="Edita Food Industries (EFID) DCF valuation summary")
    assert not err, msg
    from pypdf import PdfReader
    text = PdfReader(str(tmp_path / "Edita summary.pdf")).pages[0].extract_text()
    assert text.count("DCF valuation summary") == 1


def _book(cover_date, valuation_date):
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    c["A6"], c["B6"] = "Valuation date", cover_date
    v = wb.create_sheet("Valuation")
    v["A4"], v["B4"] = "Valuation date", valuation_date
    v["A5"], v["B5"] = "Valuation date to year end (years)", 0.047      # not a valuation date cell
    return types.SimpleNamespace(v=wb)


def test_a_cover_date_that_differs_from_the_valuation_tab_fails():
    it = S._one_date(_book("31 Dec 2026", dt.datetime(2026, 12, 14)))
    assert it["id"] == "M41" and it["status"] == "fail" and it["severity"] == "blocking"
    assert "Cover!B6 31 Dec 2026" in it["detail"] and "Valuation!B4 14 Dec 2026" in it["detail"]
    assert "valuation_date" in it["detail"]


def test_the_same_date_written_two_ways_passes():
    it = S._one_date(_book("14 December 2026", dt.datetime(2026, 12, 14)))
    assert it["status"] == "pass" and "2 place" in it["detail"]
    assert S._one_date(types.SimpleNamespace(v=Workbook()))["status"] == "n/a"


def test_written_dates_are_read():
    assert S._date_of("31 Dec 2026") == dt.date(2026, 12, 31)
    assert S._date_of("2026-12-14") == dt.date(2026, 12, 14)
    assert S._date_of("December 14, 2026") == dt.date(2026, 12, 14) == S._date_of("14th December 2026")
    assert S._date_of("14-Dec-2026") == dt.date(2026, 12, 14) and S._date_of("not a date 2026") is None
    assert S._date_of(dt.datetime(2026, 12, 14, 0, 0)) == dt.date(2026, 12, 14)
    assert S._date_of("FY2026") is None and S._date_of("2026") is None and S._date_of(0.047) is None


def test_the_item_is_in_the_rubric_and_the_checks():
    assert any(i[0] == "M41" and i[1] == "one_date" for i in dcf_md.ITEMS)
    assert S._one_date in S.CHECKS
