"""Copy diagnostics: personal data is hidden also where a line is cut or an address is part of a path."""
from concurrent.futures import ThreadPoolExecutor

from meshpool_harness import config as C
from meshpool_harness import diagnostics as DG

EMAIL = "acct.one@corp.test"
PHONE = "+1 (415) 555-0132"
SSN = "078-05-1120"
CARD = "4111111111111111"


def _setup(tmp_path, monkeypatch, log_text=None, home_sub="mh"):
    home = tmp_path / home_sub
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setenv("MH_RUNS_DIR", str(home / "runs"))
    monkeypatch.setenv("MH_REDACT", "0")
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "0")
    runs = C.runs_dir()
    runs.mkdir(parents=True, exist_ok=True)
    log_path = runs / "app.log"
    if log_text is not None:
        log_path.write_bytes(log_text.encode("utf-8") if isinstance(log_text, str) else log_text)
    return home, log_path


def test_long_log_line_personal_data_across_400_char_cut_is_hidden(tmp_path, monkeypatch):
    """A long line is cleaned before it is cut, so no half of an address or a number stays."""
    pad_email = "x" * 388
    pad_card = "y" * 386
    pad_ssn = "z" * 392
    pad_phone = "p" * 388
    _setup(
        tmp_path,
        monkeypatch,
        (
            f"{pad_email} {EMAIL} trailing\n"
            f"{pad_card} {CARD} trailing\n"
            f"{pad_ssn} {SSN} trailing\n"
            f"{pad_phone} {PHONE} trailing\n"
        ),
    )
    text = DG.report()
    assert "acct.one" not in text
    assert "411111111111" not in text
    assert "078-05-" not in text
    assert "(415) 555" not in text


def test_email_in_path_followed_by_underscore_or_digit_is_hidden(tmp_path, monkeypatch):
    """An address in a file path is hidden also when an underscore or a digit follows it."""
    _setup(
        tmp_path,
        monkeypatch,
        (
            f'File "/tmp/{EMAIL}_backup/plugin.py", line 4, in load\n'
            f'File "D:\\work\\{EMAIL}_old\\plugin.py", line 9, in load\n'
            f'File "/var/cache/profile_{EMAIL}2/state.py", line 12, in read\n'
        ),
    )
    text = DG.report()
    assert EMAIL not in text and "acct.one" not in text


def test_header_lines_and_env_flags_off_still_scrub(tmp_path, monkeypatch):
    """Personal data in Data folder / Default model headers is hidden even with both flags off."""
    _setup(tmp_path, monkeypatch, "started\n", home_sub=f"dir-{EMAIL}")
    monkeypatch.setenv("MH_MODEL", f"accounts/{EMAIL}/custom-1")
    text = DG.report()
    assert EMAIL not in text and "acct.one" not in text
    assert text.count("[email]") >= 2


def test_arabic_text_and_windows_crlf_paths_hold(tmp_path, monkeypatch):
    """Arabic log lines, Arabic home paths, and Windows CRLF paths scrub cleanly."""
    payload = (
        f"خطأ عند إرسال البريد إلى {EMAIL} أو +20 100 555 0199\r\n"
        "فتح الملف /home/مستخدم/ملف.txt فشل\r\n"
        "فتح الملف C:\\Users\\accttwo\\docs\\report.log فشل\r\n"
        "c:\\users\\acctone\\AppData\\Local\\app.log\r\n"
        "الرقم ٠٧٨-٠٥-١١٢٠ والبطاقة ٤١١١١١١١١١١١١١١١\r\n"
        "تم بدء التشغيل 2026-12-28 23:24:03 على المنفذ 8711\r\n"
    ).encode("utf-8")
    _setup(tmp_path, monkeypatch, payload)
    text = DG.report()
    assert EMAIL not in text and "555 0199" not in text
    assert "مستخدم" not in text and "accttwo" not in text and "acctone" not in text
    assert "٠٧٨-٠٥-١١٢٠" not in text and "٤١١١١١١١١١١١١١١١" not in text
    assert "\r" not in text
    assert "تم بدء التشغيل 2026-12-28 23:24:03 على المنفذ 8711" in text


def test_open_readonly_log_and_repeated_concurrent_calls_hold(tmp_path, monkeypatch):
    """An open or read-only app.log and repeated/concurrent report() calls all match and scrub."""
    _, log_path = _setup(tmp_path, monkeypatch, f"2026-12-28 23:24:03+0000 mail {EMAIL}\n")
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(f"call {PHONE}\n")
        fh.flush()
        first = DG.report()
        second = DG.report()
        assert first == second
        assert EMAIL not in first and PHONE not in first
    log_path.chmod(0o444)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(DG.report)
            f2 = pool.submit(DG.report)
            r1, r2 = f1.result(), f2.result()
        assert r1 == r2
        assert EMAIL not in r1 and PHONE not in r1
    finally:
        log_path.chmod(0o644)


def test_non_personal_diagnostic_values_kept_without_false_alarms(tmp_path, monkeypatch):
    """Signed rates, bot/example addresses, loopback/LAN/IPv6, WinError/NTSTATUS, and SHAs stay intact."""
    sha40 = "a1b2c3d4e5f6789012345678abcdef0123456789"
    _setup(
        tmp_path,
        monkeypatch,
        (
            "growth +12.3% delta +31.6% y-o-y\n"
            "bot noreply@corp.test git@corp.test sample dev@example.com\n"
            "listen http://127.0.0.1:8711/ http://[::1]:8711/ lan 192.168.100.200:8080 10.0.0.1\n"
            f"commit {sha40} short 3c90272\n"
            "WinError 10061 exit -1073741819 ECONNREFUSED\n"
        ),
    )
    text = DG.report()
    for keep in (
        "+12.3%",
        "+31.6%",
        "noreply@corp.test",
        "git@corp.test",
        "dev@example.com",
        "127.0.0.1:8711",
        "[::1]:8711",
        "192.168.100.200:8080",
        "10.0.0.1",
        sha40,
        "3c90272",
        "WinError 10061",
        "-1073741819",
        "ECONNREFUSED",
    ):
        assert keep in text
    assert "[phone]" not in text and "[email]" not in text and "[card]" not in text and "[SSN]" not in text


def test_empty_and_unreadable_log_still_return_clean_report(tmp_path, monkeypatch):
    """Empty 0-byte app.log and unreadable app.log (directory) do not crash and still scrub headers."""
    _, log_path = _setup(tmp_path, monkeypatch, "", home_sub=f"empty-{EMAIL}")
    text_empty = DG.report()
    assert "app.log: empty or not found" in text_empty
    assert EMAIL not in text_empty

    log_path.unlink()
    log_path.mkdir()
    text_dir = DG.report()
    assert "app.log: empty or not found" in text_dir
    assert EMAIL not in text_dir
