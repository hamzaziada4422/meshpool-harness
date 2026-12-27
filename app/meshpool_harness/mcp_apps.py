"""Connectors: remote MCP servers for the apps people work in (GitHub, Jira and Confluence, Linear, Notion, ...).

A connector is an MCP server Meshpool knows how to sign in to. Sign-in follows the MCP authorization spec:
protected-resource metadata, authorization-server metadata, dynamic client registration, then the authorization
code flow with PKCE and a loopback redirect to Meshpool's own local server (/oauth/callback). Tokens live in
<home>/mcp-auth.json (owner-only) and refresh on their own. Token connectors (GitHub) use a saved setting instead.

Connected connectors are added to the MCP servers every harness gets (Meshpool, Hermes, Pi), each with a fresh
Authorization header, so one sign-in serves all of them. Standard library only. Microsoft 365 is the one local
connector: a pinned MCP server run on this computer, signed in with Microsoft's device code (ms365_start/ms365_poll).

Everything happens between this computer and the app's own servers: Meshpool runs no server of its own and never sees
a token. Apps that do not let other apps register themselves (Slack, HubSpot, Google and a few others) sign in with
meshpool's own client when the build has one, else with a client ID the user creates in that app's developer settings
(connector_clients.py: both, and the guide on the card). Odoo and Shopify have one address per customer and are signed in
to with a key: "site" connectors, run on this computer by site_apps.py.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import re
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from meshpool_harness.core import http as _HTTP
from pathlib import Path

from meshpool_harness import __version__ as _VERSION
from meshpool_harness import config as C
from meshpool_harness import connector_clients as CC
from meshpool_harness import fsio

# Every entry was checked against the live server: it answers, publishes how to sign in, and (for "oauth") lets other
# apps register themselves, or (with "needs_client") takes the user's own client ID. testkit/connectors_live.py
# re-checks them all. "category" groups them in the app.
# "client_key" names meshpool's own client in defaults/build.json for a service that signs in only apps it knows, and
# "any_port" is a service that takes any port on this computer as the redirect address (a desktop client, RFC 8252).
_GOOGLE = {"auth_params": {"access_type": "offline", "prompt": "consent"}, "needs_client": True, "client_key": "google",
           "any_port": True}


def _c(cid, name, url, desc, category, auth="oauth", **kw):
    return {"id": cid, "name": name, "url": url, "auth": auth, "description": desc, "category": category, **kw}


CATALOG = [
    # Engineering
    _c("github", "GitHub", "https://api.githubcopilot.com/mcp/", "Repositories, issues, pull requests, Actions runs and "
       "code search.", "Engineering", auth="token", token_key="GITHUB_TOKEN",
       token_help="Or create a token (repo and workflow access) at github.com/settings/tokens/new and paste it."),
    _c("gitlab", "GitLab", "https://gitlab.com/api/v4/mcp", "Issues, merge requests, pipelines and code on GitLab.com.",
       "Engineering"),
    _c("linear", "Linear", "https://mcp.linear.app/mcp", "Find, create and update Linear issues, projects and comments.",
       "Engineering"),
    _c("atlassian", "Jira and Confluence", "https://mcp.atlassian.com/v1/mcp", "Search, create and update Jira issues "
       "and Confluence pages in your Atlassian site.", "Engineering"),
    _c("sentry", "Sentry", "https://mcp.sentry.dev/mcp", "Look up errors, issues, traces and releases in Sentry.",
       "Engineering"),
    _c("vercel", "Vercel", "https://mcp.vercel.com", "Projects, deployments, build logs and domains on Vercel.",
       "Engineering"),
    _c("netlify", "Netlify", "https://netlify-mcp.netlify.app/mcp", "Sites, deploys, forms and environment variables "
       "on Netlify.", "Engineering"),
    _c("cloudflare", "Cloudflare", "https://bindings.mcp.cloudflare.com/mcp", "Workers, KV, R2 and D1 in your "
       "Cloudflare account.", "Engineering"),
    _c("supabase", "Supabase", "https://mcp.supabase.com/mcp", "Databases, tables, SQL, edge functions and logs in "
       "your Supabase projects.", "Engineering"),
    _c("neon", "Neon", "https://mcp.neon.tech/mcp", "Postgres projects, branches and SQL on Neon.", "Engineering"),
    _c("prisma", "Prisma Postgres", "https://mcp.prisma.io/mcp", "Prisma Postgres databases, schemas and migrations.",
       "Engineering"),
    _c("posthog", "PostHog", "https://mcp.posthog.com/mcp", "Product analytics, insights, feature flags and errors in "
       "PostHog.", "Engineering"),
    _c("jam", "Jam", "https://mcp.jam.dev/mcp", "Bug reports with console logs, network requests and repro steps from "
       "Jam.", "Engineering"),
    _c("context7", "Context7", "https://mcp.context7.com/mcp", "Up-to-date docs and code examples for thousands of "
       "libraries. No sign-in.", "Engineering", auth="none"),
    _c("deepwiki", "DeepWiki", "https://mcp.deepwiki.com/mcp", "Ask questions about any public GitHub repository. No "
       "sign-in.", "Engineering", auth="none"),
    _c("cloudflare-docs", "Cloudflare Docs", "https://docs.mcp.cloudflare.com/mcp", "Search Cloudflare's "
       "documentation. No sign-in.", "Engineering", auth="none"),
    _c("huggingface", "Hugging Face", "https://huggingface.co/mcp", "Search models, datasets, Spaces and papers on "
       "Hugging Face. No sign-in.", "Engineering", auth="none"),
    # Work and documents
    _c("google-gmail", "Gmail", "https://gmailmcp.googleapis.com/mcp/v1", "Search, read, label and draft email in "
       "Gmail.", "Work and documents", scopes=["https://www.googleapis.com/auth/gmail.modify"], **_GOOGLE),
    _c("google-calendar", "Google Calendar", "https://calendarmcp.googleapis.com/mcp/v1", "Events, free time and "
       "invitations in Google Calendar.", "Work and documents", scopes=["https://www.googleapis.com/auth/calendar"],
       **_GOOGLE),
    _c("google-drive", "Google Drive", "https://drivemcp.googleapis.com/mcp/v1", "Find, read, create and copy files "
       "in Google Drive.", "Work and documents", scopes=["https://www.googleapis.com/auth/drive"], **_GOOGLE),
    _c("slack", "Slack", "https://mcp.slack.com/mcp", "Search and read channels, threads and canvases, and post "
       "messages in Slack.", "Work and documents", needs_client=True, client_key="slack"),
    _c("notion", "Notion", "https://mcp.notion.com/mcp", "Search, read and write Notion pages and databases.",
       "Work and documents"),
    # Asana's first server (/sse) registered apps by itself; it was replaced by this one, which does not
    _c("asana", "Asana", "https://mcp.asana.com/v2/mcp", "Tasks, projects, goals and comments in Asana.",
       "Work and documents", needs_client=True, client_key="asana"),
    _c("clickup", "ClickUp", "https://mcp.clickup.com/mcp", "Tasks, lists, docs and comments in ClickUp.",
       "Work and documents"),
    _c("monday", "monday.com", "https://mcp.monday.com/mcp", "Boards, items, updates and docs in monday.com.",
       "Work and documents"),
    _c("airtable", "Airtable", "https://mcp.airtable.com/mcp", "Read and update Airtable bases, tables and records.",
       "Work and documents"),
    _c("dropbox", "Dropbox", "https://mcp.dropbox.com/mcp", "Find, read and share files in Dropbox.",
       "Work and documents"),
    _c("box", "Box", "https://mcp.box.com", "Search, read and organise files in Box.", "Work and documents",
       needs_client=True, client_key="box"),
    _c("egnyte", "Egnyte", "https://mcp-server.egnyte.com/mcp", "Find, read and upload files in Egnyte. Needs an "
       "Egnyte account.", "Work and documents"),
    _c("miro", "Miro", "https://mcp.miro.com/", "Read and create boards, sticky notes and diagrams in Miro.",
       "Work and documents"),
    _c("granola", "Granola", "https://mcp.granola.ai/mcp", "Your meeting notes and transcripts from Granola.",
       "Work and documents"),
    _c("fireflies", "Fireflies", "https://api.fireflies.ai/mcp", "Meeting transcripts, summaries and action items "
       "from Fireflies.", "Work and documents"),
    _c("otter", "Otter", "https://mcp.otter.ai/mcp", "Meeting transcripts and summaries from Otter.",
       "Work and documents"),
    _c("tldv", "tl;dv", "https://mcp.tldv.io/mcp", "Meeting recordings, transcripts and notes from tl;dv.",
       "Work and documents"),
    _c("docusign", "Docusign", "https://mcp.docusign.com/mcp", "Agreements, envelopes and their status in Docusign.",
       "Work and documents", needs_client=True, client_key="docusign"),
    _c("zapier", "Zapier", "https://mcp.zapier.com/api/mcp/mcp", "Run the actions you set up in Zapier across "
       "thousands of apps.", "Work and documents"),
    _c("make", "Make", "https://mcp.make.com/mcp", "Run your Make scenarios as tools.", "Work and documents"),
    _c("pipedream", "Pipedream", "https://mcp.pipedream.net/v2", "Thousands of app actions through Pipedream.",
       "Work and documents"),
    # Sales and marketing
    _c("hubspot", "HubSpot", "https://mcp.hubspot.com/", "Contacts, companies, deals, tickets and notes in your "
       "HubSpot CRM.", "Sales and marketing", needs_client=True, client_key="hubspot"),
    # The address a published sales plugin uses; the one entry not checked against the live service yet
    # (OWNER_ACTIONS.md, "Salesforce", says how)
    _c("salesforce", "Salesforce", "https://api.salesforce.com/platform/mcp/v1/platform/headless-360", "Accounts, "
       "contacts, opportunities, cases and reports in your Salesforce org.", "Sales and marketing", needs_client=True,
       client_key="salesforce", scopes=["mcp_api", "refresh_token"]),
    _c("attio", "Attio", "https://mcp.attio.com/mcp", "People, companies, deals and notes in your Attio CRM.",
       "Sales and marketing"),
    _c("close", "Close", "https://mcp.close.com/mcp", "Leads, contacts, opportunities and activities in Close.",
       "Sales and marketing"),
    _c("apollo", "Apollo", "https://mcp.apollo.io/mcp", "Find and enrich people and companies, and manage contacts "
       "and sequences in Apollo.io.", "Sales and marketing"),
    _c("lusha", "Lusha", "https://mcp.lusha.com/mcp", "Find and enrich contacts and companies with Lusha.",
       "Sales and marketing"),
    _c("instantly", "Instantly", "https://mcp.instantly.ai/mcp", "Campaigns, leads, replies and analytics in "
       "Instantly.", "Sales and marketing", auth="token", token_key="INSTANTLY_API_KEY",
       token_help="Create an API key in Instantly under Settings, Integrations, API keys, and paste it."),
    _c("intercom", "Intercom", "https://mcp.intercom.com/mcp", "Conversations, contacts and help articles in "
       "Intercom.", "Sales and marketing"),
    _c("mailchimp", "Mailchimp", "https://mcp.mailchimp.com/mcp", "Audiences, campaigns and reports in Mailchimp.",
       "Sales and marketing", needs_client=True, client_key="mailchimp"),
    _c("semrush", "Semrush", "https://mcp.semrush.com/v1/mcp", "Keyword, traffic and competitor research from "
       "Semrush.", "Sales and marketing"),
    _c("similarweb", "Similarweb", "https://mcp.similarweb.com/mcp", "Website traffic, engagement and market data "
       "from Similarweb.", "Sales and marketing"),
    _c("wix", "Wix", "https://mcp.wix.com/mcp", "Sites, stores, bookings and content in Wix.", "Sales and marketing"),
    _c("webflow", "Webflow", "https://mcp.webflow.com/mcp", "Sites, pages and CMS collections in Webflow.",
       "Sales and marketing"),
    _c("canva", "Canva", "https://mcp.canva.com/mcp", "Search, create and export Canva designs.",
       "Sales and marketing"),
    _c("gamma", "Gamma", "https://mcp.gamma.app/mcp", "Create presentations, documents and web pages with Gamma.",
       "Sales and marketing"),
    # Finance and data
    _c("stripe", "Stripe", "https://mcp.stripe.com", "Customers, payments, subscriptions and the Stripe docs.",
       "Finance and data"),
    _c("paypal", "PayPal", "https://mcp.paypal.com/mcp", "Invoices, orders, payments and disputes in PayPal.",
       "Finance and data"),
    _c("square", "Square", "https://mcp.squareup.com/sse", "Payments, orders, customers and catalog in Square.",
       "Finance and data", type="sse"),
    _c("crunchbase", "Crunchbase", "https://mcp.crunchbase.com/mcp", "Companies, funding rounds and investors. "
       "Needs a Crunchbase account with API access.", "Finance and data", needs_client=True, client_key="crunchbase"),
    _c("morningstar", "Morningstar", "https://mcp.morningstar.com/mcp", "Fund, stock and market data. Needs a "
       "Morningstar licence.", "Finance and data"),
    _c("sp-global", "S&P Capital IQ", "https://kfinance.kensho.com/integrations/mcp", "Company financials, estimates and "
       "prices. Needs an S&P Capital IQ licence.",
       "Finance and data"),
    _c("factset", "FactSet", "https://mcp.factset.com/content/v1", "Fundamentals, estimates, prices and ownership. "
       "Needs a FactSet licence.", "Finance and data"),
    _c("daloopa", "Daloopa", "https://mcp.daloopa.com/server/mcp", "Company financials and KPIs. Needs a Daloopa "
       "account.", "Finance and data"),
    _c("pitchbook", "PitchBook", "https://premium.mcp.pitchbook.com/mcp", "Private-market deals, companies "
       "and investors. Needs a PitchBook licence.", "Finance and data",
       needs_client=True, client_key="pitchbook"),     # its sign-in service takes only apps PitchBook approved
    # Its sign-in service answers, but refuses to register an app by itself (checked 2026-12-27)
    _c("lseg", "LSEG", "https://api.analytics.lseg.com/lfa/mcp", "Fundamentals, estimates, macro and bond data, and "
       "Reuters News. Needs an LSEG licence.", "Finance and data", needs_client=True, client_key="lseg"),
    _c("aiera", "Aiera", "https://mcp-pub.aiera.com", "Earnings calls, transcripts, events and company filings. Needs "
       "an Aiera subscription.", "Finance and data"),
    _c("chronograph", "Chronograph", "https://ai.chronograph.pe/mcp", "Your private-market funds and portfolio "
       "companies. Needs a Chronograph client login.", "Finance and data"),
    _c("exa", "Exa", "https://mcp.exa.ai/mcp", "Web search and page contents built for agents. No sign-in.",
       "Finance and data", auth="none"),
    _c("firecrawl", "Firecrawl", "https://mcp.firecrawl.dev/mcp", "Scrape and search the web into clean text. No "
       "sign-in.", "Finance and data", auth="none"),
]
# How people look for an app: by what they want done. Each connector gets one group (the order of both tables below is
# the order in the app, market data first: finance work starts from it) and the words people search with, so "email" finds Gmail and Microsoft 365 and "crm" finds HubSpot.
CATEGORIES = ["Market data and research", "Email and calendar", "Files and documents", "Projects and tasks",
              "Chat and meetings", "CRM and sales", "Marketing and web", "Design and content", "Finance and payments",
              "Automation", "Developer tools", "Cloud and databases"]
_GROUPS = {
    "sp-global": ("Market data and research", "capital iq capiq s&p spglobal kensho kfinance financials estimates "
                                              "comps market data licensed"),
    "factset": ("Market data and research", "factset financials estimates comps market data licensed"),
    "bloomberg": ("Market data and research", "bloomberg terminal blpapi bbg market data prices estimates licensed"),
    "lseg": ("Market data and research", "lseg refinitiv eikon workspace reuters news datastream financials estimates "
                                         "macro bonds market data licensed"),
    "pitchbook": ("Market data and research", "pitchbook deals private markets comps venture licensed"),
    "morningstar": ("Market data and research", "funds stocks equities market data"),
    "daloopa": ("Market data and research", "daloopa financials kpis models market data licensed"),
    "aiera": ("Market data and research", "aiera earnings calls transcripts events filings licensed"),
    "chronograph": ("Market data and research", "chronograph private equity credit portfolio funds monitoring licensed"),
    "crunchbase": ("Market data and research", "companies funding investors private markets"),
    "exa": ("Market data and research", "web search research"),
    "firecrawl": ("Market data and research", "web scrape crawl research"),
    "google-gmail": ("Email and calendar", "email mail inbox google gmail"),
    "google-calendar": ("Email and calendar", "calendar meetings schedule events google"),
    "microsoft-365": ("Email and calendar", "outlook email mail inbox calendar onedrive excel word powerpoint office "
                                            "microsoft contacts todo onenote"),
    "google-drive": ("Files and documents", "files docs sheets slides storage google drive"),
    "dropbox": ("Files and documents", "files storage share"),
    "box": ("Files and documents", "files storage share"),
    "egnyte": ("Files and documents", "files storage share data room"),
    "notion": ("Files and documents", "wiki notes docs pages database"),
    "docusign": ("Files and documents", "esign signature contracts agreements"),
    "airtable": ("Files and documents", "spreadsheet database tables records"),
    "linear": ("Projects and tasks", "issues tickets projects bugs"),
    "atlassian": ("Projects and tasks", "jira confluence issues tickets wiki"),
    "asana": ("Projects and tasks", "tasks projects todo"),
    "clickup": ("Projects and tasks", "tasks projects docs"),
    "monday": ("Projects and tasks", "boards tasks projects"),
    "slack": ("Chat and meetings", "chat messages channels"),
    "granola": ("Chat and meetings", "meeting notes transcripts"),
    "fireflies": ("Chat and meetings", "meeting notes transcripts recordings"),
    "otter": ("Chat and meetings", "meeting notes transcripts"),
    "tldv": ("Chat and meetings", "meeting recordings notes transcripts"),
    "hubspot": ("CRM and sales", "crm contacts deals pipeline"),
    "salesforce": ("CRM and sales", "crm accounts contacts opportunities leads pipeline sales cloud"),
    "odoo": ("CRM and sales", "erp crm invoices sales orders inventory accounting"),
    "attio": ("CRM and sales", "crm contacts deals"),
    "close": ("CRM and sales", "crm leads calls"),
    "apollo": ("CRM and sales", "prospecting leads enrichment contacts"),
    "lusha": ("CRM and sales", "prospecting enrichment contacts"),
    "instantly": ("CRM and sales", "cold email outreach campaigns"),
    "intercom": ("CRM and sales", "support customers chat helpdesk"),
    "mailchimp": ("Marketing and web", "email marketing newsletters campaigns"),
    "semrush": ("Marketing and web", "seo keywords traffic"),
    "similarweb": ("Marketing and web", "traffic web analytics competitors"),
    "shopify": ("Marketing and web", "store ecommerce orders products customers online shop"),
    "wix": ("Marketing and web", "website store cms"),
    "webflow": ("Marketing and web", "website cms"),
    "canva": ("Design and content", "design graphics presentations"),
    "gamma": ("Design and content", "presentations slides decks"),
    "miro": ("Design and content", "whiteboard diagrams brainstorm"),
    "stripe": ("Finance and payments", "payments billing subscriptions invoices"),
    "paypal": ("Finance and payments", "payments invoices"),
    "square": ("Finance and payments", "payments pos orders"),
    "zapier": ("Automation", "workflows integrations"),
    "make": ("Automation", "workflows scenarios integrations"),
    "pipedream": ("Automation", "workflows integrations"),
    "github": ("Developer tools", "code repositories pull requests git"),
    "gitlab": ("Developer tools", "code repositories merge requests git"),
    "sentry": ("Developer tools", "errors monitoring"),
    "posthog": ("Developer tools", "analytics feature flags product"),
    "jam": ("Developer tools", "bug reports"),
    "context7": ("Developer tools", "docs libraries documentation"),
    "deepwiki": ("Developer tools", "docs repositories"),
    "cloudflare-docs": ("Developer tools", "docs documentation"),
    "huggingface": ("Developer tools", "ai models datasets"),
    "vercel": ("Cloud and databases", "hosting deploy"),
    "netlify": ("Cloud and databases", "hosting deploy"),
    "cloudflare": ("Cloud and databases", "workers hosting storage"),
    "supabase": ("Cloud and databases", "postgres database sql"),
    "neon": ("Cloud and databases", "postgres database sql"),
    "prisma": ("Cloud and databases", "postgres database"),
}


def _group(rows: list) -> list:
    for c in rows:
        g = _GROUPS.get(c["id"])
        if g:
            c["category"], c["keywords"] = g
    return rows


# Connectors that run on this computer (not remote servers): signed in with a device code, nothing to set up.
LOCAL = [
    _c("microsoft-365", "Microsoft 365", "", "Outlook mail and calendar, OneDrive files, contacts, To Do and OneNote. "
       "Sign in with a short code; nothing to set up.", "Work and documents", auth="device"),
]
LOCAL.append(_c("bloomberg", "Bloomberg Terminal", "", "Prices, fundamentals, estimates and peers. Needs a "
                "Terminal logged in on this computer.", "Finance and data",
                auth="terminal"))
LOCAL += [
    _c("odoo", "Odoo", "", "Customers, sales orders, invoices, stock and any other record in your company's Odoo.",
       "Sales and marketing", auth="site"),
    _c("shopify", "Shopify", "", "Orders, products, customers and stock in your Shopify store.", "Sales and marketing",
       auth="site"),
]
_group(CATALOG)
_group(LOCAL)
_LOCK = threading.Lock()
_FLOWS: dict[str, dict] = {}            # state -> pending sign-in
_CANCELLED: dict[str, str] = {}         # state -> connector, for sign-ins dropped by a disconnect (for a clear message)
_FAILED: dict[str, str] = {}            # connector -> why its last sign-in did not finish, until the next one starts
LAST_FINISHED = [""]                    # the connector whose sign-in finished last
UA = {"User-Agent": f"Meshpool/{_VERSION}", "Accept": "application/json"}


def _auth_file() -> Path:
    return C.home() / "mcp-auth.json"


def _state_file() -> Path:
    return C.home() / "connectors.json"


def _read(p: Path) -> dict:
    """A missing file is empty; a damaged or unreadable one raises (never reads as empty: the page would show every
    connector as signed out, and the next save would wipe them)."""
    return _read_rw(p)


def _read_rw(p: Path) -> dict:
    """_read for a read-modify-write: a damaged file raises instead of reading as empty, so saving the change never
    wipes every connector's sign-in. A missing file is empty."""
    try:
        d = fsio.read_json(p, {})
    except fsio.CorruptFile as e:
        raise ValueError(f"meshpool's connector file {p.name} is damaged, so it was not changed. Move it aside and "
                         "connect your apps again.") from e
    return d if isinstance(d, dict) else {}


def _write(p: Path, d: dict):
    """Owner-only (0600) from the first byte, and atomic: a unique temporary file next to it, then a rename. These
    files hold access tokens, refresh tokens and client secrets."""
    import tempfile
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")   # mkstemp creates it 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(d, indent=1))
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        C.replace_file(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextlib.contextmanager
def _locked(*paths: Path):
    """Exclusive access to these store files for a read-modify-write: this process's lock, then a lock file per path
    (so the CLI in another process cannot lose an update). The file locks are always taken in one order, the state
    file before the auth file, whatever order the caller names them in: two processes taking them in opposite orders
    each waited for the other until the lock timed out. A lock that stays busy is a ValueError, as callers expect."""
    rank = {str(_state_file()): 0, str(_auth_file()): 1}
    ordered = sorted(dict.fromkeys(paths), key=lambda q: rank.get(str(q), 2))
    with _LOCK:
        with contextlib.ExitStack() as stack:
            for p in ordered:
                try:
                    stack.enter_context(fsio.file_lock(p))
                except TimeoutError as e:
                    raise ValueError("meshpool's connector files are busy (another meshpool window or the terminal "
                                     "is changing them). Try again in a moment.") from e
            yield


def _edit(p: Path, fn):
    """Read the file under its locks, let fn change the dict (its return value is passed through), write it back."""
    with _locked(p):
        d = _read_rw(p)
        r = fn(d)
        _write(p, d)
        return r


def _safe(cid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", cid)


def _custom() -> list[dict]:
    rows = _read(_state_file()).get("custom") or []
    return [dict(r, custom=True) for r in rows if isinstance(r, dict) and r.get("id") and r.get("url")]


def _all() -> list[dict]:
    return CATALOG + LOCAL + _custom()


def get(cid: str) -> dict:
    for c in _all():
        if c["id"] == cid:
            return c
    raise KeyError(cid)


_LOCAL = re.compile(r"http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", re.I)


def _check_url(url: str) -> None:
    if not (re.match(r"https://[^\s/]+", url) or _LOCAL.match(url)):
        raise ValueError("Enter the server's https:// address (http:// works only for a server on this computer).")


def _header(token: str) -> tuple[str, str]:
    """A pasted credential as (header, value): 'X-Api-Key: abc' keeps its header; anything else is a bearer token."""
    m = re.match(r"^([A-Za-z0-9-]{2,60}):\s*(\S.*)$", token)
    if m and m.group(1).lower() not in ("bearer", "http", "https"):
        return m.group(1), m.group(2).strip()
    return "Authorization", "Bearer " + re.sub(r"^bearer\s+", "", token, flags=re.I)


def test_server(spec: dict, timeout: float = 30) -> dict:
    """Connect to an MCP server once and list its tools: {"ok", "tools", "error", "status"}."""
    from meshpool_harness.agent.mcp import Server
    srv = Server("test", spec, C.runs_dir() / "mcp-logs", [os.getcwd()])
    srv.start(timeout)
    try:
        if srv.status == "connected":
            return {"ok": True, "tools": [t["name"] for t in srv.tools], "error": ""}
        m = re.search(r"HTTP (\d{3})", srv.error)
        code = int(m.group(1)) if m else 0
        if code == 400 and re.search(r"authori[sz]", srv.error, re.I):
            code = 401                         # some servers (GitHub) answer 400 to a malformed token
        return {"ok": False, "tools": [], "error": srv.error, "status": code}
    finally:
        srv.close()


def _plain(err: str) -> str:
    """A server's error without its HTML page: tags removed, spaces collapsed, short."""
    t = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", err or "")      # their contents are not the message
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", t)).strip()
    return t if len(t) <= 200 else t[:199].rstrip() + "…"


def add_custom(name: str, url: str, token: str = "", client_id: str = "", client_secret: str = "") -> dict:
    """Add any remote MCP server by URL. Meshpool works out what it needs: nothing, the pasted token or API key, or a
    browser sign-in (with the user's own client ID when the app does not let other apps register themselves)."""
    name, url, token = (name or "").strip(), (url or "").strip(), (token or "").strip()
    _check_url(url)
    host = urllib.parse.urlparse(url).netloc
    base = re.sub(r"[^a-z0-9]+", "-", (name or host).lower()).strip("-")[:30] or "server"
    ids = {c["id"] for c in _all()}
    cid, n = "x-" + base, 2
    while cid in ids:
        cid, n = f"x-{base}-{n}", n + 1
    row = {"id": cid, "name": name or host, "url": url, "description": f"Your server at {host}."}
    if token:
        hdr, val = _header(token)
        r = test_server({"url": url, "headers": {hdr: val}})
        if not r["ok"]:
            if r.get("status") in (401, 403):
                raise ValueError(f"{row['name']} refused that token or key. Check it, or leave it empty to sign in "
                                 "through your browser.")
            raise ValueError(f"Could not connect to {host}: {_plain(r['error'])}")
        row.update(auth="token", header=hdr)
    else:
        r = test_server({"url": url})
        if r["ok"]:
            row["auth"] = "none"                    # an open server: nothing to sign in to
        elif r.get("status") in (401, 403):
            try:
                _discover(url)
            except ValueError:
                if not probe_mcp(url):
                    raise ValueError(f"This address is not an MCP server ({host} did not answer like one). "
                                     "Check the URL: an MCP server address usually ends in /mcp or /sse.")
                raise ValueError(f"{row['name']} needs a token or API key. Paste it in the token field (for a "
                                 "header other than Authorization, paste it as Header-Name: value).")
            row["auth"] = "oauth"
        else:
            raise ValueError(f"Could not connect to {host}: {_plain(r['error'])}")
    with _locked(_state_file(), _auth_file()):
        st = _read_rw(_state_file())
        st.setdefault("custom", []).append(row)
        if row["auth"] == "none":
            st.setdefault("enabled", {})[cid] = True
        _write(_state_file(), st)
        store = _read_rw(_auth_file())
        if token:
            store[cid] = {"access_token": _header(token)[1], "static": True}
        elif client_id.strip():
            store[cid] = {"client": _own_client(client_id, client_secret)}
        _write(_auth_file(), store)
    return dict(get(cid), tools=r["tools"])


def probe_mcp(url: str) -> bool:
    """Does this address speak MCP at all? One initialize request: an MCP server answers with JSON-RPC (or an event
    stream), or refuses with a Bearer challenge. A web page, a login form or an API that wants a key answers
    otherwise, and asking the user for a token would send them the wrong way."""
    st, h, j = _http(url, data={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "meshpool", "version": _VERSION}}},
        headers={"Accept": "application/json, text/event-stream"})
    www = next((v for k, v in h.items() if k.lower() == "www-authenticate"), "").lower()
    ctype = next((v for k, v in h.items() if k.lower() == "content-type"), "").lower()
    if st in (200, 202):
        return "jsonrpc" in j or "result" in j or "event-stream" in ctype
    if st in (401, 403):
        # a JSON refusal may well be an MCP server that wants a key; a web page or login form is not one
        return "jsonrpc" in j or "resource_metadata" in www or "bearer" in www or ("json" in ctype and "html" not in ctype)
    return "jsonrpc" in j


def _own_client(client_id: str, client_secret: str = "") -> dict:
    c = {"client_id": client_id.strip(), "own": True}
    if client_secret.strip():
        c["client_secret"] = client_secret.strip()
    return c


def shipped_client(cid: str) -> dict | None:
    """meshpool's own sign-in client for a service that does not let apps register themselves, or None while the build
    has none (connector_clients.shared). With it that service is one click: the user creates nothing."""
    key = get(cid).get("client_key")
    return CC.shared(key) if key else None


def _mine(client: dict | None) -> bool:
    """The user's own client, not meshpool's (an older build saved meshpool's with own set as well)."""
    return bool(client and client.get("own") and not client.get("shipped"))


def _own_saved(store: dict, c: dict) -> dict | None:
    """The user's own client for this connector. One client serves every service of the same provider, so the one
    pasted for Gmail is used for Google Calendar and Google Drive too; the one pasted last wins."""
    ids = [c["id"]] + ([x["id"] for x in CATALOG if x.get("client_key") == c["client_key"] and x["id"] != c["id"]]
                       if c.get("client_key") else [])
    found = [cl for cl in ((store.get(i) or {}).get("client") for i in ids) if _mine(cl)]
    return max(found, key=lambda cl: float(cl.get("set") or 0)) if found else None


def set_client(cid: str, client_id: str, client_secret: str = "", redirect: str = "") -> None:
    """Use the user's own OAuth client for an app that does not let other apps register themselves. `redirect` is the
    address they registered it with, when the page showed them one."""
    c = get(cid)
    if not client_id.strip():
        raise ValueError("Paste the client ID from the app's developer settings.")
    cl = dict(_own_client(client_id, client_secret), set=time.time())
    if CC.LOOPBACK.fullmatch(redirect or "") and not c.get("any_port"):
        cl["redirect"] = redirect

    def go(store):
        e = store.get(cid) or {}
        e["client"] = cl
        for k in ("access_token", "refresh_token", "expired", "redirect", "issuer"):
            e.pop(k, None)
        store[cid] = e
    _edit(_auth_file(), go)


def _cancel_flows(cid: str) -> None:
    """Drop the connector's pending sign-ins (call with _LOCK held), keeping their state for a clear message."""
    for k in [k for k, v in _FLOWS.items() if v.get("cid") == cid]:
        _FLOWS.pop(k, None)
        _CANCELLED[k] = cid
    while len(_CANCELLED) > 50:
        _CANCELLED.pop(next(iter(_CANCELLED)))


def remove_custom(cid: str):
    with _locked(_state_file(), _auth_file()):
        _cancel_flows(cid)
        st = _read_rw(_state_file())
        st["custom"] = [r for r in st.get("custom") or [] if r.get("id") != cid]
        st.get("enabled", {}).pop(cid, None)
        st.setdefault("disconnected", {})[cid] = time.time()
        _write(_state_file(), st)
        store = _read_rw(_auth_file())
        store.pop(cid, None)
        _write(_auth_file(), store)


# ---------- HTTP helpers ---------------------------------------------------------------------------------------------

def _http(url: str, data: dict | None = None, form: dict | None = None, headers: dict | None = None,
          timeout: float = 20) -> tuple[int, dict, dict]:
    h = dict(UA, **(headers or {}))
    body = None
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    try:
        with _HTTP.open(req, timeout) as r:                  # same-host redirects only: a token never follows a hop away
            raw = r.read()
            return r.status, dict(r.headers), (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            j = json.loads(raw)
        except ValueError:
            j = {"error": raw[:300].decode("utf-8", "replace")}
        return e.code, dict(e.headers), j if isinstance(j, dict) else {"error": str(j)}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return 0, {}, {"error": str(e)}


def _well_known(base: str, name: str) -> list[str]:
    u = urllib.parse.urlparse(base)
    path = u.path.rstrip("/")
    origin = f"{u.scheme}://{u.netloc}"
    out = [f"{origin}/.well-known/{name}{path}"] if path else []
    return out + [f"{origin}/.well-known/{name}"]


def _discover(url: str) -> dict:
    """Authorization-server metadata for an MCP server URL, following the MCP authorization spec."""
    st, h, _ = _http(url, data={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "meshpool", "version": _VERSION}}},
        headers={"Accept": "application/json, text/event-stream"})
    www = next((v for k, v in h.items() if k.lower() == "www-authenticate"), "")
    cands = []
    if 'resource_metadata="' in www:
        cands.append(www.split('resource_metadata="', 1)[1].split('"', 1)[0])
    cands += _well_known(url, "oauth-protected-resource")
    prm = {}
    for c in cands:
        s, _, j = _http(c)
        if s == 200 and j.get("authorization_servers"):
            prm = j
            break
    issuer = (prm.get("authorization_servers") or [None])[0]
    if not issuer:
        u = urllib.parse.urlparse(url)
        issuer = f"{u.scheme}://{u.netloc}"
    meta = {}
    oidc = issuer.rstrip("/") + "/.well-known/openid-configuration"
    for c in _well_known(issuer, "oauth-authorization-server") + _well_known(issuer, "openid-configuration") + [oidc]:
        s, _, j = _http(c)
        if s == 200 and j.get("authorization_endpoint") and j.get("token_endpoint"):
            meta = j
            break
    if not meta:
        if st == 0:
            raise ValueError(f"Could not reach {url}. Check the internet connection.")
        raise ValueError("This server does not publish how to sign in (no OAuth metadata).")
    return {"as": meta, "resource": prm.get("resource") or url, "scopes": prm.get("scopes_supported") or []}


class NeedsClient(ValueError):
    """The app does not let other apps register themselves: the user creates a client in its developer settings."""

    def __init__(self, redirect: str):
        self.redirect = redirect
        super().__init__("This app does not let other apps register themselves. Create an OAuth app (client) in its "
                         f"developer settings with the redirect URL {redirect}, then paste its client ID (and secret, "
                         "if it gives you one) on its card in the Directory. Set up on that card shows the steps.")


def _client_auth(client: dict, form: dict) -> tuple[dict, dict]:
    """How to authenticate to the token endpoint: public clients send their ID; clients that were given a secret send
    it the way the server asked (client_secret_basic is the default in RFC 7591)."""
    form = dict(form, client_id=client["client_id"])
    secret = client.get("client_secret")
    if not secret:
        return form, {}
    method = client.get("token_endpoint_auth_method") or ("client_secret_post" if client.get("own") or
                                                         client.get("shipped") else "client_secret_basic")
    if method == "none":
        return form, {}
    if method == "client_secret_post":
        return dict(form, client_secret=secret), {}
    q = urllib.parse.quote
    basic = base64.b64encode(f"{q(client['client_id'], safe='')}:{q(secret, safe='')}".encode()).decode()
    form.pop("client_id", None)
    return form, {"Authorization": "Basic " + basic}


def _secret_method(meta: dict) -> str:
    """How a client the server did not register itself sends its secret: the way the server says it takes it, in the
    form when it says nothing."""
    takes = meta.get("token_endpoint_auth_methods_supported") or []
    return next((m for m in ("client_secret_post", "client_secret_basic", "none") if m in takes), "client_secret_post")


def _known_client(c: dict, client: dict, meta: dict, redirect: str, before: dict) -> tuple[dict, str]:
    """A client this app did not register itself (meshpool's own, or the user's), ready for one sign-in, and the
    redirect address to use: the one it is registered with. When the app is on another port, meshpool also listens on
    that one until the browser comes back; if another program has it, the user is told before the browser opens."""
    client = dict(client)
    if client.get("client_secret"):
        client["token_endpoint_auth_method"] = _secret_method(meta)
    if c.get("any_port"):
        return client, redirect
    known = client.get("redirect") or (CC.shared_redirect(c["client_key"]) if client.get("shipped") else
                                       before.get("redirect") if (before.get("client") or {}).get("client_id")
                                       == client["client_id"] else "") or redirect
    if CC.port(known) != CC.port(redirect):
        from meshpool_harness import signin_port as SP
        try:
            SP.listen(CC.port(known), _came_back)
        except SP.PortBusy:
            fix = ("" if client.get("shipped") else f" Or add {redirect} to the redirect addresses of your client in "
                   f"{c['name']} and paste its client ID again.")
            raise ValueError(f"{c['name']} sends you back to {known}, but another program on this computer is using "
                             f"port {CC.port(known)}. Close it (it can be a second meshpool window) and try again."
                             + fix) from None
    return dict(client, redirect=known), known


def registered_port(cid: str) -> int:
    """The port of the address this connector's client is registered with, 0 when any will do: the terminal's one-shot
    page (connect_cli) listens there."""
    c, store = get(cid), _read(_auth_file())
    client = _own_saved(store, c) or (shipped_client(cid) if c.get("needs_client") else None)
    if not client or c.get("any_port"):
        return 0
    where = client.get("redirect") or (CC.shared_redirect(c["client_key"]) if client.get("shipped") else
                                       (store.get(cid) or {}).get("redirect"))
    return CC.port(where) if where else 0


def _came_back(q: dict) -> tuple[bool, bool, str]:
    """The browser came back to the registered address (signin_port): (no sign-in waits there any more, it worked,
    the words for the page)."""
    state = q.get("state", "")
    with _LOCK:
        f = _FLOWS.get(state) or {}
    try:
        name = finish(state, q.get("code"), q.get("error"))
        ok, msg = True, f"{name} is connected. You can close this tab and go back to meshpool."
    except ValueError as e:
        ok, msg = False, str(e)
    with _LOCK:
        waits = any(v["redirect"] == f.get("redirect") for v in _FLOWS.values())
    return bool(f) and not waits, ok, msg


def _register(meta: dict, redirect: str, scopes: list | None = None) -> dict:
    """Dynamic client registration (RFC 7591). Some servers accept only http://localhost:<port> as the loopback
    address, so on a redirect error it tries that spelling; the address used is returned as client["redirect"]."""
    reg = meta.get("registration_endpoint")
    if not reg:
        raise NeedsClient(redirect)
    tries = [(redirect, False)]
    if "://127.0.0.1:" in redirect:
        tries.append((redirect.replace("://127.0.0.1:", "://localhost:"), False))
    last = {}
    while tries:
        r, with_scope = tries.pop(0)
        body = {"client_name": "meshpool", "redirect_uris": [r], "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], "token_endpoint_auth_method": "none", "client_uri": "https://meshpool.ai"}
        if with_scope:
            body["scope"] = " ".join(scopes or [])
        s, _, j = _http(reg, data=body)
        if s in (200, 201) and j.get("client_id"):
            return dict(j, redirect=r)
        last = j or {"error": str(s)}
        why = json.dumps(last).lower()
        if "scope" in why and scopes and not with_scope:     # a few servers want the scopes named at registration
            tries.insert(0, (r, True))
        elif "redirect" not in why:
            break
    raise ValueError(f"The server would not register meshpool: {last.get('error_description') or last.get('error')}")


# ---------- sign-in -----------------------------------------------------------------------------------------------

def begin(cid: str, redirect: str) -> str:
    """Start signing in to a connector; returns the URL to open in the browser."""
    c = get(cid)
    if c["auth"] in ("device", "terminal", "site"):
        raise ValueError(f"{c['name']} connects with its own Connect button.")
    if c["auth"] != "oauth":
        raise ValueError(f"{c['name']} uses a token. Paste it in the connector's settings.")
    store = _read(_auth_file())
    entry = store.get(cid) or {}
    client = _own_saved(store, c) or (shipped_client(cid) if c.get("needs_client") else None)
    if c.get("needs_client") and not client:
        raise NeedsClient(redirect)
    _FAILED.pop(cid, None)
    d = _discover(c["url"])
    meta = d["as"]
    scopes = d["scopes"] or meta.get("scopes_supported") or []
    if client:
        client, redirect_used = _known_client(c, client, meta, redirect, entry)
    else:
        client = entry.get("client")
        if not (client and not client.get("shipped") and entry.get("redirect") == redirect
                and entry.get("issuer") == meta.get("issuer")):
            client = _register(meta, redirect, scopes)
        redirect_used = client.get("redirect") or redirect     # the spelling the server accepted
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    q = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect_used, "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": d["resource"]}
    if get(cid).get("scopes"):
        scopes = get(cid)["scopes"]
    q.update(get(cid).get("auth_params") or {})
    if scopes and cid not in ("notion", "linear"):
        q["scope"] = " ".join(scopes)
    with _LOCK:
        _FLOWS[state] = {"cid": cid, "verifier": verifier, "client": client, "meta": meta, "redirect": redirect_used,
                         "app_redirect": redirect,
                         "resource": d["resource"], "t": time.time()}
        for k in [k for k, v in _FLOWS.items() if time.time() - v["t"] > 900]:
            _FLOWS.pop(k, None)
    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    return meta["authorization_endpoint"] + sep + urllib.parse.urlencode(q)


def _was_disconnected(cid: str, since: float) -> bool:
    """True when the connector was disconnected (or removed) after a sign-in started at `since`, by this process or
    another one (the CLI): the time is kept in connectors.json."""
    return float((_read(_state_file()).get("disconnected") or {}).get(cid) or 0) > since


def finish(state: str, code: str | None, error: str | None = None) -> str:
    """Handle the browser's redirect back to Meshpool; returns the connector's name. A sign-in the user cancelled by
    disconnecting meanwhile is refused (checked again right before saving: the code exchange takes a moment)."""
    with _LOCK:
        f = _FLOWS.pop(state, None)
        gone = _CANCELLED.pop(state, None)
    if not f and gone:
        try:
            name = get(gone)["name"]
        except KeyError:
            name = "That app"
        raise ValueError(f"{name} was disconnected while it was signing in. Connect it again if you want it.")
    if not f:
        raise ValueError("This sign-in link expired. Start again from meshpool.")
    LAST_FINISHED[0] = f["cid"]
    try:
        name = get(f["cid"])["name"]
    except KeyError:
        raise ValueError("That app was removed while it was signing in. Add it again if you want it.") from None
    try:
        _exchange(f, name, code, error)
    except ValueError as e:
        _FAILED[f["cid"]] = str(e)                     # the app's window says it too: the tab may be closed by now
        raise
    _FAILED.pop(f["cid"], None)
    return name


def _exchange(f: dict, name: str, code: str | None, error: str | None) -> None:
    """The second half of a sign-in: trade the code for tokens and save them."""
    refused = ValueError(f"{name} was disconnected while it was signing in. Connect it again if you want it.")
    if error or not code:
        raise ValueError(f"{name} did not finish signing in ({error or 'no code'}).")
    if _was_disconnected(f["cid"], f["t"]):
        raise refused
    form, hdr = _client_auth(f["client"], {"grant_type": "authorization_code", "code": code,
                                           "redirect_uri": f["redirect"], "code_verifier": f["verifier"],
                                           "resource": f["resource"]})
    s, _, tok = _http(f["meta"]["token_endpoint"], form=form, headers=hdr)
    if s != 200 or not tok.get("access_token"):
        raise ValueError(f"{name} refused the sign-in: {tok.get('error_description') or tok.get('error') or s}")
    with _locked(_state_file(), _auth_file()):
        if _was_disconnected(f["cid"], f["t"]):
            raise refused
        store = _read_rw(_auth_file())
        store[f["cid"]] = {"client": f["client"], "redirect": f.get("app_redirect") or f["redirect"],
                           "issuer": f["meta"].get("issuer"),
                           "token_endpoint": f["meta"]["token_endpoint"], "resource": f["resource"],
                           "access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
                           "expires_at": time.time() + float(tok.get("expires_in") or 3600) - 60,
                           "connected": time.time()}
        _write(_auth_file(), store)
        st = _read_rw(_state_file())
        st.setdefault("enabled", {})[f["cid"]] = True
        _write(_state_file(), st)


REFUSED = (400, 401, 403)     # the server really turned the refresh token down; anything else may pass by itself


def _fresh_token(cid: str, force: bool = False, failed: str | None = None) -> str | None:
    """The connector's access token, refreshed when it has expired (or, with force, because the server just refused
    it; `failed` is the token it refused). None when there is none, or the refresh was refused so the user signs in
    again. A network error or a busy server changes nothing: the current token is returned (None when forced).
    The refresh runs outside the app-wide lock; one process at a time refreshes a given connector."""
    def entry():
        with _LOCK:
            return _read(_auth_file()).get(cid)

    def usable(e):
        """The token to hand out without refreshing, or None when a refresh is needed."""
        if failed and e["access_token"] != failed:
            return e["access_token"]                           # already replaced since the server refused it
        if not force and time.time() < float(e.get("expires_at") or 0):
            return e["access_token"]
        return None

    e = entry()
    if not e or not e.get("access_token"):
        return None
    cur = e["access_token"]
    if usable(e):
        return usable(e)
    if not e.get("refresh_token") or not e.get("token_endpoint") or not e.get("client"):
        return None if force else cur                          # let the server decide; it may still accept it
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(fsio.file_lock(C.home() / f"mcp-auth-refresh-{_safe(cid)}", timeout=45))
        except TimeoutError:
            return None if force else cur
        e = entry()                                            # someone may have refreshed while we waited
        if not e or not e.get("access_token"):
            return None
        if e["access_token"] != cur:
            return e["access_token"]
        if usable(e):
            return usable(e)
        used = e.get("refresh_token")
        client = e["client"]
        now = shipped_client(cid) if client.get("shipped") else None
        if now and now["client_id"] == client["client_id"] and now.get("client_secret"):
            client = dict(client, client_secret=now["client_secret"])       # the build's secret was replaced since
        form, hdr = _client_auth(client, {"grant_type": "refresh_token", "refresh_token": used,
                                               "resource": e.get("resource", "")})
        s, _, tok = _http(e["token_endpoint"], form=form, headers=hdr)
        ok = s == 200 and bool(tok.get("access_token"))
        if not ok and s not in REFUSED:
            return None if force else cur
        out = []

        def swap(store):
            """Compare and swap: write only if the entry is still the one we refreshed."""
            now = store.get(cid)
            if not now or now.get("refresh_token") != used:
                out.append(now.get("access_token") if now else None)
                return
            if ok:
                now.update({"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token") or used,
                            "expires_at": time.time() + float(tok.get("expires_in") or 3600) - 60, "expired": False})
                out.append(now["access_token"])
            else:
                now["expired"] = True
                out.append(None)
        try:
            _edit(_auth_file(), swap)
        except ValueError:                                     # damaged store: change nothing, keep the chat going
            return (tok["access_token"] if ok else None) if force else cur
        return out[0] if out else None


def _bearer(headers: dict | None, name: str = "Authorization") -> str | None:
    """The token in a request's headers (without a leading "Bearer ")."""
    for k, v in (headers or {}).items():
        if str(k).lower() == name.lower():
            v = str(v).strip()
            return v[7:].strip() if v.lower().startswith("bearer ") else v
    return None


def refresh_headers(cid: str, failed_headers: dict | None = None) -> dict | None:
    """Fresh request headers for a connector whose server refused the ones it was started with (an OAuth access
    token lasts about an hour). `failed_headers` are the ones refused: when the saved token is already newer, the
    newer headers are returned without another refresh (refresh tokens rotate, so N chats must not refresh N times).
    None when there is nothing better to send: the user signs in again."""
    try:
        c = get(cid)
    except KeyError:
        return None
    if c["auth"] == "oauth":
        failed = _bearer(failed_headers, c.get("header") or "Authorization") if failed_headers else None
        if not _fresh_token(cid, force=True, failed=failed):
            return None
    spec = spec_for(cid)
    return (spec or {}).get("headers") or None


def _token_for(c: dict) -> str | None:
    if c["auth"] == "none":
        return None
    if c["auth"] == "token" and c.get("custom"):
        return (_read(_auth_file()).get(c["id"]) or {}).get("access_token") or None
    if c["auth"] == "token":
        return os.environ.get(c["token_key"]) or None
    return _fresh_token(c["id"])


# ---------- what the app and the harnesses see -------------------------------------------------------------------

def listing() -> list[dict]:
    store, st = _read(_auth_file()), _read(_state_file()).get("enabled", {})
    rows = []
    for c in _all():
        if c["auth"] == "none":
            connected = bool(st.get(c["id"]))          # open servers: "connected" once turned on
        elif c["auth"] == "token":
            connected = bool(_token_for(c))
        elif c["auth"] in ("device", "terminal"):
            connected = bool(_read(_state_file()).get("device", {}).get(c["id"]))
        elif c["auth"] == "site":
            where = str((_read(_state_file()).get("sites") or {}).get(c["id"]) or "")
            connected = bool(where and (store.get(c["id"]) or {}).get("site_login"))
            from meshpool_harness import site_apps as SA
            c = dict(c, url=where, needs_site=not where, site_fields=SA.FIELDS[c["id"]], site_example=SA.EXAMPLE[c["id"]])
        else:
            e = store.get(c["id"]) or {}
            connected = bool(e.get("access_token")) and not e.get("expired")
        if c["id"] == "github":
            c = dict(c, can_detect=not connected, can_sign_in=bool(github_client_id()))   # detection runs on click only
        rows.append({**{k: c[k] for k in ("id", "name", "description", "auth", "url")}, "type": c.get("type", ""),
                     **{k: c[k] for k in ("can_detect", "can_sign_in", "needs_site", "site_fields", "site_example")
                        if k in c},
                     "token_help": c.get("token_help", ""), "connected": connected, "custom": bool(c.get("custom")),
                     "own_client": bool(_own_saved(store, c)),
                     "needs_client": bool(c.get("needs_client")) and not shipped_client(c["id"]),
                     "guide": CC.guide(c["id"]) if c.get("needs_client") or c["auth"] == "site" or c.get("custom") else None,
                     "signin_error": _FAILED.get(c["id"], ""),
                     "category": c.get("category", ""), "keywords": c.get("keywords", ""),
                     "enabled": connected and st.get(c["id"], True),
                     "read_only": bool(_read(_state_file()).get("read_only", {}).get(c["id"])),
                     "expired": bool((store.get(c["id"]) or {}).get("expired"))})
    order = {cid: i for i, cid in enumerate(_GROUPS)}
    return sorted(rows, key=lambda r: order.get(r["id"], len(order)))      # the user's own come last


def set_enabled(cid: str, on: bool):
    get(cid)
    _edit(_state_file(), lambda st: st.setdefault("enabled", {}).__setitem__(cid, bool(on)))


def _forget(cid: str, *, signed_in: bool) -> None:
    """Record that the connector was disconnected (so a sign-in still open in a browser tab cannot bring it back),
    drop its pending sign-ins, and with `signed_in` its saved tokens."""
    with _locked(_state_file(), _auth_file()):
        _cancel_flows(cid)
        st = _read_rw(_state_file())
        st.setdefault("disconnected", {})[cid] = time.time()
        _write(_state_file(), st)
        if signed_in:
            store = _read_rw(_auth_file())
            gone = store.pop(cid, None) or {}
            if _mine(gone.get("client")):          # not a sign-in: without it, connecting again means pasting it again
                store[cid] = {"client": gone["client"]}
            _write(_auth_file(), store)
    _FAILED.pop(cid, None)


def forget_client(cid: str) -> None:
    """Remove the user's own client (its ID and secret) from this computer: for this connector, and for the others of
    the same provider that are not signed in with it."""
    c = get(cid)
    key = c.get("client_key")

    def go(store):
        for x in [c] + [x for x in CATALOG if key and x.get("client_key") == key and x["id"] != cid]:
            e = store.get(x["id"]) or {}
            if _mine(e.get("client")) and (x["id"] == cid or not e.get("access_token")):
                store.pop(x["id"], None)
    _edit(_auth_file(), go)


def set_read_only(cid: str, on: bool):
    """Chats use only the connector's read tools (mcp.read_only_tools)."""
    get(cid)
    with _LOCK:
        st = _read(_state_file())
        st.setdefault("read_only", {})[cid] = bool(on)
        _write(_state_file(), st)


def disconnect(cid: str):
    c = get(cid)
    if c.get("custom"):
        remove_custom(cid)
        return
    if c["auth"] == "none":
        _forget(cid, signed_in=False)
        set_enabled(cid, False)
        return
    if c["auth"] == "token":
        _forget(cid, signed_in=False)
        C.write({c["token_key"]: ""})
        os.environ.pop(c["token_key"], None)
        return
    if c["auth"] == "device":
        _forget(cid, signed_in=False)
        _edit(_state_file(), lambda st: st.setdefault("device", {}).pop(cid, None))
        _ms365_run("--logout", timeout=60)           # the server's own token cache is cleared too
        return
    if c["auth"] == "terminal":
        _forget(cid, signed_in=False)
        _edit(_state_file(), lambda st: st.setdefault("device", {}).pop(cid, None))
        return
    _forget(cid, signed_in=True)


def set_token(cid: str, token: str):
    c = get(cid)
    if c["auth"] != "token":
        raise ValueError(f"{c['name']} signs in through the browser.")
    C.write({c["token_key"]: token.strip()})
    C.load_into_env(override=True)
    set_enabled(cid, True)


# ---------- one address per customer (Odoo, Shopify): site_apps.py ----------------------------------------------------

def _site_row(cid: str) -> dict:
    c = get(cid)
    if c["auth"] != "site":
        raise ValueError(f"{c['name']} has one address for everyone.")
    return c


def site(cid: str) -> str:
    """The customer's own address of this service, "" while there is none."""
    _site_row(cid)
    return str((_read(_state_file()).get("sites") or {}).get(cid) or "")


def site_login(cid: str) -> dict:
    """What they signed in with (site_apps.FIELDS), {} while not connected."""
    return dict((_read(_auth_file()).get(cid) or {}).get("site_login") or {})


def set_site(cid: str, address: str) -> str:
    """Save the customer's own address. A key saved for another address is removed: it is never sent to a new one."""
    from meshpool_harness import site_apps as SA
    _site_row(cid)
    base = SA.clean_address(cid, address)
    with _locked(_state_file(), _auth_file()):
        st = _read_rw(_state_file())
        if (st.get("sites") or {}).get(cid) != base:
            st.setdefault("sites", {})[cid] = base
            _write(_state_file(), st)
            store = _read_rw(_auth_file())
            if store.pop(cid, None):
                _write(_auth_file(), store)
    return base


def site_connect(cid: str, address: str, fields: dict) -> None:
    """Sign in to the customer's own address: the key is tried against the service first and saved only if it works."""
    from meshpool_harness import site_apps as SA
    base = set_site(cid, address)
    saved = SA.sign_in(cid, base, fields)
    _edit(_auth_file(), lambda store: store.__setitem__(cid, {"site_login": saved, "connected": time.time()}))
    set_enabled(cid, True)


def servers() -> dict:
    """Connected, enabled connectors as MCP server specs with a fresh Authorization header. None while a machine-wide
    policy turns connectors off (connectors_enabled false, policy.py)."""
    out = {}
    from meshpool_harness import policy as POL
    if not POL.connectors_allowed():
        return out
    st = _read(_state_file()).get("enabled", {})
    st_ro = _read(_state_file()).get("read_only", {})
    for c in _all():
        on = st.get(c["id"]) if c["auth"] == "none" else st.get(c["id"], True)   # open servers: only once turned on
        if not on:
            continue
        spec = spec_for(c["id"])
        if spec:
            out[c["id"]] = dict(spec, description=f"{c['name']}: {c['description']}", timeout=120, connector=True,
                                **({"read_only": True} if st_ro.get(c["id"]) else {}))
    return out


def spec_for(cid: str) -> dict | None:
    """The MCP server spec a connected connector runs with (None if it is not connected)."""
    c = get(cid)
    if c["auth"] == "none":
        return {"url": c["url"], **({"type": c["type"]} if c.get("type") else {})}
    if c["auth"] == "device":
        if not _read(_state_file()).get("device", {}).get(cid):
            return None
        return {"command": _npx(), "args": ["-y", MS365_PKG, *MS365_ARGS], "env": _ms365_env()}
    if c["auth"] == "terminal":
        if not _read(_state_file()).get("device", {}).get(cid):
            return None
        return {"command": "python", "args": ["-m", "meshpool_harness.marketdata.bloomberg_mcp"]}
    if c["auth"] == "site":
        if not site(cid) or not site_login(cid):
            return None
        return {"command": "python", "args": ["-m", "meshpool_harness.site_apps", cid],
                "env": {"MESHPOOL_HOME": str(C.home())}}
    tok = _token_for(c)
    if not tok:
        return None
    hdr = c.get("header") or "Authorization"
    val = tok if hdr != "Authorization" or tok.lower().startswith("bearer ") else f"Bearer {tok}"
    return {"url": c["url"], "headers": {hdr: val}, **({"type": c["type"]} if c.get("type") else {})}


def check(cid: str) -> dict:
    """Connect to a connector once and list its tools, so the user sees it works (or exactly why not)."""
    c = get(cid)
    spec = spec_for(cid)
    if not spec:
        return {"ok": False, "tools": [], "error": f"{c['name']} is not connected yet."}
    r = test_server(spec)
    if not r["ok"] and r.get("status") in (401, 403):
        r["error"] = f"{c['name']} refused the saved sign-in. Connect it again."
    return r


# ---------- GitHub: use an existing login, a device sign-in, or a token ------------------------------------------

GITHUB_SCOPES = "repo workflow read:org"
_DEVICE: dict = {}


def _github_check(token: str) -> str | None:
    """The GitHub login a token belongs to, or None if GitHub refuses it."""
    s, _, j = _http("https://api.github.com/user", headers={"Authorization": f"Bearer {token}",
                                                             "Accept": "application/vnd.github+json"})
    return j.get("login") if s == 200 else None


def github_found() -> dict:
    """A GitHub login already on this computer: the GitHub CLI, or Git's saved credentials for github.com."""
    import shutil
    import subprocess
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    gh = shutil.which("gh")
    if gh:
        try:
            r = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=15, **kw)
            tok = r.stdout.strip()
            if r.returncode == 0 and tok:
                return {"token": tok, "source": "GitHub CLI"}
        except (OSError, subprocess.TimeoutExpired):
            pass
    from meshpool_harness import bundled
    git = bundled.git_exe() or os.environ.get("MH_GIT", "")     # never the macOS developer-tools prompt
    if git:
        try:
            r = subprocess.run([git, "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                               capture_output=True, text=True, timeout=15,
                               env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"), **kw)
            pw = next((ln.split("=", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("password=")), "")
            if pw and len(pw) > 20:
                return {"token": pw, "source": "Git on this computer"}
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {}


def github_use_found() -> dict:
    f = github_found()
    if not f:
        raise ValueError("No GitHub login found on this computer. Sign in or paste a token instead.")
    login = _github_check(f["token"])
    if not login:
        raise ValueError(f"The GitHub login from {f['source']} no longer works. Sign in or paste a token instead.")
    set_token("github", f["token"])
    return {"login": login, "source": f["source"]}


def github_client_id() -> str:
    """Client ID of Meshpool's GitHub OAuth app (device flow). Set in defaults/build.json for a release build."""
    v = (os.environ.get("MESHPOOL_GITHUB_CLIENT_ID") or C.read().get("MESHPOOL_GITHUB_CLIENT_ID") or "").strip()
    if not v:
        try:
            v = str(json.loads((C.APP / "defaults" / "build.json").read_text(encoding="utf-8")).get("github_client_id") or "")
        except (OSError, ValueError):
            v = ""
    return v.strip()


_DEVICE_LOCK = threading.Lock()


def _device_view() -> dict:
    return {"user_code": _DEVICE["user_code"],
            "url": _DEVICE.get("verification_uri") or "https://github.com/login/device",
            "interval": int(_DEVICE.get("interval") or 5)}


def github_device_start(restart: bool = False) -> dict:
    """Start the GitHub device sign-in. A code that is still valid is returned again (a second click or tab must not
    replace the code the user is typing); `restart` asks GitHub for a new one."""
    cid = github_client_id()
    if not cid:
        raise ValueError("GitHub sign-in is not set up in this build. Use the login on this computer or paste a token.")
    with _DEVICE_LOCK:
        if (not restart and _DEVICE.get("device_code")
                and time.time() < _DEVICE["started"] + int(_DEVICE.get("expires_in") or 900)):
            return _device_view()
        s, _, j = _http("https://github.com/login/device/code", form={"client_id": cid, "scope": GITHUB_SCOPES})
        if s != 200 or not j.get("device_code"):
            raise ValueError(f"GitHub did not start the sign-in: {j.get('error_description') or j.get('error') or s}")
        _DEVICE.clear()
        _DEVICE.update(j, started=time.time(), last_poll=time.time(), interval=int(j.get("interval") or 5))
        return _device_view()


def github_device_poll() -> dict:
    """Ask GitHub whether the code was entered, no faster than GitHub's interval (slow_down raises it)."""
    with _DEVICE_LOCK:
        if not _DEVICE:
            return {"status": "none"}
        now = time.time()
        iv = int(_DEVICE.get("interval") or 5)
        if now >= _DEVICE["started"] + int(_DEVICE.get("expires_in") or 900):
            _DEVICE.clear()
            return {"status": "failed", "error": "The GitHub code expired. Start the sign-in again."}
        if now - _DEVICE.get("last_poll", 0) < iv:
            return {"status": "waiting", "interval": iv}
        _DEVICE["last_poll"] = now
        s, _, j = _http("https://github.com/login/oauth/access_token", form={
            "client_id": github_client_id(), "device_code": _DEVICE["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if j.get("access_token"):
            _DEVICE.clear()
            set_token("github", j["access_token"])
            return {"status": "done", "login": _github_check(j["access_token"]) or ""}
        err = j.get("error") or ""
        if err == "slow_down":
            _DEVICE["interval"] = iv = int(j.get("interval") or iv + 5)
            return {"status": "waiting", "interval": iv}
        if err == "authorization_pending" or s == 0 or s >= 500 or (s in (408, 429) and not err):
            return {"status": "waiting", "interval": iv}
        _DEVICE.clear()
        return {"status": "failed", "error": j.get("error_description") or err or str(s)}


def github_token() -> str:
    """The token saved in Meshpool for GitHub. Never the login found on this computer (the GitHub CLI or Git's
    credentials): that is used only when the user chooses "Use the login on this computer" (github_use_found)."""
    return os.environ.get("GITHUB_TOKEN") or C.read().get("GITHUB_TOKEN", "")


# ---------- Microsoft 365: a local MCP server signed in with Microsoft's device code ---------------------------------
# Softeria's ms-365-mcp-server (MIT, npm), pinned. It signs in through its own registered Microsoft app with the device
# code flow, so the user creates nothing: click Connect, type the code on Microsoft's page, done. Tokens stay on this
# computer, encrypted in meshpool's folder with the key in the system's credential store; Graph calls go straight from
# this computer to Microsoft. "personal" covers mail, calendar, OneDrive, contacts, To Do and OneNote; --discovery loads
# tools when they are needed, so 178 tools do not crowd every prompt.
MS365_PKG = "@softeria/ms-365-mcp-server@0.197.0"
MS365_ARGS = ("--preset", "personal", "--discovery")
_MS: dict = {}
_MS_LOCK = threading.Lock()
_MS_CODE = re.compile(r"enter the code\s+([A-Z0-9-]{6,})", re.I)
_MS_URL = re.compile(r"(https://\S*(?:devicelogin|login\.microsoft\S*/device)\S*)", re.I)


def _npx() -> str:
    import shutil
    return shutil.which("npx") or "npx"


def _ms365_env() -> dict:
    d = C.home() / "ms365"
    d.mkdir(parents=True, exist_ok=True)
    return {"MS365_MCP_TOKEN_CACHE_PATH": str(d / ".token-cache.json"), "npm_config_prefer_offline": "true"}


def _ms365_run(*args: str, timeout: int = 120):
    import subprocess
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        return subprocess.run([_npx(), "-y", MS365_PKG, *MS365_ARGS[:2], *args], capture_output=True, text=True,
                              timeout=timeout, env=dict(os.environ, **_ms365_env()), **kw)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _ms_view() -> dict:
    return {"user_code": _MS.get("code", ""), "url": _MS.get("url") or "https://microsoft.com/devicelogin",
            "interval": 3}


def ms365_start(restart: bool = False) -> dict:
    """Start the Microsoft sign-in: run the server's --login, which prints a device code, and return the code and the
    page to type it on. A sign-in still waiting is returned again unless `restart`."""
    import subprocess
    with _MS_LOCK:
        p = _MS.get("proc")
        if p is not None and p.poll() is None and not restart and _MS.get("code"):
            return _ms_view()
        if p is not None and p.poll() is None:
            p.kill()
        _MS.clear()
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        try:
            p = subprocess.Popen([_npx(), "-y", MS365_PKG, *MS365_ARGS[:2], "--login"], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                 env=dict(os.environ, **_ms365_env()), **kw)
        except OSError as e:
            raise ValueError("Microsoft 365 needs Node.js on this computer (nodejs.org), then try again. "
                             f"({e})") from e
        _MS.update(proc=p, out=[], started=time.time())

        def read():
            for line in p.stdout:
                _MS["out"].append(line.rstrip())
                if not _MS.get("code") and _MS_CODE.search(line):
                    _MS["code"] = _MS_CODE.search(line).group(1)
                    u = _MS_URL.search(line)
                    _MS["url"] = u.group(1).rstrip(".,") if u else "https://microsoft.com/devicelogin"
        threading.Thread(target=read, daemon=True).start()
    for _ in range(240):                                 # npx may first download the pinned server
        if _MS.get("code") or p.poll() is not None:
            break
        time.sleep(0.5)
    if not _MS.get("code"):
        tail = " ".join(_MS.get("out", [])[-3:])[:300]
        raise ValueError("Microsoft did not start the sign-in" + (f": {tail}" if tail else "."))
    return _ms_view()


def ms365_poll() -> dict:
    """waiting while the code is not entered; done once the server saved the sign-in (and it is verified)."""
    with _MS_LOCK:
        p = _MS.get("proc")
        if p is None:
            return {"status": "none"}
        if p.poll() is None:
            if time.time() - _MS.get("started", 0) > 900:
                p.kill()
                _MS.clear()
                return {"status": "failed", "error": "The Microsoft code expired. Start the sign-in again."}
            return {"status": "waiting", "interval": 3}
        ok, tail = p.returncode == 0, " ".join(_MS.get("out", [])[-3:])[:300]
        _MS.clear()
    if ok:
        v = _ms365_run("--verify-login", timeout=120)
        ok = v is not None and v.returncode == 0
        tail = tail if ok else ((v.stdout or v.stderr or "")[-300:] if v is not None else "the check did not finish")
    if not ok:
        return {"status": "failed", "error": f"Microsoft did not finish the sign-in: {tail}"}
    _edit(_state_file(), lambda st: (st.setdefault("device", {}).__setitem__("microsoft-365", time.time()),
                                     st.setdefault("disconnected", {}).pop("microsoft-365", None)))
    set_enabled("microsoft-365", True)
    return {"status": "done"}


# ---------- Bloomberg Terminal: a local connector, no sign-in (the Terminal is the login) --------------------------

def terminal_connect(install: bool = False) -> dict:
    """Check the Terminal and Bloomberg's library; with install=True fetch the library first. Marks the connector
    connected only when both are there. {"ok", "problem", "message"}."""
    from meshpool_harness.marketdata import bloomberg as B
    d = B.diagnose()
    if not d["ok"] and d["problem"] == "library" and install:
        err = B.install_blpapi()
        d = B.diagnose() if not err else {"ok": False, "problem": "library", "message": err}
    if d["ok"]:
        _edit(_state_file(), lambda st: (st.setdefault("device", {}).__setitem__("bloomberg", time.time()),
                                         st.setdefault("disconnected", {}).pop("bloomberg", None)))
        set_enabled("bloomberg", True)
    return d
