"""0.0.44: the update check reached api.github.com but the download failed with URLError (the asset host is
release-assets.githubusercontent.com). A connection failure now falls back to the system's curl, and the message
says what failed."""
from __future__ import annotations

import subprocess
import urllib.error

import pytest

from meshpool_harness import autoupdate as A
from meshpool_harness import updater as U


def _no_python(*a, **k):
    raise urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")


def test_unreachable_only_for_connection_failures():
    assert U.unreachable(urllib.error.URLError("x"))
    assert not U.unreachable(urllib.error.HTTPError("u", 404, "nf", {}, None))
    assert not U.unreachable(OSError("disk"))


def test_why_names_the_reason_without_urls():
    w = U.why(urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] at https://x.example/a?sig=1"))
    assert w.startswith("URLError: [SSL: CERTIFICATE_VERIFY_FAILED]") and "https://" not in w and "sig=" not in w


def test_download_falls_back_to_curl(tmp_path, monkeypatch):
    calls = []

    def fake_curl(url, dst=None, resume=False, timeout=3600):
        calls.append((url, resume))
        dst.write_bytes(b"x" * 10)

    monkeypatch.setattr(A, "_open_range", _no_python)
    monkeypatch.setattr(U, "curl_get", fake_curl)
    out = A.download_resumable("https://example.invalid/Meshpool.dmg", tmp_path / "Meshpool.dmg", 10)
    assert out.read_bytes() == b"x" * 10 and calls == [("https://example.invalid/Meshpool.dmg", False)]


def test_download_resumes_with_curl(tmp_path, monkeypatch):
    (tmp_path / "M.dmg.part").write_bytes(b"x" * 4)
    seen = []

    def fake_curl(url, dst=None, resume=False, timeout=3600):
        seen.append(resume)
        with open(dst, "ab") as f:
            f.write(b"y" * 6)

    monkeypatch.setattr(A, "_open_range", _no_python)
    monkeypatch.setattr(U, "curl_get", fake_curl)
    assert A.download_resumable("https://e.invalid/M.dmg", tmp_path / "M.dmg", 10).read_bytes() == b"xxxxyyyyyy"
    assert seen == [True]


def test_http_errors_do_not_fall_back(tmp_path, monkeypatch):
    def gone(*a, **k):
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)

    monkeypatch.setattr(A, "_open_range", gone)
    monkeypatch.setattr(U, "curl_get", lambda *a, **k: pytest.fail("curl must not run for a 404"))
    with pytest.raises(urllib.error.HTTPError):
        A.download_resumable("https://e.invalid/M.dmg", tmp_path / "M.dmg", 10)


def test_checksums_fall_back_to_curl(monkeypatch):
    h = "a" * 64
    monkeypatch.setattr(U, "_get", _no_python)
    monkeypatch.setattr(U, "curl_get", lambda url, dst=None, resume=False, timeout=3600: f"{h}  Meshpool.dmg\n".encode())
    v = {"assets": [{"name": U.SUMS, "url": "https://e.invalid/SHA256SUMS.txt"}]}
    assert U._sums(v) == {"Meshpool.dmg": h}


def test_curl_failure_message_carries_curls_reason():
    e = subprocess.CalledProcessError(6, ["curl"], stderr=b"curl: (6) Could not resolve host: release-assets.githubusercontent.com")
    assert "Could not resolve host" in U.why(e)


def test_curl_get_really_runs_curl(tmp_path):
    if not U._curl_bin():
        pytest.skip("no curl here")
    src = tmp_path / "src.txt"
    src.write_text("hello")
    assert U.curl_get(src.as_uri(), timeout=30) == b"hello"
    U.curl_get(src.as_uri(), tmp_path / "out.txt", timeout=30)
    assert (tmp_path / "out.txt").read_text() == "hello"
