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


@pytest.mark.parametrize("cases", [Q.TUNED, Q.HELD, Q.HELD2, Q.HELD3, Q.HELD4, Q.HELD5, Q.HELD6, Q.HELD7, Q.FINANCE],
                         ids=["tuned", "held", "held2", "held3", "held4", "held5", "held6", "held7", "finance"])
def test_right_on_ordinary_lines(cases):
    false, missed, g, b = score(cases)
    assert len(false) <= (1 - NEED) * g and len(missed) <= (1 - NEED) * b, \
        f"stopped {len(false)} of {g} good lines {false}; let through {len(missed)} of {b} bad ones {missed}"


def test_finance_lines_the_rule_was_not_written_on():
    """No good line is stopped, and four of five misquotes are caught. What is let through says its subject in words the chart
    does not hold ("the deal costs $425M" beside "Purchase price"): the rule stays silent when it can't tell."""
    false, missed, _g, b = score(Q.FINANCE_HELD)
    assert not false and len(missed) <= 0.2 * b, (false, missed)


def test_the_drawn_page_gives_the_answer_the_plan_gave(tmp_path):
    """The rule runs on the slide's JSON before the draw and on the finished page: same lines, same verdicts."""
    import json
    from pathlib import Path
    from engines.forge.render import render
    from engines.forge.validate_pptx import load_rules, validate
    slides = [page(c, s) for k, (c, ok, no) in enumerate(Q.TUNED + Q.HELD + Q.HELD2) if c["kind"] != "line" or len(c["categories"]) > 3
              for s in (ok[k % len(ok)], no[k % len(no)])]
    slides = [dict(s, id=f"s{i}", node=f"n{i}", archetype="bar_takeaway" if s["chart"]["kind"] == "bar" else "column_trend",
                   takeaway={"text": "Nothing else has changed"}) for i, s in enumerate(slides, 1)]
    out = tmp_path / "q.pptx"
    r = render(copy.deepcopy(slides), str(out), carry=False)
    lost = {int(e.split()[1]) for e in r.get("errors") or [] if e.startswith("slide ")}
    res = validate(str(out), load_rules(), provenance=json.loads(Path(r["provenance"]).read_text()), render=False)
    drawn = {f["slide"] for f in res["failures"] if f["check"] == "text_chart_mismatch"}
    plan = {i for i, s in enumerate(slides, 1) if WR.unplotted(s)}
    assert len(slides) - len(lost) >= 60 and plan
    assert [slides[i - 1]["bullets"][0]["text"] for i in sorted((plan ^ drawn) - lost)] == []
