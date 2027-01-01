"""From the last answer to the file: a turn that made a large workbook hands it over in time, reads it once, and can be stopped."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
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
    root.mkdir()
    _book(made)
    agent = A.Agent(str(root), mode="skip", profile="work", emit=events.append)
    agent.checkpoint = Checkpoints(root, tmp_path / "turns")
    steps = [f"cp '{made}' '{root}/stores.xlsx'"]

    def chat(self, turn):
        turn["calls"] += 1
        if not steps:
            OPENED.clear()                                 # what comes before the last answer is not counted
            return {"role": "assistant", "content": SAID}, False
        name = next(n for n in ("bash", "shell", "exec_command") if n in self._tool_names())
        args = {"bash": '{"command": %s}', "shell": '{"command": ["bash", "-lc", %s]}', "exec_command": '{"cmd": %s}'}[name]
        import json
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": args % json.dumps(steps.pop())}}]}, False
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


def test_stop_goes_through_during_the_last_checks(tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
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


def test_an_outside_agents_turn_has_the_same_limit_and_the_same_stop(tmp_path, monkeypatch):
    """Codex, Hermes and Pi: the gate of office_finish.run."""
    from engines.forge import validate_xlsx
    monkeypatch.setattr(ET, "LARGE_BYTES", 1000)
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


def test_a_small_file_has_no_limit_and_no_thread(tmp_path):
    import threading
    _book(tmp_path / "stores.xlsx", 20)
    clock = ET.Clock(lambda: True)
    clock.begin([tmp_path / "stores.xlsx"])
    assert clock.step(threading.get_ident) == threading.get_ident()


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
