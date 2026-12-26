"""0.0.23 (a Mac): LibreOffice failed during office work, and the agent kept telling the user to ignore that it failed.

A step or check that failed is never presented as something to ignore. "Failed" and "could not check" stay apart, and
both are said plainly:
- a check that could not run (LibreOffice did not draw the slides or recalculate the workbook) is recorded as not
  checked, named with its reason in the line under the reply, and the footer never says "all good" over it;
- the check tools tell the agent which checks did not run, to run them again, and to say so if they still do not;
- the look before finishing tells the builder when it could not look, tries once more, and the footer says "Not checked";
- a reply that says the work is done, or tells the user to ignore a failure, over a failed office step or a check that
  did not run is sent back once in the same turn;
- a workbook whose values meshpool cannot calculate is never described as "the values are not missing";
- the goal's render gate says LibreOffice did not finish instead of blaming the file.
"""
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import look as L  # noqa: E402


@pytest.fixture(autouse=True)
def _no_file_claim_check(monkeypatch):
    """These tests are about another check; the reply names a file that is not on disk (core/deliver.py has its own tests)."""
    monkeypatch.setenv("MH_FILE_CLAIM_CHECK", "0")



@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    monkeypatch.delenv("MH_FINISH_CHECK", raising=False)
    from meshpool_harness import config as C
    C.ensure_home()
    yield
    os.environ.pop("MH_CHECK_RUN", None)   # a check run the test began: monkeypatch.delenv here would record it and put it back


def _deck(path: Path) -> Path:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Revenue grew 12% in Q3"
    tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
    tb.text_frame.text = "Driven by the new stores"
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    prs.save(path)
    return path


# ---------- the record: a check that could not run is said, never a pass ----------------------------------------------
def test_a_check_that_could_not_run_is_named_with_its_reason_and_is_never_all_good():
    CK.begin("r1")
    CK.rules_ran("deck_rules", "design rules", {"P0": "pass", "P1": "not_run", "P5": "pass"}, "deck.pptx",
                 unchecked=[("how the slides look when drawn", "LibreOffice did not start")])
    sm = CK.summary("r1")
    assert sm["line"] == ("Checked the slide layout and text. Not checked: how the slides look when drawn in deck.pptx "
                          "(slide pictures could not be made on this computer)."), sm["line"]
    assert sm["not_checked"] == ["how the slides look when drawn in deck.pptx (slide pictures could not be made on this computer)"]
    assert any(i.get("not_checked") for i in sm["items"])
    short, full = CK.footer("", sm)
    assert short == "Checked · 1 not checked" and "all good" not in short, short
    assert "slide pictures could not be made on this computer" in full and "LibreOffice" not in full
    ev = CK.events_for("r1")
    nc = [e for e in ev if e.get("not_checked")]
    assert len(nc) == 1 and not nc[0]["ok"] and nc[0]["text"].startswith("Not checked: how the slides look")
    assert not any("did not pass" in e["text"] for e in ev)         # a check that did not run is not a failed check


def test_a_later_pass_that_did_run_the_check_clears_it():
    CK.begin("r2")
    CK.rules_ran("deck_rules", "design rules", {"P0": "pass", "P1": "not_run"}, "deck.pptx",
                 unchecked=[("how the slides look when drawn", "LibreOffice timed out")])
    time.sleep(0.01)
    CK.rules_ran("deck_rules", "design rules", {"P0": "pass", "P1": "pass"}, "deck.pptx")
    sm = CK.summary("r2")
    assert sm["not_checked"] == [] and "Not checked" not in sm["line"], sm
    assert CK.footer("", sm)[0] == "Checked · all good"


@pytest.mark.parametrize("look", [
    "Checked: could not draw deck.pptx: LibreOffice timed out after 60 s.",
    "Checked: could not look at the page: it needs a dev server.",
    "Checked: could not open a browser to look at it: no Chromium.",
    "Checked: could not finish the check: the page froze.",
])
def test_a_look_that_could_not_be_made_is_never_all_good(look):
    short, full = CK.footer(look, {})
    assert short == "Not checked", short
    assert full == look
    short, full = CK.footer(look, {"line": "Checked the slide layout and text."})
    assert short == "Checked · 1 not checked", short
    assert look in full and "all good" not in full


# ---------- the deck check: LibreOffice failing is "not checked", with the reason and what to do -----------------------
def test_check_deck_says_the_render_did_not_run_and_to_say_so(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    from engines.forge import validate_pptx as VP

    def boom(*a, **k):
        raise RuntimeError("soffice did not answer within 60 s")
    monkeypatch.setattr(VP, "soffice_convert", boom)
    deck = _deck(tmp_path / "deck.pptx")
    CK.begin("r3")
    res = VP.validate(str(deck), render=True)
    assert res["rules"]["P1"] == "not_run"                          # could not check: not a fault in the deck
    p1 = [f for f in res["failures"] if f["rule"] == "P1"]
    assert p1 and p1[0]["unchecked"]["why"] == "soffice did not answer within 60 s"
    text = VP.report_text(res)
    assert "Could not be looked at:\n- Not checked: LibreOffice could not draw the slides" in text, text
    out, failed = FT.check_deck(str(deck))
    assert not failed
    assert "Run check_deck once more" in out and "say so in your answer in one plain sentence" in out, out
    assert "Do not tell the user to ignore it" in out
    sm = CK.summary("r3")
    assert any("how the slides look when drawn" in x and "slide pictures could not be made" in x for x in sm["not_checked"]), sm
    assert any("soffice did not answer" in x for x in sm["details"]), sm      # the real cause stays in Details
    assert "some slides did not draw" not in sm["line"]             # the file is not blamed for LibreOffice


def test_a_failure_that_matters_to_the_user_is_theirs_to_know(tmp_path, monkeypatch):
    """What the layout caused is in the report too, and what the user needs before they use the file is said (item QR)."""
    from engines.forge import tools as FT
    from engines.forge import own_layout
    # as a deck the engine drew: one from a script has no layout of ours to report on (26 Dec 2026)
    monkeypatch.setattr(own_layout, "not_engine_made", lambda *a, **k: False)
    out, _ = FT.check_deck(str(_deck(tmp_path / "deck.pptx")), render=False)
    assert "a rebuild does not change these:\n- " in out and "they need before they use the file is said there" in out, out


def test_a_workbook_that_could_not_be_recalculated_says_so(tmp_path, monkeypatch):
    import openpyxl
    from engines.forge import tools as FT
    from engines.forge import validate_xlsx as VX

    def boom(*a, **k):
        raise RuntimeError("LibreOffice exited with code 1")
    monkeypatch.setattr(VX, "recalc", boom)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Item", "Cost"])
    ws.append(["Rent", 1200])
    ws.append(["Total", "=SUM(B2:B2)"])
    p = tmp_path / "budget.xlsx"
    wb.save(p)
    CK.begin("r4")
    out, failed = FT.check_workbook(str(p))
    assert not failed
    assert "Could not be looked at:\n- Not checked: LibreOffice could not recalculate the workbook" in out, out
    assert "Run check_workbook once more" in out
    sm = CK.summary("r4")
    assert any(x.startswith("the formula results in budget.xlsx") for x in sm["not_checked"]), sm
    assert CK.footer("", sm)[0] != "Checked · all good"


# ---------- formula values meshpool cannot calculate are never "not missing" ------------------------------------------
def test_the_pending_note_never_promises_values_meshpool_cannot_calculate(tmp_path, monkeypatch):
    import openpyxl
    from meshpool_harness import office_runtime, xl_values
    wb = openpyxl.Workbook()
    wb.active.append(["Total", "=1+1"])
    p = tmp_path / "t.xlsx"
    wb.save(p)
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "LibreOffice is not installed")
    note = xl_values.pending_note(p)
    assert "not missing" not in note and "no need to recalculate" not in note, note
    assert "LibreOffice is not installed" in note and "were not calculated or checked" in note
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "")
    assert xl_values.pending_note(p) == xl_values.PENDING_NOTE
    failed = xl_values.pending_note(p, recalc_failed="LibreOffice exited with code 1")
    assert "LibreOffice exited with code 1" in failed and "not missing" not in failed


def test_values_left_blank_at_the_end_of_the_turn_are_said_under_the_reply(tmp_path, monkeypatch):
    import openpyxl
    from meshpool_harness import office_runtime, xl_values
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "LibreOffice is not installed")
    monkeypatch.setattr(xl_values, "fill", lambda f, timeout=25, **kw: 0)    # LibreOffice could not calculate them
    wb = openpyxl.Workbook()
    wb.active.append(["Total", "=1+1"])
    wb.save(tmp_path / "t.xlsx")
    CK.begin("r5")
    core._cache_formula_values(tmp_path, time.time() - 60)
    sm = CK.summary("r5")
    assert sm["not_checked"] and "the formula results" in sm["not_checked"][0], sm
    assert "could not be calculated on this computer" in sm["not_checked"][0] and "LibreOffice" not in sm["not_checked"][0]


# ---------- the finish check: done (or "ignore it") over a failed check is sent back once ------------------------------
def _script(agent, replies):
    seq, sent = list(replies), []

    def fake(base, key, body, stream):
        sent.append(body["messages"])
        return {"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    agent._post = fake
    return sent


def _texts(msgs):
    return [m.get("content") for m in msgs if m.get("role") == "user" and isinstance(m.get("content"), str)]


def test_a_done_reply_over_a_check_that_did_not_run_is_sent_back_once(tmp_path):
    a = core.Agent(str(tmp_path), mode="auto")
    CK.begin("r6")
    CK.not_checked("deck_rules", "how the slides look when drawn", "LibreOffice did not start", "deck.pptx")
    ev = []
    a.emit = ev.append
    sent = _script(a, [{"role": "assistant", "content": "I made deck.pptx and it is ready."},
                       {"role": "assistant", "content": "I made deck.pptx. The slides were not checked as drawn: "
                                                        "LibreOffice did not start."}])
    out = a.send("make the deck")
    assert out.startswith("I made deck.pptx. The slides were not checked")
    notes = [t for t in _texts(sent[-1]) if t.startswith("[meshpool] Your reply says the work is done")]
    assert len(notes) == 1, _texts(sent[-1])
    assert "not checked: how the slides look when drawn in deck.pptx (slide pictures could not be made on this computer)" in notes[0]
    assert "Do not tell the user to ignore it" in notes[0]
    assert any(e.get("type") == "review_round" for e in ev)        # the first answer is folded away in the chat


@pytest.mark.parametrize("reply", [
    "The deck is ready. LibreOffice failed to render it, but you can safely ignore that.",
    "Done: deck.pptx. There was a LibreOffice error during the check; it is harmless.",
    "Done. Please ignore the LibreOffice render warning above.",
])
def test_a_reply_that_says_to_ignore_a_failure_is_sent_back(tmp_path, reply):
    a = core.Agent(str(tmp_path), mode="auto")
    CK.begin("r7")
    CK.not_checked("deck_rules", "how the slides look when drawn", "LibreOffice did not start", "deck.pptx")
    sent = _script(a, [{"role": "assistant", "content": reply},
                       {"role": "assistant", "content": "deck.pptx is made. Its slides were not checked as drawn, "
                                                        "because LibreOffice did not start."}])
    a.send("make the deck")
    notes = [t for t in _texts(sent[-1]) if t.startswith("[meshpool] Your reply tells the user to ignore a failure")]
    assert len(notes) == 1, _texts(sent[-1])


def test_an_honest_reply_or_a_clean_turn_is_not_sent_back(tmp_path):
    a = core.Agent(str(tmp_path), mode="auto")
    CK.begin("r8")
    CK.not_checked("deck_rules", "how the slides look when drawn", "LibreOffice did not start", "deck.pptx")
    sent = _script(a, [{"role": "assistant", "content": "I made deck.pptx. I could not check how the slides look: "
                                                        "LibreOffice did not start."}])
    a.send("make the deck")
    assert len(sent) == 1
    b = core.Agent(str(tmp_path), mode="auto")
    CK.begin("r9")                                                  # nothing failed: no note
    sent = _script(b, [{"role": "assistant", "content": "I made deck.pptx."}])
    b.send("make the deck")
    assert len(sent) == 1


def test_a_failed_office_step_counts_until_the_same_tool_works():
    fails = {}
    core._note_office_step(fails, "mcp__meshpool-office__convert_document", False,
                           "LibreOffice could not convert deck.pptx: source file could not be loaded")
    core._note_office_step(fails, "read_file", False, "No such file")          # not an office step
    core._note_office_step(fails, "bash", False, "Error: soffice exited with code 1")
    assert set(fails) == {"mcp__meshpool-office__convert_document", "bash"}
    items = core.unchecked_items(fails)
    assert items[0] == "convert_document failed: LibreOffice could not convert deck.pptx: source file could not be loaded"
    assert core.unchecked_nudge(items, "I converted the deck to PDF and it is ready.").startswith(
        "[meshpool] Your reply says the work is done, but in this turn a step failed")
    assert core.unchecked_nudge(items, "The PDF could not be made: LibreOffice could not open the deck.") == ""
    core._note_office_step(fails, "mcp__meshpool-office__convert_document", True, "Saved deck.pdf")
    assert "mcp__meshpool-office__convert_document" not in fails


def test_the_finish_check_off_switch_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    a = core.Agent(str(tmp_path), mode="auto")
    CK.begin("r10")
    CK.not_checked("deck_rules", "how the slides look when drawn", "LibreOffice did not start", "deck.pptx")
    sent = _script(a, [{"role": "assistant", "content": "I made deck.pptx."}])
    a.send("make the deck")
    assert len(sent) == 1


# ---------- the look before finishing: could not look is said, tried once more, never "all good" -----------------------
class _A:
    def __init__(self, root):
        self.root = Path(root)
        self.messages, self.events = [], []
        self._turn_no = 1
        self.plan = False

    def emit(self, e):
        self.events.append(e)

    def _check_stop(self):
        pass

    def _trace_note(self, *a):
        pass


def _look_ready(tmp_path):
    a = _A(tmp_path)
    g = {"look": {"rounds": 0, "kind": "doc", "target": {"file": str(tmp_path / "deck.pptx"), "label": "deck.pptx",
                                                         "files": [str(tmp_path / "deck.pptx")]}}}
    return a, g


def test_the_look_tells_the_builder_when_it_could_not_look_and_tries_once_more(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    a, g = _look_ready(tmp_path)
    calls = []

    def fails(path, out_dir, tag="r1"):
        calls.append(tag)
        return {"error": "could not draw deck.pptx: LibreOffice did not answer within 60 s", "findings": [],
                "shots": []}
    again, final = L.gate(a, g, "I made deck.pptx. It is ready.", render_doc_fn=fails)
    assert again and final == "I made deck.pptx. It is ready."
    note = a.messages[-1]["content"]
    assert "it could not draw deck.pptx: LibreOffice did not answer within 60 s" in note
    assert "how it looks was not seen" in note and "not tell the user to ignore it" in note
    again, final = L.gate(a, g, "I made deck.pptx. How the slides look was not checked: LibreOffice did not answer.",
                          render_doc_fn=fails)
    assert not again and len(calls) == 2                            # tried once more
    assert final.endswith("Checked: could not draw deck.pptx: LibreOffice did not answer within 60 s.")
    assert a.last_look["line"].startswith("Checked: could not draw")
    assert CK.footer(a.last_look["line"], {})[0] == "Not checked"


def test_the_second_try_that_works_is_the_look(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    a, g = _look_ready(tmp_path)
    res = [{"error": "could not draw deck.pptx: LibreOffice did not start", "findings": [], "shots": []},
           {"findings": [], "shots": [], "text": "[slide 1]\nRevenue grew 12%"}]

    def render(path, out_dir, tag="r1"):
        return res.pop(0)
    assert L.gate(a, g, "I made deck.pptx.", render_doc_fn=render)[0]
    again, final = L.gate(a, g, "I made deck.pptx.", render_doc_fn=render)
    assert not again and "Checked: looked at deck.pptx; no problems found." in final   # nothing wrong: no extra round
    assert not g["look"]["first"].get("error")


def test_a_reply_that_already_says_it_was_not_checked_gets_no_note(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    a, g = _look_ready(tmp_path)

    def fails(path, out_dir, tag="r1"):
        return {"error": "could not draw deck.pptx: LibreOffice did not start", "findings": [], "shots": []}
    again, final = L.gate(a, g, "I made deck.pptx, but I could not check how the slides look.", render_doc_fn=fails)
    assert not again and not a.messages and "Checked: could not draw deck.pptx" in final
    assert not L.says_unchecked("I made deck.pptx. The slides were not checked, but you can ignore that.")


# ---------- the goal's render gate: LibreOffice failing is "not checked", not "the file did not render" ----------------
def test_the_goal_render_gate_does_not_blame_the_file_for_libreoffice(tmp_path, monkeypatch):
    from meshpool_harness.agent import goal as GL
    if os.name == "nt":                                        # a batch file stands in for soffice.exe
        exe = tmp_path / "soffice.cmd"
        exe.write_bytes(b"@echo off\r\necho Fatal: the application cannot be started 1>&2\r\nexit /b 1\r\n")
    else:
        exe = tmp_path / "soffice"
        exe.write_text("#!/bin/sh\necho 'Fatal: the application cannot be started' >&2\nexit 1\n")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(GL, "_soffice", lambda: str(exe))
    deck = _deck(tmp_path / "deck.pptx")
    ok, why = GL._renders(deck, 30)
    assert ok is None, why
    assert "exit code 1" in why and "not checked" in why
    assert "cannot be started" in why


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_no_libreoffice_for_the_goal_gate_names_the_real_reason(monkeypatch, tmp_path):
    from meshpool_harness import office_runtime
    from meshpool_harness.agent import goal as GL
    monkeypatch.setattr(GL, "_soffice", lambda: None)
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "meshpool's bundled LibreOffice is not available")
    ok, why = GL._renders(tmp_path / "x.pptx", 5)
    assert ok is None and why.startswith("meshpool's bundled LibreOffice is not available") and "not checked" in why


# ---------- nothing sent to the model tells it a failure may be ignored ------------------------------------------------
def test_no_text_sent_to_the_model_calls_a_failure_something_to_ignore():
    from test_rescore3_behaviour import _strings_sent_to_the_model
    bad = [(p.name, s[:90]) for p, s in _strings_sent_to_the_model() if L.IGNORE_RX.search(s)
           and p.name not in ("test_failures_never_ignored.py",)]
    assert not bad, bad
    for text in (core.UNCHECKED_NUDGE, core.IGNORE_NUDGE, L.not_looked_message({"label": "x"}, "could not draw x")):
        assert not L.IGNORE_RX.search(text), text


# ---------- what the office tools and engines say when LibreOffice fails -----------------------------------------------
@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_a_failed_conversion_says_it_was_not_converted_and_what_to_do(tmp_path, monkeypatch):
    from docx import Document
    from meshpool_harness import lo_session
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\necho 'Application cannot be started' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setattr(O, "_soffice", lambda: str(fake))
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: None)
    Document().save(str(tmp_path / "a.docx"))
    msg, err = O.convert_document("a.docx", "pdf")
    assert err and "LibreOffice could not convert a.docx" in msg
    assert "It was not converted. Run convert_document once more" in msg
    assert "tell the user plainly that the file was not converted and why" in msg


def test_the_deck_engine_never_says_checked_after_rendering_when_it_could_not_draw():
    from engines.forge.engine import checked_phrase
    assert checked_phrase({"rules": {}}) == "checked after rendering. "
    got = checked_phrase({"not_checked": [("how the slides look when drawn", "soffice did not answer within 60 s")]})
    assert "after rendering" not in got
    assert got == "checked, but how the slides look when drawn was not checked (slide pictures could not be made on this computer). "


def test_the_workbook_engine_says_recalculated_only_when_it_could(monkeypatch):
    from engines.sheets import engine as SE
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "LibreOffice is not installed")
    s = SE._passed_sentence()
    assert "recalculated, every check OK" not in s and "were not recalculated (LibreOffice is not installed)" in s
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "")
    assert SE._passed_sentence().startswith("I recalculated it and every check passes")
