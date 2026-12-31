"""PR 6, repairs of the first review: small ones, each a function. No network, no model."""
import time

import pytest

from meshpool_harness import replytext as RT
from meshpool_harness.agent import tui_render as R


@pytest.mark.parametrize("step", [1, 2, 3, 100])
@pytest.mark.parametrize("text, kept", [
    ("a | b\n--- | ---\n\u2014 | 5\nc | \u2014\n", "a | b\n--- | ---\n- | 5\nc | -\n"), ("| \u2014 b |\n", "| - b |\n"), ("| a | **\u2014** |\n", "| a | **-** |\n"),
    ("\u2014 | \u2014 | \u2014", "- | - | -"), ("\u2014 Bonjour\n\u2014 Salut", "Bonjour\nSalut"), ("Sales rose \u2014 see below\n", "Sales rose, see below\n")])
def test_a_dash_streams_as_it_is_kept(text, kept, step):
    d = RT.DeltaDashes()
    got = "".join(d.feed(text[i:i + step]) for i in range(0, len(text), step)) + d.flush()
    assert (got, RT.dashless(text)) == (kept, kept)


@pytest.mark.parametrize("cell", ["1" + " ." * 4000 + "abcd ef", "1" + "." * 4000 + "abcd ef", "1 ." * 3000 + "abcd ef"])
def test_a_cell_of_dots_is_read_quickly(cell):
    """The table of the terminal asks of every cell whether it is a figure: 800 dots with
    spaces between them took it ten seconds, and twice as many eight times as long."""
    t = time.perf_counter()
    assert not R._FIGURE.fullmatch(cell)
    assert time.perf_counter() - t < 1


@pytest.mark.parametrize("cell, figure", [("1,250", True), ("(1 234.50)", True), ("EGP 1,250", True), ("-3.7%", True), ("12.4x", True), ("5 km.", True), ("\u0661\u066c\u0662\u0665\u0660", True), ("USD 5bn", True),
                                          ("Q3 sales", False), ("3 slides", False), ("P-508", False), ("", False), ("n/a", False), ("2026 plan", False)])
def test_what_is_a_figure_in_a_cell_stays_the_same(cell, figure):
    assert bool(R._FIGURE.fullmatch(cell)) is figure
