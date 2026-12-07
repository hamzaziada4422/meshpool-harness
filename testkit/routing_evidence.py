"""Meshpool Auto's routing table, from evidence only.

    python testkit/routing_evidence.py            # print what the evidence gives, per category
    python testkit/routing_evidence.py --check    # exit 1 if app/defaults/routing.json says anything else
    python testkit/routing_evidence.py --write    # put the evidence into app/defaults/routing.json

testkit/routing_evidence.json names, per category and agent, where its number comes from: raw rows under docs/results
(recomputed here: solve rate, Wilson 95% interval, cost per solved task, median seconds per run) or a report line that
must still be in the cited file. A category with no measurement has no scores at all, so Auto uses the chat mode's
default agent for it instead of ranking agents on a guess. --check fails on any score, cost or time in routing.json
that the evidence does not give, and on any measured entry with fewer than min_n runs.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "testkit" / "routing_evidence.json"
TABLE = ROOT / "app" / "defaults" / "routing.json"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def _passed(r: dict) -> bool:
    return bool(r.get("pass") if "pass" in r else r.get("ok"))


def _cost(r: dict) -> float:
    for k in ("usd", "cost", "cost_usd"):
        if r.get(k) is not None:
            return float(r[k])
    return 0.0


def from_rows(e: dict, model: str) -> dict:
    """k, n, cost per solved and median seconds for one agent, from its raw rows."""
    runs = []
    for f in e["files"]:
        for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("arm") != e["arm"] or ("suite" in e and r.get("suite") != e["suite"]):
                continue
            if r.get("model") and r["model"] != model:
                continue
            runs.append(r)
    k = sum(1 for r in runs if _passed(r))
    usd = sum(_cost(r) for r in runs)
    secs = [float(r.get("secs") or 0) for r in runs]
    return {"k": k, "n": len(runs), "cost_usd": round(usd / k, 5) if k else None,
            "seconds": round(statistics.median(secs), 1) if secs else None, "source": ", ".join(e["files"])}


def from_report(e: dict) -> dict:
    """k and n from the cited report; the quoted line must still be in the file (a moved or edited report fails)."""
    for ref in (e, e.get("also") or {}):
        if ref and ref["quote"] not in (ROOT / ref["file"]).read_text(encoding="utf-8"):
            raise ValueError(f"{ref['file']} no longer contains {ref['quote']!r}")
    k = n = 0
    for s in e["solved"]:
        a, b = s.split("/")
        k, n = k + int(a), n + int(b)
    out = {"k": k, "n": n, "source": e["file"]}
    for key in ("cost_usd", "seconds"):
        if key in e:
            out[key] = e[key]
    return out


def evidence() -> dict:
    """category -> {"unmeasured": why} or {"note": ..., "agents": {harness: {k, n, score, lo, hi, cost_usd, seconds}}}."""
    ev = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    out = {}
    for cat, c in ev["categories"].items():
        if "unmeasured" in c:
            out[cat] = {"unmeasured": c["unmeasured"]}
            continue
        agents = {}
        for e in c.get("rows", []):
            agents[e["harness"]] = from_rows(e, ev["model"])
        for e in c.get("report", []):
            agents[e["harness"]] = from_report(e)
        for a in agents.values():
            a["score"] = round(100 * a["k"] / a["n"]) if a["n"] else 0
            lo, hi = wilson(a["k"], a["n"])
            a["lo"], a["hi"] = round(100 * lo), round(100 * hi)
        out[cat] = {"note": c.get("note", ""), "agents": agents}
    return out


def problems(table: dict, ev: dict, min_n: int) -> list[str]:
    bad = []
    cats = table.get("categories") or {}
    for cat in sorted(set(cats) | set(ev)):
        c, e = cats.get(cat) or {}, ev.get(cat)
        if e is None:
            if c.get("scores"):
                bad.append(f"{cat}: scores with no entry in testkit/routing_evidence.json")
            continue
        if "unmeasured" in e:
            for key in ("scores", "cost_usd", "seconds"):
                if c.get(key):
                    bad.append(f"{cat}: unmeasured ({e['unmeasured']}) but routing.json has {key} {c[key]}")
            continue
        agents = e["agents"]
        for h, a in agents.items():
            if a["n"] < min_n:
                bad.append(f"{cat}/{h}: {a['n']} runs, below the minimum of {min_n}")
        for key, want_of in (("scores", "score"), ("cost_usd", "cost_usd"), ("seconds", "seconds")):
            have = c.get(key) or {}
            want = {h: a[want_of] for h, a in agents.items() if a.get(want_of) is not None}
            for h in sorted(set(have) | set(want)):
                if h not in want:
                    bad.append(f"{cat}/{h}: {key} {have[h]} in routing.json is not measured")
                elif h not in have:
                    bad.append(f"{cat}/{h}: {key} missing from routing.json (evidence {want[h]})")
                elif abs(float(have[h]) - float(want[h])) > 1e-9:
                    bad.append(f"{cat}/{h}: {key} {have[h]} in routing.json, evidence {want[h]}")
    return bad


def write(table: dict, ev: dict) -> dict:
    for cat, e in ev.items():
        c = table["categories"].setdefault(cat, {"keywords": []})
        for key in ("scores", "cost_usd", "seconds", "measured", "evidence", "unmeasured"):
            c.pop(key, None)
        if "unmeasured" in e:
            c["unmeasured"] = e["unmeasured"]
            continue
        a = e["agents"]
        c["scores"] = {h: v["score"] for h, v in sorted(a.items(), key=lambda kv: -kv[1]["score"])}
        cost = {h: v["cost_usd"] for h, v in a.items() if v.get("cost_usd") is not None}
        secs = {h: v["seconds"] for h, v in a.items() if v.get("seconds") is not None}
        if cost:
            c["cost_usd"] = dict(sorted(cost.items(), key=lambda kv: kv[1]))
        if secs:
            c["seconds"] = dict(sorted(secs.items(), key=lambda kv: kv[1]))
        c["evidence"] = {h: f"{v['k']}/{v['n']} (95% {v['lo']}-{v['hi']}%), {v['source']}" for h, v in a.items()}
    return table


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--table", default=str(TABLE))
    o = ap.parse_args()
    ev = evidence()
    min_n = json.loads(EVIDENCE.read_text(encoding="utf-8")).get("min_n", 10)
    path = Path(o.table)
    table = json.loads(path.read_text(encoding="utf-8"))
    if o.write:
        path.write_text(json.dumps(write(table, ev), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        table = json.loads(path.read_text(encoding="utf-8"))
    if o.check or o.write:
        bad = problems(table, ev, min_n)
        for b in bad:
            print("NOT BACKED:", b)
        print("routing.json matches the evidence" if not bad else f"{len(bad)} problem(s)")
        return 1 if bad else 0
    for cat, e in ev.items():
        if "unmeasured" in e:
            print(f"{cat}: unmeasured, Auto uses the mode's default agent ({e['unmeasured']})")
            continue
        print(f"{cat}:")
        for h, a in sorted(e["agents"].items(), key=lambda kv: -kv[1]["score"]):
            print(f"  {h:14} {a['k']}/{a['n']} = {a['score']} (95% {a['lo']}-{a['hi']})  "
                  f"$/solved {a.get('cost_usd')}  s {a.get('seconds')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
