"""Deterministic office pipelines: small model steps with checked outputs, everything else in code.

A deck from a supplied template (`deck_build`) and a DCF workbook from researched facts (`dcf_build`) each run as a fixed
sequence. The model is asked one small question at a time (which template slides, what goes in this slide's boxes, what
are the inputs); every answer is checked by code against the template's real capacities or the kit's own builder, and a
wrong answer goes back once or twice with the exact complaint. What the model cannot get right is cut or flagged by code,
never left to a loop. A step that cannot run (no model configured) says so in one sentence and the caller falls back to
the manual tools.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from engines.office_kits import tools as KT

MAX_SOURCE = 14000


# ------------------------------------------------------------------ the model, one small checked step at a time

def _client():
    from meshpool_harness.core.client import LiveClient
    from meshpool_harness.providers import configured_model
    return LiveClient("office_pipeline"), configured_model(None)


class Steps:
    """Counts the model calls of one pipeline run, and retries a step whose answer fails its check."""

    def __init__(self, client=None, model=None):
        self.client, self.model = (client, model) if client is not None else _client()
        self.calls = 0
        self.retries = 0
        self.log: list[str] = []

    def ask(self, system: str, user: str, check, task_id: str, tries: int = 3, max_tokens: int = 3500):
        """JSON answer to `system`+`user` that `check(obj)` accepts (it returns "" or the complaint). (obj, "") or (best, why)."""
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        obj, err, txt = None, "no answer", ""
        for _ in range(tries):
            self.calls += 1
            try:
                r = self.client.chat(model=self.model, messages=msgs, max_tokens=max_tokens, temperature=0.1,
                                     task_id=task_id, extra={"response_format": {"type": "json_object"}})
                txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                obj = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            except Exception as e:  # noqa: BLE001
                err = f"not valid JSON ({type(e).__name__})"
                msgs = msgs[:2] + [{"role": "assistant", "content": txt[:1500]},
                                   {"role": "user", "content": f"That was {err}. Answer again with one JSON object only."}]
                self.retries += 1
                continue
            err = check(obj)
            if not err:
                return obj, ""
            self.retries += 1
            self.log.append(f"{task_id}: retry because {err[:120]}")
            msgs = msgs[:2] + [{"role": "assistant", "content": txt[:3000]},
                               {"role": "user", "content": f"Not accepted: {err}\nAnswer again, the full JSON object, fixing exactly that."}]
        return obj, err


# ------------------------------------------------------------------ reading the sources

def read_source(path: str | None, notes: str = "") -> str:
    parts = []
    if notes:
        parts.append(notes.strip())
    if path:
        p = Path(path)
        suf = p.suffix.lower()
        try:
            if suf == ".docx":
                import docx
                d = docx.Document(str(p))
                parts.append("\n".join(x.text for x in d.paragraphs if x.text.strip()))
                for t in d.tables:
                    for row in t.rows:
                        parts.append(" | ".join(c.text.strip() for c in row.cells))
            elif suf == ".pdf":
                parts.append(subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True,
                                            timeout=120).stdout)
            elif suf in (".xlsx", ".xlsm"):
                import openpyxl
                wb = openpyxl.load_workbook(str(p), data_only=True)
                for ws in wb:
                    parts.append(f"## {ws.title}")
                    for row in ws.iter_rows(values_only=True):
                        if any(v is not None for v in row):
                            parts.append(" | ".join("" if v is None else str(v) for v in row))
            else:
                parts.append(p.read_text(encoding="utf8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            parts.append(f"(could not read {p.name}: {e})")
    return "\n".join(parts)[:MAX_SOURCE]


# ------------------------------------------------------------------ deck from a template

def _slots(slide: dict) -> list[dict]:
    """The text boxes of one profiled slide that a fill may change, with their real capacity."""
    out = []
    for sh in slide.get("shapes", []):
        txt = (sh.get("text") or "").strip()
        if not txt or sh.get("has_field"):
            continue
        cap = int((sh.get("cap_lines") or 1) * (sh.get("cap_chars_per_line") or 20))
        out.append({"id": sh["id"], "sample": txt, "cap": max(cap, 4), "size": sh.get("size_pt"),
                    "lines": sh.get("cap_lines") or 1, "foot": (sh.get("y") or 0) > 6.6})
    return out


def _is_page_number(text, slot: dict | None = None) -> bool:
    """A page number is digits at the foot of the slide; digits in the body (a tile's "03") are content."""
    t = text["sample"] if isinstance(text, dict) else text
    foot = text.get("foot") if isinstance(text, dict) else (slot or {}).get("foot", True)
    return bool(re.fullmatch(r"\d{1,3}", t.strip())) and bool(foot)


def _catalog(profile: dict) -> tuple[str, dict]:
    """One line per template slide for the storyline step, and the slots by slide number."""
    lines, slots = [], {}
    n = len(profile["slides"])
    for sl in profile["slides"]:
        k = sl["slide"]
        slots[k] = _slots(sl)
        body = [s for s in slots[k] if not _is_page_number(s)]
        kinds = {}
        for sh in sl.get("shapes", []):
            kinds[sh.get("kind", "?")] = kinds.get(sh.get("kind", "?"), 0) + 1
        big = sum(1 for sh in sl.get("shapes", []) if sh.get("kind") == "PICTURE" and (sh.get("w") or 0) * (sh.get("h") or 0) > 3.0)
        extra = ", ".join(f"{v} {k_.lower()}" for k_, v in kinds.items() if k_ in ("TABLE", "CHART", "PICTURE", "GROUP"))
        if big and k not in (1, n):
            extra += f", {big} LARGE ILLUSTRATION(S) with the template's own labels: avoid"
        head = max(body, key=lambda s: (s["size"] or 0), default=None)
        role = "COVER" if k == 1 else "CLOSING" if k == n or "thank" in " ".join(s["sample"].lower() for s in body) else ""
        lines.append(f"{k}: {role + ' ' if role else ''}{len(body)} text boxes ({extra or 'no visuals'}); "
                     f"headline sample: '{(head['sample'] if head else '')[:55]}'")
    return "\n".join(lines), slots


PLAN_SYSTEM = (
    "You plan a slide deck that must be built from the slides of a supplied template. Reply with one JSON object: "
    '{"deck_title": str, "footer": str, "slides": [{"template_slide": int, "message": str}]}. '
    "Each entry takes one template slide (it may be used twice) and says in one full sentence what that slide must say, "
    "using only facts in the source. The first slide is the template's cover and the last its closing slide. "
    "Titles read as a memo that makes the case. Choose template slides whose box count fits the content; do not choose "
    "slides with far more boxes than you have facts for.")

SLIDE_SYSTEM = (
    "You fill the text boxes of ONE slide of a deck. Reply with one JSON object: "
    '{"text": {"<box id>": "new text"}, "delete": [<box id>]}. Rules: every box listed must be in text or in delete. '
    "Delete a box when the content has nothing for it. Never exceed a box's max characters. Keep each box the same kind "
    "of text as its sample (a short label stays a short label, a headline stays a one-sentence takeaway with its number). "
    "Use only facts and numbers from the source; never invent a figure. No all caps. Plain text, no bullets or markdown.")


def _fit_text(text: str, cap: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= cap:
        return text
    cut = text[: cap - 1].rsplit(" ", 1)[0].rstrip(",;:- ")
    return cut + "…" if len(cut) > cap * 0.4 else text[:cap]


def _check_slide(slots: list[dict]):
    ids = {s["id"]: s for s in slots}

    def check(obj):
        if not isinstance(obj, dict) or not isinstance(obj.get("text", {}), dict):
            return "the JSON must have a `text` object"
        text = {str(k): v for k, v in (obj.get("text") or {}).items()}
        dele = {str(x) for x in obj.get("delete") or []}
        bad = [k for k in list(text) + list(dele) if int(k) not in ids] if all(str(k).isdigit() for k in list(text) + list(dele)) else ["non-numeric id"]
        if bad:
            return f"unknown box id(s) {bad}; the ids are {sorted(ids)}"
        missing = [i for i in ids if str(i) not in text and str(i) not in dele]
        if missing:
            return f"box(es) {missing} are in neither `text` nor `delete`"
        long = [f"box {k} has {len(str(v))} characters, max {ids[int(k)]['cap']}" for k, v in text.items()
                if len(str(v)) > ids[int(k)]["cap"]]
        if long:
            return "; ".join(long[:5]) + ". Shorten them; do not just cut the end."
        head = max(slots, key=lambda s: (s["size"] or 0))
        hv = str(text.get(str(head["id"]), ""))
        if str(head["id"]) in text and head["cap"] >= 30 and len(hv.split()) < 5 and (head["size"] or 0) >= 18:
            return f"box {head['id']} is the headline: write a full-sentence takeaway of at least 6 words with its number, not a label"
        empty = [k for k, v in text.items() if not str(v).strip()]
        if empty:
            return f"box(es) {empty} are empty; put text or list them in `delete`"
        return ""
    return check


def _slide_prompt(n: int, message: str, slots: list[dict], source: str, problems: str = "") -> str:
    boxes = "\n".join(f"- id {s['id']}: max {s['cap']} characters, about {s['lines']} line(s); sample: '{s['sample'][:90]}'"
                      for s in slots)
    return (f"Slide {n}. It must say: {message}\n\nBoxes:\n{boxes}\n"
            + (f"\nPROBLEMS in the first attempt to fix: {problems}\n" if problems else "")
            + f"\nSOURCE:\n{source}")


def deck_build(template: str, output: str, source: str | None = None, notes: str = "", request: str = "",
               slides: str = "6-8", client=None, model=None) -> tuple[str, bool]:
    """A deck from a supplied template, in small checked steps: profile (code), choose slides (1 model step), fill each
    slide's boxes (1 model step per slide, checked against the box capacities), build and check (code), repair only the
    slides the checks flag (1 model step each, at most twice). Returns the report; the file is `output`."""
    if (e := KT._exists(template, source)):
        return e, True
    if not output.lower().endswith(".pptx") or Path(output).resolve() == Path(template).resolve():
        return "`output` must be a new .pptx name.", True
    lo, hi = (int(x) for x in (re.findall(r"\d+", slides) + ["6", "8"])[:2]) if re.findall(r"\d+", slides) else (6, 8)
    lo, hi = min(lo, hi), max(lo, hi)
    if not (source or notes.strip()):
        return "deck_build needs the content: pass `source` (a file) or `notes` (text).", True
    t0 = time.time()
    try:
        steps = Steps(client, model)
    except Exception as e:  # noqa: BLE001
        return (f"deck_build needs a configured model and none is available ({type(e).__name__}). Use the manual route: "
                "deck_profile, deck_structure, deck_fill, deck_check."), True
    work = Path(tempfile.mkdtemp(prefix="deckbuild."))
    try:
        prof_path = work / "profile.json"
        text, rc = KT._run(KT.DECKKIT, ["profile", template, "-o", str(prof_path)])
        if rc != 0:
            return f"The template could not be profiled: {text}", True
        profile = json.loads(prof_path.read_text())
        catalog, slots = _catalog(profile)
        src = read_source(source, notes)
        if not src.strip():
            return "deck_build needs the content: pass `source` (a file) or `notes` (text).", True
        total = len(profile["slides"])

        def check_plan(obj):
            sl = obj.get("slides") if isinstance(obj, dict) else None
            if not isinstance(sl, list) or not sl:
                return "`slides` must be a non-empty list"
            for e in sl:
                if not isinstance(e, dict) or not isinstance(e.get("template_slide"), int) or not 1 <= e["template_slide"] <= total:
                    return f"every entry needs template_slide between 1 and {total}"
                if not str(e.get("message") or "").strip():
                    return "every entry needs a message"
            if not lo <= len(sl) <= hi:
                return f"give {lo} to {hi} slides, not {len(sl)}"
            if sl[0]["template_slide"] != 1:
                return "the first slide must be the template's cover (template_slide 1)"
            if sl[-1]["template_slide"] != total:
                return f"the last slide must be the template's closing slide (template_slide {total})"
            return ""

        plan, err = steps.ask(PLAN_SYSTEM, f"REQUEST: {request or 'Build the deck from the source.'}\nSlides wanted: {lo} to {hi}.\n\n"
                              f"TEMPLATE SLIDES:\n{catalog}\n\nSOURCE:\n{src}", check_plan, "deck-plan")
        if err or not plan:
            return f"The storyline step did not produce a usable plan ({err}). Use the manual route.", True
        order = [e["template_slide"] for e in plan["slides"]]
        structured = work / "structured.pptx"
        text, rc = KT._run(KT.STRUCTURE, [template, "--order", ",".join(map(str, order)), "-o", str(structured)])
        if rc != 0:
            return f"Restructuring the template failed: {text}", True
        footer = str(plan.get("footer") or plan.get("deck_title") or "").strip()
        footers = {}
        for k in set(order):
            for s in slots[k]:
                footers.setdefault(s["sample"], set()).add(k)
        repeated = {t for t, ks in footers.items() if len(ks) >= 3 and not _is_page_number(t, {"foot": True})}   # the template's running footer

        spec: dict = {}
        per_slide: dict[int, dict] = {}
        flags: list[str] = []
        for pos, e in enumerate(plan["slides"], 1):
            k = e["template_slide"]
            mine = [s for s in slots[k] if not _is_page_number(s) and s["sample"] not in repeated]
            fixed = {}
            for s in slots[k]:
                if _is_page_number(s):
                    fixed[str(s["id"])] = f"{pos:02d}" if len(s["sample"].strip()) > 1 else str(pos)
                elif s["sample"] in repeated and footer:
                    fixed[str(s["id"])] = _fit_text(footer, s["cap"])
            if not mine:
                per_slide[pos] = {"text": fixed, "delete": []}
                continue
            ans, err = steps.ask(SLIDE_SYSTEM, _slide_prompt(pos, e["message"], mine, src), _check_slide(mine), f"deck-slide-{pos}")
            ans = ans if isinstance(ans, dict) else {"text": {}, "delete": []}
            text_ = {str(i): v for i, v in (ans.get("text") or {}).items() if str(i).isdigit()}
            dele = [int(i) for i in ans.get("delete") or [] if str(i).isdigit()]
            for s in mine:                                       # what the model got wrong is cut or removed by code
                sid = str(s["id"])
                if sid in text_:
                    if len(str(text_[sid])) > s["cap"]:
                        flags.append(f"slide {pos} box {sid} cut to fit")
                    text_[sid] = _fit_text(str(text_[sid]), s["cap"])
                elif s["id"] not in dele:
                    dele.append(s["id"])
                    flags.append(f"slide {pos} box {sid} had no content and was removed")
            per_slide[pos] = {"text": {**fixed, **text_}, "delete": dele, "msg": e["message"], "slots": mine}

        def write_spec():
            sp = {"slides": [{"slide": pos, "text": v["text"], **({"delete": v["delete"]} if v["delete"] else {})}
                             for pos, v in sorted(per_slide.items())]}
            (work / "spec.json").write_text(json.dumps(sp), encoding="utf8")

        out_tmp = work / "out.pptx"
        report_checks = ""
        for rnd in range(3):
            write_spec()
            text, rc = KT._run(KT.DECKKIT, ["fill", str(structured), str(work / "spec.json"), "-o", str(out_tmp)])
            if rc != 0:
                return f"Filling the template failed: {text}", True
            shutil.copy(structured, work / "baseline.pptx")
            chk, bad = KT.deck_check(str(out_tmp), template=template, baseline=str(work / "baseline.pptx"),
                                     requested=f"{lo}-{hi} slides")
            report_checks = chk
            flagged: dict[int, list[str]] = {}
            for m in re.finditer(r"slide\s+(\d+)\s+shape\s+(\d+)\s+(OVERFLOW|TIGHT|WIDER)[^\n]*", chk):
                flagged.setdefault(int(m.group(1)), []).append(m.group(0).strip()[:140])
            for m in re.finditer(r"slide\s+(\d+)\s+shape\s+(\d+):\s+unchanged from template[^\n]*", chk):
                flagged.setdefault(int(m.group(1)), []).append(m.group(0).strip()[:140])
            if not flagged or rnd == 2:
                break
            for pos, probs in flagged.items():                  # repair only the flagged slides, with the exact complaint
                v = per_slide.get(pos)
                if not v or "slots" not in v:
                    continue
                ans, err = steps.ask(SLIDE_SYSTEM, _slide_prompt(pos, v["msg"], v["slots"], src, "; ".join(probs)),
                                     _check_slide(v["slots"]), f"deck-fix-{pos}", tries=2)
                if isinstance(ans, dict) and not err:
                    v["text"].update({str(i): _fit_text(str(t), next(s["cap"] for s in v["slots"] if s["id"] == int(i)))
                                      for i, t in (ans.get("text") or {}).items() if str(i).isdigit()})
                    v["delete"] = [int(i) for i in ans.get("delete") or [] if str(i).isdigit()]
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(out_tmp, output)
        left = [ln for ln in report_checks.splitlines() if re.search(r"/(content|renderer|template)\]|OVERFLOW|unchanged from template|Not checked", ln)]
        rep = [f"Deck written to {output}: {len(order)} slides from template slides {order}.",
               f"Model steps: {steps.calls} calls, {steps.retries} retried; {time.time() - t0:.0f} s."]
        if flags:
            rep.append("Adjusted by code: " + "; ".join(flags[:8]) + ".")
        rep.append("Remaining after the checks: " + ("none." if not left else "\n  " + "\n  ".join(left[:10])))
        rep.append("Titles: " + " | ".join(str(e["message"])[:70] for e in plan["slides"]))
        return "\n".join(rep), False
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ a DCF workbook from researched facts

DCF_SYSTEM = (
    "You turn researched facts about a listed company into the input file of a DCF workbook builder. Reply with one JSON "
    "object of exactly this shape (an example follows). Use only numbers found in the FACTS; where a number is a judgment "
    "(risk-free rate, beta, equity risk premium, long-run growth) say so in its *_note field and give the reasoning in "
    "one clause. Every input needs a note or a sources entry saying where it came from. Seven forecast years for each "
    "scenario; Base, Bear and Bull must differ. Units: say the unit (mn) and keep one currency throughout. "
    "Percentages are decimals (0.18 = 18%). NEVER invent the company's own figures: the current share price, diluted shares "
    "outstanding, latest annual revenue, net working capital, and the debt, leases, cash and minorities of the bridge must "
    "each appear in the FACTS (the same number, in the stated unit). If the FACTS do not hold them, reply instead with "
    '{"missing": ["price", "shares", ...]} naming what is missing, and nothing else.')


def _numbers(text: str) -> list[float]:
    out = []
    for m in re.finditer(r"(?<![\w.])-?\d[\d,]*\.?\d*", text):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            pass
    return out


def _grounded(value: float, nums: list[float]) -> bool:
    """The figure, or the figure in other units (mn / bn / thousands, percent), appears in the facts."""
    if not value:
        return True
    for scale in (1, 1e3, 1e6, 1e-3, 1e-6):
        v = value * scale
        if any(abs(n - v) <= max(abs(v) * 0.005, 0.005) for n in nums):
            return True
    return False


def _ungrounded(d: dict, facts: str) -> list[str]:
    nums = _numbers(facts)
    bad = []
    for key in ("price", "shares", "base_revenue", "base_nwc"):
        if not _grounded(float(d.get(key) or 0), nums):
            bad.append(key)
    for key in ("debt", "leases", "cash", "nci"):
        if not _grounded(float((d.get("bridge") or {}).get(key) or 0), nums):
            bad.append(f"bridge.{key}")
    return bad


def _dcf_sanity(d: dict) -> str:
    try:
        need = ["company", "currency", "unit", "valuation_date", "base_year", "price", "shares", "base_revenue", "base_nwc",
                "tax_rate", "scenarios", "wacc", "terminal", "bridge", "sources"]
        miss = [k for k in need if k not in d]
        if miss:
            return f"missing keys {miss}"
        sc = d["scenarios"]
        if set(sc) != {"Base", "Bear", "Bull"}:
            return "scenarios must be exactly Base, Bear and Bull"
        for name, s in sc.items():
            for k in ("growth", "ebitda_margin", "da_pct", "capex_pct", "nwc_pct"):
                v = s.get(k)
                if not isinstance(v, list) or len(v) != 7 or not all(isinstance(x, (int, float)) for x in v):
                    return f"{name}.{k} must be a list of 7 numbers"
            if any(not -0.6 < g < 1.5 for g in s["growth"]) or any(not -0.2 < m < 0.8 for m in s["ebitda_margin"]):
                return f"{name}: growth or margin outside a plausible range (decimals, not percents)"
        w, t = d["wacc"], d["terminal"]
        rf, beta, erp = float(w["rf"]), float(w["beta"]), float(w["erp"])
        ke = rf + beta * erp + float(w.get("crp", 0)) + float(w.get("size", 0))
        wd = float(w["debt_weight"])
        wacc = (1 - wd) * ke + wd * float(w["kd"]) * (1 - float(d["tax_rate"]))
        if not 0 <= wd < 1 or not 0 < wacc < 0.6:
            return f"WACC {wacc:.3f} is implausible; check rf, beta, erp, kd and debt_weight (decimals)"
        if float(t["g"]) >= wacc - 0.02:
            return f"terminal growth {t['g']} must be at least 2 points below the WACC {wacc:.3f}"
        if float(d["price"]) <= 0 or float(d["shares"]) <= 0 or float(d["base_revenue"]) <= 0:
            return "price, shares and base_revenue must be positive"
    except (TypeError, ValueError, KeyError) as e:
        return f"inputs not usable: {type(e).__name__}: {e}"
    return ""


def dcf_build(company: str, output: str, facts: str | None = None, notes: str = "", client=None, model=None) -> tuple[str, bool]:
    """A DCF workbook from researched facts, in small checked steps: read the facts (code), write the input file (1 model
    step, checked by the sanity rules and by the kit's own builder, retried with the exact complaint), build, recalculate,
    verify against the kit's independent calculation and audit (code). Fails loudly when a check does not pass."""
    if (e := KT._exists(facts)):
        return e, True
    if not output.lower().endswith(".xlsx"):
        return "`output` must end in .xlsx.", True
    src = read_source(facts, notes)
    if not src.strip():
        return "dcf_build needs the researched facts: pass `facts` (a file such as research_pack.md) or `notes`.", True
    try:
        steps = Steps(client, model)
    except Exception as e:  # noqa: BLE001
        return f"dcf_build needs a configured model and none is available ({type(e).__name__}). Use excel_build with an inputs JSON.", True
    work = Path(tempfile.mkdtemp(prefix="dcfbuild."))
    t0 = time.time()
    try:
        example = (KT.EXCEL / "examples" / "dcf_inputs.json").read_text()
        built = {"ok": False, "msg": ""}

        def check(obj):
            if not isinstance(obj, dict):
                return "the answer must be one JSON object"
            if obj.get("missing"):
                return ""                                       # the honest answer: the facts are not enough
            err = _dcf_sanity(obj)
            if not err:
                ug = _ungrounded(obj, src)
                if ug:
                    err = (f"{ug} are not numbers in the FACTS. Use the figures that are there (check the unit), or reply "
                           '{"missing": [...]} if the FACTS do not contain them. Do not estimate them.')
            if err:
                return err
            p = work / "in.json"
            p.write_text(json.dumps(obj), encoding="utf8")
            text, rc = KT._run(KT.MODELKIT, ["dcf", str(p), "-o", str(work / "probe.xlsx")])
            if rc != 0:
                return f"the workbook builder rejected the inputs: {text[-300:]}"
            built["ok"] = True
            return ""

        ans, err = steps.ask(DCF_SYSTEM, f"COMPANY: {company}\n\nEXAMPLE INPUT FILE (shape only; replace every value):\n{example}\n\n"
                             f"FACTS:\n{src}", check, "dcf-inputs", tries=4, max_tokens=5000)
        if isinstance(ans, dict) and ans.get("missing"):
            return ("A DCF cannot be built yet: the facts do not contain " + ", ".join(map(str, ans["missing"]))
                    + ". Find them first (filings, the exchange page, company results; research_pack and web_research), "
                    "add them to `notes` with their source and date, and call dcf_build again. No workbook was made."), True
        if err or not built["ok"]:
            return f"The input step did not produce valid inputs after {steps.calls} attempts: {err}", True
        inputs = work / "inputs.json"
        inputs.write_text(json.dumps(ans, indent=1), encoding="utf8")
        text, failed = KT.excel_build("dcf", str(inputs), output)
        lines = [f"DCF workbook written to {output} ({steps.calls} model call(s), {steps.retries} retried, {time.time() - t0:.0f} s).", text[-1500:]]
        vtext, vfailed = KT.excel_verify("dcf", str(inputs), output)
        lines.append("Independent verification: " + vtext[-500:])
        atext, afailed = KT.excel_audit(output, strict=False)
        lines.append("Audit: " + atext[-700:])
        return "\n".join(lines), bool(failed or vfailed or ("FORMULA ERRORS" in atext))
    finally:
        shutil.rmtree(work, ignore_errors=True)
