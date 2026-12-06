"""Look at what the slide library picks for the structures library_pick.KINDS draws from it: venn, agenda, timeline,
matrix, text block and roadmap slides with banking content. Renders each slide on its own, says which library layout (if any) the planner
picked and why the others lost (library_pick.LAST), validates the deck, and writes one PNG per slide so a person can
look at it before a layout stays in use. A layout that draws badly goes in library_pick.DENY.

    MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0 python testkit/forge_pick_kinds.py /tmp/picks [--dpi 80]

Output: <out>/<slide name>.pptx and .png, and a line per slide: picked item (or "native"), failing rules. The library
is the built-in one unless MESHPOOL_KB points elsewhere.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from engines.forge import library_pick as LP  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as VP  # noqa: E402

SRC = {"text": "Company accounts 2021-2025, deal team analysis"}
TK = {"text": "Three bidders can fund the offer without a financing condition"}
BL = [{"text": "The sponsor bid clears at 11.2x EBITDA with $450M of committed debt"},
      {"text": "Strategic bidders add $60M of synergies but need regulatory approval"},
      {"text": "Closing before 30 June avoids the covenant reset on the revolver"}]


def steps(rows):
    return [{"title": t, "text": x} for t, x in rows]


SLIDES = {
    "venn_buyers": {"archetype": "venn", "title": "Three buyer groups overlap on price and certainty of closing",
                    "sets": steps([("Strategic buyers", "Pay for synergies of about $60M a year; need approval"),
                                   ("Financial sponsors", "Pay up to 11.2x EBITDA with 5.0x debt"),
                                   ("Management buyout", "Know the business; limited equity")]),
                    "overlap": {"title": "Fundable bids", "text": "Price above $2.4B and committed financing"},
                    "takeaway": TK, "bullets": BL, "source": SRC},
    "venn_two": {"archetype": "venn", "title": "Lenders and sponsors both want the leverage covenant reset",
                 "sets": steps([("Lenders", "Want 2.5x net leverage and quarterly testing"),
                                ("Sponsors", "Want covenant-lite terms and room for add-ons")]),
                 "overlap": {"title": "Shared ground", "text": "Leverage below 3.0x with a step-down"},
                 "source": SRC},
    "agenda_five": {"archetype": "agenda", "title": "Agenda",
                    "sections": [{"title": "Situation", "detail": "Where the business stands after the 2024 buyout"},
                                 {"title": "Valuation", "detail": "What the company is worth on four methods"},
                                 {"title": "Financing", "detail": "How the offer is funded and what it costs"},
                                 {"title": "Risks", "detail": "What could still stop the deal"},
                                 {"title": "Next steps", "detail": "Decisions needed this month"}]},
    "agenda_four": {"archetype": "agenda", "title": "Today's meeting",
                    "sections": [{"title": "Performance", "detail": "Revenue and margin by division"},
                                 {"title": "Balance sheet", "detail": "Net debt and liquidity"},
                                 {"title": "Outlook", "detail": "2027 guidance and key risks"},
                                 {"title": "Decisions", "detail": "Dividend and buyback proposal"}]},
    "timeline_deal": {"archetype": "grid", "layout": "main_side", "title": "The deal closes in the third quarter of 2027",
                      "parts": [{"type": "process", "steps": steps([
                          ("Q1 2027", "Mandate signed and data room opened"),
                          ("Q2 2027", "Diligence finished and lenders chosen"),
                          ("Q3 2027", "Signing, approvals and funding"),
                          ("Q4 2027", "Integration plan starts")])},
                                {"type": "text", "lead": "Closing by September keeps the offer price", "bullets": [
                                    "Lenders have indicated terms for $450M", "Regulators need 8 weeks"]}],
                      "source": SRC},
    "timeline_years": {"archetype": "grid", "layout": "full", "title": "Leverage fell every year since the 2022 buyout",
                       "parts": [{"type": "process", "steps": steps([
                           ("2022", "Buyout at 5.2x net debt to EBITDA"), ("2023", "Revolver repaid, leverage 4.4x"),
                           ("2024", "Disposal of the logistics unit, 3.6x"), ("2025", "Cash conversion 88%, 3.1x"),
                           ("2026", "Refinancing at lower margin, 2.7x")])}],
                       "source": SRC},
    "matrix_swot": {"archetype": "grid", "layout": "full", "title": "SWOT of the target: strong margins, thin scale",
                    "parts": [{"type": "text", "lead": "Strengths", "bullets": [
                        "EBITDA margin of 21%, five points above peers", "Cash conversion above 85%"]},
                              {"type": "text", "lead": "Weaknesses", "bullets": [
                                  "Two customers are 38% of revenue", "Single plant in the south"]},
                              {"type": "text", "lead": "Opportunities", "bullets": [
                                  "Price rises of 3% are accepted by rivals", "Add-on deals in two markets"]},
                              {"type": "text", "lead": "Threats", "bullets": [
                                  "Input costs up 14% in a year", "A rival has cut prices 8%"]}],
                    "source": SRC},
    "matrix_2x2": {"archetype": "grid", "layout": "full", "title": "Four options for the 2x2 of price and risk",
                   "parts": [{"type": "text", "lead": "Sell now", "bullets": ["Highest price today", "Low risk"]},
                             {"type": "text", "lead": "Sell in 2027", "bullets": ["Price depends on margin", "Medium risk"]},
                             {"type": "text", "lead": "Merge", "bullets": ["Shares synergies", "High risk of delay"]},
                             {"type": "text", "lead": "Hold", "bullets": ["Keeps full control", "Needs new equity"]}],
                   "source": SRC},
    "text_pillars": {"archetype": "grid", "layout": "thirds", "title": "Three pillars carry the integration plan",
                     "parts": [{"type": "text", "lead": "Keep the customers",
                                "bullets": ["Call the top 50 accounts in the first week", "No price change in 2027"]},
                               {"type": "text", "lead": "Merge the cost base",
                                "bullets": ["Close two depots and save $14M a year", "One ERP by Q3 2028"]},
                               {"type": "text", "lead": "Keep the people",
                                "bullets": ["Retention bonus for 120 key staff", "One grading system by June"]}],
                     "source": SRC},
    "text_options": {"archetype": "grid", "layout": "halves", "title": "Two ways to fund the offer",
                     "parts": [{"type": "text", "lead": "All debt", "bullets": ["$450M term loan at 7.1%",
                                                                                 "Leverage peaks at 4.2x"]},
                               {"type": "text", "lead": "Debt and equity", "bullets": ["$300M debt and $150M equity",
                                                                                        "Leverage peaks at 3.1x"]}],
                     "source": SRC},
    "timeline_roadmap_part": {"archetype": "grid", "layout": "full", "title": "Entry roadmap: four gates in two years",
                              "parts": [{"type": "timeline", "milestones": [
                                  {"date": "Month 0", "label": "Sign co-manufacturer and approve $6M"},
                                  {"date": "Month 9", "label": "Launch in 1,200 modern-trade stores"},
                                  {"date": "Month 15", "label": "Add e-commerce and review price premium"},
                                  {"date": "Month 24", "label": "Build a plant if run-rate reaches $20M"}]}],
                              "source": SRC},
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--dpi", type=int, default=70)
    ap.add_argument("--only", help="comma-separated slide names")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from engines.forge.common import soffice_convert
    for name, s in SLIDES.items():
        if a.only and name not in a.only.split(","):
            continue
        path = out / f"{name}.pptx"
        res = R.render([dict(s)], str(path), carry=False, density="balanced", fix_labels=False)
        why = [f"{it[-6:]}: {w}" for _, it, w in LP.LAST]
        v = VP.validate(str(path), VP.load_rules(), render=True, density="balanced")
        rules = sorted({f["rule"] for f in v["failures"] if f["rule"] not in ("P12", "P13", "P15", "P16")})
        import zipfile
        names = zipfile.ZipFile(path).read("ppt/slides/slide1.xml").decode("utf8", "ignore")
        arch = re.search(r"arch:(\w+)", names)
        pdf = soffice_convert(str(path), "pdf", str(out))
        subprocess.run(["pdftoppm", "-r", str(a.dpi), "-png", "-singlefile", str(pdf), str(out / name)], check=True)
        print(f"{name:<16} drawn as {arch.group(1) if arch else '?':<10} rules={rules} errors={len(res['errors'])} "
              f"lost={why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
