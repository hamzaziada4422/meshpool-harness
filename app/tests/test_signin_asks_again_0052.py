"""Pressing Sign in asks meshpool's sign-in service again when the answer kept from earlier was no: sign-in switched on
a minute ago must work now, not in a quarter of an hour. No network: the service's answer is made up."""
import pytest

from meshpool_harness.core import meshpool_signin as MS
from tests.test_provider_setup import home  # noqa: F401  (fixture)


@pytest.fixture
def service(home, monkeypatch):  # noqa: F811
    for n in (MS.FLAG, MS.CLIENT_NAME, *MS.URL_NAMES.values(), "MESHPOOL_BASE_URL"):
        monkeypatch.delenv(n, raising=False)
    MS._PROBE.clear()
    said = {"ok": False, "asked": 0}

    def ask(*a, **k):
        said["asked"] += 1
        return said["ok"], "" if said["ok"] else "the service does not offer the meshpool.api_key scope"
    monkeypatch.setattr(MS, "_ask_service", ask)
    yield said
    MS._PROBE.clear()


@pytest.mark.parametrize("restarted", [False, True])
def test_sign_in_works_as_soon_as_the_service_is_switched_on(service, restarted):
    assert not MS.available()                       # the start-up check: not switched on yet, and kept
    with pytest.raises(MS.SigninError, match="not switched on"):
        MS.check_ready()
    service["ok"] = True
    if restarted:
        MS._PROBE.clear()                           # the kept answer is in the data folder too
    MS.check_ready()


def test_a_yes_is_not_asked_again(service):
    service["ok"] = True
    MS.check_ready()
    MS.check_ready()
    assert service["asked"] == 1
