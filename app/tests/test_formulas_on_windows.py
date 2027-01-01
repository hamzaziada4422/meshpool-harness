"""Formulas without stored values are worked out on Windows too, where a thread's stack must be smaller than 256 MB, and
a model that cannot be worked out is named under the reply."""
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest

from engines.forge import stress
from meshpool_harness import checks, xl_eval

MB = 1024 * 1024
MODEL = Path(__file__).resolve().parents[2] / "audit_samples" / "dcf" / "Harbor_Tools_DCF.xlsx"


@pytest.fixture
def refuse(monkeypatch):
    """refuse(n): no stack of n MB or more, refused when it is set, as Windows does. refuse(n, True): when the thread starts."""
    size, start = threading.stack_size, threading.Thread.start

    def limit(most, at_start=False):
        asked = []

        def set_size(*args):
            if args and args[0] >= 16 * MB:
                asked.append(args[0] // MB)
                if args[0] >= most * MB and not at_start:
                    raise ValueError(f"size not valid: {args[0]} bytes")
            return size(*args)

        def begin(thread):
            if thread.name == "xl_eval" and at_start and asked[-1] >= most:
                raise RuntimeError("can't start new thread")
            return start(thread)

        monkeypatch.setattr(threading, "stack_size", set_size)
        monkeypatch.setattr(threading.Thread, "start", begin)
        return asked
    return limit


@pytest.fixture
def book(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([3, "=A1*2"])
    wb.save(tmp_path / "model.xlsx")
    return tmp_path / "model.xlsx", {(ws.title, "B1"): "=A1*2"}


def test_formulas_are_worked_out_where_a_stack_of_256_mb_is_refused(book, refuse):
    path, need = book
    asked = refuse(256)
    assert xl_eval.compute(path, need, whole=True) == {("Sheet", "B1"): 6} and asked == [255]


@pytest.mark.parametrize("at_start", [False, True])
@pytest.mark.parametrize("most, tried", [(255, [255, 64]), (64, [255, 64, 16])])
def test_a_smaller_stack_is_taken_when_the_large_one_is_refused(book, refuse, most, tried, at_start):
    path, need = book
    before = threading.stack_size()
    asked = refuse(most, at_start)
    assert xl_eval.compute(path, need, whole=True) == {("Sheet", "B1"): 6} and asked == tried
    assert threading.stack_size() == before


def test_a_long_chain_on_a_small_stack_has_no_value_rather_than_a_wrong_one(tmp_path, refuse):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = 1
    for r in range(2, 2001):
        ws[f"A{r}"] = f"=A{r - 1}+1"
    wb.save(tmp_path / "chain.xlsx")
    refuse(64)
    got = xl_eval.compute(tmp_path / "chain.xlsx", {("Sheet", "A300"): "=A299+1", ("Sheet", "A2000"): "=A1999+1"})
    assert got == {("Sheet", "A300"): 300}


def _nest(n):
    return 0 if n == 0 else 1 + _nest(n - 1)


def test_two_that_start_together_each_get_their_own_stack(monkeypatch):
    log, size, start, both = [], threading.stack_size, threading.Thread.start, ThreadPoolExecutor(2)

    def set_size(*args):
        if args and args[0] >= 16 * MB:
            log.append(args[0] // MB)
        return size(*args)

    def begin(thread):
        if thread.name == "xl_eval":
            if not jobs:                                    # while the first one starts, a second one comes
                jobs.append(both.submit(xl_eval.deep, lambda: 2))
                threading.Event().wait(0.3)
            log.append("start")
        return start(thread)

    jobs = []
    monkeypatch.setattr(threading, "stack_size", set_size)
    monkeypatch.setattr(threading.Thread, "start", begin)
    assert xl_eval.deep(lambda: 1) == 1 and jobs[0].result(10) == 2
    assert log == [255, "start", 255, "start"]


def test_one_that_ends_leaves_the_depth_of_the_other_alone():
    before, second, ended = sys.getrecursionlimit(), threading.Event(), threading.Event()

    def long():
        second.set()
        assert ended.wait(10)
        return _nest(5000)

    with ThreadPoolExecutor(1) as other:
        def first():
            jobs.append(other.submit(xl_eval.deep, long))
            assert second.wait(10)

        jobs = []
        xl_eval.deep(first)
        ended.set()
        assert jobs[0].result(10) == 5000
    assert sys.getrecursionlimit() == before


def test_a_smaller_stack_never_runs_with_a_larger_depth_and_nobody_waits(refuse):
    before = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(70_000)                       # another part of the app may have raised it

        def outer():
            assert sys.getrecursionlimit() == 70_000
            refuse(64)
            with ThreadPoolExecutor(1) as other:            # it waits for the inner one, so the inner one must not wait for it
                assert other.submit(xl_eval.deep, sys.getrecursionlimit).result(10) == 12_000
            return sys.getrecursionlimit()

        assert xl_eval.deep(outer) == 70_000
        assert sys.getrecursionlimit() == 70_000
    finally:
        sys.setrecursionlimit(before)


def test_one_inside_another_has_the_whole_depth_too():
    def low(n):
        return xl_eval.deep(lambda: _nest(40_000)) if n == 0 else low(n - 1)

    assert xl_eval.deep(lambda: low(40_000)) == 40_000


def test_a_model_that_cannot_be_worked_out_is_said_until_it_can(monkeypatch, refuse):
    name = f"how the value moves with the model's inputs, so pages on it are missing or incomplete in {MODEL.name}"
    checks.begin("stress")
    try:
        refuse(256)
        assert stress.analyse(str(MODEL))["pages"] and checks.events_for("stress") == []
        for fault in ("no thread", "no value", "a case too deep"):
            with monkeypatch.context() as m:
                if fault == "no thread":
                    refuse(16)
                else:
                    whole = xl_eval.Calc.name
                    err = xl_eval.Unsupported("x") if fault == "no value" else RecursionError()

                    def name_(calc, n):
                        if n == "dcf_per_share" and (fault == "no value" or calc.over):
                            raise err
                        return whole(calc, n)
                    m.setattr(xl_eval.Calc, "name", name_)
                assert (stress.analyse(str(MODEL)) is None) == (fault != "a case too deep")
            assert [x.split(" (")[0] for x in checks.unchecked_raw("stress")] == [name]
            refuse(256)
            assert stress.analyse(str(MODEL))["pages"] and checks.unchecked_raw("stress") == []
    finally:
        checks.end("stress")


@pytest.mark.parametrize("lost", [False, True])
def test_the_stress_page_speaks_only_of_the_cases_worked_out(monkeypatch, lost):
    whole = stress.Model.value

    def value(m, **held):
        if lost and held.get("dcf_wacc", 0) > m.num("dcf_wacc"):      # one case is too deep for this stack
            m.cut = True
            return None
        return min(whole(m, **held), 1.0) if held else 1.0             # every case is below the market price
    monkeypatch.setattr(stress.Model, "value", value)
    page = next(p for p in stress.analyse(str(MODEL))["pages"] if p["archetype"] == "bar_takeaway")
    n, words = len(page["chart"]["categories"]), page["title"] + page["subtitle"] + str(page["bullets"])
    assert page["title"].startswith(f"All {n} cases shown leave" if lost else "Every stress case leaves")
    assert ("1 more could not be worked out" in page["subtitle"]) == lost
    assert ("moves it most" in words) != lost


@pytest.mark.parametrize("lost, more", [("a case", 1), ("last year's margin", 1), ("the discount rate", 2)])
def test_a_case_with_an_error_or_an_input_that_cannot_be_read_counts_too(monkeypatch, refuse, lost, more):
    whole, value = xl_eval.Calc.name, stress.Model.value
    name = {"last year's margin": "ebitda_margin_hist", "the discount rate": "dcf_wacc"}.get(lost)

    def name_(calc, n):
        if n == name:
            raise xl_eval.Unsupported("SIN")
        return whole(calc, n)
    monkeypatch.setattr(xl_eval.Calc, "name", name_)
    if lost == "a case":
        monkeypatch.setattr(stress.Model, "value", lambda m, **held: None if held.get("scenario") == 3 else value(m, **held))
    checks.begin("stress")
    try:
        page = next(p for p in stress.analyse(str(MODEL))["pages"] if p["archetype"] == "bar_takeaway")
        assert f"{more} more could not be worked out" in page["subtitle"] and "cases shown" in page["title"]
        assert len(checks.unchecked_raw("stress")) == 1
    finally:
        checks.end("stress")


def test_a_workbook_that_never_gets_these_pages_is_not_said(book, monkeypatch, refuse, tmp_path):
    said = []
    monkeypatch.setattr(checks, "not_checked", lambda *a: said.append(a))
    refuse(16)
    (tmp_path / "broken.xlsx").write_bytes(b"no workbook")
    assert stress.analyse(str(book[0])) is None and stress.analyse(str(tmp_path / "broken.xlsx")) is None
    assert said == []
