"""Compile every MD workbook review in testkit/dcf_runs into app/docs/dcf/MD_PLAYBOOK.md, ranked by weighted frequency
(a blocking finding counts three). Run after a round: `python testkit/dcf_playbook.py`. The app loads the file into the MD's
blueprint (engines/valuation/md_author.py) and the builder's masterclass."""
import collections
import glob
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEMES = [
    ("walk", "Quantify the walk from your value to the market price and the consensus target, one line per lever in per-share terms (reverse DCF: which lever closes it), and say which side you believe and why. A gap with no written reason is the first thing an MD sends back.", r"market price|below the price|above the price|consensus target|gap to|reason_market|reverse dcf"),
    ("revenue", "Build revenue from operating drivers (segments, volume x price, customers x ARPU, capacity x utilisation) anchored on a sourced market view: market size and growth, consensus revenue, company guidance. History is the sanity check, never the source. Show consensus revenue next to the forecast and explain any gap.", r"revenue|market_cagr|market growth|run-rate|volume|growth of"),
    ("rates", "One rate means one value everywhere. Risk-free (local and terminal), cost of debt, tax rate and terminal growth agree across Inputs, the research tab, the DCF and the WACC build; a rate with no observation behind it, or a terminal risk-free the terminal growth contradicts, is wrong. The currency of the rate matches the currency of the cash flows.", r"risk.free|two cost|two terminal|cost of debt|tax rate|terminal rate"),
    ("wacc", "Build WACC visibly: CAPM with a relevered beta from a named peer table, equity risk premium and country risk with sources, after-tax cost of debt (tax counted once), target weights at market value; the WACC lies between the cost of debt and the cost of equity.", r"wacc|beta|capm|cost of equity|erp|equity risk"),
    ("terminal", "Reconcile the terminal value: Gordon and exit multiple side by side, the implied multiple against the peers', terminal value as a share of EV (flag above 70%), terminal capex and reinvestment consistent with growth and the return on new capital. A step in the discount rate at the terminal needs its own sourced reason.", r"terminal|gordon|exit multiple|implied multiple|tv "),
    ("bridge", "The EV-to-equity bridge ties to the latest balance sheet: every borrowing line, cash, leases, minorities, associates, and the diluted share count with its date and source. Dividends or events since the balance sheet date are handled, not parked as a question.", r"net debt|bridge|share count|shares|diluted|lease|minorit|dividend"),
    ("peers", "Exit multiple, comps and precedents come from a named, dated peer set (5 to 8 names, each with source and date) with median and range; the football field shows DCF, trading comps, precedents, the 52-week range and broker targets, and the summary says which method is primary and why.", r"peer|comps|precedent|football|multiple"),
    ("sources", "Every input carries a source, a date and a rationale; nothing is labelled 'user provided' unless the user gave it; illustrative values are marked; the research tab lists each figure with where it came from.", r"source|provenance|user.provided|unsourced|undated|cited"),
    ("forecast", "The forecast fades to a steady state: margins, capex against D&A, working-capital days and tax move on stated paths that do not contradict the history; terminal growth is below the risk-free and the return on new capital justifies the reinvestment.", r"margin|capex|d&a|working capital|fade|steady|reinvest|ronic|roic"),
    ("integrity", "Formulas, not typed numbers: every output traces to inputs; the Checks tab tests real things (balance, ties, bridge, terminal reconcile) and never shows OK above open review lines; panes frozen, link colours and number formats consistent.", r"typed|hard.?code|formula|checks|circular|error|freeze|colou?r|format"),
    ("scenarios", "Scenarios differ in the drivers (volume, price, margin, capex), not only in a switch; bull, base and bear each show a value per share in the right order, and sensitivity grids centre on the base case.", r"scenario|bull|bear|sensitivit|grid"),
    ("history", "History is complete and tied to the statements (three or more years of revenue, operating profit, D&A, capex, working capital, debt, cash), with units and currency stated and the latest actual year current; the spread is never empty.", r"history|historical|spread|units|currency|stale|latest actual"),
    ("conclusion", "Put the conclusion up front: value per share, range, upside or downside to the price, the primary method and why, and the two or three drivers that matter most.", r"conclusion|summary|recommend|primary method|up front|headline"),
]


def compile_playbook(runs: Path = ROOT / "testkit" / "dcf_runs") -> str:
    cnt: collections.Counter = collections.Counter()
    revs: dict = collections.defaultdict(set)
    files = sorted(glob.glob(str(runs / "**" / "md_review.json"), recursive=True))
    n = 0
    for f in files:
        r = (json.load(open(f)) or {}).get("workbook") or {}
        if not r.get("issues"):
            continue
        n += 1
        for i in r["issues"]:
            t = " ".join(str(i.get(k, "")) for k in ("issue", "fix", "where")).lower()
            for k, _, rx in THEMES:
                if re.search(rx, t):
                    cnt[k] += 3 if i.get("severity") == "blocking" else 1
                    revs[k].add(f)
                    break
    text = {k: t for k, t, _ in THEMES}
    out = ["# What the MD always demands of a DCF workbook", "",
           f"Compiled from {n} MD workbook reviews (Autodesk, Deere, Oriental Weavers, Edita; Sonnet and DeepSeek builders), ranked by weighted "
           "frequency (a blocking finding counts three). Regenerate with `python testkit/dcf_playbook.py`; the app also stores each new "
           "review's lessons in memory kind \"excel\", which is loaded with this. Read it before building and before reviewing.", ""]
    for rank, (k, _) in enumerate(cnt.most_common(), 1):
        out.append(f"{rank}. {text[k]} (raised in {len(revs[k])} of {n} reviews)")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    dest = ROOT / "app" / "docs" / "dcf" / "MD_PLAYBOOK.md"
    dest.write_text(compile_playbook(), encoding="utf-8")
    print("wrote", dest)
