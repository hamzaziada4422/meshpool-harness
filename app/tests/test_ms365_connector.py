"""Microsoft 365: a local MCP server (pinned) signed in with Microsoft's device code. A stand-in for npx prints the
code the way the real server does and exits, so the whole flow runs offline."""
import os
import stat
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness import mcp_apps as CN  # noqa: E402

FAKE = """#!/usr/bin/env python3
import sys, os, time
args = sys.argv[1:]
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(" ".join(args) + "\\n")
if "--login" in args:
    print("To sign in, use a web browser to open the page https://microsoft.com/devicelogin and enter the code "
          "ABCD-1234 to authenticate.", flush=True)
    time.sleep(0.5)
    sys.exit(int(os.environ.get("FAKE_LOGIN_RC", "0")))
if "--verify-login" in args:
    sys.exit(0)
if "--logout" in args:
    sys.exit(0)
"""


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    exe = tmp_path / "npx-fake"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(CN, "_npx", lambda: str(exe))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "calls.log"))
    return tmp_path


def _wait(timeout=10):
    t = time.time()
    while time.time() - t < timeout:
        q = CN.ms365_poll()
        if q["status"] != "waiting":
            return q
        time.sleep(0.2)
    return {"status": "timeout"}


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script with a shebang")
def test_microsoft_signs_in_with_a_code_and_then_runs_as_a_pinned_local_server(home):
    row = next(r for r in CN.listing() if r["id"] == "microsoft-365")
    assert row["auth"] == "device" and not row["connected"] and CN.spec_for("microsoft-365") is None
    v = CN.ms365_start()
    assert v["user_code"] == "ABCD-1234" and v["url"] == "https://microsoft.com/devicelogin"
    assert _wait()["status"] == "done"
    row = next(r for r in CN.listing() if r["id"] == "microsoft-365")
    assert row["connected"] and row["enabled"]
    spec = CN.servers()["microsoft-365"]
    assert spec["args"][:2] == ["-y", CN.MS365_PKG] and "@0.197.0" in CN.MS365_PKG
    assert "--discovery" in spec["args"] and spec["env"]["MS365_MCP_TOKEN_CACHE_PATH"].startswith(str(home))
    calls = (home / "calls.log").read_text()
    assert "--login" in calls and "--verify-login" in calls
    CN.disconnect("microsoft-365")
    assert CN.spec_for("microsoft-365") is None and "--logout" in (home / "calls.log").read_text()


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script with a shebang")
def test_a_failed_microsoft_sign_in_says_so_and_connects_nothing(home, monkeypatch):
    monkeypatch.setenv("FAKE_LOGIN_RC", "1")
    CN.ms365_start()
    q = _wait()
    assert q == {"status": "failed", "error": "Outlook sign-in did not finish. Try again."}
    assert CN.spec_for("microsoft-365") is None


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script with a shebang")
def test_the_shells_own_words_go_to_the_log_only(home, capsys):
    (home / "npx-fake").write_text("#!/bin/sh\necho 'sh: 1: ms-365-mcp-server: not found'\nexit 127\n")
    with pytest.raises(ValueError) as e:
        CN.ms365_start()
    assert str(e.value) == "Outlook sign-in could not start. Try again."
    assert "ms-365-mcp-server: not found" in capsys.readouterr().err


def test_the_remote_catalog_stays_remote():
    assert all(c["url"].startswith("https://") for c in CN.CATALOG)
    assert [c["id"] for c in CN.LOCAL] == ["microsoft-365", "bloomberg", "odoo", "shopify"]      # the Terminal on this computer; the customer's own address


def test_gmail_is_one_click_when_the_build_ships_a_google_client(home, monkeypatch):
    row = next(r for r in CN.listing() if r["id"] == "google-gmail")
    assert row["needs_client"]                                    # no client in this build: the user makes one
    with pytest.raises(CN.NeedsClient):
        CN.begin("google-gmail", "http://127.0.0.1:8765/oauth/callback")
    monkeypatch.setenv("MESHPOOL_GOOGLE_CLIENT_ID", "1234-abc.apps.googleusercontent.com")
    monkeypatch.setenv("MESHPOOL_GOOGLE_CLIENT_SECRET", "desktop-secret")
    row = next(r for r in CN.listing() if r["id"] == "google-gmail")
    assert not row["needs_client"]
    monkeypatch.setattr(CN, "_discover", lambda url: {"as": {"issuer": "https://accounts.google.com",
                                                             "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
                                                             "token_endpoint": "https://oauth2.googleapis.com/token"},
                                                      "scopes": [], "resource": url})
    url = CN.begin("google-gmail", "http://127.0.0.1:8765/oauth/callback")
    assert "client_id=1234-abc.apps.googleusercontent.com" in url and "gmail.modify" in url
    assert CN.shipped_client("notion") is None                    # only providers that refuse self-registration


def test_every_connector_has_a_group_people_look_in_and_words_they_search_with():
    for c in CN.CATALOG + CN.LOCAL:
        assert c["category"] in CN.CATEGORIES, c["id"]
        assert len(c.get("keywords", "").split()) >= 2, c["id"]
    email = [c["id"] for c in CN.CATALOG + CN.LOCAL if c["category"] == "Email and calendar"]
    assert {"google-gmail", "microsoft-365"} <= set(email)
