"""Lines ended on purpose in a Word or PDF file (item WORD, third review): a title between two lists, the titles of a
contract, a CV's jobs and a form's lines stay on their own line and each list counts as typed; a text that was only
wrapped is joined; the stars of a power are kept. No model calls."""
from __future__ import annotations

import textwrap

import pytest
from docx import Document

from meshpool_harness import mdblocks as M
from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture(autouse=True)
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


def outline(md):
    """The lines a reader sees, each item with its sign; what is under an item is set in."""
    def one(bs, pad=""):
        out = []
        for b in bs:
            if b.kind == "list":
                for i in b.items:
                    first, *more = i.blocks[0].lines
                    out += [f"{pad}{M.sign(i.number, b.mark) if b.ordered else '-'} {first}", *(f"{pad}  {x}" for x in more)]
                    out += one(i.blocks[1:], pad + "  ")
            else:
                out += [pad + x for x in (b.lines or [b.text])]
        return out
    return one(M.read(md)[0])


def pdf_lines(proj, md):
    from pypdf import PdfReader
    msg, err = O.make_pdf(md, "m.pdf")
    assert not err, msg
    return [" ".join(x.split()) for pg in PdfReader(str(proj / "m.pdf")).pages for x in pg.extract_text().splitlines() if x.strip()]


# ---------- a title between two lists -----------------------------------------------------------------------------

LISTS = [
    "**Day 1**\n1. Arrive\n2. Dinner\n**Day 2**\n1. Museum\n2. Beach",
    "Question 1: Capital of France?\nA) London\nB) Paris\nC) Rome\nQuestion 2: What is 2+2?\nA) Three\nB) Four",
    "Q1. Which month?\na) May\nb) June\nQ2. Which day?\na) Monday\nb) Friday",
    "Landlord duties:\n1. Repair\n2. Insure\nTenant duties:\n1. Pay\n2. Clean",
    "Landlord duties:\n(a) Repair\n(b) Insure\nTenant duties:\n(a) Pay\n(b) Clean",
    "Morning\n1. Wash\n2. Eat\nEvening\n1. Read\n2. Sleep",
    "Day 1\n1. Arrive\nDay 2\n1. Museum\n2. Beach",
    "**The landlord must:**\n- Repair\n- Insure\n**The tenant must:**\n- Pay\n- Clean",
    "Morning\n- Wash\n- Eat\nEvening\n- Read\n- Sleep",
    "واجبات المؤجر:\n1. الصيانة\n2. التأمين\nواجبات المستأجر:\n1. الدفع\n2. النظافة",
    "**Part one**\n1. Arrive\n2. Dinner\n**Part two**\n3. Museum\n4. Beach",
    "1. Repair the roof and the gutters of the house at the cost of the landlord in full\n"
    "2. Insure the house against fire and flood for its full value with a good insurer\nTenant duties\n1. Pay",
    "1. One\n2. Two\n1. One again\n2. Two again",
    "1. One\n2. Two\nThat is all."]


@pytest.mark.parametrize("md", LISTS)
def test_a_title_between_two_lists_stands_alone_and_the_next_list_counts_as_typed(md):
    assert outline(md) == md.split("\n")


@pytest.mark.parametrize("md", [LISTS[1], LISTS[3], LISTS[4]])
def test_the_pdf_shows_each_answer_with_its_own_letter(proj, md):
    assert pdf_lines(proj, md) == md.split("\n")


def test_word_starts_a_new_count_under_each_title(proj):
    msg, err = O.make_document(LISTS[0], "m.docx")
    assert not err, msg
    ps = [p for p in Document(str(proj / "m.docx")).paragraphs if p.text]
    assert [p.text for p in ps] == ["Day 1", "Arrive", "Dinner", "Day 2", "Museum", "Beach"]
    nums = [p._p.pPr.numPr.numId.val if p._p.pPr is not None and p._p.pPr.numPr is not None else None for p in ps]
    assert nums[1] == nums[2] and nums[4] == nums[5] and nums[1] != nums[4] and nums[0] is nums[3] is None


def test_an_insert_keeps_the_title_too(proj):
    d = Document()
    d.add_paragraph("Plan of the trip")
    d.save(str(proj / "a.docx"))
    msg, err = O.edit_office_file("a.docx", [{"op": "insert_after", "find": "Plan of the trip", "text": LISTS[0]}], in_place=True)
    assert not err, msg
    assert [p.text for p in Document(str(proj / "a.docx")).paragraphs] == ["Plan of the trip", "Day 1", "Arrive", "Dinner", "Day 2", "Museum", "Beach"]


@pytest.mark.parametrize("md, want", [
    ("1. Budget\nThe budget was approved.\n2. Hall\nThe hall is booked.", ["1. Budget", "The budget was approved.", "2. Hall", "The hall is booked."]),
    ("Team:\n- Ann Smith\nDirector\n- Bob Jones\nManager", ["Team:", "- Ann Smith", "Director", "- Bob Jones", "Manager"]),
    ("1. Name three rivers.\nAnswer:\n2. Name two seas.\nAnswer:", ["1. Name three rivers.", "Answer:", "2. Name two seas.", "Answer:"]),
    ("2. Rent\nThe tenant pays:\n(a) x\n(b) y\n3. Term", ["2. Rent", "The tenant pays:", "(a) x", "(b) y", "3. Term"]),
    ("1. The tenant must pay the rent on the first day of each month to the\nlandlord in cash, or by a transfer to the account that is named in the\n"
     "schedule to this lease.\n2. End",
     ["1. The tenant must pay the rent on the first day of each month to the landlord in cash, or by a transfer to the account that is named in the "
      "schedule to this lease.", "2. End"]),
    ("- Soup\n  Served with bread.\n- Fish", ["- Soup", "  Served with bread.", "- Fish"]),
    ("1. Clean\n1. Wash\n1. Dry", ["1. Clean", "2. Wash", "3. Dry"])])
def test_a_line_of_an_item_stays_in_it_when_it_is_set_in_or_wrapped(md, want):
    """A line typed at the margin is text of its own, as it was typed: guessing took questions and titles into the point."""
    assert outline(md) == want


# ---------- separate lines and wrapped ones -----------------------------------------------------------------------

@pytest.mark.parametrize("md", [
    "Article 1. Definitions\nThe Landlord means Acme Holdings Limited of 12 Quay Street, Bristol, and its successors.\nArticle 2. Rent\n"
    "The rent is 5,000 per month, payable in advance on the first day of each month of the term.\nArticle 3. Term\nThe term is five years.",
    "Clause 1 - Scope\nThe supplier shall deliver the goods listed in the order to the address given by the buyer\nClause 2 - Price\n"
    "The price is fixed for the whole of the term and includes delivery to the buyer.",
    "المادة 1. التعريفات\nالمؤجر هو شركة أكمي القابضة المحدودة ومقرها ١٢ شارع التحرير بالقاهرة ومن يخلفها في الحقوق.\nالمادة 2. الإيجار\n"
    "الإيجار خمسة آلاف جنيه شهرياً تدفع مقدماً في اليوم الأول من كل شهر طوال مدة العقد.",
    "EXPERIENCE\nSenior Analyst at Acme Holdings International Limited, London, United Kingdom, 2019 to 2024\n"
    "Analyst at Beta Consulting Group, Bristol, United Kingdom, from March 2015 to June 2019\nEDUCATION\n"
    "BSc Economics with Finance, University of Bristol, first class honours, 2012 to 2015",
    "09:00 Welcome and introductions by the chair of the board of directors\n"
    "09:30 Budget and accounts for the year, with questions from the members\n10:15 Break",
    "Name of the applicant as shown on the passport: ______________________\n"
    "Address of the applicant, with the post code: _________________________\n"
    "Signature of the applicant or of the legal guardian: _________________",
    "Name of the applicant as shown on the passport (block letters): Ann Smith of Bristol\n"
    "Address of the applicant, with the post code and the country: 12 Quay Street",
    "The board agreed the following points at its meeting in the hall on Monday:\n"
    "\u2705 The budget for the next year was approved as it had been proposed by the chair\n"
    "\u2705 The hall is to be repainted before the summer party in the first week of June",
    "We hold these truths to be self-evident, that all men are created equal.\n"
    "They are endowed by their Creator with certain unalienable Rights and duties."])
def test_lines_ended_on_purpose_stay_apart(md):
    assert outline(md) == md.split("\n")


WRAPPED = [
    "We met Mr Khan and the team from Acme Holdings at the plant in Leeds last week. They showed us the new line, which has run since "
    "May 2024 at about 3.5 million units a year. The meeting began at 10:15 on the first day and at 9:30 on the second. As set out in "
    "Article 2. Rent and Clause 4 - Price of the contract, Acme pays for the repairs.",
    "Der Vorstand hat in seiner Sitzung am Montag beschlossen, dass die Miete für die Räume der Gesellschaft in der Hauptstraße ab dem "
    "ersten Januar um drei Prozent steigt, weil die Kosten für Heizung und Strom im letzten Jahr stark gestiegen sind.",
    "قرر مجلس الإدارة في اجتماعه يوم الإثنين زيادة إيجار مقر الشركة في شارع التحرير بنسبة ثلاثة في المئة اعتباراً من أول يناير لأن "
    "تكاليف التدفئة والكهرباء ارتفعت كثيراً في العام الماضي، وقد أُبلغ الأعضاء بذلك كتابةً ويمكنهم الاعتراض حتى نهاية شهر مارس."]


@pytest.mark.parametrize("text", WRAPPED)
@pytest.mark.parametrize("width", [72, 75, 80])
def test_a_wrapped_text_is_one_paragraph_again(text, width):
    assert outline("\n".join(textwrap.wrap(text, width))) == [text]


# ---------- powers ------------------------------------------------------------------------------------------------

POWERS = ["x**2 + y**2 = z**2", "A = P*(1 + r)**n and B = 3*x**2 + 2*x", "2**n + 3**n", "(1 + r)**years and (1 + g)**years", "x**-1 + y**-1",
          "e**x and x**0.5 + y**0.5", "rate**2, time**2", "س**٢ + ص**٢", "=A1*(1+$B$2)*C3 and total = qty * price*(1 - d)"]


def test_the_stars_of_a_power_are_kept(proj):
    assert [M.plain(x) for x in POWERS] == POWERS and not any(s.bold or s.italic for x in POWERS for s in M.spans(x))
    assert pdf_lines(proj, "\n\n".join(POWERS[:2])) == POWERS[:2]


@pytest.mark.parametrize("md, bold", [
    ("un**believ**able", ["believ"]), ("ال**عقد**ية و**المستأجر** يدفع", ["عقد", "المستأجر"]), ("(note)**important** text", ["important"]),
    ("**Area = x**2**", ["Area = x**2"]), ("**x**2 + y**2 = z**2**", ["x**2 + y**2 = z**2"]), ("x**2 and **bold**", ["bold"]),
    ("**a** x**2 y **b**", ["a", "b"]), ("**Total**2 and **b** x", ["Total", "b"]), ("**Label:**text", ["Label:"]), ("a**b**", ["b"])])
def test_bold_text_is_still_bold(md, bold):
    assert [s.text for s in M.spans(md) if s.bold] == bold


@pytest.mark.parametrize("new, shown, bold", [("x**2 + y**2 and __x__", "x**2 + y**2 and __x__", []), ("a **bold** word", "a bold word", ["bold"])])
def test_a_replacement_keeps_its_powers(proj, new, shown, bold):
    d = Document()
    d.add_paragraph("Intro here")
    d.save(str(proj / "a.docx"))
    msg, err = O.edit_office_file("a.docx", [{"op": "replace_text", "find": "here", "replace": new}], in_place=True)
    assert not err, msg
    p = Document(str(proj / "a.docx")).paragraphs[0]
    assert p.text == f"Intro {shown}" and [r.text for r in p.runs if r.bold] == bold
