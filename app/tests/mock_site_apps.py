"""An Odoo and a Shopify store on this computer, as strict as the real ones (used by test_site_apps_0052.py). No real
service is contacted; every key is made up.

  Odoo(version=19)   the JSON-2 API: /json/2/<model>/<method> with a bearer key; 404 there for version 18 and earlier
  Odoo(version=17)   JSON-RPC at /jsonrpc: authenticate(db, login, key) then execute_kw
  Shop()             the client credentials grant at /admin/oauth/access_token, then the Admin GraphQL API

`calls` holds every request as (path, body, headers)."""
from __future__ import annotations

import json
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Site:
    def __init__(self):
        self.calls: list = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (_Handler,), {"s": self}))
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Odoo(_Site):
    LOGIN, KEY, DB = "sara@acme.test", "made-up-odoo-key", "acme"

    def __init__(self, version: int = 19, lists_databases: bool = True):
        self.version, self.lists = version, lists_databases
        self.partners = [{"id": 1, "display_name": "Nile Trading", "email": "a@nile.test"},
                         {"id": 2, "display_name": "Delta Foods", "email": "b@delta.test"}]
        super().__init__()

    def run(self, method: str, a: dict):
        if method == "context_get":
            return {"lang": "en_US", "uid": 7}
        if method == "fields_get":
            return {"email": {"type": "char", "string": "Email"}}
        dom = a.get("domain") or []
        rows = [r for r in self.partners if all(len(d) != 3 or str(d[2]).lower() in str(r.get(d[0])).lower() for d in dom)]
        if method == "search_count":
            return len(rows)
        if method == "search_read":
            return [{"id": r["id"], **{f: r.get(f) for f in a["fields"]}} for r in rows][: a["limit"]]
        if method == "create":
            v = dict(a["vals_list"][0], id=len(self.partners) + 1)
            self.partners.append(v)
            return [v["id"]]
        if method == "write":
            for r in self.partners:
                if r["id"] in a["ids"]:
                    r.update(a["vals"])
            return True
        raise KeyError(method)

    def handle(self, path: str, body: dict, h: dict):
        if path.startswith("/json/2/") and self.version >= 19:
            if h.get("authorization") != f"bearer {self.KEY}":
                return 401, {"name": "werkzeug.exceptions.Unauthorized", "message": "Invalid apikey"}
            return 200, self.run(path.rsplit("/", 1)[1], body)
        if path != "/jsonrpc":
            return 404, {"error": "not found"}
        p = body["params"]
        args = p["args"]
        no = {"jsonrpc": "2.0", "error": {"message": "Odoo Server Error", "data": {"message": "Access Denied"}}}
        if p["service"] == "db":
            return 200, {"result": [self.DB]} if self.lists else no
        if p["service"] == "common":
            db, login, key, _ = args
            if db != self.DB:
                return 200, {"error": {"message": "Odoo Server Error", "data": {"message": f'database "{db}" does not exist'}}}
            return 200, {"result": 7 if (login, key) == (self.LOGIN, self.KEY) else False}
        db, uid, key, _model, method, pos, kw = args
        if (db, uid, key) != (self.DB, 7, self.KEY):
            return 200, no
        names = {"write": ["ids", "vals"], "create": ["vals_list"]}.get(method, ["domain"])
        return 200, {"result": self.run(method, {**dict(zip(names, pos)), **kw})}


class Shop(_Site):
    ID, SECRET, OLD_TOKEN = "made-up-shop-id", "made-up-shop-secret", "shpat_made_up"

    def __init__(self):
        self.tokens = {self.OLD_TOKEN}
        super().__init__()

    def handle(self, path: str, body: dict, h: dict):
        if path == "/admin/oauth/access_token":
            if (body.get("grant_type"), body.get("client_id"), body.get("client_secret")) != ("client_credentials", self.ID, self.SECRET):
                return 400, {"error": "invalid_client"}
            t = "tok-" + secrets.token_hex(4)
            self.tokens.add(t)
            return 200, {"access_token": t, "scope": "read_orders", "expires_in": 86399}
        if not path.startswith("/admin/api/") or not path.endswith("/graphql.json"):
            return 404, {"errors": "Not Found"}
        if h.get("x-shopify-access-token") not in self.tokens:
            return 401, {"errors": "[API] Invalid API key or access token"}
        q = body["query"]
        if "mutation" in q:
            return 200, {"data": {"productUpdate": {"product": {"id": "gid://shopify/Product/1"}, "userErrors": []}}}
        if "orders(" in q:
            return 200, {"data": {"orders": {"nodes": [{"id": "gid://shopify/Order/1", "name": "#1001"}][: body["variables"]["n"]],
                                             "pageInfo": {"hasNextPage": True, "endCursor": "c1"}}}}
        if "shop {" in q:
            return 200, {"data": {"shop": {"name": "Acme", "myshopifyDomain": "acme-test.myshopify.com"}}}
        return 200, {"errors": [{"message": "Field 'nope' doesn't exist on type 'QueryRoot'"}]}


class _Handler(BaseHTTPRequestHandler):
    s: _Site

    def log_message(self, *a):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        form = "urlencoded" in (self.headers.get("Content-Type") or "")
        body = dict(urllib.parse.parse_qsl(raw)) if form else json.loads(raw or "{}")
        h = {k.lower(): v for k, v in self.headers.items()}
        self.s.calls.append((self.path, body, h))
        code, out = self.s.handle(self.path, body, h)
        b = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
