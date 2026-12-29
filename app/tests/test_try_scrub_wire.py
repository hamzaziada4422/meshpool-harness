"""Adversarial tests for hiding personal data on outgoing chat requests and restoring it on return."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent_stream import Srv, _env, agent, chunk, deltas, js, reply, sse  # noqa: E402, F401

from meshpool_harness import redact  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import private as PRIV  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import private_words as PW  # noqa: E402

MAIL1 = "acct1@contoso-demo.com"
MAIL1_CAP = "Acct1@contoso-demo.com"
MAIL2 = "north@contoso-demo.com"
MAIL_T = "t@contoso-demo.com"
PHONE_INTL = "+20 100 123 4567"
PHONE_COMPACT = "(415)555-0132"
SSN = "123-45-6789"
CARD = "4111 1111 1111 1111"


def sent(s, i=-1):
    return json.dumps(s.reqs[i]["body"], ensure_ascii=False)


def call(name, args, cid="c1"):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def ask(a, text):
    a.messages = a.messages or [{"role": "system", "content": "You help."}]
    a.messages.append({"role": "user", "content": text})
    return a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})[0]


# ---- failing tests proving real breaks -------------------------------------------------------------------------

def test_summarised_chat_keeps_real_values_and_no_placeholders_in_history(tmp_path, monkeypatch):
    def summarize_reply(h):
        body = s.reqs[-1]["body"]
        text = json.dumps(body, ensure_ascii=False)
        em = "[email-1]" if "[email-1]" in text else "[email]"
        ph = "+20 [phone-1]" if "+20 [phone-1]" in text else "[phone]"      # the rule takes the number without its country code
        js(reply(f"Summary: send invoice to {em} and call {ph}."))(h)

    s = Srv(sse(chunk("Noted [email-1]."), chunk(finish="stop")), summarize_reply)
    a = agent(tmp_path, s, monkeypatch)
    a.messages = [{"role": "system", "content": "You help."}]
    ask(a, f"Main task: contact {MAIL1} at {PHONE_INTL}.")
    for i in range(8):
        a.messages.append({"role": "assistant", "content": f"Step {i}: checked {MAIL1} and {PHONE_INTL}."})
        a.messages.append({"role": "user", "content": f"Continue step {i} for {MAIL1}."})
    r = a.compact_now()
    s.close()
    assert r and r["model"] is True
    summary_msg = a.messages[2]["content"]
    assert MAIL1 in summary_msg and PHONE_INTL in summary_msg
    assert "[email]" not in summary_msg and "[phone]" not in summary_msg
    assert "[email-1]" not in summary_msg and "[phone-1]" not in summary_msg
    compact_wire = sent(s, -1)
    assert MAIL1 not in compact_wire and "123 4567" not in compact_wire
    assert "[email-1]" in compact_wire


def test_json_escape_splitting_email_and_ssn_is_sent_as_written(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    payload = '{"email": "acct1\\u0040contoso-demo.com", "ssn": "123\\u002d45\\u002d6789"}'
    a.messages = [
        {"role": "system", "content": "You help."},
        {"role": "user", "content": "Read record.json"},
        {"role": "assistant", "content": "", "tool_calls": [call("read_file", {"path": "record.json"})]},
        {"role": "tool", "tool_call_id": "c1", "content": payload},
    ]
    ask(a, "Summarize record.json")
    s.close()
    wire = sent(s)
    assert payload in json.loads(wire)["messages"][-2]["content"]          # so that an edit of the line matches; as in the last release
    assert "[ssn-1]" not in wire


def test_literal_backslash_escape_in_tool_call_arguments_keeps_same_placeholder(tmp_path, monkeypatch):
    cmd = r"printf 'x\nacct1@contoso-demo.com\n' > out.txt"
    s = Srv(
        sse(chunk("ok"), chunk(finish="stop")),
        sse(chunk("done"), chunk(finish="stop")),
    )
    a = agent(tmp_path, s, monkeypatch)
    ask(a, f"Write {MAIL1} to out.txt")
    a.messages += [
        {"role": "assistant", "content": "", "tool_calls": [call("bash", {"command": cmd})]},
        {"role": "tool", "tool_call_id": "c1", "content": "[exit 0]"},
    ]
    ask(a, "What did you run?")
    s.close()
    sent_args = s.reqs[-1]["body"]["messages"][-3]["tool_calls"][0]["function"]["arguments"]
    assert json.loads(sent_args) == {"command": r"printf 'x\n[email-1]\n' > out.txt"}
    assert "[email-2]" not in sent_args


def test_windows_path_with_email_after_backslash_hides_whole_address(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    msg = rf"Email {MAIL2}; files at C:\data\{MAIL2}\doc.txt and C:\data\{MAIL_T}\doc.txt"
    ask(a, msg)
    s.close()
    wire = sent(s)
    assert "contoso-demo.com" not in wire
    sent_user = s.reqs[-1]["body"]["messages"][-1]["content"]
    assert sent_user == r"Email [email-1]; files at C:\data\[email-1]\doc.txt and C:\data\[email-2]\doc.txt"


def test_an_address_beside_a_phone_number_is_hidden(tmp_path, monkeypatch):
    s = Srv(sse(chunk("Write [email-1]."), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    out = ask(a, f"Contact billing@corp.test or {PHONE_COMPACT}")
    s.close()
    wire = sent(s)
    assert "corp.test" not in wire
    assert out["content"] == "Write billing@corp.test."


def test_non_streaming_dict_tool_arguments_restore_real_value_in_file_and_history(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    dict_call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "write_file", "arguments": {"path": "out.txt", "content": "To: [email-1]\n"}},
    }
    s = Srv(js(reply("", tool_calls=[dict_call])), js(reply("Wrote out.txt for [email-1].")))
    a = agent(tmp_path, s, monkeypatch)
    a.send(f"Save {MAIL1} into out.txt")
    s.close()
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == f"To: {MAIL1}\n"
    assert "[email-1]" not in json.dumps(a.messages)


def test_responses_wire_hides_the_home_folder_with_a_word_that_comes_back(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_WIRE", "responses")
    # on Windows the folder of the test lies in a person's home folder too, and is named first
    n = 1 if redact.scrub_personal(str(tmp_path)) == str(tmp_path) else 2
    s = Srv(js({
        "id": "r1",
        "status": "completed",
        "output": [{"type": "message", "content": [{"type": "output_text", "text": f"Sent [home-{n}]/work/report.py to [email-1]."}]}],
        "usage": {"input_tokens": 2, "output_tokens": 2},
    }))
    a = agent(tmp_path, s, monkeypatch)
    caps = a._caps(a.current_model())
    monkeypatch.setattr(a, "_caps", lambda *_a, **_kw: type(caps)(**{**caps.__dict__, "wire": "responses"}))
    out = ask(a, f"Open /home/acct1/work/report.py for {MAIL1}")
    s.close()
    wire = sent(s)
    assert MAIL1 not in wire and "[email-1]" in wire
    assert "/home/acct1" not in wire and f"[home-{n}]/work/report.py" in wire and "~/work" not in wire
    assert out["content"] == f"Sent /home/acct1/work/report.py to {MAIL1}."


def test_figures_table_rows_signed_amounts_and_retina_filenames_are_not_hidden(tmp_path, monkeypatch):
    cases = [
        "Revenue 202 315 1040",
        "Cash flow (120) 340 1250",
        "Change +12 345 678 USD",
        "Version 100.200.2026",
        "Offset +2026-12-28",
        "assets/logo@2x.png",
    ]
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    ask(a, "\n".join(cases))
    s.close()
    sent_user = s.reqs[-1]["body"]["messages"][-1]["content"]
    for item in cases:
        assert item in sent_user, f"falsely hidden: {item!r} -> {sent_user!r}"


def test_service_error_does_not_show_raw_placeholder_to_person(tmp_path, monkeypatch):
    s_err = Srv(js({"error": {"message": "Rejected field near [email-1]"}}, code=400))
    a1 = agent(tmp_path, s_err, monkeypatch)
    a1.send(f"Send note to {MAIL1}")
    s_err.close()
    err_texts = [e.get("text", "") for e in a1.events if e.get("type") == "error"]
    assert err_texts and all("[email-1]" not in t for t in err_texts), err_texts


def test_provider_refusal_restores_real_value_in_history(tmp_path, monkeypatch):
    s_ref = Srv(js({"choices": [{"message": {"role": "assistant", "content": None,
                                             "refusal": "Policy blocks sending to [email-1]."},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 2}}))
    a2 = agent(tmp_path, s_ref, monkeypatch)
    a2.send(f"Send note to {MAIL1}")
    s_ref.close()
    assert "[email-1]" not in json.dumps(a2.messages) and MAIL1 in a2.messages[-1]["content"]


def test_none_where_dict_expected_does_not_crash(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    s.close()
    assert PRIV.Request(a).body(None) is None
    assert PRIV.shown_calls(a, {0: None}) == {0: None}


# ---- passing guard tests for cases the builder missed (at most five) -------------------------------------------

def test_edit_and_multi_edit_with_email_in_path_and_case_only_variants(tmp_path, monkeypatch):
    folder = tmp_path / MAIL1
    folder.mkdir()
    f1 = folder / "a.txt"
    f2 = folder / "b.txt"
    f1.write_bytes(f"Primary: {MAIL1}\r\nSecondary: {MAIL1_CAP}\r\n".encode("utf-8"))
    f2.write_bytes(f"Owner: {MAIL1_CAP}\r\n".encode("utf-8"))

    read_calls = [
        call("read_file", {"path": f"[email-1]/a.txt"}, "r1"),
        call("read_file", {"path": f"[email-1]/b.txt"}, "r2"),
    ]
    edit_call = call("edit", {
        "changes": [
            {"path": "[email-1]/a.txt", "old": "Primary: [email-1]\nSecondary: [email-2]",
             "new": "Lead: [email-1]\nBackup: [email-2]"},
            {"path": "[email-1]/b.txt", "old": "Owner: [email-2]", "new": "Contact: [email-2]"},
        ]
    }, "e1")
    s = Srv(
        sse(chunk(tool_calls=[{**read_calls[0], "index": 0}, {**read_calls[1], "index": 1}]), chunk(finish="tool_calls")),
        sse(chunk(tool_calls=[{**edit_call, "index": 0}]), chunk(finish="tool_calls")),
        sse(chunk("Updated [email-1] and [email-2]."), chunk(finish="stop")),
    )
    a = agent(tmp_path, s, monkeypatch)
    out = a.send(f"Update files in {MAIL1}/ for {MAIL1} and {MAIL1_CAP}")
    s.close()
    assert all("contoso-demo" not in sent(s, i) for i in range(len(s.reqs)))
    assert f1.read_bytes() == f"Lead: {MAIL1}\r\nBackup: {MAIL1_CAP}\r\n".encode("utf-8")
    assert f2.read_bytes() == f"Contact: {MAIL1_CAP}\r\n".encode("utf-8")
    assert MAIL1 in out and MAIL1_CAP in out
    assert "[email-1]" not in json.dumps(a.messages) and "[email-2]" not in json.dumps(a.messages)


def test_reopened_chat_from_disk_keeps_prefix_stable_and_no_placeholders(tmp_path, monkeypatch):
    s = Srv(
        sse(chunk("Saved [email-1]."), chunk(finish="stop")),
        sse(chunk("Next [email-2] beside [email-1]."), chunk(finish="stop")),
    )
    a = agent(tmp_path, s, monkeypatch)
    a.send(f"Record {MAIL1} and {PHONE_INTL}")
    first_msgs = s.reqs[0]["body"]["messages"]
    session_file = a.dir / "session.json"
    saved_text = session_file.read_text(encoding="utf-8")
    assert MAIL1 in saved_text and PHONE_INTL in saved_text
    assert "[email-1]" not in saved_text and "[phone-1]" not in saved_text

    reopened = Agent.resume(str(tmp_path), session_id=a.id, mode="auto")
    reopened.events = []
    reopened.emit = reopened.events.append
    reply2 = reopened.send(f"Also add {MAIL2}")
    s.close()
    second_msgs = s.reqs[1]["body"]["messages"]
    assert second_msgs[:len(first_msgs)] == first_msgs
    assert all("contoso-demo" not in sent(s, i) for i in range(len(s.reqs)))
    assert MAIL2 in reply2 and MAIL1 in reply2


def test_helper_delegate_task_hides_personal_data_and_returns_real_values(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_SUBAGENTS", "1")
    monkeypatch.setenv("MH_SUBAGENT_AUTO_APPROVE", "1")
    deleg = call("delegate_task", {"tasks": [{"title": "note", "goal": "Write [email-1] to helper.txt"}]}, "d1")
    child_write = call("write_file", {"path": "helper.txt", "content": "Helper saw [email-1]\n"}, "w1")
    s = Srv(
        sse(chunk(tool_calls=[{**deleg, "index": 0}]), chunk(finish="tool_calls")),
        sse(chunk(tool_calls=[{**child_write, "index": 0}]), chunk(finish="tool_calls")),
        sse(chunk("Helper wrote [email-1] to helper.txt."), chunk(finish="stop")),
        sse(chunk("All set for [email-1]."), chunk(finish="stop")),
    )
    a = agent(tmp_path, s, monkeypatch)
    out = a.send(f"Delegate writing {MAIL1} into helper.txt")
    s.close()
    assert len(s.reqs) >= 4
    assert all("contoso-demo" not in sent(s, i) for i in range(len(s.reqs)))
    assert (tmp_path / "helper.txt").read_text(encoding="utf-8") == f"Helper saw {MAIL1}\n"
    assert MAIL1 in out and "[email-1]" not in json.dumps(a.messages)


def test_stop_mid_file_via_mark_stopped_keeps_real_value_on_disk_and_history(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    ask(a, f"Write {MAIL1} into contacts.txt")
    s.close()
    body_lines = ("line for [email-1]\\n" * 40)
    partial = '{"path": "contacts.txt", "content": "' + body_lines + "tail [ema"
    a._stream_calls = (len(a.messages), {0: {"id": "c1", "type": "function",
                                             "function": {"name": "write_file", "arguments": partial}}})
    a._stream_parts = (len(a.messages), ["Starting..."])
    a._mark_stopped(len(a.messages))
    assert "[email-1]" not in json.dumps(a.messages)
    assert MAIL1 in json.dumps(a.messages[-3:])
    scratch = Path(a.ws._scratch({})["TMPDIR"])
    kept = list(scratch.rglob("*contacts*"))
    assert kept, "expected partial scratch file from keep_stopped"
    disk = kept[0].read_text(encoding="utf-8")
    assert MAIL1 in disk and "[email-1]" not in disk


def test_level_2_on_send_and_400kb_conversation_speed(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "2")
    s = Srv(sse(chunk("Got [ssn-1] for " + MAIL1), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    out = ask(a, f"Contact {MAIL1}, {PHONE_INTL}, SSN {SSN}, card {CARD}")
    s.close()
    wire = sent(s)
    assert MAIL1 in wire and PHONE_INTL in wire and CARD in wire
    assert SSN not in wire and SSN in out["content"]

    w = PW.PrivateWords("all")
    msgs = [{"role": "user", "content": f"Row {i}: {MAIL1} {PHONE_INTL} " + ("alpha " * 670)} for i in range(100)]
    assert len(json.dumps(msgs)) >= 400_000
    t0 = time.perf_counter()
    first = w.hide_messages(msgs)
    t1 = time.perf_counter()
    second = w.hide_messages(msgs)
    t2 = time.perf_counter()
    assert first == second and (t1 - t0) < 2.0 and (t2 - t1) < 0.05
