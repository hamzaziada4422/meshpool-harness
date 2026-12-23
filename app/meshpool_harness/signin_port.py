"""The page a browser sign-in comes back to when the app itself is on another port.

A service that keeps a list of redirect addresses compares them letter for letter. The app takes the next free port
when 8765 is in use at start-up, so its own address changes and the service would refuse it. For the length of one
sign-in meshpool then listens on the registered address too, on 127.0.0.1 only."""
from __future__ import annotations

import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = ("<!doctype html><meta charset=utf-8><title>meshpool</title><body style=\"font:15px -apple-system,Segoe UI,"
        "sans-serif;display:grid;place-items:center;height:90vh\"><div style=\"max-width:460px\"><h2>{title}</h2>"
        "<p>{msg}</p></div>")
KEEP_S = 900                                 # as long as a sign-in may take (mcp_apps drops it after that too)
_LOCK = threading.Lock()
_OPEN: dict[int, "_Return"] = {}


class PortBusy(Exception):
    pass


def page(title: str, msg: str) -> bytes:
    return PAGE.format(title=title, msg=msg.replace("&", "&amp;").replace("<", "&lt;")).encode("utf-8")


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"    # on Windows that option would share a port another program is using


class _Return:
    def __init__(self, port: int, finish):
        self.finish = finish
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                if u.path != "/oauth/callback":
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                mine, ok, msg = outer.finish(dict(urllib.parse.parse_qsl(u.query)))
                body = page("Connected" if ok else "Sign-in did not finish", msg)
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if mine:                     # the answer it was waiting for: a stray request does not end the wait
                    threading.Thread(target=close, args=(port, outer), daemon=True).start()
        self.httpd = _Http(("127.0.0.1", port), H)
        threading.Thread(target=self.httpd.serve_forever, name="signin-return", daemon=True).start()
        self.timer = threading.Timer(KEEP_S, close, args=(port, self))
        self.timer.daemon = True
        self.timer.start()


def listen(port: int, finish) -> None:
    """Answer on this port until the sign-in comes back. `finish(query)` handles it and returns (it was a sign-in of
    ours, it worked, what to tell the person). PortBusy when another program has the port."""
    with _LOCK:
        cur = _OPEN.get(port)
        if cur:                              # an earlier try is still open: the same page serves this one, for longer
            cur.timer.cancel()
            cur.timer = threading.Timer(KEEP_S, close, args=(port, cur))
            cur.timer.daemon = True
            cur.timer.start()
            return
        try:
            _OPEN[port] = _Return(port, finish)
        except OSError as e:
            raise PortBusy(str(e)) from e


def close(port: int, which: _Return | None = None) -> None:
    with _LOCK:
        cur = _OPEN.get(port)
        if not cur or (which and cur is not which):
            return
        _OPEN.pop(port)
    cur.timer.cancel()
    cur.httpd.shutdown()
    cur.httpd.server_close()
