"""Licensed market-data connectors (S&P Capital IQ, FactSet, Bloomberg, LSEG, PitchBook, Daloopa, Morningstar).

One interface for the research, valuation, comps and deck engines (router.fetch) over whichever vendors the user has
connected with their own login. Nothing here stores vendor data: results live in memory for one session (CACHE_SECONDS)
and carry a source label that the engines print next to every figure.
"""
from meshpool_harness.marketdata.base import KINDS, Datum, NotSupported, Result, VendorError  # noqa: F401
from meshpool_harness.marketdata.router import connected, fetch, guidance, last_errors, source_ids, status  # noqa: F401
