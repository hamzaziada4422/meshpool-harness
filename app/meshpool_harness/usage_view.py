"""The usage numbers every front end shows. Nothing is counted or priced here: the totals, the per-model and per-chat
rows and every cost come from core/usage.py (the one ledger, through workbench.usage), the per-day rows from the same
ledger, and the key's own spend from the provider. The app's /api/usage and /api/spend routes and `meshpool usage`
call `summary`."""
from __future__ import annotations

from concurrent.futures import TimeoutError
from time import monotonic


def summary(days: int = 30, since: float = 0.0, fresh: bool = False, parts=("usage", "days", "key")) -> dict:
    from meshpool_harness.ui import account_api as SV
    from meshpool_harness.ui import workbench as W
    out, pair = {}, SV._pair() if "key" in parts else None      # one account for the whole page, also when it changes meanwhile
    if "usage" in parts:
        out["usage"] = W.usage(since)
    if "days" in parts:
        out["days"] = SV.usage_by_day(days)
    if "key" in parts:
        start = monotonic()
        out["key"] = SV.key_spend(fresh, pair) if SV._pair() == pair else {}
        # After the credit: a service that answers one request at a time would let the free reads wait for the days.
        billed = SV.start_billed_days(pair) if pair and SV._pair() == pair else None
        rows = []
        if billed is not None:
            try:
                rows = billed.result(timeout=max(0, start + 2 - monotonic()))
            except TimeoutError:                          # late: kept for the next look at the page
                pass
        if SV._pair() != pair:                            # another account since: no figure of the one before, and no new
            out["key"] = {"available": False, "spent": None, "budget": None}       # read that nobody opened a page for
        elif rows:                                        # a copy: key_spend keeps its answer
            out["key"] = {**out["key"], "billed": rows}
    return out
