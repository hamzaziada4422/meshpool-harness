"""Stripped arm (Hamza, 9 Dec 2026): Sonnet writes the deck as python-pptx from the prompt and the research facts, with the kit, the
slide library, the icon library and the company-skill notes, and NOTHING else: no storyline stages, no canon, no repair rounds.
Usage: python thin_arm.py FACTS_JSON "PROMPT" OUT_DIR   (key from ANTHROPIC_API_KEY; never printed)."""
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "app"
sys.path.insert(0, str(ROOT))
os.environ["MH_CANON"] = "0"
from engines.forge import codedeck  # noqa: E402

MODEL = os.environ.get("THIN_MODEL", "claude-sonnet-5-5")


def chat(system, user, max_tokens):
    body = {"model": MODEL, "max_tokens": min(int(max_tokens), 20000), "system": system,
            "messages": [{"role": "user", "content": user if isinstance(user, str) else json.dumps(user)}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(), headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        j = json.loads(r.read())
    return "".join(b.get("text", "") for b in j.get("content", []))


def _json(system, user, max_tokens):
    import re
    t = chat(system, user, max_tokens)
    m = re.search(r"\{.*\}", t, re.S)
    return json.loads(m.group(0)) if m else {}


def outline_from(plan, brief):
    """Answer first: cover, the answer in one page, one page per conclusion (numbers it needs as its dashes), the recommendation."""
    cs = plan.get("conclusions") or []
    o = [{"archetype": "cover", "title": brief[:80]},
         {"archetype": "exec_summary", "title": plan.get("governing_thought") or "The answer", "dashes": [c["claim"] for c in cs]}]
    o += [{"archetype": "content", "title": c["claim"], "dashes": c.get("numbers") or [], "so_what": c["claim"]} for c in cs]
    o.append({"archetype": "closing", "title": "What to do next, and why", "dashes": [c["claim"] for c in cs]})
    return o


def main():
    facts = json.load(open(sys.argv[1]))
    facts = facts if isinstance(facts, list) else facts.get("facts", facts)
    out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
    from engines.forge import research as R
    plan = R.answer_plan(_json, sys.argv[2], "deck")
    (out / "answer_plan.json").write_text(json.dumps(plan, indent=1))
    outline = outline_from(plan, sys.argv[2]) if plan.get("conclusions") else []
    res = codedeck.write(chat, MODEL, brief=sys.argv[2], analysis=R.answer_text(plan), outline=outline, facts=facts, out_dir=out,
                         rounds=int(os.environ.get("THIN_ROUNDS", "2")), want_slides=len([x for x in outline if x]) or 7)
    print(json.dumps({k: res.get(k) for k in ("pptx", "calls")} if res else {"error": "no deck"}))
    if res:
        so = os.environ.get("MH_SOFFICE") or "soffice"
        subprocess.run([so, "-env:UserInstallation=file:///tmp/mh_thin_lo", "--headless", "--convert-to", "pdf", "--outdir", str(out), res["pptx"]],
                       check=False, capture_output=True, timeout=240)


if __name__ == "__main__":
    main()
