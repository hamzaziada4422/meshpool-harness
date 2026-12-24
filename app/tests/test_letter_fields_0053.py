"""A letter keeps "[Your name]" for what only the user knows, and is read as the user's letter, not as a bank's paper.

A real model, 24 December 2026: "[Your name]" was sent back as an error, then a second reader, who was never shown the
request, asked for legal names, a lease clause and a postcode. After three rewrites the letter had lines of dots and said
the notice period "has been satisfied"."""
from __future__ import annotations

import pytest

from engines.review import doc_kinds as K
from engines.review import doc_md as D
from engines.review import maker_md as M
from meshpool_harness import office_finish as OF

ASK = "Write a letter to our landlord to say we are leaving 18 Farringdon Lane when the lease ends on 31 March 2027"
TEXT = ["24 December 2026", "[Landlord's name]", "[Landlord's address]", "Dear [Landlord's name],",
        "We are writing to give notice that we will leave 18 Farringdon Lane when the lease ends on 31 March 2027.",
        "Please tell us how you would like to arrange the inspection and the return of the keys and the deposit.",
        "Yours sincerely,", "[Your name]", "[Your contact details]"]


def doc(tmp_path, lines):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    p = tmp_path / "Notice.docx"
    d.save(p)
    return str(p)


def test_a_letter_may_leave_the_fields_only_the_user_can_fill(tmp_path):
    r = D.grade(doc(tmp_path, TEXT), request=ASK)
    assert r["passed"], r["fails"]
    assert r["fields"] == ["[Landlord's name]", "[Landlord's address]", "[Your name]", "[Your contact details]"]


@pytest.mark.parametrize("bad", ["[insert name]", "[company figures]", "The rent is TBD.", "[date]"])
def test_other_gaps_in_a_letter_are_still_sent_back(tmp_path, bad):
    assert any(f["rule"] == "W3" for f in D.grade(doc(tmp_path, TEXT + [bad]), request=ASK)["fails"])


def test_a_memo_with_a_name_field_is_still_sent_back(tmp_path):
    r = D.grade(doc(tmp_path, ["Office move", "To: all staff", "Ask [Your name] about the move on 3 March."]), request="write a staff memo about the move")
    assert any(f["rule"] == "W3" for f in r["fails"])


class Client:
    def __init__(self):
        self.seen = []


def test_the_second_reader_sees_the_request_and_judges_a_letter_as_a_letter(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setenv("MH_MD_SUPERVISE", "1")
    monkeypatch.setattr(M, "_call", lambda c, m, system, user, *a, **k: seen.append((system, user)) or {"accept": True, "objections": []})
    M.review(object(), "m", doc(tmp_path, TEXT), request=ASK)
    system, user = seen[0]
    assert "investment-bank" not in system and "field in square brackets is right" in system and ASK in user
    M.review(object(), "m", doc(tmp_path, TEXT), request="write a report on the European battery market")
    assert "investment-bank" in seen[1][0]


def test_the_end_of_turn_check_passes_the_request_on(tmp_path, monkeypatch):
    from engines.sheets import scanned
    from meshpool_harness.core import models
    got = {}
    monkeypatch.setenv("MH_MD_SUPERVISE", "1")
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(scanned, "_review_client", lambda: object())
    monkeypatch.setattr(models, "reviewer_models", lambda *a, **k: ["m"])
    monkeypatch.setattr(M, "review", lambda c, m, path, request="", **k: got.update(request=request) or {"objections": []})
    doc(tmp_path, TEXT)
    g = OF.Gate(tmp_path, 0, request=ASK + "\n\n\u200b[meshpool] a note of ours")
    g.report = {"files": [{"file": "Notice.docx", "tool": "check_document", "fails": [], "error": "", "unchecked": []}]}
    g._md()
    assert got["request"] == ASK


def test_a_readers_remark_is_not_told_as_a_failed_check():
    f = {"file": "Notice.docx", "tool": "check_document", "error": "", "unchecked": [], "scope": "content",
         "fails": [{"rule": "md:review", "message": "Paragraph 2: the date differs from the subject line. Fix: use 31 March.", "scope": "content", "stage": "substance"}]}
    note = OF.answer_note({"files": [f]})
    assert "One thing to look at in Notice.docx" in note and "fails" not in note


def test_the_brief_asks_for_fields_not_dots():
    b = K.brief("letter")
    assert "square brackets" in b and "line of dots" in b


def test_a_memo_is_read_for_what_was_asked_not_for_a_contingency_plan(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setenv("MH_MD_SUPERVISE", "1")
    monkeypatch.setattr(M, "_call", lambda c, m, system, user, *a, **k: seen.append(system) or {"accept": True, "objections": []})
    M.review(object(), "m", doc(tmp_path, TEXT), request="Write a one page memo about moving the office from Farringdon to Aldgate on 19 March 2027")
    assert "investment-bank" not in seen[0] and "one page) comes first" in seen[0]


@pytest.mark.parametrize("ask, pages, said", [
    ("Write a one page memo about the office move", 2, True), ("Write a one-page memo", 1, False), ("Write a memo about the office move", 3, False),
    ("write a memo on page numbering", 2, False), ("\u0627\u0643\u062a\u0628 \u0645\u0630\u0643\u0631\u0629 \u0645\u0646 \u0635\u0641\u062d\u0629 \u0648\u0627\u062d\u062f\u0629", 2, True)])
def test_one_page_means_one_page(tmp_path, monkeypatch, ask, pages, said):
    from engines.forge import common
    from meshpool_harness.agent import office_mcp_server as O
    from meshpool_harness.ui import previews
    monkeypatch.setattr(O._CALL, "asked", ask, raising=False)
    monkeypatch.setattr(common, "soffice_convert", lambda *a, **k: tmp_path / "x.pdf")
    monkeypatch.setattr(previews, "_pdf_pages", lambda p: pages)
    note = O._one_page_note(tmp_path / "memo.docx")
    assert bool(note) is said and (not said or f"this is {pages} pages" in note)
