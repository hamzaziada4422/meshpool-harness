"""Statements as the reader of reports hands them on, without a file or a model: an invented company, two years, one page for each statement."""
from __future__ import annotations

from engines.sheets import scanned as SN
from meshpool_harness import scanread as SR

PL = [("Net sales", 11500, 11300), ("Cost of sales", -7200, -6900), ("Gross profit", 4300, 4400), ("Selling expenses", -900, -850), ("Administrative expenses", -700, -650),
      ("Operating profit", 2700, 2900), ("Finance costs", -200, -180), ("Profit before tax", 2500, 2720), ("Income tax", -560, -600), ("Net profit", 1940, 2120)]
BS = [("Property, plant and equipment", 6000, 5600), ("Inventories", 1500, 1400), ("Trade receivables", 1800, 1700), ("Cash and cash equivalents", 700, 500), ("Total assets", 10000, 9200),
      ("Share capital", 3000, 3000), ("Retained earnings", 3400, 2800), ("Total equity", 6400, 5800), ("Long-term borrowings", 1600, 1700), ("Short-term borrowings", 400, 300),
      ("Trade payables", 1600, 1400), ("Total liabilities", 3600, 3400), ("Total equity and liabilities", 10000, 9200)]
AR = [("الإيرادات", 11500, 11300), ("تكلفة المبيعات", -7200, -6900), ("مجمل الربح", 4300, 4400)]
EAST = str.maketrans("0123456789,", "٠١٢٣٤٥٦٧٨٩٬")


def shown(v, east=False) -> str:
    s = f"({abs(v):,.0f})" if v < 0 else f"{v:,.0f}"
    return s.translate(EAST) if east else s


def page(index, kind, rows, years, units, title, east=False):
    p = SR.PageData(index=index, kind=kind, title=title, units=units, columns=[str(y).translate(EAST) if east else str(y) for y in years], method="vision")
    p.rows = [SR.RowData(lab, [SR.Cell({"vision": shown(v, east), "vision2": shown(v, east)}, shown(v, east), "agree") for v in vals]) for lab, *vals in rows]
    return p


def report(path="report.pdf", years=(2025, 2024), pl=PL, bs=BS, units="(EGP thousand)", first=13, east=False):
    """The Financials of a report whose income statement stands on page first + 1 and the balance sheet on the next."""
    pages = [page(first, "pl", pl, years, units, "قائمة الدخل" if east else "Income statement", east)] if pl else []
    pages += [page(first + 1, "bs", bs, years, units, "قائمة المركز المالي" if east else "Statement of financial position", east)] if bs else []
    fin = SN.financials_from_pages(str(path), pages)
    fin.currency = fin.currency or next((c for c in ("EGP", "USD") if c in units), "")
    return fin


def change(rows, **new):
    """The rows with other figures for one line: change(PL, **{"Net sales": (12500, 11500)})."""
    return [(lab, *new.get(lab, vals)) for lab, *vals in rows]
