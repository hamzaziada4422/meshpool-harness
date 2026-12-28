"""One table of figures in the slide script (defaults/skills/slides/deck.py): Deck.figures(), cross-slide figure checks,
and Page.table(..., total=True) column sum checks."""
import sys
import time
from pathlib import Path

import pytest
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


def _figure_notes(d, path):
    """What the comparison of the figures says. It is never among the faults the script has to repair."""
    faults = d.save(path)
    assert not [w for _, w in faults if "d.figures()" in w or "two values" in w]
    return d.notes


def test_wrong_figure_on_page_and_cover_names_the_slide(tmp_path):
    d = Deck()
    d.cover("Harbour Foods annual review", "Board meeting, June 2026")
    f = d.figures({"revenue 2026": "EUR 8.9m"})
    p1 = d.page(f"Revenue reached {f['revenue 2026']} in the year", source="Annual accounts, 2026")
    p1.text(p1.body, f"Full-year revenue stood at {f['revenue 2026']}.")
    p2 = d.page("Margins held steady across both divisions", source="Annual accounts, 2026")
    p2.text(p2.body, "Division sales reached 8.4m before freight.")
    faults = _figure_notes(d, tmp_path / "pages.pptx")
    assert faults == [(3, "8.4m is not in d.figures() nor in a chart or table on the slide")]

    # Same untabled figure typed on the cover reports slide 1.
    d2 = Deck()
    d2.figures({"revenue 2026": "EUR 8.9m"})
    d2.cover("Harbour Foods reaches 8.4m", "Board review")
    p = d2.page("Operations grew", source="Accounts")
    p.text(p.body, "Core volume held steady.")
    faults2 = _figure_notes(d2, tmp_path / "cover.pptx")
    assert faults2 == [(1, "8.4m is not in d.figures() nor in a chart or table on the slide")]

    # Section pages are checked too; source line and notes are ignored.
    d3 = Deck()
    d3.figures({"revenue 2026": "EUR 8.9m"})
    d3.section("Northern plant at 8.4m", "Overview")
    p3 = d3.page("Sales held steady", source="Accounts showing 7.7m draft", notes="Old draft had 6.6m.")
    p3.text(p3.body, "Demand remained firm.")
    faults3 = _figure_notes(d3, tmp_path / "section.pptx")
    assert faults3 == [(1, "8.4m is not in d.figures() nor in a chart or table on the slide")]


def test_at_most_five_figures_in_one_slide_fault(tmp_path):
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    p = d.page("Seven untabled figures", source="Accounts")
    p.text(p.body, "Values were 1.1m, 2.2m, 3.3m, 4.4m, 5.5m, 6.6m and 7.7m.")
    faults = _figure_notes(d, tmp_path / "many.pptx")
    assert len(faults) == 1 and faults[0][0] == 1
    msg = faults[0][1]
    assert all(x in msg for x in ("1.1m", "2.2m", "3.3m", "4.4m", "5.5m"))
    assert "6.6m" not in msg and "7.7m" not in msg


def test_staff_count_120_against_112(tmp_path):
    d = Deck()
    f = d.figures({"staff": "120"})
    p1 = d.page("Team stayed lean", source="HR roster")
    p1.text(p1.body, f"The plant runs with {f['staff']} staff across 3 shifts.")
    p2 = d.page("Regional headcount", source="HR roster")
    p2.text(p2.body, "Operations employ 112 staff in total.")
    p3 = d.page("Headline headcount", source="HR roster")
    p3.numbers(p3.body, ("112", "staff"))
    faults = _figure_notes(d, tmp_path / "staff.pptx")
    assert faults == [
        (2, "112 is not in d.figures() nor in a chart or table on the slide"),
        (3, "112 is not in d.figures() nor in a chart or table on the slide"),
    ]


def test_clean_deck_has_no_figure_fault(tmp_path):
    d = Deck()
    f = d.figures({"revenue": "EUR 8.9m", "ebitda": "EUR 1.6m", "staff": "120", "margin": "18.0%"})
    d.cover("Alder Works trading update", "Board review, June 2026")
    p = d.page(f"Revenue reached {f['revenue']} with {f['margin']} margin", source="Management accounts, June 2026")
    top, low = p.body.rows(1, 3)
    p.numbers(top, (f["revenue"], "Full-year revenue"), (f["ebitda"], "EBITDA"), (f["staff"], "staff"))
    a, b = low.cols(3, 2)
    p.bars(a, ["North", "South"], {"2025": [3.5, 4.1], "2026": [4.0, 4.9]}, title="Revenue, EUR million")
    c, e = b.rows(1, 1)
    p.bullets(c, f"Total revenue hit {f['revenue']} across two regions",
              f"South delivered 4.9m on steady pricing and {f['staff']} staff",
              f"EBITDA reached {f['ebitda']} at a {f['margin']} margin", head="Key points")
    p.table(e, [["Region", "EUR m"], ["North", "4.0"], ["South", "4.9"], ["Total", "8.9"]], total=True)
    assert d.save(tmp_path / "clean.pptx") == [] and d.notes == []


def test_last_year_beside_this_year_both_in_table(tmp_path):
    d = Deck()
    f = d.figures({"revenue 2025": "EUR 7.6m", "revenue 2026": "EUR 8.9m"})
    p = d.page(f"Revenue rose from {f['revenue 2025']} to {f['revenue 2026']}", source="Accounts")
    p.text(p.body, f"Prior year was {f['revenue 2025']} and current year reached {f['revenue 2026']}.")
    assert _figure_notes(d, tmp_path / "years.pptx") == []


def test_two_units_rounded_figure_sign_and_brackets(tmp_path):
    d = Deck()
    d.figures({"revenue": "EUR 8.9m", "ratio": "8.94", "variance": "-4.2m"})
    p = d.page("Revenue held at 8,900k or 8,900,000 in full", source="Accounts")
    p.bullets(p.body,
              "Rounded ratio stands at 8.9 against the model",
              "Variance was (4.2m) and EUR\u00a08.9m stayed intact",
              "Equivalent to €8.9m across all sites")
    assert _figure_notes(d, tmp_path / "units.pptx") == []

    # Wrong unit (8.9k instead of 8.9m) is still a fault.
    d2 = Deck()
    d2.figures({"revenue": "EUR 8.9m"})
    p2 = d2.page("Revenue slipped", source="Accounts")
    p2.text(p2.body, "Sales fell to 8.9k in the quarter.")
    faults2 = _figure_notes(d2, tmp_path / "wrong_unit.pptx")
    assert faults2 == [(1, "8.9k is not in d.figures() nor in a chart or table on the slide")]

    # A figure standing in a chart or table on the same slide passes, not on another slide.
    d3 = Deck()
    d3.figures({"revenue": "EUR 8.9m"})
    p3 = d3.page("North delivered 4.0m", source="Accounts")
    a3, b3 = p3.body.cols(1, 1)
    p3.bars(a3, ["North", "South"], {"2026": [4.0, 4.9]}, title="Sales, EUR million")
    p3.text(b3, "North stood at 4.0m and South at 4.9m.")
    p4 = d3.page("Next slide quotes 4.9m without a chart", source="Accounts")
    p4.text(p4.body, "Core margin held steady.")
    faults3 = _figure_notes(d3, tmp_path / "same_slide.pptx")
    assert faults3 == [(2, "4.9m is not in d.figures() nor in a chart or table on the slide")]


def test_same_name_two_values_missing_name_and_never_called(tmp_path):
    d = Deck()
    f = d.figures({"revenue 2026": "EUR 8.9m", "staff": "120"})
    assert isinstance(f, dict) and f["revenue 2026"] == "EUR 8.9m"

    # Calling again to add a new name works.
    f2 = d.figures({"ebitda": "EUR 1.6m"})
    assert f2["ebitda"] == "EUR 1.6m" and f["ebitda"] == "EUR 1.6m"

    # Same name with same value causes no fault.
    d.figures({"Revenue 2026": "EUR 8.9m"})
    assert not any("two values" in w for _, w in d.notes)

    # Same name (case and spaces ignored) with another value is a fault.
    d.figures({"Revenue  2026": "EUR 8.4m"})
    assert any(w == 'the figure "revenue 2026" has two values, EUR 8.9m and EUR 8.4m' for _, w in d.notes), d.notes

    # Missing name raises KeyError listing the names there are.
    with pytest.raises(KeyError) as exc:
        _ = f["net debt"]
    msg = str(exc.value)
    assert "revenue 2026" in msg and "staff" in msg and "ebitda" in msg

    # When d.figures() was never called and three slides hold amounts outside charts/tables:
    # ONE fault on the first such slide, and no per-figure faults.
    d3 = Deck()
    d3.cover("Bramble Logistics review", "Board pack")
    p1 = d3.page("Revenue hit EUR 8.9m with 18.0% margin", source="Accounts")
    p1.text(p1.body, "Core sales grew across two regions.")
    p2 = d3.page("Headcount stayed at 120 staff", source="Accounts")
    p2.text(p2.body, "Costs fell by EUR 1.4m.")
    assert _figure_notes(d3, tmp_path / "two.pptx") == []          # two pages: the last check compares them
    p3 = d3.page("Cash stands at EUR 2.2m", source="Accounts")
    p3.text(p3.body, "It covers four months.")
    faults3 = _figure_notes(d3, tmp_path / "never.pptx")
    assert len(faults3) == 1
    assert faults3[0][0] == 2
    assert "d.figures()" in faults3[0][1]
    assert "is not in d.figures()" not in faults3[0][1]

    # When d.figures() was never called and one page holds amounts: no fault.
    d4 = Deck()
    p4 = d4.page("Revenue hit EUR 8.9m", source="Accounts")
    p4.text(p4.body, "Margin reached 18.0%.")
    assert _figure_notes(d4, tmp_path / "few.pptx") == []


def test_date_year_quarter_time_page_and_standard_not_amounts(tmp_path):
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    d.cover("Cedar Clinics Q3 2026 review", "Board, 25 December 2026")
    p = d.page("Audit completed on 31 March 2027 under ISO 9001", source="Accounts")
    p.bullets(p.body,
              "Results cover 2025 and 2026 with Q3 2026 ahead of plan",
              "See page 24 and section 3.2 for ISO 9001 certified sites",
              "Call starts at 14:30 on 15 December after 2026-12-27 sign-off")
    assert _figure_notes(d, tmp_path / "non_amounts.pptx") == []


def _bullets(tmp_path, figures, title, *lines):
    d = Deck()
    d.figures(figures)
    d.cover("Board meeting", "14 January 2027")
    p = d.page(title, source="Accounts")
    p.bullets(p.body, *lines)
    return _figure_notes(d, tmp_path / "x.pptx")


def test_a_length_of_time_and_a_numbered_thing_are_no_figures(tmp_path):
    assert _bullets(tmp_path, {"cost": "EUR 1.2m"}, "The lease can end early", "30 days notice", "24 months of rent", "Sites 21 and 22 close",
                    "Phase 25 starts", "Unit 40 stays open") == []


def test_a_figure_given_as_a_number_and_a_range(tmp_path):
    assert _bullets(tmp_path, {"revenue": 48.6, "growth": "10-15%"}, "Revenue is EUR 48.6 million", "Growth of 10-15% a year", "Growth of 10% to 15%") == []
    assert _bullets(tmp_path, {"revenue": 48.6}, "Revenue is EUR 48.9 million", "It holds")[0][0] == 2


def test_a_number_of_thousands_of_digits_does_not_end_the_save(tmp_path):
    d = Deck()
    p = d.page("Costs stay within the budget", source="Accounts")
    p.text(p.body, "1" + ".123" * 1434 + ",56")
    d.save(tmp_path / "t.pptx")
    assert (tmp_path / "t.pptx").exists()


def test_dots_between_thousands_and_a_comma(tmp_path):
    d = Deck()
    d.figures({"loss": "EUR 1,234.56"})
    p = d.page("Costs stay within the budget", source="Accounts")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Item", "EUR"], ["Miete", "1.234,50"], ["Lohn", "1.345,00"], ["Total", "1.900,00"]], total=True)
    p.bullets(b, "The loss reached EUR 1.234,56 in the year")
    assert not _figure_notes(d, tmp_path / "t.pptx")


def test_a_decimal_comma(tmp_path):
    d = Deck()
    f = d.figures({"umsatz": "8,9 Mio. EUR"})
    p = d.page("Der Umsatz stieg im Jahr", source="Konzernabschluss 2026")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["2025", "2026"], {"Marge": [11.0, 12.5]}, title="Marge, %")
    p.bullets(b, f"Der Umsatz lag bei {f['umsatz']}", "Die Marge lag bei 12,5 %")
    assert _figure_notes(d, tmp_path / "de.pptx") == []


def test_one_figure_in_two_units_is_one_value(tmp_path):
    d = Deck()
    d.figures({"revenue": "EUR 8.9m", "staff": "120"})
    d.figures({"Revenue": "EUR 8,900k"})
    d.page("Sales held up in the year", source="Accounts")
    assert not [w for _, w in _figure_notes(d, tmp_path / "u.pptx") if "two values" in w]
    d.figures({"Revenue": "EUR 8,400k"})
    assert [w for _, w in d.notes if "two values" in w]


def test_arabic_digits_and_a_numbered_paragraph(tmp_path):
    d = Deck(rtl=True)
    d.figures({"growth": "8.1%"})
    p = d.page("ارتفعت المبيعات خلال العام", source="القوائم المالية 2026")
    p.text(p.body, "ارتفعت المبيعات بنسبة ٨٫١٪. See paragraph 25 for the policy.")
    assert _figure_notes(d, tmp_path / "ar.pptx") == []


def test_wrong_currency_on_slide_is_a_fault(tmp_path):
    assert _bullets(tmp_path, {"revenue": "EUR 8.9m"}, "Sales held steady", "Revenue stood at USD 8.9m") == [
        (2, "USD 8.9m is not in d.figures() nor in a chart or table on the slide")
    ]
    assert _bullets(tmp_path, {"revenue": "EUR 8.9m"}, "Sales held steady", "Revenue stood at $8.9m") == [
        (2, "$8.9m is not in d.figures() nor in a chart or table on the slide")
    ]
    assert _bullets(tmp_path, {"revenue": "EUR 8.9m"}, "Sales held steady", "Revenue stood at 8.9m USD") == [
        (2, "8.9m USD is not in d.figures() nor in a chart or table on the slide")
    ]
    assert _bullets(tmp_path, {"revenue": "US$8.9m"}, "Sales held steady", "Revenue stood at A$8.9m") == [
        (2, "A$8.9m is not in d.figures() nor in a chart or table on the slide")
    ]


def test_figure_set_twice_in_two_currencies_is_a_fault(tmp_path):
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    d.figures({"revenue": "USD 8.9m"})
    assert any(w == 'the figure "revenue" has two values, EUR 8.9m and USD 8.9m' for _, w in d.notes), d.notes

    d2 = Deck()
    d2.figures({"revenue": "EUR 8.9m"})
    d2.figures({"revenue": "$8.9m"})
    assert any(w == 'the figure "revenue" has two values, EUR 8.9m and $8.9m' for _, w in d2.notes), d2.notes

    # Same currency in another spelling, a bare sign that can stand for it, or no currency must not fault.
    d3 = Deck()
    d3.figures({"revenue": "EUR 8.9m", "sales": "$8.9m"})
    d3.figures({"revenue": "€8.9m", "sales": "USD 8.9m"})
    d3.figures({"revenue": "8.9m", "sales": "A$8.9m"})
    assert not any("two values" in w for _, w in d3.notes), d3.notes


def test_same_currency_spellings_and_bare_signs_match(tmp_path):
    assert _bullets(tmp_path, {"revenue": "EUR 8.9m"}, "Sales held steady", "Revenue was €8.9m", "Full year 8.9m EUR") == []
    assert _bullets(tmp_path, {"revenue": "€8.9m"}, "Sales held steady", "Revenue was EUR 8.9m") == []
    assert _bullets(tmp_path, {"revenue": "$8.9m"}, "Sales held steady", "USD 8.9m on plan", "US$8.9m booked", "A$8.9m total") == []
    assert _bullets(tmp_path, {"revenue": "USD 8.9m"}, "Sales held steady", "Revenue was $8.9m") == []
    assert _bullets(tmp_path, {"revenue": "US$8.9m"}, "Sales held steady", "Revenue was $8.9m") == []
    assert _bullets(tmp_path, {"revenue": "A$8.9m"}, "Sales held steady", "Revenue was $8.9m") == []
    assert _bullets(tmp_path, {"uk": "£8.9m"}, "Sales held steady", "GBP 8.9m booked", "EGP 8.9m equivalent") == []
    assert _bullets(tmp_path, {"asia": "¥8.9m"}, "Sales held steady", "JPY 8.9m booked", "CNY 8.9m and RMB 8.9m") == []
    assert _bullets(tmp_path, {"asia": "CNY 8.9m"}, "Sales held steady", "RMB 8.9m booked") == []


def test_missing_currency_two_currencies_table_heading_and_rounding(tmp_path):
    assert _bullets(tmp_path, {"revenue": "EUR 8.9m"}, "Sales held steady", "Revenue reached 8.9m") == []
    assert _bullets(tmp_path, {"revenue": "8.9m"}, "Sales held steady", "Revenue reached EUR 8.9m", "Or $8.9m") == []
    assert _bullets(tmp_path, {"eu": "EUR 8.9m", "us": "USD 8.9m"}, "Both markets grew", "Europe hit EUR 8.9m", "US hit USD 8.9m") == []
    assert _bullets(tmp_path, {"revenue": "EUR 8.94m"}, "Sales held steady", "Revenue rounded to EUR 8.9m", "Also €8.9m") == []

    # Table with currency only in the heading matches figures with or without currency on the same slide.
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    p = d.page("North delivered EUR 4.0m", source="Accounts")
    a, b = p.body.cols(1, 1)
    p.table(a, [["Region", "EUR m"], ["North", "4.0"], ["South", "4.9"], ["Total", "8.9"]], total=True)
    p.bullets(b, "North stood at EUR 4.0m", "South reached 4.9m", "Total came to EUR 8.9m")
    assert _figure_notes(d, tmp_path / "head_cur.pptx") == []


def test_a_currency_belongs_to_its_own_line(tmp_path):
    figs = {"local": "EUR 100.00", "abroad": "USD 109.00"}
    assert _bullets(tmp_path, figs, "Prices hold for the year", "Domestic starter pack 100.00", "USD 109.00 for international orders") == []
    assert _bullets(tmp_path, figs, "Prices hold for the year", "Starter pack 100.00 USD 109.00 abroad") == []


def test_a_figure_set_again_with_the_other_sign_is_another_value():
    d = Deck()
    d.figures({"cash flow": "USD 8.9m", "result": "-8.9m"})
    d.figures({"cash flow": "USD -8.9m", "result": "(8.9m)"})
    assert [w for _, w in d.notes] == ['the figure "cash flow" has two values, USD 8.9m and USD -8.9m']


@pytest.mark.parametrize("kind", ["pie3DChart", "bar3DChart", "line3DChart", "area3DChart", "surfaceChart", "stockChart", "ofPieChart"])
def test_a_chart_the_library_cannot_read_does_not_end_the_save(tmp_path, kind):
    """A chart python-pptx has no reader for, such as a 3-D pie from a template. Its figures still count."""
    d = Deck()
    d.figures({"growth": "8%"})
    p = d.page("Retail accounts for 60% of sales", source="Accounts")
    data = CategoryChartData()
    data.categories = ["Retail", "Online"]
    data.add_series("Share", (0.6, 0.4))
    chart = p.slide.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(1), Inches(2), Inches(5), Inches(3), data).chart._chartSpace
    chart.find(".//" + qn("c:pieChart")).tag = qn("c:" + kind)
    assert _figure_notes(d, tmp_path / "x.pptx") == [] and (tmp_path / "x.pptx").exists()


def test_a_sign_before_a_currency_behind_the_amount():
    d = Deck()
    d.figures({"cash flow": "8.9m USD", "result": "(8.9m) USD", "tax": "USD (3.1m)", "fee": "8.9m USD (net)"})
    d.figures({"cash flow": "(8.9m) USD", "result": "-8.9m USD", "tax": "(3.1m) USD", "fee": "8.9m USD"})
    assert [w for _, w in d.notes] == ['the figure "cash flow" has two values, 8.9m USD and (8.9m) USD']


@pytest.mark.parametrize("figs, lines", [
    ({"a": "100.00 EUR", "b": "109.00 USD"}, ("Domestic starter pack costs 100.00 EUR", "109.00 USD for international orders")),
    ({"a": "\u0661\u0660\u0660 EGP", "b": "\u0661\u0660\u0669 SAR"}, ("\u0627\u0644\u0633\u0639\u0631 \u0661\u0660\u0660 EGP", "\u0661\u0660\u0669 SAR \u0644\u0644\u062e\u0627\u0631\u062c")),
    ({"a": "100.00 EUR", "b": "109.00 USD"}, ("Starter pack 100.00 EUR 109.00 USD",)),
    ({"a": "EUR 100.00", "b": "USD 109.00"}, ("Starter pack EUR 100.00 USD 109.00",)),
    ({"a": 1234.56}, ("The price is 1\u202f234,56 EUR", "The price is 1 234,56 EUR", "The price is 1.234,56 EUR", "The price is 1\u2019234.56 EUR")),
    ({"a": 1234567, "b": 5300}, ("We sold 1 234 567 units", "We sold 1.234.567 units", "We sold 12,34,567 units", "We sold 5\u00a0300 units")),
    ({"a": "300 people"}, ("In phase 5 300 people moved",)),
    ({"a": "INR 125,000,000", "b": "INR 1,250,000"}, ("Sales of INR 12.5 crore", "Sales of 12.5 crores", "Costs of INR 12.5 lakh", "Costs of 12.5 lakhs")),
    ({"a": "INR 12.5 crore"}, ("Sales of INR 125 million",)),
    ({"a": "$1.2bn", "b": "$0.9bn"}, ("Between $0.9 and $1.2bn", "From $0.9bn to $1.2bn", "$0.9-1.2bn")),
    ({"a": "EUR 1.25 million", "b": "EGP 48 million"}, ("Kosten von 1,25 Mio. €", "Kosten von 1,25 Millionen Euro", "بلغت المبيعات ٤٨ مليون جنيه")),
    ({"a": "£45k"}, ("Call 020 7946 0958 before 5 pm", "Call +20 2 2736 0958", "It costs GBP 45,000 a year")),
    ({"a": "1 234 EUR", "b": 300}, ("The price is 1 234 EUR", "The price is EUR 1,234", "Phase 5 300 people", "In 2026 300 people")),
])
def test_prices_as_people_write_them(tmp_path, figs, lines):
    assert _bullets(tmp_path, figs, "Prices hold for the year", *lines) == []


def test_a_wrong_price_is_still_found(tmp_path):
    for line in ("The price is 1\u202f834,56 EUR", "The price is 1.834,56 EUR", "It costs 100.00 EUR", "Kosten von 1,8 Mio. EUR", "In 2026 USD 1,234.56 was paid"):
        assert len(_bullets(tmp_path, {"a": "1,234.56 EUR"}, "Prices hold for the year", line)) == 1, line


def test_headlines_with_their_own_chart_need_no_table_of_figures(tmp_path):
    def deck(own):
        d = Deck()
        for n in (120, 140, 160):
            p = d.page(f"The team sold for EUR {n}k an hour", source="Call log")
            p.bars(p.body, ["Mon", "Tue"], {"Sales": [n if own else n + 5, 90]}, title="Sales an hour, EUR k")
        return [w for _, w in _figure_notes(d, tmp_path / "x.pptx") if "d.figures()" in w]
    assert deck(True) == [] and len(deck(False)) == 1


@pytest.mark.parametrize("one, two", [("1 234 EUR", "EUR 1,234"), ("1.234 EUR", "EUR 1,234"), ("US$ (8.9m)", "-US$8.9m"), ("INR 12.5 crore", "INR 125 million"), ("8,9 Mio. EUR", "EUR 8.9m")])
def test_one_figure_written_two_ways_is_one_value(one, two):
    d = Deck()
    d.figures({"price": one})
    d.figures({"price": two})
    assert d.notes == []


@pytest.mark.parametrize("kind", ["pieChart", "doughnutChart", "pie3DChart", "ofPieChart"])
def test_the_share_a_pie_shows_is_on_the_slide(tmp_path, kind):
    """120 and 80 answers: the pie says 60% and 40%."""
    def said(share):
        d = Deck()
        d.figures({"growth": "8%"})
        p = d.page(f"Retail gave {share} of the answers", source="Survey")
        data = CategoryChartData()
        data.categories = ["Retail", "Online"]
        data.add_series("Answers", (120, 80))
        chart = p.slide.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(1), Inches(2), Inches(5), Inches(3), data).chart._chartSpace
        chart.find(".//" + qn("c:pieChart")).tag = qn("c:" + kind)
        return _figure_notes(d, tmp_path / "x.pptx")
    assert said("60%") == [] and len(said("55%")) == 1


@pytest.mark.parametrize("line", ["WhatsApp +971501234567 for delivery updates", "Room 204 is open to 45 guests", "Sales reached 125 million rupees", "Retail supplied 60 per cent of the responses",
                                  "Retail supplied 60 percent of the responses"])
def test_a_line_the_slide_itself_supports_or_that_holds_no_amount(tmp_path, line):
    d = Deck()
    d.figures({"price": "EUR 40"})
    p = d.page("What the year brought", source="Accounts")
    left, right = p.body.cols(1, 1)
    p.bullets(left, line, "It holds")
    p.table(right, [["Sales", "INR crore"], ["Domestic", "10"], ["Export", "2.5"], ["Total", "12.5"]], total=True)
    q = d.page("Where the answers came from", source="Survey")
    left, right = q.body.cols(1, 1)
    q.bullets(left, line if "Retail" in line else "It holds", "It holds")
    ch = CategoryChartData()
    ch.categories = ["Retail", "Online"]
    ch.add_series("Responses", [120, 80])
    q.slide.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(7), Inches(2), Inches(4), Inches(4), ch)
    faults = _figure_notes(d, tmp_path / "x.pptx")
    assert [f for f in faults if f[0] == (2 if "Retail" in line else 1)] == []


def test_a_day_without_a_value_does_not_end_the_save(tmp_path):
    d = Deck()
    d.figures({"visits": "1,200 visits"})
    p = d.page("Visits by day", source="Clinic")
    data = CategoryChartData()
    data.categories = ["Mon", "Tue", "Wed"]
    data.add_series("Visits", [120, 150, 180])
    ch = p.slide.shapes.add_chart(XL_CHART_TYPE.LINE, Inches(1), Inches(2), Inches(6), Inches(4), data).chart
    ch._chartSpace.findall(".//" + qn("c:val") + "//" + qn("c:v"))[1].text = "#N/A"
    q = d.page("What it means", source="Clinic")
    q.text(q.body, "The clinic took EUR 9.9m.")
    faults = _figure_notes(d, tmp_path / "x.pptx")
    assert (tmp_path / "x.pptx").exists() and [n for n, _ in faults] == [2]


def test_a_day_without_a_value_leaves_the_others_to_support_the_text(tmp_path, capsys):
    d = Deck()
    d.figures({"visits": "1,200 visits"})
    p = d.page("Tuesday brought EUR 150k", source="Clinic")
    data = CategoryChartData()
    data.categories = ["Mon", "Tue", "Wed"]
    data.add_series("EUR k", [120, 150, 180])
    ch = p.slide.shapes.add_chart(XL_CHART_TYPE.LINE, Inches(1), Inches(2), Inches(6), Inches(4), data).chart
    ch._chartSpace.findall(".//" + qn("c:val") + "//" + qn("c:v"))[2].text = "#N/A"
    ch.has_title = True
    ch.chart_title.text_frame.text = "EUR k"
    q = d.page("What it means", source="Clinic")
    q.text(q.body, "The clinic took EUR 9.9m.")
    faults = _figure_notes(d, tmp_path / "x.pptx")
    assert [w[:8] for n, w in faults if n == 2] == ["EUR 9.9m"] and "not checked" not in capsys.readouterr().out


@pytest.mark.parametrize("text, clean", [("The larger site took EUR 48.6m", True), ("The larger site spent EUR 165k", True), ("The larger site took EUR 47.6m", False)])
def test_the_points_of_a_scatter_chart_support_the_text(tmp_path, text, clean):
    from pptx.chart.data import XyChartData
    d = Deck()
    d.figures({"visits": "1,200 visits"})
    p = d.page(text, source="Clinic")
    data = XyChartData()
    s = data.add_series("Sites")
    for x, y in ((1, 12.5), (165000, 48.6)):
        s.add_data_point(x, y)
    ch = p.slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(1), Inches(2), Inches(6), Inches(4), data)
    from deck import _slide_refs
    assert 48.6 in [r[0] for r in _slide_refs(p)] and ch.has_chart
    p.text(p.body, "Two sites of 48.6 and 12.5.")
    assert ([f for f in _figure_notes(d, tmp_path / "x.pptx") if "47.6" in f[1]] == []) == clean


def test_a_check_that_breaks_does_not_end_the_save(tmp_path, monkeypatch, capsys):
    import deck as M
    monkeypatch.setattr(M, "_slide_refs", lambda page: 1 / 0)
    d = Deck()
    p = d.page("Sales of EUR 9.9m", source="Accounts")
    p.table(p.body, [["Item", "EUR"], ["Rent", "10"], ["Pay", "20"], ["Total", "30"]], total=True)
    d.save(tmp_path / "x.pptx")
    assert (tmp_path / "x.pptx").exists() and capsys.readouterr().out.count("ZeroDivisionError") == 1


def test_a_hidden_page_is_not_checked(tmp_path):
    d = Deck()
    d.figures({"revenue": "USD 8.9m"})
    for title in ("Revenue of USD 8.9m this week", "Revenue of USD 8.4m last week"):
        p = d.page(title, source="Accounts")
        p.text(p.body, "It holds.")
    assert [n for n, _ in _figure_notes(d, tmp_path / "x.pptx")] == [2]
    p.slide._element.set("show", "0")                       # the copy for the audience, saved from the same script
    assert _figure_notes(d, tmp_path / "y.pptx") == []


def test_a_run_of_signed_figures_is_no_telephone_number(tmp_path):
    assert len(_bullets(tmp_path, {"a": "8%"}, "Prices hold for the year", "It moved by +1.5m -2.5m")) == 1
    assert len(_bullets(tmp_path, {"a": "EGP 12,000,000"}, "Prices hold for the year", "It came to +12345678 EGP")) == 1
    assert _bullets(tmp_path, {"a": "8%"}, "Prices hold for the year", "Call +20 2 2736 0958 now", "Call 01012345678 now", "Call +44 (0)20 7946 0958 now") == []


@pytest.mark.parametrize("figs, line, clean", [
    ({"cash": "USD 12,500"}, "The bank shows USD 12,500 CR", True),            # a credit
    ({"cash": "INR 12.5 crore"}, "The bank shows INR 12.5 Cr", True),
    ({"cash": "INR 125 million"}, "The bank shows INR 12.5 Cr", True),
    ({"cash": "INR 12.5 crore"}, "The bank shows INR 13.5 Cr", False),
    ({"cash": "USD 12,500"}, "Inspect the emergency exits 2x per week", True),
    ({"value": "8.5x EBITDA"}, "Inspect the emergency exits 2x per week", True),
    ({"cash": "USD 12,500"}, "Overtime is paid at 1.5x", True),
    ({"rate": "150%", "output": "2.2x"}, "Pay overtime at 1.5x base pay", True),
    ({"value": "8.5x EBITDA"}, "The offer is 8.5x EBITDA", True),
    ({"samples": "12 samples"}, "The surface was examined at 10,000x magnification", True),
    ({"samples": "12 samples"}, "Images were captured at 10,000× magnification", True),
    ({"samples": "12 samples"}, "Images were captured at 10,000 x magnification", True),
    ({"share price": "$50", "earnings per share": "$2"}, "The shares trade at 25x earnings", True),
    ({"earnings per share": "$2", "orders": "120 orders"}, "The site took 25 orders", False),
])
def test_a_credit_and_a_number_of_times(tmp_path, figs, line, clean):
    assert (_bullets(tmp_path, figs, "Prices hold for the year", line) == []) == clean


@pytest.mark.parametrize("rows", [
    [["Sales team", "Total open opportunities"], ["Field Sales", "120"], ["Inside Sales", "50"], ["Total", "145"]],      # 25 of them are shared
    [["EUR m", "2026"], ["Largest customer", "120"], ["Second-largest customer", "50"], ["Total revenue", "400"]],
])
def test_the_script_does_not_add_tables_up(tmp_path, rows):
    """A total is checked once, on the finished file (P38): a second check beside it sent right tables back."""
    d = Deck()
    p = d.page("The week in short", source="Accounts")
    p.table(p.body, rows, total=True)
    assert [w for _, w in d.save(tmp_path / "x.pptx") if "add up" in w or "total" in w.lower()] == []


@pytest.mark.parametrize("title, said", [
    ("Units shipped (millions)", "4.9m"), ("Units shipped (million)", "4.9m"), ("Units shipped, in millions", "4.9 million"),
    ("Revenue (EUR billions)", "4.9bn"), ("Orders (thousands)", "4.9k"), ("Bestellungen (in Tausenden)", "4,9 Tsd."), ("Absatz (Mio.)", "4,9 Mio."), ("Umsatz in Milliarden EUR", "4,9 Mrd."),
])
def test_the_unit_in_the_title_of_a_chart_counts_in_the_plural_too(tmp_path, title, said):
    d = Deck()
    d.figures({"sites": "12 sites"})
    p = d.page(f"North shipped {said} units", source="Weekly report")
    p.bars(p.body, ["North", "South"], {"Units": [4.9, 4.0]}, title=title)
    assert _figure_notes(d, tmp_path / "x.pptx") == []
    p = d.page("North shipped 7.7m units", source="Weekly report")
    p.bars(p.body, ["North", "South"], {"Units": [4.9, 4.0]}, title=title)
    assert [n for n, _ in _figure_notes(d, tmp_path / "x.pptx")] == [2]


@pytest.mark.parametrize("first, again", [("EUR 120,000", "EUR 120,000-"), ("EUR 8.9m", "EUR 8.9 million"), ("EUR 8.9m", "EUR 8.9m")])
def test_the_table_gives_back_what_the_script_wrote(first, again):
    """An export writes a loss as 120,000-. Named a second time, it came back as the first text: without its minus."""
    from deck import Deck
    d = Deck()
    f = d.figures({"cash variance": first})
    f = d.figures({"Cash variance": again})
    assert f["Cash variance"] == again and f["cash variance"] == first


@pytest.mark.parametrize("first, again", [("EUR 120,000-", "(EUR 120,000)"), ("(EUR 120,000)", "EUR 120,000-"), ("-120,000", "120,000-"), ("EUR 120,000", "EUR 120,000-")])
def test_a_loss_in_an_exports_spelling_is_one_value(first, again, tmp_path, capsys):
    d = Deck()
    f = d.figures({"cash variance": first, "Cash variance": again})
    for name in ("cash variance", "Cash variance"):
        p = d.page("Cash is below plan")
        p.text(p.body, f"The variance is {f[name]} in March.")
    d.save(str(tmp_path / "a.pptx"))
    out = capsys.readouterr().out
    assert "two values" not in out and "not in d.figures()" not in out


def test_two_values_under_one_name_are_told_and_do_not_stop_the_script(tmp_path, capsys):
    d = Deck()
    f = d.figures({"cash variance": "EUR 120,000", "Cash variance": "EUR 150,000"})
    p = d.page("Cash is below plan")
    p.text(p.body, f"The variance is {f['Cash variance']} in March.")
    d.save(str(tmp_path / "a.pptx"))
    assert "two values, EUR 120,000 and EUR 150,000" in capsys.readouterr().out


@pytest.mark.parametrize("after", ["M&A transactions", "m of cable", "K-12 schools", "M/F staff"])
@pytest.mark.parametrize("how", ["label", "text"])
def test_a_word_that_starts_with_a_letter_for_millions_is_not_a_scale(after, how, tmp_path, capsys):
    d = Deck()
    f = d.figures({"count": "1,250"})
    p = d.page("The count rose again")
    if how == "label":
        p.numbers(p.body, (f["count"], after), ("7 of 9", "sites on time"))
    else:
        p.text(p.body, f"This year {f['count']} {after} were counted.")
    d.save(str(tmp_path / "a.pptx"))
    assert "not in d.figures()" not in capsys.readouterr().out


@pytest.mark.parametrize("figure, text", [("45", "45% of sales"), ("45", "45 percent of sales"), ("1,250", "EUR 1,250m"), ("1,250", "1,250 million"), ("3,400", "3,400 mm of rain")])
def test_a_bare_number_takes_the_unit_the_page_writes_beside_it(figure, text, tmp_path, capsys):
    d = Deck()
    d.figures({"it": figure})
    p = d.page("The year in one page")
    p.text(p.body, f"This year it was {text} in all.")
    d.save(str(tmp_path / "a.pptx"))
    assert "not in d.figures()" not in capsys.readouterr().out


@pytest.mark.parametrize("figure, text", [("1,250", "1,300 m of cable"), ("1,250", "EUR 1,300m"), ("45", "46% of sales"), ("EUR 1,250", "EUR 1,250 million"), ("45%", "EUR 45m")])
def test_another_figure_is_still_told(figure, text, tmp_path, capsys):
    d = Deck()
    d.figures({"it": figure})
    p = d.page("The count rose again")
    p.text(p.body, f"This year it was {text} in all.")
    d.save(str(tmp_path / "a.pptx"))
    assert "not in d.figures()" in capsys.readouterr().out


def test_a_count_in_the_table_on_the_slide_is_the_count_beside_a_word_with_m(tmp_path, capsys):
    d = Deck()
    d.figures({"fees": "EUR 8.9m"})
    p = d.page("The market gave us 1,250 M&A transactions")
    p.table(p.body, [["Region", "Transactions"], ["Europe", "1,250"], ["Asia", "840"]])
    d.save(str(tmp_path / "a.pptx"))
    assert "not in d.figures()" not in capsys.readouterr().out


def test_the_comparison_of_figures_is_no_fault_to_repair(tmp_path, capsys):
    d = Deck()
    f = d.figures({"orders": "1,250"})
    p = d.page("North shipped more", source="Weekly report")
    p.text(p.body, f"North shipped {f['orders']} orders and 7.7m units.")
    f = d.figures({"orders": "1,560"})
    p = d.page("South shipped more", source="Weekly report")
    p.text(p.body, f"South shipped {f['orders']} orders.")
    faults = d.save(tmp_path / "a.pptx")
    assert not [w for _, w in faults if "7.7m" in w or "1,250" in w]
    said, compared = capsys.readouterr().out.split("Figures to compare")
    assert "7.7m" not in said and "a right figure stays as it is" in compared
    assert "slide 1: 7.7m is not in d.figures()" in compared and "two values, 1,250 and 1,560" in compared


def test_a_name_used_again_gives_the_value_it_was_given_last(tmp_path):
    """The slide of the second region showed the figure of the first."""
    d = Deck()
    for region, orders in (("North", "1,250"), ("South", "1,560")):
        f = d.figures({"orders": orders})
        assert f["orders"] == orders
        p = d.page(f"{region} shipped more", source="Weekly report")
        p.text(p.body, f"{region} shipped {f['orders']} orders.")
    assert [w for _, w in _figure_notes(d, tmp_path / "a.pptx")] == ['the figure "orders" has two values, 1,250 and 1,560']
