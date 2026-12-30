"""Sign in with meshpool (client side). See docs/dev/signin-contract.md for what the backend answers.

Two flows end in the same place: the token response carries a meshpool API key scoped to the user (KEY_FIELD), and it
is saved through the same function first-run setup and `meshpool login` use (ui/server.onboard): checked with one
tiny call, then written owner-only with the provider settings.

  begin(redirect) / finish(state, code, error)   OAuth 2.0 authorization code with PKCE (S256). The redirect is the
                                                 app server's /oauth/callback, or a one-shot loopback listener
                                                 (browser_login) for the terminal.
  device_start() / device_poll(dev) / device_wait(dev)   RFC 8628 device authorization, for `meshpool login --device`.

MH_MESHPOOL_SIGNIN: 1 on, 0 off, auto (the default) on when meshpool's sign-in service for the gateway in use accepts
the desktop app (available(): its discovery lists the scope and its authorize page takes the client with a loopback
redirect). When it is on, signing in is the only way to give the app a meshpool key: setup and Settings offer no key
box for meshpool. The key is never logged, never put in an exception message, a URL or a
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

OFF = ("Sign in with meshpool is not turned on (MH_MESHPOOL_SIGNIN=0 on this computer). Remove that setting, then "
       "restart meshpool.")
NOT_SET_UP = "Sign in with meshpool is not set up on this computer. Ask your IT team."
NOT_INVITED = ("This account has not been invited to meshpool yet. Ask your company admin to invite you, "
               "then try again.")
DENIED = "Sign-in was cancelled. Nothing was changed."
EXPIRED = "The sign-in took too long and expired. Start again."
STALE = "This sign-in link expired or was already used. Start again from meshpool."
NO_KEY = "meshpool signed you in but sent no key. Try again, or ask your IT team."
UNREACHABLE = "meshpool could not be reached. Check your internet connection, then try again."
NOT_READY_PROD = ("Sign-in is not switched on yet on meshpool's side. Nothing was changed. Try again later, or ask "
                  "your meshpool contact.")
NOT_READY = "meshpool's sign-in service does not accept this app yet. Try again later, or ask your IT team."
NO_SEAT = "This account has no seat in a workspace. Ask your workspace admin to add you."
API_KEYS_DISABLED = "Your workspace does not allow keys for the app. Ask your workspace admin to turn them on."
KEY_LIMIT_REACHED = ("You have the most keys allowed. Delete one you no longer use on meshpool.ai under API keys, "
                     "then sign in again.")
WORKSPACE_NOT_READY = "Your workspace is still being set up. Try again in a few minutes."
SERVER_ERROR = "meshpool had a problem on its side. Try again in a few minutes."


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


# meshpool's sign-in service. 0.0.49: production only, whatever gateway is set (owner: "it doesn't fall back onto
# staging. It's only for meshpool.ai"); a gateway on this computer (a test) has none. The settings above still win.
ID_FOR_GATEWAY = {"llm.meshpool.ai": "https://id.meshpool.ai"}
DEFAULT_CLIENT = "meshpool-desktop"
# The meshpool server the app signs in to and sends chats to. 0.0.49: production only; staging is gone.
SERVERS = {"production": "https://llm.meshpool.ai/v1"}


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
    host = _gateway_host()
    idp = ID_FOR_GATEWAY.get(host) or ("" if host in LOOPBACK else ID_FOR_GATEWAY["llm.meshpool.ai"])
    if not idp:
        return ""
    return {URL_NAMES["authorize"]: idp + "/oauth/authorize", URL_NAMES["token"]: idp + "/oauth/token",
            CLIENT_NAME: DEFAULT_CLIENT}.get(name, "")


def mode() -> str:
    """"on", "off" or "auto" from MH_MESHPOOL_SIGNIN. Unset is on (0.0.46): signing in is the only way to connect a
    meshpool account. auto turns it on only where meshpool's service accepts the app; 0 brings back the key box."""
    v = _setting(FLAG).lower()
    if v == "auto":
        return "auto"
    if v in ("0", "off", "false", "no"):
        return "off"
    return "on"


def server() -> str:
    """"production" or "custom": the meshpool server the app signs in to and sends chats to."""
    h = _gateway_host()
    for name, url in SERVERS.items():
        if h == urllib.parse.urlparse(url).hostname:
            return name
    return "custom"


def set_server(name: str) -> str:
    """Point the app at meshpool's production server (MESHPOOL_BASE_URL). 0.0.49: the only server there is."""
    url = SERVERS.get(str(name or ""))
    if not url:
        raise SigninError("meshpool signs in to production only.")
    C.write({"MESHPOOL_BASE_URL": url})
    with _PROBE_LOCK:
        _PROBE.clear()
    return server()


def server_choice() -> bool:
    """Never. The app signs in to production (id.meshpool.ai) only; 0.0.49 removed the hidden staging fallback."""
    return False


def _known_available() -> bool:
    """available() without waiting: the answer already known; when none is, ask in the background and say no."""
    authorize = _setting(URL_NAMES["authorize"]) or _default(URL_NAMES["authorize"])
    client = _setting(CLIENT_NAME) or _default(CLIENT_NAME)
    with _PROBE_LOCK:
        if _PROBE.get("key") == authorize + "|" + client and time.time() - _PROBE["t"] < _PROBE["ttl"]:
            return bool(_PROBE["ok"])
    try:
        d = json.loads(_probe_file().read_text(encoding="utf-8"))
        if d.get("key") == authorize + "|" + client and 0 <= time.time() - float(d["t"]) < (PROBE_OK_S if d["ok"] else PROBE_NO_S):
            return bool(d["ok"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    threading.Thread(target=available, name="signin-probe", daemon=True).start()
    return False


def not_ready() -> str:
    """Why a sign-in cannot start on meshpool's own service, in plain words."""
    if "did not answer" in probe_reason():
        return UNREACHABLE
    return NOT_READY_PROD if server() == "production" else NOT_READY


def check_ready() -> None:
    """Before the browser opens: meshpool's own service for this server must accept the app, so a production account
    is never sent to an error page while production's service is not set up. Addresses set by hand are not checked."""
    if _setting(URL_NAMES["authorize"]) or _setting(CLIENT_NAME) or not _default(URL_NAMES["authorize"]):
        return
    if not available() and not available(force=True):     # a person pressed Sign in: a "no" kept from earlier is asked again
        raise SigninError(not_ready())


PROBE_OK_S = 6 * 3600                  # a service that accepts the app is asked again after this
PROBE_NO_S = 15 * 60                   # one that does not, after this
PROBE_NET_S = 60                       # no answer at all (offline): asked again soon, and not written down
_PROBE_LOCK = threading.Lock()
_PROBE: dict = {}                      # {"key": authorize|client, "ok": bool, "t": time, "why": str}


def _probe_file():
    return C.home() / "signin_probe.json"


def _get_status(url: str, timeout: float) -> tuple[int, bytes]:
    """GET without following redirects: (status, first 64 KiB of the body). Raises OSError when nothing answered."""
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    handlers = [_NoRedirect()] + ([urllib.request.ProxyHandler({})] if host in LOOPBACK else [])
    req = urllib.request.Request(url, headers={"Accept": "application/json, text/html", "User-Agent": "meshpool-desktop"})
    try:
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as r:
            return r.status, r.read(1 << 16)
    except urllib.error.HTTPError as e:
        return e.code, e.read(1 << 16) if e.fp else b""
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise OSError(str(e)) from None


def _ask_service(authorize: str, client: str, timeout: float, token: str = "") -> tuple[bool, str]:
    """(accepts the app, why not). Raises OSError when the service did not answer."""
    u = urllib.parse.urlparse(authorize)
    st, raw = _get_status(f"{u.scheme}://{u.netloc}/.well-known/openid-configuration", timeout)
    if st == 200:
        try:
            scopes = json.loads(raw or b"{}").get("scopes_supported")
        except (ValueError, AttributeError):
            scopes = None
        if isinstance(scopes, list) and SCOPE not in scopes:
            return False, f"the service does not offer the {SCOPE} scope"
    _v, challenge = _pkce()
    q = {"response_type": "code", "client_id": client, "redirect_uri": "http://127.0.0.1:53682/oauth/callback",
         "scope": SCOPE, "state": "probe" + secrets.token_urlsafe(12), "code_challenge": challenge,
         "code_challenge_method": "S256"}
    st, _raw = _get_status(authorize + ("&" if "?" in authorize else "?") + urllib.parse.urlencode(q), timeout)
    if st >= 500:
        raise OSError(f"HTTP {st}")
    if st >= 400:
        return False, f"the service does not accept the {client} client (HTTP {st})"
    # The token endpoint must know the client too: a made-up code then fails as invalid_grant, never invalid_client.
    # An authorize page can answer 200 with an error page, so this is what proves the client is registered.
    if token:
        verifier, _c = _pkce()
        try:
            st, body = _post_form(token, {"grant_type": "authorization_code", "code": "probe-" + secrets.token_urlsafe(9),
                                          "redirect_uri": q["redirect_uri"], "client_id": client,
                                          "code_verifier": verifier})
        except SigninError:
            raise OSError("token endpoint did not answer") from None
        err = str(body.get("error") or "")
        if st >= 500:
            raise OSError(f"HTTP {st}")
        if st == 200 or err in ("invalid_client", "unauthorized_client", "unsupported_grant_type") or st == 404:
            return False, f"the token endpoint does not accept the {client} client ({err or 'HTTP ' + str(st)})"
    return True, ""


def available(timeout: float = 3.0, force: bool = False) -> bool:
    """Whether meshpool's sign-in service for the gateway in use accepts this app. Cached (in memory and in the data
    folder), so only the first start after a change waits on the network."""
    authorize = _setting(URL_NAMES["authorize"]) or _default(URL_NAMES["authorize"])
    token = _setting(URL_NAMES["token"]) or _default(URL_NAMES["token"])
    client = _setting(CLIENT_NAME) or _default(CLIENT_NAME)
    if not (authorize and token and client):
        return False
    try:
        _checked_url(authorize)
        _checked_url(token)
    except SigninError:
        return False
    key = authorize + "|" + client
    now = time.time()
    with _PROBE_LOCK:
        if not force and _PROBE.get("key") == key and now - _PROBE["t"] < _PROBE["ttl"]:
            return _PROBE["ok"]
        if not force and _PROBE.get("key") != key:
            try:
                d = json.loads(_probe_file().read_text(encoding="utf-8"))
                if d.get("key") == key and 0 <= now - float(d["t"]) < (PROBE_OK_S if d["ok"] else PROBE_NO_S):
                    _PROBE.update(key=key, ok=bool(d["ok"]), t=float(d["t"]), ttl=PROBE_OK_S if d["ok"] else PROBE_NO_S,
                                  why=str(d.get("why") or ""))
                    return _PROBE["ok"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
        try:
            ok, why = _ask_service(authorize, client, timeout, token)
        except OSError:
            _PROBE.update(key=key, ok=False, t=now, ttl=PROBE_NET_S, why="the sign-in service did not answer")
            return False
        _PROBE.update(key=key, ok=ok, t=now, ttl=PROBE_OK_S if ok else PROBE_NO_S, why=why)
        try:
            from meshpool_harness import fsio
            fsio.atomic_write_json(_probe_file(), {"key": key, "ok": ok, "t": now, "why": why}, indent=None)
        except Exception as _e:  # noqa: BLE001 - the cache is only a cache
            swallowed(_e, "core.meshpool_signin.available")
        LOG.info("meshpool sign-in service %s the desktop app", "accepts" if ok else "does not accept")
        return ok


def probe_reason() -> str:
    with _PROBE_LOCK:
        return str(_PROBE.get("why") or "")


def warm_up() -> None:
    """Ask the service in the background at start-up, so setup and Settings find the answer ready."""
    if mode() != "off":
        threading.Thread(target=available, name="signin-probe", daemon=True).start()


def enabled() -> bool:
    m = mode()
    return m == "on" or (m == "auto" and available())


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
    if err == "no_seat":
        return NO_SEAT
    if err == "api_keys_disabled":
        return API_KEYS_DISABLED
    if err == "key_limit_reached":
        return KEY_LIMIT_REACHED
    if err == "workspace_not_ready":
        return WORKSPACE_NOT_READY
    if err == "server_error":
        return SERVER_ERROR
    detail = err or ("HTTP " + str(status))
    return f"meshpool did not finish the sign-in ({detail}). Try again."


# ---------- saving the key ------------------------------------------------------------------------------------------

_SAVE_LOCK = threading.Lock()


def _save(tok: dict, stopped=lambda: False) -> dict:
    """Take the key out of a token response and save it with first-run setup's own function. Returns no key."""
    key = C.clean_key(str(tok.get(KEY_FIELD) or ""))
    if not key:
        raise SigninError(NO_KEY)
    from meshpool_harness.ui import server as SV
    with _SAVE_LOCK:
        r = SV.onboard({"provider": "meshpool", "key": key}, stopped)
    if not r.get("ok"):
        if stopped():
            raise SigninError(DENIED)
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
_DONE: list = []                         # states of sign-ins that finished: a reload of the browser's last page says so again
_STOPS = [0]                             # how often a sign-in was cancelled: one that is being finished sees it here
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
        return any(secrets.compare_digest(state.encode(), k.encode()) for k in [*_FLOWS, *_DONE])


def finish(state: str, code: str | None, error: str | None = None) -> dict:
    """The browser came back. Check `state`, exchange the code, save the key. Raises SigninError in plain words."""
    stops = _STOPS[0]
    with _LOCK:
        if any(secrets.compare_digest(str(state or "").encode(), k.encode()) for k in _DONE):
            return {"ok": True}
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
        r = _save(tok, lambda: _STOPS[0] != stops)
    except SigninError as e:
        with _LOCK:
            if _STOPS[0] == stops:               # after Stop there is nothing to report
                LAST.update(status="error", message=str(e))
        LOG.info("meshpool sign-in did not finish")
        raise
    except Exception as e:  # noqa: BLE001 - a full disk, a settings file that cannot be written: the app must not wait on
        said = f"meshpool did not finish the sign-in ({type(e).__name__}). Try again."
        with _LOCK:
            LAST.update(status="error", message=said)
        LOG.warning("meshpool sign-in failed: %s", type(e).__name__)
        raise SigninError(said) from None
    with _LOCK:
        _DONE[:] = [*_DONE[-9:], state]
        LAST.clear()
        LAST.update(status="done", message="You are signed in to meshpool.", no_credit=bool(r.get("no_credit")))
    return r


def service_failed(message: str) -> bool:
    """True when a sign-in failed on meshpool's side (not set up, unreachable, no key, an unknown error), not because
    the user cancelled, waited too long or is not invited: the app then asks the service again next time."""
    m = str(message or "")
    return m in (NOT_SET_UP, UNREACHABLE, NO_KEY, NOT_READY_PROD, NOT_READY, WORKSPACE_NOT_READY, SERVER_ERROR) or \
        m.startswith("meshpool did not finish the sign-in") or \
        m.startswith("meshpool signed you in, but the key did not work")


def forget_probe() -> None:
    """Ask the service again next time (after a sign-in that failed on its side)."""
    with _PROBE_LOCK:
        _PROBE.clear()
    try:
        _probe_file().unlink(missing_ok=True)
    except OSError as _e:
        swallowed(_e, "core.meshpool_signin.forget_probe")


def status() -> dict:
    with _LOCK:
        out = dict(LAST)
    if out.get("status") == "error" and service_failed(out.get("message", "")):
        out["service_error"] = True
    return out


def cancel() -> None:
    with _LOCK:
        _STOPS[0] += 1
        _FLOWS.clear()
        LAST.clear()
        LAST.update(status="idle", message="")


def result_page(ok: bool, message: str, head: str = "", lang: str = "en") -> str:
    """The page the browser shows after the redirect. Plain words only. head and lang: the app's own language."""
    return (f"<!doctype html><html lang=\"{lang}\" dir=\"{'rtl' if lang == 'ar' else 'ltr'}\"><meta charset=utf-8><title>meshpool</title><body style=\"font:15px -apple-system,"
            "Segoe UI,sans-serif;display:grid;place-items:center;height:90vh;color:#0B131F\"><div style=\"max-width:"
            "460px\"><h2 style=\"margin:0 0 8px\">" + (head or ("Signed in" if ok else "Sign-in did not finish")) +
            "</h2><p>" + message.replace("&", "&amp;").replace("<", "&lt;") + "</p></div>")


def browser_login(open_browser=None, timeout: float = 300, say=print) -> dict:
    """The terminal's browser sign-in: a one-shot listener on a free loopback port takes the redirect."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    _require_on()
    check_ready()                            # production's service not set up yet: say so, open no error page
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
