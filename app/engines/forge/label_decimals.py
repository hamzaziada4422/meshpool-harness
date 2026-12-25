"""How many decimals a chart's labels print. The renderer draws by it and the checker (page_faults.needless_decimals) judges
by it, so the engine never draws what its checker stops.

One measure keeps one precision: $4.0M beside $4.3M, in one series or in two (2024 and 2025, plan and actual, the parts of a
stack). The writer's "decimals" decide it. Two exceptions print whole:
  - things counted: three values or more, none with a decimal, in no unit that is measured ("$M", "%", "x"): 12 companies,
    never 12.0, whatever was asked;
  - such a count beside a series of another measure that needs decimals: 214 managers beside an average span of 3.8."""
from __future__ import annotations

import re

MEASURED = re.compile(r"(?i)[$€£¥%٪]|\b(?:EGP|USD|EUR|GBP|SAR|AED|CHF|JPY|INR|thousands?|millions?|billions?|bn|mn|m|k|b|x|pp|bps?|percent|per ?cent|index)\b|"
                      r"ألف|مليون|مليار|ريال|دولار|درهم|جنيه")
_AVERAGE = re.compile(r"(?i)\b(?:average|mean|median|avg|rate|ratio|per|score|index|rating|yield|time|multiple)\b|متوسط|معدل|نسبة")
FAR = 20                   # times: two series this far apart are not one measure when no unit says they are


def _nums(values) -> list[float]:
    return [float(v) for v in values or [] if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _whole(values) -> bool:
    return len(_nums(values)) >= 3 and all(v.is_integer() for v in _nums(values))


def _other_measure(a: dict, b: dict) -> bool:
    ua, ub = (str(s.get("unit") or "").strip().lower() for s in (a, b))
    if ua and ub:
        return ua != ub
    if bool(_AVERAGE.search(str(a.get("name") or ""))) != bool(_AVERAGE.search(str(b.get("name") or ""))):
        return True
    big = [max(map(abs, _nums(s.get("values"))), default=0) for s in (a, b)]
    return min(big) > 0 and max(big) / min(big) >= FAR


def counted(series: list, unit: str = "", one: bool = False) -> list[bool]:
    """For each series [{"name", "values", "unit"}] of a chart: does it count whole things, so that no label of it prints a
    decimal? unit: whatever says what the chart measures (its unit; for the checker, its heading and formats too). one: the series are parts of one stack."""
    if MEASURED.search(str(unit or "")):
        return [False] * len(series)
    out = []
    for s in series:
        rest = [t for t in series if t is not s and any(not v.is_integer() for v in _nums(t.get("values")))]
        out.append(_whole(s.get("values")) and not MEASURED.search(str(s.get("unit") or "")) and not _AVERAGE.search(str(s.get("name") or ""))
                   and all(not one and _other_measure(s, t) for t in rest))
    return out


def asked(chart: dict, series: list, needed: int) -> int:
    """The decimals of a whole chart: what the writer asked, else what the values need; none when it only counts things."""
    dec = chart.get("decimals")
    dec = int(dec) if isinstance(dec, (int, float)) and not isinstance(dec, bool) else needed
    return 0 if dec and needed == 0 and series and all(counted(series, str(chart.get("unit") or ""), True)) else dec


def whole_format(fmt: str) -> str:
    return re.sub(r"0\.0+", "0", fmt)
