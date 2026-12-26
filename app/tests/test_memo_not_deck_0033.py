"""A memo asked for is written as a Word file, never built as a deck (0.0.33 live run: "a DCF and an investment
memorandum for Autodesk" became a deck that the end-of-turn tidy put away, and the user got no memo)."""
from __future__ import annotations

import pytest

from meshpool_harness.agent import office_mcp_server as S


@pytest.fixture
def asked(monkeypatch):
    monkeypatch.delenv("MH_TIDY_OUTPUTS", raising=False)

    def set_(text, *kinds):
        from engines.review import job
        sheet = {**job._new(), "from": "model" if kinds else "code", "read": bool(kinds), "files": [{"id": f"f{i}", "kind": k, "what": k, "state": "asked"} for i, k in enumerate(kinds)]}
        monkeypatch.setattr(S, "_sheet", lambda: sheet)               # the kinds stand on the job sheet, which a model reads from the text
        monkeypatch.setattr(S._CALL, "asked", text, raising=False)
    yield set_
    S._CALL.asked = None


@pytest.mark.parametrize("text,kinds", [("Make me a DCF and an investment memorandum for Autodesk.", ("workbook", "document")),
                                        ("dcf and investment memo for CI Capital", ("workbook", "document")), ("write a report on Edita", ("document",))])
def test_a_memo_request_refuses_a_deck(asked, text, kinds):
    asked(text, *kinds)
    out, err = S.make_deck("Autodesk investment memorandum")
    assert err and out.startswith("Refused, nothing was built") and "make_document" in out


@pytest.mark.parametrize("text,kinds", [("Make me a DCF, a memo and a 10-slide deck for Autodesk.", ("workbook", "document", "deck")),
                                        ("a pitch presentation for the board", ("deck",)), ("", ()), ("Turn report.docx into slides", ("deck",)), ("a memo", ())])
def test_slides_asked_or_no_words_still_pass_the_guard(asked, text, kinds):
    asked(text, *kinds)
    assert S._memo_not_deck() == ""


@pytest.mark.parametrize("text,kind,refused", [("A write-up on Autodesk for our committee", "document", True), ("Ten boards on Autodesk for our committee", "deck", False)])
def test_the_kinds_come_from_a_reading(tmp_path, monkeypatch, text, kind, refused):
    from engines.review import job
    from meshpool_harness import config as C
    from test_job_sheet import file, says
    ask = says({"files": [file(kind, "paper on Autodesk", text)]})
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(job, "model", lambda: ask)
    monkeypatch.setattr(S._CALL, "chat", "c1", raising=False)
    monkeypatch.setattr(S._CALL, "asked", text, raising=False)
    job.begin("c1", [text], tmp_path / "proj", ask)
    assert bool(S._memo_not_deck()) is refused and len(ask.seen) == 1


def test_off_with_the_tidy(asked, monkeypatch):
    asked("an investment memorandum for Autodesk", "document")
    monkeypatch.setenv("MH_TIDY_OUTPUTS", "0")
    assert S._memo_not_deck() == ""
