#!/usr/bin/env python3
"""Blind reviewer-panel grader: release gate for AI-made finance decks.
Usage: PYTHONPATH=app python3 panel.py OUT.json DECK_DIR [DECK_DIR ...] [--control DIR] [--dry-run] [--max-pages N]
Each DECK_DIR holds deck.pdf (and optionally run.json with the "prompt"). Reviewers see only the prompt and page
images, under shuffled labels D1..Dn; the label -> source mapping is kept in the output file only."""
import argparse, base64, glob, json, os, random, statistics as st, subprocess, sys, tempfile

PERSONAS = {
    "ib_analyst": "an investment banking analyst (VP-track, builds these decks and models daily)",
    "er_analyst": "a sell-side equity research analyst who publishes models and notes under their own name",
    "md": "a managing director / director at a bank who signs off on client-facing material",
}
DIMS = ["time_saved", "accuracy", "synthesis", "polish"]
INSTR = """You are {who}. You are reviewing a finished deck an AI tool produced for this request:

REQUEST: {prompt}

The attached images are its pages in order (page 1 first). You do not know who or what made it. Be a hard, honest grader; do not be polite.
Score each 1-10 (integers):
- time_saved: how much time this saves you vs doing it yourself (10 = send as is, 1 = faster to start over)
- accuracy: accuracy and sourcing credibility. Flag every number that looks invented, unsupported, unsourced or inconsistent between slides.
- synthesis: insight vs information; does it reach a clear view and the "so what", or just list facts?
- polish: formatting, layout, chart and table quality, overflow, alignment, consistency.
Then answer: would you want this tool in your life (yes/no), with a 2-sentence reason, and the top 3 defects, each with slide numbers.
Reply with ONLY JSON, no other text:
{{"time_saved":n,"accuracy":n,"synthesis":n,"polish":n,"suspect_numbers":["slide N: ..."],"would_want":"yes|no","reason":"two sentences","defects":[{{"slide":N,"defect":"..."}}]}}"""


def render(pdf, tmp, dry, max_pages):
    pre = os.path.join(tmp, "p")
    subprocess.run(["pdftoppm", "-r", "60", "-png", pdf, pre], check=True, capture_output=True)
    pages = sorted(glob.glob(pre + "*.png"))
    return pages[:max_pages] if max_pages else pages


def parts(prompt_text, pages):
    out = [{"type": "text", "text": prompt_text}]
    for i, p in enumerate(pages, 1):
        b = base64.b64encode(open(p, "rb").read()).decode()
        out += [{"type": "text", "text": f"Page {i}:"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b}}]
    return out


def parse(txt):
    a, b = (txt or "").find("{"), (txt or "").rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(txt[a:b + 1])
    except ValueError:
        return None


def clean(r):
    try:
        s = {d: max(1, min(10, float(r[d]))) for d in DIMS}
    except (KeyError, TypeError, ValueError):
        return None
    return {**s, "mean": round(st.mean(s.values()), 2), "wouldwant": str(r.get("would_want", "")).strip().lower().startswith("y"),
            "reason": r.get("reason", ""), "defects": (r.get("defects") or [])[:3], "suspect_numbers": r.get("suspect_numbers") or []}


def models():
    try:
        from engines.forge import common, critics
        m = critics.deck_models(critics.settings(common.load_rules()))
        if m:
            return list(m)
    except Exception as e:  # fall back to the build model
        print(f"deck_models unavailable ({type(e).__name__}); using build MODEL", file=sys.stderr)
    from engines.forge.build import MODEL
    return [MODEL]


def ask(client, mdls, content, task):
    for m in mdls:
        try:
            r = client.chat(model=m, messages=[{"role": "user", "content": content}], max_tokens=1500, temperature=0.2, task_id=task)
            got = clean(parse(r["choices"][0]["message"].get("content") or "") or {})
            if got:
                return {**got, "model": m}
        except Exception as e:
            print(f"  {task}: {m} failed: {type(e).__name__}", file=sys.stderr)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("decks", nargs="+")
    ap.add_argument("--control"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-pages", type=int, default=0); ap.add_argument("--seed", type=int)
    a = ap.parse_args()
    items = [(d, False) for d in a.decks] + ([(a.control, True)] if a.control else [])
    random.Random(a.seed).shuffle(items)
    items = [(f"D{i}", d, c) for i, (d, c) in enumerate(items, 1)]
    client = mdls = None
    if not a.dry_run:
        from meshpool_harness.core.client import LiveClient
        client, mdls = LiveClient("deck_panel"), models()
    res, mapping = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for lab, d, ctl in items:
            d = os.path.abspath(os.path.expanduser(d))
            mapping[lab] = {"dir": d, "control": ctl}
            try:
                prompt = json.load(open(os.path.join(d, "run.json"))).get("prompt") or "(prompt not recorded)"
            except (OSError, ValueError):
                prompt = "(prompt not recorded)"
            sub = os.path.join(tmp, lab); os.makedirs(sub)
            pages = render(os.path.join(d, "deck.pdf"), sub, a.dry_run, a.max_pages)
            res[lab] = {"pages": len(pages), "personas": {}}
            for pk, who in PERSONAS.items():
                text = INSTR.format(who=who, prompt=prompt)
                if a.dry_run:
                    print(f"[dry-run] {lab} / {pk}: would send {len(pages)} pages: {[os.path.basename(p) for p in pages]}")
                    print("  prompt text:\n    " + text.replace("\n", "\n    "))
                    continue
                res[lab]["personas"][pk] = ask(client, mdls, parts(text, pages), f"panel-{lab}-{pk}")
    gate, why = True, []
    for lab, r in res.items():
        ps = r["personas"]
        got = [v for v in ps.values() if v]
        r["means"] = {d: round(st.mean(v[d] for v in got), 2) for d in DIMS} if got else {}
        r["mean"] = round(st.mean(v["mean"] for v in got), 2) if got else None
        if a.dry_run:
            continue
        bad = [k for k in PERSONAS if not ps.get(k)]
        no = [k for k, v in ps.items() if v and not v["wouldwant"]]
        low = [k for k, v in ps.items() if v and v["mean"] < 7.5]
        if mapping[lab]["control"]:
            r["control"] = True          # reported, but does not gate the release
            continue
        if bad: why.append(f"{lab}: no usable review from {','.join(bad)}")
        if no: why.append(f"{lab}: would not want it: {','.join(no)}")
        if r["mean"] is None or r["mean"] < 7.5: why.append(f"{lab}: mean {r['mean']} < 7.5")
    gate = not why
    with open(a.out, "w") as f:
        json.dump({"mapping_private": mapping, "models": mdls, "results": res, "gate": "PASS" if gate else "FAIL", "why": why}, f, indent=1)
    if a.dry_run:
        print(f"[dry-run] no model calls made; mapping written to {a.out}")
        return 0
    for lab, r in sorted(res.items()):
        print(f"{lab}{' (control)' if r.get('control') else ''}: mean {r['mean']} {r['means']}")
    print("GATE: PASS" if gate else "GATE: FAIL " + "; ".join(why))
    return 0 if gate else 1


if __name__ == "__main__":
    sys.exit(main())
