"""How often does icon search find an icon for a common slide meaning?

    python testkit/icon_hitrate.py [--json PATH]

Runs 300 meanings through the slide library search and the bundled icon sets (no model, no network) and prints how
often a library icon is found, how often a set icon is found (a name or first-word match, score 3 or more), and
either. --json PATH writes the numbers.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

MEANINGS = """growth risk customer cost time team revenue profit market strategy goal target plan process quality
security data analytics cloud mobile email phone chat meeting calendar schedule deadline milestone launch product
innovation idea research insight audit compliance legal contract partnership deal sales marketing brand price
budget savings investment funding bank payment invoice tax finance forecast trend report dashboard metric kpi
performance efficiency productivity automation integration platform software hardware network server database
storage backup privacy trust support service feedback survey review rating award success win champion leadership
management hiring recruiting training learning education skill talent culture diversity wellbeing health safety
insurance supply logistics shipping delivery warehouse inventory manufacturing factory energy sustainability climate
water solar wind recycling agriculture food retail store ecommerce cart checkout subscription loyalty referral
community social media video image document file folder archive search filter sort settings configuration
workflow roadmap vision mission values competition competitor swot opportunity threat strength weakness challenge
problem solution decision option choice priority focus scope scale speed acceleration momentum change transformation
migration upgrade release version bug fix test quality assurance deployment monitoring alert incident outage
recovery resilience governance policy regulation standard certification license patent intellectual property
ownership stakeholder sponsor executive board investor shareholder employee manager developer designer engineer
analyst consultant advisor expert mentor coach student teacher doctor patient hospital pharmacy medicine
laboratory science experiment prototype pilot proof concept pipeline funnel conversion lead prospect pitch proposal
negotiation agreement approval signature handshake gift reward bonus incentive commission salary benefit pension
travel flight hotel car truck train ship bicycle map location region country global international local urban
rural building home office factory warehouse bridge road tower satellite antenna signal wifi bluetooth battery
power charge lightning fire water earth air weather sun moon star cloud rain snow temperature clock timer
stopwatch hourglass history future past present today tomorrow weekly monthly yearly quarterly annual summary
overview agenda introduction conclusion question answer faq help info warning error success check cross plus
minus add remove edit delete copy paste share download upload print save lock unlock key shield eye view hide
user group person people contact address mail letter envelope notification bell flag bookmark tag label
pin link chain attachment paperclip pen pencil marker note notebook book library school graduation trophy medal
rocket target bullseye compass direction path journey route puzzle gear cog lightbulb brain heart handshake
money coin cash wallet credit card receipt calculator percent chart graph pie bar line table list grid layout
funnel pyramid cycle loop circle arrow upward downward balance scale gavel court police alarm radar""".split()
MEANINGS = list(dict.fromkeys(MEANINGS))[:300]


def run() -> dict:
    from engines import icons as IC
    from engines.forge import library as LIB
    lib = st = either = 0
    for m in MEANINGS:
        a = LIB.icon_search(m) is not None
        hit = IC.search(m, limit=1)
        b = bool(hit) and hit[0]["score"] >= 3
        lib += a
        st += b
        either += a or b
    n = len(MEANINGS)
    return {"meanings": n, "library": lib, "set": st, "either": either,
            "library_pct": round(100 * lib / n, 1), "set_pct": round(100 * st / n, 1),
            "either_pct": round(100 * either / n, 1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", metavar="PATH", help="write the numbers here")
    a = ap.parse_args(argv)
    r = run()
    print(f"meanings: {r['meanings']}")
    print(f"library icon found: {r['library']} ({r['library_pct']}%)")
    print(f"set icon found:     {r['set']} ({r['set_pct']}%)")
    print(f"either:             {r['either']} ({r['either_pct']}%)")
    if a.json:
        Path(a.json).write_text(json.dumps(r, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
