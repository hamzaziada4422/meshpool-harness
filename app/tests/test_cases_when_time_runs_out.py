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
    assert "because it takes the result down there" not in said and "Whether another mix" in said, said
