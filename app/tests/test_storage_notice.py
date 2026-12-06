"""Audit 0.0.23, retention: the default keeps every chat, so a data folder grew to 4.7 GB with nothing said. When it
passes about 2 GB and nothing cleans it, the app asks once, offering Keep chat files for (Settings, Your data)."""
import json
import time

import pytest

from meshpool_harness import config as C
from meshpool_harness.ui import account_api as SV


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("MH_KEEP_DAYS", raising=False)
    monkeypatch.setenv("MH_SIZE_NOTICE_GB", "0.000001")             # about 1 KB, so a small folder passes it
    C.ensure_home()
    (C.home() / "runs").mkdir(exist_ok=True)
    (C.home() / "runs" / "big.bin").write_bytes(b"x" * 4096)
    return C.home()


def test_a_large_folder_is_measured_in_the_background_and_asked_about_once(home):
    assert SV.size_notice() is None                                  # not measured yet: no page waits for a measure
    st = SV.measure_size()
    assert st["bytes"] >= 4096
    n = SV.size_notice()
    assert n and n["bytes"] == st["bytes"] and n["folder"] == str(home)
    from meshpool_harness.ui import server as S
    assert S.get_settings()["storage_notice"] == n                    # the page gets it with the settings it loads
    SV.size_notice_seen()
    assert SV.size_notice() is None                                  # once, whatever the answer
    assert S.get_settings()["storage_notice"] is None


def test_no_prompt_when_chats_are_already_kept_for_a_while_or_the_folder_is_small(home, monkeypatch):
    SV.measure_size()
    monkeypatch.setenv("MH_KEEP_DAYS", "30")
    assert SV.size_notice() is None
    monkeypatch.setenv("MH_KEEP_DAYS", "0")
    monkeypatch.setenv("MH_SIZE_NOTICE_GB", "2")
    assert SV.size_notice() is None


def test_the_size_is_measured_at_most_once_a_day(home, monkeypatch):
    calls = []
    real = SV._du
    monkeypatch.setattr(SV, "_du", lambda p: calls.append(p) or real(p))
    now = time.time()
    SV.measure_size(now)
    SV.measure_size(now + 3600)
    assert len(calls) == 1
    SV.measure_size(now + 2 * 86400)
    assert len(calls) == 2
    assert json.loads((home / "storage-notice.json").read_text())["bytes"] >= 4096


def test_the_server_measures_on_start_and_takes_the_answer(home, monkeypatch):
    from meshpool_harness.ui import server as S
    import inspect
    assert "_measure_size" in inspect.getsource(S.prewarm)
    src = inspect.getsource(S.Handler)
    assert '"size_notice_seen"' in src
