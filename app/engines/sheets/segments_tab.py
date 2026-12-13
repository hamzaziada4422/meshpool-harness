"""The Revenue build tab: revenue by segment, volume and price, from the company's latest results release.

0.0.34, the owner's Edita review: the reference model builds revenue from each segment's packs and price per pack
(Cakes, Bakery, Rusks, ...) and shows the cost lines management reports; the DCF had one revenue line. This tab reads
the release's own tables (engines/valuation/release_tables.py, no model call) and writes:

  1. the year-to-date segments: revenue, volume and price, this year and last, with their growth and gross margin, a
     check that the segments add up to the release's total, and one that the total is the year-to-date revenue the
     DCF starts from;
  2. a forecast by segment: the first year is each segment's share of the months reported applied to the DCF's first
     year; after that volume and price growth fade from the year-to-date rates to the long-run ones (inputs), and the
     total is compared with the DCF's revenue each year (a REVIEW on the Checks tab past 15% in the last year);
  3. the management cost view (materials, overheads, selling, marketing, administration) as a share of net sales.

Every number from the release is a blue input with its source; everything else is a formula.

    add_revenue_build(wb, docs, forecast_years)   # docs: release PDFs to try; returns the tab title or None
"""
from __future__ import annotations

import re
from pathlib import Path

from engines.sheets import builder as B

RELEASE_NAME = re.compile(r"(?i)release|results|earnings|presentation|investor|[1-4]q\d{2}|q[1-4]")


def find_release(docs) -> tuple:
    """(path, segments, costs) from the first document whose tables carry revenue by segment, newest first."""
    from engines.valuation import release_tables as RT
    cands = []
    for d in docs or []:
        p = Path(str(d))
        if p.suffix.lower() == ".pdf" and p.exists() and RELEASE_NAME.search(p.name):
            cands.append(p)
    cands = sorted(dict.fromkeys(cands), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in cands:
        tables = RT.from_pdf(p)
        seg = RT.segments(tables) if tables else None
        if seg:
            return p, seg, RT.mgmt_costs(tables)
    return None, None, None


def _dcf_revenue_row(wb):
    ws = wb["DCF"]
    for r in range(1, min(ws.max_row, 60) + 1):
        if str(ws.cell(row=r, column=1).value or "").lower().startswith("revenue ("):
            return r
    return None


def add_revenue_build(wb, docs, forecast_years: int = 5) -> str | None:
    if "DCF" not in wb.sheetnames:
        return None
    path, seg, costs = find_release(docs)
    if not seg:
        return None
    from openpyxl.comments import Comment
    from openpyxl.utils import get_column_letter as L
    names = {k.lower() for k in wb.defined_names.keys()}
    ws = wb.create_sheet("Segments")
    src = f"{path.name}: {seg.get('title') or 'segment table'}"
    per, pri = seg["period"], seg["prior"] or "prior year"
    B.title(ws, "Revenue by segment: volume and price", 1)
    ws["A2"] = (f"From the company's results release ({path.name}), {seg.get('unit') or 'millions'}. Blue cells are the "
                "release's printed figures; the forecast fades each segment's volume and price growth to the long-run "
                "rates below.")
    ws.column_dimensions["A"].width = 34
    for c in range(2, 14):
        ws.column_dimensions[L(c)].width = 13

    def put(ref, v, fmt="num", note=None):
        if v is None:
            return
        B.input_cell(ws, ref, v, fmt)
        if note:
            ws[ref].comment = Comment(note, "meshpool")

    # 1. year-to-date segments --------------------------------------------------------------------------------
    r = 4
    B.section(ws, r, f"1. Segments, {per} against {pri}", 13)
    r += 1
    B.header(ws, r, ["Segment", f"Revenue {pri}", f"Revenue {per}", "Revenue growth", f"Volume {pri}", f"Volume {per}",
                     "Volume growth", f"Price {pri}", f"Price {per}", "Price growth", f"Gross margin {per}",
                     "Share of revenue", "Volume unit"])
    r += 1
    first = r
    rows = {}
    for s in seg["rows"]:
        ws.cell(row=r, column=1, value=s["name"])
        put(f"B{r}", s.get("revenue_prior"), note=src)
        put(f"C{r}", s.get("revenue"), note=src)
        B._f(ws, f"D{r}", f'=IF(N(B{r})=0,"",C{r}/B{r}-1)', "pct")
        if s.get("volume") is not None:
            put(f"E{r}", s.get("volume_prior"), note=src)
            put(f"F{r}", s.get("volume"), note=src)
            B._f(ws, f"G{r}", f'=IF(N(E{r})=0,"",F{r}/E{r}-1)', "pct")
            ws.cell(row=r, column=13, value=s.get("volume_label", ""))
        if s.get("price") is not None:
            put(f"H{r}", s.get("price_prior"), "num2", note=src)
            put(f"I{r}", s.get("price"), "num2", note=src)
            B._f(ws, f"J{r}", f'=IF(N(H{r})=0,"",I{r}/H{r}-1)', "pct")
        if s.get("gp") is not None:
            put(f"N{r}", s.get("gp"), note=src)
            B._f(ws, f"K{r}", f'=IF(N(C{r})=0,"",N{r}/C{r})', "pct")
        rows[s["name"]] = r
        r += 1
    last = r - 1
    ws.cell(row=first - 1, column=14, value=f"Gross profit {per}")
    for rr in range(first, last + 1):
        B._f(ws, f"L{rr}", f"=C{rr}/SUM(C{first}:C{last})", "pct")
    ws.cell(row=r, column=1, value="Total of the segments")
    B._f(ws, f"B{r}", f"=SUM(B{first}:B{last})", "num", total=True)
    B._f(ws, f"C{r}", f"=SUM(C{first}:C{last})", "num", total=True)
    B._f(ws, f"D{r}", f'=IF(N(B{r})=0,"",C{r}/B{r}-1)', "pct")
    tot_r = r
    r += 1
    rep_r = None
    if seg.get("total"):
        ws.cell(row=r, column=1, value="Total revenue as printed in the release")
        put(f"B{r}", seg["total"][1], note=src)
        put(f"C{r}", seg["total"][0], note=src)
        rep_r = r
        r += 1
        B.add_check(wb, "Segments: the segments add up to the release's total revenue",
                    f"='Segments'!C{tot_r}-'Segments'!C{rep_r}", tol=max(1.0, 0.002 * abs(seg["total"][0])))
    if "ytd_rev" in names:
        B.add_check(wb, "Segments: the release's year-to-date revenue is the one the DCF's first year starts from",
                    f"='Segments'!C{rep_r or tot_r}-ytd_rev", tol=max(1.0, 0.002 * abs(seg["rows"][0]["revenue"])))

    # 2. forecast by segment ----------------------------------------------------------------------------------
    rev_row = _dcf_revenue_row(wb)
    if rev_row is None:
        return ws.title
    r += 1
    B.section(ws, r, "2. Forecast by segment", 13)
    r += 1
    ws.cell(row=r, column=1, value="Long-run volume growth (all segments)")
    B.input_cell(ws, f"B{r}", 0.03, "pct", name="seg_vol_lr")
    ws.cell(row=r, column=3, value="Assumption: about population plus per-capita consumption growth; price takes the rest of terminal growth.")
    r += 1
    ws.cell(row=r, column=1, value="Long-run price growth (all segments)")
    tg = "terminal_growth" if "terminal_growth" in names else "0.05"
    B._f(ws, f"B{r}", f"=(1+{tg})/(1+seg_vol_lr)-1", "pct")
    B.define_name(wb, "seg_price_lr", f"'Segments'!$B${r}")
    r += 1
    ws.cell(row=r, column=1, value="Year-to-date rates are capped at (either way)")
    B.input_cell(ws, f"B{r}", 0.4, "pct", name="seg_cap")
    r += 2
    dcols = [L(2 + j) for j in range(forecast_years)]          # the DCF's forecast columns
    fy = [L(2 + j) for j in range(forecast_years)]
    B.header(ws, r, ["Segment revenue"] + [f"Year {j + 1}" for j in range(forecast_years)] + ["How"])
    r += 1
    n = forecast_years
    seg_first = r
    for s in seg["rows"]:
        sr = rows[s["name"]]
        ws.cell(row=r, column=1, value=s["name"])
        g0 = (f"MAX(-seg_cap,MIN(seg_cap,(1+N(G{sr}))*(1+N(J{sr}))-1))" if s.get("volume") is not None and
              s.get("price") is not None else f"MAX(-seg_cap,MIN(seg_cap,N(D{sr})))")
        gl = "((1+seg_vol_lr)*(1+seg_price_lr)-1)"
        for j, c in enumerate(fy):
            if j == 0:
                f = f"=C{sr}/SUM($C${first}:$C${last})*'DCF'!{dcols[0]}{rev_row}"
            else:
                w = f"{j}/{max(1, n - 1)}"
                f = f"={fy[j - 1]}{r}*(1+{g0}+({gl}-{g0})*{w})"
            B._f(ws, f"{c}{r}", f, "num")
        r += 1
    seg_last = r - 1
    ws.cell(row=seg_first, column=2 + n,
            value="Year 1: the segment's share of the months reported times the DCF's first year. Then volume x price "
                  "growth fades in a straight line from the year-to-date rate to the long-run rate by the last year.")
    ws.cell(row=r, column=1, value="Total from the segments")
    for c in fy:
        B._f(ws, f"{c}{r}", f"=SUM({c}{seg_first}:{c}{seg_last})", "num", total=True)
    tot_f = r
    r += 1
    ws.cell(row=r, column=1, value="DCF revenue")
    for j, c in enumerate(fy):
        B._f(ws, f"{c}{r}", f"='DCF'!{dcols[j]}{rev_row}", "num")
    dcf_r = r
    r += 1
    ws.cell(row=r, column=1, value="Segment build less DCF (% of DCF)")
    for c in fy:
        B._f(ws, f"{c}{r}", f'=IF(N({c}{dcf_r})=0,"",{c}{tot_f}/{c}{dcf_r}-1)', "pct")
    gap_r = r
    r += 1
    at = B.add_check(wb, "Segments: the segment build and the DCF's revenue are within 15% in the last year "
                         "(review the growth fade if not)",
                     f"=MAX(0,ABS(N('Segments'!{fy[-1]}{gap_r}))-0.15)", tol=0.0001)
    try:
        ck, rr = wb["Checks"], at.rpartition("C")[2]
        ck[f"C{rr}"] = ck[f"C{rr}"].value.replace('"ERROR"', '"REVIEW"')
    except Exception as e:  # noqa: BLE001 - the check stands as written (ERROR, not REVIEW)
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.segments_tab.review_status")

    # 3. management cost view ---------------------------------------------------------------------------------
    if costs:
        r += 1
        B.section(ws, r, f"3. Management cost view, {costs['period']} (results release)", 13)
        r += 1
        B.header(ws, r, ["Line", "Amount", "% of net sales"])
        r += 1
        ws.cell(row=r, column=1, value="Net sales")
        put(f"B{r}", costs["revenue"], note=path.name)
        sales_r = r
        r += 1
        for lab, v in costs["lines"]:
            ws.cell(row=r, column=1, value=lab)
            put(f"B{r}", v, note=path.name)
            B._f(ws, f"C{r}", f"=B{r}/$B${sales_r}", "pct")
            r += 1
    return ws.title
