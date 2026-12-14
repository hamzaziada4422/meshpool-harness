"""Offline research benchmark: does the pre-DCF research find a company's material facts and pass them into the DCF
inputs, and only those?

Each case in cases/*.json is one listed company with recorded search results, news items and page texts (no network:
the socket layer is shut for the run). research_pack.run() is run on those sources; then the facts a good analyst would
find (cases[*].expected) are looked for where the DCF reads them:

- events   -> answers.corporate_events, read by corporate_events.clean (the Corporate events tab and the bridge)
- drivers  -> answers.value_drivers, read by value_drivers.clean (the driver build)
- guidance -> the pack's guidance anchors (the year-1 anchor and the projection check)

Scores per company (0-100):
  recall     expected facts that reached the DCF inputs
  precision  items passed that are neither a listed wrong fact (another listing, a namesake, a community post, a
             stale or undated page) nor dated outside the last 24 months
  dating     matched facts dated within 7 days of the event
  sourcing   matched facts whose source carries the page link, the company's own release where it has one, and the
             filing's ownership figure where the case has a filing note
  score      0.5 recall + 0.2 precision + 0.15 dating + 0.15 sourcing

    python3 testkit/research_bench/run.py            # the table
    python3 testkit/research_bench/run.py -v         # with each miss and each wrong item
    python3 testkit/research_bench/run.py --json out.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import socket
import sys
import tempfile
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / "app"
sys.path.insert(0, str(APP))
WEIGHTS = {"recall": 0.5, "precision": 0.2, "dating": 0.15, "sourcing": 0.15}


def _offline():
    def refuse(*a, **k):
        raise OSError("research_bench runs offline: no network")
    socket.socket.connect = refuse                       # type: ignore[method-assign]
    socket.create_connection = refuse                    # type: ignore[assignment]
    os.environ.setdefault("MH_NO_INTERNET", "1")


def _host(u: str) -> str:
    return urllib.parse.urlparse(u or "").netloc.lower()


def sources(case: dict, asked: list):
    from engines.valuation import research_pack as RP
    pages, filing = case.get("pages") or {}, case.get("filing")

    def hit(when, q):
        return "*" in when or any(w.lower() in q.lower() for w in when)

    def search(q, n=8):
        asked.append(q)
        out, seen = [], set()
        for blk in case.get("search") or []:
            if hit(blk["when"], q):
                for r in blk["results"]:
                    if r["url"] not in seen:
                        seen.add(r["url"])
                        out.append(dict(r))
        if filing and hit(filing["when"], q):
            out.append({"url": filing["url"], "title": filing["title"], "description": filing.get("date", "")})
        return out[:n]

    def news(q, n=12):
        asked.append("news: " + q)
        return [{k: v for k, v in it.items() if k != "when"} for it in case.get("news") or [] if hit(it.get("when") or ["*"], q)][:n]

    def fetch(url, *a, **k):
        if url in pages:
            return dict(pages[url])
        if filing and url == filing["url"]:
            return {"text": filing["text"], "date": filing.get("date", "")}
        return {"text": ""}

    def boom(*a, **k):
        raise RuntimeError("not recorded")
    return RP.Sources(search=search, fetch=fetch, news=news, sec_json=boom, locate=boom)


def _iso(s: str) -> str:
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", s or "")
    return m.group(0) if m else ""


def _days(a: str, b: str) -> int:
    try:
        return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)
    except ValueError:
        return 10 ** 6


def outputs(r: dict, pack_json: dict) -> dict:
    from engines.valuation import corporate_events as CE
    from engines.valuation import value_drivers as VD
    ans = r.get("answers") or {}
    ev = CE.merge(CE.clean(ans["corporate_events"])[0] or []) if ans.get("corporate_events") else []
    vd = VD.clean(ans["value_drivers"])[0] if ans.get("value_drivers") else None
    drivers = [dict(d, group=g) for g, items in (vd or {}).items() if g != "_set_aside" for d in items]
    guid = pack_json.get("guidance_anchors") or []
    return {
        "events": [{"text": f"{e['type']} {e['entity']} {e.get('note', '')}", "date": e.get("date", ""),
                    "source": e.get("source", ""), "type": e["type"], "entity": e["entity"]} for e in ev],
        "drivers": [{"text": f"{d.get('name', '')} {d.get('quote', '')}", "date": _iso(d.get("source", "")),
                     "source": d.get("source", "")} for d in drivers],
        "guidance": [{"text": f"{g.get('metric', '')} {g.get('quote', '')}", "date": g.get("date", ""),
                      "source": f"{g.get('publisher', '')} {g.get('url', '')}"} for g in guid]}


def score_case(case: dict, out: dict) -> dict:
    today = dt.date.fromisoformat(case["today"])
    lo, hi = (today - dt.timedelta(days=730)).isoformat(), (today + dt.timedelta(days=1)).isoformat()
    issuer = set(case.get("issuer_hosts") or [_host(u) for u, p in (case.get("pages") or {}).items() if p.get("links")])
    found, misses, dated, sourced, notes = [], [], 0, 0, []
    for x in case["expected"]:
        pool = out[x["channel"]]
        got = None
        for it in pool:
            if x["channel"] == "events":
                if it["type"] in x["types"] and re.search(x["entity_re"], it["text"], re.IGNORECASE):
                    got = it
                    break
            elif re.search(x["quote_re"], it["text"], re.IGNORECASE):
                got = it
                break
        if not got:
            misses.append(x["id"])
            continue
        found.append(x["id"])
        dated += _days(got["date"], x["date"]) <= 7
        if _days(got["date"], x["date"]) > 7:
            notes.append(f"{x['id']}: dated {got['date'] or 'never'}, the event is {x['date']}")
        ok = "http" in got["source"]
        if x.get("issuer") and issuer:
            ok = ok and any(h in got["source"] for h in issuer)
        if x.get("filing"):
            ok = ok and x["filing"] in got["source"]
        sourced += ok
        if not ok:
            notes.append(f"{x['id']}: source {got['source'][:110]!r}")
    items = [it for ch in ("events", "drivers") for it in out[ch]]
    bad = []
    for it in items:
        blob = f"{it['text']} {it['source']}"
        neg = next((n["what"] for n in case.get("negatives") or [] if re.search(n["re"], blob, re.IGNORECASE)), None)
        if neg:
            bad.append(f"{neg}: {it['text'][:90]}")
        elif not it["date"] or not lo <= it["date"] <= hi:
            bad.append(f"dated {it['date'] or 'never'}: {it['text'][:90]}")
    n = len(case["expected"])
    s = {"recall": len(found) / n, "precision": 1 - len(bad) / len(items) if items else 1.0,
         "dating": dated / len(found) if found else 0.0, "sourcing": sourced / len(found) if found else 0.0}
    s["score"] = sum(WEIGHTS[k] * s[k] for k in WEIGHTS)
    return {**{k: round(100 * v, 1) for k, v in s.items()}, "found": found, "missed": misses, "wrong": bad, "notes": notes,
            "passed": {k: len(v) for k, v in out.items()}}


def run_case(path: Path, tmp: Path) -> dict:
    from engines.valuation import research_pack as RP
    case = json.loads(path.read_text(encoding="utf-8"))
    asked: list = []
    od = tmp / path.stem
    r = RP.run(case["company"], ticker=case["ticker"], country=case["country"], currency=case["currency"],
               sources=sources(case, asked), today=dt.date.fromisoformat(case["today"]), out_dir=str(od), deadline_s=60)
    pack_json = json.loads((od / "research_pack.json").read_text(encoding="utf-8"))
    res = score_case(case, outputs(r, pack_json))
    res.update(case=path.stem, market=case.get("market", ""), queries=len(asked))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--json", default="")
    ap.add_argument("cases", nargs="*", help="case names (default: all)")
    a = ap.parse_args(argv)
    _offline()
    paths = sorted((HERE / "cases").glob("*.json"))
    if a.cases:
        paths = [p for p in paths if p.stem in a.cases]
    rows = []
    with tempfile.TemporaryDirectory(prefix="research_bench_") as t:
        for p in paths:
            rows.append(run_case(p, Path(t)))
    cols = ("recall", "precision", "dating", "sourcing", "score")
    print(f"{'case':<24}{'market':<26}" + "".join(f"{c:>10}" for c in cols))
    for r in rows:
        print(f"{r['case']:<24}{r['market'][:25]:<26}" + "".join(f"{r[c]:>10.1f}" for c in cols))
        if a.verbose:
            for m in r["missed"]:
                print(f"    missed: {m}")
            for w in r["wrong"]:
                print(f"    wrong:  {w}")
            for w in r["notes"]:
                print(f"    weak:   {w}")
    overall = {c: round(sum(r[c] for r in rows) / len(rows), 1) for c in cols} if rows else {}
    print(f"{'OVERALL':<50}" + "".join(f"{overall.get(c, 0):>10.1f}" for c in cols))
    if a.json:
        Path(a.json).write_text(json.dumps({"cases": rows, "overall": overall}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
