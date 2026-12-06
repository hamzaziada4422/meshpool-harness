"""A tiny gateway stub for an out-of-credit key, for testing first run, the chat error and Billing by hand.

    python3 testkit/mock_budget.py PORT [--keyinfo]

Every chat call answers HTTP 429 with the LiteLLM budget body. /v1/models answers 200 (so a models-only check
passes). /key/info answers 404, or with --keyinfo the key's spend and limit. A key containing "bad" gets 401.
Point MESHPOOL_BASE_URL at http://127.0.0.1:PORT/v1."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8812
KEYINFO = "--keyinfo" in sys.argv
BUDGET = {"error": {"message": "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 601.73, "
                               "Max budget: 0.0", "type": "budget_exceeded", "param": None, "code": "429"}}
BAD = {"error": {"message": "Authentication Error, Invalid proxy server token", "type": "auth_error", "code": "401"}}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _bad_key(self):
        return "bad" in (self.headers.get("Authorization") or "")

    def do_GET(self):
        if self._bad_key():
            return self._send(401, BAD)
        if self.path.startswith("/v1/models"):
            return self._send(200, {"data": [{"id": "deepseek-v4.1-flash"}]})
        if self.path.startswith("/key/info") and KEYINFO:
            return self._send(200, {"key": "x", "info": {"spend": 601.73, "max_budget": 0.0}})
        self._send(404, {"detail": "Not Found"})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self._bad_key():
            return self._send(401, BAD)
        self._send(429, BUDGET)


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
