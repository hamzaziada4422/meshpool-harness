"""Regression tests for the 7 Dec 2026 QA report, second part: MP-04 (wrong figures shown as checked) and Stop (a
provider call after Stop). No network, no model."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import docx
import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import figures_match as FM  # noqa: E402
from turn_step import step  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    yield tmp_path
    os.environ.pop("MH_CHECK_RUN", None)   # monkeypatch.delenv after yield would record the value and put it back


def _book(path: Path, rows):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


def _memo(path: Path, text: str):
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)
    return path


INVOICES = [["Invoice", "Amount"], ["INV-1001", 1250.0], ["INV-1002", 980.5], ["INV-1003", 412.25],
            ["Total", 2642.75], ["Share of INV-1001", 0.473]]


# ---- MP-04: figures in the documents against the workbook ------------------------------------------------------------

def test_a_memo_that_matches_the_workbook_passes(home):
    book = _book(home / "book.xlsx", INVOICES)
    memo = _memo(home / "memo.docx", "Total billed in 2025: $2,642.75 over INV-1001 (1,250.00, 47.3%), INV-1002 "
                                    "(980.50) and INV-1003 (412.25). 3 invoices, 12 customers.")
    res = FM.compare([book], [memo])
    assert res == [{"doc": "memo.docx", "checked": 5, "off": []}]


@pytest.mark.parametrize("text,bad", [
    ("Total billed: $2,462.75.", "$2,462.75"),                        # mismatched memo total
    ("INV-1001 came to 980.50 and INV-1002 to 1,250.00. Total 2,642.75. Double counted: 3,893.25.", "3,893.25"),
    ("Total billed: 2,230.50 (last month's figure).", "2,230.50"),     # a stale total
])
def test_a_figure_the_workbook_lacks_is_named(home, text, bad):
    book = _book(home / "book.xlsx", INVOICES)
    memo = _memo(home / "memo.docx", text)
    assert bad in FM.compare([book], [memo])[0]["off"]


def test_a_figure_from_a_file_the_person_gave_is_right(home):
    """A note beside a model quotes the company's release: the model holds no such cell, the release does."""
    book = _book(home / "book.xlsx", INVOICES)
    memo = _memo(home / "memo.docx", "Revenue was USD 158.2 million and the total billed $2,642.75. Not in any file: $7,777.10.")
    release = home / "release.eml"
    release.write_text("Third quarter revenue came to 158.2 million.")
    assert FM.compare([book], [memo], [release])[0]["off"] == ["$7,777.10"]
    assert FM.compare([book], [memo])[0]["off"] == ["USD 158.2", "$7,777.10"]


def test_ids_years_and_counts_are_not_amounts():
    assert FM.amounts("INV-1001, order #20431, call 555-1234, in 2025, 14 customers, section 4.1, 1500 staff") == []
    got = [raw for raw, _, _ in FM.amounts("Revenue $1,200, margin 12.5%, cost 980.50 and EGP 3,400")]
    assert got == ["$1,200", "12.5%", "980.50", "EGP 3,400"]


def test_a_figure_in_no_cell_is_not_called_a_match_and_not_called_wrong(home):
    """The line said "a figure does not match the workbook". The figures of a chart were the sum of two rows of the workbook
    (buyout case, 27 Dec 2026): that a figure stands in no cell proves nothing, so the person reads neither (0.0.55)."""
    book = _book(home / "book.xlsx", INVOICES)
    memo = _memo(home / "memo.docx", "Total billed: $2,462.75.")
    CK.begin("r1")
    CK.passed("office_structure", "the file opens and reads correctly", None, "book.xlsx")
    FM.record([book], [memo])
    sm = CK.summary("r1")
    assert sm["line"] == "Checked that the file opens cleanly." and not sm["failed"], sm


def test_a_match_says_exactly_what_was_compared(home):
    book = _book(home / "book.xlsx", INVOICES)
    memo = _memo(home / "memo.docx", "Total billed: $2,642.75.")
    CK.begin("r2")
    FM.record([book], [memo])
    sm = CK.summary("r2")
    assert "that the figures in the documents match the workbook" in sm["line"], sm["line"]


def test_the_agent_turn_compares_what_it_wrote_and_tells_the_model(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")
    work = tmp_path / "w"
    work.mkdir()
    a = core.Agent(str(work), mode="auto", profile="work")
    seen = []

    def post(base, key, body, stream):
        seen.append(body["messages"])
        if len(seen) == 1:
            with step(a):
                _book(work / "book.xlsx", INVOICES)
                _memo(work / "memo.docx", "Total billed: $2,462.75.")
            return {"choices": [{"message": {"role": "assistant", "content": "Done: book.xlsx and memo.docx."},
                                 "finish_reason": "stop"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "The memo total was wrong: fixed."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    CK.begin("r3")
    a.send("Make the invoice workbook and a memo with its total.")
    assert len(seen) == 1 and "workbook" not in CK.summary("r3")["line"]       # it was sent back; now it is in the turn's log


# ---- MP-04: the footer after Stop, and a check that reports late -----------------------------------------------------

class _Sess:
    """The parts of ui.agent_api.Session these methods use."""

    def __init__(self, stopped=False):
        from meshpool_harness.ui import agent_api as A
        self.A = A
        self.events, self.lock, self.id, self.incognito = [], threading.Lock(), "c1", False
        self._stop_req = stopped
        self.agent = type("Ag", (), {"_stop": stopped})()

    def emit(self, e):
        self.events.append(e)


def test_a_stopped_turn_never_gets_a_checked_footer(home, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    s = _Sess(stopped=True)
    for name in ("_stopped_turn", "_recheck_footer"):
        setattr(s, name, getattr(A.Session, name).__get__(s))
    assert s._stopped_turn()


def test_a_late_problem_replaces_the_footer_in_the_open_chat(home):
    from meshpool_harness.ui import agent_api as A
    s = _Sess()
    s._recheck_footer = A.Session._recheck_footer.__get__(s)
    CK.begin("r4")
    CK.passed("office_structure", "the file opens and reads correctly", None, "book.xlsx")
    sm = CK.summary("r4")
    s._ck_shown = ("r4", int(sm["failed"]), len(sm["not_checked"]), "", "", False)
    t = threading.Timer(0.3, lambda: CK.not_checked("workbook_values", "the formula results", "LibreOffice did not "
                                                    "start", "book.xlsx"))
    t.start()
    assert s._recheck_footer(5.0) is True
    ev = s.events[-1]
    assert ev["type"] == "checks_line" and ev["update"] and ev["warn"] and "not checked" in ev["text"]


def test_no_late_problem_means_no_second_footer(home):
    from meshpool_harness.ui import agent_api as A
    s = _Sess()
    s._recheck_footer = A.Session._recheck_footer.__get__(s)
    CK.begin("r5")
    CK.passed("office_structure", "the file opens and reads correctly", None, "book.xlsx")
    sm = CK.summary("r5")
    s._ck_shown = ("r5", int(sm["failed"]), len(sm["not_checked"]), "", "", False)
    assert s._recheck_footer(0.6) is False and s.events == []


# ---- Stop: nothing goes to a model after Stop --------------------------------------------------------------------------

def test_no_learning_or_summary_call_after_stop(home, monkeypatch):
    from meshpool_harness import learn as LRN
    from meshpool_harness import summaries as SU
    from meshpool_harness.ui import agent_api as A
    calls = []
    monkeypatch.setattr(LRN, "after_turn_async", lambda *a, **k: calls.append("learn"))
    monkeypatch.setattr(SU, "on_idle_async", lambda *a, **k: calls.append("summary"))
    for stopped, want in ((True, []), (False, ["learn", "summary"])):
        calls.clear()
        s = _Sess(stopped=stopped)
        s.workdir = str(home)
        s._title_after_reply = lambda: ""
        s._retitle = lambda *a, **k: ""
        for name in ("_stopped_turn", "_after_turn", "_post_turn"):
            setattr(s, name, getattr(A.Session, name).__get__(s))
        threads = []
        real = threading.Thread

        class Th(real):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                threads.append(self)
        monkeypatch.setattr(A.threading, "Thread", Th)
        s._after_turn("go", 0, 0.0)
        for t in threads:
            t.join(5)
        monkeypatch.setattr(A.threading, "Thread", real)
        assert calls == want, (stopped, calls)


# ---- Usage: every request that went out is counted --------------------------------------------------------------------

def _agent(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setattr(core.Agent, "_sleep", lambda self, s: None)
    work = tmp_path / "w"
    work.mkdir(exist_ok=True)
    return core, core.Agent(str(work), mode="auto")


def test_a_failed_request_is_a_call_with_unknown_cost(tmp_path, monkeypatch):
    from meshpool_harness.core import usage
    core, a = _agent(tmp_path, monkeypatch)
    task = usage.start_task(chat="u1")
    a.usage_task = task
    n = []

    def post(base, key, body, stream):
        n.append(1)
        if len(n) == 1:
            raise RuntimeError("HTTP 429: slow down")
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2}}, False
    a._post = post
    with usage.bind(task, "chat"):
        a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    recs = task.records() if hasattr(task, "records") else task._all
    assert len(recs) == 2 == len(n)                    # both requests, as the gateway counts them
    bad = [r for r in recs if r.get("failed")]
    assert len(bad) == 1 and bad[0]["cost"] is None and not bad[0]["reported"] and bad[0]["in"] == 0
    assert usage.summarize(recs)["unpriced_calls"] == 1    # said as "cost not known", never as free


def test_a_health_check_is_counted_with_its_reported_usage(tmp_path, monkeypatch):
    from meshpool_harness.core import usage
    core, a = _agent(tmp_path, monkeypatch)
    task = usage.start_task(chat="u2")
    with usage.bind(task, "chat"):
        core._probe_usage("m", "https://example.invalid/v1",
                          b'{"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":1}}')
    recs = task._all
    assert len(recs) == 1 and recs[0]["source"] == "probe" and recs[0]["in"] == 7 and recs[0]["reported"]


# QA report: helper and summary jobs called DeepSeek while the chat ran on another model the user picked.

def test_helpers_follow_the_chats_model(monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.ui import agent_api as A
    monkeypatch.delenv("MH_MODEL_FAST", raising=False)
    monkeypatch.setenv("MH_MODEL", "settings-default")
    monkeypatch.setattr(A, "read_meta", lambda sid: {"model": "picked-model"} if sid == "c1" else {})
    assert PV.helper_model("c1") == "picked-model"
    assert PV.helper_model(chat_model="other") == "other"
    assert PV.helper_model("nochat") == "settings-default"
    monkeypatch.delenv("MH_MODEL")
    assert PV.helper_model() == PV.DEFAULT_MODEL
    monkeypatch.setenv("MH_MODEL_FAST", "fast-one")
    assert PV.helper_model("c1") == "fast-one"           # a fast model the user set still wins


def test_a_chat_summary_goes_to_the_chats_model(monkeypatch):
    from meshpool_harness import summaries as SU
    from meshpool_harness.ui import agent_api as A
    monkeypatch.delenv("MH_MODEL_FAST", raising=False)
    monkeypatch.setenv("MH_MODEL", "settings-default")
    monkeypatch.setattr(A, "read_meta", lambda sid: {"model": "picked-model"})
    seen = []

    class C:
        def chat(self, model, **kw):
            seen.append(model)
            return {"choices": [{"message": {"content": '{"summary": "x"}'}}]}
    SU._json_call(C(), "s", "u", "chat-summary", 50, sid="c9")
    assert seen == ["picked-model"]


def test_agent_compaction_uses_the_chats_model(tmp_path, monkeypatch):
    from meshpool_harness.agent import compaction
    core, a = _agent(tmp_path, monkeypatch)
    monkeypatch.delenv("MH_MODEL_FAST", raising=False)
    monkeypatch.setattr(a, "current_model", lambda: "picked-model")
    got = {}

    def fake(messages, **kw):
        got.update(kw)
        return None
    monkeypatch.setattr(compaction, "compact_history", fake)
    try:
        a.compact_now()
    except Exception:  # noqa: BLE001 - only the model it asked for matters here
        pass
    assert got.get("model") == "picked-model"
