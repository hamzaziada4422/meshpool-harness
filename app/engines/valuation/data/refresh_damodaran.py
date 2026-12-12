"""Refresh the bundled Damodaran snapshot (damodaran.json) from his public pages. Run by hand when he publishes a new
edition (January each year, country risk also mid-year):

    python -m engines.valuation.data.refresh_damodaran              # fetch and rewrite damodaran.json
    python -m engines.valuation.data.refresh_damodaran DIR          # build from files already downloaded into DIR

What it keeps, each with the page it came from and the date he stamps on it:
  countries     Moody's rating, adjusted default spread, country risk premium, total ERP, corporate tax rate (ctryprem)
  regions       GDP-weighted regional averages of the same (ctryprem.xlsx, Regional Weighted Averages), and a global
                average weighted by the regions' GDP: the premium for revenue a segment note gives only by region
  ratings       interest coverage to synthetic rating to default spread, large non-financial firms and financial firms
  crp_history   each country's premium in every January edition since 2012 (--history DIR, from his archive files)
  em_industries Emerging Markets industry averages: beta, D/E, unlevered beta (and cash-corrected), D/(D+E), cost of
                debt, EBITDA and operating margins, capex/D&A, net capex/sales, sales/invested capital, non-cash WC/sales,
                EV/EBITDA (positive EBITDA firms)

Damodaran's data is free to use with attribution (pages.stern.nyu.edu/~adamodar); ask before redistributing it
commercially.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

BASE = "https://pages.stern.nyu.edu/~adamodar"
FILES = {"ctryprem.html": f"{BASE}/New_Home_Page/datafile/ctryprem.html",
         "ratings.html": f"{BASE}/New_Home_Page/datafile/ratings.html",
         "betaemerg.xls": f"{BASE}/pc/datasets/betaemerg.xls", "vebitdaemerg.xls": f"{BASE}/pc/datasets/vebitdaemerg.xls",
         "marginemerg.xls": f"{BASE}/pc/datasets/marginemerg.xls", "capexemerg.xls": f"{BASE}/pc/datasets/capexemerg.xls",
         "wcdataemerg.xls": f"{BASE}/pc/datasets/wcdataemerg.xls", "waccemerg.xls": f"{BASE}/pc/datasets/waccemerg.xls",
         "ctryprem.xlsx": f"{BASE}/pc/datasets/ctryprem.xlsx",
         "betas.xls": f"{BASE}/pc/datasets/betas.xls", "wacc.xls": f"{BASE}/pc/datasets/wacc.xls",
         "betaGlobal.xls": f"{BASE}/pc/datasets/betaGlobal.xls", "waccGlobal.xls": f"{BASE}/pc/datasets/waccGlobal.xls"}
OUT = Path(__file__).with_name("damodaran.json")


def _pct(s: str):
    s = (s or "").strip().replace(",", "")
    if not s or s.upper() in ("NA", "N/A"):
        return None
    return round(float(s.rstrip("%")) / (100 if s.endswith("%") else 1), 6)


def _rows(text: str) -> list:
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", text):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()
                 for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]
        if any(cells):
            out.append(cells)
    return out


def parse_countries(text: str) -> tuple:
    m = re.search(r"Last updated:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", text)
    as_of = dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat() if m else ""
    out, on = {}, False
    for r in _rows(text):
        if r[0] == "Country" and len(r) >= 6 and "rating" in r[1].lower():
            on = True
            continue
        if on and len(r) >= 6 and r[0] and re.match(r"^-?[\d.]+%$", r[2] or ""):
            name = re.sub(r"\s*\(updated[^)]*\)", "", r[0]).strip()
            out[name] = {"rating": r[1], "default_spread": _pct(r[2]), "crp": _pct(r[3]), "erp": _pct(r[4]),
                         "tax": _pct(r[5])}
    return out, as_of


def parse_ratings(text: str) -> dict:
    big, fin = [], []
    for r in _rows(text):
        if len(r) >= 9 and re.match(r"^-?[\d.]+$", r[0]) and r[3].endswith("%"):
            big.append({"low": float(r[0]), "high": float(r[1]), "rating": r[2], "spread": _pct(r[3])})
            fin.append({"low": float(r[5]), "high": float(r[6]), "rating": r[7], "spread": _pct(r[8])})
    return {"large_nonfinancial": big, "financial": fin}


def _sheet(path: Path):
    import xlrd
    sh = xlrd.open_workbook(str(path)).sheet_by_name("Industry Averages")
    stamp = sh.cell_value(0, 1)
    as_of = (dt.date(1899, 12, 30) + dt.timedelta(days=int(stamp))).isoformat() if isinstance(stamp, float) else ""
    hdr = next(r for r in range(sh.nrows) if str(sh.cell_value(r, 0)).strip() == "Industry Name")
    names = [str(sh.cell_value(hdr, c)).strip() for c in range(sh.ncols)]
    rows = {}
    for r in range(hdr + 1, sh.nrows):
        ind = str(sh.cell_value(r, 0)).strip()
        if ind:
            rows[ind] = [sh.cell_value(r, c) for c in range(sh.ncols)]
    return names, rows, as_of


def _col(names: list, *want: str, nth: int = 0) -> int:
    hits = [i for i, n in enumerate(names) if any(n.lower().startswith(w.lower()) for w in want)]
    return hits[nth]


def parse_em(d: Path) -> tuple:
    out: dict = {}
    dates = set()

    def put(fname, mapping):
        names, rows, as_of = _sheet(d / fname)
        dates.add(as_of)
        for ind, row in rows.items():
            rec = out.setdefault(ind, {})
            for key, (labels, nth) in mapping.items():
                v = row[_col(names, *labels, nth=nth)]
                rec[key] = round(float(v), 6) if isinstance(v, float) else None
    put("betaemerg.xls", {"firms": (("Number of firms",), 0), "beta": (("Beta",), 0), "de": (("D/E Ratio",), 0),
                          "bu": (("Unlevered beta",), 0), "bu_cash": (("Unlevered beta corrected",), 0)})
    put("waccemerg.xls", {"dv": (("D/(D+E)",), 0), "kd": (("Cost of Debt",), 0)})
    put("marginemerg.xls", {"ebitda_margin": (("EBITDA/Sales",), 0),
                            "op_margin": (("Pre-tax Unadjusted Operating Margin",), 0)})
    put("capexemerg.xls", {"capex_da": (("Cap Ex/Deprecn",), 0), "net_capex_sales": (("Net Cap Ex/Sales",), 0),
                           "sales_to_capital": (("Sales/ Invested Capital",), 0)})
    put("wcdataemerg.xls", {"nwc_sales": (("Non-cash WC",), 0)})
    put("vebitdaemerg.xls", {"ev_ebitda": (("EV/EBITDA",), 0)})
    return out, max(dates)


def parse_dm(d: Path, beta_file: str, wacc_file: str) -> tuple:
    """A developed-market industry table (US, or Global): unlevered beta (and cash-corrected), D/E, D/(D+E), cost of
    debt. A developed-market company takes these, never the Emerging Markets ones (audit M46)."""
    out: dict = {}
    dates = set()
    for fname, mapping in ((beta_file, {"firms": (("Number of firms",), 0), "beta": (("Beta",), 0),
                                        "de": (("D/E Ratio",), 0), "bu": (("Unlevered beta",), 0),
                                        "bu_cash": (("Unlevered beta corrected",), 0)}),
                           (wacc_file, {"dv": (("D/(D+E)",), 0), "kd": (("Cost of Debt",), 0)})):
        names, rows, as_of = _sheet(d / fname)
        dates.add(as_of)
        for ind, row in rows.items():
            rec = out.setdefault(ind, {})
            for key, (labels, nth) in mapping.items():
                v = row[_col(names, *labels, nth=nth)]
                rec[key] = round(float(v), 6) if isinstance(v, float) else None
    return out, max(dates)


def parse_regions(path: Path) -> dict:
    """{region: {gdp_m, default_spread, erp, crp, tax}} from the GDP-weighted totals, plus 'Global'."""
    import openpyxl
    ws = openpyxl.load_workbook(str(path), read_only=True, data_only=True)["Regional Weighted Averages"]
    out = {}
    for r in ws.iter_rows(values_only=True):
        if not r or not isinstance(r[0], str) or len(r) < 7:
            continue
        vals = [c for c in r[:7] if c is not None]
        if len(vals) == 6 and all(isinstance(v, (int, float)) for v in vals[1:]) and r[2] is None:
            out[r[0].strip()] = {"gdp_m": round(float(r[1]), 1), "default_spread": round(float(r[3]), 6),
                                 "erp": round(float(r[4]), 6), "crp": round(float(r[5]), 6), "tax": round(float(r[6]), 6)}
    if out:
        g = sum(v["gdp_m"] for v in out.values())
        out["Global"] = {"gdp_m": round(g, 1), **{k: round(sum(v[k] * v["gdp_m"] for v in out.values()) / g, 6)
                                                   for k in ("default_spread", "erp", "crp", "tax")}}
    return out


def dm_tables(d: Path) -> dict:
    """us_industries (US firms) and global_industries (all firms): the developed-market betas and debt weights."""
    out = {}
    for key, bf, wf in (("us_industries", "betas.xls", "wacc.xls"), ("global_industries", "betaGlobal.xls", "waccGlobal.xls")):
        rows, as_of = parse_dm(d, bf, wf)
        out[key] = {"as_of": as_of, "url": FILES[bf], "files": {bf: FILES[bf], wf: FILES[wf]}, "rows": rows}
    return out


def build(d: Path) -> dict:
    countries, c_date = parse_countries((d / "ctryprem.html").read_text(encoding="utf-8", errors="replace"))
    em, em_date = parse_em(d)
    return {"source": "A. Damodaran, NYU Stern, pages.stern.nyu.edu/~adamodar (free with attribution)",
            "retrieved": dt.date.today().isoformat(),
            "countries": {"as_of": c_date, "url": FILES["ctryprem.html"], "rows": countries},
            "ratings": {"as_of": em_date, "url": FILES["ratings.html"],
                        **parse_ratings((d / "ratings.html").read_text(encoding="utf-8", errors="replace"))},
            "em_industries": {"as_of": em_date, "url": f"{BASE}/New_Home_Page/datacurrent.html",
                              "files": {k: v for k, v in FILES.items() if k.endswith("emerg.xls")}, "rows": em},
            **dm_tables(d),
            "regions": {"retrieved": dt.date.today().isoformat(), "url": FILES["ctryprem.xlsx"],
                        "sheet": "Regional Weighted Averages", "rows": parse_regions(d / "ctryprem.xlsx")}}


ARCHIVE = f"{BASE}/pc/archives/ctryprem{{yy}}.{{ext}}"     # his yearly files: ctryprem20.xls is the January 2021 edition
HISTORY_YEARS = range(11, 26)                            # files 11 to 25: the January 2012 to January 2026 editions


def _archive_rows(path: Path) -> list:
    if path.suffix == ".xls":
        import xlrd
        book = xlrd.open_workbook(str(path))
        sh = book.sheet_by_name("ERPs by country" if "ERPs by country" in book.sheet_names() else "Country premiums")
        return [sh.row_values(i) for i in range(sh.nrows)]
    import openpyxl
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    return [list(r) for r in wb["ERPs by country"].iter_rows(values_only=True)]


def parse_archive(path: Path) -> dict:
    """One archived edition: country -> (rating-based country risk premium, Moody's rating, region)."""
    rs = _archive_rows(path)
    hi = next(i for i, r in enumerate(rs) if str(r[0] or "").strip() == "Country")
    head = [str(x or "") for x in rs[hi]]
    ci = next(i for i, x in enumerate(head) if re.search(r"(?i)country risk premium", x))
    ri = next((i for i, x in enumerate(head) if re.search(r"(?i)rating", x) and "spread" not in x.lower()), None)
    out = {}
    for r in rs[hi + 1:]:
        name = str(r[0] or "").strip()
        if not name or name.lower().startswith(("average", "total", "global")):
            continue
        try:
            v = float(r[ci])
        except (TypeError, ValueError):
            continue
        out[name] = [round(v, 6), str(r[ri] or "").strip() if ri is not None else "", str(r[1] or "").strip()]
    return out


def build_history(d: Path) -> dict:
    """Each country's premium in every January edition from 2012 (file 11) to 2026 (file 25), from files already in
    d (ctryprem11.xls ... ctryprem25.xlsx): the terminal premium fades to the country's own through-cycle level."""
    rows, eds = {}, []
    for yy in HISTORY_YEARS:
        f = next((d / f"ctryprem{yy:02d}.{e}" for e in ("xlsx", "xls") if (d / f"ctryprem{yy:02d}.{e}").exists()), None)
        if f is None:
            continue
        ed = str(2000 + yy + 1)
        eds.append(ed)
        for name, (crp, rating, region) in parse_archive(f).items():
            rows.setdefault(name, {})[ed] = [crp, rating]
            if region:
                rows[name]["region"] = region
    return {"editions": eds, "rows": rows, "url": f"{BASE}/New_Home_Page/dataarchived.html",
            "note": "Rating-based country risk premium, Damodaran's January edition of each year (2015's file is "
                    "his July 2016 update)", "retrieved": dt.date.today().isoformat()}


def main(argv: list) -> None:
    if argv[:1] == ["--history"]:                # python -m ... refresh_damodaran --history DIR (files already there)
        data = json.loads(OUT.read_text(encoding="utf-8"))
        data["crp_history"] = build_history(Path(argv[1]))
        OUT.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
        print(f"wrote {OUT}: history for {len(data['crp_history']['rows'])} countries, "
              f"editions {data['crp_history']['editions'][0]} to {data['crp_history']['editions'][-1]}")
        return
    if argv:
        d = Path(argv[0])
    else:
        import tempfile
        import urllib.request
        from meshpool_harness import offline as _OFF
        _OFF.require()
        d = Path(tempfile.mkdtemp())
        for name, url in FILES.items():
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (meshpool valuation refresh)"})
            with urllib.request.urlopen(req, timeout=60) as r:
                (d / name).write_bytes(r.read())
    data = build(d)
    try:                                         # the yearly history is kept from the last refresh (--history adds it)
        data["crp_history"] = json.loads(OUT.read_text(encoding="utf-8")).get("crp_history") or {}
    except (OSError, ValueError):
        pass
    OUT.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    print(f"wrote {OUT}: {len(data['countries']['rows'])} countries, {len(data['em_industries']['rows'])} industries")


if __name__ == "__main__":
    main(sys.argv[1:])
