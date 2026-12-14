"""The DCF engine's research switches (MH_VALUATION_LIVE, ANALYST, AUTOPILOT, REVIEW, GUIDANCE, TARGETS), with an
override that holds for one build only.

One office server serves every chat. A crashed DCF build is retried once with the live research steps off; that retry
used to set the switches in os.environ, so for its whole length every other chat's DCF build in the same process ran
with research off too (FAILURE_MODES_0032 X14). The retry now turns them off in its own context:

    with knobs.off(*knobs.SAFE):
        build()                                   # only this call (its thread) sees research off

    knobs.on("MH_VALUATION_LIVE")                 # False when this context turned it off, else the environment's value

A context variable is per thread (and per asyncio task), so builds running at the same time in other threads keep the
environment's settings.
"""
from __future__ import annotations

import contextlib
import contextvars
import os

SAFE = tuple("MH_VALUATION_" + k for k in ("LIVE", "ANALYST", "AUTOPILOT", "REVIEW", "GUIDANCE", "TARGETS"))

_OFF: contextvars.ContextVar = contextvars.ContextVar("valuation_knobs_off", default=frozenset())


def on(name: str) -> bool:
    """The switch is on: not turned off for this build, and not set to 0 in the environment."""
    return name not in _OFF.get() and os.environ.get(name, "1") != "0"


def overridden() -> bool:
    """This context already runs with some switches turned off (the safe retry is under way)."""
    return bool(_OFF.get())


@contextlib.contextmanager
def off(*names: str):
    token = _OFF.set(_OFF.get() | frozenset(names))
    try:
        yield
    finally:
        _OFF.reset(token)
