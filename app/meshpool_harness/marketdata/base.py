"""Shared types: what a vendor returns and how it is labelled."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

KINDS = ("fundamentals", "estimates", "prices", "comps", "transactions")


class VendorError(RuntimeError):
    """The vendor could not answer (not connected, refused, offline, no entitlement). The router moves on."""


class NotSupported(VendorError):
    """The vendor has no way to answer this kind of request."""


@dataclass
class Datum:
    """One figure: what, value, unit, the period it covers, and (set by the router) where it came from."""
    name: str
    value: float | str | None
    unit: str = ""
    period: str = ""
    as_of: str = ""
    note: str = ""


@dataclass
class Result:
    kind: str                       # one of KINDS
    ticker: str
    vendor: str                     # vendor id (vendors.VENDORS)
    source: str                     # label printed beside every figure: "S&P Capital IQ via Meshpool connector, 2026-12-08"
    rows: list[Datum] = field(default_factory=list)     # structured figures (Bloomberg)
    text: str = ""                  # the vendor's answer as text (MCP vendors answer in prose or JSON)
    retrieved: str = ""
    verified_schema: bool = False   # True only where the field names were checked against a real account

    def __post_init__(self):
        if not self.retrieved:
            self.retrieved = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    def to_dict(self) -> dict:
        return {"kind": self.kind, "ticker": self.ticker, "vendor": self.vendor, "source": self.source,
                "retrieved": self.retrieved, "text": self.text,
                "rows": [{"name": d.name, "value": d.value, "unit": d.unit, "period": d.period, "as_of": d.as_of,
                          "note": d.note, "source": self.source} for d in self.rows]}
