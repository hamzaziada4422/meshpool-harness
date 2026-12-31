"""A figure on a slide against the same item in the source: its label, value, unit and period together (defaults/skills/slides/
deck.py). A wrong one is a fault of save(), with the slide, the value on it, the value in the source and where that stands.
Each wrong deck here has a right twin in test_deck_trace_right.py."""
import re
import subprocess
import sys

import pytest
from trace_fixture import BUILD, CASES, CSV, FACTS, HEAD, ROWS, SLIDES, WORDS, WRONG, Deck, all_traced, deck_of, points_at, saved, write_files


def _page(d, rows=ROWS, say=WORDS, head=HEAD, title="Key figures, EUR m"):
    p = d.page("The year held up", source="Management accounts")
    a, b = p.body.cols(1, 1)
    p.table(a, [head, *rows], title=title)
    if say:                                                      # free words beside a figure may say why it differs: without them it can be wrong
        p.bullets(b, *say, head="What moved")
    return p


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _owner(folder, *args):
    (folder / "deck.py").write_bytes((SLIDES / "deck.py").read_bytes())
    (folder / "facts.md").write_text(FACTS, encoding="utf-8")
    (folder / "build.py").write_text(BUILD, encoding="utf-8")
    r = subprocess.run([sys.executable, "build.py", *args], cwd=folder, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.mark.parametrize("slide,shown,should,line", [(2, "12%", "0%", 6), (3, "24", "29", 3)])
def test_the_owners_wrong_deck_names_each_wrong_number(tmp_path, slide, shown, should, line):
    """Three planted numbers passed every check. The third, a point off its line, is in test_deck_trace_sums.py."""
    out = _owner(tmp_path, "bad")
    said = [x for x in out.splitlines() if x.startswith(f"slide {slide}:") and shown in x and should in x and "facts.md" in x]
    assert said and f"line {line}" in said[0], out


def test_a_wrong_figure_is_a_fault_not_a_note(here):
    d = deck_of("swapped_rows", here, wrong=True)
    faults, said = saved(d, "wrong.pptx")
    assert points_at(faults, "2.8", "accounts.csv", slide=1), (faults, d.notes)
    assert "Nothing overlaps" not in said                  # that line stands over a deck without a fault


# Of these the sentence says more than the source does ("revenue reached EUR 8.9bn"): the figure is not traced, and nothing is called wrong.
IN_A_SENTENCE = ("millions_from_thousands", "about", "a_range", "one_number_two_meanings")


@pytest.mark.parametrize("name", IN_A_SENTENCE)
def test_a_wrong_figure_in_a_sentence_is_not_passed(name, here):
    faults, said = saved(deck_of(name, here, wrong=True, words=True), "wrong.pptx")
    assert not _of_figures(faults) and "Not traced" in said and CASES[name]["shown"] in said.partition("Not traced")[2], (faults, said)


@pytest.mark.parametrize("name", [n for n in WRONG if n not in IN_A_SENTENCE])
def test_one_wrong_figure_is_named_with_its_source(name, here):
    case = CASES[name]
    faults, _ = saved(deck_of(name, here, wrong=True), "wrong.pptx")
    assert any(points_at(faults, case["shown"], case["should"], f, slide=1) for f in case["files"]), faults


@pytest.mark.parametrize("name", [n for n in WRONG if n not in IN_A_SENTENCE])
def test_only_the_changed_figure_is_named(name, here):
    faults, _ = saved(deck_of(name, here, wrong=True), "wrong.pptx")
    assert len(faults) == (2 if name == "swapped_rows" else 1), faults       # swapped rows are two wrong figures


@pytest.mark.parametrize("name", [n for n in WRONG if n not in IN_A_SENTENCE])
def test_beside_free_words_the_same_figure_is_only_asked_about(name, here):
    """"Orders came back in spring" cannot be told from "before the cost of closing the depot", so it may say why the figure differs."""
    faults, said = saved(deck_of(name, here, wrong=True, words=True), "wrong.pptx")
    line = [x for x in said.splitlines() if "the slide says" in x and CASES[name]["shown"] in x and str(CASES[name]["should"]) in x]
    assert not _of_figures(faults) and line, (faults, said)


def test_the_cell_of_a_workbook_is_named(here):
    faults, _ = saved(deck_of("percent_from_a_decimal", here, wrong=True), "wrong.pptx")
    assert points_at(faults, "margins.xlsx", "C2", "39.2%"), faults


def test_digits_of_another_figure_are_no_source(here):
    """12% was found in facts.md because the file says 1,200, and EUR 0.3m because it says 30%."""
    write_files(here, {"facts.md": FACTS, "accounts.csv": CSV})
    d = Deck()
    d.given("facts.md", "accounts.csv")
    _page(d, say=["**Demand:** returns run at 12% of orders, and one lost load cost EUR 0.3m on the coast", *WORDS[1:]])
    faults, said = saved(d, "digits.pptx")
    assert faults == [] and not all_traced(said)
    m = re.search(r"(\d+) of (\d+) figures traced", said)
    assert m and int(m[2]) - int(m[1]) == 2 and "slide 1" in said[m.start():], said


def test_what_is_not_traced_is_counted_with_its_slides(here):
    write_files(here, {"accounts.csv": CSV})
    d = Deck()
    d.given("accounts.csv")
    _page(d)
    _page(d, say=["**Demand:** the coast took 37% of all loads, as the two new contracts started there first", *WORDS[1:]])
    faults, said = saved(d, "count.pptx")
    m = re.search(r"(\d+) of (\d+) figures traced\. Look at slide 2\b", said)
    assert faults == [] and m and int(m[2]) == int(m[1]) + 1, said


def test_two_sources_that_disagree_are_told_and_are_no_fault(here):
    faults, said = saved(deck_of("two_sources_disagree", here), "two.pptx")
    assert faults == []
    assert any("facts.md" in x and "29%" in x and "board.md" in x for x in said.splitlines()), said


def test_a_name_that_is_only_near_is_not_accused(here):
    """The source has online sales, the slide has online sales in Egypt: another item, so not traced and never wrong."""
    write_files(here, {"accounts.csv": CSV, "web.md": "Web\nOnline sales grew 12% in 2026.\n"})
    d = Deck()
    d.given("accounts.csv", "web.md")
    _page(d, say=["**Demand:** online sales in Egypt grew 17% in 2026, first in the north and then along the coast", *WORDS[1:]])
    faults, said = saved(d, "near.pptx")
    assert faults == [] and re.search(r"figures traced\. Look at slide 1\b", said), said


def test_points_are_not_per_cent(here):
    """A gap of 8 points told as growth of 8% is another statement: it may not pass as traced."""
    write_files(here, {"accounts.csv": CSV, "share.md": "Market share was 18% in 2025 and 26% in 2026, a gain of 8 points.\n"})
    d = Deck()
    d.given("accounts.csv", "share.md")
    _page(d, say=["**Demand:** market share grew by 8% in 2026, first in the north and then along the coast", *WORDS[1:]])
    faults, said = saved(d, "points.pptx")
    assert points_at(faults, "8%") or re.search(r"figures traced\. Look at slide 1\b", said), said


def test_another_currency_is_never_traced_without_a_rate(here):
    write_files(here, {"accounts.csv": CSV, "orders.md": "The order book stands at EUR 41m.\n"})
    d = Deck()
    d.given("accounts.csv", "orders.md")
    _page(d, say=["**Demand:** the order book stands at USD 41m, first in the north and then along the coast", *WORDS[1:]])
    faults, said = saved(d, "currency.pptx")
    assert points_at(faults, "USD 41m") or re.search(r"figures traced\. Look at slide 1\b", said), said


def test_a_file_that_cannot_be_read_is_named_and_the_rest_is_still_traced(here):
    write_files(here, {"accounts.csv": CSV})
    (here / "broken.xlsx").write_bytes(b"PK\x03\x04 not a workbook")
    d = Deck()
    d.given("accounts.csv", "broken.xlsx")
    _page(d, rows=[["Revenue", "7.6", "8.8"], *ROWS[1:]], say=())
    faults, said = saved(d, "unread.pptx")
    assert not _of_figures(faults) and "7 of 8 figures traced" in said and "broken.xlsx" in said, (faults, said)
    assert any("8.8" in x and "8.94" in x and "accounts.csv" in x for x in said.splitlines()), said          # what the file nobody could read says of it is not known


def test_a_check_that_breaks_never_stops_the_save(here, monkeypatch):
    import deck
    monkeypatch.setattr(deck, "_trace", lambda *a, **k: 1 / 0)
    faults, said = saved(deck_of("rounding", here), "still.pptx")
    assert (here / "still.pptx").is_file() and "not checked" in said and not all_traced(said)


# ---- other words and other tables than the examples above. Each wrong one stands beside right ones that must raise nothing.
REPORT = """Northwind annual report 2026
Revenue was EUR 48.2m in 2026, up from EUR 44.1m in 2025.
EBITDA margin improved from 14.2% to 16.8%.
We employ 312 people in 14 branches.
Customer churn fell to 6.4% in 2026.
Net promoter score is 47.
Average order value: EUR 83.
Online sales grew 23% while store sales fell 4%.
Germany accounts for 41% of revenue, France for 27% and Italy for 12%.
Transport costs were EUR 3.9m, or 8% of revenue.
Payback takes 18 months.
"""


def _lines(*say, report=REPORT, title="The year held up"):
    """What _trace() makes of a slide with these lines, against the report."""
    import deck
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = title
    for i, text in enumerate(say):
        slide.shapes.add_textbox(Inches(0.5), Inches(1.6 + i * 0.45), Inches(9), Inches(0.4)).text_frame.text = text
    return deck._trace(prs, [deck._Source("report.md", text=report)])


@pytest.mark.parametrize("text", [
    "Revenue reached EUR 48.2m in 2026, against EUR 44.1m in 2025", "Revenue is EUR 48m", "EBITDA margin rose to 16.8% from 14.2%", "We employ 312 people in 14 branches",
    "Net promoter score of 47", "The average order is worth EUR 83", "Online sales are up 23%, store sales are down 4%", "France (27%) and Italy (12%) follow Germany (41%)", "Transport costs EUR 3.9m",
    "Churn is down to 6.4%", "Payback takes 1.5 years"])
def test_a_right_figure_in_other_words_is_traced(text):
    got = _lines(text)
    assert got.total and not got.untraced and not got.wrong, [(x.state, x.item.shown, x.why) for x in got.found]


@pytest.mark.parametrize("text,value", [
    ("312 people work in 14 branches", "312"), ("Transport takes 8% of revenue", "8%"),           # a verb that the sentence of the source does not have may turn it round
    ("More than 300 people work here", "312"), ("Over 40% of revenue comes from Germany", "41%"),          # a limit of the slide's own: it may be true, and no source says it
])
def test_a_figure_said_with_more_than_the_source_says_is_asked_about(text, value):
    got = _lines(text)
    assert got.total and not got.traced and not got.wrong and all(x.remark for x in got.found) and value in got.found[0].why, [(x.state, x.item.shown, x.why) for x in got.found]


@pytest.mark.parametrize("text,should", [
    ("Revenue reached EUR 42.8m in 2026", "48.2"), ("Revenue was EUR 48.2bn in 2026", "48.2"), ("Revenue was EUR 48.2m in 2025", "44.1"), ("Net promoter score is 74", "47"),
    ("Average order value: EUR 38", "83"), ("Online sales grew 32%", "23"), ("Transport costs were EUR 9.3m", "3.9"), ("Payback takes 24 months", "18"),
    ("Germany accounts for 27% of revenue, France for 41%", "41")])
def test_a_wrong_figure_in_other_words_is_named(text, should):
    got = _lines(text)
    assert got.wrong and any(should in x.should for x in got.wrong), [(x.state, x.item.shown, x.why) for x in got.found]


@pytest.mark.parametrize("text", ["Customer churn is 4.6%", "Online sales fell 23%", "Store sales grew 4%", "Payback takes 18 years", "EBITDA margin improved from 14.2% to 18.6%"])
def test_a_wrong_figure_that_can_be_read_in_two_ways_is_not_passed(text):
    got = _lines(text)
    assert not got.wrong and got.untraced, [(x.state, x.item.shown, x.why) for x in got.found]


@pytest.mark.parametrize("text", [
    "Revenue could reach EUR 60m by 2029", "Raise EBITDA margin to 20%", "Cut customer churn to 5%", "If prices hold, revenue will be EUR 52m next year", "Target EBITDA margin: 20%", "Budget 2026: revenue EUR 50.0m",
    "EUR 4.1m more revenue than in 2025", "Revenue of EUR 4.0m a month", "Revenue per branch is EUR 3.4m", "Revenue in Q3 2026 was EUR 12.1m", "Revenue was EUR 41.0m in 2024", "Revenue: +9%", "Peers have an EBITDA margin of 19%",
    "Germany: EBITDA margin 19%", "Customer churn was 7.1% a year earlier", "Revenue excluding Italy is EUR 42.4m", "Average order value for new customers: EUR 61", "EBITDA margin before rent: 21%", "EBITDA margin up 2.6 points"])
def test_another_figure_with_nearly_the_same_words_is_not_accused(text):
    """A target, a part, another time or another company: no source has it, and that is no fault."""
    got = _lines(text)
    assert got.untraced and not got.wrong, [(x.state, x.item.shown, x.should) for x in got.found]


def _of_figures(faults):
    return [x for x in faults if "the slide says" in x[1]]          # the pages here are thin, and a thin page has a fault of its own


def _sheets(folder):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in (("Group", [["EUR k", "FY 2025", "FY 2026"], ["Revenue", 44100, 48200], ["Employees", 290, 312]]),
                       ("Germany", [["EUR k", "FY 2025", "FY 2026"], ["Revenue", 18520, 19762], ["Employees", 117, 121]]), ("Budget 2027", [["EUR k", "2027"], ["Revenue", 52500]])):
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(folder / "model.xlsx")
    d = Deck()
    d.given("model.xlsx")
    return d


@pytest.mark.parametrize("title,rows,wrong", [
    ("Key figures, EUR m", [["Revenue", "44.1", "48.2"], ["Employees", "290", "312"]], []), ("Germany, EUR m", [["Revenue", "18.5", "19.8"], ["Employees", "117", "121"]], []),
    ("Key figures, EUR m", [["Revenue", "44.1", "46.2"], ["Employees", "209", "312"]], [("46.2", "48,200", "Group!C2"), ("209", "290", "Group!B3")]),
    ("Germany, EUR m", [["Revenue", "18.5", "18.9"], ["Employees", "117", "121"]], [("18.9", "19,762", "Germany!C2")])])
def test_each_sheet_is_held_against_the_table_that_is_about_it(here, title, rows, wrong):
    """Two sheets have a row of this name. The figures beside a wrong one are all from one of them, and that tells which sheet is meant."""
    d = _sheets(here)
    _page(d, rows=rows, say=() if wrong else ["**Demand:** the north grew first, and the coast followed in the second half", "**Costs:** fuel took the rest of the gain, as the price rose in spring"], head=["", "2025", "2026"], title=title)
    faults, said = saved(d, "sheets.pptx")
    faults = _of_figures(faults)
    assert len(faults) == len(wrong) and all(points_at(faults, shown, should, "model.xlsx", place) for shown, should, place in wrong), (faults, said)
    assert wrong or all_traced(said), said


def test_a_second_save_does_not_say_a_fault_twice_and_forgets_a_mended_one(here):
    d = _sheets(here)
    p = _page(d, rows=[["Revenue", "44.1", "46.2"]], say=(), head=["", "2025", "2026"])
    assert all(saved(d, name)[1].count("the slide says 46.2") == 1 for name in ("one.pptx", "two.pptx"))
    table = next(s for s in p.slide.shapes if s.has_table).table
    cell = next(c for c in table.iter_cells() if c.text == "46.2")
    cell.text_frame.paragraphs[0].runs[0].text = "48.2"
    faults, said = saved(d, "three.pptx")
    assert not _of_figures(faults) and all_traced(said), (faults, said)


def test_a_sum_an_assumption_and_the_chat_trace_a_figure(here):
    write_files(here, {"accounts.csv": CSV})
    say = ["**Demand:** the gap to the best rival is 14 loads a day, and 1,350 loads are booked", "**Plan:** a second depot takes 11 weeks to open"]
    for claims, chat, all_of_them in (({}, "", False), ({"gap": ("14", "40 - 26"), "depot": ("11 weeks", "assumed")}, "We have 1,350 loads booked.", True)):
        d = Deck()
        d.given("accounts.csv", **({"text": chat} if chat else {}))
        d.figures(claims)
        _page(d, say=say)
        faults, said = saved(d, "claims.pptx")
        assert faults == [] and bool(all_traced(said)) == all_of_them, said


def test_the_finished_deck_is_handed_on_and_a_break_there_is_only_told(here):
    d, got = deck_of("rounding", here), []
    d._hand_over = got.append
    saved(d, "handed.pptx")
    assert len(got) == 1 and (here / "handed.pptx").is_file()
    d._hand_over = lambda path: 1 / 0
    _, said = saved(d, "again.pptx")
    assert "not handed on" in said and all_traced(said)


@pytest.mark.parametrize("text,found", [
    ("12%", False), ("41%", True), ("9.5%", True), ("45%", True), ("7%", True), ("120%", False), ("EUR 0.4m", False), ("EUR 41m", False), ("1.2k", True), ("EUR 1,200", True), ("41", True), ("EUR 8.9m", True)])
def test_per_cent_and_amounts_are_looked_up_apart(text, found):
    from deck import _blob_nums, _found_in
    assert _found_in(text, _blob_nums("orders 1,200\nshare 41%\nmargin 0.095\nreturns 45 percent\nchurn %,7\nrevenue 8912")) == found


def test_plain_cells_read_the_short_way_are_what_the_long_way_reads(monkeypatch):
    import deck
    cells = ["0", "1900", "2026", "2101", "-2026", "0.12", "12.5", "-1250", "999999999", "-3.25", "1.2345", "1.234", "007", "1.", "12e3", " 12", "2026.0"]
    short = [deck._cell_of(c, 0, True) for c in cells]
    monkeypatch.setattr(deck, "_ONLY_DIGITS", re.compile(r"(?!)"))
    assert short == [deck._cell_of(c, 0, True) for c in cells]


def test_a_third_value_beside_two_sources_that_disagree_names_both(here):
    """No fault, as the sources do not agree themselves, and no silence either."""
    write_files(here, {"accounts.csv": CSV, "board.md": "Board paper\nRevenue 2026: EUR 9.4m.\n"})
    d = Deck()
    d.given("accounts.csv", "board.md")
    _page(d, rows=[["Revenue", "7.6", "8.8"], *ROWS[1:]])
    faults, said = saved(d, "third.pptx")
    assert faults == [] and any(all(y in x for y in ("8.8", "accounts.csv says 8.94", "board.md says EUR 9.4m")) for x in said.splitlines()), said


def test_a_missing_file_is_named_once_and_a_deck_without_a_source_is_not_called_traced(here):
    write_files(here, {"accounts.csv": CSV})
    d = Deck()
    d.given("accounts.csv", "gone.xlsx")
    _page(d)
    assert saved(d, "gone.pptx")[1].count("gone.xlsx") == 1
    d = Deck()
    _page(d)
    faults, said = saved(d, "none.pptx")
    assert faults == [] and "0 of 8 figures traced" in said and "d.given(" in said and not all_traced(said)


def test_a_large_export_of_bare_numbers_traces_nothing(here):
    """Among three hundred thousand numbers without a name every figure is found, so none is proven."""
    (here / "meters.csv").write_text("\n".join(",".join(str(1000 + (r * c) % 8999) for c in range(3000)) for r in range(100)), encoding="utf-8")
    d = Deck()
    d.given("meters.csv")
    _page(d, say=["**Demand:** 1,234 loads went to the coast, first in the north", *WORDS[1:]])
    faults, said = saved(d, "meters.pptx")
    assert faults == [] and "meters.csv holds only numbers" in said and "0 of 9 figures traced" in said, said


@pytest.mark.parametrize("chat,known", [
    ("please use EUR 8.8m for revenue 2026", True), ("take 8.8 as revenue for 2026", True), ("Revenue 2026 should be 8.8", True), ("revenue 2026 is 8.8, not 8.94", True), ("استخدم 8.8 للإيرادات في 2026", True),
    ("make a deck from accounts.csv", False), ("EBITDA was 8.8 last time, wasn't it?", False), ("use 8.8 for revenue in 2024", False)])
def test_what_the_person_asked_for_is_not_called_wrong(here, chat, known):
    """Their word beats the file, which is only named. A line about something else takes nothing back."""
    write_files(here, {"accounts.csv": CSV})
    d = Deck()
    d.given("accounts.csv", text=chat)
    _page(d, rows=[["Revenue", "7.6", "8.8"], *ROWS[1:]], say=())
    faults, said = saved(d, "chat.pptx")
    if known:
        assert faults == [] and all_traced(said) and any("8.8 is from the chat" in x and "accounts.csv says 8.94" in x for x in said.splitlines()), said
    else:
        assert points_at(faults, "8.8", "8.94", "accounts.csv"), said


@pytest.mark.parametrize("head", ["EUR k", "EUR m", "EUR", "Item"])
@pytest.mark.parametrize("shown,states", [(("12%", "9%"), {"traced"}), (("9%", "12%"), None), (("13%", "8%"), None)])
def test_a_rate_stored_as_a_decimal_under_a_heading_of_money(tmp_path, head, shown, states):
    """"Churn rate 0.12" on a sheet headed "EUR k" was read as 120 euros, so 12% on the slide was asked about. The heading may be
    right after all ("Gross margin 0.4" in EUR m), so there the cell proves nothing wrong."""
    import deck as D
    import openpyxl
    from pptx import Presentation
    from pptx.util import Inches
    wb = openpyxl.Workbook()
    for r in ([head, "2025", "2026"], ["Revenue", 7620, 8940], ["Churn rate", 0.12, 0.09], ["Gross margin", 0.4, 0.5]):
        wb.active.append(r)
    wb.save(tmp_path / "m.xlsx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "The year held up"
    t = s.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(8), Inches(2)).table
    for i, row in enumerate([["", "2025", "2026"], ["Churn rate", *shown], ["Gross margin", "31%", "33%"]]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    got = D._trace(prs, [D._Source("m.xlsx", str(tmp_path / "m.xlsx"))])
    rate = {x.state for x in got.found if x.item.label.startswith("Churn")}
    assert rate == states if states else "traced" not in rate
    assert head == "Item" or got.wrong == [], [D._wrong_said(x) for x in got.wrong]


@pytest.mark.parametrize("told,said,state", [
    ("The store loses EUR 1.4 m per year.", "Close the store by 31 March to cut losses of EUR 1.4 m per year.", "untraced"),
    ("The store has losses of EUR 1.4 m per year.", "The store loses EUR 1.4 m per year.", "traced"),
    ("The store loses EUR 1.4 m per year.", "Close the store by 31 March to cut losses of EUR 1.9 m per year.", "untraced"),
    ("The store loses EUR 1.4 m per year.", "Sales of the store fell by EUR 1.4 m.", "untraced"),
])
def test_a_loss_the_person_told_in_a_verb_is_the_loss_on_the_slide(told, said, state):
    """The verb gave a plus and the noun a minus, so the person was asked for the source of a figure they had given."""
    import deck as D
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "The case"
    s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1)).text_frame.text = said
    got = D._trace(prs, [D._Source("the chat", text=told, accuse=False, kind="chat")])
    assert [x.state for x in got.found] == [state], [(x.item.shown, x.why) for x in got.found]
