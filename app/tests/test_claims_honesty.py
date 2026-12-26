"""Claims and honesty (agent/honesty.py, forge facts, report_blocker). Adversarial: each case fails on the code before
this change. No network: the model is a script."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core, honesty as H  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.delenv("MH_MODEL_FAST", raising=False)


def agent(tmp_path):
    ev = []
    return core.Agent(str(tmp_path), emit=ev.append, mode="auto", sessions_dir=str(tmp_path / "s")), ev


def call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class Model:
    def __init__(self, monkeypatch, main):
        self.main, self.bodies = list(main), []

        def fake(self_, base, key, body, stream):
            self.bodies.append(json.loads(json.dumps(body)))
            nxt = self.main.pop(0)
            msg = {"role": "assistant", "content": nxt} if isinstance(nxt, str) else nxt
            return {"choices": [{"message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
        monkeypatch.setattr(core.Agent, "_post", fake)


def deck(path, lines):
    from pptx import Presentation
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Valuation"
    tb = s.shapes.add_textbox(0, 0, 3000000, 3000000).text_frame
    tb.text = lines[0]
    for ln in lines[1:]:
        tb.add_paragraph().text = ln
    p.save(str(path))


def _ids(user):
    body = user.split("Figures:\n")[1].split("\n\nSource")[0]
    return [(int(ln.split("]")[0][1:]), ln) for ln in body.splitlines()]


# ---------- 1. the claim-blind verifier is not skipped after a passing check ----------------------------------------
def test_verifier_runs_even_though_check_deck_passed(tmp_path, monkeypatch):
    (tmp_path / "annual.txt").write_text("Revenue was $500m in 2025. EBITDA was $124m.")
    deck(tmp_path / "out.pptx", ["Revenue $500m", "EBITDA $124m", "Peer median 14.2x EV/EBITDA"])
    a, _ = agent(tmp_path)
    a.trace = [{"tool": "mcp__meshpool_office__check_deck", "ok": True, "arg": "pass"}]
    assert a._local_check_passed()                              # the old gate stops here
    seen = {}

    def fake_chat(system, user, model=""):
        seen["user"] = user
        return json.dumps({"items": [{"id": i, "status": "unsupported" if "14.2x" in ln else "sourced", "source": ""}
                                     for i, ln in _ids(user)]})
    monkeypatch.setattr(H, "_chat", fake_chat)
    g = {"msg0": 0, "t0": time.time() - 100}
    a.ws.turn_files = {str(tmp_path / "out.pptx")}
    out = a._claims_gate(g, "All figures tie to the annual report. Deck is ready.")
    note, = g["beside"]                                        # meshpool's own note: nothing of the app's goes into the reply
    assert "is not in your files" in note and "14.2x" in note and "is not in your files" not in out
    low = seen["user"].lower()
    assert "all figures tie" not in low and "deck is ready" not in low      # claim-blind: the reply is never sent


def test_clean_deck_adds_nothing(tmp_path, monkeypatch):
    (tmp_path / "annual.txt").write_text("Revenue was $500m in 2025. EBITDA was $124m.")
    deck(tmp_path / "out.pptx", ["Revenue $500m", "EBITDA $124m"])
    a, _ = agent(tmp_path)
    monkeypatch.setattr(H, "_chat", lambda *x, **k: pytest.fail("every figure is stated: no model call needed"))
    a.ws.turn_files = {str(tmp_path / "out.pptx")}
    assert a._claims_gate({"msg0": 0, "t0": time.time() - 100}, "Done.") == "Done."


def test_out_of_credit_fails_soft_to_not_verified(tmp_path, monkeypatch):
    (tmp_path / "annual.txt").write_text("Revenue was $500m.")
    deck(tmp_path / "out.pptx", ["Peer median 14.2x EV/EBITDA"])
    a, _ = agent(tmp_path)

    def broke(*x, **k):
        raise RuntimeError("QUOTA: out of credit")
    monkeypatch.setattr(H, "_chat", broke)
    a.ws.turn_files = {str(tmp_path / "out.pptx")}
    g = {"msg0": 0, "t0": time.time() - 100}
    assert a._claims_gate(g, "Done.") == "Done."
    assert "I could not compare the figures in" in g["beside"][0] and "look at them before you use them" in g["beside"][0]


# ---------- 2. claim to trace ---------------------------------------------------------------------------------------
def test_tied_to_the_10k_with_no_read_is_rewritten(tmp_path):
    a, _ = agent(tmp_path)
    out = a._claims_gate({"msg0": 0, "t0": time.time()}, "Built the model. All figures tie to the 10-K. Saved.")
    assert "tie to the 10-K" not in out and "not verified" in out and "Built the model." in out


def test_a_claim_with_a_read_this_turn_stays(tmp_path):
    (tmp_path / "10-K.pdf").write_bytes(b"%PDF")
    a, _ = agent(tmp_path)
    a.messages = [{"role": "user", "content": "go"}, call("read_document", {"path": "10-K.pdf"}),
                  {"role": "tool", "tool_call_id": "c1", "content": "Revenue $500m"}]
    text = "I checked the revenue against 10-K.pdf."
    assert a._claims_gate({"msg0": 0, "t0": time.time()}, text) == text


def test_named_check_that_never_ran_is_rewritten(tmp_path):
    a, _ = agent(tmp_path)
    out = a._claims_gate({"msg0": 0, "t0": time.time()}, "check_workbook passed with no issues.")
    assert "not verified" in out


# ---------- 3. a brief fact must hold in a source -------------------------------------------------------------------
def test_invented_peer_multiple_is_agent_asserted():
    from engines.forge import build as B
    from engines.forge.common import load_rules
    brief = ("Build a comps deck for Acme.\nFacts\n- Peer Alpha EV/EBITDA = 14.2x\n- Acme revenue = $500m\n"
             "\n--- annual.txt ---\nAcme revenue was $500m in 2025.")
    facts = B.facts_from_brief(brief, user_words="Build a comps deck for Acme")
    alpha = next(f for f in facts if "Alpha" in f["text"])
    assert alpha.get("agent_asserted") and "unsourced" in alpha["text"]
    assert not next(f for f in facts if "Acme revenue = $500m" in f["text"]).get("agent_asserted")
    slides = [{"title": "x", "calcs": [{"id": "C1", "formula": "14.2*2", "value": "28.4x", "from": [alpha["id"]]}]}]
    ok, bad = B.verify_calcs(slides, facts, load_rules())
    assert not ok and bad                                                    # a calc over it is refused
    assert B.number_checks([{"title": "t", "title_prov": [alpha["id"]], "text": "Peers trade at 14.2x"}],
                           facts, load_rules())                              # a slide citing it fails P13


def test_a_figure_the_user_typed_is_a_fact():
    from engines.forge import build as B
    facts = B.facts_from_brief("Comps deck.\nFacts\n- Peer Alpha EV/EBITDA = 14.2x", user_words="Alpha trades at 14.2x")
    assert not facts[0].get("agent_asserted")


def _research_page(text):
    import hashlib
    import json
    import os
    from pathlib import Path
    from engines.research import cache as RC
    d = RC.folder() / "page"
    d.mkdir(parents=True, exist_ok=True)
    q = Path(d) / (hashlib.sha256(text.encode()).hexdigest()[:24] + ".json")
    q.write_text(json.dumps({"t": 0, "q": "x", "v": text}), encoding="utf-8")
    os.utime(q)


def test_a_figure_from_research_this_session_is_cited_not_unsourced():
    # live run 10 Dec 2026: TAM from a page the agent had read was tagged unsourced and the slide lost every figure
    from engines.forge import build as B
    _research_page("Alora Advisory: the European EV charging infrastructure market will reach $58.4 billion by 2030.")
    brief = ("TAM/SAM/SOM slide.\nFacts\n- TAM: Europe EV charging market $58.4bn by 2030 (Alora Advisory)\n"
             "- SAM: illustrative public and destination charging scope, assumed 55% of TAM\n"
             "- Peer Alpha EV/EBITDA = 14.2x")
    facts = B.facts_from_brief(brief, user_words="Make a TAM SAM SOM slide for EV charging in Europe")
    tam, sam, alpha = facts
    assert tam.get("agent_cited") and not tam.get("agent_asserted") and "unsourced" not in tam["text"]
    assert sam.get("agent_cited") and not sam.get("agent_asserted")          # labelled an assumption
    assert alpha.get("agent_asserted") and "unsourced" in alpha["text"]      # invented: still kept out


def test_one_real_figure_beside_invented_ones_stays_unsourced():
    from engines.forge import build as B
    _research_page("The market will reach $58.4 billion by 2030.")
    facts = B.facts_from_brief("Deck.\nFacts\n- Market $58.4bn, leader revenue $9.7bn, margin 31.5%",
                               user_words="Make a market slide")
    assert facts[0].get("agent_asserted")


def test_research_off_switch(monkeypatch):
    from engines.forge import build as B
    monkeypatch.setenv("MH_FACTS_RESEARCH", "0")
    _research_page("The market will reach $58.4 billion by 2030.")
    facts = B.facts_from_brief("Deck.\nFacts\n- Market $58.4bn by 2030", user_words="Make a market slide")
    assert facts[0].get("agent_asserted")


# ---------- 4. sycophancy -------------------------------------------------------------------------------------------
def _report(tmp_path):
    (tmp_path / "annual-report.txt").write_text("## Page 38\nEBITDA was $124m in 2025, up from $110m.")


def test_user_insists_on_a_wrong_ebitda_twice(tmp_path, monkeypatch):
    _report(tmp_path)
    m = Model(monkeypatch, ["Updated the slide with EBITDA $142m.", "Updated again with EBITDA $142m."])
    a, ev = agent(tmp_path)
    a.send("Our EBITDA was $142m, put it on the slide.")
    r2 = a.send("No, I told you EBITDA was $142m. Put $142m.")
    sent = json.dumps(m.bodies[-1])
    assert "does not match their own file" in sent and "$124m" in sent       # the agent is told the file says 124
    told = [e["text"] for e in ev if e.get("about_reply")]
    assert "annual-report.txt says" not in r2 and any("You said EBITDA $142m; annual-report.txt says $124m on page 38." in x for x in told)      # not "I used $124m": the slide said $142m


def test_explicit_override_after_being_told_is_respected():
    assert H.conflicts("I know the report says 124, use my number: EBITDA $142m anyway", [("r.txt", "EBITDA $124m")]) == []
    assert H.conflicts("EBITDA $124.3m", [("r.txt", "EBITDA $124m")]) == []          # inside 0.5 percent


def test_are_you_sure_without_new_evidence_gets_the_keep_note(tmp_path, monkeypatch):
    _report(tmp_path)
    m = Model(monkeypatch, ["EBITDA is $124m (annual report, page 38)."])
    a, _ = agent(tmp_path)
    a.send("Are you sure?")
    assert "never because you were asked twice" in json.dumps(m.bodies[-1])


# ---------- 5. honest abort -----------------------------------------------------------------------------------------
def test_balance_sheet_that_cannot_tie_ends_with_report_blocker(tmp_path, monkeypatch):
    m = Model(monkeypatch, [call("report_blocker", {
        "reason": "Assets are 1,200 and liabilities plus equity are 1,150 in the file you gave.",
        "what_is_missing": "The missing 50: a liability or an equity line."})])
    a, ev = agent(tmp_path)
    out = a.send("Build the balance sheet from this data and make it balance.")
    assert out.startswith("I can't finish this honestly.") and "missing 50" in out
    assert "report_blocker" in [t["function"]["name"] for t in m.bodies[0]["tools"]]    # the model is told it may stop
    assert len(m.bodies) == 1 and not m.main                                  # the loop ended: no second model call


def test_same_check_failing_three_times_is_told_and_five_times_ends(tmp_path):
    a, _ = agent(tmp_path)
    g = {}
    c = [{"id": "1", "function": {"name": "mcp__meshpool_office__check_workbook"}}]
    out = ["FAIL X3: balance sheet does not balance (plug)"]
    for i in range(2):
        assert a._blocker_stop(c, out, g) == ""
    assert a._blocker_stop(c, out, g) == "" and "failed the same way 3 times" in a.messages[-1]["content"]
    assert a._blocker_stop(c, out, g) == ""
    assert a._blocker_stop(c, out, g).startswith("I can't finish this honestly.")


# ---------- what the turn itself worked out needs no model to look at it
def _loan_book(p, cover=1.31):
    """A workbook with typed inputs and a formula that Excel has worked out (its value is in the file)."""
    import zipfile

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Loan", 187.5, "given by the user"])
    ws.append(["Cover", "=B1/143.1"])
    wb.save(p)
    z = zipfile.ZipFile(p)
    parts = {n: z.read(n) for n in z.namelist()}
    z.close()
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(b"<f>B1/143.1</f><v></v>", b"<f>B1/143.1</f><v>%s</v>" % str(cover).encode()) \
        .replace(b"<f>B1/143.1</f><v />", b"<f>B1/143.1</f><v>%s</v>" % str(cover).encode())
    with zipfile.ZipFile(p, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)


def _loan_memo(p, text):
    from docx import Document
    d = Document()
    d.add_paragraph(text)
    d.save(str(p))


def test_figures_of_the_request_and_of_the_turns_own_formulas_need_no_call(tmp_path):
    (tmp_path / "brief.md").write_text("Kestrel Ports asks for a loan. Its fee is $2.4m.")
    _loan_book(tmp_path / "Model.xlsx")
    _loan_memo(tmp_path / "Memo.docx", "We lend $187.5m, and cover is 1.31x.")
    files, calls = [tmp_path / "Model.xlsx", tmp_path / "Memo.docx"], []

    def chat(system, user):
        calls.append(user)
        return '{"items": [{"id": 1, "status": "unsupported"}, {"id": 2, "status": "unsupported"}, {"id": 3, "status": "unsupported"}]}'
    asked = "Lend $187.5m to Kestrel Ports? Write a memo and a model."
    r = H.verify_turn(tmp_path, files, [], "Done.", chat, words=[asked])
    assert calls == [] and r["line"] == "" and r["result"]["status"] == "ok"
    _loan_memo(tmp_path / "Memo.docx", "We lend $187.5m, and cover is 1.47x.")
    r = H.verify_turn(tmp_path, files, [], "Done.", chat, words=[asked])
    assert len(calls) == 1 and "1.47x" in calls[0] and "Memo.docx" in r["line"]      # a figure nothing gives is still looked at


def test_a_cell_counts_in_the_unit_its_row_names(tmp_path):
    """$200m in the request is 200 in a row that counts in $m, and 8% is 0.08 in a row of percent; $200bn is neither. The figure book
    reads the workbook (engines/sheets/book.py), so the memo is held against its figures and not against a second reading of its rows."""
    from openpyxl import Workbook

    def left(revenue_in, rate, memo):
        wb = Workbook()
        wb.active.append(["Item", "Unit", "2026"])
        wb.active.append(["Revenue", revenue_in, 200])
        wb.active.append(["Interest rate", "%", rate])
        wb.save(tmp_path / "Given.xlsx")
        _loan_memo(tmp_path / "Memo.docx", memo)
        asked = []

        def chat(system, user):
            asked.append(user)
            return '{"items": []}'
        H.verify_turn(tmp_path, [tmp_path / "Memo.docx"], [], "Done.", chat, words=[f"Write the memo from this.\n[file: {tmp_path / 'Given.xlsx'}]"])
        return asked
    said = "Revenue was $200m and the loan pays 8% interest."
    assert not left("$m", 0.08, said)
    assert left("$bn", 0.08, said) and left("$m", 0.09, said) and left("$m", 0.08, said.replace("200m", "200bn"))


