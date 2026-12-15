"""meshpool's reference terminal growth for a currency: a benchmark, not an imposed rate (owner, 15 Dec 2026: "keep
terminal growth a judgement with sensitivity").

The modeller chooses terminal growth and argues it; the workbook shows the WACC x terminal growth grid around it; the
MD rubric (dcf_substance._terminal_growth, M42) asks for the reason and the grid, and flags a rate far from this
reference so the Cover says why. The reference itself is deterministic:

- Cash flows in a developed-market currency (USD, EUR, GBP, JPY, ...), whatever the company's country: 2.5%; most
  developed-market models sit between 2.0% and 3.0%.
- Cash flows in an emerging-market local currency (EGP, SAR, INR, ...): long-run nominal GDP growth of that currency's
  country (IMF WEO, the table the research engine already ships), at most 5%, and at least one point below the
  discount rate. No GDP figure for the country: 5% (still one point below the discount rate), and the reason says so.
"""
from __future__ import annotations

DM_DEFAULT = 0.025          # developed markets: long-run inflation near 2% plus thin real growth
DM_LOW, DM_HIGH = 0.02, 0.03
EM_CAP = 0.05               # emerging markets in local currency: never above this, whatever GDP growth says
EM_GAP = 0.01               # and at least this far below the discount rate
TOLERANCE = 0.0005          # a workbook value within 0.05 points of the rule is the rule (rounding on the Inputs tab)

# currencies whose cash flows take the developed-market rule
DM_CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "SEK", "NOK", "DKK", "SGD", "ISK", "HKD"}


def _pc(x: float) -> str:
    return f"{x * 100:.1f}%"


def _country_row(currency: str, country: str):
    """(country name, IMF row) whose currency the cash flows are in; (name, None) when the table has no row."""
    try:
        from .fetchers import imf
        rows = imf()["rows"]
    except Exception:  # noqa: BLE001 - no table: the rule falls back to its cap and says so
        rows = {}
    cur = (currency or "").upper()
    for name, r in rows.items():
        if cur and r.get("currency") == cur:
            return name, r
    c = (country or "").strip().lower()
    if c and not cur:
        try:
            from .registry import country_code
            from .fetchers import COUNTRY_NAMES
            c = COUNTRY_NAMES.get(country_code(c), c).lower()
        except Exception as e:  # noqa: BLE001 - the name as given
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "terminal_rule.country_name")
        if c in rows:
            return c, rows[c]
    return (c or cur), None


def _local_currency(country: str) -> str:
    try:
        from .fetchers import imf, COUNTRY_NAMES
        from .registry import country_code
        rows = imf()["rows"]
        r = rows.get(COUNTRY_NAMES.get(country_code(country or ""), country or "").lower()) or rows.get((country or "").lower())
        return (r or {}).get("currency", "")
    except Exception:  # noqa: BLE001 - unknown: treated as given
        return ""


def rule(currency: str = "", country: str = "", discount_rate: float | None = None) -> dict:
    """{"value", "reason", "market" ("developed" | "emerging"), "currency", "nominal_gdp" (or None), "cap"}.
    currency is the currency of the cash flows (the model's); with none, the company country's own currency."""
    cur = (currency or "").upper().strip() or _local_currency(country)
    if not cur or cur in DM_CURRENCIES:
        v = DM_DEFAULT
        why = (f"{cur or 'a developed-market currency'} cash flows: meshpool's developed-market reference of {_pc(v)} "
               f"(long-run inflation near 2% plus thin real growth; most developed-market models sit between "
               f"{_pc(DM_LOW)} and {_pc(DM_HIGH)})")
        return {"value": v, "reason": why + ".", "market": "developed", "currency": cur or "", "nominal_gdp": None,
                "cap": DM_HIGH}
    name, row = _country_row(cur, country)
    ng = None
    if row and row.get("real_growth") is not None and row.get("inflation") is not None:
        ng = round((1 + float(row["real_growth"])) * (1 + float(row["inflation"])) - 1, 4)
    v, parts = EM_CAP, [f"the {_pc(EM_CAP)} emerging-market cap"]
    if ng is not None and ng < v:
        v, parts = ng, [f"long-run nominal GDP growth of {name.title()} ({_pc(ng)}, IMF WEO), under the "
                        f"{_pc(EM_CAP)} cap"]
    elif ng is not None:
        parts.append(f"below long-run nominal GDP growth of {name.title()} ({_pc(ng)}, IMF WEO)")
    else:
        parts.append(f"meshpool's table has no long-run GDP figure for {name.title() or cur}")
    if discount_rate is not None and v > discount_rate - EM_GAP:
        v = max(0.0, discount_rate - EM_GAP)
        parts.append(f"lowered to one point below the {_pc(discount_rate)} discount rate")
    v = round(v, 4)
    why = (f"{cur} cash flows (emerging market, local currency): meshpool's reference is {_pc(v)}: " + "; ".join(parts)
           + ". The reference: at most 5%, at most long-run nominal GDP growth, at least one point below the discount "
           "rate.")
    return {"value": v, "reason": why, "market": "emerging", "currency": cur, "nominal_gdp": ng, "cap": EM_CAP}


def check(g: float, currency: str = "", country: str = "", discount_rate: float | None = None) -> tuple[bool, dict]:
    """(the workbook's terminal growth g is the rule's value, the rule)."""
    r = rule(currency, country, discount_rate)
    return abs(float(g) - r["value"]) <= TOLERANCE, r
