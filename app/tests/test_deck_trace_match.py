"""A figure on a slide against the same item in the source: its label, value, unit and period together (defaults/skills/slides/
deck.py). A wrong one is a fault of save(), with the slide, the value on it, the value in the source and where that stands.
Each wrong deck here has a right twin in test_deck_trace_right.py."""
import re
import subprocess
import sys

import pytest
from trace_fixture import BUILD, CASES, CSV, FACTS, HEAD, ROWS, SLIDES, WORDS, WRONG, Deck, all_traced, deck_of, points_at, saved, write_files


def _page(d, rows=ROWS, say=WORDS, head=HEAD, title="Key figures, EUR m"):
    p = d.page("The year held up against the plan", source="Management accounts")
    a, b = p.body.cols(1, 1)
    p.table(a, [head, *rows], title=title)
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


@pytest.mark.parametrize("slide,shown,should,line", [(2, "12%", "0%", 7), (3, "24", "29", 4)])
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


@pytest.mark.parametrize("name", WRONG)
def test_one_wrong_figure_is_named_with_its_source(name, here):
    case = CASES[name]
    faults, _ = saved(deck_of(name, here, wrong=True), "wrong.pptx")
    assert any(points_at(faults, case["shown"], case["should"], f, slide=1) for f in case["files"]), faults


@pytest.mark.parametrize("name", WRONG)
def test_only_the_changed_figure_is_named(name, here):
    faults, _ = saved(deck_of(name, here, wrong=True), "wrong.pptx")
    assert len(faults) == (2 if name == "swapped_rows" else 1), faults       # swapped rows are two wrong figures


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
    _page(d, rows=[["Revenue", "7.6", "8.8"], *ROWS[1:]])
    faults, said = saved(d, "unread.pptx")
    assert points_at(faults, "8.8", "8.94", "accounts.csv") and "broken.xlsx" in said, said


def test_a_check_that_breaks_never_stops_the_save(here, monkeypatch):
    import deck
    monkeypatch.setattr(deck, "_trace", lambda *a, **k: 1 / 0)
    faults, said = saved(deck_of("rounding", here), "still.pptx")
    assert (here / "still.pptx").is_file() and "not checked" in said and not all_traced(said)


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
