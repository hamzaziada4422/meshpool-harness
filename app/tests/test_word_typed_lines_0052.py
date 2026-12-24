"""What was typed stays as typed in a Word or PDF file (item WORD, fourth review): long lines of an address, a
signature, a CV, a journey and a form's choices; titles between lists with one point; the stars of a file pattern.
No model calls."""
from __future__ import annotations

import textwrap

import pytest
from docx import Document
from test_word_lines_0052 import outline, pdf_lines, proj  # noqa: F401

from meshpool_harness import mdblocks as M
from meshpool_harness.agent import office_mcp_server as O

ADDRESS = "Ministry of Communications and Information Technology\nSmart Village, Kilometre 28, Cairo-Alexandria Desert Road\nGiza, Egypt"
TICKS = ("[ ] I will attend the meeting in person at the head office\n[ ] I will join the meeting by video from my own office\n"
         "[x] I cannot attend and appoint the chair as my proxy")

LINES = [
    ADDRESS, ADDRESS + ".",
    "Department of Civil and Environmental Engineering\nImperial College of Science, Technology and Medicine\nSouth Kensington Campus\nLondon SW7 2AZ",
    "The General Manager, Human Resources and Administration Department,\nAcme Holdings International Trading Company Limited,\nLondon SE1 2JQ",
    "The Managing Director, Harbour and Lane Property Services Limited\nSuite 1200, The Old Customs House, 45 Quay Street, Bristol BS1 4XX\n"
    "Dear Mr Khan,\nThank you for your letter of 3 March.",
    "وزارة الاتصالات وتكنولوجيا المعلومات - الإدارة المركزية\nالقرية الذكية، الكيلو 28 طريق القاهرة الإسكندرية الصحراوي\nالجيزة، مصر",
    "وزارة الاتصالات وتكنولوجيا المعلومات - الإدارة المركزية،\nالقرية الذكية، الكيلو 28 طريق القاهرة الإسكندرية الصحراوي،\nالجيزة، مصر",
    "Dr Mohamed Abdel Rahman El-Sayed, PhD, FRICS, Chartered Surveyor\nDirector of Property Services and Corporate Real Estate\nHarbour and Lane",
    "Attendees of the meeting held in the board room on 3 March\nAnna Smith, Chair of the Board and Managing Director of Acme\n"
    "Bob Jones, Finance Director and Company Secretary",
    "12 March 2025 to 14 March 2025, visit to the factory in Milan\n15 March 2025 to 18 March 2025, meeting with the bank in Zurich\n"
    "19 March 2025, flight home",
    "3 nights at the Hotel Danieli in Venice with breakfast for two\n2 nights at the Grand Hotel in Milan with breakfast for two\n1 night at the airport hotel",
    "Senior Analyst, Acme Holdings International, London\nManaged the monthly reporting for forty countries",
    "Senior Analyst, Acme Holdings International Limited, London, United Kingdom\nManaged the monthly reporting for forty countries and a team of twelve.",
    TICKS, "\n".join(TICKS.split("\n")[:2]), TICKS.replace("[ ]", "( )").replace("[x]", "( )"),
    "[ ] I will attend the meeting in person and\n[ ] I will bring a guest with me to the dinner in the evening",
    "[ ] سأحضر الاجتماع شخصياً في المقر الرئيسي للشركة بالقاهرة\n[ ] سأنضم إلى الاجتماع عبر الفيديو من مكتبي في الإسكندرية"]


@pytest.mark.parametrize("md", LINES)
def test_long_lines_that_are_no_sentence_stay_apart(md):
    assert outline(md) == md.split("\n")


@pytest.mark.parametrize("text", [ADDRESS, TICKS])
def test_word_the_pdf_and_every_edit_show_the_lines(proj, text):  # noqa: F811
    want = text.split("\n")
    assert pdf_lines(proj, text) == want
    msg, err = O.make_document(text, "m.docx")
    assert not err, msg
    assert [p.text for p in Document(str(proj / "m.docx")).paragraphs if p.text] == want
    for op in ({"op": "insert_after", "find": "To:"}, {"op": "append_paragraph"}):
        d = Document()
        d.add_paragraph("To:")
        d.save(str(proj / "a.docx"))
        msg, err = O.edit_office_file("a.docx", [{**op, "text": text}], in_place=True)
        assert not err, msg
        assert "\n".join(p.text for p in Document(str(proj / "a.docx")).paragraphs) == f"To:\n{text}"


def test_days_with_wrapped_lines_are_kept_as_typed():
    """Joining half of a block means guessing line by line: a block is wrapped as a whole or not at all."""
    md = ("12 March 2025: arrive in Milan, visit to the factory and lunch with\nthe owner\n"
          "15 March 2025: train to Zurich, meeting with the bank and the tax\nadviser")
    assert outline(md) == md.split("\n")


@pytest.mark.parametrize("text", [
    "The contract for the repair of the hall and of its roof was signed in the presence of both lawyers by Acme Holdings on Monday, "
    "and the works begin in the first week of the next month.",
    "قرر مجلس الإدارة في اجتماعه يوم الإثنين زيادة إيجار مقر الشركة في شارع التحرير بنسبة ثلاثة في المئة اعتباراً من أول يناير لأن "
    "تكاليف التدفئة والكهرباء ارتفعت كثيراً في العام الماضي وقد أُبلغ الأعضاء بذلك كتابةً ويمكنهم الاعتراض حتى نهاية شهر مارس."])
def test_a_wrapped_sentence_is_joined(text):
    assert outline("\n".join(textwrap.wrap(text, 72))) == [text]


# ---------- titles between lists ----------------------------------------------------------------------------------

TITLES = [
    "Starters\n- Soup\nMains\n- Fish\n- Lamb\nDesserts\n- Cake", "Starters\n- Soup\n- Salad\nMains\n- Fish\nDesserts\n- Cake",
    "Menu:\n- Soup\nMains\n- Fish\n- Lamb\nDesserts\n- Cake", "Acme Holdings\n- Analyst\nBeta Consulting\n- Manager\nGamma Bank\n- Director",
    "الاثنين\n- رياضة\nالثلاثاء\n- راحة\nالأربعاء\n- عمل",
    "Acme Holdings\n- Led the team that built the billing platform for forty countries and ran it for two years\nBeta Consulting\n- Manager"]


@pytest.mark.parametrize("md", TITLES)
def test_a_title_after_a_list_of_one_point_stands_at_the_margin(md):
    assert outline(md) == md.split("\n")


def test_word_has_a_paragraph_for_each_title(proj):  # noqa: F811
    msg, err = O.make_document(TITLES[0], "m.docx")
    assert not err, msg
    ps = [p for p in Document(str(proj / "m.docx")).paragraphs if p.text]
    assert [p.text for p in ps] == ["Starters", "Soup", "Mains", "Fish", "Lamb", "Desserts", "Cake"]


@pytest.mark.parametrize("md, want", [
    ("Team\n- Ann Smith\nDirector\n- Bob Jones\nManager", ["Team", "- Ann Smith", "Director", "- Bob Jones", "Manager"]),
    ("Team:\n- Ann Smith\nDirector\n- Bob Jones", ["Team:", "- Ann Smith", "Director", "- Bob Jones"]),
    ("Acme\n- Analyst\nBuilt the report\nBeta\n- Manager\nRan the team", ["Acme", "- Analyst", "Built the report", "Beta", "- Manager", "Ran the team"]),
    ("Acme\n- Led the team that built the new\nbilling platform\nBeta\n- Sold it", ["Acme", "- Led the team that built the new", "billing platform", "Beta", "- Sold it"])])
def test_a_line_at_the_margin_under_a_point_is_text_of_its_own(md, want):
    """A role under a name and a title over the next list look alike, so neither is taken into the point."""
    assert outline(md) == want


# ---------- the stars of a file pattern ---------------------------------------------------------------------------

PATTERNS = ["Search src/**/*.py and tests/**/*.js for it.", "Use **/*.py and docs/**/*.md", "docs/*.md and tests/*.js",
            "Delete *.log and *.tmp files, keep a_*_b.txt", "report_*.xlsx and data_*.csv", "**/node_modules and docs/**", "*.{js,ts} and *.py",
            "لاحظ **/*.py و docs/**/*.md", "def f(**kwargs, *args): return a**b if x else c**d"]


def test_the_stars_of_a_file_pattern_are_kept(proj):  # noqa: F811
    assert [M.plain(x) for x in PATTERNS] == PATTERNS and not any(s.bold or s.italic for x in PATTERNS for s in M.spans(x))
    assert pdf_lines(proj, "\n\n".join(PATTERNS[:2])) == PATTERNS[:2]
    d = Document()
    d.add_paragraph("Tick:")
    d.save(str(proj / "a.docx"))
    msg, err = O.edit_office_file("a.docx", [{"op": "append_paragraph", "text": PATTERNS[0]},
                                             {"op": "replace_text", "find": "Tick", "replace": "See src/**/*.py and tests/**/*.js"}], in_place=True)
    assert not err, msg
    assert [p.text for p in Document(str(proj / "a.docx")).paragraphs] == ["See src/**/*.py and tests/**/*.js:", PATTERNS[0]]


@pytest.mark.parametrize("md, thick, thin", [
    ("**/etc/hosts** is a file", ["/etc/hosts"], []), ("**src/** and **tests/**", ["src/", "tests/"], []), ("**Yes**/**No**", ["Yes", "No"], []),
    ("*either*/*or*", [], ["either", "or"]), ("**Delete *.log** and **keep *.txt**", ["Delete *.log", "keep *.txt"], []),
    ("(**Rent**, **Term**)", ["Rent", "Term"], []), ("(*a*, *b*)", [], ["a", "b"]), ("**src/**/*.py** is bold", ["src/**/*.py"], []),
    ("**.env** and *.env*", [".env"], [".env"]), ("**Files:** *.log, *.tmp", ["Files:"], [])])
def test_marks_beside_a_slash_or_a_dot_still_work(md, thick, thin):
    assert [s.text for s in M.spans(md) if s.bold] == thick and [s.text for s in M.spans(md) if s.italic] == thin
