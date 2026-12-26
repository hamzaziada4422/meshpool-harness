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
    alone = check_deck(str(new), render=False)[0]
    assert "to put right" in alone and "topic label" in alone
    said = check_deck(str(new), render=False, words=f"Same for November.\n\n[The user sent a document: 'October.pptx' (30 KB). It is saved at: {old}. Its text is not inlined]")[0]
    assert "topic label" not in said and "This file follows October.pptx" in said


def test_what_is_new_and_wrong_is_still_told(tmp_path):
    from engines.forge.tools import check_deck
    old = _deck(tmp_path / "October.pptx", "October")
    os.utime(old, (time.time() - 99, time.time() - 99))
    new = _deck(tmp_path / "November.pptx", "November", right=False)
    said = check_deck(str(new), render=False)[0]
    assert "This file follows October.pptx" in said and "Slide 2" in said and "ut right" in said


def test_figures_are_told_whoever_made_the_file(tmp_path, monkeypatch):
    p = tmp_path / "a.pptx"
    monkeypatch.setattr(OL, "base_of", lambda *a: _deck(tmp_path / "b.pptx", "October"))
    wrong = {"rule": "P38", "check": "total", "status": "fail", "message": "Slide 2: the total is 9, its rows add to 8"}
    look = {"rule": "P20", "check": "dead_space", "status": "fail", "message": "Slide 2: 50% is empty", "slide": 2}
    res = {"failures": [wrong, look], "rules": {"P38": "fail", "P20": "fail"}}
    OL.leave_out(p, res, "", lambda q: {"failures": [dict(wrong), dict(look, message="Slide 2: 61% is empty")]})
    assert res["failures"] == [wrong] and res["rules"] == {"P38": "fail", "P20": "pass"}


def test_another_file_of_the_person_is_no_base(tmp_path):
    old = _deck(tmp_path / "other.pptx", "October")
    from pptx import Presentation
    pr = Presentation()
    pr.slides.add_slide(pr.slide_layouts[0]).shapes.title.text = "A new deck"
    pr.save(str(tmp_path / "new.pptx"))
    assert OL.base_of(tmp_path / "new.pptx", f"saved at: {old}. It is") is None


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
