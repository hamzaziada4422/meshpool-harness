"""Revenue built from the segments a company reports (MD rubric M1, M34).

The model's agent researches each reported segment: its last actual revenue, its volume growth and its price growth, each with
a source. The DCF keeps one closed-form volume x price chain (so the reverse DCF and the market check still tie); that chain's
volume and price growth are the revenue-weighted averages of the segments. A Revenue build tab shows every segment's own path
beside the DCF's, with the gap between them as a check. Pattern: the operations build of a worked training model (volume,
price increase, revenue, then a check), generalised to any number of segments."""
from __future__ import annotations

from engines.sheets import builder as B


def spec(segments) -> tuple[list | None, str]:
    """The segments checked: ([{name, revenue_m, volume_growth, price_growth, source}], "") or (None, why)."""
    if not isinstance(segments, list) or len(segments) < 2:
        return None, "segments needs at least two reported segments"
    out = []
    for s in segments:
        s = s if isinstance(s, dict) else {}

        def num(k):
            try:
                v = s.get(k)
                return float(str(v).replace(",", "").rstrip("%")) / (100 if str(v).strip().endswith("%") else 1)
            except (TypeError, ValueError):
                return None
        rev, vg, pg = num("revenue_m"), num("volume_growth"), num("price_growth")
        name, src = str(s.get("name") or "").strip(), str(s.get("source") or "").strip()
        if not name or not rev or rev <= 0 or vg is None or pg is None or not -0.5 < vg < 1.0 or not -0.3 < pg < 0.5:
            return None, "each segment needs a name, revenue_m (last actual), volume_growth and price_growth as rates"
        if len(src) < 12:
            return None, f"segment {name!r} needs a source (document, page, date)"
        out.append({"name": name[:40], "revenue_m": rev, "volume_growth": vg, "price_growth": pg, "source": src[:200]})
    return out, ""


def aggregate(segs: list) -> dict:
    """The single volume x price build the DCF chain uses: a volume index of 100 and revenue-weighted growth."""
    tot = sum(s["revenue_m"] for s in segs)
    vg = sum(s["revenue_m"] * s["volume_growth"] for s in segs) / tot
    pg = sum(s["revenue_m"] * s["price_growth"] for s in segs) / tot
    names = ", ".join(s["name"] for s in segs)
    src = "Revenue build tab: " + "; ".join(f"{s['name']}: {s['source']}" for s in segs)
    return {"volume": 100.0, "volume_growth": vg, "price_growth": pg, "volume_label": "Volume index (segments, revenue-weighted)",
            "price_label": "Revenue per index point", "volume_source": src[:400], "price_source": src[:400],
            "rationale": f"Revenue-weighted growth of the reported segments ({names}); each segment's own path is on the "
                         "Revenue build tab.", "segments": segs}


def reconciles(segs: list, reported_m: float, tol: float = 0.03) -> bool:
    return bool(reported_m) and abs(sum(s["revenue_m"] for s in segs) - reported_m) / abs(reported_m) <= tol


def write_sheet(wb, segs: list, last_year: int, years: int, cur: str = "") -> None:
    """The Revenue build tab: segment inputs, each segment's path, the total, the DCF's closed-form path and the gap."""
    ws = wb.create_sheet("Revenue build", index=min(len(wb.sheetnames), 3))
    B.title(ws, f"Revenue build: reported segments ({cur + ' m' if cur else 'millions'})", 1)
    B.section(ws, 3, "Segments: last actual revenue and growth, each with its source", 6)
    B.header(ws, 4, ["Segment", f"Revenue FY{last_year}", "Volume growth", "Price growth", "Year 1 growth", "Source"])
    r0 = 5
    for i, s in enumerate(segs):
        r = r0 + i
        ws.cell(row=r, column=1, value=s["name"])
        B.input_cell(ws, f"B{r}", s["revenue_m"], "num")
        B.input_cell(ws, f"C{r}", s["volume_growth"], "pct")
        B.input_cell(ws, f"D{r}", s["price_growth"], "pct")
        c = ws.cell(row=r, column=5, value=f"=(1+C{r})*(1+D{r})-1")
        c.number_format = B.fmt_code("pct")
        ws.cell(row=r, column=6, value=s["source"])
    rl = r0 + len(segs) - 1
    rt = rl + 1
    ws.cell(row=rt, column=1, value="Total of the segments")
    ws.cell(row=rt, column=2, value=f"=SUM(B{r0}:B{rl})").number_format = B.fmt_code("num")
    ws.cell(row=rt + 1, column=1, value="Reported revenue (the DCF's base)")
    ws.cell(row=rt + 1, column=2, value="=revenue_base").number_format = B.fmt_code("num")
    ws.cell(row=rt + 2, column=1, value="Segments against reported revenue")
    ws.cell(row=rt + 2, column=2, value=f"=B{rt}/B{rt + 1}-1").number_format = B.fmt_code("pct")
    rh = rt + 4
    B.section(ws, rh, "Forecast: each segment's revenue, year by year (growth fades to terminal growth like the DCF's)", years + 2)
    ws.cell(row=rh + 1, column=1, value="Forecast year")
    for t in range(1, years + 1):
        ws.cell(row=rh + 1, column=1 + t, value=t)
    ws.cell(row=rh + 2, column=1, value="Fiscal year")
    for t in range(1, years + 1):
        ws.cell(row=rh + 2, column=1 + t, value=last_year + t)
    first = rh + 3
    for i, s in enumerate(segs):
        r = first + i
        ws.cell(row=r, column=1, value=f"{s['name']}: revenue")
        for t in range(1, years + 1):
            col = B.get_column_letter(1 + t)
            prev = f"$B{r0 + i}" if t == 1 else f"{B.get_column_letter(t)}{r}"
            g = (f"EXP(LN(1+$E{r0 + i})+growth_fade*(LN(1+terminal_growth)-LN(1+$E{r0 + i}))*({col}${rh + 1}-1)"
                 f"/MAX(1,forecast_years-1))-1")
            ws.cell(row=r, column=1 + t, value=f"={prev}*(1+{g})").number_format = B.fmt_code("num")
    rs = first + len(segs)
    ws.cell(row=rs, column=1, value="Total from the segments")
    rd = rs + 1
    ws.cell(row=rd, column=1, value="Revenue in the DCF (its volume x price chain)")
    rg = rs + 2
    ws.cell(row=rg, column=1, value="Gap, segments against the DCF")
    for t in range(1, years + 1):
        col = B.get_column_letter(1 + t)
        ws.cell(row=rs, column=1 + t, value=f"=SUM({col}{first}:{col}{rs - 1})").number_format = B.fmt_code("num")
        prev = "revenue_base" if t == 1 else f"{B.get_column_letter(t)}{rd}"
        g = (f"EXP(LN(1+rev_growth)+growth_fade*(LN(1+terminal_growth)-LN(1+rev_growth))*({col}${rh + 1}-1)"
             f"/MAX(1,forecast_years-1))-1")
        ws.cell(row=rd, column=1 + t, value=f"={prev}*(1+{g})").number_format = B.fmt_code("num")
        ws.cell(row=rg, column=1 + t, value=f"={col}{rs}/{col}{rd}-1").number_format = B.fmt_code("pct")
    last = B.get_column_letter(1 + years)
    ws.cell(row=rg + 1, column=1, value="Largest gap over the forecast")
    c = ws.cell(row=rg + 1, column=2, value=f"=MAX(MAX(B{rg}:{last}{rg}),-MIN(B{rg}:{last}{rg}))")
    c.number_format = B.fmt_code("pct")
    B.define_name(wb, "segment_build_gap", f"'Revenue build'!$B${rg + 1}")
    ws.cell(row=rg + 2, column=1, value="Status")
    ws.cell(row=rg + 2, column=2, value=f'=IF(B{rg + 1}<=segment_gap_tolerance,"OK","REVIEW: the DCF chain drifts from the segments")')
    ws.cell(row=rg + 3, column=1, value="Tolerance")
    B.input_cell(ws, f"B{rg + 3}", 0.03, "pct", name="segment_gap_tolerance")
    ws.cell(row=rg + 3, column=6, value="Convention: the DCF's single chain may differ from the segment sum by up to 3% in any year.")
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["F"].width = 60
