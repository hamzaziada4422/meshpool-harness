"""The office finish gate (meshpool_harness/office_finish.py): at the end of every turn, on every harness, each Word,
Excel and PowerPoint file written or changed in the turn is checked with meshpool's validators; failures go back to
the agent as fix instructions for up to two rounds, then what still fails (and what could not be checked, with how
to install LibreOffice) goes into the answer and the session's qa.json."""
import json
import re
import shutil
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402
from turn_step import step  # noqa: E402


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
    box = s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text_frame
    box.word_wrap, box.text = True, "word " * 300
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
    """No rule of its own: the gate's list is check_deck's error failures. A deck no engine made is held to what is wrong
    whoever made it, here text that runs out of its box; the engine's own style (P10, P11) is not asked of it (26 Dec 2026)."""
    from engines.forge.tools import check_deck
    deck = _wordy_deck(tmp_path / "deck.pptx")
    rep = OF.check_file(tmp_path, "deck.pptx", render=False)
    rules = {x["rule"] for x in rep["fails"]}
    assert "P5" in rules and not {"P10", "P11"} & rules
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
            with step(a):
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
        with step(a):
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
        assert [e["type"] for e in a.events] == ["assistant", "reply_superseded", "status"]      # one answer, the last one
    else:
        assert len(a.prompts) == 1 and final == ("Fixed the broken picture link.\n\nreport.docx may not open properly in Office. "
                                                 "Open it before you send it.")
        assert a.events[-1] == {"type": "reply_trim", "text": final}      # shown as the answer
    assert json.loads((tmp_path / "sess" / "qa.json").read_text())["office_gate"]["rounds"] == len(a.prompts)


def test_pi_gets_the_same_gate(tmp_path):
    import threading
    from meshpool_harness.harnesses.pi_rpc import PiAgent
    proj = tmp_path / "proj"
    proj.mkdir()
    _docx(proj / "report.docx", broken=True)

    class Pi:
        root, dir, _turn_t0, _stop, plan = proj, tmp_path / "sess", time.time() - 2, False, False
        _text, sent = [], []
        _done, _exited = threading.Event(), threading.Event()

        def _emit(self, e):
            pass

        def _flush_text(self):
            pass

        def _request(self, cmd, timeout=0):
            self.sent.append(cmd)
            self._done.set()                              # Pi answered without fixing anything
            return {}
    p = Pi()
    note = PiAgent._office_finish(p)
    assert [c["type"] for c in p.sent] == ["prompt"] and note.startswith("report.docx may not open properly")


def test_a_typed_input_of_a_model_without_a_source_is_asked_about_and_one_of_a_budget_is_not(tmp_path):
    """A budget was held to the same sourcing as a DCF (Dec 2026), and both ended in the log. A budget is the person's own; in a model it is a question."""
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
    asked = lambda name: [x for x in OF.check_file(tmp_path, name, render=False)["tell"] if x["rule"] == "md:source_missing"]  # noqa: E731
    assert not asked("budget.xlsx")                        # the rent of a plain budget is the person's own (30 Dec 2026: it stood in the log)
    ws.title = "Inputs"
    ws["B3"] = None
    m = wb.create_sheet("Model")
    m.append(["Rent a year", "=Inputs!B2*12"])
    wb.save(str(tmp_path / "model.xlsx"))
    assert [x["where"] for x in asked("model.xlsx")] == ["Inputs!B2"]
    ws["C2"] = "Lease, Jan 2026"
    wb.save(str(tmp_path / "model.xlsx"))
    assert not asked("model.xlsx")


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


def test_a_copied_table_gets_its_own_number_without_another_round(tmp_path):
    """A model that copies a table with python-pptx leaves two shapes with one number. It was sent back for that and wrote
    its whole answer twice; the app now puts it right itself."""
    import copy

    from pptx import Presentation

    from engines.forge.ooxml_check import check, mend
    prs = Presentation()
    a, b = (prs.slides.add_slide(prs.slide_layouts[5]) for _ in range(2))
    a.shapes.title.text = b.shapes.title.text = "Costs rose in May"
    t = a.shapes.add_table(2, 2, 914400, 1828800, 4572000, 914400)
    b.shapes.add_textbox(914400, 1828800, 4572000, 457200).text_frame.text = "Staff cost more than planned"
    b.shapes._spTree.append(copy.deepcopy(t._element))
    f = tmp_path / "Costs.pptx"
    prs.save(str(f))
    assert [p["check"] for p in check(str(f))["problems"]] == ["duplicate_shape_id"]
    g = OF.Gate(tmp_path, 0, render=False, request="make it")
    g._mend()
    assert not check(str(f))["problems"] and not mend(f) and [p.name for p in tmp_path.iterdir() if p.is_file()] == ["Costs.pptx"]
    back = Presentation(str(f)).slides[1].shapes
    assert [s.name for s in back] == [s.name for s in b.shapes] and len({s.shape_id for s in back}) == len(back)


def test_a_workbook_has_one_font_and_its_blue_figures_are_inputs(tmp_path):
    """The dairy case, 26 Dec 2026: Font(bold=True) names no font, so titles stood in a serif beside Calibri."""
    import openpyxl
    from openpyxl.styles import Font
    from engines.forge.ooxml_check import mend
    from engines.forge.validate_xlsx import _blue
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"], wb.active["A3"] = "Title", 5, "Note"
    wb.active["A1"].font, wb.active["A2"].font = Font(bold=True, size=14), Font(color="1F4FBF")
    wb.active["A3"].font = Font(name="Georgia", size=9)
    f = tmp_path / "Outlook.xlsx"
    wb.save(f)
    assert mend(f) and not mend(f)
    ws = openpyxl.load_workbook(f).active
    assert [(ws[c].font.name, ws[c].font.sz) for c in ("A1", "A2", "A3")] == [("Calibri", 14), ("Calibri", 11), ("Georgia", 9)]
    assert ws["A1"].font.b and ws["A2"].font.color.rgb.endswith("1F4FBF") and ws["A2"].value == 5
    assert _blue("1F4FBF") and _blue("0070C0") and not any(map(_blue, ("1F3864", "000000", "008000", "theme:1", None)))


def test_no_checks_sheet_is_not_a_check_that_fails():
    from meshpool_harness.office_finish import proved
    assert not proved({"rule": "X12", "check": "no_checks_sheet"}) and proved({"rule": "X12", "check": "checks_failing"})


def test_one_line_on_top_says_where_the_typed_figures_come_from(tmp_path):
    """26 Dec 2026, the currency case: eight inputs "have no Source" under a line that named the policy and the quote."""
    from engines.sheets import qa
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in (["Inputs"], ["Blue: typed in from your files. Policy 5.2, bank quote of 1 December 2026."], [], ["Rate", "Dollar"], ["Spot", 17.85]):
        ws.append(r)
    ws["B5"].font = Font(color="0000FF")
    wb.save(tmp_path / "a.xlsx")
    assert qa.missing_sources(str(tmp_path / "a.xlsx")) == []
    ws["A2"] = "All figures in rand unless stated otherwise."
    wb.save(tmp_path / "a.xlsx")
    assert len(qa.missing_sources(str(tmp_path / "a.xlsx"))) == 1


@pytest.mark.skipif(not shutil.which("soffice"), reason="the page has to be drawn")
def test_words_printed_over_a_table_go_back_whatever_the_message_was_called(tmp_path, monkeypatch):
    """26 Dec 2026, the board pack: "same as last time" was read as a small edit and only "does it open" was looked at."""
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from pptx import Presentation
    from pptx.util import Pt

    def deck(name, over, more=""):
        p = Presentation()
        s = p.slides.add_slide(p.slide_layouts[6])
        t = s.shapes.add_table(8, 3, Pt(50), Pt(110), Pt(600), Pt(280)).table
        for r in range(8):
            for c in range(3):
                t.cell(r, c).text = f"Line {r}{more}" if not c else str(100 * r + c)
        b = s.shapes.add_textbox(Pt(50), Pt(355 if over else 420), Pt(600), Pt(30))
        b.text_frame.text = "September is restated for claims that were refused by the insurer"
        p.save(tmp_path / name)
        return (tmp_path / name).read_bytes()
    ask = "board pack for the 19th, october numbers. same as last time"
    assert not OF.full_check(ask, "new.pptx", set())
    old = deck("Pack.pptx", True)
    def fails(**kw):
        return [f["rule"] for f in OF.check_file(tmp_path, "Pack.pptx", render=True, light=True, request=ask, **kw)["fails"]]
    assert "P1" in fails()
    assert fails(there=True) == []                                  # their own file, no copy of before: not ours to judge
    assert fails(there=True, was=lambda p: old) == []               # it stood like that before this turn
    clean = deck("Pack.pptx", False)
    assert fails() == []
    deck("Pack.pptx", True)
    assert "P1" in fails(there=True, was=lambda p: clean)           # this turn broke it


@pytest.mark.parametrize("mode", ["scan", "journal"])
def test_what_a_file_held_before_this_chat_wrote_it(tmp_path, mode):
    """A page this chat broke two messages ago is still this chat's work: the next message took it for the person's own."""
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "w"
    root.mkdir()
    (root / "a.txt").write_text("old")
    c = Checkpoints(str(root), tmp_path / "store", mode=mode)
    for n in range(2):
        c.begin_turn("x")
        with c.own_write([root / "a.txt", root / "b.txt"]):
            (root / "a.txt").write_text(f"new {n}")
            (root / "b.txt").write_text(f"made {n}")
        assert c.was(root / "a.txt") == b"old" and c.was(root / "b.txt") == b"" and c.was(root / "c.txt") in (None, b"")
        c.end_turn()


def test_a_table_is_as_high_as_its_rows(tmp_path):
    import copy
    from engines.forge.ooxml_check import mend
    from pptx import Presentation
    from pptx.util import Pt
    p = Presentation()
    g = p.slides.add_slide(p.slide_layouts[6]).shapes.add_table(3, 2, Pt(50), Pt(100), Pt(400), Pt(90))
    g.table._tbl.append(copy.deepcopy(g.table._tbl.tr_lst[-1]))
    p.save(tmp_path / "a.pptx")
    assert mend(tmp_path / "a.pptx") and not mend(tmp_path / "a.pptx")
    assert Presentation(tmp_path / "a.pptx").slides[0].shapes[0].height == Pt(120)


def test_words_over_words_go_back_to_the_one_who_wrote_the_deck():
    f = {"file": "Pack.pptx", "tool": "check_deck", "fails": [OF._fail("P1", "Slide 2: rendered text overlaps other text.", "renderer")]}
    assert "overlaps other text" in OF.fix_message({"files": [f]})
    assert OF.fix_message({"files": [dict(f, engine_built=True)]}) == ""       # drawn by the slides engine: its own to put right


def test_a_page_still_broken_goes_back_once_more_and_then_the_person_is_told(tmp_path, monkeypatch):
    """26 Dec 2026, the board pack: the page went out broken after one round and the reply said nothing of it."""
    (tmp_path / "Pack.pptx").write_bytes(b"x")
    bad = {"file": "Pack.pptx", "tool": "check_deck", "unchecked": [], "error": "",
           "fails": [OF._fail("P1", "Slide 2: rendered text overlaps other text: 'a' x 'b'.", "renderer"), OF._fail("P38", "A name.", "content")]}
    monkeypatch.setattr(OF.Gate, "_look", lambda self: {"at": "", "files": [dict(bad, fails=list(bad["fails"]))]})
    g = OF.Gate(tmp_path, 0, request="make the pack")
    assert "overlaps other text" in g.step()
    again = g.step()
    assert "still not right" in again and "overlaps" in again and "A name" not in again       # only what is broken
    assert g.step() == "" and g.rounds == 2
    assert "words are printed over others" in g.note


def test_the_footer_does_not_say_passed_over_a_broken_page(tmp_path):
    from meshpool_harness.agent.core import Agent
    from pptx import Presentation
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Costs rose by a tenth"
    f = tmp_path / "Pack.pptx"
    p.save(f)
    a = Agent.__new__(Agent)
    a.messages, a.dir = [], None
    clean = a._final_gate_line([str(f)], "")
    a._office_left = [{"file": "Pack.pptx", "fails": [OF._fail("P1", "Slide 2: rendered text overlaps other text: 'a' x '25.2 m'.", "renderer")]}]
    said = a._final_gate_line([str(f)], "")
    assert "passed" not in said and (clean != said or "Not verified" in clean)


def test_a_repair_that_moves_words_apart_is_kept(tmp_path, monkeypatch):
    """26 Dec 2026, the board pack: the model moved the line below the table, and the app put the broken page back, because
    the measure of a repair left out the very fault it had asked for."""
    from pptx import Presentation
    f = tmp_path / "Pack.pptx"

    def save(word):
        p = Presentation()
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = word
        p.save(f)
        return f.read_bytes()
    save("over")

    def look(self):
        over = Presentation(f).slides[0].shapes.title.text == "over"
        return {"at": "", "files": [{"file": "Pack.pptx", "tool": "check_deck", "unchecked": [], "error": "", "fails": [
            OF._fail("P1", "Slide 2: rendered text overlaps other text: 'a' x 'b'.", "renderer")] if over else []}]}
    monkeypatch.setattr(OF.Gate, "_look", look)
    g = OF.Gate(tmp_path, 0, request="make the pack")
    assert g.step()
    good = save("apart")
    assert g.step() == "" and f.read_bytes() == good and not g.report["kept"] and g.note == ""


def test_the_faults_of_the_persons_own_file_are_not_booked_as_ours(tmp_path, monkeypatch):
    from meshpool_harness import checks as CK
    monkeypatch.setenv("MH_CHECK_RUN", "r1")
    monkeypatch.delenv("MH_CHECK_CHAT", raising=False)
    assert CK.current() == "r1"
    with CK.off_record():
        assert CK.current() == ""
    assert CK.current() == "r1"


def _plan(path: Path, rate=0.05) -> Path:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for row in (["Growth", rate], ["Year", 2026, 2027, 2028], ["Revenue, USD m", 100, "=B3*(1+$B$1)", "=C3*(1+$B$1)"], ["Costs, USD m", 60, "=B4*(1+$B$1)", "=C4*(1+$B$1)"],
                ["Profit, USD m", "=B3-B4", "=C3-C4", "=D3-D4"]):
        ws.append(row)
    wb.save(path)
    return path


@pytest.mark.parametrize("there", [False, True], ids=["new", "edit"])
def test_a_workbook_is_worked_through_once_for_each_version_of_it(tmp_path, monkeypatch, there):
    """142,000 formulas took the gate four minutes, and a question to the person had them all worked through again (31 Dec 2026)."""
    from engines.forge import validate_xlsx as VX
    from engines.sheets import audit
    from meshpool_harness import checks
    runs, said = [], []
    for o, n in ((VX, "validate"), (audit, "points")):
        monkeypatch.setattr(o, n, lambda *a, _f=getattr(o, n), _n=n, **k: runs.append(_n) or _f(*a, **k))
    monkeypatch.setattr(checks, "stage", lambda t: said.append(t))
    p = _plan(tmp_path / "Plan.xlsx")
    g = OF.Gate(tmp_path, 0, before={"Plan.xlsx"} if there else set())
    first = g._look()["files"][0]
    if first["unchecked"]:
        pytest.skip("LibreOffice not installed")
    assert first["light"] is there and runs == ["validate", "points"] and said == ["Checking Plan.xlsx"]
    first["fails"].append("what the turn adds to its report stays there")
    again = g._look()["files"][0]
    assert again["fails"] == first["fails"][:-1] and len(runs) == 2 and len(said) == 1
    _plan(p, 0.06)
    g._look()
    assert runs == ["validate", "points"] * 2 and len(said) == 2
    Path(f"{p}.provenance.json").write_text("{}", encoding="utf-8")
    g._look()
    assert len(runs) == 6                                  # what our engines keep beside it counts too
