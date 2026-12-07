"""Research and web fetch end to end, on the real network (run it on a normal home or office connection).

  python testkit/research_e2e.py research [--out FILE]   web.research on 10 finance questions: US, non-US, private, macro
  python testkit/research_e2e.py fetch [--out FILE]      web.fetch on bot-protected pages that financial research reads

A research answer counts as good when it read at least 3 sources and the expected word appears in what it returned. The
engines rate-limit one IP after about 50 quick searches, so the questions are spaced out (GAP seconds).
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from meshpool_harness import web  # noqa: E402

GAP = 20

QUESTIONS = [
    ("US large cap", "What did Autodesk report for fiscal 2026 total revenue and subscription revenue growth?", "revenue"),
    ("US large cap", "How did Nvidia's data center revenue change in its most recent quarter?", "data center"),
    ("Egypt listed", "What are Oriental Weavers' latest annual revenue, net profit and main export markets?", "Oriental Weavers"),
    ("Europe listed", "What was ASML's net bookings and gross margin in its latest quarterly results?", "ASML"),
    ("Asia listed", "What are Toyota Motor's operating profit and full-year guidance for the current fiscal year?", "Toyota"),
    ("Gulf listed", "What was Saudi Aramco's net income and dividend in its most recent quarter?", "Aramco"),
    ("Private company", "How much funding has Stripe raised and at what latest valuation?", "Stripe"),
    ("Private company", "Who are Databricks' main investors and what was its last funding round valuation?", "Databricks"),
    ("Macro", "What is the current US federal funds rate and the latest CPI inflation reading?", "inflation"),
    ("Macro / FX", "What is Egypt's current inflation rate and the Egyptian pound exchange rate to the US dollar?", "Egypt"),
]

PAGES = [
    ("SEC filing", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=10-K", "Apple"),
    ("Yahoo Finance", "https://finance.yahoo.com/quote/AAPL/", "Apple"),
    ("Reuters", "https://www.reuters.com/technology/", "Technology"),
    ("Bloomberg", "https://www.bloomberg.com/quote/AAPL:US", "Apple"),
    ("Seeking Alpha", "https://seekingalpha.com/symbol/AAPL", "Apple"),
    ("Crunchbase", "https://www.crunchbase.com/organization/stripe", "Stripe"),
    ("Wikipedia", "https://en.wikipedia.org/wiki/Oriental_Weavers", "carpet"),
    ("Trading Economics", "https://tradingeconomics.com/egypt/inflation-cpi", "Egypt"),
    ("Investing.com", "https://www.investing.com/equities/oriental-weavers", "Oriental"),
    ("Macrotrends", "https://www.macrotrends.net/stocks/charts/ADSK/autodesk/revenue", "Autodesk"),
    ("Statista", "https://www.statista.com/statistics/263264/top-companies-in-the-world-by-market-capitalization/", "market"),
    ("IR page", "https://investor.nvidia.com/news/default.aspx", "Nvidia"),
    ("Medium", "https://medium.com/tag/finance", "finance"),
    ("Reddit", "https://www.reddit.com/r/investing/", "investing"),
    ("Glassdoor", "https://www.glassdoor.com/Overview/Working-at-Google-EI_IE9079.11,17.htm", "Google"),
]


def research(out):
    rows = []
    for kind, q, word in QUESTIONS:
        t = time.monotonic()
        try:
            txt = web.research(q)
            err = ""
        except Exception as e:  # noqa: BLE001
            txt, err = "", str(e)[:200]
        m = re.search(r"Read (\d+) sources", txt)
        read = int(m.group(1)) if m else 0
        urls = re.findall(r"^\[\d+\] .*\n(https?://\S+)", txt, re.M)
        rows.append({"kind": kind, "question": q, "sources_read": read, "ok": read >= 3 and word.lower() in txt.lower(),
                     "seconds": round(time.monotonic() - t, 1), "urls": urls[:6], "chars": len(txt), "error": err,
                     "head": "" if read else txt[:300]})
        r = rows[-1]
        print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['sources_read']} src {r['seconds']:>5}s  {kind:<14} {q[:60]}", flush=True)
        if not r["ok"]:
            print("     ", r["error"] or r["head"][:200].replace("\n", " "), flush=True)
        time.sleep(GAP)
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)} good, {sum(r['sources_read'] for r in rows)} sources read")
    if out:
        Path(out).write_text(json.dumps(rows, indent=1))


def fetch(out):
    rows = []
    for kind, url, word in PAGES:
        t = time.monotonic()
        try:
            p = web.fetch(url, refresh=True)
            text, err, via = p.get("text") or "", "", p.get("via", "plain")
        except Exception as e:  # noqa: BLE001
            text, err, via = "", str(e)[:200], ""
        rows.append({"kind": kind, "url": url, "ok": word.lower() in text.lower() and len(text) > 300, "chars": len(text),
                     "via": via, "seconds": round(time.monotonic() - t, 1), "error": err})
        r = rows[-1]
        print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['chars']:>6} chars {r['seconds']:>5}s {via:<6} {kind:<18} {r['error'][:80]}", flush=True)
        time.sleep(2)
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)} pages read")
    if out:
        Path(out).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    args = sys.argv[1:]
    dest = args[args.index("--out") + 1] if "--out" in args else ""
    {"research": research, "fetch": fetch}[args[0] if args else "research"](dest)
