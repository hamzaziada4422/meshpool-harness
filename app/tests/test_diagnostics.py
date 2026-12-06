"""Help > Copy diagnostics (diagnostics.py): a local report with the version and setup, and never a key or the home path."""
import os
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import diagnostics as DG

KEY = "sk-test" + "Z" * 40


def test_report_names_the_setup_and_hides_secrets(tmp_path, monkeypatch):
    import meshpool_harness as MH
    home = tmp_path / "mh"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setenv("MH_RUNS_DIR", str(home / "runs"))
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setenv("MH_REDACT", "0")                     # the report removes secrets even with the chat filter off
    runs = C.runs_dir()
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "app.log").write_text(
        "started\n"
        f"call failed with MESHPOOL_API_KEY={KEY}\n"
        "Authorization: Bearer abcdefghijklmnop\n"
        "open http://127.0.0.1:8711/?k=onetimeaccesskey123\n"
        f"wrote {Path.home()}/notes.txt\n", encoding="utf-8")
    text = DG.report()
    assert MH.__version__ in text
    assert "llm.example.test" in text and "Key saved: yes" in text
    assert KEY not in text and "ZZZZZZZZ" not in text
    assert "abcdefghijklmnop" not in text and "onetimeaccesskey123" not in text
    assert str(Path.home()) + os.sep not in text and "~/notes.txt" in text
    assert "started" in text


def test_report_works_with_no_log_and_no_key(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "mh" / "runs"))
    for k in ("MESHPOOL_API_KEY", "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    text = DG.report()
    assert "app.log: empty or not found" in text
