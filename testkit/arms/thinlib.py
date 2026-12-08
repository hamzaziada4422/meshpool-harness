"""Helpers the thin harness gives the model (import thinlib): one facts file, numbers read from it, never typed.

    facts = Facts("facts.json")            # {"revenue_fy2025": {"value": 1234.5, "unit": "EGP m", "source": "FY2025 annual report p.14"}}
    facts.add("revenue_fy2025", 1234.5, "EGP m", "FY2025 annual report p.14")   # refuses a number with no source
    facts.val("revenue_fy2025"), facts.text("revenue_fy2025", "{:,.0f}")        # for a workbook cell / a slide
    facts.write_sources_sheet(wb)          # every fact with its source, on its own tab
    check_workbook(path)                   # raises if any tab is empty or any recalculated cell is an error
    check_deck_numbers(pptx_path, facts, wb_path)   # every number on a slide is a fact or a workbook value
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ERR = ("#REF!", "#DIV/0!", "#NAME?", "#VALUE!", "#N/A", "#NUM!", "#NULL!", "Err:")


class Facts:
    def __init__(self, path):
        self.path = Path(path)
        self.d = json.loads(self.path.read_text()) if self.path.exists() else {}

    def add(self, key, value, unit, source):
        if not isinstance(source, str) or len(source.strip()) < 8 or source.strip().lower() in ("user provided", "assumed", "n/a"):
            raise ValueError(f"{key}: a number needs a real source (document, page or URL), got {source!r}")
        self.d[key] = {"value": value, "unit": unit, "source": source}
        self.path.write_text(json.dumps(self.d, indent=1))

    def val(self, key):
        return self.d[key]["value"]

    def text(self, key, fmt="{:,.1f}"):
        f = self.d[key]
        return fmt.format(f["value"]) + (" " + f["unit"] if f.get("unit") else "")

    def write_sources_sheet(self, wb, title="Sources"):
        ws = wb.create_sheet(title)
        ws.append(["Fact", "Value", "Unit", "Source"])
        for k, f in self.d.items():
            ws.append([k, f["value"], f.get("unit", ""), f["source"]])
        return ws


def check_workbook(path):
    """Recalculate in LibreOffice; fail on an empty tab or any error value."""
    from engines.sheets import qa
    wb, why = (qa.values_or_why(str(path)) if hasattr(qa, "values_or_why") else (qa.recalc_values(str(path)), ""))
    if wb is None:
        raise RuntimeError(why)
    bad = [f"{ws.title}!{c.coordinate}={c.value}" for ws in wb for r in ws.iter_rows() for c in r
           if isinstance(c.value, str) and c.value.startswith(ERR)]
    empty = [ws.title for ws in wb if ws.max_row <= 1 and ws.max_column <= 1]
    if bad or empty:
        raise RuntimeError(f"workbook not returned: empty tabs {empty}; error cells {bad[:10]}")


def check_deck_numbers(pptx_path, facts, wb_path=None):
    """Every number on a slide must be a fact or a workbook value (to the shown precision): none typed by the model."""
    from pptx import Presentation
    known = {round(float(f["value"]), 6) for f in facts.d.values() if isinstance(f["value"], (int, float))}
    if wb_path:
        from openpyxl import load_workbook
        for ws in load_workbook(wb_path, data_only=True):
            known |= {round(float(c.value), 6) for r in ws.iter_rows() for c in r if isinstance(c.value, (int, float))}
    loose = []
    for i, s in enumerate(Presentation(str(pptx_path)).slides, 1):
        for sh in s.shapes:
            for m in re.findall(r"-?\d[\d,]*\.?\d*", sh.text_frame.text if sh.has_text_frame else ""):
                x = float(m.replace(",", "")) if m.replace(",", "").replace(".", "", 1).lstrip("-").isdigit() else None
                if x is None or abs(x) < 10 or 1900 <= x <= 2100:
                    continue
                if not any(abs(x - k) <= 0.51 * 10 ** -(len(m.split(".")[1]) if "." in m else 0) or
                           abs(x - 100 * k) <= 0.051 for k in known):
                    loose.append(f"slide {i}: {m}")
    if loose:
        raise RuntimeError("numbers on slides that are not in the facts file or the workbook: " + ", ".join(loose[:15]))
