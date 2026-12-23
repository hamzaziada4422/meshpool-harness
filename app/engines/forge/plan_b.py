"""The deck's plan, and a page, when the model's own answer never came.

0.0.52: a deck of ten slides ran for 19 minutes and ended with no file at all: the model spent every reply limit of the
storyline step thinking and wrote nothing, and that one step ended the whole build. The request itself had named all
ten slides. So the storyline is asked for in full, then with a short request a model answers at once, and then it is
made here from the request's own outline (or the deck's frame) and the facts. The same for a page: one the model never
wrote states its point with the facts that belong to it, instead of a dark title page. No model call, nothing invented."""
from __future__ import annotations

import re

_NUMBERED = re.compile(r"(?im)^[ \t]*(?:[-*][ \t]*)?(?:slide|page)?[ \t]*(\d{1,2})[ \t]*[-\u2013\u2014:.)][ \t]*(\S.+)$")
_LISTED = re.compile(r"(?i)\b(?:storyline|outline|slides?|structure|contents?|sections?|cover(?:ing)?|includ\w+|topics?)\b"
                     r"[^:\n]{0,80}:[ \t]*([^\n]+)")
_COVER = re.compile(r"(?i)^\W*(?:cover|title)(?:\s+(?:slide|page))?\b")
_SUMMARY = re.compile(r"(?i)\b(?:executive|exec|management)?\s*summary\b|\bat a glance\b|\bkey takeaways\b")
_CLOSING = re.compile(r"(?i)\b(?:next steps?|closing|conclusion|call to action)\b")
_WORD = re.compile(r"[a-z]{4,}")
_STOP = {"slide", "page", "with", "that", "this", "from", "their", "about", "deck", "into", "over", "show", "what", "when",
         "which", "they", "have", "each", "more", "than", "three", "five", "four", "column", "diagram", "chart", "table"}
SHORT_SYS = """Plan a slide deck. Answer at once with the JSON only; do not deliberate. Return {"slides": [{"node": "1.1",
"section": "one-line claim", "section_no": "1", "title": "a full sentence that states the slide's conclusion, with its number
when a fact gives one", "archetype": one of cover, executive_summary, bar_takeaway, column_trend, line_trend,
stacked_composition, exhibit_argument, table_focus, text_matrix, grid, argument_only, closing, "evidence": [fact ids],
"needs": "what the slide must show"}]}. """


def _request(brief: str) -> str:
    return (brief or "").split("\n--- ", 1)[0]


def topics(brief: str) -> list[str]:
    """The slides the request names, in order: its numbered lines, or the list after "storyline:"; [] when it names none."""
    req, best, run = _request(brief), [], []
    for m in _NUMBERED.finditer(req):
        k = int(m.group(1))
        if k == 1:
            run = []
        if k == len(run) + 1:
            run.append(m.group(2).strip())
            best = run if len(run) > len(best) else best
    if len(best) >= 3:
        return [_clip(t) for t in best]
    for m in _LISTED.finditer(req):
        t = re.split(r"(?<=[a-z0-9)])\.\s", m.group(1), 1)[0]
        parts = [p.strip(" .") for p in re.split(r";\s*(?:and\s+)?" if t.count(";") >= 2 else r",\s*(?:and\s+)?", t)]
        parts = [p for p in parts if p]
        if len(parts) >= 3 and len(parts) > len(best) and max(len(p.split()) for p in parts) <= 40:
            best = parts
    return [_clip(t) for t in best] if len(best) >= 3 else []


def _clip(t: str) -> str:
    t = re.sub(r"[*_`#]+", "", str(t)).strip(" -:;,.")
    return t[:1].upper() + t[1:240]


def _title(topic: str) -> str:
    """The topic's own words up to its first detail: "Global water inventory: how much is where" keeps its first half."""
    t = re.split(r":\s|\s[\u2013\u2014-]\s|\s\(|\.\s", topic, 1)[0].strip(" ,;")
    words = t.split()
    return " ".join(words[:14]) if words else topic[:80]


def _words(t: str) -> set[str]:
    return {w[:6] for w in _WORD.findall(str(t).lower()) if w not in _STOP}


def _evidence(topic: str, facts: list, used: dict) -> list[str]:
    want = _words(topic)
    rows = sorted(((len(want & _words(f.get("text"))), -used.get(f["id"], 0), -i, f["id"])
                   for i, f in enumerate(facts) if isinstance(f, dict) and f.get("id")), reverse=True)
    got = [r[3] for r in rows if r[0] > 0][:6]
    for g in got:
        used[g] = used.get(g, 0) + 1
    return got


def deck_name(brief: str) -> str:
    req = " ".join(_request(brief).split())
    m = re.search(r"(?i)\b(?:about|on|regarding|for|of)\s+(?:the\s+|our\s+)?([^.,;:\n]{3,70}?)(?=\s+(?:please|with|in a|in the "
                  r"style|for|using|that|so)\b|[.,;:\n]|$)", req)
    t = (m.group(1) if m else req[:60]).strip()
    return t[:1].upper() + t[1:]


def plan(brief: str, n: int, frame: dict | None, facts: list, cover: bool = True, closing: bool = False,
         at_most: bool = False) -> dict:
    """The storyline from the request alone: exactly n slides (at most n when nobody gave the number), each with its topic, the facts that belong to it and the
    order to its writer to turn the topic into a full-sentence conclusion."""
    named = topics(brief)
    beats = named or [str(b) for b in (frame or {}).get("skeleton") or []]
    if beats and _COVER.search(beats[0]):
        head, beats, cover = beats[0], beats[1:], True
    else:
        head = ""
    room = max(1, n - (1 if cover else 0))
    if len(beats) > room:                                  # more than fit: the last one stays, the middle ones give way
        beats = beats[: room - 1] + beats[-1:]
    if len(beats) < room and not at_most:                  # each further slide has a fact of its own to state, and only when
        told = [_sentence(f.get("text")) for f in facts if isinstance(f, dict) and not f.get("agent_asserted")]   # those run
        spare = [t for t in dict.fromkeys(told) if len(t.split()) >= 4 and not any(t in b for b in beats)]        # out a part
        while len(beats) < room:
            beats.insert(max(1, len(beats) - 1), spare.pop(0) if spare else f"More on {deck_name(brief)}, part {len(beats)}")
    sub = head.split(":", 1)[1].strip(" .\"'\u201c\u201d") if ":" in head else ""
    slides, used = [], {}
    if cover:
        slides.append({"node": "0", "section": "", "title": sub or deck_name(brief), "archetype": "cover", "evidence": [],
                       "needs": "cover: deck title, subtitle, date"})
    for i, t in enumerate(beats, 1):
        last = i == len(beats)
        arch = ("executive_summary" if _SUMMARY.search(t) else "closing" if last and (closing or _CLOSING.search(t))
                else "argument_only")
        slides.append({"node": f"1.{i}", "section": _title(t), "section_no": str(i), "title": _title(t), "archetype": arch,
                       "evidence": _evidence(t, facts, used),
                       "needs": f"{t}. The title above only names the topic: write it as a full sentence that states the "
                                "slide's conclusion. Pick the archetype that shows it best (a chart or a table when the "
                                "facts hold three or more figures in one unit)."})
    return {"slides": slides, "from_request": True}


def short_request(brief: str, n: int, frame_txt: str, facts: list, opening: str, closing: str) -> tuple[str, str]:
    """The storyline asked for with a tenth of the words: what a model that thought itself out of room can answer."""
    named = topics(brief)
    user = (f"Exactly {n} slides: {opening}{closing}\n"
            + ("The slides, in this order:\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(named, 1)) + "\n" if named
               else frame_txt[:2500] + "\n")
            + f"\nThe request:\n{_request(brief)[:4000]}\n\nFacts (cite by id):\n"
            + "\n".join(f"{f['id']}: {str(f.get('text'))[:260]}" for f in facts[:60]))
    return SHORT_SYS, user


def page(x: dict, facts: list) -> dict:
    """A page the model never wrote: its planned point, with the facts that prove it as its lines. {} when there is
    nothing to say beyond the title (the page is then named in the reply, as before)."""
    by = {f.get("id"): f for f in facts if isinstance(f, dict)}
    ids = [i for i in x.get("evidence") or [] if i in by] or _evidence(f"{x.get('title')} {x.get('needs')}", facts, {})
    lines = [{"text": _sentence(by[i].get("text")), "prov": [i]} for i in ids[:5]]
    if not lines:
        lines = [{"text": _sentence(re.sub(r"\s*\(?\bF\d+\b\)?", "", str(d)))} for d in x.get("dashes") or [] if str(d).strip()][:5]
    if not lines:
        return {}
    return {"node": x.get("node"), "section": x.get("section"), "section_no": x.get("section_no"),
            "archetype": "argument_only", "title": x.get("title") or "", "blocks": [{"text": "", "bullets": lines}]}


def _sentence(t) -> str:
    t = re.sub(r"\s*\(?https?://\S+\)?", "", " ".join(str(t or "").split()))
    s = re.split(r"(?<=[.!?])\s+(?=[A-Z])", t, 1)[0]
    w = s.split()
    return s if len(w) <= 28 else " ".join(w[:28]).rstrip(",;:") + "."
