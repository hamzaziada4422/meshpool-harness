"""The library query layer (flag MH_LIBRARY_QUERY=1, off by default): two model choices around the keyed library.

1. QUERY: the model names the look it wants from a closed vocabulary (VOCAB: process chevrons, cycle, timeline, text blocks, 2x2
   matrix ...), aiming for the best look and steered away from the looks the deck already used (diversity, so it does not overfit
   to the same few pieces). Each key maps to code (library_pick.choose(kind=...)) that returns N fitting candidates from one area.
2. PICK: the N candidates are drawn into one scratch deck, rendered, and shown as ONE numbered contact sheet; the model picks the
   one it wants by look (or 0 to keep the engine's own drawing). The content is then written into that piece by the existing
   library step, so every check (fit, libcheck) still applies.

Nothing here invents a key or a piece: an answer outside the vocabulary or the sheet is ignored and the deterministic step runs.
"""
from __future__ import annotations

import io
import os
import re
import tempfile

from meshpool_harness.core.swallowed import swallowed

VOCAB = {
    "process": "numbered steps left to right (chevrons or arrows): a method, a sequence, a plan",
    "cycle": "a loop or flywheel: things that feed each other, a repeating cycle",
    "timeline": "dated milestones along a line: a roadmap, a history, a schedule (needs dates)",
    "text": "two to four framed blocks side by side: pillars, options, key messages",
    "matrix": "a 2x2 or four-quadrant grid: a framework, four areas",
    "funnel": "narrowing stages from wide to small",
    "pyramid": "layers from a base up: a hierarchy",
    "venn": "overlapping sets and what they share",
    "agenda": "a vertical list of sections",
}


class _State:
    client = None
    model = None
    task_id = "libq"
    template = None
    used: dict = {}


STATE = _State()


def on() -> bool:
    return os.environ.get("MH_LIBRARY_QUERY", "0") == "1" and STATE.client is not None


def set_client(client, model: str | None = None, task_id: str = "libq") -> None:
    STATE.client, STATE.model, STATE.task_id = client, model, task_id
    STATE.used = {}


def _ask(system: str, user: str, images: list | None = None, max_tokens: int = 200) -> str:
    content = [{"type": "text", "text": user}] + list(images or [])
    r = STATE.client.chat(model=STATE.model or "", messages=[{"role": "system", "content": system},
                                                            {"role": "user", "content": content if images else user}],
                          max_tokens=max_tokens, temperature=0.2, task_id=STATE.task_id, role="worker")
    return r["choices"][0]["message"].get("content") or ""


def ask_look(s: dict, options: tuple[str, ...]) -> str | None:
    """The look the model wants for this slide, one key of `options` (never outside it), steered to vary across the deck."""
    if len(options) < 2:
        return options[0] if options else None
    seen = ", ".join(f"{k} x{n}" for k, n in sorted(STATE.used.items())) or "none yet"
    menu = "\n".join(f"- {k}: {VOCAB.get(k, k)}" for k in options)
    ans = _ask("You choose the visual form of one consulting slide. Pick the look that makes this content easiest to read and best "
               "looking, and vary the looks across the deck: avoid a look the deck already used a lot. Reply with exactly one key "
               "from the list, nothing else.",
               f"Slide title: {s.get('title')}\nLooks the deck has used so far: {seen}\nOptions:\n{menu}")
    word = re.sub(r"[^a-z0-9_]+", " ", ans.lower()).split()
    return next((w for w in word if w in options), None)


def sheet(cands: list[dict]) -> tuple[bytes, int] | None:
    """The candidates drawn in one scratch deck, rendered, as one numbered contact sheet (png bytes, count)."""
    try:
        from PIL import Image, ImageDraw
        from . import render as R
        from .library_pick import TRIAL
        from .review import render_pngs
        d = tempfile.mkdtemp(prefix="libq_")
        p = os.path.join(d, "c.pptx")
        TRIAL["depth"] = TRIAL.get("depth", 0) + 1
        try:
            R._render([dict(c) for c in cands], p, STATE.template or R.default_template(), carry=False)
        finally:
            TRIAL["depth"] -= 1
        pngs = render_pngs(p, d, width_px=640)
        if not pngs:
            return None
        tiles = [Image.open(x[1]).convert("RGB") for x in pngs]
        w, h = tiles[0].size
        cols = 2 if len(tiles) > 1 else 1
        rows = (len(tiles) + cols - 1) // cols
        sh = Image.new("RGB", (cols * (w + 8) + 8, rows * (h + 8) + 8), "#888888")
        dr = ImageDraw.Draw(sh)
        for i, t in enumerate(tiles):
            x, y = 8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 8)
            sh.paste(t, (x, y))
            dr.rectangle([x, y, x + 46, y + 40], fill="#C00000")
            dr.text((x + 14, y + 12), str(i + 1), fill="white")
        b = io.BytesIO()
        sh.save(b, "PNG")
        return b.getvalue(), len(tiles)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.library_query.sheet")
        return None


def pick(s: dict, cands: list[dict]) -> dict | None:
    """The candidate the model chooses by look from one contact sheet; None keeps the deterministic choice."""
    if len(cands) < 2:
        return cands[0] if cands else None
    got = sheet(cands)
    if not got:
        return None
    png, n = got
    from .review import image_part
    ans = _ask("You look at a numbered contact sheet of layouts for one slide and pick the one that looks best for this content: "
               "clear structure, balanced, easy to read. Reply with the number only; 0 if none is good.",
               f"Slide title: {s.get('title')}\nChoose 1-{n}, or 0.", [image_part(png)], 20)
    m = re.search(r"\d+", ans or "")
    k = int(m.group(0)) if m else 0
    return cands[k - 1] if 1 <= k <= n else None


def pick_for(s: dict, used: set, tried: set, n: int = 4) -> dict | None:
    """The slide drawn from the library by the two model choices, or None (the deterministic step then runs)."""
    from . import library_pick as LP
    got = LP.units_of(s)
    if not got:
        return None
    options = tuple(k for k in LP.FAMILY.get(got[0], (got[0],)) if k in VOCAB)
    look = ask_look(s, options) or got[0]
    cands = LP.choose(s, used | tried, kind=look, many=n)
    if not cands:
        return None
    chosen = pick(s, cands)
    if chosen:
        STATE.used[look] = STATE.used.get(look, 0) + 1
    return chosen
