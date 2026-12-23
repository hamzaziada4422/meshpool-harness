"""P14 on many ordinary lines (chart_quote_cases.py): right on at least 95% of them, and of the good and of the bad ones
taken alone."""
import copy

import pytest

import chart_quote_cases as Q
from engines.forge import writer_rules as WR

NEED = 0.95


def page(chart, said):
    c = copy.deepcopy(chart)
    return {"archetype": "bar_takeaway", "title": "The order has held for years", "subtitle": c.pop("measure"), "chart": c,
            "bullets": [{"text": said, "prov": ["F1"]}], "source": {"text": "Own records", "prov": ["F1"]}}


def score(cases):
    good = [(s, WR.unplotted(page(c, s))) for c, ok, _bad in cases for s in ok]
    bad = [(s, WR.unplotted(page(c, s))) for c, _ok, no in cases for s in no]
    return [(s, u[0][1]) for s, u in good if u], [s for s, u in bad if not u], len(good), len(bad)


@pytest.mark.parametrize("cases", [Q.TUNED, Q.HELD, Q.HELD2, Q.HELD3, Q.HELD4], ids=["tuned", "held", "held2", "held3", "held4"])
def test_right_on_ordinary_lines(cases):
    false, missed, g, b = score(cases)
    assert len(false) <= (1 - NEED) * g and len(missed) <= (1 - NEED) * b, \
        f"stopped {len(false)} of {g} good lines {false}; let through {len(missed)} of {b} bad ones {missed}"
