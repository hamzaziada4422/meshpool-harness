"""Acceptance findings, Dec 2026: "<urlopen error [Errno 111] Connection refused>" in the Slide library, "Could not reach
GitHub (URLError)" in About, and a 401 that spoke of an "endpoint" and of a command to run in a terminal. What a person
reads says what happened in plain words and what to do next."""
from __future__ import annotations

import re
import socket
import ssl
import urllib.error
from pathlib import Path

import pytest

from meshpool_harness import errors as E

PKG = Path(E.__file__).resolve().parent
RAW = re.compile(r"urlopen|Errno|\b[A-Z]\w*(?:Error|Exception)\b|endpoint|terminal|getaddrinfo|\(_ssl", re.I)
NET = [(ConnectionRefusedError(111, "Connection refused"), "did not answer"),
       (socket.gaierror(-2, "Name or service not known"), "internet connection"),
       (socket.timeout("timed out"), "too long"),
       (ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed (_ssl.c:1000)"), "certificate"),
       (OSError(101, "Network is unreachable"), "internet connection"),
       (OSError("Tunnel connection failed: 403 Forbidden"), "proxy"),
       (ConnectionResetError(104, "Connection reset by peer"), "cut off")]


@pytest.mark.parametrize("why,word", NET)
def test_a_failed_connection_is_said_in_plain_words(why, word):
    for e in (urllib.error.URLError(why), why, f"{urllib.error.URLError(why)}"):
        said, detail = E.friendly_error(e)
        assert word in said and not RAW.search(said), (e, said)
        assert re.search(r"try again|check|ask", said, re.I), said      # and what to do next
        assert detail, e                                               # the exact words stay for Details


def test_an_error_page_names_the_status_and_not_the_class():
    said, _ = E.friendly_error(urllib.error.HTTPError("https://x.test/a", 503, "Service Unavailable", {}, None))
    assert "503" in said and "again" in said and not RAW.search(said), said


def test_a_missing_file_is_still_a_missing_file():
    assert "No file or folder named a.xlsx" in E.friendly_error(FileNotFoundError(2, "No such file", "/x/a.xlsx"))[0]


def test_the_update_check_says_there_is_no_connection(monkeypatch):
    from meshpool_harness import updater as U

    def down(*a, **k):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    monkeypatch.setattr(U, "_get", down)
    v = U.check(force=True)
    assert not v["ok"] and not RAW.search(v["error"]) and "GitHub" in v["error"], v
    assert "internet connection" in v["error"], v


def test_the_slide_library_page_words_an_error_an_older_version_saved(monkeypatch):
    from engines.forge import library_online as LO
    from meshpool_harness import slide_library as SL
    monkeypatch.setattr(LO, "status", lambda: {"on": True, "installed": False, "running": False, "slides": 0,
                                               "error": "<urlopen error [Errno 111] Connection refused>"})
    said = SL.view()["online"]["error"]
    assert said and not RAW.search(said), said


def test_a_rejected_key_says_what_to_do_in_the_app(monkeypatch):
    from meshpool_harness.agent import goal as G
    from meshpool_harness.core import errtext as ET
    monkeypatch.setattr(ET, "signed_in", lambda host="": False)          # a key of one's own; a sign-in has its own words
    for said in (ET.KEY_REJECTED, ET.outside("HTTP 401: Unauthorized")[0], ET.explain("meshpool HTTP 401: {}")):
        assert not RAW.search(said.replace("the endpoint ", "")) and "Sign in again" in said, said
        assert G.error_kind(said) == "auth", said                      # a goal still stops for it
    assert "endpoint" not in ET.KEY_REJECTED
    assert "`meshpool login`" in ET.for_terminal(ET.KEY_REJECTED) and "Settings" not in ET.for_terminal(ET.KEY_REJECTED)


def test_the_terminal_is_not_told_to_press_a_button():
    from meshpool_harness.core import errtext as ET
    busy = ("The model is busy right now (rate limited). Everything done so far is kept: press Try again%s, or send "
            "\"continue\", to pick up where it stopped.")
    assert ET.for_terminal(busy % "").endswith('is kept: send "continue" to pick up where it stopped.')
    assert ET.for_terminal(busy % " then").endswith('is kept: then send "continue" to pick up where it stopped.')
    assert ET.for_terminal(busy % "", one_shot=True).endswith("is kept: run the command again with -c to pick up where it stopped.")
    for said in ("It did not answer for 3 min, so meshpool stopped waiting. Press Try again, or check the connection in Settings.",
                 ET.out_of_credit(""), ET.out_of_credit("api.example.invalid")):
        assert "Try again" in said and "Try again" not in ET.for_terminal(said), ET.for_terminal(said)


def test_no_page_text_is_built_from_an_exception_class_name():
    """The places that answer the page: none puts a Python class name in an error a person reads."""
    bad = []
    for name in ("updater.py", "autoupdate.py", "import_job.py", "slide_library.py", "ui/server.py", "ui/deckbar_api.py"):
        for n, line in enumerate((PKG / name).read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"""(["'](error|note)["']:|error=|why =|else f").*\{type\(e\)\.__name__\}""", line):
                bad.append(f"{name}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)
