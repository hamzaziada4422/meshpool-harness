"""Follow-up edits of a Word file the person has: exactly the change asked for, in the place asked for, with the
formatting, the pictures and everything else kept. Scripted as weak models write the calls: the find text retyped with
plain quotes, copied with Markdown marks, or running over two paragraphs."""
from __future__ import annotations

import zipfile

import pytest
from docx import Document
from docx.shared import Inches

from meshpool_harness.agent import office_mcp_server as O
from tests.edits_files import FEE, para, picture, proposal, table, texts, visible


@pytest.fixture()
def doc(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    return tmp_path / proposal(tmp_path)


def edit(doc, *ops):
    msg, err = O.edit_office_file(doc.name, list(ops))
    assert not err and "Not done" not in msg, msg
    assert visible(doc.parent) == [doc.name]                    # the file keeps its name and gets no second copy
    return msg


def marks(p, what="bold"):
    return "".join(r.text for r in p.runs if getattr(r, what))


# ---- the find text is not typed exactly as Word holds it ------------------------------------------------------------
@pytest.mark.parametrize("find, new", [
    ("We're pleased to submit this proposal.", "We are glad to send this."),                      # plain apostrophe
    ('The "phase one" work ends in March - on time.', "Phase one ends in April."),    # quotes, no-break space, dash
    ("The fee is **100 EGP** per month, billed *quarterly*.", "The fee is on request."),          # Markdown marks
    ("The fee is 100 EGP  per month,\nbilled quarterly.", "The fee is on request."),              # wrapped by the model
], ids=["apostrophe", "quotes-nbsp-dash", "markdown", "wrapped"])
def test_text_that_reads_the_same_is_found(doc, find, new):
    edit(doc, {"op": "replace_text", "find": find, "replace": new})
    assert new in texts(doc)


def test_a_find_over_two_paragraphs_is_found(doc):
    a = "We\u2019re pleased to submit this proposal."
    edit(doc, {"op": "replace_text", "find": f"{a}\n{FEE}", "replace": "In short: 100 EGP per month."})
    got = texts(doc)
    assert "In short: 100 EGP per month." in got and a not in got and FEE not in got


def test_text_the_person_added_with_track_changes_is_found(doc):
    edit(doc, {"op": "tracked_replace", "find": "Regards", "replace": "Best wishes"})
    edit(doc, {"op": "replace_text", "find": "Best wishes, Sara", "replace": "Best wishes, Omar"})
    assert "Omar" in Document(doc).paragraphs[-1]._p.xml


# ---- formatting -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("find, new, bold, italic", [
    (FEE, FEE.replace("100", "120"), "120 EGP", "quarterly"),                      # the whole sentence sent back
    ("100 EGP per month", "100 EGP per year", "100 EGP", "quarterly"),
    ("The fee is 100 EGP", "Our fee is 100 EGP", "100 EGP", "quarterly"),
], ids=["sentence", "after-the-bold", "before-the-bold"])
def test_only_the_words_that_change_are_touched(doc, find, new, bold, italic):
    edit(doc, {"op": "replace_text", "find": find, "replace": new})
    p = next(p for p in Document(doc).paragraphs if "fee is" in p.text)
    assert p.text == FEE.replace(find, new)
    assert (marks(p), marks(p, "italic")) == (bold, italic), [(r.text, r.bold, r.italic) for r in p.runs]


def test_markdown_in_the_new_text_becomes_formatting(doc):
    edit(doc, {"op": "replace_text", "find": "Regards, Sara", "replace": "**Kind regards**, Sara"})
    p = Document(doc).paragraphs[-1]
    assert p.text == "Kind regards, Sara" and marks(p) == "Kind regards"


@pytest.mark.parametrize("op", [{"op": "replace_text", "find": "Regards, Sara", "replace": "مع التحية، سارة"},
                                {"op": "append_paragraph", "text": "مع التحية، سارة"}], ids=["replaced", "added"])
def test_arabic_text_reads_from_the_right(doc, op):
    edit(doc, op)
    assert "<w:bidi" in Document(doc).paragraphs[-1]._p.xml


# ---- what is not text stays -----------------------------------------------------------------------------------------
def test_a_picture_in_the_edited_line_stays(doc):
    edit(doc, {"op": "replace_text", "find": "Logo: ", "replace": "Our logo: "})
    assert len(Document(doc).inline_shapes) == 1


def test_a_page_break_and_a_footnote_mark_in_the_edited_line_stay(doc):
    from docx.enum.text import WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d = Document(doc)
    r = d.add_paragraph().add_run("Terms apply")
    note = OxmlElement("w:footnoteReference")
    note.set(qn("w:id"), "2")
    r._r.append(note)
    r.add_break(WD_BREAK.PAGE)
    d.save(doc)
    edit(doc, {"op": "replace_text", "find": "Terms apply", "replace": "Our terms apply"})
    xml = para(doc, "Our terms")._p.xml
    assert "w:footnoteReference" in xml and 'w:type="page"' in xml


# ---- the right place ------------------------------------------------------------------------------------------------
def test_the_other_one_not_that_one(doc):
    """"Not that one, the other one": the amount stands in the text and twice in the table; `occurrence` picks one.
    Today the field is dropped without a word and all three change."""
    edit(doc, {"op": "replace_text", "find": "100 EGP", "replace": "90 EGP", "occurrence": 2})
    assert FEE in texts(doc) and table(doc)[1:] == [["Design", "90 EGP"], ["Total", "100 EGP"]]


def test_a_field_the_step_does_not_have_is_said(doc):
    """A narrowing the tool does not know ("only the table") never runs as a change of the whole document."""
    msg, err = O.edit_office_file(doc.name, [{"op": "replace_text", "find": "100 EGP", "replace": "90 EGP",
                                              "only_in_chapter": "Costs"}])
    assert FEE in texts(doc) or "only_in_chapter" in msg, msg


def test_change_the_second_paragraph(doc):
    edit(doc, {"op": "set_paragraph", "paragraph": 2, "text": "The fee is on request."})     # headings do not count
    assert texts(doc)[1:4] == ["We\u2019re pleased to submit this proposal.", "The fee is on request.",
                               "The \u201cphase one\u201d work ends in\u00a0March \u2013 on time."]


@pytest.mark.parametrize("op, before, after", [("insert_after", FEE, "The \u201cphase one\u201d"),
                                               ("insert_before", "We\u2019re pleased", "The fee is")])
def test_a_paragraph_goes_where_it_was_asked(doc, op, before, after):
    edit(doc, {"op": op, "find": "The fee is", "text": "VAT is extra."})
    got = texts(doc)
    i = got.index("VAT is extra.")
    assert got[i - 1].startswith(before) and got[i + 1].startswith(after)
    assert Document(doc).paragraphs[i].style.name == "Normal"


def test_a_deleted_paragraph_leaves_no_empty_line(doc):
    n = len(texts(doc))
    edit(doc, {"op": "replace_text", "find": "Regards, Sara", "replace": ""})
    assert len(texts(doc)) == n - 1 and texts(doc)[-1] != ""


def test_only_the_table_one_cell(doc):
    edit(doc, {"op": "set_table_cell", "table": 1, "row": 3, "column": 2, "text": "200 EGP"})
    assert table(doc) == [["Item", "Cost"], ["Design", "100 EGP"], ["Total", "200 EGP"]] and FEE in texts(doc)
    assert Document(doc).tables[0].cell(2, 1).paragraphs[0].runs[0].bold


def test_only_the_table_a_row_before_the_total(doc):
    edit(doc, {"op": "add_table_row", "table": 1, "row": 3, "values": ["Build", "50 EGP"]})
    assert table(doc)[1:] == [["Design", "100 EGP"], ["Build", "50 EGP"], ["Total", "100 EGP"]]


def test_only_the_table_a_row_is_deleted(doc):
    edit(doc, {"op": "delete_table_row", "table": 1, "row": 2})
    assert table(doc) == [["Item", "Cost"], ["Total", "100 EGP"]]


def test_use_our_logo(doc):
    """The picture is swapped where it stands, as wide as it was and in its own proportions."""
    logo = picture(doc.parent / ".logo.png", "blue", (200, 200))
    edit(doc, {"op": "replace_picture", "picture": 1, "image": logo.name})
    with zipfile.ZipFile(doc) as z:
        assert logo.read_bytes() in [z.read(n) for n in z.namelist() if n.startswith("word/media/")]
    assert len(Document(doc).inline_shapes) == 1
    s = Document(doc).inline_shapes[0]
    assert s.width == Inches(1) and abs(s.height - s.width) < 1000
    assert para(doc, "Logo")


def test_several_edits_in_one_message_all_land(doc):
    edit(doc, {"op": "replace_text", "find": "We're pleased", "replace": "We are pleased"},
         {"op": "replace_text", "find": "billed quarterly", "replace": "billed yearly"},
         {"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"})
    got = "\n".join(texts(doc))
    assert "We are pleased" in got and "billed yearly" in got and "Regards, Omar" in got
    assert marks(para(doc, "The fee")) == "100 EGP" and marks(para(doc, "The fee"), "italic") == "yearly"


# ---- true today, and to stay true -----------------------------------------------------------------------------------
def test_an_edit_leaves_the_rest_as_the_person_wrote_it(doc):
    was = texts(doc)
    edit(doc, {"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"})
    assert texts(doc)[:-1] == was[:-1] and texts(doc)[-1] == "Regards, Omar" and len(Document(doc).inline_shapes) == 1
    assert Document(doc).sections[0].header.paragraphs[0].text == "Project Falcon proposal"


def test_an_edit_that_finds_nothing_changes_nothing(doc):
    was = doc.read_bytes()
    msg, err = O.edit_office_file(doc.name, [{"op": "replace_text", "find": "Not in here", "replace": "x"}])
    assert err and "nothing was done" in msg and doc.read_bytes() == was
