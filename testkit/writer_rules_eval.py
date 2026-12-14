"""Measure the deck writer's pre-check over recorded decks, offline (no model, no LibreOffice).

For every recorded slides.json (the forge KB brief fixtures, the daniel019 fixture and testkit/deck_runs), each slide
is run through engines/forge/writer_rules.py: what the checker and the editor would flag as written (before), and what
is left after the fixes that need no model (after autofix). Then the prompt sizes: how many characters the WRITING
RULES block, the figure sheet and the MD's top demands add to the slide writer, the storyline planner and the repair
prompt, against the size of each prompt without them.

    python testkit/writer_rules_eval.py            # a table
    python testkit/writer_rules_eval.py --json     # the numbers as JSON

The before/after counts estimate how many repair-round findings the first pass now avoids: a [P21], [P11] or [P10]
finding left after autofix is what the build's one targeted retry is for; everything autofix clears never reaches a
model call at all.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))


def fixtures(root: Path = ROOT) -> list[Path]:
    out = sorted((root / "app" / "tests" / "fixtures" / "forge_kb_briefs").glob("*/slides.json"))
    out += sorted((root / "app" / "tests" / "fixtures").glob("daniel019/slides.json"))
    out += sorted((root / "testkit" / "deck_runs").glob("**/slides.json"))
    return out


def _slides(p: Path) -> list[dict]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    d = d.get("slides") if isinstance(d, dict) else d
    return [x for x in d or [] if isinstance(x, dict)]


def _tag(f: str) -> str:
    return f.split("]", 1)[0] + "]" if f.startswith("[") else "other"


def measure(paths: list[Path], density: str = "read") -> dict:
    from engines.forge import writer_rules as WR
    before, after = Counter(), Counter()
    n_slides = n_decks = hard_before = hard_after = 0
    for p in paths:
        ss = _slides(p)
        if not ss:
            continue
        n_decks += 1
        for s in ss:
            n_slides += 1
            b = WR.precheck(s, density)
            s2 = copy.deepcopy(s)
            WR.autofix(s2)
            a = WR.precheck(s2, density)
            before.update(_tag(f) for f in b)
            after.update(_tag(f) for f in a)
            hard_before += len(WR.hard(b))
            hard_after += len(WR.hard(a))
    return {"decks": n_decks, "slides": n_slides, "before": dict(before), "after": dict(after),
            "hard_before": hard_before, "hard_after": hard_after}


def prompt_sizes(density: str = "read") -> dict:
    from engines.forge import build as B
    from engines.forge import md_playbook as MP
    from engines.forge import synthesis as SY
    from engines.forge import writer_rules as WR
    from meshpool_harness.assistant import HONESTY
    base_writer = "\n".join([HONESTY, B.CONSULTING, B.WRITE[density], B.SLIDE_SHAPE, SY.WRITER_RULES,
                             SY.rubric_block("deck")])
    blk = WR.block(density, "exhibit_argument")
    deck_blk = WR.block(density, deck=True)
    md = MP.top()
    plan = [{"node": "1", "archetype": "exhibit_argument", "title": "North revenue grew 18% to $420m in 2025",
             "dashes": ["North $420m, South $310m, East $220m (F3)", "Margin 14% in 2025 (F7)"]},
            {"node": "2", "archetype": "exhibit_argument", "title": "Margins held at 14% while volume rose 9%",
             "dashes": ["Volume +9% (F9)"]}]
    sheet = WR.figure_sheet(plan, {"governing_thought": "Grow North first: it earns 14% on $420m"})
    return {"slide_writer": {"without": len(base_writer), "rules_block": len(blk), "figure_sheet_example": len(sheet),
                             "with": len(base_writer) + len(blk) + len(sheet)},
            "storyline": {"rules_block": len(deck_blk), "md_top": len(md)},
            "repair": {"rules_block": len(blk)},
            "deck_rubric": len(SY.rubric_block("deck"))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--density", default="read")
    a = ap.parse_args(argv)
    m = measure(fixtures(), a.density)
    sz = prompt_sizes(a.density)
    if a.json:
        print(json.dumps({"findings": m, "prompts": sz}, indent=1))
        return 0
    print(f"{m['decks']} recorded decks, {m['slides']} slides ({a.density} density)")
    print(f"{'finding':<12}{'as written':>12}{'after autofix':>15}")
    for k in sorted(set(m["before"]) | set(m["after"])):
        print(f"{k:<12}{m['before'].get(k, 0):>12}{m['after'].get(k, 0):>15}")
    print(f"checker rules (P10/P11/P21): {m['hard_before']} as written, {m['hard_after']} after autofix "
          "(what the one targeted retry before the draw is for)")
    w = sz["slide_writer"]
    print(f"slide writer system+user: {w['without']} chars without, + {w['rules_block']} rules block, "
          f"+ {w['figure_sheet_example']} figure sheet (example) = {w['with']}")
    print(f"storyline planner: + {sz['storyline']['rules_block']} rules block, + {sz['storyline']['md_top']} MD top "
          f"demands; repair prompt: + {sz['repair']['rules_block']}; deck rubric {sz['deck_rubric']} chars")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
