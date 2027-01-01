"""Faults the standing hunt found, round 8: each test does what the person did."""
from __future__ import annotations

import docx
import pytest
from docx.oxml.ns import qn
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent import word_edit as WE


def letter(folder, *lines, name="Contract.docx"):
    d = docx.Document()
    for t in lines:
        d.add_paragraph(t)
    d.save(folder / name)
    return folder / name


def reads(f):
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in docx.Document(f).element.body.iter(qn("w:p"))]


# ---------- a tracked insertion says where it landed ----------

@pytest.mark.parametrize("first,find,new,now", [
    ("2. Term. The term is two years.", "2. Term.", "2a. Notice. Either party may leave.",
     "2. Term.2a. Notice. Either party may leave. The term is two years."),
    ("The fee is 200 per month.", "per month", " (excluding VAT)", "The fee is 200 per month (excluding VAT)."),
    ("المادة الثانية: السعر ٥٠٠ جنيه.", "المادة الثانية", " مكرر", "المادة الثانية مكرر: السعر ٥٠٠ جنيه."),
])
def test_a_tracked_insertion_inside_a_paragraph_is_shown_as_it_reads(shared, first, find, new, now):  # noqa: F811
    f = letter(shared, first, "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": find, "text": new}])
    assert not bad and reads(f) == [now, "3. Fees are EUR 500."]
    assert f"now reads {now!r}" in said and "begins with a line break" in said


@pytest.mark.parametrize("br", ["\n", "\r\n", " \n"])
def test_a_tracked_text_after_a_line_break_is_its_own_paragraph(shared, br):  # noqa: F811
    f = letter(shared, "2. Term. The term is two years.", "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "2. Term.", "text": br + "2a. Notice."}])
    assert not bad and reads(f) == ["2. Term. The term is two years.", "2a. Notice.", "3. Fees are EUR 500."]
    assert "now reads" not in said and "begins with a line break" in WE.OPS


def test_a_long_tracked_insertion_shows_both_of_its_ends(shared):  # noqa: F811
    f = letter(shared, "A" * 90 + " here. " + "B" * 90)
    said, _ = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "here.", "text": " Start" + " word" * 80 + " end."}])
    assert "here. Start word" in said and "word end. BBB" in said and len(said) < 900
