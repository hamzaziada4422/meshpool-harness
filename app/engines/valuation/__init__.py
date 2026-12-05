"""Sourced, flagged DCF assumptions for meshpool's existing model tools (dcf_from_scanned and the model builders).

Not a separate tool or interface: engines/sheets/scanned.build_dcf calls research_assumptions(). This package depends on
nothing in engines/forge or engines/sheets; the sheets engine imports it, never the other way round, so it can be edited
on its own. Design: app/docs/dcf/DESIGN.md.
"""
from .engine import (ASSUMPTION_KEYS, Context, FetchRequest, Fetcher, ResearchEngine, register,  # noqa: F401
                     research_assumptions, to_dcf_inputs)
from .inputs import HistoricalStatements, history_evidence  # noqa: F401
from .records import (Assumption, AssumptionSet, CompanyProfile, Confidence, Figure, Flag, Severity,  # noqa: F401
                      SourceRef, Status)
from .registry import Registry, load as load_registry  # noqa: F401
from .rules import Yardsticks, check  # noqa: F401
from . import derive  # noqa: F401,E402  - registers the derivation rules and the edge-case router
