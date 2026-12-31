"""A figure on a slide that has another value in its source. Whether it was changed on purpose no program can know, so the check states two values and
judges nothing: the writer is asked once, and what stays is told to the person as it is. All companies and figures are invented."""
import os
import re

import deck_trace_cases as K
import pytest
from test_deck_trace_app import BAD, _csv, _hand, home  # noqa: F401 (home is a fixture)
from test_deck_trace_breaker import here  # noqa: F401 (a fixture)
from trace_fixture import BUILD, FACTS, HEAD, ROWS, Deck, saved

import deck as D
from meshpool_harness import checks as CK
from meshpool_harness import deck_trace as DT
from meshpool_harness import office_finish as OF

JUDGES = re.compile(r"(?i)\bwrong|\berrors?\b|mistake|incorrect|not right|before you send|خطأ|خاطئ|صحّح|غلط")


def _gate(home, sent, run, request="Make a deck on the year"):
    import time
    CK.begin(run)
    return OF.Gate(home / "work", time.time() - 60, home / "session", render=False, request=request, sent=sent)


def _figures(text):
    """What a message says of the figures, without the lines on other things."""
    return "\n".join(x for x in text.splitlines() if "slide" in x.lower() and re.search(r"\d", x) or "another value" in x)


# ------------------------------------------------------------------------------- what is said
def test_the_owners_three_figures_are_told_with_both_values_and_the_right_deck_with_none(here):
    import runpy
    import sys
    (here / "facts.md").write_text(FACTS, encoding="utf-8")
    (here / "build.py").write_text(BUILD, encoding="utf-8")
    was = sys.argv
    try:
        for args, many in ((["bad"], 3), ([], 0)):
            sys.argv = ["build.py", *args]
            got = []
            real, D._trace = D._trace, lambda *a, _r=D._trace, **k: got.append(_r(*a, **k)) or got[-1]
            try:
                runpy.run_path("build.py")
            finally:
                D._trace = real
            said = [D._wrong_said(x) for x in got[-1].differs]
            assert len(said) == many, said
            assert not JUDGES.search(" ".join(said)) and all("facts.md" in x for x in said)
    finally:
        sys.argv = was


def test_save_asks_for_the_right_value_or_the_reason_and_judges_nothing(here):
    K.write_files(here, {"accounts.csv": "EUR m,2025,2026\nRevenue,7.62,8.94\nEBITDA,1.21,1.63\n"})
    d = Deck()
    d.given("accounts.csv")
    p = d.page("The year held up", source="accounts.csv")
    p.table(p.body, [["EUR m", "2025", "2026"], ["Revenue", "7.6", "8.8"], ["EBITDA", "1.2", "1.6"]], title="Key figures, EUR m")
    faults, said = saved(d, "a.pptx")
    line = [w for _, w in faults if "8.8" in w]
    assert len(line) == 1 and "accounts.csv says 8.94" in line[0] and not JUDGES.search(line[0]), faults
    assert "correct it, or, if the change is meant, keep it and say why" in said, said


# ------------------------------------------------------------------------------- the turn
def test_a_figure_that_differs_goes_back_once_and_stays_when_it_is_meant(home):
    work = home / "work"
    sent = str(_csv(work))
    _hand(work / "Year.pptx", BAD)
    g = _gate(home, [sent], "d1")
    msg = g.step("Done.")
    assert "8.8" in msg and "8.94" in msg and "keep it and say why" in msg and not JUDGES.search(msg), msg
    _hand(work / "Year.pptx", BAD, words="Revenue is shown without the shop in the north")          # the writer keeps the figure and says why
    kept = (work / "Year.pptx").read_bytes()
    assert g.step("Done.") == "" and g.rounds == 1
    assert (work / "Year.pptx").read_bytes() == kept, "the writer's reason was taken off the slide again"
    assert "slide 1 has 8.8 for Revenue, 2026, and accounts.csv has 8.94" in g.note and not JUDGES.search(g.note), g.note
    line = CK.summary("d1")["line"]
    assert "7 of 8 figures traced. Look at slide 1." in line and not JUDGES.search(line), line


def test_the_record_and_the_arabic_note_judge_nothing_either(home):
    import json
    work = home / "work"
    sent = str(_csv(work))
    _hand(work / "Year.pptx", BAD)
    g = _gate(home, [sent], "d2", request="اعمل عرضا عن السنة من الملف")
    while g.step("تم."):
        assert g.rounds < 3
    assert "8.8" in g.note and "8.94" in g.note and "الشريحة 1" in g.note and not JUDGES.search(g.note), g.note
    data = json.loads(next((home / "session" / "figures").glob("*.json")).read_text(encoding="utf-8"))
    assert data["differs"] == 1 and not JUDGES.search(json.dumps(data, ensure_ascii=False)), data


def test_what_is_wrong_in_other_ways_is_still_called_not_right_yet(home):
    fail = {"rule": "text", "message": "Slide 2: the title is cut off", "scope": "content", "n": 1}
    other = {"rule": "figure:differs", "message": "Slide 1: Revenue: the slide says 8.8, a.csv says 8.94", "scope": "content", "n": 1, "differs": {}}
    msg = OF.fix_message({"files": [{"file": "Year.pptx", "tool": "check_deck", "fails": [other, fail], "unchecked": [], "error": ""}]})
    first, _, rest = msg.partition("These figures have another value in their source.")
    assert "not right yet" in first and "cut off" in first and "8.94" not in first and "8.94" in rest, msg


# ------------------------------------------------------------------------------- what is not found
def _told(home, run, words, files=()):
    work = home / "work"
    sent = [str(_csv(work))] + [str(_csv(work, text, name)) for name, text in files]
    _hand(work / "Year.pptx", words=words)
    g = _gate(home, sent, run)
    return g.step("Done.")


def test_a_figure_without_a_source_is_asked_for_and_not_taken_out(home):
    msg = _told(home, "n1", "The coast took 37% of all loads")
    assert "37%" in msg and "take out" not in msg and "ask the person where it comes from" in msg and "it is an assumption" in msg, msg


def test_a_figure_that_a_second_file_gives_is_not_in_none_of_the_sources(home):
    work = home / "work"
    sent = [str(_csv(work)), str(_csv(work, "After the audit revenue for 2026 comes out at EUR 8.8m.\n", "audit.md"))]
    _hand(work / "Year.pptx", BAD)
    msg = _gate(home, sent, "n2").step("Done.")
    assert "audit.md" in msg and "8.94" in msg and "were not found" not in msg, msg


# ------------------------------------------------------------------------------- where the match is open
@pytest.mark.parametrize("files, parts, title", [
    ({"budget 2025.csv": "EUR m,2025\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Group, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "EUR m,2024\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "CHF m,2025\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "EUR m,2025\nInvoices outstanding,260.0\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Invoices", "247.7"]]), "How the year went"),
], ids=["budget and actual", "another year", "other money", "a near name"])
def test_where_it_is_open_whether_the_two_are_one_figure_nothing_is_told_as_differing(here, files, parts, title):
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    path = K.make(K.Case("one", "", "", {}, [(title, [parts])], made="plain", source="Company figures"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())
    assert t.total and not t.differs, [D._wrong_said(x) for x in t.differs]


def test_a_figure_that_rounds_to_the_source_is_traced(here):
    K.write_files(os.getcwd(), {"a.csv": "EUR m,2025,2026\nRevenue,7.62,8.94\n"})
    from pptx import Presentation
    path = K.make(K.Case("one", "", "", {}, [("The year", [("table", "Key figures, EUR m", [["", "2025", "2026"], ["Revenue", "7.6", "8.9"]])])], made="plain", source="a.csv"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source("a.csv", "a.csv")], ())
    assert len(t.traced) == t.total == 2


# ------------------------------------------------------------------------------- one figure in the person's words and in the writer's
def _states(sources, words, title="Close the store"):
    from pptx import Presentation
    path = K.make(K.Case("one", "", "", {}, [(title, [("words", [words])])], made="plain", source="Company figures"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), sources, ())
    return [(x.item.shown, x.state) for x in t.found]


@pytest.mark.parametrize("chat, slide", [
    ("The store loses EUR 1.4 m per year.", "Close the store by 31 March to cut losses of EUR 1.4 m per year."), ("The store loses EUR 1.4 m.", "Close the store to cut losses of EUR 1.4 m"),
    ("The store made a loss of EUR 1.4 m per year.", "Close the store to cut losses of EUR 1.4 m per year."),
])
def test_what_to_do_about_a_loss_is_no_name_of_it(here, chat, slide):
    assert _states([D._Source("the chat", text=chat, accuse=False, kind="chat")], slide) == [("EUR 1.4 m", "traced")]


def test_a_row_called_growth_is_that_of_the_row_over_it(here):
    K.write_files(os.getcwd(), {"m.csv": "EUR,2025\nRevenue,4200000\nGrowth,12.5%\nDiscount rate,8%\n"})
    assert _states([D._Source("m.csv", "m.csv")], "Revenue grew 12.5% to EUR 4,200,000 in 2025", "The year") == [("12.5%", "traced"), ("EUR 4,200,000", "traced")]
    assert _states([D._Source("m.csv", "m.csv")], "Staff grew 12.5% in 2025", "The year") == [("12.5%", "untraced")]


def test_a_sentence_whose_first_clause_has_no_figure_of_its_own_is_read(here):
    chat = "Revenue grew by EUR 16.7m in 2025, EBITDA by EUR 3.4m."
    assert _states([D._Source("the chat", text=chat, accuse=False, kind="chat")], chat, "The year") == [("EUR 16.7m", "traced"), ("EUR 3.4m", "traced")]


# ------------------------------------------------------------------------------- the same deck, the same answer
AGAIN = '''
import sys
sys.path[:0] = [{slides!r}, {tests!r}]
import deck as D
import deck_trace_cases as K
from pptx import Presentation
ROWS = [["EUR m", "2024", "2025"], ["Revenue", "410.0", "440.0"], ["EBIT", "31.0", "32.4"], ["Staff cost", "82.0", "88.0"]]
for source, words in (("north.csv", ""), ("north.csv", "Staff cost grew to EUR 84m in 2025"), ("Company figures", "Sales cost EUR 82.0m in the north and south"), ("north.csv, south.csv", "Turnover of the group and its shops rose 7.3%")):
    for names in (["north.csv"], ["north.csv", "south.csv", "west.csv"]):
        path = K.make(K.Case("one", "", "", {{}}, [("Revenue and EBIT", [("table", "Revenue and EBIT, EUR m", ROWS), *([("words", [words])] if words else [])])], made="plain", source=source), ".")
        with D._books_open():
            t = D._trace(Presentation(str(path)), [D._Source(n, n) for n in names], ())
        for x in t.found:
            print(x.item.shown, x.state, x.should, x.why, x.fact and (x.fact.file, x.fact.place), [(o.file, o.place) for o in x.others], sep="|")
'''


def test_the_same_deck_gets_the_same_answer_in_every_start_of_python(here):
    """The words of a name are a set, and a set comes in another order in every start: the file name in the source line was read in two ways."""
    import subprocess
    import sys
    from pathlib import Path
    text = "EUR m,2024,2025\nRevenue,410.0,440.0\nEBIT,31.0,35.0\nStaff cost,82.0,84.0\n"
    K.write_files(here, {"north.csv": text, "south.csv": text.replace("35.0", "36.0"), "west.csv": text.replace("410.0", "411.0")})
    (here / "again.py").write_text(AGAIN.format(slides=str(Path(D.__file__).parent), tests=str(Path(K.__file__).parent)), encoding="utf-8")
    got = set()
    for seed in range(1, 7):
        r = subprocess.run([sys.executable, "again.py"], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONIOENCODING": "utf-8"})
        assert r.returncode == 0, r.stderr
        got.add(r.stdout)
    assert len(got) == 1 and "32.4" in next(iter(got)), got


# ------------------------------------------------------------------------------- what the writer reads of the sources
def _reads(why_unread=(), sources=(("file", "hr.xlsx"),), partly=()):
    figure = {"slide": 2, "shown": "385", "label": "عدد الموظفين", "told": False}
    return DT.tell({"files": [{"file": "d.pptx", "figures": {"tell": [figure], "sources": [{"kind": k, "name": n} for k, n in sources], "why_unread": [list(x) for x in why_unread], "partly": list(partly)}}]})


def test_a_figure_that_was_not_found_is_not_said_to_be_in_no_source():
    """Nine headcounts of an Arabic deck stood in the English workbook, and the writer read that they stand in none of the sources."""
    said = _reads()
    assert "were not found under the name they have on the slide (looked at: hr.xlsx)" in said and "none of the sources" not in said and "Not looked at" not in said


def test_files_left_out_for_time_are_listed_apart():
    said = _reads([("big1.xlsx", DT._TOO_SLOW), ("big2.xlsx", DT._TOO_SLOW), ("old.xlsx", "is locked with a password")], [("file", "hr.xlsx"), ("folder", "big1.xlsx"), ("folder", "big2.xlsx"), ("folder", "old.xlsx")])
    assert "(looked at: hr.xlsx)" in said and "Not looked at: big1.xlsx, big2.xlsx. Left out, because it takes too long" in said and "old.xlsx is locked with a password." in said
    alone = _reads([("big1.xlsx", DT._TOO_SLOW)], [("folder", "big1.xlsx")])
    assert "have no source: no file could be looked at" in alone and "Not looked at: big1.xlsx." in alone
    assert "have no source: no file was given for them" in _reads((), ())
