"""Stop ends the work on many documents, also when its call has answered "Still reading" and the work runs on. 20 leases and 20 questions went on for
all 400 model calls after Stop, and the workbook was written (review, 1 Jan 2027). A client that only waited too long has not pressed Stop."""
import threading
import time

import build_desk as D
import pytest

from meshpool_harness.agent import mcp_stdio, office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O

QS = [f"Question {n}" for n in range(12)]


class Slow(D.Reader):
    def chat(self, **kw):
        time.sleep(0.05)
        return super().chat(**kw)


@pytest.fixture()
def leases(tmp_path):
    d = tmp_path / "chat"
    d.mkdir()
    for n in range(10):
        D.word(d / f"Lease {n}.docx", f"The rent of shop {n} is EGP {n + 11},000 a month. " * 3)
    return d


def _call(tool, folder, chat="ines", **kw):
    """(the thread of a call as the server makes it, its cancel event, what it will have said)."""
    ev, said = threading.Event(), []

    def run():
        mcp_stdio._CALL.cancel = ev
        said.append(D.office(tool, folder, _chat=chat, **kw))
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, ev, said


def _until(what, s=20):
    end = time.time() + s
    while not what() and time.time() < end:
        time.sleep(0.01)
    assert what()


def _quiet(reader) -> int:
    """How many calls were made once no more come."""
    n = -1
    while n != len(reader.asked):
        n = len(reader.asked)
        time.sleep(0.6)
    return n


@pytest.mark.parametrize("how", ["the call is cancelled", "Stop in the chat", "Stop after the call has answered"])
def test_no_question_is_asked_and_no_file_is_left_after_stop(leases, monkeypatch, how):
    later = how == "Stop after the call has answered"
    monkeypatch.setenv("MH_SLOW_WAIT_S", "0.5" if later else "60")
    reader = D.stand_in(monkeypatch, Slow({}))
    t, ev, said = _call("document_grid", leases, files=["."], questions=QS, save_as="a.xlsx")
    _until(lambda: len(reader.asked) >= 16)
    if later:
        t.join(10)
        assert said[0][0].startswith(O.STILL_READING)
    ev.set() if how == "the call is cancelled" else OJ.stop_scope("ines")
    at = len(reader.asked)
    n = _quiet(reader)
    assert n <= at + 8 < 120, f"{n - at} more calls after Stop"             # eight were under way
    assert [p.name for p in leases.rglob("*.xlsx")] == []
    monkeypatch.setenv("MH_SLOW_WAIT_S", "60")
    text, bad = D.office("document_grid", leases, _chat="ines", files=["."], questions=QS, save_as="a.xlsx")      # asked again: it goes on from there
    assert not bad and (leases / "a.xlsx").exists() and len(reader.asked) <= 120 + 1, (text, len(reader.asked))


def test_a_client_that_waited_too_long_does_not_end_it_and_neither_does_the_stop_of_another_chat(leases, monkeypatch):
    monkeypatch.setenv("MH_SLOW_WAIT_S", "60")
    reader = D.stand_in(monkeypatch, Slow({}))
    t, ev, said = _call("document_grid", leases, files=["."], questions=QS, save_as="a.xlsx")
    _until(lambda: len(reader.asked) >= 16)
    ev.reason = "no reply within 330 s"
    ev.set()
    OJ.stop_scope("omar")
    t.join(60)
    assert len(reader.asked) == 120 and (leases / "a.xlsx").exists(), said


def test_tables_are_not_read_on_and_not_saved(leases, monkeypatch):
    from engines.research import tables as T
    monkeypatch.setenv("MH_SLOW_WAIT_S", "60")
    read, real = [], T._word

    def word(p):
        read.append(p)
        time.sleep(0.2)
        return real(p)
    monkeypatch.setattr(T, "_word", word)
    t, ev, _ = _call("document_tables", leases, files=["."], save_as="t.xlsx")
    _until(lambda: len(read) >= 2)
    ev.set()
    t.join(20)
    assert len(read) <= 4 and not (leases / "t.xlsx").exists()


def test_the_cases_of_a_workbook_end_with_their_programs(tmp_path, monkeypatch):
    from engines.office_kits import tools as K
    from test_excel_cases import CASES, shop
    shop().save(tmp_path / "shop.xlsx")
    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(60)")
    monkeypatch.setattr(K, "MODELMAP", script)
    t, ev, said = _call("excel_cases", tmp_path, path=str(tmp_path / "shop.xlsx"), result="Summary!B1", cases=CASES)
    time.sleep(1)
    ev.set()
    t.join(10)
    assert said and "stopped" in said[0][0].lower(), said
    assert [p.name for p in tmp_path.glob("*.xlsx")] == ["shop.xlsx"]
