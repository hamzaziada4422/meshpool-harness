"""The low case on a workbook so large that the time runs out before every mix was worked out (1 Jan 2027, 1,000,000 cells): more growth lifts the result,
yet the higher growth stood in the low case, "because it takes the result down there", and a lower result was there to be found.

Door: engines.sheets.cases.study. The clock is a count of the results worked out."""
import pytest
from openpyxl import Workbook

from engines.sheets import cases as C, graph as G
from engines.sheets.shake import Machine

GIVEN = [("B2", 0.005, 0.015), ("B3", 0.001, 0.003), ("B4", 0.58, 0.66), ("B5", 0.2, 0.25)]


def _study(monkeypatch, results: int):
    """results: how many are worked out before the time is over, counted anew whenever it is set."""
    wb = Workbook()
    ws = wb.active
    for row in (["Input", "Value"], ["Growth", 0.01], ["Price rise", 0.002], ["Cost share", 0.62], ["Tax rate", 0.225], ["Sales", "=1000*(1+B2)*(1+B3)"], ["Costs", "=-B6*B4"], ["Tax", "=-(B6+B7)*B5"],
                ["Net", "=SUM(B6:B8)"]):
        ws.append(row)
    net = 1000 * 1.01 * 1.002
    vals = Workbook()
    for row in ws.iter_rows():
        for c in row:
            vals.active[c.coordinate] = {"B6": net, "B7": -net * .62, "B8": -net * .38 * .225, "B9": net * .38 * .775}.get(c.coordinate, c.value)
    b = G.Book(wb, vals)
    m = Machine(b, seconds=60)
    real, left = m.repair, {"n": results, "end": None}

    def repair(*a, **k):
        if m.end != left["end"]:
            left.update(n=results, end=m.end)
        if left["n"] <= 0:
            raise TimeoutError
        left["n"] -= 1
        return real(*a, **k)
    monkeypatch.setattr(m, "repair", repair)
    return C.study(b, m, [{"input": f"Sheet!{a}", "low": x, "high": z, "reason": "two years"} for a, x, z in GIVEN], "Sheet!B9")


def _net(g, p, c, t):
    return 1000 * (1 + g) * (1 + p) * (1 - c) * (1 - t)


@pytest.mark.parametrize("results", [1000, 12])
def test_the_low_case_is_the_lowest_result_also_when_not_every_mix_was_tried(results, monkeypatch):
    s = _study(monkeypatch, results)
    assert s.low == pytest.approx(_net(.005, .001, .66, .25)) and s.high == pytest.approx(_net(.015, .003, .58, .2)), (s.low, s.high, s.notes)
    said = " ".join(s.notes)
    assert "Growth works the other way" not in said and "Cost share works the other way" in said, said


def test_no_reason_is_given_that_was_not_looked_at(monkeypatch):
    s = _study(monkeypatch, 3)
    said = " ".join(s.notes)
    assert "works the other way" not in said and "Whether another mix" in said, said


# ------------------------------------------------------------------------------------------------ nothing is called lowest that was not shown
SEVEN = [("Units", 10000, 13500, 12000), ("Price", 80, 88, 84), ("Variable cost", 50, 55, 52), ("Rent", 85000, 95000, 90000), ("Wages", 115000, 128000, 120000), ("Months of delay", 0, 6, 1), ("Penalty a month", 0, 20000, 5000)]


def _book(inputs: list, formula: str, now: float):
    wb, vals = Workbook(), Workbook()
    for name, v in [("Input", "Value"), *((n, x) for n, _, _, x in inputs), ("Profit", formula)]:
        wb.active.append([name, v])
        vals.active.append([name, now if v == formula else v])
    return G.Book(wb, vals), [{"input": f"Sheet!B{k}", "low": a, "high": z, "reason": "two years"} for k, (_, a, z, _) in enumerate(inputs, 2)], f"Sheet!B{len(inputs) + 2}"


def _profit(u, p, c, r, w, d, f):
    return u * (p - c) - r - w - d * f


def test_two_inputs_that_only_hurt_together_are_found():
    """Seven inputs, one turned at a time: 27,000 was called the lowest result, and -93,000 was there to be found."""
    b, given, at = _book(SEVEN, "=B2*(B3-B4)-B5-B6-B7*B8", _profit(*(x[3] for x in SEVEN)))
    s = C.study(b, Machine(b, seconds=60), given, at)
    assert (s.low, s.high) == (-93000, 313000) and s.ends, (s.low, s.high, s.notes)


def test_what_was_not_tried_is_not_called_the_lowest(monkeypatch):
    """Three that only hurt together, among more inputs than every mix can be worked out for."""
    many = [(f"Line {k}", 1, 2, 1) for k in range(20)] + [("Flag a", 0, 1, 0), ("Flag b", 0, 1, 0), ("Flag c", 0, 1, 0)]
    b, given, at = _book(many, "=SUM(B2:B21)-1000*B22*B23*B24", 20)
    s = C.study(b, Machine(b, seconds=60), given, at)
    assert s.low == -980 and not s.ends and "Whether another mix" in " ".join(s.notes), (s.low, s.notes)


@pytest.mark.parametrize("sign", [-1, 1])
def test_the_lowest_and_highest_that_were_seen_are_taken(sign):
    """The time is over after a result that lies further than where the turning stands."""
    import itertools
    from types import SimpleNamespace as NS
    for stop in range(2, 17):
        seen, n = {}, [0]

        def f(changes):
            n[0] += 1
            if n[0] > stop:
                raise TimeoutError
            v = sum(changes.values()) - 50 * sign * changes["a"] * changes["b"] * changes["c"]
            seen[tuple(changes.values())] = v
            return v
        cases = [NS(x=k, low=0, high=1) for k in "abcd"]
        (lo, hi), sure, _ = C._ends(cases, f)
        assert seen[lo] == min(seen.values()) and seen[hi] == max(seen.values()), (stop, seen)
        assert sure == (len(seen) == 16) or not sure
        assert not sure or set(seen) == set(itertools.product((0, 1), repeat=4))


def test_an_input_that_lifts_the_result_by_itself_is_not_said_to_work_the_other_way():
    """Today one more shop earns more. At both values of the other input it loses, so the many shops stand in the low case: the words say where."""
    three = [("Shops", 1, 3, 1), ("Size", 1, 9, 5), ("Grant", 0, 50, 20)]
    b, given, at = _book(three, "=B2*(10-(B3-5)^2)+B4", 30)
    s = C.study(b, Machine(b, seconds=60), given, at)
    said = " ".join(s.notes)
    assert (s.low, s.high) == (-18, 44) and "Shops works the other way" not in said and "Shops moves the result both ways" in said, said


def test_a_cost_works_the_other_way():
    b, given, at = _book([("Price", 9, 12, 10), ("Cost", 5, 7, 6)], "=100*(B2-B3)", 400)
    s = C.study(b, Machine(b, seconds=60), given, at)
    assert (s.low, s.high) == (200, 700) and s.ends and [n for n in s.notes if "other way" in n] == ["Cost works the other way: its higher value, 7, stands in the low case, because it takes the result down there."], s.notes


def test_a_rate_on_a_loan_that_is_not_drawn_yet_works_the_other_way():
    """Without an effect today it does not lift the result: "moves the result both ways" was said of it."""
    b, given, at = _book([("Loan", 1000, 3000, 0), ("Interest rate", 0.08, 0.12, 0.1), ("EBITDA", 900, 1200, 1000)], "=B4-B2*B3", 1000)
    said = " ".join(C.study(b, Machine(b, seconds=60), given, at).notes)
    assert "Interest rate works the other way" in said and "both ways" not in said, said
