"""Sign in with meshpool (client side). See docs/dev/signin-contract.md for what the backend answers.

Two flows end in the same place: the token response carries a meshpool API key scoped to the user (KEY_FIELD), and it
is saved through the same function first-run setup and `meshpool login` use (ui/server.onboard): checked with one
tiny call, then written owner-only with the provider settings.

  begin(redirect) / finish(state, code, error)   OAuth 2.0 authorization code with PKCE (S256). The redirect is the
                                                 app server's /oauth/callback, or a one-shot loopback listener
                                                 (browser_login) for the terminal.
  device_start() / device_poll(dev) / device_wait(dev)   RFC 8628 device authorization, for `meshpool login --device`.

Nothing here runs unless MH_MESHPOOL_SIGNIN=1. The key is never logged, never put in an exception message, a URL or a
reply to the UI: the functions that save it return only {"ok": True, ...} without it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from meshpool_harness import config as C
from meshpool_harness.core.swallowed import swallowed

LOG = logging.getLogger("meshpool.signin")

FLAG = "MH_MESHPOOL_SIGNIN"
URL_NAMES = {"authorize": "MH_SIGNIN_AUTHORIZE_URL", "token": "MH_SIGNIN_TOKEN_URL", "device": "MH_SIGNIN_DEVICE_URL"}
CLIENT_NAME = "MH_SIGNIN_CLIENT_ID"
KEY_FIELD = "meshpool_api_key"          # the field of the token response that carries the user's meshpool API key
SCOPE = "meshpool.api_key"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
FLOW_TTL = 900                          # seconds a started browser sign-in stays valid
LOOPBACK = ("127.0.0.1", "localhost", "::1")

OFF = "Sign in with meshpool is not turned on. Use your meshpool API key instead."
NOT_SET_UP = "Sign in with meshpool is not set up on this computer. Ask your IT team, or use your meshpool API key."
NOT_INVITED = ("This account has not been invited to meshpool yet. Ask your company admin to invite you, "
               "then try again.")
DENIED = "Sign-in was cancelled. Nothing was changed."
EXPIRED = "The sign-in took too long and expired. Start again."
STALE = "This sign-in link expired or was already used. Start again from meshpool."
NO_KEY = "meshpool signed you in but sent no key. Try again, or ask your IT team."
UNREACHABLE = "meshpool could not be reached. Check your internet connection, then try again."


class SigninError(Exception):
    """A sign-in that did not finish, in plain words for the user. Never carries the key or a code."""


# ---------- settings ------------------------------------------------------------------------------------------------

def _setting(name: str) -> str:
    v = os.environ.get(name)
    if v is None or not v.strip():
        try:
            v = str(C.read().get(name) or "")
        except Exception:  # noqa: BLE001 - an unreadable settings file means not set
            v = ""
    return v.strip()


# meshpool's sign-in service for each of its gateways: with only MH_MESHPOOL_SIGNIN=1 set, the app signs in where its
# gateway lives (staging: id.stg.meshpool.ai). The settings above still win when set.
ID_FOR_GATEWAY = {"llm.meshpool.ai": "https://id.meshpool.ai", "llm.stg.meshpool.ai": "https://id.stg.meshpool.ai"}
DEFAULT_CLIENT = "meshpool-desktop"


def _gateway_host() -> str:
    for v in (os.environ.get("MESHPOOL_BASE_URL", ""), _saved("MESHPOOL_BASE_URL")):
        h = (urllib.parse.urlparse(v.strip()).hostname or "").lower()
        if h:
            return h
    return "llm.meshpool.ai"


def _saved(name: str) -> str:
    try:
        return str(C.read().get(name) or "")
    except Exception:  # noqa: BLE001 - an unreadable settings file means not set
        return ""


def _default(name: str) -> str:
    """The address or client id meshpool's own sign-in service has for the gateway in use; "" for another gateway, and
    for the device address (the service has no device flow yet)."""
    idp = ID_FOR_GATEWAY.get(_gateway_host())
    if not idp:
        return ""
    return {URL_NAMES["authorize"]: idp + "/oauth/authorize", URL_NAMES["token"]: idp + "/oauth/token",
            CLIENT_NAME: DEFAULT_CLIENT}.get(name, "")


def enabled() -> bool:
    return _setting(FLAG) == "1"


def _require_on() -> None:
    if not enabled():
        raise SigninError(OFF)


def _checked_url(url: str) -> str:
    """HTTPS only, except a loopback host (a test server on this computer)."""
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if not host or u.scheme not in ("https", "http") or (u.scheme == "http" and host not in LOOPBACK):
        raise SigninError(NOT_SET_UP)
    return url


def endpoints(*need: str) -> dict:
    """The configured addresses and client id; each of `need` ("authorize", "token", "device") must be set."""
    _require_on()
    out = {"client_id": _setting(CLIENT_NAME) or _default(CLIENT_NAME)}
    if not out["client_id"]:
        raise SigninError(NOT_SET_UP)
    for k in need:
        v = _setting(URL_NAMES[k]) or _default(URL_NAMES[k])
        if not v:
            raise SigninError(NOT_SET_UP)
        out[k] = _checked_url(v)
    return out


# ---------- HTTP ----------------------------------------------------------------------------------------------------

def _post_form(url: str, form: dict) -> tuple[int, dict]:
    """POST a form, return (status, JSON object). A loopback address skips any proxy."""
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if host in LOOPBACK else \
        urllib.request.build_opener()
    try:
        with opener.open(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, OSError, TimeoutError):
        raise SigninError(UNREACHABLE) from None
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        body = {}
    return status, body if isinstance(body, dict) else {}


def _error_words(body: dict, status: int) -> str:
    """The backend's error, in plain words. Never echoes anything the backend sent besides a known error code."""
    err = str(body.get("error") or "")
    if not re.fullmatch(r"[a-z_]{1,40}", err):
        err = ""
    if err == "not_invited":
        return NOT_INVITED
    if err == "access_denied":
        return DENIED
    if err == "expired_token":
        return EXPIRED
    if err in ("invalid_grant", "invalid_request"):
        return STALE
    if err in ("invalid_client", "unauthorized_client", "unsupported_grant_type", "invalid_scope"):
        return NOT_SET_UP
    detail = err or ("HTTP " + str(status))
    return f"meshpool did not finish the sign-in ({detail}). Try again, or use your meshpool API key."


# ---------- saving the key ------------------------------------------------------------------------------------------

_SAVE_LOCK = threading.Lock()


def _save(tok: dict) -> dict:
    """Take the key out of a token response and save it with first-run setup's own function. Returns no key."""
    key = C.clean_key(str(tok.get(KEY_FIELD) or ""))
    if not key:
        raise SigninError(NO_KEY)
    from meshpool_harness.ui import server as SV
    with _SAVE_LOCK:
        r = SV.onboard({"provider": "meshpool", "key": key})
    if not r.get("ok"):
        detail = str(r.get("detail") or "The key could not be checked.").replace(key, "[key]")
        raise SigninError("meshpool signed you in, but the key did not work: " + detail)
    LOG.info("meshpool sign-in finished; key saved")
    out = {"ok": True}
    if r.get("no_credit"):
        out["no_credit"] = True
    if tok.get("email"):
        out["email"] = str(tok["email"])[:200]
    return out


# ---------- authorization code with PKCE ----------------------------------------------------------------------------

_LOCK = threading.Lock()
_FLOWS: dict[str, dict] = {}            # state -> {verifier, redirect, t}
LAST: dict = {"status": "idle", "message": ""}   # the latest browser sign-in, for the app to poll


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def begin(redirect: str) -> str:
    """Start a browser sign-in; returns the authorize URL to open. `redirect` must be a loopback http address."""
    ep = endpoints("authorize", "token")
    ru = urllib.parse.urlparse(redirect)
    if ru.scheme != "http" or (ru.hostname or "") not in LOOPBACK:
        raise SigninError(NOT_SET_UP)
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    now = time.time()
    with _LOCK:
        for k in [k for k, v in _FLOWS.items() if now - v["t"] > FLOW_TTL]:
            _FLOWS.pop(k, None)
        _FLOWS[state] = {"verifier": verifier, "redirect": redirect, "t": now}
        LAST.update(status="pending", message="Waiting for you to sign in.")
    q = {"response_type": "code", "client_id": ep["client_id"], "redirect_uri": redirect, "scope": SCOPE,
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    sep = "&" if "?" in ep["authorize"] else "?"
    return ep["authorize"] + sep + urllib.parse.urlencode(q)


def owns_state(state: str) -> bool:
    """True when `state` belongs to a meshpool sign-in this process started (and the feature is on)."""
    if not state or not enabled():
        return False
    with _LOCK:
        return any(secrets.compare_digest(state.encode(), k.encode()) for k in _FLOWS)


def finish(state: str, code: str | None, error: str | None = None) -> dict:
    """The browser came back. Check `state`, exchange the code, save the key. Raises SigninError in plain words."""
    try:
        _require_on()
        f = None
        with _LOCK:
            for k in list(_FLOWS):
                if state and secrets.compare_digest(str(state).encode(), k.encode()):
                    f = _FLOWS.pop(k)
                    break
        if not f or time.time() - f["t"] > FLOW_TTL:
            raise SigninError(STALE)
        if error or not code:
            raise SigninError(_error_words({"error": error or "access_denied"}, 400))
        ep = endpoints("authorize", "token")
        status, tok = _post_form(ep["token"], {"grant_type": "authorization_code", "code": code,
                                               "redirect_uri": f["redirect"], "client_id": ep["client_id"],
                                               "code_verifier": f["verifier"]})
        if status != 200:
            raise SigninError(_error_words(tok, status))
        r = _save(tok)
    except SigninError as e:
        with _LOCK:
            LAST.update(status="error", message=str(e))
        LOG.info("meshpool sign-in did not finish")
        raise
    with _LOCK:
        LAST.clear()
        LAST.update(status="done", message="You are signed in to meshpool.", no_credit=bool(r.get("no_credit")))
    return r


def status() -> dict:
    with _LOCK:
        return dict(LAST)


def cancel() -> None:
    with _LOCK:
        _FLOWS.clear()
        LAST.clear()
        LAST.update(status="idle", message="")


def result_page(ok: bool, message: str) -> str:
    """The page the browser shows after the redirect. Plain words only."""
    return ("<!doctype html><meta charset=utf-8><title>meshpool</title><body style=\"font:15px -apple-system,"
            "Segoe UI,sans-serif;display:grid;place-items:center;height:90vh;color:#0B131F\"><div style=\"max-width:"
            "460px\"><h2 style=\"margin:0 0 8px\">" + ("Signed in" if ok else "Sign-in did not finish") +
            "</h2><p>" + message.replace("&", "&amp;").replace("<", "&lt;") + "</p></div>")


def browser_login(open_browser=None, timeout: float = 300, say=print) -> dict:
    """The terminal's browser sign-in: a one-shot listener on a free loopback port takes the redirect."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    _require_on()
    done = threading.Event()
    box: dict = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):           # the query carries the code: never logged
            pass

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path != "/oauth/callback":
                self.send_response(404)
                self.end_headers()
                return
            q = urllib.parse.parse_qs(u.query)
            if not owns_state(q.get("state", [""])[0]):      # a stray or forged request must not end the real sign-in
                b = result_page(False, STALE).encode()
                self.send_response(400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            try:
                box["r"] = finish(q.get("state", [""])[0], q.get("code", [None])[0], q.get("error", [None])[0])
                ok, msg = True, "You are signed in. You can close this tab and go back to meshpool."
            except SigninError as e:
                box["e"] = e
                ok, msg = False, str(e)
            b =result_page(ok, msg).encode()
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            done.set()

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = begin(f"http://127.0.0.1:{srv.server_address[1]}/oauth/callback")
        say("Opening your browser to sign in to meshpool. If it does not open, go to:")
        say("  " + url)
        if open_browser is None:
            import webbrowser
            open_browser = webbrowser.open
        try:
            open_browser(url)
        except Exception as _e:  # noqa: BLE001 - the printed link still works
            swallowed(_e, "core.meshpool_signin.browser_login")
        if not done.wait(timeout):
            cancel()
            raise SigninError(EXPIRED)
    finally:
        srv.shutdown()
        srv.server_close()
    if "e" in box:
        raise box["e"]
    return box["r"]


# ---------- device authorization (RFC 8628) -------------------------------------------------------------------------

def device_start() -> dict:
    """Ask for a device code. Returns what to show (user_code, verification_uri...) plus the internal device_code."""
    ep = endpoints("device", "token")
    status, body = _post_form(ep["device"], {"client_id": ep["client_id"], "scope": SCOPE})
    if status != 200 or not body.get("device_code") or not body.get("user_code"):
        raise SigninError(_error_words(body, status))
    vuri = str(body.get("verification_uri") or "")
    vfull = str(body.get("verification_uri_complete") or "")
    try:
        _checked_url(vuri)
        if vfull:
            _checked_url(vfull)
    except SigninError:
        raise SigninError(NOT_SET_UP) from None
    try:
        interval = min(60, max(1, int(body.get("interval") or 5)))
        expires_in = min(1800, max(1, int(body.get("expires_in") or 900)))
    except (TypeError, ValueError, OverflowError):
        raise SigninError(NOT_SET_UP) from None
    return {"device_code": str(body["device_code"]), "user_code": str(body["user_code"]), "verification_uri": vuri,
            "verification_uri_complete": vfull, "interval": interval, "expires_at": time.time() + expires_in}


def device_poll(dev: dict) -> dict:
    """One poll of the token endpoint: {"status": "pending"|"slow_down"} or the saved result {"ok": True}."""
    ep = endpoints("device", "token")
    status, tok = _post_form(ep["token"], {"grant_type": DEVICE_GRANT, "device_code": dev["device_code"],
                                           "client_id": ep["client_id"]})
    if status == 200:
        return _save(tok)
    err = str(tok.get("error") or "")
    if err == "authorization_pending":
        return {"status": "pending"}
    if err == "slow_down":
        dev["interval"] = int(dev.get("interval") or 5) + 5      # RFC 8628 3.5: add 5 seconds, from now on
        return {"status": "slow_down"}
    raise SigninError(_error_words(tok, status))


def device_wait(dev: dict, sleep=time.sleep, on_status=None) -> dict:
    """Poll until the user approves, denies, or the code expires."""
    while True:
        if time.time() > dev["expires_at"]:
            raise SigninError(EXPIRED)
        sleep(dev["interval"])
        if time.time() > dev["expires_at"]:
            raise SigninError(EXPIRED)
        r = device_poll(dev)
        if r.get("ok"):
            return r
        if on_status:
            on_status(r["status"])
