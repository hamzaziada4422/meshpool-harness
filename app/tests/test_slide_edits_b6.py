"""B6: a deck the person brings is edited slide by slide with edit_office_file. "Change the title of slide 3 in
Board.pptx" had no way to happen: revise_slides said the deck "was not built by meshpool's slides engine in this chat",
and edit_office_file knew two things for PowerPoint, replace text everywhere and set notes. Both also wrote every slide
of the deck again.

The decks here are not this engine's (foreign_decks.py): 4:3 and a client's own master, groups inside groups, charts,
a merged table, links between slides, sections, a hidden slide, Arabic. Slides, rows and columns count from 1. In
every test the slides that were not named stay byte for byte the same, with their charts, pictures, notes and layouts,
and the package has nothing PowerPoint would repair (`same`)."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))

import foreign_decks as F  # noqa: E402

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import mcp as M  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    p = tmp_path / "proj"
    p.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(p))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


@pytest.fixture()
def board(tmp_path):
    return F.board(tmp_path / "proj" / "Board.pptx")


@pytest.fixture()
def acme(tmp_path):
    return F.odd_master(tmp_path / "proj" / "ACME.pptx")


@pytest.fixture()
def arabic(tmp_path):
    return F.arabic(tmp_path / "proj" / "Arabic.pptx")


def edit(deck, *ops, fails=False) -> str:
    msg, err = O.edit_office_file(deck.name, list(ops))
    assert bool(err) is fails, msg
    if not fails:
        assert "Not done" not in msg and "(edited)" not in msg, msg
    return msg


def slides(deck) -> list:
    return list(Presentation(str(deck)).slides)


def shape(slide, name, shapes=None):
    for s in shapes if shapes is not None else slide.shapes:
        if s.name == name:
            return s
        if hasattr(s, "shapes"):
            hit = shape(slide, name, s.shapes)
            if hit is not None:
                return hit
    return None


def words(slide) -> list[str]:
    """Every paragraph of a slide's own XML, groups and tables included."""
    return [t for p in slide._element.iter(qn("a:p")) if (t := "".join(r.text or "" for r in p.iter(qn("a:t"))).strip())]


def same(before: list, deck, changed=(), order=None):
    """Every slide but `changed` (numbers in the deck as it is now) is byte for byte the slide it was. `order` says
    which old slide each place holds now (None: a new one)."""
    now = F.slide_bytes(deck)
    order = order or list(range(1, len(before) + 1))
    assert len(now) == len(order), f"{len(now)} slides, not {len(order)}"
    bad = {n: [k or "the slide" for k in set(before[o - 1]) | set(now[n - 1]) if before[o - 1].get(k) != now[n - 1].get(k)]
           for n, o in enumerate(order, 1) if o and n not in changed and before[o - 1] != now[n - 1]}
    assert not bad, f"slides nobody asked to change were written again: {bad}"
    assert F.problems(deck) == []


def book(chart) -> list[list]:
    ws = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)).active
    return [list(r) for r in ws.iter_rows(values_only=True)]


# ------------------------------------------------------------------------------ the two operations there are today

def test_notes_on_one_slide_leave_the_other_slides_as_they_were(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_notes", "slide": 2, "text": "Pause here."})
    assert slides(board)[1].notes_slide.notes_text_frame.text == "Pause here."
    same(b, board, changed=[2])


def test_first_notes_on_a_slide_leave_the_other_slides_as_they_were(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_notes", "slide": 4, "text": "Suez had two strikes."})
    assert slides(board)[3].notes_slide.notes_text_frame.text == "Suez had two strikes."
    same(b, board, changed=[4])


def test_text_replaced_everywhere_leaves_slides_without_it_as_they_were(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "replace_text", "find": "Output", "replace": "Tonnage"})        # on slides 4 and 6
    assert "Tonnage by plant" in words(slides(board)[3])
    same(b, board, changed=[4, 6])


@pytest.mark.parametrize("where", [{"slides": [6]}, {"slide": 6}])
def test_text_is_replaced_on_the_named_slides_only(board, where):
    b = F.slide_bytes(board)
    msg = edit(board, {"op": "replace_text", "find": "Output", "replace": "Tonnage", **where})
    s = slides(board)
    assert "Tonnage is tonnes shipped, not tonnes made." in words(s[5]) and "Output by plant" in words(s[3]), msg
    same(b, board, changed=[6])


def test_a_longer_word_on_another_slide_does_not_stop_a_replace_on_this_one(board):
    edit(board, {"op": "replace_text", "slides": [3], "find": "plan", "replace": "budget"})      # slide 4: "plants"
    assert slides(board)[2].shapes.title.text == "Revenue passed budget in Q3"


def test_a_charts_own_words_are_found_too(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "replace_text", "slides": [3], "find": "USD million", "replace": "EUR million"})
    assert shape(slides(board)[2], "Revenue chart").chart.chart_title.text_frame.text == "EUR million"
    same(b, board, changed=[3])


# ------------------------------------------------------------------------------ titles and text

def test_set_title(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_title", "slide": 3, "text": "Revenue beat plan by 6%"})
    assert slides(board)[2].shapes.title.text == "Revenue beat plan by 6%"
    same(b, board, changed=[3])


def test_set_title_on_a_slide_whose_title_is_a_plain_text_box(board, acme):
    edit(board, {"op": "set_title", "slide": 6, "text": "Appendix: method"})
    s = slides(board)[5]
    assert words(s) == ["Appendix: method", "Output is tonnes shipped, not tonnes made."]       # no second title
    r = shape(s, "TextBox 1").text_frame.paragraphs[0].runs[0]
    assert r.font.size == Pt(28) and r.font.bold and s._element.get("show") == "0"
    b = F.slide_bytes(acme)
    edit(acme, {"op": "set_title", "slide": 3, "text": "Three origins"})
    assert words(slides(acme)[2]) == ["Three origins", "Ethiopia, Yemen and Brazil"]
    same(b, acme, changed=[3])


def test_text_of_a_shape_inside_a_group(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_shape_text", "slide": 5, "shape": "Step box 2", "text": "Pilot"})
    s = slides(board)[4]
    assert words(s)[1:4] == ["Tender", "Pilot", "Sign"]
    same(b, board, changed=[5])


def test_text_of_a_shape_keeps_its_levels_and_formats(board):
    body = slides(board)[1].placeholders[1].name
    edit(board, {"op": "set_shape_text", "slide": 2, "shape": body,
                 "text": "Air freight: up 9%\nOne carrier came back\nContracts end in June"})
    tf = slides(board)[1].placeholders[1].text_frame
    assert [p.text for p in tf.paragraphs] == ["Air freight: up 9%", "One carrier came back", "Contracts end in June"]
    assert [p.level for p in tf.paragraphs] == [0, 1, 0]


def test_a_shape_that_is_not_there_is_answered_with_the_ones_that_are(board):
    raw = board.read_bytes()
    msg = edit(board, {"op": "set_shape_text", "slide": 5, "shape": "Box 9", "text": "x"}, fails=True)
    assert "Step box 2" in msg and "slide 5" in msg, msg
    assert board.read_bytes() == raw


def test_format_text_touches_only_the_words_named(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "format_text", "slide": 2, "find": "18%", "bold": True, "color": "003366", "size": 24})
    p = slides(board)[1].placeholders[1].text_frame.paragraphs[0]
    assert p.text == "Freight: up 18% since January"
    got = {r.text: r for r in p.runs}
    assert got["18%"].font.bold and got["18%"].font.size == Pt(24) and got["18%"].font.color.rgb == RGBColor(0, 0x33, 0x66)
    assert got["Freight: "].font.color.rgb == RGBColor(0xC0, 0x20, 0x20) and got["up "].font.size is None
    same(b, board, changed=[2])


def test_format_a_whole_shape(acme):
    edit(acme, {"op": "format_text", "slide": 3, "shape": "Body", "italic": True, "size": 20, "font": "Verdana"})
    s = slides(acme)[2]
    r = shape(s, "Body").text_frame.paragraphs[0].runs[0]
    assert r.font.italic and r.font.size == Pt(20) and r.font.name == "Verdana"
    assert shape(s, "Headline").text_frame.paragraphs[0].runs[0].font.name is None


# ------------------------------------------------------------------------------ tables, charts, pictures

def test_one_table_cell(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_table_cell", "slide": 4, "row": 4, "col": 2, "text": "371"})
    t = shape(slides(board)[3], "Plants").table
    assert [c.text for c in t.rows[3].cells] == ["Suez", "371", "400"]
    r = t.cell(3, 1).text_frame.paragraphs[0].runs[0]
    assert r.font.color.rgb == RGBColor(0xC0, 0x20, 0x20) and r.font.size == Pt(13)
    assert t.cell(0, 0).span_width == 3
    same(b, board, changed=[4])


def test_a_table_cell_that_is_not_there_changes_nothing(board):
    raw = board.read_bytes()
    msg = edit(board, {"op": "set_table_cell", "slide": 4, "row": 9, "col": 2, "text": "1"}, fails=True)
    assert "4 rows" in msg and "3 columns" in msg, msg
    assert board.read_bytes() == raw


def test_a_right_to_left_table_cell(arabic):
    b = F.slide_bytes(arabic)
    edit(arabic, {"op": "set_table_cell", "slide": 2, "row": 3, "col": 2, "text": "٣٧١"})
    g = shape(slides(arabic)[1], "جدول")
    assert g.table.cell(2, 1).text == "٣٧١" and g._element.graphic.graphicData.tbl.tblPr.get("rtl") == "1"
    assert g.table.cell(2, 1).text_frame.paragraphs[0]._p.pPr.get("rtl") == "1"
    same(b, arabic, changed=[2])


def test_a_cell_of_a_table_the_kit_wrote_from_the_right_is_counted_as_it_is_read(arabic):
    """The reader shows the name of the row as column 1, and the kit writes it last. Column 2 of 3 is the same either way, 1 and 3 are not."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"))
    from deck import Deck
    from engines.forge import read_through
    from engines.review import asked_for, together
    from meshpool_harness.docread import extract
    from meshpool_harness.ui import page_words
    d = Deck(rtl=True)
    p = d.page("باعت ليدز أقل من العام الماضي", source="الحسابات 2026")
    p.table(p.body, [["الموقع", "2025", "2026"], ["ليدز", "4.1", "3.2"], ["هال", "5.0", "5.6"]])
    kit = arabic.parent / "Kit.pptx"
    d.save(kit)
    edit(kit, {"op": "set_table_cell", "slide": 1, "row": 2, "col": 3, "text": "3.3"}, {"op": "set_table_cell", "slide": 1, "row": 3, "col": 1, "text": "يورك"})
    assert "| ليدز | 4.1 | 3.3 |" in extract(str(kit)) and "| يورك | 5.0 | 5.6 |" in extract(str(kit))
    want = [["الموقع", "2025", "2026"], ["ليدز", "4.1", "3.3"], ["يورك", "5.0", "5.6"]]
    assert asked_for._read(kit)[1] == [want] and [t for _, t in together.load(kit).tables] == [want]
    assert "ليدز | 4.1 | 3.3" in repr(read_through.pages(kit))
    assert "ليدز, 4.1, 3.3" in page_words._lines(next(s for s in Presentation(str(kit)).slides[0].shapes if s.has_table))


@pytest.mark.parametrize("new,names_stay", [
    ({"Debt": [12, 5.5, 5.2, 4.8], "Limit 5.0": [5.0] * 4}, False), ({"Debt": [6, 5.5, 5.2, 4.8], "Limit 4.0": [4.0] * 4}, False), ({"Debt": [6, 5.4, 5.1, 4.7], "Limit 5.0": [5.0] * 4}, True)],
    ids=["a higher bar", "another limit", "the same height"])
def test_new_figures_in_a_chart_of_the_kit_are_not_cut_off_and_no_old_name_stays(board, new, names_stay):
    """The kit sets the top of the axis and writes "Limit 5.0" beside its line. A bar of 12 ended at 6.4, and the name stood where the line had been."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"))
    from deck import Deck
    d = Deck()
    p = d.page("Debt stays above the limit for two years more", source="Accounts 2026")
    p.bars(p.body, ["2023", "2024", "2025", "2026"], {"Debt": [6, 5.5, 5.2, 4.8], "Limit": [5.0] * 4}, title="Debt, EUR m")
    kit = board.parent / "Kit.pptx"
    d.save(kit)
    edit(kit, {"op": "set_chart_data", "slide": 1, "series": new})
    slide = slides(kit)[0]
    chart = next(s.chart for s in slide.shapes if s.has_chart)
    top = chart.value_axis.maximum_scale
    assert top is None or top >= max(new["Debt"])
    assert ("Names" in [s.name for s in slide.shapes]) is names_stay and chart.has_legend is not names_stay
    assert [s.name for plot in chart.plots for s in plot.series] == list(new)


def test_chart_data_changes_in_the_chart_and_in_its_workbook(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "set_chart_data", "slide": 3, "categories": ["Q1", "Q2", "Q3", "Q4"],
                 "series": {"Actual": [4.1, 4.6, 5.3, 5.9], "Plan": [4.0, 4.7, 5.0, 5.5]}})
    ch = shape(slides(board)[2], "Revenue chart").chart
    assert list(ch.plots[0].categories) == ["Q1", "Q2", "Q3", "Q4"]
    assert [list(s.values) for s in ch.plots[0].series] == [[4.1, 4.6, 5.3, 5.9], [4.0, 4.7, 5.0, 5.5]]
    assert book(ch)[4] == ["Q4", 5.9, 5.5]                                    # "Edit data" in PowerPoint shows the same
    assert ch.plots[0].series[0].format.fill.fore_color.rgb == RGBColor(0x11, 0x55, 0x99)
    assert ch.chart_title.text_frame.text == "USD million"
    same(b, board, changed=[3])


def test_the_named_one_of_two_charts(board):
    b = F.slide_bytes(board)
    msg = edit(board, {"op": "set_chart_data", "slide": 7, "categories": ["Retail", "Trade"],
                       "series": {"Share": [0.6, 0.4]}}, fails=True)
    assert "Shops" in msg and "Share" in msg, msg                             # which one is asked, never guessed
    edit(board, {"op": "set_chart_data", "slide": 7, "shape": "Shops", "series": {"Shops": [[1, 9], [3, 2]]}})
    s = slides(board)[6]
    assert list(shape(s, "Shops").chart.plots[0].series[0].values) == [9, 2]
    assert list(shape(s, "Share").chart.plots[0].series[0].values) == [0.7, 0.3]
    same(b, board, changed=[7])


def test_a_picture_is_swapped_in_its_place_and_not_stretched(board):
    (board.parent / "new.png").write_bytes(F.png((0, 90, 200), 60, 60))
    b = F.slide_bytes(board)
    old = shape(slides(board)[2], "Plant photo")
    edit(board, {"op": "swap_picture", "slide": 3, "shape": "Plant photo", "image": "new.png"})
    new = shape(slides(board)[2], "Plant photo")
    assert new.image.blob == (board.parent / "new.png").read_bytes()
    shown = (new.width / (1 - new.crop_left - new.crop_right)) / (new.height / (1 - new.crop_top - new.crop_bottom))
    assert abs(shown - 1) < 0.02                                              # the square picture is drawn square
    assert new.left >= old.left - 2 and new.left + new.width <= old.left + old.width + 2
    assert new.top >= old.top - 2 and new.top + new.height <= old.top + old.height + 2
    same(b, board, changed=[3])


def test_a_picture_is_added(board, acme):
    for d, n in ((board, 2), (acme, 1)):
        (d.parent / "logo.png").write_bytes(F.png((0, 90, 200), 80, 40))
        b = F.slide_bytes(d)
        edit(d, {"op": "add_picture", "slide": n, "image": "logo.png", "left_in": 7.5, "top_in": 0.3, "width_in": 1.2})
        p = next(s for s in slides(d)[n - 1].shapes if s._element.tag == qn("p:pic"))
        assert (p.left, p.width) == (Inches(7.5), Inches(1.2)) and abs(p.width / p.height - 2) < 0.01
        same(b, d, changed=[n])


def test_a_picture_from_outside_the_folder_is_not_read(board, tmp_path):
    (tmp_path / "private.png").write_bytes(F.png())
    raw = board.read_bytes()
    msg = edit(board, {"op": "add_picture", "slide": 2, "image": str(tmp_path / "private.png")}, fails=True)
    assert "outside the project" in msg and board.read_bytes() == raw, msg


# ------------------------------------------------------------------------------ slides: add, delete, duplicate, move

def test_a_slide_is_added_on_the_decks_own_layout(board, acme):
    b = F.slide_bytes(board)
    edit(board, {"op": "add_slide", "after": 2, "layout": "Title and Content", "title": "Next: the tender",
                 "body": ["Offers by 12 May", "Award in June"]})
    s = slides(board)[2]
    assert s.shapes.title.text == "Next: the tender" and s.slide_layout.name == "Title and Content"
    assert [p.text for p in s.placeholders[1].text_frame.paragraphs] == ["Offers by 12 May", "Award in June"]
    same(b, board, changed=[3], order=[1, 2, None, 3, 4, 5, 6, 7])
    b = F.slide_bytes(acme)
    edit(acme, {"op": "add_slide", "layout": "ACME Headline", "title": "Thank you"})                # at the end
    s = slides(acme)[3]
    assert s.shapes.title.text == "Thank you" and s.slide_layout.name == "ACME Headline"
    assert s.shapes.title.width == Inches(2.6)                                # the client's narrow title, inherited
    same(b, acme, changed=[4], order=[1, 2, 3, None])


def test_a_layout_the_deck_does_not_have_is_answered_with_its_own(acme):
    msg = edit(acme, {"op": "add_slide", "layout": "Agenda", "title": "x"}, fails=True)
    assert "ACME Headline" in msg and "ACME Two up" in msg, msg


def test_a_slide_is_deleted_whole(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "delete_slide", "slide": 2})
    assert not any(b"Suez route" in v or b"carriers left" in v for v in F.package(board).values())   # nor its notes
    same(b, board, order=[1, 3, 4, 5, 6, 7])


def test_a_deleted_slide_that_another_slide_links_to(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "delete_slide", "slide": 3})                           # slide 5 says "See the revenue chart"
    assert not any(b"Revenue passed plan" in v for v in F.package(board).values())
    same(b, board, changed=[4], order=[1, 2, 4, 5, 6, 7])
    assert "See the revenue chart" in words(slides(board)[3])


def test_the_only_slide_is_not_deleted(tmp_path):
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "One"
    prs.save(str(tmp_path / "proj" / "One.pptx"))
    msg = edit(tmp_path / "proj" / "One.pptx", {"op": "delete_slide", "slide": 1}, fails=True)
    assert "only slide" in msg, msg


def test_a_duplicate_has_its_own_chart_picture_and_notes(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "duplicate_slide", "slide": 3})
    same(b, board, changed=[4], order=[1, 2, 3, None, 4, 5, 6, 7])
    one, two = slides(board)[2:4]
    assert words(one) == words(two)
    c1, c2 = shape(one, "Revenue chart").chart, shape(two, "Revenue chart").chart
    assert c1.part.partname != c2.part.partname
    assert c1.part.chart_workbook.xlsx_part.partname != c2.part.chart_workbook.xlsx_part.partname
    b = F.slide_bytes(board)
    edit(board, {"op": "set_chart_data", "slide": 4, "categories": ["Q1"], "series": {"Actual": [9], "Plan": [8]}})
    assert list(shape(slides(board)[2], "Revenue chart").chart.plots[0].series[0].values) == [4.1, 4.6, 5.3]
    same(b, board, changed=[4])
    edit(board, {"op": "duplicate_slide", "slide": 2})                        # a slide with notes
    edit(board, {"op": "set_notes", "slide": 3, "text": "Only on the copy."})
    assert slides(board)[1].notes_slide.notes_text_frame.text == "Say why the carriers left."


def test_a_slide_is_moved(board):
    b = F.slide_bytes(board)
    edit(board, {"op": "move_slide", "slide": 7, "to": 2})
    same(b, board, order=[1, 7, 2, 3, 4, 5, 6])
    edit(board, {"op": "move_slide", "slide": 1, "to": 7})
    same(b, board, order=[7, 2, 3, 4, 5, 6, 1])


def test_the_layout_of_a_slide_is_changed_and_its_words_stay(board, acme):
    b = F.slide_bytes(board)
    was = words(slides(board)[1])
    edit(board, {"op": "set_layout", "slide": 2, "layout": "Two Content"})
    s = slides(board)[1]
    assert s.slide_layout.name == "Two Content" and [w for w in words(s) if w in was] == was
    same(b, board, changed=[2])
    b = F.slide_bytes(acme)
    edit(acme, {"op": "set_layout", "slide": 1, "layout": "ACME Two up"})
    s = slides(acme)[0]
    assert s.slide_layout.name == "ACME Two up" and words(s) == ["Coffee is sold by the cup", "A kilo makes 120 cups"]
    same(b, acme, changed=[1])


# ------------------------------------------------------------------------------ translate, several steps, errors

def test_a_deck_is_translated_where_it_stands(board):
    texts = {"Board update": "تحديث مجلس الإدارة", "Tender": "المناقصة", "Tanta": "طنطا", "USD million": "مليون دولار",
             "Freight: up 18% since January": "الشحن: ارتفع 18% منذ يناير", "Say why the carriers left.": "اذكر سبب الرحيل."}
    b = F.slide_bytes(board)
    msg, err = O.edit_office_file(board.name, [{"op": "translate", "language": "ar", "texts": texts}])
    assert not err, msg
    s = slides(board)
    assert s[0].shapes.title.text == texts["Board update"]
    assert s[0].shapes.title.text_frame.paragraphs[0]._p.pPr.get("rtl") == "1"            # reads right to left
    assert texts["Freight: up 18% since January"] in words(s[1]) and texts["Tender"] in words(s[4])
    assert shape(s[3], "Plants").table.cell(2, 0).text == "طنطا" and shape(s[3], "Plants").table.cell(2, 1).text == "410"
    assert shape(s[2], "Revenue chart").chart.chart_title.text_frame.text == "مليون دولار"
    assert s[1].notes_slide.notes_text_frame.text == "اذكر سبب الرحيل."
    assert "Third quarter 2026" in msg, msg                                  # words with no translation are named
    same(b, board, changed=[1, 2, 3, 4, 5])


def test_an_arabic_deck_is_translated_to_english_and_reads_left_to_right(arabic):
    b = F.slide_bytes(arabic)
    O.edit_office_file(arabic.name, [{"op": "translate", "language": "en", "slides": [1],
                                      "texts": {"نتائج الربع الثالث": "Third quarter results",
                                                "ارتفعت المبيعات بنسبة 12%": "Sales rose 12%",
                                                "شركة Edita تتصدر السوق": "Edita leads the market"}}])
    s = slides(arabic)[0]
    assert words(s) == ["Third quarter results", "Sales rose 12%", "Edita leads the market"]
    assert not any(p.get("rtl") == "1" for p in s._element.iter(qn("a:pPr")))
    same(b, arabic, changed=[1])


def test_a_table_the_kit_wrote_from_the_right_is_turned_back_for_english(tmp_path, arabic):
    """The deck kit writes the columns of an Arabic table from the right and sets no mark, so a translation has to turn them."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"))
    from deck import Deck
    d = Deck(rtl=True)
    p = d.page("باعت ليدز أقل من العام الماضي", source="الحسابات 2026")
    p.table(p.body, [["الموقع", "المبيعات"], ["ليدز", "3.2"], ["هال", "5.6"]])
    d.save(arabic.parent / "Kit.pptx")
    texts = {"الموقع": "Site", "المبيعات": "Sales", "ليدز": "Leeds", "هال": "Hull", "باعت ليدز أقل من العام الماضي": "Leeds sold less than last year"}
    O.edit_office_file("Kit.pptx", [{"op": "translate", "language": "en", "texts": texts}])
    table = next(x for x in slides(arabic.parent / "Kit.pptx")[0].shapes if x.has_table)
    assert table.name == "Table" and table._element.graphic.graphicData.tbl.tblPr.get("rtl") != "1"
    assert [[c.text for c in r.cells] for r in table.table.rows] == [["Site", "Sales"], ["Leeds", "3.2"], ["Hull", "5.6"]]


def _kit_deck(folder, rtl=True):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"))
    from deck import Deck
    d = Deck(rtl=rtl)
    say = (lambda ar, en: ar) if rtl else (lambda ar, en: en)
    p = d.page(say("باعت ليدز أقل من العام الماضي", "Leeds sold less than last year"), source="2026")
    p.table(p.body, [[say("الموقع", "Site"), "2025", "2026"], [say("ليدز", "Leeds"), "4.1", "3.2"], [say("هال", "Hull"), "5.0", "5.6"]])
    p = d.page(say("الانتقال ينتهي في مارس", "The move ends in March"), source="2026")
    p.plan(p.body, {say("المواقع", "Sites"): [(say("نقل المخزون", "Move the stock"), say("يناير", "January"), say("مارس", "March"), "Ada"),
                                              (say("توقيع العقد", "Sign the lease"), say("يناير", "January"), say("فبراير", "February"), "Sam")]})
    d.save(folder / "Kit.pptx")
    return folder / "Kit.pptx"


def test_the_reader_warns_where_the_kit_turned_the_columns_and_a_cell_is_set_as_it_is_read(board):
    """The guide sent an edit of an Arabic deck to python-pptx, where cell(1, 2) of | ليدز | 4.1 | 3.2 | is the name of the row."""
    kit = _kit_deck(board.parent)
    text, _ = O._read_document_now(str(kit))
    assert text.startswith("(A table of this deck is stored with its columns from the right") and "edit_office_file, set_table_cell" in text and "| ليدز | 4.1 | 3.2 |" in text
    edit(kit, {"op": "set_table_cell", "slide": 1, "row": 2, "col": 3, "text": "3.3"}, {"op": "set_table_cell", "slide": 2, "row": 3, "col": 2, "text": "نقل الأرشيف"})
    text, _ = O._read_document_now(str(kit))
    assert "| ليدز | 4.1 | 3.3 |" in text and "| نقل الأرشيف | Sam |" in text             # the plan is read from its first column too
    for other in (board, _kit_deck(board.parent, rtl=False)):
        assert "stored with its columns" not in O._read_document_now(str(other))[0]


@pytest.mark.parametrize("rtl", [True, False])
def test_the_bars_of_a_translated_plan_stay_over_their_months(board, rtl):
    """The bars are shapes over the table. Its columns changed places without them."""
    kit = _kit_deck(board.parent, rtl)
    def grid():
        return next(x for x in slides(kit)[1].shapes if x.has_table)
    was = grid()
    column = [was.table.cell(i, len(was.table.columns) - 2 if rtl else 1).text for i in range(len(was.table.rows))]
    edit(kit, {"op": "translate", "slides": [2], "language": "en" if rtl else "ar", "texts": {"نقل المخزون": "Move the stock"} if rtl else {"Move the stock": "نقل المخزون"}})
    now = grid()
    assert now.name == was.name and now.table._tbl.tblPr.get("rtl") in (None, "0")
    got = [now.table.cell(i, len(now.table.columns) - 2 if rtl else 1).text for i in range(len(now.table.rows))]
    assert [g == c for g, c in zip(got, column)].count(False) == 1 and ("Move the stock" if rtl else "نقل المخزون") in got


def test_each_step_sees_the_deck_as_the_last_one_left_it(board):
    b = F.slide_bytes(board)
    msg, err = O.edit_office_file(board.name, [
        {"op": "delete_slide", "slide": 2}, {"op": "set_title", "slide": 2, "text": "Revenue is up"},
        {"op": "set_title", "slide": 40, "text": "nowhere"}, {"op": "move_slide", "slide": 6, "to": 1}])
    assert not err and "no slide 40" in msg and "has 6" in msg, msg            # one wrong step costs only itself
    s = slides(board)
    assert s[0].shapes.title.text == "Price and volume" and s[2].shapes.title.text == "Revenue is up"
    same(b, board, changed=[3], order=[7, 1, 3, 4, 5, 6])


def test_the_model_is_told_what_it_can_do_to_a_slide():
    d = json.dumps(O.TOOLS["edit_office_file"][1:3])        # its description (400 characters at most) and its fields
    assert "PowerPoint" in d, d
    for op in ("set_title", "set_shape_text", "format_text", "set_table_cell", "set_chart_data", "swap_picture",
               "add_picture", "add_slide", "delete_slide", "duplicate_slide", "move_slide", "set_layout", "translate"):
        assert op in d, op


def test_the_approval_card_says_which_slide(board):
    title, lines = core.office_card("edit_office_file", {"path": "Board.pptx", "operations": [
        {"op": "set_title", "slide": 3, "text": "Revenue beat plan"}, {"op": "delete_slide", "slide": 2}]}, board.parent)
    text = "\n".join([title, *lines])
    assert "slide 3" in text and "Revenue beat plan" in text and "elete slide 2" in text, text


# ------------------------------------------------------------------------------ one slide drawn again; Undo

def test_one_slide_of_a_foreign_deck_is_redesigned_in_its_place(tmp_path, acme, monkeypatch):
    """revise_slides on a deck the engine did not build: the slide is built from its own words and put back in the
    deck's own master. It said to add a slide and "remove the old slide", which no tool could do."""
    from engines.forge import engine as E
    monkeypatch.delenv("MH_CHECKPOINT_ROOT", raising=False)
    job, seen = tmp_path / "jobs" / "j1-slides", []

    def build(brief, workdir, n, **kw):
        start = Path(E.os.environ.get("FORGE_START_FROM") or "/nowhere") / "slides.json"
        seen.append(str(brief) + (start.read_text() if start.is_file() else ""))
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Redrawn"
        prs.save(str(Path(workdir) / "deck.pptx"))
        (Path(workdir) / "slides.json").write_text(json.dumps([{"title": "Redrawn"}]))
        (Path(workdir) / "qa.json").write_text('{"unresolved": {}}')
        return {"pptx": str(Path(workdir) / "deck.pptx"), "calls": 0, "rounds": 0, "rules": {}, "not_checked": [],
                "unresolved": {}, "review": None, "panel": {"status": "off"}}
    job.mkdir(parents=True)
    monkeypatch.setattr("engines.forge.build.build", build)
    b = F.slide_bytes(acme)
    r = E.revise_deck("Make slide 1 more visual", str(acme), workdir=str(job), task_id="t", root=str(acme.parent),
                      slides_given="1")
    assert r["ok"], r["answer"]
    assert seen and "A kilo makes 120 cups" in seen[0]                        # built from what the slide says
    prs = Presentation(str(acme))
    assert "Redrawn" in words(prs.slides[0]) and len(prs.slide_masters) == 1
    assert prs.slides[0].slide_layout.name.startswith("ACME")
    same(b, acme, changed=[1])


def test_slides_the_engine_adds_or_swaps_leave_the_others_as_they_were(board, tmp_path):
    """add_slides and the redesign of one slide go through engines/forge/merge.py: it wrote every slide of the deck
    again, and the deck's sections did not know the new slide."""
    from engines.forge import merge
    new = Presentation()
    new.slides.add_slide(new.slide_layouts[5]).shapes.title.text = "New"
    new.save(str(tmp_path / "new.pptx"))
    b = F.slide_bytes(board)
    merge.append(str(board), str(tmp_path / "new.pptx"), str(tmp_path / "added.pptx"))
    same(b, tmp_path / "added.pptx", order=[1, 2, 3, 4, 5, 6, 7, None])
    merge.replace(str(board), str(tmp_path / "new.pptx"), str(tmp_path / "swapped.pptx"), {2: 1})
    same(b, tmp_path / "swapped.pptx", changed=[2])


@pytest.fixture()
def office(tmp_path, monkeypatch):
    """The real office server in its own process, as the app runs it."""
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    C.ensure_home()
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"meshpool-office": {
        "command": sys.executable, "args": ["-m", "meshpool_harness.agent.office_mcp_server"],
        "env": {"PYTHONPATH": str(Path(__file__).resolve().parents[1]), "MESHPOOL_HOME": str(tmp_path / "home"),
                "MESHPOOL_PROJECT": str(tmp_path / "proj"), "PYTHONDONTWRITEBYTECODE": "1"}}}}))
    m = M.Manager(roots=[str(tmp_path / "proj")], path=cfg).start(timeout=60, use_health=False)
    tool = next((t["function"]["name"] for t in m.schemas() if t["function"]["name"].endswith("edit_office_file")), None)
    assert tool, m.status()
    yield m, tool
    m.close()


def test_undo_puts_the_deck_back_byte_for_byte(board, office, tmp_path, monkeypatch):
    """The whole turn: a scripted model changes slide 3 and deletes slide 2, the person allows it, then Undo."""
    m, tool = office
    raw = board.read_bytes()
    args = {"path": "Board.pptx", "operations": [{"op": "set_title", "slide": 3, "text": "Revenue beat plan by 6%"},
                                                 {"op": "delete_slide", "slide": 2}]}
    replies = [{"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]}]

    def post(self_, base, key, body, stream):
        nxt = replies.pop(0) if replies else {"role": "assistant", "content": "Done."}
        return {"choices": [{"message": nxt, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}}, False
    monkeypatch.setattr(core.Agent, "_post", post)
    a = core.Agent(str(board.parent), mcp=m, emit=lambda e: None, mode="ask", approve=lambda *x, **k: ("yes", ""))
    cp = Checkpoints(str(board.parent), tmp_path / "store", mode="journal")
    a.checkpoint = cp
    ask = "Change the title of slide 3 in Board.pptx to Revenue beat plan by 6% and delete slide 2"
    cp.begin_turn(ask, 1, 0)
    a.send(ask)
    cp.end_turn()
    s = slides(board)
    assert len(s) == 6 and s[1].shapes.title.text == "Revenue beat plan by 6%"
    r = cp.revert_to_before(1)
    assert board.read_bytes() == raw and r["restored"] == ["Board.pptx"], r


def test_two_named_slides_of_a_deck_without_a_run_are_both_rebuilt(tmp_path, board, monkeypatch):
    from engines.forge import engine as E
    monkeypatch.delenv("MH_CHECKPOINT_ROOT", raising=False)
    job, seen = tmp_path / "jobs" / "j1-slides", []

    def build(brief, workdir, n, **kw):
        seen.append((str(brief), n))
        prs = Presentation()
        for i in range(n):
            prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"Redrawn {i + 1}"
        prs.save(str(Path(workdir) / "deck.pptx"))
        (Path(workdir) / "slides.json").write_text(json.dumps([{"title": "Redrawn"}] * n))
        (Path(workdir) / "qa.json").write_text('{"unresolved": {}}')
        return {"pptx": str(Path(workdir) / "deck.pptx"), "calls": 0, "rounds": 0, "rules": {}, "not_checked": [],
                "unresolved": {}, "review": None, "panel": {"status": "off"}}
    job.mkdir(parents=True)
    monkeypatch.setattr("engines.forge.build.build", build)
    b = F.slide_bytes(board)
    r = E.revise_deck("compare value for each on slide 2 and on slide 3", str(board), workdir=str(job), task_id="t",
                      root=str(board.parent))
    assert r["ok"], r["answer"]
    brief, n = seen[0]
    assert n == 2 and "Two carriers left the Suez route" in brief and "Q3 5.3" in brief       # words and chart figures
    s = slides(board)
    assert [s[1].shapes.title.text, s[2].shapes.title.text] == ["Redrawn 1", "Redrawn 2"]
    assert "remove the old" not in r["answer"]
    same(b, board, changed=[2, 3])
