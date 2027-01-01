"""EGP 125 was taken for a deposit of EGP 125 thousand, although the words quoted name the scale, and a column calculated on with it (review, 1 Jan 2027)."""
import pytest

import build_desk as D


def _said(tmp_path, quote, question, answer, more=()):
    D.pdf(tmp_path / "lease.pdf", [[quote, D.FILLER.format(n=2)]])
    return D.office("document_grid", tmp_path, model=None, files=["lease.pdf"], questions=[question, *more],
                    answers=[{"file": "lease.pdf", "question": question, "answer": answer, "page": 1, "quote": quote}])


def test_an_amount_whose_own_label_gives_the_scale_is_refused_without_it(tmp_path):
    text, _ = _said(tmp_path, "Deposit (EGP thousand) | 125", "Deposit in EGP", "125", ["Twice: =[Deposit in EGP]*2"])
    assert "refused" in text and "gives its scale" in text and "| lease.pdf | open |" in text, text


@pytest.mark.parametrize("quote, question, answer", [
    ("All amounts in EGP thousand. Deposit 125 in cash.", "Deposit in EGP", "EGP 125"), ("In millions of euros. Sales 48.2", "What were sales?", "EUR 48.2"), ("In EUR million. Earnings a share 1.25", "Earnings a share", "EUR 1.25")])
def test_an_amount_under_a_heading_for_many_is_asked_about_and_nothing_is_worked_out_from_it(tmp_path, quote, question, answer):
    """Until 1 Jan 2027 it was refused. A figure a share under "In EUR million" is right as it stands, and nothing in the words tells the two apart."""
    text, _ = _said(tmp_path, quote, question, answer, [f"Twice: =[{question}]*2"])
    assert "refused" not in text and "Is this one in them too?" in text and "Not worked out" in text, text


def test_an_amount_in_the_scale_of_the_question_is_calculated_in_it(tmp_path):
    text, _ = _said(tmp_path, "All amounts in EGP thousand. Deposit 125 in cash.", "Deposit in EGP thousand", "EGP 125", ["Twice: =[Deposit in EGP thousand]*2"])
    assert "refused" not in text and "250 thousand" in text, text


def test_with_its_scale_it_is_taken_and_calculated_in_it(tmp_path):
    text, _ = _said(tmp_path, "Deposit (EGP thousand) | 125", "Deposit in EGP", "EGP 125 thousand", ["Twice: =[Deposit in EGP]*2"])
    assert "refused" not in text and ("250 thousand" in text or "250,000" in text), text


@pytest.mark.parametrize("quote, question, answer", [
    ("Deposit (EGP thousand) | 125", "Deposit in EGP thousand", "125"),
    ("All amounts in EGP thousand. The lease covers 12 shops.", "Number of shops", "12"),
    ("All amounts in EGP thousand. The lease covers 12 shops.", "Number of shops", "12 shops"),
    ("All amounts in EGP thousand. The rent rises by 7% a year.", "Yearly rise", "7%"),
    ("All amounts in EGP thousand. The lease ends on 31 March 2031.", "End of the lease", "31 March 2031"),
    ("The deposit is EGP 125 and it is paid in cash.", "Deposit in EGP", "EGP 125"),
    ("The town has 5 million people and the deposit is EGP 125.", "Deposit in EGP", "EGP 125")])
def test_what_is_no_amount_or_has_no_scale_is_taken_as_it_is(tmp_path, quote, question, answer):
    text, _ = _said(tmp_path, quote, question, answer)
    assert "refused" not in text and f"{answer} (page 1)" in text, text


@pytest.mark.parametrize("ar", [False, True])
def test_the_question_stands_at_the_figure_and_no_scale_is_implied(tmp_path, ar):
    """Three rows: one amount under a heading for many lines, two whose scale is known. Nothing says EGP thousand of the first, and nothing adds it to the others."""
    from openpyxl import load_workbook
    q = "قيمة التأمين بالجنيه" if ar else "Deposit in EGP"
    said = {"A.docx": ("All amounts in EGP thousand. Deposit 1,250 in cash.", "EGP 1,250"), "B.docx": ("The deposit is EGP 900,000 and it is paid in cash.", "EGP 900,000"), "C.docx": ("The deposit is EGP 125 thousand and it is paid in cash.", "EGP 125 thousand")}
    for name, (quote, _) in said.items():
        D.word(tmp_path / name, quote + " " + D.FILLER.format(n=2))
    text, bad = D.office("document_grid", tmp_path, model=None, files=list(said), questions=[q, f"{'الضعف' if ar else 'Twice'}: =[{q}]*2"],
                         answers=[{"file": n, "question": q, "answer": a, "quote": quote} for n, (quote, a) in said.items()], save_as="o.xlsx")
    assert not bad and "EGP 1,250 (in thousands?)" in text and "Is this one in them too?" in text, text
    wb = load_workbook(tmp_path / "o.xlsx")
    ws = wb["Grid"]
    rows = {ws.cell(r, 1).value: r for r in range(2, 5)}
    at = ws.cell(next(r for n, r in rows.items() if n.startswith("A")), 2)
    assert str(at.value).startswith("EGP 1,250 (") and str(at.value).endswith("؟)" if ar else "in thousands?)") and "Is this one in them too?" in at.comment.text and at.fill.fgColor.rgb.endswith("FFF2CC"), at.value
    assert ws["B1"].value == q and not any(w in str(c.value) + c.number_format for c in (ws["B1"], ws["C1"], at, ws.cell(at.row, 3)) for w in ("EGP thousand", "EGP '000", "آلاف الجنيهات"))
    assert str(ws.cell(at.row, 3).value).startswith("Not worked out")
    assert not [c.coordinate for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=") and at.coordinate in c.value.replace("$", "")]


@pytest.mark.parametrize("asked, silent", [("Deposit in EGP thousand", True), ("Deposit in EGP million", False)])
def test_a_question_in_another_scale_than_the_words_is_no_proof(asked, silent):
    from engines.research import grid as G
    assert (G._in_which_scale("1,250", "All amounts in EGP thousand. Deposit 1,250 in cash.", asked) == "") == silent
