"""What the turn's own checks found against what the reply says, and whether the file is the kind the user asked for.

Release report, Nov 2026 (the TAM, SAM and SOM slide, about 15 rounds): the user asked for a slide and got a PNG drawn
with Python. Reply after reply said "no overlaps" and "no gray text" over pictures that plainly had both. Three plain
rules, no model call, used by the look step (agent/look.py):

- wrong_kind(): the chat asked for a slide or deck and this turn made a picture and no .pptx. Unless the user asked
  for a picture, that is the wrong file: a slide is made with make_deck, which builds a real PowerPoint file and checks
  it (overlaps, text fit, gray text).
- found_lines(): what the checks of this turn found: the look's own measurements and reviewer, and the deck rules
  that failed on the last build (checks.py record).
- contradicted(): the reply says a problem is gone ("no overlaps", "no gray text") while a check found it. The agent
  is told once per turn, and must fix it or say plainly what is still wrong.
"""
from __future__ import annotations

import re
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SEP = "​"
IMG = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}

# The user asks for a picture outright: "as a PNG", "an image of the funnel", "export it to JPG".
_IMAGE_ASK = re.compile(
    r"\b(?:as|into|to|export(?:ed)?|save(?:d)?|give me|send me|make|create|draw|want|need|render|produce)\b"
    r"(?:\s+(?:it|this|that|them|the slide|the deck|a|an|one|single|high[- ]res(?:olution)?))*"
    r"\s+(?:png|jpe?g|svg|webp|gif|image|picture|graphic|screenshot|infographic)s?\b", re.I)


def _own_words(m: dict) -> str:
    """The user's own words in a chat message: not meshpool's hidden notes after the separator, not its nudges."""
    if not isinstance(m, dict) or m.get("role") != "user":
        return ""
    c = m.get("content")
    t = c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c or [] if isinstance(p, dict)
                                              and p.get("type") == "text")
    t = str(t or "").split(SEP)[0].strip()
    return "" if t.startswith(("[meshpool]", "[Meshpool]")) else t


def user_texts(messages) -> list[str]:
    return [t for t in (_own_words(m) for m in messages or []) if t]


def asked_for_slides(texts) -> bool:
    """Some message of the chat asks for a new slide or deck."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.office_intent import styled_deliverable
    for t in texts:
        try:
            if "presentation" in CAP.needs(t) or (styled_deliverable(t) and re.search(
                    r"\b(?:slides?|decks?|presentations?|pptx?|power ?points?|exhibits?)\b", t, re.I)):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


_GRAPHICS_ASK = re.compile(r"\b(?:with|include|including|add|use|using|insert|put|attach(?:ed)?|my|our|these|the)\s+(?:(?:some|a few|few|real|"
                           r"actual|good|more|your)\s+)?(?:graphics?|photos?|photographs?|pictures?|images?|illustrations?|"
                           r"artwork|screenshots?|logos?)\b", re.I)


def asked_for_image(texts) -> bool:
    return any(_IMAGE_ASK.search(t) for t in texts)


def asked_for_graphics(texts) -> bool:
    """An image ask, or graphics, photos or pictures to go on the slides."""
    return asked_for_image(texts) or any(_GRAPHICS_ASK.search(t) for t in texts)


def wrong_kind(texts, made, root=None) -> str:
    """A finding when the chat asked for a slide or deck and this turn made pictures and no .pptx; "" otherwise (also
    when the user asked for a picture)."""
    pics = [Path(f) for f in made or [] if Path(f).suffix.lower() in IMG]
    if not pics or not asked_for_slides(texts) or asked_for_image(texts):
        return ""
    if any(Path(f).suffix.lower() in (".pptx", ".ppt", ".odp") for f in made or []):
        return ""                                       # the deck is there; a picture beside it is an export
    names = ", ".join(p.name for p in pics[:3])
    return (f"The user asked for a slide, and this turn made a picture ({names}) and no PowerPoint file. A slide is a "
            ".pptx: make it with make_deck (or office_task with the slides engine), which builds a real PowerPoint "
            "file and checks it for overlaps, text that does not fit and gray text. Give a picture only if the user "
            "asks for one, exported from the deck with convert_document. Delete the picture or keep it out of the "
            "reply.")


# A reply that says a problem is gone. Kept narrow: a claim about the result, not any sentence with "overlap" in it.
_CLAIM = {
    "overlap": re.compile(
        r"\b(?:no|zero|without(?: any)?)\s+(?:more\s+|remaining\s+|longer\s+)?(?:overlap\w*|collisions?|clashes)\b|"
        r"\bnothing\s+(?:\w+\s+){0,2}?(?:overlaps|collides|touches|clashes|runs (?:off|into))\b|"
        r"\bno longer (?:overlap\w*|collid\w*|touch\w*|run\w* into)\b|"
        r"\b(?:text|everything|all (?:the )?text|every (?:element|label|line))\s+(?:now\s+)?(?:stays?|sits?|fits?)\s+"
        r"(?:clear|cleanly|inside|within)\b", re.I),
    "gray": re.compile(
        r"\bno\s+(?:more\s+|remaining\s+)?gr[ae]y(?:\s+text)?\b|\bnot\s+gr[ae]y\b|\bwithout\s+(?:any\s+)?gr[ae]y\b|"
        r"\bremoved?\s+(?:all|every)(?:\s+bit\s+of)?\s+(?:the\s+)?gr[ae]y\b|\bno\s+text\s+is\s+gr[ae]y\b", re.I),
}
_FOUND = {
    "overlap": re.compile(r"overlap|collid|collision|clash|cross(?:es|ing) (?:the|a|its)|runs? (?:into|off|past)|"
                          r"outside (?:its|the) box|off the (?:slide|page)|past the edge|cut off|touch", re.I),
    "gray": re.compile(r"gr[ae]y|low contrast|too little contrast|contrast", re.I),
}
_WHAT = {"overlap": "nothing overlaps", "gray": "there is no gray text"}


def found_lines(st: dict | None, run_id: str = "") -> list[str]:
    """What this turn's checks found: the last look's measurements, the reviewer's problems, and the deck rules that
    failed on the last build (checks.py, read only)."""
    out: list[str] = []
    st = st or {}
    res = st.get("last") or {}
    for f in res.get("findings") or []:
        out.append(f"{f.get('sel') + ': ' if f.get('sel') else ''}{f.get('msg', '')}")
    for v in (st.get("evals") or [])[-1:]:
        for p in v.get("problems") or []:
            if isinstance(p, dict):
                out.append(f"{p.get('what', '')}" + (f" ({p['where']})" if p.get("where") else ""))
    if run_id:
        try:
            from meshpool_harness import checks as CK
            out += CK.summary(run_id).get("details") or []
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.claims.found_lines")
    return [x.strip() for x in out if x and x.strip()]


def contradicted(reply: str, found: list[str]) -> list[tuple[str, str]]:
    """(what the reply says, what a check found) for each claim a check contradicts."""
    text = str(reply or "")
    out = []
    for k, rx in _CLAIM.items():
        if not rx.search(text):
            continue
        hit = next((f for f in found if _FOUND[k].search(f)), "")
        if hit:
            out.append((_WHAT[k], hit))
    return out


def nudge(pairs: list[tuple[str, str]]) -> str:
    lines = [f"- Your reply says {said}, but a check found: {f[:240]}" for said, f in pairs]
    return ("[meshpool] Your reply contradicts what meshpool's checks found:\n" + "\n".join(lines) + "\nDo not say "
            "it holds. Fix it and check again, or tell the user plainly what is still wrong. The user has not seen "
            "this draft, so write the reply as if it were the first one.")


# A picture the agent made only to look at its own work: a crop, a zoom, a half, a preview, a check render.
_SCRATCH_NAME = re.compile(r"(?:^|[_\-. ])(?:check|checks|crop|cropped|zoom|zoomed|preview|debug|test|tmp|temp|scratch|"
                           r"half|left|right|top|bottom|detail|closeup|close-up|inspect|verify|look|review|reviewed|"
                           r"render|rendered|snapshot|qa)(?:[_\-. \d]|$)", re.I)
OFFICE = {".pptx", ".pptm", ".xlsx", ".xlsm", ".docx", ".pdf"}


def scratch_pictures(added, reply: str, changed=()) -> list[Path]:
    """Pictures this turn added to the project folder only to check its own work: not named in the reply, while
    another file made this turn is (that one is the deliverable), or the turn made or changed a deck, workbook or
    document (changed: the turn's other files), and named as a check (crop, zoom, preview, check, review, render,
    left, right ...). Release report, Nov 2026: crops of the slide were left in the user's folder; 0.0.36: review
    pictures of an added slide were left next to the deck."""
    pics = [Path(f) for f in added or [] if Path(f).suffix.lower() in IMG and Path(f).is_file()]
    if not pics:
        return []
    text = str(reply or "")
    named = {Path(f).name for f in added or [] if Path(f).name in text}
    office = {Path(f).name for f in list(added or []) + list(changed or []) if Path(f).suffix.lower() in OFFICE}
    out = []
    for p in pics:
        if p.name in text:
            continue
        if ((named - {p.name}) or office) and _SCRATCH_NAME.search(p.stem):
            out.append(p)
    return out


# A deck, workbook or document saved again under a variant of its own name: "Board (updated).pptx", "Board-final.pptx"
_VARIANT = re.compile(r"^(?P<base>.+?)(?:\s*\(updated(?:\s+\d+)?\)|[\s_\-]+(?:final|draft|tmp|temp|v\d+)"
                      r"(?:[\s_\-]*\d+)?)+$", re.I)
_RUN_DIR = re.compile(r"^mh_out", re.I)


_SAVED = re.compile(r"\bSaved(?P<how> as| the PDF| the Word document)?: (?P<path>.+?\.(?:pptx|pptm|xlsx|xlsm|docx|pdf))"
                    r"(?P<asked> \(the file the user asked for)?(?=\.?(?:\s|<|$)|;)", re.I)


def note_result(agent, call: dict, out) -> None:
    """Remember the file a tool call of this turn was made for: what a conversion wrote, and a document, PDF or deck
    saved under the name the call gave. Such a file is a result, never a stray draft of another one: "Offer v1.docx"
    and "Offer v2.docx" turned into PDFs left one PDF, the other was put away without a word."""
    import json
    fn = call.get("function") or {}
    tool = str(fn.get("name") or "").rsplit("__", 1)[-1]
    if tool not in ("convert_document", "make_document", "make_pdf", "make_deck", "office_task", "office_job_status"):
        return
    m = _SAVED.search(str(out or ""))
    if not m:
        return
    p = Path(m["path"])
    if tool in ("make_document", "make_pdf"):
        try:
            given = json.loads(fn.get("arguments") or "{}").get("filename")
        except (ValueError, TypeError, AttributeError):
            return
        if not given or Path(str(given)).stem.lower() != p.stem.lower():
            return                                       # a name meshpool chose: it may be a draft
    elif tool != "convert_document" and not m["asked"]:
        return
    agent.__dict__.setdefault("_result_files", set()).add(str((Path(getattr(agent, "root", ".")) / p).resolve()))


def stray_files(added, reply: str, root) -> list[Path]:
    """Files this turn added to the project folder that are not the deliverable: an earlier save of the same file
    under a variant name ("Board (updated).pptx" beside "Board-final.pptx") when the reply names another of them (else
    the newest is the deliverable), and what `meshpool run` left in mh_out*/ . The user's own files (not added this
    turn) are never in the list. 0.0.36: "1 slide added to my deck" left "(updated)", "-final" and mh_out files."""
    root = Path(root)
    text = str(reply or "")
    files = [Path(f) for f in added or [] if Path(f).is_file()]
    out = []
    for f in files:
        try:
            rel = f.resolve().relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        if len(rel.parts) > 1 and _RUN_DIR.match(rel.parts[0]):
            out.append(f)
    groups: dict = {}
    for f in files:
        if f in out or f.suffix.lower() not in OFFICE:
            continue
        m = _VARIANT.match(f.stem)
        base = (m.group("base") if m else f.stem).strip().lower()
        groups.setdefault((str(f.parent), base, f.suffix.lower()), []).append(f)
    for (folder, base, suf), made in groups.items():
        family = list(made)
        for g in Path(folder).glob(f"*{suf}"):                 # the user's own file of that name is in the family
            m = _VARIANT.match(g.stem)
            if g not in family and (m.group("base") if m else g.stem).strip().lower() == base:
                family.append(g)
        if len(family) < 2:
            continue
        said = [f for f in family if f.name in text]
        try:
            keep = said or [max(family, key=lambda x: x.stat().st_mtime)]
        except OSError:
            continue
        out += [f for f in made if f not in keep]
    return out


# ---------- what the reply says about a deck against the deck itself ---------------------------------------------------
# p3 battery: "the funnel is reshaped" over a slide whose shapes had not moved (r2 item 1, turn 2); "the title still
# wraps" over a one-line title (r3 item 3, turn 2); "the duplicate share captions are gone" with "46% of TAM" printed
# twice (r3 item 1, turn 2); "light horizontal gridlines only" over a chart with none (r2 item 7, turn 2). The decks
# in the project folder are read at the start of the turn and again at its end (file hash, each slide's shapes, their
# place, size, text and colours), and four kinds of claim are checked, each only where the deck clearly says
# otherwise: a change to a slide that did not change, the title's line count (the slides engine's own layout
# measure), gridlines (the chart XML), and repeats gone while a text run still shows twice.
_TOL = 91440                       # 0.1 in: a shape that moved or grew less than this did not visibly change
_MAX_DECKS = 6
_MAX_BYTES = 40_000_000


def _shape_rec(sh) -> tuple:
    el = sh._element
    try:
        cols = tuple(sorted(set(el.xpath(".//a:srgbClr/@val | .//a:schemeClr/@val"))))
    except Exception:  # noqa: BLE001
        cols = ()
    text = sh.text_frame.text if getattr(sh, "has_text_frame", False) and sh.has_text_frame else ""
    return (sh.name or "", sh.shape_type and int(sh.shape_type) or 0, sh.left or 0, sh.top or 0, sh.width or 0,
            sh.height or 0, text, cols)


# Marks a reply can say it removed, by the shape names the slides engine gives them (chartforms.py, render.py).
_MARK_NAMES = {
    "arrow": re.compile(r"^ov_(?:Cagr|Delta)Arrow|^ov_ArrowLevel"),
    "bracket": re.compile(r"^ov_Bracket"),
    "cagr": re.compile(r"^ov_Cagr"),
    "delta": re.compile(r"^ov_Delta"),
    "total": re.compile(r"^ov_(?:Stack|Mekko)Total"),
    "footnote": re.compile(r"(?i)footnote"),
    "source": re.compile(r"(?i)^source(?!rule)"),
    "subtitle": re.compile(r"(?i)subtitle"),
}
_MARK_WORDS = (       # (mark, what the reply calls it, what to call it back)
    ("bracket", re.compile(r"\bbrackets?\b", re.I), "bracket"),
    ("arrow", re.compile(r"\barrows?\b", re.I), "arrow"),
    ("cagr", re.compile(r"\bcagr\b", re.I), "CAGR mark"),
    ("delta", re.compile(r"\bdeltas?\b|\bdifference (?:arrow|bracket|pill|marker|label)s?\b", re.I), "difference mark"),
    ("legend", re.compile(r"\blegends?\b", re.I), "legend"),
    ("footnote", re.compile(r"\bfoot ?notes?\b", re.I), "footnote"),
    ("source", re.compile(r"\bsources? (?:line|note|text|footer|credit)s?\b", re.I), "source line"),
    ("subtitle", re.compile(r"\bsub-?titles?\b", re.I), "subtitle"),
    ("total", re.compile(r"\b(?:(?:stack|column|bar) )?totals?\b", re.I), "total label"),
    ("data labels", re.compile(r"\b(?:data|value) labels?\b", re.I), "value label"),
)
_REMOVED = re.compile(r"\b(?:remov(?:e[ds]?|ing)|gone|dropp(?:ed|ing)|delet(?:e[ds]?|ing)|taken (?:off|out|away)|"
                      r"took (?:off|out)|cleared|got rid of|stripped|hidden|turned off|switched off|no longer "
                      r"(?:\w+ ){0,2}?(?:shown|drawn|visible|present|there|appears?|has|have|on|in))\b|"
                      r"\b(?:there (?:is|are) )?no (?:\w+ )?(?:" + "|".join(
                          r"brackets?|arrows?|cagr|legends?|foot ?notes?|sub-?titles?|"
                          r"(?:data|value) labels?|sources? (?:line|note)".split("|")) + r")\b", re.I)
_NOT_REMOVED = re.compile(r"(?i)\b(?:not|never|didn't|did not|couldn't|could not|can't|cannot|unable|still|kept|"
                          r"keeps?|stays?|isn't|aren't|wasn't|weren't|can|could|would|should|if|want|offer|ask)\b")


def deck_signature(path) -> dict | None:
    """{"sha", "slides": [[shape record, ...], ...], "paras": [[paragraph text, ...]], "grid": [bool per slide]} of
    a .pptx, or None when it cannot be read."""
    import hashlib
    p = Path(path)
    try:
        if not p.is_file() or p.stat().st_size > _MAX_BYTES:
            return None
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        from pptx import Presentation
        prs = Presentation(str(p))
    except Exception:  # noqa: BLE001 - a deck that cannot be read is not checked
        return None
    slides, paras, grid, titles, marks = [], [], [], [], []
    for sl in prs.slides:
        recs, ps, g, title, mk = [], [], False, "", {}
        for sh in sl.shapes:
            recs.append(_shape_rec(sh))
            for key, rx in _MARK_NAMES.items():
                if rx.search(sh.name or "") and not (key == "subtitle" and "rule" in (sh.name or "").lower()):
                    mk.setdefault(key, []).append(sh.name)
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                ps += ["".join(r.text for r in par.runs).strip() for par in sh.text_frame.paragraphs]
                if sh.is_placeholder and getattr(sh.placeholder_format, "type", None) in (1, 3) and not title:
                    title = sh.text_frame.text.strip()
            if re.search(r"grid", sh.name or "", re.I):
                g = True
            if getattr(sh, "has_chart", False) and sh.has_chart:
                try:
                    xml = sh.chart.part.blob.decode("utf-8", "replace")
                    g = g or bool(re.search(r"<c:(?:major|minor)Gridlines\b", xml))
                    if re.search(r"<c:legend\b", xml):
                        mk.setdefault("legend", []).append("the chart legend")
                    if re.search(r'<c:showVal val="1"\s*/>', xml):
                        mk.setdefault("data labels", []).append("the chart's value labels")
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "agent.claims.deck_signature")
        slides.append(recs)
        paras.append([x for x in ps if x])
        grid.append(g)
        titles.append(title)
        marks.append(mk)
    return {"sha": sha, "slides": slides, "paras": paras, "grid": grid, "titles": titles, "marks": marks}


def deck_snapshots(root, limit: int = _MAX_DECKS) -> dict:
    """{file name: deck_signature} of the most recently changed .pptx files at the top of the project folder."""
    try:
        decks = sorted((p for p in Path(root).glob("*.pptx") if not p.name.startswith(("~$", "."))),
                       key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        return {}
    out = {}
    for p in decks:
        sig = deck_signature(p)
        if sig:
            out[p.name] = sig
    return out


def _moved(a: list, b: list) -> bool:
    """Shapes added, removed, or moved or resized by more than 0.1 in between two versions of a slide."""
    if len(a) != len(b):
        return True
    byname = {}
    for r in a:
        byname.setdefault(r[0], []).append(r)
    for r in b:
        olds = byname.get(r[0]) or []
        if not olds:
            return True
        o = min(olds, key=lambda o: sum(abs(o[k] - r[k]) for k in (2, 3, 4, 5)))
        olds.remove(o)
        if any(abs(o[k] - r[k]) > _TOL for k in (2, 3, 4, 5)):
            return True
    return False


def _restyled(a: list, b: list) -> bool:
    return sorted(r[7] for r in a) != sorted(r[7] for r in b)


_CHANGE = re.compile(
    r"\b(?:reshap\w*|resiz\w*|redr[ae]wn?|re-?laid|re-?spaced|re-?arranged|repositioned|realigned|moved|widened|"
    r"narrowed|enlarged|shr[au]nk|spread (?:out|evenly)|evenly spaced|even(?:ly)? spac\w*|now (?:sits?|nest\w*|"
    r"runs?|spans?|stretch\w*|shrinks?|tapers?)|(?:bigger|larger|smaller|wider|narrower|taller|shorter) than before|"
    r"more (?:room|space|air)|looks? better|cleaner layout)\b", re.I)
_NEG = re.compile(r"\b(?:not|no|never|didn't|did not|couldn't|could not|unchanged|still|stays?|kept|left)\b", re.I)
_TITLE_WRAPS = re.compile(r"\b(?:title|heading|headline)\b[^.;\n]{0,80}?\b(?:wraps?|wrapping|two[- ]line|"
                          r"(?:on|onto|over|to|across) (?:two|2|a second) lines|breaks? onto|spills? (?:onto|over))\b",
                          re.I)
_TITLE_ONE = re.compile(r"\b(?:title|heading|headline)\b[^.;\n]{0,60}?\b(?:fits?|sits?|is|stays?|now)\b[^.;\n]{0,20}?"
                        r"\b(?:on )?(?:one|a single|1) line\b", re.I)
_GRID = re.compile(r"\bgrid ?lines?\b", re.I)
_NO_GRID = re.compile(r"\b(?:no|without|removed?|drop(?:ped)?|off|none)\b[^.;\n]{0,30}\bgrid ?lines?\b|"
                      r"\bgrid ?lines?\b[^.;\n]{0,20}\b(?:removed|gone|off|dropped)\b", re.I)
_DUPES_GONE = re.compile(r"\b(?:duplicat\w*|repeat\w*|doubled?|printed twice|appear\w* twice|shown twice)\b[^.;\n]{0,60}?"
                         r"\b(?:gone|removed|no longer|fixed|cleared|dropped|deleted)\b|\bno (?:more |longer any )?"
                         r"(?:duplicat\w*|repeat\w*)\b|\bnothing (?:is )?(?:repeated|duplicated|printed twice)\b|"
                         r"\b(?:removed|dropped|deleted|cut) the (?:\w+ ){0,3}?(?:duplicat\w*|repeat\w*)", re.I)
_SLIDE_NO = re.compile(r"\bslides? (\d{1,2})\b", re.I)
_FIGURE = re.compile(r"\d")


def _sentences(text: str) -> list[str]:
    t = re.sub(r"[*_`#>]", "", str(text or ""))
    out = []
    for para in re.split(r"\n\s*\n|\n(?=\s*(?:[-*+]|\d+[.)])\s)", t):
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(para.split())) if s.strip()]
    return out


def _title_lines(path: str) -> list[int | None]:
    """Each slide's title line count from the slides engine's layout measure (engines/forge/measure_pptx)."""
    try:
        from engines.forge import measure_pptx as M
    except Exception:  # noqa: BLE001
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from engines.forge import measure_pptx as M
        except Exception:  # noqa: BLE001
            return []
    try:
        m = M.measure(str(path))
    except Exception:  # noqa: BLE001
        return []
    out = []
    for s in m.get("slides") or []:
        t = next((sh for sh in s.get("shapes") or [] if sh.get("role") == "title"), None)
        out.append(((t or {}).get("overflow") or {}).get("lines") if t else None)
    return out


def _repeats(paras: list[str]) -> list[str]:
    """Text runs a slide shows twice: a paragraph with a figure, at least six characters, word for word."""
    seen, out = {}, []
    for p in paras:
        k = " ".join(p.split()).lower()
        if len(k) >= 6 and _FIGURE.search(k) and len(k.split()) <= 12:
            seen[k] = seen.get(k, 0) + 1
            if seen[k] == 2:
                out.append(p.strip())
    return out


def _revised_slides(tool_text: str) -> set[int]:
    m = re.findall(r"(?i)\bRebuilt slides? ([\d][\d, and]*)", tool_text or "")
    return {int(x) for g in m for x in re.findall(r"\d+", g)}


def _removal_marks(sent: str) -> list[tuple[str, str]]:
    """[(mark, name)] the sentence says were removed: a mark word in a clause that has a removal word, with no
    "not", "still" or "can" before it ("the trend bracket and arrow are gone"). A question is not a claim."""
    if sent.rstrip().endswith("?"):
        return []
    out = []
    for clause in re.split(r"(?i);|\bbut\b|\bwhile\b|\bhowever\b|\bthough\b", sent):
        rm = _REMOVED.search(clause)
        if not rm or _NOT_REMOVED.search(clause[:rm.start()][-40:]) or _NOT_REMOVED.search(clause[rm.start():rm.end()]):
            continue
        for key, rx, name in _MARK_WORDS:
            if rx.search(clause) and (key, name) not in out:
                out.append((key, name))
    return out


def deck_contradicted(reply: str, before: dict | None, root, since: float = 0.0, tool_text: str = "") -> list:
    """(what the reply says, what the deck shows) for each claim about a deck that the deck contradicts. before:
    deck_snapshots() at the start of the turn; the decks are read again now. Only decks made or changed this turn
    are checked, and a change is checked only on a deck that was there before."""
    sents = _sentences(reply)
    if not sents:
        return []
    want = any(_CHANGE.search(s) or _TITLE_WRAPS.search(s) or _TITLE_ONE.search(s) or _GRID.search(s)
               or _DUPES_GONE.search(s) or _removal_marks(s) for s in sents)
    if not want:
        return []
    before = before or {}
    now = {}
    try:
        cands = [p for p in Path(root).glob("*.pptx") if not p.name.startswith(("~$", "."))]
    except OSError:
        cands = []
    for p in cands:
        try:
            if p.name not in before and p.stat().st_mtime < since:
                continue
        except OSError:
            continue
        sig = deck_signature(p)
        if sig and (p.name not in before or before[p.name]["sha"] != sig["sha"] or p.stat().st_mtime >= since):
            now[p.name] = (p, sig)
    if not now:
        return []
    named = [n for n in now if n in str(reply)]
    decks = [now[n] for n in named] if named else list(now.values()) if len(now) == 1 else []
    if not decks:
        return []
    revised = _revised_slides(tool_text)
    out: list[tuple[str, str]] = []
    lines_cache: dict = {}

    def slides_of(sent: str, n_slides: int) -> list[int]:
        got = [int(x) for x in _SLIDE_NO.findall(sent) if 0 < int(x) <= n_slides]
        if got:
            return got
        if n_slides == 1:
            return [1]
        return sorted(x for x in revised if 0 < x <= n_slides)

    for path, sig in decks:
        old = before.get(path.name)
        n_sl = len(sig["slides"])
        for sent in sents:
            said = sent if len(sent) <= 160 else sent[:157] + "..."
            # a change to a slide that did not change
            if old and _CHANGE.search(sent) and not _NEG.search(sent[:_CHANGE.search(sent).start()][-40:]):
                for k in slides_of(sent, n_sl):
                    if k > len(old["slides"]):
                        continue
                    a, b = old["slides"][k - 1], sig["slides"][k - 1]
                    if not _moved(a, b) and not (re.search(r"(?i)colou?r|restyl|gr[ae]y|darker|lighter|bolder", sent)
                                                 and _restyled(a, b)):
                        why = (f"no shape on slide {k} of {path.name} moved or changed size by more than 0.1 in "
                               "since the start of this turn")
                        if k in revised:
                            why += " (the slides engine rebuilt it, but the layout came back the same)"
                        out.append((f'"{said}"', why))
                        break
            # the title's line count
            wraps, one = _TITLE_WRAPS.search(sent), _TITLE_ONE.search(sent)
            neg = wraps and re.search(r"(?i)\bno longer\b|\bnot\b|\bnever\b|n't\b",
                                      sent[max(0, wraps.start() - 15):wraps.end()])
            if neg:                                       # "the title no longer wraps": a one-line claim
                one, wraps = one or wraps, None
            if wraps or one:
                if path not in lines_cache:
                    lines_cache[path] = _title_lines(str(path))
                for k in slides_of(sent, n_sl) or list(range(1, n_sl + 1)):
                    got = lines_cache[path][k - 1] if k - 1 < len(lines_cache[path]) else None
                    if got is None:
                        continue
                    if wraps and got == 1:
                        out.append((f'"{said}"', f"the title of slide {k} sets on one line: "
                                    f"\"{sig['titles'][k - 1][:90]}\""))
                        break
                    if one and not wraps and got >= 2:
                        out.append((f'"{said}"', f"the title of slide {k} sets on {got} lines"))
                        break
            # gridlines
            if _GRID.search(sent):
                ks = slides_of(sent, n_sl) or list(range(1, n_sl + 1))
                has = any(sig["grid"][k - 1] for k in ks)
                charts = any(r[1] == 3 for k in ks for r in sig["slides"][k - 1])     # 3: a chart
                if _NO_GRID.search(sent):
                    if has:
                        out.append((f'"{said}"', "the chart still has gridlines"))
                elif charts and not has and not _NEG.search(sent[:_GRID.search(sent).start()][-30:]):
                    out.append((f'"{said}"', f"no chart on slide {', '.join(map(str, ks))} has gridlines"))
            # repeats gone
            if _DUPES_GONE.search(sent):
                for k in slides_of(sent, n_sl) or list(range(1, n_sl + 1)):
                    rep = _repeats(sig["paras"][k - 1])
                    if rep:
                        out.append((f'"{said}"', f"slide {k} still shows \"{rep[0][:60]}\" twice"))
                        break
            # a mark said to be removed that the deck still draws
            gone = _removal_marks(sent)
            if gone:
                ks = [x for x in _SLIDE_NO.findall(sent) if 0 < int(x) <= n_sl]
                ks = [int(x) for x in ks] or ([1] if n_sl == 1 else sorted(x for x in revised if 0 < x <= n_sl))
                for k in ks:
                    mk = (sig.get("marks") or [])[k - 1] if k - 1 < len(sig.get("marks") or []) else {}
                    still = [(name, mk[key]) for key, name in gone if mk.get(key)]
                    if not still:
                        continue
                    seen_n, parts = set(), []
                    for name, shapes in still:
                        if shapes[0] not in seen_n:
                            seen_n.add(shapes[0])
                            parts.append(f"the {name} ({', '.join(dict.fromkeys(shapes[:2]))})")
                    out.append((f'"{said}"', f"slide {k} of {path.name} still has " + " and ".join(parts)))
                    break
    seen, uniq = set(), []
    for p in out:
        if p[1] not in seen:
            seen.add(p[1])
            uniq.append(p)
    return uniq[:4]


def deck_nudge(pairs: list[tuple[str, str]]) -> str:
    lines = [f"- You wrote {said}, but {f}." for said, f in pairs]
    return ("[meshpool] Your reply says things the deck does not show:\n" + "\n".join(lines) + "\nChange the deck "
            "and check it again, or write the reply again so it says only what the deck shows. The user has not seen "
            "this draft, so write the reply as if it were the first one.")
