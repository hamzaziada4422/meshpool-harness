"""The tables of a results release (earnings release, results presentation), read from the document's own text.

0.0.34, the owner's Edita review: the reference model builds revenue by segment from packs and price per pack, and
costs from the management cost lines, all printed in the quarterly release; the DCF had neither. A release with a text
layer prints its tables as lines such as

    EGP mn 3Q2026 3Q2025 Change 9M2026 9M2025 Change          <- a header: two or more period columns
    Cakes                                                     <- a group (a segment) heading: words only
    Revenue 3,730.9 2,746.3 35.9% 10,280.5 7,678.8 33.9%      <- a row: a label, then one value per column
    Packs (mn) 697.3 569.9 22.4% 1,978.8 1,638.6 20.8%

and this module turns them into Table records. Nothing is guessed: a row whose count of values is not the header's
column count is left out, and a scanned release (no text layer) gives no tables, so the build carries on without them.
No model call is made.

    tables = parse(text)                       # [Table(title, columns, groups={group: {label: [values]}}, totals)]
    tables = from_pdf(path)                    # the same, from a PDF's text layer ([] when it has none)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PERIOD = r"(?:[1-4]Q|Q[1-4]|[1-4]H|H[12]|9M|6M|3M|12M|FY)\s?'?\d{2,4}"
COL = re.compile(PERIOD + r"(?:\s+(?:EAS|IFRS|GAAP|US GAAP|reported|adjusted|restated))?|\bChange\b|\bAdjustments?\b|"
                 r"\bVar(?:iance)?\.?|\by-o-y\b|\bYoY\b|\b\d{4}\b", re.I)
NUM = re.compile(r"^\(?-?[\d,]*\.?\d+%?\)?%?$|^\(?-?\d+(?:\.\d+)?pp\)?$|^[-–—]$|^n\.?m\.?$|^n/?a$", re.I)


@dataclass
class Table:
    title: str
    columns: list
    groups: dict = field(default_factory=dict)        # {group (segment) or "": {label: [value or None per column]}}
    totals: dict = field(default_factory=dict)        # {label: [values]} for rows that start with "Total"
    unit: str = ""

    def col(self, want: str) -> int | None:
        """The index of the first column whose name matches the regex `want` (case-insensitive)."""
        for i, c in enumerate(self.columns):
            if re.search(want, c, re.I):
                return i
        return None


def _value(tok: str):
    t = tok.strip()
    if re.fullmatch(r"[-–—]|n\.?m\.?|n/?a", t, re.I):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    pct = t.endswith("%")
    pp = t.lower().endswith("pp")
    t = t.rstrip("%").lower().rstrip("p").replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    v = -v if neg else v
    if pct:
        return v / 100.0
    if pp:
        return v / 100.0
    return v


def _header(line: str):
    """(unit text, column names) when the line is a table header: two or more period columns."""
    cols = [m.group(0).strip() for m in COL.finditer(line)]
    periods = [c for c in cols if re.match(PERIOD, c, re.I) or re.fullmatch(r"\d{4}", c)]
    if len(periods) < 2:
        return None
    first = COL.search(line)
    unit = line[:first.start()].strip() if first else ""
    if len(unit) > 30 or re.search(r"\d{3,}", unit):
        return None                                   # a sentence that mentions periods, not a header
    return unit, cols


def _row(line: str, n: int):
    """(label, values) when the line ends with exactly n value tokens after a word label."""
    toks = line.split()
    vals = []
    while toks and NUM.match(toks[-1]) and len(vals) < n:
        vals.insert(0, toks.pop())
    if len(vals) != n or not toks:
        return None
    if toks and NUM.match(toks[-1]):                  # more values than columns: not this table's row
        return None
    label = " ".join(toks).strip(" :*")
    if not re.search(r"[A-Za-z]", label):
        return None
    return label, [_value(v) for v in vals]


def parse(text: str) -> list:
    out, cur, group, title_prev = [], None, "", ""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    for i, ln in enumerate(lines):
        if not ln:
            continue
        h = _header(ln)
        if h:
            unit, cols = h
            cur = Table(title=title_prev, columns=cols, unit=unit)
            out.append(cur)
            group = ""
            continue
        if cur is not None:
            r = _row(ln, len(cur.columns))
            if r:
                label, vals = r
                if label.lower().startswith("total") or (group and label.lower().startswith(("av. price/pack", "average price per pack"))):
                    cur.totals[label.rstrip("*")] = vals
                else:
                    cur.groups.setdefault(group, {})[label] = vals
                continue
            if re.fullmatch(r"[A-Za-z][A-Za-z &/'().-]{1,40}", ln) and i + 1 < len(lines) and \
                    _row(lines[i + 1], len(cur.columns)):
                group = ln.strip()                    # a segment heading over its rows
                continue
            if not re.search(r"\d", ln) and len(ln) > 45:
                cur = None                            # prose: the table has ended
        if not re.search(r"\d{3}", ln) and 8 < len(ln) < 80:
            title_prev = ln
    return [t for t in out if t.groups or t.totals]


def from_pdf(path) -> list:
    try:
        import pypdf
        r = pypdf.PdfReader(str(path))
        text = "\n".join((p.extract_text() or "") for p in r.pages)
    except Exception:  # noqa: BLE001 - a release that cannot be read gives no tables; the DCF stands without them
        return []
    return parse(text) if len(text.strip()) > 500 else []


# ---------------------------------------------------------------------------------------- what the DCF uses
def segments(tables: list) -> dict | None:
    """The segment build from a release's tables: {"period": "9M2026", "prior": "9M2025", "rows": [{"name", "revenue",
    "revenue_prior", "gp", "gp_prior", "volume", "volume_prior", "volume_label", "price", "price_prior"}], "total":
    (revenue, revenue_prior) or None}. The longest year-to-date pair of columns is used (9M over 3Q). None when no
    table carries revenue by segment."""
    rev_t = next((t for t in tables if sum(1 for g, rows in t.groups.items() if g and _find(rows, r"^(net )?revenues?|"
                                                                                               r"^net sales|^sales")) >= 2), None)
    if not rev_t:
        return None
    cur, pri = _ytd_cols(rev_t)
    if cur is None:
        return None
    vol_t = next((t for t in tables if t is not rev_t and sum(1 for g, rows in t.groups.items()
                                                              if g and _find(rows, r"^(packs|units|volumes?|tons|tonnes)")) >= 2), None)
    vc = _ytd_cols(vol_t) if vol_t else (None, None)
    rows = []
    for g, r in rev_t.groups.items():
        if not g:
            continue
        rk = _find(r, r"^(net )?revenues?|^net sales|^sales")
        if not rk:
            continue
        gk = _find(r, r"^gross profit(?! margin)")
        d = {"name": g, "revenue": r[rk][cur], "revenue_prior": r[rk][pri] if pri is not None else None,
             "gp": r[gk][cur] if gk else None, "gp_prior": r[gk][pri] if gk and pri is not None else None}
        v = vol_t.groups.get(g) if vol_t else None
        if v and vc[0] is not None:
            vk = _find(v, r"^(packs|units|volumes?)") or _find(v, r"^(tons|tonnes)")
            pk = _find(v, r"price")
            if vk:
                d.update(volume=v[vk][vc[0]], volume_prior=v[vk][vc[1]] if vc[1] is not None else None, volume_label=vk)
            if pk:
                d.update(price=v[pk][vc[0]], price_prior=v[pk][vc[1]] if vc[1] is not None else None, price_label=pk)
        if d["revenue"] is not None:
            rows.append(d)
    if len(rows) < 2:
        return None
    tk = _find(rev_t.totals, r"revenue|sales")
    total = (rev_t.totals[tk][cur], rev_t.totals[tk][pri] if pri is not None else None) if tk else None
    return {"period": rev_t.columns[cur], "prior": rev_t.columns[pri] if pri is not None else "", "rows": rows,
            "total": total, "unit": rev_t.unit, "title": rev_t.title}


def mgmt_costs(tables: list) -> dict | None:
    """The management cost view: {"period", "revenue", "lines": [(label, value)], "column"} from a table whose rows
    include net sales and three or more cost lines (materials, overheads, selling, marketing, administration). The
    IFRS column is preferred where the table has a reconciliation."""
    for t in tables:
        rows = {**t.groups.get("", {}), **{k: v for g in t.groups.values() for k, v in g.items()}}
        sk = _find(rows, r"^(net )?sales|^(net )?revenues?")
        costs = [k for k in rows if re.search(r"material|cost of sales|m\.?o\.?h|overhead|depreciation|dep\.|selling|"
                                              r"distribution|marketing|advertising|admin|other operat", k, re.I)]
        if not sk or len(costs) < 3:
            continue
        c = t.col(r"IFRS")
        if c is None:
            c = next((i for i, n in enumerate(t.columns) if re.match(PERIOD, n, re.I)), 0)
        rev = rows[sk][c]
        if not rev:
            continue
        lines = [(k, rows[k][c]) for k in rows if k in costs and rows[k][c] is not None]
        return {"period": t.columns[c], "revenue": rev, "lines": lines, "column": t.columns[c], "unit": t.unit}
    return None


def _find(rows: dict, pat: str):
    return next((k for k in rows if re.search(pat, k, re.I)), None)


def _ytd_cols(t: Table):
    """(current, prior) column indexes: the year-to-date pair (9M/6M/12M/FY) when the table has one, else the first two
    period columns."""
    per = [i for i, c in enumerate(t.columns) if re.match(PERIOD, c, re.I) or re.fullmatch(r"\d{4}", c)]
    if not per:
        return None, None
    ytd = [i for i in per if re.match(r"(9M|6M|12M|FY)", t.columns[i], re.I)]
    pick = ytd if len(ytd) >= 2 else per
    return pick[0], (pick[1] if len(pick) > 1 else None)
