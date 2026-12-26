"""meshpool's own sign-in client for the services that do not let other apps register themselves (G11).

Ten services (Gmail, Slack, HubSpot ...) made each customer register a developer app first. The owner registers one per
service and puts its id in defaults/build.json; until then the service keeps asking for the customer's own client, with
steps to follow. Every sign-in here runs against a strict stand-in on this computer (mock_signin_provider.py): no real
service is contacted, and every id below is made up for the test.

What the tests expect by name:
  defaults/build.json        "<key>_client_id" and "<key>_client_secret" (empty = off), <key> from KEYS below
  mcp_apps.set_site(id, a)   the customer's own address, for a service that has one per customer
  mcp_apps.listing() rows    "needs_site": true while such a service has no address yet"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_signin_provider import Provider, approve  # noqa: E402

from meshpool_harness import mcp_apps as CN  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REDIRECT = "http://127.0.0.1:8765/oauth/callback"
LATER = "http://127.0.0.1:8766/oauth/callback"           # port 8765 was taken when the app started: it takes the next
KEYS = {"google-gmail": "google", "google-calendar": "google", "google-drive": "google", "slack": "slack",
        "hubspot": "hubspot", "box": "box", "docusign": "docusign", "mailchimp": "mailchimp",
        "crunchbase": "crunchbase", "salesforce": "salesforce", "lseg": "lseg",
        "pitchbook": "pitchbook", "asana": "asana"}
NEW = ["shopify", "odoo", "salesforce"]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "mcp.json"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    for k in set(KEYS.values()):
        for part in ("ID", "SECRET"):
            monkeypatch.delenv(f"MESHPOOL_{k.upper()}_CLIENT_{part}", raising=False)
    (tmp_path / "mh").mkdir()
    return tmp_path / "mh"


@pytest.fixture()
def ship(tmp_path, monkeypatch):
    """ship(slack_client_id="..."): this build carries these values in defaults/build.json, and nothing else."""
    def go(**values):
        (tmp_path / "app" / "defaults").mkdir(parents=True, exist_ok=True)
        (tmp_path / "app" / "defaults" / "build.json").write_text(json.dumps(values), encoding="utf-8")
        monkeypatch.setattr(CN.C, "APP", tmp_path / "app")
    return go


@pytest.fixture()
def provider(monkeypatch):
    """provider("slack", auth=...): a stand-in for that service; the catalog entry points at it for this test."""
    made = []

    def go(*cids, **kw):
        p = Provider(**kw)
        made.append(p)
        for cid in cids:
            monkeypatch.setitem(_entry(cid), "url", p.base + "/mcp")
        return p
    yield go
    for p in made:
        p.stop()


def _entry(cid: str) -> dict:
    try:
        return CN.get(cid)
    except KeyError:
        pytest.fail(f"{cid} is not in the connector directory")


def _row(cid: str) -> dict:
    return next(r for r in CN.listing() if r["id"] == cid)


def _sign_in(cid: str, redirect: str = REDIRECT) -> dict:
    back = approve(CN.begin(cid, redirect))
    assert "refused" not in back, back
    assert CN.finish(back["state"], back["code"]) == CN.get(cid)["name"]
    return back


def _store(home: Path) -> dict:
    return json.loads((home / "mcp-auth.json").read_text(encoding="utf-8"))


# ---------- the shared client -----------------------------------------------------------------------------------------

def test_the_list_above_is_every_service_that_needs_a_client():
    need = {c["id"] for c in CN.CATALOG if c.get("needs_client")}
    assert need - set(KEYS) == set(), "a service that needs a client has no build.json key in KEYS"
    assert set(KEYS) - need == set(), "listed here but not in the directory as a service that needs a client"


@pytest.mark.parametrize("cid", KEYS)
def test_one_id_in_the_build_makes_it_one_click(home, ship, provider, cid):
    p = provider(cid, loopback=KEYS[cid] == "google")
    p.add_client("made-up-id", [REDIRECT])
    ship(**{f"{KEYS[cid]}_client_id": "made-up-id"})
    assert not _row(cid)["needs_client"], f"{cid} still asks the customer for a client of their own"
    _sign_in(cid)
    assert CN.check(cid)["tools"] == ["echo"]
    d = _store(home)                                             # an hour later the token renews by itself
    d[cid]["expires_at"] = time.time() - 5
    (home / "mcp-auth.json").write_text(json.dumps(d), encoding="utf-8")
    assert CN.check(cid)["ok"] and _store(home)[cid]["access_token"] != d[cid]["access_token"]
    assert not _row(cid)["own_client"], "meshpool's client is shown as the customer's own"


@pytest.mark.parametrize("cid", KEYS)
def test_without_an_id_it_stays_off(home, ship, cid):
    ship(**{f"{k}_client_id": "" for k in KEYS.values()})
    _entry(cid)
    assert _row(cid)["needs_client"]
    with pytest.raises(CN.NeedsClient):
        CN.begin(cid, REDIRECT)


@pytest.mark.parametrize("key", sorted(set(KEYS.values())))
def test_the_build_file_has_a_place_for_each_id(key):
    assert f"{key}_client_id" in json.loads((ROOT / "app/defaults/build.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("key", sorted(set(KEYS.values())))
def test_the_owner_page_says_how_to_register_each_one(key):
    """One part per service: where to go, the redirect address to enter, and the key in build.json the id goes in."""
    text = (ROOT / "OWNER_ACTIONS.md").read_text(encoding="utf-8")
    parts = [s for s in re.split(r"(?m)^#{2,4} ", text) if f"{key}_client_id" in s]
    assert parts, f"OWNER_ACTIONS.md never says where the {key} client id goes"
    assert any("https://" in s and "/oauth/callback" in s and len(re.findall(r"(?m)^\s*\d+\. ", s)) >= 3 for s in parts), \
        f"the {key} part needs numbered steps, the developer console's address and the redirect address"


def test_the_customers_own_client_wins_over_the_shared_one(home, ship, provider):
    p = provider("google-gmail", loopback=True)
    p.add_client("shared-id", [REDIRECT])
    p.add_client("their-own-id", [REDIRECT])
    ship(google_client_id="shared-id")
    CN.set_client("google-gmail", "their-own-id")
    _sign_in("google-gmail")
    assert p.calls[-1]["client_id"] == "their-own-id" and _row("google-gmail")["own_client"]


def test_a_new_shared_id_replaces_the_one_an_older_build_signed_in_with(home, ship, provider):
    """The owner replaces a client (a leaked secret, a new project). Whoever signed in with the old one is asked to sign
    in again, and that sign-in uses the new id."""
    p = provider("google-gmail", loopback=True)
    p.add_client("old-id", [REDIRECT])
    ship(google_client_id="old-id")
    _sign_in("google-gmail")
    del p.clients["old-id"]
    p.add_client("new-id", [REDIRECT])
    ship(google_client_id="new-id")
    url = CN.begin("google-gmail", REDIRECT)
    assert "client_id=new-id" in url, "the removed client is used again: the service refuses every new sign-in"


# ---------- how a client is used, shared or the customer's own --------------------------------------------------------

@pytest.mark.parametrize("auth", ["client_secret_post", "client_secret_basic"])
@pytest.mark.parametrize("whose", ["shared", "own"])
def test_the_secret_is_sent_the_way_the_service_asks(home, ship, provider, auth, whose):
    p = provider("google-drive", auth=auth, loopback=True)
    p.add_client("made-up-id", [REDIRECT], "made-up-secret")
    if whose == "shared":
        ship(google_client_id="made-up-id", google_client_secret="made-up-secret")
    else:
        CN.set_client("google-drive", "made-up-id", "made-up-secret")
    _sign_in("google-drive")
    assert CN.check("google-drive")["ok"]


def test_one_google_client_serves_gmail_calendar_and_drive(home, provider):
    p = provider("google-gmail", "google-calendar", "google-drive", loopback=True)
    p.add_client("their-own-id", [REDIRECT])
    CN.set_client("google-gmail", "their-own-id")
    _sign_in("google-gmail")
    for cid in ("google-calendar", "google-drive"):
        assert _row(cid)["own_client"] or not _row(cid)["needs_client"], f"{cid} asks for the same Google client again"
        _sign_in(cid)


def test_another_port_is_explained_before_the_service_refuses_it(home, provider):
    """The app takes the next free port when 8765 is in use, so the redirect address changes. A service that compares it
    letter for letter shows its own error page, and meshpool waits for five minutes and says nothing."""
    p = provider("slack")
    p.add_client("their-own-id", [REDIRECT])
    CN.set_client("slack", "their-own-id")
    _sign_in("slack")
    try:
        url = CN.begin("slack", LATER)
    except ValueError as e:
        assert LATER in str(e) or REDIRECT in str(e)             # says which address to add, or which one is busy
    else:
        assert "refused" not in approve(url), "the browser opens on the service's error page"


def test_the_message_points_at_the_place_the_form_is(home):
    """The client form is on the service's own card; "More options" is the form for adding another app."""
    with pytest.raises(CN.NeedsClient) as e:
        CN.begin("slack", REDIRECT)
    assert "More options" not in str(e.value)


# ---------- Shopify, Odoo and Salesforce --------------------------------------------------------------------------------

@pytest.mark.parametrize("cid", NEW)
def test_the_new_services_are_listed_and_found(home, cid):
    c = _entry(cid)
    r = _row(cid)
    assert r["name"].lower() == cid and r["description"].endswith(".") and r["category"] in CN.CATEGORIES
    assert len(r["keywords"].split()) >= 2 and not r["connected"]
    assert r.get("needs_site") or c["url"].startswith("https://")


@pytest.mark.parametrize("cid", ["odoo", "shopify"])
def test_a_service_with_one_address_per_customer_asks_for_it(home, cid):
    _entry(cid)
    host = {"odoo": "acme.odoo.com", "shopify": "acme-test.myshopify.com"}[cid]
    if cid == "shopify" and not _row(cid).get("needs_site"):
        pytest.skip("Shopify signs in at one fixed address in this build")
    assert _row(cid)["needs_site"]
    for bad in ("", "not an address", "http://" + host, "https://user:pw@" + host):
        with pytest.raises(ValueError):
            CN.set_site(cid, bad)
    assert _row(cid)["needs_site"] and CN.spec_for(cid) is None
    CN.set_site(cid, f" https://{host}/web?debug=1#home ")       # copied from the browser's address bar
    assert not _row(cid)["needs_site"]
    assert urllib.parse.urlparse(_row(cid)["url"]).netloc == host
    CN.set_site(cid, host)                                       # typed without https://
    assert _row(cid)["url"].startswith("https://" + host)


# ---------- the app on another port, and what happens to a client later ---------------------------------------------------

def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def registered(provider, home):
    """The customer's Slack client, registered with an address the app is not on now."""
    from meshpool_harness import signin_port
    port = _free_port()
    there = f"http://127.0.0.1:{port}/oauth/callback"
    provider("slack").add_client("their-own-id", [there])
    CN.set_client("slack", "their-own-id", "", there)
    yield port
    signin_port.close(port)


def test_meshpool_listens_on_the_registered_port_for_the_sign_in(registered):
    """The browser comes back to the registered address, whatever port the app is on, and the page there says it worked."""
    import urllib.request
    with urllib.request.urlopen(CN.begin("slack", LATER), timeout=10) as r:      # follows the redirect like a browser
        page = r.read().decode()
    assert "Slack is connected" in page and _row("slack")["connected"]
    for _ in range(50):                                                          # and it stops listening afterwards
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{registered}/", timeout=2)
        except urllib.error.HTTPError:
            time.sleep(0.1)
        except OSError:
            return
    pytest.fail("still listening after the sign-in")


def test_a_busy_registered_port_is_said_before_the_browser_opens(registered):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", registered))
        s.listen()
        with pytest.raises(ValueError) as e:
            CN.begin("slack", LATER)
    assert f"port {registered}" in str(e.value) and LATER in str(e.value)


def test_the_localhost_spelling_can_be_registered(home, provider):
    local = REDIRECT.replace("127.0.0.1", "localhost")
    p = provider("slack")
    p.add_client("their-own-id", [local])
    CN.set_client("slack", "their-own-id", "", local)
    assert _sign_in("slack")["redirect"] == local


def test_a_shared_client_registered_as_localhost(home, ship, provider):
    local = REDIRECT.replace("127.0.0.1", "localhost")
    provider("slack").add_client("made-up-id", [local])
    ship(slack_client_id="made-up-id", slack_redirect=local)
    assert _sign_in("slack")["redirect"] == local
    ship(slack_client_id="made-up-id", slack_redirect="https://elsewhere.test/oauth/callback")
    assert "elsewhere" not in CN.begin("slack", REDIRECT)            # a build can only name this computer


def test_a_failed_sign_in_is_said_in_the_app_too(home, provider):
    p = provider("slack", auth="client_secret_post")
    p.add_client("their-own-id", [REDIRECT], "right")
    CN.set_client("slack", "their-own-id", "wrong", REDIRECT)
    back = approve(CN.begin("slack", REDIRECT))
    with pytest.raises(ValueError):
        CN.finish(back["state"], back["code"])
    assert "refused the sign-in" in _row("slack")["signin_error"]
    CN.begin("slack", REDIRECT)
    assert _row("slack")["signin_error"] == ""


def test_disconnecting_keeps_the_customers_client_until_they_remove_it(home, provider):
    p = provider("google-gmail", "google-drive", loopback=True)
    p.add_client("their-own-id", [REDIRECT])
    CN.set_client("google-gmail", "their-own-id")
    _sign_in("google-gmail")
    CN.disconnect("google-gmail")
    assert not _row("google-gmail")["connected"] and _row("google-gmail")["own_client"]
    assert "access_token" not in json.dumps(_store(home))
    CN.forget_client("google-gmail")
    assert _row("google-gmail")["needs_client"] and not _row("google-drive")["own_client"]
    assert "their-own-id" not in (home / "mcp-auth.json").read_text()


def test_every_guide_step_has_words_in_both_languages(home):
    from meshpool_harness import connector_clients as CC
    for lang in ("en", "ar"):
        words = json.loads((ROOT / f"app/meshpool_harness/ui/strings/{lang}.json").read_text(encoding="utf-8"))
        for g in [*CC.GUIDES.values(), CC.OWN]:
            for key in [k for k, *_ in g["steps"]] + [g[k] for k in ("note", "link") if g.get(k)]:
                assert words.get(key), f"{key} in {lang}.json"
    assert {c["id"] for c in CN.listing() if c["needs_client"] or c["auth"] == "site"} == set(CC.GUIDES)
    assert "Gmail API" in " ".join(CC.guide_text("google-gmail")) and "{" not in " ".join(CC.guide_text("google-gmail"))
