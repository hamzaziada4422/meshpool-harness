"""Typed records of the valuation research engine. Every number the engine hands to a DCF carries where it came from
(source, URL, as-of date, retrieval date), how much to trust it, and a plain reason for the choice. An assumption that
is out of range or contradicts its evidence carries a flag; it is never silently used.

    fig = Figure(value=0.0423, unit="pct", source=SourceRef("damodaran_ctryprem", url=..., as_of="2026-01-05"),
                 confidence=Confidence.HIGH, retrieved="2026-12-05", note="mature market ERP")
    a = Assumption("equity_risk_premium", 0.0423, unit="pct", method="damodaran_implied",
                   reason="Damodaran's implied ERP for a mature market, January 2026", evidence=[fig])
    s = AssumptionSet(company=profile, assumptions={a.key: a})
    s.flagged()          # assumptions that need a human look
    s.to_dict()          # plain JSON, round-trips with AssumptionSet.from_dict

Nothing here touches the network or the workbook code, so the records import anywhere.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import asdict, dataclass, field
from enum import Enum

SCHEMA_VERSION = 1


class Confidence(str, Enum):
    HIGH = "high"            # a primary source, fresh; or two independent reliable sources that agree
    MEDIUM = "medium"        # one reliable alternate, or a primary source past its freshness window
    LOW = "low"              # an unlisted source, a stale alternate, or a convention with no evidence for this company
    NONE = "none"            # nothing usable was found

    @property
    def rank(self) -> int:
        return {"high": 3, "medium": 2, "low": 1, "none": 0}[self.value]


class Severity(str, Enum):
    INFO = "info"            # worth knowing, the value stands
    REVIEW = "review"        # a person should look before the number is used in a deliverable
    BLOCK = "block"          # the value must not be used as is (blocked source, impossible value)


class Status(str, Enum):
    PROPOSED = "proposed"    # derived by the engine, no flag above INFO
    FLAGGED = "flagged"      # derived, but at least one REVIEW or BLOCK flag
    USER = "user"            # given by the user; the engine still checks it and may flag it
    MISSING = "missing"      # nothing usable found; the DCF must ask, never guess


UNITS = ("pct", "ratio", "x", "num", "currency_m", "days", "years", "text")


def _iso(d) -> str:
    if d is None or d == "":
        return ""
    if isinstance(d, (_dt.date, _dt.datetime)):
        return d.isoformat()[:10]
    s = str(d).strip()
    _dt.date.fromisoformat(s[:10])          # raises on a malformed date: provenance dates must be real dates
    return s[:10]


@dataclass(frozen=True)
class SourceRef:
    """Where a figure came from. source_id is a key of the source registry (sources.yaml), or one of the reserved ids
    'statements' (the company's own statements as read), 'user' (typed by the user), 'derived' (computed by the
    engine from other figures), 'unlisted' (a URL on no list: low confidence)."""
    source_id: str
    url: str = ""
    title: str = ""
    publisher: str = ""
    as_of: str = ""          # the date the data describes (a yield's date, a filing's period end, a dataset edition)
    page: str = ""           # page, table or series id inside the source
    tier: int = 0            # 1 primary, 2 reliable alternate, 3 unlisted; 0 when not graded yet

    def __post_init__(self):
        if not self.source_id or not str(self.source_id).strip():
            raise ValueError("a SourceRef needs a source_id")
        object.__setattr__(self, "as_of", _iso(self.as_of))


RESERVED_SOURCES = ("statements", "user", "derived", "unlisted", "convention")


@dataclass
class Figure:
    """One fetched or computed number with its provenance."""
    value: float | str | None
    unit: str
    source: SourceRef
    confidence: Confidence = Confidence.LOW
    retrieved: str = ""      # when the engine read it
    note: str = ""           # what the number is, in plain words ("10-year SAR sukuk yield")
    inputs: tuple = ()       # for derived figures: the figures it was computed from

    def __post_init__(self):
        if self.unit not in UNITS:
            raise ValueError(f"unknown unit {self.unit!r}; one of {UNITS}")
        if isinstance(self.value, float) and not math.isfinite(self.value):
            raise ValueError("a Figure value must be finite")
        self.retrieved = _iso(self.retrieved)
        self.confidence = Confidence(self.confidence)

    def age_days(self, today: _dt.date) -> int | None:
        """Days between the figure's as-of date and today, or None when the source gave no date."""
        if not self.source.as_of:
            return None
        return (today - _dt.date.fromisoformat(self.source.as_of)).days


@dataclass
class Flag:
    code: str                # stable id, e.g. "tg_above_gdp", "capex_below_da", "blocked_source", "stale"
    severity: Severity
    message: str             # one plain sentence with the numbers
    key: str = ""            # the assumption it concerns
    evidence: tuple = ()     # short references to the figures that show the problem

    def __post_init__(self):
        self.severity = Severity(self.severity)
        if not self.message:
            raise ValueError("a Flag needs a message")


@dataclass
class Assumption:
    """One DCF input. value is a number, or a list of numbers for a per-year path (revenue growth by forecast year,
    margin ramp). reason is a sentence a reviewer can check: what was chosen and why."""
    key: str
    value: float | list | None
    unit: str = "pct"
    method: str = ""         # how it was set: "fade_to_gdp", "peer_median", "history_median", "statutory", ...
    reason: str = ""
    evidence: list = field(default_factory=list)       # Figures
    confidence: Confidence = Confidence.LOW
    status: Status = Status.PROPOSED
    flags: list = field(default_factory=list)          # Flags
    low: float | None = None                           # plausible range, for scenarios and the sensitivity grid
    high: float | None = None

    def __post_init__(self):
        self.status = Status(self.status)
        self.confidence = Confidence(self.confidence)
        if self.unit not in UNITS:
            raise ValueError(f"unknown unit {self.unit!r}")
        if self.status == Status.MISSING:
            if self.value is not None:
                raise ValueError(f"{self.key}: a missing assumption has no value")
            self.confidence = Confidence.NONE
            return
        if self.value is None:
            raise ValueError(f"{self.key}: only a missing assumption may have no value")
        vals = self.value if isinstance(self.value, list) else [self.value]
        if not vals or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in vals):
            raise ValueError(f"{self.key}: values must be finite numbers")
        if not self.reason.strip():
            raise ValueError(f"{self.key}: every assumption needs a reason")
        if self.status != Status.USER and not self.evidence and self.method != "convention":
            raise ValueError(f"{self.key}: an engine assumption needs evidence (or method='convention')")
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError(f"{self.key}: low is above high")

    def flag(self, code: str, severity, message: str, evidence: tuple = ()) -> Flag:
        f = Flag(code, Severity(severity), message, self.key, evidence)
        self.flags.append(f)
        if f.severity in (Severity.REVIEW, Severity.BLOCK) and self.status == Status.PROPOSED:
            self.status = Status.FLAGGED
        return f

    @property
    def blocked(self) -> bool:
        return any(f.severity == Severity.BLOCK for f in self.flags)

    @property
    def path(self) -> list:
        """The value as a list (a flat assumption repeated once)."""
        if self.value is None:
            return []
        return list(self.value) if isinstance(self.value, list) else [self.value]

    def at(self, i: int) -> float | None:
        """The value for forecast year i (0-based); a flat value, or the path held at its last point."""
        p = self.path
        return p[min(i, len(p) - 1)] if p else None


@dataclass
class CompanyProfile:
    name: str
    country: str = ""            # ISO 3166 alpha-2 where known ("EG", "SA"), or the name
    currency: str = ""           # ISO 4217 reporting currency
    ticker: str = ""
    exchange: str = ""           # "EGX", "TADAWUL", "NYSE", ...
    industry: str = ""           # free text; mapped to a Damodaran industry by the engine
    fiscal_year_end: str = ""    # "12-31"
    valuation_date: str = ""
    revenue_mix: dict = field(default_factory=dict)   # {country: share of revenue}; weights the country risk premium

    def __post_init__(self):
        if not self.name.strip():
            raise ValueError("a company needs a name")
        self.currency = self.currency.upper()
        self.valuation_date = _iso(self.valuation_date)


@dataclass
class AssumptionSet:
    """Everything the DCF needs, each value with provenance. keys follow ASSUMPTION_KEYS in engine.py."""
    company: CompanyProfile
    assumptions: dict = field(default_factory=dict)    # key -> Assumption
    flags: list = field(default_factory=list)          # flags that concern the set as a whole (cross-checks)
    created: str = ""
    registry_version: str = ""
    route: dict = field(default_factory=dict)          # edge-case routing: {"path": "fcff" | "financial" | ..., "why": ...}
    unavailable: list = field(default_factory=list)    # [input, source, reason] for sources that could not be read
    checks: dict = field(default_factory=dict)         # internal cross-checks (e.g. FCFF against excess return)
    schema_version: int = SCHEMA_VERSION

    def __getitem__(self, key: str) -> Assumption:
        return self.assumptions[key]

    def get(self, key: str) -> Assumption | None:
        return self.assumptions.get(key)

    def add(self, a: Assumption) -> Assumption:
        self.assumptions[a.key] = a
        return a

    def all_flags(self) -> list:
        return list(self.flags) + [f for a in self.assumptions.values() for f in a.flags]

    def flagged(self) -> list:
        return [a for a in self.assumptions.values() if a.status == Status.FLAGGED or a.blocked]

    def missing(self) -> list:
        return [k for k, a in self.assumptions.items() if a.status == Status.MISSING]

    def values(self) -> dict:
        """key -> value for the assumptions that may be used (not missing, not blocked). The DCF adapter reads this."""
        return {k: a.value for k, a in self.assumptions.items() if a.status != Status.MISSING and not a.blocked}

    # ---- JSON
    def to_dict(self) -> dict:
        return _plain(asdict(self))

    @classmethod
    def from_dict(cls, d: dict) -> "AssumptionSet":
        if int(d.get("schema_version", 0)) != SCHEMA_VERSION:
            raise ValueError(f"assumption set schema {d.get('schema_version')} is not {SCHEMA_VERSION}")
        out = cls(company=CompanyProfile(**d["company"]), created=d.get("created", ""),
                  registry_version=d.get("registry_version", ""), route=dict(d.get("route") or {}),
                  unavailable=[list(u) for u in d.get("unavailable") or []], checks=dict(d.get("checks") or {}))
        out.flags = [_flag(f) for f in d.get("flags", [])]
        for k, a in (d.get("assumptions") or {}).items():
            out.assumptions[k] = Assumption(
                key=a["key"], value=a["value"], unit=a["unit"], method=a.get("method", ""), reason=a.get("reason", ""),
                evidence=[_figure(f) for f in a.get("evidence", [])], confidence=a.get("confidence", "low"),
                status=a.get("status", "proposed"), flags=[_flag(f) for f in a.get("flags", [])],
                low=a.get("low"), high=a.get("high"))
        return out


def _plain(x):
    if isinstance(x, Enum):
        return x.value
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def _flag(d: dict) -> Flag:
    return Flag(d["code"], d["severity"], d["message"], d.get("key", ""), tuple(d.get("evidence", ())))


def _figure(d: dict) -> Figure:
    return Figure(value=d["value"], unit=d["unit"], source=SourceRef(**d["source"]), confidence=d.get("confidence", "low"),
                  retrieved=d.get("retrieved", ""), note=d.get("note", ""),
                  inputs=tuple(_figure(i) for i in d.get("inputs", ())))
