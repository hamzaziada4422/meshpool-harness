"""Web search, page reading and multi-source research without a browser.

Search runs keyless on the ddgs metasearch library, Bing and Yahoo in parallel, then Brave and DuckDuckGo, then
Wikipedia's API, and merges the results. If the user
adds a search API key in settings (Brave, Tavily, Serper or a SearXNG address), that backend goes first.
Pages are fetched over plain HTTPS and reduced to readable text: the main article, headings and lists, with the
title and publish date. PDFs and Office files are read with docread. research() searches several queries, opens
the best sources in parallel and returns the passages that answer the question, with their links.
"""
from __future__ import annotations

import base64
import html
import http.client
import ipaddress
import json
import os
from concurrent.futures import FIRST_COMPLETED
from concurrent.futures import TimeoutError as _FutTimeout
from concurrent.futures import wait as _fwait
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
HEAD = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8"}
RECENCY = {"day": ("d", 'ex1:"ez1"'), "week": ("w", 'ex1:"ez2"'), "month": ("m", 'ex1:"ez3"'), "year": ("y", "")}
SKIP_HOSTS = ("facebook.com", "instagram.com", "pinterest.", "tiktok.com", "accounts.google.", "login.",
              "britannica.com", "sciencedirect.com", "researchgate.net")   # refuse every script (403): skipped up front
DOC_EXT = (".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".csv")
_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()


class WebError(Exception):
    pass


class _TLSVerifyFailed(WebError):
    """The server's certificate did not verify. `code` is OpenSSL's verify code (62 the name does not match, 20 or 2 an
    issuer is missing from what the server sent), so _get can try what a browser would before giving up."""

    def __init__(self, text: str, code: int | None, host: str, port: int):
        super().__init__(text)
        self.code, self.host, self.port = code, host, port


# ---------- HTTP ---------------------------------------------------------------------------------------------------

def _private_allowed() -> bool:
    return os.environ.get("MH_ALLOW_PRIVATE_FETCH", "").strip().lower() in ("1", "true", "yes", "on")


_FAKE_IP = ipaddress.ip_network("198.18.0.0/15")   # answers from proxy apps' fake-IP DNS (Clash, Surge...)


def _refuse(url: str, host: str, ip) -> None:
    raise WebError(f"refused {url}: {host} is a local or private network address ({ip}). Only public web pages can "
                   "be read (set MH_ALLOW_PRIVATE_FETCH=1 to allow local addresses).")


def _check_ip(url: str, host: str, ip) -> None:
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip in _FAKE_IP:
        return                                   # a local proxy app stands in for a public host: it fetches the page
    if not ip.is_global or ip.is_multicast:
        _refuse(url, host, ip)


def _domains(key: str) -> list[str]:
    return [d.strip().lower().lstrip(".").removeprefix("*.").rstrip(".") for d in os.environ.get(key, "").split(",")
            if d.strip()]


def _covers(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _host_of(url: str) -> str:
    """The host a browser or HTTP client would reach, normalised (IDNA, case, trailing dots); "" when unclear."""
    u = str(url or "").strip()
    if "\\" in u or u.startswith("//") or "://" not in u or re.search(r"[\x00-\x20]", u.split("#")[0]):
        return ""
    host = (urllib.parse.urlsplit(u).hostname or "").strip()
    try:
        host = host.encode("idna").decode("ascii") if host and not host.isascii() else host
    except UnicodeError:
        return ""
    return host.rstrip(".").lower()


def check_domain(url: str) -> None:
    """The user's site lists: never the blocked sites; only the allowed ones when there are any."""
    deny, allow = _domains("MH_FETCH_DENY"), _domains("MH_FETCH_ALLOW")
    if not deny and not allow:
        return
    host = _host_of(url)
    if not host:
        raise WebError(f"refused {url[:120]}: its address is unclear, and your site lists need a clear host.")
    if any(_covers(host, d) for d in deny):
        raise WebError(f"refused {url}: {host} is on your list of sites agents never read (Settings, MH_FETCH_DENY).")
    if allow and not any(_covers(host, d) for d in allow):
        raise WebError(f"refused {url}: agents read only {', '.join(allow)} (Settings, MH_FETCH_ALLOW). Ask the user "
                       "to add the site if it is needed.")


def check_public(url: str) -> None:
    """Refuse URLs that point at this computer or a private network (loopback, RFC 1918, link-local such as the
    169.254.169.254 cloud metadata address, reserved ranges). Agents call fetch() without asking, so a page or a prompt
    must not be able to make them read local services. Behind a system proxy (common on company Macs and PCs) the
    proxy resolves the name, so only literal addresses and local names are checked. MH_ALLOW_PRIVATE_FETCH=1 turns the
    check off. The site lists in Settings (MH_FETCH_ALLOW, MH_FETCH_DENY) apply always."""
    check_domain(url)
    if _private_allowed():
        return
    u = urllib.parse.urlparse(url)
    scheme = u.scheme.lower()
    if scheme not in ("http", "https"):
        raise WebError(f"refused {url}: only http and https links can be read")
    host = (u.hostname or "").rstrip(".").lower()
    if not host:
        raise WebError(f"refused {url}: no host name")
    try:
        _check_ip(url, host, ipaddress.ip_address(host.split("%", 1)[0]))
        return                                   # a literal address: checked without DNS
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")) or "." not in host:
        _refuse(url, host, "a local name")
    proxied = urllib.request.getproxies().get(scheme) and not urllib.request.proxy_bypass(host)
    try:
        port = u.port or (443 if scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, ValueError, OSError) as e:
        if proxied:
            return                               # only the proxy can resolve outside names here
        raise WebError(f"could not reach {host}: {e}")
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            raise WebError(f"refused {url}: unexpected address for {host}")
        _check_ip(url, host, ip)


def _pinned_create(url: str):
    """socket.create_connection for a public-only fetch: the name is resolved once, every address is checked, and the
    connection goes to a checked address. check_public resolves the name too, but urlopen resolved it again, so a DNS
    answer that changed in between (rebinding: a public IP first, then 127.0.0.1 or 169.254.169.254) reached a local
    service (security review, 0.0.16)."""
    def create(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *a, **k):
        host, port = address[0], address[1]
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        for info in infos if not _private_allowed() else ():    # MH_ALLOW_PRIVATE_FETCH=1: local addresses too
            _check_ip(url, host, ipaddress.ip_address(str(info[4][0]).split("%", 1)[0]))
        err = None
        for info in infos:
            try:
                return socket.create_connection((info[4][0], port), timeout, source_address)
            except OSError as e:
                err = e
        raise err or OSError(f"could not connect to {host}")
    return create


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *a, pin_url: str = "", **k):
        super().__init__(*a, **k)
        if pin_url:
            self._create_connection = _pinned_create(pin_url)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *a, pin_url: str = "", **k):
        super().__init__(*a, **k)
        if pin_url:
            self._create_connection = _pinned_create(pin_url)


def _pin_url(req) -> str:
    """The URL to pin a connection for, or "" when a proxy makes the connection (the proxy resolves the name)."""
    return "" if req.has_proxy() or getattr(req, "_tunnel_host", None) else req.full_url


class _PinnedHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        u = _pin_url(req)
        return self.do_open(lambda host, **kw: _PinnedHTTPConnection(host, pin_url=u, **kw), req)


class _PinnedHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        u = _pin_url(req)
        return self.do_open(lambda host, **kw: _PinnedHTTPSConnection(host, pin_url=u, **kw), req,
                            context=self._context)


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    """Check every redirect hop too: a public page must not bounce the request to a local address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(urllib.parse.urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _inflate(body: bytes, wbits: int, limit: int) -> bytes:
    """Decompress at most limit bytes (a small gzip bomb must not fill memory); a cut-off stream gives what it has."""
    d = zlib.decompressobj(wbits)
    return d.decompress(body, limit)


_RESET = re.compile(r"(?i)reset|peer closed|closed connection|remote end closed|incomplete|broken pipe|eof occurred")


def _get(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 20,
         limit: int = 8_000_000, public_only: bool = False) -> tuple[int, dict, bytes, str]:
    """One request; a connection the server dropped under parallel load (reset, peer closed) is tried once more, and a
    certificate that does not verify gets what a browser would try (_tls_retry) before the error is given."""
    try:
        return _get_once(url, data, headers, timeout, limit, public_only)
    except _TLSVerifyFailed as e:
        return _tls_retry(e, url, data, headers, timeout, limit, public_only)
    except WebError as e:
        if data is not None or not _RESET.search(str(e)):
            raise
        time.sleep(0.6)
        return _get_once(url, data, headers, timeout, limit, public_only)


# ---- certificates that do not verify: what a browser does, never less checking --------------------------------------
_MISMATCH, _NO_ISSUER = 62, (2, 20, 21)          # OpenSSL verify codes
_AIA_CACHE: dict[str, str] = {}                  # host:port -> PEM of the intermediates fetched for it ("" none)
_AIA_LOCK = threading.Lock()


def _sibling(url: str) -> str:
    """The same address on www.<host> or, for www.<host>, on <host>; "" for an IP address or a single-label name."""
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    if not host or "." not in host or re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", host):
        return ""
    other = host[4:] if host.startswith("www.") else "www." + host
    if "." not in other:
        return ""
    netloc = other + (f":{p.port}" if p.port else "")
    return urllib.parse.urlunparse(p._replace(netloc=netloc))


def _tls_retry(e: "_TLSVerifyFailed", url, data, headers, timeout, limit, public_only):
    """A certificate that did not verify, tried again the way a browser would, with full verification every time:
      * the name does not match (62): www.orientalweavers.com serves a certificate for another name while
        orientalweavers.com has a valid one (Dec 2026). Chrome offers the www / no-www twin in that case; here the twin
        is read, and its own certificate must verify for its own name;
      * an intermediate is missing from what the server sent (2, 20, 21): browsers download it from the address in
        the certificate (Authority Information Access). The download only helps build the chain: it must still end
        at a root the system trusts, and a self-signed certificate from that address is never added.
    Anything else, or a retry that fails too, gives the original error with what was tried."""
    if e.code == _MISMATCH and data is None:
        twin = _sibling(url)
        if twin:
            try:
                return _get_once(twin, data, headers, timeout, limit, public_only)
            except WebError as e2:
                raise WebError(f"{e} (the certificate is for another name, a fault on the site that browsers refuse "
                               f"too; {urllib.parse.urlparse(twin).hostname} did not answer either: {e2})") from e
        raise WebError(f"{e} (the certificate is for another name: a fault on the site that browsers refuse too)") from e
    if e.code in _NO_ISSUER:
        ctx = _aia_context(e.host, e.port, timeout)
        if ctx is not None:
            try:
                return _get_once(url, data, headers, timeout, limit, public_only, context=ctx)
            except WebError as e2:
                raise WebError(f"{e} (the missing intermediate certificate was downloaded and the chain still did "
                               f"not verify: {e2})") from e
    raise e


def _base_tls_context() -> ssl.SSLContext:
    """A new context with the app's own trust (the system's, plus MESHPOOL_CA_BUNDLE or SSL_CERT_FILE)."""
    ctx = ssl.create_default_context()
    try:
        from meshpool_harness.core import http as _mh
        b = _mh.bundle_path()
        if b:
            ctx.load_verify_locations(cafile=b)
    except (ImportError, OSError, ssl.SSLError) as _e:
        swallowed(_e, "web.tls_base")
    return ctx


def _probe_context() -> ssl.SSLContext:
    """ssl's own client context with no verification, for reading a server's certificate. Its setters are called on the
    C base class: once truststore has replaced ssl.SSLContext (use_system_trust), ssl's own property setters look up
    the module's SSLContext name, get truststore's class, and recurse until RecursionError (EGX name-only real-model
    run: every site missing an intermediate certificate failed that way)."""
    from meshpool_harness.core import http as _mh
    return _mh.plain_set(_mh._PLAIN_SSLCONTEXT(ssl.PROTOCOL_TLS_CLIENT), check_hostname=False,
                         verify_mode=ssl.CERT_NONE)


def _peer_cert_der(host: str, port: int, timeout: float) -> bytes:
    """The server's own certificate, read without trusting it, only to learn where its issuer is published. Nothing
    is sent over this connection and it is closed at once; through the HTTPS proxy when one is set."""
    proxy = urllib.request.getproxies().get("https")
    if proxy and not urllib.request.proxy_bypass(host):
        pu = urllib.parse.urlparse(proxy if "://" in proxy else "http://" + proxy)
        sock = socket.create_connection((pu.hostname, pu.port or 8080), timeout)
        auth = ""
        if pu.username:
            tok = base64.b64encode(f"{urllib.parse.unquote(pu.username)}:{urllib.parse.unquote(pu.password or '')}"
                                   .encode()).decode()
            auth = f"Proxy-Authorization: Basic {tok}\r\n"
        sock.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{auth}\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 16384:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        if not re.match(rb"HTTP/\d(?:\.\d)? 2\d\d", buf):
            sock.close()
            raise OSError("the proxy did not open a tunnel")
    else:
        sock = socket.create_connection((host, port), timeout)
    probe = _probe_context()                           # read-only look at the certificate; nothing is trusted from it
    with probe.wrap_socket(sock, server_hostname=host) as ss:
        return ss.getpeercert(binary_form=True) or b""


def _ca_issuers(der: bytes) -> list[str]:
    """The http(s) addresses in a certificate's Authority Information Access "CA Issuers" field."""
    try:
        from cryptography import x509
        from cryptography.x509.oid import AuthorityInformationAccessOID
        cert = x509.load_der_x509_certificate(der)
        aia = cert.extensions.get_extension_for_class(x509.AuthorityInformationAccess).value
        urls = [d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS]
    except ImportError:
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False, encoding="utf-8") as f:
            f.write(ssl.DER_cert_to_PEM_cert(der))
        try:
            urls = list(ssl._ssl._test_decode_cert(f.name).get("caIssuers") or ())   # noqa: SLF001
        except (ssl.SSLError, OSError, ValueError):
            urls = []
        finally:
            os.unlink(f.name)
    except Exception:  # noqa: BLE001 - no AIA, or a certificate that does not parse
        return []
    return [str(u) for u in urls if str(u).lower().startswith(("http://", "https://"))]


def _certs_in(body: bytes) -> list[bytes]:
    """DER certificates in a downloaded issuer file: DER, PEM or a PKCS#7 bundle (.p7c)."""
    if b"-----BEGIN CERTIFICATE-----" in body:
        return [ssl.PEM_cert_to_DER_cert(m.decode()) for m in
                re.findall(rb"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", body, re.S)]
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding, pkcs7
        try:
            x509.load_der_x509_certificate(body)
            return [body]
        except ValueError:
            return [c.public_bytes(Encoding.DER) for c in pkcs7.load_der_pkcs7_certificates(body)]
    except ImportError:
        return [body] if body[:1] == b"\x30" else []
    except ValueError:
        return []


def _self_signed(der: bytes) -> bool:
    try:
        from cryptography import x509
        c = x509.load_der_x509_certificate(der)
        return c.subject == c.issuer
    except ImportError:
        return True                     # cannot tell: never risk adding a root
    except ValueError:
        return True


def _aia_context(host: str, port: int, timeout: float) -> ssl.SSLContext | None:
    """A context with the app's trust plus the intermediates the server left out, fetched from the addresses its
    certificate names (up to three, following each one's own address). Partial chains stay off, so the chain must still
    reach a root the system trusts; self-signed certificates are never added. None when nothing could be fetched."""
    key = f"{host}:{port}"
    with _AIA_LOCK:
        pem = _AIA_CACHE.get(key)
    if pem is None:
        pems: list[str] = []
        try:
            der = _peer_cert_der(host, port, min(timeout, 15))
            todo, seen = _ca_issuers(der), set()
            while todo and len(pems) < 3:
                u = todo.pop(0)
                if u in seen:
                    continue
                seen.add(u)
                st, _h, body, _f = _get_once(u, timeout=min(timeout, 15), limit=200_000, public_only=True)
                if st != 200:
                    continue
                for c in _certs_in(body):
                    if not _self_signed(c):
                        pems.append(ssl.DER_cert_to_PEM_cert(c))
                        todo += _ca_issuers(c)
        except (OSError, ssl.SSLError, WebError, ValueError) as _e:
            swallowed(_e, "web.aia")
        pem = "".join(pems)
        with _AIA_LOCK:
            _AIA_CACHE[key] = pem
    if not pem:
        return None
    ctx = _base_tls_context()
    try:
        ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)   # an intermediate is never an anchor
        ctx.load_verify_locations(cadata=pem)
    except (ssl.SSLError, ValueError, AttributeError) as _e:
        swallowed(_e, "web.aia_ctx")
        return None
    return ctx


def ascii_url(url: str) -> str:
    """The address as HTTP sends it: a non-ASCII host in IDNA, a non-ASCII path or query percent-encoded. 0.0.36 gate
    (Eastern Company): the company's results page links its reports under Arabic file names, and every fetch of
    them failed with "ordinal not in range(128)"."""
    u = str(url or "")
    if u.isascii():
        return u
    try:
        p = urllib.parse.urlsplit(u)
        host = p.hostname or ""
        if host and not host.isascii():
            host = host.encode("idna").decode("ascii")
        netloc = p.netloc if (p.hostname or "").isascii() else p.netloc.replace(p.hostname or "", host)
        safe = "/%:@!$&'()*+,;=-._~"
        return urllib.parse.urlunsplit((p.scheme, netloc, urllib.parse.quote(p.path, safe=safe),
                                        urllib.parse.quote(p.query, safe=safe + "?"),
                                        urllib.parse.quote(p.fragment, safe=safe + "?")))
    except (UnicodeError, ValueError):
        return u


def _get_once(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 20,
              limit: int = 8_000_000, public_only: bool = False,
              context: ssl.SSLContext | None = None) -> tuple[int, dict, bytes, str]:
    from meshpool_harness import offline as _OFF, web_store
    _OFF.require()                                   # the internet is off: nothing is sent
    url = ascii_url(url)
    try:
        web_store.polite(urllib.parse.urlparse(url).netloc)     # SEC, Wikipedia, arXiv: one shared polite rate
    except OverflowError as e:
        raise WebError(str(e)) from e
    req = urllib.request.Request(url, data=data, headers={**HEAD, **(headers or {})})
    open_ = urllib.request.urlopen
    if public_only:
        check_public(url)
        open_ = urllib.request.build_opener(_PublicRedirects, _PinnedHTTP,
                                            _PinnedHTTPS(context=context) if context else _PinnedHTTPS).open
    elif context is not None:
        open_ = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context)).open
    try:
        with open_(req, timeout=timeout) as r:
            body, hdr, final = r.read(limit), {k.lower(): v for k, v in r.headers.items()}, r.geturl()
            status = r.status
    except urllib.error.HTTPError as e:
        try:
            body = e.read(200_000) if e.fp else b""
        except (OSError, http.client.HTTPException):
            body = b""
        hdr, final, status = {k.lower(): v for k, v in (e.headers or {}).items()}, url, e.code
        if 300 <= status < 400:                                # a redirect loop surfaces as HTTPError 3xx
            raise WebError(f"too many redirects from {urllib.parse.urlparse(url).netloc or url}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as e:
        why = getattr(e, "reason", e)
        text = f"could not reach {urllib.parse.urlparse(url).netloc or url}: {why}"
        if isinstance(why, ssl.SSLCertVerificationError) or isinstance(e, ssl.SSLCertVerificationError):
            v = why if isinstance(why, ssl.SSLCertVerificationError) else e
            pu = urllib.parse.urlparse(url)
            raise _TLSVerifyFailed(text, getattr(v, "verify_code", None), pu.hostname or "",
                                   pu.port or 443) from e
        raise WebError(text)
    if status == 429 and str(hdr.get("retry-after", "")).strip().isdigit():
        web_store.retry_after(urllib.parse.urlparse(url).netloc, float(hdr["retry-after"]))
    enc = hdr.get("content-encoding", "")
    try:
        if "gzip" in enc:
            body = _inflate(body, 16 + zlib.MAX_WBITS, limit)
        elif "deflate" in enc:
            body = _inflate(body, -zlib.MAX_WBITS if body[:1] != b"\x78" else zlib.MAX_WBITS, limit)
    except (OSError, zlib.error, EOFError):
        pass
    return status, hdr, body, final


def _decode(body: bytes, ctype: str) -> str:
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', body[:4000], re.I)
    cs = m.group(1) if m else "utf-8"
    cs = cs.decode() if isinstance(cs, bytes) else cs
    try:
        return body.decode(cs, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


_TAG = re.compile(r"<[^>]+>")


def _untag(s: str, repl: str = " ") -> str:
    """Remove tags in linear time. A bare `<[^>]+>` rescans to the end of the text from every '<' that has no '>'
    after it, which takes minutes on a hostile page; text after the last '>' cannot hold a tag, so leave it out."""
    end = s.rfind(">") + 1
    return _TAG.sub(repl, s[:end]) + s[end:]


def _strip(s: str) -> str:
    s = _untag(s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


# ---------- search -------------------------------------------------------------------------------------------------

# Search engines throttle a network that asks too fast (about 50 quick queries), after which Bing answers unrelated
# pages. Calls to the same engine are spaced: one starts at least this many seconds after the one before it.
_PACE = {"bing.com": 1.5, "search.yahoo.com": 1.5, "search.brave.com": 2.0, "html.duckduckgo.com": 2.0, "ddgs": 1.5}
_PACE_AT: dict[str, float] = {}
_PACE_LOCK = threading.Lock()


def _pace(key: str) -> None:
    gap = _PACE.get(key, 0)
    if not gap:
        return
    with _PACE_LOCK:
        start = max(time.time(), _PACE_AT.get(key, 0))
        _PACE_AT[key] = start + gap
    wait = start - time.time()
    if wait > 4:
        raise WebError(f"{key} is busy: too many searches in a row")
    if wait > 0:
        time.sleep(wait)


def _engine_get(url: str, timeout: float = 20, headers: dict | None = None) -> tuple[int, dict, bytes, str]:
    """A search engine's result page. When the engine refuses the plain request (or the connection fails) and the
    bot-check loader is on (MH_SHARP_FETCH), the page is asked for once more as Safari."""
    from meshpool_harness import sharp_fetch
    _pace(urllib.parse.urlparse(url).netloc.lower().removeprefix("www."))
    on = sharp_fetch.mode() != "off" and sharp_fetch.available()
    try:
        got = _get(url, headers=headers, timeout=timeout)
    except WebError:
        if not on:
            raise
        return sharp_fetch.browser_get(url, timeout)
    if on and got[0] != 200:
        try:
            other = sharp_fetch.browser_get(url, timeout)
            if other[0] == 200:
                return other
        except WebError:
            pass
    return got


def _ddgs(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """The free metasearch library (DuckDuckGo first, then the other engines it rotates through): sturdier against
    bot checks than one scraped page. Optional: without the package installed this backend is skipped."""
    try:
        from ddgs import DDGS
    except ImportError as e:
        raise WebError("ddgs is not installed") from e
    _pace("ddgs")
    # Named backends, not "auto": auto starts with DuckDuckGo (it hung for the whole timeout on a network that cannot
    # reach it) and with Wikipedia, which ddgs asks at wt.wikipedia.org for the world region, a host that does not
    # exist, failing the whole call. Both are asked by meshpool itself (_ddg, _wikipedia).
    kw = {"max_results": n, "region": region or "wt-wt", "backend": "brave,yahoo,mojeek,startpage"}
    if recency in RECENCY:
        kw["timelimit"] = RECENCY[recency][0]
    try:
        rows = DDGS(timeout=8).text(q, **kw) or []
    except Exception as e:  # noqa: BLE001 - the library raises its own types for blocks and empty answers
        raise WebError(f"free metasearch: {str(e)[:120]}") from e
    return [{"title": _strip(r.get("title", "")), "url": r.get("href") or r.get("url", ""),
             "snippet": _strip(r.get("body", ""))} for r in rows if (r.get("href") or r.get("url"))][:n]


def _ddg(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    form = {"q": q, "kl": region or "wt-wt"}
    if recency in RECENCY:
        form["df"] = RECENCY[recency][0]
    try:
        st, hdr, body, _ = _get("https://html.duckduckgo.com/html/", data=urllib.parse.urlencode(form).encode(),
                                headers={"Content-Type": "application/x-www-form-urlencoded",
                                         "Referer": "https://html.duckduckgo.com/"}, timeout=12)
    except WebError:
        st, hdr, body, _ = _engine_get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(form), timeout=12)
    page = _decode(body, hdr.get("content-type", ""))
    if st != 200 or "result__a" not in page:
        from meshpool_harness import sharp_fetch
        if sharp_fetch.mode() != "off" and sharp_fetch.available():   # a check for scripts: ask once more as Safari
            try:
                st, hdr, body, _ = sharp_fetch.browser_get("https://html.duckduckgo.com/html/?"
                                                           + urllib.parse.urlencode(form), 12)
                page = _decode(body, hdr.get("content-type", ""))
            except WebError:
                pass
    if st != 200 or "result__a" not in page:
        raise WebError(f"DuckDuckGo asked for a check (HTTP {st})")
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)',
                         page, re.S):
        href = html.unescape(m.group(1))
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg")
        link = urllib.parse.unquote(qs[0]) if qs else href
        if "duckduckgo.com/y.js" in link:          # ads
            continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', m.group(3), re.S)
        out.append({"title": _strip(m.group(2)), "url": link, "snippet": _strip(sn.group(1)) if sn else ""})
        if len(out) >= n:
            break
    return out


def _bing_url(href: str) -> str:
    if "bing.com/ck/a" in href:
        u = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("u", [""])[0]
        if u.startswith("a1"):
            try:
                return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode("utf-8", "replace")
            except ValueError:
                pass
    return href


def _bing(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    params = {"q": q, "setlang": "en", "count": str(min(n + 5, 30)), "mkt": "en-US", "cc": "US"}
    if recency in RECENCY and RECENCY[recency][1]:
        params["filters"] = RECENCY[recency][1]
    if region:                                     # without a market Bing localises to the caller's country (Egypt: junk)
        params["cc"] = region.split("-")[0]
    url = "https://www.bing.com/search?" + urllib.parse.urlencode(params)
    from meshpool_harness import sharp_fetch
    if sharp_fetch.mode() != "off" and sharp_fetch.available():
        try:                                       # Bing answers scripts with a few navigational links, not results
            st, hdr, body, _ = sharp_fetch.browser_get(url, 12)
            if b"b_algo" not in body:                  # some answers to Safari are a script-built page: ask plainly
                st, hdr, body, _ = _engine_get(url, headers={"Cookie": "SRCHHPGUSR=ADLT=MODERATE"})
        except WebError:
            st, hdr, body, _ = _engine_get(url, headers={"Cookie": "SRCHHPGUSR=ADLT=MODERATE"})
    else:
        st, hdr, body, _ = _engine_get(url, headers={"Cookie": "SRCHHPGUSR=ADLT=MODERATE"})
    page = _decode(body, hdr.get("content-type", ""))
    if st != 200:
        raise WebError(f"Bing answered {st}")
    out = []
    for blk in re.findall(r'<li class="b_algo"(.*?)</li>\s*(?=<li class="b_|</ol>)', page, re.S):
        a = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        sn = re.search(r'<p[^>]*>(.*?)</p>', blk, re.S) or re.search(r'class="b_caption"[^>]*>(.*?)</div>', blk, re.S)
        out.append({"title": _strip(a.group(2)), "url": _bing_url(html.unescape(a.group(1))),
                    "snippet": re.sub(r"^Web\s*", "", _strip(sn.group(1))) if sn else ""})
        if len(out) >= n:
            break
    return out


def _brave_html(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    p = {"q": q, "source": "web"}
    if recency in RECENCY:
        p["tf"] = "p" + RECENCY[recency][0]
    st, hdr, body, _ = _engine_get("https://search.brave.com/search?" + urllib.parse.urlencode(p), timeout=12)
    page = _decode(body, hdr.get("content-type", ""))
    if st != 200:
        raise WebError(f"Brave answered {st}")
    out = []
    for blk in page.split('data-type="web"')[1:]:
        a = re.search(r'<a href="(https?://[^"]+)"[^>]*target="_self"', blk)
        t = re.search(r'search-snippet-title[^"]*"[^>]*title="([^"]*)"', blk)
        sn = re.search(r'class="(?:generic-snippet|snippet-description)[^"]*"[^>]*>(?:<div[^>]*>)?(.*?)</div>', blk, re.S)
        if not a or not t:
            continue
        snip = _strip(sn.group(1)) if sn else ""
        out.append({"title": html.unescape(t.group(1)), "url": html.unescape(a.group(1)),
                    "snippet": re.sub(r"^\w{3} \d{1,2}, \d{4} -\s*", "", snip)})
        if len(out) >= n:
            break
    if not out:
        raise WebError("Brave returned no readable results")
    return out


def _mojeek(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Mojeek: an independent index with plain HTML and no bot wall, reachable where the big engines are not."""
    st, hdr, body, _ = _engine_get("https://www.mojeek.com/search?" + urllib.parse.urlencode({"q": q}), timeout=12)
    page = _decode(body, hdr.get("content-type", ""))
    if st != 200:
        raise WebError(f"Mojeek answered {st}")
    out = []
    for blk in page.split('<li')[1:]:
        a = re.search(r'<a[^>]+class="[^"]*\btitle\b[^"]*"[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', blk, re.S) \
            or re.search(r'<a[^>]+href="(https?://[^"]+)"[^>]+class="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        sn = re.search(r'<p class="s"[^>]*>(.*?)</p>', blk, re.S)
        out.append({"title": _strip(a.group(2)), "url": html.unescape(a.group(1)), "snippet": _strip(sn.group(1)) if sn else ""})
        if len(out) >= n:
            break
    if not out:
        raise WebError("Mojeek returned no readable results")
    return out


def _yahoo_url(href: str) -> str:
    """Yahoo wraps each link in r.search.yahoo.com/.../RU=<the address>/RK=..."""
    m = re.search(r"/RU=([^/]+)/R[KS]=", href)
    return urllib.parse.unquote(m.group(1)) if m else href


def _yahoo(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Yahoo's result pages (Bing's index), read as Safari: it answers a script with HTTP 500."""
    p = {"p": q, "n": str(min(n + 5, 30))}
    if recency in RECENCY:
        p["btf"] = RECENCY[recency][0]
    url = "https://search.yahoo.com/search?" + urllib.parse.urlencode(p)
    from meshpool_harness import sharp_fetch
    if sharp_fetch.mode() != "off" and sharp_fetch.available():
        try:
            st, hdr, body, _ = sharp_fetch.browser_get(url, 12)
        except WebError:
            st, hdr, body, _ = _get(url, timeout=12)
    else:
        st, hdr, body, _ = _get(url, timeout=12)
    page = _decode(body, hdr.get("content-type", ""))
    if st != 200:
        raise WebError(f"Yahoo answered {st}")
    out = []
    for blk in page.split("algo-sr")[1:]:
        a = re.search(r'<a[^>]+href="(https?://[^"]+)"', blk)
        t = re.search(r"<h3[^>]*>(.*?)</h3>", blk, re.S)
        if not a or not t:
            continue
        link = _yahoo_url(html.unescape(a.group(1)))
        if "yahoo.com" in urllib.parse.urlparse(link).netloc and "/RU=" not in a.group(1):
            continue                                          # Yahoo's own modules, ads
        sn = re.search(r'class="compText[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        snip = re.sub(r"^\w{3} \d{1,2}, \d{4} · \s*", "", _strip(sn.group(1))) if sn else ""
        out.append({"title": _strip(t.group(1)), "url": link, "snippet": snip})
        if len(out) >= n:
            break
    if not out:
        raise WebError("Yahoo returned no readable results")
    return out


# Wikimedia asks automated clients to name themselves; a browser user agent from a script gets HTTP 429.
WIKI_UA = "meshpool/1.0 (https://meshpool.ai; desktop research tool)"


def _no_site(q: str) -> str:
    """The query without a site: filter, for the engines that would search for its words."""
    return re.sub(r"\bsite:\S+", " ", q).strip()


def _wikipedia(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Wikipedia's own search API: always free and rarely blocked, the last resort when every engine fails."""
    lang = (region.split("-")[-1] if region and "-" in region else "en") or "en"
    lang = lang if re.fullmatch(r"[a-z]{2,3}", lang) and lang not in ("wt", "us", "uk", "gb") else "en"
    q = _no_site(q)
    if len(q.split()) > 6:                            # its full-text search ANDs words: a whole question finds noise
        q = " ".join(_terms(q)[:6]) or q
    p = {"action": "query", "list": "search", "format": "json", "srlimit": str(min(n, 20)), "srsearch": q}
    st, hdr, body, _ = _get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(p),
                            headers={"User-Agent": WIKI_UA, "Accept": "application/json"}, timeout=12)
    if st != 200:
        raise WebError(f"Wikipedia answered {st}")
    rows = (json.loads(body or b"{}").get("query") or {}).get("search") or []
    return [{"title": r.get("title", ""), "url": f"https://{lang}.wikipedia.org/wiki/"
             + urllib.parse.quote(r.get("title", "").replace(" ", "_")), "snippet": _strip(r.get("snippet", "")),
             "date": (r.get("timestamp") or "")[:10]} for r in rows if r.get("title")][:n]


# Hosted search that needs no account: three services that publish a keyless tier for programs on a user's own
# machine (You.com about 100 searches a day per IP, Tavily and Context.dev with their own per-IP allowances). They answer
# with ranked pages instead of a scraped result page, so a customer's network is not throttled by search engines.
# MH_HOSTED_SEARCH=0 stops sending queries to them (the scraped engines still work).
HOSTED_UA = "meshpool/1.0 (https://meshpool.ai; desktop research tool)"


def _hosted_on() -> bool:
    # MH_HOSTED_SEARCH: "0" keeps queries away from the keyless hosted search services (You.com, Tavily, Context.dev).
    return os.environ.get("MH_HOSTED_SEARCH", "1").strip().lower() not in ("0", "off", "false", "no")


def _hosted_json(url: str, name: str, data: dict | None = None, headers: dict | None = None) -> dict:
    if not _hosted_on():
        raise WebError(f"{name} is switched off (MH_HOSTED_SEARCH)")
    h = {"User-Agent": HOSTED_UA, "Accept": "application/json", "Accept-Encoding": "identity"}
    h.update(headers or {})
    if data is not None:
        h["Content-Type"] = "application/json"
    st, hdr, body, _ = _get(url, data=json.dumps(data).encode() if data is not None else None, headers=h, timeout=12)
    if st == 429 or (st == 402):
        raise WebError(f"{name} answered 429: its free allowance for this network is used up for now")
    if st != 200:
        raise WebError(f"{name} answered {st}")
    try:
        return json.loads(body or b"{}")
    except ValueError as e:
        raise WebError(f"{name} did not answer with JSON") from e


def _you(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """You.com's keyless search endpoint (the one LiteLLM and RAGFlow use): web and news rows with passages."""
    q = _no_site(q)
    j = _hosted_json("https://api.you.com/v1/agents/search?" + urllib.parse.urlencode({"query": q, "count": min(n, 20)}),
                     "You.com")
    res = j.get("results") or {}
    out = []
    for r in (res.get("web") or []) + (res.get("news") or []):
        if r.get("url") and r.get("title"):
            out.append({"title": r["title"], "url": r["url"], "snippet": _strip(" ".join(r.get("snippets") or [])[:400]
                                                                              or r.get("description", "")),
                        "date": (r.get("page_age") or "")[:10]})
    return out[:n]


def _tavily_keyless(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Tavily's keyless mode (header X-Tavily-Access-Mode: keyless): ranked, cleaned passages."""
    d = {"query": _no_site(q), "max_results": min(n, 10)}
    if recency in RECENCY:
        d["time_range"] = recency
    j = _hosted_json("https://api.tavily.com/search", "Tavily", d, {"X-Tavily-Access-Mode": "keyless"})
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": (r.get("content") or "")[:400],
             "date": r.get("published_date", "")} for r in j.get("results", []) if r.get("url")][:n]


def _context(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Context.dev's keyless web search: title, URL and description per result."""
    j = _hosted_json("https://api.context.dev/v1/web/search", "Context.dev",
                     {"query": _no_site(q), "numResults": min(n, 10)})
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": _strip(r.get("description", ""))[:400],
             "date": ""} for r in j.get("results", []) if r.get("url")][:n]


def _mcp_call(url: str, name: str, tool: str, args: dict) -> dict:
    """One JSON-RPC tools/call to a hosted keyless MCP search server; the reply is JSON or server-sent events."""
    if not _hosted_on():
        raise WebError(f"{name} is switched off (MH_HOSTED_SEARCH)")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
    h = {"User-Agent": HOSTED_UA, "Accept": "application/json, text/event-stream", "Content-Type": "application/json",
         "Accept-Encoding": "identity"}
    st, hdr, raw, _ = _get(url, data=json.dumps(body).encode(), headers=h, timeout=20)
    if st in (429, 402):
        raise WebError(f"{name} answered 429: its free allowance for this network is used up for now")
    if st != 200:
        raise WebError(f"{name} answered {st}")
    txt = (raw or b"").decode("utf-8", "replace").strip()
    if "data:" in txt and not txt.startswith("{"):
        datas = [ln[5:].strip() for ln in txt.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]
        txt = datas[-1] if datas else "{}"
    try:
        j = json.loads(txt or "{}")
    except ValueError as e:
        raise WebError(f"{name} did not answer with JSON") from e
    if j.get("error"):
        raise WebError(f"{name} answered an error: {str(j['error'])[:120]}")
    return j


def _mcp_text(j: dict) -> str:
    return "\n".join(c.get("text", "") for c in ((j.get("result") or {}).get("content") or []) if isinstance(c, dict))


def _parallel(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Parallel's hosted search MCP, no key: ranked pages with excerpts (tried first: it was not throttled in 60 queries)."""
    q = _no_site(q)
    j = _mcp_call("https://search.parallel.ai/mcp", "Parallel", "web_search", {"objective": q, "search_queries": [q]})
    text = _mcp_text(j)
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    rows = data.get("results") if isinstance(data, dict) else None
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": _strip(" ".join(r.get("excerpts") or [])[:400]),
             "date": (r.get("publish_date") or "")[:10]} for r in rows or [] if r.get("url")][:n]


def _exa(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Exa's hosted search MCP, no key: plain-text blocks 'Title / URL / Highlights'."""
    q = _no_site(q)
    j = _mcp_call("https://mcp.exa.ai/mcp", "Exa", "web_search_exa", {"query": q, "numResults": min(n, 10)})
    out = []
    for blk in re.split(r"\n\s*\n(?=Title:)", _mcp_text(j)):
        t = re.search(r"Title:\s*(.+)", blk)
        u = re.search(r"URL:\s*(\S+)", blk)
        if u:
            hl = re.search(r"(?:Highlights?|Text):\s*(.+)", blk, re.S)
            d = re.search(r"(?:Published(?: Date)?|Date):\s*([\d-]{4,10})", blk)
            out.append({"title": t.group(1).strip() if t else u.group(1), "url": u.group(1),
                        "snippet": _strip((hl.group(1) if hl else "")[:400]), "date": d.group(1) if d else ""})
    return out[:n]


def _mwmbl(q: str, n: int, recency: str = "", region: str = "") -> list[dict]:
    """Mwmbl's open index: weak on finance, useful as filler when everything else limits us."""
    q = _no_site(q)
    st, hdr, body, _ = _get("https://api.mwmbl.org/api/v1/search/?" + urllib.parse.urlencode({"s": q}), headers={"Accept": "application/json"}, timeout=12)
    if st != 200:
        raise WebError(f"Mwmbl answered {st}")
    j = json.loads(body or b"[]")
    rows = j if isinstance(j, list) else j.get("results", [])
    return [{"title": _strip("".join(x.get("text", "") for x in (r.get("title") or []) if isinstance(x, dict))) if isinstance(r.get("title"), list) else str(r.get("title", "")),
             "url": r.get("url", ""), "snippet": "", "date": ""} for r in rows if isinstance(r, dict) and r.get("url")][:n]


def _relevant(rows: list[dict], q: str) -> list[dict]:
    """Drop a result set that does not match the query (some engines serve unrelated results to automated clients)."""
    q = re.sub(r"\b(?:site|filetype):\S+", " ", q.lower())
    phrases = [p for p in re.findall(r'"([^"]+)"', q) if p.strip()]
    terms = [w for w in re.findall(r"[^\W_]{3,}", q) if w not in ("the", "and", "for", "with", "from", "into")]
    if not rows or not terms:
        return rows

    def hit(r):
        blob = re.sub(r"[^\w%$.]+", " ", (r["title"] + " " + r["snippet"] + " " + r["url"]).lower())
        if phrases and not all(re.sub(r"[^\w%$.]+", " ", p).strip() in blob for p in phrases):
            return False                                      # a quoted name must appear as written
        need = 1 if len(terms) <= 2 else max(2, (len(terms) + 2) // 3)
        host = urllib.parse.urlparse(r["url"]).netloc.lower()
        if any(len(t) >= 5 and not t.isdigit() and t in host for t in terms):
            return True                                       # a site named in the query (autodesk.com) is on topic
        return sum(t in blob for t in set(terms)) >= need     # one shared word is not a match ("Cleopatra")
    ok = [r for r in rows if hit(r)]
    return ok if len(ok) >= max(1, len(rows) // 3) else []


def _api_backends() -> list:
    """Search APIs the user configured. Each returns the same rows as the keyless backends."""
    out = []
    if os.environ.get("BRAVE_SEARCH_API_KEY"):
        def brave(q, n, recency="", region=""):
            p = {"q": q, "count": str(min(n, 20))}
            if recency in RECENCY:
                p["freshness"] = "p" + RECENCY[recency][0]
            st, hdr, body, _ = _get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(p),
                                    headers={"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"],
                                             "Accept": "application/json"})
            j = json.loads(body or b"{}")
            return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": _strip(r.get("description", "")),
                     "date": r.get("age", "")} for r in (j.get("web") or {}).get("results", [])][:n]
        out.append(("Brave", brave))
    if os.environ.get("TAVILY_API_KEY"):
        def tavily(q, n, recency="", region=""):
            d = {"query": q, "max_results": min(n, 20), "search_depth": "advanced"}
            if recency in RECENCY:
                d["time_range"] = recency
            st, hdr, body, _ = _get("https://api.tavily.com/search", data=json.dumps(d).encode(),
                                    headers={"Content-Type": "application/json", "Accept": "application/json",
                                             "Authorization": "Bearer " + os.environ["TAVILY_API_KEY"]})
            j = json.loads(body or b"{}")
            return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")[:400],
                     "date": r.get("published_date", "")} for r in j.get("results", [])][:n]
        out.append(("Tavily", tavily))
    if os.environ.get("SERPER_API_KEY"):
        def serper(q, n, recency="", region=""):
            d = {"q": q, "num": min(n, 20)}
            if recency in RECENCY:
                d["tbs"] = "qdr:" + RECENCY[recency][0]
            st, hdr, body, _ = _get("https://google.serper.dev/search", data=json.dumps(d).encode(),
                                    headers={"Content-Type": "application/json", "Accept": "application/json",
                                             "X-API-KEY": os.environ["SERPER_API_KEY"]})
            j = json.loads(body or b"{}")
            return [{"title": r.get("title", ""), "url": r.get("link", ""), "snippet": r.get("snippet", ""),
                     "date": r.get("date", "")} for r in j.get("organic", [])][:n]
        out.append(("Google (Serper)", serper))
    if os.environ.get("SEARXNG_URL"):
        def searx(q, n, recency="", region=""):
            p = {"q": q, "format": "json"}
            if recency in RECENCY:
                p["time_range"] = recency
            st, hdr, body, _ = _get(os.environ["SEARXNG_URL"].rstrip("/") + "/search?" + urllib.parse.urlencode(p),
                                    headers={"Accept": "application/json"})
            j = json.loads(body or b"{}")
            return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", ""),
                     "date": r.get("publishedDate") or ""} for r in j.get("results", [])][:n]
        out.append(("SearXNG", searx))
    return out


_SEARCH_CACHE: dict[tuple, tuple[float, list]] = {}
_COOL: dict[str, float] = {}       # engine -> time it may be tried again after it limited us


_HARD = re.compile(r"429|403|check|captcha|No results found", re.I)   # a refusal; ddgs reports one as "No results found"


def _rest(name: str, seconds: float, why: str = "") -> None:
    """Leave one engine alone for a while; the rest survives a restart (web_store)."""
    from meshpool_harness import web_store
    _COOL[name] = time.time() + seconds
    web_store.rest(name, seconds, why)


def _try(name: str, fn, *a):
    """One engine call behind its circuit breaker: a refusal rests the engine at once, other failures and empty
    answers after three in a row, each trip in a row for longer (5 min, 30 min, 6 h), kept across restarts."""
    from meshpool_harness import web_store
    until = max(_COOL.get(name, 0), web_store.resting_until(name))
    if time.time() < until:
        if any(r["engine"] == name and r["why"] == "unreachable" for r in web_store.resting()):
            raise WebError(f"{name} is resting: could not reach it a few minutes ago")   # the connection, not a limit
        raise WebError(f"{name} is resting after a rate limit")
    try:
        rows = fn(*a)
    except WebError as e:
        hard = bool(_HARD.search(str(e)))
        if hard or not (_NET_FAIL.search(str(e)) or "offline" in str(e)):   # being offline is not the engine's fault
            t = web_store.trip(name, hard, 3600 if hard and name in HOSTED else 0)   # a daily allowance is not back in minutes
            if t:
                _COOL[name] = t
        raise
    if rows:
        web_store.ok(name)
    else:
        t = web_store.trip(name, False)
        if t:
            _COOL[name] = t
    return rows


def _norm(u: str) -> str:
    p = urllib.parse.urlparse(u)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/")).lower()


ENGINES = {"Parallel": "_parallel", "Exa": "_exa", "Mwmbl": "_mwmbl", "You.com": "_you", "Tavily": "_tavily_keyless", "Context.dev": "_context",
           "metasearch": "_ddgs", "Bing": "_bing", "Yahoo": "_yahoo", "Brave": "_brave_html", "DuckDuckGo": "_ddg",
           "Mojeek": "_mojeek", "Wikipedia": "_wikipedia"}            # names, looked up per call (tests replace the functions)
HOSTED = ("Parallel", "Exa", "You.com", "Tavily", "Context.dev")
KEYLESS_TIERS = (("Parallel",), ("Exa",), ("You.com", "Tavily", "Context.dev"), ("metasearch", "Bing", "Yahoo"),
                 ("Brave", "DuckDuckGo", "Mojeek"), ("Mwmbl",), ("Wikipedia",))   # one hosted MCP at a time: the next only when short


def _engine_on(name: str) -> bool:
    """Parallel (0 answers in 59 calls on a customer's machine, Dec 2026) and Mojeek (403 from most networks) are off unless asked
    for (MH_PARALLEL=1, MH_MOJEEK=1): they only added waiting and failure noise. Everything else is on."""
    flag = {"Parallel": "MH_PARALLEL", "Mojeek": "MH_MOJEEK"}.get(name)
    return flag is None or os.environ.get(flag, "0") == "1"


def _wiki_on() -> bool:
    return os.environ.get("MH_WIKIPEDIA", "0") == "1"


def soonest_free() -> float:
    """When the first search engine that is resting may be asked again (now or earlier: one is free). A caller that
    waits for "every engine resting" waits only when that is close: a rest lasts five minutes or more."""
    from meshpool_harness import web_store
    if _api_backends():
        return time.time()                       # a configured search API is never rested here
    names = [x for tier in KEYLESS_TIERS for x in tier if _engine_on(x) and x != "Wikipedia"]
    try:
        return min((max(_COOL.get(x, 0), web_store.resting_until(x)) for x in names), default=time.time())
    except Exception:  # noqa: BLE001 - unknown: treated as free
        return time.time()


def search(query: str, n: int = 8, recency: str = "", region: str = "", site: str = "") -> list[dict]:
    """Merged results from the configured API (if any) and the keyless engines, best first, without duplicates."""
    query = (query or "").strip()
    if not query:
        raise WebError("query is empty")
    if site:
        query += f" site:{site.strip()}"
    n = max(1, min(int(n or 8), 20))
    # Answers are kept for ten minutes (MH_SEARCH_CACHE_S, 0 turns it off): the same question asked again, by the
    # agent or by a retry, costs no query. Keyed on the engine functions too, so a replaced engine never reads
    # another's answer.
    from meshpool_harness import web_store
    ttl = min(float(os.environ.get("MH_SEARCH_CACHE_S", "600") or 0), 600)
    ckey = (query, n, recency, region, tuple(globals()[v] for v in ENGINES.values()), bool(_api_backends()))
    if ttl and ckey in _SEARCH_CACHE and time.time() - _SEARCH_CACHE[ckey][0] < ttl:
        return [dict(r) for r in _SEARCH_CACHE[ckey][1]]
    # The disk keeps answers for a day (MH_SEARCH_CACHE_S), so a restart does not repeat every query.
    skey = web_store.search_key(query, n, recency, region)
    kept = web_store.get("search", skey)
    if kept:
        return kept
    apis = _api_backends()
    lists, errors = [], []
    if apis:
        for name, fn in apis:
            try:
                rows = fn(query, n, recency, region)
                if rows:
                    lists.append(rows)
                    break
            except (WebError, ValueError) as e:
                errors.append(f"{name}: {e}")
    # The keyless engines, in tiers that run in parallel, so that no single engine is a point of failure (DuckDuckGo
    # was unreachable on a customer's network, December 2026). A tier is asked only when the ones before it brought
    # fewer than n results. Wikipedia's API is the last resort.
    for tier in KEYLESS_TIERS:
        tier = tuple(x for x in tier if _engine_on(x))
        if not tier:
            continue
        if tier == ("Wikipedia",) and not _wiki_on():
            continue                                  # an encyclopedia anyone can edit is not a source (MH_WIKIPEDIA=1 allows it)
        if lists and (sum(len(x) for x in lists) >= n or tier == ("Wikipedia",)):
            break                                     # Wikipedia only when no engine brought anything
        fns = [(name, globals()[ENGINES[name]]) for name in tier]
        ex = ThreadPoolExecutor(len(fns))
        futs = {ex.submit(_try, name, fn, query, n, recency, region): name for name, fn in fns}
        got = {}
        try:
            try:
                # MH_SEARCH_S: seconds one tier of search engines may take before the slow ones are left behind (default 6).
                for f in as_completed(futs, timeout=float(os.environ.get("MH_SEARCH_S", "6"))):
                    try:
                        rows = f.result()
                        # Hosted search ranks by meaning, so its rows need not repeat the query's words.
                        got[futs[f]] = rows if futs[f] == "Wikipedia" or futs[f] in HOSTED else _relevant(rows, query)
                        if not got[futs[f]]:
                            errors.append(f"{futs[f]}: unrelated results")
                            if futs[f] != "Wikipedia":                 # junk answers mean the engine is limiting us:
                                _rest(futs[f], 600, "unrelated")       # leave it alone for ten minutes
                    except (WebError, ValueError) as e:
                        errors.append(f"{futs[f]}: {e}")
            except (TimeoutError, _FutTimeout):     # an engine that hangs (unreachable host) is not waited for,
                for name in futs.values():           # and is skipped for five minutes
                    if name not in got and not any(e.startswith(name + ":") for e in errors):
                        errors.append(f"{name}: could not reach it, timed out")
                        _rest(name, 300, "unreachable")
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        lists += [got[name] for name in tier if got.get(name)]
    seen, out = set(), []
    for i in range(max((len(x) for x in lists), default=0)):        # interleave: rank 1 of each, then rank 2, ...
        for rows in lists:
            if i < len(rows):
                r = rows[i]
                k = _norm(r["url"])
                if r["url"].startswith("http") and k not in seen:
                    seen.add(k)
                    out.append(r)
    if not out and errors:
        raise WebError("search failed: " + "; ".join(errors) + ". " + _search_failed_hint(errors))
    if ttl and out:
        if len(_SEARCH_CACHE) > 200:
            _SEARCH_CACHE.clear()
        _SEARCH_CACHE[ckey] = (time.time(), [dict(r) for r in out[:n]])
    if out:
        web_store.put("search", skey, out[:n])
    return out[:n]


_NET_FAIL = re.compile(r"certificate|CERTIFICATE_VERIFY|SSL|TLS|could not reach|Name or service not known|"
                       r"nodename nor servname|getaddrinfo|Temporary failure in name resolution|No address associated|"
                       r"Network is unreachable|Connection refused|Connection reset|timed out|error sending request|"
                       r"No route to host", re.I)
_LIMITED = re.compile(r"\b(?:429|403)\b|rate limit|resting after|too many requests|captcha|check", re.I)


def _search_failed_hint(errors: list) -> str:
    """What to tell the agent (and so the user) when every engine failed. When none of them could even connect (a
    certificate that is not trusted, no network, a name that does not resolve) the cause is this computer's connection,
    and a search key would not help: first-hour run, 0.0.18, a network that intercepts HTTPS was told to add a key."""
    errs = [str(e) for e in errors]
    certs = [e for e in errs if re.search(r"certificate|CERTIFICATE_VERIFY|SSL|TLS", e)]
    if errs and all(_NET_FAIL.search(e) and not _LIMITED.search(e.split(":", 1)[-1]) for e in errs):
        if certs:
            return ("This computer could not open secure connections to the search engines: their certificates were "
                    "not trusted. A firewall, proxy or security program on this network is probably intercepting web "
                    "traffic. A search key would not help; the web works again once this network's certificate is "
                    "trusted by this computer, or on another network.")
        return ("This computer could not reach the search engines: it looks offline, or a firewall is blocking web "
                "access. A search key would not help; try again once the connection works.")
    return ("The free search engines are limiting this computer. Add a search key in Settings, Web search, or try "
            "again in a minute.")


# ---- telling the person ----
_NO_ANSWER = re.compile(r"search failed: (?:" + "|".join(map(re.escape, [*ENGINES, "Google (Serper)", "SearXNG"])) + "): ")
_TELLING = threading.Lock()


def rest_news(chat, until: float) -> bool:
    """True once per rest for a chat (its agent, or its session): it was not told yet, or the time it was told is over."""
    with _TELLING:
        if time.time() < (getattr(chat, "_rest_told", 0) or 0):
            return False
        chat._rest_told = until
        return True


def rest_event(chat, out) -> dict | None:
    """The chat's "search_rest" event after a step whose text is out, or None. It is for a search that no engine
    answered while engines rest: which ones, and when the first is back. An answer from another engine, a connection
    that is down and a rest the chat knows about give None. key: a search key is set, and it brought nothing either."""
    if "search failed: " not in (out := str(out or "")) or not _NO_ANSWER.search(out):
        return None
    from meshpool_harness import web_store
    order = [x for tier in KEYLESS_TIERS for x in tier if _engine_on(x) and (_hosted_on() or x not in HOSTED)
             and (x != "Wikipedia" or _wiki_on())]                         # what a search asks here, in its order
    rows = [r for r in web_store.resting() if r["engine"] in order and r["why"] != "unreachable"]
    if not rows or not rest_news(chat, rows[0]["until"]):
        return None
    names = dict.fromkeys(r["name"] for r in sorted(rows, key=lambda r: order.index(r["engine"])))
    return {"type": "search_rest", "names": list(names), "until": rows[0]["until"], "key": bool(_api_backends())}


def rest_line(ev: dict) -> str:
    """The same event as one line for the terminal, with the time on this computer's clock."""
    until, names = float(ev["until"]), list(ev["names"])
    at = time.localtime(until)
    when = time.strftime("%H:%M" if at[:3] == time.localtime()[:3] else "%A %H:%M", at)
    who = ", ".join(names) if len(names) < 5 else f"{', '.join(names[:3])} and {len(names) - 3} more"
    return (f"Web search is resting until {when}: no answers from {who} for now. "
            + ("The search key in Settings brought none either." if ev.get("key") else
               "A search key in Settings (meshpool ui) avoids the wait."))


def format_results(rows: list[dict]) -> str:
    if not rows:
        return "No results. Try fewer or different words."
    return "\n".join(f"{i}. {r['title']}\n   {r['url']}" + (f"\n   {r['date']}" if r.get("date") else "")
                     + (f"\n   {r['snippet']}" if r.get("snippet") else "") for i, r in enumerate(rows, 1))


# ---------- reading pages -------------------------------------------------------------------------------------------

_META_TAG = re.compile(r"<meta\b[^>]{0,2000}>", re.I)
_ATTR = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
META_SCAN = 500_000                                  # meta tags live in <head>: never scan a huge page for them


def _metas(page: str) -> dict:
    """{name: content} for the page's <meta> tags (property, name or itemprop; first one wins). Each tag is matched
    once with a bounded pattern, so a hostile page cannot make this slow."""
    out: dict[str, str] = {}
    for m in _META_TAG.finditer(page, 0, min(len(page), META_SCAN)):
        attrs = {}
        for a in _ATTR.finditer(m.group(0), 5):
            attrs.setdefault(a.group(1).lower(), next((g for g in a.groups()[1:] if g is not None), ""))
        content = attrs.get("content")
        if not content:
            continue
        for k in ("property", "name", "itemprop"):
            if attrs.get(k):
                out.setdefault(attrs[k].strip().lower(), html.unescape(content).strip())
    return out


def _meta(page: str | dict, *names: str) -> str:
    tags = page if isinstance(page, dict) else _metas(page)
    for nm in names:
        if tags.get(nm.lower()):
            return tags[nm.lower()]
    return ""


JUNK = re.compile(r"(?:^|[\s_-])(nav|navbar|navbox|menu|sidebar|side-bar|footer|header|masthead|breadcrumbs?|cookie|consent|"
                  r"share|sharing|social|related|recommend|promo|advert|ads?|banner|popup|modal|newsletter|subscribe|"
                  r"comments?|toc|langlinks|interlanguage|catlinks|mw-jump|vector-menu|vector-header|skip|sr-only|"
                  r"visually-hidden|print-only|ambox|hatnote|mbox-small|metadata|noprint|mw-editsection|navigation|login|signup)(?:$|[\s_-])", re.I)
BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "table", "blockquote", "pre", "figure", "dl", "tr",
         "header", "footer", "aside", "h1", "h2", "h3", "h4", "h5", "h6", "li", "dd", "dt", "br", "hr"}


def _lxml_text(page: str, base: str, links: bool) -> tuple[str, list] | None:
    try:
        import lxml.html
    except ImportError:
        return None
    try:
        doc = lxml.html.document_fromstring(page.encode("utf-8", "replace"), parser=lxml.html.HTMLParser(encoding="utf-8"))
    except Exception:                                          # noqa: BLE001 - fall back to the regex reader
        return None
    for el in doc.xpath("//script|//style|//noscript|//svg|//template|//iframe|//canvas|//form|//button|//select|"
                        "//nav|//footer|//aside|//input|//textarea|"
                        "//*[@role='navigation']|//*[@role='banner']|//*[@role='contentinfo']"):
        if el.getparent() is not None:
            el.drop_tree()
    for el in doc.xpath("//*[@class or @id]"):
        if el.tag in ("html", "body", "main", "article"):
            continue
        tag = (el.get("class") or "") + " " + (el.get("id") or "")
        if JUNK.search(tag) and el.getparent() is not None and len(el.text_content()) < 4000:
            el.drop_tree()
    root = None
    for xp in ("//article", "//main", "//*[@role='main']", "//*[@id='mw-content-text']", "//*[@id='content']",
               "//*[@itemprop='articleBody']"):
        hits = [h for h in doc.xpath(xp) if len(h.text_content().strip()) > 400]
        if hits:
            root = max(hits, key=lambda h: len(h.text_content()))
            break
    if root is None:                                          # densest block of paragraph text
        best, score = None, 0
        for el in doc.xpath("//div|//section|//td"):
            ps = el.xpath("./p|./div/p")
            sc = sum(len(p.text_content()) for p in ps)
            if sc > score:
                best, score = el, sc
        root = best if best is not None and score > 600 else (doc.find("body") if doc.find("body") is not None else doc)
    found = []
    if links:
        for a in root.xpath(".//a[@href]"):
            t = re.sub(r"\s+", " ", a.text_content()).strip()
            h = a.get("href")
            if t and len(t) > 2 and not h.startswith(("#", "javascript:")):
                found.append((t[:80], urllib.parse.urljoin(base, h)))
    out = []

    def walk(el, pre=False):
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            t = re.sub(r"\s+", " ", el.text_content()).strip()
            if t:
                out.append("\n\n" + "#" * int(tag[1]) + " " + t + "\n\n")
            if el.tail:
                out.append(el.tail)
            return
        if tag == "li":
            out.append("\n- ")
        elif tag in ("td", "th"):
            out.append(" | ")
        elif tag == "img" and el.get("alt"):
            out.append(f" [image: {el.get('alt')}] ")
        elif tag in BLOCK:
            out.append("\n")
        if el.text and tag:
            out.append(el.text)
        for ch in el:
            walk(ch, pre or tag == "pre")
        if tag in BLOCK:
            out.append("\n")
        if el.tail:
            out.append(el.tail)
    walk(root)
    t = "".join(out)
    t = re.sub(r"[ \t\r\f\v\u00a0]+", " ", t)
    t = "\n".join(x.strip() for x in t.split("\n"))
    t = re.sub(r"(?m)^(- )?\|?\s*$", "", t)
    t = re.sub(r"\n\s*\n+", "\n\n", t).strip()
    # long runs of tiny list items are link farms (language lists, tag clouds)
    t = re.sub(r"(?:(?:^|\n\n)- [^\n]{1,28}){12,}", "\n", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip(), found


def _trafilatura_text(page: str, base: str = "") -> str:
    """Main text of a page as Markdown (tables kept) by trafilatura, '' when it is not installed, finds too little,
    or fails: the lxml routine below then reads the page. MH_TRAFILATURA=0 turns it off."""
    if os.environ.get("MH_TRAFILATURA", "1") == "0" or len(page) > 3_000_000:
        return ""
    try:
        import trafilatura
        return (trafilatura.extract(page, url=base or None, output_format="markdown", include_tables=True,
                                    include_comments=False, favor_recall=True) or "").strip()
    except Exception as e:  # noqa: BLE001 - an extractor failure must never fail the fetch
        swallowed(e, "web.trafilatura")
        return ""


def html_to_text(page: str, base: str = "", links: bool = False) -> dict:
    """Readable text of an HTML page: the main content as light Markdown, plus title, date and description."""
    tags = _metas(page)
    title = _meta(tags, "og:title") or _strip((re.search(r"(?is)<title[^>]*>(.*?)</title>", page) or [None, ""])[1])
    date = _meta(tags, "article:published_time", "datePublished", "pubdate", "date", "og:updated_time", "dc.date")
    if not date:
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', page)
        date = m.group(1) if m else ""
    desc = _meta(tags, "og:description", "description")
    lx = _lxml_text(page, base, links)
    tf = _trafilatura_text(page, base)
    if tf and len(tf) >= 200:                        # the main text as the extractor finds it; links come from lxml
        return {"title": title, "date": date, "description": desc, "text": tf, "links": lx[1] if lx else []}
    if lx and len(lx[0]) > 200:
        return {"title": title, "date": date, "description": desc, "text": lx[0], "links": lx[1]}
    s = re.sub(r"(?is)<(script|style|noscript|svg|template|iframe|canvas|form|button|select)\b.*?</\1>", " ", page)
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    body = None
    for pat in (r"(?is)<article\b[^>]*>(.*)</article>", r"(?is)<main\b[^>]*>(.*?)</main>",
                r'(?is)<div[^>]+(?:role=["\']main["\']|id=["\'](?:content|main|article)["\'])[^>]*>(.*)'):
        m = re.search(pat, s)
        if m and len(_strip(m.group(1))) > 400:
            body = m.group(1)
            break
    if body is None:
        m = re.search(r"(?is)<body\b[^>]*>(.*)</body>", s)
        body = m.group(1) if m else s
        body = re.sub(r"(?is)<(nav|header|footer|aside)\b.*?</\1>", " ", body)
    found = []
    if links:
        for a in re.finditer(r'(?is)<a[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', body):
            t = _strip(a.group(2))
            if t and len(t) > 2:
                found.append((t[:80], urllib.parse.urljoin(base, html.unescape(a.group(1)))))
    b = re.sub(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n\n" + "#" * int(m.group(1)) + " " + _strip(m.group(2)) + "\n\n", body)
    b = re.sub(r"(?is)<li[^>]*>", "\n- ", b)
    b = re.sub(r"(?is)<(tr)[^>]*>", "\n", b)
    b = re.sub(r"(?is)</t[dh]>", " | ", b)
    b = re.sub(r"(?is)<br\s*/?>|</(p|div|li|tr|section|article|blockquote|pre|table|ul|ol|dd|dt)>", "\n", b)
    b = _untag(b)
    b = html.unescape(b)
    b = re.sub(r"[ \t\r\f\v ]+", " ", b)
    b = "\n".join(x.strip() for x in b.split("\n"))
    b = re.sub(r"\n\s*\n+", "\n\n", b).strip()
    b = re.sub(r"(?m)^- \s*$\n?", "", b)
    return {"title": title, "date": date, "description": desc, "text": b, "links": found}


# content types of the documents docread reads, most specific first
CTYPE_EXT = (("wordprocessingml", ".docx"), ("spreadsheetml", ".xlsx"), ("presentationml", ".pptx"),
             ("ms-excel.sheet.macroenabled", ".xlsm"), ("ms-excel", ".xls"), ("text/csv", ".csv"),
             ("text/tab-separated-values", ".tsv"), ("msword", ".doc"), ("ms-powerpoint", ".ppt"))


def _doc_ext(ctype: str, body: bytes, path: str) -> str:
    """The file extension docread needs: PDF by type or magic bytes, then a document extension in the link, then the
    content type (download links often have no extension), else .bin."""
    if "pdf" in ctype or body[:5] == b"%PDF-":
        return ".pdf"
    ext = os.path.splitext(path)[1]
    if ext in DOC_EXT:
        return ext
    return next((e for key, e in CTYPE_EXT if key in ctype), ext or ".bin")


def _sec_ua() -> str:
    """SEC's fair-access policy: a user agent that names the requester with an e-mail (SEC_USER_AGENT to use your own)."""
    return os.environ.get("SEC_USER_AGENT") or "meshpool research hello@meshpool.ai"


def _site_headers(url: str) -> dict | None:
    """Sites that refuse a browser user agent from a script but serve one that names itself: SEC and Wikimedia."""
    host = _host_of(url)
    if _covers(host, "sec.gov"):
        return {"User-Agent": _sec_ua()}
    if _covers(host, "wikipedia.org") or _covers(host, "wikimedia.org"):
        return {"User-Agent": WIKI_UA}
    return None


def _browser_page(url: str):
    """(final url, html) from meshpool's own browser, or None (MH_BROWSER_FETCH=0, no browser, or the page failed)."""
    from meshpool_harness import browser_fetch
    got = browser_fetch.render(url)
    if got is None or got[2] >= 400 or len(got[1]) < 500:
        return None
    return got[0], got[1]


def _sharp_retry(status: int, body: bytes, text_len: int | None = None) -> bool:
    """Whether the bot-check loader (sharp_fetch, MH_SHARP_FETCH=fallback) should try a page the plain fetch got."""
    from meshpool_harness import sharp_fetch
    return sharp_fetch.mode() == "fallback" and sharp_fetch.available() and sharp_fetch.worth_retry(status, body, text_len)


PAGE_LIMIT = int(os.environ.get("MH_PAGE_LIMIT", "80000000"))    # annual reports run to tens of MB; 8 MB cut them in half


def _keep_file(body: bytes, ext: str) -> str:
    """Write a downloaded document under the cache folder (named by its content, the newest 40 kept) and return its path."""
    import hashlib
    from meshpool_harness import config
    d = config.home() / "cache" / "docs"
    d.mkdir(parents=True, exist_ok=True)
    fp = d / (hashlib.sha1(body[:1_000_000] + str(len(body)).encode()).hexdigest()[:20] + ext)
    if not fp.exists():
        fp.write_bytes(body)
    try:
        old = sorted(d.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[40:]
        for p in old:
            p.unlink(missing_ok=True)
    except OSError:
        pass
    return str(fp)


def pdf_best_pages(path: str, terms: list[str], k: int = 12) -> list[int]:
    """1-based numbers of the pages of a PDF that best match the terms, wherever they sit in it: the text layer of every page
    is read (fast, no OCR), pages are ranked by how many of the terms they contain and how much of them is figures
    (the financial statements of an annual report are mostly past page 80). Pages without any text layer (scans) come last."""
    from meshpool_harness import pdfium_lock
    tset = set(terms)
    scored, blank = [], []
    with pdfium_lock.document(path) as doc:
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            try:
                t = tp.get_text_range() or ""
            finally:
                tp.close()
                page.close()
            if len(t.strip()) < 50:
                blank.append(i + 1)
                continue
            hits = len(tset & set(_terms(t)))
            figures = len(re.findall(r"\d[\d,.]*\d", t))
            if hits:
                scored.append((hits * 3 + min(figures, 120) / 20, i + 1))
    scored.sort(reverse=True)
    picks = [p for _, p in scored[:k]]
    return sorted(picks + blank[: max(0, k - len(picks))])


def pdf_read_best(path: str, terms: list[str], k: int = 12) -> str:
    """Text (OCR where a page has no text layer) of the pages pdf_best_pages picks."""
    from meshpool_harness import docread
    pages = pdf_best_pages(path, terms, k)
    if not pages:
        return ""
    return docread.extract(path, max_chars=120_000, pages=",".join(str(p) for p in pages))


def _wayback(url: str):
    """(final url, body) of the Internet Archive's copy of a page the site refuses to serve to scripts, or None.
    Public, keyless, and the archive is allowed to be read by programs."""
    try:
        st, hdr, body, _ = _get("https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe=""), timeout=15)
        snap = (json.loads(body or b"{}").get("archived_snapshots") or {}).get("closest") or {}
        if st != 200 or not snap.get("available") or not str(snap.get("url", "")).startswith("http"):
            return None
        raw = snap["url"]
        raw = re.sub(r"(/web/\d+)/", r"\1id_/", raw, count=1)      # id_: the file as archived, without the archive's banner
        st2, hdr2, body2, final2 = _get(raw.replace("http://", "https://", 1), timeout=40, limit=PAGE_LIMIT)
        return (url, hdr2, body2) if st2 == 200 and body2 else None
    except (WebError, ValueError):
        return None


def _load_page(url: str) -> tuple[int, dict, bytes, str, str]:
    """(status, headers, body, final url, "plain" or "sharp"). MH_SHARP_FETCH chooses whether the bot-check loader
    goes first, steps in when the plain fetch was refused or could not connect, or is not used (the default)."""
    from meshpool_harness import sharp_fetch
    m = sharp_fetch.mode() if sharp_fetch.available() else "off"
    if m == "first":
        try:
            return (*sharp_fetch.get(url), "sharp")
        except WebError as e:
            if str(e).startswith("refused"):
                raise
    try:
        got = _get(url, timeout=60, limit=PAGE_LIMIT, public_only=True, headers=_site_headers(url))
    except WebError as e:
        if m != "fallback" or str(e).startswith(("refused", "too many redirects")):
            raise
        try:                                          # a reset handshake is a common answer to a script's TLS
            return (*sharp_fetch.get(url), "sharp")
        except WebError:
            raise e from None
    if m == "fallback" and sharp_fetch.blocked(got[0], got[2]):
        try:
            other = sharp_fetch.get(url)
            if other[0] < 400 and not sharp_fetch.blocked(other[0], other[2]):
                return (*other, "sharp")
        except WebError:
            pass
    return (*got, "plain")


def fetch(url: str, refresh: bool = False, ocr: str = "auto") -> dict:
    """Fetch a URL and return {url, status, type, title, date, description, text, links}. Cached for 15 minutes.
    ocr="never": a scanned PDF is not read page by page here (an 85-page scan took over five minutes and the tool call
    timed out, 0.0.35); the text says so and where the file was saved."""
    url = (url or "").strip()
    if not re.match(r"https?://", url, re.I):
        url = "https://" + url if re.match(r"[\w.-]+\.[a-z]{2,}(/|$)", url, re.I) else url
    if not re.match(r"https?://", url, re.I):
        raise WebError("url must start with http:// or https://")
    check_domain(url)                                 # before the cache: a site blocked since is never served
    with _LOCK:
        hit = _CACHE.get(url if ocr == "auto" else f"{url}\u0000{ocr}")
    if hit and not refresh and time.time() - hit[0] < 900:
        return hit[1]
    from meshpool_harness import web_store
    if not refresh:
        kept = web_store.get("page", url)            # pages are kept on disk for a week (MH_PAGE_CACHE_S)
        if kept:
            return kept
    st, hdr, body, final, via = _load_page(url)
    ctype = hdr.get("content-type", "").lower()
    if st >= 400:
        shown = _browser_page(url) if st in (401, 403, 429, 503) else None      # the site refuses scripts: a browser
        if shown is None and st in (401, 403, 429, 503) and os.environ.get("MH_ARCHIVE_FETCH", "1") != "0":
            old = _wayback(url)                                             # then the archived copy of the same page
            if old is not None:
                final, hdr, body, via, st = old[0], old[1], old[2], "archive", 200
                ctype = hdr.get("content-type", "").lower()
                shown = ()
        if shown == ():
            pass
        elif shown is None:
            raise WebError(f"HTTP {st} from {url}" + (" (the site blocks automated reading; try another source)" if st in (401, 403, 429) else ""))
        else:
            final, body, st, via = shown[0], shown[1].encode("utf-8"), 200, "browser"
            ctype = "text/html; charset=utf-8"
    path = urllib.parse.urlparse(final).path.lower()
    res = {"url": final, "status": st, "type": ctype.split(";")[0], "title": "", "date": "", "description": "", "links": []}
    if "pdf" in ctype or body[:5] == b"%PDF-" or path.endswith(DOC_EXT) or "officedocument" in ctype or "ms-excel" in ctype:
        ext = _doc_ext(ctype, body, path)
        fp = _keep_file(body, ext)                      # kept, so deep research can come back for the right pages
        try:
            from meshpool_harness import docread
            res["text"] = docread.extract(fp, max_chars=400_000, ocr=ocr)
        except Exception as e:                         # noqa: BLE001 - report any reader failure to the agent
            raise WebError(f"could not read the {ext} file at {url}: {e}")
        if ext == ".pdf":
            res["pdf_path"] = fp
            if ocr == "never" and len(re.sub(r"(?m)^#.*$|\s+", "", res["text"])) < 400:
                res["text"] = (f"This PDF is scanned: its pages are pictures, so they were not read here (reading "
                               f"every page of a long scan takes many minutes). It was saved as {fp}. A company's "
                               "audited statements and their notes are read by fetch_financials, which saves them "
                               "in the chat folder; for another scanned PDF, save it in the chat folder and read the "
                               "pages you need with read_document and `pages`.\n\n" + res["text"][:1500])
        res["title"] = os.path.basename(path)
    elif "json" in ctype:
        txt = _decode(body, ctype)
        try:
            txt = json.dumps(json.loads(txt), indent=1, ensure_ascii=False)
        except ValueError:
            pass
        res["text"] = txt
    elif "html" in ctype or "xml" in ctype or body.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        res.update(html_to_text(_decode(body, ctype), final, links=True))
        if via == "plain" and _sharp_retry(st, body, len(res["text"])):
            try:                                         # a near-empty page with scripts: often a bot check
                from meshpool_harness import sharp_fetch
                st2, hdr2, body2, final2 = sharp_fetch.get(url)
                ctype2 = hdr2.get("content-type", "").lower()
                if st2 < 400 and ("html" in ctype2 or "xml" in ctype2):
                    other = html_to_text(_decode(body2, ctype2), final2, links=True)
                    if len(other["text"]) > len(res["text"]):
                        res.update(other, url=final2, status=st2)
                        via = "sharp"
            except WebError:
                pass
        if len(res["text"]) < 250 and via != "browser" and b"<script" in body[:600_000].lower():
            shown = _browser_page(url)                   # a page a script fills in: read what the browser shows
            if shown is not None:
                other = html_to_text(shown[1], shown[0], links=True)
                if len(other["text"]) > len(res["text"]):
                    res.update(other, url=shown[0])
                    via = "browser"
        if len(res["text"]) < 250:
            res["note"] = ("This page shows little text without JavaScript. If you need what it renders, open it with "
                           "the browser tools, or find the same facts on another source.")
    elif ctype.startswith("image/"):
        res["text"] = f"[image, {len(body)} bytes; download it with bash if you need to look at it]"
    else:
        res["text"] = _decode(body, ctype)
    if via in ("sharp", "browser", "archive"):
        res["via"] = via
        if via == "archive":
            res["note"] = "The site refuses automated reading; this is the Internet Archive's copy, which may be older."
    with _LOCK:
        if len(_CACHE) > 200:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[url if ocr == "auto" else f"{url}\u0000{ocr}"] = (time.time(), res)
    if len(res.get("text", "")) >= 250 and "sec.gov/cgi-bin" not in url and ocr == "auto":    # a thin or failed read is not worth keeping
        web_store.put("page", url, res)
    return res


def format_page(p: dict, start: int = 0, max_chars: int = 15000, links: bool = False) -> str:
    text = p.get("text") or ""
    start = max(0, int(start or 0))
    chunk = text[start:start + max_chars]
    head = [f"URL: {p['url']}"] + ([f"Title: {p['title']}"] if p.get("title") else []) \
        + ([f"Published: {p['date']}"] if p.get("date") else []) + ([f"Note: {p['note']}"] if p.get("note") else [])
    if start:
        head.append(f"(characters {start} to {start + len(chunk)} of {len(text)})")
    out = "\n".join(head) + "\n\n" + chunk
    if start + max_chars < len(text):
        out += f"\n\n[{len(text) - start - max_chars} more characters. Call again with start={start + max_chars} to read on.]"
    if links and p.get("links"):
        out += "\n\nLinks on the page:\n" + "\n".join(f"- {t}: {u}" for t, u in p["links"][:60])
    return out


# ---------- research ------------------------------------------------------------------------------------------------

_STOP = set("the a an and or of to in on for with by from at is are was were be been this that these those what which "
            "who whom how why when where does do did can could should would will it its as about into than then their "
            "there them they his her our your you we i me my not no yes vs versus between".split())


def _terms(s: str) -> list[str]:
    return [w for w in re.findall(r"[^\W_]{2,}", s.lower()) if w not in _STOP]


def _keywords(question: str) -> str:
    """A search query from a question: its content words in order, numbers and names kept, at most ten."""
    words = re.findall(r"[^\W_][\w'&.-]*", question)
    words = [re.sub(r"(?:['\u2019]s|['\u2019])$", "", w) for w in words]   # Databricks' and Nvidia's: the name alone
    keep = [w for w in words if w.lower() not in _STOP and len(w) > 1 or w.isdigit()]
    return " ".join(keep[:10]) or question


_FILLER = {"main", "last", "latest", "current", "recent", "who", "what", "which", "how", "much", "many", "most"}


def _names_query(question: str) -> str:
    """A second search for the same question: the proper names plus up to three other content words, no filler."""
    words = [re.sub(r"(?:['\u2019]s|['\u2019])$", "", w) for w in re.findall(r"[^\W_][\w'&.-]*", question)]
    names = [w for i, w in enumerate(words) if w[:1].isupper() and (i > 0 or w.lower() not in _STOP | _FILLER)]
    rest = [w for w in words if w not in names and w.lower() not in _STOP | _FILLER and len(w) > 2][:3]
    return " ".join(names[:4] + rest)


def _passages(text: str, terms: list[str], budget: int) -> str:
    """The paragraphs of a page that best match the question, in page order, within a character budget."""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=#)", text) if len(p.strip()) > 40]
    if not paras:
        return text[:budget]
    tset = set(terms)
    scored = []
    for i, p in enumerate(paras):
        words = _terms(p)
        if not words:
            continue
        hits = sum(1 for w in words if w in tset)
        uniq = len(tset & set(words))
        num = 0.3 if re.search(r"\d", p) else 0
        scored.append(((uniq * 2 + hits / max(len(words), 1) * 10 + num) / (1 + len(p) / 2500), i))
    keep, used = set(), 0
    for sc, i in sorted(scored, reverse=True):
        if sc <= 0 or used >= budget:
            break
        keep.add(i)
        used += len(paras[i])
    if not keep:
        keep = {0}
    out, last = [], -2
    for i in sorted(keep):
        p = paras[i]
        out.append(("[...]\n" if i != last + 1 and out else "") + (p if len(p) < budget else p[:budget] + " [...]"))
        last = i
    return "\n".join(out)[: budget + 400]


_FINANCE = re.compile(r"\b(revenues?|earnings|10-?k|10-?q|8-?k|annual report|filings?|guidance|margins?|ebitda|segments?|"
                      r"fiscal|quarter(?:ly)?|eps|net income|cash flow|sec|shareholders?|acquisition|debt)\b", re.I)


_TICKERS: dict = {}


def _sec_json(url: str):
    st, hdr, body, _ = _get(url, headers={"User-Agent": _sec_ua(), "Accept": "application/json"}, timeout=12)
    if st != 200:
        raise WebError(f"SEC answered {st}")
    return json.loads(body or b"{}")


def _company(q: str):
    """(score, SEC company row, normalised title) of the listed company a name, ticker or CIK names, or None."""
    if not _TICKERS:
        _TICKERS.update(_sec_json("https://www.sec.gov/files/company_tickers.json"))
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9&]+", q)]
    if not words:
        return None
    want = " ".join(words)
    if want.isdigit():
        for row in _TICKERS.values():
            if int(row.get("cik_str", -1)) == int(want):
                return (3, row, "")
    best = None
    for row in _TICKERS.values():
        title = " ".join(re.findall(r"[a-z0-9&]+", str(row.get("title", "")).lower()))
        tick = str(row.get("ticker", "")).lower()
        score = 3 if want == tick else 2 if title == want or title.startswith(want + " ") else 0
        if score and (best is None or score > best[0] or (score == best[0] and len(title) < len(best[2]))):
            best = (score, row, title)
    return best


def _edgar(q: str, n: int = 4) -> list[dict]:
    """The latest annual, quarterly and current reports of the listed company a question names (SEC's company list
    finds it by name or ticker, its submissions feed lists the filings). Free, no key. Full-text search is not used
    here: a company's name matches every filing that mentions it, not its own."""
    best = _company(q)
    if not best:
        return []
    cik = int(best[1]["cik_str"])
    recent = (_sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").get("filings") or {}).get("recent") or {}
    out = []
    for form, adsh, doc, day, name in zip(recent.get("form", []), recent.get("accessionNumber", []),
                                          recent.get("primaryDocument", []), recent.get("filingDate", []),
                                          recent.get("primaryDocDescription", [])):
        if form in ("10-K", "10-Q", "20-F", "6-K", "8-K") and doc:
            out.append({"title": f"{best[1]['title']} {form} filed {day}",
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{doc}",
                        "snippet": name or "", "date": day})
    out.sort(key=lambda r: (r["title"].split()[-3] not in ("10-K", "10-Q"), ""), reverse=False)
    return out[:n]


def _extra_sources(question: str, qs: list[str], few: bool = True) -> tuple[list[dict], list[str]]:
    """research()'s second path, beside the search engines: Wikipedia's API for background and, for a question about
    a company's numbers, SEC EDGAR full-text search. Both are free and answer scripts that name themselves."""
    rows, errors = [], []
    words = _terms(qs[0] if qs and qs[0] != question else question)
    jobs = [("Wikipedia", _wikipedia, (" ".join(words[:6]) or question, 2))] if few and _wiki_on() else []
    if _FINANCE.search(question + " " + " ".join(qs)):
        names = [w for w in re.findall(r"\b[A-Z][\w&.-]+", question.replace("\u2019s", "").replace("'s", "")) if w.lower() not in _STOP
                 and not _FINANCE.fullmatch(w) and w not in ("What", "How", "Which", "Why", "When", "Who", "Where")]
        jobs.append(("SEC EDGAR", _edgar, (" ".join(names[:2]) or " ".join(words[:1]), 4)))
    from meshpool_harness import open_data
    # Open sources that publish for programs and are never throttled with the engines: headlines, scholarly works
    # and, for a macro question, the data series itself (FRED, World Bank, exchange rates).
    kw = " ".join(words[:6]) or question
    jobs.append(("News", open_data.news, (kw, 5)))
    if few:
        jobs.append(("Scholarly", open_data.scholar, (kw, 3)))
    if open_data.is_macro(question) or open_data.wants_series(question):
        jobs.append(("Macro data", open_data.macro, (question, 4)))
    ex = ThreadPoolExecutor(len(jobs))
    try:
        futs = [(name, ex.submit(_try, name, fn, *a)) for name, fn, a in jobs]
        end = time.time() + 15                     # 15 s for all of them: a `with` block waited for the slowest anyway
        for name, f in futs:
            try:
                rows += f.result(timeout=max(0.0, end - time.time()))
            except (WebError, ValueError, _FutTimeout, TimeoutError) as e:
                errors.append(f"{name}: {e or 'no answer in time'}")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return rows, errors


_PRIORITY_HOSTS = ("sec.gov", "markets.newyorkfed.org", "api.bls.gov", "fred.stlouisfed.org", "api.worldbank.org",
                   "open.er-api.com")   # a company's filings, the data


# Where a company's own and official documents live, by country: its stock exchange and regulator. A question that
# names the country (or its nationality) also searches those sites, so research does not lean on the US or on one
# search engine's view of the world. Matched on whole words in the question.
_COUNTRIES = (
    (r"egypt|egyptian|cairo", ("egx.com.eg", "fra.gov.eg")),
    (r"saudi|ksa|riyadh|tadawul", ("saudiexchange.sa", "cma.org.sa")),
    (r"uae|emirates|emirati|dubai|abu dhabi", ("adx.ae", "dfm.ae")),
    (r"qatar|qatari", ("qe.com.qa",)), (r"kuwait|kuwaiti", ("boursakuwait.com.kw",)),
    (r"oman|omani", ("msx.om",)), (r"bahrain", ("bahrainbourse.com",)), (r"jordan|jordanian", ("ase.com.jo",)),
    (r"morocco|moroccan", ("casablanca-bourse.com",)), (r"nigeria|nigerian", ("ngxgroup.com",)),
    (r"kenya|kenyan", ("nse.co.ke",)), (r"south africa|south african", ("jse.co.za",)),
    (r"india|indian|mumbai", ("bseindia.com", "nseindia.com")), (r"pakistan|pakistani", ("psx.com.pk",)),
    (r"united kingdom|\buk\b|british|london", ("londonstockexchange.com", "find-and-update.company-information.service.gov.uk")),
    (r"germany|german", ("unternehmensregister.de", "boerse-frankfurt.de")), (r"france|french", ("amf-france.org", "euronext.com")),
    (r"spain|spanish", ("cnmv.es",)), (r"italy|italian", ("consob.it", "borsaitaliana.it")),
    (r"netherlands|dutch", ("euronext.com", "kvk.nl")), (r"sweden|swedish", ("nasdaq.com", "bolagsverket.se")),
    (r"turkey|turkish|t\u00fcrk", ("kap.org.tr",)), (r"hong kong", ("hkexnews.hk",)),
    (r"china|chinese", ("sse.com.cn", "hkexnews.hk")), (r"japan|japanese", ("jpx.co.jp",)),
    (r"korea|korean", ("dart.fss.or.kr",)), (r"singapore", ("sgx.com",)), (r"malaysia|malaysian", ("bursamalaysia.com",)),
    (r"indonesia|indonesian", ("idx.co.id",)), (r"thailand|thai", ("set.or.th",)), (r"vietnam|vietnamese", ("hsx.vn",)),
    (r"brazil|brazilian", ("b3.com.br", "cvm.gov.br")), (r"mexico|mexican", ("bmv.com.mx",)),
    (r"australia|australian", ("asx.com.au",)), (r"canada|canadian", ("sedarplus.ca",)),
)


def _worldwide_queries(question: str, qs: list[str]) -> list[str]:
    """Two more searches for a question about a company, in any country or sector: its own annual report as a PDF,
    and, when the question names a country, the local exchange's or regulator's site. Not tied to one market."""
    if not _FINANCE.search(question + " " + " ".join(qs)):
        return []
    names = _names_query(question)
    if not names:
        return []
    out = [f"{names} annual report filetype:pdf"]
    low = question.lower()
    for pat, sites in _COUNTRIES:
        if re.search(rf"\b(?:{pat})\b", low):
            out.append(f"{names} site:{sites[0]}")
            break
    return [q for q in out if q not in qs]


def research(question: str, queries: list | None = None, max_sources: int = 6, recency: str = "",
             site: str = "") -> str:
    """Search several queries in parallel, read the best sources in parallel, and return the relevant passages."""
    question = (question or "").strip()
    qs = [q.strip() for q in (queries or []) if isinstance(q, str) and q.strip()][:6] \
        or [_keywords(question)]                   # engines answer a long question worse than its key words
    max_sources = max(2, min(int(max_sources or 6), 12))
    results, errors = [], []
    if os.environ.get("MH_WORLDWIDE_QUERIES", "1") != "0" and len(qs) < 5:
        qs += _worldwide_queries(question, qs)[: 5 - len(qs)]
    # the searches are waited for up to MH_RESEARCH_SEARCH_S: one engine cooling down after a rate limit held a live
    # one-slide brief for 170 s before the deck was even started
    t0 = time.time()                   # 0.0.36 stress: a 45 s search wait, a names search and two 15 s reads: 90 s
    ex = ThreadPoolExecutor(min(len(qs), 4))
    try:
        futs = [ex.submit(search, q, 8, recency, "", site) for q in qs]
        try:
            # seconds research waits for its parallel web searches before it goes on with what came back (30)
            for f in as_completed(futs, timeout=float(os.environ.get("MH_RESEARCH_SEARCH_S", "30"))):
                try:
                    results.append(f.result())
                except WebError as e:
                    errors.append(str(e))
        except (TimeoutError, _FutTimeout):
            errors.append("some searches were still running when the time for searching ran out")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    if not queries and sum(len(r) for r in results) < max_sources and time.time() - t0 < 15:   # little back, quickly:
        # ask again with the names (not after slow searches: the engines are resting, and another search waits too)
        alt = _names_query(question)
        if alt and alt not in qs:
            qs.append(alt)
            try:
                results.append(search(alt, 8, recency, "", site))
            except WebError as e:
                errors.append(str(e))
    seen, ranked = set(), []
    for i in range(8):
        for rows in results:
            if i < len(rows):
                r = rows[i]
                k = _norm(r["url"])
                host = urllib.parse.urlparse(r["url"]).netloc.lower()
                if k in seen or any(h in host for h in SKIP_HOSTS):
                    continue
                seen.add(k)
                ranked.append(r)
    extra, errs = _extra_sources(question, qs, len(ranked) < max_sources + 2)
    errors += errs
    for r in sorted(extra, key=lambda r: not any(h in r["url"] for h in _PRIORITY_HOSTS)):
        if _norm(r["url"]) not in seen:
            seen.add(_norm(r["url"]))
            ranked.insert(0, r) if any(h in r["url"] for h in _PRIORITY_HOSTS) else ranked.append(r)
    if not ranked:
        return "No results. " + ("; ".join(errors) if errors else "Try other words.")
    terms = _terms(question + " " + " ".join(qs))
    pages = {}
    # Read pages in parallel, but never wait on stragglers: stop once enough good pages are in or the time budget is
    # spent (MH_RESEARCH_S, default 15 s). A page still loading is listed under "Other results" instead.
    ex = ThreadPoolExecutor(6)
    futs = {ex.submit(fetch, r["url"]): r for r in ranked[: max_sources + 4]}
    good = 0
    try:
        for f in as_completed(futs, timeout=float(os.environ.get("MH_RESEARCH_S", "15"))):
            try:
                pages[futs[f]["url"]] = f.result()
                good += len(pages[futs[f]["url"]].get("text") or "") >= 200
            except Exception as _e:                              # noqa: BLE001 - a dead source is skipped, not fatal
                swallowed(_e, "web.research")
            if good >= max_sources and all(f.done() for f, r in futs.items() if any(h in r["url"] for h in _PRIORITY_HOSTS)):
                break                                  # enough pages, and the filings or data series are never left out
    except (TimeoutError, _FutTimeout):            # distinct classes before Python 3.11
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    for f, r in futs.items():                      # a page read that finished while the loop stopped is not dropped:
        if f.done() and not f.cancelled() and r["url"] not in pages:    # the filings are never left in "Other results"
            try:
                pages[r["url"]] = f.result()
            except Exception as _e:                # noqa: BLE001 - a dead source is skipped, not fatal
                swallowed(_e, "web.research.late")
    out, n, budget = [], 0, max(1200, 16000 // max_sources)
    for r in ranked:
        p = pages.get(r["url"])
        if not p or len(p.get("text") or "") < 200:
            continue
        n += 1
        meta = " | ".join(x for x in (p.get("date") and f"published {p['date'][:10]}",) if x)
        out.append(f"[{n}] {p.get('title') or r['title']}\n{p['url']}" + (f"\n{meta}" if meta else "")
                   + "\n" + _passages(p["text"], terms, budget))
        if n >= max_sources:
            break
    rest = [r for r in ranked if r["url"] not in pages or not pages[r["url"]].get("text")][:6]
    tail = ("\n\nOther results (not opened):\n" + format_results(rest)) if rest else ""
    none = [e for e in errors if e.startswith("search failed: ")]       # the reader is told what is missing, and so is the chat
    head = (f"Research on: {question}\nQueries: " + "; ".join(qs) + f"\nRead {n} sources. Cite them by number and "
            "link. Check each number against a second source and say where they differ. "
            + (f"{len(none)} of the searches brought nothing back ({none[0][:300]}). " if none else "") +
            "Read a source in full with your page-reading tool (fetch_url, or web_fetch where that is the "
            "tool's name).\n\n")
    return head + ("\n\n".join(out) if out else "None of the top pages could be read.") + tail


# ---- deep research: rounds of search and reading until every sub-question is answered or shown unavailable ----------
_NEEDS_NUMBER = re.compile(r"\b(how much|how many|revenues?|sales|profit|margins?|ebitda|growth|size|share|price|cost|rate|"
                           r"percent|%|billion|million|capex|dividend|debt|employees|volume|capacity|forecast|guidance)\b", re.I)


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(rf"\b(?:\d{{1,2}}\s+)?(?:{_MONTHS})\s+(?:\d{{1,2}},?\s+)?20\d\d\b|\b(?:{_MONTHS})\s+\d{{1,2}}\b|\b20\d\d-\d\d-\d\d\b")
_CAPS = re.compile(r"\b[A-Z][\w&'\u2019-]+(?:\s+[A-Z][\w&'\u2019-]+){0,3}")
_SECOND = {"co", "com", "org", "net", "gov", "ac", "edu"}


def _pub(url_or_host: str) -> str:
    """The publisher of a link: its registrable domain (www.bbc.co.uk and news.bbc.co.uk are both bbc.co.uk)."""
    host = urllib.parse.urlparse(url_or_host).netloc.lower() if "//" in url_or_host else url_or_host.lower()
    parts = host.removeprefix("www.").split(".")
    return ".".join(parts[-3:] if len(parts) >= 3 and parts[-2] in _SECOND and len(parts[-1]) == 2 else parts[-2:])


# the boilerplate of filed statements and audit reports: it recurs on every annual report in the results, so it ranks as
# a "recurring name", but it narrows nothing (EGX run, Dec 2026: "An Egyptian Joint Stock", "Review Engagements")
_BOILER = re.compile(r"(?i)\b(?:joint\s+stock|limited\s+liability|public\s+limited|engagements?|auditor'?s?|audit(?:ed|ing)?|"
                     r"standards?\s+on|accounting\s+standards?|notes?\s+to\s+the|financial\s+statements?|"
                     r"interim\s+(?:condensed|separate|consolidated)|separate\s+financial|consolidated\s+financial|"
                     r"all\s+rights\s+reserved|terms\s+of\s+use|privacy\s+policy)\b")


def _entities(texts: list[str], used: str, top: int = 3) -> list[str]:
    """Names (people, firms, places, programmes) that recur across what the last searches returned and that the searches so
    far did not contain: the next searches are narrowed by them. Counted once per text, so one page repeating a name
    does not make it important."""
    count: dict[str, int] = {}
    low = used.lower()
    for t in texts:
        seen = set()
        for m in _CAPS.finditer(t or ""):
            e = m.group(0).strip(" '\u2019-")
            if len(e) < 4 or e.lower() in _STOP or e.lower() in _FILLER or e.lower() in low or e in seen \
                    or _BOILER.search(e):
                continue
            if re.fullmatch(rf"(?:{_MONTHS})|Skip|Main|Content|Home|News|Search|Menu|Loading|Page|Read|More|Share|Click|Subscribe|Cookie\w*|The|This|That", e):
                continue
            seen.add(e)
            count[e] = count.get(e, 0) + 1
    ranked = sorted(count.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    out: list[str] = []
    for e, n in ranked:
        if n < 2 or any(e in o or o in e for o in out):
            continue
        out.append(e)
        if len(out) >= top:
            break
    return out


def _sub_queries(sub: str, rnd: int, question: str, texts: list[str] | None = None, used: str = "") -> list[str]:
    """Searches for one sub-question. Round 0: its key words (and the local exchange for a company). Later rounds are built from
    what the earlier rounds returned: the names that recur in the results and the latest date found narrow the question,
    so each round follows the evidence instead of rephrasing the question. For a company the annual report PDF and the
    regulator's site are asked for as well."""
    kw, names = _keywords(sub), _names_query(sub) or _keywords(sub)
    company = bool(_FINANCE.search(sub + " " + question))
    if rnd == 0:
        return [kw] + _worldwide_queries(sub, [kw])[:1]
    qs = []
    ents = _entities(texts or [], used)
    dates = [m.group(0) for t in (texts or []) for m in _DATE.finditer(t or "")]
    when = dates[0] if dates else ""
    if ents:
        qs.append(f"{kw} {ents[0]}" + (f" {when}" if when else ""))
        if len(ents) > 1:
            qs.append(f"{kw} {ents[1]}")
        if len(ents) > 2 and rnd > 1:
            qs.append(f"{ents[0]} {ents[2]} {' '.join(_terms(sub)[:3])}")
    if company:
        qs += [f"{names} annual report filetype:pdf"] if rnd == 1 else [q for q in _worldwide_queries(sub or question, []) if "site:" in q]
    if not qs:
        qs = [f"{names} {' '.join(_terms(sub)[:4])} report", f'"{" ".join(_terms(sub)[:3])}" latest']
    return qs[:4]


def _sentences(passage: str, k: int = 2) -> list[str]:
    """The sentences of a passage that carry a date or a figure, the facts a reader can check, best first."""
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", passage) if 25 <= len(x.strip()) <= 400]
    scored = sorted(sents, key=lambda x: -(2 * bool(_DATE.search(x)) + bool(re.search(r"\d", x)) + 0.5 * bool(_NUM.search(x))))
    return [x for x in scored[:k] if re.search(r"\d", x) or _DATE.search(x)] or scored[:1]


def _same_story(a: str, b: str) -> bool:
    """Two passages that are one text (syndicated wire copy): most of their words are shared. They count as one source."""
    wa, wb = set(re.findall(r"[a-z0-9]{4,}", a.lower())), set(re.findall(r"[a-z0-9]{4,}", b.lower()))
    return bool(wa and wb) and len(wa & wb) / max(1, min(len(wa), len(wb))) > 0.8


def _answered(sub: str, text: str, terms: list[str]) -> str:
    """The best passage of a page that answers a sub-question, or '' (most of its words together; a number when the
    question asks for one). A deterministic check: it finds a passage that is on the point, the reader still judges it."""
    if not text or not terms:
        return ""
    need = max(2, int(len(set(terms)) * 0.6 + 0.5)) if len(set(terms)) > 2 else len(set(terms))
    want_num = bool(_NEEDS_NUMBER.search(sub))
    best, score = "", 0
    for p in re.split(r"\n\s*\n|\n(?=#)", text):
        if len(p.strip()) < 40:
            continue
        have = len(set(terms) & set(_terms(p)))
        if have >= need and (not want_num or re.search(r"\d", p)) and have > score:
            best, score = p.strip(), have
    return best[:900]


def _sha(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]


def _utc() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())


def _page_refs(passage: str) -> str:
    nums = sorted({int(x) for x in re.findall(r"(?m)^#+\s*Page (\d+)", passage)})
    return ("page " if len(nums) == 1 else "pages ") + ", ".join(map(str, nums[:6])) if nums else ""


_LEDGERS: dict[str, dict] = {}


def _save_ledger(question: str, state: dict) -> str:
    """Every source a deep-research run found, with the link, retrieval time, content hash and the exact passage, kept in
    memory and on disk (cache/evidence). The number check below reads it, so a figure can be traced to its page."""
    import hashlib
    lid = hashlib.sha1((question + _utc() + str(len(_LEDGERS))).encode()).hexdigest()[:10]
    led = {"id": lid, "question": question, "at": _utc(), "ts": time.time(),
           "sources": [dict(f, sub=st["q"]) for st in state.values() for f in st["found"]]}
    _LEDGERS[lid] = led
    if len(_LEDGERS) > 20:
        _LEDGERS.pop(next(iter(_LEDGERS)))
    try:
        from meshpool_harness import config
        d = config.home() / "cache" / "evidence"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{lid}.json").write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        swallowed(e, "web.ledger")
    return lid


_NUM = re.compile(r"(?<![\w.])[-+]?\$?\d[\d,]*(?:\.\d+)?\s*(%|percent|lakh\s+crores?|crores?|cr|lakhs?|bn|billion|b|m|mn|million|k|thousand|trillion|tn)?(?![\w])", re.I)
_SCALE = {"": 1.0, "%": 1.0, "percent": 1.0, "k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
          "billion": 1e9, "tn": 1e12, "trillion": 1e12, "crore": 1e7, "crores": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5,
          "lakh crore": 1e12, "lakh crores": 1e12}


def _numbers(text: str):
    """(value in base units, number as written, unit) for each figure in a text; years and tiny counts are not figures."""
    out = []
    for m in _NUM.finditer(text):
        whole = m.group(0)
        txt = re.search(r"\d[\d,]*(?:\.\d+)?", whole).group(0).rstrip(",")
        try:
            v = float(txt.replace(",", ""))
        except ValueError:
            continue
        unit = re.sub(r"\s+", " ", (m.group(1) or "").lower())
        if not unit and 1900 <= v <= 2100 and "," not in txt and "." not in txt:
            continue                                   # a year
        if not unit and v < 10 and "." not in txt:
            continue                                   # "2 sources", "3 rounds"
        out.append((v * _SCALE.get(unit, 1.0), txt, unit))
    return out


_LABELLED = re.compile(r"(?i)\b(?:illustrative|assum(?:ed|ption|ptions|ing)|our (?:own )?estimates?|estimated? by us|"
                       r"hypothetical|placeholder|scenario|not (?:a )?(?:published|sourced) (?:market )?figures?|"
                       r"bottom-up|user'?s (?:input|figure))\b")


def _sentence_of(text: str, i: int) -> str:
    a = max(text.rfind(".", 0, i), text.rfind("\n", 0, i), text.rfind(";", 0, i))
    b = min([x for x in (text.find(". ", i), text.find("\n", i)) if x >= 0] or [len(text)])
    return text[a + 1:b + 1]


def verify_numbers(answer: str, ledger: str = "", _leds: list | None = None, extra_ok: str = "",
                   labelled_ok: bool = False) -> str:
    """Check the figures of a draft answer against the passages a deep-research run collected (ledger id; the newest runs when
    none is named). A figure is supported when the same value appears in a passage, in any unit (21.4 billion = 21,400 million),
    to the precision the answer gives. Unsupported figures are listed; they must be removed or sourced before the answer is
    sent. This checks that numbers trace to a source, not that the source is right or the sentence says what it says."""
    leds = _leds or ([_LEDGERS[ledger]] if ledger in _LEDGERS else list(_LEDGERS.values())[-5:])
    if not leds:
        return "No evidence ledger: run web_research with deep=true first, then check the draft against it."
    ev = []
    for led in leds:
        for f in led["sources"]:
            txt = f["passage"] + " " + f.get("title", "")
            heading = {_SCALE[u.rstrip("s")] for u in re.findall(r"\b(crores?|lakhs?|millions?|billions?|thousands?)\b", txt.lower())}
            for v, _, unit in _numbers(txt):
                ev.append((v, f))
                if not unit and abs(v) >= 1000:          # a bare table cell takes the unit of its heading (Rs crore, millions)
                    ev += [(v * h, f) for h in heading if h > 1]
    bad, ok = [], 0
    # Link targets are not figures: "[Edita release](https://.../revenues-of-egp-20-9-billion-up-29-5-yoy/)" was
    # read as an unsourced '20' (Edita real-model run). Blanked to equal length, so positions still match.
    answer = re.sub(r"\]\([^)\s]*\)|https?://\S+|www\.\S+", lambda m: " " * len(m.group(0)), answer)
    # 0.0.33: a file path is not a figure either ("12130120" in .../e2e-12130120-edita/out/Edita_DCF.xlsx)
    answer = re.sub(r"`[^`\n]*[/\\][^`\n]*`|(?:~|\.{0,2})?/[\w.\-~]+(?:/[\w.\- ~]+)+|\b[\w\-]+\.(?:xlsx|xlsm|pptx|docx|pdf|csv|json|md)\b",
                    lambda m: " " * len(m.group(0)), answer)
    for v, raw, unit in _numbers(answer):
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        sig = max(abs(v), 1.0)

        def close(w):
            # equal to the precision the answer gives (21.4 billion matches 21,400 million and 21.43 billion)
            step = 10 ** (-decimals) * (_SCALE.get(unit, 1.0) if unit not in ("%", "percent") else 1.0)
            return abs(v - w) <= step / 2 + 1e-9 * sig
        hit = next((f for w, f in ev if close(w)), None)
        if hit or (extra_ok and any(close(w) for w, _, _ in _numbers(extra_ok))) or \
                (labelled_ok and _LABELLED.search(_sentence_of(answer, answer.find(raw)))):
            ok += 1                    # sourced; or in a deck the engine built (with its own sources); or said to be
        else:                          # an estimate in its own sentence (the check's request was already met)
            i = answer.find(raw)
            bad.append(f"{raw!r} in: ..." + answer[max(0, i - 40): i + len(raw) + 30].replace("\n", " ") + "...")
    if not bad:
        return f"All {ok} figures in the draft appear in the collected passages."
    return (f"{ok} figures are supported; {len(bad)} are NOT found in any collected passage. Remove them, search for a source, "
            "or say they are your own estimate:\n- " + "\n- ".join(bad[:15]))


_VENDOR_KINDS = (("estimates", r"consensus|estimates?|forecasts?|guidance|target price"), ("comps", r"peers?|comparables?|comps|multiples?"),
                 ("transactions", r"transactions?|deals?|m&a|acquisitions?|precedent"),
                 ("prices", r"share price|stock price|market cap|enterprise value|52-week"),
                 ("fundamentals", r"revenues?|sales|turnover|income|profit|margins?|ebitda|cash flow|capex|debt|cash|assets|earnings|eps"))


def _vendor_ref(sub: str) -> str:
    """What to ask a data vendor about: the ticker when the question names one ('(ADSK)', 'NYSE: DE'), else the company name."""
    m = re.search(r"\((?:[A-Za-z]+:\s*)?([A-Z][A-Z0-9.]{1,6})\)|\b(?:NASDAQ|NYSE|LSE|TSE|TADAWUL|NSE|BSE|ticker)\s*[:=]?\s*([A-Z][A-Z0-9.]{1,6})\b", sub or "")
    if m:
        return m.group(1) or m.group(2)
    run: list[str] = []
    for i, w in enumerate(re.findall(r"[^\W_][\w&.-]*", sub or "")):
        if w[:1].isupper() and (i > 0 or w.lower() not in _STOP | _FILLER) and not _FINANCE.fullmatch(w):
            run.append(w)
        elif run:
            break
    return " ".join(run[:3])


def _vendor_figures(sub: str) -> tuple[dict | None, str]:
    """Licensed data first (S&P Capital IQ, FactSet, Bloomberg and the other connected vendors): the answer to a company-financials
    sub-question as a source for the evidence ledger, plus a note for the trail. (None, '') when no vendor is connected, so with
    nothing connected nothing changes; a vendor that fails leaves a trail note and the web carries on."""
    try:
        if not _FINANCE.search(sub or ""):
            return None, ""
        try:
            from meshpool_harness import marketdata
        except ImportError:                       # a build without the connectors: nothing to ask
            return None, ""
        if not marketdata.connected():
            return None, ""
        ref = _vendor_ref(sub)
        if not ref:
            return None, ""
        kind = next((k for k, pat in _VENDOR_KINDS if re.search(pat, sub, re.I)), "fundamentals")
        res = marketdata.fetch(kind, ref)
        if res is None:
            err = "; ".join(f"{k}: {v}" for k, v in marketdata.last_errors().items())[:160]
            return None, f"Licensed data: no answer for {ref} ({kind})" + (f" ({err})" if err else "") + "; used the web"
        body = "\n".join(f"{d.name}: {d.value} {d.unit} {('(' + d.period + ')') if d.period else ''}".strip() for d in res.rows) or res.text
        if not body.strip():
            return None, f"Licensed data: {res.vendor} returned nothing for {ref}; used the web"
        return ({"url": f"connector://{res.vendor}/{kind}/{urllib.parse.quote(ref)}", "title": res.source,
                 "passage": body[:1500], "date": res.retrieved, "via": "connector", "sha": _sha(body), "at": _utc(), "pages": ""},
                f"Licensed data: {res.source} ({kind} for {ref})")
    except Exception as e:  # noqa: BLE001 - a vendor problem must never stop research; the web answers instead
        swallowed(e, "web.deep.vendor")
        return None, f"Licensed data unavailable ({str(e)[:80]}); used the web"


DEEP_PARALLEL = 4          # sub-questions worked at the same time in one round of deep research
DEEP_SEARCHES = 3          # searches one sub-question runs at the same time
DEEP_READ_S = 45.0         # longest wait for one sub-question's pages in a round
DEEP_GRACE_S = 15.0        # a search or a page already under way may finish this long after the deadline
DEEP_AFTER_CLOSED_S = 3.0  # once two publishers answer a sub-question, its other pages get this long to come in
_STOPPED = "Stopped at the time limit; the open sub-questions are listed as not finished."


def _given_queries(subs: list[str], queries: list[str]) -> dict[int, list[str]]:
    """The caller's own searches, each given to the sub-question it shares the most words with (the first on a tie),
    at most four a sub-question, searched in round 0 beside the ones built from the sub-question."""
    out: dict[int, list[str]] = {}
    sets = [set(_terms(s)) for s in subs]
    for q in queries:
        t = set(_terms(q))
        i = max(range(len(subs)), key=lambda k: (len(t & sets[k]), -k))
        if len(out.setdefault(i, [])) < 4:
            out[i].append(q)
    return out


def deep_research(question: str, subquestions: list | None = None, max_rounds: int = 3, max_sources: int = 8,
                  recency: str = "", budget_s: float | None = None, on_step=None, queries: list | None = None) -> str:
    """Research that follows the evidence and does not stop halfway. Each round searches widely (20 results a query), reads
    sources from as many independent publishers as it can (web pages, PDFs with the scanned pages read by OCR, archived copies
    of pages that refuse scripts, World Bank and IMF series), and checks each source for a passage that answers the
    sub-question. The next round's searches are built from what the last one returned (the names that recur, the dates
    found). A sub-question is closed when two independent publishers answer it (syndicated copies count once); the rest
    go on, up to max_rounds or the time budget (MH_DEEP_S, default 120 s; the open sub-questions are worked at the same
    time, and the run returns what it has at the deadline). The result is the search trail, then for each
    sub-question a dated, sourced list of facts and whether independent publishers corroborate it, or what was tried and
    which pages blocked us. on_step(text) is told each search and each reading as it happens, for the chat's trail.
    queries: the caller's own searches. They are searched in round 0 for the sub-question they fit; with no
    sub-questions they are the sub-questions (EGX run, Dec 2026: "beta and peer multiples" with four focused queries
    ran as one sub-question built from the whole question's keywords, the queries unused, and no page answered it)."""
    def note(text, sources=None):
        if on_step is None:
            return
        try:
            on_step(text, sources) if sources is not None else on_step(text)
        except TypeError:                         # a callback that takes the text only
            on_step(text)
        except Exception as _e:                   # noqa: BLE001 - a progress note never breaks the research
            swallowed(_e, "web.deep.note")
    question = (question or "").strip()
    given = list(dict.fromkeys(str(x).strip() for x in (queries or []) if str(x).strip()))[:8]
    subs = [str(x).strip() for x in (subquestions or []) if str(x).strip()][:8] or given[:6] or [question]
    deadline = time.time() + float(budget_s or os.environ.get("MH_DEEP_S", "120"))
    mine = ({i: [q] for i, q in enumerate(subs)} if subs == given[:6] else _given_queries(subs, given)) if given else {}
    state = {i: {"q": q, "found": [], "tried": [], "blocked": [], "seen": set(), "trail": [], "texts": [], "dups": 0,
                 "given": mine.get(i, [])} for i, q in enumerate(subs)}
    max_rounds = max(1, min(int(max_rounds or 3), 5))
    notes: list[str] = []

    def closed(st) -> bool:
        return len({_pub(f["url"]) for f in st["found"]}) >= 2

    def search_all(qs: list[str]) -> list:
        """The round's searches for one sub-question, at the same time; (query, rows or WebError) in query order."""
        if not qs:
            return []
        ex = ThreadPoolExecutor(min(len(qs), DEEP_SEARCHES))
        futs = [ex.submit(search, q, 20, recency) for q in qs]
        out = []
        try:
            for q, f in zip(qs, futs):
                try:
                    out.append((q, f.result(timeout=max(1.0, deadline - time.time() + DEEP_GRACE_S))))
                except WebError as e:
                    out.append((q, e))
                except (TimeoutError, _FutTimeout):
                    out.append((q, WebError("still searching at the time limit")))
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        return out

    def work(i: int, rnd: int) -> dict:
        """One round for one sub-question, on a copy of its state: the searches, then its sources read in parallel.
        It stops waiting at the deadline (or as soon as two publishers answer) and returns what it has."""
        st = {k: (set(v) if isinstance(v, set) else list(v) if isinstance(v, list) else v) for k, v in state[i].items()}
        rows: list[dict] = []
        if rnd == 0:                         # a connected data vendor answers first; the web is the check and the fallback
            vf, vnote = _vendor_figures(st["q"])
            if vnote:
                st["trail"].append(vnote)
            if vf and vf["url"] not in st["seen"]:
                st["seen"].add(vf["url"])
                st["found"].append(vf)
        qs = [] if time.time() > deadline else (st["given"] if rnd == 0 else []) + _sub_queries(
            st["q"], rnd, question, st["texts"], " ".join(st["tried"]))
        asked = {q.lower() for q in st["tried"]}
        qs = [q for q in dict.fromkeys(qs) if q.lower() not in asked]   # an earlier round's search gives the same rows
        for q, got in search_all(qs):
            st["tried"].append(q)
            if isinstance(got, WebError):
                note(f"Searched the web: {q}", [])
                st.setdefault("errors", []).append(str(got)[:120])
                st["trail"].append(f"{q} (no results: {str(got)[:60]})")
                continue
            note(f"Searched the web: {q}", [{"url": r["url"], "title": r.get("title", "")} for r in got[:20]])
            st["trail"].append(f"{q} ({len(got)} results from {len({_pub(r['url']) for r in got})} publishers)" + (" [follows the earlier results]" if rnd else ""))
            st["texts"] += [(r.get("title", "") + ". " + r.get("snippet", "")) for r in got]
            rows += got
        from meshpool_harness import open_data
        try:                                  # a macro sub-question: the World Bank and IMF series themselves, as cited sources
            if open_data.wants_series(st["q"]) or open_data.is_macro(st["q"]):
                for r in open_data.macro(st["q"], 6):
                    if r["url"] in st["seen"] or len(st["found"]) >= max_sources:
                        continue
                    st["seen"].add(r["url"])
                    try:
                        txt = open_data.render_series(r["url"])
                    except (WebError, ValueError, KeyError, IndexError, TypeError, AttributeError) as _e2:
                        txt = ""
                        st["trail"].append(f"series not read ({r['url'].split('/indicator/')[-1][:40]}): {str(_e2)[:90]}")
                    if txt:
                        st["found"].append({"url": r["url"], "title": r["title"], "passage": txt[:900], "date": "", "via": "data",
                                            "sha": _sha(txt), "at": _utc(), "pages": ""})
        except (WebError, ValueError, KeyError, IndexError, TypeError, AttributeError) as _e:
            swallowed(_e, "web.deep.macro")
            st["trail"].append(f"World Bank/IMF series unavailable: {str(_e)[:100]}")
        by_pub: dict[str, list[str]] = {}
        for r in rows:                         # one link per publisher first, so the sources are independent
            u = r["url"]
            host = urllib.parse.urlparse(u).netloc.lower()
            if u in st["seen"] or any(h in host for h in SKIP_HOSTS) or "wikipedia.org" in host:
                continue
            st["seen"].add(u)
            by_pub.setdefault(_pub(host), []).append(u)
        have = {_pub(f["url"]) for f in st["found"]}
        urls = [v[0] for p, v in by_pub.items() if p not in have] + [x for v in by_pub.values() for x in v[1:2]]
        if closed(st) or time.time() > deadline:
            return st
        ex = ThreadPoolExecutor(5)
        futs = {ex.submit(fetch, u): u for u in urls[:8]}
        terms = _terms(st["q"])
        if futs:
            note(f"Reading {len(futs)} sources from {len({_pub(u) for u in futs.values()})} publishers")
        order = {f: k for k, f in enumerate(futs)}
        pending, end = set(futs), time.time() + max(1.0, min(DEEP_READ_S, deadline - time.time()))
        try:
            while pending and time.time() < end:
                done, pending = _fwait(pending, timeout=max(0.0, end - time.time()), return_when=FIRST_COMPLETED)
                for f in sorted(done, key=order.get):
                    try:
                        page = f.result()
                    except WebError as e:
                        if "blocks automated" in str(e) or "HTTP 4" in str(e):
                            st["blocked"].append(futs[f])
                        continue
                    except Exception as _e:                      # noqa: BLE001 - a dead source is skipped
                        swallowed(_e, "web.deep")
                        continue
                    hit = _answered(st["q"], page.get("text") or "", terms)
                    if not hit and page.get("pdf_path") and os.path.exists(page["pdf_path"]):
                        try:                                      # a long report: the pages that match, wherever they are
                            hit = _answered(st["q"], pdf_read_best(page["pdf_path"], terms), terms)
                        except Exception as _e:                  # noqa: BLE001 - an unreadable PDF is skipped
                            swallowed(_e, "web.deep.pdf")
                    if not hit or len(st["found"]) >= max_sources:
                        continue
                    if any(_same_story(hit, g["passage"]) for g in st["found"]):
                        st["dups"] += 1                           # wire copy of a source already held: one source, not two
                        continue
                    st["found"].append({"url": page["url"], "title": page.get("title") or futs[f], "passage": hit,
                                        "date": (page.get("date") or "")[:10], "via": page.get("via", ""),
                                        "sha": _sha(page.get("text") or ""), "at": _utc(), "pages": _page_refs(hit)})
                    st["texts"].append(hit)
                if closed(st):                    # two publishers answer it: the pages still loading get a moment more
                    end = min(end, time.time() + DEEP_AFTER_CLOSED_S)
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        return st

    import contextvars
    for rnd in range(max_rounds):
        open_ = [i for i, st in state.items() if not closed(st)]
        if not open_ or time.time() > deadline:
            if open_ and rnd and _STOPPED not in notes:
                notes.append(_STOPPED)
            break
        # The open sub-questions are worked at the same time (EGX run, Dec 2026: one after another, five deep calls
        # took 14 minutes of a 25-minute turn). Each returns what it has at the deadline.
        ex = ThreadPoolExecutor(min(len(open_), DEEP_PARALLEL))
        futs = {ex.submit(contextvars.copy_context().run, work, i, rnd): i for i in open_}
        try:
            for f in as_completed(futs, timeout=max(1.0, deadline - time.time() + DEEP_GRACE_S)):
                try:
                    state[futs[f]] = f.result()
                except Exception as _e:                     # noqa: BLE001 - one sub-question's failure is not fatal
                    swallowed(_e, "web.deep.work")
        except (TimeoutError, _FutTimeout):
            notes.append(_STOPPED)
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
    ledger_id = _save_ledger(question, state)
    done = sum(1 for s_ in state.values() if closed(s_))
    out = [f"Deep research on: {question}",
           f"{done} of {len(subs)} sub-questions are corroborated by two independent publishers; "
           f"{sum(1 for s_ in state.values() if s_['found'])} have at least one answering source. "
           "Cite by number and link; where sources give different figures, say so. Use only figures printed below. "
           f"The app checks the final answer's figures against this ledger ({ledger_id})."]
    out.append("\nSearch trail")
    for st in state.values():
        for t in st["trail"]:
            out.append(f"- {t}" if t.startswith("Licensed data") else f"- Searched the web: {t}")
    n = 0
    for st in state.values():
        out.append(f"\n## {st['q']}")
        if not st["found"]:
            out.append(f"Not found after {len(st['tried'])} searches. Tried: " + "; ".join(st["tried"][:6]))
            if st["blocked"]:
                out.append("Pages that refused automated reading (open them with the browser tools or ask the user for the file): "
                           + ", ".join(st["blocked"][:4]))
            continue
        pubs = {_pub(f["url"]) for f in st["found"]}
        out.append(("Corroborated by " + f"{len(pubs)} independent publishers ({', '.join(sorted(pubs)[:6])})." if len(pubs) > 1
                    else "One publisher only (" + next(iter(pubs)) + "): not corroborated.")
                   + (f" {st['dups']} more were copies of the same text." if st["dups"] else ""))
        out.append("Facts, with dates and sources:")
        for f in st["found"]:
            n += 1
            f["n"] = n
            for sent in _sentences(f["passage"]):
                dm = _DATE.search(sent)
                out.append(f"- {sent}  [{n}, {_pub(f['url'])}" + (f", {dm.group(0)}" if dm else f", published {f['date']}" if f["date"] else "") + "]")
        out.append("Sources:")
        for f in st["found"]:
            out.append(f"[{f['n']}] {f['title']}\n{f['url']}" + (f"\npublished {f['date']}" if f["date"] else "")
                       + f"\nretrieved {f['at']} UTC, content sha {f['sha']}" + (f", {f['pages']}" if f["pages"] else "")
                       + ("\n(archived copy, may be older)" if f["via"] == "archive" else "") + f"\n{f['passage']}")
    return "\n".join(out + notes)
