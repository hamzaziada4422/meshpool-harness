"""One line in the debug log for an error the app deliberately carries on after.

Many steps (styling a chart, saving a copy, running a check) must never stop the work when they fail, so they catch the
error and go on. Before this, nothing recorded that it happened. swallowed(exc, where) writes one line to stderr, which is
the app log, but only when MH_DEBUG=1. It never shows anything to the user, never raises, and runs the text through the
app's secret remover, so a key in an error message does not reach the log."""
from __future__ import annotations

import os
import sys

_MAX = 300


def enabled() -> bool:
    return os.environ.get("MH_DEBUG") == "1"


def swallowed(exc: BaseException, where: str, *, key: str = "") -> None:
    """Record that `exc` was caught and ignored at `where` (a short name such as "forge.render.chart_style")."""
    try:
        if not enabled():
            return
        from meshpool_harness.redact import redact
        msg = f"{type(exc).__name__}: {exc}"
        if key:
            from meshpool_harness.core.endpoint import redact_key
            msg = redact_key(msg, key)
        msg = redact(msg)
        msg = " ".join(msg.split())[:_MAX]
        sys.stderr.write(f"[swallowed] {where}: {msg}\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 - the log line must never be the thing that fails
        return
