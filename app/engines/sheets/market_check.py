"""A market reality check for the DCF: what the market and analysts think, set beside what the model says, with the
reason for any gap, and a plain critique of the assumptions. It never changes the user's assumptions: both views stay
on the page and the user decides.

    mi = resolve({"market_price": 41.2, "ticker": "ORWE.CA"}, currency="EGP")      # tool arguments, a file, or a lookup
    p = params_from_scanned(fin, hist["names"], assumptions)                         # the DCF's numbers, in Python
    ctx = {"params": p, "market": mi, "currency": "EGP", "dcf": out, "hist": hist, ...}
    add_market_check(wb, ctx)         # tabs "Market check" and "Reverse DCF", advisory rows on Checks
    summary(ctx)                      # the same numbers in Python, as plain sentences for the tool's reply

On the workbook: every typed input is blue with its source and date; every comparison is a formula. The reverse DCF is
a bisection written as formulas (a shadow of the DCF with the revenue growth, margin, WACC or terminal growth left
free), so it moves when the user changes any input. The Checks tab gets one proof that the shadow DCF equals the model,
one that each solved value reproduces the market price, and an advisory block (REVIEW, outside the master check, like
the Alerts tab) for the gap to the market and each assumption critique.

Data: a market price and a consensus target are given by the user (tool arguments), read from a file the user
provides, or the price is looked up for a public ticker (Yahoo Finance chart endpoint, unofficial and delayed; only the
ticker leaves the machine, through meshpool_harness.offline.require()). Analyst consensus has no free source reliable
for these listings, so it is only ever given, never looked up and never invented. Yardsticks come from market_ref.py
(IMF WEO, Damodaran), each cited with its date.
"""
from __future__ import annotations

import csv
import difflib
import json
import math
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from engines.sheets import market_ref as REF

GAP_LIMIT = 0.25                 # a DCF value this far from the market price or the consensus target is flagged
TV_MAX = 0.75                    # terminal value share of EV above this is flagged
MIN_SPREAD = 0.03                # room wanted between WACC and terminal growth
BETA_LOW, BETA_HIGH = 0.7, 1.3   # the beta range behind the sensible WACC band
MULT_LOW, MULT_HIGH = 0.5, 1.5   # the band around the sector's average EV/EBITDA, as factors
EXIT_FLOOR = 3.0                 # the release gate's usual floor (gate.EXIT_REVIEW): the two tabs give one verdict
TAX_TOL = 0.03                   # tax rate may differ from the statutory rate by this much
SWING = {"g": 0.03, "m": 0.03, "w": 0.02, "gt": 0.01}     # plausible swing of each input, for the attribution
BRACKET = {"g": (-0.5, 1.0), "m": (-0.5, 0.95), "w_hi": 1.0, "gt_lo": -0.05, "w_gap": 0.005}
ITER = 40                        # bisection steps: the bracket is cut by a factor of 2**40
VARS = (("g", "Revenue growth"), ("m", "EBITDA margin"), ("w", "WACC"),
        ("gt", "Terminal growth"))
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5d&interval=1d"
NO_SHARES = ("Share count not read from the statements: send shares_outstanding_m (millions of shares) so the value per "
             "share and the market cap mean something, then the market check will run.")
ASK = ("Market price not given: send market_price (the price per share in {cur}), and consensus_target if you have it, "
       "and the market check will run.")


# ---------------------------------------------------------------------------------------------- market inputs
@dataclass
class MarketInputs:
    price: float | None = None
    price_date: str = ""
    price_source: str = ""
    currency: str = ""
    target: float | None = None
    target_source: str = ""
    target_date: str = ""
    cons_ev_ebitda: float | None = None
    cons_pe: float | None = None
    cons_source: str = ""
    shares_m: float | None = None
    shares_source: str = ""
    country: str = ""
    industry: str = ""
    ticker: str = ""
    rf_usd: float | None = None
    rf_source: str = ""
    notes: list = field(default_factory=list)


_KEYS = {"price": ("price", "market_price", "share_price", "last_price", "close"),
         "price_date": ("price_date", "market_price_date", "as_of", "date"),
         "price_source": ("price_source", "market_price_source", "source"),
         "target": ("target", "consensus_target", "target_price", "consensus_target_price", "analyst_target"),
         "target_source": ("target_source", "consensus_source", "consensus_target_source"),
         "target_date": ("target_date", "consensus_date", "consensus_as_of"),
         "cons_ev_ebitda": ("cons_ev_ebitda", "consensus_ev_ebitda", "consensus_ev_to_ebitda"),
         "cons_pe": ("cons_pe", "consensus_pe", "consensus_p_e"),
         "shares_m": ("shares_m", "shares_outstanding_m", "shares_outstanding", "shares"),
         "country": ("country",), "industry": ("industry", "sector"), "ticker": ("ticker", "symbol"),
         "currency": ("currency",), "rf_usd": ("rf_usd",)}


def _num(x):
    if x is None or x == "":
        return None
    try:
        v = float(str(x).replace(",", "").strip())
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _normalize(d: dict) -> dict:
    """A dict with any of the accepted spellings of each key, as the MarketInputs field names."""
    low = {re.sub(r"[^a-z0-9]+", "_", str(k).strip().lower()).strip("_"): v for k, v in (d or {}).items()}
    out = {}
    for field_, spellings in _KEYS.items():
        for s in spellings:
            if s in low and low[s] not in (None, ""):
                out[field_] = low[s]
                break
    return out


def read_file(path: str | Path) -> dict:
    """A market file the user provides: JSON ({"price": 41.2, "consensus_target": 55, ...}), or CSV / text with one
    'name,value' pair per line (a header line 'name,value' is fine). Returns the normalised keys that were found."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    if p.suffix.lower() == ".json" or text.lstrip().startswith("{"):
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("market"), dict):
            data = data["market"]
        return _normalize(data if isinstance(data, dict) else {})
    pairs = {}
    for row in csv.reader(text.splitlines()):
        if len(row) >= 2 and row[0].strip() and not row[0].strip().startswith("#"):
            pairs[row[0]] = row[1]
    return _normalize(pairs)


def _get(url: str, timeout: float = 20) -> str:
    """A quote page through the offline guard and the app's proxy handling. Cached for QUOTE_TTL_S in this process
    (a quote asked for by every build of a partner loop is read once) and retried once on 429 or 5xx, within the
    build's fetch deadline; never kept on disk (a price must be today's)."""
    from meshpool_harness import offline as _OFF
    _OFF.require()                                   # the internet is off: nothing is sent
    from engines.valuation import budget, netcache
    from meshpool_harness.core import http as _mhttp   # the app's proxy and certificate handling (Windows store)

    def read(t: float) -> str:
        last = None
        for i in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "meshpool"})
                with _mhttp.open(req, t if i == 0 else budget.fetch_timeout(timeout), refuse_redirects=False) as r:
                    return r.read().decode("utf-8", "replace")
            except budget.Spent:
                raise
            except Exception as e:  # noqa: BLE001 - one more try on a refusal that passes; then the caller's next source
                last = e
                code = getattr(e, "code", None)
                if type(e).__name__ == "NoInternet" or (isinstance(code, int) and code not in (429, 500, 502, 503, 504)):
                    break
                j = budget.current()
                if i == 0 and (j is None or j.fetch_left() > 3):
                    time.sleep(1.5)
        raise last if last else ValueError(f"no answer from {url}")
    return netcache.fetch(url, read, ttl=QUOTE_TTL_S, disk=False, label="The quote feed", timeout=timeout)


QUOTE_TTL_S = 900.0


STOOQ = "https://stooq.com/q/l/?s={sym}&f=sd2t2c&h&e=csv"


STALE_DAYS = 14      # a quote older than this is not today's market: a suspended or retired ticker keeps its last print


def _fresh(t: str, when: str) -> None:
    """Refuse a quote whose last trade is more than STALE_DAYS old (Yahoo kept EFID.CA at its July 2024 print in
    December 2026, and the model compared its value with that price as if it were today's; live run, 12 Dec 2026)."""
    try:
        age = (time.time() - time.mktime(time.strptime(when[:10], "%Y-%m-%d"))) / 86400
    except (TypeError, ValueError):
        return
    if age > STALE_DAYS:
        raise ValueError(f"the quote for {t} is stale: its last price is from {when[:10]}, {age:.0f} days ago")


def _yahoo_price(t: str, fetch, host: str) -> dict:
    url = YAHOO.format(ticker=urllib.parse.quote(t)).replace("query1.", host + ".")
    raw = fetch(url)
    try:
        meta = json.loads(raw)["chart"]["result"][0]["meta"]
        price = float(meta["regularMarketPrice"])
        when = time.strftime("%Y-%m-%d", time.gmtime(int(meta["regularMarketTime"])))
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ValueError(f"no price for {t} in the response") from e
    if not (price > 0):
        raise ValueError(f"no usable price for {t}")
    _fresh(t, when)
    return {"price": price, "currency": str(meta.get("currency") or ""), "date": when, "url": url,
            "source": f"Yahoo Finance chart data for {t} ({host}.finance.yahoo.com), last price on {when}; "
                      "unofficial and delayed"}


_SA_EXCH = {".CA": ("egx", "EGP"), ".SR": ("tadawul", "SAR"), ".AD": ("adx", "AED"), ".DU": ("dfm", "AED"),
            ".QA": ("qse", "QAR"), ".KW": ("bk", "KWD")}


def _stockanalysis_price(t: str, fetch) -> dict:
    """The last close from stockanalysis.com's public quote page for a Middle East listing (EGX, Tadawul, ADX, DFM,
    QSE, Boursa Kuwait): 0.0.34, Yahoo's EGX quote for a large Cairo listing was 874 days old and the build had no
    market cross-check. Only the ticker is sent."""
    suf = next((k for k in _SA_EXCH if t.upper().endswith(k)), None)
    if not suf:
        raise ValueError(f"no stockanalysis listing for {t}")
    exch, cur = _SA_EXCH[suf]
    sym = t[: -len(suf)].upper()
    url = f"https://stockanalysis.com/quote/{exch}/{urllib.parse.quote(sym)}/"
    raw = fetch(url)
    m = re.search(r'text-4xl font-bold[^>]*>\s*([0-9][0-9,]*\.?[0-9]*)\s*<', raw)
    d = re.search(r"At close:\s*([A-Z][a-z]{2} \d{1,2}, \d{4})", raw)
    if not m or not d:
        raise ValueError(f"no price for {t} on stockanalysis.com")
    price = float(m.group(1).replace(",", ""))
    when = time.strftime("%Y-%m-%d", time.strptime(d.group(1), "%b %d, %Y"))
    if not price > 0:
        raise ValueError(f"no usable price for {t}")
    _fresh(t, when)
    return {"price": price, "currency": cur, "date": when, "url": url,
            "source": f"stockanalysis.com quote for {sym} ({exch.upper()}), close on {when}; unofficial and delayed"}


def _stooq_price(t: str, fetch) -> dict:
    """A US ticker's last close from Stooq's quote CSV (Symbol,Date,Time,Close): the fallback when Yahoo refuses."""
    if "." in t or "^" in t or "=" in t:
        raise ValueError(f"no Stooq symbol for {t}")
    url = STOOQ.format(sym=urllib.parse.quote(t.lower() + ".us"))
    rows = [r.split(",") for r in fetch(url).strip().splitlines()]
    try:
        head, row = rows[0], rows[1]
        rec = dict(zip([h.strip().lower() for h in head], [c.strip() for c in row]))
        price = float(rec["close"])
        when = rec["date"]
    except (IndexError, KeyError, ValueError) as e:
        raise ValueError(f"no price for {t} from Stooq") from e
    if not (price > 0):
        raise ValueError(f"no usable price for {t}")
    _fresh(t, when)
    return {"price": price, "currency": "USD", "date": when, "url": url,
            "source": f"Stooq quote for {t} (stooq.com), last close on {when}; unofficial and delayed"}


def lookup_price(ticker: str, fetch=None) -> dict:
    """The latest price of a public ticker (EGX such as ORWE.CA, or a US ticker such as AAPL): Yahoo Finance's chart
    endpoint, then its second host, then (a US ticker) Stooq's quote. Unofficial, delayed, free. Returns {price,
    currency, date, source}; raises when none can be read (no network, the internet switched off, an unknown ticker).
    Only the ticker is sent. Yahoo alone answered "HTTP Error 429: Too Many Requests" for AAPL in a live run (Dec 2026)
    and the market check ran with no price."""
    t = ticker.strip()
    if not re.fullmatch(r"[A-Za-z0-9.^=\-]{1,20}", t):
        raise ValueError(f"'{ticker}' does not look like a ticker")
    fetch = fetch or _get
    errs = []
    for how in (lambda: _yahoo_price(t, fetch, "query1"), lambda: _yahoo_price(t, fetch, "query2"),
                lambda: _stockanalysis_price(t, fetch), lambda: _stooq_price(t, fetch)):
        try:
            return how()
        except Exception as e:  # noqa: BLE001 - the next source is tried; all failing raises below
            errs.append(str(e)[:80])
            if type(e).__name__ == "NoInternet":        # the internet is switched off: no other source is tried
                break
    raise ValueError("; ".join(dict.fromkeys(errs)))


FX_DAILY = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{day}/v1/currencies/{base}.min.json"
YAHOO_FX = "https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}&interval=1d"


def lookup_fx_on(base: str, quote: str, day: str, fetch=None) -> dict:
    """How many `quote` one `base` bought at the close on or before `day` (a loan in USD of an EGP reporter, at its
    signing date): Yahoo Finance's daily chart of the pair. Returns {rate, date, source, url}; raises when none can be
    read. Only the currency pair and the dates are sent."""
    import datetime as _d
    base, quote = (base or "").upper(), (quote or "").upper()
    if not (re.fullmatch(r"[A-Z]{3}", base) and re.fullmatch(r"[A-Z]{3}", quote)):
        raise ValueError(f"not a currency pair: {base}/{quote}")
    d = _d.date.fromisoformat(str(day)[:10]) if day else _d.date.today()
    d = min(d, _d.date.today())
    p1 = int(time.mktime((d - _d.timedelta(days=10)).timetuple()))
    p2 = int(time.mktime((d + _d.timedelta(days=1)).timetuple()))
    sym = f"{base}{quote}=X"
    errs = []
    for host in ("query1", "query2"):
        url = YAHOO_FX.format(host=host, sym=urllib.parse.quote(sym), p1=p1, p2=p2)
        try:
            res = json.loads((fetch or _get)(url))["chart"]["result"][0]
            pts = [(time.strftime("%Y-%m-%d", time.gmtime(int(t))), c) for t, c in
                   zip(res.get("timestamp") or [], res["indicators"]["quote"][0].get("close") or []) if c]
            pts = [x for x in pts if x[0] <= d.isoformat()]
            if not pts:
                raise ValueError(f"no close for {sym} on or before {d}")
            when, rate = pts[-1]
            return {"rate": float(rate), "date": when, "url": url,
                    "source": f"Yahoo Finance daily close of {sym} on {when} (the rate of the event's date, {d}); "
                              "unofficial"}
        except Exception as e:  # noqa: BLE001 - the second host, then the daily reference set, then the error
            errs.append(str(e)[:80])
            if type(e).__name__ == "NoInternet":
                raise ValueError("; ".join(dict.fromkeys(errs))) from e
    # Yahoo refuses this machine at times (429): the free daily reference rates, one file per day, every currency
    url = FX_DAILY.format(day=d.isoformat(), base=base.lower())
    try:
        got = json.loads((fetch or _get)(url))
        rate = float(got[base.lower()][quote.lower()])
        when = str(got.get("date") or d.isoformat())
        return {"rate": rate, "date": when, "url": url,
                "source": f"daily reference rate {base}/{quote} on {when} (fawazahmed0 currency-api, jsDelivr), the rate "
                          f"of the event's date; unofficial"}
    except Exception as e:  # noqa: BLE001 - every source tried: the error names them
        errs.append(str(e)[:80])
    raise ValueError("; ".join(dict.fromkeys(errs)))


YAHOO_BOOK = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}"
              "?type=annualStockholdersEquity,annualMinorityInterest&period1=1483228800&period2={now}")


def lookup_book_equity(ticker: str, fetch=None) -> dict:
    """A listed company's book equity by year end from Yahoo Finance's annual balance sheet: {year: {"equity": parent's
    equity, "nci": minorities, "currency", "date"}} in units, with "url" and "source". A lender or an investment bank is
    valued on its book equity (excess return), and a statements read that carried no equity line left it on an
    indicative FCFF (CI Capital, 11 Dec 2026). Only the ticker is sent; raises when nothing can be read."""
    t = ticker.strip()
    if not re.fullmatch(r"[A-Za-z0-9.^=\-]{1,20}", t):
        raise ValueError(f"'{ticker}' does not look like a ticker")
    url = YAHOO_BOOK.format(ticker=urllib.parse.quote(t), now=int(time.time()) + 86400)
    raw = (fetch or _get)(url)
    try:
        res = json.loads(raw)["timeseries"]["result"] or []
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"no balance sheet for {t} in the response") from e
    out: dict = {}
    for series in res:
        for typ, key in (("annualStockholdersEquity", "equity"), ("annualMinorityInterest", "nci")):
            for pt in series.get(typ) or []:
                v = ((pt or {}).get("reportedValue") or {}).get("raw")
                day = str((pt or {}).get("asOfDate") or "")
                if isinstance(v, (int, float)) and re.match(r"\d{4}-\d\d-\d\d", day):
                    row = out.setdefault(int(day[:4]), {"date": day, "currency": str(pt.get("currencyCode") or "")})
                    row[key] = float(v)
    out = {y: r for y, r in out.items() if "equity" in r}
    if not out:
        raise ValueError(f"no book equity for {t}")
    return {"years": out, "url": url, "source": f"Yahoo Finance annual balance sheet for {t} (query2.finance.yahoo.com, "
                                                "stockholders' equity and minority interest); unofficial"}


YAHOO_SEARCH = "https://query2.finance.yahoo.com/v1/finance/search?q={ticker}&quotesCount=5&newsCount=0"


def lookup_industry(ticker: str, fetch=None) -> dict:
    """A listed company's sector and industry from Yahoo Finance's search (Morningstar's classification):
    {"industry", "sector", "symbol", "url", "source"}. Only the ticker is sent; raises when the listing has none (the
    Etsy build of 11 Dec 2026 was valued on the whole market because its industry was not given)."""
    t = ticker.strip()
    if not re.fullmatch(r"[A-Za-z0-9.^=\-]{1,20}", t):
        raise ValueError(f"'{ticker}' does not look like a ticker")
    url = YAHOO_SEARCH.format(ticker=urllib.parse.quote(t))
    raw = (fetch or _get)(url)
    try:
        quotes = json.loads(raw).get("quotes") or []
    except (AttributeError, TypeError, ValueError) as e:
        raise ValueError(f"no listing for {t} in the response") from e
    q = next((x for x in quotes if str(x.get("symbol", "")).upper() == t.upper() and (x.get("industry") or x.get("sector"))),
             None) or next((x for x in quotes if x.get("quoteType") == "EQUITY" and (x.get("industry") or x.get("sector"))
                            and str(x.get("symbol", "")).upper().split(".")[0] == t.upper().split(".")[0]), None)
    if q is None:
        raise ValueError(f"no sector or industry for {t}")
    return {"industry": str(q.get("industryDisp") or q.get("industry") or ""),
            "sector": str(q.get("sectorDisp") or q.get("sector") or ""), "symbol": q.get("symbol"), "url": url,
            "source": f"Yahoo Finance listing of {q.get('symbol')} (query2.finance.yahoo.com search); unofficial"}


def resolve(args: dict | None = None, file: str | Path | None = None, currency: str = "", lookup: bool = True,
            fetch=None, rf_fetch=None) -> MarketInputs:
    """Market inputs from the tool arguments first, then a file the user gave, then (for the price only, when a ticker
    is given and lookup is on) a public lookup. A price that cannot be had stays None and the check asks for it."""
    a = _normalize(args or {})
    notes = []
    f = {}
    if file:
        try:
            f = read_file(file)
        except (OSError, ValueError) as e:
            notes.append(f"The market file {Path(str(file)).name} could not be read ({e}).")
    m = MarketInputs(currency=currency)

    def pick(k):
        return a.get(k) if a.get(k) not in (None, "") else f.get(k)
    for k in ("price", "target", "cons_ev_ebitda", "cons_pe", "shares_m", "rf_usd"):
        setattr(m, k, _num(pick(k)))
    for k in ("price_date", "price_source", "target_source", "target_date", "country", "industry", "ticker"):
        setattr(m, k, str(pick(k) or ""))
    if pick("currency"):
        m.currency = str(pick("currency")).upper()
    given_by = "the user" if a.get("price") not in (None, "") else ("the market file" if m.price else "")
    if m.price is not None:
        m.price_source = m.price_source or f"Given by {given_by}"
    elif m.ticker and lookup:
        try:
            got = lookup_price(m.ticker, fetch)
            if currency and got["currency"] and got["currency"].upper() != currency.upper():
                notes.append(f"The looked-up price for {m.ticker} is in {got['currency']} but the statements are in "
                             f"{currency}, so it was not used.")
            else:
                m.price, m.price_date, m.price_source = got["price"], got["date"], got["source"]
        except Exception as e:  # noqa: BLE001 - a lookup that fails must never stop the DCF
            notes.append(f"The price of {m.ticker} could not be looked up ({str(e)[:120]}).")
    if m.target is not None:
        m.target_source = m.target_source or f"Given by {'the user' if a.get('target') not in (None, '') else 'the market file'}"
    m.notes = notes
    return m


# ---------------------------------------------------------------------------------------------- reference lookups
def country_ref(name: str = "", currency: str = "") -> dict | None:
    """The yardstick row for a country given by name (or, failing that, its currency code), or None."""
    key = re.sub(r"\s+", " ", (name or "").strip().lower())
    key = REF.ALIASES.get(key, key)
    if key not in REF.COUNTRIES and key:
        close = difflib.get_close_matches(key, list(REF.COUNTRIES), n=1, cutoff=0.8)
        key = close[0] if close else ""
    if not key and currency:
        key = next((k for k, v in REF.COUNTRIES.items() if v["currency"] == currency.upper() and k != "germany"
                    and k != "france"), "")
        if currency.upper() == "EUR":
            key = "germany"
        if currency.upper() == "AED":
            key = "united arab emirates"
    if key not in REF.COUNTRIES:
        return None
    row = dict(REF.COUNTRIES[key], name=key.title())
    row["nominal_growth"] = nominal_growth(row["real_growth"], row["inflation"])
    return row


def industry_ref(name: str) -> dict | None:
    """Damodaran's EV/EBITDA for the industry whose name matches (exact, then contained, then closest)."""
    if not name or not name.strip():
        return None
    names = list(REF.INDUSTRIES)
    low = name.strip().lower()
    hit = next((n for n in names if n.lower() == low), None) or next((n for n in names if low in n.lower()), None)
    if hit is None:
        close = difflib.get_close_matches(name, names, n=1, cutoff=0.5)
        hit = close[0] if close else None
    return dict(REF.INDUSTRIES[hit], name=hit) if hit else None


def nominal_growth(real: float, infl: float) -> float:
    return (1 + real) * (1 + infl) - 1


def local_rf(rf_usd: float, infl_country: float, infl_us: float) -> float:
    """A risk-free rate in the country's currency: the dollar rate carried over with the inflation difference."""
    return (1 + rf_usd) * (1 + infl_country) / (1 + infl_us) - 1


def mature_erp() -> float:
    us = REF.COUNTRIES["united states"]
    return us["erp_total"] - us["crp"]


def wacc_band(rf_local: float, erp: float, crp: float, dw: float, kd: float, tax: float,
              b_lo: float = BETA_LOW, b_hi: float = BETA_HIGH) -> tuple:
    f = lambda b: (1 - dw) * (rf_local + b * erp + crp) + dw * kd * (1 - tax)  # noqa: E731
    return f(b_lo), f(b_hi)


def _sovereign_spread(ct: dict) -> float:
    """The country's sovereign default spread (Damodaran): what its government pays over a default-free rate in its
    own currency. Read from the country table; else the premium over Damodaran's equity-to-bond volatility ratio."""
    try:
        from engines.valuation import fetchers as _VF
        row = _VF.damodaran()["countries"]["rows"].get(_VF.country_name(ct.get("name", ""))) or {}
        if row.get("default_spread") is not None:
            return float(row["default_spread"])
    except Exception:  # noqa: BLE001, S110 - the table is optional here: the ratio stands in
        pass
    return float(ct.get("crp") or 0.0) / 1.52


def country_defaults(ct: dict, rf_usd: float) -> dict:
    """Cost of capital defaults for the country of the statements, built the same way as the WACC band the check uses,
    so a model of an Egyptian company does not start from dollar placeholders (a 9% WACC against an EGP band near 19%
    to 20%). {key: (value, source)} for risk_free (local rate plus country risk, so the country risk is not scaled by
    beta), equity_risk_premium (mature market), cost_of_debt and terminal_growth (at most nominal GDP growth and the
    local risk-free rate)."""
    us = REF.COUNTRIES["united states"]
    rfl = local_rf(rf_usd, ct["inflation"], us["inflation"])
    src = f"{ct['name']} defaults (Damodaran January 2026, IMF WEO): replace with sourced inputs"
    return {"risk_free": (rfl + ct["crp"], f"{src}; {_pc(rfl)} {ct['currency']} risk-free plus {_pc(ct['crp'])} "
                                          "country risk"),
            "equity_risk_premium": (mature_erp(), f"{src}; mature market premium"),
            "cost_of_debt": (rfl + _sovereign_spread(ct) + 0.015,
                             f"{src}; local rate plus the {_pc(_sovereign_spread(ct))} sovereign default spread (the "
                             "government's own rate) plus a 1.5% credit spread; the country risk premium is the "
                             "equity's, not the lender's"),
            "terminal_growth": (min(ct["nominal_growth"], rfl), f"{src}; at most nominal GDP growth "
                                                                f"({_pc(ct['nominal_growth'])}) and the local rate")}


# ---------------------------------------------------------------------------------------------- the DCF in Python
@dataclass
class Params:
    """The DCF's inputs: revenue growth g in year 1 fading log-linearly to gtf by year n when fade is 1 (flat when 0),
    an EBITDA margin and a capex share that move linearly by dm and dcx over the forecast, mid-year discounting and a
    Gordon terminal value. With fade 0 and dm = dcx = 0 this is the flat model."""
    rb: float                # revenue of the last actual year, millions
    g: float                 # revenue growth, first forecast year
    m: float                 # EBITDA margin, first forecast year
    da: float                # D&A / revenue
    capex: float             # capex / revenue, first forecast year
    nwc: float               # working capital / change in revenue (the level share of revenue)
    tax: float
    gt: float                # terminal growth
    debt: float
    cash: float
    shares: float            # millions
    rf: float
    bu: float
    erp: float
    kd: float
    dw: float
    mid: float = 1.0
    n: int = 5
    shares_read: bool = True
    ebitda_ltm: float | None = None
    revenue_ltm: float | None = None
    net_income_ltm: float | None = None
    fade: float = 0.0        # 1: growth fades to gtf by year n
    gtf: float | None = None  # where growth fades to (the model's terminal growth); held when gt is solved for
    dm: float = 0.0          # EBITDA margin, last year minus first
    dcx: float = 0.0         # capex / revenue, last year minus first
    rft: float | None = None  # terminal risk-free rate (long-run inflation); None: today's rate in perpetuity too
    crpf: float = 0.0         # country risk premium fade by perpetuity, on the cost of equity (today's less terminal)
    dsf: float = 0.0          # sovereign default spread fade by perpetuity, on the cost of debt (its share of crpf)
    rs: float | None = None   # return on new capital less terminal WACC (value-driver terminal value); None: FCF Gordon
    nci_s: float = 0.0        # minorities' share of the equity value (their book share); 0: deducted in debt at book
    nci_b: float = 0.0        # minorities at book, millions (the market's enterprise value counts them)
    inv: float = 0.0          # the parent's non-operating investments, millions (outside the minorities' share)
    tsh: float | None = None  # the tax rate interest saves (corporate rate); None: tax
    nwc_end: float | None = None  # working capital level by year n (moving in a line from nwc); None: held at nwc
    tax0: float | None = None  # first-year tax rate (effective), moving linearly to tax (marginal) by year n
    stub: float = 0.0         # years from the last year end to the valuation date (0 to 1): equity is rolled forward
    div: float = 0.0          # dividends paid since the last year end, millions (they left the company)

    @property
    def wacc(self) -> float:
        ts = self.tax if self.tsh is None else self.tsh
        bl = self.bu * (1 + (1 - ts) * self.dw / (1 - self.dw))
        ke = self.rf + bl * self.erp
        return (1 - self.dw) * ke + self.dw * self.kd * (1 - ts)

    @property
    def ke(self) -> float:
        ts = self.tax if self.tsh is None else self.tsh
        return self.rf + self.bu * (1 + (1 - ts) * self.dw / (1 - self.dw)) * self.erp

    @property
    def dwt_rf(self) -> float:
        """The risk-free part of the step: long-run inflation, on equity and on debt after tax."""
        if self.rft is None:
            return 0.0
        ts = self.tax if self.tsh is None else self.tsh
        return ((1 - self.dw) + self.dw * (1 - ts)) * (self.rf - self.rft)

    @property
    def dwt(self) -> float:
        """WACC less the terminal WACC (the sheet's formula): the risk-free step-down on equity and on debt after tax,
        plus the country risk premium's fade on equity and the default spread's on debt after tax."""
        ts = self.tax if self.tsh is None else self.tsh
        return self.dwt_rf + (1 - self.dw) * self.crpf + self.dw * (1 - ts) * self.dsf

    @property
    def wacc_t(self) -> float:
        return self.wacc - self.dwt


def _rev(p: Params, g: float, t: int) -> float:
    """Revenue in year t (0 = last actual): ln rev_t = ln rb + t ln(1+g) + fade (ln(1+gtf) - ln(1+g)) t(t-1) / 2(n-1),
    the closed form of the sheet's growth row, so the shadow DCF can be a formula."""
    gtf = p.gt if p.gtf is None else p.gtf
    l0, lt = math.log(1 + g), math.log(1 + gtf)
    return p.rb * math.exp(t * l0 + p.fade * (lt - l0) * t * (t - 1) / (2 * max(1, p.n - 1)))


def _lvl(p: Params, t: int) -> float:
    """Working capital / revenue at the end of year t (0 = the last actual year)."""
    return p.nwc if p.nwc_end is None else p.nwc + (p.nwc_end - p.nwc) * min(t, p.n - 1) / max(1, p.n - 1)


def _dnwc(p: Params, g: float, t: int) -> float:
    return _lvl(p, t) * _rev(p, g, t) - _lvl(p, t - 1) * _rev(p, g, t - 1)


def _tax(p: Params, t: int) -> float:
    if p.tax0 is None:
        return p.tax
    return p.tax0 + (p.tax - p.tax0) * (t - 1) / max(1, p.n - 1)


def _fcf(p: Params, g: float, m: float, t: int) -> float:
    s = (t - 1) / max(1, p.n - 1)
    mt, cx = m + p.dm * s, p.capex + p.dcx * s
    k = mt - _tax(p, t) * max(0.0, mt - p.da) - cx
    r = _rev(p, g, t)
    return r * k - _dnwc(p, g, t)


def _nopat(p: Params, g: float, m: float, t: int) -> float:
    s = (t - 1) / max(1, p.n - 1)
    e = _rev(p, g, t) * (m + p.dm * s - p.da)
    return e - _tax(p, t) * max(0.0, e)


def terminal_fcf(p: Params, g=None, m=None, gt=None) -> float:
    """The perpetuity's cash flow: the last year's, with working capital tied up at terminal growth (the same as the
    last year's when growth has faded to it)."""
    g = p.g if g is None else g
    m = p.m if m is None else m
    gt = p.gt if gt is None else gt
    r = _rev(p, g, p.n)
    return _fcf(p, g, m, p.n) + _dnwc(p, g, p.n) - _lvl(p, p.n) * r * gt / (1 + gt)


def terminal_value(p: Params, g=None, m=None, w=None, gt=None) -> float:
    """The terminal value at year n, undiscounted, as the sheet computes it: the value driver NOPAT(n+1) x (1 - g /
    RONIC) / (WACC_t - g) with RONIC = WACC_t + rs (McKinsey, Damodaran), or the FCF Gordon value when rs is None."""
    g = p.g if g is None else g
    m = p.m if m is None else m
    w = p.wacc if w is None else w
    gt = p.gt if gt is None else gt
    wt = w - p.dwt
    if wt <= gt:
        return math.nan
    if p.rs is None:
        return terminal_fcf(p, g, m, gt) * (1 + gt) / (wt - gt)
    return _nopat(p, g, m, p.n) * (1 + gt) * (1 - gt / (wt + p.rs)) / (wt - gt)


def disc_exp(p: Params, t: float, w: float, year_end: bool = False) -> float:
    """The sheet's discount exponent (builder.disc_exp): the rate moves from w to w - dwt by year n in log terms."""
    a = math.log(1 + w)
    d = math.log(1 + w - p.dwt) - a
    n1 = max(1, p.n - 1)
    if year_end:
        return t * a + d * t * (t - 1) / (2 * n1)
    return (t - 1) * a + d * (t - 1) * (t - 2) / (2 * n1) + (1 - p.mid / 2) * (a + d * (t - 1) / n1)


def ev_of(p: Params, g=None, m=None, w=None, gt=None) -> float:
    """Enterprise value with any of growth, margin, WACC or terminal growth replaced (same formulas as the sheet)."""
    g = p.g if g is None else g
    m = p.m if m is None else m
    w = p.wacc if w is None else w
    gt = p.gt if gt is None else gt
    wt = w - p.dwt                                # the terminal rate moves with the explicit one
    if wt <= gt or g <= -1:
        return math.nan
    df = lambda t: math.exp(-disc_exp(p, t, w))  # noqa: E731
    pv = sum(_fcf(p, g, m, t) * df(t) for t in range(1, p.n + 1))
    return pv + terminal_value(p, g, m, w, gt) * df(p.n)


def price_of(p: Params, g=None, m=None, w=None, gt=None) -> float:
    return roll_equity(p, ev_of(p, g, m, w, gt) - p.debt + p.cash) / p.shares if p.shares else 0.0


def roll_equity(p: Params, eq: float) -> float:
    """Equity before minorities at the last year end: the parent's share, rolled to the valuation date at the cost of
    equity, less dividends paid since."""
    eq = eq * (1 - p.nci_s) + p.inv * p.nci_s
    return eq * (1 + p.ke) ** p.stub - p.div if p.stub else eq


def tv_share_of(p: Params) -> float:
    ev = ev_of(p)
    w = p.wacc
    tv = terminal_value(p) * math.exp(-disc_exp(p, p.n, w))
    return tv / ev if ev else 0.0


def implied_exit_multiple(p: Params) -> float | None:
    ebitda_n = _rev(p, p.g, p.n) * (p.m + p.dm)
    return None if ebitda_n <= 0 else terminal_value(p) / ebitda_n


def ev_excess_return(p: Params, ic0: float, w=None) -> float | None:
    """Enterprise value by the excess return (EVA) route, year-end discounting: invested capital now plus the present
    value of NOPAT less a capital charge on opening capital, with capital rolled forward by capex - D&A + change in
    working capital. It equals the FCFF value discounted the same way when the cash flows are internally consistent
    (Build Brief test 1), so a gap means a modelling error."""
    w = p.wacc if w is None else w
    if w - p.dwt <= p.gt:
        return None
    ic, pv = ic0, 0.0
    for t in range(1, p.n + 1):
        s = (t - 1) / max(1, p.n - 1)
        r = _rev(p, p.g, t)
        mt, cx = p.m + p.dm * s, p.capex + p.dcx * s
        nopat = r * mt - r * p.da - _tax(p, t) * max(0.0, r * (mt - p.da))
        pv += (nopat - w * ic) / (1 + w) ** t
        ic += r * cx - r * p.da + _dnwc(p, p.g, t)
    tv = terminal_value(p, w=w)
    return ic0 + pv + (tv - ic) / (1 + w) ** p.n


def ev_fcff_year_end(p: Params, w=None) -> float | None:
    w = p.wacc if w is None else w
    if w - p.dwt <= p.gt:
        return None
    pv = sum(_fcf(p, p.g, p.m, t) / (1 + w) ** t for t in range(1, p.n + 1))
    return pv + terminal_value(p, w=w) / (1 + w) ** p.n


def brackets(p: Params, var: str) -> tuple:
    w = p.wacc
    return {"g": BRACKET["g"], "m": BRACKET["m"], "w": (p.gt + p.dwt + BRACKET["w_gap"], BRACKET["w_hi"]),
            "gt": (BRACKET["gt_lo"], w - p.dwt - BRACKET["w_gap"])}[var]


def solve(p: Params, target: float, var: str) -> float | None:
    """The value of one input (g, m, w or gt) at which the DCF value per share equals target, others held; the same
    bisection the sheet runs. None when the target is outside what the input can reach in its search range."""
    lo, hi = brackets(p, var)
    f = lambda x: price_of(p, **{var: x}) - target  # noqa: E731
    flo, fhi = f(lo), f(hi)
    if not (math.isfinite(flo) and math.isfinite(fhi)) or not (min(flo, fhi) <= 0 <= max(flo, fhi)):
        return None
    s = 1 if fhi > flo else -1
    for _ in range(ITER):
        mid = (lo + hi) / 2
        if s * f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def attribution(p: Params, target: float) -> list:
    """For each input: its model value, the value the market price needs (others held), a plausible swing, and the share
    of the gap that moving the input by that swing toward the market closes."""
    base = price_of(p)
    cur = {"g": p.g, "m": p.m, "w": p.wacc, "gt": p.gt}
    slope = {"g": 1, "m": 1, "w": -1, "gt": 1}
    out = []
    for v, label in VARS:
        d = slope[v] * (1 if target > base else -1)
        moved = price_of(p, **{v: cur[v] + d * SWING[v]})
        closed = (moved - base) / (target - base) if target != base and math.isfinite(moved) else None
        out.append({"var": v, "label": label, "model": cur[v], "implied": solve(p, target, v),
                    "swing": SWING[v], "closed": closed})
    return out


def main_driver(rows: list) -> dict | None:
    ok = [r for r in rows if isinstance(r["closed"], float)]
    return max(ok, key=lambda r: r["closed"]) if ok else None


# ---------------------------------------------------------------------------------------------- from the scanned DCF
def params_from_scanned(fin, names: dict, A: dict, forecast_years: int = 5, rev_growth: float = 0.05) -> Params:
    """The numbers scanned.build_dcf links into its Inputs tab, computed in Python from the same statement lines (each
    one only when the Historicals tab has the line, like build_dcf's own h()). The workbook proves them: the shadow DCF
    on the Reverse DCF tab must equal the model's value per share."""
    last = fin.years[-1]
    prev = fin.years[-2] if len(fin.years) > 1 else None
    sm = fin.scale / 1e6
    has = lambda k, y=last: (k, y) in names  # noqa: E731
    v = lambda k, y=last: fin.value(k, y)  # noqa: E731
    rev = v("revenue")
    da_abs = abs(v("da")) if v("da") is not None else None
    from engines.sheets.scanned import ebitda_of
    ebitda = ebitda_of(fin, last) if has("ebitda") else None
    m = ebitda / rev if ebitda is not None else 0.2
    da = abs(da_abs) / rev if has("da") and da_abs is not None else 0.04
    cap = abs(v("capex")) / rev if has("capex") and v("capex") is not None else 0.05
    nwc = 0.15
    if prev and all(has(k) and has(k, prev) for k in ("receivables", "inventory", "payables")) and \
            fin.value("revenue", prev) is not None and rev != fin.value("revenue", prev):
        n1 = v("receivables") + v("inventory") - v("payables")
        n0 = fin.value("receivables", prev) + fin.value("inventory", prev) - fin.value("payables", prev)
        nwc = (n1 - n0) / (rev - fin.value("revenue", prev))
    tax = 0.2
    if has("pretax_income") and has("income_tax") and v("pretax_income"):
        tax = max(0.0, min(0.4, abs(v("income_tax")) / v("pretax_income")))
    debt = (v("short_debt") + v("long_debt")) * sm if has("total_debt") else 0.0
    if A.get("_debt_m") is not None:              # given by the user, or estimated when the statements did not show it
        debt = float(A["_debt_m"])
    cash = v("cash") * sm if has("cash") and not A.get("_ovcash_m") else float(A.get("_cash_m") or 0.0)
    nci_b = abs(v("nci") or 0) * sm if has("nci") and not A.get("_ovnci_m") else float(A.get("_nci_m") or 0.0)
    if not A.get("_nci_share"):
        debt += nci_b                             # at book, a claim like debt; else their share of the equity value
    if not A.get("_leases_in_ebitda"):          # IFRS 16: a claim only when EBITDA is before the lease cost
        debt += abs(v("lease_liab") or 0) * sm if has("lease_liab") and not A.get("_ovleases_m") else float(A.get("_leases_m") or 0.0)
    if has("employee_benefits"):                # 0.0.34: end-of-service obligations, a claim like debt in the bridge
        debt += abs(v("employee_benefits") or 0) * sm if not A.get("_ovstaff_obligations_m") \
            else float(A.get("_staff_obligations_m") or 0.0)
    inv = [k for k in ("associates", "fin_investments") if has(k)]
    inv_m = sum((v(k) or 0) for k in inv) * sm if inv and not A.get("_ovinvestments_m") else float(A.get("_investments_m") or 0.0)
    cash += inv_m
    shares_read = bool(has("shares") and v("shares"))
    sh = v("shares") * fin.share_scale / 1e6 if shares_read else 1.0
    if A.get("_shares_m"):                        # the year-end count from issued capital: the sheet uses it
        sh, shares_read = float(A["_shares_m"]), True
    ni = v("net_income") * sm if v("net_income") is not None else None
    fc = A.get("_forecast") or {}                # researched forecast inputs build_dcf typed in place of the links
    m_end = fc.get("m_end", fc.get("m", m))
    cap_end = fc.get("capex_end", fc.get("capex", cap))
    m, cap = fc.get("m", m), fc.get("capex", cap)
    return _events(Params(rb=rev * sm, g=fc.get("g", rev_growth), m=m, da=fc.get("da", da), capex=cap,
                  nwc=fc.get("nwc", nwc), tax=fc.get("tax", tax), gt=A["terminal_growth"],
                  debt=debt, cash=cash, shares=sh, rf=A["risk_free"], bu=A["beta_unlevered"],
                  erp=A["equity_risk_premium"], kd=A["cost_of_debt"], dw=A["debt_weight"], mid=1.0, n=forecast_years,
                  shares_read=shares_read, ebitda_ltm=ebitda * sm if ebitda is not None else None, revenue_ltm=rev * sm,
                  net_income_ltm=ni, fade=float(fc.get("fade", 0)), gtf=A["terminal_growth"], dm=m_end - m,
                  dcx=cap_end - cap, rft=A.get("risk_free_terminal"), crpf=float(A.get("crp_fade") or 0.0),
                  dsf=float(A.get("ds_fade") or 0.0), rs=A.get("ronic_spread"), nwc_end=A.get("nwc_end"),
                  stub=float(A.get("_stub") or 0.0), tax0=A.get("tax_rate_start"), div=float(A.get("_div_stub") or 0.0),
                  tsh=A.get("tax_shield_rate"), nci_s=float(A.get("_nci_share") or 0.0), nci_b=nci_b, inv=inv_m), A)


def _events(p: Params, A: dict) -> Params:
    """Corporate events after the balance sheet (Corporate events tab): the same bridge lines as the sheet."""
    if A.get("_event_lines"):
        from engines.valuation import corporate_events as _CE
        _CE.apply_params(p, A)
    return p


def history_series(fin) -> dict:
    """Revenue growth and EBITDA margin of each historical year, from the statements."""
    marg, grow = {}, {}
    for i, y in enumerate(fin.years):
        from engines.sheets.scanned import ebitda_of
        rev, e = fin.value("revenue", y), ebitda_of(fin, y)
        if rev and e is not None:
            marg[y] = e / rev
        if i and rev and fin.value("revenue", fin.years[i - 1]):
            grow[y] = rev / fin.value("revenue", fin.years[i - 1]) - 1
    return {"margin": marg, "growth": grow}


# ---------------------------------------------------------------------------------------------- the critique, in Python
def _pc(x, d=1):
    return f"{x * 100:.{d}f}%"


def _lc(label: str) -> str:
    """A label in the middle of a sentence: 'Revenue growth' becomes 'revenue growth', 'WACC' and 'EBITDA margin' stay."""
    return label if label[:2].isupper() else label[0].lower() + label[1:]


def _span(n: int) -> str:
    return "in the only reported year" if n == 1 else f"in the last {n} reported years"


def _mx(x):
    return f"{x:.1f}x"


def critique(p: Params, ctx: dict) -> list:
    """Each assumption check as {key, label, value, low, high, status, line}: a plain-words line with the number and the
    yardstick. status: OK, REVIEW, or NOT GIVEN when the yardstick needs something that was not given."""
    cur = ctx.get("currency") or "the reporting currency"
    ct = ctx.get("country_ref")
    ind = ctx.get("industry_ref")
    hist = ctx.get("history") or {}
    rf_usd = ctx.get("rf_usd")
    out = []

    def add(key, label, value, low, high, ok, line_ok, line_missing=None, missing=False):
        status = "NOT GIVEN" if missing else ("OK" if ok else "REVIEW")
        out.append({"key": key, "label": label, "value": value, "low": low, "high": high, "status": status,
                    "line": (line_missing if missing else line_ok)})

    w = p.wacc
    if ct:
        n = ct["nominal_growth"]
        add("g_vs_gdp", "Terminal growth against long-run nominal GDP growth", p.gt, None, n, p.gt <= n + 1e-12,
            f"Terminal growth is {_pc(p.gt)} against long-run nominal GDP growth of {_pc(n)} for {ct['name']} "
            f"({_pc(ct['real_growth'])} real plus {_pc(ct['inflation'])} inflation, IMF WEO October 2026); "
            f"it should not be higher.")
    else:
        add("g_vs_gdp", "Terminal growth against long-run nominal GDP growth", p.gt, None, None, True, "",
            "Country not given, so terminal growth could not be set against its long-run GDP growth: send country.", True)
    wt = p.wacc_t                                 # the rate the terminal value is capitalised at
    add("g_vs_wacc", "Terminal growth well below WACC", wt - p.gt, MIN_SPREAD, None, wt - p.gt >= MIN_SPREAD,
        f"Terminal growth is {_pc(p.gt)} and the terminal WACC is {_pc(wt)}, a gap of {_pc(wt - p.gt)}; keep at least {_pc(MIN_SPREAD)} "
        f"or the terminal value becomes very large and fragile.")
    if ct and rf_usd is not None:
        # today's observed local yield (less the default spread) when it was read: the same basis as the WACC it
        # tests; otherwise the long-run carry-over, which matches a WACC built on it
        rfl = ctx.get("rf_local_obs") or local_rf(rf_usd, ct["inflation"], REF.COUNTRIES["united states"]["inflation"])
        erp = ctx.get("erp") or mature_erp()
        lo, hi = wacc_band(rfl, erp, ct["crp"], p.dw, p.kd, p.tax if p.tsh is None else p.tsh)
        add("wacc_band", f"WACC within a sensible band for {ct['currency']}", w, lo, hi, lo <= w <= hi,
            f"WACC is {_pc(w)} against a sensible {ct['currency']} band of {_pc(lo)} to {_pc(hi)}: risk-free "
            f"{_pc(rfl)} in {ct['currency']} plus beta {BETA_LOW} to {BETA_HIGH} times a {_pc(erp)} equity "
            f"risk premium plus {_pc(ct['crp'])} country risk, at {_pc(p.dw, 0)} debt (Damodaran, January 2026).")
    else:
        add("wacc_band", "WACC within a sensible band", w, None, None, True, "",
            "Country not given, so WACC could not be set against a band for its currency: send country.", True)
    add("tv_share", "Terminal value share of EV", tv_share_of(p), None, TV_MAX, tv_share_of(p) <= TV_MAX,
        f"Terminal value is {_pc(tv_share_of(p))} of enterprise value; above {_pc(TV_MAX, 0)} most of the value sits "
        f"beyond the forecast.")
    im = implied_exit_multiple(p)
    if ind and im is not None:
        a = ind["ev_ebitda"]
        lo, hi = max(a * MULT_LOW, EXIT_FLOOR), a * MULT_HIGH      # never under the release gate's usual floor
        add("exit_mult", "Implied exit multiple against the sector", im, lo, hi, lo <= im <= hi,
            f"The terminal value implies {_mx(im)} EV/EBITDA at exit against {_mx(a)} for {ind['name']} "
            f"({_mx(lo)} to {_mx(hi)} band around {ind.get('basis', 'the US sector average')}, Damodaran January 2026).")
    else:
        add("exit_mult", "Implied exit multiple against the sector", im, None, None, True, "",
            "Industry not given, so the implied exit multiple could not be set against its sector: send industry.", True)
    mg, gr = hist.get("margin") or {}, hist.get("growth") or {}
    if mg:
        lo, hi = min(mg.values()), max(mg.values())
        add("margin_hist", "Forecast EBITDA margin against the company's history", p.m, lo, hi, lo - 1e-6 <= p.m <= hi + 1e-6,
            f"The forecast EBITDA margin is {_pc(p.m)} against {_pc(lo) if lo == hi else _pc(lo) + ' to ' + _pc(hi)} "
            f"{_span(len(mg))}.")
    else:
        add("margin_hist", "Forecast EBITDA margin against the company's history", p.m, None, None, True, "",
            "No EBITDA margin history was read from the statements.", True)
    if gr:
        lo, hi = min(gr.values()), max(gr.values())
        add("growth_hist", "Forecast revenue growth against the company's history", p.g, lo, hi, lo - 1e-6 <= p.g <= hi + 1e-6,
            f"The forecast revenue growth is {_pc(p.g)} a year against {_pc(lo) if lo == hi else _pc(lo) + ' to ' + _pc(hi)} "
            f"{_span(len(gr))} (in {cur}, inflation included).")
    else:
        add("growth_hist", "Forecast revenue growth against the company's history", p.g, None, None, True, "",
            "Fewer than two years of revenue were read, so there is no growth history.", True)
    if ct:
        ps = ctx.get("profit_share") or 0.0
        st = ct["tax"] + ps * (1 - ct["tax"])
        add("tax", "Tax rate against the statutory rate", p.tax, st - TAX_TOL, st + TAX_TOL, abs(p.tax - st) <= TAX_TOL + 1e-12,
            f"The tax rate is {_pc(p.tax)} against a statutory rate of {_pc(st)} in {ct['name']} "
            + (f"({_pc(ct['tax'])} tax plus the {_pc(ps, 0)} employee profit share on what is left) " if ps else "")
            + f"(Damodaran, January 2026), within {TAX_TOL * 100:g} points counts as in line.")
    else:
        add("tax", "Tax rate against the statutory rate", p.tax, None, None, True, "",
            "Country not given, so the tax rate could not be set against the statutory rate: send country.", True)
    return out


# ---------------------------------------------------------------------------------------------- the summary in Python
def summary(ctx: dict) -> dict:
    """Everything the tool's reply and the tests need, from the same numbers the workbook computes."""
    p: Params = ctx["params"]
    mi: MarketInputs = ctx["market"]
    cur = ctx.get("currency") or "the reporting currency"
    dcf = price_of(p)
    ok = ctx.get("shares_known", True)
    px, tp = (mi.price, mi.target) if ok else (None, None)
    s = {"dcf_per_share": dcf, "currency": cur, "price": px, "target": tp, "wacc": p.wacc, "shares_known": ok,
         "ev": ev_of(p), "tv_share": tv_share_of(p), "gap_price": None, "gap_target": None, "flag": "NOT GIVEN",
         "implied": {}, "drivers": [], "driver": None, "market_ev": None, "market_cap": None, "multiples": {}}
    shares = mi.shares_m or p.shares
    if px:
        s["gap_price"] = dcf / px - 1
        s["market_cap"] = px * shares
        s["market_ev"] = s["market_cap"] + p.debt + (p.nci_b if p.nci_s else 0.0) - p.cash
    if tp:
        s["gap_target"] = dcf / tp - 1
    gp, gt = s["gap_price"], s["gap_target"]
    if gp is not None and gt is not None:
        s["widest"], s["who"] = (gp, "market price") if abs(gp) >= abs(gt) else (gt, "consensus target")
    elif gp is not None or gt is not None:
        s["widest"], s["who"] = (gp, "market price") if gp is not None else (gt, "consensus target")
    else:
        s["widest"], s["who"] = None, None
    if s["widest"] is not None:
        s["flag"] = "REVIEW" if abs(s["widest"]) > GAP_LIMIT else "OK"
    aim = px or tp
    s["aim"] = aim
    if aim:
        rows = attribution(p, aim)
        s["drivers"] = rows
        s["implied"] = {r["var"]: r["implied"] for r in rows}
        s["driver"] = main_driver(rows)
    if p.ebitda_ltm and s["market_ev"] is not None:
        s["multiples"]["ev_ebitda"] = {"dcf": s["ev"] / p.ebitda_ltm, "market": s["market_ev"] / p.ebitda_ltm,
                                       "consensus": mi.cons_ev_ebitda}
    if p.revenue_ltm and s["market_ev"] is not None:
        s["multiples"]["ev_sales"] = {"dcf": s["ev"] / p.revenue_ltm, "market": s["market_ev"] / p.revenue_ltm}
    if p.net_income_ltm and s["market_cap"] is not None and p.net_income_ltm > 0:
        eps = p.net_income_ltm / shares
        s["multiples"]["pe"] = {"dcf": dcf / eps, "market": px / eps, "consensus": mi.cons_pe}
    s["critique"] = critique(p, ctx)
    s["text"] = reply_text(s, mi)
    return s


def _fmt_input(var: str, x) -> str:
    return "not reachable" if x is None else _pc(x)


def reply_text(s: dict, mi: MarketInputs) -> str:
    """The market check in plain sentences for the tool's reply: the gap and where it comes from (said plainly when it is
    wide), what to give when nothing was given, and the assumptions that look off. The model is never changed."""
    cur, parts = s["currency"], []
    if not s["shares_known"] and (mi.price is not None or mi.target is not None):
        parts.append(NO_SHARES)
        parts += list(mi.notes)
    elif mi.price is None and mi.target is None:
        parts.append(ASK.format(cur=cur))
        parts += list(mi.notes)
    else:
        sent = lambda x: f"{abs(x) * 100:.0f}% {'above' if x > 0 else 'below'}"  # noqa: E731
        if mi.price is not None:
            src = mi.price_source or "given"
            when = "" if mi.price_date and mi.price_date in src else (f", {mi.price_date}" if mi.price_date else ", date not stated")
            parts.append(f"The DCF gives {s['dcf_per_share']:,.2f} {cur} per share against a market price of "
                         f"{mi.price:,.2f} ({src[0].lower() + src[1:] if src.startswith('Given') else src}{when}), "
                         f"{sent(s['gap_price'])} the market.")
        else:
            parts.append(ASK.format(cur=cur))
        if mi.target is not None:
            parts.append(f"The consensus target price is {mi.target:,.2f}; the DCF is {sent(s['gap_target'])} it.")
        if s["flag"] == "REVIEW":
            d = s["driver"]
            line = (f"This is a wide gap (more than {_pc(GAP_LIMIT, 0)} from the {s['who']}): the DCF and the market "
                    "disagree, and the DCF's assumptions have not been changed to match.")
            if d:
                line += (f" The input that closes most of it is {_lc(d['label'])}: the model uses {_pc(d['model'])}, "
                         f"the {s['who']} needs {_fmt_input(d['var'], d['implied'])}; moving it by {d['swing'] * 100:g} "
                         f"points closes {d['closed'] * 100:.0f}% of the gap.")
                others = [f"{_lc(r['label'])} {_fmt_input(r['var'], r['implied'])} (model {_pc(r['model'])})"
                          for r in s["drivers"] if r is not d]
                line += " Taken alone, it would need " + "; ".join(others) + "."
            parts.append(line)
        elif s["flag"] == "OK":
            parts.append(f"That is within {_pc(GAP_LIMIT, 0)} of the market, so the model and the market broadly agree.")
        parts += list(mi.notes)
    bad = [c for c in s["critique"] if c["status"] == "REVIEW"]
    if bad:
        parts.append("Assumptions to look at: " + " ".join(c["line"] for c in bad[:4]))
    miss = sorted({c["line"] for c in s["critique"] if c["status"] == "NOT GIVEN" and "send " in c["line"]})
    if miss:
        parts.append(" ".join(miss))
    return " ".join(parts)


# ---------------------------------------------------------------------------------------------- the workbook
def _hist_range(wb, hist: dict, label: str):
    ws = wb["Historicals"]
    r = next((c.row for c in ws["A"] if c.value == label), None)
    if r is None or not hist.get("cols"):
        return None
    cols = list(hist["cols"].values())
    return f"Historicals!{cols[0]}{r}:{cols[-1]}{r}"


def add_market_check(wb, ctx: dict) -> dict:
    """Write the Market check and Reverse DCF tabs and the Checks rows (see the module doc). Needs the names the scanned
    DCF defines (revenue_base, rev_growth, ebitda_margin, da_pct, capex_pct, nwc_pct, tax_rate, total_debt, cash,
    diluted_shares, terminal_growth, mid_year, dcf_wacc, dcf_per_share, dcf_ev, dcf_tv_share). Returns the cells."""
    from openpyxl.styles import Alignment, Font

    from engines.sheets import builder as B
    p: Params = ctx["params"]
    mi: MarketInputs = ctx["market"]
    cur = ctx.get("currency") or "the reporting currency"
    ct, ind = ctx.get("country_ref"), ctx.get("industry_ref")
    dcf, hist = ctx["dcf"], ctx["hist"]
    ws = wb["Market check"]
    rd = wb["Reverse DCF"]
    q = B._q
    for s_ in (ws, rd):
        s_.sheet_view.showGridLines = False
    note_font = Font(name=B.FONT, italic=True, color="5B6577")

    def put(sh, ref, expr, fmt=None, name=None):
        c = B._f(sh, ref, expr, fmt)
        if name:
            B.define_name(wb, name, f"{q(sh.title)}!${c.column_letter}${c.row}")
        return c

    def inp(sh, ref, value, fmt=None, name=None):
        return B.input_cell(sh, ref, value, fmt, name=name)

    # ---------------- Reverse DCF tab: the shadow DCF -------------------------------------------------------------
    B.title(rd, "Reverse DCF: what the market price implies, other inputs held (formulas, so it moves with the model)", 1)
    rd["A2"] = ("A shadow of the DCF with one input left free. Each solver below cuts its search range in half "
                f"{ITER} times until the shadow's value per share equals the market price.")
    rd["A2"].font = note_font
    B.header(rd, 3, ["Shadow DCF input", "Value", "Source"])
    r = 4
    VDR = "ronic_spread" in wb.defined_names       # the model's terminal value is the value driver (a RONIC given)
    links = [("rd_rb", "Revenue, last actual year (m)", "revenue_base", "usd"), ("rd_g", "Revenue growth, first forecast year", "rev_growth", "pct"),
             ("rd_fade", "Growth fades to terminal growth (1 = yes)", "growth_fade", "int"),
             ("rd_gtf", "Growth fades to (the model's terminal growth, held when terminal growth is solved)", "terminal_growth", "pct"),
             ("rd_m", "EBITDA margin, first forecast year", "ebitda_margin", "pct"),
             ("rd_dm", "EBITDA margin, last year less first", "ebitda_margin_end-ebitda_margin", "pct"),
             ("rd_da", "D&A / revenue", "da_pct", "pct"),
             ("rd_cx", "Capex / revenue, first forecast year", "capex_pct", "pct"),
             ("rd_dcx", "Capex / revenue, last year less first", "capex_pct_end-capex_pct", "pct"),
             ("rd_nw", "Working capital / revenue, today", "nwc_pct", "pct"),
             ("rd_dnw", "Working capital / revenue, long-run less today", "nwc_end-nwc_pct" if "nwc_end" in wb.defined_names
              else "0", "pct"),
             ("rd_tax", "Tax rate (marginal, the last year)", "tax_rate", "pct"),
             ("rd_tax0", "Tax rate, first forecast year", "tax_rate_start" if "tax_rate_start" in wb.defined_names
              else "tax_rate", "pct"), ("rd_gt", "Terminal growth", "terminal_growth", "pct"),
             ("rd_w", "WACC", "dcf_wacc", "pct"),
             ("rd_dwt", "WACC less terminal WACC (the long-run risk-free step-down and any country risk premium fade)",
              "dcf_wacc-dcf_wacc_t" if "dcf_wacc_t" in wb.defined_names else "0", "pct"),
             ("rd_roll", "Roll-forward of equity to the valuation date (x)", "dcf_roll" if "dcf_roll" in wb.defined_names else "1", "num"),
             ("rd_div", "Dividends paid since the year end (m)", "dividends_since_fye" if "dividends_since_fye" in wb.defined_names else "0", "usd"),
             ("rd_rs", "Return on new capital less terminal WACC", "ronic_spread" if VDR else "0", "pct"), ("rd_mid", "Mid-year discounting (1 = on)", "mid_year", "int"),
             ("rd_debt", "Debt and leases, and minorities when they are a claim at book (m)",
              "total_debt" + ("" if "nci_share" in wb.defined_names else "+nci_claims")
              + ("+lease_liabilities" if "lease_liabilities" in wb.defined_names else "")
              + ("+staff_obligations" if "staff_obligations" in wb.defined_names else ""), "usd"),
             ("rd_inv", "Non-operating investments (m)", "non_op_investments", "usd"),
             ("rd_ncis", "Minorities' share of the equity value", "nci_share" if "nci_share" in wb.defined_names else "0", "pct"),
             ("rd_cash", "Cash and non-operating investments (m)", "cash+non_op_investments", "usd"),
             ("rd_sh", "Diluted shares (m)", "diluted_shares", "num")]
    for nm, lab, src, fmt in links:
        rd.cell(row=r, column=1, value=lab)
        put(rd, f"B{r}", f"={src}", fmt, nm)
        rd.cell(row=r, column=3, value=f"Link to the model input {src}" if not src.replace(".", "").isdigit()
                else "Not used by this model (0 or 1)")
        r += 1
    rd.cell(row=r, column=1, value="Forecast year (period)")
    ncols = p.n
    cols = [B.get_column_letter(2 + i) for i in range(ncols)]
    trow, dprow = r, r + 1
    for c in cols:
        put(rd, f"{c}{trow}", f"=COLUMN()-COLUMN($A${trow})", "int")   # a range over its own cell reads as a circular reference
    rd.cell(row=dprow, column=1, value="Discount period (years, mid-year convention)")
    for c in cols:
        put(rd, f"{c}{dprow}", f"={c}{trow}-rd_mid/2", "num")
    T = f"{q(rd.title)}!$B${trow}:${cols[-1]}${trow}"          # sheet-qualified: the expression is also used on Market check
    DP = f"{q(rd.title)}!$B${dprow}:${cols[-1]}${dprow}"
    r = dprow + 1
    rd.cell(row=r, column=1, value="Number of forecast years")
    put(rd, f"B{r}", f"=MAX({T})", "int", "rd_n")
    r += 1
    rd.cell(row=r, column=1, value="Discount period of the final year")
    put(rd, f"B{r}", f"=INDEX({DP},1,rd_n)", "num", "rd_dpn")
    r += 1

    def price_expr(g="rd_g", m="rd_m", w="rd_w", gt="rd_gt"):
        g, m, w, gt = (f"({x})" for x in (g, m, w, gt))        # an expression such as rd_gt+0.01 must stay one term
        nm1 = "MAX(1,rd_n-1)"
        l0, lt = f"LN(1+{g})", "LN(1+rd_gtf)"

        def rev(t):                                            # closed form of the model's fading growth row
            return f"rd_rb*EXP(({t})*{l0}+rd_fade*({lt}-{l0})*({t})*(({t})-1)/(2*{nm1}))"

        def k(t):                                              # cash margin: EBITDA margin less tax on EBIT less capex
            mt = f"({m}+rd_dm*(({t})-1)/{nm1})"
            cx = f"(rd_cx+rd_dcx*(({t})-1)/{nm1})"
            tx = f"(rd_tax0+(rd_tax-rd_tax0)*(({t})-1)/{nm1})"
            return f"({mt}-{tx}*(({mt}-rd_da)+ABS({mt}-rd_da))/2-{cx})"
        lv = lambda t: f"(rd_nw+rd_dnw*((({t})+rd_n-1)-ABS(({t})-rd_n+1))/2/MAX(1,rd_n-1))"  # noqa: E731
        fcf = lambda t: f"({rev(t)}*{k(t)}-({lv(t)}*{rev(t)}-{lv(f'({t})-1')}*{rev(f'({t})-1')}))"  # noqa: E731
        wt = f"({w}-rd_dwt)"
        pv = f"SUMPRODUCT({fcf(T)}*EXP(-{B.disc_exp(T, w, wt, 'rd_mid', 'rd_n')}))"
        dfn = f"EXP(-{B.disc_exp('rd_n', w, wt, 'rd_mid', 'rd_n')})"
        if VDR:                                                # NOPAT(n) x (1+g)(1 - g / RONIC) / (WACC_t - g)
            mt = f"({m}+rd_dm)"
            nop = f"{rev('rd_n')}*(({mt}-rd_da)-rd_tax*(({mt}-rd_da)+ABS({mt}-rd_da))/2)"
            tv = f"{nop}*(1+{gt})*(1-{gt}/({w}-rd_dwt+rd_rs))/({w}-rd_dwt-{gt})*{dfn}"
        else:
            tv = f"({rev('rd_n')}*{k('rd_n')}-(rd_nw+rd_dnw)*{rev('rd_n')}*{gt}/(1+{gt}))*(1+{gt})/({w}-rd_dwt-{gt})*{dfn}"
        return f"(((({pv}+{tv})-rd_debt+rd_cash)*(1-rd_ncis)+rd_inv*rd_ncis)*rd_roll-rd_div)/rd_sh"
    rd.cell(row=r, column=1, value="Shadow DCF: value per share at the model's inputs")
    put(rd, f"B{r}", "=" + price_expr(), "usd2", "mc_shadow_base")
    rd.cell(row=r, column=3, value="Must equal the DCF's value per share (a check on the Checks tab)")
    r += 1
    rd.cell(row=r, column=1, value="Price the solvers aim for: the market price, else the consensus target, else the DCF's own value")
    put(rd, f"B{r}", "=IF(ISNUMBER(mc_px),mc_px,IF(ISNUMBER(mc_tp),mc_tp,dcf_per_share))", "usd2", "rd_target")
    r += 1
    rd.cell(row=r, column=1, value="A price to aim for was given (1 = yes)")
    put(rd, f"B{r}", "=IF(OR(ISNUMBER(mc_px),ISNUMBER(mc_tp)),1,0)", "int", "rd_has")
    r += 2
    B.section(rd, r, "Search ranges for the solvers (inputs)", 6)
    r += 1
    br = {}
    for key, lab, val in (("g_lo", "Revenue growth, lowest tried", BRACKET["g"][0]), ("g_hi", "Revenue growth, highest tried", BRACKET["g"][1]),
                          ("m_lo", "EBITDA margin, lowest tried", BRACKET["m"][0]), ("m_hi", "EBITDA margin, highest tried", BRACKET["m"][1]),
                          ("w_gap", "WACC, lowest tried is terminal growth plus", BRACKET["w_gap"]),
                          ("w_hi", "WACC, highest tried", BRACKET["w_hi"]), ("gt_lo", "Terminal growth, lowest tried", BRACKET["gt_lo"])):
        rd.cell(row=r, column=1, value=lab)
        inp(rd, f"B{r}", val, "pct", f"rd_{key}")
        rd.cell(row=r, column=3, value="Search range only: it does not change the model")
        br[key] = f"rd_{key}"
        r += 1
    rd.cell(row=r, column=1, value="Terminal growth, highest tried is WACC minus")
    put(rd, f"B{r}", "=rd_w_gap", "pct", "rd_gt_gap")
    r += 2
    solvers = {}
    for var, label in VARS:
        lo_e = {"g": "rd_g_lo", "m": "rd_m_lo", "w": "rd_gt+rd_dwt+rd_w_gap", "gt": "rd_gt_lo"}[var]
        hi_e = {"g": "rd_g_hi", "m": "rd_m_hi", "w": "rd_w_hi", "gt": "rd_w-rd_dwt-rd_gt_gap"}[var]
        B.section(rd, r, f"Solver: {label.lower()} that makes the DCF equal the market price", 6)
        r += 1
        rd.cell(row=r, column=1, value="Result")
        res_r = r
        rd.cell(row=r + 1, column=1, value="Status")
        stat_r = r + 1
        rd.cell(row=r + 2, column=1, value="Direction (+1: value rises with the input, -1: falls)")
        dir_r = r + 2
        rd.cell(row=r + 3, column=1, value="Value per share at the lowest and highest tried")
        ends_r = r + 3
        B.header(rd, r + 5, ["Step", "Lowest", "Highest", "Midpoint", "Value minus target"])
        first = r + 6
        last = first + ITER - 1
        kw = lambda x: {var: x}  # noqa: E731
        f_of = lambda x: price_expr(**kw(x))  # noqa: E731
        put(rd, f"B{ends_r}", "=" + f_of(f"B{first}"), "usd2")
        put(rd, f"C{ends_r}", "=" + f_of(f"C{first}"), "usd2")
        put(rd, f"B{dir_r}", f"=SIGN(C{ends_r}-B{ends_r})", "int")
        for i in range(ITER):
            row = first + i
            put(rd, f"A{row}", f"=ROW()-ROW($A${first - 1})", "int")       # a counter, not a typed figure
            if i == 0:
                put(rd, f"B{row}", f"={lo_e}", "pct")
                put(rd, f"C{row}", f"={hi_e}", "pct")
            else:
                put(rd, f"B{row}", f"=IF($B${dir_r}*E{row - 1}<0,D{row - 1},B{row - 1})", "pct")
                put(rd, f"C{row}", f"=IF($B${dir_r}*E{row - 1}<0,C{row - 1},D{row - 1})", "pct")
            put(rd, f"D{row}", f"=AVERAGE(B{row},C{row})", "pct")
            put(rd, f"E{row}", "=" + f_of(f"D{row}") + "-rd_target", "usd2")
        reach = f"AND(rd_target>=MIN(B{ends_r},C{ends_r}),rd_target<=MAX(B{ends_r},C{ends_r}))"
        put(rd, f"B{stat_r}", f'=IF(rd_has=0,"no market price",IF({reach},"solved","price outside the search range"))')
        put(rd, f"B{res_r}", f'=IF(B{stat_r}="solved",AVERAGE(B{last},C{last}),"n/a")', "pct", f"rd_imp_{var}")
        # the price at the solved value, for the proof on the Checks tab
        rd.cell(row=res_r, column=3, value="Value per share at the solved input")
        put(rd, f"D{res_r}", f'=IF(B{stat_r}="solved",{f_of(f"B{res_r}")},"n/a")', "usd2", f"rd_proof_{var}")
        solvers[var] = {"result": f"rd_imp_{var}", "proof": f"rd_proof_{var}"}
        r = last + 3
    rd.column_dimensions["A"].width = 62
    for c in "BCDEF":
        rd.column_dimensions[c].width = 16
    rd.column_dimensions["C"].width = 18

    # ---------------- Market check tab ----------------------------------------------------------------------------
    ws.column_dimensions["A"].width = 56
    for c in "BCDEF":
        ws.column_dimensions[c].width = 15
    ws.column_dimensions["G"].width = 120
    B.title(ws, f"Market check: the DCF against what the market and analysts think ({cur} per share)", 1)
    ws["A2"] = ("The model's assumptions are never changed to match the market. Both views are shown and you decide. "
                "REVIEW means look again; these rows do not fail the master check.")
    ws["A2"].font = note_font
    r = 4
    B.section(ws, r, "Market inputs (blue: given or looked up, each with its source and date)", 7)
    r += 1
    B.header(ws, r, ["Input", "Value", "As of", "", "", "", "Source"])
    r += 1

    def minput(label, value, fmt, name, asof="", source=""):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        inp(ws, f"B{r}", value, fmt, name)
        ws.cell(row=r, column=3, value=(asof or "date not stated") if value is not None else None)
        ws.cell(row=r, column=7, value=source or None)
        r += 1
    minput(f"Market price per share ({cur})", mi.price, "num2", "mc_price", mi.price_date,
           mi.price_source or "Not given")
    minput(f"Consensus target price per share ({cur})", mi.target, "num2", "mc_target", mi.target_date,
           mi.target_source or "Not given. Analyst consensus is only ever given by the user, never looked up or guessed")
    minput("Consensus EV / EBITDA (x)", mi.cons_ev_ebitda, "x", "mc_cons_ev_ebitda", mi.target_date,
           mi.cons_source or mi.target_source or "Not given")
    minput("Consensus P/E (x)", mi.cons_pe, "x", "mc_cons_pe", mi.target_date,
           mi.cons_source or mi.target_source or "Not given")
    ws.cell(row=r, column=1, value="Shares outstanding for the market cap (m)")
    if mi.shares_m:
        inp(ws, f"B{r}", mi.shares_m, "num", "mc_shares")
        ws.cell(row=r, column=7, value=mi.shares_source or "Given by the user")
    else:
        put(ws, f"B{r}", "=diluted_shares", "num", "mc_shares")
        ws.cell(row=r, column=7, value="The share count the DCF uses (see its source on the Inputs tab); send "
                                       "shares_outstanding_m for the current count")
    r += 1
    ws.cell(row=r, column=1, value="Status")
    put(ws, f"B{r}", f'=IF(AND(mc_shares_ok=0,OR(ISNUMBER(mc_price),ISNUMBER(mc_target))),"{NO_SHARES}",'
                     f'IF(ISNUMBER(mc_price),"Market price given","{ASK.format(cur=cur)}"))')
    ws[f"B{r}"].font = Font(name=B.FONT, bold=True)
    r += 1
    ws.cell(row=r, column=1, value="A share count was read or given (1 = yes)")
    inp(ws, f"B{r}", 1 if ctx.get("shares_known", True) else 0, "int", "mc_shares_ok")
    ws.cell(row=r, column=7, value="Without one the value per share is not a per-share figure, so no price comparison is made")
    r += 1
    ws.cell(row=r, column=1, value="Price used in the comparison")
    put(ws, f"B{r}", '=IF(AND(mc_shares_ok=1,ISNUMBER(mc_price)),mc_price,"n/a")', "num2", "mc_px")
    r += 1
    ws.cell(row=r, column=1, value="Consensus target used in the comparison")
    put(ws, f"B{r}", '=IF(AND(mc_shares_ok=1,ISNUMBER(mc_target)),mc_target,"n/a")', "num2", "mc_tp")
    r += 2

    # ---- yardsticks
    B.section(ws, r, "Yardsticks and thresholds (blue, each cited)", 7)
    r += 1
    B.header(ws, r, ["Yardstick", "Value", "", "", "", "", "Source"])
    r += 1

    def yard(label, value, fmt, name, source):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        inp(ws, f"B{r}", value, fmt, name)
        ws.cell(row=r, column=7, value=source)
        r += 1
    own = "meshpool default: a flag threshold, change it to suit the case"
    yard("Gap flagged above (+/-)", GAP_LIMIT, "pct", "mc_gap_limit", own + " (about 25 to 30%)")
    yard("Terminal value share of EV flagged above", TV_MAX, "pct", "mc_tv_max", own + " (the Alerts tab uses the same 75%)")
    yard("Room wanted between WACC and terminal growth", MIN_SPREAD, "pct", "mc_min_spread", own)
    yard("Tax rate may differ from statutory by", TAX_TOL, "pct", "mc_tax_tol", own)
    yard("Beta for the low end of the WACC band (x)", BETA_LOW, "0.00", "mc_beta_low", own)
    yard("Beta for the high end of the WACC band (x)", BETA_HIGH, "0.00", "mc_beta_high", own)
    yard("Sector multiple band, low (x the average)", MULT_LOW, "0.00", "mc_mult_lo", own)
    yard("Sector multiple band, high (x the average)", MULT_HIGH, "0.00", "mc_mult_hi", own)
    yard("Lowest exit multiple the band allows (x)", EXIT_FLOOR, "0.0", "mc_exit_floor", own + " (the release gate's floor)")
    for var, lab in (("g", "Revenue growth"), ("m", "EBITDA margin"), ("w", "WACC"), ("gt", "Terminal growth")):
        yard(f"Plausible swing, {lab.lower()} (+/-)", SWING[var], "pct", f"mc_swing_{var}",
             own + ": used to rank which input explains the gap")
    ws.cell(row=r, column=1, value="Country")
    ws.cell(row=r, column=2, value=ct["name"] if ct else None)
    ws.cell(row=r, column=7, value=("Given by the user" if ctx["market"].country else f"Taken from the statements' currency ({cur})") if ct
            else "Not given: the country yardsticks below stay empty")
    r += 1
    nan_ = None
    yard("Long-run real GDP growth", ct["real_growth"] if ct else nan_, "pct", "mc_real", REF.IMF_SOURCE)
    yard("Long-run CPI inflation, the country", ct["inflation"] if ct else nan_, "pct", "mc_infl", REF.IMF_SOURCE)
    yard("Long-run CPI inflation, United States", REF.COUNTRIES["united states"]["inflation"], "pct", "mc_infl_us", REF.IMF_SOURCE)
    ws.cell(row=r, column=1, value="Long-run nominal GDP growth")
    put(ws, f"B{r}", '=IF(AND(ISNUMBER(mc_real),ISNUMBER(mc_infl)),(1+mc_real)*(1+mc_infl)-1,"n/a")', "pct", "mc_nominal")
    ws.cell(row=r, column=7, value="(1 + real growth) x (1 + inflation) - 1")
    r += 1
    rf_usd = ctx.get("rf_usd")
    yard("Risk-free rate in US dollars", rf_usd, "pct", "mc_rf_usd", ctx.get("rf_source") or "Not available")
    ws.cell(row=r, column=1, value="Risk-free rate in the country's currency")
    if ctx.get("rf_local_obs"):
        inp(ws, f"B{r}", ctx["rf_local_obs"], "pct", "mc_rf_local")
        ws.cell(row=r, column=7, value=(ctx.get("rf_local_obs_note") or "Today's local rate") +
                                       " (the band is on today's rates, like the WACC it tests)")
    else:
        put(ws, f"B{r}", '=IF(AND(ISNUMBER(mc_rf_usd),ISNUMBER(mc_infl)),(1+mc_rf_usd)*(1+mc_infl)/(1+mc_infl_us)-1,"n/a")', "pct", "mc_rf_local")
        ws.cell(row=r, column=7, value="The dollar rate carried over with the inflation difference (Damodaran's way to a local risk-free rate)")
    r += 1
    yard("Mature-market equity risk premium", ctx.get("erp") or mature_erp(), "pct", "mc_erp",
         "The model's researched premium" if ctx.get("erp") else
         REF.COUNTRY_SOURCE + " (United States total premium less its country premium)")
    yard("Country risk premium", ct["crp"] if ct else nan_, "pct", "mc_crp",
         REF.COUNTRY_SOURCE + ("; " + ct["crp_note"] if ct and ct.get("crp_note") else ""))
    ps_ = ctx.get("profit_share") or 0.0
    yard("Statutory corporate tax rate" + (" plus employee profit share" if ps_ else ""),
         (ct["tax"] + ps_ * (1 - ct["tax"])) if ct else nan_, "pct", "mc_tax_stat",
         REF.COUNTRY_SOURCE + ("; employee profit share: Companies Law 159 of 1981" if ps_ else ""))
    ws.cell(row=r, column=1, value="Sector")
    ws.cell(row=r, column=2, value=ind["name"] if ind else None)
    ws.cell(row=r, column=7, value="Matched to Damodaran's industry names" if ind else "Not given: the sector yardstick below stays empty")
    r += 1
    yard("Sector EV / EBITDA (x): " + ((ind or {}).get("basis") or "the US sector average"),
         ind["ev_ebitda"] if ind else nan_, "x", "mc_sector_mult",
         "Inputs tab (exit multiple), from Damodaran's Emerging Markets industry data" if (ind or {}).get("basis")
         else REF.INDUSTRY_SOURCE)
    r += 1

    # ---- DCF against the market
    B.section(ws, r, "The DCF against the market", 7)
    r += 1
    B.header(ws, r, ["Measure", "Value", "", "", "", "", "How it is worked out"])
    r += 1

    def line(label, expr, fmt, name=None, how=""):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        put(ws, f"B{r}", expr, fmt, name)
        ws.cell(row=r, column=7, value=how or None)
        r += 1
    line(f"DCF value per share ({cur})", "=dcf_per_share", "num2", "mc_dcf", "From the DCF tab")
    line("Gap to the market price (DCF / price - 1)", '=IF(ISNUMBER(mc_px),mc_dcf/mc_px-1,"n/a")', "pct", "mc_gap_price")
    line("Gap to the consensus target (DCF / target - 1)", '=IF(ISNUMBER(mc_tp),mc_dcf/mc_tp-1,"n/a")', "pct", "mc_gap_target")
    line("Market price against the consensus target (target / price - 1)",
         '=IF(AND(ISNUMBER(mc_px),ISNUMBER(mc_tp)),mc_tp/mc_px-1,"n/a")', "pct", "mc_target_upside")
    line("Market cap (m)", '=IF(AND(ISNUMBER(mc_px),ISNUMBER(mc_shares)),mc_px*mc_shares,"n/a")', "usd", "mc_mcap", "Price x shares")
    line("Net debt and other claims (m)", "=total_debt+nci_claims-cash-non_op_investments"
         + ("+lease_liabilities" if "lease_liabilities" in wb.defined_names else ""), "usd", "mc_net_debt",
         "Debt and non-controlling interests less cash and non-operating investments, from the model")
    line("Market enterprise value (m)", '=IF(ISNUMBER(mc_mcap),mc_mcap+mc_net_debt,"n/a")', "usd", "mc_ev", "Market cap + net debt")
    line("DCF enterprise value (m)", "=dcf_ev", "usd", "mc_dcf_ev", "From the DCF tab")
    line("DCF enterprise value against the market's", '=IF(ISNUMBER(mc_ev),mc_dcf_ev/mc_ev-1,"n/a")', "pct", "mc_gap_ev")
    line("Widest gap (to the price or the target), signed",
         '=IF(AND(ISNUMBER(mc_gap_price),ISNUMBER(mc_gap_target)),IF(ABS(mc_gap_price)>=ABS(mc_gap_target),mc_gap_price,mc_gap_target),'
         'IF(ISNUMBER(mc_gap_price),mc_gap_price,IF(ISNUMBER(mc_gap_target),mc_gap_target,"n/a")))', "pct", "mc_gap_signed")
    line("Widest gap, absolute", '=IF(ISNUMBER(mc_gap_signed),ABS(mc_gap_signed),"n/a")', "pct", "mc_gap_worst")
    line("The widest gap is to the", '=IF(ISNUMBER(mc_gap_signed),IF(AND(ISNUMBER(mc_gap_price),mc_gap_signed=mc_gap_price),"market price","consensus target"),"n/a")',
         None, "mc_gap_who")
    ws.cell(row=r, column=1, value="Status")
    put(ws, f"B{r}", '=IF(NOT(ISNUMBER(mc_gap_worst)),"NOT GIVEN",IF(mc_gap_worst>mc_gap_limit,"REVIEW","OK"))', None, "mc_gap_flag")
    r += 2

    # ---- implied multiples
    B.section(ws, r, "Implied multiples: the DCF's against the market's", 7)
    r += 1
    B.header(ws, r, ["Multiple", "DCF-implied", "Market", "Consensus", "DCF vs market", "", "Denominator"])
    r += 1
    names = hist["names"]
    last = ctx["last"]
    sm = "h_to_m"
    ebitda_n = f"h_ebitda_{last}" if ("ebitda", last) in names else None
    ni_n = f"h_net_income_{last}" if ("net_income", last) in names else None
    ebitda_f1 = None
    if dcf and "ebitda" in dcf.get("rows", {}):
        ebitda_f1 = True
        B.define_name(wb, "mc_ebitda_fy1", f"{q(dcf['sheet_name'])}!${dcf['cols'][0]}${dcf['rows']['ebitda']}")
    eps_expr = f"({ni_n}*{sm}/mc_shares)" if ni_n else None
    mult_rows = {}

    def mrow(key, label, dcf_e, mkt_e, cons, den_label):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        put(ws, f"B{r}", dcf_e if dcf_e else '="n/a"', "x", f"mc_{key}_dcf")
        put(ws, f"C{r}", mkt_e if mkt_e else '="n/a"', "x", f"mc_{key}_mkt")
        put(ws, f"D{r}", f"=IF(ISNUMBER({cons}),{cons},\"n/a\")" if cons else '="n/a"', "x")
        put(ws, f"E{r}", f'=IF(AND(ISNUMBER(B{r}),ISNUMBER(C{r})),B{r}/C{r}-1,"n/a")', "pct", f"mc_{key}_gap")
        ws.cell(row=r, column=7, value=den_label)
        mult_rows[key] = r
        r += 1
    mrow("ev_ebitda", f"EV / EBITDA, FY{last}A", f'=IF({ebitda_n}*{sm}>0,mc_dcf_ev/({ebitda_n}*{sm}),"n/a")' if ebitda_n else None,
         f'=IF(AND(ISNUMBER(mc_ev),{ebitda_n}*{sm}>0),mc_ev/({ebitda_n}*{sm}),"n/a")' if ebitda_n else None, "mc_cons_ev_ebitda",
         f"EBITDA of the last reported year (operating profit plus D&A), in {cur} m" if ebitda_n else "EBITDA could not be built from the statements")
    mrow("ev_ebitda1", "EV / EBITDA, first forecast year", f'=IF(mc_ebitda_fy1>0,mc_dcf_ev/mc_ebitda_fy1,"n/a")' if ebitda_f1 else None,
         f'=IF(AND(ISNUMBER(mc_ev),mc_ebitda_fy1>0),mc_ev/mc_ebitda_fy1,"n/a")' if ebitda_f1 else None, None,
         "The DCF's first forecast year EBITDA (a placeholder growth rate unless you replaced it)")
    mrow("ev_sales", f"EV / Sales, FY{last}A", '=IF(revenue_base>0,mc_dcf_ev/revenue_base,"n/a")',
         '=IF(AND(ISNUMBER(mc_ev),revenue_base>0),mc_ev/revenue_base,"n/a")', None, f"Revenue of the last reported year, in {cur} m")
    mrow("pe", f"P/E, FY{last}A", f'=IF({eps_expr}>0,mc_dcf/{eps_expr},"n/a")' if eps_expr else None,
         f'=IF(AND(ISNUMBER(mc_px),{eps_expr}>0),mc_px/{eps_expr},"n/a")' if eps_expr else None, "mc_cons_pe",
         "Profit for the year / shares (the share count above)" if eps_expr else "Profit for the year was not read")
    ws.cell(row=r, column=1, value="Consensus multiples are only shown when you give them; they are never looked up.").font = note_font
    r += 2

    # ---- reverse DCF summary
    B.section(ws, r, "What the market price implies (reverse DCF: one input at a time, the others held)", 7)
    r += 1
    B.header(ws, r, ["Input", "Model", "Market needs", "Change", "Plausible swing (+/-)", "Gap closed by the swing", "Reading"])
    r += 1
    rev_first = r
    slope = {"g": 1, "m": 1, "w": -1, "gt": 1}
    price_at = lambda var, x: "(" + _sub_price(price_expr, var, x) + ")"  # noqa: E731
    base_names = {"g": "rd_g", "m": "rd_m", "w": "rd_w", "gt": "rd_gt"}
    for var, label in VARS:
        ws.cell(row=r, column=1, value=label)
        put(ws, f"B{r}", f"={base_names[var]}", "pct")
        put(ws, f"C{r}", f"={solvers[var]['result']}", "pct", f"mc_need_{var}")
        put(ws, f"D{r}", f'=IF(ISNUMBER(C{r}),C{r}-B{r},"n/a")', "pct")
        put(ws, f"E{r}", f"=mc_swing_{var}", "pct")
        d = f"{slope[var]}*SIGN(rd_target-mc_shadow_base)"
        put(ws, f"F{r}", f'=IF(AND(rd_has=1,rd_target<>mc_shadow_base),({price_at(var, f"{base_names[var]}+{d}*E{r}")}-mc_shadow_base)/(rd_target-mc_shadow_base),"n/a")',
            "pct", f"mc_closed_{var}")
        put(ws, f"G{r}", f'=IF(NOT(ISNUMBER(C{r})),IF(rd_has=0,"No market price given","The market price cannot be reached by this input alone"),'
                          f'"The market price needs "&TEXT(C{r},"0.0%")&" here against the model\'s "&TEXT(B{r},"0.0%")&"; a move of "&ROUND(E{r}*100,1)&" points closes "&IF(ISNUMBER(F{r}),TEXT(F{r},"0%"),"n/a")&" of the gap")')
        r += 1
    rev_last = r - 1
    ws.cell(row=r, column=1, value="Input that closes most of the gap within its swing")
    put(ws, f"B{r}", f'=IF(COUNT(F{rev_first}:F{rev_last})=0,"n/a",INDEX(A{rev_first}:A{rev_last},MATCH(MAX(F{rev_first}:F{rev_last}),F{rev_first}:F{rev_last},0)))',
        None, "mc_driver")
    r += 1
    ws.cell(row=r, column=1, value="The reading")
    put(ws, f"B{r}", f'=IF(mc_gap_flag="NOT GIVEN",IF(mc_shares_ok=0,"{NO_SHARES}","'
                     f'{ASK.format(cur=cur)}"),IF(mc_gap_flag="OK","The DCF is within "&TEXT(mc_gap_limit,"0%")&" of the market, so the model and the market broadly agree.",'
                     f'"The DCF is "&TEXT(mc_gap_worst,"0%")&IF(mc_gap_signed>0," above"," below")&" the "&mc_gap_who&" (limit "&TEXT(mc_gap_limit,"0%")&"), a wide gap. The DCF has not been changed to match."'
                     f'&IF(mc_driver="n/a",""," The input that closes most of it within its plausible swing is "&mc_driver&".")))',
        None, "mc_reading")
    ws[f"B{r}"].alignment = Alignment(wrap_text=False)
    r += 2

    # ---- the critique
    B.section(ws, r, "Assumption critique (a plain line with the number and the yardstick)", 7)
    r += 1
    B.header(ws, r, ["Check", "Model", "Yardstick low", "Yardstick high", "Status", "", "In plain words"])
    r += 1
    crit_rows = {}
    pc = '"0.0%"'

    def crow(key, label, val, lo, hi, test, ok_line, miss_line, miss_cond, fmt="pct"):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        put(ws, f"B{r}", val, fmt)
        put(ws, f"C{r}", lo if lo else '="n/a"', fmt)
        put(ws, f"D{r}", hi if hi else '="n/a"', fmt)
        put(ws, f"E{r}", f'=IF({miss_cond},"NOT GIVEN",IF({test},"OK","REVIEW"))')
        put(ws, f"G{r}", f'=IF(E{r}="NOT GIVEN","{miss_line}",{ok_line})')
        crit_rows[key] = r
        r += 1
    T_ = lambda ref: f"TEXT({ref},{pc})"  # noqa: E731
    crow("g_vs_gdp", "Terminal growth against long-run nominal GDP growth", "=terminal_growth", None, "=mc_nominal",
         f"terminal_growth<=mc_nominal",
         f'"Terminal growth is "&{T_("terminal_growth")}&" against long-run nominal GDP growth of "&{T_("mc_nominal")}&" for {ct["name"] if ct else ""} ("&{T_("mc_real")}&" real plus "&{T_("mc_infl")}&" inflation, IMF WEO October 2026); it should not be higher."',
         "Country not given, so terminal growth could not be set against its long-run GDP growth: send country.", "NOT(ISNUMBER(mc_nominal))")
    WT = "dcf_wacc_t" if "dcf_wacc_t" in wb.defined_names else "dcf_wacc"
    crow("g_vs_wacc", "Terminal growth well below WACC", f"={WT}-terminal_growth", "=mc_min_spread", None,
         f"{WT}-terminal_growth>=mc_min_spread",
         f'"Terminal growth is "&{T_("terminal_growth")}&" and the terminal WACC is "&{T_(WT)}&", a gap of "&{T_(WT + "-terminal_growth")}&"; keep at least "&{T_("mc_min_spread")}&" or the terminal value becomes very large and fragile."',
         "", "FALSE")
    dw_kd = "debt_weight*cost_of_debt*(1-" + ("tax_shield_rate" if "tax_shield_rate" in wb.defined_names else "tax_rate") + ")"
    band = lambda beta: f"((1-debt_weight)*(mc_rf_local+{beta}*mc_erp+mc_crp)+{dw_kd})"  # noqa: E731
    crow("wacc_band", "WACC within a sensible band for the currency", "=dcf_wacc", f"={band('mc_beta_low')}", f"={band('mc_beta_high')}",
         f"AND(dcf_wacc>={band('mc_beta_low')},dcf_wacc<={band('mc_beta_high')})",
         f'"WACC is "&{T_("dcf_wacc")}&" against a sensible {ct["currency"] if ct else ""} band of "&{T_(band("mc_beta_low"))}&" to "&{T_(band("mc_beta_high"))}&": risk-free "&{T_("mc_rf_local")}&" in {ct["currency"] if ct else ""} plus beta "&TEXT(mc_beta_low,"0.0")&" to "&TEXT(mc_beta_high,"0.0")&" times a "&{T_("mc_erp")}&" equity risk premium plus "&{T_("mc_crp")}&" country risk, at "&TEXT(debt_weight,"0%")&" debt (Damodaran, January 2026)."',
         "Country not given, so WACC could not be set against a band for its currency: send country.",
         "NOT(AND(ISNUMBER(mc_rf_local),ISNUMBER(mc_crp)))")
    crow("tv_share", "Terminal value share of EV", "=dcf_tv_share", None, "=mc_tv_max", "dcf_tv_share<=mc_tv_max",
         f'"Terminal value is "&{T_("dcf_tv_share")}&" of enterprise value; above "&TEXT(mc_tv_max,"0%")&" most of the value sits beyond the forecast."',
         "", "FALSE")
    if dcf and "impl_mult" in dcf.get("rows", {}):
        B.define_name(wb, "mc_impl_mult", f"{q(dcf['sheet_name'])}!$B${dcf['rows']['impl_mult']}")
        impl = "mc_impl_mult"
    else:
        impl = '"n/a"'
    sec = f'{ind["name"] if ind else ""}'
    basis_txt = (ind or {}).get("basis", "the US sector average")
    crow("exit_mult", "Implied exit multiple against the sector", f"={impl}",
         f'=IF(ISNUMBER(mc_sector_mult),MAX(mc_sector_mult*mc_mult_lo,mc_exit_floor),"n/a")',
         '=IF(ISNUMBER(mc_sector_mult),mc_sector_mult*mc_mult_hi,"n/a")',
         f"AND(mc_impl_mult>=MAX(mc_sector_mult*mc_mult_lo,mc_exit_floor),mc_impl_mult<=mc_sector_mult*mc_mult_hi)" if impl == "mc_impl_mult" else "FALSE",
         f'"The terminal value implies "&TEXT({impl},"0.0")&"x EV/EBITDA at exit against "&TEXT(mc_sector_mult,"0.0")&"x for {sec} ("&TEXT(MAX(mc_sector_mult*mc_mult_lo,mc_exit_floor),"0.0")&"x to "&TEXT(mc_sector_mult*mc_mult_hi,"0.0")&"x band around {basis_txt}, Damodaran January 2026)."',
         "Industry not given, so the implied exit multiple could not be set against its sector: send industry.",
         "OR(NOT(ISNUMBER(mc_sector_mult)),NOT(ISNUMBER(" + impl + ")))", "x")
    mrange = _hist_range(wb, hist, "EBITDA margin")
    grange = _hist_range(wb, hist, "Revenue growth")
    crow("margin_hist", "Forecast EBITDA margin against the company's history", "=ebitda_margin",
         f"=MIN({mrange})" if mrange else None, f"=MAX({mrange})" if mrange else None,
         f"AND(ebitda_margin>=MIN({mrange})-0.000001,ebitda_margin<=MAX({mrange})+0.000001)" if mrange else "FALSE",
         (f'"The forecast EBITDA margin is "&{T_("ebitda_margin")}&" against "&{T_(f"MIN({mrange})")}&IF(MIN({mrange})=MAX({mrange}),""," to "&{T_(f"MAX({mrange})")})&IF(COUNT({mrange})=1," in the only reported year"," in the last "&COUNT({mrange})&" reported years")&"."' if mrange else '""'),
         "No EBITDA margin history was read from the statements.", f"COUNT({mrange})=0" if mrange else "TRUE")
    crow("growth_hist", "Forecast revenue growth against the company's history", "=rev_growth",
         f"=MIN({grange})" if grange else None, f"=MAX({grange})" if grange else None,
         f"AND(rev_growth>=MIN({grange})-0.000001,rev_growth<=MAX({grange})+0.000001)" if grange else "FALSE",
         (f'"The forecast revenue growth is "&{T_("rev_growth")}&" a year against "&{T_(f"MIN({grange})")}&IF(MIN({grange})=MAX({grange}),""," to "&{T_(f"MAX({grange})")})&IF(COUNT({grange})=1," in the only reported year"," in the last "&COUNT({grange})&" reported years")&" (in {cur}, inflation included)."' if grange else '""'),
         "Fewer than two years of revenue were read, so there is no growth history.", f"COUNT({grange})=0" if grange else "TRUE")
    crow("tax", "Tax rate against the statutory rate", "=tax_rate", "=IF(ISNUMBER(mc_tax_stat),mc_tax_stat-mc_tax_tol,\"n/a\")",
         "=IF(ISNUMBER(mc_tax_stat),mc_tax_stat+mc_tax_tol,\"n/a\")", "ABS(tax_rate-mc_tax_stat)<=mc_tax_tol",
         f'"The tax rate is "&{T_("tax_rate")}&" against a statutory rate of "&{T_("mc_tax_stat")}&" in {ct["name"] if ct else ""} (Damodaran, January 2026); within "&ROUND(mc_tax_tol*100,1)&" points counts as in line."',
         "Country not given, so the tax rate could not be set against the statutory rate: send country.", "NOT(ISNUMBER(mc_tax_stat))")
    ws.freeze_panes = "B4"

    # ---------------- the Checks tab -----------------------------------------------------------------------------
    B.add_check(wb, "Market check: the shadow DCF reproduces the model's value per share", "=mc_shadow_base-dcf_per_share", tol=0.01)
    for var, label in VARS:
        B.add_check(wb, f"Market check: the solved {label.lower()} reproduces the market price",
                    f'=IF(ISNUMBER(rd_proof_{var}),rd_proof_{var}-rd_target,0)', tol=0.01)
    ch = wb["Checks"]
    r = max(c.row for c in ch["A"] if c.value is not None) + 2
    B.section(ch, r, "Market check and assumption critique (advisory: REVIEW means look again; it does not fail the master check)", 6)
    r += 1
    B.header(ch, r, ["Check", "Measured", "", "Status", "In plain words"])
    r += 1
    adv = {}

    def advisory(key, label, measured, status, words, fmt="pct"):
        nonlocal r
        ch.cell(row=r, column=1, value=label)
        put(ch, f"B{r}", measured, fmt)
        put(ch, f"D{r}", status)
        put(ch, f"E{r}", words)
        adv[key] = f"Checks!D{r}"
        r += 1
    advisory("gap_price", "DCF value per share against the market price (gap)", "=mc_gap_price",
             '=IF(ISNUMBER(mc_gap_price),IF(ABS(mc_gap_price)>mc_gap_limit,"REVIEW","OK"),"NOT GIVEN")',
             f'=IF(ISNUMBER(mc_gap_price),"The DCF is "&TEXT(ABS(mc_gap_price),"0%")&IF(mc_gap_price>0," above"," below")&" the market price of "&TEXT(mc_px,"0.00")&" (limit "&TEXT(mc_gap_limit,"0%")&")"&IF(ABS(mc_gap_price)>mc_gap_limit,": a wide gap, the assumptions were not changed to match. Input that closes most of it: "&mc_driver&". See the Market check tab.","."),IF(mc_shares_ok=0,"{NO_SHARES}","{ASK.format(cur=cur)}"))')
    advisory("gap_target", "DCF value per share against the consensus target (gap)", "=mc_gap_target",
             '=IF(ISNUMBER(mc_gap_target),IF(ABS(mc_gap_target)>mc_gap_limit,"REVIEW","OK"),"NOT GIVEN")',
             '=IF(ISNUMBER(mc_gap_target),"The DCF is "&TEXT(ABS(mc_gap_target),"0%")&IF(mc_gap_target>0," above"," below")&" the consensus target of "&TEXT(mc_tp,"0.00")&" (limit "&TEXT(mc_gap_limit,"0%")&")"&IF(ABS(mc_gap_target)>mc_gap_limit,": a wide gap, the assumptions were not changed to match.","."),"Consensus target not given: send consensus_target if you have it; it is never looked up.")')
    for key, row in crit_rows.items():
        lab = ws.cell(row=row, column=1).value
        advisory(key, lab, f"='Market check'!B{row}", f"='Market check'!E{row}", f"='Market check'!G{row}",
                 "pct" if key not in ("exit_mult",) else "x")
    ch.column_dimensions["E"].width = max(ch.column_dimensions["E"].width or 0, 14)
    return {"market_sheet": "Market check", "reverse_sheet": "Reverse DCF", "advisory": adv, "critique_rows": crit_rows,
            "gap_flag": "mc_gap_flag", "names": {"price": "mc_price", "gap_price": "mc_gap_price", "gap_target": "mc_gap_target",
                                                  "ev": "mc_ev", "driver": "mc_driver",
                                                  "implied": {v: f"mc_need_{v}" for v, _ in VARS}},
            "price_expr": price_expr}     # the shadow DCF as a formula builder: the tornado moves one input in it


def _sub_price(price_expr, var: str, x: str) -> str:
    return price_expr(**{var: x})
