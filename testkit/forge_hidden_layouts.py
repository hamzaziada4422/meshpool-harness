"""Which of the built-in layouts held back from the model could be offered: render every layout in
app/engines/forge/data/layouts.json that is not in layouts_offered.json with realistic banking content, validate the
deck, and write images so a person can look at every slide before one is promoted.

The gate (testkit/forge_layout_gate.py) offers a layout when generic filler text passes its six checks. A layout it
held back may still be good with real content, or may only look fine on a check: this script does the first part
(render, validate, report why) and leaves the second to a person looking at the images. It never changes
layouts_offered.json. Needs LibreOffice. Run from the repo root:

    MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0 python testkit/forge_hidden_layouts.py /tmp/hidden [--all] [--full]

Writes <out>/hidden.pptx, hidden.pdf, <out>/png/<layout id>.png (one per layout), report.json and prints one line per
layout: the checks it fails and whether any text was cut. --all also renders the offered layouts (to compare).
--full draws each layout over the full body (no argument column beside it).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from engines.forge import layouts as LY  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as VP  # noqa: E402

RULES = ("P1", "P5", "P7", "P8", "P17", "P20")        # the gate's layout checks; the report lists every failing rule

BANK = {
    "question": ["What is the deal worth?", "Can the business carry the debt?", "Which buyers can close by June?",
                 "What could still go wrong?", "What do we recommend?"],
    "owner": ["Deal team", "Credit", "Legal", "Tax", "Finance"],
    "time": ["09:00", "09:20", "09:50", "10:20", "10:40"],
    "quarter": ["Q1", "Q2", "Q3", "Q4"],
    "stream": ["Diligence", "Financing", "Closing"],
    "activity": ["Data room", "Lender calls", "Credit approval", "Regulatory filing", "Signing", "Funding",
                 "Integration"],
    "claim": ["Net debt falls to 2.4x EBITDA by 2027 with no new equity",
              "Three of the four bidders can fund the offer without a financing condition",
              "Margins hold at 21% even if input costs rise 8%",
              "Cash conversion above 85% covers interest twice over",
              "The earn-out ties $40M of the price to 2026 revenue",
              "Closing before 30 June avoids the covenant reset"],
    "figure": ["$412M", "2.4x", "38%", "$1.9B", "14.5%", "21%"],
    "short": ["Net debt", "EBITDA", "Interest cover", "Liquidity", "Leverage", "Free cash flow", "Covenants"],
    "phase": ["Diagnose", "Design", "Execute", "Embed", "Review"],
    "stage": ["Kick-off", "Diligence", "Term sheet", "Signing", "Closing"],
    "role": ["Head of Credit", "CFO", "Deal lead", "General Counsel", "Treasurer"],
    "quote": ["The credit process now takes days, not weeks, and we know where each file stands.",
              "We could price the deal the same afternoon the model changed.",
              "Our board finally saw one set of numbers instead of three."],
    "level": ["High", "Medium", "Low"],
}
SENT = ("Net debt falls from 3.1x to 2.4x EBITDA by 2027 as cash conversion improves and the revolver is repaid. "
        "Three of four bidders can fund the offer without a financing condition. Margins hold at 21% if input costs "
        "rise 8%. Closing before 30 June avoids the covenant reset.")


def words(text: str, k: int) -> str:
    w = text.split()
    return " ".join(w[:max(1, k)])


# whole phrases of banking content by length, so a slot gets a sentence that ends, never one cut in the middle
PHRASES = ["Net debt", "Interest cover", "Free cash flow", "Closing in June", "Leverage falls to 2.4x",
           "Margins hold at 21% in the base case", "Cash conversion stays above 85% of EBITDA",
           "Three of four bidders can fund the offer without a financing condition",
           "Net debt falls from 3.1x to 2.4x EBITDA by 2027 with no new equity",
           "The earn-out ties $40M of the price to 2026 revenue, so the seller shares the risk",
           "Closing before 30 June avoids the covenant reset and keeps the existing margin on the revolver",
           "Net debt falls from 3.1x to 2.4x EBITDA by 2027 as cash conversion improves and the revolver is repaid "
           "from operating cash flow",
           "Three of the four bidders can fund the offer without a financing condition, and the fourth needs a "
           "bridge loan that lenders have already indicated they will provide at current pricing"]


def phrase(max_words: int, n: int, fill: float = 0.8) -> str:
    """A phrase of up to max_words words, near fill * max_words, rotating with n."""
    cap = max(1, int(max_words * fill)) if max_words > 3 else max_words
    ok = [p for p in PHRASES if len(p.split()) <= max(1, max_words)]
    near = [p for p in ok if len(p.split()) >= cap * 0.6] or ok[-1:] or [words(PHRASES[0], max_words)]
    return near[n % len(near)]


def sentences(max_words: int, n: int) -> str:
    """Several whole phrases (one per line when the room is big) up to about 0.8 * max_words words."""
    out, total = [], 0
    for j in range(8):
        p = PHRASES[(n + j * 3) % len(PHRASES)]
        k = len(p.split())
        if k >= 5 and total + k <= max(6, int(max_words * 0.85)):
            out.append(p)
            total += k
    return " ".join(out) if out else phrase(max_words, n)


def slot_text(role: str, holds: str, max_words: int, i: int, count: dict) -> str:
    h = holds.lower()
    n = count.setdefault(role, 0)
    count[role] += 1
    if role == "number" or re.search(r"\b(numeral|number \d|row number|step number|takeaway number|point number)", h) \
            and role != "value":
        return f"{n + 1:02d}"
    if re.search(r"high, medium or low", h):
        return BANK["level"][n % 3]
    if role == "value":
        return BANK["figure"][n % len(BANK["figure"])]
    if re.search(r"quarter name", h):
        return BANK["quarter"][n % 4]
    if re.search(r"start time", h):
        return BANK["time"][n % 5]
    if re.search(r"owner|who owns|role name", h) and role in ("tag", "label"):
        return BANK["owner"][n % 5] if max_words >= 2 else BANK["owner"][n % 5].split()[0]
    if re.search(r"week range", h):
        return ("Weeks 1-3", "Weeks 4-8", "Weeks 9-12", "Weeks 13-16")[n % 4]
    if re.search(r"week label", h):
        return f"Week {4 * (n + 1)}"
    if re.search(r"time window", h):
        return ("0-30 DAYS", "30-60 DAYS", "60-90 DAYS")[n % 3]
    if re.search(r"question", h):
        return BANK["question"][n % 5]
    if re.search(r"workstream", h):
        return BANK["stream"][n % 3]
    if re.search(r"activity", h) and role == "label":
        return words(BANK["activity"][n % 7], max_words)
    if re.search(r"role and company", h):
        return ("CFO, Northgate Capital", "Head of Credit, Brightwater", "Treasurer, Alder Partners")[n % 3]
    if re.search(r"quote|in their words", h):
        return BANK["quote"][n % 3]
    if re.search(r"phase", h):
        return BANK["phase"][n % 5]
    if re.search(r"stage \d name|stage name", h):
        return BANK["stage"][n % 5]
    if role in ("heading", "tag", "label", "axis", "legend") and max_words <= 3:
        return words((BANK["short"] + BANK["phase"])[(n * 3 + i) % 12], max_words)
    if role in ("heading", "label", "legend", "tag", "axis"):
        return phrase(min(max_words, 8), n, 0.7)
    if role == "caption":
        return phrase(min(max_words, 14), n + 2, 0.8)
    if re.search(r"bullets|one per line|per line", h):
        k = 3
        return "\n".join("- " + phrase(max(4, max_words // k - 1), n + j, 0.9) for j in range(k))
    return sentences(max_words or 12, n)


GENERIC = {"on": False}      # --generic: the generator's phrases for every layout, hand-written content ignored


# Hand-written banking content for layouts whose slot descriptions are too thin for the generator above to fill
# sensibly (slot number -> text). A layout is judged on content a banker would write, not on filler.
OVERRIDES = {
    "333d0b": ["0%", "25%", "50%", "75%", "100%", "Kick-off", "Diligence", "Term sheet", "Signing", "Closing",
               "Mandate signed and data room opened with 40 documents loaded",
               "Quality of earnings and legal review finished, two findings priced in",
               "Lenders agree terms for a $450M facility at 3.4x EBITDA",
               "Purchase agreement signed after the final price round",
               "Regulatory approval received and funds drawn on 30 June"],
    "5ca9b4": ["Fund later", "Prioritise", "Drop", "Keep watching", "Strategic fit", "Return", "Bidder A", "Bidder B",
               "Bidder C", "Bidder D", "B", "Bidder B pairs the highest price with the cleanest financing"],
    "9c861d": ["SITUATION", "The business earns $412M of EBITDA and carries 3.1x net debt after the 2024 buyout",
               "COMPLICATION", "The revolver margin resets on 30 June, adding $9M a year to interest if leverage is "
               "above 2.5x", "RECOMMENDATION", "Repay $150M of the revolver from cash and close before 30 June, "
               "cutting leverage to 2.4x"],
    "ec97ba": ["Leverage below 2.5x EBITDA", "Tracked in the monthly covenant certificate", "Week 4",
               "Cash conversion above 85%", "Measured on trailing twelve months of cash flow", "Week 8",
               "No new equity needed", "Confirmed by the lenders credit committee", "Week 12"],
    "5d47e7": ["01", "Mandate and kick-off", "Sign the engagement letter and open the data room", "Deal lead",
               "02", "Diligence", "Finish quality of earnings and legal review", "Credit",
               "03", "Lender terms", "Agree margin, covenants and fees for the facility", "Treasurer",
               "04", "Approvals", "Take the paper to credit committee and the board", "CFO",
               "05", "Signing and funding", "Sign the agreements and draw the loan", "Legal"],
    "9f85f4": ["0-30 DAYS", "Diagnose", "- Close the quality of earnings review\n- Agree the data room index\n"
               "- Confirm the covenant package with lenders", "30-60 DAYS", "Design",
               "- Model leverage under three price cases\n- Draft the term sheet\n- Pick the bidder shortlist",
               "60-90 DAYS", "Execute", "- Negotiate the purchase agreement\n- Take approvals to the board\n"
               "- Sign and fund before 30 June"],
    "fbed25": ["Forecast", "Review", "Decide", "Act", "Monthly cash review"],
    "62ce65": ["41%", "Price pressure", "- Rivals cut list prices 8%\n- Two key accounts re-tendered\n"
               "- Discounts rose to 12%", "33%", "Input costs", "- Steel up 14% in a year\n- Freight contracts reset\n"
               "- Energy hedges expire", "26%", "Volume decline", "- Housing starts fell 9%\n- Two plants idled\n"
               "- Backlog down to 11 weeks", "Share of the $62M EBITDA shortfall; source: company accounts"],
    "6e6573": ["Approve the $450M facility and close before 30 June", "Why", "- Leverage falls to 2.4x by 2027\n"
               "- Margin reset avoided\n- Three lenders already committed", "What it takes",
               "- $9M of fees and costs\n- Board approval on 12 May\n- Two lawyers for six weeks", "What we gain",
               "- $9M a year lower interest\n- Headroom of 30% on covenants\n- Room for add-on deals"],
    "e76778": ["Buy the plant", "- Full control of capacity\n- Lower cost per unit at scale\n- Asset backs the loan",
               "- Needs $300M up front\n- Slower to start, 18 months\n- Risk of idle capacity", "Lease the plant",
               "- Live in six months\n- Little cash needed\n- Can exit after year five",
               "- Higher cost per unit\n- Landlord sets the rules\n- No asset on the balance sheet"],
    "4d3084": ["We moved from a three-week credit cycle to four days, and every file now shows who holds it and "
               "why.", "CFO, Northgate Capital", "The model let us reprice the deal the same afternoon the lenders "
               "changed their terms.", "Head of Credit, Brightwater", "Our board saw one set of numbers for the "
               "first time, not three versions from three teams.", "Treasurer, Alder Partners"],
    "163169": ["Old split: overlaps", "Large", "Mid-market", "Retail", "Public sector", "New split: one rule",
               "Over $1B revenue", "$100M to $1B", "$10M to $100M", "Under $10M",
               "A mid-market retailer sat in two lists and was counted twice.",
               "Each customer now falls in exactly one revenue band."],
    "612e4c": ["09:00", "What is the business worth?", "Deal team", "09:20", "Can it carry the debt?", "Credit",
               "09:50", "Which buyers can close by June?", "Legal", "10:20", "What could still go wrong?", "Tax"],
}


def table_rows(holds: str) -> list:
    if re.search(r"lane|header row", holds.lower()):
        return [["Customer", "Sales", "Legal", "Fulfilment", "Contracts"], ["Request", "Quote", "Review", "Ship", "Sign"]]
    return [["Task", "W1", "W2", "W3", "W4"], ["Data room", "x", "x", "", ""], ["Lender calls", "", "x", "x", ""],
            ["Credit approval", "", "", "x", "x"], ["Signing", "", "", "", "x"]]


def slots(lay: dict) -> dict:
    out, count = {}, {}
    given = None if GENERIC["on"] else OVERRIDES.get(lay["id"])
    for i, (role, holds, mw) in enumerate(lay["slots"], 1):
        if given and i <= len(given):
            out[str(i)] = given[i - 1]
            continue
        if role == "chart":
            line = re.search(r"line|over time|index", holds.lower() + " " + lay["n"].lower())
            out[str(i)] = {"kind": "line" if line else "column", "categories": ["2022", "2023", "2024", "2025"],
                           "series": [{"name": "Our fund", "values": [100, 112, 131, 158]},
                                      {"name": "Benchmark", "values": [100, 106, 111, 118]}]}
        elif role == "table":
            out[str(i)] = table_rows(holds)
        else:
            out[str(i)] = slot_text(role, holds, mw, i, count)
    return out


def hidden_slide(lay: dict, k: int, full: bool) -> dict:
    s = {"archetype": "layout", "layout": lay["id"], "title": f"Deleveraging to 2.4x by 2027 keeps the offer fundable ({k})",
         "slots": slots(lay), "source": {"text": "Source: company accounts 2021-2025, deal team analysis"}}
    if not full:
        s["takeaway"] = {"text": "Leverage falls below 2.5x a year before the first covenant test"}
        s["bullets"] = [{"text": "Cash conversion above 85% funds the paydown"},
                        {"text": "Three bidders can close without a financing condition"},
                        {"text": "The main risk is a price war in the southern market"}]
    return s


def run(lays: list, out: Path, full: bool) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    pptx = out / "hidden.pptx"
    res = R.render([hidden_slide(x, i, full) for i, x in enumerate(lays, 1)], str(pptx), carry=False,
                   density="balanced", fix_labels=False)
    cut = collections.defaultdict(list)
    for e in res["errors"]:
        m = re.match(r"(?i)slide (\d+)", e)
        if m:
            cut[int(m.group(1))].append(e[:160])
    v = VP.validate(str(pptx), VP.load_rules(), render=True, density="balanced")
    bad = collections.defaultdict(lambda: collections.defaultdict(list))
    for f in v["failures"]:
        for m in re.finditer(r"(?i)slides? (\d+)", str(f.get("message", ""))):
            bad[int(m.group(1))][f["rule"]].append(str(f.get("message", ""))[:160])
    report = {}
    for k, lay in enumerate(lays, 1):
        rules = sorted(bad.get(k, {}))
        report[lay["id"]] = {"name": lay["n"], "slide": k, "cut": cut.get(k, []), "rules": rules,
                             "gate_rules": [r for r in rules if r in RULES],
                             "messages": {r: bad[k][r][:2] for r in rules},
                             "clean": not cut.get(k) and not [r for r in rules if r in RULES]}
    (out / "report.json").write_text(json.dumps(report, indent=1))
    return report


def images(out: Path, lays: list, dpi: int = 60) -> None:
    """hidden.pdf and one PNG per layout, named by the layout id."""
    pptx = out / "hidden.pptx"
    from engines.forge.common import soffice_convert
    pdf = soffice_convert(str(pptx), "pdf", str(out))
    png = out / "png"
    png.mkdir(exist_ok=True)
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), str(png / "s")], check=True)
    for p in sorted(png.glob("s-*.png")):
        k = int(re.search(r"(\d+)\.png$", p.name).group(1))
        if 1 <= k <= len(lays):
            p.rename(png / f"{lays[k - 1]['id']}.png")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="a scratch folder")
    ap.add_argument("--all", action="store_true", help="also render the layouts that are offered")
    ap.add_argument("--full", action="store_true", help="no argument column beside the layout")
    ap.add_argument("--only", help="comma-separated layout ids")
    ap.add_argument("--dpi", type=int, default=60)
    ap.add_argument("--generic", action="store_true", help="ignore the hand-written content")
    a = ap.parse_args(argv)
    off = LY.offered_ids()
    lays = [x for x in LY.load() if a.all or x["id"] not in off]
    if a.only:
        want = set(a.only.split(","))
        lays = [x for x in lays if x["id"] in want]
    GENERIC["on"] = a.generic
    out = Path(a.out)
    rep = run(lays, out, a.full)
    images(out, lays, a.dpi)
    for lid, r in rep.items():
        print(f"{lid} {'CLEAN' if r['clean'] else 'HELD '} {r['name'][:46]:<46} gate={r['gate_rules']} "
              f"other={[x for x in r['rules'] if x not in RULES]} cut={len(r['cut'])}")
    print(f"{sum(1 for r in rep.values() if r['clean'])} of {len(rep)} pass the gate checks with this content; "
          f"look at {out / 'png'} before promoting any")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
