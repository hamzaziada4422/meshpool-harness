"""One service's sign-in, as strict as the real ones that do not let other apps register themselves (used by
test_shared_clients_0052.py). Each Provider is its own server on this computer:

  - it publishes how to sign in, and has no registration endpoint: only the clients in `clients` exist
  - a redirect address must be one registered with the client, letter for letter; with loopback=True any port on
    127.0.0.1 is accepted, as for a desktop client
  - `auth` is the one way the token endpoint takes a client: "none" (public, PKCE only), "client_secret_post" or
    "client_secret_basic", and it is published in token_endpoint_auth_methods_supported
  - every other address on the server is its MCP server (one tool, echo), whatever the path

It approves a sign-in at once. `calls` holds each token request."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mock_mcp_server import _rpc


class Provider:
    def __init__(self, auth: str = "none", loopback: bool = False):
        self.auth, self.loopback = auth, loopback
        self.clients: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.access: dict[str, float] = {}
        self.refresh: dict[str, str] = {}
        self.calls: list[dict] = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (_Handler,), {"p": self}))
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def add_client(self, client_id: str, redirects: list[str], secret: str = "") -> None:
        self.clients[client_id] = {"redirects": redirects, "secret": secret}

    def knows(self, client_id: str, redirect: str) -> bool:
        c = self.clients.get(client_id)
        if not c:
            return False
        u = urllib.parse.urlparse(redirect)
        return redirect in c["redirects"] or (self.loopback and u.hostname == "127.0.0.1" and
                                              u.path in [urllib.parse.urlparse(r).path for r in c["redirects"]])

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class _Handler(BaseHTTPRequestHandler):
    p: Provider

    def log_message(self, *a):
        pass

    def _json(self, code: int, obj, headers: dict | None = None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(body)), **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p, u = self.p, urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path.startswith("/.well-known/oauth-protected-resource"):
            return self._json(200, {"resource": p.base, "authorization_servers": [p.base], "scopes_supported": ["read"]})
        if u.path.startswith("/.well-known/"):
            return self._json(200, {"issuer": p.base, "authorization_endpoint": p.base + "/authorize",
                                    "token_endpoint": p.base + "/token", "code_challenge_methods_supported": ["S256"],
                                    "token_endpoint_auth_methods_supported": [p.auth]})
        if u.path == "/authorize":
            if not p.knows(q.get("client_id", ""), q.get("redirect_uri", "")):
                return self._json(400, {"error": "invalid_request", "error_description": "unknown client or redirect"})
            code = secrets.token_urlsafe(12)
            p.codes[code] = q
            self.send_response(302)
            self.send_header("Location", q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"]}))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        p = self.p
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/token":
            return self._token(dict(urllib.parse.parse_qsl(raw.decode())))
        tok = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if p.access.get(tok, 0) < time.time():
            return self._json(401, {"error": "unauthorized"}, {
                "WWW-Authenticate": f'Bearer resource_metadata="{p.base}/.well-known/oauth-protected-resource"'})
        reply = _rpc(json.loads(raw))
        if reply is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(200, reply)

    def _token(self, form: dict):
        p, basic = self.p, self.headers.get("Authorization", "")
        p.calls.append(dict(form, basic=basic))
        cid, sec, used = form.get("client_id", ""), form.get("client_secret", ""), "none"
        if basic.startswith("Basic "):
            cid, sec = (urllib.parse.unquote(x) for x in base64.b64decode(basic[6:]).decode().split(":", 1))
            used = "client_secret_basic"
        elif sec:
            used = "client_secret_post"
        c = p.clients.get(cid)
        if not c or used != p.auth or sec != c["secret"]:
            return self._json(401, {"error": "invalid_client",
                                    "error_description": f"client authentication failed: sent {used}, want {p.auth}"})
        if form.get("grant_type") == "authorization_code":
            q = p.codes.pop(form.get("code", ""), None)
            ch = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
            if not q or q["client_id"] != cid or q["redirect_uri"] != form.get("redirect_uri") or q["code_challenge"] != ch:
                return self._json(400, {"error": "invalid_grant"})
        elif p.refresh.pop(form.get("refresh_token", ""), None) != cid:
            return self._json(400, {"error": "invalid_grant"})
        at, rt = "at-" + secrets.token_hex(6), "rt-" + secrets.token_hex(6)
        p.access[at], p.refresh[rt] = time.time() + 3600, cid
        self._json(200, {"access_token": at, "refresh_token": rt, "expires_in": 3600, "token_type": "Bearer"})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def approve(url: str) -> dict:
    """Open the sign-in address as a browser would; returns what came back to meshpool, or {"refused": the reason}."""
    assert url.startswith("http://127.0.0.1:"), f"a test may only open a sign-in page on this computer, not {url[:80]}"
    try:
        urllib.request.build_opener(_NoRedirect).open(url, timeout=10)
    except urllib.error.HTTPError as e:
        if e.code != 302:
            return {"refused": e.read().decode()}
        back = urllib.parse.urlparse(e.headers["Location"])
        return {"redirect": e.headers["Location"].split("?")[0], **dict(urllib.parse.parse_qsl(back.query))}
    raise AssertionError("no redirect")
