"""EGP 125 was taken for a deposit of EGP 125 thousand, although the words quoted name the scale, and a column calculated on with it (review, 1 Jan 2027)."""
import pytest

import build_desk as D


def _said(tmp_path, quote, question, answer, more=()):
    D.pdf(tmp_path / "lease.pdf", [[quote, D.FILLER.format(n=2)]])
    return D.office("document_grid", tmp_path, model=None, files=["lease.pdf"], questions=[question, *more],
                    answers=[{"file": "lease.pdf", "question": question, "answer": answer, "page": 1, "quote": quote}])


@pytest.mark.parametrize("quote, question, answer", [
    ("Deposit (EGP thousand) | 125", "Deposit in EGP", "125"),
    ("All amounts in EGP thousand. Deposit 125 in cash.", "Deposit in EGP", "EGP 125"),
    ("All amounts in EGP thousand. Deposit 125 in cash.", "Deposit in EGP thousand", "EGP 125"),
    ("In millions of euros. Sales 48.2", "What were sales?", "EUR 48.2")])
def test_an_amount_without_the_scale_of_its_quote_is_refused(tmp_path, quote, question, answer):
    text, _ = _said(tmp_path, quote, question, answer, [f"Twice: =[{question}]*2"])
    assert "refused" in text and "leaves out the scale" in text and "| lease.pdf | open |" in text, text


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
