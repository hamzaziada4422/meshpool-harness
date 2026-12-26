"""Nothing about how a page was made goes on it, in its notes, its sources or the file's properties. Seen on a real deck: notes that
opened with "Cut from the slide to fit:", and a source line that pointed to a slide of an earlier deck of the same work."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.util import Inches

from engines.forge import engine as E
from engines.forge import fit as FT
from engines.forge import truth as T
from engines.forge.common import load_rules
from engines.forge.render import render

OLD = [{"archetype": "bar_takeaway", "layout": "chart", "title": "Meridian Foods grew every year", "takeaway": {"text": "Growth holds"}, "bullets": [{"text": "Prices rose"}],
        "chart": {"kind": "column", "unit": "$m", "categories": ["2023", "2024", "2025"], "series": [{"name": "Revenue", "values": [210, 228, 247]}]},
        "source": {"text": src}} for src in ("Meridian Foods annual report 2025", "Harbour Bank term sheet; Meridian Foods annual report 2025")]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    d = tmp_path_factory.mktemp("job")
    render(OLD, str(d / "Meridian board deck.pptx"))
    (d / "lenders.csv").write_text("Lender,Share\nHarbour Bank,60\nNorth Bank,40\n")
    p = Presentation()                                              # a deck somebody else made is a source like any other file
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Management presentation"
    p.save(str(d / "Management presentation.pptx"))
    return d


def test_what_was_cut_to_fit_is_kept_in_the_record_and_not_in_the_notes(tmp_path):
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "North leads the group"
    box = s.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(6), Inches(2))
    box.text_frame.word_wrap = True
    box.text_frame.text = " ".join(f"Sentence {i} explains the plan and what it costs in 2025." for i in range(12))
    s.notes_slide.notes_text_frame.text = "Open with the plan."
    f = tmp_path / "a.pptx"
    p.save(str(f))
    done = FT.apply(str(f), [{"rule": "P5", "check": "autogrow_off_slide", "status": "fail", "slide": 1, "shape": box.name}], load_rules())
    now = Presentation(str(f)).slides[0]
    left = next(sh for sh in now.shapes if sh.name == box.name).text_frame.text
    assert "Sentence 11" not in left and any("Sentence 11 explains" in d for d in done)
    assert now.notes_slide.notes_text_frame.text == "Open with the plan."


def test_text_that_overlaps_to_the_end_is_kept_in_the_record_too(tmp_path):
    """The last step of the layout pass and "less on this slide" had labels of their own ("Moved off the slide so nothing overlaps:")."""
    from engines.forge import lighten, settle
    assert not hasattr(settle, "NOTE_HEAD") and not hasattr(FT, "NOTE_HEAD")
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    s.notes_slide.notes_text_frame.text = "Open with the plan."
    lighten._to_notes(s, ["Rents rose in the south."])
    assert s.notes_slide.notes_text_frame.text == "Open with the plan.\n\nRents rose in the south."


def test_an_earlier_version_of_the_work_is_told_apart_from_the_files_given(folder):
    brief = E._brief("Make the deck again with the new price", str(folder), None)
    heads = [ln for ln in brief.split("\n") if ln.startswith("--- ")]
    assert [h for h in heads if T.EARLIER in h] == [f"--- Meridian board deck.pptx ({T.EARLIER}) ---"] and len(heads) == 3


@pytest.mark.parametrize("said, want", [
    ("Meridian board deck.pptx, slide 1", "Meridian Foods annual report 2025"),                 # what that slide itself was drawn from
    ("Meridian board deck, slide 2", "Harbour Bank term sheet; Meridian Foods annual report 2025"),
    ("Slide 1 of the previous deck", "Meridian Foods annual report 2025"),
    ("Meridian board deck", "Meridian Foods annual report 2025; Harbour Bank term sheet"),
    ("lenders.csv; Meridian board deck, slide 1", "lenders.csv; Meridian Foods annual report 2025"),
    ("Management presentation.pptx, slide 1", "Management presentation.pptx, slide 1"),         # given by the user: a source
    ("Harbour Bank term sheet", "Harbour Bank term sheet"), ("lenders.csv", "lenders.csv")])
def test_a_source_line_never_points_to_an_earlier_version(folder, said, want):
    brief = E._brief("Make the deck again with the new price", str(folder), None)
    slides = [{"title": "x", "source": {"text": said, "prov": ["F1"]}}, {"title": "y", "parts": [{"source": said}]}]
    T.right_sources(slides, brief, [])
    assert slides[0]["source"]["text"] == want and slides[1]["parts"][0]["source"] == want


@pytest.mark.parametrize("said, want", [
    ("Meridian board deck.xlsx", "Meridian board deck.xlsx"), ("Meridian board deck.xlsx, sheet P&L", "Meridian board deck.xlsx, sheet P&L"),
    ("Meridian board deck", "Meridian board deck"), ("Meridian board deck model, December 2025", "Meridian board deck model, December 2025"),
    ("Meridian board deck.pptx", "Meridian Foods annual report 2025; Harbour Bank term sheet"), ("Meridian board deck, slide 1", "Meridian Foods annual report 2025")])
def test_a_file_of_the_person_with_the_name_of_the_deck_stays_the_source(folder, tmp_path, said, want):
    """The deck was named after the workbook it came from, and the workbook's own name was taken for the deck's."""
    import shutil
    from openpyxl import Workbook
    shutil.copy(folder / "Meridian board deck.pptx", tmp_path)
    wb = Workbook()
    wb.active.append(["Year", "Meridian board deck model, December 2025"])
    wb.save(str(tmp_path / "Meridian board deck.xlsx"))
    slides = [{"title": "x", "source": {"text": said, "prov": ["F1"]}}]
    T.right_sources(slides, E._brief("Make the deck again", str(tmp_path), None), [])
    assert slides[0]["source"]["text"] == want


def test_with_no_source_of_its_own_the_earlier_version_is_still_none(tmp_path):
    render([{k: v for k, v in OLD[0].items() if k != "source"}], str(tmp_path / "Plan.pptx"))
    slides = [{"title": "x", "source": {"text": "Plan.pptx, slide 1"}}]
    T.right_sources(slides, E._brief("Again", str(tmp_path), None), [])
    assert "source" not in slides[0]


def test_the_writer_is_told_that_the_reader_has_only_this_file():
    from engines.forge.build import SLIDE_SHAPE
    assert "earlier version" in SLIDE_SHAPE and "how it was made" in SLIDE_SHAPE


def test_the_files_properties_say_nothing_of_the_app(folder):
    cp = Presentation(str(folder / "Meridian board deck.pptx")).core_properties
    said = " ".join(str(getattr(cp, k) or "") for k in ("title", "subject", "comments", "keywords", "category", "author", "last_modified_by", "content_status")).lower()
    assert not any(w in said for w in ("meshpool", "forge", "python", "draft", "generated"))
