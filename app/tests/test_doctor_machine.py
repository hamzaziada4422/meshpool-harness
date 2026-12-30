"""meshpool doctor read the settings files and said "No problems" on a computer where LibreOffice did not start, the disk was
full and the key was refused. It now has one line for each: fine, or what is wrong and what to do. The README too: sizes of
an old release, and a way to install scan reading that the apps already have."""
import os
import re
import sys
import threading
import time
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import doctor as DR  # noqa: E402
from meshpool_harness import web_store as S  # noqa: E402
from test_doctor import home  # noqa: E402,F401
from test_soffice_no_orphan import _alive, _fake_soffice, _pids  # noqa: E402

posix_only = pytest.mark.skipif(os.name != "posix", reason="a stand-in LibreOffice written in bash")
REPO = Path(__file__).resolve().parents[2]
KEY = "mk-abcdefghijklmnopqrstuvwxyz0123456789"
PARTS = {"LibreOffice": r"LibreOffice", "scans": r"\bscan", "disk": r"\bdisk\b|\bspace\b|\bfree\b", "connection": r"connect|sign|key|model service",
         "search": r"search"}


@pytest.fixture
def service(home, monkeypatch):  # noqa: F811
    """service(how) is the model service on this computer: "well", "refuses" the key, or "hangs". It keeps what was asked."""
    made = []

    def start(how="well"):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self):
                made[-1].asked.append((self.command, self.path))
                if how == "hangs":
                    made[-1].gate.wait(60)
                    return
                body = b'{"error": {"message": "invalid key"}}' if how == "refuses" else b'{"data": [{"id": "stand-in"}]}'
                self.send_response(401 if how == "refuses" else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            do_GET = do_POST = do_HEAD = _do
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads, srv.asked, srv.gate = True, [], threading.Event()
        made.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        (home / "meshpool.config").write_text(f"MESHPOOL_API_KEY={KEY}\nMESHPOOL_BASE_URL={url}\nMH_MODEL=stand-in\n")
        monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
        monkeypatch.setenv("MESHPOOL_BASE_URL", url)
        monkeypatch.setenv("MH_MODEL", "stand-in")
        return srv
    yield start
    for s in made:
        s.gate.set()
        s.shutdown()


@pytest.fixture
def office(tmp_path, monkeypatch):
    def use(body="exit 0"):
        exe = _fake_soffice(tmp_path, body)
        monkeypatch.setenv("MH_SOFFICE", str(exe))
        return exe
    return use


def _line(text, part):
    got = [x for x in text.splitlines() if re.search(PARTS[part], x, re.I)]
    assert got, f"nothing about {part}: {text}"
    return got[0]


@posix_only
def test_one_line_for_each_part(service, office, tmp_path):
    srv = service()
    office()
    text, code = DR.report(tmp_path)
    for part in PARTS:
        assert not re.search("—|MH_|Traceback", _line(text, part))
    assert code == 0 and KEY not in text and "No problems" in text
    assert not [x for x in srv.asked if x[0] != "GET"], "a list of models at most, never a paid call"


def test_no_libreoffice(service, tmp_path, monkeypatch):
    service()
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    line = _line(DR.report(tmp_path)[0], "LibreOffice")
    assert re.search(r"not|missing|cannot|can't", line) and re.search(r"install|again|reinstall|download", line, re.I), line


@posix_only
def test_what_hangs_is_given_up_on_and_ended(service, office, tmp_path):
    service("hangs")
    exe = office("exec sleep 300")
    exe.write_text(f'#!/bin/bash\necho $$ >> "{tmp_path}/pids"\nexec sleep 300\n')      # not even its version
    t0 = time.time()
    text, _ = DR.report(tmp_path)
    assert time.time() - t0 < 25
    for part in ("LibreOffice", "connection"):
        assert re.search(r"not|did not|didn't|no answer|slow", _line(text, part)), _line(text, part)
    assert not [p for p in _pids(tmp_path) if _alive(p)]


def test_a_refused_key_a_full_disk_and_a_resting_search(service, tmp_path, monkeypatch):
    service("refuses")
    use = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda p: use(500 * 10**9, 500 * 10**9 - 40 * 10**6, 40 * 10**6))
    S.trip("Bing", True)
    text, code = DR.report(tmp_path)
    assert re.search(r"key", _line(text, "connection"), re.I) and "Settings" in _line(text, "connection") or "setup" in _line(text, "connection")
    assert re.search(r"free up|delete|make room|full|little", _line(text, "disk"), re.I)
    assert "Bing" in _line(text, "search") and KEY not in text
    assert code == 0, "the exit code is about the settings files, as before"


def test_a_settings_problem_still_decides_the_exit_code(service, home, tmp_path):  # noqa: F811
    service()
    (home / "mcp.json").write_text("{not json")
    text, code = DR.report(tmp_path)
    assert code == 1 and "is not valid JSON" in text and _line(text, "disk")


def test_no_key_at_all(home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("meshpool_harness.providers.ready", lambda p: False)
    (home / "meshpool.config").write_text("")
    text, code = DR.report(tmp_path)
    assert "No API key yet. Run meshpool setup." in text and code == 0


# ---- README ----------------------------------------------------------------------------------------------------------------
def test_the_readme_gives_no_size_that_goes_stale():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    bad = [x for x in text.splitlines() if re.search(r"download", x, re.I) and re.search(r"\b\d+(\.\d+)?\s?(MB|GB)\b", x)]
    assert not bad, bad


def test_the_readme_says_which_apps_read_scans():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "pip install rapidocr" not in text and "OCR is optional" not in text
    built = (REPO / "packaging" / "requirements-ocr.txt").read_text(encoding="utf-8")
    assert "Windows and Linux" in built                                    # what the apps are really built with
    said = next(x for x in text.splitlines() if re.search(r"\bscan", x, re.I) and "Windows" in x and "Linux" in x and "Mac" in x)
    assert re.search(r"Mac[^.]*\b(not|without|no|doesn't|except)\b|\b(not|without|except)\b[^.]*Mac", said), said
