"""One figure has one value on every slide (rule P42). A board deck said EUR 8.9m on one slide and EUR 8.4m on another, and
the last check before the person gets the file passed it (27 Dec 2026)."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP), str(APP / "defaults" / "skills" / "slides")]


def make(path, *pages, cover=("Board meeting", "December 2026")):
    """pages: (title, lines) or (title, rows of a table)."""
    from deck import Deck
    d = Deck()
    d.cover(*cover)
    for title, body in pages:
        if not body:
            d.section(*([title] if isinstance(title, str) else title))
            continue
        p = d.page(title, source="Management accounts 2026")
        if isinstance(body[0], (list, tuple)):
            p.table(p.body, [list(r) for r in body])
        else:
            p.bullets(p.body, *body)
    d.save(path)
    return path


def found(tmp_path, *pages, **kw):
    from engines.forge.one_value import two_values
    return two_values(make(tmp_path / "Board.pptx", *pages, **kw))


A, B = "Revenue fell because one store lost a client", "The rest of the company is stable"


@pytest.mark.parametrize("one, two, both", [
    ("Revenue in 2026 was EUR 8.9m", "Revenue in 2026 was EUR 8.4m", ("8.9m", "8.4m")),
    ("The company has 120 staff", "The company has 112 staff", ("120", "112")),
    ("Closing the store saves 6% of cost in 2027", "Closing the store saves 9% of cost in 2027", ("6%", "9%")),
])
def test_one_line_with_two_values(tmp_path, one, two, both):
    (n, said), = found(tmp_path, (A, [one]), (B, [two]))
    assert n == 3 and "Slides 2 and 3" in said and all(v in said for v in both)


def test_the_cover_counts(tmp_path):
    (n, said), = found(tmp_path, (A, ["Revenue in 2026 was EUR 8.9m"]), cover=("Board meeting", "Revenue in 2026 was EUR 8.4m"))
    assert n == 2 and "Slides 1 and 2" in said


def test_a_table_cell_with_two_values(tmp_path):
    rows = [["Item", "2025", "2026"], ["Costs", "9.1", "7.2"], ["Revenue", "10.5", "8.9"]]
    (n, said), = found(tmp_path, (A, rows), (B, [*rows[:2], ["Revenue", "10.5", "8.4"]]))
    assert n == 3 and "Revenue, 2026: 8.9" in said and "Revenue, 2026: 8.4" in said


@pytest.mark.parametrize("one, two", [
    ("Revenue in 2026 was EUR 8.9m", "Revenue in 2026 was EUR 8.9m"),
    ("Revenue in 2025 was EUR 10.5m", "Revenue in 2026 was EUR 8.9m"),            # last year beside this year
    ("Revenue in 2026 was EUR 8.9m", "Revenue in 2026 was EUR 8,900k"),           # two units
    ("Revenue in 2026 was EUR 8.94m", "Revenue in 2026 was EUR 8.9m"),            # rounded
    ("Revenue in 2026 was EUR 8.90m", "Revenue in 2026 was EUR 8.9m"),
    ("Revenue in 2026 was EUR 9m", "Revenue in 2026 was EUR 8.9m"),
    ("In 2025, revenue was EUR 10.5m", "In 2026, revenue was EUR 8.9m"),
    ("Paragraph 25 sets the rules for the stores", "Paragraph 31 sets the rules for the stores"),
    ("بلغت إيرادات الشركة ٨٫٩ مليون جنيه في 2026", "بلغت إيرادات الشركة ٨٫٩٤ مليون جنيه في 2026"),      # rounded, Arabic digits
    ("Phase 1 starts with the stores", "Phase 2 starts with the stores"),
    ("The lease ends on 5 May", "The lease ends on 9 June"),
    ("0.95 is not from a cited source", "0.98 is not from a cited source"),         # the figure is what the line is about
    ("The meeting starts at 9:30 sharp", "The meeting starts at 10:15 sharp"),
])
def test_what_is_no_fault(tmp_path, one, two):
    assert found(tmp_path, (A, [one]), (B, [two])) == []


def test_the_same_line_about_two_countries(tmp_path):
    assert found(tmp_path, ("Sales in Kenya grew", ["Sales grew by 5% in 2026"]), ("Sales in Ghana fell short", ["Sales grew by 2% in 2026"])) == []
    assert found(tmp_path, *((f"The {x} region in short", [f"Sales grew by {i}% in 2026"]) for i, x in ((5, "first"), (2, "second"), (7, "third")))) == []


@pytest.mark.parametrize("one, two, line, other", [
    ("Option A costs less", "Option B is faster", "The build costs EUR 2.0m in 2027", "The build costs EUR 3.0m in 2027"),
    ("In the base case we break even", "In the low case we lose money", "Revenue reaches EUR 8.9m in 2027", "Revenue reaches EUR 4.4m in 2027"),
    ("Egypt sales grew", "Oman sales fell short", "Revenue in 2026 was EUR 8.9m", "Revenue in 2026 was EUR 4.4m"),
    ("The shop in the north grows", "The shop in the south shrinks", "Sales in 2026 rose by 12%", "Sales in 2026 rose by 3%"),
    ("2025 performance", "2026 performance", "The revenue of the company was EUR 8.4m", "The revenue of the company was EUR 8.9m"),
    ("France results summary", "Italy market overview", "Revenue in 2026 was EUR 8.4m", "Revenue in 2026 was EUR 8.9m"),
    ("FY2025 results", "FY2026 highlights", "The revenue of the company was EUR 8.4m", "The revenue of the company was EUR 8.9m"),
    ("Where FY25 ended", "FY26 in short", "The revenue of the company was EUR 8.4m", "The revenue of the company was EUR 8.9m"),
    ("Ticket sales", "Ticket sales: online only", "We sold 1,200 tickets in 2026", "We sold 800 tickets in 2026"),
    ("All channels", "Online only", "Total ticket sales for 2026 reached 1,200", "Total ticket sales for 2026 reached 800"),
    ("Calendrier de collecte", "Calendrier de collecte", "La collecte hebdomadaire aura lieu le 12 mars 2026", "La collecte hebdomadaire aura lieu le 19 mars 2026"),
    ("Sales in May have stabilized", "June results", "The company processed 4,000 orders in 2026", "The company processed 4,600 orders in 2026"),
    ("Q1 results", "Highlights of Q2", "The revenue of the company was EUR 8.4m in 2026", "The revenue of the company was EUR 8.9m in 2026"),
    ("March trading", "What changed in April", "The revenue of the company was EUR 8.4m in 2026", "The revenue of the company was EUR 8.9m in 2026"),
    ("Results for the year 2025", "What the company did in 2026", "The revenue of the company was EUR 8.4m", "The revenue of the company was EUR 8.9m"),
    ("What may we spend in April?", "May spending limit", "The company plans to spend EUR 80,000 in 2026", "The company plans to spend EUR 90,000 in 2026"),
    ("The stores that may open in April", "What we opened in May", "The company has 80 staff in training in 2026", "The company has 90 staff in training in 2026"),
    ("In May we added a second intake", "April hiring was below plan", "The company hired 30 junior analysts in 2026", "The company hired 24 junior analysts in 2026"),
    ("April budget: May we lift the cap?", "May spending limit", "The company plans to spend EUR 80,000 in 2026", "The company plans to spend EUR 90,000 in 2026"),
    ("What we may spend in Q4", "Investments the board may make in FY 2026", "The planned technology budget is EUR 4m", "The planned technology budget is EUR 5m"),
    ("Results of April 2026", "Highlights of May 2026", "The company processed 4,000 orders in 2026", "The company processed 4,600 orders in 2026"),
    (A, B, "The report of 2026-05-15 went to the board of the company", "The report of 2026-06-15 went to the board of the company"),
    (A, B, "The company works to ISO 9001 in every store", "The company works to ISO 14001 in every store"),
    (A, B, "Cost: EUR 2.0m", "Cost: EUR 3.0m"),                                    # nothing on the line says whose cost
    (A, B, "Payback in 3 years", "Payback in 5 years"),
    (A, B, "Der Umsatz 2026 lag bei 8,9 Mio. EUR", "Der Umsatz 2026 lag bei 8,94 Mio. EUR"),    # a decimal comma, rounded
])
def test_pages_about_two_things(tmp_path, one, two, line, other):
    assert found(tmp_path, (one, [line]), (two, [other])) == []


def captioned(path, *pages):
    """Pages of one title: a line under the title, and a line with a figure in it."""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for under, line in pages:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "Recruitment update"
        s.shapes.add_textbox(Inches(1), Inches(1.4), Inches(6), Inches(0.4)).text = under
        s.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(0.4)).text = line
    prs.save(path)
    return path


@pytest.mark.parametrize("one, two, n", [
    ("April 2026", "May 2026", 0),                          # the month stands under the title only
    ("For the month of April 2026", "For the month of May 2026", 0),
    ("April 2026", "April 2026", 1),
    ("Week ending: May the 15th", "Week ending: June the 12th", 0),
    ("Prepared for the board", "Prepared for the board", 1),
    ("Northern region", "Southern region", 0),
])
def test_the_period_stands_under_the_title(tmp_path, one, two, n):
    from engines.forge.one_value import two_values
    path = captioned(tmp_path / "t.pptx", (one, "The company hired 24 junior analysts in 2026"), (two, "The company hired 30 junior analysts in 2026"))
    assert len(two_values(path)) == n


def test_tables_in_two_currencies(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.one_value import two_values

    def deck(*tables, beside=False, grouped=False):
        prs = Presentation()
        for caption, value in tables:
            s = prs.slides.add_slide(prs.slide_layouts[5])
            s.shapes.title.text = "Annual results"
            s.shapes.add_textbox(Inches(1), Inches(1.5), Inches(6), Inches(0.4)).text = caption
            if beside:                                      # a heading over another column, nearer in height
                s.shapes.add_textbox(Inches(7.2), Inches(1.6), Inches(2.5), Inches(0.4)).text = "Market share"
            if grouped:                                     # drawn at the left edge, then moved over the table as a group
                g = s.shapes.add_group_shape([s.shapes[-1]])
                g._element.grpSpPr.xfrm.chOff.x = Inches(-8)
                g.shapes[0].left = Inches(-7)
                n = s.shapes.add_textbox(Inches(9), Inches(1.7), Inches(2), Inches(0.2))      # and a note of its own, nearer
                n.text = "How we count"
                s.shapes.add_group_shape([n])
            t = s.shapes.add_table(5, 2, Inches(1), Inches(2), Inches(6), Inches(1)).table
            for i, x in enumerate(("Item", "FY 2026", "Annual revenue", value, "Staff", "120", "Shops", "14", "Clients", "31")):
                t.cell(i // 2, i % 2).text = x
        prs.save(tmp_path / "t.pptx")
        return two_values(tmp_path / "t.pptx")
    assert deck(("Revenue (EUR million)", "8.9"), ("Revenue (USD million)", "9.7")) == []
    assert deck(("Revenue (EUR million)", "8.9"), ("Revenue (USD million)", "9.7"), beside=True) == []
    assert deck(("Revenue (EUR million)", "8.9"), ("Revenue (USD million)", "9.7"), grouped=True) == []
    assert len(deck(("Revenue (EUR million)", "8.9"), ("Revenue (EUR million)", "9.7"))) == 1
    legend = "Volumes in thousands; shares in %"             # one legend for both, the caption says which it is
    assert deck((f"{legend}\nReturns, thousands", "8.4"), (f"{legend}\nReturns, % of orders", "8.9")) == []


def test_two_pages_under_one_title_are_compared(tmp_path):
    assert len(found(tmp_path, ("Key figures", ["Revenue in 2026 was EUR 8.9m"]), ("Key figures", ["Revenue in 2026 was EUR 8.4m"]))) == 1


@pytest.mark.parametrize("one, two", [
    ("The company hired 25 marketing staff in 2026", "The company hired 30 marketing staff in 2026"),      # no day in March
    ("The shops lost EUR 1.234,56 in Q3 2026", "The shops lost EUR 1.234,78 in Q3 2026"),
])
def test_lines_that_were_passed_over(tmp_path, one, two):
    assert len(found(tmp_path, (A, [one]), (B, [two]))) == 1


def test_a_date_of_publication_beside_the_month(tmp_path):
    """Two pages that name other months are not compared, whatever else "may" says on them."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.one_value import two_values
    prs = Presentation()
    for month, out, line in (("April results", "Published: May the 15th", "The company processed 4,000 orders in 2026"), ("May results", "Published: June the 15th", "The company processed 4,600 orders in 2026")):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "Fulfillment update"
        for i, x in enumerate((month, out, line)):
            s.shapes.add_textbox(Inches(1), Inches(1.4 + i), Inches(6), Inches(0.4)).text = x
    prs.save(tmp_path / "t.pptx")
    assert two_values(tmp_path / "t.pptx") == []


def test_one_month_on_both_pages_is_compared(tmp_path):
    assert len(found(tmp_path, ("April in the north", ["The company operated 25 stores in 2026"]), ("What April brought", ["The company operated 40 stores in 2026"]))) == 1


def test_a_very_long_paragraph_takes_no_time():
    import time
    from engines.forge.one_value import _split
    t = time.time()
    _split("store 1, " * 6000)                              # 66 seconds before
    assert time.time() - t < 2


def test_a_long_run_of_capitals_takes_no_time():
    import time
    from engines.forge.one_value import _NAME
    t = time.time()
    assert not _NAME.search("Q1-" * 20000)                  # 20 seconds for 72,000 characters before
    assert time.time() - t < 2
    assert _NAME.findall("The Harbor-View site and AT&T beat McKinsey") == ["The", "Harbor-View", "AT", "McKinsey"]


def test_shares_beside_amounts_in_two_tables(tmp_path):
    assert found(tmp_path, (A, [["Item", "2025", "2026"], ["Revenue", "10.5", "8.9"]]), (B, [["Item", "2025", "2026"], ["Revenue", "100", "100"]])) == []


C = "Costs stayed in line with the plan"


def labelled(path, *pages):
    """Pages with a title, a short line under it, and a line with a figure."""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for title, under, line in pages:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = title
        s.shapes.add_textbox(Inches(1), Inches(1.4), Inches(6), Inches(0.4)).text = under
        s.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(0.4)).text = line
    prs.save(path)
    return path


@pytest.mark.parametrize("pages", [
    (("Harbour shop results", ["Revenue in 2026 was EUR 8.9m"]), ("Market shop results", ["Revenue in 2026 was EUR 8.4m"]),
     ("Station shop results", ["Revenue in 2026 was EUR 9.1m"])),                                    # the shop is only in the title
    (("April results", ["The revenue of the company was EUR 8.4m"]), ("May results", ["The revenue of the company was EUR 8.9m"]),
     ("June results", ["The revenue of the company was EUR 9.1m"])),                                 # one page per month
    (("Offer A costs less", ["The build costs EUR 2.0m in 2027"]), ("Offer B is faster", ["The build costs EUR 3.0m in 2027"]),
     ("Offer C is safer", ["The build costs EUR 4.0m in 2027"])),                                    # three offers
    (("In the base case we break even", ["Revenue reaches EUR 8.9m in 2027"]), ("In the low case we lose money", ["Revenue reaches EUR 4.4m in 2027"]),
     ("In the high case we grow on", ["Revenue reaches EUR 12.0m in 2027"])),                         # three scenarios, a year in the line
    # One page per town, shop or product under a title that draws a conclusion. Nothing in the file tells these from one company with three
    # values for one year, so that wrong deck is not reported either.
    (("Cork leads the group after a strong spring season", ["Revenue in 2026 was EUR 8.9m"]), ("Lyon had a hard winter and lost two clients", ["Revenue in 2026 was EUR 8.4m"]),
     ("Porto needs a new lease before the summer starts", ["Revenue in 2026 was EUR 9.1m"])),
    (("The harbour shop leads the group after a strong spring", ["Revenue in 2026 was EUR 8.9m"]), ("A hard winter held the market shop back this year", ["Revenue in 2026 was EUR 8.4m"]),
     ("Our station shop needs a new lease before the summer", ["Revenue in 2026 was EUR 9.1m"])),
    (("Coffee carries the business and still has room to grow", ["Revenue in 2026 was EUR 8.9m"]), ("Tea is losing ground to coffee in every single shop", ["Revenue in 2026 was EUR 8.4m"]),
     ("Bakery needs a second oven before it can grow again", ["Revenue in 2026 was EUR 9.1m"])),
])
def test_a_series_of_three_pages_is_silent(tmp_path, pages):
    assert found(tmp_path, *pages) == []


@pytest.mark.parametrize("under", [
    ("Harbour shop", "Market shop", "Station shop"),         # the shop is only in a short line under the title
    ("the harbour shop", "the market shop", "the station shop"),  # only in lower case
    ("North", "South", "East"),                              # titles name no thing, a short label each
])
def test_a_short_line_that_changes_keeps_a_series_silent(tmp_path, under):
    from engines.forge.one_value import two_values
    path = labelled(tmp_path / "t.pptx", (A, under[0], "Revenue in 2026 was EUR 8.9m"), (B, under[1], "Revenue in 2026 was EUR 8.4m"),
                    (C, under[2], "Revenue in 2026 was EUR 9.1m"))
    assert two_values(path) == []


def test_one_page_layout_in_two_sections(tmp_path):
    """Retail and Online each have a page "Members in the week": the section says whose figure it is."""
    page, one, two = "Members in the week, by the count of Sunday", ["The club has 840 active members in 2026"], ["The club has 920 active members in 2026"]
    assert found(tmp_path, ("Retail", []), (page, one), ("Online", []), (page, two)) == []
    assert len(found(tmp_path, ("Retail", []), (page, one), (page, two))) == 1            # one section, two values
    assert len(found(tmp_path, (page, one), ("Online", []), (page, two))) == 1            # a cover is no section


def test_one_page_layout_in_two_sections_with_a_line_under_their_names(tmp_path):
    page, one, two = "Weekly membership counts", ["The club has 840 active members in 2026"], ["The club has 920 active members in 2026"]
    assert found(tmp_path, (("Retail", "Physical locations"), []), (page, one), (("Online", "Digital channels"), []), (page, two)) == []
    assert found(tmp_path, (("Members", "Physical locations"), []), (page, one), (("Members", "Digital channels"), []), (page, two)) == []
    assert len(found(tmp_path, (("Retail", "Physical locations"), []), (page, one), (page, two))) == 1


def test_a_section_page_with_the_words_every_page_carries(tmp_path):
    from engines.forge.one_value import two_values
    from pptx import Presentation
    from pptx.util import Inches
    path = make(tmp_path / "t.pptx", (("Retail", "Physical locations"), []), ("Staff on shift this week", ["We have 132 associates on shift in 2026"]),
                (("Online", "Digital channels"), []), ("Staff on shift this week", ["We have 148 associates on shift in 2026"]))
    prs = Presentation(str(path))
    for s in (prs.slides[1], prs.slides[3]):
        for i, t in enumerate(("Operations team", "Internal use only", "December 2026")):
            s.shapes.add_textbox(Inches(1 + 3 * i), Inches(7), Inches(2), Inches(0.3)).text_frame.text = t
    prs.save(str(path))
    assert two_values(path) == []


@pytest.mark.parametrize("one, two", [("Week 12", "Week 13"), ("Staffing in week 12", "Staffing in week 13"), ("Site 4 at a glance", "Site 7 at a glance"),
                                      ("Monday on the floor", "Tuesday on the floor"), ("Results, day 1", "Results, day 2")])
def test_two_numbered_things_are_two_things(tmp_path, one, two):
    line = "We have {} associates on shift in 2026"
    assert found(tmp_path, (one, [line.format(132)]), (two, [line.format(148)])) == []
    from engines.forge.one_value import two_values
    assert two_values(labelled(tmp_path / "u.pptx", (A, one, line.format(132)), (A, two, line.format(148)))) == []


def test_the_same_number_on_both_titles_hides_nothing(tmp_path):
    line = "We have {} associates on shift in 2026"
    assert len(found(tmp_path, ("Week 12 was busy at the dock", [line.format(132)]), ("Our plan holds after week 12", [line.format(148)]))) == 1


@pytest.mark.parametrize("one, two, faults", [("EUR 1.234", "EUR 1,234", 0), ("EUR 1.234", "EUR 1,834", 1), ("1'234 EUR", "1,234 EUR", 0), ("EUR 1.234.567", "EUR 1,234,567", 0),
                                              ("INR 12,34,567", "INR 1,234,567", 0)])
def test_one_figure_in_two_number_formats(tmp_path, one, two, faults):
    assert len(found(tmp_path, (A, [f"Maintenance costs {one} for each machine in 2026"]), (B, [f"Maintenance costs {two} for each machine in 2026"]))) == faults


@pytest.mark.parametrize("one, two, line, other", [
    ("Prices before March", "Prices from March", "A monthly seat costs EUR 40 for a team", "A monthly seat costs EUR 45 for a team"),
    ("Wk 12", "Wk 13", "We have 132 associates on shift", "We have 148 associates on shift"),
    ("Night staff", "Day staff at the dock", "We have 132 associates on shift", "We have 148 associates on shift"),
    ("فرع القاهرة", "فرع الجيزة", "عدد الموظفين في الفرع 120 موظفا", "عدد الموظفين في الفرع 85 موظفا"),
    ("Step 1: pilot", "Step 2: region", "The rollout covers 3 shops in the first month", "The rollout covers 20 shops in the first month"),
    ("Customer A", "Customer B", "Sales in 2026 were EUR 2.4m", "Sales in 2026 were EUR 1.1m"),
    ("What the board approved: the budget", "Where the year ended", "Revenue in 2026 was EUR 8.9m", "Revenue in 2026 was EUR 8.4m"),
    (A, B, "Suppliers were paid EUR 1234,56 in 2026", "Suppliers were paid EUR 1,234.56 in 2026"),
])
def test_a_line_that_does_not_say_whose_figure_it_is(tmp_path, one, two, line, other):
    """Only a line that names its year or the company is held against another: the rest of what it is about stands around it."""
    assert found(tmp_path, (one, [line]), (two, [other])) == []


@pytest.mark.parametrize("one, two, n", [
    ("Wk 12", "Wk 13", 0),                                  # one line on two weekly pages, each right
    ("Night shift", "The team is complete", 0),
    ("As of today", "The team is complete", 0),
    ("9 March", "16 March", 0),
    ("Before the move", "After the move", 0),
    ("The team is complete", "Hiring is closed", 1),
])
def test_the_company_without_a_year_is_compared_only_where_no_slide_speaks_of_time(tmp_path, one, two, n):
    from engines.forge.one_value import two_values
    line = "The company has {} associates on the floor"
    assert len(two_values(captioned(tmp_path / "t.pptx", (one, line.format(132)), (two, line.format(148))))) == n


@pytest.mark.parametrize("one, two, n", [("Wk 12", "Wk 13", 0), ("Week of 9 March", "Week of 16 March", 0), ("Wave 2a", "Wave 2b", 0), ("Page 2", "Page 3", 1), ("Page 2 of 9", "Page 3 of 9", 1), ("Page 1 | March 2026", "Page 2 | April 2026", 0), ("Wk 12", "Wk 12", 1)])
def test_a_label_of_its_own_with_a_number_on_each_slide(tmp_path, one, two, n):
    from engines.forge.one_value import two_values
    line = "The company had {} associates on the late shift in 2026"
    assert len(two_values(captioned(tmp_path / "t.pptx", (one, line.format(132)), (two, line.format(148))))) == n


@pytest.mark.parametrize("one, two, n", [("Consumer products", "Enterprise products", 0), ("", "", 1)])
def test_two_tables_of_two_products(tmp_path, one, two, n):
    """One layout for two products: the revenue differs, the margin, the growth and the tax rate happen to be the same."""
    from deck import Deck

    from engines.forge.one_value import two_values
    d = Deck()
    for name, revenue in ((one, "120"), (two, "150")):
        p = d.page("Trading performance", source="Accounts")
        p.table(p.body, [["Measure", "2026"], ["Revenue, EUR m", revenue], ["Gross margin", "30%"], ["Growth", "4%"], ["Tax rate", "25%"]], title=name)
    d.save(tmp_path / "t.pptx")
    assert len(two_values(tmp_path / "t.pptx")) == n


# One scorecard for two categories: the targets and the company's average are the same on both, only the first figures are their own.
HEAD = ["Measure", "2026 YTD", "2026 target", "Company 2026 YTD"]
SHOES = [HEAD, ["Gross margin", "36%", "35%", "37%"], ["Return rate", "6%", "7%", "5.5%"], ["Markdown rate", "12%", "11%", "10%"]]
BAGS = [HEAD, ["Gross margin", "39%", "35%", "37%"], ["Return rate", "5%", "7%", "5.5%"], ["Markdown rate", "9%", "11%", "10%"]]


@pytest.mark.parametrize("one, two", [
    (("Footwear holds its margin again this season", SHOES), ("Accessories earn more on every sale", BAGS)),       # one scorecard, one set of targets
    (("What our customers bring back", SHOES), ("How much we earn on every sale", BAGS)),        # one figure in three differs: no slip
    (("Footwear holds its margin again this season", ["The return rate of all orders in 2026 was 6%"]), ("Accessories earn more on every sale", ["The return rate of all orders in 2026 was 5%"])),
])
def test_two_categories_named_in_the_titles(tmp_path, one, two):
    assert found(tmp_path, one, two) == []


BENCH = [r + [x] for r, x in zip(SHOES, ("Industry 2026", "33%", "8%", "14%"))]


@pytest.mark.parametrize("change, n", [
    ({(1, 1): "39%", (2, 1): "5%", (3, 1): "9%"}, 0),       # a column of its own: another channel against one set of targets
    ({(1, 1): "39%", (2, 1): "5%"}, 0),                     # two of three
    ({(1, 1): "39%"}, 1),                                   # one figure in a table that agrees everywhere else: a slip
])
def test_one_slip_in_a_table(tmp_path, change, n):
    other = [list(r) for r in BENCH]
    for (r, c), v in change.items():
        other[r][c] = v
    assert len(found(tmp_path, ("What our customers bring back", BENCH), ("How much we earn on every sale", other))) == n


def test_one_measure_against_its_targets(tmp_path):
    """One row, one figure of its own and three shared ones: nothing says that it is one figure."""
    assert found(tmp_path, ("What our customers bring back", BENCH[:2]), ("How much we earn on every sale", [BENCH[0], ["Gross margin", "39%", *BENCH[1][2:]]])) == []


def test_a_page_for_each_competitor(tmp_path):
    """ "The company" is the one the title names."""
    line = "The company generated EUR {}m in 2026 revenue"
    assert found(tmp_path, ("Acme improved margins after closing its smallest stores", [line.format("8.9")]), ("Globex gained share through larger wholesale orders", [line.format("8.4")])) == []


@pytest.mark.parametrize("one, two, n", [("Online", "Stores", 0), ("Channel", "Channel", 1), ("", "", 1)])
def test_a_table_named_in_its_corner(tmp_path, one, two, n):
    def rows(name, orders):
        return [[name, "2026 actual", "2026 target"], ["Orders shipped", orders, "1,200"], ["Shipped on time", "98%", "98%"]]
    assert len(found(tmp_path, ("What our customers bring back", rows(one, "1,248")), ("How much we earn on every sale", rows(two, "1,384")))) == n


def test_a_subject_that_the_other_slide_names_too(tmp_path):
    """Only when each title opens with a word the other slide does not have are they about two things."""
    line = "Revenue in 2026 was EUR {}m"
    assert len(found(tmp_path, ("Revenue fell short of the plan", [line.format("8.9")]), ("Costs came down in every store", [line.format("8.4")]))) == 1


def test_one_figure_that_agrees_by_chance(tmp_path):
    rows = [["Measure", "2026"], ["Revenue, EUR m", "120"], ["Gross margin", "30%"]]
    assert found(tmp_path, ("Trading performance", rows), ("Trading performance", [rows[0], ["Revenue, EUR m", "150"], rows[2]])) == []


def test_one_slip_among_figures_that_agree(tmp_path):
    """Two tables that agree in nothing are about two things (the actual figures and the budget, retail and wholesale); two that agree
    but for one cell are one table with a slip."""
    head = ["USD m", "Q1 2026", "Q2 2026"]
    one = [head, ["Sales", "21.4", "22.9"], ["Gross operating profit", "8.9", "9.3"]]
    assert found(tmp_path, ("Operating performance", one), ("Operating performance", [head, ["Sales", "20.0", "21.5"], ["Gross operating profit", "8.4", "8.8"]])) == []
    assert found(tmp_path, (A, one[:1] + one[2:]), (B, [head, ["Gross operating profit", "8.4", "8.8"]])) == []
    (n, said), = found(tmp_path, (A, one), (B, [head, one[1], ["Gross operating profit", "8.4", "9.3"]]))
    assert n == 3 and "Q1 2026: 8.9" in said and "Q1 2026: 8.4" in said


def test_two_pages_of_one_pattern(tmp_path):
    """Retail and wholesale, each with the same two lines: two things. One line of the two that differs is a slip."""
    lines = ["Revenue in 2026 was EUR {}m", "Costs in 2026 were EUR {}m"]
    one = [x.format(y) for x, y in zip(lines, ("8.9", "7.1"))]
    assert found(tmp_path, ("Retail carried the year", one), ("Wholesale lost its largest client", [x.format(y) for x, y in zip(lines, ("4.4", "4.9"))])) == []
    assert len(found(tmp_path, (A, one), (B, [x.format(y) for x, y in zip(lines, ("8.4", "7.1"))]))) == 1


def test_a_hidden_slide_contradicts_nobody(tmp_path):
    from engines.forge.one_value import two_values
    from pptx import Presentation
    path = make(tmp_path / "t.pptx", (A, ["We have 132 associates on shift in 2026"]), (B, ["We have 148 associates on shift in 2026"]))
    assert len(two_values(path)) == 1
    prs = Presentation(str(path))
    prs.slides[2]._element.set("show", "0")
    prs.save(str(path))
    assert two_values(path) == []


# ---------------------------------------------------------------------------------------------- the last check of a turn
def sent_back(path):
    from meshpool_harness import office_finish as OF
    r = OF.check_file(path.parent, path.name, render=False, request="Make a board deck.", new=True)
    assert not r["error"], r["error"]
    return r, [x for x in r["fails"] if OF.proved(x)]


def test_it_goes_back_with_the_slide_numbers_and_the_person_is_told_when_it_stays(tmp_path):
    from meshpool_harness import filereply
    r, fails = sent_back(make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]), (B, ["Revenue in 2026 was EUR 8.4m"])))
    assert [x["rule"] for x in fails] == ["P42"] and "Slides 2 and 3" in fails[0]["message"]
    assert "two different values" in filereply.problems({"files": [{"file": "Board.pptx", "fails": fails}]})


def test_a_clean_deck_passes(tmp_path):
    assert sent_back(make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]), (B, ["Revenue in 2026 was EUR 8.9m"])))[1] == []


def test_a_check_that_breaks_is_told(tmp_path, monkeypatch):
    from engines.forge import one_value

    def broken(path):
        raise ValueError("no")
    monkeypatch.setattr(one_value, "open_pptx", broken)
    r, fails = sent_back(make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"])))
    assert fails == [] and any("one value on every slide" in u and "ValueError" in u for u in r["unchecked"])


def test_a_check_that_breaks_on_an_edited_deck_is_told(tmp_path, monkeypatch):
    from engines.forge import one_value
    from meshpool_harness import office_finish as OF
    path = make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]))
    monkeypatch.setattr(one_value, "open_pptx", lambda p: 1 / 0)
    r = OF.check_file(tmp_path, path.name, render=False, request="Change the title", light=True)
    assert any("one value on every slide" in u for u in r["unchecked"])
