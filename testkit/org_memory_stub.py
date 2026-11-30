"""A local stand-in for the organization memory service (docs/setup/organization-memory.md), for tests and demos.

    python testkit/org_memory_stub.py [port] [key]

In tests: `with OrgMemoryStub(key="k", facts=[...]) as s:` then use s.url. Set s.delay (seconds) or s.fail (an HTTP
status) to make it slow or broken. s.requests records (method, path, authorization-ok) for each call."""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

W = re.compile(r"[a-z0-9]+")


class OrgMemoryStub:
    def __init__(self, key: str = "", facts: list | None = None, port: int = 0):
        self.key, self.delay, self.fail = key, 0.0, 0
        self.facts = [dict(f, id=f.get("id") or f"org-{i}") for i, f in enumerate(facts or [])]
        self.requests: list = []
        stub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                try:
                    self.wfile.write(b)
                except OSError:
                    pass

            def _go(self):
                u = urlparse(self.path)
                ok = not stub.key or self.headers.get("Authorization") == "Bearer " + stub.key
                stub.requests.append((self.command, u.path, ok))
                if stub.delay:
                    time.sleep(stub.delay)
                if stub.fail:
                    return self._send(stub.fail, {"error": "stub failure"})
                if not ok:
                    return self._send(401, {"error": "bad key"})
                if self.command == "GET" and u.path == "/v1/org-memory/health":
                    return self._send(200, {"ok": True, "version": 1})
                if self.command == "GET" and u.path == "/v1/org-memory/search":
                    q = parse_qs(u.query)
                    words = set(W.findall((q.get("q") or [""])[0].lower()))
                    n = max(1, min(int((q.get("limit") or ["8"])[0] or 8), 20))
                    scored = sorted(((len(words & set(W.findall(f["text"].lower()))), f) for f in stub.facts),
                                    key=lambda t: -t[0])
                    rows = [f for sc, f in scored if sc or not words][:n]
                    return self._send(200, {"facts": [{"id": f["id"], "text": f["text"]} for f in rows]})
                if self.command == "POST" and u.path == "/v1/org-memory/facts":
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                    except ValueError:
                        return self._send(400, {"error": "bad json"})
                    t = str(body.get("text") or "").strip()
                    if not t or len(t) > 400:
                        return self._send(422, {"error": "text must be 1 to 400 characters"})
                    f = {"id": f"org-{len(stub.facts)}", "text": t, "project": body.get("project", "")}
                    stub.facts.append(f)
                    return self._send(201, {"id": f["id"]})
                self._send(404, {"error": "not found"})

            do_GET = do_POST = _go

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    s = OrgMemoryStub(key=sys.argv[2] if len(sys.argv) > 2 else "", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8799,
                      facts=[{"text": "Our release branch is called main and is deployed on Tuesdays."}])
    print("org memory stub on", s.url)
    s.thread.start()
    s.thread.join()
