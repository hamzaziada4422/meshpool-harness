"""What the request itself asks an explaining deck to show, kept in the plan until it is drawn.

A deck asked for "about the water cycle" came back with no picture of the cycle, never named condensation, and closed on
"choose which intervention to fund". The request had named the stages, a diagram slide of the cycle and a closing
takeaway; nothing between the request and the drawing checked that they were still there. Read here once, in code:

    wants(brief, intent)  -> {"subject", "stages", "form", "takeaway", "topics"}; {} when the deck is not an explainer
    prompt(w)             -> the lines the storyline is planned against
    missing(slides, w)    -> what a storyline leaves out, in plain words
    cover_plan(story, w)  -> puts what is missing into the storyline; the record for page_coverage.json
    as_picture(s, x)      -> a written slide drawn as the picture it was planned as
    plain(slides, w)      -> the finished pages ask for no decision, and the cover names the subject

Only an explainer with no decision in front of its reader is touched. No model call, and nothing is invented: the stage
names come from the request."""
from __future__ import annotations

import re

CYCLE = re.compile(r"(?i)\b(?:cycles?(?!\s+(?:times?|counts?|lengths?))|loops?|flywheel|circular flow)\b")
_SUBJECT = re.compile(
    r"(?i)\b(?:about|explain(?:s|ing)?|overview of|introduction to|(?:deck|presentation|slides|powerpoint|pptx?) on)\s+"
    r"(?P<s>(?:the\s+|our\s+)?[^.,;:()\[\]\n]{3,70}?)(?=\s+(?:please|with|in an?|in the|for|using|that|so|to|and (?:how|why|what))\b"
    r"|\s*[.,;:()\[\]\n]|\s*$)")
_NOT_SUBJECT = re.compile(r"(?i)^(?:it|its|this|that|these|those|my|me|us|what|why|\d+)\b")
_THROUGH = re.compile(r"(?i)\b(?:through|(?:stages?|steps|phases)(?:\s+(?:of|in|are|is)\b[^:.,;()\n]{0,40})?\s*[:(]|"
                      r"(?:stages?|steps|phases) (?:are|of))\s*(?P<l>[^.;:()\n]{8,240})")
_BREAK = re.compile(r"(?i)^(?:why|what|how|where|when|which|with|for|to|in|on|so|that|plus|an?|its?|we|you|they|include\w*)\b")
# "through charts, tables and examples" says how to show it, not how it runs
_MEANS = re.compile(r"(?i)\b(?:charts?|tables?|graphs?|diagrams?|images?|pictures?|visuals?|icons?|examples?|stories|case stud(?:y|ies)|"
                    r"data|figures|numbers|slides?|bullets?|text)\b")
_PAREN = re.compile(r"\(([^()\n]{10,200})\)")
_TAKEAWAY = re.compile(r"(?i)\b(?:closing|key|final|main|one|clear)\s+(?:takeaways?|message|thought)\b|\btakeaways? (?:slide|page)\b|"
                       r"\b(?:end|close|finish) (?:with|on) (?:an?|the|key|one)?\s*(?:\w+ )?takeaways?\b|\bconclusion\b")
_PICTURE = re.compile(r"(?i)\b(?P<w>(?:[\w-]+[ /]+){0,3}?(?:diagram|timeline|funnel|flow ?chart|process flow|roadmap|pyramid))\b")
_ENDS = re.compile(r"(?i)take ?away|remember|conclusion|what (?:it|this|that) (?:all )?means|in short|bottom line|sums? up")
_TITLED = re.compile(r"(?i)\b(?:titled?|entitled|called|named)\b|\bcover title\b")
_LANGUAGE = re.compile(r"(?i)\b(?:arabic|french|german|spanish|italian|portuguese|dutch|turkish|chinese|mandarin|japanese|korean|"
                       r"russian|hindi|urdu|polish|swedish|norwegian|danish|finnish|greek|hebrew|persian|farsi|indonesian|"
                       r"vietnamese|thai|ukrainian|czech|romanian|hungarian)\b")
_SMALL = {"the", "our", "and", "how", "work", "works", "of", "in", "a", "an", "for", "to", "does", "do", "is", "are", "its"}
_ENDS_OF_DECK = ("cover", "agenda", "section_divider", "executive_summary", "closing", "end")
# a picture the slide was planned as, and the list its writer fills
_LISTS = ("steps", "stages", "branches", "items", "rows", "points", "milestones", "blocks", "spokes", "levels")


def explains(intent: dict | None) -> bool:
    """The deck explains something (a lesson does too) and its reader decides nothing."""
    it = intent or {}
    return it.get("kind") in ("explainer", "teaching") and not str(it.get("decision") or "").strip()


def _request(brief: str) -> str:
    from .frame import unlabel
    head = str(brief or "").split("\n--- ", 1)[0]
    head = head.split("[[the user's own words]]", 1)[0].strip() or head
    return "\n".join(unlabel(x) for x in head.splitlines())


def subject(brief: str) -> str:
    """What the deck is about, in the request's own words ("The water cycle"); "" when the request does not say."""
    for m in _SUBJECT.finditer(_request(brief)):
        s = " ".join(m.group("s").split())
        s = re.sub(rf"(?i)\s+in\s+{_LANGUAGE.pattern[4:]}$", "", s)          # "the carbon cycle in French"
        if len(s.split()) <= 8 and not _NOT_SUBJECT.match(s):
            return s[:1].upper() + s[1:]
    return ""


def _names(text: str) -> list[str]:
    out: list[str] = []
    for part in re.split(r"\s*(?:,|->|\u2192)\s*(?:and\s+|then\s+|or\s+)?|\s+and\s+(?:then\s+|finally\s+)?", text or ""):
        p = re.sub(r"(?i)^(?:and|then|finally)\s+", "", part.strip(" .-"))
        if not p:
            continue
        if _BREAK.match(p) or len(p.split()) > 3 or re.search(r"\d", p):
            break
        out.append(p)
    return out


def stages(brief: str) -> list[str]:
    """The stages the request names, in its order ("through evaporation, condensation, precipitation and runoff")."""
    for m in _THROUGH.finditer(_request(brief)):
        got = _names(m.group("l"))
        if 3 <= len(got) <= 8 and not any(_MEANS.search(g) for g in got):
            return [g[:1].upper() + g[1:] for g in got]
    return []


def _topics(brief: str) -> list[str]:
    out: list[str] = []
    for m in _PAREN.finditer(_request(brief)):
        got = _names(m.group(1))
        if len(got) >= 3 and len(got) == len(re.split(r",", m.group(1))):
            out += [g for g in got if g not in out]
    return out[:8]


def wants(brief: str, intent: dict | None) -> dict:
    """What this request asks an explainer to show. {} for every other deck."""
    if not explains(intent):
        return {}
    req, sub, st = _request(brief), subject(brief), stages(brief)
    from . import vizgraph as VG
    form = ""
    for m in _PICTURE.finditer(req):
        form = VG.named_form(m.group("w")) or form or "diagram"
    if CYCLE.search(sub):
        form = "cycle" if form in ("", "diagram", "process", "cycle") or st else form
    elif form == "diagram":
        form = "process" if st else ""
    elif st and not form:
        form = "process"
    return {"subject": sub, "stages": st, "form": form, "takeaway": bool(_TAKEAWAY.search(req)),
            "topics": [t for t in _topics(brief) if t.lower() not in {x.lower() for x in st}],
            "own_cover": bool((intent or {}).get("kind") == "teaching" or _TITLED.search(req) or _LANGUAGE.search(str(brief or "")))}


def _and(xs: list[str]) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


_FORM_NAMES = {"cycle": "cycle diagram", "process": "process flow", "roadmap": "timeline"}


def _form_name(form: str) -> str:
    return _FORM_NAMES.get(form, form.replace("_", " "))


def prompt(w: dict) -> str:
    """The rules an explainer is planned by, and what its request names. "" for every other deck."""
    if not w:
        return ""
    must = []
    if w["form"]:
        must.append(f"{_lower(w['subject'] or 'the subject')} drawn as a {_form_name(w['form'])}, "
                    + (f"its stages in order: {_and([x.lower() for x in w['stages']])}" if w["stages"] else "its own stages in order")
                    + f" (visual \"{_form_name(w['form'])}\")")
    if w["topics"]:
        must.append("across the deck, by name: " + _and(w["topics"]))
    if w["takeaway"]:
        must.append("the closing takeaway, last")
    return ("\nThis deck explains its subject; nobody asked for a choice, funding or action. The cover title names the subject in "
            "plain words. The first slides after the summary show how it works, stage by stage; why it matters comes later. The "
            "summary has no decision line." + (" The deck must hold: " + "; ".join(must) + "." if must else ""))


# ------------------------------------------------------------------------------------------------ is it in the storyline?
def _stem(w: str) -> str:
    return re.sub(r"s$", "", w.lower())[:5]                    # "evaporation" and "evaporates" are one stage


def _stems(t) -> set[str]:
    return {_stem(x) for x in re.findall(r"[A-Za-z][A-Za-z-]+", str(t or "")) if x.lower() not in _SMALL}


def _said(s: dict) -> str:
    return " ".join(str(s.get(k) or "") for k in ("title", "section", "visual", "needs")) + " " + " ".join(
        str(d) for d in s.get("dashes") or [])


def _shows(s: dict, form: str) -> bool:
    from . import vizgraph as VG
    return s.get("archetype") == form or VG.named_form(s.get("visual")) == form


def _body(slides: list) -> list[dict]:
    return [s for s in slides or [] if isinstance(s, dict) and s.get("archetype") not in _ENDS_OF_DECK]


def _look(slides: list, w: dict) -> dict:
    """Per ask, whether the storyline holds it."""
    body, got = _body(slides), {}
    if w.get("form"):
        pic = next((s for s in body if _shows(s, w["form"])), None)
        got["picture"] = pic is not None
        if w["stages"]:
            have = _stems(_said(pic)) if pic else set()
            got["stages"] = bool(pic) and all(_stems(x) <= have for x in w["stages"])
    if w.get("topics"):
        have = set().union(*[_stems(_said(s)) for s in body]) if body else set()
        got["topics"] = [t for t in w["topics"] if not _stems(t) <= have]
    if w.get("takeaway"):
        last = next((s for s in reversed(slides or []) if isinstance(s, dict)), {})
        got["takeaway"] = last.get("archetype") in ("closing", "end") or bool(_ENDS.search(_said(last)))
    return got


def missing(slides: list, w: dict) -> list[str]:
    """What the storyline leaves out of the request, as notes for the one revision the storyline gets."""
    if not w:
        return []
    got, out = _look(slides, w), []
    if got.get("picture") is False or got.get("stages") is False:
        out.append(f"no slide draws {_lower(w['subject'] or 'the subject')} as a {_form_name(w['form'])}"
                   + (f" with its stages {_and([x.lower() for x in w['stages']])}" if w["stages"] else "") + ": the request asks for it")
    elif got.get("picture") and not _shows(_body(slides)[0], w["form"]):
        out.append(f"the {_form_name(w['form'])} of the subject comes first after the summary: how it works before why it matters")
    if got.get("topics"):
        out.append(f"the request names {_and(got['topics'])} and no slide covers it")
    if got.get("takeaway") is False:
        out.append("the request asks for a closing takeaway: make it the last slide")
    return out


def cover_plan(story: dict, w: dict, can_draw: bool = True, may_add: bool = True, room: int = 99) -> dict:
    """Puts what the storyline left out into it, in place: the slide that shows how the subject works becomes the picture
    asked for, or one is added; its writer is told the stages; topics no slide names go to the last body slide; a deck
    with no takeaway gets one. Returns {"asked": ..., "added": [...]} for page_coverage.json."""
    slides = [s for s in (story or {}).get("slides") or [] if isinstance(s, dict)]
    if not w or not slides:
        return {}
    before, added, name_it = _look(slides, w), [], may_add
    may_add = may_add and room >= 4                             # a deck of one to three pages has no page to give
    if w["form"] and can_draw:
        _picture(slides, w, before, may_add, added)
    body = _body(slides)
    if before.get("takeaway") is False and may_add:
        slides.append({"node": "9.8", "section": "What to remember", "section_no": str((body[-1] if body else {}).get("section_no") or ""),
                       "title": f"What to remember about {_lower(w['subject'] or 'the subject')}", "archetype": "argument_only",
                       "visual": "takeaway in words", "intent": "argument", "evidence": [],
                       "needs": "The closing takeaway: write the title as the one sentence the reader should remember, with two or "
                                "three short points under it that the deck has shown. No action, no plan, no decision."})
        added.append("closing takeaway")
    if w.get("takeaway") and not slides[-1].get("asked"):
        slides[-1]["asked"] = "closing takeaway"
    if before.get("topics") and body:
        body[-1]["needs"] = (str(body[-1].get("needs") or "") + f" Also say what the subject means for {_and(before['topics'])} "
                             "(the request names it), in words where the facts give no figure.").strip()
        added.append("named: " + _and(before["topics"]))
    if w["subject"] and not w["own_cover"] and name_it:
        for s in slides[:1]:
            if s.get("archetype") == "cover" and not names_subject(s.get("title"), w):
                added.append(f"cover title: {w['subject']}")
                s["title"] = w["subject"]
    for s in slides:
        s.pop("decision", None)
    story["slides"] = slides
    after = _look(slides, w)
    return {"asked": {k: (not v if k == "topics" else v) for k, v in after.items()}, "added": added}


def _lower(s: str) -> str:
    return s[:1].lower() + s[1:] if re.match(r"(?i)(?:the|our|how)\b", s) else s


def _picture(slides: list, w: dict, before: dict, may_add: bool, added: list) -> None:
    form, body = w["form"], _body(slides)
    pic = next((s for s in body if _shows(s, form)), None)
    if pic is None:
        own = _stems(w["subject"]) | {_stem(x) for x in w["stages"]}

        def fits(s):
            t = _said(s)
            return (3 * len(re.findall(r"(?i)\bhow (?:it|the|water|[\w-]+) (?:\w+ )?(?:works?|moves?|flows?)\b|\bstages?\b|\bsteps?\b", t))
                    + 2 * sum(_stem(x) in _stems(t) for x in w["stages"])
                    + (1 if own and own & _stems(s.get("title")) and CYCLE.search(str(s.get("title") or "")) else 0))
        from . import vizgraph as VG
        free = [s for s in body if s.get("archetype") not in VG.PROTECTED]
        best = max(free, key=lambda s: (fits(s), -body.index(s)), default=None)
        if best is not None and (fits(best) >= 3 or not may_add):
            pic = best
        elif may_add:
            at = next((i for i, s in enumerate(slides) if s in body), len(slides))
            first = slides[at] if at < len(slides) else {}
            pic = {"node": "1.0", "section": first.get("section") or "How it works", "section_no": first.get("section_no") or "1",
                   "section_icon": first.get("section_icon"), "archetype": "grid", "evidence": [], "dashes": [],
                   "title": (f"{w['subject'] or 'The subject'} runs through {_and([x.lower() for x in w['stages']])}" if w["stages"]
                             else f"How {_lower(w['subject'] or 'it')} works, stage by stage"),
                   "needs": "Write the title as a full sentence that says how the subject works."}
            slides.insert(at, pic)
        else:
            return
        added.append(f"{_form_name(form)} on slide {pic.get('node')}")
    pic["visual"], pic["asked"] = _form_name(form), _form_name(form)
    if form == "cycle":
        pic["archetype"] = "cycle"
    if w["stages"]:
        pic["stages"] = w["stages"]
        pic["needs"] = re.sub(r"(?i)\b(?:three|four|five|six|[3-6])[- ](?:stage|step)s?\s+", "", str(pic.get("needs") or ""))
        pic["needs"] = (f"The stages, in this order, every one named: {_and(w['stages'])}. Each says what happens there, with its "
                        "figure where the facts give one. " + str(pic.get("needs") or "")).strip()
    elif not before.get("picture"):
        pic["needs"] = ("The subject's own stages in their order, 3 to 6, each named with what happens there. "
                        + str(pic.get("needs") or "")).strip()


# ------------------------------------------------------------------------------------------------ the written slides
def _entry(e) -> tuple[str, str, dict]:
    if not isinstance(e, dict):
        return str(e or ""), "", {}
    name = next((str(e[k]) for k in ("title", "label", "lead", "head", "name") if isinstance(e.get(k), str) and e[k].strip()), "")
    text = next((str(e[k]) for k in ("text", "detail", "value") if isinstance(e.get(k), (str, int, float)) and str(e[k]).strip()), "")
    kids = [k if isinstance(k, str) else str((k or {}).get("label") or (k or {}).get("text") or "") for k in
            (e.get("children") or e.get("bullets") or []) if isinstance(k, (str, dict))]
    if e.get("children") and kids:
        text = "; ".join([x for x in [text] + kids if x][:2])
    elif not text and kids:
        text = kids[0]
    for c in e.get("cells") or []:
        if not text and isinstance(c, dict):
            text = str(c.get("lead") or "")
    return re.sub(r"\*\*", "", name).strip(" :"), text, e


def _prov(e: dict) -> list:
    """The sources of an entry's own lines, when it has none itself."""
    return list(dict.fromkeys(str(p) for k in ("children", "bullets", "cells") for c in e.get(k) or [] if isinstance(c, dict)
                              for p in c.get("prov") or []))


def stage_steps(s: dict, names: list[str]) -> list[dict]:
    """The slide's own entries for the named stages, in the request's order; [] when it lists fewer than three of them."""
    best: list[dict] = []
    for src in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        for k in _LISTS:
            rows = [_entry(e) for e in src.get(k) or []] if isinstance(src.get(k), list) else []
            steps = []
            for nm in names[:6]:
                hit = next((r for r in rows if _stems(nm) and _stems(nm) <= _stems(r[0])), None)
                if hit:
                    steps.append({a: b for a, b in {"title": nm, "text": hit[1], "prov": hit[2].get("prov") or _prov(hit[2]),
                                                    "icon": hit[2].get("icon")}.items() if b})
            if len(steps) >= 3 and len(steps) > len(best):
                best = steps
    return best


def as_picture(s: dict, x: dict) -> dict | None:
    """A slide planned as a cycle and written as something else, drawn as the cycle: its own lines for the stages, or
    the stages the request names on their own. None when the stages are not known."""
    names = [str(n) for n in x.get("stages") or []][:6]
    steps = stage_steps(s, names)
    if len(steps) < len(names):
        have = {t["title"]: t for t in steps}
        steps = [have.get(n) or {"title": n} for n in names]
    if len(steps) < 3:
        return None
    keep = ("id", "node", "topic", "title", "title_prov", "subtitle", "source", "footnotes", "notes", "calcs", "takeaway",
            "section", "section_no", "section_icon", "_viz")
    out = {k: s[k] for k in keep if s.get(k)}
    out.update(archetype="cycle", steps=steps)
    if isinstance(s.get("bullets"), list) and s["bullets"]:
        out["bullets"] = s["bullets"][:3]
    return out


def names_subject(title, w: dict) -> bool:
    want = _stems(w.get("subject"))
    return not want or want <= _stems(title)


def plain(slides: list, w: dict) -> list[str]:
    """The finished pages of an explainer: no decision line, and a cover that names the subject."""
    done = []
    if not w:
        return done
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        ask = s.pop("decision", None) if s.get("archetype") == "executive_summary" else None
        if ask:
            said = str(ask.get("text") or "") if isinstance(ask, dict) else str(ask)
            if said and isinstance(s.get("notes"), str):              # the notes were written from the slide
                s["notes"] = "\n".join(x for x in s["notes"].split("\n") if said.strip(" .") not in x)
            done.append(f"slide {n}: the decision line was taken off (the request asks for no decision)")
        if n == 1 and s.get("archetype") == "cover" and w.get("subject") and not w.get("own_cover") and not names_subject(s.get("title"), w):
            if not s.get("subtitle"):
                s["subtitle"] = s.get("title")
            s["title"] = w["subject"]
            done.append("slide 1: the cover names the subject")
    return done
