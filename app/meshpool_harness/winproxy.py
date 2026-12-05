"""The company proxy on Windows, found the way a browser finds it.

Python's own proxy lookup (urllib.request.getproxies) reads only the fixed address in Internet Options. Many company
laptops have no fixed address: Windows learns the proxy from an automatic configuration script (a PAC file) or by
discovery (WPAD), and a Python program then goes straight out, which the company's firewall drops, so the model
never answers. WinHTTP, part of Windows, runs that script for us. No administrator rights are needed.

``apply()`` asks WinHTTP once at start-up, in the background, for the proxy that serves the model address, and sets
HTTPS_PROXY / HTTP_PROXY for this process (and the programs it starts) only when nothing is set already. Local
addresses always bypass it. Proxies that ask for a Windows sign-in (NTLM, Kerberos) are not handled here.
MESHPOOL_PROXY_AUTODETECT=0 turns it off. Everything is a no-op off Windows and never raises.
"""
from __future__ import annotations

import ctypes
import os
import threading
import urllib.request
from urllib.parse import urlparse

LOCAL = "localhost,127.0.0.1,::1"
_DONE = {"ran": False, "found": ""}


def pick(spec: str, scheme: str = "https") -> str:
    """One proxy address ("http://host:port") from what WinHTTP returns: "host:port", "a:1;b:2" (a list: the first),
    or "http=a:80;https=b:443" (one per scheme). "" when there is none or the answer is DIRECT."""
    best = ""
    for part in [p.strip() for p in (spec or "").replace(" ", ";").split(";") if p.strip()]:
        if "=" in part:
            key, _, val = part.partition("=")
            if key.strip().lower() == scheme and val.strip():
                return _url(val.strip())
            continue
        best = best or part
    return _url(best) if best else ""


def _url(addr: str) -> str:
    addr = addr.strip()
    if not addr or addr.upper() == "DIRECT":
        return ""
    return addr if "://" in addr else "http://" + addr


class _IeConfig(ctypes.Structure):
    _fields_ = [("fAutoDetect", ctypes.c_int), ("lpszAutoConfigUrl", ctypes.c_wchar_p),
                ("lpszProxy", ctypes.c_wchar_p), ("lpszProxyBypass", ctypes.c_wchar_p)]


class _AutoOptions(ctypes.Structure):
    _fields_ = [("dwFlags", ctypes.c_uint32), ("dwAutoDetectFlags", ctypes.c_uint32),
                ("lpszAutoConfigUrl", ctypes.c_wchar_p), ("lpvReserved", ctypes.c_void_p),
                ("dwReserved", ctypes.c_uint32), ("fAutoLogonIfChallenged", ctypes.c_int)]


class _ProxyInfo(ctypes.Structure):
    _fields_ = [("dwAccessType", ctypes.c_uint32), ("lpszProxy", ctypes.c_wchar_p),
                ("lpszProxyBypass", ctypes.c_wchar_p)]


def _winhttp(url: str) -> str:
    """WinHTTP's answer for `url` as a proxy spec ("" = go direct). Raises OSError/AttributeError off Windows."""
    wh = ctypes.WinDLL("winhttp", use_last_error=True)
    wh.WinHttpOpen.restype = ctypes.c_void_p
    wh.WinHttpOpen.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    wh.WinHttpCloseHandle.argtypes = [ctypes.c_void_p]
    wh.WinHttpGetProxyForUrl.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.POINTER(_AutoOptions),
                                         ctypes.POINTER(_ProxyInfo)]
    cfg = _IeConfig()
    fixed = ""
    if wh.WinHttpGetIEProxyConfigForCurrentUser(ctypes.byref(cfg)):
        fixed = cfg.lpszProxy or ""
        if fixed and not cfg.lpszAutoConfigUrl and not cfg.fAutoDetect:
            return fixed                                  # a fixed address only: urllib already reads it
    opts = _AutoOptions()
    if cfg.lpszAutoConfigUrl:
        opts.dwFlags |= 2                                 # WINHTTP_AUTOPROXY_CONFIG_URL
        opts.lpszAutoConfigUrl = cfg.lpszAutoConfigUrl
    if cfg.fAutoDetect or not cfg.lpszAutoConfigUrl:
        opts.dwFlags |= 1                                 # WINHTTP_AUTOPROXY_AUTO_DETECT
        opts.dwAutoDetectFlags = 3                        # DHCP, then DNS
    opts.fAutoLogonIfChallenged = 1
    sess = wh.WinHttpOpen("meshpool", 1, None, None, 0)   # WINHTTP_ACCESS_TYPE_NO_PROXY: the lookup is all we want
    if not sess:
        return fixed
    try:
        info = _ProxyInfo()
        if wh.WinHttpGetProxyForUrl(sess, url, ctypes.byref(opts), ctypes.byref(info)):
            return info.lpszProxy or ""
        return fixed
    finally:
        wh.WinHttpCloseHandle(sess)


def _has_env_proxy(env=None) -> bool:
    env = os.environ if env is None else env
    return any(env.get(k) for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"))


def apply(url: str | None = None, name: str | None = None, lookup=None, env=None, wait: float = 6.0) -> str:
    """Set the proxy WinHTTP finds for `url` (default: the model address) in the environment, unless one is set or
    urllib already finds one. Returns the proxy set, or "". Waits at most `wait` seconds (discovery can be slow)."""
    env = os.environ if env is None else env
    if (name or os.name) != "nt" or _DONE["ran"] and lookup is None:
        return _DONE["found"] if lookup is None else ""
    if str(env.get("MESHPOOL_PROXY_AUTODETECT", "")).strip().lower() in ("0", "false", "no", "off"):
        return ""
    if lookup is None:
        _DONE["ran"] = True
    if _has_env_proxy(env) or (lookup is None and urllib.request.getproxies().get("https")):
        return ""
    target = url or env.get("MESHPOOL_BASE_URL") or "https://llm.meshpool.ai/v1"
    box: dict = {}

    def work():
        try:
            box["spec"] = (lookup or _winhttp)(target)
        except Exception as e:  # noqa: BLE001 - any failure means "no proxy found"
            box["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(wait)
    proxy = pick(box.get("spec", ""), urlparse(target).scheme or "https")
    if not proxy:
        return ""
    for k in ("HTTPS_PROXY", "HTTP_PROXY"):
        env.setdefault(k, proxy)
    no = [x for x in (env.get("NO_PROXY") or env.get("no_proxy") or "").split(",") if x.strip()]
    env["NO_PROXY"] = ",".join(no + [x for x in LOCAL.split(",") if x not in no])
    if lookup is None:
        _DONE["found"] = proxy
    return proxy
