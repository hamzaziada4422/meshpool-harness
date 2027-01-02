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
    ("Deposit (EGP thousand) | 125", "Deposit in EGP million", "125"), ("Revenue (EUR m) 48.2", "Revenue", "EUR 48.2"), ("Deposit (USD 000s) | $125", "Deposit", "$125")])
def test_the_label_is_proof_in_each_form(quote, question, answer):
    from engines.research import grid as G
    assert "gives its scale" in (G._against(answer, quote, question) or "")


@pytest.mark.parametrize("quote, question, answer", [
    ("In EUR million. Earnings a share 1.25", "Earnings a share", "EUR 1.25"), ("All amounts in EGP thousand. Rent per sqm EGP 125", "Rent", "EGP 125"), ("Plan EUR thousand: ticket 12", "Ticket", "EUR 12"), ("Deposit (EGP thousand) for 12 shops | 125", "Number of shops", "12"),
    ("Growth (EUR thousand) 7%", "Growth", "7%"), ("The price is EGP 500 per thousand units", "Price", "EGP 500 per thousand units"), ("Revenue (EUR m) | 48.2", "Revenue in EUR million", "48.2"), ("EUR 48.2 million (2024: EUR 45.1 million)", "Revenue", "EUR 48.2 million (2024: EUR 45.1 million)")])
def test_where_nothing_proves_a_scale_the_answer_is_taken_as_before(quote, question, answer):
    """A wider check refused 62 of 164 right answers (1 Jan 2027). What a heading for many lines means for one figure can't be told from the words."""
    from engines.research import grid as G
    assert G._against(answer, quote, question) is None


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


@pytest.mark.parametrize("quote, answer", [
    ("Umsatz (Mio. EUR) 48", "48 Mio. EUR"), ("Umsatz (Mio. EUR) 48", "48 Millionen Euro"), ("Kaution (TEUR) 125", "125 TEUR"), ("Kaution (TEUR) 125", "125 T€"), ("Kaution (TEUR) 125", "TEUR 125"), ("Umsatz (Mrd. EUR) 3", "3 Mrd. EUR"), ("CA (M€) 48", "48 M€"),
    ("CA (Md€) 3", "3 milliards d'euros"), ("Dépôt (k€) 125", "125 k€"), ("الإيرادات (مليون جنيه) 48", "48 مليون جنيه"), ("Deposit (INR crore) 5", "INR 5 crore"), ("Deposit (EGP thousand) 125", "EGP thousand 125"), ("Deposit (EGP thousand) 125", "125, in EGP thousand"),
    ("Deposit (EGP thousand) 125", "125 (EGP thousand)"), ("Deposit (EGP thousand) 0", "EGP 0"), ("Deposit (EGP thousand) 125 in all, per shop EGP 125", "EGP 125"), ("Earnings per share (net income in EUR thousand) EUR 1.25", "EUR 1.25")])
def test_an_answer_that_gives_its_scale_in_any_language_is_taken(quote, answer):
    from engines.research import grid as G
    assert G._against(answer, quote, "Deposit") is None
