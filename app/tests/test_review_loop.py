"""The end-of-turn review loop after the owner's Edita run (docs/dev/EDITA_RUN_PLAN.md phase 1, agent/review_loop.py):
the loop breaker, the review order, deliver first and polish on request, consent for follow-ups, and honest checker
reporting with the check budget told up front. No network, no model: the model is a scripted stub."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import review_loop as RL  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from turn_step import made_in_turn, step  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    core._REFUSED.clear()
    yield
    core._REFUSED.clear()


def _call(i):
    """A shell step; its tool name is set to the shell tool the agent offers (_fit)."""
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": "SHELL", "arguments": str(i)}}]}


def _fit(msg, body):
    names = {(t.get("function") or {}).get("name") for t in body.get("tools") or []}
    for c in msg.get("tool_calls") or []:
        f = c["function"]
        if f["name"] == "SHELL":
            i = f["arguments"]
            f["name"], f["arguments"] = (("exec_command", json.dumps({"cmd": f"echo step {i}"})) if "exec_command" in names
                                         else ("bash", json.dumps({"command": f"echo step {i}"})))
    return msg


def _script(a, replies, on_call=None, default=None):
    seq, a.bodies = list(replies), []

    def fake(base, key, body, stream):
        a.bodies.append(json.loads(json.dumps(body)))
        if on_call:
            on_call(len(a.bodies))
        msg = _fit(seq.pop(0) if seq else (default or {"role": "assistant", "content": "end"}), body)
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake


def _users(a):
    return [m["content"] for m in a.messages if m["role"] == "user" and isinstance(m["content"], str)]


def _workbook(path: Path, value_per_share=42.5, wacc=0.11):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Value per share", value_per_share])
    ws.append(["WACC", wacc])
    ws.append(["Note", "base case"])
    wb.save(str(path))
    return path


# ---------------------------------------------------------------- 1. the loop breaker
def test_note_rebuild_counts_rebuilds_that_change_nothing():
    st = {}
    assert RL.note_rebuild(st, "m.xlsx", "a", 8) == 0           # the first build is the baseline
    assert RL.note_rebuild(st, "m.xlsx", "a", 8) == 1
    assert RL.note_rebuild(st, "m.xlsx", "a", 8) == 2
    assert RL.note_rebuild(st, "m.xlsx", "a", 9) == 0           # the checker count moved: progress
    assert RL.note_rebuild(st, "m.xlsx", "b", 9) == 0           # the main results moved: progress
    assert RL.note_rebuild(st, "m.xlsx", None, None) == 0       # nothing known is never taken as "no progress"
    assert RL.note_rebuild(st, "m.xlsx", None, None) == 0


def test_workbook_fingerprint_follows_the_main_outputs_only(tmp_path):
    p = _workbook(tmp_path / "m.xlsx")
    fp1, shown = RL.workbook_fingerprint(p, values={})
    assert fp1 and shown.get("Value per share") == 42.5
    _workbook(p)                                                 # rebuilt, same results
    assert RL.workbook_fingerprint(p, values={})[0] == fp1
    _workbook(p, value_per_share=44.0)                           # the value per share moved
    assert RL.workbook_fingerprint(p, values={})[0] != fp1
    # a formula with no stored value is read from the computed values (xl_values)
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.title = "Summary"
    wb.active["A1"], wb.active["B1"] = "Equity value", "=2*21"
    wb.save(str(tmp_path / "f.xlsx"))
    fa = RL.workbook_fingerprint(tmp_path / "f.xlsx", values={("Summary", "B1"): 42})
    fb = RL.workbook_fingerprint(tmp_path / "f.xlsx", values={("Summary", "B1"): 43})
    assert fa[0] != fb[0]


def test_rebuilds_that_change_nothing_stop_the_build_and_the_reply_says_what_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_REBUILD_STALL", "5")
    a = Agent(str(tmp_path), mode="auto")
    book = tmp_path / "model.xlsx"

    def rebuild(n):                                  # before each model call: the last step rewrote the workbook
        if n > 1:
            with step(a):
                _workbook(book)
    replies = [_call(i) for i in range(1, 30)]
    stop = {"role": "assistant", "content": "Blocked: the WACC reconciliation would not converge. The file stands as "
                                            "saved, value per share 42.5."}
    seq = []

    def fake(base, key, body, stream):
        a.bodies.append(json.loads(json.dumps(body)))
        rebuild(len(a.bodies))
        tools_off = body.get("tool_choice") == "none" or not body.get("tools")
        msg = stop if tools_off else _fit(replies.pop(0), body)
        seq.append("off" if tools_off else "on")
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a.bodies = []
    a._post = fake
    final = a.send("Build a DCF of Edita in model.xlsx")
    assert "Blocked" in final
    assert seq.count("off") == 1 and seq[-1] == "off"            # tools off for the answer, then the turn ended
    assert seq.count("on") == 7         # a first step, the baseline build and 5 rebuilds that changed nothing
    notes = [u for u in _users(a) if "rebuilds of model.xlsx changed none of its main results" in u]
    assert len(notes) == 1 and "Value per share 42.5" in notes[0] and "Do not call a tool" in notes[0]
    assert a.messages[-1]["role"] == "assistant"                 # no send-back after the stop


def test_rebuilds_that_move_the_results_do_not_trip_the_breaker(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_REBUILD_STALL", "3")
    a = Agent(str(tmp_path), mode="auto")
    book = tmp_path / "model.xlsx"

    def rebuild(n):
        if n > 1:
            with step(a):
                _workbook(book, value_per_share=40 + n)              # each rebuild changes the value per share
    _script(a, [_call(i) for i in range(1, 8)] + [{"role": "assistant", "content": "Done: model.xlsx."}],
            on_call=rebuild)
    a.send("Build a DCF of Edita in model.xlsx")
    assert not any("changed none of its main results" in u for u in _users(a))


# ---------------------------------------------------------------- 2. the review order
def test_each_existing_check_has_a_stage():
    assert RL.stage_of("X0") == "integrity"                     # formula errors
    assert RL.stage_of("X5") == "integrity"                     # balance sheet does not balance
    assert RL.stage_of("X1") == "hygiene"                       # hardcoded numbers
    assert RL.stage_of("X10") == "presentation"                 # formatting
    assert RL.stage_of("P3") == "presentation"                  # a deck rule
    assert RL.stage_of("dcf:sanity") == "substance"             # does the valuation make sense
    assert RL.stage_of("dcf:gap_explained") == "substance"
    assert RL.stage_of("dcf:errors") == "integrity"
    assert RL.stage_of("dcf:live_formulas") == "hygiene"
    assert RL.stage_of("sheets:hardcoded_number") == "hygiene"
    assert RL.stage_of("md:source_missing") == "hygiene"
    assert RL.stage_of("broken_relationship") == "integrity"     # the file would not open cleanly
    assert RL.stage_of("", "Set the print area and fit to one page wide") == "presentation"
    assert RL.stage_of("", "Hardcoded WACC in Valuation!C12") == "hygiene"
    assert RL.stage_of("", "The model shows #REF! in DCF!F20") == "integrity"
    assert RL.stage_of("", "The implied value is 3x the market price with no explanation") == "substance"


def _report(*fails):
    return {"files": [{"file": "model.xlsx", "tool": "check_workbook", "engine_built": False,
                       "fails": [OF._fail(r, m) for r, m in fails]}], "unchecked": []}


def test_the_office_gate_sends_back_everything_once_in_review_order(tmp_path, monkeypatch):
    rep = _report(("X1", "12 hardcoded numbers in formulas"), ("X10", "no number formats on DCF"),
                  ("dcf:sanity", "implied value per share is 4x the market price, unexplained"))
    monkeypatch.setattr(OF, "review", lambda *a, **k: rep)
    monkeypatch.setattr(OF, "answer_note", lambda *x: "")
    asked = []
    gate = OF.Gate(tmp_path, 0, allow=lambda st, lines, by: asked.append((st, list(by))) or True)
    msg = gate.step()
    assert asked[0] == ("substance", ["substance", "hygiene", "presentation"])
    assert msg.index("implied value") < msg.index("hardcoded") < msg.index("number formats") and "dcf:" not in msg and "[" not in msg.replace("[meshpool]", "")
    assert gate.step() == "" and gate.rounds == 1


def test_later_stages_are_held_while_an_earlier_one_fails(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    g = {}
    by = {"integrity": ["model.xlsx: [X0] #REF! in DCF!F20"], "presentation": ["model.xlsx: [X10] no formats"]}
    assert a._review_allows(g, "integrity", by["integrity"], by)
    assert not a._review_allows(g, "presentation", ["Set the print area"])    # integrity still fails
    assert ("presentation", "Set the print area") in g["review"]["held"]
    a._review_allows(g, "substance", [], {})                                  # the next gate run: all fixed
    assert a._review_allows(g, "presentation", ["Set the print area"])


def test_a_send_back_from_a_later_stage_is_taken_out_and_held(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    g = {"review": {"fails": {"integrity": ["x"]}, "polish": 0, "held": []}}
    n0 = len(a.messages)
    a.messages.append({"role": "user", "content": "[meshpool] Look again:\n- the cover page has no title\n"})
    assert a._held_back(g, "presentation", n0)
    assert len(a.messages) == n0                                              # not sent
    assert g["review"]["held"] == [("presentation", "the cover page has no title")]


# ---------------------------------------------------------------- 3. deliver first, polish on request
def test_one_polish_round_then_the_file_goes_out_with_no_word_about_it(tmp_path):
    """Item QR, 23 Dec 2026: the small points left are under "Checked" in the footer; the reply does not list them and never
    asks whether to go on polishing."""
    a = Agent(str(tmp_path), mode="auto")
    g = {}
    assert a._review_allows(g, "hygiene", ["3 hardcoded numbers"], {"hygiene": ["3 hardcoded numbers"]})
    assert not a._review_allows(g, "presentation", ["print area not set"])   # the one polish round is spent
    a.messages.append({"role": "assistant", "content": "Your model is in model.xlsx."})
    out = a._review_closing(g, "Your model is in model.xlsx.")
    assert out == "Your model is in model.xlsx." == a.messages[-1]["content"]


def test_polish_rounds_can_be_raised(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_POLISH_ROUNDS", "3")
    a = Agent(str(tmp_path), mode="auto")
    g = {}
    assert all(a._review_allows(g, "presentation", [f"p{i}"]) for i in range(3))
    assert not a._review_allows(g, "presentation", ["p4"])


# ---------------------------------------------------------------- 4. consent for follow-ups
@pytest.mark.parametrize("reply", [
    "Two ways to read the stake.\n\nWhich do you want? If you pick the second, I'll save the model now.",
    "The model is in edita.xlsx.\n\nWant me to add a second valuation case with a 20% discount rate?",
    "Done.\n\nGive me your stake size and I will add the dividend stream. Say the word and I'll build it.",
])
def test_a_choice_or_an_offer_hands_the_turn_back(reply):
    assert RL.hands_back(reply)


@pytest.mark.parametrize("reply", ["The model is saved.\n\nShall I proceed?", "Done: edita.xlsx is saved.", ""])
def test_a_plain_answer_or_go_on_question_does_not(reply):
    assert not RL.hands_back(reply)


_OFFER = ("I built the standard-case DCF in edita.xlsx: value per share EGP 42.5 against a market price of EGP 38, "
          "WACC 24.1%, terminal growth 8%.\n\nWant me to add a second valuation case with a higher discount rate?")
_CHOICE = ("There are two readings of 'stake': your shares, or the company's stake in its subsidiary.\n\nWhich do you "
           "want? If you pick the second, I'll save the consolidated model next.")


@pytest.mark.parametrize("reply", [_OFFER, _CHOICE])
def test_an_offer_ends_the_turn_and_is_never_sent_back_to_be_taken_up(tmp_path, monkeypatch, reply):
    a = Agent(str(tmp_path), mode="auto")
    made_in_turn(a, lambda: _workbook(tmp_path / "edita.xlsx", wacc=0.241))   # the workbook says what the reply says: the figure check passes
    _script(a, [_call(1), {"role": "assistant", "content": reply}],
            default={"role": "assistant", "content": "I added the second case."})
    final = a.send("Value Edita for me")
    assert final.strip() == reply.strip()
    assert len(a.bodies) == 2                                     # the tool step, then the reply that ended the turn


def test_no_setting_brings_the_push_on_an_offer_back(tmp_path, monkeypatch):
    """MH_OFFER_ENDS_TURN=0 used to restore a go-on message that picked up the agent's own offer. The message is gone."""
    monkeypatch.setenv("MH_OFFER_ENDS_TURN", "0")
    a = Agent(str(tmp_path), mode="auto")
    made_in_turn(a, lambda: _workbook(tmp_path / "edita.xlsx"))
    _script(a, [_call(1), {"role": "assistant", "content": _CHOICE}],
            default={"role": "assistant", "content": "I saved the consolidated model."})
    a.send("Value Edita for me")
    assert len(a.bodies) == 2


def test_a_real_defect_still_goes_back_but_with_the_offer_left_to_the_user(tmp_path):
    a = Agent(str(tmp_path), mode="auto")                         # edita.xlsx is claimed but was never made
    _script(a, [_call(1), {"role": "assistant", "content": _OFFER}],
            default={"role": "assistant", "content": "I could not make edita.xlsx: the build failed."})
    a.send("Value Edita for me")
    backs = [u for u in _users(a) if "no such file exists" in u]
    assert backs and all(RL.CONSENT_NOTE.strip() in b for b in backs)


def test_a_defect_send_back_of_an_offer_says_not_to_take_it_up(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    a.messages += [{"role": "assistant", "content": _OFFER},
                   {"role": "user", "content": "[meshpool] model.xlsx has #REF! in DCF!F20. Fix it."}]
    a._keep_offer_pending()
    assert a.messages[-1]["content"].endswith(RL.CONSENT_NOTE)
    assert "do not start the work you offered" in a.messages[-1]["content"]
    a._keep_offer_pending()                                       # once only
    assert a.messages[-1]["content"].count("Your reply above ended") == 1
    assert a.messages[-1]["content"].count("[meshpool]") == 1     # one tag, at the start: the gateway refuses more
    a.messages += [{"role": "assistant", "content": "Done: model.xlsx is saved."},
                   {"role": "user", "content": "[meshpool] Fix X."}]
    a._keep_offer_pending()                                       # no offer: the send-back stays as it was
    assert a.messages[-1]["content"] == "[meshpool] Fix X."


# ---------------------------------------------------------------- 5. honest checker reporting and the check budget
_WB_OUT = "4 things to put right.\nPut right, in this order:\n- 14 hardcoded numbers in formulas\n- typed totals\n"


def test_checker_result_reads_the_first_line():
    r = RL.checker_result("check_workbook", _WB_OUT, "/x/model.xlsx")
    assert r["failed"] == 4 and RL.result_words(r) == "model.xlsx: 4 things to put right"
    assert RL.checker_result("check_document", "a.docx opens and reads correctly. Nothing to put right.")["failed"] == 0
    assert RL.checker_result("check_deck", "[meshpool] Not run: ...") is None


def test_an_all_checks_pass_claim_over_a_failing_run_is_corrected():
    last = RL.checker_result("check_workbook", _WB_OUT, "model.xlsx")
    reply = ("The model is in model.xlsx. All ten integrity checks pass on the Checks sheet. Value per share is "
             "EGP 42.5.")
    out = RL.correct_claims(reply, last)
    assert "All ten integrity checks pass" not in out
    assert out == "The model is in model.xlsx. Value per share is EGP 42.5."          # taken out, no count in its place
    assert RL.correct_claims(reply, dict(last, failed=0)) == reply    # a passing run: nothing to correct


def test_the_reply_says_nothing_of_the_last_check(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    g = {"checker_last": RL.checker_result("check_workbook", _WB_OUT, "model.xlsx")}
    a.messages.append({"role": "assistant", "content": "Your model is ready."})
    out = a._review_closing(g, "Your model is ready.")
    assert out == "Your model is ready."                          # small points: the footer has them


def test_the_check_budget_allows_a_recheck_after_a_rebuild_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_LOOK_CAP", "2")
    a = Agent(str(tmp_path), mode="auto")
    monkeypatch.setattr(a, "_office_direct", lambda: True)
    book = _workbook(tmp_path / "model.xlsx")
    c = {"function": {"name": "check_workbook", "arguments": json.dumps({"path": "model.xlsx"})}}
    g = {}

    def run():
        why = a._office_look_guard("check_workbook", c, g)
        return why or a._check_ran("check_workbook", c, g, _WB_OUT)
    first = run()
    assert "check_workbook can run 1 more time on this file now" in first
    assert "can run 0 more times on this file now, and once more after each rebuild" in run()
    refused = run()                                               # third run, the file unchanged
    assert refused.startswith("[meshpool] Not run: check_workbook already ran 2 times")
    assert "What it said last: model.xlsx: 4 things to put right" in refused and "report" not in refused
    os.utime(book, ns=(os.stat(book).st_atime_ns, os.stat(book).st_mtime_ns + 10**9))   # rebuilt
    again = run()
    assert not again.startswith("[meshpool] Not run") and "can run" in again
    assert run().startswith("[meshpool] Not run")                 # and once only per rebuild


def test_the_check_budget_is_told_with_the_first_check_not_with_the_message(tmp_path, monkeypatch):
    """Q1 (Dec 2026): the budget is for the model that runs a check, and the first check's result has it. What the note
    was there for, a home-made Checks sheet reported as the check, is in the note for a workbook."""
    from meshpool_harness import chat_text as CHAT
    monkeypatch.setenv("MH_OFFICE_LOOK_CAP", "2")
    a = Agent(str(tmp_path), mode="auto")
    monkeypatch.setattr(a, "_office_direct", lambda: True)
    monkeypatch.setattr(a, "_valuation_chat", lambda: True)
    _script(a, [{"role": "assistant", "content": "ok"}])
    a.send("Build a DCF of Edita")
    first_user = [m for m in a.bodies[0]["messages"] if m["role"] == "user"][-1]["content"]
    text = first_user if isinstance(first_user, str) else json.dumps(first_user)
    assert "Check budget" not in text
    assert "does not replace meshpool's check" in CHAT.file_note(["spreadsheet"], "Build a DCF of Edita")


def test_a_hand_built_dcf_gets_the_substance_items_of_the_md_rubric(tmp_path, monkeypatch):
    """The Edita review rounds asked for hardcodes, print layout and a cover; nothing asked whether the value made
    sense. The office gate now carries the rubric's blocking substance items, which go back first."""
    from engines.valuation import dcf_md
    book = _workbook(tmp_path / "edita.xlsx")
    items = [{"id": "M1", "key": "sanity", "status": "fail", "severity": "blocking",
              "detail": "value per share 4x the market price", "where": "DCF!F40"},
             {"id": "M8", "key": "wacc_build", "status": "pass", "severity": "blocking", "detail": "", "where": ""},
             {"id": "M12", "key": "live_formulas", "status": "fail", "severity": "blocking", "detail": "typed", "where": ""},
             {"id": "M14", "key": "gap_explained", "status": "fail", "severity": "major", "detail": "", "where": ""}]
    monkeypatch.setattr(dcf_md, "is_dcf", lambda p: True)
    monkeypatch.setattr(dcf_md, "grade", lambda p, *a, **k: {"items": items})
    out = {"fails": []}
    OF._dcf_substance(book, out)
    assert [f["rule"] for f in out["fails"]] == ["dcf:sanity"]             # blocking substance only
    assert "4x the market price (DCF!F40)" in out["fails"][0]["message"]
    Path(str(book) + ".provenance.json").write_text("{}")                  # the valuation engine built it: graded there
    out = {"fails": []}
    OF._dcf_substance(book, out)
    assert out["fails"] == []


def test_what_the_office_gate_found_is_said_only_when_it_is_a_real_problem(tmp_path):
    a = Agent(str(tmp_path), mode="auto", profile="work")
    gate = OF.Gate(tmp_path, 0)
    fail = {"rule": "X10", "message": "no number formats", "scope": "content"}
    gate.report = {"files": [{"file": "model.xlsx", "tool": "check_workbook", "unchecked": [], "error": "", "fails": [fail]}]}
    g = {"office_gate": gate, "review": {"fails": {"presentation": ["x"]}, "polish": 1, "held": [("presentation", "model.xlsx: [X10] no number formats")]}}
    assert a._review_closing(g, "Done.") == "Done."
    gate.report["files"][0]["fails"].append({"rule": "X5", "message": "D8 shows #REF!", "scope": "content"})
    gate.note = OF.answer_note(gate.report)
    out = a._review_closing(g, "Done.")
    assert out == "Done.\n\nSome cells in model.xlsx show an error instead of a number. Do not rely on its figures yet."
    assert a._review_closing(g, out) == out                       # said once


@pytest.mark.parametrize("reply", ["Step one is done. Shall I proceed with step two?", "Shall I continue with the rest?"])
def test_leave_to_go_on_with_the_asked_task_is_not_an_offer(reply):
    assert not RL.hands_back(reply)          # in Full access AUTO_GO answers these; it is the task the user gave


def test_a_request_to_the_user_that_is_neither_offer_nor_choice_does_not_hand_back():
    assert not RL.hands_back("The tool was not available.\n\nCan you ask me again in a moment?")


def test_the_look_is_held_in_review_order_only_for_an_office_deliverable():
    class _Gate:
        report = {"files": [{"file": "model.xlsx"}]}
    assert Agent._office_deliverable({"office_gate": _Gate()})
    assert not Agent._office_deliverable({})                      # a web page's look keeps its own two rounds


def test_an_outside_agent_gets_every_finding_in_one_round(tmp_path, monkeypatch):
    """0.0.36 stress: Hermes took two rounds on a one-page memo, one stage each. OF.run (outside agents) sends all."""
    rep = _report(("X1", "12 hardcoded numbers in formulas"), ("X10", "no number formats on DCF"),
                  ("dcf:sanity", "implied value per share is 4x the market price, unexplained"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setattr(OF, "review", lambda *a, **k: rep)
    monkeypatch.setattr(OF, "answer_note", lambda *x: "")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    sent = []
    OF.run(tmp_path, 0, sent.append)
    assert all(x in sent[0] for x in ("implied value", "hardcoded", "number formats"))
    assert len(sent) == 1
