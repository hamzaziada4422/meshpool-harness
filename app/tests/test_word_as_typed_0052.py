"""Lines stay as typed in a Word or PDF file (item WORD, fifth review): an e-mail, a web address, "cc:" or a line in small
letters under a long one, a question or a title in small letters after a point; only a block that a program wrapped as a
whole is joined. A tracked change leaves a longer figure alone. No model calls."""
from __future__ import annotations

import textwrap

import pytest
from docx import Document
from test_word_lines_0052 import outline, pdf_lines, proj  # noqa: F401

from meshpool_harness import mdblocks as M
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.mdlines import wrapped

SIGNED = ("Kind regards,\nDr Sarah Johnson, Director of Property Operations\nHarbour and Lane Property Management Limited, Bristol\n"
          "sarah.johnson@harbourlane.co.uk")
FAQ = ("What does the service cost?\n- 40 pounds a month, with no joining fee\nCan I cancel at any time?\n- Yes, with one month's notice\n"
       "Who do I call?\n- The help desk")
SMALL = "to buy\n- milk\nto do\n- call mum\n- pay rent\nlater\n- sleep"

TYPED = [
    SIGNED, FAQ, SMALL,
    "Harbour and Lane Property Management Limited\n14 Quay Street, Redcliffe, Bristol, BS1 4DB, United Kingdom\nwww.harbourlane.co.uk",
    "Sarah Johnson\n12 Quay Street, Redcliffe, Bristol BS1 4DB | +44 117 496 0000\nsarah.johnson@gmail.com | linkedin.com/in/sarahjohnson",
    "Harbour and Lane Property Management Limited, Bristol\nt: +44 117 496 0000\ne: info@harbourlane.co.uk",
    "Dr Sarah Johnson, Director of Property Operations\non behalf of Harbour and Lane Property Management Limited",
    "Anna Smith, Senior Vice President for Global Operations\np.p. Bob Jones, Finance Director and Company Secretary",
    "Copy to: Bob Jones, Finance Director and Company Secretary\ncc: Dina Lee, Chair of the Audit and Risk Committee",
    "Prof. Dr. Maria Schmidt, Leiterin der Abteilung für Finanzen\nvon Humboldt Institut für Meeresforschung, Hamburg\n20095 Hamburg",
    "وتفضلوا بقبول فائق الاحترام،\nالدكتورة سارة محمد عبد الرحمن، مديرة العمليات والعقارات\nشركة المرفأ لإدارة الممتلكات المحدودة، القاهرة\nsara@marfa.com.eg",
    "Materials needed for the site visit on Monday morning, 3 March:\nhard hat, boots and a high visibility vest from the store room\n"
    "signed permit from the harbour master, with two copies of it.",
    "See our report on the harbour dredging plan and its funding at\nhttps://harbourlane.co.uk/reports/2025/dredging-plan.pdf\nor ask for a paper copy.",
    "bring the signed lease and both of the keys to the front door,\nbring the last reading of the meters for water and electricity,\n"
    "bring a bank card in the name of the tenant for the deposit.",
    "the folder is in the middle of a merge, a rebase or a revert\nthe folder has changed files that the merge would write over\n"
    "somebody else has the folder open and is at work in it;",
    "السيدة منى عبد الله فؤاد عضو مجلس الإدارة المنتدب البنك الأهلي\nالدكتورة سارة محمد عبد الرحمن مديرة العمليات بشركة المرفأ\n"
    "المهندس خالد يوسف إبراهيم أمين سر اللجنة العليا بالجامعة\nالأستاذ أحمد حسن علي رئيس قسم الحسابات بالبنك الأهلي.",
    "What is your name?\n- Ann\n- Bob\nHow old are you?\n- 30\nWhere do you live?\n- Cairo\n- Giza",
    "Q1. What is your name?\n- Ann\nQ2. What is your age?\n- 30", "The first group did well.\n- 40 percent\nThe second group did not.\n- 12 percent",
    "ما تكلفة الخدمة؟\n- 40 جنيها\nهل يمكنني الإلغاء؟\n- نعم", "Phones\n- Pixel\niPads\n- Air\neReaders\n- Kobo",
    "Agenda\n1. Welcome\n2. Budget\nAny other business\n3. Close", "(a) Rent\nPaid monthly.\n(b) Term\nFive years.\n(c) End\nThree months of notice.",
    "- One long point that was typed right up to the edge of the page\nand a line under it\n- Two"]


@pytest.mark.parametrize("md", TYPED)
def test_lines_stay_as_typed(md):
    assert outline(md) == md.split("\n")


@pytest.mark.parametrize("md", [SIGNED, FAQ, SMALL])
def test_word_the_pdf_and_every_edit_show_the_lines(proj, md):  # noqa: F811
    want = [x.removeprefix("- ") for x in md.split("\n")]
    assert [x.lstrip("\u2022\x7f ") for x in pdf_lines(proj, md)] == want
    msg, err = O.make_document(md, "m.docx")
    assert not err, msg
    ps = [p for p in Document(str(proj / "m.docx")).paragraphs if p.text]
    assert [p.text for p in ps] == want
    points = [p.text for p in ps if p._p.pPr is not None and p._p.pPr.numPr is not None or "List" in p.style.name]
    assert points == [x[2:] for x in md.split("\n") if x.startswith("- ")]
    for op in ({"op": "insert_after", "find": "To:"}, {"op": "append_paragraph"}):
        d = Document()
        d.add_paragraph("To:")
        d.save(str(proj / "a.docx"))
        msg, err = O.edit_office_file("a.docx", [{**op, "text": md}], in_place=True)
        assert not err, msg
        assert [x for p in Document(str(proj / "a.docx")).paragraphs for x in p.text.split("\n")] == ["To:", *want]


def test_the_e_mail_and_phone_under_an_arabic_name_stand_on_the_right(proj):  # noqa: F811
    msg, err = O.make_document("الدكتورة سارة محمد\nsara@marfa.com.eg\n+20 2 1234 5678\n\nann@acme.com", "m.docx")
    assert not err, msg
    ps = {p.text: p for p in Document(str(proj / "m.docx")).paragraphs if p.text}
    assert ps["sara@marfa.com.eg"].alignment == ps["+20 2 1234 5678"].alignment == 2 and ps["ann@acme.com"].alignment is None


PROSE = ("the board met in the spring and agreed that the rent of the hall would stay as it is until the end of the year, because the "
         "works on the roof were late and the tenants had been without heating for most of the winter. it asked for a report in may.")


@pytest.mark.parametrize("width, joined", [(40, False), (60, True), (75, True), (100, True), (150, False)])
def test_only_a_usual_width_counts_as_wrapped(width, joined):
    assert wrapped(textwrap.wrap(PROSE, width)) is joined


def test_one_line_of_another_kind_means_the_block_was_typed():
    rows = textwrap.wrap(PROSE, 72)
    assert wrapped(rows)
    for own in ("ann@acme.com", "www.acme.com", "Phone: 0117 496 0000", "Notes ____________", "Yes, on Monday."):
        assert not wrapped([*rows[:2], own, *rows[2:]]) and not wrapped([own, *rows]), own
    assert not wrapped(rows[:-1] + [rows[-1].rstrip(".")]) and not wrapped(rows[-2:])


@pytest.mark.parametrize("pad", ["", "  "])
def test_a_wrapped_point_is_one_point(pad):
    rows = textwrap.wrap("- " + PROSE, 72, subsequent_indent=pad)
    assert outline("\n".join([*rows, "- next"])) == ["- " + PROSE, "- next"]


def test_a_very_long_line_is_read_at_once():
    assert not wrapped(["a" * 300000, "b" * 300000, "c."])


@pytest.mark.parametrize("text", ["**/node_modules/**", "exclude: **/node_modules/** and **/dist/**"])
def test_a_folder_pattern_keeps_its_stars(text):
    assert M.plain(text) == text and not any(s.bold for s in M.spans(text))


# ---------- a tracked change and a longer figure ------------------------------------------------------------------

def changed(proj, text, **op):  # noqa: F811
    d = Document()
    d.add_paragraph(text)
    d.save(str(proj / "a.docx"))
    msg, err = O.edit_office_file("a.docx", [{"find": "5,000", **op}], in_place=True)
    p = Document(str(proj / "a.docx")).paragraphs[0]._p
    now = "".join(t.text for t in p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
    return now, msg, err


def test_a_tracked_change_leaves_a_longer_figure_alone(proj):  # noqa: F811
    text = "Rent 15,000, deposit 5,000,000, fee 5,000."
    now, msg, err = changed(proj, text, op="tracked_replace", replace="6,000")
    assert not err and now == "Rent 15,000, deposit 5,000,000, fee 6,000." and "15,000" in msg
    assert changed(proj, text, op="tracked_delete")[0] == "Rent 15,000, deposit 5,000,000, fee ."


@pytest.mark.parametrize("op", ["tracked_replace", "replace_text"])
@pytest.mark.parametrize("text", ["Rent 15,000", "Rent 5,000,000"])
def test_a_figure_only_inside_a_longer_one_is_not_changed(proj, op, text):  # noqa: F811
    now, msg, _ = changed(proj, text, op=op, replace="6,000")
    assert now == text and text[5:] in msg
    assert changed(proj, text, op=op, replace="6,000", whole_word=False)[0] == text.replace("5,000", "6,000", 1)


# a figure with a part after its point, a clause number, a time, thousands in twos or with blanks, English and Arabic:
# only the figure that was named changes, by a tracked change and by a plain one, and the answer names the others
FIGURES = [
    ("Interest is 12.5% a year. The deposit is 5%.", "5%", "6%", "Interest is 12.5% a year. The deposit is 6%.", "12.5"),
    ("The fee is 5,000.50 and the deposit 5,000.", "5,000", "6,000", "The fee is 5,000.50 and the deposit 6,000.", "5,000.50"),
    ("Clause 5.2, 1.5 million, 3.5.1 and 5, then 5.", "5", "6", "Clause 5.2, 1.5 million, 3.5.1 and 6, then 6.", "3.5.1"),
    ("As in clause 5.2. See clause 5.", "clause 5.", "clause 6.", "As in clause 5.2. See clause 6.", "5.2"),
    ("Pay 1,50,000 and 50,000", "50,000", "60,000", "Pay 1,50,000 and 60,000", "1,50,000"),
    ("USD 1.25 million and 25 million", "25 million", "30 million", "USD 1.25 million and 30 million", "1.25"),
    ("Rent 5 000 000 and fee 5 000", "5 000", "6 000", "Rent 5 000 000 and fee 6 000", "5 000 000"),
    ("At 10:30 there are 30 guests", "30", "40", "At 10:30 there are 40 guests", "10:30"),
    ("A rise of .5% on 5%", "5%", "6%", "A rise of .5% on 6%", ".5"),
    ("النسبة ٢٫٥٪ والتأمين ٥٪", "٥٪", "٦٪", "النسبة ٢٫٥٪ والتأمين ٦٪", "٢٫٥"),
]


@pytest.mark.parametrize("op", ["tracked_replace", "replace_text"])
@pytest.mark.parametrize("text,find,new,want,left", FIGURES)
def test_only_the_whole_figure_changes(proj, op, text, find, new, want, left):  # noqa: F811
    now, msg, err = changed(proj, text, op=op, find=find, replace=new)
    assert not err and now == want and repr(left) in msg


@pytest.mark.parametrize("op", ["tracked_replace", "replace_text"])
@pytest.mark.parametrize("text,find,new,want", [
    ("The fee is 5,000. Pay 5,000, then (5,000); or 5,000: now", "5,000", "6,000", "The fee is 6,000. Pay 6,000, then (6,000); or 6,000: now"),
    ("In 2024, 500 units; in 2024 300", "2024", "2025", "In 2025, 500 units; in 2025 300"),
    ("Due 31/12/2024", "2024", "2025", "Due 31/12/2025"),
    ("Total 5,000.00", ".00", "", "Total 5,000"),
    ("A rate of 12,5", ",", ".", "A rate of 12.5"),
    ("Interest is 12.5%", "12.5%", "13%", "Interest is 13%"),
])
def test_a_figure_or_mark_that_was_named_still_changes(proj, op, text, find, new, want):  # noqa: F811
    now, _, err = changed(proj, text, op=op, find=find, replace=new)
    assert not err and now == want


def test_a_slide_figure_inside_a_longer_one_is_left_alone(proj):  # noqa: F811
    from pptx import Presentation
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Margin 12.5%, tax 5%"
    prs.save(str(proj / "d.pptx"))
    msg, err = O.edit_office_file("d.pptx", [{"op": "replace_text", "find": "5%", "replace": "6%"}], in_place=True)
    assert not err and "'12.5'" in msg
    assert Presentation(str(proj / "d.pptx")).slides[0].shapes.title.text == "Margin 12.5%, tax 6%"
