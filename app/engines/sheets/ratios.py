"""The Ratios tab: the historical years spread into the ratios an investor reads first (growth, margins, returns,
working capital days, capital intensity, leverage, payout), every one a live formula on the Historicals tab's named
lines (h_<line>_<year>), for up to the last five years the statements give. A ratio whose lines were not read shows
"n/a" rather than a number.

    write_sheet(wb, fin)       # after the Historicals tab: returns the ratio keys written
"""
from __future__ import annotations

MAX_YEARS = 5
# key, label, numerator expression, denominator expression (h:<line> is that year's line, p:<line> the year before's)
RATIOS = (
    ("Growth", None, None, None),
    ("rev_growth", "Revenue growth (%)", "h:revenue", "p:revenue", "growth"),
    ("ebitda_growth", "EBITDA growth (%)", "h:ebitda", "p:ebitda", "growth"),
    ("ni_growth", "Net income growth (%)", "h:net_income", "p:net_income", "growth"),
    ("Margins", None, None, None),
    ("gross_margin", "Gross margin (%)", "h:revenue-ABS(h:cogs)", "h:revenue", "pct"),
    ("ebitda_margin", "EBITDA margin (%)", "h:ebitda", "h:revenue", "pct"),
    ("ebit_margin", "EBIT margin (%)", "h:operating_income", "h:revenue", "pct"),
    ("net_margin", "Net margin (%)", "h:net_income", "h:revenue", "pct"),
    ("tax_rate", "Effective tax rate (%)", "ABS(h:income_tax)", "h:pretax_income", "pct"),
    ("Returns", None, None, None),
    ("roe", "Return on average equity (%)", "h:net_income", "(h:total_equity+p:total_equity)/2", "pct"),
    ("roic", "Return on invested capital, after tax (%): EBIT x (1 - tax) / (equity + debt - cash)",
     "h:operating_income*(1-MIN(TAXCAP,MAX(0,ABS(h:income_tax)/h:pretax_income)))",
     "h:total_equity+h:total_debt-h:cash", "pct"),
    ("Working capital", None, None, None),
    ("dso", "Receivable days", "h:receivables*365", "h:revenue", "num"),
    ("dio", "Inventory days (on cost of sales)", "h:inventory*365", "ABS(h:cogs)", "num"),
    ("dpo", "Payable days (on cost of sales)", "h:payables*365", "ABS(h:cogs)", "num"),
    ("nwc_rev", "Trade working capital / revenue (%)", "h:receivables+h:inventory-h:payables", "h:revenue", "pct"),
    ("Capital intensity", None, None, None),
    ("capex_rev", "Capex / revenue (%)", "ABS(h:capex)", "h:revenue", "pct"),
    ("capex_da", "Capex / D&A (x)", "ABS(h:capex)", "ABS(h:da)", "x"),
    ("da_rev", "D&A / revenue (%)", "ABS(h:da)", "h:revenue", "pct"),
    ("Leverage and payout", None, None, None),
    ("nd_ebitda", "Net debt / EBITDA (x)", "h:total_debt-h:cash", "h:ebitda", "x"),
    ("debt_equity", "Debt / equity (x)", "h:total_debt", "h:total_equity", "x"),
    ("payout", "Dividend payout (dividends / net income, %)", "ABS(h:dividends)", "h:net_income", "pct"),
)


def _expr(e: str, y: int, py: int | None, names: set) -> tuple[str | None, list]:
    """The formula text with h:/p: replaced by the year's names; None when a name is missing."""
    import re
    need = []

    def sub(m):
        kind, line = m.group(1), m.group(2)
        yr = y if kind == "h" else py
        nm = f"h_{line}_{yr}" if yr is not None else None
        need.append(nm)
        return nm or "MISSING"
    out = re.sub(r"\b([hp]):([a-z_]+)", sub, e)
    out = out.replace("TAXCAP", "tax_rate_cap" if "tax_rate_cap" in names else "1")
    if any(n is None or n not in names for n in need):
        return None, need
    return out, need


def write_sheet(wb, fin) -> list:
    from openpyxl.styles import Alignment
    from engines.sheets import builder as B
    if "Ratios" in wb.sheetnames:
        return []
    names = set(wb.defined_names.keys())
    years = list(fin.years)[-MAX_YEARS:]
    idx = wb.sheetnames.index("Historicals") + 1 if "Historicals" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet("Ratios", idx)
    B.title(ws, f"Ratio analysis, FY{years[0]} to FY{years[-1]} (live formulas on the Historicals tab)", 1 + len(years))
    ws["A2"] = ("Every ratio reads the Historicals tab's lines for its year; n/a where a line was not read from the "
                "statements. Use them to test the forecast: margins, returns and working capital days the forecast "
                "assumes should be explainable against these.")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    r = 4
    B.header(ws, r, ["Ratio"] + [f"FY{y}" for y in years])
    r += 1
    written = []
    allyears = list(fin.years)
    for item in RATIOS:
        key, label, num, den = item[:4]
        if label is None:
            B.section(ws, r, key, 1 + len(years))
            r += 1
            continue
        fmt = item[4]
        ws.cell(row=r, column=1, value=label)
        any_ok = False
        for j, y in enumerate(years):
            i = allyears.index(y)
            py = allyears[i - 1] if i else None
            ne, _ = _expr(num, y, py, names)
            de, _ = _expr(den, y, py, names)
            col = B.get_column_letter(2 + j)
            if ne is None or de is None:
                ws[f"{col}{r}"] = "n/a"
                continue
            any_ok = True
            if fmt == "growth":
                B._f(ws, f"{col}{r}", f'=IF(N({de})=0,"n/a",{ne}/{de}-1)', "pct")
            else:
                B._f(ws, f"{col}{r}", f'=IF(N({de})=0,"n/a",({ne})/({de}))', fmt)
        if any_ok:
            B.define_name(wb, f"ratio_{key}", f"'Ratios'!$B${r}:${B.get_column_letter(1 + len(years))}${r}")
            written.append(key)
        r += 1
    ws.column_dimensions["A"].width = 70
    for j in range(len(years)):
        ws.column_dimensions[B.get_column_letter(2 + j)].width = 12
    ws.freeze_panes = "B5"
    return written
