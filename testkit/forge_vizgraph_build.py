"""Generate the shipped prior of the visualization graph, engines/forge/data/vizgraph.json, from the code and data in this
repo: the chart kinds and their gates (chartforms.kind_problems), the offered built-in layouts (layouts_offered.json,
layouts.json), the slide forms, annotation grammar and the message-to-chart table (engines/forge/vizgraph.py).

    python testkit/forge_vizgraph_build.py            # write the file
    python testkit/forge_vizgraph_build.py --check    # exit 1 when the file is out of date

Run it after changing a chart kind, a form, an annotation or the offered layouts.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from engines.forge import vizgraph as VG  # noqa: E402


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    want = json.dumps(VG.build_graph(), indent=1, sort_keys=True) + "\n"
    if "--check" in a:
        have = VG.DATA.read_text() if VG.DATA.is_file() else ""
        if have != want:
            print("engines/forge/data/vizgraph.json is out of date: run testkit/forge_vizgraph_build.py")
            return 1
        print("vizgraph.json is current")
        return 0
    VG.DATA.write_text(want)
    g = json.loads(want)
    tiers = {t: sum(1 for e in g["edges"] if e["tag"] == t) for t in ("read", "inferred")}
    print(f"wrote {VG.DATA}: {len(g['nodes'])} nodes, {len(g['edges'])} edges {tiers}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
