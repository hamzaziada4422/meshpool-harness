"""Reading a server's certificate (the missing-intermediate retry) works once truststore has replaced ssl.SSLContext.
ssl's own verify_mode setter calls super(SSLContext, SSLContext), which then names truststore's class, and recursed
until RecursionError on ssl's own context (EGX name-only real-model run: every fetch of a site that leaves out an
intermediate certificate failed)."""
import os
import ssl
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from meshpool_harness import web  # noqa: E402
from meshpool_harness.core import http as H  # noqa: E402

truststore = pytest.importorskip("truststore")


@pytest.fixture
def system_trust(monkeypatch):
    monkeypatch.delenv("MESHPOOL_SYSTEM_TRUST", raising=False)
    was = ssl.SSLContext
    try:
        if not H.use_system_trust():
            pytest.skip("truststore could not be put in place here")
        yield
    finally:
        try:
            truststore.extract_from_ssl()
        except Exception:  # noqa: BLE001, S110 - already out: ssl.SSLContext is put back below
            pass
        ssl.SSLContext = was
        H._TRUST.update(on=False, error="")


def test_the_plain_setter_recurses_under_truststore(system_trust):
    c = H._PLAIN_SSLCONTEXT(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname = False
    with pytest.raises(RecursionError):
        c.verify_mode = ssl.CERT_NONE


def test_the_probe_context_is_built_under_truststore(system_trust):
    c = web._probe_context()
    assert type(c) is H._PLAIN_SSLCONTEXT and c.verify_mode == ssl.CERT_NONE and c.check_hostname is False


def test_the_office_panel_listener_context_is_built_under_truststore(system_trust):
    c = H.server_context(minimum_version=ssl.TLSVersion.TLSv1_2)
    assert type(c) is H._PLAIN_SSLCONTEXT and c.minimum_version == ssl.TLSVersion.TLSv1_2
