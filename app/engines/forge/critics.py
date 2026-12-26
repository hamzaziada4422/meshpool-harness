"""The two reviewers inside the deck build: a senior partner and a bank MD (engines/review/personas.py).

build.py runs them twice:

1. On the STORYBOARD, before any slide is written: storyboard_material() -> run_panel(target="storyboard"). Their
   research requests go to engines/forge/research.py, their storyline issues back to the storyline model, until both
   sign off or the round cap is reached.
2. On the rendered DECK, after the rule repairs: deck_panel() renders the pages (review.render_pngs), sends them in
   batches with each page's title and archetype, merges each persona's batches into one review, and route() sends
   every issue to the step that can fix it (content and data -> the slide writer, layout -> a deterministic re-layout
   or an archetype instruction, storyline -> a re-plan of the affected slides, research -> a research step).

Models (core/models.py; never a built-in name, so only models this endpoint serves are called): the deck review
needs vision (rules deck_models, MH_REVIEW_MODEL, then the configured model); the storyboard review a text model
(MH_STORY_REVIEW_MODEL, rules text_models, then the configured model). A model the endpoint does not deploy is skipped
without counting as a failed try, and with no model left the reviewer is "not run" ("skipped: ..."). A
reviewer whose model fails tries the next model; a refused key stops the chain (every model would be refused). A
reviewer that never ran is reported as not run, never scored.
"""
from __future__ import annotations

from meshpool_harness.core.swallowed import swallowed
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engines.review import personas as P

NAMES = {"partner": "Senior partner", "md": "MD"}
DEFAULTS = {"enabled": True, "bar": None, "max_storyboard_rounds": 3, "max_review_rounds": 10, "max_stall": 3, "batch": 6,
            "image_width": 1100, "timeout_s": 300, "deck_models": [], "text_models": [],
            "who": ["partner", "md"]}


REFERENCE_CALIBRATION = {"partner": 3.2, "md": 2.3}   # measured, docs/stack/reviewer-calibration.md


def settings(rules: dict | None) -> dict:
    cfg = dict(DEFAULTS, **((rules or {}).get("review") or {}).get("personas") or {})
    cfg["bar"] = dict(P.BAR, **(cfg.get("bar") or {}))
    flag = os.environ.get("MH_REVIEW_CALIBRATION", "")
    if flag == "0":                                   # grade raw, without the published-work calibration
        cfg["bar"]["calibration"] = {}
    elif flag == "1" and not cfg["bar"].get("calibration"):   # opt in: shift each reviewer so the published
        cfg["bar"]["calibration"] = dict(REFERENCE_CALIBRATION)  # Goldman Sachs board book scores 8
    return cfg


def personas_on(client, rules: dict | None) -> bool:
    """The reviewers run on live builds: off with MH_REVIEW=0 or MH_PERSONAS=0, rules review.enabled or
    review.personas.enabled false, and for stub clients (tests turn them on explicitly)."""
    if os.environ.get("MH_PERSONAS", "1") == "0" or not settings(rules).get("enabled", True):
        return False
    from engines.forge.build import _review_on
    return _review_on(client, rules)


def text_models(cfg: dict) -> list[str]:
    from meshpool_harness.core.models import reviewer_models
    return reviewer_models(os.environ.get("MH_STORY_REVIEW_MODEL"), *cfg.get("text_models") or [])


def deck_models(cfg: dict) -> list[str]:
    from meshpool_harness.core.models import vision_reviewer_models
    return vision_reviewer_models(*cfg.get("deck_models") or [], os.environ.get("MH_REVIEW_MODEL"))


# ------------------------------------------------------------------ calling the reviewers
def _slots_n() -> int:
    try:
        return max(1, int(os.environ.get("MH_REVIEW_CONCURRENCY") or 4))
    except ValueError:
        return 4


# deck_panel runs up to 4 page batches at once and each batch runs both reviewers at once: 8 model calls with page
# images in flight from one build (more with several chats). One shared bound for every reviewer call in the process.
_SLOTS = threading.BoundedSemaphore(_slots_n())


def _bounded(fn):
    """fn() once a reviewer slot is free; the slot is given back when fn really ends (also after a timeout gave up
    on it), so calls left running still count."""
    _SLOTS.acquire()

    def run():
        try:
            return fn()
        finally:
            _SLOTS.release()
    return run


def _is_auth(err: str) -> bool:
    return bool(re.search(r"HTTP 40[13]\b|invalid or missing api key|unauthori[sz]ed", err or "", re.I))


def review_one(client, persona: str, target: str, material, models: list[str], *, bar: dict | None = None,
               timeout: float = 300.0, task_id: str = "forge-panel") -> dict:
    """One reviewer, trying each model in turn until one gives a parseable review. Never raises."""
    from engines.forge.review import _with_timeout
    from meshpool_harness.core import modelcaps as MC
    from meshpool_harness.core.client import classify_error
    from meshpool_harness.providers import key_base
    errors, last, skipped = [], None, 0
    for m in models:
        if MC.is_missing(key_base(), m):        # learned from an earlier 404: not deployed here, nothing to try
            skipped += 1
            continue
        try:
            r = _with_timeout(_bounded(lambda: P.review(client, persona, target, material, m, task_id=task_id,
                                                        bar=bar)), timeout)
        except Exception as e:  # noqa: BLE001 - a timeout
            r = {"persona": persona, "target": target, "status": "not_run", "verdict": None, "overall": None,
                 "scores": {}, "issues": [], "research_requests": [], "headline": "", "error": str(e)[:300]}
        r["model"] = m
        if r.get("status") == "ok":
            if errors:
                r["fallbacks"] = errors
            return r
        err = r.get("error") or ("unparseable reply: " + str(r.get("raw") or "")[:120])
        if classify_error(err) == "model_missing":      # not deployed: skipped, not a failed try
            skipped += 1
            continue
        errors.append(f"{m}: {err}")
        last = r
        if _is_auth(err):                       # the gateway refuses the key: every model would be refused
            break
        if re.search(r"timed? ?out|no answer in", err, re.I):
            break                               # the wait is spent: another model would add the full timeout again
            #                                     (a deck build sat through reviewer timeouts model after model, 0.0.36)
    out = dict(last or {"persona": persona, "target": target, "issues": [], "research_requests": [], "scores": {}},
               status="not_run", verdict=None, overall=None, errors=errors)
    out["error"] = errors[-1] if errors else "skipped: no reviewer model on this endpoint"
    return out


def _assemble(target: str, reviews: list[dict]) -> dict:
    ran = [r for r in reviews if r.get("status") == "ok"]
    return {"target": target, "reviews": reviews,
            "signed_off": bool(ran) and all(r["verdict"] == "sign_off" for r in ran),
            "issues": P.merge_issues(ran), "research_requests": [q for r in ran for q in r.get("research_requests") or []],
            "scores": {r["persona"]: r.get("overall") for r in reviews},
            "not_run": [r["persona"] for r in reviews if r.get("status") != "ok"]}


def run_panel(client, target: str, material, models: list[str], *, bar: dict | None = None, timeout: float = 300.0,
              task_id: str = "forge-panel", who: tuple | list | None = None) -> dict:
    """Both reviewers on the same material, in parallel. Same shape as personas.panel()."""
    who = tuple(who or P.WHO_REVIEWS[target])
    with ThreadPoolExecutor(len(who)) as ex:
        res = list(ex.map(lambda p: review_one(client, p, target, material, models, bar=bar, timeout=timeout,
                                               task_id=task_id), who))
    return _assemble(target, res)


def score(panel: dict | None) -> float | None:
    """The panel's score: the mean of the overall scores of the reviewers that ran (None when none ran)."""
    got = [r["overall"] for r in (panel or {}).get("reviews") or [] if r.get("status") == "ok"
           and isinstance(r.get("overall"), (int, float))]
    return round(sum(got) / len(got), 2) if got else None


def why_not_run(panel: dict) -> str:
    errs = " ".join(str(r.get("error") or "") + " " + " ".join(r.get("errors") or [])
                    for r in panel.get("reviews") or [] if r.get("status") != "ok")
    if _is_auth(errs):
        return "the model gateway refused the key"
    if re.search(r"\b429\b|rate limit", errs, re.I):
        return "the model gateway rate-limited the reviewers"
    if re.search(r"image|vision|multi-?modal|content part", errs, re.I):
        return "no vision model accepted the page images"
    if re.search(r"render", errs, re.I):
        return "the deck could not be rendered for review"
    if re.search(r"timed? ?out|no answer in", errs, re.I):
        return "the reviewers timed out"
    return (errs.strip()[:160] or "no reviewer response")


# ------------------------------------------------------------------ storyboard
def storyboard_material(story: dict, facts: list[dict], brief: str, n_slides: int, plan: list | None = None,
                        agenda: bool = False) -> str:
    """The ghost deck for the reviewers: the brief's question, the governing thought, each planned slide (node,
    title, archetype and visual, what it must show, its evidence ids with the facts' text), and the facts in hand."""
    by_id = {f["id"]: f for f in facts}
    slides = plan if plan is not None else [x for x in story.get("slides") or [] if isinstance(x, dict)]
    lines = []
    for i, x in enumerate(slides, 1):
        ev = [e for e in x.get("evidence") or [] if isinstance(e, str)]
        lines.append(f"{i}. [node {x.get('node')}] {x.get('archetype') or '?'}"
                     + (f" | visual: {x['visual']}" if x.get("visual") else "") + f" | \"{x.get('title') or ''}\"")
        if x.get("needs"):
            lines.append(f"   must show: {x['needs']}")
        lines += [f"   - {d}" for d in x.get("dashes") or [] if str(d).strip()]    # the dot-dash: dashes under each title
        if ev:
            lines += [f"   {e}: {by_id[e]['text'][:220]}" if e in by_id else f"   {e}: (not in the facts)" for e in ev]
        elif x.get("archetype") not in ("cover", "agenda", "section_divider"):
            lines.append("   evidence: none cited")
    used = {e for x in slides for e in x.get("evidence") or []}
    spare = [f for f in facts if f["id"] not in used]
    spare_txt = "\n".join(f"{f['id']}: {f['text'][:200]}" for f in spare)
    if len(spare_txt) > 6000:
        spare_txt = spare_txt[:6000] + "\n... (more)"
    return (f"The brief (the question the deck must answer):\n{(brief or '').strip()[:1500]}\n\n"
            f"The storyboard must have exactly {n_slides} slides, cover and closing included"
            + (" (the engine adds an agenda slide after the executive summary, built from the sections)" if agenda else "")
            + ". A slide you add must replace one you cut or merge.\n\n"
            f"Governing thought: {story.get('governing_thought') or '(none stated)'}\n\n"
            f"Storyboard ({len(slides)} slides; a dot-dash: each title is a dot, the '-' lines under it are its dashes):\n" + "\n".join(lines)
            + (f"\n\nFacts in hand that no slide uses yet:\n{spare_txt}" if spare_txt else ""))


# ------------------------------------------------------------------ deck
def deck_pngs(pptx: str, out_dir: str, width: int) -> list[tuple[int, Path]]:
    from engines.forge.review import render_pngs
    return render_pngs(pptx, out_dir, width_px=width)


def deck_material(pngs: list[tuple[int, Path]], slides: list[dict], batch: int, analysis: str = "") -> list[list[dict]]:
    """One user message (content parts) per batch of pages: the outline of the whole deck, then each page's number,
    archetype and title followed by its image."""
    from engines.forge.review import image_part
    n = max([k for k, _ in pngs] + [len(slides)])
    outline = "\n".join(f"{i}. [{s.get('archetype', '?')}] {s.get('title', '')}" for i, s in enumerate(slides, 1))
    try:                                                  # every page's words and figures, so a contradiction between
        from engines.forge import consistency as K        # pages in different batches is still in view
        sheet, found = K.fact_sheet(slides), K.check(slides)
    except Exception:  # noqa: BLE001 - the review runs without it
        sheet, found = "", {}
    cross = ("\n\nDECK FACT SHEET (every page's words and figures; check headline against headline and claim against "
             "number ACROSS pages, not only on the pages you see):\n" + sheet) if sheet else ""
    try:                                                  # what earlier reviews and the user's comments taught
        from engines.review import memory as _MEM
        lessons = _MEM.lessons_block("slides")
    except Exception:  # noqa: BLE001
        lessons = ""
    if lessons:
        cross += ("\n\nHOUSE LESSONS (learned from earlier MD reviews and the user's own comments; a page that breaks "
                  "one is an issue, at least major):\n" + lessons)
    if analysis:                                          # the synthesis the deck was planned from (synthesis.py)
        from engines.forge.synthesis import fail_without as _without
        cross += ("\n\nTHE ANALYSIS this deck was built to argue. Fail the deck (blocking) when it has " + _without() +
                  ", and fail any page that only restates data instead of proving an insight:\n" + analysis)
        try:
            from engines.forge import synthesis as _SY
            for n_, ms in _SY.deck_checks(slides).items():
                found.setdefault(n_, []).extend(ms)
        except Exception as _swx:  # noqa: BLE001 - the reviewers still read the pages
            swallowed(_swx, "forge.critics.deck_material")
    if found:
        cross += ("\n\nMACHINE CHECKS flagged these possible contradictions and pages that restate data. Confirm each one you agree with as a "
                  "BLOCKING data issue on its slide; ignore any that is wrong:\n"
                  + "\n".join(f"slide {n_}: {m}" for n_, ms in sorted(found.items()) for m in ms))
    out = []
    for k in range(0, len(pngs), max(1, batch)):
        b = pngs[k:k + max(1, batch)]
        parts: list[dict] = [{"type": "text", "text": (
            f"Deck outline ({n} pages, title and archetype of each):\n{outline}{cross}\n\nYou now see pages "
            f"{b[0][0]}-{b[-1][0]} of {n}" + (" (the other pages are shown in separate messages: judge the storyline "
                                              "on the outline, the pages on what you see)" if len(b) < n else "")
            + ". Name every issue by its slide number (\"slide 4\").")}]
        for i, png in b:
            s = slides[i - 1] if i - 1 < len(slides) else {}
            parts.append({"type": "text", "text": f"\nSlide {i} [{s.get('archetype', '?')}]: {s.get('title', '')}"})
            parts.append(image_part(png))
        refs = standard_pages([png for _, png in b])
        if refs:
            parts.append({"type": "text", "text": "\n" + STANDARD_ASK})
            parts += [image_part(r) for r in refs]
        out.append(parts)
    return out


def deck_text(slides: list[dict], analysis: str = "") -> str:
    """The finished deck as text for a reviewer with no vision: each page's number, archetype, title and every line of
    text and figure it carries, then the deck's fact sheet and the analysis it argues."""
    lines = []
    for i, s in enumerate(slides, 1):
        body = []
        for k, v in (s or {}).items():
            if k in ("title", "archetype", "node", "section_icon", "visual", "prov", "evidence", "notes", "speaker_notes"):
                continue
            for t in _strs(v):
                if t.strip() and t.strip() not in body:
                    body.append(t.strip())
        lines.append(f"Slide {i} [{s.get('archetype', '?')}]: {s.get('title', '')}\n" + "\n".join(f"  - {b[:300]}" for b in body[:30]))
    try:
        from engines.forge import consistency as K
        sheet = K.fact_sheet(slides)
    except Exception:  # noqa: BLE001
        sheet = ""
    return ("You read this deck as text (the pages could not be shown as images): judge the storyline, the argument on "
            "each page, the evidence and the figures; say nothing about the look.\n\n" + "\n\n".join(lines)
            + (f"\n\nDECK FACT SHEET:\n{sheet}" if sheet else "") + (f"\n\nTHE ANALYSIS this deck argues:\n{analysis}" if analysis else ""))


def _strs(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [t for x in v.values() for t in _strs(x)]
    if isinstance(v, (list, tuple)):
        return [t for x in v for t in _strs(x)]
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return [str(v)]
    return []


STANDARD_ASK = ("THE STANDARD: the pages below are from the user's own reference decks, the quality every slide must "
                "reach (study material: never copy their words or numbers). Hold each slide above to them, the way the "
                "user would: where a slide is visibly weaker (an exhibit with no argument beside it, a thin or empty "
                "body, a figure said three times, loose text where they use framed panels, a chart that adds nothing), "
                "raise it as an issue on that slide with the concrete fix.")


def standard_pages(pngs: list, per_batch: int = 3) -> list:
    """The user's reference pages nearest to these slides (one per slide, at most per_batch), when the user has added
    reference decks (engines/forge/refbar.py); [] otherwise or with MH_REVIEW_STANDARD=0."""
    if os.environ.get("MH_REVIEW_STANDARD", "1") == "0":
        return []
    try:
        from engines.forge import refbar as RB
        if not RB.references():
            return []
        bar = RB.active_bar()
        if bar.get("source") != "user" or not bar.get("pages"):
            return []
        out: list = []
        for png in pngs:
            for r in RB.nearest(RB.profile_page(png), bar["pages"], 2):
                if r.get("png") and r["png"] not in out:
                    out.append(r["png"])
                    break
            if len(out) >= per_batch:
                break
        return [Path(x) for x in out]
    except Exception:  # noqa: BLE001 - no standard pages: the review runs as before
        return []


def merge_batches(target: str, per_batch: list[dict], bar: dict | None = None) -> dict:
    """Each persona's reviews of the page batches -> one review per persona: dimension scores averaged over the
    batches that ran, issues and research requests pooled, the verdict recomputed from the bar."""
    b = dict(P.BAR, **(bar or {}))
    by_p: dict[str, list[dict]] = {}
    for pn in per_batch:
        for r in pn.get("reviews") or []:
            by_p.setdefault(r["persona"], []).append(r)
    reviews = []
    for who, rs in by_p.items():
        ok = [r for r in rs if r.get("status") == "ok"]
        if not ok:
            errs = [e for r in rs for e in (r.get("errors") or [r.get("error") or ""]) if e]
            reviews.append({"persona": who, "target": target, "status": "not_run", "verdict": None, "overall": None,
                            "scores": {}, "issues": [], "research_requests": [], "headline": "",
                            "error": errs[-1] if errs else "no reply", "errors": errs})
            continue
        dims = [k for k, _, _ in P.dimensions(who, target)]
        scores = {}
        for k in dims:
            vals = [float(r["scores"][k]) for r in ok if isinstance((r.get("scores") or {}).get(k), (int, float))]
            if vals:
                scores[k] = round(sum(vals) / len(vals), 2)
        issues = [i for r in ok for i in r.get("issues") or []]
        ov = P.overall(who, target, scores)
        passed, cal = P.passes(who, target, scores, ov, issues, b)
        worst = min(ok, key=lambda r: r.get("overall") if isinstance(r.get("overall"), (int, float)) else 99)
        reviews.append({"persona": who, "target": target, "status": "ok", "scores": scores, "overall": ov,
                        "calibrated": cal,
                        "verdict": "sign_off" if passed else "revise", "headline": worst.get("headline", ""),
                        "issues": issues, "research_requests": [q for r in ok for q in r.get("research_requests") or []],
                        "model": worst.get("model"), "batches": len(rs),
                        "batches_not_run": len(rs) - len(ok)})
    return _assemble(target, reviews)


def deck_panel(client, pptx: str, slides: list[dict], out_dir: str, cfg: dict, task_id: str = "forge-panel",
               pngs: list[tuple[int, Path]] | None = None) -> dict:
    """Render the deck and run both reviewers on it in batches of pages. Never raises."""
    try:
        if pngs is None:
            pngs = deck_pngs(pptx, out_dir, int(cfg.get("image_width") or 1100))
        if not pngs:
            raise RuntimeError("no pages rendered")
    except Exception as e:  # noqa: BLE001
        who = cfg.get("who") or ["partner", "md"]
        return _assemble("deck", [{"persona": p, "target": "deck", "status": "not_run", "verdict": None,
                                   "overall": None, "scores": {}, "issues": [], "research_requests": [],
                                   "headline": "", "error": f"render: {str(e)[:200]}"} for p in who])
    models = deck_models(cfg)
    if not models:                                # no model here reads images (a text-only model): the reviewers read
        tm = text_models(cfg)                     # every page's words and figures instead, so the review still runs
        if tm:
            out = merge_batches("deck", [run_panel(client, "deck", deck_text(slides, str(cfg.get("analysis") or "")), tm,
                                                   bar=cfg["bar"], timeout=float(cfg.get("timeout_s") or 300),
                                                   task_id=task_id, who=cfg.get("who"))], cfg["bar"])
            out.update(pages=len(pngs), batches=1, read_as="text")
            return out
    mats = deck_material(pngs, slides, int(cfg.get("batch") or 6), analysis=str(cfg.get("analysis") or ""))
    with ThreadPoolExecutor(max(1, min(4, len(mats)))) as ex:
        per = list(ex.map(lambda m: run_panel(client, "deck", m, models, bar=cfg["bar"],
                                              timeout=float(cfg.get("timeout_s") or 300), task_id=task_id,
                                              who=cfg.get("who")), mats))
    out = merge_batches("deck", per, cfg["bar"])
    out["pages"] = len(pngs)
    out["batches"] = len(mats)
    return out


# ------------------------------------------------------------------ routing
def route(panel: dict, slides: list[dict], locked=lambda i: False) -> dict:
    """Every blocking and major issue (and minor ones on content and layout) to the step that fixes it:
    {"content": {slide: [msg]}, "layout": {slide: [issue]}, "storyline": [issue], "research": [issue],
     "unplaced": [issue]}. Issues on locked pages (computed model pages, the agenda) are not sent to the writer."""
    out: dict = {"content": {}, "layout": {}, "storyline": [], "research": [], "unplaced": []}
    for it in panel.get("issues") or []:
        n = P.slide_of(it.get("where", ""))
        scope = it.get("scope")
        if scope == "storyline":
            out["storyline"].append(it)
            continue
        if scope == "research":
            out["research"].append(it)
            continue
        if not n or n > len(slides) or locked(n - 1):
            out["unplaced"].append(it)
            continue
        if scope == "layout":
            out["layout"].setdefault(n, []).append(it)
        else:                                       # content and data
            out["content"].setdefault(n, []).append(
                f"[review] ({it.get('persona')}, {it.get('severity')}, {scope}) {it['issue']} -> {it.get('fix') or ''}")
    return out


def relayout(slide: dict, issues: list[dict]) -> str | None:
    """A deterministic layout fix when the complaint names one the renderer can make on its own; returns what was
    done, or None (the issue then goes to the writer as an archetype or layout instruction)."""
    from engines.forge.parts import BY_COUNT, LAYOUTS
    text = " ".join(f"{i.get('issue', '')} {i.get('fix', '')}" for i in issues).lower()
    done = []
    parts = [p for p in slide.get("parts") or [] if isinstance(p, dict)]
    if slide.get("archetype") == "grid" and parts:
        lay = slide.get("layout") or "full"
        if LAYOUTS.get(lay, len(parts)) != len(parts) and len(parts) in BY_COUNT:
            slide["layout"] = BY_COUNT[len(parts)]
            done.append(f"grid layout {lay} -> {slide['layout']} to match its {len(parts)} parts")
    charts = [c for c in [slide.get("chart")] + [p.get("chart") for p in parts] if isinstance(c, dict)]
    if re.search(r"\bsort|order(?:ed)? (?:the )?bars|largest first|descending", text):
        for c in charts:
            series = [s for s in c.get("series") or [] if isinstance(s, dict)]
            cats = list(c.get("categories") or [])
            if c.get("kind") in ("bar", "column") and len(series) == 1 and len(cats) == len(series[0].get("values") or []):
                vals = series[0]["values"]
                if all(isinstance(v, (int, float)) for v in vals):
                    order = sorted(range(len(vals)), key=lambda i: -vals[i])
                    if order != list(range(len(vals))):
                        c["categories"] = [cats[i] for i in order]
                        series[0]["values"] = [vals[i] for i in order]
                        done.append("bars sorted largest first")
    return "; ".join(done) or None


def layout_instruction(issues: list[dict]) -> list[str]:
    return [f"[review] ({i.get('persona')}, {i.get('severity')}, layout) {i['issue']} -> {i.get('fix') or ''}. "
            "Fix it in the content: shorten or cut text that crowds or overflows, add a real part or pick an archetype "
            "or grid layout that fills the page when it is half empty, split a crowded exhibit; never change a number."
            for i in issues]


# ------------------------------------------------------------------ reporting
def who(persona: str | None) -> str:
    """'partner' -> 'Senior partner'; a merged issue's 'md, partner' -> 'Senior partner and MD'."""
    ps = sorted((persona or "").split(", "), key=lambda p: list(NAMES).index(p) if p in NAMES else 9)
    return " and ".join(NAMES.get(p, p) for p in ps if p) or "Reviewer"


def _ten(v) -> str:
    return f"{round(float(v) + 1e-9, 1):.1f}" if isinstance(v, (int, float)) else "unscored"


def verdict_line(panel: dict | None, what: str = "deck") -> str:
    """"Senior partner 8.4/10 signs off; MD 7.6/10: revise, top issue: ..." (or why the reviewers did not run)."""
    if not panel:
        return ""
    bits = []
    for r in panel.get("reviews") or []:
        name = NAMES.get(r["persona"], r["persona"])
        if r.get("status") != "ok":
            continue
        if r.get("verdict") == "sign_off":
            bits.append(f"{name} {_ten(r['overall'])}/10 signs off")
        else:
            top = next((i for i in P.merge_issues([r]) if i["severity"] in ("blocking", "major")), None) or \
                next(iter(P.merge_issues([r])), None)
            bits.append(f"{name} {_ten(r.get('overall'))}/10: revise"
                        + (f", top issue: {top['issue'][:160].rstrip('.')}" + (f" ({top['where']})" if top.get("where") else "")
                           if top else ""))
    nr = [NAMES.get(p, p) for p in panel.get("not_run") or []]
    if nr:
        bits.append(f"{' and '.join(nr)} could not review the {what} ({why_not_run(panel)}), so there is no score "
                    f"from {'them' if len(nr) > 1 else 'that reviewer'}")
    return "; ".join(bits)


def review_notes(panel: dict | None, n_slides: int) -> dict[int, list[str]]:
    """The blocking and major issues still open, as [REVIEW] lines for qa.json, never the speaker notes (deck-wide on slide
    1)."""
    out: dict[int, list[str]] = {}
    for it in (panel or {}).get("issues") or []:
        if it.get("severity") not in ("blocking", "major"):
            continue
        n = P.slide_of(it.get("where", ""))
        n = n if n and n <= n_slides else 1
        out.setdefault(n, []).append(f"[REVIEW] {who(it.get('persona'))} ({it['severity']}, "
                                     f"{it.get('scope')}): {it['issue']}" + (f" Fix: {it['fix']}" if it.get("fix") else ""))
    return out


def compact(panel: dict | None) -> dict | None:
    """A panel result without the raw replies, for qa.json and the answer."""
    if not panel:
        return None
    return {"target": panel.get("target"), "signed_off": panel.get("signed_off"), "scores": panel.get("scores"),
            "verdicts": {r["persona"]: r.get("verdict") for r in panel.get("reviews") or []},
            "headlines": {r["persona"]: r.get("headline") for r in panel.get("reviews") or [] if r.get("headline")},
            "not_run": panel.get("not_run"), "why_not_run": why_not_run(panel) if panel.get("not_run") else None,
            "open_issues": [{k: i.get(k) for k in ("severity", "scope", "where", "issue", "fix", "persona")}
                            for i in panel.get("issues") or [] if i.get("severity") in ("blocking", "major")][:20]}


def dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=1, default=str))


# ------------------------------------------------------------------ the quality gate (whitespace.quality)
# result["quality"] = {"ready": bool, "slides": [{"n", "ok", "title", "problems": [plain-English strings], "codes"}],
# "summary": str}. One record per slide of the final deck (cover, agenda and divider pages are ok by construction);
# "ready" is False while any slide is not ok. The desktop app shows `summary` and the failing slides' `problems`.
GATE_WORDS = {
    "dead_space": "large parts of the page are blank",
    "thin_evidence": "the page shows only a couple of figures, which is too little evidence to stand on its own",
    "words_only": "the page is only text: no chart, table, figures in boxes or diagram",
    "unframed": "the text sits loose on the page, with no boxes or header bands to give it structure",
    "placeholder": "a figure on the page was never filled in (it reads like $X or TBD)",
}


def gate_plain(problem: dict) -> str:
    return GATE_WORDS.get(problem.get("code"), problem.get("message") or "the page is below the quality bar")


def gate_instruction(slide: dict, problems: list[dict], prev_title: str | None = None, next_title: str | None = None,
                     attempt: int = 1) -> str:
    """The specific rework instruction for a slide the gate failed: what is wrong in plain words, then the ways out.
    Attempt 2 and later say the last rebuild did not clear the bar and push toward a different exhibit."""
    codes = {p.get("code") for p in problems}
    why = "; ".join(gate_plain(p) for p in problems)
    ways = []
    if codes & {"thin_evidence", "dead_space"}:
        ways.append("rebuild it as a richer exhibit: a chart over several periods or peers (a trend line or columns, "
                    "each point labelled) plus a stats row or takeaway with the drivers, built from facts the deck has "
                    "not used yet; a pair of values (e.g. 2021 against 2025) is never the whole slide, it is the end "
                    "points of a trend with the related series beside it (for a fee rate: the rate trend with AUM and "
                    "revenue)")
        nb = [t for t in (prev_title, next_title) if t]
        ways.append("or fold its figures into the neighbouring slide" + (f" ({' / '.join(repr(t) for t in nb)})" if nb
                    else "") + " and make this slide a different exhibit that adds new evidence")
    if "placeholder" in codes:
        ways.append("replace every unfilled figure ($X, X%, TBD) with the real figure from the facts, or remove the line")
    if codes & {"words_only", "unframed"}:
        ways.append("move the content into framed panels: use a grid archetype whose parts are panels with a header "
                    "band (a short bold label each) or tiles with one figure and a label, a table or matrix for "
                    "points that compare the same things, or a process or chevron band for steps; keep at most two "
                    "short lines of text per panel")
    msg = (f"[quality] The quality gate failed this slide: {why}. Rework it, do not just reword it: "
           + "; ".join(ways) + ". Keep the title's point and every sourced number; never invent figures.")
    if attempt > 1:
        msg += (f" This is rework attempt {attempt}: the last version still failed the gate, so change the archetype "
                "(a chart, table, grid of panels or diagram archetype) instead of editing the same layout.")
    return msg


# layout and density findings: shown as suggestions, they never mark a slide not ready (restrictions audit, 9 Dec 2026).
# Only an unfilled placeholder (and the content blockers below) still does.
STYLE_CODES = ("dead_space", "thin_evidence", "words_only", "unframed")


def gate_report(records: list[dict], slides: list[dict] | None = None) -> dict:
    """The build's quality field, from whitespace.quality() records."""
    out = []
    for r in records:
        s = slides[r["n"] - 1] if slides and r["n"] - 1 < len(slides) else {}
        probs = r.get("problems") or []
        hard = [p for p in probs if p.get("code") not in STYLE_CODES]
        out.append({"n": r["n"], "ok": bool(r.get("ok")) or not hard, "title": str(s.get("title") or "")[:120],
                    "problems": [gate_plain(p) for p in hard],
                    "suggestions": [gate_plain(p) for p in probs if p.get("code") in STYLE_CODES],
                    "codes": [p.get("code") for p in hard]})
    bad = [o for o in out if not o["ok"]]
    summary = ("Every slide meets the quality bar." if not bad else
               f"{len(bad)} slide{'s' if len(bad) != 1 else ''} below the quality bar: " + "; ".join(
                   f"slide {o['n']} ({o['problems'][0]})" for o in bad[:6]) + (" ..." if len(bad) > 6 else "") + ".")
    return {"ready": not bad, "slides": out, "summary": summary}


# open content failures that keep a deck from being ready: a number with no source, text that disagrees with its chart,
# the same figure given differently on two slides, a calculation that does not hold, a target nobody set, and a figure
# said three or more times on one slide (the reader is told it once in the exhibit and once in the commentary)
CONTENT_BLOCKERS = {"[P13]": "a figure on the page has no source", "[P14]": "the text and the chart give different figures",
                    "[truth]": "a statement the file and the request do not bear out",
                    "[tie]": "a figure is given differently on another slide", "[calc]": "a calculation on the page does not hold",
                    "[P29]": "the page states a target the sources do not set",
                    "[P38]": "a table total does not add up to its rows",
                    "[restated]": "a figure is stated more than twice on the slide",
                    "[read]": "a client reading it cold would not follow the slide",
                    "[consistency]": "a claim contradicts the figures or another page",
                    "[layout]": "text sits on text, a body is half empty or a point is said twice on the drawn page",
                    "[synthesis]": "the page restates data instead of arguing, or the deck has no thesis or recommendation"}


_BLANK = re.compile(r"\[schema\] (?:'(?:parts|items|rows|bullets|chart)' is missing or empty|a table needs at least \d+ rows)"
                    r"|\[P20\] Slide \d+: (?:[6-9]\d|100)% of the body is one empty block")


def is_blank(msg) -> bool:
    """A failure that means the slide has no real body: a title over an empty page is never handed over as done."""
    return bool(_BLANK.match(str(msg)))


# judgement checks: said in the slide's notes and sent back to the writer, but they never mark a deck not ready
SOFT_CONTENT = ("[restated]", "[read]", "[synthesis]")


def gate_add_content(quality: dict, left: dict) -> dict:
    """quality (gate_report) with the slides that still carry a content blocker marked not ok and the summary redone."""
    from .findings import for_reader
    q = {**quality, "slides": [dict(x) for x in quality.get("slides") or []]}
    by_n = {x["n"]: x for x in q["slides"]}
    for n, msgs in (left or {}).items():
        why = ["the slide is empty under its title"] if any(is_blank(m) for m in msgs) else []
        for m in msgs:
            for tag, words in CONTENT_BLOCKERS.items():
                if tag in SOFT_CONTENT:
                    continue
                if str(m).startswith(tag):
                    seen = str(m).partition(" (")[2].rpartition("). Check it by eye")[0] if tag == "[layout]" else ""
                    words = for_reader(seen) or words                 # what was seen on the page, not the three things it may be
                    why += [words] if words not in why else []
        if not why:
            continue
        rec = by_n.get(int(n))
        if rec is None:
            rec = {"n": int(n), "ok": True, "title": "", "problems": [], "codes": []}
            q["slides"].append(rec)
            by_n[int(n)] = rec
        rec["ok"] = False
        rec["problems"] = list(rec.get("problems") or []) + [w for w in why if w not in (rec.get("problems") or [])]
        rec["codes"] = list(rec.get("codes") or []) + ["content"]
    q["slides"].sort(key=lambda x: x["n"])
    bad = [o for o in q["slides"] if not o["ok"]]
    q["ready"] = not bad
    q["summary"] = ("Every slide meets the quality bar." if not bad else
                    f"{len(bad)} slide{'s' if len(bad) != 1 else ''} not ready: " + "; ".join(
                        f"slide {o['n']} ({o['problems'][0]})" for o in bad[:6]) + (" ..." if len(bad) > 6 else "") + ".")
    return q
