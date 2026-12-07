"""Oriental Weavers (EGX: ORWE) DCF, built with the sheets engine's own builders.

Every historical figure comes from the company's consolidated statements; every market figure is cited on the
Assumption research tab. Run:  python3 build_orwe.py
"""

import json
import os
import sys

ROOT = "/Users/user/harvey/dcf-bench-r4-20261208-001429"
sys.path.insert(0, os.path.join(ROOT, "app"))

from engines.sheets import builder as B                 # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Oriental_Weavers_DCF.xlsx")

EGP = "EGP m"

# ---------------------------------------------------------------- historicals
# FY2023 to FY2025 audited consolidated statements, EGP millions. The latest year (FY2025) is the base the forecast
# starts from; LTM to 30 September 2026 is shown on the Historicals tab as the cross-check.
ACTUALS = {
    "revenue":            {2023: 17659, 2024: 24289, 2025: 26623},
    "cost_of_sales":      {2023: -15107, 2024: -21182, 2025: -23273},
    "sga":                {2023: -955, 2024: -1131, 2025: -1357},
    "operating_income":   {2023: 1990, 2024: 2643, 2025: 2375},
    "da":                 {2023: -786, 2024: -1160, 2025: -1118},
    "interest_expense":   {2023: -558, 2024: -640, 2025: -536},
    "pretax_income":      {2023: 2086, 2024: 2804, 2025: 2638},
    "income_tax":         {2023: -194, 2024: -263, 2025: -375},
    "net_income":         {2023: 1892, 2024: 2541, 2025: 2263},
    "receivables":        {2023: 2422, 2024: 4486, 2025: 3782},
    "inventory":          {2023: 6927, 2024: 11461, 2025: 10153},
    "payables":           {2023: 1585, 2024: 2901, 2025: 1951},
}


def main():
    wb = B.new_workbook()
    _cover(wb)
    print("cover written")


def _cover(wb):
    ws = wb.create_sheet("Cover")
    ws["B2"] = "Oriental Weavers Carpets Company (S.A.E) - EGX: ORWE"
    ws["B3"] = "Discounted cash flow valuation, EGP millions, valued 8 December 2026"
    ws["B5"] = ("Revenue is built from operating drivers (volume x average selling price, plus the non-woven and "
                "tufted businesses), then margins, D&A, capex and working capital, unlevered free cash flow, WACC, "
                "terminal value by Gordon growth and by exit multiple, and the bridge to equity value per share.")
    ws["B7"] = ("Prepared from the company's consolidated statements to 30 September 2026. "
                "Every market figure carries its source on the Assumption research tab.")
    ws.column_dimensions["B"].width = 110


if __name__ == "__main__":
    main()
