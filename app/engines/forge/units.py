"""Units the request or a source gives, and figures that say something: what the slide writer adds is taken off.

p3 battery (r3 item 3): the user asked for a bridge "2024 revenue of 120 to 2025 revenue of 150: price +18, volume
+22, mix -6, FX -4", no unit. The slide writer labelled it "£m" round after round and the agent removed it by hand.
And the timeline slide (r3 item 5) showed "5 milestones" and "12 months" as big-number callouts: the request's own
words back, not figures. Both are fixed before anything is drawn, with no model call:

    log = drop_invented_units(slides, request, corpus)   # a currency or scale no source gives goes from the slide
    log = drop_filler_stats(slides, request)              # "5 milestones" restating "with 5 milestones" is no stat

A currency (£, $, EUR, USD ...) or a scale (m, bn, k ...) stays only when the request, an attached file or a fact
(research facts carry their source) uses it. Only a currency or scale is checked: words such as "users" or "%" are
left alone.
"""
from __future__ import annotations

import re

import threading

from .sizing import _CUR_WORDS

# ------------------------------------------------------------------ the user's own words
# The agent writes the engine's request in its own words ("Values are in millions. Add a footnote: Revenue bridge
# 2024 to 2025, GBP m" for a user who gave no unit). meshpool sends the user's own words of the chat along with a
# slides call (core: the private "_asked" argument; office_mcp_server appends them under this marker); the engine
# takes them off the request at its entry (engine.solve) and keeps them for this build's thread.
USER_MARK = "\n\n[[the user's own words]]\n"
USER_END = "\n[[end of the user's own words]]"
_LOCAL = threading.local()


def latest_first(messages: list) -> str:
    """The user's recent messages for the slides engine, newest first and labelled: a count, a look or a rule the user
    just gave wins over one from an earlier message wherever the engine reads the first match."""
    ms = [str(m or "").strip() for m in messages if str(m or "").strip()]
    if not ms:
        return ""
    out = "Latest message:\n" + ms[-1]
    if len(ms) > 1:
        out += "\n\nEarlier messages:\n" + "\n\n".join(reversed(ms[:-1]))
    return out[:6000]


def latest_of(words: str) -> str:
    """The user's latest message out of latest_first()'s text (all of it when it is not labelled)."""
    w = str(words or "")
    if not w.startswith("Latest message:\n"):
        return w
    return w[len("Latest message:\n"):].split("\n\nEarlier messages:\n", 1)[0]


_WORDS_LEAD = "The user's own words (they decide; follow every instruction in them):\n"
_REQUEST_LEAD = "\n\nThe assistant's request (notes; where it differs from the user's words, the user's words win):\n"


def lead_with_user_words(task: str, words: str) -> str:
    """The build's brief: the user's own words first, the agent's request after them as notes (owner, Dec 2026: "the
    prompt is the main driver and it kept ignoring it"; the engine had planned the deck from the agent's paraphrase
    alone and used the user's words only for units). Unchanged when there are no words or the request holds them."""
    w = str(words or "").strip()
    if not w or w in str(task or ""):
        return task
    return f"{_WORDS_LEAD}{w}{_REQUEST_LEAD}{language_rule(w)}{task}"


def language_rule(words: str) -> str:
    """The deck's language, said to every step: the one the user writes in, when that is told by its script (Arabic,
    Chinese, Russian ...) and they asked for no other. An Arabic message gave an English deck: the agent had written its
    request in English, "in English", and nothing in the build read the message for its language (24 Dec 2026)."""
    from meshpool_harness.replytext import language_asked
    lang = language_asked(re.sub(r"(?ms)^Attached files.*?$", " ", latest_of(words)))
    if not lang:
        return ""
    return (f"LANGUAGE: the user writes in {lang}, so the whole deck is in {lang}: every title, heading, label, table head, chart name, "
            "note and source line, and the words of status and type columns too. This holds even where the notes below are in English "
            "or say English: their titles are to be written in that language, not copied. Keep names, codes and figures as they are.\n")


def now_of(task: str, brief: bool = False) -> tuple[str, str]:
    """(the user's latest message, the agent's request) of a brief made by lead_with_user_words; ("", the task) for any
    other. The user's earlier messages are left out: what they asked was done, or is not asked again. So is the only
    message of a chat when it asks for a new deck (brief=True keeps it): the follow-up is then the agent's own, on the
    deck it just built, and "the last slide says who buys" was the brief."""
    t = str(task or "")
    if not t.startswith(_WORDS_LEAD):
        return "", t
    words, _, request = t[len(_WORDS_LEAD):].partition(_REQUEST_LEAD)
    said = latest_of(words)
    if not brief and words.startswith("Latest message:\n") and "\n\nEarlier messages:\n" not in words:
        from meshpool_harness.office_intent import styled_deliverable
        if styled_deliverable(said):
            said = ""
    return said, request


def with_user_words(request: str, words: str) -> str:
    w = str(words or "").strip()[:3000].replace("[[", "[ [")
    return f"{request}{USER_MARK}{w}{USER_END}" if w else request


def split_user_words(task: str) -> tuple[str, str]:
    """(the request without the user's words, the words). What follows the block (the chat's style rules, which
    office_jobs.start adds after it) stays in the request."""
    t = str(task or "")
    i = t.find(USER_MARK)
    if i < 0:
        return t, ""
    j = t.find(USER_END, i)
    if j < 0:
        return t[:i], t[i + len(USER_MARK):].strip()
    return t[:i] + t[j + len(USER_END):], t[i + len(USER_MARK):j].strip()


def set_user_words(words: str) -> None:
    _LOCAL.words = str(words or "")


def user_words() -> str:
    return getattr(_LOCAL, "words", "") or ""


_SYM = r"US\$|R\$|E£|[$€£₦₹¥₱]"
_CODES = r"USD|EUR|GBP|EGP|SAR|AED|NGN|KES|ZAR|INR|PKR|MAD|JPY|CNY|RMB|BRL|IDR|VND|PHP|GHS|QAR|KWD|CHF|CAD|AUD"
_SCALES = {"k": "K", "thousand": "K", "m": "M", "mn": "M", "mm": "M", "million": "M", "millions": "M", "b": "B",
           "bn": "B", "billion": "B", "billions": "B", "tn": "T", "trn": "T", "trillion": "T"}
_SC = r"tn|trn|trillions?|bn|billions?|mn|mm|millions?|thousand|[kKmMbB]"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_CUR_RX = re.compile(rf"(?<![A-Za-z])(?:{_SYM})|\b(?:{_CODES})\b")
# a scale fixed to a number ("30m", "1.2 bn", "120 million"), or standing as a unit after a comma or "in"
_SCALE_NUM = re.compile(rf"(?<![\w.])({_NUM})[ \u00a0]?({_SC})(?![A-Za-z0-9])")
_SCALE_UNIT = re.compile(rf"(?:(?<=,\s)|(?<=\bin\s)|(?<=\())(?:{_SYM}|(?:{_CODES})\s?)?({_SC})(?=\s*[).,;]|\s*$)")


def _cur(tok: str) -> str:
    t = tok.strip()
    return _CUR_WORDS.get(t.lower(), _CUR_WORDS.get(t, t.upper()))


def currencies(text: str) -> set[str]:
    return {_cur(m.group(0)) for m in _CUR_RX.finditer(str(text or ""))}


def scales(text: str) -> set[str]:
    t = str(text or "")
    out = {_SCALES[m.group(2).lower()] for m in _SCALE_NUM.finditer(t) if m.group(2).lower() in _SCALES}
    out |= {_SCALES[w.lower()] for w in re.findall(r"(?i)\b(thousands?|millions?|billions?|trillions?)\b", t)
            if w.lower().rstrip("s") in _SCALES or w.lower() in _SCALES}
    out |= {_SCALES[m.group(1).lower()] for m in re.finditer(rf"(?:{_SYM}|\b(?:{_CODES}))[ \u00a0]?(bn|mn|mm|m|k|tn)\b",
                                                             t, re.I) if m.group(1).lower() in _SCALES}   # "GBP m"
    return out


_SKIP = {"notes", "prov", "title_prov", "id", "node", "archetype", "layout", "look", "icon", "tags", "options",
         "section_icon", "_qa", "kind", "type", "source", "evidence", "storyline", "_design"}


def _walk(x, fn, key: str = ""):
    """Apply fn to every string a slide shows (not its notes, ids or source line); returns the new value."""
    if isinstance(x, dict):
        return {k: (v if k in _SKIP else _walk(v, fn, k)) for k, v in x.items()}
    if isinstance(x, list):
        return [_walk(v, fn, key) for v in x]
    if isinstance(x, str):
        return fn(x)
    return x


def _strip_currency(text: str, bad: set[str]) -> str:
    def cut(m):
        return "" if _cur(m.group(0)) in bad else m.group(0)
    t = _CUR_RX.sub(cut, text)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return re.sub(r"\s+([,.;)])", r"\1", t).strip() if t != text else text


def _strip_scale(text: str, bad: set[str]) -> str:
    def num(m):
        return m.group(1) if _SCALES.get(m.group(2).lower()) in bad else m.group(0)
    t = _SCALE_NUM.sub(num, text)

    def unit(m):
        return "" if _SCALES.get(m.group(1).lower()) in bad else m.group(0)
    t = _SCALE_UNIT.sub(unit, t)

    def seg(m):                                             # ", currency millions", " (in millions)"
        return "" if _SCALES.get(m.group(2).lower()) in bad else m.group(0)
    t = re.sub(r"(?i)(,\s*|\s*\(\s*)(?:in\s+|values?\s+in\s+)?(?:(?:local\s+)?currency\s+|"
               rf"(?:{_CODES})\s+)?(millions?|billions?|thousands?|trillions?)\s*\)?(?=\s*(?:[,.;]|$))", seg, t)
    t = re.sub(r",\s*(?:in\s*)?(?=[.;)]|$)", "", t)            # "Revenue bridge 2024 to 2025, " -> "... 2025"
    t = re.sub(r"\bin\s*(?=[.;)]|$)", "", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return re.sub(r"\s+([,.;)])", r"\1", t).strip() if t != text else text


def _shown(s: dict) -> str:
    parts = []
    _walk(s, lambda t: parts.append(t) or t)
    return "\n".join(parts)


_SOURCED = re.compile(r"https?://|\(Source:|\bSource:|\bsourced? from\b|\baccording to\b", re.I)


def _nums(text: str) -> set[float]:
    out = set()
    # "40,46,52,60,70" is five figures, "10,000" one (p3 battery)
    for m in re.finditer(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+(?![\d])|\d+)(?:\.\d+)?", str(text or "")):
        try:
            out.add(abs(float(m.group(0).replace(",", ""))))
        except ValueError:
            pass
    return out


def users_figures(s: dict, words: str) -> bool:
    """The slide charts the user's own figures: every value of its charts is a number the user wrote."""
    vals = {abs(float(v)) for c in _charts(s) for se in c.get("series") or [] if isinstance(se, dict)
            for v in se.get("values") or [] if isinstance(v, (int, float)) and not isinstance(v, bool) and v}
    given = _nums(words)
    return bool(vals) and bool(given) and vals <= given | {0.0}


def drop_invented_units(slides: list, request: str, corpus: str, words: str | None = None,
                        facts: list | None = None) -> list[str]:
    """Take a currency or a scale off each slide where neither the request nor the sources (corpus: the request with
    its files and the facts) use it. With the user's own words (words): a slide that charts the user's own figures
    keeps only a unit the user, an attached file or a sourced fact gives (the agent's request does not count: it
    wrote "GBP m" for a user who gave no unit). Returns what was taken off, per slide, for the build log."""
    have_cur, _have_sc = currencies(corpus) | currencies(request), scales(corpus) | scales(request)
    if words:
        files = corpus.split("\n--- ", 1)[1] if "\n--- " in corpus else ""
        own_cur = currencies(words) | currencies(files)     # the user's figures: their unit is the user's (or
        own_sc = scales(words) | scales(files)              # their file's); a web page cannot say what it is
    log = []
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        text = _shown(s)
        units = [str(c.get("unit") or "") for c in _charts(s)]
        on_slide_cur = currencies(text).union(*(currencies(u) for u in units))
        on_slide_sc = scales(text) | {_unit_scale(u) for u in units} - {None}
        mine = bool(words) and users_figures(s, words)
        bad_cur = on_slide_cur - (own_cur if mine else have_cur)
        # a scale is taken off only the user's own figures: elsewhere it may be a conversion the slide states
        # ("EGP 10.3tn at EGP 54.2 per US$"), and "10.3" would be a wrong number
        bad_sc = on_slide_sc - own_sc if mine else set()
        if not bad_cur and not bad_sc:
            continue
        new = _walk(s, lambda t: _strip_scale(_strip_currency(t, bad_cur), bad_sc) if (bad_cur or bad_sc) else t)
        s.clear()
        s.update(new)
        for c in _charts(s):
            u = str(c.get("unit") or "")
            u2 = _strip_scale(_strip_currency(u, bad_cur), bad_sc)
            if _unit_scale(u2) in bad_sc:
                u2 = ""
            if u2.strip(" ()") in ("", "in"):
                c.pop("unit", None)
            elif u2 != u:
                c["unit"] = u2
        what = sorted(bad_cur) + [{"K": "thousands", "M": "millions", "B": "billions", "T": "trillions"}[x]
                                  for x in sorted(bad_sc)]
        log.append(f"slide {n}: took off {', '.join(what)}: neither the request nor a source gives that unit")
        from .notes import qa
        qa(s, f"units taken off ({', '.join(what)}): the request and the sources give none")
    return log


def _unit_scale(unit: str) -> str | None:
    """The scale a chart's unit names: "£m" -> M, "USD bn" -> B, "m" -> M, "revenue units" -> None."""
    u = _CUR_RX.sub("", str(unit or "")).strip(" ()").lower()
    return _SCALES.get(u) if u in _SCALES and u not in ("b", "k") or u in ("m", "bn", "mn", "k") else None


def _charts(s: dict) -> list[dict]:
    out = [c for c in [s.get("chart")] + list(s.get("charts") or []) if isinstance(c, dict)]
    for p in s.get("parts") or []:
        if isinstance(p, dict) and p.get("type") == "chart":
            c = p.get("chart") if isinstance(p.get("chart"), dict) else p
            if isinstance(c, dict):
                out.append(c)
    return out


# ------------------------------------------------------------------ filler counts
# The structure of the request, said back: "5 milestones" for "a timeline with 5 milestones", "12 months" for "a
# 12-month launch", "4 founders" for "a 4-person founding team". As a big number such a count is not a finding.
_STRUCT = (r"milestones?|months?|weeks?|days?|quarters?|years?|phases?|stages?|steps?|workstreams?|waves?|sprints?|"
           r"gates?|slides?|sections?|pillars?|people|persons?|founders?|members?|segments?|regions?|markets?|"
           r"players?|options?|initiatives?|priorities|levers?|themes?|areas?|tiers?|bands?|rows?|columns?")
_COUNT = re.compile(r"^\s*(\d{1,3})\s*$")
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12}


def _stem(w: str) -> str:
    w = w.lower()
    return "person" if w in ("people", "persons") else "priority" if w == "priorities" else w.rstrip("s")


def request_counts(request: str) -> set[tuple[int, str]]:
    """(N, noun) for every count of a structure the request names: "5 milestones", "12-month", "a 4-person team",
    "five phases"."""
    t = str(request or "")
    out = set()
    num = r"(\d{1,3}|" + "|".join(_WORDS) + r")"
    for m in re.finditer(num + r"[\s-]+(?:\w+[\s-]+)?(" + _STRUCT + r")\b", t, re.I):
        n = m.group(1).lower()
        out.add((int(n) if n.isdigit() else _WORDS[n], _stem(m.group(2))))
    return out


def _filler(item, asked: set) -> bool:
    if not isinstance(item, dict):
        return False
    m = _COUNT.match(str(item.get("value") or ""))
    if not m:
        return False
    lab = re.sub(r"\*\*", "", str(item.get("label") or item.get("text") or "")).strip()
    w = re.match(r"\s*(?:\w+\s+){0,2}?(" + _STRUCT + r")\b", lab, re.I)
    return bool(w) and (int(m.group(1)), _stem(w.group(1))) in asked


def drop_filler_stats(slides: list, request: str) -> list[str]:
    """Take big-number callouts that only restate a count of the request off the slides (a stats part, or a slide's
    own stats or KPI tiles). A stats part left with no item goes."""
    asked = request_counts(request)
    if not asked:
        return []
    log = []
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        cut = []
        for holder, key in [(p, "items") for p in s.get("parts") or [] if isinstance(p, dict)
                            and p.get("type") == "stats"] + [(s, k) for k in ("stats", "kpis", "tiles")
                                                             if isinstance(s.get(k), list)]:
            items = holder.get(key) or []
            keep = [it for it in items if not _filler(it, asked)]
            if len(keep) != len(items):
                cut += [f"{it.get('value')} {it.get('label')}" for it in items if _filler(it, asked)]
                holder[key] = keep
        if isinstance(s.get("parts"), list):
            before = len(s["parts"])
            s["parts"] = [p for p in s["parts"] if not (isinstance(p, dict) and p.get("type") == "stats"
                                                       and not p.get("items"))]
            if len(s["parts"]) != before and s.get("layout"):
                s.pop("layout", None)                  # one part fewer: the layout is chosen again by count
        if cut:
            log.append(f"slide {n}: dropped callouts that only restate the request: {'; '.join(cut)}")
            from .notes import qa
            qa(s, "callouts that only restate the request were dropped: " + "; ".join(cut))
    return log
