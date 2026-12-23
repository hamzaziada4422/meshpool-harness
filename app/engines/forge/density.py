"""Deck density modes: one deck is either presented, read, or something in between.

    present   presenter-led: one message per slide, the title carries the point, one big exhibit and at most ~3 short
              bullets (~40 body words), larger type; the detail goes to the speaker notes.
    balanced  the default: lighter than a send-ahead (~60-110 body words, at most 4-5 bullets, body 12-14 pt).
    read      the dense send-ahead deliverable: full sentences, footnotes, dense tables and matrices.

detect() reads the mode from a request (and an explicit "density" option); condense() is the renderer's safety net:
it trims a slide the content model wrote too densely for its mode and moves what it cuts into the speaker notes, so
nothing is lost and nothing is invented. Type scales per mode live here too (applied by render.py)."""
from __future__ import annotations

import copy
import re

MODES = ("present", "balanced", "read")
DEFAULT = "read"   # McKinsey rule (Hamza, 8 Dec 2026): slides are read, not presented: dense, full of text, data and charts

# ------------------------------------------------------------------ detection
_EXPLICIT = re.compile(r"""(?ix)["']?density["']?\s*[:=]\s*["']?(present|presenting|presentation|balanced|read|reading)\b
                           |--density[ =](present|balanced|read)\b
                           |\b(present|balanced|read)\s+(?:density|mode)\b""")
_STRONG_PRESENT = re.compile(r"(?i)\bfor present(?:ing|ation)\b|\bto present\b|\bpresenter[- ]led\b|\bkeynote\b|"
                             r"\btalk[- ]track\b|\bon stage\b|\bspeaker notes\b|\bpresent(?:ed)? live\b|\bpitch(?: deck)?\b|"
                             r"\bnot (?:too |so |as )?(?:dense|busy|wordy)\b|\b(?:less|too) (?:dense|busy|wordy)\b|"
                             r"\bfewer words\b|\bpresentable\b")
_WEAK_PRESENT = re.compile(r"(?i)\bpresentation\b|\bvisual(?:ly)?\b|\bpresent\b|\bclean\b|\bminimal(?:ist)?\b|"
                           r"\bsimple\b|\bpresenting\b")
_STRONG_READ = re.compile(r"(?i)\bsend[- ]ahead\b|\bpre[- ]?read\b|\bread[- ]ahead\b|\bleave[- ]behind\b|"
                          r"\bdeliverable\b|\breading deck\b|\bto be read\b|\bfor reading\b|\bread on (?:its|their) own\b|"
                          r"\bstand[- ]?alone\b|\bcontent[- ]heavy\b|\btext[- ]heavy\b|\bdocument[- ]style\b")
_WEAK_READ = re.compile(r"(?i)\bdetailed\b|\b(?<!too )(?<!less )(?<!not )dense\b|\bin[- ]depth\b|\bcomprehensive\b|"
                        r"\bexhaustive\b|\bread\b(?! the\b| this\b| it\b| through\b| from\b| in\b| my\b| our\b| attached\b)")


def normalize(value) -> str | None:
    v = str(value or "").strip().lower()
    return {"present": "present", "presenting": "present", "presentation": "present", "balanced": "balanced",
            "default": "balanced", "read": "read", "reading": "read", "dense": "read"}.get(v)


def detect(text: str, option=None) -> str:
    """The deck's density mode: an explicit option wins, then an explicit 'density: x' in the request, then the
    request's wording (strong phrases outweigh weak ones), else balanced."""
    if normalize(option):
        return normalize(option)
    t = text or ""
    m = _EXPLICIT.search(t)
    if m:
        got = normalize(next(g for g in m.groups() if g))
        if got:
            return got
    present = 2 * len(_STRONG_PRESENT.findall(t)) + len(_WEAK_PRESENT.findall(t))
    read = 2 * len(_STRONG_READ.findall(t)) + len(_WEAK_READ.findall(t))
    if present > read:
        return "present"
    if read > present:
        return "read"
    return DEFAULT


# ------------------------------------------------------------------ type scale (pt), on top of render.T/DENSE/ARGUMENT
SCALES = {
    "read": {"T": {}, "DENSE": {}, "ARGUMENT": {}, "bump": 0},
    "balanced": {"T": {"body": 14, "lead": 14, "cell": 14, "head": 16, "label": 13},   # house style: 14 pt body
                 "DENSE": {"cell": 13, "lead": 14, "head": 16, "label": 13},
                 "ARGUMENT": {"intro": 16, "bullet": 14, "callout": 14}, "bump": 1},
    "present": {"T": {"body": 16, "lead": 18, "cell": 16, "head": 18, "label": 14, "num": 28},
                "DENSE": {"cell": 14, "lead": 16, "head": 16, "num": 24, "label": 14},
                "ARGUMENT": {"intro": 18, "bullet": 16, "callout": 16, "exhibit": 18, "unit": 13}, "bump": 4},
}

# ------------------------------------------------------------------ limits the renderer enforces (content beyond goes to notes)
LIMITS = {
    "read": None,
    "balanced": {"bullets": 4, "cell_bullets": 1, "block_bullets": 2, "blocks": 3, "callout": 3, "rows": 5,
                 "table_rows": 12, "steps": 5, "milestones": 2, "parts": 4, "footnotes": 3, "words": 20,
                 "part_bullets": 4, "quadrant_items": 3, "stats": 4},
    "present": {"bullets": 3, "cell_bullets": 0, "block_bullets": 1, "blocks": 3, "callout": 2, "rows": 4,
                "table_rows": 6, "steps": 4, "milestones": 0, "parts": 3, "footnotes": 1, "words": 12,
                "part_bullets": 3, "quadrant_items": 2, "stats": 4},
}
EXHIBIT_PARTS = {"chart", "table", "image", "stats", "process", "timeline", "matrix2x2", "harvey", "shift", "evidence",
                 "label_rows", "kpi_tiles", "chevrons", "badge_list", "benchmark_cards", "impact_flow", "insights", "statement", "qa"}


def _plain(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", str(t or "")).strip()


def _balance(t: str) -> str:
    t = t.rstrip(" ,;:–—-")
    while t.count("(") > t.count(")"):                  # never leave a bracket open: the aside goes whole
        t = t[:t.rfind("(")].rstrip(" ,;:–—-")
    if t.count("**") % 2:
        t += "**"
    return t


_LEAD_IN = re.compile(r"^\W*(on|in|at|for|with|by|from|to|after|before|despite|unlike|like|compared|versus|vs|"
                      r"if|when|while|although|though|because|since|as|under|over|across|including|excluding)\b",
                      re.I)


_NEEDS_NEXT = re.compile(r"\b(?:sits?|sitting|lies|lie|rests?|deals?|dealt|comes?|came|goes|went|stays?|remains?|ends?|"
                         r"ended|starts?|started|begins?|began|agrees?|agreed|competes?|fits?|complies|aligns?|"
                         r"partners?|merges?|merged|combines?|combined|works?|worked|serves?|served|acts?|acted|"
                         r"counts?|counted|qualif(?:y|ies|ied)|ranks?|ranked|trades?|traded|and|or|but)\s*$", re.I)


def _is_clause(head: str) -> bool:
    """A cut must leave a sentence that stands alone: not a lead-in phrase ('On EV per live GW') and with a verb."""
    from engines.forge.validate_pptx import _has_verb
    plain = _plain(head)
    return not _LEAD_IN.match(plain) and _has_verb(plain)


_COMPARES = re.compile(r"(?i)(?:against|versus|vs\.?|compared (?:with|to)|up from|down from|from|than|but|yet|not|although|though|unless|"
                       r"except|only|instead of|rather than|still|up \d|down \d|or)\b|(?:\u0645\u0642\u0627\u0628\u0644|\u0645\u0642\u0627\u0631\u0646\u0629|\u0628\u062f\u0644\u0627|\u0644\u0643\u0646|\u0628\u0639\u062f \u0623\u0646)")


def headline(text: str, max_words: int) -> str:
    """The lead clause of a bullet: the text before its first ';', dash, colon or comma once that clause has at least
    four words; a long sentence with no clean break is cut at a word boundary. Never adds words."""
    t = str(text or "").strip()
    if len(_plain(t).split()) <= max_words:
        return t
    spare = None
    for sep in (r"(?<=[.!?])\s+(?=[A-Z£$€\d])", r";\s", r"\s[–—]\s", r"\s-\s", r":\s", r",\s",
                r"\s(?:because|as|while|which|after|since|with)\s"):
        for m in re.finditer(sep, t):
            head = t[:m.start()]
            if _COMPARES.match(t[m.end():]) or _COMPARES.match(m.group(0).strip()):
                continue                                  # "58%, against 80% in the best region": half a comparison
            if head.count("(") > head.count(")"):         # a break inside a bracketed aside is not a clause end
                continue
            if re.search(r"[.!?]\s+\S", head):           # a cut after a full sentence keeps that sentence, never
                break                                     # a fragment of the next ("... £5.4M. Franchise": c4)
            k = len(_plain(head).split())
            if _NEEDS_NEXT.search(head) and re.match(r"\s(?:with|as)\s", m.group(0)):
                continue                                  # "one-off and sits | with the buyer": the verb needs it
            if re.search(r"\d", _plain(t)) and not re.search(r"\d", _plain(head)) and k < max_words:
                if 4 <= k and _is_clause(head) and spare is None:
                    spare = head                          # a whole clause without the figure beats a cut-off line
                continue                                  # a cut keeps a figure: "the real risk: 35% of AUM"
            if 4 <= k <= max_words and _is_clause(head):
                return _balance(head)
            if k > max_words:
                break
    words = t.split()
    if len(words) <= max_words + 5:                     # one sentence with no clean break: keep it whole
        return t
    if spare:                                           # "... the only one the plan controls" over "... 35% of AUM…"
        return _balance(spare)
    if len(words) <= 2 * max_words:                     # still whole: a cut one read "records that these coffee…" on a
        return t                                        # timeline with room for all 21 words (0.0.36 gate); the layout
    #                                                     fits a whole sentence or moves it to the notes
    return _balance(" ".join(words[:max_words])) + "…"


class _Notes:
    def __init__(self):
        self.lines: list[str] = []

    def add(self, text):
        t = _plain(text) if isinstance(text, str) else _plain(_txt(text))
        if t and t not in self.lines:
            self.lines.append(t)


def _txt(v) -> str:
    if isinstance(v, dict):
        return str(v.get("text") or v.get("lead") or v.get("title") or v.get("label") or v.get("action") or "")
    return "" if v is None else str(v)


def _short(item, lim, notes: _Notes):
    """A bullet ({"text"} or str) cut to its headline; the full text goes to the notes when cut."""
    if isinstance(item, dict):
        t = item.get("text")
        if not isinstance(t, str):
            return item
        h = headline(t, lim["words"])
        if h != t:
            notes.add(t)
        return dict(item, text=h)
    h = headline(str(item), lim["words"])
    if h != str(item):
        notes.add(str(item))
    return h


def _cap(items, k, notes: _Notes):
    items = list(items or [])
    for it in items[k:]:
        notes.add(it)
    return items[:k]


def _bullets(items, k, lim, notes):
    return [_short(b, lim, notes) for b in _cap(items, k, notes)]


def _matrix_as_grid(s: dict, lim: dict, notes: _Notes) -> dict:
    """A dense challenge matrix, for presenting: one short part per row (label, the today lead, the outlook lead);
    the evidence bullets go to the notes."""
    rows = [r for r in s.get("rows") or [] if isinstance(r, dict)]
    cols = (s.get("columns") or ["", "", ""]) + ["", "", ""]
    keep = rows[:4]
    for r in rows[4:]:
        notes.add(_plain(r.get("label")) + ": " + " / ".join(_plain(_txt(c)) for c in r.get("cells") or []))
    parts = []
    for r in keep:
        cells = [c if isinstance(c, dict) else {"lead": str(c)} for c in (r.get("cells") or [])] + [{}, {}]
        for c in cells[:2]:
            for b in c.get("bullets") or []:
                notes.add(b)
        bl = []
        b_lead = cells[1].get("lead")
        if b_lead:
            tag = re.sub(r"^[A-Z]\s*[-–—]\s*", "", _plain(cols[2]))
            bl.append({"text": (f"**{tag}:** " if tag else "") + headline(b_lead, lim["words"]),
                       "prov": cells[1].get("prov")})
        parts.append({"type": "text", "heading": _plain(r.get("label")),
                      "lead": headline(cells[0].get("lead") or "", lim["words"]), "prov": cells[0].get("prov"),
                      "bullets": bl})
    out = {k: v for k, v in s.items() if k not in ("rows", "columns")}
    out.update(archetype="grid", layout={1: "full", 2: "halves", 3: "thirds", 4: "quarters"}[max(1, len(parts))],
               look=s.get("look") or "bold", parts=parts, _condensed=True)   # bold header bars mark each row
    return out


def _part(p: dict, lim: dict, notes: _Notes) -> dict:
    p = dict(p)
    t = p.get("type")
    if t in ("text", "callout"):
        if isinstance(p.get("text"), str) and p.get("bullets"):
            notes.add(p["text"])
            p.pop("text")
        elif isinstance(p.get("text"), str):
            h = headline(p["text"], lim["words"] + 6)
            if h != p["text"]:
                notes.add(p["text"])
                p["text"] = h
        k = lim["callout"] if t == "callout" else lim["part_bullets"]
        p["bullets"] = _bullets(p.get("bullets"), k, lim, notes)
        if isinstance(p.get("lead"), str):
            p["lead"] = _short(p["lead"], dict(lim, words=lim["words"] + 4), notes)
    elif t == "process":
        steps = _cap(p.get("steps"), 8, notes)           # every step, or it is not the process (a page holds eight)
        p["steps"] = [dict(st, text=_short(st["text"], lim, notes)) if isinstance(st, dict) and st.get("text") else st
                      for st in steps]
    elif t == "timeline":
        ms = _cap(p.get("milestones") or p.get("items"), 6, notes)
        p["milestones"] = [dict(m, text=_short(m["text"], lim, notes)) if isinstance(m, dict) and m.get("text") else m
                           for m in ms]
        p.pop("items", None)
    elif t == "matrix2x2":
        p["quadrants"] = [dict(q, items=_bullets(q.get("items"), lim["quadrant_items"], lim, notes))
                          if isinstance(q, dict) else q for q in p.get("quadrants") or []]
    elif t == "stats":
        p["items"] = _cap(p.get("items"), lim["stats"], notes)
    elif t == "table":
        tb = p.get("table") if isinstance(p.get("table"), dict) else None
        if tb:
            p["table"] = _table(tb, lim["table_rows"], notes)
    elif t == "harvey":
        p["rows"] = _cap(p.get("rows"), lim["table_rows"], notes)
    # a quote is never cut: half of what someone said is not what they said
    return p


def _table(t: dict, k: int, notes: _Notes) -> dict:
    rows = list(t.get("rows") or [])
    if len(rows) <= k or t.get("keep_table"):          # a computed table (sensitivity grid, statements) stays whole
        return t
    from .table_check import has_total
    if has_total(t):                                   # a total needs every row it adds up (P38): the renderer
        return t                                       # continues a long table on the next slide instead
    hl = [i for i in t.get("highlight_rows") or [] if isinstance(i, int) and i < len(rows)]
    it = [i for i in t.get("italic_rows") or [] if isinstance(i, int) and i < len(rows)]
    last = [len(rows) - 1] if t.get("total_row") else []
    keep = sorted(set(hl + last + it[:1]))
    for i in range(len(rows)):
        if len(keep) >= k:
            break
        if i not in keep:
            keep = sorted(set(keep) | {i})
    for i, r in enumerate(rows):
        if i not in keep:
            notes.add(" | ".join(_plain(c) for c in (r if isinstance(r, list) else [r])))
    idx = {old: new for new, old in enumerate(keep)}
    out = dict(t, rows=[rows[i] for i in keep], highlight_rows=[idx[i] for i in hl if i in idx],
               italic_rows=[idx[i] for i in it if i in idx])
    if isinstance(t.get("heat"), dict):                 # heat values follow the rows they shade
        out["heat"] = {c: [v[i] for i in keep if i < len(v)] if isinstance(v, list) else v for c, v in t["heat"].items()}
    return out


def condense(s: dict, mode: str) -> dict:
    """The slide trimmed to the mode's limits; everything cut goes to the speaker notes under a 'Detail for the
    presenter' heading. 'read' (and covers, dividers) come back unchanged."""
    lim = LIMITS.get(mode)
    a = s.get("archetype")
    if not lim or a in ("cover", "section_divider", "agenda", "appendix_divider", "end") or s.get("_cont"):
        return s
    s = copy.deepcopy(s)
    notes = _Notes()
    if a in ("challenge_matrix", "text_matrix") and mode == "present":
        s = _matrix_as_grid(s, lim, notes)
        a = "grid"
    if isinstance(s.get("bullets"), list):
        s["bullets"] = _bullets(s["bullets"], lim["bullets"], lim, notes)
    if a in ("challenge_matrix", "text_matrix"):
        rows = _cap(s.get("rows"), lim["rows"], notes)
        for r in rows:
            if isinstance(r, dict):
                r["cells"] = [dict(c, bullets=_bullets(c.get("bullets"), lim["cell_bullets"], lim, notes))
                              if isinstance(c, dict) else c for c in r.get("cells") or []]
        s["rows"] = rows
    arg = a == "exhibit_argument" and mode == "present"     # two short points and one so-what beside the exhibit
    if isinstance(s.get("blocks"), list):
        four_short = (a == "exhibit_argument" and not arg and len(s["blocks"]) == 4 and all(
            isinstance(b, dict) and not b.get("bullets") and len(str(b.get("text") or "").split()) <= 14
            for b in s["blocks"]))                       # four one-line points: drawn as a 2x2 of boxes
        asks = a == "argument_only" and len(s["blocks"]) >= 2 and all(      # questions: each stays, with its answer
            isinstance(b, dict) and re.search(r"[?\u061f]\W*$", str(b.get("text") or "")) for b in s["blocks"])
        if asks:                                           # (text_pages.py says what a page cannot hold)
            return s
        blocks = _cap(s["blocks"], 2 if arg else 4 if four_short else lim["blocks"], notes)
        nb = lim["block_bullets"] if a == "exhibit_argument" else lim["bullets"]
        out = []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            b = dict(b)
            if isinstance(b.get("text"), str) and mode == "present" and not (a == "argument_only" and len(blocks) == 1):
                b["text"] = _short(b["text"], dict(lim, words=lim["words"] + 6), notes)     # (one statement is said whole)
            b["bullets"] = _bullets(b.get("bullets"), nb, lim, notes)
            out.append(b)
        s["blocks"] = out
    co = s.get("callout")
    if isinstance(co, dict) and isinstance(co.get("bullets"), list):
        s["callout"] = dict(co, bullets=_bullets(co["bullets"], 1 if arg else lim["callout"], lim, notes))
    if a in ("table_focus", "table_highlight") and isinstance(s.get("table"), dict):
        s["table"] = _table(s["table"], lim["table_rows"], notes)
        if mode == "present":                              # the mode's type scale sets the table size
            s["table"] = {k: v for k, v in s["table"].items() if k != "size"}
    if a in ("closing", "next_steps"):
        steps = _cap(s.get("steps"), lim["steps"], notes)
        out = []
        for st in steps:
            if not isinstance(st, dict):
                out.append(st)
                continue
            st = dict(st)
            if isinstance(st.get("detail"), str):
                st["detail"] = _short(st["detail"], dict(lim, words=lim["words"] + 6), notes)
            ms = st.get("milestones") or []
            for m in ms[lim["milestones"]:]:
                notes.add(f"{_plain(st.get('action'))}: {_txt(m)}")
            st["milestones"] = ms[:lim["milestones"]]
            out.append(st)
        s["steps"] = out
    if a == "grid" and isinstance(s.get("parts"), list):
        parts = [p for p in s["parts"] if isinstance(p, dict)]
        k = lim["parts"]
        if mode == "present" and all(p.get("type") in ("text", "callout", "quote", "stats") for p in parts):
            k = 4                                          # a grid of short cards may keep four
        for p in parts[k:]:
            from .notes import prose                   # plain words, never the part's JSON (prov ids and all)
            notes.add(prose(p)[:400])
        if mode == "present" and len(parts[:k]) >= 3:     # three or four parts: two bullets each
            lim = dict(lim, part_bullets=2)
        s["parts"] = [_part(p, lim, notes) for p in parts[:k]]
    fn = s.get("footnotes")
    if isinstance(fn, list) and len(fn) > lim["footnotes"]:
        for f in fn[lim["footnotes"]:]:
            notes.add(str(f))
        s["footnotes"] = fn[:lim["footnotes"]]
        s = _drop_markers(s, lim["footnotes"])
    _word_budget(s, mode, a, notes)
    if notes.lines:                                    # plain presenter notes, no label (notes.py)
        from .notes import moved
        moved(s, notes.lines)
    return s


SKIP = {"title", "title_prov", "subtitle", "subtitle_prov", "source", "footnotes", "notes", "id", "node", "archetype",
        "chart", "table", "calcs", "options", "tags", "section", "section_icon", "prov", "date", "layout", "look",
        "type", "kind", "design", "_cont", "highlight_categories"}
WHOLE = {"quote", "statement", "qa"}      # parts whose words are never shortened (what someone said, an answer)
KEEP = {"action", "claim", "lead", "label", "heading", "takeaway", "decision", "title_right",   # the argument's
        "owner", "timing"}                                                                         # spine, counted


def _word_budget(s: dict, mode: str, arch: str, notes: _Notes) -> None:
    """P10 holds a slide to a number of body words; the field limits above do not add up to it. While the slide is
    over 85% of its cap (the page adds numerals and labels), the longest supporting line (evidence, detail, milestone, bullet) is cut to its headline and
    the full text goes to the notes; titles, claims, actions and takeaways are never cut."""
    try:
        from .common import load_rules
        from .validate_pptx import density_caps
        D = density_caps(load_rules()["pptx"], mode)
    except Exception:  # noqa: BLE001 - no rules, no budget
        return
    share = 0.92                                             # of the cap: the page adds numerals and labels
    target = int(share * (D.get("by_archetype") or {}).get(arch, D["max_body_words"]))
    words = lambda t: len(_plain(t).split())                # noqa: E731

    def slots_of(v, parent=None, key=None, trim=True, out=None):
        out = [] if out is None else out
        if isinstance(v, str):
            if parent is not None:
                out.append((parent, key, trim))
        elif isinstance(v, dict):
            trim = trim and v.get("type") not in WHOLE
            for k, x in v.items():
                if k not in SKIP and not str(k).startswith("_") and k != "alternatives":   # _qa, _viz: never on
                    slots_of(x, v, k, trim and k not in KEEP, out)                        # the page, never counted
        elif isinstance(v, list):
            for i, x in enumerate(v):
                slots_of(x, v, i, trim, out)
        return out

    w = 16
    for _ in range(60):
        slots = slots_of(s)
        if sum(words(par[k]) for par, k, _ in slots) <= target or w < 6:
            return
        cand = [(words(par[k]), par, k) for par, k, tr in slots if tr and words(par[k]) > w]
        if not cand:
            w -= 2
            continue
        n0, par, k = max(cand, key=lambda c: c[0])
        short = headline(par[k], w)
        if not short.endswith("\u2026") and words(short) < n0:
            notes.add(_plain(par[k]))                      # a clean headline: keep it, the rest goes to the notes
            par[k] = short
            continue
        bullet = isinstance(par, list) or not (set(par) - {"text", "prov", "bold"})   # a bare line, not a point
        holder, idx = _holder(s, par, k) if bullet else (None, None)
        if isinstance(holder, list) and len(holder) > 1:   # no clean break: a whole line moves off the page, the last of
            lists = {}                                     # the longest list. The longest line went, often the first
            for par_, k_, tr in slots:                     # and strongest proof of its claim, with its comparison
                h_, _i = _holder(s, par_, k_) if tr and (isinstance(par_, list) or not (set(par_) - {"text", "prov", "bold"})) else (None, None)
                if isinstance(h_, list) and len(h_) > 1:
                    lists[id(h_)] = h_
            holder = max(lists.values(), key=len, default=holder)
            gone = holder.pop()
            notes.add(_plain(gone["text"] if isinstance(gone, dict) else gone))
        elif k in ("detail", "evidence") and isinstance(par, dict):
            notes.add(_plain(par.pop(k)))
        else:
            w -= 2


def _holder(s, par, k):
    """The list item that holds a slot (a bullet dict or a string in a list), so the whole line can be removed."""
    if isinstance(par, list):
        return par, k
    def find(v):
        if isinstance(v, list):
            for i, x in enumerate(v):
                if x is par:
                    return v, i
                r = find(x)
                if r:
                    return r
        elif isinstance(v, dict):
            for x in v.values():
                r = find(x)
                if r:
                    return r
        return None
    return find(s) or (None, None)


def _drop_markers(v, keep: int):
    """Superscript markers ^n beyond the footnotes still shown are removed from the slide text."""
    if isinstance(v, str):
        return re.sub(r"\^(\d+)", lambda m: m.group(0) if int(m.group(1)) <= keep else "", v)
    if isinstance(v, list):
        return [_drop_markers(x, keep) for x in v]
    if isinstance(v, dict):
        return {k: (x if k in ("notes", "chart", "table", "prov") else _drop_markers(x, keep)) for k, x in v.items()}
    return v


# ------------------------------------------------------------------ prompts
STORY = {
    "present": "DENSITY: present (the deck will be PRESENTED live). Plan one message per slide: the title carries the "
               "point and the slide shows ONE big exhibit that proves it (a chart, 2-4 big numbers, a process, a "
               "timeline or a 2x2, via grid parts or a chart archetype) plus at most 3 short bullets. Prefer grid, "
               "bar_takeaway/column_trend/line_trend and closing; avoid challenge_matrix and long tables. The detail "
               "and the full evidence go in the speaker notes, which the presenter says out loud.",
    "balanced": "DENSITY: balanced. Each slide makes one point with one exhibit (or an exhibit set: two to four small "
                "charts side by side that prove the same point) and a short, complete argument "
                "(about 60-110 words, at most 4-5 bullets). Prefer clear exhibits over dense matrices; put secondary "
                "detail in the speaker notes.",
    "read": "DENSITY: read (a send-ahead deliverable read without a presenter). Plan FEWER, DENSER slides: each slide "
            "must carry the full evidence in full sentences, with footnotes, dense tables and matrices where they "
            "organise it; prefer challenge_matrix, exhibit_argument and table_focus.",
}

FILL = {
    "present": "FILL (present mode): the slide is SPOKEN to, not read. The title says the point; one exhibit shows it; "
               "at most 3 bullets of <= 12 words (a headline, not a sentence); about 40 body words in all. Big numbers "
               "beat sentences. Put the full sentences, evidence and caveats in \"notes\" (speaker notes): nothing is "
               "lost, it is said rather than shown. challenge_matrix: lead only (no bullets) in each cell, at most 4 "
               "rows. No more than one footnote. Empty space around one strong exhibit is fine; never pad.",
    "balanced": "FILL (balanced): each slide carries enough to stand on its own without crowding: an exhibit plus a "
                "takeaway and 2-4 bullets of 10-18 words; about 60-110 body words in all; challenge_matrix cells = "
                "lead + 1-2 bullets; exhibit_argument = 2-3 blocks of intro + 1-2 bullets; tables of up to 12 rows. "
                "Secondary detail goes in \"notes\". If the evidence for a slide is thin, merge it into a neighbour.",
    "read": "Dense is good when it is organised. FILL: every slide must carry enough substance to fill its page the way a top strategy firm's slide does; "
            "the renderer never stretches thin content. Targets: challenge_matrix cells = lead + 2-3 bullets; "
            "exhibit_argument = 2-3 blocks of intro + 2-3 bullets; chart slides = takeaway + 3 bullets of 15-25 words; "
            "a table under 12 rows needs 2-4 bullets. If the evidence for a slide is thin, merge it into a neighbour "
            "instead of padding.",
}

WRITE = {
    "present": "Write it for a presenter: short, visual, one message; the detail goes in \"notes\".",
    "balanced": "Fill the archetype's fields with a complete but light argument; secondary detail goes in \"notes\".",
    "read": "Fill the archetype's fields completely and densely, the way a top strategy firm's slide carries evidence.",
}
