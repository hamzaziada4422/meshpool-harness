"""The research behind the assumptions, written into a workbook so the user can trace every number: a tab with one row
per assumption (value, how it was set, why, confidence, flags) and one row per piece of evidence under it (source,
publisher, URL, as-of date, retrieval date, page or series). Works on a workbook meshpool builds and on the user's own
Excel file (openpyxl Workbook), so a model the user already has can get its assumptions researched and sourced.

    write_research_tab(wb, aset)              # adds or replaces the "Assumption research" tab
    research_rows(aset)                       # the same rows as plain lists (for the tool's reply or a markdown note)

openpyxl only; nothing from the sheets or forge engines.
"""
from __future__ import annotations

from .records import AssumptionSet, Status

TAB = "Assumption research"
HEAD = ["Assumption", "Value", "Method", "Why", "Confidence", "Status", "Flags",
        "Source", "Publisher / title", "URL", "As of", "Retrieved", "Page / series"]


def _fmt(v, unit: str) -> str:
    if v is None:
        return ""
    vals = v if isinstance(v, list) else [v]
    if unit == "pct":
        s = [f"{x * 100:.2f}%" for x in vals]
    elif unit == "x":
        s = [f"{x:.1f}x" for x in vals]
    else:
        s = [f"{x:,.4g}" for x in vals]
    return ", ".join(s)


def _source_of(a) -> str:
    """The assumption row's own Source cell: the publishers of the evidence under it, or who gave the value. It was
    left blank, so a reader of the row alone (the MD review of CIB Egypt, 11 Dec 2026) saw every line as unsourced
    while the sources sat in the evidence rows below."""
    if a.status == Status.MISSING:
        return ""
    pubs = []
    for e in a.evidence:
        s = e.source
        name = s.publisher or s.title or s.source_id
        if s.source_id == "derived" and len(a.evidence) > 1:
            continue                                   # a step of the arithmetic, its inputs are listed beside it
        if name and name not in pubs:
            pubs.append("derived from the rows below" if s.source_id == "derived" else name)
    if pubs:
        return "; ".join(pubs)
    why = str(a.reason or "")
    if why.startswith(("Given by the user", "Researched by the agent")):
        return why.split(":", 1)[0] + " (the source is quoted under Why)"
    return "given by the user (see Why)" if a.status == Status.USER else ("convention (see Why)" if a.method == "convention" else "")


def research_rows(aset: AssumptionSet) -> list:
    """Rows under HEAD: an assumption row (its Source the publishers of the evidence under it), then its evidence rows
    (first columns blank)."""
    rows = []
    for k, a in aset.assumptions.items():
        flags = "; ".join(f"{f.severity.value.upper()}: {f.message}" for f in a.flags)
        rows.append([k.replace("_", " "), _fmt(a.value, a.unit) if a.status != Status.MISSING else "not found",
                     a.method, a.reason, a.confidence.value, a.status.value, flags, _source_of(a), "", "", "", "", ""])
        for e in a.evidence:
            s = e.source
            rows.append(["", _fmt(e.value, e.unit) if isinstance(e.value, (int, float)) else str(e.value or ""),
                         "", e.note, e.confidence.value, "", "", s.source_id, s.publisher or s.title, s.url, s.as_of,
                         e.retrieved, s.page])
    for f in aset.flags:
        rows.append(["(whole model)", "", "", f.message, "", "", f"{f.severity.value.upper()}: {f.code}"] + [""] * 6)
    for k, sid, why in aset.unavailable:
        rows.append(["(source unavailable)", "", "", f"{sid} could not be read for {k}: {why}", "", "",
                     "INFO: the next source in the registry was used"] + [""] * 6)
    for i, rd in enumerate(aset.checks.get("review") or [], 1):
        rows.append([f"(review round {i})", rd.get("overall") if rd.get("overall") is not None else "",
                     "reference review", (rd.get("headline") or rd.get("why") or "")
                     + (f" Revised: {', '.join(rd['changed'])}." if rd.get("changed") else ""), "", "",
                     f"{rd.get('issues', 0)} issue(s), status {rd.get('status')}"] + [""] * 6)
    c = aset.checks.get("fcff_vs_excess_return")
    if c:
        rows.append(["(cross-check)", f"{c['gap'] * 100:.3f}%", "excess return", "Enterprise value by the excess return "
                     f"(EVA) route against free cash flow, year-end discounting: {c['excess_return']:,.1f} against "
                     f"{c['fcff']:,.1f}. They must agree; a gap means the cash flows are not internally consistent.",
                     "", "", "" if c["gap"] < 0.001 else "REVIEW: the two routes disagree"] + [""] * 6)
    return rows


def write_research_tab(wb, aset: AssumptionSet, title: str = TAB):
    """Add (or replace) the research tab in an openpyxl workbook and return the sheet. Missing and flagged assumptions
    are shaded so they cannot be missed; URLs are links."""
    from openpyxl.styles import Alignment, Font, PatternFill
    if title in wb.sheetnames:                        # replace in place, so the tab keeps its position
        ws = wb[title]
        ws.delete_rows(1, ws.max_row + 1)
    else:
        ws = wb.create_sheet(title)
    ws["A1"] = f"{aset.company.name}: where every assumption comes from"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = (f"Researched {aset.created or 'on the build date'} against source registry {aset.registry_version or '?'}. "
                "Confidence: high = primary source, fresh; medium = reliable alternate or past its freshness window; "
                "low = unlisted or stale. Rows shaded orange need a person to look; grey were not found."
                + (f" Valuation path: {aset.route.get('why')}" if aset.route.get("why") else ""))
    ws.append([])
    ws.append(HEAD)
    for c in ws[4]:
        c.font = Font(bold=True)
    review = PatternFill("solid", fgColor="FCE4D6")
    missing = PatternFill("solid", fgColor="EDEDED")
    for row in research_rows(aset):
        ws.append(row)
        r = ws.max_row
        if row[5] == Status.MISSING.value:
            for c in ws[r]:
                c.fill = missing
        elif row[6] and ("REVIEW" in row[6] or "BLOCK" in row[6]):
            for c in ws[r]:
                c.fill = review
        url = ws.cell(r, 10)
        if isinstance(url.value, str) and url.value.startswith("http"):
            url.hyperlink = url.value
            url.font = Font(color="0563C1", underline="single")
    for col, w in zip("ABCDEFGHIJKLM", (22, 18, 16, 60, 11, 10, 50, 22, 30, 40, 11, 11, 12)):
        ws.column_dimensions[col].width = w
    for r in ws.iter_rows(min_row=5):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B5"
    return ws
