"""A stand-in for meshpool's sign-in service (docs/dev/signin-contract.md, the browser flow), so the first-run screen
can be tested with no account and no network. GET /authorize shows a page with two links, "Sign in" and "Cancel", that
go back to the app the way the real service does; POST /token checks the PKCE verifier and hands out the test key.
testkit/run_all.sh starts it and points the fresh app at it with the MH_SIGNIN_* settings.

    python testkit/mock_signin.py PORT
"""
import base64
import hashlib
import html
import json
import secrets
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT, KEY = "meshpool-desktop", "test-key-1234"
CODES: dict = {}                       # one-time code -> (code_challenge, redirect_uri)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _out(self, code, body, kind="application/json"):
        b = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path != "/authorize":
            return self._out(404, {})
        back = q.get("redirect_uri", "")
        if (q.get("client_id"), q.get("response_type"), q.get("scope"), q.get("code_challenge_method")) != \
                (CLIENT, "code", "meshpool.api_key", "S256") or not q.get("code_challenge") or not q.get("state") or \
                urllib.parse.urlparse(back).hostname != "127.0.0.1":
            return self._out(400, "<h1>invalid request</h1>", "text/html; charset=utf-8")
        code = secrets.token_urlsafe(12)
        CODES[code] = (q["code_challenge"], back)

        def link(ident, words, **params):
            return f'<a id="{ident}" href="{html.escape(back + "?" + urllib.parse.urlencode({**params, "state": q["state"]}))}">{words}</a>'
        self._out(200, "<!doctype html><title>Sign in</title><h1>Test sign-in</h1>" + link("ok", "Sign in", code=code) +
                  " " + link("no", "Cancel", error="access_denied"), "text/html; charset=utf-8")

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        f = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        if urllib.parse.urlparse(self.path).path != "/token":
            return self._out(404, {})
        if f.get("client_id") != CLIENT:
            return self._out(401, {"error": "invalid_client"})
        want = CODES.pop(f.get("code", ""), None)
        got = base64.urlsafe_b64encode(hashlib.sha256(f.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
        if f.get("grant_type") != "authorization_code" or want != (got, f.get("redirect_uri")):
            return self._out(400, {"error": "invalid_grant"})
        self._out(200, {"access_token": "test", "token_type": "Bearer", "meshpool_api_key": KEY, "email": "tester@example.com"})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
