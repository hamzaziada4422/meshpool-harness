"""Key assumptions changed after the build carry their basis. Regression (Edita PE DCF, Dec 2026): after the engine
built the model, the agent typed the WACC down from 27% to 16.4% and terminal growth up to 6% by hand, with no source
and no finding behind either; nothing on the file or in the reply said so.

The build records each key assumption's cell, value and source cell in the workbook's provenance file
(<file>.provenance.json, "assumptions"). An edit to one of those cells gives its basis (a source, or a reason tied to
a research finding): it is written in the Inputs source column and kept in the provenance file ("assumption_changes",
with the old and new value). The workbook check compares the file with what was built and fails a change that has
neither, naming the cell, the old value and the new one.

    record(out_path)                                   # at the build, after the save
    log_change(path, ref, old, new, basis)             # the edit tool, when a key assumption is set with its basis
    unexplained(path) -> [{name, ref, old, new, message}]
"""
from __future__ import annotations

import json
import time
from pathlib import Path

# the assumptions a hand edit most often moves to reach a value, by the workbook's defined names
KEY = {
    "risk_free": "risk-free rate", "risk_free_terminal": "terminal risk-free rate",
    "equity_risk_premium": "equity risk premium", "beta_unlevered": "unlevered beta", "cost_of_debt": "cost of debt",
    "debt_weight": "debt weight", "country_risk_premium": "country risk premium", "mc_crp": "country risk premium",
    "dcf_wacc": "WACC", "dcf_wacc_t": "terminal WACC",
    "wacc": "WACC", "terminal_growth": "terminal growth", "exit_multiple": "exit multiple",
    "rev_growth_base": "revenue growth", "rev_growth": "revenue growth", "ebitda_margin_base": "EBITDA margin",
    "ebitda_margin_end_base": "terminal EBITDA margin", "capex_pct": "capex / revenue",
    "capex_pct_end": "terminal capex / revenue", "nwc_pct": "working capital / revenue", "tax_rate": "tax rate",
}
MIN_BASIS = 25                                    # a basis says what and where: a few real words, not "updated"


def _side(path) -> Path:
    return Path(str(path) + ".provenance.json")


def _read(path) -> dict:
    try:
        d = json.loads(_side(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, d: dict, keep_time: bool = False) -> None:
    """keep_time: the sidecar keeps its time, so an edit logged in it never reads as the engine building the file
    again (office_finish takes a fresh sidecar for an engine build and leaves that file to the engine)."""
    import os
    f = _side(path)
    try:
        st = f.stat() if keep_time and f.exists() else None
        f.write_text(json.dumps(d, default=str), encoding="utf-8")
        if st:
            os.utime(f, (st.st_atime, st.st_mtime))
    except OSError:
        pass


def _cells(wb) -> dict:
    """name -> (sheet, coordinate) for every key assumption the workbook names."""
    out = {}
    for n in KEY:
        if n not in wb.defined_names:
            continue
        try:
            sheet, coord = next(iter(wb.defined_names[n].destinations))
        except (StopIteration, ValueError):
            continue
        if ":" not in coord:
            out[n] = (sheet, coord.replace("$", ""))
    return out


def _source_cells(sheet: str, coord: str) -> tuple:
    """The Inputs tab's source and rationale cells beside a value in column B (C and D); none elsewhere."""
    if sheet != "Inputs" or not coord.startswith("B"):
        return "", ""
    row = coord[1:]
    return f"C{row}", f"D{row}"


def _norm(v):
    if isinstance(v, float):
        return round(v, 10)
    return v


def snapshot(wb) -> dict:
    out = {}
    for n, (sheet, coord) in _cells(wb).items():
        ws = wb[sheet]
        sc, ec = _source_cells(sheet, coord)
        out[n] = {"ref": f"{sheet}!{coord}", "label": KEY[n], "value": _norm(ws[coord].value),
                  "source": str(ws[sc].value or "") if sc else "", "evidence": str(ws[ec].value or "") if ec else ""}
    return out


def record(out_path) -> None:
    """At the build: the key assumptions as built, kept in the provenance file beside the workbook."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(str(out_path))
    except Exception:  # noqa: BLE001 - no record: the check then has nothing to compare and stays silent
        return
    d = _read(out_path)
    d["assumptions"] = snapshot(wb)
    d["assumption_changes"] = []
    _write(out_path, d)


def key_at(path, sheet: str, coord: str) -> dict | None:
    """The recorded key assumption at this cell, or None."""
    ref = f"{sheet}!{coord.replace('$', '').upper()}"
    for n, a in (_read(path).get("assumptions") or {}).items():
        if a.get("ref") == ref:
            return {"name": n, **a}
    return None


def substantive(basis) -> bool:
    s = " ".join(str(basis or "").split())
    return len(s) >= MIN_BASIS and len(s.split()) >= 4


def log_change(path, ref: str, old, new, basis: str) -> None:
    d = _read(path)
    d.setdefault("assumption_changes", []).append({"ref": ref, "old": _norm(old), "new": _norm(new),
                                                   "basis": " ".join(str(basis).split())[:500],
                                                   "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    _write(path, d, keep_time=True)


def _show(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.4g}"
    return str(v)[:60]


def unexplained(path) -> list:
    """Each key assumption whose cell differs from the build with no basis: no change logged with one for its current
    value, and no new source or rationale written beside it on Inputs."""
    from openpyxl import load_workbook
    d = _read(path)
    rec = d.get("assumptions") or {}
    if not rec:
        return []
    try:
        wb = load_workbook(str(path))
    except Exception:  # noqa: BLE001 - an unreadable file is the other checks' finding
        return []
    now = snapshot(wb)
    logged = d.get("assumption_changes") or []
    out = []
    for n, a in rec.items():
        b = now.get(n)
        if not b or b["value"] == a["value"]:
            continue
        if any(x.get("ref") == a["ref"] and x.get("new") == b["value"] and substantive(x.get("basis")) for x in logged):
            continue
        new_text = " ".join(t for t, t0 in ((b["source"], a["source"]), (b["evidence"], a["evidence"])) if t != t0)
        if substantive(new_text):
            continue
        out.append({"name": n, "ref": a["ref"], "old": a["value"], "new": b["value"],
                    "message": (f"{a['ref']} ({a['label']}) was changed after the build from {_show(a['value'])} to "
                                f"{_show(b['value'])} with no source or reason: give its basis (a dated source, or the "
                                "research finding it rests on) in the Inputs source column, or set it back.")})
    return out
