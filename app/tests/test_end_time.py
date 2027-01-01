"""From the last answer to the file: a turn that made a large workbook hands it over in time, reads it once, and can be stopped."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import zipfile
from pathlib import Path

import openpyxl
import pytest

from meshpool_harness import end_time as ET
from meshpool_harness import office_finish as OF
from meshpool_harness.agent import core as A
from meshpool_harness.checkpoints import Checkpoints

ASK = "Build me a workbook of the stores with their sales, cost and profit, as stores.xlsx"
SAID = "The workbook stores.xlsx is ready. It has the sales, cost and profit of each store."


OPENED: list = []
OURS = tuple(str(Path(ET.__file__).resolve().parents[1] / d) + os.sep for d in ("meshpool_harness", "engines"))


def _book(p: Path, rows: int = 300) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stores"
    ws.append(["Store", "Sales", "Cost", "Profit"])
    for r in range(2, rows + 2):
        ws.append([f"Store {r}", 900 + r, 500 + r % 40, f"=B{r}-C{r}"])
    ws.append(["Total", *(f"=SUM({c}2:{c}{rows + 1})" for c in "BCD")])
    wb.save(p)


def _agent(tmp_path, monkeypatch, events: list) -> A.Agent:
    """An Agent whose model copies the made workbook into the folder and then answers."""
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    made, root = tmp_path / "made.xlsx", tmp_path / "Stores"
    root.mkdir(parents=True)
    _book(made)
    agent = A.Agent(str(root), mode="skip", profile="work", emit=events.append)
    agent.checkpoint = Checkpoints(root, tmp_path / "turns")
    agent.steps = [f"cp '{made}' '{root}/stores.xlsx'"]

    def chat(self, turn):
        turn["calls"] += 1
        if not self.steps:
            OPENED.clear()                                 # what comes before the last answer is not counted
            return {"role": "assistant", "content": SAID}, False
        name = next(n for n in ("bash", "shell", "exec_command") if n in self._tool_names())
        args = {"bash": '{"command": %s}', "shell": '{"command": ["bash", "-lc", %s]}', "exec_command": '{"cmd": %s}'}[name]
        import json
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": args % json.dumps(self.steps.pop())}}]}, False
    monkeypatch.setattr(A.Agent, "_chat", chat)
    return agent


def _turn(agent) -> str:
    agent.checkpoint.begin_turn(ASK, 0)
    try:
        return agent.send(ASK)
    finally:
        agent.checkpoint.end_turn()


def _slow(seconds: float):
    def wait(*a, **k):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.05)
        return ""
    return wait


@pytest.fixture()
def opened(monkeypatch):
    """Who unpacks the workbook: the names of its sheets' readers, from the last answer on."""
    got, real = OPENED, zipfile.ZipFile.open

    def open_(self, name, mode="r", *a, **k):
        part = getattr(name, "filename", name)
        if mode == "r" and str(part).startswith("xl/worksheets/sheet") and "stores.xlsx" in str(self.filename or ""):
            fr = sys._getframe(1)
            while fr is not None and not fr.f_code.co_filename.startswith(OURS):
                fr = fr.f_back
            got.append(f"{Path(fr.f_code.co_filename).stem}.{fr.f_code.co_name}" if fr else "?")
        return real(self, name, mode, *a, **k)
    monkeypatch.setattr(zipfile.ZipFile, "open", open_)
    return got


def test_a_very_large_workbook_is_read_by_the_end_check_alone(tmp_path, monkeypatch, opened):
    from engines.sheets import graph
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
    monkeypatch.setattr(ET, "ONCE_BYTES", 1000)
    monkeypatch.setattr(graph, "MAX_CELLS", 400)
    events: list = []
    final = _turn(_agent(tmp_path, monkeypatch, events))
    assert (tmp_path / "Stores" / "stores.xlsx").is_file()
    assert final.startswith(SAID) and "stores.xlsx was checked in part: its results and the logic of its formulas were not tested" in final
    assert {x.rsplit(".", 1)[0] for x in opened} <= {"xl_values", "graph", "ooxml_check", "common"}, sorted(set(opened))
    assert len(opened) <= 4, opened                            # results there, how many cells, does it open, error values


def test_a_small_workbook_keeps_every_check(tmp_path, monkeypatch, opened):
    _turn(_agent(tmp_path, monkeypatch, []))
    assert len(set(opened)) > 6, sorted(set(opened))


def test_one_limit_holds_from_the_last_answer_to_the_file(tmp_path, monkeypatch):
    """Each step alone would take half a minute: the small checks, the look, the figures, the last look at the reply, the receipt."""
    from engines.forge import integrity, validate_xlsx
    from meshpool_harness.agent import keyfigures, look
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
    monkeypatch.setattr(ET, "ALL_SECONDS", 6.0)
    monkeypatch.setattr(ET, "AGAIN_SECONDS", 2.0)
    monkeypatch.setattr(ET, "FIRST_SECONDS", 1.0)
    monkeypatch.setattr(OF, "CHECK_SECONDS", 2.0)
    monkeypatch.setattr(OF, "AGAIN_SECONDS", 1.0)
    for where, name in ((A, "_formula_result_miss"), (A, "_check_figures"), (A, "_cache_formula_values"), (validate_xlsx, "validate"), (look, "gate"), (keyfigures, "gate"), (integrity, "final_gate")):
        monkeypatch.setattr(where, name, _slow(30))
    events: list = []
    agent = _agent(tmp_path, monkeypatch, events)
    began = time.monotonic()
    final = _turn(agent)
    took = time.monotonic() - began
    assert took < 15, took
    assert "stores.xlsx was checked in part" in final and "the time for it ran out" in final
    assert any(e.get("type") == "turn_end" for e in events) and any(e.get("type") == "receipt" and "stores.xlsx" in e["text"] for e in events)


@pytest.mark.parametrize("large", [1000, ET.LARGE_BYTES], ids=["large", "small"])
def test_stop_goes_through_during_the_last_checks(large, tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    monkeypatch.setattr(ET, "LARGE_BYTES", large)
    events: list = []
    agent = _agent(tmp_path, monkeypatch, events)
    pressed = []

    def validate(*a, **k):
        pressed.append(time.monotonic())
        agent.stop()
        return _slow(40)()
    monkeypatch.setattr(validate_xlsx, "validate", validate)
    _turn(agent)
    assert pressed and time.monotonic() - pressed[0] < 8 and len(pressed) == 1       # and no second check of the file for the receipt
    assert any(e.get("type") == "interrupted" for e in events) and (tmp_path / "Stores" / "stores.xlsx").is_file()


@pytest.mark.parametrize("large", [1000, ET.LARGE_BYTES], ids=["large", "small"])
def test_an_outside_agents_turn_has_the_same_limit_and_the_same_stop(large, tmp_path, monkeypatch):
    """Codex, Hermes and Pi: the gate of office_finish.run."""
    from engines.forge import validate_xlsx
    monkeypatch.setattr(ET, "LARGE_BYTES", large)
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    pressed = []
    monkeypatch.setattr(validate_xlsx, "validate", lambda *a, **k: pressed.append(time.monotonic()) or _slow(40)())
    since = time.time() - 2
    _book(tmp_path / "stores.xlsx")
    note = OF.run(tmp_path, since, lambda msg: None, request=ASK, before=set(), stopped=lambda: bool(pressed))
    assert time.monotonic() - pressed[0] < 8 and "checked in part" in note


def test_a_step_that_is_not_done_is_left_and_recorded_and_its_thread_ends(tmp_path, monkeypatch):
    import threading

    from meshpool_harness import checks as CK
    told = []
    monkeypatch.setattr(CK, "not_checked", lambda *a: told.append(a))
    monkeypatch.setattr(ET, "LARGE_BYTES", 10)
    _book(tmp_path / "stores.xlsx", 20)
    clock = ET.Clock()
    clock.begin([tmp_path / "stores.xlsx"])
    clock.first = time.monotonic() + 0.5
    began = time.monotonic()
    assert clock.step(_slow(20), "as it was", first=True) == "as it was" and clock.step(lambda: 1, 0, first=True) == 0
    assert time.monotonic() - began < 3 and told == [("end_time", ET.CUT, "the time for them ran out", "stores.xlsx")]
    assert clock.step(lambda: 7, 0) == 7                       # the steps after the check of the file still have theirs
    with pytest.raises(ValueError):
        clock.step(lambda: int("x"))
    end = time.monotonic() + 5
    while any(t.name == "end-check" for t in threading.enumerate()) and time.monotonic() < end:
        time.sleep(0.05)
    assert not any(t.name == "end-check" for t in threading.enumerate())


def test_a_small_file_has_no_limit_and_a_turn_without_one_no_thread(tmp_path):
    import threading
    _book(tmp_path / "stores.xlsx", 20)
    clock = ET.Clock()
    clock.begin([])
    assert clock.step(threading.get_ident) == threading.get_ident()
    clock.begin([tmp_path / "stores.xlsx"])
    clock.first = clock.until = time.monotonic() - 1
    assert clock.step(lambda: 7, first=True) == 7 and clock.left() == float("inf") and not clock.over()


def test_stop_reaches_a_small_file_too_and_its_results_still_have_a_moment(tmp_path, monkeypatch):
    """24 seconds went by after Stop with 20,000 formulas in 1.5 MB. Counted in what still began, not in seconds."""
    monkeypatch.setattr(ET, "STOP_GRACE", 0.5)
    _book(tmp_path / "stores.xlsx", 20)
    stop, ran = threading.Event(), []
    clock = ET.Clock(stop.is_set)
    clock.begin([tmp_path / "stores.xlsx"])
    assert clock.step(lambda: (stop.set(), _slow(20)(), ran.append("the rest of the step")), "left") == "left"
    assert clock.over() and clock.step(lambda: ran.append("the next step"), "left") == "left" and ran == []
    assert clock.step(lambda: 7, 0, grace=ET.STOP_GRACE) == 7 and clock.step(_slow(20), 0, grace=ET.STOP_GRACE) == 0
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
    clock.begin([tmp_path / "stores.xlsx"])
    assert clock.step(lambda: 7, 0, grace=ET.STOP_GRACE) == 0


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM exists only on Mac and Linux")
def test_a_normal_kill_ends_the_process_in_the_middle_of_the_last_checks(tmp_path):
    """The turn in the main thread, as on the command line. The kill went through the `finally` of the turn, which began the check of the file anew."""
    app = Path(__file__).resolve().parents[1]
    script = tmp_path / "run.py"
    script.write_text(textwrap.dedent(f"""
        import sys, time
        from pathlib import Path
        sys.path[:0] = [{str(app)!r}]
        import pytest
        from meshpool_harness.core import tools as T
        from meshpool_harness import lo_run
        from tests import test_end_time as E
        from engines.forge import integrity, validate_xlsx
        T.exit_cleanly_on_sigterm(); lo_run.install_signal_handlers()
        m = pytest.MonkeyPatch()
        m.setattr(E.ET, "LARGE_BYTES", 1000)
        def validate(*a, **k):
            print("checking", flush=True)
            return E._slow(60)()
        m.setattr(validate_xlsx, "validate", validate)
        E._turn(E._agent(Path({str(tmp_path)!r}), m, []))
        print("done", flush=True)
    """))
    p = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         env={**os.environ, "MESHPOOL_HOME": str(tmp_path / "home")})
    try:
        for line in p.stdout:
            if line.startswith("checking"):
                break
        began = time.monotonic()
        p.send_signal(signal.SIGTERM)
        assert p.wait(40) == 143
        assert time.monotonic() - began < 15 and "checking" not in p.stdout.read()
    finally:
        p.kill()


def _at_once(*jobs) -> list:
    """Every job in a thread of its own, and what they raised."""
    raised = []

    def go(job):
        try:
            job()
        except Exception as e:  # noqa: BLE001 - asked for below
            raised.append(repr(e))
    threads = [threading.Thread(target=go, args=(job,)) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    return raised


def test_chats_that_end_together_take_no_file_from_each_other(tmp_path):
    """Two threads on the walk of the folder that the checks of every chat share."""
    roots = [tmp_path / "a", tmp_path / "b"]
    for r in roots:
        r.mkdir()
        (r / f"{r.name}.xlsx").write_bytes(b"x")
    was, until = sys.getswitchinterval(), time.monotonic() + 3

    def look(r):
        while time.monotonic() < until:
            assert [f.name for f in A._changed_workbooks(r, 0)] == [f.name for f in A._recent_office(r, 0, ".xlsx")] == [f"{r.name}.xlsx"]
            A._recent_office.__dict__.get("cache", {}).pop((str(r), 0), None)
    sys.setswitchinterval(1e-5)
    try:
        assert _at_once(*(lambda r=r: look(r) for r in roots)) == []
    finally:
        sys.setswitchinterval(was)


def test_three_turns_that_end_at_the_same_moment_are_all_checked(tmp_path, monkeypatch):
    size = ET._sheet_bytes
    monkeypatch.setattr(ET, "_sheet_bytes", lambda p: time.sleep(0.02) or size(p))      # a slow drive
    events = [[], [], []]
    agents = [_agent(tmp_path / f"chat{k}", monkeypatch, events[k]) for k in range(3)]
    door, answer = threading.Barrier(3), A.Agent._chat

    def chat(self, turn):
        if not self.steps and not getattr(self, "waited", False):
            self.waited = True
            door.wait(60)
        return answer(self, turn)
    monkeypatch.setattr(A.Agent, "_chat", chat)
    finals, checked, check = [], set(), OF.check_file
    monkeypatch.setattr(OF, "check_file", lambda root, *a, **k: checked.add(Path(root).parent.name) or check(root, *a, **k))
    assert _at_once(*(lambda a=a: finals.append(_turn(a)) for a in agents)) == []
    assert len(finals) == 3 and all(x.startswith(SAID) for x in finals) and checked == {"chat0", "chat1", "chat2"}, (finals, checked)
    for k, evs in enumerate(events):
        assert not [e for e in evs if e.get("type") == "error"], evs
        assert openpyxl.load_workbook(tmp_path / f"chat{k}" / "Stores" / "stores.xlsx", data_only=True)["Stores"]["D2"].value is not None


def test_a_folder_that_cant_be_walked_ends_no_turn(tmp_path, monkeypatch):
    events: list = []
    agent = _agent(tmp_path, monkeypatch, events)
    monkeypatch.setattr(A, "_office_walk", lambda *a: {}["gone"] if sys._getframe(1).f_code.co_name == "_begin_clock" else [])
    assert _turn(agent).startswith(SAID) and not [e for e in events if e.get("type") == "error"]


NO_RESULTS = "100 formulas in stores.xlsx have no stored result yet; Excel works them out when you open it."


def _stored(p: Path) -> int:
    ws = openpyxl.load_workbook(p, data_only=True)["Stores"]
    return sum(ws.cell(r, 4).value is not None for r in range(2, 99))


@pytest.mark.parametrize("cut, said, filled", [(1, False, True), (2, False, True), (9, True, False)])
def test_results_that_could_not_be_stored_in_time_are_tried_again_and_then_said(cut, said, filled, tmp_path, monkeypatch):
    """A turn in the app: the fill before the check of the file, the one at the end of the answer, and the app's own. cut: how many of them run out of time."""
    from meshpool_harness.ui import agent_api
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
    root, tries, step = tmp_path / "Stores", [], ET.Clock.step
    root.mkdir()
    _book(tmp_path / "made.xlsx", 97)

    def short(self, fn, *a, **k):
        if k.get("cut") is not None:                        # a fill
            tries.append(1)
            self.first = self.until = time.monotonic() + (0.5 if len(tries) <= cut else 60.0)
            fn = _slow(30) if len(tries) <= cut else fn
        return step(self, fn, *a, **k)
    monkeypatch.setattr(ET.Clock, "step", short)
    s = agent_api.Session(workdir=str(root), mode="skip", harness="meshpool-work", kind="cowork", no_mcp=True)
    steps = [f"cp '{tmp_path}/made.xlsx' '{root}/stores.xlsx'"]

    def chat(self, turn):
        import json
        turn["calls"] += 1
        if not steps:
            return {"role": "assistant", "content": SAID}, False
        name = next(n for n in ("bash", "shell", "exec_command") if n in self._tool_names())
        args = {"bash": '{"command": %s}', "shell": '{"command": ["bash", "-lc", %s]}', "exec_command": '{"cmd": %s}'}[name]
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": args % json.dumps(steps.pop())}}]}, False
    monkeypatch.setattr(A.Agent, "_chat", chat)
    try:
        s.send(ASK)
        end = time.monotonic() + 100
        while not any(e.get("type") == "checks_line" for e in s.events) and time.monotonic() < end:
            time.sleep(0.2)
        answer = [e for e in s.events if e.get("type") == "assistant" and str(e.get("text") or "").strip()][-1]["text"]
        line = [e for e in s.events if e.get("type") == "checks_line"][-1]
        history = [m["content"] for m in s.agent.messages if m["role"] == "assistant"][-1]
        assert answer.startswith(SAID) and len(tries) == (3 if cut > 1 else len(tries)) >= 2, (answer, tries)
        assert (_stored(root / "stores.xlsx") == 97) is filled
        assert (NO_RESULTS in answer, NO_RESULTS in history, NO_RESULTS.rstrip(".") in line["summary"]) == (said,) * 3, (answer, history, line)
        assert "all good" not in line["text"] or not said
    finally:
        s.stop() if hasattr(s, "stop") else None


def test_a_cut_check_names_the_word_file_too(tmp_path, monkeypatch):
    """The checks of memo.docx ran out of time, and only the workbook beside it was named."""
    import docx

    from meshpool_harness import checks as CK
    from meshpool_harness.agent import look
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
    monkeypatch.setattr(ET, "ALL_SECONDS", 5.0)
    monkeypatch.setattr(ET, "AGAIN_SECONDS", 2.0)
    monkeypatch.setattr(OF, "CHECK_SECONDS", 2.0)
    monkeypatch.setattr(OF, "AGAIN_SECONDS", 1.0)
    monkeypatch.setattr(look, "gate", _slow(30))
    agent = _agent(tmp_path, monkeypatch, [])
    d = docx.Document()
    d.add_paragraph("Sales of all stores were 99,999.")
    d.save(tmp_path / "memo.docx")
    agent.steps[0] += f" && cp '{tmp_path}/memo.docx' '{tmp_path}/Stores/memo.docx'"
    CK.begin(f"{agent.id}:1")
    try:
        _turn(agent)
        line = CK.final_line(f"{agent.id}:1")
        assert f"{ET.CUT} in stores.xlsx and memo.docx (the time for them ran out)" in line, line
    finally:
        CK.end(f"{agent.id}:1")
    assert ET._names(["a", "b", "c", "d", "e"]) == "a, b, c and 2 more" and ET._names(["a", "b", "c"]) == "a, b and c" and ET._names(["a"]) == "a"


@pytest.fixture()
def ruled(monkeypatch):
    """The workbooks that the workbook rules are run on."""
    from engines.forge import validate_xlsx as V
    got, real = [], V._opens_cleanly
    monkeypatch.setattr(V, "_opens_cleanly", lambda path, failures: got.append(Path(path).name) or real(path, failures))
    return got


def _typed(p: Path) -> None:
    """A list without a formula whose total is not the sum of its lines: the end check asks about it (engines/sheets/typed_totals.py)."""
    wb = openpyxl.Workbook()
    for row in (("Store", "Sales"), ("North", 1200), ("South", 5300), ("Total", 7900)):
        wb.active.append(row)
    wb.save(p)


@pytest.mark.parametrize("book", [_book, _typed], ids=["formulas", "typed totals"])
def test_the_workbook_rules_run_once_on_a_file_that_stays_as_it_is(book, tmp_path, monkeypatch, ruled):
    from engines.forge import integrity
    monkeypatch.setattr(sys.modules[__name__], "_book", book)
    gates, real = [], integrity.final_gate
    monkeypatch.setattr(integrity, "final_gate", lambda *a, **k: gates.append(real(*a, **k)) or gates[-1])
    _turn(_agent(tmp_path, monkeypatch, []))
    assert ruled == ["stores.xlsx"]                          # the check of the file and the receipt's: 2 before 1 Jan 2027
    assert len(gates) == 1
    clock = ET.NOW.set(None)
    try:
        assert gates == [real(tmp_path / "Stores" / "stores.xlsx")]      # what the receipt says is what its own look would have said
    finally:
        ET.NOW.reset(clock)
    assert len(ruled) == 2


def test_what_the_rules_said_holds_for_the_same_bytes_only_and_never_when_something_was_not_checked(tmp_path, monkeypatch, ruled):
    from engines.forge import validate_xlsx as V
    from meshpool_harness import checks
    p, booked = tmp_path / "stores.xlsx", []
    _book(p)
    alone = V.validate(str(p))
    monkeypatch.setattr(checks, "rules_ran", lambda kind, label, statuses, **k: booked.append(statuses))
    here = ET.NOW.set(ET.Clock())
    try:
        ruled.clear()
        first = V.validate(str(p))
        assert first == alone
        first["failures"].clear()                               # own_layout.leave_out takes findings out
        assert V.validate(str(p)) == alone and ruled == ["stores.xlsx"]
        assert len(booked) == 2 and booked[0] == booked[1]          # each look is on record
        V.validate(str(p), recompute={"checks": [{"cell": "Stores!B2", "expected": 1}]})
        assert len(ruled) == 2
        _book(p, rows=20)
        V.validate(str(p))
        assert len(ruled) == 3
        _book(p, rows=21)
        with monkeypatch.context() as m:
            def no(*a, **k):
                raise TimeoutError("it did not finish in time")
            m.setattr(V, "recalc", no)
            assert any(f.get("unchecked") for f in V.validate(str(p))["failures"])
        assert not any(f.get("unchecked") for f in V.validate(str(p))["failures"]) and len(ruled) == 5
    finally:
        ET.NOW.reset(here)
