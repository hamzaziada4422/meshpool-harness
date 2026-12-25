"""P14: the few words the chart check has to know: what a bar does with its value, the measures that go by two names, and the
part a series plays when a chart sets a plan against a result. (Lists of synonyms, countries and phrases were tried on ten sets
of lines and changed no answer, so there are none.)"""
from __future__ import annotations

import re

PLAN = set("plan plans planned planning budget budgets budgeted target targets targeted goal goals forecast forecasts forecasted expected estimate estimates estimated quoted quote allowed allowance limit limits quota".split())
DONE = set("actual actuals actually achieved outturn result results real".split())
# measures said in more than one way: revenue beside a chart of sales is the same measure
_MEASURE = {"revenue": "sales", "earnings": "profit", "spend": "cost", "spending": "cost", "capex": "cost", "employees": "headcount", "salary": "wage",
            "salaries": "wage", "pay": "wage", "budget": "cost"}

# the words that name each of them, for a chart whose heading says only one
_SAID_AS = {"sales": "sales revenue turnover income takings", "profit": "profit profits earnings earned", "cost": "cost spend budget outlay expense capex",
            "headcount": "staff", "wage": "wage wages salary pay"}
# what a bar does with its value: has it, brings it, takes it, causes it
HOLDS = set("""is are was were be has have had hold holds held bring brings brought make makes made earn earns earned generate generates generated deliver
delivers delivered contribute contributes contributed add adds added account accounts accounted represent represents represented supply supplies supplied
provide provides provided take takes took give gives gave sell sells sold drive drives drove cause causes caused explain explains explained reach reaches
reached hit hits stand stands stood get gets got see sees saw produce produces produced ship ships shipped carry carries carried handle handles handled
send sends sent come comes came push pushes pushed form forms formed cover covers covered attract attracts attracted draw draws drew pay pays
paid use uses used collect collects collected average averages averaged end ends ended start starts started open opens close closes closed finish finishes finished total totals totalled totaled yield yields yielded raise raises raised lose loses lost
serve serves served win wins won need needs needed fall falls fell drop drops dropped rise rises rose slip slips slipped sink sinks sank climb climbs climbed jump jumps jumped dip dips dipped trail trails trailed lead leads led follow follows followed fill fills filled peak peaks peaked bottom bottomed amount amounts remain remains
remained emit emits emitted employ employs employed score scores scored host hosts hosted teach teaches taught treat treats treated""".split())

def said_as(measures: set) -> list[str]:
    return [w for m in measures for w in _SAID_AS.get(m, "").split()]


def one_measure(said: set) -> set:
    return {_MEASURE.get(m, m) for m in said}


def side(text) -> str | None:
    """'plan' or 'done' for a series named after its part in a comparison."""
    w = set(re.findall(r"[a-z]+", str(text or "").lower()))
    return "plan" if w & PLAN else "done" if w & DONE else None
