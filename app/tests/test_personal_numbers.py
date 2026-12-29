"""Tests for personal-number redaction edge cases and diagnostics._clean."""
import time

import pytest

from meshpool_harness import config as C
from meshpool_harness import diagnostics as DG
from meshpool_harness.core import private_words as PW
from meshpool_harness.redact import HIDDEN, redact, scrub_personal


def test_unbroken_international_phone_is_hidden_and_signed_figures_stay():
    """A plus sign and 10 to 15 unbroken digits is a phone number unless money or a decimal follows."""
    for phone in ("+12025550142", "+1234567890", "+123456789012345"):
        assert scrub_personal(f"Call {phone}.") == "Call [phone]."
        w = PW.PrivateWords()
        hidden = w.hide(f"Call {phone}.")
        assert hidden == "Call [phone-1]."
        assert w.show(hidden) == f"Call {phone}."

    keep = (
        "+1500",
        "+12.3%",
        "+1,234,567",
        "+1500000 USD",
        "+12025550142 USD",
        "+12025550142.50",
        "+12025550142.50 USD",
        "+123456789",
        "+1234567890123456",
    )
    for text in keep:
        assert scrub_personal(text) == text
        assert PW.PrivateWords().hide(text) == text


@pytest.mark.parametrize("cue", [
    "phone:", "Tel.", "TELEPHONE", "Mobile -", "cell", "Call us at", "Fax:", "WhatsApp:", "contact:",
    "\u0647\u0627\u062a\u0641:", "\u062c\u0648\u0627\u0644", "\u0645\u0648\u0628\u0627\u064a\u0644:",
    "\u062a\u0644\u064a\u0641\u0648\u0646:", "\u0648\u0627\u062a\u0633\u0627\u0628:",
])
def test_us_phone_with_cue_word_on_own_line_is_hidden_near_figure_rows(cue):
    """A phone word right before a 10-digit space-separated number overrides table-row detection."""
    text = f"Q1 100 200 300\n{cue} 202 555 0142\nQ2 400 500 600"
    assert scrub_personal(text) == f"Q1 100 200 300\n{cue} [phone]\nQ2 400 500 600"
    w = PW.PrivateWords()
    hidden = w.hide(text)
    assert hidden == f"Q1 100 200 300\n{cue} [phone-1]\nQ2 400 500 600"
    assert w.show(hidden) == text


def test_us_phone_table_rows_and_cue_limits_keep_figures():
    """Table rows stay unhidden under a phone heading, when a digit intervenes, or past 20 chars."""
    cases = [
        "Phone expenses Q1 Q2 Q3\nOffice 202 555 1142\nPower 90 85 310",
        "Q1 100 200 300\nHotel 202 555 1142\nQ2 400 500 600",
        "Q1 100 200 300\nPhone ext 1: 202 555 1142\nQ2 400 500 600",
        "Q1 100 200 300\nPhone" + (" " * 21) + "202 555 1142\nQ2 400 500 600",
    ]
    for text in cases:
        assert scrub_personal(text) == text
        assert PW.PrivateWords().hide(text) == text

    # Exactly 20 non-digit characters between the cue word and the number still counts.
    at_limit = "Q1 100 200 300\nPhone" + (" " * 20) + "202 555 1142\nQ2 400 500 600"
    assert "[phone]" in scrub_personal(at_limit)
    assert "[phone-1]" in PW.PrivateWords().hide(at_limit)


def test_row_of_four_digit_years_is_not_a_card_number():
    """Four-digit year groups from 1900 to 2100 stay; real card numbers are still hidden."""
    for years in ("2023 2024 2025 2026", "2023-2024-2025-2026", "1900 2000 2050 2100"):
        assert scrub_personal(years) == years
        assert PW.PrivateWords().hide(years) == years

    for card in ("4111 1111 1111 1111", "2023202420252026", "2221 2024 2025 1903"):
        assert scrub_personal(card) == "[card]"
        assert PW.PrivateWords().hide(card) == "[card-1]"


def test_signed_money_with_decimal_part_is_not_a_phone_number():
    """Signed amounts in thousands with a decimal part and currency stay as they are."""
    for amount in ("+12 345 678.00 USD", "+12 345 678.5 EUR", "+1 234 567 890.00 EGP"):
        assert scrub_personal(amount) == amount
        assert PW.PrivateWords().hide(amount) == amount
    assert scrub_personal("Call +44 20 7946 0958") == "Call [phone]"
    assert PW.PrivateWords().hide("Call +44 20 7946 0958") == "Call [phone-1]"


def test_clean_is_fast_on_long_lines_and_keeps_assignment_redaction():
    """Long repeated lines clean quickly (they took minutes) while named secret assignments stay hidden."""
    # Check the shorter reproducer first so a regression fails fast instead of hanging on 64 KB.
    lines = [
        "notoken-" * 200,
        "notoken-" * 8000,
        "token" * 12800,
        "NOTOKEN_" * 8000,
        "a." * 32000,
        "1 " * 32000,
        "+1 " * 21334,
    ]
    for line in lines:
        t0 = time.perf_counter()
        out = DG._clean(line)
        assert time.perf_counter() - t0 < 5.0, (line[:16], len(line))
        assert out == line

    assert redact("OPENAI_API_KEY=abcdef123456") == f"OPENAI_API_KEY={HIDDEN}"
    assert redact('"client_secret": "zzzzzzzzzzzz"') == f'"client_secret": "{HIDDEN}"'
    assert redact("DB_PASSWORD: hunter22hunter") == f"DB_PASSWORD: {HIDDEN}"
    assert redact("author=abcdef123456") == "author=abcdef123456"
    assert DG._clean("MY_APP_TOKEN=secretvalue99") == f"MY_APP_TOKEN={HIDDEN}"
    assert C.redact_secrets("MY_APP_KEY_2=secretvalue99 MONKEY: x") == "MY_APP_KEY_2=[redacted] MONKEY: x"


def test_clean_decodes_printable_unicode_escapes_before_scrubbing():
    """Escaped printable ASCII in a log line is decoded so personal data and secrets are hidden."""
    line = r'{"email":"pat\u0040company.test"}'
    out = DG._clean(line)
    assert "pat" not in out and "company.test" not in out and "[email]" in out

    ssn_line = r'{"ssn":"123\u002d45\u002d6789"}'
    ssn_out = DG._clean(ssn_line)
    assert "6789" not in ssn_out and "[SSN]" in ssn_out

    # Range boundaries: \u0020 (space) and \u007e (~) decode; \u001f, \u007f and \u00e9 stay escaped.
    bounds = r"a\u0020b\u007ec \u001f \u007f \u00e9"
    assert DG._clean(bounds) == r"a b~c \u001f \u007f \u00e9"
