"""Tests for personal-number redaction edge cases and diagnostics._clean."""
import time

from meshpool_harness import config as C
from meshpool_harness import diagnostics as DG
from meshpool_harness.core import private_words as PW
from meshpool_harness.redact import HIDDEN, redact


def test_a_long_line_is_quick_and_keeps_assignment_redaction():
    """Copy diagnostics and a chat request are quick on long repeated lines, while named secret assignments stay hidden."""
    # Check the shorter reproducer first so a regression fails fast instead of hanging on 64 KB.
    lines = [
        "notoken-" * 200,
        "notoken-" * 8000,
        "token" * 12800,
        "NOTOKEN_" * 8000,
        "a." * 32000,
        "1 " * 32000,
        "+1 " * 21334,
        "C:\\n" * 13000,
        "\\bob@" * 13000,
        "\\n" * 21000 + "@",
        "a@" * 32000,
        "\\u0061" * 10000,
        "[email-1" * 8000,
    ]
    for line in lines:
        t0 = time.perf_counter()
        shown = DG._log_line(line, "")
        assert len(shown) <= 400 and (shown in line or shown == "(one long word)")
        for numbers in (True, False):
            assert PW.PrivateWords().hide(line, numbers) == line
        assert time.perf_counter() - t0 < 5.0, (line[:16], len(line))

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
