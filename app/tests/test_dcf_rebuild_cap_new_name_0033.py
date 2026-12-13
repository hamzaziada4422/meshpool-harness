"""The rebuild cap holds when the model saves each rebuild under a new file name (0.0.33 live Autodesk run: v2 .. v5
were each built as if first, and the turn ran out of time before the memo)."""
from __future__ import annotations

import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def chat(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(O, "_DCF_BUILDS", {})
    monkeypatch.setattr(O, "_DCF_ASKED", {})
    monkeypatch.setattr(O, "_DCF_COMPANY", {})
    monkeypatch.setattr(O, "_ENGINE_OUT", {})
    monkeypatch.setattr(O.OJ, "scratch_root", lambda scope: tmp_path / "jobs")
    monkeypatch.setattr(O, "_project", lambda: work)
    monkeypatch.delenv("MH_DCF_REBUILDS", raising=False)
    O._CALL.asked = "Make me a DCF and an investment memorandum for Autodesk."
    yield work
    O._CALL.asked = None


def _built(work, name, company="Autodesk, Inc."):
    p = work / name
    p.write_bytes(b"x")
    O._ENGINE_OUT[(str(work), company.lower())] = str(p)
    O._dcf_count(str(p), add=True, company=company)
    O._dcf_asked(str(p), record=True)
    return p


def test_a_rebuild_under_a_new_name_is_refused_past_the_cap(chat):
    for i in range(4):
        last = _built(chat, f"Autodesk DCF Valuation{'' if not i else f' v{i + 1}'}.xlsx")
    out = O._dcf_refusal(chat / "Autodesk DCF Valuation v5.xlsx", "Autodesk, Inc.")
    assert out.startswith("Not rebuilt") and last.name in out and "memo" in out


def test_without_the_company_the_one_company_built_counts(chat):
    for i in range(4):
        _built(chat, f"Autodesk DCF v{i + 1}.xlsx")
    assert O._dcf_refusal(chat / "Autodesk DCF v5.xlsx", None).startswith("Not rebuilt")


def test_under_the_cap_or_after_the_user_speaks_it_builds(chat):
    for i in range(3):
        _built(chat, f"Autodesk DCF v{i + 1}.xlsx")
    assert O._dcf_refusal(chat / "Autodesk DCF v4.xlsx", "Autodesk") == ""
    _built(chat, "Autodesk DCF v4.xlsx")
    O._CALL.asked = "Use 8% WACC and 3% terminal growth."
    assert O._dcf_refusal(chat / "Autodesk DCF v5.xlsx", "Autodesk") == ""


def test_a_first_build_of_another_company_is_never_refused(chat):
    for i in range(4):
        _built(chat, f"Autodesk DCF v{i + 1}.xlsx")
    assert O._dcf_refusal(chat / "Duolingo DCF.xlsx", "Duolingo") == ""
