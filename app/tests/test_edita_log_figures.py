"""EDITA_RUN_PLAN phases 4 and 5: replies checked against the workbook's cells, and a run log that answers basic
questions (one step count, cost per step, full patch bodies, stop reasons, totals that add up, a readable log on
request). No network and no model: the model is a script."""
import json
import sys
import time
import types
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core, keyfigures as KF  # noqa: E402
from meshpool_harness.core import runtrace as RT  # noqa: E402
from meshpool_harness.office_runtime import find_soffice  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_CLAIMS", "0")              # the claim-blind verifier asks a model: not under test here
    monkeypatch.setenv("MH_FIGURE_RECALC", "0")       # cached values; the LibreOffice path has its own test
    monkeypatch.delenv("MH_MODEL_FAST", raising=False)


def agent(tmp_path):
    ev = []
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    return core.Agent(str(root), emit=ev.append, mode="auto", sessions_dir=str(tmp_path / "s")), ev


def call(name, args, cid="c1", text=""):
    return {"role": "assistant", "content": text, "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class Model:
    """The model as a script: each call takes the next reply; bodies keeps every request."""

    def __init__(self, monkeypatch, main):
        self.main, self.bodies = list(main), []

        def fake(self_, base, key, body, stream):
            self.bodies.append(json.loads(json.dumps(body)))
            nxt = self.main.pop(0)
            msg = {"role": "assistant", "content": nxt} if isinstance(nxt, str) else nxt
            return {"choices": [{"message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 50,
                              "prompt_tokens_details": {"cached_tokens": 600}}}, False
        monkeypatch.setattr(core.Agent, "_post", fake)


def workbook(path, wacc=0.294075, ke=0.324, vps=5.3927, scenario_wacc=0.2, named=False):
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    ws = wb.active
    ws.title = "Assumptions"
    rows = [("Cost of equity", ke), ("WACC", wacc), ("Terminal growth rate", 0.09),
            ("Scenario: base-case WACC", scenario_wacc), ("Sensitivity: WACC step", 0.02)]
    for i, (lab, v) in enumerate(rows, 1):
        ws.cell(row=i, column=1, value=lab)
        ws.cell(row=i, column=2, value=v)
    d = wb.create_sheet("DCF")
    d["A1"], d["B1"], d["C1"], d["D1"] = "Revenue growth %", 0.22, 0.18, 0.14
    d["A2"], d["B2"] = "Enterprise value", 11799.93
    d["A3"], d["B3"] = "DCF value per share (EGP)", vps
    d["A4"], d["B4"] = "Market price per share (EGP)", 21.3
    d["A5"], d["B5"] = "Implied EV / EBITDA on 2026E", 2.4339
    if named:
        for nm, ref in (("dcf_wacc", "'Assumptions'!$B$2"), ("dcf_ke", "'Assumptions'!$B$1"),
                        ("dcf_per_share", "'DCF'!$B$3")):
            dn = DefinedName(nm, attr_text=ref)
            try:
                wb.defined_names[nm] = dn
            except TypeError:
                wb.defined_names.append(dn)
    wb.save(str(path))
    return path


# ---------------------------------------------------------------- phase 4: the values file and the reply check
def test_values_file_has_named_outputs_and_labelled_cells(tmp_path):
    wb = workbook(tmp_path / "m.xlsx", named=True)
    doc = KF.export(wb, tmp_path / "values")
    keys = {(f["key"], f["source"].split(":")[0]) for f in doc["figures"]}
    assert ("wacc", "name") in keys and ("cost_of_equity", "name") in keys and ("value_per_share", "name") in keys
    assert ("revenue_growth", "label") in keys and ("ev_ebitda", "label") in keys
    labels = {f["label"] for f in doc["figures"]}
    assert "Market price per share (EGP)" not in labels          # a market price is not the model's value per share
    assert "Sensitivity: WACC step" not in labels                 # a grid step is not a WACC
    scen = next(f for f in doc["figures"] if f["label"] == "Scenario: base-case WACC")
    assert scen["rank"] == 1                                       # a scenario cell is never "the" WACC
    saved = json.loads(Path(KF.values_path(tmp_path / "values", wb)).read_text())
    assert saved["sha256"] == doc["sha256"] and saved["recalculated"] is False and "cached" in saved["note"] or \
        saved["note"] == "recalculation off"
    assert KF.export(wb, tmp_path / "values")["made"] == doc["made"]   # the same bytes are not exported twice


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not available to meshpool")
def test_export_recalculates_a_formula_workbook(tmp_path, monkeypatch):
    """openpyxl writes formulas without results: the values file has the computed numbers, from LibreOffice."""
    monkeypatch.setenv("MH_FIGURE_RECALC", "1")
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Assumptions"
    ws["A1"], ws["B1"] = "Cost of equity", "=0.22+0.8*(0.055+0.075)"
    ws["A2"], ws["B2"] = "WACC", "=B1*(1-0.2)+0.225*(1-0.225)*0.2"
    p = tmp_path / "f.xlsx"
    wb.save(str(p))
    doc = KF.export(p, tmp_path / "values")
    got = {f["key"]: f["cells"][0][1] for f in doc["figures"]}
    assert doc["recalculated"] is True, doc["note"]
    assert abs(got["cost_of_equity"] - 0.324) < 1e-9 and abs(got["wacc"] - 0.294075) < 1e-9


def _figs(tmp_path, **kw):
    return KF.export(workbook(tmp_path / "m.xlsx", **kw), tmp_path / "values")["figures"]


def test_wacc_and_cost_of_equity_are_different_cells(tmp_path):
    figs = _figs(tmp_path)
    bad, n = KF.check(KF.claims("The WACC is 32.4%, which is why the value is low."), figs)
    assert n == 1 and len(bad) == 1
    note = KF.sendback(bad, [], [{"name": "m.xlsx", "recalculated": True}])
    assert "'Assumptions'!B2" in note and "29.4%" in note                 # the WACC cell and its value
    assert "'Assumptions'!B1 (Cost of equity)" in note                    # 32.4% is the cost of equity's cell
    ok, n = KF.check(KF.claims("The model discounts Edita at a 32.4% cost of equity and a 29.4% WACC."), figs)
    assert n == 2 and ok == []


def test_rounding_and_scales_match(tmp_path):
    figs = _figs(tmp_path)
    for text in ("I used a WACC of about 29%.", "Value per share: EGP 5.39.", "The enterprise value is EGP 11.8bn.",
                 "Revenue growth is 18% in 2027.", "The company is valued at about 2.4 times EBITDA."):
        bad, n = KF.check(KF.claims(text), figs)
        assert n == 1 and bad == [], text
    bad, _ = KF.check(KF.claims("The model values the shares at about **EGP 5.55**."), figs)
    assert len(bad) == 1 and bad[0]["base"][0]["cells"][0][0] == "B3"


def test_a_scenario_value_is_not_the_base_case(tmp_path):
    """Edita: "the base case is a 20% WACC" while the WACC cell held 29.4% (20% was a scenario input)."""
    figs = _figs(tmp_path)
    bad, _ = KF.check(KF.claims("The base case uses a 20% WACC."), figs)
    assert len(bad) == 1 and bad[0]["other"]["label"] == "Scenario: base-case WACC"
    # a row called "Scenario: base-case WACC" holds 20%, so code can't say which of the two the sentence means: the reader of the answer asks about it
    docs = [{"workbook": str(tmp_path / "m.xlsx")}]
    assert KF.proven(bad, docs, "The base case uses a 20% WACC.") == []
    said = "The model discounts at a WACC of 32.4%."
    (_, line), = KF.proven(KF.check(KF.claims(said), figs)[0], docs, said)
    assert "Assumptions B2 (WACC): 29.4%, not 32.4%." in line


def test_conditional_and_comparative_sentences_are_not_claims():
    for text in ("At a 24% cost of capital the shares are worth EGP 11.9.",
                 "If the WACC were 20%, the value per share would be EGP 19.4.",
                 "The sensitivity table gives EGP 22.82 at a 14% discount rate.",
                 "The market's implied cost of capital is far lower than 28.9%.",
                 "Should I use a 20% WACC?"):
        assert KF.claims(text) == [], text


def test_drift_of_a_named_figure_is_flagged_while_the_workbook_is_unchanged(tmp_path):
    figs = _figs(tmp_path)
    led = KF.remember(KF.claims("Revenue growth is 22% next year."), {"said": {}}, "sha1", 3)
    dr = KF.drift(KF.claims("Revenue growth is 18%."), led, "sha1", figs)
    assert dr and dr[0]["before"] == "22%" and dr[0]["now"] == "18%"
    assert KF.drift(KF.claims("Revenue growth is 18%."), led, "sha2", figs) == []   # the workbook changed: no flag
    assert KF.drift(KF.claims("Revenue growth is 22.0%."), led, "sha1", figs) == []


def _final_turn(tmp_path, monkeypatch, replies, sendbacks="8"):
    monkeypatch.setenv("MH_SENDBACKS", sendbacks)
    a, ev = agent(tmp_path)
    workbook(a.root / "Edita_PE_DCF.xlsx")                     # made in this turn: its mtime is the turn's
    m = Model(monkeypatch, replies)
    m.events = ev
    out = a.send("Summarise the model")
    return a, m, out


def test_a_wrong_figure_gets_one_targeted_sendback_then_a_note_beside_the_reply(tmp_path, monkeypatch):
    a, m, out = _final_turn(tmp_path, monkeypatch, [
        "The WACC is 32.4% and the value per share is EGP 5.39.",
        "The WACC is 32.4%, built from a 22% risk-free rate."])
    sent = [x for x in m.bodies[1]["messages"] if x["role"] == "user"][-1]["content"]
    assert sent.startswith("[meshpool] Figures in your reply do not match the workbook")
    assert "'Assumptions'!B2" in sent and "Cost of equity" in sent
    assert out == "The WACC is 32.4%, built from a 22% risk-free rate."         # the app writes nothing into a reply: what it wrote went along when it was copied
    note, = [e["text"] for e in m.events if e.get("about_reply")]
    assert note.startswith("Please check: ") and "29.4%, not 32.4%" in note and "Correction" not in note
    rows = RT.rows(a.dir)
    checks = [r for r in rows if r.get("ev") == "check" and r.get("kind") == "figures"]
    steps = {r["step_id"]: r for r in rows if r.get("ev") == "llm"}
    assert [c["text"].split(":")[0] for c in checks] == ["sent back", "told beside the reply"]
    assert all(c["step_id"] in steps for c in checks)          # each result is on the step that wrote the reply
    assert steps[checks[0]["step_id"]]["output_ref"]
    second = [r for r in rows if r.get("ev") == "llm"][1]
    assert second["trigger"].endswith("figures_check")         # the step's trigger names the send-back
    assert list((a.dir / "values").glob("*.json"))             # the values file of the turn's workbook


def test_the_shared_cap_used_means_a_note_not_a_sendback(tmp_path, monkeypatch):
    a, m, out = _final_turn(tmp_path, monkeypatch, ["The WACC is 32.4%."], sendbacks="1")
    assert len(m.bodies) == 1 and out == "The WACC is 32.4%." and any("29.4%, not 32.4%" in e.get("text", "") for e in m.events if e.get("about_reply"))


def _valuation(path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "DCF"
    for r in [["Halden Optics, USD million unless stated"], ["Equity value", 993.4], ["Shares, million", 42], ["Per share, USD", 23.65]]:
        ws.append(r)
    ws = wb.create_sheet("Side case")
    for r in [["2026 revenue", "Low", "Middle", "High"], ["Value per share, USD", 22.91, 23.71, 24.52]]:
        ws.append(r)
    wb.save(path)


@pytest.mark.parametrize("reply", ["Value per share: USD 23.65, the equity value divided by 42 million shares.", "The model gives a value per share of USD 23.65.",
                                   "The equity value is USD 993.4 million, and the value per share is USD 23.65."])
def test_the_low_end_of_another_case_corrects_nothing(tmp_path, monkeypatch, reply):
    """An equity analyst read three times under a text for compliance that her value per share was another one: it was the low end of a side case.
    She said so, and the next answer had three such lines again, one with the equity value for the value per share."""
    a, ev = agent(tmp_path)
    _valuation(a.root / "Halden.xlsx")
    m = Model(monkeypatch, [reply])
    assert a.send("Give me the text for compliance") == reply
    assert len(m.bodies) == 1 and not [e for e in ev if e.get("about_reply")]


def test_a_reply_that_matches_the_cells_is_left_alone(tmp_path, monkeypatch):
    a, m, out = _final_turn(tmp_path, monkeypatch, ["The WACC is 29.4% and the cost of equity 32.4%."])
    assert out == "The WACC is 29.4% and the cost of equity 32.4%." and len(m.bodies) == 1
    ok = [r for r in RT.rows(a.dir) if r.get("ev") == "check" and r.get("kind") == "figures"]
    assert ok and ok[0]["ok"] is True


# ---------------------------------------------------------------- phase 5: the log
def test_steps_have_one_count_tokens_cost_full_bodies_and_turn_totals_add_up(tmp_path, monkeypatch):
    a, ev = agent(tmp_path)
    (a.root / "notes.txt").write_text("hello")
    patch_body = "line one\n" * 3000                               # a long body: the trace keeps all of it in blobs/
    m = Model(monkeypatch, [call("write_file", {"path": "big.txt", "content": patch_body}, text="Writing it."),
                            call("read_file", {"path": "notes.txt"}, cid="c2"), "Done: big.txt is written."])
    a.send("Write big.txt")
    rows = RT.rows(a.dir)
    steps = [r for r in rows if r.get("ev") in RT.STEP_ROWS]
    assert [r["step_id"] for r in steps] == list(range(1, len(steps) + 1))
    assert [r["kind"] for r in steps][:5] == ["model", "tool", "model", "tool", "model"]
    first = steps[0]
    assert first["trigger"] == "user" and steps[2]["trigger"] == "agent"
    assert first["input_tokens"] == 1000 and first["cached_tokens"] == 600 and first["output_tokens"] == 50
    assert first["model_calls"] == 1 and "cost_usd" in first and first["duration_ms"] >= 0
    tool = steps[1]
    assert tool["tool"] == "write_file" and tool["parent_step"] == 1 and tool["status"] == "ok"
    assert patch_body in (a.dir / tool["input_ref"]).read_text()     # the whole body, not a file name
    assert (a.dir / first["output_ref"]).read_text().startswith("Writing it.")
    turn = next(r for r in rows if r.get("ev") == "turn")
    assert turn["stop_reason"] == "completed" and turn["initiated_by"] == "user"
    for k in ("input_tokens", "cached_tokens", "output_tokens", "model_calls"):
        assert turn["totals"][k] == sum(r[k] for r in steps), k
    assert turn["totals"]["cost_usd"] == pytest.approx(sum(r["cost_usd"] for r in steps))
    assert turn["totals"]["steps"] == len(steps) and turn["step_ids"] == [1, len(steps)]
    # each assistant message carries the step that wrote it, and the turn lists the steps that followed it
    msgs = [e for e in ev if e.get("type") == "assistant" and e.get("text")]
    assert msgs[0]["step_id"] == 1
    assert turn["messages"] == [{"step_id": 1, "follow": [2, 3, 4]}, {"step_id": 5, "follow": []}]
    # the ledger and the trace agree: every call of the turn's task is in a step
    led = sum(1 for r in a._task.records())
    assert turn["totals"]["model_calls"] == led


def test_check_results_name_their_cells_and_sit_on_their_step(tmp_path):
    out = ("3 things to put right. 1 not looked at.\nPut right, in this order:\n- 1 integrity checks are FALSE "
           "in 'Checks'!F3.\n- The value per share on 'DCF'!B49 is $15.70; recomputed it is $9.04.\n"
           "- Hardcoded number in cell B23 and in B45")
    s = RT.check_summary(out)
    assert s["failed"] == 3
    assert s["line"].startswith("3 to put right: ") and "'DCF'!B49" in s["line"] and "B23" in s["line"]
    assert RT.check_summary("8 checks on the workbook passed, 4 checks on the workbook did not pass")["line"] == \
        "8 passed, 4 failed"

    class _A:
        def __init__(self, d, root):
            self.dir, self.root, self.persist, self.mode = d, root, True, "auto"

        def current_model(self):
            return "m"
    a = _A(tmp_path / "sess", tmp_path)
    RT.run_start(a, "check it")
    RT.tool(a, "mcp__meshpool-office__check_workbook", {"path": "m.xlsx"}, out, time.time())
    rows = RT.rows(a.dir)
    tool_row = next(r for r in rows if r["ev"] == "tool")
    verdict = next(r for r in rows if r["ev"] == "verdict")
    assert verdict["step_id"] == tool_row["step_id"] and verdict["summary"] == tool_row["result_summary"]


def test_triggers_name_who_started_each_model_step():
    st = {"review_n": 0, "review_seen": 0}
    final = {"role": "assistant", "content": "Here it is."}
    assert RT.trigger([{"role": "user", "content": "Build it"}], st)[0] == "user"
    assert RT.trigger([final, {"role": "tool", "content": "ok"}], st)[0] == "agent"
    assert RT.trigger([final, {"role": "user", "content": "[meshpool] Your reply ends by offering more work instead"
                                                          " of doing it"}], st)[0] == "offer_nudge"
    st["review_n"] = 3
    name, _ = RT.trigger([final, {"role": "user", "content": "[meshpool] Fix the hardcodes."}], st)
    assert name == "review_round_3"
    assert RT.trigger([{"role": "tool", "content": "x"}, {"role": "user", "content": "[meshpool] 15 steps left"}],
                      st)[0] == "agent"


def _fake(tmp_path, **kw):
    a = types.SimpleNamespace(dir=tmp_path / "sess", root=tmp_path, persist=True, mode="auto", **kw)
    a.current_model = lambda: "m"
    return a


def test_stop_reasons(tmp_path):
    a = _fake(tmp_path)
    RT.run_start(a, "How is it realistic that it's so undervalued?")
    a._last_g, a._pace_wrapped = {"t0": time.time()}, True
    why, detail = RT.stop_reason(a)
    assert why == "timeout" and "quick-request budget" in detail          # the Edita turn 6 cause, now on record
    a._pace_wrapped = False
    assert RT.stop_reason(a)[0] == "completed"
    RT.observe(a, {"type": "status", "text": "Finish checks sent this reply back enough times: delivering what exists."})
    assert RT.stop_reason(a)[0] == "sendback_cap"
    RT.observe(a, {"type": "error", "text": "Stopped after 40 steps in one turn."})
    assert RT.stop_reason(a)[0] == "turn_limit"
    a.budget_stopped = True
    assert RT.stop_reason(a)[0] == "budget"
    RT.observe(a, {"type": "interrupted", "text": "Stopped."})
    assert RT.stop_reason(a)[0] == "interrupted"
    assert RT.stop_reason(a, RuntimeError("boom"))[0] == "error"
    RT.run_end(a, "x")
    turn = next(r for r in RT.rows(a.dir) if r["ev"] == "turn")
    assert turn["stop_reason"] == "interrupted"


def test_log_command_saves_a_readable_log_that_includes_its_own_turn(tmp_path, monkeypatch):
    a, ev = agent(tmp_path)
    m = Model(monkeypatch, [call("read_file", {"path": "x.txt"}), "Hello. The file is missing."])
    a.send("Hello")
    reply = a.send("/log")                                       # no model call: the script would run out
    assert not m.main and len(m.bodies) == 2
    p = a.root / f"Chat log {a.id}.md"
    text = p.read_text()
    assert "## Turn 1: started by user · completed" in text and "## Turn 2: started by user · completed" in text
    assert "**Step 2**" in text and "tool read_file" in text
    assert f"[input]({(a.dir / 'blobs').resolve().as_uri()}/2_input.txt)" in text    # the copy links to the bodies
    assert "[input](blobs/2_input.txt)" in (a.dir / RT.LOG_NAME).read_text()      # the chat's own log: relative
    assert "| All | | | | 3 |" in text                         # 2 model steps + 1 tool step, one count everywhere
    assert "Chat log" in reply and (a.dir / RT.LOG_NAME).exists()


def test_asking_for_the_logs_in_words_hands_over_the_ready_log(tmp_path, monkeypatch):
    """Edita message 7: "I want to mark down with all of the logs for this entire chat please" took 15 shell steps of
    reverse-engineering transcript.jsonl."""
    a, ev = agent(tmp_path)
    m = Model(monkeypatch, ["Hi.", "Here is the log."])
    a.send("Hello")
    a.send("I want to mark down with all of the logs for this entire chat please")
    last_user = [x for x in m.bodies[1]["messages"] if x["role"] == "user"][-1]["content"]
    assert "full readable log of this chat" in last_user and str(a.dir / RT.LOG_NAME) in last_user
    assert "Do not rebuild a log from transcript.jsonl" in last_user
    assert not RT.asks_for_log("Check the log file of the server") and RT.asks_for_log("give me the full log of this chat")


def test_bundle_has_the_readable_log_and_the_blobs(tmp_path, monkeypatch):
    a, ev = agent(tmp_path)
    Model(monkeypatch, [call("read_file", {"path": "x.txt"}), "ok"])
    a.send("Hello")
    out = RT.bundle(a.dir, tmp_path / "r.zip")
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        man = json.loads(z.read("manifest.json"))
    assert RT.LOG_NAME in names and any(n.startswith("blobs/") for n in names)
    assert man["steps"]["all"] == 3 and man["totals"]["model_calls"] == 2


def test_a_quick_question_ends_on_its_offer_instead_of_being_pushed_into_the_work(tmp_path, monkeypatch):
    """Edita turn 6 (0.0.31): the question was read as quick (pace.py), the offer nudge pushed the model to start the
    second valuation case it had just offered, the quick wrap then said "Time is up" and refused the calls, and the
    reply blamed a timer 13 seconds in. A quick question's offer now ends the turn."""
    monkeypatch.setenv("MH_FINISH_CHECK", "1")
    a, ev = agent(tmp_path)
    (a.root / "a.txt").write_text("x")
    offer = ("The 75% gap comes from the discount rate. Want me to add a second valuation case using a real "
             "discount rate alongside the nominal one?")
    m = Model(monkeypatch, [call("read_file", {"path": "a.txt"}), call("read_file", {"path": "a.txt"}, cid="c2"), offer])
    a.pace_deadline = time.time() + 25                            # the app sets this for a quick message
    out = a.send("How is it realistic that it's so significantly undervalued or overvalued in the market?")
    assert out.strip().endswith("alongside the nominal one?") and len(m.bodies) == 3
    assert not any("Time is up" in json.dumps(b) for b in m.bodies)
    turn = next(r for r in RT.rows(a.dir) if r.get("ev") == "turn")
    assert turn["stop_reason"] == "completed"


def test_the_app_log_action_returns_the_readable_log(tmp_path):
    """The app's /log command (app.js) asks the run_log action for the chat's log as Markdown."""
    from meshpool_harness import chats
    from meshpool_harness.ui import agent_api as A
    proj = tmp_path / "p"
    proj.mkdir()
    s = chats.get(chats.create({"workdir": str(proj), "mode": "auto"})["id"])
    s.agent.dir.mkdir(parents=True, exist_ok=True)
    RT.run_start(s.agent, "Build a model")
    RT.tool(s.agent, "bash", {"command": "ls"}, "a.txt", time.time())
    RT.run_end(s.agent, "done")
    r = A.session_action(s.id, "run_log", {})["log"]
    assert r["name"].endswith(".md") and "## Turn 1: started by user" in r["text"] and "tool bash" in r["text"]
