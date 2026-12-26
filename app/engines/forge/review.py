"""Partner review: a vision model reads the RENDERED slides the way a demanding engagement partner or client would,
against our written standard (polish_rubric.md), and returns concrete, fixable complaints the build loop can act on.

    review = review_deck("deck.pptx", slides=json.load(open("slides.json")))
    fails = as_failures(review)            # {slide_no: ["[review] <issue> -> <fix> (content)", ...]}
    deck_verdict(review)                   # overall score, slides to fix, the top recurring complaints

Rendering: LibreOffice -> PDF -> pypdfium2 -> one PNG per slide (as validate_pptx does for its render checks).
Model chain (first that answers wins, per batch): `model` argument, the writer's role, then the configured main model
(core/models.py vision_reviewer_models: never a built-in name; models the endpoint is remembered to lack or to be
text-only are left out; none left: the review is skipped with a note and nothing is called). Batches of `batch` slides run in parallel; each call has a wall-clock timeout. Any failure
gives {"status": "not_run"} for the slides it covered (or the deck) and never raises.

The reviewer never invents numbers: a complaint about a figure must quote what is on the slide, and complaints that
cite a figure appearing neither on the slide text (from the JSON) nor in the model's own quote are dropped.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import io
import json
import os
import re
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RUBRIC_PATH = Path(__file__).with_name("polish_rubric.md")
SEVERITIES = ("high", "medium", "low")
SCOPES = ("content", "layout")
CATEGORIES = ("story", "visual", "layout", "typography", "data", "finish")
DROP_KEYS = {"prov", "title_prov", "node", "id", "notes", "icon", "tags", "fixed"}
NON_CONTENT = {"cover", "section_divider", "appendix_divider", "end", "toc", "contents", "agenda"}

OUTPUT = """
---

## What to return

You get the deck outline (every slide title in order), then one or more slides: for each, the writer's JSON (what
was meant to appear) and the rendered image (what the reader actually sees). Judge the IMAGE against the standard
above. Use the JSON only to read small text exactly, to tell when rendered text was cut off or dropped, and for
the slide's role (archetype). Use the outline only for story complaints (S4-S7).

Precision matters more than coverage: every complaint costs a repair round. Rules:
- Raise only what you can see on this image. Quote the exact words or figures you see in "issue".
- Never invent or compute new numbers. A complaint about a figure quotes the figure as shown on the slide; a fix
  may say "use one format" or "correct to the sourced value" but must not supply a value that is not on the slide.
- Do not raise a complaint the rubric does not support, and do not restate one complaint in several ways.
- Dropped content: when a text, bullet, callout or chart in the JSON appears NOWHERE on the image, that is a real
  flaw (the renderer lost it): name what was dropped. Look over the whole image first; an element that is on the
  slide but in an odd place is a layout complaint, never "missing". Do not quote JSON-only text (ids, notes,
  [GAP] markers, provenance) as if the reader saw it.
- Covers, section dividers and end pages are judged only for typos, overlap, cut-off text and placeholders.
- Slide furniture (tracker, page number, source line, footer) is checked: a missing source line is D2 only when
  the slide shows figures and no line starting "Source" is visible.
- At most 5 complaints per slide, most severe first. A slide that meets the bar gets verdict "ship" and may have
  no complaints at all; most decent slides have 0-2.
- "fix" is one concrete instruction the slide writer (scope "content") or the renderer (scope "layout") can apply
  without asking a question: name the element and the change ("Cut the second bullet in the left panel to <= 12
  words", "Sort the bars from largest to smallest and highlight NVIDIA").

Return ONLY JSON, no prose, no code fence:
{"slides": [{"slide": <slide number>, "verdict": "ship"|"fix", "score": <1-10>,
  "complaints": [{"severity": "high"|"medium"|"low", "category": "story"|"visual"|"layout"|"typography"|"data"|"finish",
  "rule": "<rubric id, e.g. L1>", "issue": "<what is wrong, quoting the slide>", "fix": "<the concrete change>",
  "scope": "content"|"layout"}]}]}
One entry per slide you were shown, numbered as given.
"""


def rubric() -> str:
    return RUBRIC_PATH.read_text(encoding="utf-8")


def system_prompt() -> str:
    return rubric() + OUTPUT


# ------------------------------------------------------------------ rendering
def _page_list(pages, n: int) -> list[int]:
    """0-based page indexes from None (all), a "1-3,5" spec or an iterable of 1-based slide numbers."""
    if pages is None:
        return list(range(n))
    if isinstance(pages, str):
        from .measure_pdf import _pages
        return _pages(pages, n)
    return [int(p) - 1 for p in pages if 0 < int(p) <= n]


_PNG_KEEP = 48
_PNGS = collections.OrderedDict()
PNG_ENCODES = [0]                   # how many pictures were really encoded in this process (the tests count it)


def _png_bytes(img) -> bytes:
    """The optimized PNG of a picture. Encoding it is the slow part of drawing a slide (about 60 ms each), and in a
    repair round nine slides of ten look exactly as before, so a picture with the same pixels is not encoded again;
    the bytes are the same as a fresh encode."""
    key = hashlib.sha256(img.tobytes() + repr((img.size, img.mode)).encode()).hexdigest()
    hit = _PNGS.get(key)
    if hit is not None:
        _PNGS.move_to_end(key)
        return hit
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    PNG_ENCODES[0] += 1
    _PNGS[key] = data = buf.getvalue()
    while len(_PNGS) > _PNG_KEEP:
        _PNGS.popitem(last=False)
    return data


def render_pngs(pptx_path: str, out_dir: str | None = None, width_px: int = 1500, pages=None,
                pdf_path: str | None = None) -> list[tuple[int, Path]]:
    """[(slide number, png path)] for the chosen slides. Reuses an existing PDF when given."""
    from .common import soffice_convert
    from meshpool_harness import tempdirs                # the default folder is removed again (tempdirs.py)
    out = Path(out_dir or tempdirs.short_lived("review_"))
    out.mkdir(parents=True, exist_ok=True)
    pdf = Path(pdf_path) if pdf_path else soffice_convert(pptx_path, "pdf", str(out))
    from meshpool_harness import pdfium_lock as PL
    with PL.LOCK:                                   # PDFium is not thread-safe: the app-wide lock
        doc = PL.checkout(pdf)
        try:
            res = []
            for i in _page_list(pages, len(doc)):
                page = doc[i]
                try:
                    scale = width_px / page.get_width()
                    p = out / f"slide_{i + 1:02d}.png"
                    p.write_bytes(_png_bytes(PL.page_image(page, scale=scale)))
                finally:
                    page.close()
                res.append((i + 1, p))
            return res
        finally:
            PL.checkin(doc)


def image_part(png: Path | bytes) -> dict:
    data = png if isinstance(png, bytes) else Path(png).read_bytes()
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(data).decode()}}


# ------------------------------------------------------------------ JSON
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


def _balanced(txt: str, start: int) -> str | None:
    """The bracketed value starting at txt[start], respecting strings; None when it never closes."""
    depth, ins, esc = 0, False, False
    for k in range(start, len(txt)):
        c = txt[k]
        if ins:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                ins = False
            continue
        if c == '"':
            ins = True
        elif c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
            if depth == 0:
                return txt[start:k + 1]
    return None


def _loads(s: str):
    try:
        return json.loads(s)
    except ValueError:
        pass
    t = re.sub(r",\s*([}\]])", r"\1", s)                               # trailing commas
    t = t.replace("“", '"').replace("”", '"')                # smart quotes around keys
    try:
        return json.loads(t)
    except ValueError:
        return None


def _salvage_slides(txt: str) -> list[dict]:
    """Complete {"slide": ...} objects from a truncated or broken reply."""
    out = []
    for m in re.finditer(r'\{\s*"slide"\s*:', txt):
        blob = _balanced(txt, m.start())
        obj = _loads(blob) if blob else None
        if isinstance(obj, dict):
            out.append(obj)
    return out


def parse_reply(txt: str | None) -> list[dict] | None:
    """Per-slide dicts from a model reply: plain JSON, fenced JSON, prose around JSON, a bare list, one slide object,
    trailing commas, or a truncated reply (complete slide objects are kept). None when nothing usable is found."""
    if not txt or not txt.strip():
        return None
    cands = [m.group(1) for m in _FENCE.finditer(txt)] + [txt]
    for c in cands:
        c = c.strip()
        for k, ch in enumerate(c):
            if ch in "{[":
                blob = _balanced(c, k)
                obj = _loads(blob) if blob else None
                if obj is not None:
                    if isinstance(obj, dict) and isinstance(obj.get("slides"), list):
                        return [x for x in obj["slides"] if isinstance(x, dict)]
                    if isinstance(obj, list) and all(isinstance(x, dict) for x in obj):
                        return obj
                    if isinstance(obj, dict) and "slide" in obj:
                        return [obj]
                break                                   # first bracket did not give a usable value: try salvage
    got = _salvage_slides(txt)
    return got or None


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except (TypeError, ValueError):
        return default


_RULE_CAT = {"S": "story", "V": "visual", "L": "layout", "T": "typography", "D": "data", "F": "finish"}
_FIGURE = re.compile(r"(?<![A-Za-z\d.])\d[\d,]*(?:\.\d+)?")


def _figures(t: str) -> set[str]:
    return {f.replace(",", "").rstrip(".") for f in _FIGURE.findall(t or "")}


def _flatten(obj) -> str:
    if isinstance(obj, dict):
        return " ".join(_flatten(v) for k, v in obj.items() if k not in DROP_KEYS)
    if isinstance(obj, list):
        return " ".join(_flatten(v) for v in obj)
    return str(obj) if obj is not None else ""


def normalize(entry: dict, n: int, slide: dict | None = None, known: set[str] | None = None) -> dict:
    """Clamp one model entry to the contract. When the slide JSON is known, a complaint whose fix supplies a figure
    that is on neither the deck (`known`: every figure in the deck JSON) nor in the complaint's own quote is dropped:
    the reviewer must not invent numbers."""
    if slide is not None:
        known = (known or set()) | _figures(_flatten(slide))
    comps, dropped = [], []
    for c in entry.get("complaints") or []:
        if not isinstance(c, dict):
            continue
        issue = str(c.get("issue") or "").strip()
        fix = str(c.get("fix") or "").strip()
        if not issue or not fix:
            continue
        sev = str(c.get("severity") or "medium").lower()
        sev = sev if sev in SEVERITIES else "medium"
        rule = str(c.get("rule") or "").strip().upper()[:4]
        cat = str(c.get("category") or "").lower()
        cat = cat if cat in CATEGORIES else _RULE_CAT.get(rule[:1], "finish")
        scope = str(c.get("scope") or "").lower()
        scope = scope if scope in SCOPES else ("layout" if cat == "layout" else "content")
        if known is not None:
            new = _figures(fix) - _figures(issue) - known
            new = {f for f in new if not (f.isdigit() and int(f) <= 40)}   # word limits, pt sizes, counts
            if new:
                dropped.append({"issue": issue, "fix": fix, "why": f"fix supplies figures not on the slide: "
                                f"{', '.join(sorted(new))}"})
                continue
        comps.append({"severity": sev, "category": cat, "rule": rule, "issue": issue, "fix": fix, "scope": scope})
    comps.sort(key=lambda c: SEVERITIES.index(c["severity"]))
    verdict = "fix" if any(c["severity"] in ("high", "medium") for c in comps) else "ship"
    score = _num(entry.get("score"), 1, 10, 6 if verdict == "fix" else 8)
    out = {"slide": n, "verdict": verdict, "score": score, "complaints": comps[:6]}
    if dropped:
        out["dropped"] = dropped
    return out


# ------------------------------------------------------------------ the call
def _with_timeout(fn, timeout: float):
    """Run fn() with a wall-clock limit. The worker thread is a daemon: a stalled upstream never blocks exit."""
    box: dict = {}

    def run():
        from meshpool_harness.core import wire as W
        try:
            with W.deadline(timeout):                  # the model call itself ends at the limit, not just our wait
                box["v"] = fn()
        except BaseException as e:  # noqa: BLE001 (reported to the caller as a failed call)
            box["e"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout + 2.0)                              # the call closes itself at timeout; a little room to unwind
    if t.is_alive():
        raise TimeoutError(f"no answer in {timeout:.0f}s")
    if "e" in box:
        raise box["e"]
    return box["v"]


def _slide_context(slide: dict | None, limit: int = 2500) -> str:
    if not slide:
        return "(no JSON)"
    keep = {k: v for k, v in slide.items() if k not in DROP_KEYS}

    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in DROP_KEYS}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    s = json.dumps(strip(keep), ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + " ...(truncated)"


def _outline(slides: list[dict] | None, n_pages: int) -> str:
    if not slides:
        return "(outline not given)"
    return "\n".join(f"{i}. [{s.get('archetype', '?')}] {s.get('title', '')}" for i, s in enumerate(slides, 1))


REFERENCE_ASK = ("Reference slides of the same kind follow (private study material from published template packs: "
                 "never copy their words or numbers). Compare the rendered slide with them: what is visibly weaker "
                 "than the references in layout, spacing, hierarchy or emphasis? Add each as a complaint (scope "
                 "\"layout\" for the drawing, \"content\" for the words); say nothing when the slide is as strong.")


def reference_images(archetype: str | None, per_slide: int = 2) -> list[bytes]:
    """Up to per_slide golden library thumbnails (PNG bytes) for the slide's archetype, from the private knowledge
    base (engines/forge/kb.py). Empty when the knowledge base is off or has none of that kind."""
    from io import BytesIO
    from . import kb
    if not archetype or per_slide <= 0 or not kb.available():
        return []
    out: list[bytes] = []
    for cat in kb.priors(archetype).get("categories") or []:
        for h in kb.search(category=cat, golden=True, limit=per_slide):
            t = kb.thumbnail(h["id"])
            if not t:
                continue
            try:
                from PIL import Image
                buf = BytesIO()
                Image.open(t).convert("RGB").save(buf, "PNG")
                out.append(buf.getvalue())
            except Exception:                              # an unreadable thumbnail is skipped
                continue
            if len(out) >= per_slide:
                return out
    return out


def references_on(rules: dict | None = None) -> tuple[bool, int]:
    """(on, pictures per slide): rules review.references (off by default), MH_REVIEW_REFERENCES=1/0 overrides."""
    cfg = ((rules or {}).get("review") or {}).get("references") or {}
    on = bool(cfg.get("enabled", False))
    env = os.environ.get("MH_REVIEW_REFERENCES")
    if env in ("0", "1"):
        on = env == "1"
    return on, int(cfg.get("per_slide", 2))


def build_messages(batch: list[tuple[int, Path]], slides: list[dict] | None, n_pages: int,
                   references: int = 0) -> list[dict]:
    """references: golden library pictures per slide to compare against (0: none; see references_on)."""
    parts: list[dict] = [{"type": "text", "text": f"Deck outline ({n_pages} slides):\n{_outline(slides, n_pages)}\n\n"
                          f"Review slides {', '.join(str(n) for n, _ in batch)}."}]
    for n, png in batch:
        sl = slides[n - 1] if slides and n - 1 < len(slides) else None
        parts.append({"type": "text", "text": f"\nSlide {n} ({(sl or {}).get('archetype', 'unknown')}). "
                      f"Writer's JSON: {_slide_context(sl)}\nRendered image of slide {n}:"})
        parts.append(image_part(png))
        refs = reference_images((sl or {}).get("archetype"), references) if references else []
        if refs:
            parts.append({"type": "text", "text": f"\n{REFERENCE_ASK} References for slide {n}:"})
            parts += [image_part(r) for r in refs]
    parts.append({"type": "text", "text": f"\nReturn the JSON for slides {', '.join(str(n) for n, _ in batch)}."
                  f"\n<run id=\"{uuid.uuid4().hex[:8]}\"/>"})
    return [{"role": "system", "content": system_prompt()}, {"role": "user", "content": parts}]


def chain(model: str | None = None) -> list[str]:
    from meshpool_harness.core.models import vision_reviewer_models
    return vision_reviewer_models(model)


def _usage(r: dict) -> dict:
    u = r.get("usage") or {}
    cost = u.get("cost") or u.get("total_cost") or r.get("cost") or 0
    return {"in": int(u.get("prompt_tokens") or 0), "out": int(u.get("completion_tokens") or 0),
            "cost": float(cost) if isinstance(cost, (int, float, str)) and str(cost).replace(".", "", 1).isdigit() else 0.0}


def review_deck(pptx_path: str, slides: list[dict] | None = None, client=None, model: str | None = None,
                pages=None, batch: int = 3, workers: int = 4, timeout: float = 120.0, out_dir: str | None = None,
                pngs: list[tuple[int, Path]] | None = None, task_id: str = "forge-review",
                references: int = 0) -> dict:
    """Review the rendered deck. Returns
    {"status": "ok"|"partial"|"not_run", "model": ..., "slides": [{"slide", "verdict", "score", "complaints"}],
     "not_run": [slide numbers], "errors": [...], "usage": {"in", "out"}, "seconds": ...}.
    `slides` is the deck's slide JSON (slides.json), used for the outline and per-slide context.
    `pages`: None (all), "1-3,5" or [1, 2, 5]. Never raises."""
    t0 = time.time()
    try:
        if pngs is None:
            pngs = render_pngs(pptx_path, out_dir, pages=pages)
        n_pages = max([n for n, _ in pngs] + [len(slides or [])])
    except Exception as e:  # noqa: BLE001
        return {"status": "not_run", "model": None, "slides": [], "not_run": [], "errors": [f"render: {e}"],
                "usage": {"in": 0, "out": 0}, "seconds": round(time.time() - t0, 1)}
    if not pngs:
        return {"status": "not_run", "model": None, "slides": [], "not_run": [], "errors": ["no slides rendered"],
                "usage": {"in": 0, "out": 0}, "seconds": round(time.time() - t0, 1)}
    if client is None:
        try:
            from meshpool_harness.core.client import LiveClient
            client = LiveClient("forge_review")
        except Exception as e:  # noqa: BLE001
            return {"status": "not_run", "model": None, "slides": [], "not_run": [n for n, _ in pngs],
                    "errors": [f"client: {e}"], "usage": {"in": 0, "out": 0}, "seconds": round(time.time() - t0, 1)}
    models = chain(model)
    if not models:                                          # nothing here can read images: say so, call nothing
        return {"status": "not_run", "model": None, "slides": [], "not_run": [n for n, _ in pngs],
                "errors": ["skipped: no reviewer model on this endpoint can read images"],
                "usage": {"in": 0, "out": 0}, "seconds": round(time.time() - t0, 1)}
    batches = [pngs[k:k + max(1, batch)] for k in range(0, len(pngs), max(1, batch))]
    errors: list[str] = []
    lock = threading.Lock()
    deck_figs = _figures(_flatten(slides)) if slides else None

    def one(b):
        want = [n for n, _ in b]
        for m in models:
            msgs = build_messages(b, slides, n_pages, references)
            try:
                r = _with_timeout(lambda: client.chat(model=m, messages=msgs, max_tokens=4000, temperature=0.0,
                                                      task_id=task_id, role="verifier"), timeout)
                txt = ((r.get("choices") or [{}])[0].get("message") or {}).get("content")
                if isinstance(txt, list):                    # some providers return content parts
                    txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
                got = parse_reply(txt)
                if not got:
                    raise ValueError(f"unparseable reply: {str(txt)[:160]!r}")
                by_n = {}
                for e in got:
                    k = _num(e.get("slide"), 0, 10 ** 4, 0)
                    if k in want:
                        by_n[k] = e
                if not by_n and len(got) == len(want):       # model renumbered (1..k): map by order
                    by_n = dict(zip(want, got))
                if not by_n:
                    raise ValueError("reply named none of the slides shown")
                res = [normalize(by_n[k], k, slides[k - 1] if slides and k - 1 < len(slides) else None, deck_figs)
                       for k in want if k in by_n]
                return m, res, [k for k in want if k not in by_n], _usage(r)
            except Exception as e:  # noqa: BLE001 (model missing, timeout, bad JSON: next model)
                with lock:
                    errors.append(f"slides {want[0]}-{want[-1]} {m}: {type(e).__name__}: {str(e)[:200]}")
        return None, [], want, {"in": 0, "out": 0, "cost": 0.0}

    with ThreadPoolExecutor(max(1, min(workers, len(batches)))) as ex:
        results = list(ex.map(one, batches))
    out_slides = sorted((s for _, res, _, _ in results for s in res), key=lambda s: s["slide"])
    missing = sorted(n for _, _, miss, _ in results for n in miss)
    used = [m for m, res, _, _ in results if m]
    usage = {k: sum(u[k] for *_, u in results) for k in ("in", "out", "cost")}
    usage["cost"] = round(usage["cost"], 4)
    status = "ok" if not missing else ("partial" if out_slides else "not_run")
    return {"status": status, "model": max(set(used), key=used.count) if used else None,
            "models": dict(Counter(used)), "slides": out_slides, "not_run": missing, "errors": errors,
            "usage": usage, "seconds": round(time.time() - t0, 1), "calls": len(batches)}


# ------------------------------------------------------------------ the layout-only look (V3)
LAYOUT_MODEL = "deepseek-v4.1-flash"                # the only model the owner allows for this look
LAYOUT_KINDS = ("overlap", "clipped", "crowded", "misaligned")
LAYOUT_PROMPT = """You check how slides LOOK, nothing else. You are shown a contact sheet: up to four slides, each tile
labelled with its slide number in the top-left corner. For each slide say only what you can see is wrong with the
drawing:
- overlap: text, a label, a line or a marker drawn on top of other text or a data label, so something is hard to read
- clipped: text cut off at the edge of a box, a chart or the slide
- crowded: elements touching or packed so tightly the slide is hard to read
- misaligned: elements that should line up (columns, rows, labels) but visibly do not
Do not judge the words, the numbers or the story. A slide that looks clean has no issues. Say where on the slide
(top left, the chart, the right-hand panel) and quote the words you can read there.
Return ONLY JSON, no prose: {"slides": [{"slide": <number>, "issues": [{"kind": "overlap"|"clipped"|"crowded"|"misaligned",
"where": "<where, quoting the words>", "fix": "<one concrete change>"}]}]}. One entry per slide shown."""


def contact_sheets(pngs: list, per: int = 4, width: int = 1800) -> list[tuple[list[int], bytes]]:
    """[(slide numbers, PNG bytes)] with up to `per` slides in a 2 x 2 sheet, each tile labelled with its number."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    out = []
    for k in range(0, len(pngs), per):
        grp = pngs[k:k + per]
        tw = width // 2
        tiles = []
        for n, p in grp:
            im = Image.open(p).convert("RGB")
            im = im.resize((tw, int(im.height * tw / im.width)))
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, 64, 34], fill=(255, 255, 0))
            d.text((8, 8), f"#{n}", fill=(0, 0, 0))
            tiles.append(im)
        th = max(t.height for t in tiles)
        sheet = Image.new("RGB", (width, th * ((len(tiles) + 1) // 2)), "white")
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % 2) * tw, (i // 2) * th))
        buf = BytesIO()
        sheet.save(buf, "PNG")
        out.append(([n for n, _ in grp], buf.getvalue()))
    return out


def layout_review(pptx_path: str, client=None, model: str | None = None, pngs=None, out_dir: str | None = None,
                  task_id: str = "forge-layout", timeout: float = 180.0, workers: int = 3) -> dict:
    """One call per contact sheet (four slides). {"status", "model", "slides": {n: [issue, ...]}, "errors"}. The
    complaints are layout complaints: the build loop keeps them (qa.json, the answer) and never drops them, but a
    model's look is a hint, not proof, so they are not used to rewrite words. Never raises."""
    t0 = time.time()
    from meshpool_harness.policy import model_allowed as _may
    model = model or (LAYOUT_MODEL if _may(LAYOUT_MODEL) else next(iter(chain()), ""))
    res = {"status": "not_run", "model": model, "slides": {}, "errors": [], "seconds": 0.0}
    if not model:
        res["errors"].append("skipped: no model here may read images")
        return res
    try:
        if pngs is None:
            pngs = render_pngs(pptx_path, out_dir, width_px=1400)
        if client is None:
            from meshpool_harness.core.client import LiveClient
            client = LiveClient("forge_layout")
        sheets = contact_sheets(pngs)
    except Exception as e:  # noqa: BLE001
        res["errors"].append(f"{type(e).__name__}: {str(e)[:160]}")
        return res
    lock = threading.Lock()

    def one(item):
        nums, png = item
        msgs = [{"role": "system", "content": LAYOUT_PROMPT},
                {"role": "user", "content": [{"type": "text", "text": f"Slides on this sheet: {', '.join(map(str, nums))}."},
                                             image_part(png)]}]
        try:
            r = _with_timeout(lambda: client.chat(model=model, messages=msgs, max_tokens=2500, temperature=0.0,
                                                  task_id=task_id, role="verifier"), timeout)
            txt = ((r.get("choices") or [{}])[0].get("message") or {}).get("content")
            if isinstance(txt, list):
                txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
            got = parse_reply(txt)
            if got is None:
                raise ValueError("unparseable reply")
            return nums, got
        except Exception as e:  # noqa: BLE001
            with lock:
                res["errors"].append(f"slides {nums[0]}-{nums[-1]}: {type(e).__name__}: {str(e)[:160]}")
            return nums, None

    with ThreadPoolExecutor(max(1, min(workers, len(sheets) or 1))) as ex:
        results = list(ex.map(one, sheets))
    ok = 0
    for nums, got in results:
        if got is None:
            continue
        ok += 1
        for e in got:
            n = _num(e.get("slide"), 0, 10 ** 4, 0)
            if n not in nums:
                continue
            issues = []
            for it in e.get("issues") or []:
                if not isinstance(it, dict):
                    continue
                kind = str(it.get("kind") or "").lower()
                where, fix = str(it.get("where") or "").strip(), str(it.get("fix") or "").strip()
                if kind in LAYOUT_KINDS and where:
                    issues.append({"kind": kind, "where": where[:200], "fix": fix[:200]})
            res["slides"][n] = issues[:4]
    res["status"] = "ok" if ok == len(sheets) else ("partial" if ok else "not_run")
    res["seconds"] = round(time.time() - t0, 1)
    return res


def layout_notes(lr: dict) -> dict[int, list[str]]:
    """{slide: ["[look] <kind>: <where> -> <fix>", ...]} from layout_review: kept in qa.json and the answer."""
    out: dict[int, list[str]] = {}
    for n, issues in ((lr or {}).get("slides") or {}).items():
        for it in issues:
            out.setdefault(int(n), []).append(f"[look] {it['kind']}: {it['where']}" + (f" -> {it['fix']}" if it["fix"] else ""))
    return out


# ------------------------------------------------------------------ the quality bar (engines/forge/refbar.py)
BAR_SYSTEM = (
    "You are a managing director at an investment bank or consulting firm holding a junior's slide against the firm's "
    "bar. You get the SLIDE first, then two or three REFERENCE pages that meet the bar (study material: never copy "
    "their words or numbers). Judge the slide against them for: a body that fills the page edge to edge, content in "
    "framed panels with header bands, figures in tiles rather than floating, a real exhibit (annotated chart, matrix, "
    "process band) instead of bullets under icons, every exhibit paired with its argument (a chart alone with no "
    "so-what beside it rarely meets the bar), each figure said at most twice, nothing cut off or overlapping, text on any filled shape readable (4.5:1 contrast against its fill: white on dark, dark on light), and "
    "evidence on the page. A slide that only shows two numbers on an empty page is useless. Name the one biggest gap in plain banker words, one sentence, concrete (name the element "
    "and what it should be). Never invent figures. Return ONLY JSON: {\"score\": <1-10, 7 or more means it meets "
    "the bar>, \"gap\": \"<one sentence, empty when it meets the bar>\"}")


def model_allowed(rules: dict | None = None) -> bool:
    """Whether rendered pages may go to the configured model for the bar: the same switch as the partner review
    (MH_REVIEW=0 or rules review.enabled false turns it off; MH_REVIEW=1 turns it on) and MH_REFBAR_MODEL=0."""
    if os.environ.get("MH_REFBAR_MODEL", "").strip() == "0":
        return False
    env = os.environ.get("MH_REVIEW", "").strip()
    if env == "0":
        return False
    if env != "1" and not ((rules or {}).get("review") or {}).get("enabled", True):
        return False
    return True


def _judge(client, models: list[str], png, refs: list[Path], slide: dict | None, timeout: float,
           task_id: str) -> dict | None:
    """One slide against its nearest reference pages: {"score", "gap", "model"} or None when no model answered."""
    parts: list[dict] = [{"type": "text", "text": f"SLIDE (writer's JSON: {_slide_context(slide, 1200)}):"},
                         image_part(png), {"type": "text", "text": "REFERENCE pages that meet the bar:"}]
    parts += [image_part(r) for r in refs]
    parts.append({"type": "text", "text": "Return the JSON."})
    msgs = [{"role": "system", "content": BAR_SYSTEM}, {"role": "user", "content": parts}]
    for m in models:
        try:
            r = _with_timeout(lambda: client.chat(model=m, messages=msgs, max_tokens=400, temperature=0.0,
                                                  task_id=task_id, role="verifier"), timeout)
            txt = ((r.get("choices") or [{}])[0].get("message") or {}).get("content")
            if isinstance(txt, list):
                txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
            txt = txt or ""
            k = txt.find("{")
            blob = _loads(_balanced(txt, k) or "") if k >= 0 else None
            if isinstance(blob, dict) and "score" in blob:
                gap = re.sub(r"\s+", " ", str(blob.get("gap") or "")).strip()
                if len(gap) > 220:                       # one line for the page: cut at a word, not mid-word
                    gap = gap[:220].rsplit(" ", 1)[0].rstrip(",;:-\u2014 ") + "..."
                return {"score": _num(blob.get("score"), 1, 10, 6), "gap": gap, "model": m}
        except Exception:  # noqa: BLE001 - next model; no answer means the deterministic grade stands alone
            continue
    return None


def grade_deck(pptx_path: str, slides: list[dict] | None = None, client=None, model: str | None = None,
               pngs: list[tuple[int, Path]] | None = None, out_dir: str | None = None, rules: dict | None = None,
               use_model: bool = True, near: int = 3, workers: int = 4, timeout: float = 120.0,
               task_id: str = "forge-bar") -> dict:
    """Every rendered slide graded against the quality bar (the user's reference decks, else the built-in bar).
    Deterministic: the slide's profile (fill, share in containers, visual elements, text density) against the band
    of the reference pages. With a model that reads images (chain(): none left means nothing is sent) the slide and
    its `near` nearest reference pages are shown to it for a score and the concrete gap in banker words. A slide below
    the bar is not ready. Returns {"ready", "source", "refs", "vision", "model", "sent": images, "slides": [{"n", "ok",
    "score", "profile_score", "model_score", "problems", "fixes", "skipped"}]}; never raises (status "not_run")."""
    from . import refbar as RB
    try:
        bar = RB.active_bar()
        if not bar["pages"]:
            return {"status": "not_run", "ready": None, "slides": [], "error": "no reference pages"}
        if pngs is None:
            pngs = render_pngs(pptx_path, out_dir)
        profs = {n: RB.profile_page(p) for n, p in pngs}
    except Exception as e:  # noqa: BLE001
        return {"status": "not_run", "ready": None, "slides": [], "error": f"{type(e).__name__}: {str(e)[:160]}"}
    total = max([n for n, _ in pngs] + [len(slides or [])])
    models: list[str] = []
    if use_model and model_allowed(rules):
        try:
            models = chain(model)
        except Exception:  # noqa: BLE001
            models = []
    if models and client is None:
        try:
            from meshpool_harness.core.client import LiveClient
            client = LiveClient("forge_bar")
        except Exception:  # noqa: BLE001
            models = []

    def skipped(n: int) -> bool:
        sl = slides[n - 1] if slides and n - 1 < len(slides) else None
        if sl is not None:
            return str(sl.get("archetype") or "") in NON_CONTENT
        return total > 2 and n in (1, total)

    grades = {}
    for n, png in pngs:
        if skipped(n):
            grades[n] = {"n": n, "ok": True, "score": None, "profile_score": None, "model_score": None,
                         "problems": [], "fixes": [], "skipped": True}
            continue
        g = RB.grade_page(profs[n], bar["bar"])
        grades[n] = {"n": n, "ok": g["ok"], "score": g["score"], "profile_score": g["score"], "model_score": None,
                     "problems": list(g["problems"]), "fixes": list(g["fixes"]), "skipped": False,
                     "profile": {k: profs[n][k] for k in RB.METRICS}}
    sent = 0
    used: set[str] = set()
    if models:
        def one(item):
            n, png = item
            refs = [Path(r["png"]) for r in RB.nearest(profs[n], bar["pages"], near)]
            sl = slides[n - 1] if slides and n - 1 < len(slides) else None
            return n, len(refs) + 1, _judge(client, models, png, refs, sl, timeout, f"{task_id}-{n}")
        todo = [(n, p) for n, p in pngs if not grades[n]["skipped"]]
        with ThreadPoolExecutor(max(1, min(workers, len(todo) or 1))) as ex:
            for n, k, j in ex.map(one, todo):
                if not j:
                    continue
                sent += k
                used.add(j["model"])
                g = grades[n]
                g["model_score"] = j["score"]
                if j["score"] < RB.MODEL_OK:
                    g["ok"] = False
                    if j["gap"]:
                        g["problems"].append(j["gap"])
                    if not g["problems"]:
                        g["problems"].append("The slide does not match the quality of the reference pages.")
    out = [grades[n] for n in sorted(grades)]
    return {"status": "ok", "ready": all(g["ok"] for g in out), "source": bar["source"], "refs": bar["refs"],
            "vision": bool(models), "model": sorted(used)[0] if used else None, "sent": sent, "slides": out}


# ------------------------------------------------------------------ for the build loop
def as_failures(review: dict, severities=("high", "medium"), scopes=SCOPES) -> dict[int, list[str]]:
    """{slide number: ["[review] <issue> -> <fix> (<scope>)", ...]} for the build loop's repair round. Only the
    given severities and scopes (the slide writer can act on "content"; "layout" is for the renderer)."""
    out: dict[int, list[str]] = {}
    if not isinstance(review, dict) or review.get("status") == "not_run":
        return out
    for s in review.get("slides") or []:
        for c in s.get("complaints") or []:
            if c.get("severity") in severities and c.get("scope") in scopes:
                out.setdefault(int(s["slide"]), []).append(f"[review] {c['issue']} -> {c['fix']} ({c['scope']})")
    return out


def deck_verdict(review: dict, top: int = 10) -> dict:
    """Overall score (mean of slide scores), the slides to fix, and the most recurring complaints by rubric rule."""
    if not isinstance(review, dict) or review.get("status") == "not_run" or not review.get("slides"):
        return {"status": "not_run", "score": None, "verdict": None, "fix": [], "top": []}
    sl = review["slides"]
    score = round(sum(s["score"] for s in sl) / len(sl), 1)
    fix = [s["slide"] for s in sl if s["verdict"] == "fix"]
    sev = Counter()
    by_rule: dict[str, dict] = {}
    for s in sl:
        for c in s["complaints"]:
            key = c.get("rule") or c["category"]
            d = by_rule.setdefault(key, {"rule": key, "category": c["category"], "count": 0, "slides": [],
                                         "worst": "low", "example": c["issue"], "fix": c["fix"]})
            d["count"] += 1
            if s["slide"] not in d["slides"]:
                d["slides"].append(s["slide"])
            if SEVERITIES.index(c["severity"]) < SEVERITIES.index(d["worst"]):
                d["worst"], d["example"], d["fix"] = c["severity"], c["issue"], c["fix"]
            sev[c["severity"]] += 1
    ranked = sorted(by_rule.values(), key=lambda d: (-d["count"], SEVERITIES.index(d["worst"])))
    return {"status": review.get("status"), "score": score,
            "verdict": "ship" if not fix and score >= 7 else "fix", "fix": fix,
            "complaints": dict(sev), "top": ranked[:top], "not_run": review.get("not_run", [])}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Partner review of a rendered deck")
    ap.add_argument("pptx")
    ap.add_argument("--slides", help="slides.json (default: beside the deck)")
    ap.add_argument("--model")
    ap.add_argument("--pages")
    ap.add_argument("--batch", type=int, default=3)
    ap.add_argument("--out", help="review.json path (default: beside the deck)")
    ap.add_argument("--png-dir")
    a = ap.parse_args(argv)
    sp = Path(a.slides) if a.slides else Path(a.pptx).with_name("slides.json")
    slides = json.loads(sp.read_text()) if sp.exists() else None
    if isinstance(slides, dict):
        slides = slides.get("slides")
    rv = review_deck(a.pptx, slides=slides, model=a.model, pages=a.pages, batch=a.batch, out_dir=a.png_dir)
    rv["verdict"] = deck_verdict(rv)
    out = Path(a.out) if a.out else Path(a.pptx).with_name("review.json")
    out.write_text(json.dumps(rv, indent=2, ensure_ascii=False))
    v = rv["verdict"]
    print(f"{rv['status']} model={rv.get('model')} score={v.get('score')} fix={v.get('fix')} "
          f"{rv['seconds']}s in={rv['usage']['in']} out={rv['usage']['out']} -> {out}")
    return 0 if rv["status"] != "not_run" else 1


if __name__ == "__main__":
    raise SystemExit(main())
