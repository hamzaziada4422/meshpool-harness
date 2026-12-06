"""Polish brief, Phase 4 (F10): a model error in the chat is one sentence and what to do. Where it happened, the
service's own words and the request id go under Details; the terminal keeps the full text."""
from test_ui_audit023 import app, page  # noqa: F401  (the fixtures)

TEXT = ('The model service had a problem. Send "continue" in a moment to pick up where it stopped. (HTTP 502 bad gateway '
        'from 127.0.0.1:8911, model deepseek-v4.1-flash; the service said: upstream failed) Request id: req_123.')


def test_the_technical_part_of_a_model_error_goes_under_details(page):  # noqa: F811
    say, more = page.evaluate("t => splitErrText(t)", TEXT)
    assert say == 'The model service had a problem. Send "continue" in a moment to pick up where it stopped.'
    assert more.startswith("HTTP 502 bad gateway from 127.0.0.1:8911") and more.endswith("Request id: req_123")
    plain = "Can't reach the model service. Press Try again, or check the connection in Settings."
    assert page.evaluate("t => splitErrText(t)", plain) == [plain, ""]
    assert page.errors == [], page.errors
