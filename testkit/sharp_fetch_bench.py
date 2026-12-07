"""Measure the bot-check page loader (MH_SHARP_FETCH, app/meshpool_harness/sharp_fetch.py) against meshpool's plain
fetch on the live web, and research() with and without it.

  python testkit/sharp_fetch_bench.py pages [--out FILE]      64 pages behind bot detection, each fetched three ways
  python testkit/sharp_fetch_bench.py research [--out FILE]   research() on a few real questions, off vs fallback
  python testkit/sharp_fetch_bench.py search [--out FILE]     the keyless engines' result pages, plain vs as Safari

A page passes when its text holds a phrase from the page's own content, which a block page does not have. The page
list is sharp-search's tests/bots.py (https://github.com/Belluxx/sharp-search, MIT, Copyright (c) 2026 Belluxx).
Sites also judge the IP address, so scores differ between networks and runs: run it from a normal home or office
connection, not a cloud machine.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from meshpool_harness import web  # noqa: E402

WORKERS = 5

SITES = {
    "Cloudflare": [
        ("https://stackoverflow.com/questions/11227809/why-is-processing-a-sorted-array-faster-than-processing-an-unsorted-array", "branch prediction"),
        ("https://www.npmjs.com/package/react", "JavaScript library"),
        ("https://www.glassdoor.com/Overview/Working-at-Google-EI_IE9079.11,17.htm", "Google"),
        ("https://www.crunchbase.com/organization/anthropic", "Anthropic"),
        ("https://www.economist.com/the-world-in-brief", "world in brief"),
        ("https://www.scrapingcourse.com/cloudflare-challenge", "You bypassed the Cloudflare challenge"),
        ("https://www.indeed.com/jobs?q=python+developer", "Python Developer"),
        ("https://medium.com/tag/programming", "Programming"),
        ("https://genius.com/Queen-bohemian-rhapsody-lyrics", "Galileo"),
        ("https://www.coinbase.com/price/bitcoin", "About Bitcoin"),
        ("https://www.trovaprezzi.it/prezzo_ferramenta_scheda_caldaia_baxi.aspx", "Baxi"),
        ("https://www.idealista.it/", "appartamenti"),
        ("https://www.researchgate.net/topic/Machine-Learning", "Machine Learning"),
        ("https://www.quora.com/What-is-Python", "programming language"),
        ("https://www.mediaworld.it/", "Elettrodomestici"),
        ("https://www.manomano.it/", "fai da te"),
    ],
    "Akamai": [
        ("https://www.nike.com/w/mens-shoes-nik1zy7ok", "Sneakers"),
        ("https://www.adidas.com/us/men-shoes", "Shoes"),
        ("https://www.homedepot.com/b/Tools-Power-Tools/N-5yc1vZc298", "Power Tools"),
        ("https://www.ebay.com/sch/i.html?_nkw=lego", "LEGO"),
        ("https://www.delta.com/us/en/flight-deals/overview", "Flight Deals"),
        ("https://www.washingtonpost.com/technology/", "Technology"),
        ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=10-K", "Apple Inc"),
        ("https://www.idealo.it/", "Confronta"),
    ],
    "DataDome": [
        ("https://www.leboncoin.fr/recherche?text=velo", "Annonces"),
        ("https://www.nytimes.com/section/technology", "Technology"),
        ("https://www.thefork.com/restaurants/paris-c415144", "restaurant"),
        ("https://www.etsy.com/search?q=ceramic+mug", "mug"),
        ("https://www.tripadvisor.com/Tourism-g187791-Rome_Lazio-Vacations.html", "Rome"),
        ("https://www.yelp.com/search?find_desc=pizza&find_loc=New+York%2C+NY", "Pizza"),
        ("https://www.reuters.com/technology/", "Technology"),
        ("https://www.g2.com/products/slack/reviews", "Slack"),
        ("https://www.subito.it/annunci-italia/vendita/usato/?q=caldaia", "annunci"),
        ("https://www.leroymerlin.it/", "Giardino"),
        ("https://www.immobiliare.it/vendita-case/roma/", "Roma"),
    ],
    "PerimeterX": [
        ("https://www.zillow.com/seattle-wa/", "Homes For Sale"),
        ("https://www.walmart.com/search?q=lego", "LEGO"),
        ("https://www.fiverr.com/search/gigs?query=logo+design", "logo design"),
        ("https://www.bloomberg.com/quote/AAPL:US", "Apple"),
        ("https://seekingalpha.com/symbol/AAPL", "Apple"),
        ("https://www.skyscanner.net/flights-to/rome/cheap-flights-to-rome.html", "Flights to Rome"),
    ],
    "Kasada": [
        ("https://arcteryx.com/us/en/c/mens/shell-jackets", "Jacket"),
        ("https://www.realestate.com.au/buy/in-sydney,+nsw+2000/list-1", "Sydney"),
        ("https://www.chewy.com/b/dog-food-332", "Dog Food"),
    ],
    "AWS WAF": [
        ("https://www.imdb.com/title/tt0111161/", "Shawshank"),
        ("https://www.trustpilot.com/review/www.amazon.com", "TrustScore"),
        ("https://www.redfin.com/city/16163/WA/Seattle", "Seattle"),
    ],
    "Imperva": [
        ("https://www.pokemoncenter.com/category/plush", "Plush"),
        ("https://www.coles.com.au/browse/fruit-vegetables", "Fruit"),
    ],
    "Anubis": [
        ("https://lore.kernel.org/lkml/", "PATCH"),
        ("https://sourceware.org/bugzilla/describecomponents.cgi?product=glibc", "libc"),
        ("https://trac.ffmpeg.org/wiki/Encode/H.264", "libx264"),
    ],
    "Fastly": [
        ("https://www.jstor.org/subject/computerscience", "Computer Science"),
    ],
    "In-house": [
        ("https://www.reddit.com/r/programming/", "/r/programming/comments/"),
        ("https://www.linkedin.com/company/microsoft", "followers"),
        ("https://www.amazon.com/s?k=mechanical+keyboard", "results for"),
        ("https://www.amazon.it/s?k=scheda+caldaia+baxi", "Baxi"),
        ("https://www.google.com/search?q=wikipedia", "wikipedia.org"),
        ("https://www.bing.com/search?q=wikipedia", "wikipedia.org"),
        ("https://duckduckgo.com/html/?q=wikipedia", "wikipedia.org"),
        ("https://www.expedia.com/Rome-Hotels.d179899.Travel-Guide-Hotels", "Rome"),
    ],
}

QUESTIONS = [
    "What did Autodesk report for fiscal 2026 total revenue and subscription revenue growth?",
    "What are the main criticisms of Slack in user reviews on G2 and Trustpilot?",
    "How did Nvidia's data center revenue change in its most recent quarter?",
    "What is the current state of the Seattle housing market, median sale price and days on market?",
    "Which companies has Anthropic raised funding from and at what valuation?",
]


def one(url, phrase, mode):
    os.environ["MH_SHARP_FETCH"] = mode
    t = time.monotonic()
    try:
        p = web.fetch(url, refresh=True)
        text, err, via = p.get("text") or "", "", p.get("via", "plain")
    except Exception as e:  # noqa: BLE001
        text, err, via = "", str(e)[:160], ""
    return {"url": url, "mode": mode, "ok": phrase.lower() in text.lower(), "chars": len(text), "via": via,
            "seconds": round(time.monotonic() - t, 2), "error": err}


def pages(out):
    rows = []
    for mode in ("off", "fallback", "first"):          # one mode at a time: the setting is read per call
        with ThreadPoolExecutor(WORKERS) as pool:
            futs = [(system, pool.submit(one, u, ph, mode)) for system, sites in SITES.items() for u, ph in sites]
            for system, f in futs:
                rows.append({"system": system, **f.result()})
    total = sum(len(s) for s in SITES.values())
    print(f"{'system':<12}" + "".join(f"{m:>10}" for m in ("off", "fallback", "first")))
    for system, sites in SITES.items():
        print(f"{system:<12}" + "".join(f"{sum(r['ok'] for r in rows if r['system'] == system and r['mode'] == m):>7}/{len(sites):<2}"
                                        for m in ("off", "fallback", "first")))
    for m in ("off", "fallback", "first"):
        mine = [r for r in rows if r["mode"] == m]
        secs = sorted(r["seconds"] for r in mine)
        print(f"{m:<9} {sum(r['ok'] for r in mine)}/{total} pages, median {secs[len(secs) // 2]} s, "
              f"sharp used on {sum(r['via'] == 'sharp' for r in mine)}")
    if out:
        Path(out).write_text(json.dumps(rows, indent=1))


def research(out):
    rows = []
    for i, q in enumerate(QUESTIONS):
        for mode in (("off", "fallback") if i % 2 == 0 else ("fallback", "off")):   # alternate who goes first
            os.environ["MH_SHARP_FETCH"] = mode
            web._CACHE.clear()
            web._COOL.clear()                           # one arm's rate-limit rest must not skip engines for the other
            t = time.monotonic()
            try:
                txt = web.research(q)
            except Exception as e:  # noqa: BLE001
                txt = f"ERROR {e}"
            read = txt.split("Read ", 1)[1].split(" sources", 1)[0] if "Read " in txt else "0"
            rows.append({"question": q, "mode": mode, "sources_read": int(read) if read.isdigit() else 0,
                         "chars": len(txt), "seconds": round(time.monotonic() - t, 1),
                         "head": "" if "Read " in txt else txt[:300]})
            print(f"{mode:<9} read {rows[-1]['sources_read']} sources, {rows[-1]['chars']} chars, "
                  f"{rows[-1]['seconds']} s  {q[:60]}" + (f"\n          {rows[-1]['head']!r}" if rows[-1]["head"] else ""),
                  flush=True)
            time.sleep(30)                              # let the free engines rest between runs
    if out:
        Path(out).write_text(json.dumps(rows, indent=1))


SEARCHES = ["autodesk fiscal 2026 revenue", "nvidia data center revenue quarter", "seattle median home price",
            "anthropic funding valuation", "slack reviews g2", "python asyncio tutorial", "best ev sedan 2026",
            "ecb interest rate decision", "lithium price outlook", "sec 10-k filing deadline"]
ENGINES = {
    "DuckDuckGo": ("https://html.duckduckgo.com/html/?q={}", b"result__a"),
    "Bing": ("https://www.bing.com/search?setlang=en&q={}", b'class="b_algo"'),
    "Brave": ("https://search.brave.com/search?source=web&q={}", b'data-type="web"'),
}


def search(out):
    import urllib.parse
    from meshpool_harness import sharp_fetch
    rows = []
    for i, q in enumerate(SEARCHES):
        for engine, (tpl, mark) in ENGINES.items():
            url = tpl.format(urllib.parse.quote_plus(q))
            ways = [("plain", lambda u: web._get(u, timeout=12)), ("safari", lambda u: sharp_fetch.browser_get(u, 12))]
            for way, get in (ways if i % 2 == 0 else ways[::-1]):      # alternate who goes first
                t = time.monotonic()
                try:
                    st, _h, body, _f = get(url)
                    ok, err = st == 200 and mark in body, "" if st == 200 else f"HTTP {st}"
                except Exception as e:  # noqa: BLE001
                    ok, err = False, str(e)[:120]
                rows.append({"engine": engine, "query": q, "way": way, "ok": ok, "error": err,
                             "seconds": round(time.monotonic() - t, 2)})
                time.sleep(1.5)
    for engine in ENGINES:
        print(f"{engine:<11}" + "  ".join(f"{way} {sum(r['ok'] for r in rows if r['engine'] == engine and r['way'] == way)}/"
                                          f"{len(SEARCHES)}" for way in ("plain", "safari")))
    if out:
        Path(out).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    args = sys.argv[1:]
    dest = args[args.index("--out") + 1] if "--out" in args else ""
    {"pages": pages, "research": research, "search": search}[args[0] if args else "pages"](dest)
