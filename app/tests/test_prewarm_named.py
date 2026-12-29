"""Prewarm only reads scanned PDFs ahead when the user attached them or named them in the message."""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness import prewarm as PW  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402


def _session(workdir: Path, attached: list[Path] | None = None):
    s = A.Session.__new__(A.Session)
    s.workdir = str(workdir)
    s._attached = [{"name": p.name, "path": str(p)} for p in (attached or [])]
    s.events = []
    s.lock = threading.RLock()
    return s


def _pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 x")
    return path


def test_unmentioned_reports_in_folder_are_not_read_ahead(tmp_path, monkeypatch):
    for name in ("2023.pdf", "2024.pdf", "fy2024.pdf", "Annual report 2023.pdf", "Annual report 2024.pdf",
                 "2024_annual_report.pdf"):
        _pdf(tmp_path / name)
    _pdf(tmp_path / "reports" / "other_client_financials_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = _session(tmp_path)
    s._read_ahead("spread the 2023 and 2024 annual reports")
    assert got == []
    s._read_ahead("build a valuation model from the financials")
    assert got == []


def test_attached_files_are_read_ahead_without_other_folder_pdfs(tmp_path, monkeypatch):
    att = _pdf(tmp_path / "pack.pdf")
    _pdf(tmp_path / "fy2025.pdf")
    _pdf(tmp_path / "reports" / "other_annual_report_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = _session(tmp_path, attached=[att])
    s._read_ahead("build a DCF valuation from the attached file")
    assert got == [att]


def test_named_files_in_folder_and_subfolder_are_read_ahead(tmp_path, monkeypatch):
    harbor = _pdf(tmp_path / "Harbor_Biscuit_2024.pdf")
    bayview = _pdf(tmp_path / "reports" / "Bayview-Mills-2023.pdf")
    _pdf(tmp_path / "other_annual_report_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = _session(tmp_path)

    s._read_ahead("spread Harbor_Biscuit_2024.pdf")
    assert got == [harbor]

    got.clear()
    s._read_ahead("build a valuation from harbor biscuit 2024 and BAYVIEW_MILLS 2023")
    assert set(got) == {harbor, bayview}

    got.clear()
    s._read_ahead("spread harbor-biscuit-2024.PDF")
    assert got == [harbor]


def test_short_names_bare_years_and_word_boundaries(tmp_path, monkeypatch):
    y2023 = _pdf(tmp_path / "2023.pdf")
    y2024 = _pdf(tmp_path / "2024.pdf")
    fy24 = _pdf(tmp_path / "fy2024.pdf")
    _pdf(tmp_path / "abc.pdf")
    _pdf(tmp_path / "acme.pdf")
    acme = _pdf(tmp_path / "acme_annual.pdf")
    _pdf(tmp_path / "harbor_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = _session(tmp_path)

    s._read_ahead("spread the 2023 and 2024 annual reports")
    assert got == []

    s._read_ahead("spread 2024 and fy2024 and abc")
    assert got == []

    s._read_ahead("spread acmes and myacme")
    assert got == []

    s._read_ahead("spread harbor_2024.xlsx")
    assert got == []

    s._read_ahead("spread acme and acme.pdf")          # not named like a report: read when the agent opens it
    assert got == []

    s._read_ahead("spread acme annual")
    assert got == [acme]

    got.clear()
    s._read_ahead("spread fy2024.pdf and 2023.pdf")
    assert set(got) == {fy24, y2023} and y2024 not in got


def test_hidden_notes_after_marker_do_not_name_files(tmp_path, monkeypatch):
    _pdf(tmp_path / "Harbor_Biscuit_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = _session(tmp_path)
    s._read_ahead("build a valuation\n\n\u200bThe user left these out: Harbor_Biscuit_2024.pdf")
    assert got == []


def test_mh_prewarm_zero_turns_it_off(tmp_path, monkeypatch):
    harbor = _pdf(tmp_path / "Harbor_Biscuit_2024.pdf")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    monkeypatch.setenv("MH_PREWARM", "0")
    s = _session(tmp_path, attached=[harbor])
    s._read_ahead("spread Harbor_Biscuit_2024.pdf")
    assert got == []


def test_opening_a_named_report_leaves_the_others_in_its_folder_alone(tmp_path, monkeypatch):
    for name in ("harbor_fy2025.pdf", "harbor_fy2024.pdf", "other_client_annual_report_2024.pdf"):
        _pdf(tmp_path / name)
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(p.name for p in paths) or len(paths))
    monkeypatch.setattr(O._CALL, "asked", "spread harbor_fy2025.pdf and harbor fy2024", raising=False)
    O._read_ahead_beside(tmp_path / "harbor_fy2025.pdf", financial=True)
    assert got == ["harbor_fy2024.pdf"]
    got.clear()
    monkeypatch.setattr(O._CALL, "asked", "spread the annual reports in this folder", raising=False)
    O._read_ahead_beside(tmp_path / "harbor_fy2025.pdf", financial=True)      # all of them were asked for
    assert sorted(got) == ["harbor_fy2024.pdf", "other_client_annual_report_2024.pdf"]
