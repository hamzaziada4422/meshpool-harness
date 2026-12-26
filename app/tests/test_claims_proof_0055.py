"""The proof behind an objection of the reader (engines/review/claims.py), on companies of its own: sizes, scripts, sums, dates and terms. Until the
evening of 26 December 2026 code dropped what it could not follow, searched for any sum that gives a figure, and wrote sentences such as "in none
of the files, and no simple sum gives it". Now what is neither proven nor refuted is a question for the agent (test_three_outcomes_0055.py), so
the cases below that were dropped or told that way are open here, and "reader" is what the agent gets."""
import sys
from datetime import date
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

openpyxl = pytest.importorskip("openpyxl")

from engines.review import claims as C  # noqa: E402
from engines.review import together as T  # noqa: E402
from engines.sheets import said as S  # noqa: E402

NOTES = """Commitments are $260 million. Called so far: $185 million.
Gross return: 19.3%.
Tranche 2 pays 410 basis points.
The gearing limit is 4.25x until 30 June 2027, and 3.75x after that date.
Rent is paid quarterly in advance.
Signing is planned for 9 April 2026. The offer runs out on 20 March 2026.
"""


@pytest.fixture
def folder(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in [["Tarrant Mills, plan, GBP million"], ["Line", "2025", "2026", "2027"], ["Sales", 88.4, 93.1, 97.7], ["EBITDA", 13.6, 14.9, 12.8], ["Net debt", 41.0, 33.5, 27.2]]:
        ws.append(r)
    due = wb.create_sheet("Arrears (GBP)")
    for r in [["Tenant", "Current", "Late"], ["Osier Books", 41200, 6350], ["Pell & Daughters", 28750, 9480], ["Tansy Cafe", 15300, 1210]]:
        due.append(r)
    kw = wb.create_sheet("Meters")
    for r in [["Site", "Reading", "Staff"], ["North", 51875, 14], ["South", 47310, 9], ["West", 60220, 21]]:
        kw.append(r)
    ar = wb.create_sheet("Margin")
    for r in [["Branch", "2025", "2026"], ["Jazan", .214, .193], ["Tabuk", .155, .172]]:
        ar.append(r)
    for row in ar.iter_rows(min_row=2, min_col=2):
        for c in row:
            c.number_format = "0.0%"
    wb.save(tmp_path / "Tarrant.xlsx")
    (tmp_path / "Notes.txt").write_text(NOTES, encoding="utf-8")
    return tmp_path


def _asked(folder, quote, figure, lang="en", **p):
    """What code makes of an objection. at and calc name a cell as Sheet!B3."""
    job = T.Job([], "How do things stand?", folder, None, quote, lang)
    for t in C.given(job).tables:
        for k in ("at", "calc"):
            if k in p:
                p[k] = p[k].replace(t.sheet.split(" ")[0] + "!", t.id + "!")
    return C.holds(dict(quote=quote, figure=figure, **p), job)


def _open(x):
    return isinstance(x, C.Ask) and str(x) in {v for v in C._SAY["open"].values()}


def _fact(x):
    return isinstance(x, str) and bool(x) and not isinstance(x, C.Ask)


# ---- 1. nowhere ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("quote, figure, more, place", [
    ("The revolving loan is £13.6 million.", "£13.6 million", {}, "EBITDA, 2025"),
    ("Tranche 1 pays 410 basis points.", "410 basis points", {}, "Tranche 2 pays 410 basis points."),
    ("The net return is 19.3%.", "net", {"against": "Gross return: 19.3%."}, "Gross return: 19.3%."),
    ("EBITDA comes to £13.6 million in 2027.", "£13.6 million", {}, "EBITDA, 2025")])
def test_of_a_figure_that_stands_for_something_else_the_agent_reads_where(folder, quote, figure, more, place):
    got = _asked(folder, quote, figure, at="nowhere", **more)
    assert _open(got) and "none of the files" not in got.reader and (place in got.reader or "Notes.txt" in got.reader)


def test_nowhere_is_said_only_to_the_agent_and_only_when_it_was_looked_up(folder):
    got = _asked(folder, "The revolving loan is £17.3 million.", "£17.3 million", at="nowhere")
    assert _open(got) and "£17.3 million is in none of the files as it is written." in got.reader and "sum" not in got.reader


@pytest.mark.parametrize("quote, figure", [("EBITDA is £13.6 million in 2025.", "£13.6 million"),
                                           ("The gross return is 19.3%.", "19.3%"), ("£75 million is still uncalled, from commitments of $260 million.", "$260 million")])
def test_a_right_figure_that_the_reader_did_not_find_stays(folder, quote, figure):
    assert _asked(folder, quote, figure, at="nowhere") is False


def test_a_sentence_without_a_period_means_the_last_one_of_its_row(folder):
    """The plan runs from 2025 to 2027. "EBITDA is £13.6 million" may be this year's or a slip in the year, so it is asked about. The last one is
    right, except when the reader points to another year of the row: then the text around the sentence may speak of that year."""
    assert _open(_asked(folder, "EBITDA is £13.6 million.", "£13.6 million", at="nowhere"))
    assert _asked(folder, "EBITDA is £12.8 million.", "£12.8 million", at="nowhere") is False
    assert _asked(folder, "EBITDA is £12.8 million.", "£12.8 million", at="Meters!B2") is False
    assert _open(_asked(folder, "EBITDA is £12.8 million.", "£12.8 million", at="Plan!C4", right="£14.9 million"))


# ---- 2. the size is a part of the value -----------------------------------------------------------------------------------------------
def test_the_unit_of_the_sheet_counts_where_the_column_gives_none(folder):
    got = _asked(folder, "Osier Books owes £6.35 million.", "£6.35 million", at="Arrears!C2", right="£6,350")
    assert _open(got) and "Arrears (GBP) C2 (Osier Books, Late): £6,350" in got.reader         # the sentence does not say that it is what is late
    assert "£6,350, not £6.35 million" in _asked(folder, "Osier Books is late with £6.35 million.", "£6.35 million", at="Arrears!C2", right="£6,350")
    assert _asked(folder, "Osier Books owes £6,350.", "£6,350", at="Arrears!C2", right="£6.35 million") is False


def test_a_size_that_nothing_in_the_file_gives_is_a_question(folder):
    got = _asked(folder, "The north used 51.9 million kWh.", "51.9 million", at="Meters!B2", right="51,875")
    assert _open(got) and "51,875" in got.reader
    assert _asked(folder, "The north used 51,875 kWh.", "51,875", at="Meters!B2", right="51.9 million") is False
    assert _open(_asked(folder, "The north used 47,310 kWh.", "47,310", at="Meters!B2", right="51,875"))
    assert _fact(_asked(folder, "The reading of the north is 47,310 kWh.", "47,310", at="Meters!B2", right="51,875"))


# ---- 3. the sentence of code --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("calc", ["260-185", "260 - 185", "$260 million - $185 million", "260000000-185000000"])
def test_a_sum_from_the_words_of_a_file_keeps_their_size(folder, calc):
    wrong = _asked(folder, "So $85 million is still uncalled.", "$85 million", calc=calc, right="$75 million")
    assert _open(wrong) and "75,000,000" in wrong.reader       # the sentence does not name what is taken from what
    named = _asked(folder, "Of $260 million, $185 million was called, so $85 million is left.", "$85 million", calc=calc, right="$75 million")
    assert _fact(named) and "$75 million, not $85 million" in named
    assert _asked(folder, "So $75 million is still uncalled.", "$75 million", calc=calc, right="$85 million") is False      # the danger: a right one confirmed as wrong


def test_a_size_written_out_in_the_sum_counts_once(folder):
    (folder / "Fee.txt").write_text("The fee is 1.35% of the commitments.", encoding="utf-8")
    line = "The fee is 1.35% of the commitments of $260 million, or {}."
    got = _asked(folder, line.format("$3.15 million"), "$3.15 million", calc="260*1000000*1.35/100", right="$3.51 million")
    assert "$3.51 million, not $3.15 million" in got
    assert _asked(folder, line.format("$3.51 million"), "$3.51 million", calc="260*1000000*1.35/100", right="$3.15 million") is False


@pytest.mark.parametrize("title, unit", [("Umsatz in Mio. EUR", "€m"), ("Value USD", "$"), ("Bilanz, TEUR", "€k"), ("Rooms", "rooms"), ("Reading", "")])
def test_a_title_gives_the_unit_with_its_size(tmp_path, title, unit):
    """Read from a real workbook since the figure book itself takes the unit from a title."""
    import openpyxl
    wb = openpyxl.Workbook()
    for row in (["Line", title], ["North", 51.5], ["South", 38.2]):
        wb.active.append(row)
    wb.save(tmp_path / "Book.xlsx")
    t = C.given(T.Job([], "", tmp_path)).tables[0]
    assert C._unit(t, 2, 2) == unit


@pytest.mark.parametrize("calc", ["185*2%", "185*2/100", "185*0.02"])
def test_a_percentage_of_an_amount(folder, calc):
    (folder / "Fee.txt").write_text("The fee is 2% a year of what is called.", encoding="utf-8")
    assert "$3.7 million, not $2.7 million" in _asked(folder, "The fee is 2% of $185 million and comes to $2.7 million.", "$2.7 million", calc=calc, right="$3.7 million")
    assert _asked(folder, "The fee is 2% and comes to $3.7 million.", "$3.7 million", calc=calc, right="$2.7 million") is False


@pytest.mark.parametrize("quote, figure, calc, right", [
    ("Net debt falls to £27.2 million.", "£27.2 million", "Plan!D5/Plan!D4", "2.1x"),                      # a ratio is no amount
    ("The gross return is 19.3%.", "19.3%", "260-185", "$75 million"),                                    # and an amount no share
    ("Net debt falls by £13.8 million.", "£13.8 million", "Plan!B5-Plan!D5", "£14.6 million"),            # right, whatever the reader says
    ("Sales grow by 5.3%.", "5.3%", "(Plan!C3-Plan!B3)/Plan!B3*100", "5.5%"), ("Sales grow by 5.3%.", "5.3%", "Plan!C3/Plan!B3-1", "5.5%")])
def test_a_sum_that_does_not_speak_of_the_figure_proves_nothing(folder, quote, figure, calc, right):
    assert not _fact(_asked(folder, quote, figure, calc=calc, right=right))


def test_every_value_told_as_right_is_another_one_of_the_same_kind(folder):
    """The rule itself, over many wrong figures: what stands before "not" was worked out, differs from the figure, and is never an empty amount."""
    shapes = {"{:,.1f}": ["£{} million", "£{}m", "GBP {} million"], "{:,.0f}": ["£{} million"], "{:,.3f}": ["£{}bn"]}
    for calc, true in (("Plan!B5-Plan!D5", 13.8e6), ("SUM(Plan!B4:D4)", 41.3e6), ("Plan!B3*2", 176.8e6), ("Plan!D4-Plan!C4", -2.1e6)):
        for form, texts in shapes.items():
            for text in texts:
                scale = 1e9 if "bn" in text else 1e6
                for off in (.2, .9, 1.004, 1.3, 11, 1000):
                    figure = text.format(form.format(abs(true) * off / scale))
                    got = _asked(folder, f"It is {figure}.", figure, calc=calc, right="")
                    if got is False or "not " + figure not in got:
                        continue
                    have = S.mentions(got.split(", not ")[0].rsplit(": ", 1)[1])
                    assert len(have) == 1 and abs(have[0].value - abs(true)) <= have[0].half * 1.01 and have[0].value > 0, got
                    assert abs(have[0].value - S.mentions(figure)[0].value) > 0, got


def test_a_growth_rate_over_some_years_can_be_worked_out(folder):
    got = _asked(folder, "Sales grow by 7.4% a year.", "7.4%", calc="(Plan!D3/Plan!B3)^(1/2)-1", right="5.1%")
    assert _open(got) and "0.0513" in got.reader and "£88.4m" in got.reader                    # it names no year
    assert "5.1%, not 7.4%" in _asked(folder, "From 2025 to 2027 sales grow by 7.4% a year.", "7.4%", calc="(Plan!D3/Plan!B3)^(1/2)-1", right="5.1%")


# ---- 4. words, names, dates, spans ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("quote, figure, more, holds", [
    ("Only one tenant is late by more than £5,000.", "one", {"calc": "COUNT(Arrears!C2,Arrears!C3)", "right": "two"}, "2"),
    ("EBITDA rises in 2027.", "rises", {"calc": "Plan!D4-Plan!C4", "right": "falls"}, "12.8"),
    ("Rent is paid monthly.", "monthly", {"against": "Rent is paid quarterly in advance.", "right": "quarterly"}, "quarterly"),
    ("In 2028 the gearing of 2.0x stays below the limit of 4.25x.", "4.25x", {"against": "The gearing limit is 4.25x until 30 June 2027, and 3.75x after that date.", "right": "3.75x"}, "3.75x"),
    ("Signing is on 9 April 2026, and the offer runs out two days earlier, on 20 March 2026.", "two days", {"calc": "(31-20)+9", "right": "20 days"}, "20"),
    ("The largest site is South.", "South", {"at": "Meters!A4", "right": "West"}, "West")])
def test_what_code_cannot_read_is_asked_with_what_the_files_say(folder, quote, figure, more, holds):
    got = _asked(folder, quote, figure, **more)
    assert _open(got) and holds in got.reader


def test_the_first_of_a_rank_is_borne_out(folder):
    got = _asked(folder, "The largest site is South, with 47,310.", "South", at="Meters!A4", calc="MAX(Meters!B2:B4)", right="West, with 60,220")
    assert _open(got) and "B4 (West, Reading): 60,220" in got.reader
    assert _asked(folder, "The largest site is West, with 60,220.", "West", at="Meters!A3", calc="MAX(Meters!B2:B4)", right="South") is False


# ---- 5. digits of two scripts ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("figure, right", [("١٥٫٥٪", "١٩٫٣٪"), ("۱۵٫۵٪", "۱۹٫۳٪"), ("15.5%", "19.3%"), ("15,5 %", "19,3 %")])
def test_the_value_is_written_with_the_digits_of_the_figure(folder, figure, right):
    line = f"2026: Tabuk 17.2% / ۱۷٫۲٪ / ١٧٫٢٪, Jazan {figure}"                      # Latin, Persian and Arabic digits in one line
    got = _asked(folder, line, figure, calc="AVERAGE(Margin!C2:C2)", right=right)
    assert _fact(got) and right in got
    for word in got.split():
        kinds = {"latin" if "0" <= c <= "9" else "arabic" if "\u0660" <= c <= "\u0669" else "persian" for c in word if c.isdigit()}
        assert len(kinds) < 2, got


def test_a_wrong_direction_is_not_told_as_a_wrong_figure(folder):
    got = _asked(folder, "أما هامش جازان فارتفع إلى ١٩٫٣٪.", "١٩٫٣٪", "ar", calc="Margin!C2-Margin!B2", right="انخفض إلى ١٩٫٣٪ (من ٢١٫٤٪)")
    assert _open(got) and "21.4%" in got.reader and "19.3%" in got.reader and "وليس" not in got


@pytest.mark.parametrize("line, date, stands", [
    ("The roof is due on 1 May 2026.", "1 May 2026", False), ("The roof is due on 1 April 2026.", "1 April 2026", True), ("The roof is due in April 2026.", "April 2026", True),
    ("Roof, prévu pour le 1er mai 2026.", "1er mai 2026", False), ("موعد Roof هو 1 مايو 2026.", "1 مايو 2026", False), ("The lift is due on 12 May 2026.", "12 May 2026", False)])
def test_a_date_written_as_text_in_a_cell_is_a_date(tmp_path, line, date, stands):
    """Every date of a CSV is text. Seven of the 189 wrong everyday replies were lost on it."""
    (tmp_path / "tasks.csv").write_text("Task,Due\nRoof,2026-04-01\nLift,5 December 2026\n", encoding="utf-8")
    job = T.Job([], "When is it due?", tmp_path, None, line)
    at = "T1!B3" if "lift" in line else "T1!B2"
    got = C.holds({"kind": "claim", "quote": line, "figure": date, "at": at, "right": "5 December 2026" if "lift" in line else "1 April 2026"}, job)
    assert got is False if stands else date in got and ("2026-04-01" in got or "5 December 2026" in got)


# ---- a figure that was worked out in a way code does not know -----------------------------------------------------------------------
@pytest.mark.parametrize("lang, quote, figure", [
    ("en", "Sales grow by 4.6% a year until 2027.", "4.6%"), ("en", "The plan earns an IRR of 23.8%.", "23.8%"), ("en", "The blended margin is 455 basis points.", "455 basis points"),
    ("en", "The money comes back 1.83x.", "1.83x"), ("de", "Der Umsatz wächst um 5,1 % im Jahr.", "5,1 %"), ("ar", "تنمو المبيعات بنسبة 5.1% سنويًا.", "5.1%")])
def test_a_rate_in_no_file_may_be_worked_out_so_the_agent_is_asked_about_it(folder, lang, quote, figure):
    got = _asked(folder, quote, figure, lang, at="nowhere")
    assert _open(got) and f"{figure} is in none of the files" in got.reader


@pytest.mark.parametrize("quote, figure", [("The 43 stores stay open.", "43"), ("The deferred payment is £7.7 million.", "£7.7 million")])
def test_a_count_or_an_amount_in_no_file_is_asked_about_like_a_rate(folder, quote, figure):
    got = _asked(folder, quote, figure, at="nowhere")
    assert _open(got) and "in none of the files" in got.reader


def test_a_yearly_rate_that_code_could_work_out_is_open_until_somebody_names_the_sum(folder):
    """A sum that happens to give the figure refutes nothing; the one that the reader or the sentence names does."""
    assert _open(_asked(folder, "Sales grow by 5.1% a year until 2027.", "5.1%", at="nowhere"))
    assert _asked(folder, "Sales grow by 5.1% a year until 2027.", "5.1%", calc="(Plan!D3/Plan!B3)^(1/2)-1") is False


# the average margin, weighted with EBITDA: no simple sum of two cells
@pytest.mark.parametrize("figure, shown, settled", [
    ("18.2%", "(14.9*19.3% + 12.8*17.2%) / (14.9 + 12.8)", False),                    # it comes to 18.3%
    ("18.3%", "(14.9*19.3% + 12.8*17.2%) / (14.9 + 12.8)", True), ("18.3%", "(14.9 \u00d7 19.3% + 12.8 \u00d7 17.2%) \u00f7 (14.9 + 12.8) = 18.3%", True),
    ("18.4%", "(15.9*19.3% + 12.8*17.2%) / (15.9 + 12.8)", False),                    # 15.9 is in no file
    ("18.3%", "", False), ("18.3%", "18.3% * 1", False)])
def test_a_calculation_that_the_answer_shows_settles_it_when_it_comes_out(folder, figure, shown, settled):
    quote = f"The blended margin is {figure}."
    job = T.Job([], "What is the blended margin?", folder, None, f"{quote} {shown}")
    got = C.holds({"kind": "claim", "quote": quote, "figure": figure, "at": "nowhere"}, job)
    assert got is False if settled else isinstance(got, C.Ask)


# ---- where a name ends --------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("quote, figure", [
    ("Sales P2 957,300.0 million", "957,300.0 million"), ("In 2025 957.300 Mio. EUR Umsatz", "957.300 Mio. EUR"),
    ("Net debt of Werk B12 957,300 thousand", "957,300 thousand"), ("Tranche 2 410,000 thousand", "410,000 thousand")])
def test_a_figure_directly_behind_a_name_that_ends_in_a_digit_is_found(folder, quote, figure):
    assert _asked(folder, quote, figure, at="Plan!B3", right="88.4")


@pytest.mark.parametrize("quote, figure, wrong", [
    ("In 2025 sales of Line 7 88,400 thousand", "88,400 thousand", False), ("In 2025 sales of Line 7 957,300 thousand", "957,300 thousand", True),
    ("بلغت مبيعات خط 7 957,300.0 مليون جنيه", "957,300.0 مليون جنيه", True), ("بلغت مبيعات خط ٧ ٩٥٧٬٣٠٠ ألف", "٩٥٧٬٣٠٠ ألف", True), ("Umsatz Linie 7 88.400 Tsd. im Jahr 2025", "88.400 Tsd.", False)])
def test_a_name_of_the_files_ends_before_the_figure(tmp_path, quote, figure, wrong):
    wb = openpyxl.Workbook()
    for r in [["Tarrant Mills, plan, GBP million"], ["Line", "2025"], ["Line 7", 88.4], ["خط 7", 88.4], ["Linie 7", 88.4]]:
        wb.active.append(r)
    wb.save(tmp_path / "Lines.xlsx")
    job = T.Job([], "?", tmp_path, None, quote)
    cell = C.given(job).tables[0].id + "!B3"
    assert bool(C.holds({"kind": "claim", "quote": quote, "figure": figure, "at": cell, "right": "88.4"}, job)) is wrong


# ---- the end of a term: a date plus so many days, weeks, months or years ------------------------------------------------------------
@pytest.mark.parametrize("lang, quote, figure, right, objects", [
    ("en", "24 months from 3 April 2026 ends in April 2029.", "April 2029", "April 2028", True),
    ("en", "The lease runs 24 months from 3 April 2026, until 3 April 2029.", "3 April 2029", "2 April 2028", True),        # its last day
    ("de", "Die Laufzeit von 24 Monaten ab dem 3. April 2026 endet im April 2029.", "April 2029", "April 2028", True),
    ("ar", "تنتهي مدة ٢٤ شهرًا من 3 أبريل 2026 في أبريل 2029.", "أبريل 2029", "أبريل 2028", True),
    ("en", "24 months from 3 April 2026 ends in April 2028.", "April 2028", "April 2029", False),       # a right one, objected to
    ("en", "24 months from 3 April 2026 ends in April 2029.", "April 2029", "June 2028", None)])        # what the reader proposes does not come out: open
def test_the_end_of_a_term_is_worked_out(tmp_path, lang, quote, figure, right, objects):
    (tmp_path / "Lease.txt").write_text("The lease starts on 3 April 2026.\nIts term is 24 months.\n", encoding="utf-8")
    got = C.holds({"kind": "claim", "quote": quote, "figure": figure, "right": right, "against": "The lease starts on 3 April 2026.", "against_file": "Lease.txt"},
                  T.Job([], "When does the lease end?", tmp_path, None, quote, lang))
    assert _open(got) if objects is None else _fact(got) and "Lease.txt" in got and "+ 24" in got and got.index(right) < got.index(figure) if objects else got is False
