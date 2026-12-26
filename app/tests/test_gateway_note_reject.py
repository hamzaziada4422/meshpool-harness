"""The meshpool gateway refuses (HTTP 400 "rejected as invalid", every retry) a message that holds a "[meshpool]" tag
anywhere but at its very start. The Edita real-model run (Dec 2026) died on it twice: the figures check and the offer
check were joined into one send-back note, and the recovery then withheld four good tool outputs the gateway had
already taken. These tests replay that run with a fake gateway that applies the same rule."""
import json

import pytest

from meshpool_harness import pace as PACE
from meshpool_harness.agent import core
from meshpool_harness.agent import review_loop as RL
from meshpool_harness.core import client as CL
from meshpool_harness.core import stream as ST
from meshpool_harness.web import verify_numbers

Agent = core.Agent
TAG = "[meshpool]"
FIGS = ("[meshpool] These figures are not in any source collected this turn:\n- '9.70' in: ...EGP 9.70 per share...\n"
        "For each: find a source and cite it, remove it, or mark it plainly as your own estimate.")
OLD_CONSENT = ("\n\n[meshpool] Your reply above ended by asking the user to choose or by offering a next step. Fix only "
               "what this note names.")


def _gateway_refuses(messages) -> bool:
    """The rule measured against llm.meshpool.ai: a tag past the start of a message is refused."""
    return any(isinstance(m.get("content"), str) and TAG in m["content"][1:] for m in messages)


def test_untag_keeps_a_leading_tag_and_drops_later_ones():
    stacked = FIGS + OLD_CONSENT
    out = CL.untag(stacked)
    assert out.startswith(TAG) and out.count(TAG) == 1
    assert "Your reply above ended" in out                 # the note's words stay, only the tag goes
    assert CL.untag("plain text") == "plain text"
    assert CL.untag(FIGS) == FIGS
    assert TAG not in CL.untag("hello\n\n[meshpool] note")


def test_the_offer_note_no_longer_carries_a_second_tag():
    assert TAG not in RL.CONSENT_NOTE
    assert not _gateway_refuses([{"role": "user", "content": FIGS + RL.CONSENT_NOTE}])


def test_outgoing_copy_is_untagged_and_the_history_is_not():
    hist = [{"role": "user", "content": "build it"}, {"role": "assistant", "content": "done"},
            {"role": "user", "content": FIGS + OLD_CONSENT},
            {"role": "user", "content": [{"type": "text", "text": "x\n[meshpool] y"}]}]
    before = json.dumps(hist)
    out = ST.prepare_messages(hist)
    assert not _gateway_refuses(out)
    assert TAG not in out[3]["content"][0]["text"]
    assert json.dumps(hist) == before


def _agent(tmp_path, monkeypatch):
    a = Agent(str(tmp_path), mode="auto")
    monkeypatch.setattr(Agent, "_sleep", lambda self, s: None)
    a._sleep = lambda s: None
    seen = []
    a.emit = lambda e: seen.append(e)
    return a, seen


def test_a_refused_note_is_reworded_and_old_outputs_are_kept(tmp_path, monkeypatch):
    """The second Edita failure: the history held tool outputs the gateway took on the previous call; the send-back
    note was what it refused. The outputs must survive and the turn must go on."""
    a, seen = _agent(tmp_path, monkeypatch)
    a.messages += [{"role": "user", "content": "build the DCF"},
                   {"role": "assistant", "content": "", "tool_calls": [
                       {"id": "c1", "type": "function", "function": {"name": "recalc", "arguments": "{}"}}]},
                   {"role": "tool", "tool_call_id": "c1", "content": "Recalculated: EGP 9.74 per share"},
                   {"role": "assistant", "content": "Edita is worth EGP 9.70 per share. Want the memo next?"}]
    a._ok_len = len(a.messages)                       # all of the above went through on the last call
    a.messages.append({"role": "user", "content": FIGS})
    calls = []

    def post(base, key, body, stream):
        calls.append(body["messages"])
        if any("These figures are not in any source" in str(m.get("content")) for m in body["messages"]):
            raise RuntimeError("HTTP 400: The request was rejected as invalid. (reference: x)")
        return {"choices": [{"message": {"content": "Edita: EGP 9.74 per share (model). Want the memo next?"},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert [m["content"] for m in a.messages if m.get("role") == "tool"] == ["Recalculated: EGP 9.74 per share"]
    assert not any(m.get("content") == CL.WITHHELD for m in a.messages)
    assert a.messages[-1]["content"] == CL.PLAIN_NOTE
    assert any("reworded" in str(e.get("text")) for e in seen if e.get("type") == "status")


def test_stacked_tags_never_reach_the_gateway(tmp_path, monkeypatch):
    """The first Edita failure, end to end: the note as the review loop builds it goes out without a refused tag."""
    a, _ = _agent(tmp_path, monkeypatch)
    a.messages += [{"role": "user", "content": "build the DCF"},
                   {"role": "assistant", "content": "Here it is. Want the memo next?"},
                   {"role": "user", "content": FIGS + OLD_CONSENT}]

    def post(base, key, body, stream):
        if _gateway_refuses(body["messages"]):
            raise RuntimeError("HTTP 400: The request was rejected as invalid. (reference: x)")
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert a.messages[-1]["content"] == FIGS + OLD_CONSENT      # the history is left as it was


def test_withholding_only_touches_outputs_the_gateway_has_not_taken():
    msgs = [{"role": "tool", "content": "old output"}, {"role": "assistant", "content": ""},
            {"role": "tool", "content": "new output"}]
    assert CL._withhold_latest_output(msgs, since=2)
    assert msgs[0]["content"] == "old output" and msgs[2]["content"] == CL.WITHHELD
    assert not CL._withhold_latest_output([{"role": "tool", "content": "old"}], since=1)


@pytest.mark.parametrize("text", [
    "Can you make a DCF model in a private equity style because I have a pipe fund and I want to know if I should "
    "invest in Edita, the Egyptian F&B company, or not? Make the DCF model please",
    "can you build me an LBO for Costco?",
    "write an investment memo on Juhayna",
])
def test_a_deliverable_is_never_a_quick_request(text):
    assert PACE.classify(text) != "quick"


@pytest.mark.parametrize("text", ["what is a DCF?", "what does Edita do?"])
def test_a_question_is_still_quick(text):
    assert PACE.classify(text) == "quick"


def test_link_digits_are_not_figures():
    led = {"sources": [{"passage": "revenue of EGP 20.9 billion, up 29.5%", "title": ""}]}
    a = ("FY2025 revenue EGP 20.9bn, +29.5% ([Edita release](https://edita.com.eg/egp-20-9-billion-up-29-5-yoy/), "
         "https://dailynewsegypt.com/2026/03/12/jumps-72-6/)")
    assert verify_numbers(a, "", [led]).startswith("All 2 figures")


def test_undated_findings_do_not_crash_the_research_pack():
    from engines.valuation.research_pack import _year_key
    keys = sorted(["2025-03-01", "", None, "2024"], key=_year_key)
    assert keys[:2] == ["2025-03-01", "2024"]


def test_failed_checks_are_never_all_good():
    """Edita run: three workbook checks failed (formatting, one formula pattern per row, a typed number), none a
    named problem, and the footer read "Checked · all good" under a reply saying the file was not ready."""
    from meshpool_harness import checks as CK
    sm = {"line": "Checked the totals and formulas, and that the file opens cleanly.", "failed": 3, "not_checked": []}
    short, full = CK.footer("", sm, reply="Edita_DCF_PE_style.xlsx is not ready to send.")
    assert short == "Checked" and "did not pass" not in full          # none of the three is a proven fault with a place: no claim either way (0.0.55)
    ok = {"line": "Checked the totals and formulas, and that the file opens cleanly.", "failed": 0, "not_checked": []}
    assert CK.footer("", ok, reply="Done.")[0] == "Checked · all good"


def test_a_long_session_the_gateway_keeps_refusing_is_compacted_once_and_carries_on(tmp_path, monkeypatch):
    """0.0.36 gate, Eastern Company DCF in EGP: past 405 messages the gateway refused every request, whatever was new,
    and withholding the newest output did not help. The older tool outputs are summarised once and the turn goes on."""
    a, seen = _agent(tmp_path, monkeypatch)
    a.messages.append({"role": "user", "content": "build the DCF"})
    for i in range(40):
        a.messages += [{"role": "assistant", "content": "", "tool_calls": [
                           {"id": f"c{i}", "type": "function", "function": {"name": "shell", "arguments": "{}"}}]},
                       {"role": "tool", "tool_call_id": f"c{i}", "content": f"output {i} " + "x" * 4000}]
    a._ok_len = len(a.messages) - 1
    full = len(json.dumps(a.messages))
    sizes = []

    def post(base, key, body, stream):
        n = len(json.dumps(body["messages"]))
        sizes.append(n)
        if n > full * 0.6:
            raise RuntimeError("HTTP 400: The request was rejected as invalid. (reference: x)")
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert sizes[-1] <= full * 0.6 and len(sizes) <= 6
    assert any("shortened the older tool outputs" in str(e.get("text")) for e in seen if e.get("type") == "status")


def test_a_refusal_compaction_does_not_clear_cannot_loop(tmp_path, monkeypatch):
    a, _ = _agent(tmp_path, monkeypatch)
    a.messages += [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "shell", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "ok"}]
    n = []

    def post(base, key, body, stream):
        n.append(1)
        raise RuntimeError("HTTP 400: The request was rejected as invalid. (reference: x)")
    a._post = post
    with pytest.raises(RuntimeError):
        a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert len(n) <= 10
