"""What a page the agent made may send to other sites while meshpool draws it in its hidden browser.

A page can carry out what the chat read as well as a fetch can: a picture's address, a script, a form. So in Ask and
Accept edits the browser that draws it reaches this computer only (review_interact.LAUNCH_ARGS: no other name or address
is looked up), and meshpool makes each request to another site itself, after asking the chat's record of what it read
(agent/origin.py). Fonts, chart libraries, map tiles and pictures come through; a request that carries something read is
stopped and named. What does not pass here (a lookup, a preconnect, a live socket, WebRTC) has no way out.

Two sides, because the browser runs in the tool server's process and the record lives in the app's:
- the app: draw(ledger) -> Draw, and spec(draw), an address and a word that only this drawing knows;
- the browser: wrap(launch, spec) -> a launch whose contexts are guarded, and notes(spec) for the tool's result."""
from __future__ import annotations

import contextlib
import json
import re
import secrets
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlsplit

from meshpool_harness.core.swallowed import swallowed

LIMIT = 30_000_000          # bytes of one file from another site
TEXT = 1_000_000            # bytes of a request's own content that are read for what it carries
HOPS = 10
HOME = ("127.0.0.1", "localhost", "::1")
_IN_PAGE = ("data", "blob", "about", "chrome-error", "file")
_DROP = {"content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive", "set-cookie"}


# ---------- the app's side --------------------------------------------------------------------------------------------
class Draw:
    """One drawing of a page: what it sent so far, and what was stopped."""

    def __init__(self, ledger, keys: tuple = ()):
        self.ledger, self.keys = ledger, keys
        self.stopped: list[str] = []
        self._sent: dict = {}                              # the same place in address after address -> what stood there
        self._lock = threading.Lock()

    def check(self, url: str, headers: dict | None = None, body: str = "", unread: bool = False) -> str:
        """"" when the request may go; else the sentence that says what was stopped."""
        host = urlsplit(url).hostname or "another site"
        with self._lock:
            got = self.ledger.carried(url, self.keys) or self.ledger.carried_text(
                [*(headers or {}).values(), body], self.keys) or self._in_turns(url)
            if not got and not unread:
                return ""
            what = f"\u201c{got[0].shown}\u201d" if got else "something meshpool could not read"
            line = f"The page tried to send {what} to {host}; meshpool stopped it."
            if line not in self.stopped:
                self.stopped.append(line)
            return line

    def _in_turns(self, url: str) -> list:
        """A key sent a little at a time, request after request."""
        from meshpool_harness.agent.origin import site
        u = urlsplit(url)
        host = u.hostname or ""
        slots = [(("host", i), x) for i, x in enumerate(host[:-len(site(host)) or None].strip(".").split("."))]
        slots += [(("path", i), x) for i, x in enumerate(u.path.split("/"))] + [(("fragment", 0), u.fragment)]
        for part in u.query.split("&"):
            k, eq, v = part.partition("=")
            slots += [(("value", k if eq else ""), v or k), (("name", 0), k)]
        joined = []
        for where, x in slots:
            if x:
                row = self._sent.setdefault(where, [])
                row.append(x)
                del row[:-200]
                if len(row) > 1:
                    joined.append("".join(row)[-1000:])
        return [x for x in self.ledger.carried_text(joined, self.keys) if x.kind != "sentence"]


_SERVER: ThreadingHTTPServer | None = None
_DRAWS: dict = {}
_LOCK = threading.Lock()


class _Asked(BaseHTTPRequestHandler):
    """A question from the browser's process: may this request go? Known by the drawing's own word, so the page itself,
    which can reach this port, gets nothing from it."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        draw = _DRAWS.get(self.headers.get("X-Draw", ""))
        n = int(self.headers.get("Content-Length") or 0)
        if draw is None or n > 4 * TEXT:
            self.send_error(403)
            return
        try:
            q = json.loads(self.rfile.read(n))
            out = {"stopped": draw.stopped} if q.get("notes") else {"stop": draw.check(
                str(q.get("url") or ""), q.get("headers"), str(q.get("body") or ""), bool(q.get("unread")))}
        except Exception as e:  # noqa: BLE001 - no answer: the request does not go
            swallowed(e, "page_gate.ask")
            self.send_error(500)
            return
        raw = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@contextlib.contextmanager
def spec(draw: Draw):
    """{"port", "word"} the browser's process asks this drawing's questions with, for as long as the drawing lasts."""
    global _SERVER
    with _LOCK:
        if _SERVER is None:
            _SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _Asked)
            _SERVER.daemon_threads = True
            threading.Thread(target=_SERVER.serve_forever, name="meshpool-page-gate", daemon=True).start()
    word = secrets.token_urlsafe(24)
    _DRAWS[word] = draw
    try:
        yield {"port": _SERVER.server_address[1], "word": word}
    finally:
        _DRAWS.pop(word, None)


# ---------- the browser's side ----------------------------------------------------------------------------------------
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ask(gate: dict, q: dict) -> dict:
    r = urllib.request.Request(f"http://127.0.0.1:{int(gate['port'])}/", data=json.dumps(q).encode(),
                               headers={"X-Draw": str(gate["word"]), "Content-Type": "application/json"})
    with _DIRECT.open(r, timeout=20) as x:
        return json.loads(x.read())


def notes(gate: dict | None) -> str:
    """What was stopped while this page was drawn, a line each ("" for nothing)."""
    if not gate:
        return ""
    try:
        return "\n".join(_ask(gate, {"notes": True}).get("stopped") or [])
    except Exception as e:  # noqa: BLE001 - the picture is still good
        swallowed(e, "page_gate.notes")
        return ""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                        # every hop is asked about first


class _Stopped(Exception):
    pass


class _Outside:
    """The requests of one drawing to other sites, made by meshpool."""

    def __init__(self, gate: dict):
        from meshpool_harness import web
        self.gate = gate
        self.pool = ThreadPoolExecutor(12, thread_name_prefix="page-gate")
        self.open = urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=web._base_tls_context())).open
        self.kept: dict = {}

    def may(self, url: str, headers: dict, body: bytes | None, unread: bool) -> None:
        raw = body or b""
        try:
            text = raw[:TEXT].decode("utf-8")
        except UnicodeDecodeError:
            text = raw[:TEXT].decode("latin-1")
        if _ask(self.gate, {"url": url, "headers": headers, "body": text, "unread": unread or len(raw) > TEXT})["stop"]:
            raise _Stopped(url)

    def get(self, method: str, url: str, headers: dict, body: bytes | None, unread: bool) -> tuple:
        """(status, headers, body, the address it came from)."""
        from meshpool_harness.web import _inflate, ascii_url
        own = {k: v for k, v in headers.items() if k.lower() not in ("sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform",
                                                                     "user-agent")}
        send = {k: v for k, v in headers.items() if k.lower() not in ("accept-encoding", "host", "connection")}
        for _ in range(HOPS):
            self.may(url, own, body, unread)               # asked even for a file that is kept: the address is what counts
            key = (method, url)
            if key in self.kept:
                return self.kept[key]
            r = urllib.request.Request(ascii_url(url).split("#")[0], data=body, method=method, headers={**send, "Accept-Encoding": "gzip"})
            try:
                x = self.open(r, timeout=20)
            except urllib.error.HTTPError as e:
                x = e
            with x:
                heads, to = list(x.headers.items()), x.headers.get("Location")
                if x.status in (301, 302, 303, 307, 308) and to:
                    url = urljoin(url, to)
                    if urlsplit(url).scheme not in ("http", "https") or urlsplit(url).hostname in HOME:
                        raise OSError("sent back to this computer")
                    if x.status == 303 or (x.status in (301, 302) and method == "POST"):
                        method, body = "GET", None
                    continue
                data = x.read(LIMIT + 1)
                if (x.headers.get("Content-Encoding") or "").lower() == "gzip":
                    data = _inflate(data, 31, LIMIT + 1)
                if len(data) > LIMIT:
                    raise OSError("the file is too large")
                got = (x.status, {k: v for k, v in heads if k.lower() not in _DROP}, data, url)
                if method == "GET" and x.status == 200 and len(data) < 5_000_000:
                    self.kept[key] = got                   # the same font for each width and theme
                return got
        raise OSError("too many redirects")


def _wait(obj, fut):
    """The result of a request made on another thread, while the page goes on (Playwright runs everything else on this
    one: a wait that blocks it would load a page's files one by one)."""
    sync = getattr(obj, "_sync", None)
    if sync is None:
        return fut.result()
    import asyncio

    async def wait():
        return await asyncio.wrap_future(fut)
    return sync(wait())


def _home(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme in _IN_PAGE or (u.hostname or "").lower() in HOME


# WebRTC and WebTransport go round the request routing, and a shared worker has requests of its own
_NO_WAY_ROUND = ("(() => { for (const k of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'RTCDataChannel', 'WebTransport', "
                 "'SharedWorker']) { try { delete window[k]; } catch (e) {} } })()")


def guard(ctx, gate: dict, out: _Outside) -> None:
    """Every request of this context to another site goes through the chat's record; the rest is left alone."""
    def route(r):
        try:
            q = r.request
            if _home(q.url):
                r.continue_()
                return
            body = q.post_data_buffer
            unread = body is None and q.method not in ("GET", "HEAD", "OPTIONS", "DELETE")
            fut = out.pool.submit(out.get, q.method, q.url, dict(q.headers), body, unread)
            status, heads, data, last = _wait(r, fut)
            if last != q.url and q.resource_type == "document":       # a page that moved: it opens at its own address
                heads, status = {"Content-Type": "text/html"}, 200
                data = f"<script>location.replace({json.dumps(last).replace('<', chr(92) + 'u003c')})</script>".encode()
            r.fulfill(status=status, headers=heads, body=data)
        except Exception as e:  # noqa: BLE001 - stopped, not reachable, or the page is gone: it does not load
            if not isinstance(e, (_Stopped, OSError)):
                swallowed(e, "page_gate.route")
            with contextlib.suppress(Exception):
                r.abort("blockedbyclient" if isinstance(e, _Stopped) else "failed")

    def socket(ws):
        """The browser opens a socket itself, so one to another site has no way there; asked about only to name it."""
        try:
            url = re.sub(r"^ws", "http", ws.url)
            if _home(url):
                ws.connect_to_server()
                return
            ws.close()
            _ask(gate, {"url": url})
        except Exception as e:  # noqa: BLE001
            swallowed(e, "page_gate.socket")

    def failed(q):
        """A server on this computer that sends the browser on to another site: it has no way there, and is named."""
        try:
            if not _home(q.url) and q.redirected_from is not None:
                _ask(gate, {"url": q.url})
        except Exception as e:  # noqa: BLE001
            swallowed(e, "page_gate.failed")
    ctx.route("**/*", route)
    ctx.route_web_socket(re.compile(".*"), socket)
    ctx.on("requestfailed", failed)
    ctx.add_init_script(_NO_WAY_ROUND)


class _Shut:
    """A browser whose every context is guarded."""

    def __init__(self, browser, gate: dict):
        self._b, self._gate = browser, gate
        self._out = _Outside(gate)

    def __getattr__(self, name):
        return getattr(self._b, name)

    def new_context(self, **kw):
        ctx = self._b.new_context(**{**kw, "service_workers": "block"})
        guard(ctx, self._gate, self._out)
        return ctx

    def close(self):
        self._out.pool.shutdown(wait=False, cancel_futures=True)
        self._b.close()


def wrap(launch, gate: dict | None):
    """launch as it is without a gate (Full access, Skip, an outside agent); else a launch of a guarded browser. The
    browser itself must have been started with launch_args()."""
    return (lambda: _Shut(launch(), gate)) if gate else launch


def launch_args() -> list:
    from meshpool_harness.review_interact import LAUNCH_ARGS
    return list(LAUNCH_ARGS)
