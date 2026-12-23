"""THE THIN DECK PATH (Hamza, 9 Dec 2026): the in-app default. The research dossier stays (sourced facts, capped); everything between the
facts and the file collapses into: answer-first plan (one small call) -> an outline of cover, summary, one page per conclusion, closing ->
page writers in parallel against kit.py and the slide/icon/chart libraries -> deterministic checks and repairs. No synthesis stages, no
storyline stage, no review panel (the bench: the same quality for 1/16 of the cost and 1/7 of the time). build() falls back to the old
pipeline when this returns None, so a file always comes out. MH_DECK_THIN=0 turns it off."""
from __future__ import annotations

import json
import os
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

BLOCKING = __import__('re').compile(r"title and no body|no body|half drawn|are in no fact|recompute it from every row|one figure, one value|sits on top of|is unreadable on its fill|overlap: move|empty filled box|table is taller than its frame|no data to draw|cites '|page body is empty|rendered text overlaps|broken across two lines")


def template_ok(template) -> bool:
    """A client master the kit can build on: a file, 13.333 x 7.5 in (the kit's coordinates), at least one layout."""
    try:
        from pptx import Presentation
        p = Presentation(str(template))
        ratio = p.slide_width / max(p.slide_height, 1)
        return abs(ratio - 13.333 / 7.5) < 0.03 * (13.333 / 7.5) and len(p.slide_layouts) > 0      # any 16:9 size: the kit scales it
    except Exception:  # noqa: BLE001
        return False


def on(client, insert=False, start=False, fixed_pages=None, revise=None, template=None, house_rules=None, strict=False) -> bool:
    if os.environ.get("MH_DECK_THIN", "0") != "1" or insert or start or fixed_pages or revise:
        return False                                      # a template (strict master, house rules) stays on this path when the kit can build on it
    if (house_rules or strict) and not template:
        return False
    if template and not template_ok(template):          # a master the kit cannot build on: the full pipeline keeps it
        return False
    return client is not None and os.environ.get("MH_DECK_MODE", "slide") == "code"


def outline_from(plan: dict, brief: str) -> list[dict]:
    cs = plan.get("conclusions") or []
    o = [{"archetype": "cover", "title": (brief.strip().splitlines() or ["Deck"])[0][:80]},
         {"archetype": "exec_summary", "title": plan.get("governing_thought") or "The answer", "dashes": [c["claim"] for c in cs]}]
    o += [{"archetype": "content", "title": c["claim"], "dashes": c.get("numbers") or [], "so_what": c["claim"]} for c in cs]
    o.append({"archetype": "closing", "title": "What to do next, and why", "dashes": [c["claim"] for c in cs]})
    return o


def make_chat(client, model: str, task_id: str):
    def chat(system, user, mt):
        from engines.forge import timeline as _TLN
        long_ = {"_call_s": _TLN.call_cap(600)} if isinstance(client, _TLN.GuardedClient) else {}   # (the guard reports its inner client's class)
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        got = ""
        for part in range(3):
            r = client.chat(model=model, messages=msgs, max_tokens=mt, temperature=0.2, task_id=f"{task_id}-thin" + (f"-c{part}" if part else ""),
                            role="worker", **long_)
            ch = r["choices"][0]
            got += ch["message"].get("content") or ""
            if ch.get("finish_reason") != "length":
                break
            msgs = msgs[:2] + [{"role": "assistant", "content": got}, {"role": "user", "content":
                  "The reply stopped at the length limit. Continue exactly where it stopped, no repetition, and close the code block."}]
        return got
    return chat


def run(client, model: str, brief: str, facts: list, out: Path, task_id: str, ask_json, theme: str = "", rounds: int = 2,
        template: str | None = None, palette: dict | None = None) -> dict | None:
    """ask_json(system, user, max_tokens) -> dict (one JSON model call). Returns build()'s result dict, or None (then the old path runs)."""
    from engines.forge import codedeck as CDK, research as RS
    plan = RS.answer_plan(ask_json, brief, "deck")
    if not plan.get("conclusions"):                       # broken JSON twice: ask in plain lines (no JSON to break), not the slow pipeline
        plan = plain_plan(make_chat(client, model, task_id + "-plan"), brief)
    (out / "answer_plan.json").write_text(json.dumps(plan, indent=1))
    outline = outline_from(plan, brief) if plan.get("conclusions") else []
    if not outline:
        return None
    keep = {k: os.environ.get(k) for k in ("KIT_TEMPLATE", "KIT_THEME")}
    if template:
        os.environ["KIT_TEMPLATE"] = str(template)
    if palette:
        os.environ["KIT_THEME"] = json.dumps(palette)
    try:
        cd = _write(CDK, client, model, task_id, brief, plan, outline, facts, out, theme, rounds)
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if not cd:
        return None
    blocking = [(n, t) for n, t in cd.get("issues") or [] if BLOCKING.search(str(t))]
    if template:
        left = template_leftovers(template, cd["pptx"])
        if left:
            blocking.append((0, f"the template's own text came across: {left[0][:60]}"))
    if blocking:                                         # a mostly empty or wrongly totalled deck is never delivered as finished:
        import sys                                       # the full pipeline takes over (under its 3-minute cap)
        print(f"thin deck path: {len(blocking)} blocking findings left after the repair rounds, e.g. slide {blocking[0][0]}: {str(blocking[0][1])[:120]}", file=sys.stderr)
        return None
    (out / "code_deck.json").write_text(json.dumps(cd, indent=1, default=str))
    (out / "facts.json").write_text(json.dumps(facts, indent=1))
    (out / "slides.json").write_text(json.dumps(outline, indent=1))
    (out / "storyline.json").write_text(json.dumps({"slides": outline}, indent=1))
    try:
        from engines.forge import deckedit as DE
        (out / "slide_map.json").write_text(json.dumps(DE.Deck(cd["pptx"]).slide_map(), indent=1))
    except Exception as _e:  # noqa: BLE001 - a convenience
        swallowed(_e, "forge.thin.slide_map")
    return {"pptx": cd["pptx"], "calls": cd["calls"] + 1, "rounds": 0, "rules": {}, "density": None, "not_checked": [],
            "unresolved": {f"slide {n}": t for n, t in cd["issues"]}, "review": None, "panel": None, "trace": None, "quality": None,
            "slides": len(outline), "design": None, "illustrative": [], "illustrative_some": [], "sizing": None,
            "source_files": False, "web_sources": any("http" in str(f.get("text") or "") for f in facts if isinstance(f, dict)),
            "content_failed": [], "mode": "thin"}


def _write(CDK, client, model, task_id, brief, plan, outline, facts, out, theme, rounds):
    from engines.forge import research as RS
    return CDK.write(make_chat(client, model, task_id), model, brief=brief, analysis=RS.answer_text(plan), outline=outline, facts=facts,
                     out_dir=out, theme=theme, rounds=rounds, review=None, want_slides=len(outline))


def palette_from(theme: dict | None) -> dict:
    """kit.set_theme arguments from a company theme dict (dk2/accent1/accent2 hex strings, fonts)."""
    t = theme if isinstance(theme, dict) else {}
    f = t.get("fonts") or {}
    pick = lambda *k: next((str(t[x]).lstrip("#") for x in k if isinstance(t.get(x), str) and len(str(t[x]).lstrip("#")) == 6), None)
    out = {"primary": pick("dk2", "accent1"), "accent": pick("accent2", "accent1"), "font": (f.get("minor") or f.get("major")) if isinstance(f, dict) else None}
    return {k: v for k, v in out.items() if v}


def plain_plan(chat, brief: str) -> dict:
    """The answer plan as plain lines: 'GOVERNING: ...' then 'CLAIM: <conclusion> | <number it needs>' x 3-5. {} when it cannot be read."""
    try:
        txt = chat("You plan an executive deck before any slide is written. Reply with plain lines only, no JSON, no markdown.",
                   f"REQUEST:\n{brief[:3000]}\n\nWrite the answer first. One line 'GOVERNING: <the one-sentence answer>', then 3 to 5 lines "
                   "'CLAIM: <a full-sentence conclusion that supports it> | <the number or fact it needs>'.", 900)
    except Exception:  # noqa: BLE001
        return {}
    gov, cs = "", []
    for ln in str(txt).replace("```", "").splitlines():
        ln = ln.strip().lstrip("-* ")
        if ln.upper().startswith("GOVERNING:"):
            gov = ln.split(":", 1)[1].strip()[:300]
        elif ln.upper().startswith("CLAIM:"):
            body = ln.split(":", 1)[1].strip()
            claim, _, num = body.partition("|")
            if len(claim.strip()) > 10:
                cs.append({"claim": claim.strip()[:200], "numbers": [num.strip()[:200]] if num.strip() else []})
    return {"governing_thought": gov, "conclusions": cs[:5]} if cs else {}


import contextlib


@contextlib.contextmanager
def client_master(template, theme=None):
    """The kit builds on the client's own master (KIT_TEMPLATE) and palette (KIT_THEME) for the code writer, thin path or not."""
    keep = {k: os.environ.get(k) for k in ("KIT_TEMPLATE", "KIT_THEME")}
    try:
        if template and template_ok(template):
            os.environ["KIT_TEMPLATE"] = str(template)
            pal = palette_from(theme if isinstance(theme, dict) else None)
            if pal:
                os.environ["KIT_THEME"] = json.dumps(pal)
        yield
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def template_leftovers(template, pptx) -> list[str]:
    """Text lines of the template's own slides (12+ characters) found in the output: its content must not come across."""
    try:
        from meshpool_harness.numnorm import typed_deck
        def lines(path):
            out = set()
            for sl in typed_deck(str(path)).slides:
                for sh in sl.shapes:
                    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                        for ln in sh.text_frame.text.splitlines():
                            if len(ln.strip()) >= 12:
                                out.add(ln.strip().lower())
            return out
        return sorted(lines(template) & lines(pptx))[:5]
    except Exception:  # noqa: BLE001
        return []
