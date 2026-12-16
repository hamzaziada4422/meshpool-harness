"""A report meshpool downloads is working material: it goes to the chat's .meshpool/downloads folder, not beside the
user's files (0.0.36 release gate, Juhayna DCF: the annual report PDF sat next to the model and its statements)."""
from pathlib import Path

from engines.valuation import filings as FL
from meshpool_harness.agent import office_mcp_server as O


def _fake(fetched):
    def fake_download(url, d, name=None):
        fetched.append(url)
        Path(d).mkdir(parents=True, exist_ok=True)
        (Path(d) / name).write_bytes(b"%PDF-1.4 x")
        return Path(d) / name
    return fake_download


def test_download_goes_to_the_working_folder_and_is_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    fetched = []
    monkeypatch.setattr(FL, "download", _fake(fetched))
    p1 = O._download("https://ir.example.com/ar.pdf", "Example annual report 2025.pdf")
    p2 = O._download("https://ir.example.com/ar.pdf", "Example annual report 2025.pdf")
    assert p1 == p2 and fetched == ["https://ir.example.com/ar.pdf"]
    assert p1.parent == tmp_path / ".meshpool" / "downloads"
    assert not list(tmp_path.glob("*.pdf"))                     # nothing visible in the user's folder


def test_an_older_record_of_a_file_in_the_folder_is_still_reused(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    (tmp_path / "old.pdf").write_bytes(b"%PDF-1.4 x")
    (tmp_path / ".meshpool").mkdir()
    (tmp_path / ".meshpool" / "downloads.json").write_text(json.dumps({"https://ir.example.com/old.pdf": "old.pdf"}))
    fetched = []
    monkeypatch.setattr(FL, "download", _fake(fetched))
    assert O._download("https://ir.example.com/old.pdf", "old.pdf") == tmp_path / "old.pdf" and not fetched


def test_the_reply_names_the_report_by_its_path_in_the_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    d = tmp_path / ".meshpool" / "downloads"
    d.mkdir(parents=True)
    (d / "Example annual report 2025.pdf").write_bytes(b"%PDF-1.4 x")

    class F:
        path = str(d / "Example annual report 2025.pdf")
        older_reports, interim_report = [], None
    assert ".meshpool/downloads/Example annual report 2025.pdf" in O._saved_reports(F())
