"""Fetchers: where the research engine reads its numbers. Each returns Figures that name the registry source, the URL
read and the date the source states. A fetcher that cannot read its source raises; the engine records the source as
unavailable with the reason and moves down the registry (never a silent substitute, never an invented number).

Snapshots (always available, no network):
    DamodaranSnapshot   data/damodaran.json: country risk, ratings table, Emerging Markets industry averages
    IMFSnapshot         data/imf_weo.json: five-year-ahead real growth and inflation (WEO October 2026)
Live (through meshpool_harness.offline.require(), so nothing is sent when the internet is off):
    TreasuryLive        U.S. Treasury daily par yield curve, 10-year
    DamodaranERPLive    Damodaran's monthly implied equity risk premium
    CBELive             Central Bank of Egypt fixed-coupon treasury bond auction results (accepted weighted yield)

    default_fetchers(live=True)     # the set build_dcf uses; live=False for offline runs and tests
"""
from __future__ import annotations

import datetime as dt
import difflib
import html
import json
import re
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

from .records import Confidence, Figure, SourceRef

DATA = Path(__file__).with_name("data")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
            "?data=daily_treasury_yield_curve&field_tdr_date_value={year}")
DAMODARAN_HOME = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm"
CBE_FIXED = "https://www.cbe.org.eg/en/auctions/egp-t-bonds-fixed-coupon"


class Unavailable(RuntimeError):
    """The source could not be read (blocked, offline, moved, or the page did not hold the figure)."""


def get(url: str, timeout: float = 30, tries: int = 3) -> str:
    """One page through the offline guard, with exponential back-off on 429 and 5xx (brief, appendix B, fallback 6)."""
    from meshpool_harness import offline as _OFF
    try:
        _OFF.require()
    except Exception as e:  # noqa: BLE001 - the offline guard has its own exception type
        raise Unavailable(f"the internet is off ({e})") from e
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "replace")
            if re.search(r"(?i)request rejected|access denied|are you a robot", text[:2000]):
                raise Unavailable(f"{url} refused the automated request")
            return text
        except Unavailable:
            raise
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:  # noqa: BLE001 - network errors of every kind end in Unavailable
            last = e
        time.sleep(2 ** i)
    raise Unavailable(f"{url}: {last}")


def rendered(url: str, timeout_ms: int = 60000) -> str:
    """A page's text after its scripts run, with the bundled headless browser (meshpool ships Playwright for its
    browser engine). Through the offline guard; Unavailable when there is no browser or the site refuses."""
    from meshpool_harness import offline as _OFF
    try:
        _OFF.require()
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"the internet is off ({e})") from e
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"no headless browser to render {url}: {e}") from e
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            try:
                pg = b.new_page(user_agent=UA)
                pg.goto(url, wait_until="networkidle", timeout=timeout_ms)
                text = pg.evaluate("document.body.innerText")
            finally:
                b.close()
    except Exception as e:  # noqa: BLE001
        raise Unavailable(f"{url} could not be rendered: {str(e)[:200]}") from e
    if re.search(r"(?i)request (was )?rejected|access denied", text[:2000]):
        raise Unavailable(f"{url} refused the automated request")
    return text


@lru_cache(maxsize=None)
def _json(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def damodaran() -> dict:
    return _json("damodaran.json")


def imf() -> dict:
    return _json("imf_weo.json")


COUNTRY_NAMES = {"EG": "Egypt", "SA": "Saudi Arabia", "AE": "United Arab Emirates", "US": "United States",
                 "KW": "Kuwait", "QA": "Qatar", "BH": "Bahrain", "OM": "Oman", "JO": "Jordan", "MA": "Morocco",
                 "GB": "United Kingdom", "NG": "Nigeria", "IN": "India", "DE": "Germany", "FR": "France"}


def country_name(country: str) -> str:
    from .registry import country_code
    c = country_code(country)
    return COUNTRY_NAMES.get(c, (country or "").strip().title())


def industry_row(industry: str) -> tuple:
    """(Damodaran Emerging Markets industry name, its row) for a free-text industry; ('Total Market', row) when
    nothing matches closely. The match is reported, so a wrong mapping is visible."""
    rows = damodaran()["em_industries"]["rows"]
    names = [n for n in rows if not n.startswith("Total Market")]
    low = (industry or "").strip().lower()
    if low:
        hit = next((n for n in names if n.lower() == low), None) or next((n for n in names if low in n.lower()), None)
        if hit is None:
            close = difflib.get_close_matches(industry, names, n=1, cutoff=0.6)
            hit = close[0] if close else None
        if hit:
            return hit, rows[hit]
    tot = next((n for n in rows if n.startswith("Total Market (without financials)")), None) or "Total Market"
    return tot, rows[tot]


def _fig(value, unit, sid, url, as_of, note, conf=Confidence.HIGH, page="") -> Figure:
    return Figure(value=value, unit=unit, source=SourceRef(sid, url=url, as_of=as_of, page=page,
                                                           publisher=_PUB.get(sid, "")),
                  confidence=conf, retrieved=dt.date.today().isoformat(), note=note)


_PUB = {"damodaran_ctryprem": "A. Damodaran, NYU Stern", "damodaran_betas": "A. Damodaran, NYU Stern",
        "damodaran_ratings": "A. Damodaran, NYU Stern", "damodaran_wacc": "A. Damodaran, NYU Stern",
        "damodaran_margins": "A. Damodaran, NYU Stern", "damodaran_capex": "A. Damodaran, NYU Stern",
        "damodaran_wc": "A. Damodaran, NYU Stern", "damodaran_multiples": "A. Damodaran, NYU Stern",
        "damodaran_erp": "A. Damodaran, NYU Stern", "imf_weo": "International Monetary Fund",
        "us_treasury_par_curve": "U.S. Department of the Treasury", "cbe": "Central Bank of Egypt"}


class DamodaranSnapshot:
    """Damodaran's January 2026 data, bundled (refresh with data/refresh_damodaran.py)."""
    source_ids = ("damodaran_ctryprem", "damodaran_betas", "damodaran_ratings", "damodaran_wacc", "damodaran_margins",
                  "damodaran_capex", "damodaran_wc", "damodaran_multiples")

    def fetch(self, req) -> list:
        d = damodaran()
        key, sid, p = req.input_key, req.source_id, req.params
        ct = d["countries"]
        if sid == "damodaran_ctryprem":
            name = country_name(p.get("country") or req.company.country) if key != "equity_risk_premium" \
                else "United States"
            row = ct["rows"].get(name)
            if not row:
                return []
            page = f"row {name}"
            if key == "country_risk_premium":
                return [_fig(row["crp"], "pct", sid, ct["url"], ct["as_of"],
                             f"{name} country risk premium (Moody's {row['rating']})", page=page)]
            if key == "sovereign_rating":
                return [_fig(row["rating"], "text", sid, ct["url"], ct["as_of"], f"{name} Moody's rating", page=page),
                        _fig(row["default_spread"], "pct", sid, ct["url"], ct["as_of"],
                             f"{name} sovereign default spread", page=page)]
            if key == "tax_rate_statutory":
                return [_fig(row["tax"], "pct", sid, ct["url"], ct["as_of"], f"{name} corporate tax rate", page=page)]
            if key == "equity_risk_premium":                       # mature premium: US total less the US country premium
                return [_fig(round(row["erp"] - row["crp"], 6), "pct", sid, ct["url"], ct["as_of"],
                             f"mature market ERP: US total {row['erp']:.2%} less US country premium {row['crp']:.2%}",
                             page=page)]
            return []
        em = d["em_industries"]
        name, row = industry_row(p.get("industry") or req.company.industry)
        page = f"Emerging Markets, {name}"
        field = {"beta_unlevered": "bu_cash", "debt_weight": "dv", "industry_margin": "ebitda_margin",
                 "exit_multiple": "ev_ebitda"}.get(key, p.get("field"))
        want = {"damodaran_betas": ("bu_cash", "bu", "beta", "de", "firms"), "damodaran_wacc": ("dv", "kd"),
                "damodaran_margins": ("ebitda_margin", "op_margin"),
                "damodaran_capex": ("capex_da", "net_capex_sales", "sales_to_capital"), "damodaran_wc": ("nwc_sales",),
                "damodaran_multiples": ("ev_ebitda",)}.get(sid, ())
        if sid == "damodaran_ratings":
            cov = p.get("coverage")
            if cov is None:
                return []
            table = d["ratings"]["financial" if p.get("financial") else "large_nonfinancial"]
            band = next((b for b in table if b["low"] <= cov <= b["high"]), table[0] if cov < 0 else table[-1])
            return [_fig(band["spread"], "pct", sid, d["ratings"]["url"], d["ratings"]["as_of"],
                         f"default spread for interest coverage {cov:.2f}x: synthetic rating {band['rating']}",
                         page="large non-financial firms" if not p.get("financial") else "financial firms")]
        if field not in want or row.get(field) is None:
            return []
        unit = {"ev_ebitda": "x", "bu_cash": "ratio", "bu": "ratio", "beta": "ratio", "de": "ratio", "firms": "num",
                "capex_da": "ratio", "sales_to_capital": "ratio"}.get(field, "pct")
        return [_fig(row[field], unit, sid, em["url"], em["as_of"],
                     f"{field} for {name} ({int(row.get('firms') or 0)} firms)", page=page)]


class IMFSnapshot:
    source_ids = ("imf_weo",)

    def fetch(self, req) -> list:
        d = imf()
        cname = country_name(req.params.get("country") or req.company.country)
        row = d["rows"].get(cname.lower())
        if not row:
            return []
        field = {"inflation": "inflation", "real_gdp_growth": "real_growth"}.get(req.input_key)
        if not field:
            return []
        return [_fig(row[field], "pct", "imf_weo", d["url"].format(indicator="PCPIPCH" if field == "inflation"
                                                                     else "NGDP_RPCH", iso3=row["iso3"]),
                     d["as_of"], f"{cname} {field.replace('_', ' ')}, 2031 projection "
                                 "(WEO October 2026)", page="2031")]


class TreasuryLive:
    source_ids = ("us_treasury_par_curve",)

    def __init__(self, text: str | None = None):
        self.text = text

    def fetch(self, req) -> list:
        if req.input_key not in ("risk_free_usd", "risk_free_local"):
            return []
        year = dt.date.today().year
        url = TREASURY.format(year=year)
        text = self.text if self.text is not None else get(url)
        rows = []
        for ent in re.split(r"<(?:\w+:)?properties[^>]*>", text)[1:]:
            ent = re.split(r"</(?:\w+:)?properties>", ent, maxsplit=1)[0]
            d = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})T", ent)
            v = re.search(r"<d:BC_10YEAR(?![^>]*null=\"true\")[^>]*>([\d.]+)<", ent)
            if d and v:
                rows.append((d.group(1), float(v.group(1)) / 100))
        if not rows:
            raise Unavailable("no 10-year yield in the Treasury feed")
        d, v = max(rows)
        return [_fig(v, "pct", "us_treasury_par_curve", url, d, f"US Treasury 10-year par yield on {d}", page="BC_10YEAR")]


class EgyptRules:
    """Egyptian rules with their sources (data/egypt.json): employee profit share, oil and gas tax, the policy rate."""
    source_ids = ("egypt_rules",)

    def fetch(self, req) -> list:
        d = _json("egypt.json")
        key = {"employee_profit_share": "employee_profit_share", "policy_rate": "policy_rate",
               "tax_rate_statutory": "oil_gas_tax" if req.params.get("oil_gas") else None}.get(req.input_key)
        if not key or key not in d:
            return []
        r = d[key]
        f = _fig(r["value"], "pct", "egypt_rules", r["url"], r["as_of"], r["note"])
        return [Figure(value=f.value, unit=f.unit, source=SourceRef("egypt_rules", url=r["url"], as_of=r["as_of"],
                                                                    publisher=r["publisher"]),
                       confidence=f.confidence, retrieved=f.retrieved, note=r["note"])]


class TreasurySnapshot:
    """The last 10-year Treasury yield saved in data/rates.json: used when the live feed cannot be read (stale after a
    week, and flagged so)."""
    source_ids = ("us_treasury_par_curve",)

    def fetch(self, req) -> list:
        if req.input_key not in ("risk_free_usd", "risk_free_local"):
            return []
        r = _json("rates.json")["us_10y"]
        return [_fig(r["value"], "pct", "us_treasury_par_curve", r["url"], r["as_of"], r["note"] + " (saved copy)",
                     page="BC_10YEAR")]


class DamodaranERPLive:
    source_ids = ("damodaran_erp",)

    def __init__(self, text: str | None = None):
        self.text = text

    def fetch(self, req) -> list:
        if req.input_key != "equity_risk_premium":
            return []
        raw = self.text if self.text is not None else get(DAMODARAN_HOME)
        t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
        m = re.search(r"Implied ERP on ([A-Z][a-z]+ \d{1,2}, \d{4}) = ([\d.]+) ?%", t)
        if not m:
            raise Unavailable("the implied ERP was not found on Damodaran's home page")
        as_of = dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        us = damodaran()["countries"]["rows"]["United States"]
        v = float(m.group(2)) / 100
        return [_fig(round(v - us["crp"], 6), "pct", "damodaran_erp", DAMODARAN_HOME, as_of,
                     f"implied ERP {v:.2%} on {m.group(1)} less the US country premium {us['crp']:.2%} (mature market)",
                     page="home page, implied ERP")]


def parse_cbe_fixed(text: str) -> list:
    """Accepted results of CBE fixed-coupon bond auctions: [{tenor, yield, date}] from the page (HTML or its text).
    The accepted block is the last 'Weighted Avg. Yield' row; 'Weighted Avg. Rate' rows are submitted bids."""
    t = html.unescape(re.sub(r"(?is)<script.*?</script>|<style.*?</style>", "", text))
    t = re.sub(r"(?i)</t[dh]>", "|", t).replace("\t", "|")       # HTML cells, or a rendered page's tab-separated text
    t = re.sub(r"(?i)</tr>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)

    def cells(label):
        out = []
        for line in t.splitlines():
            parts = [x.strip() for x in line.strip().strip("|").split("|")]
            if parts and parts[0].lower().startswith(label.lower()):
                out.append(parts[1:])
        return out
    ten, dates, ylds = cells("Tenor (Years)"), cells("Auction Date"), cells("Weighted Avg. Yield")
    if not ten or not ylds:
        return []
    tenors, accepted = ten[-1], ylds[-1]
    ad = dates[-1] if dates else []
    out = []
    for i, (a, b) in enumerate(zip(tenors, accepted)):
        try:
            d = dt.datetime.strptime(ad[i], "%d/%m/%Y").date().isoformat() if i < len(ad) else ""
            out.append({"tenor": float(a), "yield": round(float(b.replace(",", "")) / 100, 6), "date": d})
        except ValueError:
            continue
    return out


class CBELive:
    """The longest fixed-coupon EGP government bond in the latest auction results (accepted weighted average yield)."""
    source_ids = ("cbe",)

    def __init__(self, text: str | None = None):
        self.text = text

    def fetch(self, req) -> list:
        if req.input_key != "risk_free_local":
            return []
        from .registry import country_code
        if country_code(req.company.country) != "EG":
            return []
        res = parse_cbe_fixed(self.text if self.text is not None else get(CBE_FIXED))
        if not res and self.text is None:              # the tables are filled in by the page's script: render it
            res = parse_cbe_fixed(rendered(CBE_FIXED))
        if not res:
            raise Unavailable("no accepted fixed-coupon yields on the CBE auction page")
        best = max(res, key=lambda x: (x["tenor"], x["date"]))
        return [_fig(round(best["yield"], 6), "pct", "cbe", CBE_FIXED, best["date"],
                     f"EGP government bond, {best['tenor']:g}-year fixed coupon, accepted weighted average yield at "
                     f"the {best['date']} auction", page=f"{best['tenor']:g}-year")]


def default_fetchers(live: bool = True) -> list:
    snaps = [DamodaranSnapshot(), IMFSnapshot(), TreasurySnapshot(), EgyptRules()]
    return ([TreasuryLive(), DamodaranERPLive(), CBELive()] if live else []) + snaps
