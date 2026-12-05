"""The reader check: the finished deck read the way a client reads it, cold, from the file that will be sent.

The rule checks catch what can be measured (a figure with no source, text that overflows, a figure said three times).
They cannot tell whether a person who was not in the room understands the slide. This check reads the text of the
rendered .pptx, slide by slide in reading order, and asks a text model to answer as that reader: what does this slide
tell me, does the body prove the title, and what would I not follow (a term or abbreviation never explained, a figure
without what it measures or its period, a claim nothing on the slide supports, a step in the logic that is missing,
no "so what"). A slide the reader would not follow goes back to the writer in the same repair loop, with the reader's
words, and it keeps the deck from being marked ready until it reads clearly.

One call per deck state, cached on the deck's text, so a round that changes nothing costs nothing. Text-only: it runs
with the model the user already has (no vision model needed). Off with MH_READER=0.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

READER = """You are the client who will receive this deck: a senior reader at the company, intelligent and busy, who \
was not in the room when it was written. You read each slide once, as printed below (title first, then the body in \
reading order; the source line and footnotes are at the end).

For each slide answer honestly:
- "tells": in one plain sentence, what this slide tells you. Use only what is on the slide.
- "proves_title": true if the body gives the evidence for the title's claim, false if the title claims more than the \
body shows.
- "unclear": the specific things you would not follow, each quoted from the slide with why, at most 3. Count only \
real problems a client would stop on: an abbreviation or term never explained that a general business reader would \
not know (not standard finance terms such as EBITDA, IRR, MOIC, CAGR, EV); a figure with no label of what it measures \
or for which period; a claim nothing on the slide supports; a jump in the logic; a sentence that does not parse; \
bullets that do not say why they matter. Do not list style preferences, missing extra analysis or wishes for more data.
- "verdict": "clear" when a client would understand the slide and what it means for the decision, otherwise "unclear".

Be strict but fair: most slides of a good deck are "clear". Answer with JSON only:
{"slides": [{"n": 4, "tells": "...", "proves_title": true, "unclear": [], "verdict": "clear"}]}"""

_CHROME = re.compile(r"^(?:ov_Chrome|ov_SectionNo|Firm|TitleRule|SourceRule|ov_Logo|ov_Tracker|ov_Mark)", re.I)
_CACHE: dict[str, dict] = {}


def on() -> bool:
    return os.environ.get("MH_READER", "1") != "0"


def deck_text(pptx: str | Path) -> dict[int, str]:
    """{slide number: what a reader sees on it, title first, then the body top to bottom and left to right}."""
    from pptx import Presentation
    out: dict[int, str] = {}
    try:
        prs = Presentation(str(pptx))
    except Exception:  # noqa: BLE001 - no file, nothing to read
        return out
    for n, s in enumerate(prs.slides, 1):
        title, body, foot = "", [], []
        items = []
        for sh in s.shapes:
            if _CHROME.match(sh.name or ""):
                continue
            texts = []
            if sh.has_text_frame:
                texts = [p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip()]
            elif getattr(sh, "has_table", False) and sh.has_table:
                texts = [" | ".join(c.text.strip() for c in row.cells) for row in sh.table.rows]
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                try:
                    ch = sh.chart
                    cats = [str(c) for c in ch.plots[0].categories]
                    for se in ch.series:
                        texts.append(f"[chart] {se.name}: " + ", ".join(
                            f"{c} = {v:g}" if isinstance(v, (int, float)) else f"{c} = {v}"
                            for c, v in zip(cats, se.values)))
                except Exception:  # noqa: BLE001 - a chart that cannot be read is skipped
                    texts = []
            if not texts:
                continue
            nm = (sh.name or "").lower()
            if sh.is_placeholder and "title" in nm and not title:
                title = " ".join(texts)
            elif nm.startswith(("source", "footnote")):
                foot.extend(texts)
            else:
                items.append(((sh.top or 0) // 91440, (sh.left or 0), texts))   # rows of about 0.1 in, then left
        for _, _, texts in sorted(items, key=lambda x: (x[0], x[1])):
            body.extend(texts)
        if title or body:
            out[n] = "\n".join([f"TITLE: {title}"] + [f"- {t}" for t in body] + [f"(foot) {t}" for t in foot])
    return out


def read(pptx: str | Path, slides: list[dict], client, models: list[str], *, intents: dict | None = None,
         call=None, task_id: str = "reader") -> dict[int, list[str]]:
    """{slide: [what to fix]} for the content slides a cold reader would not follow. `call(client, model, system,
    user, task_id, max_tokens)` returns the parsed JSON (build._call); intents maps a slide's storyboard node to the
    message it was planned to carry, so a slide that reads clearly but says the wrong thing is caught too."""
    if not on() or client is None or not models or call is None:
        return {}
    pages = deck_text(pptx)
    skip = {n for n, s in enumerate(slides, 1)
            if isinstance(s, dict) and (s.get("archetype") in ("cover", "agenda", "section_divider") or s.get("fixed"))}
    pages = {n: t for n, t in pages.items() if n not in skip}
    if not pages:
        return {}
    text = "\n\n".join(f"SLIDE {n}\n{t}" for n, t in sorted(pages.items()))
    key = str(hash(text))
    if key not in _CACHE:
        got = None
        for m in models:
            try:
                got = call(client, m, READER, text[:60000], task_id, 4000)
                break
            except Exception:  # noqa: BLE001 - a reader that cannot run adds nothing
                continue
        _CACHE[key] = got if isinstance(got, dict) else {}
    out: dict[int, list[str]] = {}
    for r in _CACHE[key].get("slides") or []:
        if not isinstance(r, dict):
            continue
        try:
            n = int(r.get("n"))
        except (TypeError, ValueError):
            continue
        if n not in pages:
            continue
        unclear = [str(u).strip() for u in r.get("unclear") or [] if str(u).strip()][:3]
        bad_title = r.get("proves_title") is False
        if str(r.get("verdict", "")).lower() != "unclear" and not bad_title:
            continue
        if not unclear and not bad_title:                  # "unclear" with nothing named is not actionable
            continue
        why = list(unclear)
        if bad_title:
            why.append("the title claims more than the body shows: give the evidence on the slide or narrow the title")
        tells = str(r.get("tells") or "").strip()
        meant = ""
        node = (slides[n - 1] or {}).get("node") if n - 1 < len(slides) else None
        if intents and node is not None and intents.get(str(node)):
            meant = f" It was planned to say: \"{intents[str(node)][:200]}\"."
        out[n] = ["a client reading this slide cold would not follow it: " + "; ".join(w[:220] for w in why)
                  + (f". What it tells them now: \"{tells[:200]}\"." if tells else ".") + meant
                  + " Rewrite so a reader who was not in the room understands the point and why it matters; keep "
                    "the exhibit and the sourced figures"]
    return out


def report(pptx: str | Path) -> str:
    """The deck's text as the reader saw it (for the run folder)."""
    return json.dumps(deck_text(pptx), indent=1, ensure_ascii=False)
