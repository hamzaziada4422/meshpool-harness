"""The desktop server's idle watchdog (A5): it quits after MH_IDLE_EXIT_S without a /api/ping only when the page is a
browser tab. In the app's own window it never quits by itself: WKWebView throttles a hidden window's timers, so the
pings stop while the window is still open (the app quit on its own after 20 minutes in the background)."""
from __future__ import annotations

import time

import pytest

from meshpool_harness.ui import server as S


class _Stop(Exception):
    pass


def _run(monkeypatch, native: bool, rounds: int, idle_s: float = 60) -> list:
    quits, n = [], [0]

    def sleep(_s):
        n[0] += 1
        if n[0] > rounds:
            raise _Stop
    monkeypatch.setattr(S.time, "sleep", sleep)
    monkeypatch.setattr(S, "_busy", lambda: False)
    monkeypatch.setattr(S, "_shutdown", lambda: quits.append(time.time()))
    monkeypatch.setattr(S, "NATIVE", [native])
    monkeypatch.setattr(S, "LAST_PING", [time.time() - 3 * 3600])      # no ping for three hours
    try:
        S._watchdog(idle_s)
    except _Stop:
        pass
    return quits


def test_the_apps_own_window_never_quits_for_missing_pings(monkeypatch):
    assert _run(monkeypatch, native=True, rounds=20) == []


def test_a_browser_tab_still_quits_when_its_pings_stop(monkeypatch):
    assert len(_run(monkeypatch, native=False, rounds=5)) == 1


def test_the_idle_time_starts_when_the_window_falls_back_to_a_browser(monkeypatch):
    """desktop.run sets NATIVE False when the window could not open and a browser tab takes over: the idle time is
    counted from then, not from the last ping the window never sent."""
    quits, n = [], [0]
    native = [True]

    def sleep(_s):
        n[0] += 1
        if n[0] == 3:
            native[0] = False                      # the fallback
        if n[0] > 4:
            raise _Stop
    monkeypatch.setattr(S.time, "sleep", sleep)
    monkeypatch.setattr(S, "_busy", lambda: False)
    monkeypatch.setattr(S, "_shutdown", lambda: quits.append(1))
    monkeypatch.setattr(S, "NATIVE", native)
    monkeypatch.setattr(S, "LAST_PING", [time.time() - 3 * 3600])
    with pytest.raises(_Stop):
        S._watchdog(600)
    assert quits == []
