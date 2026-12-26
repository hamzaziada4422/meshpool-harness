"""Faults of a drawn page that its own words give away (read from measure_pptx.measure, no render):

- false_time_scale: the marks of a time line stand evenly although their dates do not ("Month 0, 9, 15, 24" at equal
  steps). A page whose dates cannot all be read, or that runs in steps without dates, is not judged.
- needless_decimals: a count of whole things whose labels print a decimal ("214.0 managers", because the average span
  beside it is 3.8). One measure in two series keeps one precision: 4.0 beside 4.3 is right.
"""
from __future__ import annotations

import re

from .label_decimals import counted

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_COUNT = {"day": 1 / 30.4, "week": 7 / 30.4, "month": 1.0, "quarter": 3.0, "year": 12.0, "يوم": 1 / 30.4, "اليوم": 1 / 30.4,
          "أسبوع": 7 / 30.4, "الأسبوع": 7 / 30.4, "شهر": 1.0, "الشهر": 1.0, "سنة": 12.0, "السنة": 12.0}
OFF = 0.035                   # of the line's length: how far a mark may stand from its date


def _when(text: str) -> tuple[str, float] | None:
    """("count" | "date", months) of a date written as one point in time, None for anything else."""
    t = " ".join(str(text or "").translate(_DIGITS).split()).lower().strip("()., :")
    part = t.replace(".", "").split()
    if len(part) == 2 and part[0] in _COUNT and part[1].isdigit() and len(part[1]) < 4:
        return "count", int(part[1]) * _COUNT[part[0]]
    if len(t) > 4 and t[0] == "q":
        part = [t[:2], t[2:].strip()]
    if not part or len(part[-1]) != 4 or not part[-1].isdigit() or part[-1][:2] not in ("19", "20"):
        return None
    year = int(part[-1]) * 12
    if len(part) == 1:
        return "date", year + 6.0
    if part[0] in ("q1", "q2", "q3", "q4") and len(part) == 2:
        return "date", year + 3 * int(part[0][1]) - 1.5
    day = part.pop(0) if len(part) == 3 else ""
    if part[0][:3] not in _MON or day and not day.isdigit():
        return None
    return "date", year + _MON[part[0][:3]] + (int(day) - 1 if day else 14.5) / 30.4


def false_time_scale(slide: dict) -> list[tuple[str, float]]:
    """[(date, how far its mark is from where the date belongs, as a share of the line)], worst first."""
    marks, words, dates = {}, {}, {}                       # a date stands over its words, or in a box of its own
    for sh in slide.get("shapes") or []:
        m = re.fullmatch(r"ov_Road(Mark|Text|Date)(\d+)_(\d+)", str(sh.get("name") or ""))
        if m and sh.get("x") is not None:
            kept = {"Mark": marks, "Text": words, "Date": dates}[m.group(1)]
            kept.setdefault(m.group(2), {})[int(m.group(3))] = sh
    out = []
    for road, ms in marks.items():
        ks = sorted(ms)
        said = [(str(((dates.get(road) or {}).get(k) or (words.get(road) or {}).get(k) or {}).get("text") or "").splitlines() or [""])[0].strip() for k in ks]
        when = [_when(d) for d in said]
        if len(ks) < 3 or None in when or len({w[0] for w in when}) > 1:
            continue
        t = [w[1] for w in when]
        if any(b <= a for a, b in zip(t, t[1:])):
            continue
        if any(ms[k]["w"] > 0.8 for k in ks):              # arrows as long as their time: the page says how long, not when
            continue
        for side, size in (("x", "w"), ("y", "h")):
            at = [ms[k][side] + ms[k][size] / 2 for k in ks]
            if abs(at[-1] - at[0]) > 1.0:
                break
        else:
            continue
        far = [abs((p - at[0]) / (at[-1] - at[0]) - (q - t[0]) / (t[-1] - t[0])) for p, q in zip(at, t)]
        if max(far) > OFF:
            out += [(d, f) for d, f in zip(said, far) if f > OFF]
    return sorted(out, key=lambda q: -q[1])


def needless_decimals(chart: dict, said: str = "") -> list[str]:
    """The series of a chart that print "214.0" for a count of whole things, by the rule the renderer draws with
    (label_decimals.py). said: what the page says the chart measures; a measured amount keeps the decimals it was given."""
    series = [se for se in chart.get("series") or [] if se.get("field", "val") == "val" and str(se.get("name") or "") != "base"]
    unit = " ".join([said, *(str(f) for f in chart.get("formats") or [])])
    return [str(se.get("name") or "the series") for se, whole in zip(series, counted(series, unit, bool(chart.get("stacked"))))
            if whole and "0.0" in str(se.get("label_format") or "")]
