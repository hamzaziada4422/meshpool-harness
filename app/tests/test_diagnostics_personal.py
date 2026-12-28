"""Copy diagnostics hides emails, phone numbers, card numbers and social security numbers."""
from meshpool_harness import config as C
from meshpool_harness import diagnostics as DG

# Invented contact details. example.com is left as-is by the scrubber, so this uses a .test address.
EMAIL = "jane.doe@mail.example.test"
PHONE = "+1 (415) 555-0132"
SSN = "078-05-1120"
CARD = "4111111111111111"
COMMIT = "a1b2c3d4e5f6789012345678abcdef0123456789"
BYTES = "1000000000000"


def test_report_hides_personal_data_and_keeps_setup_details(tmp_path, monkeypatch):
    import meshpool_harness as MH
    home = tmp_path / "mh"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setenv("MH_RUNS_DIR", str(home / "runs"))
    monkeypatch.setenv("MH_REDACT", "0")
    runs = C.runs_dir()
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "app.log").write_text(
        "2026-12-28 23:24:03+0000 started meshpool 0.0.57\n"
        f"open http://127.0.0.1:8711/ from 192.168.0.14\n"
        f"commit {COMMIT}\n"
        f"wrote {BYTES} bytes\n"
        "OSError: [Errno 2] No such file or directory\n"
        "connect failed: ECONNREFUSED\n"
        f"mail from {EMAIL} failed\n"
        f"call {PHONE} or check {SSN} and card {CARD}\n"
        f'File "/tmp/{EMAIL}/plugin.py", line 4, in load\n'
        "Traceback (most recent call last):\n"
        f"RuntimeError: notify {EMAIL} failed\n",
        encoding="utf-8")
    text = DG.report()
    assert EMAIL not in text and "jane.doe" not in text
    assert PHONE not in text and "555-0132" not in text
    assert SSN not in text
    assert CARD not in text
    assert "[email]" in text and "[phone]" in text and "[SSN]" in text and "[card]" in text
    assert MH.__version__ in text
    assert "2026-12-28" in text and "23:24:03" in text
    assert "127.0.0.1" in text and "8711" in text
    assert "192.168.0.14" in text
    assert COMMIT in text
    assert BYTES in text
    assert "Errno 2" in text and "ECONNREFUSED" in text
