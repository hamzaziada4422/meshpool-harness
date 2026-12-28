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
    ("The team is complete", "Hiring is closed", 0),        # a heading of its own on each page
    ("The team is complete", "The team is complete", 1),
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


def test_two_tables_are_not_compared(tmp_path):
    """One layout on two pages is one scorecard for two shops as often as one table with a slip, and nothing in the file says which."""
    def rows(orders):
        return [["Measure", "2026 actual", "2026 target"], ["Orders shipped", orders, "1,200"], ["Shipped on time", "98%", "98%"], ["Returns", "3%", "4%"]]
    assert found(tmp_path, (A, rows("1,248")), (B, rows("1,384"))) == []


def test_two_categories_named_in_the_titles(tmp_path):
    line = "The return rate of all orders in 2026 was {}%"
    assert found(tmp_path, ("Footwear holds its margin again this season", [line.format(6)]), ("Accessories earn more on every sale", [line.format(5)])) == []


@pytest.mark.parametrize("one, two", [
    ("Acme improved margins after closing its smallest stores", "Globex gained share through larger wholesale orders"),
    ("IBM is expanding its hybrid cloud business", "SAP expects stronger demand for cloud migrations"),
    ("BP sold two refineries", "Eni opened its first solar park"),
])
def test_a_page_for_each_competitor(tmp_path, one, two):
    """ "The company" is the one the title names."""
    line = "The company generated EUR {}m in 2026 revenue"
    assert found(tmp_path, (one, [line.format("8.9")]), (two, [line.format("8.4")])) == []


def test_a_name_inside_another_word_is_not_said(tmp_path):
    """GBP does not name BP."""
    assert found(tmp_path, ("BP is increasing spending on its gas business", ["Revenue in 2026 was GBP 145.2bn"]),
                 ("Eni expects stronger demand for gas exports", ["Revenue in 2026 was GBP 77.4bn"])) == []


@pytest.mark.parametrize("one, two, n", [("Retail", "Wholesale", 0), ("Wholesale", "", 1), ("Trading", "Trading", 1), ("", "", 1)])
def test_a_heading_of_its_own_on_each_page(tmp_path, one, two, n):
    from engines.forge.one_value import two_values
    pages = [("Trading performance", x, f"Revenue in 2026 was USD {y}m") for x, y in ((one, "8.9"), (two, "8.4"))]
    assert len(two_values(labelled(tmp_path / "t.pptx", *pages))) == n


@pytest.mark.parametrize("one, two", [("The year in short", "Our plan for the shops"), ("How the year went", "Why we ask now"), ("All shops at a glance", "Two things to decide")])
def test_titles_that_open_with_no_subject(tmp_path, one, two):
    line = "The company generated EUR {}m in 2026 revenue"
    assert len(found(tmp_path, (one, [line.format("8.9")]), (two, [line.format("8.4")]))) == 1


def test_a_subject_that_the_other_slide_names_too(tmp_path):
    """Only when each title opens with a word the other slide does not have are they about two things."""
    line = "Revenue in 2026 was EUR {}m"
    assert len(found(tmp_path, ("Revenue fell short of the plan", [line.format("8.9")]), ("Costs came down in every store", [line.format("8.4")]))) == 1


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


@pytest.mark.parametrize("request_, there", [("Make a board deck.", False), ("Change the title", True)])
def test_the_person_is_told_and_the_deck_does_not_go_back(tmp_path, request_, there):
    """The same line on two pages may be about two shops, and only reading tells: a question to the person, no repair."""
    from meshpool_harness import office_finish as OF
    path = make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]), (B, ["Revenue in 2026 was EUR 8.9m"]))
    old = path.read_bytes()
    make(path, (A, ["Revenue in 2026 was EUR 8.9m"]), (B, ["Revenue in 2026 was EUR 8.4m"]))
    g = OF.Gate(tmp_path, 0, None, False, request_, {path.name} if there else set(), was=(lambda p: old) if there else None)
    assert "P42" not in g.step() and "two values" not in g.step()
    (f,) = g.report["files"]
    assert [x["rule"] for x in f["opinions"] if x["rule"] == "P42"] == ["P42"] and "P42" not in {x["rule"] for x in f["fails"]}
    assert "different values" in OF.answer_note(g.report) and "قيمتين مختلفتين" in OF.answer_note(g.report, "ar")
    assert "slides 2 and 3" in OF.answer_note(g.report) and "2 و3" in OF.answer_note(g.report, "ar")


def test_no_other_reader_of_the_check_sends_the_deck_back(tmp_path):
    """The rewrite of the slides engine, the goal's own gate and the check on the command line read the findings by themselves."""
    import subprocess
    import sys

    from engines.forge.build import _content_failures
    from engines.forge.validate_pptx import validate
    from meshpool_harness.agent.goal import chat_gates

    def read_by_all(second):
        path = make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]), (B, [f"Revenue in 2026 was EUR {second}m"]))
        res = validate(str(path), render=False, any_maker=True)
        rules = [(g["ok"], g["tail"]) for g in chat_gates(tmp_path, [path.name], render=False) if g["kind"] == "rules"]
        done = subprocess.run([sys.executable, "-m", "engines.forge.validate_pptx", str(path), "--no-render", "--text"], capture_output=True, text=True)
        return res["rules"]["P42"], (_content_failures(res), _content_failures(validate(str(path), render=False)), rules, done.returncode, done.stdout)
    assert read_by_all("8.9")[0] == "pass" and read_by_all("8.4")[0] == "warn"
    assert read_by_all("8.4")[1] == read_by_all("8.9")[1]


def test_the_agent_is_not_told_to_put_it_right(tmp_path):
    """The list of what is to be put right is as long as for the deck without the clash."""
    from engines.forge import tools

    def listed(second):
        return tools.qa_summary([str(make(tmp_path / "Board.pptx", (A, ["Revenue in 2026 was EUR 8.9m"]), (B, [f"Revenue in 2026 was EUR {second}m"])))])
    assert listed("8.4") == listed("8.9")


def test_a_number_in_the_title_and_one_under_it(tmp_path):
    from engines.forge.one_value import two_values
    line = "Revenue in 2026 was EUR {}m"
    assert two_values(labelled(tmp_path / "t.pptx", ("Store 12", "", line.format("8.9")), ("Weekly trading update", "Store 13", line.format("8.4")))) == []


def test_a_box_hidden_in_the_selection_pane_says_nothing(tmp_path):
    from pptx import Presentation

    from engines.forge import read_through
    from engines.forge.one_value import two_values
    path = labelled(tmp_path / "t.pptx", ("Our plan", "", "Revenue in 2026 was EUR 8.9m"), ("Our plan", "", "Revenue in 2026 was EUR 8.4m"))
    assert len(two_values(path)) == 1
    prs = Presentation(str(path))
    prs.slides[1].shapes[-1]._element.nvSpPr.cNvPr.set("hidden", "1")
    prs.save(str(path))
    assert two_values(path) == [] and "8.4" not in dict(read_through.pages(path))[2]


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
