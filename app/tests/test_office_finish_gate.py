"""The office finish gate (meshpool_harness/office_finish.py): at the end of every turn, on every harness, each Word,
Excel and PowerPoint file written or changed in the turn is checked with meshpool's validators; failures go back to
the agent as fix instructions for up to two rounds, then what still fails (and what could not be checked, with how
to install LibreOffice) goes into the answer and the session's qa.json."""
import json
import re
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")       # structure rules only: no LibreOffice needed for these
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")            # the one reader has its own tests (test_one_review.py)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _docx(path: Path, broken: bool = False) -> Path:
    """A plain document; broken: its body points to a picture that is not in the file (check_document fails it)."""
    from docx import Document
    d = Document()
    d.add_paragraph("Quarterly update")
    d.save(str(path))
    if broken:
        tmp = path.with_suffix(".tmp")
        with zipfile.ZipFile(path) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
            for item in zi.infolist():
                data = zi.read(item.filename)
                if item.filename == "word/_rels/document.xml.rels":
                    data = data.replace(b"</Relationships>", (
                        b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                        b'relationships/image" Target="media/missing.png"/></Relationships>'))
                zo.writestr(item, data)
        os.replace(tmp, path)
    return path


def _wordy_deck(path: Path) -> Path:
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Revenue"
    s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text_frame.text = "word " * 300
    p.save(str(path))
    return path


# ---------------------------------------------------------------- the checks themselves
def test_a_broken_document_fails_and_a_clean_one_passes(tmp_path):
    t0 = time.time() - 2
    _docx(tmp_path / "bad.docx", broken=True)
    _docx(tmp_path / "good.docx")
    rep = OF.review(tmp_path, t0)
    by = {f["file"]: f for f in rep["files"]}
    assert by["good.docx"]["fails"] == [] and by["good.docx"]["tool"] == "check_document"
    assert by["bad.docx"]["fails"] and all(x["scope"] == "content" for x in by["bad.docx"]["fails"])
    msg = OF.fix_message(rep)
    assert msg.startswith("[meshpool] Before you finish: ") and "\nbad.docx:\n" in msg
    assert "good.docx" not in msg


def test_a_deck_gets_the_same_failures_check_deck_reports(tmp_path):
    """No rule of its own: the gate's list is check_deck's error failures (P10 for 300 words, P11 for a topic title)."""
    from engines.forge.tools import check_deck
    deck = _wordy_deck(tmp_path / "deck.pptx")
    rep = OF.check_file(tmp_path, "deck.pptx", render=False)
    rules = {x["rule"] for x in rep["fails"]}
    assert {"P10", "P11"} <= rules
    text, _ = check_deck(str(deck), render=False)
    for x in rep["fails"]:
        assert OF.plain(x["message"], x["rule"])[:120] in text and f"[{x['rule']}" not in text      # the same words, no code


def test_files_from_before_the_turn_are_left_alone(tmp_path):
    old = _docx(tmp_path / "old.docx", broken=True)
    os.utime(old, (time.time() - 3600, time.time() - 3600))
    assert OF.review(tmp_path, time.time() - 5)["files"] == []


def test_without_libreoffice_values_are_reported_as_not_checked_with_how_to_install(tmp_path, monkeypatch):
    import openpyxl
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    monkeypatch.setattr(OR, "is_packaged", lambda: False)
    monkeypatch.setattr(OR, "_system_copy", lambda: None)
    monkeypatch.setattr(OR, "plain_reason", lambda: "install it from https://www.libreoffice.org/download/")   # the words a user reads
    t0 = time.time() - 2
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 2, "=A1*3"
    wb.save(str(tmp_path / "m.xlsx"))
    rep = OF.review(tmp_path, t0)
    f = rep["files"][0]
    assert f["unchecked"] and not f["error"]
    note = OF.answer_note(rep)
    assert note.startswith("I could not recalculate the figures in m.xlsx on this computer.")
    assert not re.search("MH_|LibreOffice|check", note)        # no setting, program or check in what a user reads
    assert "m.xlsx" in OF.answer_note(rep, "ar") and "تعذّر" in OF.answer_note(rep, "ar")


# ---------------------------------------------------------------- one round, then the answer and qa.json
def test_one_round_of_fix_instructions_then_the_answer_and_qa_json(tmp_path):
    proj, sess = tmp_path / "proj", tmp_path / "sess"
    proj.mkdir()
    t0 = time.time() - 2
    _docx(proj / "bad.docx", broken=True)
    asked = []
    note = OF.run(proj, t0, asked.append, sess)
    assert len(asked) == 1 # one repair, then the person is told
    assert note == "bad.docx may not open properly in Office. Open it before you send it."
    qa = json.loads((sess / "qa.json").read_text())
    assert qa["office_gate"]["rounds"] == 1 and qa["office_gate"]["still_failing"] >= 1
    assert qa["office_gate"]["passed"] is False


def test_a_fix_in_the_first_round_ends_the_gate_with_nothing_to_add(tmp_path):
    proj, sess = tmp_path / "proj", tmp_path / "sess"
    proj.mkdir()
    t0 = time.time() - 2
    _docx(proj / "bad.docx", broken=True)
    note = OF.run(proj, t0, lambda msg: _docx(proj / "bad.docx"), sess)
    assert note == ""
    qa = json.loads((sess / "qa.json").read_text())
    assert qa["office_gate"]["rounds"] == 1 and qa["office_gate"]["passed"] is True


def test_off_switch_and_no_office_files(tmp_path, monkeypatch):
    asked = []
    assert OF.run(tmp_path, time.time() - 2, asked.append) == "" and asked == []
    _docx(tmp_path / "bad.docx", broken=True)
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "0")
    assert OF.run(tmp_path, time.time() - 5, asked.append) == "" and asked == []


# ---------------------------------------------------------------- meshpool's own agent (agent/core.py)
def _call(i, name, args):
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_the_native_agent_is_sent_back_once_then_says_what_still_fails(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from meshpool_harness.agent.core import Agent
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    proj = tmp_path / "proj"
    proj.mkdir()
    a = Agent(str(proj), mode="auto")
    seen, evs = [], []

    def fake(base, key, body, stream):
        seen.append(body)
        if len(seen) == 1:
            _docx(proj / "report.docx", broken=True)      # the agent wrote the file in this turn
        return {"choices": [{"message": {"role": "assistant", "content": "Saved report.docx."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = evs.append
    final = a.send("Write a short report as report.docx")
    nudges = [m["content"] for m in a.messages if m.get("role") == "user"
              and str(m.get("content", "")).startswith("[meshpool] Before you finish")]
    assert len(nudges) == 1 and "\nreport.docx:\n" in nudges[0]
    assert final == "Saved report.docx.\n\nreport.docx may not open properly in Office. Open it before you send it."
    assert [e["text"] for e in evs if e["type"] == "reply_trim"][-1] == final == a.messages[-1]["content"]
    assert json.loads((a.dir / "qa.json").read_text())["office_gate"]["rounds"] == 1


def test_the_native_agent_turn_ends_quietly_when_the_file_passes(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from meshpool_harness.agent.core import Agent
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    proj = tmp_path / "proj"
    proj.mkdir()
    a = Agent(str(proj), mode="auto")
    calls = []

    def fake(base, key, body, stream):
        calls.append(1)
        _docx(proj / "report.docx")
        return {"choices": [{"message": {"role": "assistant", "content": "Saved report.docx."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = lambda e: None
    final = a.send("Write a short report as report.docx")
    assert "to look at in" not in final
    assert not any(str(m.get("content", "")).startswith("[meshpool] Before you finish") for m in a.messages)


# ---------------------------------------------------------------- the ACP harnesses and Pi (harnesses/)
class _Acp:
    """Just enough of ACPAgent for _office_finish: the engine "fixes" the file on the first fix prompt."""
    manifest, model = {"id": "claude-agent", "models": "harness"}, ""      # an account of its own

    def __init__(self, root, sess, fix):
        self.root, self.dir, self._turn_t0, self._stop = root, sess, time.time() - 2, False
        self._text, self.events, self.prompts, self.fix = ["I saved the report."], [], [], fix

    def _emit(self, e):
        self.events.append(e)

    def _flush_text(self, has_tools=False):
        if self._text:
            self.events.append({"type": "assistant", "text": "".join(self._text)})
            self._text = []

    def _prompt_call(self, prompt):
        self.prompts.append(prompt[0]["text"])
        if self.fix:
            _docx(self.root / "report.docx")
        self._text = ["Fixed the broken picture link."]
        return {"stopReason": "end_turn"}


@pytest.mark.parametrize("fix", [True, False])
def test_acp_harnesses_get_the_same_gate(tmp_path, fix):
    from meshpool_harness.harnesses.acp import ACPAgent
    proj = tmp_path / "proj"
    proj.mkdir()
    _docx(proj / "report.docx", broken=True)
    a = _Acp(proj, tmp_path / "sess", fix)
    final = ACPAgent._office_finish(a, "I saved the report.")
    assert a.prompts and a.prompts[0].startswith("[meshpool] Before you finish")
    if fix:
        assert len(a.prompts) == 1 and final == "Fixed the broken picture link."
        assert [e["type"] for e in a.events] == ["assistant", "reply_superseded", "status", "assistant"]
        assert a.events[-1]["text"] == final              # one answer, the last one; what is written meanwhile is not shown as it comes
    else:
        assert len(a.prompts) == 1 and final == ("Fixed the broken picture link.\n\nreport.docx may not open properly in Office. "
                                                 "Open it before you send it.")
        assert a.events[-1]["type"] == "assistant" and a.events[-1]["text"] == final      # shown as the answer
    assert json.loads((tmp_path / "sess" / "qa.json").read_text())["office_gate"]["rounds"] == len(a.prompts)


@pytest.mark.parametrize("way", ["answers", "dies", "can't be reached"])
def test_pi_gets_the_same_gate(tmp_path, way):
    import threading
    from meshpool_harness.harnesses.pi_rpc import PiAgent, PiError
    proj = tmp_path / "proj"
    proj.mkdir()
    _docx(proj / "report.docx", broken=True)

    class Pi:
        root, dir, _turn_t0, _stop, plan = proj, tmp_path / "sess", time.time() - 2, False, False
        _text, sent, events = [], [], []
        manifest, model = {"id": "pi", "models": "meshpool"}, "m-main"
        _done, _exited = threading.Event(), threading.Event()

        def _emit(self, e):
            pass

        def _flush_text(self):
            pass

        def _request(self, cmd, timeout=0):
            self.sent.append(cmd)
            if way == "can't be reached":
                raise PiError("gone")
            (self._done if way == "answers" else self._exited).set()      # Pi answered without fixing anything, or its process ended
            return {}
    p = Pi()
    final = PiAgent._office_finish(p, "I saved the report.")
    assert [c["type"] for c in p.sent] == ["prompt"] and final.startswith("I saved the report.\n\nreport.docx may not open properly")
    assert json.loads((tmp_path / "sess" / "qa.json").read_text())["office_gate"].get("ended", "") == ("" if way == "answers" else "the agent ended before that")


def test_any_workbook_with_a_typed_input_and_no_source_fails_the_gate(tmp_path):
    """A budget (not a model) is held to the same sourcing as a DCF: a blue typed input needs a Source (MD, Dec 2026)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Item", "Amount", "Source"])
    ws.append(["Rent", 1200, None])
    ws["B2"].font = Font(color="0000FF")
    ws.append(["Total", "=SUM(B2:B2)", None])
    wb.save(str(tmp_path / "budget.xlsx"))
    f = OF.check_file(tmp_path, "budget.xlsx", render=False)
    assert any(x["rule"] == "md:source_missing" for x in f["fails"])
    ws["C2"] = "Lease, Jan 2026"
    wb.save(str(tmp_path / "budget.xlsx"))
    f = OF.check_file(tmp_path, "budget.xlsx", render=False)
    assert not any(x["rule"] == "md:source_missing" for x in f["fails"])


def test_a_sort_of_the_users_sheet_is_checked_for_breakage_not_held_to_the_model_rules(tmp_path):
    """Stress run, Dec 2026: "Sort scores.xlsx by Score" came back with a title row, a Source column, an Assumptions tab
    and a Checks tab: the model rules (typed inputs need a Source) and the MD's read sent the agent back twice."""
    from openpyxl import Workbook
    before = {"scores.xlsx"}
    wb = Workbook()
    ws = wb.active
    ws.append(["Name", "Score"])
    for r in [("Flo", 99), ("Bo", 93), ("Cy", 58)]:
        ws.append(list(r))
    wb.save(tmp_path / "scores.xlsx")
    sort_ = OF.review(tmp_path, 0, request="Sort scores.xlsx by Score from highest to lowest.", before=before)
    assert sort_["files"] and sort_["files"][0]["light"] and not sort_["files"][0]["fails"], sort_
    # the same workbook, new and asked for as a model, still gets the deliverable rules
    model = OF.review(tmp_path, 0, request="Build a 12-month budget model in Excel", before=set())
    assert not model["files"][0]["light"]
    assert OF.full_check("", "new.xlsx") and not OF.full_check("", "scores.xlsx", before)


def test_a_light_check_still_fails_a_workbook_with_error_values(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["a", "b", "ratio"])
    ws.append([1, 0, "#DIV/0!"])
    wb.save(tmp_path / "data.xlsx")
    rep = OF.review(tmp_path, 0, request="Add a ratio column to data.xlsx", before={"data.xlsx"})
    assert rep["files"][0]["light"] and any("error_literal" in f["rule"] for f in rep["files"][0]["fails"]), rep


def test_the_users_request_decides_the_document_kind(tmp_path):
    """0.0.36 stress: a staff memo on a hybrid work policy whose text spoke of an agreement was graded as a contract
    and sent back for parties and a signature. The user asked for a memo, so it is graded as a memo."""
    import docx
    d = docx.Document()
    d.add_heading("Hybrid work agreement", 0)
    d.add_paragraph("From 1 February 2027 everyone works three days a week in the office, Tuesday to Thursday.")
    d.save(tmp_path / "memo.docx")
    from engines.review import doc_md
    assert doc_md.grade(str(tmp_path / "memo.docx"))["kind"] == "contract"          # the text alone misleads
    f = OF.check_file(tmp_path, "memo.docx", render=False,
                      request="Write a one-page memo to staff announcing our new hybrid work policy, as a Word document.")
    assert not any("agreement" in x["message"] for x in f["fails"])


@pytest.mark.parametrize("way", ["error", "stop"])
def test_an_outside_agent_that_ends_early_leaves_no_silence(tmp_path, monkeypatch, way):
    """The engine broke or the person pressed Stop: it is asked nothing more, and the file it left is on record and named (26 December 2026)."""
    from meshpool_harness import checks as CK
    from meshpool_harness.harnesses.acp import ACPAgent
    proj, footer = tmp_path / "proj", []
    proj.mkdir()
    _docx(proj / "report.docx", broken=True)
    monkeypatch.setattr(OF, "to_footer", lambda rep: footer.append(rep))
    a = _Acp(proj, tmp_path / "sess", True)
    a._stop, a._text, t = way == "stop", [], time.time()
    assert ACPAgent._office_finish(a, "", gone=way == "error") == "" and not a.prompts
    rec = json.loads((tmp_path / "sess" / "qa.json").read_text())["office_gate"]
    assert rec["ended"] == ("it was stopped" if way == "stop" else "the agent ended before that") and footer[0]["files"][0]["file"] == "report.docx"
    assert way == "error" or time.time() - t < 2.0         # OF.STOP_S, and time to spare on a busy machine
