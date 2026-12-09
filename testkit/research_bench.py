#!/usr/bin/env python3
"""Country- and sector-agnostic research bench. Run from a home network, one run at a time, with no API key:

    python3 testkit/research_bench.py [--out DIR] [--limit N] [--pause S]

Each question goes through web.research() in a throwaway MESHPOOL_HOME with the caches off. Per question it records the
sources read, how many distinct sites they came from, whether the expected name or fact appears in the passages,
latency, and which engines answered. The summary reports the hit rate (>= 2 sources and the expected terms present)
and per-engine success. Nothing is spent: no model is called."""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

# (country / sector, question, terms of which at least one must appear in the answer text)
QUESTIONS = [
    ("Egypt / food", "What was Edita Food Industries' revenue and gross margin in 2025?", ["edita"]),
    ("Egypt / banking", "Commercial International Bank Egypt net profit and return on equity 2025", ["cib", "commercial international"]),
    ("Saudi / energy", "Saudi Aramco 2025 dividend and capital expenditure guidance", ["aramco"]),
    ("Saudi / retail", "Jarir Bookstore revenue growth 2025 Saudi Arabia", ["jarir"]),
    ("UAE / real estate", "Emaar Properties 2025 revenue backlog Dubai", ["emaar"]),
    ("India / auto", "Tata Motors India FY2026 EBITDA margin guidance", ["tata"]),
    ("India / mid-cap", "Dixon Technologies FY2026 revenue and EBITDA margin India", ["dixon"]),
    ("Germany / industry", "Siemens Energy fiscal 2025 order backlog Germany", ["siemens"]),
    ("Netherlands / private", "Albron Netherlands catering company revenue employees", ["albron"]),
    ("UK / private", "Pret A Manger UK revenue and number of shops 2025", ["pret"]),
    ("Nigeria / consumer", "Nestle Nigeria 2025 revenue and profit", ["nestle"]),
    ("Turkey / retail", "BIM Birlesik Magazalar 2025 revenue and store count Turkey", ["bim"]),
    ("Brazil / mining", "Vale 2025 iron ore production guidance Brazil", ["vale"]),
    ("Japan / auto", "Toyota Motor fiscal year 2025 operating income Japan", ["toyota"]),
    ("Indonesia / telecom", "Telkom Indonesia 2025 revenue and capex", ["telkom"]),
    ("Kenya / telecom", "Safaricom FY2026 service revenue Kenya M-PESA", ["safaricom"]),
    ("Global / SaaS", "Autodesk fiscal 2026 revenue and free cash flow guidance", ["autodesk"]),
    ("Health / non-finance", "WHO guidance on dengue vaccine recommendations 2025", ["dengue"]),
    ("Energy / non-finance", "Global installed solar capacity added in 2025 IEA", ["solar"]),
    ("Agriculture / non-finance", "Egypt wheat imports 2025 FAO outlook", ["wheat"]),
    ("Tech / non-finance", "How does retrieval augmented generation reduce hallucination", ["retrieval"]),
    ("Macro / Egypt", "Egypt government debt as a share of GDP and the IMF projection", ["egypt", "debt"]),
    ("Macro / Nigeria", "Nigeria inflation rate and GDP growth latest World Bank data", ["nigeria"]),
    ("Macro / Turkey", "Turkey current account balance percent of GDP", ["turkey", "turkiye", "current account"]),
    ("Macro / Indonesia", "Indonesia GDP growth forecast IMF World Economic Outlook", ["indonesia"]),
    ("Policy / non-finance", "EU CBAM carbon border adjustment definitive period 2026 rules", ["cbam", "carbon border"]),
]


def matches(found, expect: float, kind: str) -> bool:
    """A found figure equals the expected one to its rounding: money within 0.6% (any unit, 21.4 billion = 21,400 million), a
    percentage within 0.15 points."""
    if kind == "percent":
        return abs(found - expect) <= 0.15
    return expect != 0 and abs(found - expect) / abs(expect) <= 0.006


def bare_scaled(nums) -> list[float]:
    """Figures as base units. A bare number in a statement's table ('Revenue from operations 437,927.77') carries its unit in the
    table heading (Rs crore, millions, thousands), so it is also tried at those scales; a figure with a unit is read as written."""
    out = []
    for v, _, unit in nums:
        out.append(v)
        if not unit and abs(v) >= 1000:
            out += [v * 1e3, v * 1e6, v * 1e7]
    return out


def truth(a):
    """Accuracy, not coverage: ask each known-answer question through deep research and look for the expected figure in
    the facts it returned. correct = the figure is there; missing = a source was found but not the figure; none = no source."""
    home = tempfile.mkdtemp(prefix="mp-research-truth-")
    os.environ.update(MESHPOOL_HOME=home, MH_SEARCH_CACHE_S="0", MH_PAGE_CACHE_S="0")
    from meshpool_harness import web as W
    items = json.loads((Path(__file__).parent / "research_truth.json").read_text(encoding="utf-8"))["items"]
    res = []
    if a.only:
        items = [x for x in items if x["id"] in a.only.split(",")]
    for i, it in enumerate(items[: a.limit or None]):
        t0 = time.time()
        try:
            text = W.deep_research(it["q"], budget_s=150)
            err = ""
        except Exception as e:  # noqa: BLE001
            text, err = "", str(e)[:200]
        figs = bare_scaled(W._numbers(text))
        # a percent figure is read as written, a money figure in base units
        raw = [float(x.replace(",", "")) for x in __import__("re").findall(r"-?\d[\d,]*\.?\d*", text) if x.replace(",", "").replace(".", "").replace("-", "").isdigit()]
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            Path(a.out, it["id"] + ".txt").write_text(text or err, encoding="utf-8")
        ok = any(matches(v, it["expect"], it["kind"]) for v in (raw if it["kind"] == "percent" else figs))
        sources = sum(1 for l in text.splitlines() if l[:1] == "[" and "]" in l[:4])
        status = "correct" if ok else ("missing" if sources else "none")
        res.append({"id": it["id"], "status": status, "sources": sources, "verified": bool(it.get("verified")), "seconds": round(time.time() - t0, 1), "error": err})
        print(f"{i + 1:2}/{len(items)} {status.upper():8} {sources} src {res[-1]['seconds']:5.1f}s  {it['id']}  (expected {it['expect']:,}, answer key {'verified' if it.get('verified') else 'UNVERIFIED'})", flush=True)
        if status != "correct":                      # why: the trail's tail and the figures it did find, short enough to paste
            tl = [l for l in text.splitlines() if l.startswith("- ") and ("unavailable" in l or "not read" in l or "no results" in l)]
            nums = sorted({x for x in __import__("re").findall(r"\d[\d,]*\.?\d*", text) if len(x) > 3})[:12]
            print(f"   why: error={err or '-'} | {' ; '.join(t[:110] for t in tl[:3]) or 'no failure noted'} | figures seen: {' '.join(nums)}", flush=True)
        time.sleep(a.pause)
    summ = {"asked": len(res), "correct": sum(r["status"] == "correct" for r in res), "missing": sum(r["status"] == "missing" for r in res),
            "none": sum(r["status"] == "none" for r in res), "answer_key_verified": sum(r["verified"] for r in res)}
    os.makedirs(a.out, exist_ok=True)
    Path(a.out, "research_truth_result.json").write_text(json.dumps({"summary": summ, "items": res}, indent=1), encoding="utf-8")
    print(json.dumps(summ, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="research_bench_out")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--mode", choices=("deep", "research"), default="deep", help="deep: web.deep_research (default); research: the one-shot web.research")
    ap.add_argument("--only", default="", help="with --truth: comma-separated item ids")
    ap.add_argument("--truth", action="store_true", help="score against research_truth.json (known answers) instead of coverage")
    ap.add_argument("--pause", type=float, default=4.0, help="seconds between questions (engines throttle fast clients)")
    a = ap.parse_args()
    if a.truth:
        return truth(a)
    home = tempfile.mkdtemp(prefix="mp-research-bench-")
    os.environ.update(MESHPOOL_HOME=home, MH_SEARCH_CACHE_S="0", MH_PAGE_CACHE_S="0")
    from meshpool_harness import web as W
    stats: dict[str, dict] = {}
    real_try = W._try

    def traced(name, fn, *args):
        t0 = time.time()
        try:
            rows = real_try(name, fn, *args)
            stats.setdefault(name, {"calls": 0, "ok": 0, "rows": 0, "ms": []})
            stats[name]["calls"] += 1
            stats[name]["ok"] += bool(rows)
            stats[name]["rows"] += len(rows or [])
            stats[name]["ms"].append((time.time() - t0) * 1000)
            return rows
        except Exception as e:
            st = stats.setdefault(name, {"calls": 0, "ok": 0, "rows": 0, "ms": []})
            st["calls"] += 1
            st.setdefault("errors", {})
            msg = str(e)[:140]
            if "resting" not in msg:                       # the first real failure, not the rests that follow it
                st["errors"][msg] = st["errors"].get(msg, 0) + 1
            raise
    W._try = traced
    out, qs = [], QUESTIONS[: a.limit or None]
    for i, (tag, q, terms) in enumerate(qs):
        t0 = time.time()
        try:
            text = W.deep_research(q, budget_s=120) if a.mode == "deep" else W.research(q)
            err = ""
        except Exception as e:  # noqa: BLE001 - a bench records, it does not stop
            text, err = "", str(e)[:200]
        dt = time.time() - t0
        urls = [l.strip() for l in text.splitlines() if l.strip().startswith("http")]
        hosts = {urllib.parse.urlparse(u).netloc.removeprefix("www.") for u in urls}
        sources = sum(1 for l in text.splitlines() if l[:1] == "[" and "]" in l[:4])
        pubs = {W._pub(u) for u in urls}
        corroborated = "Corroborated by" in text and "not corroborated" not in text.split("Corroborated by", 1)[0][-40:]
        pdfs = sum(1 for u in urls if u.lower().split("?")[0].endswith(".pdf"))
        found = any(t in text.lower() for t in terms)
        out.append({"tag": tag, "question": q, "sources": sources, "sites": len(hosts), "terms_found": found,
                    "seconds": round(dt, 1), "hit": sources >= 1 and found if a.mode == "deep" else sources >= 2 and found,
                    "publishers": len(pubs), "corroborated": corroborated, "pdfs": pdfs, "error": err, "urls": urls[:8],
                    "head": text[:600] if not (sources and found) else ""})
        print(f"{i + 1:2}/{len(qs)} {'HIT ' if out[-1]['hit'] else 'MISS'} {sources} src {len(pubs)} publishers {'corroborated' if corroborated else 'single/none'} {pdfs} pdf {dt:5.1f}s  {tag}", flush=True)
        if not out[-1]["hit"]:
            print("      why:", (err or text[:300]).replace("\n", " | ")[:300], flush=True)
        time.sleep(a.pause)
    hit = sum(o["hit"] for o in out)
    summary = {"mode": a.mode, "questions": len(out), "hits": hit, "hit_rate": round(hit / max(1, len(out)), 2),
               "corroborated": sum(o["corroborated"] for o in out), "with_pdf": sum(o["pdfs"] > 0 for o in out),
               "median_publishers": statistics.median(o["publishers"] for o in out) if out else 0,
               "with_2_sources": sum(o["sources"] >= 2 for o in out),
               "median_seconds": round(statistics.median(o["seconds"] for o in out), 1) if out else 0,
               "median_sources": statistics.median(o["sources"] for o in out) if out else 0,
               "engines": {k: {"calls": v["calls"], "answered": v["ok"], "rows": v["rows"],
                               "median_ms": round(statistics.median(v["ms"])) if v["ms"] else None,
                               "errors": v.get("errors", {})} for k, v in sorted(stats.items())}}
    os.makedirs(a.out, exist_ok=True)
    Path(a.out, "research_bench.json").write_text(json.dumps({"summary": summary, "questions": out}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
