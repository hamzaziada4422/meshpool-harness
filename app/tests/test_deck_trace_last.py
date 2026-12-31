"""The last review of the check of the figures (defaults/skills/slides/deck.py and deck_trace.py): a slide shows another value than the file,
and it may do so on purpose. Nobody can know that from the files, so nothing is judged: both values are told, whatever stands beside the figure.
Where it is open which of two values holds (another file, a sum that the script states, a total of other rows) the figure is not traced, with both
values. All companies and figures are invented."""
import os
import re

import deck_trace_cases as K
import pytest
from test_deck_trace_app import _csv, _turn, _wrongs, home          # noqa: F401 (a fixture)
from test_deck_trace_breaker import here          # noqa: F401 (a fixture)
from trace_fixture import Deck, saved

import deck as D

BOOK = {"group.csv": "EUR m,2024,2025\nRevenue,410.0,440.0\nEBIT,31.0,35.0\nStaff,820,840\n"}
ROWS = [["EUR m", "2024", "2025"], ["Revenue", "410.0", "440.0"], ["EBIT", "31.0", "32.4"], ["Staff", "820", "840"]]
TABLE = ("table", "Revenue and EBIT, EUR m", ROWS)
TITLE = "Revenue and EBIT"


def _look(files, parts, title=TITLE, source="group.csv", chat="", notes="", more=(), claims=(), unread=()):
    """The trace of a deck by hand: one slide, with a source line, speaker notes, further slides before it and the person's message."""
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    path = K.make(K.Case("one", "", "", {}, [*more, (title, parts)], made="plain", source=source), os.getcwd())
    prs = Presentation(str(path))
    if notes:
        prs.slides[len(more)].notes_slide.notes_text_frame.text = notes
    with D._books_open():
        return D._trace(prs, [D._Source(n, n) for n in [*files, *unread]] + [D._Source("the chat", text=chat, accuse=False, kind="chat")] * bool(chat), claims)


def _wrong(t):
    return [D._wrong_said(x) for x in t.wrong]


def _told(t, shown="32.4", also=("35",)):
    """The slide's value and the source's, in one sentence that judges nothing."""
    assert [x.item.shown for x in t.differs] == [shown], _wrong(t)
    said = _wrong(t)[0]
    assert shown in said and all(a in said for a in also) and not re.search(r"(?i)wrong|error|mistake|incorrect|correct", said), said


def _doubt(t, shown="32.4", also=("35",)):
    """Not told as a difference, not traced, and the value of the source is said beside it."""
    x = next(x for x in t.found if x.item.shown == shown)
    assert not t.wrong and x.state == "untraced" and all(a in x.why for a in also), (_wrong(t), x.state, x.why)


def test_with_nothing_beside_it_the_other_value_is_told(here):
    _told(_look(BOOK, [TABLE]))


# ------------------------------------------------------------------------------- the slide, its notes or the cover may say why: told all the same
@pytest.mark.parametrize("words", [
    "EBIT is shown before the EUR 2.6m that closing the depot cost.", "EBIT without the one-off gain of EUR 2.6m.", "Before the write-off EBIT was EUR 35.0m.", "Basis: the group without its ports",
    "* after returns", "2025 leaves out the Turin site, sold in May", "This is the case where the depot closes.", "الأرقام من دون بيع المستودع", "Ohne den Verkauf des Lagers",
])
def test_a_reason_on_the_slide_hides_no_difference(here, words):
    _told(_look(BOOK, [TABLE, ("words", [words])]))
    _told(_look(BOOK, [("bars", "Revenue and EBIT, EUR m", ["2024", "2025"], {"Revenue": [410.0, 440.0], "EBIT": [31.0, 32.4]}), ("words", [words])]))
    _told(_look(BOOK, [TABLE], notes=words))
    _told(_look(BOOK, [("numbers", [("EUR 32.4m", "EBIT", "2025")]), ("words", [words])]), "EUR 32.4m")


def test_a_title_that_says_why(here):
    _doubt(_look(BOOK, [TABLE], "Without the depot EBIT rose in 2025"))          # the figure may be the one without the depot
    _doubt(_look(BOOK, [TABLE], "EBIT before the cost of the depot"))          # another measure than the source has: not the same figure for sure


@pytest.mark.parametrize("source", ["Audited accounts 2025, page 12", "https://example.com/annual-report-2025", "group.csv, EBIT without the gain on the depot", "group.csv. * after returns", "audit.pdf"])
def test_a_source_line_that_names_another_document(here, source):
    _told(_look(BOOK, [TABLE], source=source))


def test_a_cover_that_says_why(here):
    _told(_look(BOOK, [TABLE], more=[("The group in 2025 without the Turin site", [("words", ["For the board"])])]))


def test_the_same_figure_traced_elsewhere_in_the_deck(here):
    files = {**BOOK, "depot.md": "EBIT without the depot was EUR 32.4m in 2025.\n"}
    _doubt(_look(files, [TABLE], more=[("What the depot does", [("words", ["EBIT without the depot was EUR 32.4m in 2025."])])]))


def test_a_whole_column_that_differs_is_told_with_both_values(here):
    rows = [["EUR m", "2024", "2025"], ["Sales", "44.6", "46.3"], ["Costs", "35.4", "36.9"], ["EBIT", "9.2", "9.4"]]
    t = _look({"pl.csv": "EUR m,2024,2025\nSales,44.6,48.9\nCosts,35.4,38.2\nEBIT,9.2,10.7\n"}, [("table", "Sales and EBIT, EUR m", rows)], "Sales and EBIT", "pl.csv")
    assert [x.item.shown for x in t.differs] == ["36.9", "9.4"] and all(v in w for v, w in zip(("38.2", "10.7"), _wrong(t))) and len(t.traced) == 3, _wrong(t)
    x = next(x for x in t.untraced if x.item.shown == "46.3")    # it is the sum of the two under it, so it may be a total of other rows: asked about
    assert "48.9" in x.why, x.why


# ------------------------------------------------------------------------------- 2, 12: a sum that the script states
@pytest.mark.parametrize("name", ["ebit", "e", "sales without Turin"])
@pytest.mark.parametrize("how,missing", [("35.0 - 2.6", "2.6"), ("410.0 - 377.6", "377.6")])
def test_a_stated_sum_that_works_out_is_never_wrong(here, name, how, missing):
    K.write_files(here, BOOK)
    d = Deck()
    d.given("group.csv")
    d.figures({name: ("32.4", how)})
    p = d.page(TITLE, source="group.csv")
    p.table(p.body, [*ROWS[:2], ["EBIT", "31.0", "{" + name + "}" if " " not in name else "32.4"], ROWS[3]], title="Revenue and EBIT, EUR m")
    faults, _ = saved(d, "sum.pptx")
    assert not [w for _, w in faults if "the slide says" in w], faults
    x = next(x for x in d._trace.found if x.item.shown == "32.4")
    assert x.state == "untraced" and missing in x.why and "35" in x.why, (x.state, x.why)


def test_a_sum_whose_part_is_assumed_is_traced_and_the_other_value_is_told(here):
    K.write_files(here, BOOK)
    d = Deck()
    d.given("group.csv")
    d.figures({"ebit": ("32.4", "35.0 - 2.6"), "gain": ("2.6", "assumed")})
    p = d.page(TITLE, source="group.csv")
    p.table(p.body, [*ROWS[:2], ["EBIT", "31.0", "{ebit}"], ROWS[3]], title="Revenue and EBIT, EUR m")
    faults, said = saved(d, "sum.pptx")
    assert not d._trace.wrong and not d._trace.untraced and "group.csv says 35" in said, (faults, said)


def test_a_stated_sum_that_does_not_work_out_is_still_named(here):
    K.write_files(here, BOOK)
    d = Deck()
    d.given("group.csv")
    d.figures({"ebit": ("32.4", "35.0 - 3.6")})
    p = d.page(TITLE, source="group.csv")
    p.table(p.body, [*ROWS[:2], ["EBIT", "31.0", "{ebit}"], ROWS[3]], title="Revenue and EBIT, EUR m")
    faults, _ = saved(d, "sum.pptx")
    assert [w for _, w in faults if "32.4" in w], faults


# ------------------------------------------------------------------------------- 3: one point off a line that a source gives the rule for
SHARE = {"share.md": "Share was 18% in 2025.\n\nSuppliers add about 1.5 points of share a year.\n"}


def _line(values, words=(), notes=""):
    years = [str(2025 + i) for i in range(len(values))]
    parts = [("line", "Share of sales, %", years, {"Share": values})] + [("words", list(words))] * bool(words)
    return _look(SHARE, parts, "Share of sales", "share.md; team projection at 1.5 points a year", notes=notes)


@pytest.mark.parametrize("values", [[18, 19.5, 21, 22.5, 24, 24, 24], [18, 19.5, 21, 22.5, 24, 25, 25], [18, 19.5, 21, 22.5, 24, 25.5, 24], [18, 19.5, 21, 18, 18, 25.5, 27]])
def test_a_line_that_stays_level_or_turns_follows_another_rule(here, values):
    t = _line(values)
    assert not t.wrong, _wrong(t)


def test_a_dip_is_told_whatever_the_slide_says_of_it(here):
    assert [x.item.period for x in _line([18, 19.5, 21, 22.5, 21, 25.5, 27]).wrong] == ["2029"]
    assert [x.item.period for x in _line([18, 19.5, 21, 22.5, 21, 25.5, 27], ["The plant is rebuilt in 2029"]).wrong] == ["2029"]
    assert [x.item.period for x in _line([18, 19.5, 21, 22.5, 21, 25.5, 27], notes="The plant is rebuilt in 2029.").wrong] == ["2029"]


# ------------------------------------------------------------------------------- 4: numbers that are not counted
@pytest.mark.parametrize("words", ["The project pays back in 28 months", "9 out of 10 buyers come back", "We pay suppliers after 54 days"])
def test_never_all_over_a_number_that_was_passed_by(here, words):
    right = [*ROWS[:2], ["EBIT", "31.0", "35.0"], ROWS[3]]
    t = _look(BOOK, [("table", "Revenue and EBIT, EUR m", right), ("words", [words])])
    assert len(t.traced) == t.total == 6
    said = D._count_said(t, [1])[0]
    assert said == "6 figures traced. Other numbers on the slides were not compared.", said
    assert D._count_said(_look(BOOK, [("table", "Revenue and EBIT, EUR m", right)]), [1])[0] == "6 figures traced."


@pytest.mark.parametrize("words", ["Orders came back in spring 2025", "Closed on 31 December 2025", "The board met on 14 March and on 2 June", "Status: 12.05.2025", "From Q3 2024 to 2025/26"])
def test_a_year_or_a_date_is_no_number_that_was_left_out(here, words):
    right = [*ROWS[:2], ["EBIT", "31.0", "35.0"], ROWS[3]]
    assert D._count_said(_look(BOOK, [("table", "Revenue and EBIT, EUR m", right), ("words", [words])]), [1])[0] == "6 figures traced."


def test_the_line_under_the_reply_says_it_in_both_languages():
    import json
    from pathlib import Path

    from meshpool_harness import checks as CK
    d = {"source": True, "done": 6, "total": 6, "slides": [], "unread": [], "differ": [], "passed": True}
    assert CK._traced_said(d) == "6 figures traced. Other numbers on the slides were not compared."
    assert CK._traced_said({**d, "passed": False}) == "6 figures traced."
    at = Path(CK.__file__).parent / "ui" / "strings"
    en, ar = (json.loads((at / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    assert en["chk.not_compared"] in CK._traced_said(d) and en["chk.traced_all"].replace("{n}", "6") in CK._traced_said(d)
    assert ar["chk.not_compared"] and "{n}" in ar["chk.traced_all"]


# ------------------------------------------------------------------------------- 6, 8, 13: another file, or the message
@pytest.mark.parametrize("text", ["EBIT for 2025 was restated to EUR 32.4m after the audit.\n", "After the audit, operating profit for 2025 comes out at EUR 32.4m, as the depot was written down.\n"])
def test_another_file_has_the_value(here, text):
    t = _look({**BOOK, "audit.md": text}, [TABLE])
    assert not t.wrong, _wrong(t)
    x = next(x for x in t.found if x.item.shown == "32.4")
    assert x.state == "traced" or "audit.md" in x.why and "35" in x.why, (x.state, x.why)


@pytest.mark.parametrize("chat", ["Take the one-off gain on the depot, 2.6 million, out of the 2025 EBIT.", "The 2025 EBIT is not final, it came down last week.", "The EBIT in the file is wrong, I will send it again.",
                                  "Sors le gain du dépôt de l'EBIT 2025, 2,6 millions."])
def test_a_message_that_speaks_of_it_hides_no_difference(here, chat):
    _told(_look(BOOK, [TABLE], chat=chat))


def test_a_message_that_says_nothing_of_it_excuses_nothing(here):
    assert _look(BOOK, [TABLE], chat="Make one slide from the file, please.").wrong


# ------------------------------------------------------------------------------- 7: a total of the rows that are shown
SHOPS = {"shops.csv": "\"Sales, EUR m\",2024,2025\nLeeds,41.0,44.0\nYork,30.0,33.0\nHull,20.0,22.0\nBath,9.0,8.0\nTruro,5.0,4.0\nTotal,105.0,111.0\n"}


@pytest.mark.parametrize("total", ["99.0", "101.0"])
def test_a_total_over_fewer_rows_than_the_source_has(here, total):
    rows = [["Sales, EUR m", "2024", "2025"], ["Leeds", "41.0", "44.0"], ["York", "30.0", "33.0"], ["Hull", "20.0", "22.0"], ["Total", "105.0", total]]
    _doubt(_look(SHOPS, [("table", "Sales by shop, EUR m", rows)], "Sales by shop", "shops.csv"), total, ("111",))


# ------------------------------------------------------------------------------- 9: a file that could not be read
def test_a_file_that_cannot_be_read_hides_no_difference(here):
    (here / "audit.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 4000)
    t = _look(BOOK, [TABLE], unread=["audit.xlsx"])
    assert t.unread
    _told(t)


def test_a_sent_file_that_cannot_be_read_is_named_beside_the_difference(home):
    from test_deck_trace_app import BAD, _hand, _old
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    assert _wrongs(_turn(work, "u1")[0])
    (work / "audit.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 4000)
    _old(work / "audit.xlsx")
    report, told, line = _turn(work, "u2", sent=("accounts.csv", "audit.xlsx"))
    assert len(_wrongs(report)) == 1 and "8.8" in _wrongs(report)[0] and "8.94" in _wrongs(report)[0] and "audit.xlsx" in line, (told, line)
