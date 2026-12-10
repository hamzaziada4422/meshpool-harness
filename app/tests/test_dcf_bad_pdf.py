"""A statements file named .pdf that is a web page: dcf_from_scanned says so and what to do, instead of PDFium's "Data
format error" followed by "cannot access local variable '_build'" (stress run on the staging gateway, Dec 2026)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import office_mcp_server as S  # noqa: E402


def test_a_web_page_saved_as_pdf_is_refused_with_the_next_step(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    bad = tmp_path / "aapl-10k.pdf"
    bad.write_text("<!DOCTYPE html><html><head><title>SEC</title></head><body>Request rate threshold exceeded</body>")
    out, failed = S._dcf_from_scanned_now(path=str(bad), company="Apple", ticker="AAPL")
    assert failed and "is not a PDF" in out and "web page" in out and "ticker" in out, out
    assert "_build" not in out and "Data format error" not in out


def test_a_crash_before_the_build_is_reported_not_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%garbage that no reader can open")
    from engines.sheets import scanned

    def boom(*a, **k):
        raise RuntimeError("Failed to load document (PDFium: Data format error).")
    monkeypatch.setattr(scanned, "read_financials", boom)
    monkeypatch.setattr(S, "_pack_hold", lambda *a, **k: "")          # past the research step, to the read
    out, failed = S._dcf_from_scanned_now(path=str(pdf), company="Acme")
    assert failed and "Data format error" in out and "_build" not in out, out


def test_a_fix_to_the_memo_made_for_this_ask_goes_into_it_not_a_copy(tmp_path, monkeypatch):
    """"Tesla_Credit_Memo_fixed.docx" beside "Tesla_Credit_Memo.docx": two memos for one ask. A file the user brought,
    or a copy the user asked for, still gets the copy."""
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_scope", lambda: "chat1")
    S._CALL.asked = "Latest message:\nWrite a credit memo on Tesla for a bank."
    try:
        out, failed = S.make_document("# Tesla\n\nRevenue was 94 billion.", filename="Tesla_Credit_Memo.docx")
        assert not failed, out
        memo = tmp_path / "Tesla_Credit_Memo.docx"
        out, failed = S.edit_office_file(str(memo), [{"op": "replace_text", "find": "94 billion", "replace": "95 billion"}],
                                         output="Tesla_Credit_Memo_fixed.docx", in_place=False)
        assert not failed, out
        assert not (tmp_path / "Tesla_Credit_Memo_fixed.docx").exists()
        from docx import Document
        assert "95 billion" in "\n".join(p.text for p in Document(str(memo)).paragraphs)
        theirs = tmp_path / "theirs.docx"
        from docx import Document as D
        d = D()
        d.add_paragraph("94 billion")
        d.save(str(theirs))
        out, failed = S.edit_office_file(str(theirs), [{"op": "replace_text", "find": "94", "replace": "95"}],
                                         output="theirs_fixed.docx", in_place=False)
        assert not failed and (tmp_path / "theirs_fixed.docx").exists(), out
    finally:
        S._CALL.asked = None
