"""Pages whose certificate does not verify on the first try (EGX real-model run, Dec 11: fetch_url failed on
www.orientalweavers.com with CERTIFICATE_VERIFY_FAILED, "Hostname mismatch": that name serves a certificate for
dropbuy.shop.orientalweavers.com while orientalweavers.com has a valid one). The fetcher tries what a browser would,
and every retry is fully verified: the www / no-www twin, and an intermediate the server left out, downloaded from the
address in its certificate. Local servers only, no internet."""
import datetime as dt
import http.server
import ipaddress
import ssl
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import web as W  # noqa: E402

x509 = pytest.importorskip("cryptography.x509")
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID  # noqa: E402


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(cn, key, issuer_cn, issuer_key, ca, aia=None, san=False):
    now = dt.datetime.now(dt.timezone.utc)
    b = (x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(_name(issuer_cn)).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
         .not_valid_after(now + dt.timedelta(days=30))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ca:
        b = b.add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                          crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
    else:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                         x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                            critical=False)
        b = b.add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False)
    if aia:
        b = b.add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(
            AuthorityInformationAccessOID.CA_ISSUERS, x509.UniformResourceIdentifier(aia))]), critical=False)
    return b.sign(issuer_key, hashes.SHA256())


def _pem(c):
    return c.public_bytes(serialization.Encoding.PEM).decode()


class _Quiet(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass


def _serve(handler, tls_ctx=None):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.handle_error = lambda *a: None             # a refused handshake is the point of some tests
    if tls_ctx is not None:
        srv.socket = tls_ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture
def pki(tmp_path, monkeypatch):
    """A trusted root, an intermediate published over HTTP, and an HTTPS server that sends only its own certificate."""
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_ALLOW_PRIVATE_FETCH", "1")
    monkeypatch.setattr(W, "_AIA_CACHE", {})
    rk, ik, lk, ek = (ec.generate_private_key(ec.SECP256R1()) for _ in range(4))
    root = _cert("Test Root", rk, "Test Root", rk, ca=True)
    store = {}

    class Issuers(_Quiet):
        def do_GET(self):
            body = store.get(self.path, b"")
            self.send_response(200 if body else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    pub = _serve(Issuers)
    base = f"http://127.0.0.1:{pub.server_address[1]}"
    inter = _cert("Test Intermediate", ik, "Test Root", rk, ca=True, aia=base + "/root.cer")
    store["/int.cer"] = inter.public_bytes(serialization.Encoding.DER)
    store["/root.cer"] = root.public_bytes(serialization.Encoding.DER)
    rogue_root = _cert("Rogue Root", ek, "Rogue Root", ek, ca=True)
    store["/rogue.cer"] = rogue_root.public_bytes(serialization.Encoding.DER)

    def https(leaf):
        (tmp_path / "leaf.pem").write_text(_pem(leaf))
        (tmp_path / "leaf.key").write_bytes(lk.private_bytes(serialization.Encoding.PEM,
                                                             serialization.PrivateFormat.PKCS8,
                                                             serialization.NoEncryption()))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(tmp_path / "leaf.pem", tmp_path / "leaf.key")      # the leaf alone: no intermediate

        class Page(_Quiet):
            def do_GET(self):
                body = b"<html><body><p>Investor relations</p></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        srv = _serve(Page, ctx)
        servers.append(srv)
        return f"https://127.0.0.1:{srv.server_address[1]}/ir"

    def trusting_root():
        c = ssl.create_default_context(cadata=_pem(root))
        return c
    monkeypatch.setattr(ssl, "_create_default_https_context", trusting_root)
    monkeypatch.setattr(W, "_base_tls_context", trusting_root)
    servers = [pub]
    yield {"https": https, "base": base, "ik": ik, "rk": rk, "lk": lk, "ek": ek}
    for s_ in servers:
        s_.shutdown()


def test_a_server_that_leaves_out_its_intermediate_is_read_after_fetching_it(pki):
    leaf = _cert("localhost", pki["lk"], "Test Intermediate", pki["ik"], ca=False, aia=pki["base"] + "/int.cer")
    url = pki["https"](leaf)
    with pytest.raises(W._TLSVerifyFailed):        # as the server sends it, the chain does not verify
        W._get_once(url, timeout=10, public_only=True)
    st, _h, body, _f = W._get(url, timeout=10, public_only=True)
    assert st == 200 and b"Investor relations" in body
    assert "BEGIN CERTIFICATE" in next(iter(W._AIA_CACHE.values()))     # fetched once, kept for the host


def test_a_downloaded_root_is_never_trusted(pki):
    # a leaf from a root nobody trusts, pointing at that root: the download must not make it trusted
    leaf = _cert("localhost", pki["lk"], "Rogue Root", pki["ek"], ca=False, aia=pki["base"] + "/rogue.cer")
    url = pki["https"](leaf)
    with pytest.raises(W.WebError, match="CERTIFICATE_VERIFY_FAILED"):
        W._get(url, timeout=10, public_only=True)


def test_an_intermediate_from_an_untrusted_root_does_not_verify(pki, monkeypatch):
    bad_inter = _cert("Test Intermediate", pki["ik"], "Rogue Root", pki["ek"], ca=True)   # chains to the rogue root
    leaf = _cert("localhost", pki["lk"], "Test Intermediate", pki["ik"], ca=False, aia=pki["base"] + "/bad.cer")
    url = pki["https"](leaf)
    orig = W._get_once

    def get_once(u, *a, **k):
        if u.endswith("/bad.cer"):
            return 200, {}, bad_inter.public_bytes(serialization.Encoding.DER), u
        return orig(u, *a, **k)
    monkeypatch.setattr(W, "_get_once", get_once)
    with pytest.raises(W.WebError, match="still did not verify"):
        W._get(url, timeout=10, public_only=True)


def test_a_name_mismatch_on_www_reads_the_twin_with_its_own_verified_certificate(monkeypatch):
    tried = []

    def get_once(url, data=None, headers=None, timeout=20, limit=0, public_only=False, context=None):
        tried.append(url)
        if url.startswith("https://www."):
            raise W._TLSVerifyFailed("could not reach www.orientalweavers.com: [SSL: CERTIFICATE_VERIFY_FAILED] "
                                     "certificate verify failed: Hostname mismatch", 62, "www.orientalweavers.com", 443)
        return 200, {"content-type": "text/html"}, b"<p>ok</p>", url
    monkeypatch.setattr(W, "_get_once", get_once)
    st, _h, body, final = W._get("https://www.orientalweavers.com/investor-relations/", public_only=True)
    assert st == 200 and final == "https://orientalweavers.com/investor-relations/"
    assert tried == ["https://www.orientalweavers.com/investor-relations/",
                     "https://orientalweavers.com/investor-relations/"]
    assert W._sibling("https://orientalweavers.com:8443/a?b=1") == "https://www.orientalweavers.com:8443/a?b=1"
    assert W._sibling("https://127.0.0.1/x") == "" and W._sibling("https://localhost/x") == ""


def test_a_mismatch_with_no_working_twin_says_the_site_is_at_fault(monkeypatch):
    def get_once(url, *a, **k):
        raise W._TLSVerifyFailed("could not reach host: [SSL: CERTIFICATE_VERIFY_FAILED] Hostname mismatch", 62,
                                 "x", 443)
    monkeypatch.setattr(W, "_get_once", get_once)
    with pytest.raises(W.WebError, match="fault on the site"):
        W._get("https://www.example.com/")
