"""A file that follows one the person has is held to that file's look, never to the house's; its figures are still checked."""
import os
import time

from engines.forge import own_layout as OL
from engines.forge.plain_budget import literals


def _deck(path, month, right=True):
    from pptx import Presentation
    from pptx.util import Inches
    pr = Presentation()
    pr.slide_width, pr.slide_height = Inches(13.33), Inches(7.5)
    for title in (f"Monthly report {month}", f"{month}: result 9.1, budget 10.5"):
        s = pr.slides.add_slide(pr.slide_layouts[6])
        s.shapes.add_textbox(Inches(0.6), Inches(0.5), Inches(12), Inches(1)).text_frame.text = title
        s.shapes.add_textbox(Inches(0.6), Inches(2), Inches(12), Inches(1)).text_frame.text = "Revenue 58.4"
    if not right:
        s.shapes.add_textbox(Inches(12), Inches(6), Inches(4), Inches(1)).text_frame.text = "off the slide"
    pr.save(str(path))
    return path


def test_next_month_s_slides_are_not_sent_back_for_the_person_s_own_layout(tmp_path):
    from engines.forge.tools import check_deck
    sent = tmp_path / "sent"
    sent.mkdir()
    old, new = _deck(sent / "October.pptx", "October"), _deck(tmp_path / "November.pptx", "November")
    for sent_files in ((), (str(old),)):          # 26 Dec 2026: our house style is asked only of decks our engine drew, so also with no file to follow
        said = check_deck(str(new), render=False, sent=sent_files)[0]
        assert "topic label" not in said and "Nothing to put right" in said


def test_what_is_new_and_wrong_is_still_told(tmp_path):
    from engines.forge.tools import check_deck
    old = _deck(tmp_path / "October.pptx", "October")
    os.utime(old, (time.time() - 99, time.time() - 99))
    new = _deck(tmp_path / "November.pptx", "November", right=False)
    said = check_deck(str(new), render=False)[0]
    assert "Slide 2, TextBox 3: it reaches 2.7in past the edge of the slide" in said and "TextBox 1" not in said
    third = _deck(tmp_path / "December.pptx", "December", right=False)           # the box stands there in the person's own file: theirs
    old = _deck(tmp_path / "sent.pptx", "October", right=False)
    said = check_deck(str(third), render=False, sent=[str(old)])[0]
    assert "past the edge" not in said and "This file follows" in said


def test_figures_are_told_whoever_made_the_file(tmp_path, monkeypatch):
    p = tmp_path / "a.pptx"
    monkeypatch.setattr(OL, "base_of", lambda *a: _deck(tmp_path / "b.pptx", "October"))
    wrong = {"rule": "P38", "check": "total", "status": "fail", "message": "Slide 2: the total is 9, its rows add to 8"}
    look = {"rule": "P20", "check": "dead_space", "status": "fail", "message": "Slide 2: 50% is empty", "slide": 2}
    res = {"failures": [wrong, look], "rules": {"P38": "fail", "P20": "fail"}}
    OL.leave_out(p, res, [], lambda q: {"failures": [dict(wrong), dict(look, message="Slide 2: 61% is empty")]})
    assert res["failures"] == [wrong] and res["rules"] == {"P38": "fail", "P20": "pass"}


def test_another_file_of_the_person_is_no_base(tmp_path):
    old = _deck(tmp_path / "other.pptx", "October")
    from pptx import Presentation
    pr = Presentation()
    pr.slides.add_slide(pr.slide_layouts[0]).shapes.title.text = "A new deck"
    pr.save(str(tmp_path / "new.pptx"))
    assert OL.base_of(tmp_path / "new.pptx", [old]) is None


def test_the_places_of_a_round_are_no_typed_figure():
    assert literals("=ROUND(A1-B2,6)") == [] and literals("=ROUND(A1*1.07,-3)") == [1.07] and literals("=ROUND(A1/7,2)") == [7]


def test_a_tab_of_typed_figures_is_the_data_itself(tmp_path):
    from openpyxl import Workbook
    from engines.forge.validate_xlsx import validate
    wb = Workbook()
    a = wb.active
    a.title = "Inputs"
    a["A1"], a["B1"] = "Rate", 0.2
    tb = wb.create_sheet("Trial balance Nov")
    for r in range(1, 12):
        tb.append([f"Account {r}", 1000 * r + 7, 13 * r])
    tb["C12"] = "=SUM(C1:C11)"
    ret = wb.create_sheet("Forecast")
    for r in range(1, 12):
        ret.append([f"Line {r}", 1000 * r + 7])
    p = tmp_path / "m.xlsx"
    wb.save(p)
    said = [f["message"] for f in validate(str(p))["failures"] if f["rule"] == "X1" and f["status"] == "fail"]
    assert len(said) == 1 and said[0].startswith("Forecast")


def test_the_edit_says_which_words_it_wrote_over(tmp_path):
    from openpyxl import Workbook, load_workbook
    from meshpool_harness.agent import office_mcp_server as OS
    wb = Workbook()
    wb.active["A18"], wb.active["B18"] = "Commentaire du client (5 lignes maximum) :", 7
    p = tmp_path / "banque.xlsx"
    wb.save(p)
    ops = [{"op": "set_cell", "cell": "A18", "value": "Solde positif en avril"}, {"op": "set_cell", "cell": "B18", "value": 8}]
    out = OS.edit_office_file(str(p), ops, in_place=True)
    out = out[0] if isinstance(out, tuple) else out
    assert 'it said "Commentaire du client (5 lignes maximum) :" before' in out and out.count("it said") == 1
    assert load_workbook(p).active["B18"].value == 8


def test_the_running_app_hands_the_check_the_files_that_were_sent(tmp_path, monkeypatch):
    """A whole turn: the notes on a message are not part of the person's words, so a check given only the words never
    found the file they sent. The call the model makes and the check at the end of the turn both get it."""
    import json
    from meshpool_harness import office_finish as OF
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_PROFILES_DEFAULTS", "none")
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")                # conftest turns it off
    (tmp_path / "sent").mkdir()
    chat = tmp_path / "chat"
    chat.mkdir()
    old = _deck(tmp_path / "sent" / "October.pptx", "October")
    tool, got, gates = "mcp__meshpool-office__check_deck", [], []

    class Servers:
        last_images = None
        def schemas(self):
            return [{"type": "function", "function": {"name": tool, "description": "Check a deck", "parameters": {
                "type": "object", "properties": {"path": {"type": "string"}}}}}]
        def builtin_tool_names(self, module):
            return set()
        def has(self, n):
            return n == tool
        def annotations(self, n):
            return {}
        def online_names(self):
            return set()
        def call(self, name, args):
            got.append(args)
            _deck(chat / "November.pptx", "November")
            return "Nothing to put right.", False

    class Gate(OF.Gate):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            gates.append(self.sent)
    monkeypatch.setattr(OF, "Gate", Gate)
    a = core.Agent(str(chat), mode="auto", profile="work", emit=lambda e: None)
    a.chat_mode, a.mcp = True, Servers()
    calls = []

    def post(base, key, body, stream):
        calls.append(1)
        m = {"role": "assistant", "content": "The November slides are done."}
        if len(calls) == 1:
            m = {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": tool, "arguments": json.dumps({"path": "November.pptx"})}}]}
        return {"choices": [{"message": m, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}}, True
    a._post = post
    a.send(f"Same for November.\n\n[The user sent a document: 'October.pptx' (30 KB). It is saved at: {old}. Its text is not inlined here]")
    assert got and got[0].get("_sent") == [str(old)]
    assert gates and [str(x) for x in gates[0]] == [str(old)]


def test_the_end_of_turn_check_holds_the_new_deck_to_the_one_that_was_sent(tmp_path):
    from meshpool_harness.office_finish import check_file
    (tmp_path / "sent").mkdir()
    chat = tmp_path / "chat"
    chat.mkdir()
    old = _deck(tmp_path / "sent" / "October.pptx", "October")
    _deck(chat / "November.pptx", "November")
    assert not check_file(chat, "November.pptx", render=False, sent=[old])["fails"]
    _deck(chat / "November.pptx", "November", right=False)                       # not in the one that was sent
    held = check_file(chat, "November.pptx", render=False, sent=[old])["fails"]
    assert [f["rule"] for f in held] == ["P1"], held


def test_a_box_past_the_edge_in_the_person_s_own_slides_is_theirs(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from meshpool_harness.agent.core import _off_slide_miss
    chat = tmp_path / "chat"
    chat.mkdir()

    def deck(path, *left):
        d = Presentation()
        s = d.slides.add_slide(d.slide_layouts[6])
        for x in left:
            s.shapes.add_textbox(Inches(x), Inches(1), Inches(3), Inches(1)).text_frame.text = "Prague"
        d.save(path)
        return path
    old = deck(tmp_path / "October.pptx", 9)
    deck(chat / "November.pptx", 9)
    assert "reach past the edge" in _off_slide_miss(chat, 0)
    assert _off_slide_miss(chat, 0, sent=[old]) == ""
    deck(chat / "November.pptx", 9, 8.5)                      # a new one is told, and only that one
    assert _off_slide_miss(chat, 0, sent=[old]).count("TextBox") == 1


def test_the_closing_line_holds_the_new_deck_to_the_one_that_was_sent(tmp_path):
    """The third place that runs the same check: it wrote "Not verified: 3 problems" under a deck the other two had passed."""
    from engines.forge.integrity import final_gate
    (tmp_path / "sent").mkdir()
    (tmp_path / "chat").mkdir()
    old = _deck(tmp_path / "sent" / "October.pptx", "October")
    new = _deck(tmp_path / "chat" / "November.pptx", "November")
    held = final_gate(new, sent=[old])
    assert held["status"] != "fail", held
    new = _deck(tmp_path / "chat" / "November.pptx", "November", right=False)
    held = final_gate(new, sent=[old])
    assert held["status"] == "fail" and "past the edge" in held["problems"][0], held


def test_text_smaller_than_in_the_person_s_own_deck_is_still_told(tmp_path):
    from pptx import Presentation
    from pptx.util import Pt
    from engines.forge.integrity import final_gate
    (tmp_path / "sent").mkdir()
    (tmp_path / "chat").mkdir()
    old = _deck(tmp_path / "sent" / "October.pptx", "October")
    new = _deck(tmp_path / "chat" / "November.pptx", "November")
    d = Presentation(str(new))
    d.slides[1].shapes[0].text_frame.paragraphs[0].runs[0].font.size = Pt(11)
    d.save(new)
    held = final_gate(new, sent=[old])
    assert held["status"] == "fail" and [p[:7] for p in held["problems"]] == ["Slide 2"], held
