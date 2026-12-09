"""Edita, 0.0.29: the agent said "Writing the model now." and ended the turn; a one-shot write cut off at the output
limit was never retried; a follow-up ("where is it") got the 25 s quick budget that refuses file work. No network."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import pace  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent, _announces_action  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


def _script(agent, replies, finish=None):
    seq, fins = list(replies), list(finish or [])

    def fake(base, key, body, stream):
        return {"choices": [{"message": seq.pop(0), "finish_reason": fins.pop(0) if fins else "stop"}],
                "usage": {}}, False
    agent._post = fake
    return seq


def _call(name, args, cid="c1", raw=None):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": raw if raw is not None
                                                     else json.dumps(args)}}]}


@pytest.mark.parametrize("text", ["I have everything I need. Writing the model now.", "Now building the workbook.",
                                  "Running it now.", "On it.", "Send \"go\" and I'll write the workbook."])
def test_a_promise_without_a_subject_is_a_promise(text):
    assert _announces_action(text)


@pytest.mark.parametrize("text", ["Done. The file is saved.", "Writing is hard.", "Building a DCF needs inputs."])
def test_finished_statements_are_not_promises(text):
    assert not _announces_action(text)


@pytest.mark.parametrize("text", ["where is it", "go", "Where's the file?", "did you build it", "status"])
def test_a_follow_up_on_work_already_asked_is_never_a_quick_request(text):
    assert pace.classify(text) == "normal"


def test_a_quick_question_is_still_quick():
    assert pace.classify("what is the capital of France?") == "quick"


def test_a_turn_that_promises_the_file_and_stops_is_pushed_to_do_it(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    left = _script(a, [_call("write_file", {"path": "a.txt", "content": "1"}),
                       {"role": "assistant", "content": "I have everything I need. Writing the model now."},
                       _call("write_file", {"path": "model.txt", "content": "the model"}, cid="c2"),
                       {"role": "assistant", "content": "Saved model.txt."}])
    assert a.send("build the model file") == "Saved model.txt."
    assert (tmp_path / "model.txt").read_text() == "the model" and not left


def test_a_write_cut_at_the_output_limit_is_retried_in_pieces_not_dropped(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    cut = _call("write_file", {}, raw='{"path": "big.txt", "content": "part one')
    left = _script(a, [cut,
                       {"role": "assistant", "content": "The write was cut off before it ran, so I could not write it."},
                       _call("write_file", {"path": "big.txt", "content": "part one"}, cid="c2"),
                       _call("write_file", {"path": "big.txt", "content": " part two", "append": True}, cid="c3"),
                       {"role": "assistant", "content": "Saved big.txt in two parts."}],
                   finish=["length", "stop"])
    assert a.send("write big.txt") == "Saved big.txt in two parts."
    assert (tmp_path / "big.txt").read_text() == "part one part two" and not left


def test_a_cut_call_ends_the_quick_budget(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.pace_deadline = 9e12
    _script(a, [_call("write_file", {}, raw='{"path": "x", "content": "ab'),
                _call("write_file", {"path": "x", "content": "ab"}, cid="c2"),
                {"role": "assistant", "content": "ok"}], finish=["length"])
    a.send("where is it")
    assert a.pace_deadline == 0.0 and (tmp_path / "x").exists()


def test_a_dcf_build_crash_is_retried_with_research_off_and_says_so(tmp_path, monkeypatch):
    from engines.sheets import scanned as SN
    from meshpool_harness.agent import office_mcp_server as O
    for k, v in {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0",
                 "MH_VALUATION_AUTOPILOT": "0", "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0",
                 "MH_VALUATION_TARGETS": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    spec = json.loads((Path(__file__).parent / "fixtures" / "dcf_spec_example.json").read_text())
    build = {"volume_label": "Units", "volume": 100, "volume_growth": 0.03, "price_label": "Price",
             "price_growth": 0.02, "source": "Annual report FY2025 p.40", "rationale": "x"}
    real, calls = SN.build_dcf, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise IndexError("list index out of range")
        return real(*a, **k)
    monkeypatch.setattr(SN, "build_dcf", flaky)
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States",
                                           industry="Machinery", filename="ex.xlsx", financials=spec, revenue_build=build)
    assert not failed and len(calls) == 2 and (tmp_path / "ex.xlsx").exists(), text
    assert "live research step failed" in text and "IndexError" in text
    monkeypatch.setattr(SN, "build_dcf", lambda *a, **k: (_ for _ in ()).throw(IndexError("boom")))
    text, failed = O._dcf_from_scanned_now(None, company="Other Co", country="United States", industry="Machinery",
                                           filename="o.xlsx", financials=spec, revenue_build=build)
    assert failed and "IndexError" in text and "boom" in text


def _dcf_env(monkeypatch, tmp_path):
    for k, v in {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0",
                 "MH_VALUATION_AUTOPILOT": "0", "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0",
                 "MH_VALUATION_TARGETS": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    spec = json.loads((Path(__file__).parent / "fixtures" / "dcf_spec_example.json").read_text())
    build = {"volume_label": "Units", "volume": 100, "volume_growth": 0.03, "price_label": "Price",
             "price_growth": 0.02, "source": "Annual report FY2025 p.40", "rationale": "x"}
    return spec, build


def test_a_crash_while_writing_the_reply_still_reports_the_saved_workbook(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    spec, build = _dcf_env(monkeypatch, tmp_path)

    def boom(*a, **k):
        return [][0]
    monkeypatch.setattr(O, "_dcf_summary", boom)
    text, failed = O._dcf_from_scanned_now(None, company="Example Industrial Co", country="United States",
                                           industry="Machinery", filename="ex.xlsx", financials=spec, revenue_build=build)
    assert not failed and (tmp_path / "ex.xlsx").exists()
    assert "Saved the DCF workbook" in text and "IndexError" in text and "boom" in text


def test_the_slow_job_wrapper_names_the_failing_line_not_just_the_message(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))

    def crash(path, **kw):
        return [][3]
    text, failed = O._slow("dcf_from_scanned", crash, "")
    assert failed and "IndexError: list index out of range" in text and "(at " in text   # the failing line is named (core/toolerr)
