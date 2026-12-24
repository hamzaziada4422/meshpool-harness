"""Bloomberg through the Terminal's Desktop API (blpapi on localhost:8194).

This only works while a Bloomberg Terminal is running and logged in on the same computer; Bloomberg offers no hosted
server for it. The blpapi library is not on PyPI's main index: Bloomberg publishes it at BLPAPI_INDEX. Meshpool installs
it into its own folder on request (install_blpapi) and never ships it.

Field mnemonics below are the commonly documented ones (FLDS<GO> on the Terminal lists them). They have NOT been run
against a live Terminal by Meshpool's authors: a mnemonic the Terminal rejects comes back as a field exception and is
reported in the result's note, never silently dropped.
"""
from __future__ import annotations

import datetime as dt
import importlib
import socket
import subprocess
import sys

from meshpool_harness import config as C
from meshpool_harness.marketdata.base import Datum, NotSupported, VendorError

HOST, PORT = "localhost", 8194
BLPAPI_INDEX = "https://blpapi.bloomberg.com/repository/releases/python/simple/"
REFDATA = "//blp/refdata"

FUNDAMENTALS = {"Revenue": "SALES_REV_TURN", "EBITDA": "EBITDA", "Operating income": "OPER_INC",
                "Net income": "NET_INCOME", "Free cash flow": "CF_FREE_CASH_FLOW",
                "Capital expenditure": "CF_CAP_EXPEND_PRPTY_ADD", "Total assets": "BS_TOT_ASSET",
                "Cash and equivalents": "BS_CASH_NEAR_CASH_ITEM", "Total debt": "SHORT_AND_LONG_TERM_DEBT"}
ESTIMATES = {"Revenue estimate": "BEST_SALES", "EBITDA estimate": "BEST_EBITDA", "EPS estimate": "BEST_EPS",
             "Net income estimate": "BEST_NET_INCOME"}
SNAPSHOT = {"Price": "PX_LAST", "Market cap": "CUR_MKT_CAP", "Enterprise value": "ENTERPRISE_VALUE",
            "Shares outstanding": "EQY_SH_OUT", "Beta": "BETA_RAW_OVERRIDABLE"}
MULTIPLES = {"Market cap": "CUR_MKT_CAP", "EV / EBITDA (LTM)": "EV_TO_T12M_EBITDA", "P / E (LTM)": "PE_RATIO",
             "EV / Sales (LTM)": "EV_TO_T12M_SALES"}
UNITS = {"CUR_MKT_CAP": "USD m", "ENTERPRISE_VALUE": "USD m", "EQY_SH_OUT": "m shares", "PX_LAST": "price"}


def ticker(t: str) -> str:
    """'AAPL' -> 'AAPL US Equity'; a full Bloomberg security ('7203 JT Equity', 'AAPL US Equity') is kept."""
    t = " ".join(str(t).split())
    if not t:
        raise VendorError("no ticker given")
    parts = t.upper().split(" ")
    if parts[-1] in ("EQUITY", "INDEX", "CORP", "CURNCY", "COMDTY", "GOVT"):
        return " ".join(parts[:-1]) + " " + parts[-1].title()
    if len(parts) == 2 and 2 <= len(parts[1]) <= 3:                 # 'AAPL US', '7203 JT'
        return t.upper() + " Equity"
    return t.upper() + " US Equity"


def libs_dir():
    return C.home() / "bloomberg-libs"


def _ensure_path() -> None:
    p = str(libs_dir())
    if libs_dir().is_dir() and p not in sys.path:
        sys.path.insert(0, p)


def blpapi_module():
    """The blpapi module, or None when it is not installed."""
    _ensure_path()
    try:
        return importlib.import_module("blpapi")
    except ImportError:
        return None


def install_blpapi(timeout: int = 300) -> str:
    """Install Bloomberg's library into Meshpool's folder. Returns '' on success, else a plain-language reason."""
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--target", str(libs_dir()), "--index-url", BLPAPI_INDEX,
           "blpapi"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"Could not run the installer: {e}"
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["unknown error"]
        return (f"Bloomberg's library did not install ({tail[0][:200]}). On Windows it needs the Bloomberg C++ SDK "
                f"or a prebuilt wheel from {BLPAPI_INDEX}; Bloomberg's support (HELP HELP on the Terminal) can help.")
    importlib.invalidate_caches()
    return "" if blpapi_module() else "The library installed but could not be loaded."


def terminal_up(timeout: float = 1.5) -> bool:
    """Something is listening on the Desktop API port (the Terminal is running; it may still be logged out)."""
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout):
            return True
    except OSError:
        return False


def diagnose() -> dict:
    """{"ok", "problem"}: what stands between the user and Bloomberg data, in order."""
    if blpapi_module() is None:
        return {"ok": False, "problem": "library", "message": "Bloomberg's API library is not installed yet."}
    if not terminal_up():
        return {"ok": False, "problem": "terminal", "message": "No Bloomberg Terminal found on this computer. Open "
                "the Terminal, log in, and keep it running; meshpool talks to it on localhost:8194."}
    return {"ok": True, "problem": "", "message": "Bloomberg Terminal found."}


# ---------- transport: the only code that touches blpapi ----------

def _py(el):
    """A blpapi Element as plain Python (dict, list, scalar)."""
    if el.isArray():
        items = []
        for i in range(el.numValues()):
            try:
                items.append(_py(el.getValueAsElement(i)))
            except Exception:  # noqa: BLE001 - a scalar array: the value itself
                items.append(_scalar(el, i))
        return items
    if el.isComplexType():
        return {str(el.getElement(i).name()): _py(el.getElement(i)) for i in range(el.numElements())}
    return _scalar(el, 0)


def _scalar(el, i):
    v = el.getValue(i)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


class Transport:
    """Sends one request to //blp/refdata and returns the response messages as plain dicts."""

    def __init__(self, host: str = HOST, port: int = PORT, timeout: float = 30):
        self.host, self.port, self.timeout = host, port, timeout

    def send(self, name: str, params: dict) -> list[dict]:
        blp = blpapi_module()
        if blp is None:
            raise VendorError("Bloomberg's API library is not installed.")
        opts = blp.SessionOptions()
        opts.setServerHost(self.host)
        opts.setServerPort(self.port)
        s = blp.Session(opts)
        if not s.start():
            raise VendorError("Could not start a Bloomberg session. Is the Terminal running and logged in?")
        try:
            if not s.openService(REFDATA):
                raise VendorError("The Terminal did not offer the reference data service (is it logged in?).")
            req = s.getService(REFDATA).createRequest(name)
            for k, v in params.items():
                if k == "overrides":
                    for fid, val in v.items():
                        o = req.getElement("overrides").appendElement()
                        o.setElement("fieldId", fid)
                        o.setElement("value", str(val))
                elif isinstance(v, (list, tuple)):
                    for x in v:
                        req.append(k, x)
                else:
                    req.set(k, v)
            s.sendRequest(req)
            out, deadline = [], dt.datetime.now() + dt.timedelta(seconds=self.timeout)
            while dt.datetime.now() < deadline:
                ev = s.nextEvent(500)
                for msg in ev:
                    if msg.hasElement("responseError"):
                        raise VendorError("Bloomberg refused the request: " + str(msg.getElement("responseError")))
                    if ev.eventType() in (blp.Event.RESPONSE, blp.Event.PARTIAL_RESPONSE):
                        out.append(_py(msg.asElement()))
                if ev.eventType() == blp.Event.RESPONSE:
                    return out
            raise VendorError("The Terminal did not answer in time.")
        finally:
            s.stop()


# ---------- the client ----------

class Bloomberg:
    def __init__(self, transport=None):
        self.t = transport or Transport()

    # raw
    def reference(self, tickers: list[str], fields: list[str], overrides: dict | None = None) -> dict:
        """{security: {"fields": {FIELD: value}, "errors": [str]}}"""
        sec = [ticker(t) for t in tickers]
        params = {"securities": sec, "fields": fields}
        if overrides:
            params["overrides"] = overrides
        out: dict = {}
        for msg in self.t.send("ReferenceDataRequest", params):
            for sd in msg.get("securityData") or []:
                errs = []
                if sd.get("securityError"):
                    errs.append(str((sd["securityError"] or {}).get("message") or "unknown security"))
                for fe in sd.get("fieldExceptions") or []:
                    errs.append(f"{fe.get('fieldId')}: {((fe.get('errorInfo') or {}).get('message') or 'rejected')}")
                out[sd.get("security", "")] = {"fields": sd.get("fieldData") or {}, "errors": errs}
        return out

    def history(self, tk: str, fields: list[str], start: str, end: str = "", period: str = "DAILY") -> dict:
        """{"security", "rows": [{"date", FIELD...}], "errors"}"""
        params = {"securities": [ticker(tk)], "fields": fields, "startDate": start.replace("-", ""),
                  "periodicitySelection": period}
        if end:
            params["endDate"] = end.replace("-", "")
        rows, errs, sec = [], [], ticker(tk)
        for msg in self.t.send("HistoricalDataRequest", params):
            sd = msg.get("securityData") or {}
            if isinstance(sd, list):
                sd = sd[0] if sd else {}
            if sd.get("securityError"):
                errs.append(str((sd["securityError"] or {}).get("message") or "unknown security"))
            for fe in sd.get("fieldExceptions") or []:
                errs.append(f"{fe.get('fieldId')}: {((fe.get('errorInfo') or {}).get('message') or 'rejected')}")
            rows += sd.get("fieldData") or []
        return {"security": sec, "rows": rows, "errors": errs}

    # the five kinds the engines ask for
    def fundamentals(self, tk: str, years: int = 5) -> tuple[list[Datum], str]:
        start = f"{dt.date.today().year - years}-01-01"
        h = self.history(tk, list(FUNDAMENTALS.values()), start, period="YEARLY")
        inv = {v: k for k, v in FUNDAMENTALS.items()}
        rows = []
        for r in h["rows"]:
            d = str(r.get("date", ""))
            for f, v in r.items():
                if f in inv and v is not None:
                    rows.append(Datum(inv[f], v, "USD m", f"FY{d[:4]}", d))
        return rows, "; ".join(h["errors"])

    def estimates(self, tk: str, periods: tuple = ("1FY", "2FY", "3FY")) -> tuple[list[Datum], str]:
        rows, errs = [], []
        for p in periods:
            r = self.reference([tk], list(ESTIMATES.values()), {"BEST_FPERIOD_OVERRIDE": p})
            got = next(iter(r.values()), {"fields": {}, "errors": []})
            errs += got["errors"]
            for name, f in ESTIMATES.items():
                v = got["fields"].get(f)
                if v is not None:
                    rows.append(Datum(name, v, "USD m" if "EPS" not in name else "USD", p, "", "consensus mean"))
        return rows, "; ".join(dict.fromkeys(errs))

    def prices(self, tk: str, days: int = 365) -> tuple[list[Datum], str]:
        start = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        h = self.history(tk, ["PX_LAST"], start)
        snap = self.reference([tk], list(SNAPSHOT.values()))
        rows = [Datum("Close", r["PX_LAST"], "price", "", str(r.get("date", ""))) for r in h["rows"] if "PX_LAST" in r]
        got = next(iter(snap.values()), {"fields": {}, "errors": []})
        for name, f in SNAPSHOT.items():
            if got["fields"].get(f) is not None:
                rows.append(Datum(name, got["fields"][f], UNITS.get(f, ""), "latest"))
        return rows, "; ".join(h["errors"] + got["errors"])

    def comps(self, tk: str, limit: int = 10) -> tuple[list[Datum], str]:
        r = self.reference([tk], ["BLOOMBERG_PEERS"])
        got = next(iter(r.values()), {"fields": {}, "errors": []})
        peers = []
        for p in got["fields"].get("BLOOMBERG_PEERS") or []:
            name = p.get("Peer Ticker") if isinstance(p, dict) else p
            if name:
                peers.append(str(name))
        peers = peers[:limit]
        if not peers:
            return [], "; ".join(got["errors"]) or "Bloomberg returned no peers for this company."
        m = self.reference(peers, list(MULTIPLES.values()))
        rows, errs = [], list(got["errors"])
        for sec, v in m.items():
            errs += v["errors"]
            for name, f in MULTIPLES.items():
                if v["fields"].get(f) is not None:
                    rows.append(Datum(f"{sec}: {name}", v["fields"][f], "USD m" if f == "CUR_MKT_CAP" else "x",
                                      "LTM"))
        return rows, "; ".join(dict.fromkeys(errs))

    def transactions(self, tk: str):
        raise NotSupported("Bloomberg's Desktop API has no M&A transactions feed; use PitchBook or the Terminal's MA<GO>.")

    def answer(self, kind: str, tk: str):
        fn = getattr(self, kind, None)
        if kind not in ("fundamentals", "estimates", "prices", "comps", "transactions") or fn is None:
            raise NotSupported(f"Bloomberg does not answer {kind!r}.")
        return fn(tk)
