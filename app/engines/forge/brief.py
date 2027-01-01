"""The deck brief: the few answers that change a deck most, asked before it is built.

One place for the question set and its recommendations, shared by the make_deck MCP tool, the built-in agent's
office_task (engine slides) and the forge engine itself (`meshpool run --engine slides`):

    questions(request, files, fields) -> the open questions, in ask_user's shape (header, question, options with one
                                         recommended), for audience and purpose, density, length and look
    recommend(request, files, fields) -> {"audience", "density", "slides", "theme"}: the recommended answers
    apply(request, answers)           -> the request with the answers written in plain words the engine parses
                                         ("density: present; 8 slides; ocean theme; audience: the board")
    complete(request, files)          -> apply() with the recommendations for whatever is still open (headless runs)
    needed_text(...)                  -> the "brief needed" tool result: the questions and how to call again

A question is settled when the request says it (or a field gives it); recommendations come from the request and the
input files (every audience recommends "read", the McKinsey default; only a request that says "present", or a training audience, recommends "present").
"""
from __future__ import annotations

import re
from pathlib import Path

try:
    from engines.forge.template import PALETTES as _PAL
    THEMES = tuple(_PAL)
except Exception:  # noqa: BLE001  the template needs nothing heavy, but never let the brief fail on it
    THEMES = ("navy", "ocean", "forest", "burgundy", "graphite", "mono")

DENSITIES = ("present", "balanced", "read")
FIELDS = ("audience", "purpose", "density", "slides", "theme", "opening", "closing", "sources")

AUDIENCES = [
    ("Leadership or board", r"\bboard\b|\bexec(?:utive)?s?\b|\bc-suite\b|\bceo\b|\bcfo\b|\bleadership\b|"
                            r"\bmanagement\b|\bsteering\b|\bcommittee\b|\bdirectors\b", "A decision or an update for "
                            "senior people: the answer first, few slides, numbers that hold up."),
    ("Investors", r"\binvestors?\b|\bvcs?\b|\bpitch\b|\bfundrais\w*|\bseries [a-d]\b|\bseed round\b",
     "A pitch: problem, solution, market, traction, team, the ask."),
    ("Clients or customers", r"\bclients?\b|\bcustomers?\b|\bprospects?\b|\bsales\b|\bproposal\b|\bbuyers?\b",
     "Persuade an outside audience: their problem, your offer, proof, next steps."),
    ("My team", r"\bteam\b|\ball[- ]hands\b|\bstaff\b|\bemployees\b|\bcolleagues\b|\bweekly\b|\bstand[- ]?up\b|"
                r"\bkick[- ]?off\b", "An internal update: status, what changed, who does what next."),
    ("Students or a training", r"\bstudents?\b|\bclass\b|\blecture\b|\btraining\b|\bcourse\b|"
                               r"\bteach\w*|\bonboarding\b", "Teach step by step, with examples."),
]
FAMILY = "Family and friends"                # who a wedding or a memorial is for: nobody is made its board, nobody is asked
_AUDIENCE_SAID = re.compile(r"(?i)\baudience\s*[:=]|\bfor (?:the|my|our|a|an) [\w-]+ (?:meeting|review|audience)\b|"
                            r"\bpresent(?:ing|ed)? (?:it )?to\b|\bpurpose\s*[:=]|\bconference\b|\bstakeholders?\b|"
                            r"\bpartners?\b|\bregulators?\b|\bboss\b|\bmanager\b")
_SLIDES = re.compile(r"(?i)(?<!\d)(\d{1,3})\s*[- ]?\s*(?:(?:slides?|pages?|folien|seiten|diapositiv\w*|p[aá]ginas?)\b|"
                     "\u5e7b\u706f\u7247|\u9875|\u9801|\u30b9\u30e9\u30a4\u30c9|\uc7a5|"
                     # Arabic: the word for slides is also the one for customer segments, so only where the phrase ends
                     "\u0634\u0631(?:\u0627\u0626\u062d|\u064a\u062d\u0629)(?=\\s*(?:$|[.\u060c\u061b!\n]|\u0639\u0646 |\u062d\u0648\u0644 |\u0641\u0642\u0637)))|\\bslides?\\s*[:=]\\s*(\\d{1,3})\\b")
# One slide asked for in words: "Make a slide that shows the TAM, SAM and SOM", "one slide on hiring", "a single title
# slide". Release report, Nov 2026: that request was briefed as a 10-slide deck. Not when a deck, a presentation or
# slides (plural) are asked for, and not "slide 3" or "a slide-in".
_ONE_SLIDE = re.compile(r"(?i)\b(?:a|an|one|single|1)\s+(?:(?!(?:the|this|that|my|our|your|to|for|on|in|of|from|with)\b)"
                        r"[\w&'-]+\s+){0,3}?slide\b(?![\s-]*(?:#\s*)?\d)(?!-(?:in|out|over)\b)")
_MANY = re.compile(r"(?i)\b(?:decks?|presentations?|slides|slideshows?|power ?points?|pptx)\b")
_PAGES_ONLY = re.compile(r"(?i)(?:pages?|seiten|p[aá]ginas?|\u9875|\u9801)$")
_THEME_SAID = re.compile(r"(?i)\b(?:theme|palette|colou?rs?|look|brand(?:ing)?|template|style)\s*[:=]|"
                         r"\b(?:our|my|the company'?s?|corporate) (?:brand|template|colou?rs?)\b|"
                         r"\b(?:" + "|".join(THEMES) + r")\b\s*(?:theme|palette|colou?rs?|look)|"
                         r"\b(?:theme|palette)\s+(?:" + "|".join(THEMES) + r")\b|\baccent\s*#?[0-9a-f]{6}\b")
_DENSITY_SAID = re.compile(r"(?i)[\"']?density[\"']?\s*[:=]|\b(?:present|balanced|read)\s+(?:density|mode)\b|"
                           r"\bpre[- ]?read\b|\bsend[- ]ahead\b|\bread[- ]ahead\b|\bleave[- ]behind\b|"
                           r"\bto present\b|\bpresent(?:ed)? live\b|\bpresenter[- ]led\b|\bkeynote\b|\bon stage\b|"
                           r"\bstand[- ]?alone\b|\btext[- ]heavy\b|\bfew(?:er)? words\b|\b(?:less|not too) (?:dense|wordy)\b")


def _asked_length(text: str):
    """The length a text gives a deck in so many words (engines/review/asks.py), or None."""
    from engines.review.asks import read
    return next((a for a in read(text) if a.kind == "deck" and a.n), None)


def of_brief(files=None, words: str = ""):
    """The length the person's message or the brief attached to it gives the deck, or None."""
    from engines.review.asks import length
    return length("deck", words, files=files)


def slide_count(text: str) -> int | None:
    """The slide count a request asks for ("6 slides", "6-page", "slides: 6", "6slides"); the Brief line that
    apply() writes wins over the request's own wording. None when it says none. The engine parses with this too."""
    from engines.review.asks import counts_files
    brief = re.search(r"\n\nBrief: ([^\n]*)\s*$", text or "")
    for part in ([brief.group(1)] if brief else []) + [text or ""]:
        found = [m for m in _SLIDES.finditer(part) if not (m.group(1) and counts_files(part, m.start(1), m.end(), int(m.group(1))))]     # not "2 slide decks"
        # a figure tied to "slides" is the deck; "80-page report" is only the source's size, so "pages" count
        # only when no "slides" figure is present
        found.sort(key=lambda m: bool(m.group(1)) and bool(_PAGES_ONLY.search(m.group(0).strip())))
        # "10-page report, 2-page presentation": the pages said of the deck; "maximum of two slides", "a two-page deck"
        if not found or bool(found[0].group(1)) and _PAGES_ONLY.search(found[0].group(0).strip()):
            own = _asked_length(part)
            if own:
                return min(own.n, 60)
        if found:
            return min(int(found[0].group(1) or found[0].group(2)), 60)
    if one_slide(text):
        return 1
    m = _FEW.search(text or "")                    # "a few slides for my MD" built ten (live run, Dec 2026)
    if not m:
        return None
    word = re.sub(r"^a\s+", "", m.group(1).lower()).split()[0]
    if word == "short" and re.search(r"(?i)\b(explain\w*|primer|overview|introduc\w+|how \w+(?: \w+)? works?)\b", text or ""):
        return 7                                   # an explainer needs room for the mechanism and the evidence (blind MD, Dec 2026)
    return FEW_COUNTS.get(word)


# words for a small number of slides, as a non-technical user writes them
_FEW = re.compile(r"(?i)\b(a few|few|a couple(?: of)?|couple(?: of)?|a handful of|handful of|several|a short)\s+"
                  r"(?:\w+\s+){0,2}?(?:slides?|pages?|deck)\b")
FEW_COUNTS = {"few": 4, "couple": 3, "handful": 5, "several": 6, "short": 5}


_UP_TO = re.compile(r"(?i)\b(?:up to|at most|no more than|not more than|maximum(?: of)?|max\.?)\s+(\d{1,3})\s*[- ]?\s*slides?\b|"
                    r"\b(\d{1,3})\s+slides?\s+(?:at most|maximum|max|or fewer|or less)\b|"
                    "(?:\u0644\u0627 \u062a\u0632\u064a\u062f \u0639\u0646|\u0628\u062d\u062f \u0623\u0642\u0635\u0649)\\s+(\\d{1,3})")


def ceiling(text: str) -> bool:
    """The slide count is the most the deck may have, not the number asked for: the request says "up to 8 slides", or it
    gives none and complete() filled in the recommendation. A plan with less to say is then not sent back for more."""
    brief = re.search(r"\n\nBrief: ([^\n]*)", text or "")
    if brief and _SLIDES.search(brief.group(1)):           # the Brief line that apply() writes wins, as in slide_count
        return bool(_UP_TO.search(brief.group(1)))
    own = str(text or "").split("\n--- ", 1)[0]
    if _UP_TO.search(own):
        return True
    said = _asked_length(own)
    return bool(said and said.most and said.n == slide_count(own))


def one_slide(text: str) -> bool:
    """The request asks for one slide in words ("Make a slide that shows ..."), not a deck."""
    t = re.split(r"\n\nBrief: ", text or "")[0]
    t = re.sub(r"(?<![\w.()-])[.()-]*\w[\w.()-]*\.(?:pptx?|potx|docx?|xlsx|pdf)\b", " ", t)   # file names are not asks
    return bool(_ONE_SLIDE.search(t)) and not _MANY.search(t) and not _SLIDES.search(t)


def _text(request: str, files=None) -> str:
    names = " ".join(Path(str(f)).stem.replace("_", " ").replace("-", " ") for f in files or [])
    return f"{request or ''} {names}"


def _given(fields: dict | None, key: str):
    v = (fields or {}).get(key)
    return v if v not in (None, "", [], 0) else None


def _density_of(text: str) -> str | None:
    try:                                          # the engine's own detector, when present
        from engines.forge.density import detect
        d = detect(text)
        return d if _DENSITY_SAID.search(text) or d != "balanced" else None
    except Exception:  # noqa: BLE001
        if not _DENSITY_SAID.search(text):
            return None
        t = text.lower()
        m = re.search(r"density\s*[:=]\s*[\"']?(present|balanced|read)", t)
        if m:
            return m.group(1)
        return "read" if re.search(r"pre[- ]?read|send[- ]ahead|read[- ]ahead|leave[- ]behind|stand[- ]?alone|"
                                   r"text[- ]heavy", t) else "present"


def _company_look(request: str) -> bool:
    """A company look (Settings > Company, engines/forge/brand.py) applies to this request: the look is answered."""
    try:
        from engines.forge.brand import for_request
        return for_request(request) is not None
    except Exception:                                   # noqa: BLE001 - no store, no look
        return False


def _like_these(request: str) -> bool:
    from engines.forge.engine import LIKE_THESE
    return bool(LIKE_THESE.search(request or ""))


def settled(request: str, files=None, fields: dict | None = None) -> dict:
    """Which of the four deck questions the request (or a field) already answers: {key: bool}."""
    t = request or ""
    aud = bool(_given(fields, "audience") or _given(fields, "purpose") or _AUDIENCE_SAID.search(t)
               or any(re.search(rx, t, re.I) for _, rx, _ in AUDIENCES) or _kind(t) in ("occasion", "teaching", "training"))
    dens = bool(_given(fields, "density") or _DENSITY_SAID.search(t))
    n = bool(_given(fields, "slides") or _SLIDES.search(t) or one_slide(t))
    look = bool(_given(fields, "theme") or _THEME_SAID.search(t)
                or any(str(f).lower().endswith((".potx", ".pptx")) and "template" in str(f).lower()
                       for f in files or [])
                or _company_look(t)
                or (any(str(f).lower().endswith((".pptx", ".potx")) for f in files or []) and _like_these(t)))
    return {"audience": aud, "density": dens, "slides": n, "theme": look}


def recommend(request: str, files=None, fields: dict | None = None) -> dict:
    t = _text(request, files)
    hit = _given(fields, "audience") or next((name for name, rx, _ in AUDIENCES if re.search(rx, t, re.I)), None)
    kind = _kind(request)
    if kind == "occasion":
        hit = _given(fields, "audience") or FAMILY
    elif hit in (None, AUDIENCES[0][0]) and kind in ("teaching", "training") and not _given(fields, "audience"):
        # said in Arabic, or "management" is what they learn: no board sits in a class
        hit = AUDIENCES[-1][0]
    aud = hit or "Leadership or board"
    dens = str(_given(fields, "density") or "").lower()
    spoken = kind in ("occasion", "teaching", "training") and not _DENSITY_SAID.search(t)    # shown while someone speaks
    if dens not in DENSITIES:
        dens = "present" if spoken else _density_of(t) or ""
    if dens not in DENSITIES:
        a = str(hit or "").lower()             # only an audience the request names moves the density
        # McKinsey rule (Hamza, 8 Dec 2026): slides are read, not presented. Boards, investors and clients get the dense
        # send-ahead deck; only a teaching audience, or a request that says "present", gets the sparse one.
        dens = "present" if re.search(r"student|training", a) else "read"
    slides = _norm_answer("slides", _given(fields, "slides") or "") or slide_count(request)
    if not slides:                              # as long as there is something to say: a request that brings its own short
        from engines.forge.occasion import room_for          # story (a family's, a team's) is no twelve-slide paper
        slides = {"present": 8, "balanced": 10, "read": 12}[dens]
        room = None if files or "\n--- " in (request or "") else room_for(kind, request)
        slides = min(slides, room) if room else slides
    theme = str(_given(fields, "theme") or "").lower()
    if theme not in THEMES:
        hit = re.search(r"(?i)\b(" + "|".join(THEMES) + r")\b", request or "")
        theme = hit.group(1).lower() if hit else "navy"
    return {"audience": aud, "density": dens, "slides": max(1, min(int(slides), 60)), "theme": theme}


def _kind(request: str) -> str:
    from engines.forge.frame import kind_of
    return kind_of(request or "")


def _named_audience(request: str, files=None, fields: dict | None = None) -> bool:
    """An audience the request or a field names, other than a class: a teaching deck may be presented, so it is asked."""
    t = _text(request, files)
    named = str(_given(fields, "audience") or "") or next((n for n, rx, _ in AUDIENCES if re.search(rx, t, re.I)), "")
    return bool(named) and not re.search(r"(?i)student|training|class|lecture|teach", named + " " + t)


def _opt(label, desc, rec):
    return {"label": label, "description": desc, "recommended": bool(rec)}


def questions(request: str, files=None, fields: dict | None = None) -> list[dict]:
    """The open questions (at most four), each with 2-5 options and one recommended, in ask_user's shape."""
    fields = _with_length(request, files, fields)
    have, rec = settled(request, files, fields), recommend(request, files, fields)
    # one or two slides are built with the recommended answers: three questions before a single slide is more than
    # the slide is worth, and an agent with no question tool asked them in plain text and the turn ended with no
    # slide (0.0.36 gate, "One slide that shows TAM, SAM and SOM for EV charging in Europe.")
    try:
        n_ = int(str(_given(fields, "slides") or "").strip() or 0) or slide_count(_text(request, files))
    except ValueError:
        n_ = slide_count(_text(request, files))
    if n_ is not None and n_ <= 2:
        return []
    qs = []
    if not have["audience"]:
        qs.append({"header": "Audience", "question": "Who is the deck for, and what should it do for them?",
                   "multi": False, "options": [_opt(n, d, n == rec["audience"]) for n, _, d in AUDIENCES]})
    # a named audience settles the density by the house rule in recommend() (boards, committees, investors and clients
    # read the deck): asking it alone left "Deck on Autodesk for our investment committee" with no deck (0.0.36 gate)
    if not have["density"] and not (have["audience"] and _named_audience(request, files, fields)):
        qs.append({"header": "Density", "question": "Will you present it live, or will people read it on their own?",
                   "multi": False, "options": [
                       _opt("present", "Visual: one message per slide, few words, big type; detail in the speaker "
                                       "notes. For presenting live.", rec["density"] == "present"),
                       _opt("balanced", "Some text on each slide; works presented or read.", rec["density"] == "balanced"),
                       _opt("read", "A dense pre-read: full sentences, tables and footnotes.", rec["density"] == "read")]})
    if not have["slides"]:
        counts = sorted({5, 8, 10, 15, rec["slides"]})
        if len(counts) > 5:
            counts = sorted({5, 10, 15, rec["slides"]})
        qs.append({"header": "Length", "question": "How many slides?", "multi": False,
                   "options": [_opt(f"{n} slides", "", n == rec["slides"]) for n in counts]})
    if not have["theme"]:
        order = [rec["theme"]] + [x for x in ("navy", "ocean", "forest", "graphite", "burgundy") if x != rec["theme"]]
        desc = {"navy": "Classic consulting navy", "ocean": "Bright blue and teal", "forest": "Calm greens",
                "graphite": "Dark grey with an orange accent", "burgundy": "Deep red, formal",
                "mono": "Black and white with one blue accent"}
        qs.append({"header": "Look", "question": "Which colour theme?", "multi": False,
                   "options": [_opt(x, desc.get(x, ""), x == rec["theme"]) for x in order[:5]]})
    # the look alone is not worth a stop: the deck is built in the recommended theme, and a theme is changed after.
    # Asked alone, it ended "One slide that shows TAM, SAM and SOM..." with a question and no slide (0.0.36 gate)
    if [q["header"] for q in qs] == ["Look"]:
        return []
    return qs


def _norm_answer(key: str, value) -> str:
    v = str(value[0] if isinstance(value, list) and value else value or "").strip()
    if key == "slides":
        m = re.search(r"\d{1,2}", v)
        return m.group(0) if m else ""
    if key in ("density", "theme"):
        return v.split()[0].lower() if v else ""
    return v


def apply(request: str, answers: dict | None, at_most: bool = False) -> str:
    """Write the answers into the request in words the engine parses. Only what is given and not already said. at_most: the
    slide count is a recommendation nobody confirmed, so it is the most the deck may have (ceiling())."""
    a = {k: _norm_answer(k, v) for k, v in (answers or {}).items() if k in FIELDS and v not in (None, "", [])}
    have = settled(request)
    bits = []
    if a.get("audience") and not re.search(r"(?i)\baudience\s*[:=]", request or ""):
        bits.append(f"audience: {a['audience']}")
    if a.get("purpose"):
        bits.append(f"purpose: {a['purpose']}")
    if a.get("density") in DENSITIES and not re.search(r"(?i)density\s*[:=]", request or ""):
        bits.append(f"density: {a['density']}")
    if a.get("slides") and (not have["slides"] or slide_count(request) != int(a["slides"])):   # a field wins
        bits.append(("up to " if at_most else "") + f"{a['slides']} slides")
    if a.get("theme") in THEMES and not re.search(r"(?i)\b" + a["theme"] + r"\s+theme\b", request or ""):
        bits.append(f"{a['theme']} theme")
    if a.get("opening"):
        bits.append(f"opening: {a['opening']}")
    if a.get("closing"):
        bits.append(f"closing: {a['closing']}")
    if a.get("sources"):
        bits.append(f"sources: {a['sources']}")
    request = one_currency_sizing(request)
    if not bits:
        return request
    return (request or "").rstrip() + "\n\nBrief: " + "; ".join(bits) + "."


_CUR = [("USD", r"US\$|USD\s?|\$"), ("EUR", r"€|EUR\s?"), ("GBP", r"£|GBP\s?"), ("EGP", r"EGP\s?|E£"),
        ("SAR", r"SAR\s?"), ("AED", r"AED\s?")]
_MONEY = re.compile(r"(?P<cur>" + "|".join(f"(?:{rx})" for _, rx in _CUR) + r")\s?\d[\d,.]*\s?(?:bn|billion|m|mn|million|k|tn)?\b",
                    re.I)


def _cur_of(tok: str) -> str:
    return next(code for code, rx in _CUR if re.fullmatch(f"(?:{rx})", tok.strip(), re.I) or re.fullmatch(rx, tok, re.I))


def one_currency_sizing(request: str) -> str:
    """A TAM/SAM/SOM brief that mixes currencies (TAM in US$, SAM "35% of TAM" in EUR) cannot reconcile: the sizing check
    fails on every draft and each fix flips the currency. Keep the bands in the sourced TAM's currency."""
    text = request or ""
    if not (re.search(r"\bTAM\b", text) and re.search(r"\bS[AO]M\b", text)) or "one currency for TAM" in text:
        return request
    curs = []
    for m in _MONEY.finditer(text):
        try:
            curs.append(_cur_of(m.group("cur")))
        except StopIteration:
            continue
    if len(set(curs)) < 2:
        return request
    tam = re.search(r"\bTAM\b[^.;\n]{0,80}?(" + "|".join(f"(?:{rx})" for _, rx in _CUR) + r")\s?\d", text)
    cur = _cur_of(tam.group(1)) if tam else curs[0]
    return (text.rstrip() + f"\n\nCurrency: use one currency for TAM, SAM and SOM, the sourced TAM's ({cur}). Work out each "
            f"band as its stated share of the TAM in {cur}; a conversion to another currency goes in the footnote only.")


def _with_length(request: str, files, fields: dict | None) -> dict | None:
    """The length the attached brief gives, where the request and the fields give none: the app wrote "up to 8 slides" over a
    brief that says "2-page presentation" (25 Dec 2026)."""
    if _given(fields, "slides") or slide_count(request) is not None:
        return fields
    own = of_brief(files, request)
    return {**(fields or {}), "slides": own.n, "_most": own.most} if own else fields


def complete(request: str, files=None, fields: dict | None = None) -> str:
    """The request with the given fields and, for every question still open, the recommended answer (headless runs,
    brief_ok=true, or "use defaults")."""
    fields = _with_length(request, files, fields)
    have, rec = settled(request, files, fields), recommend(request, files, fields)
    ans = {k: v for k, v in (fields or {}).items() if k in FIELDS}
    for k in ("density", "slides", "theme"):
        if not have[k]:
            ans.setdefault(k, rec[k])
    if not have["audience"]:
        ans.setdefault("audience", rec["audience"])
    return apply(request, ans, at_most=not have["slides"] and slide_count(request) is None or bool((fields or {}).get("_most")))


def answers_from(qs: list[dict], picked: list[dict]) -> dict:
    """ask_user answers ([{"selected": [...], "other": ""}], one per question) -> brief fields."""
    key = {"Audience": "audience", "Density": "density", "Length": "slides", "Look": "theme"}
    out = {}
    for q, a in zip(qs, picked):
        k = key.get(q.get("header"))
        if not k:
            continue
        v = (a.get("selected") or [""])[0] or a.get("other") or ""
        if a.get("other") and a.get("selected"):
            v = f"{v} ({a['other']})" if k == "audience" else v
        if v:
            out[k] = v
    return out


def wants_defaults(request: str) -> bool:
    return bool(re.search(r"(?i)\buse (?:the )?defaults\b|\bbrief[_ ]ok\b|\byour (?:call|choice)\b|"
                          r"\bdon'?t ask\b|\bno questions\b|\bjust (?:build|make) it\b", request or ""))


def needed_text(qs: list[dict], tool: str = "make_deck") -> str:
    """The tool result when the brief is not settled: the questions and how to call again."""
    lines = ["BRIEF NEEDED: the deck was not built yet. These answers change the deck most and the request does not "
             "give them. Ask the user (Meshpool agents: one ask_user call with these questions; other agents: show "
             "the options and the recommendation), then call " + tool + " again with the answers.", ""]
    for n, q in enumerate(qs, 1):
        lines.append(f"{n}. {q['header']}: {q['question']}")
        for o in q["options"]:
            lines.append(f"   - {o['label']}" + (" (recommended)" if o["recommended"] else "")
                         + (f": {o['description']}" if o["description"] else ""))
    lines += ["", "How to call again: pass the answers as fields (audience, purpose, density = present|balanced|read, "
              "slides = a number, theme = " + "|".join(THEMES) + ", opening, closing, sources), or append them to the "
              "request, e.g. \"density: present; audience: the board; 8 slides; ocean theme\". To build now with the "
              "recommended answers, pass brief_ok=true.", "",
              "questions_json: " + __import__("json").dumps(qs, ensure_ascii=False)]
    return "\n".join(lines)
