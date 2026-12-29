"""What was hidden before stays hidden: cards beside other numbers, long names of keys, an address behind a drive. A large
folder does not hold up the turn."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness import prewarm as PW
from meshpool_harness import redact as R
from meshpool_harness.core.private_words import PrivateWords

VISA = ["4111 1111 1111 1111", "4111-1111-1111-1111", "4111 1111-1111 1111", "4111111111111111", "41111111 11111111"]
AMEX = ["3782 822463 10005", "3782-822463-10005"]


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


@pytest.mark.parametrize("before", ["", "1234-5678 ", "Ref 12 ", "Ref 1234-5678 ", "Ref 1234 5678 ", "20-01-02 ", "1.5 ", "Order 77 of 2026-12-29 "])
@pytest.mark.parametrize("card", VISA + AMEX)
@pytest.mark.parametrize("after", ["", " 01/27", " 123", ".", ", thanks", " 3.5"])
def test_a_card_beside_other_numbers_is_hidden(before, card, after):
    if before.endswith("5678 ") and "-" not in before and card == VISA[0]:
        pytest.skip("evenly spaced fours are a row of figures, see below")
    text = f"{before}{card}{after}"
    assert R.scrub_personal(text) == f"{before}[card]{after}"
    w = PrivateWords()
    assert w.hide(text) == f"{before}[card-1]{after}" and w.show(w.hide(text)) == text


@pytest.mark.parametrize("card", ["4111 1111 1111 1111", "4111111111111111"])
def test_a_card_in_arabic_digits_is_hidden(card):
    text = "Pay with " + card.translate(str.maketrans("0123456789", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"))
    w = PrivateWords()
    assert w.hide(text) == "Pay with [card-1]" and w.show("Pay with [card-1]") == text


@pytest.mark.parametrize("start", ["1", "0", "7", "8", "9"])
@pytest.mark.parametrize("size", [14, 15, 17, 18])
def test_a_long_number_in_one_piece_that_adds_up_is_hidden_whatever_it_begins_with(start, size):
    body = start + "0" * (size - 3) + "1"
    number = next(body + c for c in "0123456789" if R._luhn(body + c))
    assert R.scrub_personal(f"Charge to {number}") == "Charge to [card]"


def test_a_time_stamp_is_no_card():
    for size in (13, 16, 19):
        body = "17354304" + "0" * (size - 9)
        stamp = next(body + c for c in "0123456789" if R._luhn(body + c))
        assert R.scrub_personal(f"at {stamp}") == f"at {stamp}"


@pytest.mark.parametrize("year", range(2000, 2027))
def test_the_card_is_taken_whole_behind_any_year(year):
    assert PrivateWords().hide(f"Ref {year} 4111-1111-1111-1111") == f"Ref {year} [card-1]"


def test_two_cards_on_one_line_are_two():
    w = PrivateWords()
    assert w.hide("4111 1111 1111 1111 5500 0000 0000 0004") == "[card-1] [card-2]"


@pytest.mark.parametrize("card", ["8600 0000 0000 0007", "8600000000000007", "9860 0000 0000 0000", "9792 0000 0000 0003", "8171 0000 0000 0006"])
def test_national_cards_are_hidden_without_the_word_card(card):
    assert R._luhn(card.replace(" ", ""))
    assert R.scrub_personal(f"Pay with {card}") == "Pay with [card]"
    assert R.scrub_sensitive(f"Pay with {card}") == "Pay with [card]"


@pytest.mark.parametrize("text", [
    "2100 2300 2500 2700 2900 3100", "4000 4200 4400 4600 4800 5000 5200", "1200 3400 5600 7800 9000", "2021 2022 2023 2024 2025 2026",
    "1735430400000", "id 4111111111111111abc", "4111-1111-1111-1111-ab12", "0.4111111111111111"])
def test_rows_of_figures_and_long_ids_stay(text):
    assert R.scrub_personal(text) == text


def test_a_long_line_of_numbers_is_read_quickly():
    for text in ("4111 " * 40_000, "1-" * 100_000, "4" * 200_000 + "x", "4111-1111 " * 20_000):
        t = time.perf_counter()
        R.scrub_personal(text)
        assert time.perf_counter() - t < 3


@pytest.mark.parametrize("tail", [" 23 May", " 10 am", " 7/12"])
def test_the_number_after_a_phone_number_is_not_part_of_it(tail):
    w = PrivateWords()
    assert w.hide(f"Phone: +44 20 7946 0958{tail}") == f"Phone: [phone-1]{tail}"
    assert w.show("Call [phone-1]") == "Call +44 20 7946 0958"
    assert R.scrub_personal(f"Phone: +44 20 7946 0958{tail}") == f"Phone: [phone]{tail}"


@pytest.mark.parametrize("phone", ["+44 20 7946 0958", "+61 491 570 006", "+20 100 123 4567", "+33 6 12 34 56 78", "(202) 555-0142", "+61491570006"])
@pytest.mark.parametrize("after", [" 25%", " 3.5", " 3.5%", " AUD", " EGP 500", " 25% AUD", "\t12%", " | 25%", ", 25%", " $5"])
def test_a_phone_number_in_a_row_with_figures_is_hidden_and_the_figures_stay(phone, after):
    for who in ("Alice", "Phone:"):
        w = PrivateWords()
        assert w.hide(f"{who} {phone}{after}") == f"{who} [phone-1]{after}" and w.show("[phone-1]") == phone


@pytest.mark.parametrize("text", ["+12 345 678 USD", "+12 345 678.00", "+1 234 567 890.00", "growth +12.3%", "+31.6% y-o-y", "+45 000 000 EGP", "+1500000000 USD", "+25000000000 EGP"])
def test_a_signed_amount_stays(text):
    assert R.scrub_personal(text) == text


def test_a_card_of_19_digits_is_one_value():
    w = PrivateWords()
    assert w.hide("Card 6221 2600 0000 0000 126, thanks") == "Card [card-1], thanks"
    assert w.show("[card-1]") == "6221 2600 0000 0000 126"


@pytest.mark.parametrize("phone", ["+33 6 12 34 56 78", "+20 100 123 4567", "+49 30 1234 5678", "+46 70 123 45 67", "+44 20 7946 0958", "+49 30 123456 12"])
def test_a_whole_phone_number_is_one_value(phone):
    w = PrivateWords()
    assert w.hide(f"Call {phone} today") == "Call [phone-1] today" and w.show("[phone-1]") == phone


def test_an_address_behind_a_drive_is_hidden_when_its_rest_would_not_be():
    w = PrivateWords()
    sent = w.hide(r"Open C:\reports\ruser@corp.test\invoice.txt")
    assert "corp.test" not in sent and w.show(sent) == r"Open C:\reports\ruser@corp.test\invoice.txt"


@pytest.mark.parametrize("text", [r"Open \\server\share\ruser@corp.test\invoice.txt", r"Open reports\ruser@corp.test\invoice.txt"])
def test_an_address_in_a_shared_folder_is_hidden_too(text):
    w = PrivateWords()
    sent = w.hide(text)
    assert "corp.test" not in sent and w.show(sent) == text


def test_a_git_address_behind_a_written_line_break_stays():
    text = r"remote:\ngit@github.com:org/repo.git\ngit@github.com\n"
    assert PrivateWords().hide(text) == text


def test_deeply_nested_arguments_do_not_stop_the_request():
    text = '{"path": "x.json", "content": ' + "[" * 900 + "0" + "]" * 900 + "}"
    w = PrivateWords()
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(600)
    try:
        assert w.hide_arguments(text) == text and w.show_arguments(text) == text
        w.hide("robin@corp.test")
        assert w.show_arguments(text.replace("0", '"\\u005bemail-1\\u005d"')).count("robin@corp.test") == 1
    finally:
        sys.setrecursionlimit(limit)


def test_only_cards_and_social_security_numbers_leaves_a_folder_name_alone(monkeypatch):
    text = r"Open C:\work\robin@corp.test\info.txt"
    assert PrivateWords("sensitive").hide(text) == text


@pytest.mark.parametrize("name", ["CREDENTIAL_" + "X" * 101, "X" * 300 + "_TOKEN", "API_KEY_" + "Y" * 400, "MY_KEY"])
def test_a_long_name_of_a_key_does_not_show_its_value(name):
    value = "zq81mmv02kfh7731"
    assert value not in C.redact_secrets(f"{name}={value}")
    if "CREDENTIAL" not in name and name != "MY_KEY":
        assert value not in R.redact(f"{name}={value}")


@pytest.mark.parametrize("text", ["KEY" * 60_000, "token" * 60_000, "a.b-" * 60_000, "TOKEN" + " " * 100_000])
def test_a_long_word_is_read_quickly(text):
    for f in (C.redact_secrets, R.redact):
        t = time.perf_counter()
        f(text)
        assert time.perf_counter() - t < 3


def test_one_named_file_among_thousands_is_found_quickly(tmp_path, monkeypatch):
    names = [tmp_path / f"report{i}.pdf" for i in range(10_000)]
    monkeypatch.setattr(Path, "glob", lambda self, pat: iter(names) if pat == "*.pdf" else iter(()))
    names[0].write_bytes(b"%PDF")
    real = Path.stat
    monkeypatch.setattr(Path, "stat", lambda self, **k: real(names[0], **k))
    t = time.perf_counter()
    assert PW.candidates([], tmp_path, "Build a DCF from report0.pdf") == [names[0]]
    assert PW.candidates([], tmp_path, "Build a DCF. " + "The notes name no file at all. " * 7_000) == []
    assert time.perf_counter() - t < 8


@pytest.mark.parametrize("name, said", [("Q3 final.v2.pdf", "use q3_final.v2.pdf"), ("metrics.pdf", "the metrics file"), ("a&b report.pdf", "open A&B-report.pdf"),
                                        ("\u062a\u0642\u0631\u064a\u0631.pdf", "\u0627\u0641\u062a\u062d \u062a\u0642\u0631\u064a\u0631.pdf")])
def test_a_named_file_is_still_found(tmp_path, name, said):
    (tmp_path / name).write_bytes(b"%PDF")
    assert PW.candidates([], tmp_path, said) == [tmp_path / name]
