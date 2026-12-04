"""Per-field before/after table from eval_live.py --out=... runs.

    python3 testkit/ocr/compare_fields.py --before a1.json a2.json --after b1.json b2.json [--group=ar]

Fields: label (line item matched), value (settled and exactly right), sign_scale (not confidently wrong in sign or size),
ties (totals add up on the final values); confident_wrong is shown for information (lower is better, not in the score).
Headroom closed per field = (after - before) / (1 - before), clipped to 0..1 (a field that gets worse counts 0). The overall
score is the geometric mean of the four, so one field that regresses drags it to zero. Several runs give a mean and a range.
"""
import json
import sys
from math import prod

FIELDS = ("label", "value", "sign_scale", "ties")


def load(paths, group):
    out = []
    for p in paths:
        d = json.loads(open(p).read())["fields"].get(group, {})
        out.append({k: (v[0] / v[1] if v[1] else 1.0) for k, v in d.items()})
    return out


def closed(b, a):
    if b >= 1.0:
        return 1.0 if a >= b else 0.0
    return max(0.0, min(1.0, (a - b) / (1 - b)))


def span(xs):
    return f"{sum(xs) / len(xs):6.1%} ({min(xs):.1%} to {max(xs):.1%})" if len(xs) > 1 else f"{xs[0]:6.1%}"


def main():
    args = sys.argv[1:]
    group = "all"
    before, after, cur = [], [], None
    for a in args:
        if a.startswith("--group="):
            group = a[8:]
        elif a == "--before":
            cur = before
        elif a == "--after":
            cur = after
        else:
            cur.append(a)
    B, A = load(before, group), load(after, group)
    print(f"group: {group}   runs: before {len(B)}, after {len(A)}")
    print(f"{'field':16} {'before':>26} {'after':>26} {'headroom closed':>16}")
    scores = []
    for f in FIELDS + ("confident_wrong",):
        b, a = [r[f] for r in B], [r[f] for r in A]
        mb, ma = sum(b) / len(b), sum(a) / len(a)
        if f in FIELDS:
            c = closed(mb, ma)
            per_run = [closed(x, y) for x in b for y in a]
            scores.append(c)
            print(f"{f:16} {span(b):>26} {span(a):>26} {c:>9.1%} (runs {min(per_run):.0%} to {max(per_run):.0%})")
        else:
            print(f"{f:16} {span(b):>26} {span(a):>26}   (lower is better)")
    gm = prod(scores) ** (1 / len(scores))
    runs = [prod(closed(x[f], y[f]) for f in FIELDS) ** (1 / len(FIELDS)) for x in B for y in A]
    print(f"geometric mean of headroom closed: {gm:.1%}  (per pair of runs {min(runs):.1%} to {max(runs):.1%})")


if __name__ == "__main__":
    main()
