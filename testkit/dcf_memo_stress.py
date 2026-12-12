"""Release test for the two-deliverable request users really type: "make me a DCF and investment memorandum for X".

Hamza, Dec 11: "sometimes when I give it the prompt and I tell it make me an X company DCF and investment memorandum,
it ends up giving me nothing. It just keeps going forever and fails." Each case runs the real app with a real model
(DeepSeek only: every other model is refused by MH_MODEL_ALLOW), end to end through the chat agent, the way
testkit/deck_stress.py runs decks.

    python3 testkit/dcf_memo_stress.py --out DIR --base-url URL [--only us,egx] [--parallel 1] [--limit 1500]

Cases: a US-listed company, an Egyptian (EGX) company with no SEC filings, a company named with no file attached, and
the concurrent case: five chats at once using all four engines (DCF and memo, a deck, an analysis, a document).

PASS for a DCF-and-memo case (the release bar): the turn ends inside the hard limit, and the folder has BOTH the DCF
workbook and the memo, every time. A workbook whose Cover says it is not ready to send still ships, and the memo names
its open points. No unrecovered incident, no error shown. Never an empty result, never a turn past the limit.
"""
from __future__ import annotations

import argparse
import concurrent.futures as CF
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "testkit"))
import deck_matrix as DM
import deck_stress as DS

DEEPSEEK = "deepseek-v4.1-flash,deepseek-v4-flash"

CASES = [
    {"name": "us", "messages": ["Make me a DCF and an investment memorandum for Autodesk."]},
    {"name": "egx", "messages": ["Make me a DCF and investment memorandum for Oriental Weavers (EGX: ORWE)."]},
    {"name": "egx-name-only", "messages": ["dcf and investment memo for CI Capital"]},
    {"name": "us-name-only", "messages": ["make me a dcf and investment memorandum for duolingo"]},
    # the owner's Edita run (Dec 11, docs/dev/EDITA_RUN_PLAN.md): a PE-style DCF in a high-inflation currency, from the
    # name only, then "5 years back, 5 forward, find it all yourself". Tests the discount-rate and terminal-growth gates
    {"name": "edita-pe", "kind": "pe", "messages": [
        ("Can you make a DCF model in a private equity style because I have a pipe fund and I want to know if I should "
         "invest in Edita, the Egyptian F&B company, or not? Make the DCF model please"),
        ("The model should be 5 years back, 5 years forward I want to see the spreading, financial analysis, "
         "everything and I need you to find all of it yourself")]},
    # deal terms missing: the agent asks or labels placeholders, and does not start follow-up work it offered itself
    {"name": "missing-deal-terms", "kind": "pe", "messages": [
        "Build me a private equity returns model for taking a stake in Juhayna Food Industries for my fund."]},
    {"name": "five-chats", "parallel_chats": [
        "Make me a DCF and investment memorandum for Commercial International Bank Egypt.",
        "Make me a DCF and an investment memorandum for Etsy.",
        "Make a 6-slide deck on the outlook for Egyptian fintech.",
        "Analyse sales.csv: which region grew fastest, and chart the monthly trend.",
        "Write a two-page Word memo on the risks of a weaker Egyptian pound for importers."],
     "files": ["sales_csv"]},
]


def _deliverables(work: Path, t0: float) -> dict:
    got = {"xlsx": [], "memo": [], "pptx": [], "other": []}
    for p in work.rglob("*"):
        if not p.is_file() or any(x.startswith(".") for x in p.relative_to(work).parts) or p.stat().st_mtime < t0:
            continue
        s = p.suffix.lower()
        key = "xlsx" if s in (".xlsx", ".xlsm") else "memo" if s in (".docx", ".pdf") else "pptx" if s == ".pptx" \
            else "other"
        got[key].append(str(p.relative_to(work)))
    return got


_OPEN_WORDS = re.compile(r"open point|not ready|outstanding|unresolved|to be confirmed|still open|open question|"
                         r"not (?:yet )?signed off|caveat", re.IGNORECASE)


def _text_of(p: Path) -> str:
    try:
        if p.suffix.lower() == ".docx":
            import docx
            d = docx.Document(str(p))
            return "\n".join([x.text for x in d.paragraphs] + [c.text for t in d.tables for r_ in t.rows for c in r_.cells])
        if p.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
    except Exception as e:  # noqa: BLE001
        return f"(unreadable: {e})"
    return ""


def memo_covers_open_points(xlsx: Path, memo: Path) -> str:
    """"" when the memo is fine; else why not. A workbook whose Cover says it is not ready must have its open points in
    the memo: an open-points phrase, or at least a third of the points named by their distinctive words."""
    sys.path.insert(0, str(REPO / "app"))
    try:
        from engines.sheets import scanned as SN
        head, pts = SN.cover_status(str(xlsx))
    except Exception as e:  # noqa: BLE001
        return f"could not read the workbook's Cover ({type(e).__name__})"
    text = _text_of(memo)
    if len(text.strip()) < 600:
        return f"the memo {memo.name} is nearly empty ({len(text.strip())} characters)"
    if not head.startswith(("Not ready to send", "Draft")):
        return ""
    if _OPEN_WORDS.search(text):
        return ""
    low = text.lower()
    hit = 0
    for pt in pts:
        words = {w for w in re.findall(r"[a-z]{7,}", pt.lower())}
        if words and sum(w in low for w in words) >= max(1, len(words) // 3):
            hit += 1
    if pts and hit * 3 >= len(pts):
        return ""
    return f"the workbook is not ready to send but the memo does not name its open points ({len(pts)} on the Cover)"


_OFFER = re.compile(r"(?:want me to|shall i|should i|which (?:one )?do you want|would you like me to|do you want me to|"
                    r"say \"[^\"]+\" and i'll|tell me (?:which|whether))[^?]{0,200}\?", re.IGNORECASE)
_CHECKS = re.compile(r"(\d+) checks? on the workbook passed[^\n]*?(?:(\d+) checks? on the workbook did not pass)?|"
                     r"X\d+=\w+", re.IGNORECASE)


def run_metrics(home: Path) -> dict:
    """The plan's measures for one case (docs/dev/EDITA_RUN_PLAN.md, "How to confirm the plan works"), from the app's
    own session traces: tool steps, model calls, steps to the first workbook, rebuilds, the last checker result, and
    offers the agent took up itself in the same turn."""
    m = {"steps": 0, "model_calls": 0, "first_workbook_step": None, "rebuilds": 0, "last_check": "", "self_accepted": 0}
    for tr in sorted(home.glob("runs/sessions/*/trace.jsonl")):
        for line in tr.read_text(errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ev") == "llm":
                m["model_calls"] += 1
            if r.get("ev") != "tool":
                continue
            m["steps"] += 1
            name, args, res = str(r.get("name") or ""), str(r.get("args") or ""), str(r.get("result") or "")
            wrote = ("dcf_from_scanned" in name and "Saved the DCF workbook" in res) or (
                re.search(r"openpyxl|xlsxwriter", args) and re.search(r"\.save\(|python3? [\w./-]+\.py", args)) or (
                "make_spreadsheet" in name and "Saved" in res)
            if wrote:
                m["rebuilds"] += 1
                if m["first_workbook_step"] is None:
                    m["first_workbook_step"] = m["steps"]
            if "check_workbook" in name:
                m["last_check"] = " ".join(x.group(0) for x in _CHECKS.finditer(res))[:200] or res[:200]
    return m


def self_accepted(turns: list) -> int:
    """Replies that offered the user a choice or a next step and then went on in the same turn."""
    n = 0
    for t in turns or []:
        said = [x for x in (t or {}).get("assistant") or [] if str(x).strip()]
        n += sum(1 for x in said[:-1] if _OFFER.search(str(x).strip()))
    return n


def verdict(r: dict, limit: float) -> tuple[str, list[str]]:
    why = []
    if r.get("skipped") or r.get("create_error") or r.get("harness_error"):
        return "NOT RUN", [str(r.get("skipped") or r.get("create_error") or r.get("harness_error"))[:200]]
    turns = [t for t in r.get("turns") or [] if t]
    if not turns:
        return "FAIL", ["no turn recorded"]
    for t in turns:
        if t.get("timed_out") or float(t.get("seconds") or 0) > limit:
            why.append(f"turn ran {float(t.get('seconds') or 0):.0f} s (hard limit {limit:.0f} s)")
        for e in t.get("errors") or []:
            why.append("error shown: " + e[:160])
    got = r.get("got") or {}
    said = " ".join(" ".join(t.get("assistant") or []) for t in turns).lower()
    if r.get("kind") == "pe":
        work = Path(r.get("work") or "")
        if r["name"] == "edita-pe" and not got.get("xlsx"):
            why.append("no DCF workbook delivered")
        if (r.get("metrics") or {}).get("self_accepted"):
            why.append(f"took up its own offer {r['metrics']['self_accepted']} time(s) without the user")
        if r["name"] == "missing-deal-terms" and not re.search(
                r"entry price|stake|cheque|ticket size|exit (?:multiple|year)|placeholder|assum", said):
            why.append("neither asked for the deal terms nor labelled them as placeholders")
    elif r["name"] != "five-chats":
        # the release bar (owner, Dec 11): a DCF and a memo every time; a model that is not ready still ships, and the
        # memo names its open points
        work = Path(r.get("work") or "")
        if not got.get("xlsx"):
            why.append("no DCF workbook delivered")
        if not got.get("memo"):
            why.append("no memo delivered")
        if got.get("xlsx") and got.get("memo") and work.is_dir():
            miss = memo_covers_open_points(work / got["xlsx"][0], work / got["memo"][0])
            if miss:
                why.append(miss)
    else:
        if len(got.get("xlsx") or []) < 2 or len(got.get("memo") or []) < 3 or not got.get("pptx"):
            why.append(f"five chats delivered {json.dumps({k: len(v) for k, v in got.items()})}")
    bad = [i for i in r.get("incidents") or [] if i.get("recovered") is not True]
    if bad:
        why.append("unrecovered incidents: " + "; ".join(f"{i['component']}/{i['code']}" for i in bad[:6]))
    return ("PASS" if not why else "FAIL"), why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--base-url", required=True, help="the staging gateway, e.g. https://llm.stg.meshpool.ai/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--limit", type=float, default=1500, help="the hard limit for one turn, in seconds")
    ap.add_argument("--budget", type=float, default=5)
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not a.model.startswith("deepseek") or "economy" in a.model:
        sys.exit("DeepSeek models only for this test (and not the economy one)")
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DECK_MATRIX_APP"] = str(DM.APP)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    a.config = (f"MESHPOOL_BASE_URL={a.base_url}\nMESHPOOL_API_KEY=proxy-injected\nMH_MODEL={a.model}\n"
                f"MH_MODEL_ALLOW={DEEPSEEK}\n")
    os.environ["MH_MODEL_ALLOW"] = DEEPSEEK
    todo = [c for c in CASES if not a.only or c["name"] in a.only.split(",")]
    s0 = DM.spend(a.base_url, a.model)
    print(f"spend at start: {s0}", flush=True)
    guard, lock = {}, threading.Lock()

    def one(c):
        with lock:
            s = DM.spend(a.base_url, a.model)
            if s is not None and s0 is not None and s - s0 > a.budget:
                guard["stop"] = f"budget: spent {s - s0:.2f} USD"
        t0 = time.time()
        case = dict(c, limit=a.limit)
        rec = DS.run_case(case, out, a, guard)
        rec["got"] = _deliverables(out / "runs" / c["name"] / "work", t0)
        rec["work"] = str(out / "runs" / c["name"] / "work")
        rec["spend_after"] = DM.spend(a.base_url, a.model)
        rec["kind"] = c.get("kind", "")
        try:
            rec["metrics"] = dict(run_metrics(out / "runs" / c["name"] / "home"),
                                  self_accepted=self_accepted(rec.get("turns")), seconds=round(time.time() - t0))
        except Exception as e:  # noqa: BLE001 - the measures never fail a case
            rec["metrics"] = {"error": f"{type(e).__name__}: {e}"}
        (out / "raw").mkdir(exist_ok=True)
        (out / "raw" / f"{c['name']}.json").write_text(json.dumps(rec, indent=1, default=str, ensure_ascii=False))
        v, why = verdict(rec, a.limit)
        print(f"{c['name']}: {v} {time.time() - t0:.0f}s {why[:4]}", flush=True)
        return c["name"], v, why

    with CF.ThreadPoolExecutor(a.parallel) as ex:
        res = list(ex.map(one, todo))
    lines = ["| case | verdict | why |", "|---|---|---|"] + [f"| {n} | {v} | {'; '.join(w)[:400]} |" for n, v, w in res]
    mets = []
    for n, _, _ in res:
        try:
            mets.append((n, json.loads((out / "raw" / f"{n}.json").read_text()).get("metrics") or {}))
        except (OSError, ValueError):
            pass
    if mets:
        keys = ["seconds", "steps", "model_calls", "first_workbook_step", "rebuilds", "self_accepted", "last_check"]
        lines += ["", "| case | " + " | ".join(keys) + " |", "|---|" + "---|" * len(keys)]
        lines += [f"| {n} | " + " | ".join(str(m.get(k, "")) for k in keys) + " |" for n, m in mets]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"spend at end (may lag): {DM.spend(a.base_url, a.model)} (start {s0})")


if __name__ == "__main__":
    main()
