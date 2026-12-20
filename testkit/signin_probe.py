#!/usr/bin/env python3
"""Is Sign in with meshpool ready? Runs the app's own availability check (core/meshpool_signin.available) against
meshpool's staging and production sign-in services and prints what each is missing. Changes nothing.

    python3 testkit/signin_probe.py            # both
    python3 testkit/signin_probe.py prod       # one: prod or stg
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

GATEWAYS = {"stg": "https://llm.stg.meshpool.ai/v1", "prod": "https://llm.meshpool.ai/v1"}


def main(argv) -> int:
    for k in ("MH_MESHPOOL_SIGNIN", "MH_SIGNIN_AUTHORIZE_URL", "MH_SIGNIN_TOKEN_URL", "MH_SIGNIN_CLIENT_ID"):
        os.environ.pop(k, None)
    import tempfile

    from meshpool_harness.core import meshpool_signin as MS
    tmp = Path(tempfile.mkdtemp(prefix="signin-probe-"))
    MS._probe_file = lambda: tmp / "signin_probe.json"           # never write the user's cache from here
    bad = 0
    for name in (argv or ["stg", "prod"]):
        os.environ["MESHPOOL_BASE_URL"] = GATEWAYS[name]
        MS._PROBE.clear()
        auth = MS._default(MS.URL_NAMES["authorize"])
        ok = MS.available(timeout=10, force=True)
        print(f"{name:5} {auth}: {'ready' if ok else 'NOT ready: ' + (MS.probe_reason() or 'unknown')}")
        bad += not ok
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
