"""Sign-in clients for the services that do not let other apps register themselves (Gmail, Slack, HubSpot, ...).

Such a service signs in only apps it knows. There are two ways to be known:

  - meshpool's own client, registered once by the owner (OWNER_ACTIONS.md) and shipped in defaults/build.json as
    "<key>_client_id". It is off while that value is empty, which is how every one of them ships today.
  - the customer's own client. Until meshpool has one, the service's card shows a short guide: GUIDES below, with the
    words in ui/strings (the terminal prints the same steps in English).

Nothing here is secret: the repository is public, so a service that insists on a client secret stays on the customer's
own client (Google is the exception: it says itself that a desktop client's secret is not one)."""
from __future__ import annotations

import json
import os
import re
import urllib.parse
from pathlib import Path

from meshpool_harness import config as C

KEYS = ("google", "slack", "hubspot", "box", "docusign", "mailchimp", "crunchbase", "salesforce", "lseg", "pitchbook",
        "asana")
# The one address the owner registers for a shared client. The app may be on another port (8765 was taken when it
# started); mcp_apps then listens on this one for the length of the sign-in (signin_port.py).
REDIRECT = "http://127.0.0.1:8765/oauth/callback"
LOOPBACK = re.compile(r"http://(127\.0\.0\.1|localhost):\d{2,5}/oauth/callback", re.I)


def _build() -> dict:
    try:
        d = json.loads((C.APP / "defaults" / "build.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _setting(name: str) -> str:
    return str(os.environ.get(name) or C.read().get(name) or "").strip()


def shared(key: str) -> dict | None:
    """meshpool's own client for this provider, or None while the build has none. MESHPOOL_<KEY>_CLIENT_ID (and
    _SECRET) in the environment or the config file wins over the build, so a company can set its own for everyone."""
    cid, sec = _setting(f"MESHPOOL_{key.upper()}_CLIENT_ID"), _setting(f"MESHPOOL_{key.upper()}_CLIENT_SECRET")
    if not cid:
        b = _build()
        cid, sec = (str(b.get(f"{key}_client_{part}") or "").strip() for part in ("id", "secret"))
    if not cid:
        return None
    return {"client_id": cid, "shipped": True, **({"client_secret": sec} if sec else {})}


def shared_redirect(key: str) -> str:
    """The address the shared client is registered with: REDIRECT, or "<key>_redirect" in build.json for a service
    whose console takes only the localhost spelling. Anything but an address on this computer is ignored."""
    v = str(_build().get(f"{key}_redirect") or "").strip()
    return v if LOOPBACK.fullmatch(v) else REDIRECT


def port(redirect: str) -> int:
    return urllib.parse.urlparse(redirect).port or 80


# ---------- the guide on a service's card -----------------------------------------------------------------------------
# One step is (string key, picture, the button or field to look for, values for the text). The pictures are drawn by
# ui/connectors.js; the names inside them are the ones on the service's own page, so they are not translated.

def _google(api: str) -> dict:
    v = {"api": f"{api} API", "mcp": f"{api} MCP API"}
    return {"console": "https://console.cloud.google.com/apis/credentials", "note": "cg.google.note", "redirect": False,
            "steps": [("cg.google.1", "button", "New project", {}), ("cg.google.2", "switch", v["api"], v),
                      ("cg.google.3", "field", "Test users", {}), ("cg.google.4", "button", "Desktop app", {}),
                      ("cg.paste", "keys", "", {})]}


def _vendor(name: str, page: str) -> dict:
    """A data vendor with no page where a customer makes an app: its account team approves the app for the firm."""
    v = {"name": name}
    return {"console": page, "why": "cg.vendor.why",
            "steps": [("cg.vendor.1", "button", "MCP", v), ("cg.vendor.2", "field", "Redirect URL", v),
                      ("cg.vendor.3", "keys", "", v)]}


GUIDES = {
    "google-gmail": _google("Gmail"),
    "google-calendar": _google("Google Calendar"),
    "google-drive": _google("Google Drive"),
    "slack": {"console": "https://api.slack.com/apps",
              "steps": [("cg.slack.1", "button", "Create New App", {}), ("cg.slack.2", "field", "Redirect URLs", {}),
                        ("cg.slack.3", "switch", "User token scopes", {}), ("cg.slack.4", "keys", "", {})]},
    "hubspot": {"console": "https://developers.hubspot.com/",
                "steps": [("cg.hubspot.1", "button", "Create MCP auth app", {}),
                          ("cg.redirect", "field", "Redirect URL", {}), ("cg.paste", "keys", "", {})]},
    "box": {"console": "https://app.box.com/developers/console",
            "steps": [("cg.box.1", "button", "Create new app", {}), ("cg.box.2", "field", "Redirect URIs", {}),
                      ("cg.box.3", "switch", "Application scopes", {}), ("cg.paste", "keys", "", {})]},
    "docusign": {"console": "https://admin.docusign.com/",
                 "steps": [("cg.docusign.1", "button", "Add app", {}), ("cg.docusign.2", "field", "Redirect URIs", {}),
                           ("cg.docusign.3", "keys", "", {})]},
    "mailchimp": {"console": "https://admin.mailchimp.com/account/oauth2/",
                  "steps": [("cg.mailchimp.1", "button", "Register an app", {}),
                            ("cg.redirect", "field", "Redirect URI", {}), ("cg.paste", "keys", "", {})]},
    "crunchbase": {"console": "https://www.crunchbase.com/",
                   "steps": [("cg.crunchbase.1", "button", "New app", {}), ("cg.redirect", "field", "Redirect URL", {}),
                             ("cg.paste", "keys", "", {})]},
    "salesforce": {"console": "https://login.salesforce.com/",
                   "steps": [("cg.salesforce.1", "button", "New External Client App", {}),
                             ("cg.salesforce.2", "field", "Callback URL", {}),
                             ("cg.salesforce.3", "switch", "MCP Servers", {}), ("cg.salesforce.4", "keys", "", {})]},
    "asana": {"console": "https://app.asana.com/0/my-apps",
              "steps": [("cg.asana.1", "button", "Create new app", {}), ("cg.asana.2", "field", "Redirect URL", {}),
                        ("cg.asana.3", "switch", "Manage distribution", {}), ("cg.paste", "keys", "", {})]},
    "lseg": _vendor("LSEG", "https://www.lseg.com/en/solutions/ai-finance-solutions/lseg-mcp"),
    "pitchbook": _vendor("PitchBook",
                         "https://pitchbook.com/help/getting-started-with-pitchbook-premium-connector"),
    # signed in with a key, not in the browser (site_apps.py)
    "odoo": {"console": "https://www.odoo.com/documentation/master/developer/reference/external_api.html",
             "link": "cg.odoo.link", "note": "cg.odoo.note", "redirect": False,
             "steps": [("cg.odoo.1", "button", "Account Security", {}), ("cg.odoo.2", "button", "New API Key", {}),
                       ("cg.odoo.3", "keys", "", {})]},
    "shopify": {"console": "https://dev.shopify.com/dashboard", "redirect": False,
                "steps": [("cg.shopify.1", "button", "Create app", {}), ("cg.shopify.2", "field", "Scopes", {}),
                          ("cg.shopify.3", "button", "Install app", {}), ("cg.shopify.4", "keys", "", {})]},
}
# An app the user added by address that turns out to need a client.
OWN = {"console": "", "steps": [("cg.own.1", "button", "New app", {}), ("cg.redirect", "field", "Redirect URL", {}),
                                ("cg.paste", "keys", "", {})]}


def guide(cid: str) -> dict:
    """The guide for a service as the page draws it: {"console", "link", "why", "note", "redirect", "steps"}."""
    g = GUIDES.get(cid) or OWN
    return {"console": g["console"], "link": g.get("link") or "cg.open", "note": g.get("note") or "",
            "why": g.get("why") or "",
            "redirect": g.get("redirect", True),
            "steps": [{"key": k, "pic": pic, "label": label, "values": v} for k, pic, label, v in g["steps"]]}


def words() -> dict:
    """The interface's English strings: the terminal prints the same guide."""
    return json.loads((Path(__file__).parent / "ui" / "strings" / "en.json").read_text(encoding="utf-8"))


def guide_text(cid: str) -> list[str]:
    """The same steps in plain English, for the terminal, then the note if there is one."""
    en, g = words(), guide(cid)
    out = [re.sub(r"\{(\w+)\}", lambda m: str(s["values"].get(m.group(1), m.group(0))), en[s["key"]]) for s in g["steps"]]
    return out + ([en[g["note"]]] if g["note"] else [])
