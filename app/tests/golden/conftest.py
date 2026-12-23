import json
import os
import sys
from pathlib import Path

import pytest

REMOTE_NAME = "api.golden-replay.test"

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "proj"
    p.mkdir()
    return p


@pytest.fixture
def incident_log(tmp_path, monkeypatch):
    """Incidents on, in a file of this test's own; read back with .rows()."""
    from meshpool_harness import incidents as IN
    p = tmp_path / "incidents.jsonl"
    monkeypatch.setenv("MH_INCIDENTS", str(p))
    IN.reset()

    class Log:
        def rows(self):
            return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []
    yield Log()
    IN.reset()


@pytest.fixture
def model(tmp_path, monkeypatch):
    """Make a replay model the app's endpoint: model(*steps) starts it and points the app at it."""
    from tests.golden.replay import Replay
    made = []

    def make(*steps, repeat_last=True, outage=0):
        r = Replay(list(steps), repeat_last=repeat_last, outage=outage)
        made.append(r)
        # The app treats a loopback endpoint as a local model server (Ollama): no outage waiting, no retries. A user's
        # model is remote, so the replay answers on a remote-looking name that resolves to this machine.
        import socket
        real = socket.getaddrinfo

        def resolve(host, *a, **k):
            return real("127.0.0.1" if host == REMOTE_NAME else host, *a, **k)
        monkeypatch.setattr(socket, "getaddrinfo", resolve)
        # The shell may set a proxy (a company network, testkit/no_paid_calls.sh): only this name goes round it. The
        # proxy itself stays, because it is what keeps a test from a paid model.
        around = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
        for k in ("NO_PROXY", "no_proxy"):
            monkeypatch.setenv(k, ",".join(x for x in (around, REMOTE_NAME) if x))
        monkeypatch.setenv("MESHPOOL_BASE_URL", r.base.replace("127.0.0.1", REMOTE_NAME))
        monkeypatch.setenv("MESHPOOL_API_KEY", "sk-golden-replay-key")
        monkeypatch.setenv("MH_MODEL", "deepseek-v4.1-flash")
        monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
        from meshpool_harness.agent import core as _core
        monkeypatch.setattr(_core.Agent, "_probe", lambda self, base, key, model_: _core._probe_once(base, key, model_))   # the real health check (tests/conftest.py stubs it)
        from meshpool_harness.core import gateway as _gw
        monkeypatch.setattr(_gw, "BACKOFF_S", 0.05)         # the wait between health checks in an outage
        monkeypatch.setattr(_gw, "PROBE_REUSE_S", 0.0)
        monkeypatch.setenv("MH_RECOVER_MIN", "1")           # a chat waits out an outage, as in use (tests/conftest.py sets 0)
        real_sleep = _core.Agent._sleep
        monkeypatch.setattr(_core.Agent, "_sleep", lambda self, s: real_sleep(self, min(float(s), 0.02)))   # backoffs: logic kept, minutes cut
        monkeypatch.setenv("MH_AGENT_FIRST_BYTE_S", "20")
        monkeypatch.setenv("MH_AGENT_IDLE_S", "20")
        return r
    yield make
    for r in made:
        r.close()


@pytest.fixture(autouse=True)
def _golden_env(monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")        # the suite's LibreOffice, as the whole suite runs


def pytest_collection_modifyitems(config, items):
    for it in items:
        if "tests/golden/" in str(it.fspath).replace("\\", "/"):
            it.add_marker(pytest.mark.golden)
