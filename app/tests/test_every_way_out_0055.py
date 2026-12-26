"""A check that found something or did not finish never ends in silence, whatever way the turn ends (R7's three points, 26 December 2026): the agent
ends before it mends, Stop, an empty second reply, the app closed and the turn continued, and each with every way in which a reading can fail.
One record of what was to be read, what was read and what is open; every way out goes through Gate.close(). Invented companies."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP), str(APP / "tests")]

from test_read_together import ASK, _deck, _memo, _model  # noqa: E402

from engines.review import claims as C  # noqa: E402
from engines.review import together as T  # noqa: E402
from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import models as MD  # noqa: E402

DONE = "Both files are ready. We recommend to lend the $80m to Kestrel Ports, and cover is 1.31x in the base case."
SAID = "Pellworm Dairy owes 11,340 at the end of 2025. The loan runs until 2027, and the rate is fixed."      # her row says 12,800
WAYS = ("mended", "nothing done", "whole answer again", "empty", "stop", "agent gone")
FAILS = ("finds it", "no connection", "too slow", "empty answer", "[]", "facts break", "facts hang", "proof breaks", "no internet", "no other service", "no model")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for k, v in (("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0"), ("MH_LOOK_REVIEWER", "1"), ("MESHPOOL_HOME", str(tmp_path / "home"))):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(OF, "JOB_READ_WAIT_S", 1.5)
    monkeypatch.setattr(OF, "ANSWER_READ_WAIT_S", 1.5)
    monkeypatch.setattr(T, "PART_S", 1.0)

    class D:
        root, footer, problems, fail, calls = tmp_path / "p", [], [], "finds it", 0
    d = D()
    d.root.mkdir()
    d.footer = []
    monkeypatch.setattr(CK, "not_checked", lambda kind, what, why="", subject="": d.footer.append((kind, what, why)))

    class Client:
        def chat(self, **kw):
            d.calls += 1
            if d.fail == "too slow":
                time.sleep(4)
            if d.fail == "no connection":
                raise RuntimeError("HTTP 0")
            said = {"empty answer": "", "[]": "[]"}.get(d.fail, json.dumps({"problems": d.problems}))
            return {"choices": [{"message": {"content": said}}]}
    from engines.sheets import scanned as SN
    monkeypatch.setattr(SN, "_review_client", lambda: None if d.fail == "no model" else Client())
    monkeypatch.setattr(MD, "second_reader", lambda writer="": "m-second")
    monkeypatch.setattr(MD, "kept_here", lambda *a, **k: "this chat runs on a sign-in of its own" if d.fail == "no other service" else "")
    return d


def _soon():
    """Stop ends the closing work within a second (OF.STOP_S is what it may take). A machine with three times the work it has cores for gets two."""
    assert OF.STOP_S <= 0.6
    return 1.0 if os.getloadavg()[0] < 3 * (os.cpu_count() or 1) else 2.0


def _break(d, monkeypatch, fail):
    d.fail = fail
    real = C.for_reader

    def for_reader(job):
        if fail == "facts break":
            raise ValueError("no such cell")
        if fail == "facts hang":
            time.sleep(3)
        part = real(job)

        def holds(problem, job):
            raise KeyError("row")
        return T.replace(part, holds=holds) if part and fail == "proof breaks" else part
    monkeypatch.setattr(C, "for_reader", for_reader)
    if fail == "no internet":
        monkeypatch.setenv("MH_NO_INTERNET", "1")


def _files(d):
    _memo(d.root / "Memo.docx")
    _deck(d.root / "Slides.pptx")
    _model(d.root / "Model.xlsx")
    d.problems = [{"kind": "decision", "file": "Slides.pptx", "quote": "Decline the loan to Kestrel Ports", "against": "We recommend to lend the $80m", "against_file": "Memo.docx", "fix": ""},
                  {"kind": "claim", "file": "the answer", "quote": "cover is 1.31x in the base case", "figure": "1.31x", "right": "1.4x"}]


def _answer(d):
    (d.root / "Loans.csv").write_text("Borrower,Dec 2024,Dec 2025\nPellworm Dairy,14250,12800\nQuillon Freight,9100,11340\n", encoding="utf-8")
    os.utime(d.root / "Loans.csv", (1.7e9, 1.7e9))
    job = T.Job([], "", d.root, None, SAID, "en")
    at = next(t.id for t in C.given(job).tables if t.file == "Loans.csv") + "!C2"
    d.problems = [{"kind": "claim", "file": "the answer", "quote": "Pellworm Dairy owes 11,340 at the end of 2025", "figure": "11,340", "at": at, "right": "12,800"}]


def _run(d, way, files, monkeypatch=None):
    """One turn of an outside agent that ends in this way, and what the person has then: (the text, seconds since Stop)."""
    state, said = {"stop": 0.0, "gone": False, "sent": []}, DONE if files else SAID

    def ask(msg):
        state["sent"].append(msg)
        if way == "stop":
            state["stop"] = time.time()
        if way == "agent gone":
            state["gone"] = True
        if way == "mended" and files:
            _deck(d.root / "Slides.pptx", "Lend the $80m to Kestrel Ports")
        return {"mended": "NO CHANGE" if files else "OLD: Pellworm Dairy owes 11,340 at the end of 2025.\nNEW: Pellworm Dairy owes 12,800 at the end of 2025.",
                "whole answer again": said, "nothing done": "NO CHANGE"}.get(way, "")
    answer, drafts, beside, undone = {}, [], [], []
    note = OF.run(d.root, time.time() - 60 if files else time.time() + 5, ask, d.root / "s", render=False, request=ASK if files else "What does Pellworm Dairy owe?", writer="m-main",
                  stopped=lambda: bool(state["stop"]), gone=lambda: state["gone"], reply=said, answer=answer, drafts=drafts, beside=beside, undone=undone)
    took = time.time() - state["stop"] if state["stop"] else 0
    text = str(answer.get("reply", said))
    return "\n".join(x for x in (text, note, *beside) if x), state["sent"], took, text


def _gate_record(d):
    return json.loads((d.root / "s" / "qa.json").read_text(encoding="utf-8"))["office_gate"]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("fail", FAILS)
@pytest.mark.parametrize("files", [True, False])
def test_no_way_out_is_silent(desk, monkeypatch, files, fail, way):
    (_files if files else _answer)(desk)
    _break(desk, monkeypatch, fail)
    seen, sent, took, text = _run(desk, way, files)
    rec = _gate_record(desk)["reader" if files else "answer"]
    named = [w for k, w, why in desk.footer if k == "job_reader"]
    assert len(sent) <= 1 and took < _soon()
    assert text.startswith((DONE if files else SAID)[:20]) or way == "mended"          # never less than the first answer
    if rec["read"] and fail == "finds it":
        assert sent                                                                     # it was sent back once, and:
        wrong = "Decline the loan" in seen if files else "11,340" in seen and "Please check" in seen
        assert wrong is (way != "mended"), seen                                         # what is still wrong is told, what was mended is not
    else:                                                                               # nobody may think that it was read to the end
        assert named, (rec, desk.footer)
        assert rec["read"] is False or rec.get("parts")
        assert not files or rec["read"] or "No second model has read" in seen
    if way == "mended" and not files and fail == "finds it":
        assert "12,800" in text and "11,340" not in text and "The loan runs until 2027" in text


@pytest.mark.parametrize("way", ["stop", "agent gone", "empty"])
@pytest.mark.parametrize("files", [True, False])
def test_a_turn_that_ends_before_the_reading_says_so(desk, files, way):
    """Stop while the checks still run, an agent that ends before anything was looked at, and a last reply without a word."""
    (_files if files else _answer)(desk)
    said, t = "" if way == "empty" else DONE if files else SAID, time.time()
    note = OF.run(desk.root, t - 60 if files else t + 5, lambda m: "", desk.root / "s", render=False, request=ASK, writer="m-main", reply=said,
                  stopped=lambda: way == "stop", gone=lambda: way == "agent gone")
    if way == "empty":
        assert not files or "Decline the loan" in note                                  # files are read also when the agent says nothing
        return
    assert way != "stop" or time.time() - t < _soon()
    rec = _gate_record(desk)["reader" if files else "answer"]
    assert rec["read"] is False and rec["why"] == ("it was stopped" if way == "stop" else "the agent ended before that") and desk.calls == 0
    assert [w for k, w, why in desk.footer if k == "job_reader" and why == rec["why"]]


def test_a_file_that_was_missing_is_read_when_it_is_there_and_its_faults_are_told(desk, monkeypatch):
    """One message asks for the file. What the reading finds after that is not sent back a second time, and the person hears of it."""
    _files(desk)
    (desk.root / "Slides.pptx").unlink()
    miss = [{"rule": "asked:file", "file": "", "message": "The slides were not made.", "back": True, "sure": True, "id": "f2", "why": ""}]
    monkeypatch.setattr(OF.Gate, "_open", lambda self: [] if (desk.root / "Slides.pptx").exists() else list(miss))
    sent = []

    def ask(msg):
        sent.append(msg)
        _deck(desk.root / "Slides.pptx")
        return "OLD:\nNEW: The slides are in Slides.pptx."
    got = {}
    note = OF.run(desk.root, time.time() - 60, ask, desk.root / "s", render=False, request=ASK, writer="m-main", reply=DONE, answer=got)
    assert len(sent) == 1 and "The slides were not made." in sent[0] and "These points came up" not in sent[0]
    assert desk.calls == 1 and "Decline the loan" in note and got["reply"] == DONE + "\n\nThe slides are in Slides.pptx."


def test_an_app_that_was_closed_reads_the_files_in_the_turn_that_goes_on(desk):
    """The turn wrote both files, and the app was closed. In the next one the agent only says that it is done."""
    t = time.time() - 60
    OF.opened(desk.root / "s", t, ASK, set())
    _files(desk)
    os.utime(desk.root / "Memo.docx", (t + 5, t + 5))
    os.utime(desk.root / "Slides.pptx", (t + 6, t + 6))
    OF.opened(desk.root / "s", time.time(), "continue", {"Memo.docx", "Slides.pptx", "Model.xlsx"})
    sent = []
    note = OF.run(desk.root, time.time(), lambda m: sent.append(m) or "NO CHANGE", desk.root / "s", render=False, request="continue", writer="m-main", reply="Both files are ready.",
                  before={"Memo.docx", "Slides.pptx", "Model.xlsx"})
    assert desk.calls == 1 and len(sent) == 1 and "Decline the loan" in note
    OF.ended(desk.root / "s")
    desk.calls = 0
    OF.run(desk.root, time.time() + 1, lambda m: "", desk.root / "s", render=False, request="thanks", writer="m-main", reply="You're welcome.")
    assert desk.calls == 0                                                              # it is over: nothing is read a second time


def test_stop_takes_back_a_half_made_repair_nobody_could_look_at(desk, monkeypatch):
    _files(desk)
    was, real, slow = (desk.root / "Slides.pptx").read_bytes(), OF.Gate._look, []
    monkeypatch.setattr(OF.Gate, "_look", lambda self: (time.sleep(5) if slow else None) or real(self))
    stop = []

    def ask(msg):
        _deck(desk.root / "Slides.pptx", "Lend")
        slow.append(1)
        stop.append(time.time())
        return ""
    note = OF.run(desk.root, time.time() - 60, ask, desk.root / "s", render=False, request=ASK, writer="m-main", reply=DONE, stopped=lambda: bool(stop))
    assert time.time() - stop[0] < _soon() and (desk.root / "Slides.pptx").read_bytes() == was and "Decline the loan" in note


# ---------- meshpool's own agent --------------------------------------------------------------------------------------------------
@pytest.fixture
def agent(desk, monkeypatch):
    """The app's own agent on a stand-in model: `plan` is what it does each time it is asked."""
    from meshpool_harness.agent.core import Agent
    for k, v in (("MH_LOOK_REVIEW", "1"), ("MH_LEAN_WORK", "0"), ("MESHPOOL_API_KEY", "test-key-1234"), ("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1"),
                 ("MESHPOOL_MODEL", "m-main"), ("MH_LEARN", "0"), ("MH_JOB_SHEET", "0")):
        monkeypatch.setenv(k, v)
    a = Agent(str(desk.root), mode="auto", profile="work")
    a.shown, a.written, a.plan_ = [], [], []

    def post(base, key, body, stream):
        a.written.append(body["messages"])
        do = a.plan_.pop(0) if a.plan_ else (lambda: "")
        said = do() if callable(do) else do
        a.last = said
        return {"choices": [{"message": {"role": "assistant", "content": said}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    a.emit = a.shown.append
    return a


def _has(a):
    """What the person has of the turn: the last answer on the page and meshpool's own lines."""
    text = ""
    for e in a.shown:
        if e.get("type") in ("assistant", "reply_trim") and str(e.get("text") or "").strip():
            text = e["text"]
    return "\n".join([text, *(e["text"] for e in a.shown if e.get("about_reply"))])


@pytest.mark.parametrize("fail", ["finds it", "no connection", "empty answer", "facts break", "proof breaks"])
@pytest.mark.parametrize("way", ["mended", "nothing done", "whole answer again", "empty", "stop", "agent gone"])
def test_the_apps_own_agent_has_the_same_end(desk, agent, monkeypatch, way, fail):
    _files(desk)
    (desk.root / "Slides.pptx").unlink()
    (desk.root / "Memo.docx").unlink()
    _break(desk, monkeypatch, fail)
    stop = []

    def first():
        _files(desk)
        return DONE

    def second():
        if way == "stop":
            stop.append(time.time())
            agent.stop()
        if way == "agent gone":
            raise RuntimeError("the service said no")
        if way == "mended":
            _deck(desk.root / "Slides.pptx", "Lend the $80m to Kestrel Ports")
        return {"whole answer again": DONE, "empty": "", "stop": ""}.get(way, "NO CHANGE")
    agent.plan_ = [first, second, *["NO CHANGE"] * 6]
    agent.send(ASK)
    took = time.time() - stop[0] if stop else 0
    seen, rec = _has(agent), json.loads((agent.dir / "qa.json").read_text(encoding="utf-8"))["office_gate"]["reader"]
    answers = [m for m in agent.messages if m.get("role") == "assistant" and str(m.get("content") or "").startswith(DONE[:20])]
    sent = [m for m in agent.messages if m.get("role") == "user" and str(m.get("content") or "").startswith("[meshpool]")]
    assert len(sent) <= 1 and len(answers) <= 2, [str(m["content"])[:80] for m in sent]
    assert seen.startswith(DONE[:20]) and took < _soon() + 1.5       # the checks take 0.6 s of it at most (STOP_S); the rest is saving the chat on a busy machine
    if rec["read"] and fail == "finds it":
        assert sent and ("Decline the loan" in seen) is (way != "mended"), seen
    else:
        assert [w for k, w, why in desk.footer if k == "job_reader"], (rec, desk.footer)
        assert rec["read"] or "No second model has read" in seen


def test_everything_that_is_found_goes_back_in_one_message(desk, agent, monkeypatch):
    """A figure that isn't the workbook's, a contradiction between two files and a source that could not be read: one message, one answer mended."""
    _files(desk)
    (desk.root / "Slides.pptx").unlink()
    (desk.root / "Memo.docx").unlink()

    def first():
        _files(desk)
        agent._turn_unread = ["scan.pdf"]
        return DONE
    agent.plan_ = [first, lambda: "OLD:\nNEW: I could not read scan.pdf."]
    out = agent.send(ASK)
    sent = [str(m["content"]) for m in agent.messages if m.get("role") == "user" and str(m.get("content") or "").startswith("[meshpool]")]
    assert len(sent) == 1 and "scan.pdf" in sent[0] and "Decline the loan" in sent[0] and len(agent.written) == 2
    assert out.startswith(DONE) and "I could not read scan.pdf." in out and sent[0].count("NO CHANGE") == 1


def test_an_answer_with_nothing_wrong_is_written_once(desk, agent):
    (desk.root / "Memo.docx").unlink(missing_ok=True)
    desk.problems = []

    def first():
        _memo(desk.root / "Memo.docx", ("We recommend to support the plan.",))
        return "The memo is ready."
    agent.plan_ = [first]
    out = agent.send("Write the memo on Kestrel Ports.")
    assert len(agent.written) == 1 and out.startswith("The memo is ready.")


def test_a_turn_that_ends_on_what_it_made_has_the_same_end(desk, agent):
    """The last reply is empty, so the app says itself what was made: the files are looked at all the same."""
    _files(desk)
    for f in ("Slides.pptx", "Memo.docx"):
        (desk.root / f).unlink()

    def first():
        _files(desk)
        agent._last_g["made"] = str(desk.root / "Slides.pptx")
        return ""
    agent.plan_ = [first]
    agent.send(ASK)
    rec = json.loads((agent.dir / "qa.json").read_text(encoding="utf-8"))["office_gate"]
    assert rec["ended"] and (rec["reader"]["read"] or [w for k, w, why in desk.footer if k == "job_reader"])
