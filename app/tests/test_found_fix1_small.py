"""PR 6, repairs of the first review: small ones, each a function. No network, no model."""
import pytest

from meshpool_harness import replytext as RT


@pytest.mark.parametrize("step", [1, 2, 3, 100])
@pytest.mark.parametrize("text, kept", [
    ("a | b\n--- | ---\n\u2014 | 5\nc | \u2014\n", "a | b\n--- | ---\n- | 5\nc | -\n"), ("| \u2014 b |\n", "| - b |\n"), ("| a | **\u2014** |\n", "| a | **-** |\n"),
    ("\u2014 | \u2014 | \u2014", "- | - | -"), ("\u2014 Bonjour\n\u2014 Salut", "Bonjour\nSalut"), ("Sales rose \u2014 see below\n", "Sales rose, see below\n")])
def test_a_dash_streams_as_it_is_kept(text, kept, step):
    d = RT.DeltaDashes()
    got = "".join(d.feed(text[i:i + step]) for i in range(0, len(text), step)) + d.flush()
    assert (got, RT.dashless(text)) == (kept, kept)
