"""Low-memory mode: the level comes from RAM (or MH_LOW_MEMORY), idle limits shrink with it, an explicit setting wins,
and meshpool's hidden browser is closed when idle and reopened on the page it was on."""
import threading
import time

import pytest

from meshpool_harness import browser_use as BU
from meshpool_harness import lowmem
from meshpool_harness.agent import browser_mcp_server as BS

GB = 1024 ** 3


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("MH_LOW_MEMORY", "MH_LO_IDLE_S", "MH_MCP_IDLE_S", "MH_BROWSER_IDLE_S", "MH_HARNESS_PARK_S",
              "MH_IDLE_CLOSE_S", "MH_BROWSER_LEAN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(lowmem, "_CACHE", [])
    monkeypatch.setattr(lowmem, "_setting", lambda n: __import__("os").environ.get(n, ""))


@pytest.mark.parametrize("ram,level", [(2 * GB, 2), (4 * GB, 2), (8 * GB, 1), (16 * GB, 0), (0, 0)])
def test_level_from_ram(monkeypatch, ram, level):
    monkeypatch.setattr(lowmem, "_total_ram", lambda: ram)
    assert lowmem.level() == level


def test_env_forces_level(monkeypatch):
    monkeypatch.setattr(lowmem, "_total_ram", lambda: 4 * GB)
    monkeypatch.setenv("MH_LOW_MEMORY", "0")
    assert lowmem.level() == 0
    monkeypatch.setenv("MH_LOW_MEMORY", "1")
    assert lowmem.level() == 1


def test_idle_scales_and_explicit_wins(monkeypatch):
    monkeypatch.setenv("MH_LOW_MEMORY", "1")
    assert lowmem.idle("MH_LO_IDLE_S", 120, floor=15) == 60
    monkeypatch.setenv("MH_LOW_MEMORY", "2")
    assert lowmem.idle("MH_LO_IDLE_S", 120, floor=15) == 30
    assert lowmem.idle("MH_LO_IDLE_S", 20, floor=15) == 15          # never below the floor
    monkeypatch.setenv("MH_LO_IDLE_S", "7")
    assert lowmem.idle("MH_LO_IDLE_S", 120) == 7                    # the user's value as it is
    monkeypatch.setenv("MH_BROWSER_IDLE_S", "0")
    assert lowmem.idle("MH_BROWSER_IDLE_S", 300) == 0               # 0 = never stays 0
    monkeypatch.setenv("MH_LOW_MEMORY", "0")
    monkeypatch.delenv("MH_LO_IDLE_S")
    assert lowmem.idle("MH_LO_IDLE_S", 120) == 120


def test_helpers_use_the_scaled_limits(monkeypatch):
    from meshpool_harness import lo_session, lo_shared
    from meshpool_harness.agent import mcp
    from meshpool_harness.harnesses import acp
    monkeypatch.setenv("MH_LOW_MEMORY", "2")
    assert lo_shared.idle_s() == 30 and lo_session.idle_s() == 30
    assert mcp.idle_seconds() == 20 and acp.park_after_s() == 30 and BS.browser_idle_s() == 75
    monkeypatch.setenv("MH_LOW_MEMORY", "0")
    assert lo_shared.idle_s() == 120 and mcp.idle_seconds() == 60 and acp.park_after_s() == 120
    assert BS.browser_idle_s() == 300


def test_lean_chromium_flags_only_when_low_and_hidden(monkeypatch):
    monkeypatch.setenv("MH_LOW_MEMORY", "1")
    assert "--disable-gpu" in BU.lean_args(True)
    assert BU.lean_args(False) == []                                # a window the user sees is left alone
    monkeypatch.setenv("MH_BROWSER_LEAN", "0")
    assert BU.lean_args(True) == []
    monkeypatch.delenv("MH_BROWSER_LEAN")
    monkeypatch.setenv("MH_LOW_MEMORY", "0")
    assert BU.lean_args(True) == []


class _Page:
    url = "https://example.com/a"

    def is_closed(self):
        return False


def _browser(monkeypatch, **attrs):
    monkeypatch.setattr(BU, "headless", lambda: True)
    b = BS.Browser()
    b.ctx, b.page, b.mode = object(), _Page(), "meshpool"
    for k, v in attrs.items():
        setattr(b, k, v)
    return b


def test_idle_browser_is_closed_and_remembers_its_page(monkeypatch):
    monkeypatch.setenv("MH_BROWSER_IDLE_S", "60")
    b = _browser(monkeypatch)
    closed = threading.Event()
    b.shutdown = closed.set
    b.last_used = time.time() - 61
    assert b._parkable() and b._next_wait() == 0.5
    b.park()
    assert closed.is_set() and b.resume_url == "https://example.com/a" and b.parked_after >= 60


@pytest.mark.parametrize("attrs", [{"cdp": object()}, {"profile": "signin"}, {"mode": "installed"}, {"render": object()}])
def test_other_browsers_are_never_parked(monkeypatch, attrs):
    assert not _browser(monkeypatch, **attrs)._parkable()


def test_headed_browser_is_not_parked(monkeypatch):
    b = _browser(monkeypatch)
    monkeypatch.setattr(BU, "headless", lambda: False)
    assert not b._parkable()


def test_idle_zero_means_never(monkeypatch):
    monkeypatch.setenv("MH_BROWSER_IDLE_S", "0")
    b = _browser(monkeypatch)
    assert b._next_wait() is None


def test_loop_parks_after_the_wait(monkeypatch):
    monkeypatch.setenv("MH_BROWSER_IDLE_S", "1")
    b = _browser(monkeypatch)
    done = threading.Event()
    b.shutdown = done.set
    b.run(lambda: None)                                             # one call; then nothing for a second
    assert done.wait(10), "the idle browser was not closed"
    assert b.resume_url == "https://example.com/a"
