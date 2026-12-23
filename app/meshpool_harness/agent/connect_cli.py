"""Connectors from the terminal: the same catalog, sign-in and custom servers as Settings, Connectors in the app.

  meshpool connect                       list them, connected first
  meshpool connect notion                sign in (browser), paste a token, or turn on an open server
  meshpool connect https://x.dev/mcp     add any remote MCP server; Meshpool works out what it needs
  meshpool disconnect notion

The browser sign-in comes back to a small local page on 127.0.0.1 (the same address the app uses), so nothing passes
through any Meshpool server.
"""
from __future__ import annotations

import getpass
import os
import re
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from meshpool_harness import mcp_apps as CN
from meshpool_harness import connector_clients as CC
from meshpool_harness.signin_port import page


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


class _Callback:
    """A one-shot local page for the OAuth redirect: /oauth/callback on 127.0.0.1, on the port the connector's client is
    registered with (`first`), else 8765, else the next free one."""

    def __init__(self, first: int = 8765):
        self.done = threading.Event()
        self.result: dict = {}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                if u.path != "/oauth/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                q = dict(urllib.parse.parse_qsl(u.query))
                try:
                    name = CN.finish(q.get("state", ""), q.get("code"), q.get("error"))
                    outer.result = {"ok": True, "name": name}
                    title, msg = "Connected", f"{name} is connected. You can close this tab and go back to the terminal."
                except Exception as e:  # noqa: BLE001
                    outer.result = {"ok": False, "error": str(e)}
                    title, msg = "Sign-in did not finish", str(e)
                body = page(title, msg)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                outer.done.set()

        self.httpd = None
        for port in dict.fromkeys([first, *range(8765, 8785)]):
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
                break
            except OSError:
                continue
        if not self.httpd:
            raise RuntimeError("No free local port between 8765 and 8784 for the sign-in to come back to.")
        self.redirect = f"http://127.0.0.1:{self.httpd.server_address[1]}/oauth/callback"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _p(s: str = "") -> None:
    print(s, flush=True)


def _style():
    from meshpool_harness.agent.tui import Style, _enable_ansi
    return Style(_enable_ansi())


def listing(st=None) -> int:
    st = st or _style()
    rows = CN.listing()
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault("Connected" if r["connected"] else ("Yours" if r["custom"] else r["category"] or "Other"),
                          []).append(r)
    for g in ["Connected", *CN.CATEGORIES, *[k for k in groups if k not in CN.CATEGORIES and k not in
                                             ("Connected", "Yours")], "Yours"]:
        if g not in groups:
            continue
        _p(f"\n  {st.bold(g)}")
        for r in groups[g]:
            how = {"none": "no sign-in", "token": "token", "oauth": "browser sign-in",
                   "device": "sign-in code", "terminal": "Terminal on this computer"}.get(r["auth"], r["auth"])
            if r["needs_client"] and not r["own_client"]:
                how = "your own client ID"
            elif r["auth"] == "site":
                how = "your address and a key"
            mark = st.green("on ") if r["connected"] and r["enabled"] else st.dim("off") if r["connected"] else "   "
            _p(f"    {mark} {r['id']:<18} {r['name']:<22} {st.dim(how)}")
    _p(st.dim("\n  meshpool connect <name>   connect one   ·   meshpool connect <https://...>   add any MCP server"))
    return 0


def _ask_client(st, cid: str, redirect: str) -> bool:
    c = CN.get(cid)
    _p(f"\n  {c['name']} only signs in apps it knows, so it needs a client of your own, one time.")
    _guide(st, cid, redirect)
    try:
        cid_v = input(f"  {st.blue('›')} Client ID: ").strip()
        if not cid_v:
            return False
        sec = getpass.getpass(f"  {st.blue('›')} Client secret {st.dim('(Enter if none; hidden)')}: ").strip()
    except (EOFError, KeyboardInterrupt):
        _p()
        return False
    CN.set_client(cid, cid_v, sec, redirect)
    return True


def _guide(st, cid: str, redirect: str = "") -> None:
    """The steps on the service's card in the app, as text."""
    g = CC.guide(cid)
    _p()
    for i, line in enumerate(CC.guide_text(cid), 1):
        _p(f"  {i}. {line}" if i <= len(g["steps"]) else f"     {line}")
    if g["console"]:
        _p(f"\n  Where: {st.blue(g['console'])}")
    if redirect and g["redirect"]:
        _p(f"  Redirect address: {st.blue(redirect)}")
    _p()


def _site_sign_in(st, cid: str) -> bool:
    """Odoo and Shopify: ask for the user's own address and a key for it."""
    from meshpool_harness import site_apps as SA
    names = CC.words()
    _guide(st, cid)
    try:
        was = CN.site(cid)
        where = input(f"  {st.blue('›')} Address {st.dim('(Enter for ' + was + ')' if was else '(' + SA.EXAMPLE[cid] + ')')}: ").strip()
        got = {}
        for f in SA.FIELDS[cid]:
            ask = f"  {st.blue('›')} {names[f['label']]}{st.dim(' (hidden)') if f.get('secret') else ''}: "
            got[f["name"]] = (getpass.getpass(ask) if f.get("secret") else input(ask)).strip()
    except (EOFError, KeyboardInterrupt):
        _p()
        return False
    CN.site_connect(cid, where or was, got)
    return True


def _browser_sign_in(st, cid: str) -> bool:
    cb = _Callback(CN.registered_port(cid) or 8765)
    try:
        for _ in range(2):
            try:
                url = CN.begin(cid, cb.redirect)
                break
            except CN.NeedsClient:
                if not _ask_client(st, cid, cb.redirect):
                    return False
        else:
            return False
        opened = False
        try:
            opened = webbrowser.open(url)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.connect_cli._browser_sign_in")
        _p(f"  {'Your browser opened' if opened else 'Open this link'} to sign in to {CN.get(cid)['name']}:")
        _p(f"  {st.dim(url)}")
        _p(st.dim("  Waiting for the sign-in (Ctrl+C to stop)..."))
        try:
            if not cb.done.wait(600):
                _p(st.red("  The sign-in did not finish within 10 minutes."))
                return False
        except KeyboardInterrupt:
            _p()
            return False
        if not cb.result.get("ok"):
            _p(st.red("  " + cb.result.get("error", "The sign-in did not finish.")))
            return False
        return True
    finally:
        cb.close()


def _report(st, cid: str) -> bool:
    r = CN.check(cid)
    name = CN.get(cid)["name"]
    if r["ok"]:
        _p(f"  {st.green('✓')} {name} is connected: {len(r['tools'])} tools. New sessions use it.")
    else:
        _p(st.red(f"  {name}: {r['error']}"))
    return r["ok"]


def connect(target: str, name: str = "", token: str = "", st=None) -> tuple[bool, str]:
    """Connect a catalog app by id or name, or add a server by URL. Returns (ok, connector id). A network or server
    error is shown, never raised: in a terminal session it must not end the session."""
    st = st or _style()
    try:
        return _connect(target, name, token, st)
    except KeyboardInterrupt:
        _p()
        return False, ""
    except Exception as e:  # noqa: BLE001
        _p(st.red(f"  Couldn't connect: {e}"))
        return False, ""


def _connect(target: str, name: str, token: str, st) -> tuple[bool, str]:
    target = target.strip()
    if re.match(r"https?://", target):
        _p(st.dim("  Checking the server..."))
        try:
            c = CN.add_custom(name, target, token)
        except ValueError as e:
            _p(st.red(f"  {e}"))
            return False, ""
        cid = c["id"]
        if c["auth"] == "oauth" and not _browser_sign_in(st, cid):
            return False, cid
        return _report(st, cid), cid
    want = target.lower()
    rows = CN.listing()
    hit = next((r for r in rows if r["id"] == want), None) or \
        next((r for r in rows if r["name"].lower() == want), None) or \
        next((r for r in rows if want in r["id"] or want in r["name"].lower()), None)
    if not hit:
        _p(st.red(f"  No connector called {target!r}. `meshpool connect` lists them; or pass a server's URL."))
        return False, ""
    cid = hit["id"]
    if hit["auth"] == "none":
        CN.set_enabled(cid, True)
    elif hit["auth"] == "token":
        c = CN.get(cid)
        _p("  " + (c.get("token_help") or f"{c['name']} uses a token."))
        try:
            tok = token or getpass.getpass(f"  {st.blue('›')} Paste the token {st.dim('(hidden)')}: ").strip()
        except (EOFError, KeyboardInterrupt):
            _p()
            return False, cid
        if not tok:
            return False, cid
        CN.set_token(cid, tok)
    elif hit["auth"] == "device":
        if not _device_sign_in(st, cid):
            return False, cid
    elif hit["auth"] == "site":
        if not _site_sign_in(st, cid):
            return False, cid
    elif hit["auth"] == "terminal":
        r = CN.terminal_connect(install=True)
        if not r["ok"]:
            _p(st.red("  " + r["message"]))
            return False, cid
    elif not _browser_sign_in(st, cid):
        return False, cid
    return _report(st, cid), cid


def _device_sign_in(st, cid: str) -> bool:
    """Microsoft 365: show the code and the page to type it on, then wait for the sign-in to finish."""
    import time
    import webbrowser
    r = CN.ms365_start()
    _p(f"  Open {st.blue(r['url'])} and enter the code {st.bold(r['user_code'])}")
    try:
        webbrowser.open(r["url"])
    except Exception as _e:  # noqa: BLE001 - the address is printed
        swallowed(_e, "agent.connect_cli.open_browser")
    while True:
        q = CN.ms365_poll()
        if q["status"] == "done":
            return True
        if q["status"] in ("failed", "none"):
            _p(st.red(f"  {q.get('error') or 'The sign-in did not finish.'}"))
            return False
        time.sleep(q.get("interval", 3))


def disconnect(target: str, st=None) -> int:
    st = st or _style()
    rows = CN.listing()
    hit = next((r for r in rows if r["id"] == target or r["name"].lower() == target.lower()), None)
    if not hit:
        _p(st.red(f"  No connector called {target!r}."))
        return 1
    CN.disconnect(hit["id"])
    _p(f"  {hit['name']} is disconnected.")
    return 0


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="meshpool connect", description="Connect apps (MCP servers) to every agent.")
    ap.add_argument("target", nargs="?", help="a connector name (see the list) or a server's https:// address")
    ap.add_argument("--name", default="", help="a name for a server added by address")
    ap.add_argument("--token", default="", help="a token or API key (Header-Name: value for another header)")
    ap.add_argument("--list", action="store_true", help="show the connectors and which are connected")
    a = ap.parse_args(argv)
    if os.environ.get("MESHPOOL_HOME"):
        from meshpool_harness import config as C
        C.ensure_home()
    if not a.target or a.list:
        return listing()
    ok, _ = connect(a.target, a.name, a.token)
    return 0 if ok else 1
