"""Every line about the user's table is worked out on it: a model writes the sum without seeing the figure, code runs it (engines/forge/workings.py)."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import truth as T  # noqa: E402
from engines.forge import workings as W  # noqa: E402

ROUTES = """Route,Region,Revenue AED k,Passengers,Seats,Status,Opened
Cairo,Africa,"9,300",4200,6000,Active,2021-03-01
Addis Ababa,Africa,2100,1100,2000,Under review,2024-05-12
London,Europe,14800,5100,6000,Active,2019-01-20
Milan,Europe,5200,,4000,Active,2023-09-02
"""


def table():
    import csv
    import io
    return list(csv.DictReader(io.StringIO(ROUTES)))


RAW = [table()]
CELLS = [W.cells(t) for t in RAW]


def run(text, **names):
    return W._Run({"T1": CELLS[0], **names})(text)


def verdict(line, n=None, tests=(), **more):
    return W.settle(line, W.hidden(line, RAW)[1], {"n": n or {}, "tests": list(tests), **more}, CELLS)


REV = 'sum(r["Revenue AED k"] for r in T1)'


# ---- the sums
def test_a_sum_reads_whole_numbers_dates_and_empty_cells():
    assert run(REV) == 31_400_000                          # the column is in thousands
    assert run('sum(r["Passengers"] for r in T1)') == 10_400                                # an empty cell is left out, not read as nothing sold
    assert run('max(T1, key=lambda r: r["Revenue AED k"])["Route"] == "london"')
    assert run('min(r["Opened"] for r in T1)') == "2019-01-20"
    assert run('len([r for r in T1 if r["Passengers"] is None])') == 1
    assert run('next(r["Route"] for r in T1 if r["Region"] == "Europe" and r["Seats"] < 5000)') == "Milan"
    assert round(run('avg(r["Passengers"]/r["Seats"]*100 for r in T1 if r["Passengers"])'), 1) == 70.0
    assert run('[r["Route"] for r in sorted(T1, key=lambda r: -r["Revenue AED k"])[:2]] == ["London", "Cairo"]')


@pytest.mark.parametrize("header, scale", [("Paid AED k", 1e3), ("bid_value_k", 1e3), ("Revenue (EUR m)", 1e6), ("Sales in millions", 1e6), ("USD bn", 1e9), ("Rank", 1), ("Book", 1), ("Weight kg", 1),
                                           ("Vitamin K", 1), ("Growth %", 1), ("Area m2", 1), ("Distance m", 1), ("Team", 1)])
def test_a_scale_is_read_from_the_name_of_a_column(header, scale):
    assert W._scale(header) == scale


@pytest.mark.parametrize("bad", [
    "().__class__", "__import__('os')", "T1.__class__", "'a' * 10**9", "open('/etc/passwd')", "'{0.__class__}'.format(1)", "9**9**9", "[[1]*99999]*9999", "eval('1')", "getattr(T1, 'x')",
    "T1.append(1)", "[0 for a in range(99999) for b in range(99999)]", "(lambda f: f(f))(lambda f: f(f))", "T1[0]['Nothing']", "sum(", "exec('x')", "globals()", "str.mro()", "x := 1", "f'{T1}'",
    "9.0**12**12", "range(10**9)", "(yield 1)", "sum(r['Region'] for r in T1)"])
def test_nothing_but_a_sum_over_the_rows_can_run(bad):
    with pytest.raises(W.Unclear):
        run(bad)


# ---- the line against its working
def test_the_model_never_sees_the_figures_it_works_out():
    shown = W.asked([("3.1", "Cairo sold 4,200 of 6,000 seats, 70%, and brought in AED 9.3m in 2026")], CELLS, RAW, "")
    line = shown.rpartition("LINES\n")[2]
    assert line == "3.1: Cairo sold [n1] of [n2] seats, [n3]%, and brought in AED [n4]m in 2026"
    assert W.hidden("5.2 accidents per 1,000 residents")[0] == "[n1] accidents per 1,000 residents"


def test_a_true_line_stays_and_a_false_one_says_what_the_table_gives():
    assert verdict("Revenue came to AED 31.4m", {"n1": REV}).says == "true"
    bad = verdict("Revenue came to AED 34.1m", {"n1": REV})
    assert bad.says == "false" and "31,400,000" in bad.why
    top = 'max(T1, key=lambda r: r["Revenue AED k"])["Route"] == "Cairo"'
    assert verdict("Cairo earns the most", tests=[top]).says == "false"
    assert verdict("Cairo filled 70% of its seats", {"n1": 'next(r["Passengers"]/r["Seats"]*100 for r in T1 if r["Route"]=="Cairo")'}).says == "true"


@pytest.mark.parametrize("line, ok", [
    ("About 34% of revenue comes from Africa", False), ("About 36% of revenue comes from Africa", True), ("Over 35% of revenue comes from Africa", True), ("Over 40% of revenue comes from Africa", False),
    ("Over 20% of revenue comes from Africa", False), ("Nearly 40% of revenue comes from Africa", True), ("Under 30% of revenue comes from Africa", False), ("36.3% of revenue comes from Africa", True),
    ("36.5% of revenue comes from Africa", False), ("36% of revenue comes from Africa", True)])
def test_about_over_and_under_are_read_as_people_mean_them(line, ok):
    assert verdict(line, {"n1": f'sum(r["Revenue AED k"] for r in T1 if r["Region"]=="Africa")/{REV}*100'}).says == ("true" if ok else "false")


@pytest.mark.parametrize("line", ["Two routes earn more than AED 5,500,000", "Two routes earn AED 5,500,000 or more", "Two routes are above the AED 5,500,000 mark"])
def test_a_limit_is_held_by_the_count_that_uses_it(line):
    assert verdict(line, tests=['len([r for r in T1 if r["Revenue AED k"] >= n1]) == 2']).says == "true"
    assert verdict(line, tests=['len([r for r in T1 if r["Revenue AED k"] >= n1]) == 3']).says == "false"


def test_a_figure_without_a_working_settles_nothing():
    assert verdict("Revenue came to AED 31.4m, up 12%", {"n1": REV}).says == ""
    assert verdict("Revenue came to AED 31.4m", {"n1": "31400000"}).says == ""            # a sum that never looks at the table
    assert verdict("Revenue came to AED 31.4m", tests=[f"{REV} > n1 - 5000000"]).says == ""  # a figure is no limit unless the line says so
    assert verdict("Revenue came to AED 31.4m", tests=["1 == 1"]).says == ""
    assert verdict("Revenue came to AED 31.4m", {"n1": "sum(r['Income'] for r in T1)"}).says == ""
    assert verdict("Our routes matter").says == ""


def test_what_no_file_says_goes_and_what_the_request_gives_stays():
    assert verdict("The board has approved a fifth route", outside="The board has approved").says == "false"
    assert W.settle("The cap is AED 2m", W.hidden("The cap is AED 2m")[1], {"n": {"n1": "given"}}, CELLS, {(2e6, "")}).says == "true"
    assert W.settle("The cap is AED 3m", W.hidden("The cap is AED 3m")[1], {"n": {"n1": "given"}}, CELLS, {(2e6, "")}).says == ""
    assert W.settle("The board has approved it", {}, {"outside": "approved"}, CELLS, cut=True).says == ""       # the reader did not see all of the files


def test_a_target_is_the_deck_s_own_only_in_advice():
    fill = 'next(r["Passengers"]/r["Seats"]*100 for r in T1 if r["Route"]=="Addis Ababa")'
    assert verdict("Lift Addis Ababa from 55% to 65%", {"n1": fill}, proposed=["n2"]).says == "true"
    assert verdict("addis ababa went from 55% to 65%", {"n1": fill}, proposed=["n2"]).says == ""


# ---- a deck
class Reader:
    """Stands in for the model: `answers` maps a piece of a line to its working, one after the other."""
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, system, user):
        out = []
        for i, t in re.findall(r"(?m)^(\d+\.\d+): (.*)$", user.rpartition("LINES\n")[2]):
            self.asked.append(t)
            got = next((v for k, v in self.answers.items() if k in t), None)
            if got:
                out.append({"id": i, **(got.pop(0) if isinstance(got, list) and len(got) > 1 else got[0] if isinstance(got, list) else got)})
        return "```json\n" + json.dumps({"lines": out}) + "\n```"


def source():
    f = [{"id": f"F{i}", "text": "; ".join(f"{k}: {v}" for k, v in r.items())} for i, r in enumerate(table(), 1)]
    return T.sources(f, ROUTES, "Make a deck on our four routes. The cap is AED 2m.")


def slides():
    return [{"archetype": "text", "title": "Africa brings in AED 11.4m of revenue", "bullets": [{"text": "London has the lowest revenue of the four"}, {"text": "Cairo fills seven seats in ten"}],
             "notes": "Cairo opened first. Cairo fills most seats."}]


GOOD = {"n": {"n1": 'sum(r["Revenue AED k"] for r in T1 if r["Region"]=="Africa")'}, "tests": []}
SMALL = {"n": {}, "tests": ['min(T1, key=lambda r: r["Revenue AED k"])["Route"]=="London"']}
SEVEN = {"n": {}, "tests": ['0.68 < next(r["Passengers"]/r["Seats"] for r in T1 if r["Route"]=="Cairo") < 0.72']}
FIRST = {"n": {}, "tests": ['min(T1, key=lambda r: r["Opened"])["Route"]=="Cairo"']}


def test_a_deck_keeps_its_true_lines_and_loses_the_false_ones():
    deck, src, ask = slides(), source(), Reader({"Africa brings": GOOD, "London has": SMALL, "seven seats": SEVEN, "opened first": FIRST})
    W.judge(deck, src, ask, src.proved)
    assert {t: v.says for (_, t), v in src.proved.items()} == {
        "Africa brings in AED 11.4m of revenue": "true", "London has the lowest revenue of the four": "false", "Cairo fills seven seats in ten": "true", "Cairo opened first.": "false", "Cairo fills most seats.": ""}
    T.gate(deck, src)
    said = json.dumps(deck)
    assert "Africa brings in AED 11.4m" in said and "seven seats" in said and "lowest revenue" not in said and "opened first" not in said


def test_a_line_is_worked_out_once_and_only_a_new_one_costs_another_call():
    deck, src, ask = slides(), source(), Reader({"Africa brings": GOOD, "London has": SMALL, "seven seats": SEVEN, "opened first": FIRST})
    W.judge(deck, src, ask, src.proved)
    ask.asked.clear()
    W.judge(deck, src, ask, src.proved)
    assert ask.asked == []
    deck[0]["bullets"][0]["text"] = "London fills most of its seats"
    W.judge(deck, src, ask, src.proved)
    assert set(ask.asked) == {"London fills most of its seats"}


def test_one_wrong_working_does_not_take_out_a_true_line():
    slip = [{"n": {"n1": REV}, "tests": []}, GOOD]
    src = source()
    W.judge(slides(), src, Reader({"Africa brings": slip}), src.proved)
    v = src.proved[(1, "Africa brings in AED 11.4m of revenue")]
    assert v.says == ""                                     # two workings that differ: the rules in code decide, and they let it stay
    deck = slides()
    T.gate(deck, src)
    assert deck[0]["title"] == "Africa brings in AED 11.4m of revenue"


@pytest.mark.parametrize("answer", ["", "sorry", "{", '{"lines": 5}', '{"lines": [1, null, {"id": "1.1"}, {"id": "1.1", "n": [], "tests": "x"}, {"id": "9.9"}]}', '{"lines": [{"id": "1.1", "n": {"n1": 5}, "tests": [4], "proposed": 3}]}'])
def test_an_answer_that_cannot_be_read_leaves_the_deck_to_the_rules(answer):
    deck, src = slides(), source()
    W.judge(deck, src, lambda s, u: answer, src.proved)
    assert all(v.says == "" for v in src.proved.values())
    T.gate(deck, src)
    assert "lowest revenue" not in json.dumps(deck)


def test_without_a_table_nothing_is_asked():
    ask = Reader({})
    assert W.judge(slides(), T.sources([], "A memo about our plans.", "Make a deck"), ask, {}) == {} and ask.asked == []
