"""A memo asked for is written as a Word file, never built as a deck (0.0.33 live run: "a DCF and an investment
memorandum for Autodesk" became a deck that the end-of-turn tidy put away, and the user got no memo)."""
from __future__ import annotations

import pytest

from meshpool_harness.agent import office_mcp_server as S


@pytest.fixture
def asked(monkeypatch):
    monkeypatch.delenv("MH_TIDY_OUTPUTS", raising=False)

    def set_(text):
        monkeypatch.setattr(S._CALL, "asked", text, raising=False)
    yield set_
    S._CALL.asked = None


@pytest.mark.parametrize("text", ["Make me a DCF and an investment memorandum for Autodesk.",
                                  "dcf and investment memo for CI Capital", "write a report on Edita"])
def test_a_memo_request_refuses_a_deck(asked, text):
    asked(text)
    out, err = S.make_deck("Autodesk investment memorandum")
    assert err and out.startswith("Refused, nothing was built") and "make_document" in out


@pytest.mark.parametrize("text", ["Make me a DCF, a memo and a 10-slide deck for Autodesk.",
                                  "a pitch presentation for the board", "", "Turn report.docx into slides"])
def test_slides_asked_or_no_words_still_pass_the_guard(asked, text):
    asked(text)
    assert S._memo_not_deck() == ""


def test_off_with_the_tidy(asked, monkeypatch):
    asked("an investment memorandum for Autodesk")
    monkeypatch.setenv("MH_TIDY_OUTPUTS", "0")
    assert S._memo_not_deck() == ""
