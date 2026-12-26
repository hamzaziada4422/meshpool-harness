"""Forge deck engine: request (+ input files) -> consulting-grade .pptx in the output folder.

The model writes the storyline and the slide content as JSON; the forge renderer applies the design system
(engines/forge/render.py) and validate_pptx checks the rendered file. Used by `meshpool run --engine forge` and
`--engine slides` (engines/slides/engine.py is a thin entry to this module).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from pathlib import Path
from engines.forge.named_deck import named_slides
from engines.forge.slide_scope import asked as slides_asked
from meshpool_harness.core.swallowed import swallowed


def _inputs(workdir: str, files: list[str] | None) -> list[str]:
    """The files given with the request; with none given (the CLI), the input files in the work folder."""
    if files:
        return list(files)
    ours = _not_given(Path(workdir))
    return [str(f) for f in sorted(Path(workdir).iterdir()) if f.is_file() and not f.name.startswith(".") and f.name not in ours
            and f.suffix.lower() in (".md", ".txt", ".pdf", ".docx", ".pptx", ".potx", ".xlsx", ".csv")]


def _not_given(folder: Path) -> set[str]:
    """What the app itself put in a job folder: the request it wrote there and the decks it made. Read as attachments, they made
    every figure of the assistant's own request "from the user's file": no invented one was caught (24 Dec 2026)."""
    try:
        rec = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()                                    # not a job folder: the user's own, every file of it is theirs
    if not isinstance(rec, dict):
        return set()
    given = {Path(str(x)).name for k in ("inputs", "paths") for x in rec.get(k) or [] if isinstance(x, str)}
    made = {"request.txt", "deck.pptx"} | {Path(str(x)).name for x in rec.get("delivered") or [] if isinstance(x, str)}
    return made - given


def figures_sentence(res: dict) -> str:
    """Where the deck's figures come from, for the reply: the slides whose figures are illustrative (a deck with no
    source file, grounded.label_unsourced), or, when nothing was flagged, the request and the cited web sources. The
    first-hour reply said "I made none up" over market figures from a report nobody gave."""
    if res.get("sizing") == "assumptions":            # never an empty sizing, never estimates passed off as data
        return (" No published figure sized all of this market, so the slide sizes TAM, SAM and SOM from stated "
                "assumptions where no source does, and shows the method in a footnote. Tell the user which figures "
                "are estimates from those assumptions and which are sourced.")
    some = {int(n) for n in res.get("illustrative_some") or []}
    illus = [int(n) for n in res.get("illustrative") or [] if int(n) not in some]
    if some and not illus:                            # some figures sourced, some not: the slide says which
        many = len(some) > 1
        return (f" Some figures on slide{'s' if many else ''} {', '.join(map(str, sorted(some)))} are not from a file "
                f"the user gave or a cited source; {'those slides say' if many else 'that slide says'} which, and the "
                "rest are from the cited sources. Tell the user which figures; never say none were made up.")
    if illus:
        many = len(illus) > 1
        return (f" The figures on slide{'s' if many else ''} {', '.join(map(str, illus))} are illustrative: no file the "
                f"user gave and no cited source states them, and {'those slides say' if many else 'that slide says'} "
                "so. Tell the user which slides; never say the figures are real or that none were made up.")
    if res.get("source_files") or (res.get("rules") or {}).get("P29") == "fail":
        return ""
    return (" Every figure on the slides is from the request" + (" or the web sources cited on the slides"
                                                                  if res.get("web_sources") else "") + ".")


BRIEF_CHARS = 20000                                          # of one attached file


def _long_table(p: Path) -> str:
    """A table of more rows than the brief can show, added up by code from every row (whole.py); "" for any other file."""
    if p.suffix.lower() not in (".csv", ".tsv", ".xlsx", ".xlsm"):
        return ""
    try:
        from engines.forge import whole
        return whole.in_brief(p, BRIEF_CHARS)
    except Exception as e:  # noqa: BLE001 - the plain reader still reads it
        swallowed(e, "forge.engine.long_table")
        return ""


def _headed(p: Path, what: str = "") -> str:
    """The file's name over its text; a deck this app drew is said to be an earlier version, so it is never cited as a source."""
    from engines.forge.brand_guard import made_by_us
    from engines.forge.truth import EARLIER
    what = EARLIER if p.suffix.lower() == ".pptx" and made_by_us(p) else what
    return f"{p.name} ({what})" if what else p.name


def _brief(task: str, workdir: str, files: list[str] | None) -> str:
    import time
    # the model does not know the date: without this a cover reads "March 2026" in November
    parts = [task, f"(Today is {time.strftime('%d %B %Y')}. Date the cover {time.strftime('%B %Y')} unless the brief "
                   "gives another date.)"]
    for f in _inputs(workdir, files):
        p = Path(f)
        try:
            if p.suffix.lower() in (".md", ".txt"):          # a CSV goes to the reader: "580,690,13900" was read as 580,690
                text = p.read_text(errors="replace")
            else:
                from meshpool_harness import docread
                text = _long_table(p) or docread.extract(p)
        except Exception as e:  # an unreadable input is reported, not fatal
            text = f"[could not read {p.name}: {type(e).__name__}]"
        if len(text) > BRIEF_CHARS:                           # said, not hidden: the writer took a part for the whole
            text = text[:BRIEF_CHARS].rsplit("\n", 1)[0] + (f"\n[{p.name} goes on: only its first part is here. State no total, count, \"only\" or "
                                                             "\"none\" of the whole file, and say on the slide that it covers the first part]")
        parts.append(f"\n--- {_headed(p)} ---\n{text}")
    return "\n".join(parts)


def theme_from(task: str):
    """'ocean theme', 'palette: forest', 'sans fonts', 'accent #7C3AED' in the request -> a theme spec (or None)."""
    from engines.forge.template import FONT_PAIRS, PALETTES
    t = task.lower()
    spec = {}
    m = re.search(r"\b(" + "|".join(PALETTES) + r")\b\s*(?:theme|palette|colou?rs?|look)|(?:theme|palette|colou?rs?)\s*[:=]?\s*(" + "|".join(PALETTES) + r")\b", t)
    if m:
        spec["palette"] = m.group(1) or m.group(2)
    f = re.search(r"\b(" + "|".join(FONT_PAIRS) + r")\s*fonts?\b|fonts?\s*[:=]?\s*(" + "|".join(FONT_PAIRS) + r")\b", t)
    if f:
        spec["fonts"] = f.group(1) or f.group(2)
    a = re.search(r"accent\s*(?:colou?r)?\s*[:=]?\s*#?([0-9a-f]{6})\b", t)
    if a:
        spec["accent1"] = a.group(1)
    return spec or None


LIKE_THESE = re.compile(r"(?i)\b(?:same|this|that|their|these|the attached|our)\s+(?:style|look|format|template|"
                        r"branding|design)\b|\b(?:like|match(?:es|ing)?|based on|copy)\s+(?:this|that|these|the "
                        r"attached|the old|our old|the existing|our existing)\s+(?:decks?|presentations?|slides?|"
                        r"templates?)\b|\bas (?:a )?template\b")


# An attached deck plus any word about its look is a request to follow it ("The attached PowerPoint is just a template: follow its
# design"): LIKE_THESE alone missed exactly that sentence, so three template runs in a row built in the default design.
LOOK_WORDS = re.compile(r"(?i)\b(?:template|design|style|look|brand(?:ing)?|theme|layouts?|colou?rs?|fonts?|house style)\b")


def asks_for_look(task: str, decks: list | None) -> bool:
    from engines.forge.follow import TEMPLATE_NAME          # a file that says it is a template is one, whatever the words are
    return bool(decks) and bool(LIKE_THESE.search(task or "") or LOOK_WORDS.search(task or "")
                                or any(str(d).lower().endswith(".potx") or TEMPLATE_NAME.search(Path(d).name) for d in decks))


def once_only(prof: dict | None, answer: str) -> str:
    """A template attached in a chat was used for this deck alone: the reply says so, and where to keep it."""
    src = (prof or {}).get("source_deck")
    if not src or "NOT used" in answer:
        return ""
    return (f" The look of {Path(str(src)).name} is used for this deck only. To use it for every new deck, the user adds the file in "
            "Settings, Company and brand.")


LOOK_PROBLEM: dict = {"why": None, "note": None}   # why a requested company look could not be applied, and what of the
#                                                   request was not applied within it (each said plainly in the reply)


def verify_deck(pptx: str, template: str | None) -> dict:
    """What is true of the saved file, read from the file: empty pages, the template's own cover and closing layouts, and its
    theme colours. The reply states these and nothing the model claimed (Hamza, 9 Dec: 'said it used the template when it
    didn't', 'half the slides were empty and he called it done')."""
    out = {"empty": [], "cover_on_template": None, "closing_on_template": None, "template_layouts": None, "theme_match": None}
    try:
        from pptx import Presentation
        prs = Presentation(str(pptx))
        for i, sl in enumerate(prs.slides, 1):
            body = 0
            for sh in sl.shapes:
                if sh.is_placeholder and sh.placeholder_format.type is not None and "TITLE" in str(sh.placeholder_format.type):
                    continue
                if sh.name == "ov_Logo":
                    continue
                if getattr(sh, "has_chart", False) and sh.has_chart or getattr(sh, "has_table", False) and sh.has_table or sh.shape_type == 13:
                    body += 99
                elif sh.has_text_frame:
                    body += len(sh.text_frame.text.split())
                elif sh.shape_type == 6:
                    body += 10
            if i > 1 and body < 12 and not re.search(r"(?i)closing|thank|end|contact|disclaimer", sl.slide_layout.name or "") and sl._element.cSld.get("name") != "ov_closing":
                out["empty"].append(i)
        if template:
            tp = Presentation(str(template))
            want = {l.name for l in tp.slide_layouts if l.name}
            got = {l.name for l in prs.slide_layouts if l.name}
            out["template_layouts"] = bool(want and want <= got and not want <= {"Title Slide", "Title and Content", "Section Header", "Two Content", "Comparison", "Title Only", "Blank"})
            if not out["template_layouts"] and want and want <= {"Blank"}:                   # a slide-based template: its pictures (logo, photo) must be in the file
                import hashlib as _h
                def _imgs(pr):
                    s_ = set()
                    for sl_ in list(pr.slides)[:1] + list(pr.slides)[-1:]:
                        for sh_ in sl_.shapes:
                            if sh_.shape_type == 13:
                                s_.add(_h.md5(sh_.image.blob).hexdigest())
                    return s_
                _t = _imgs(tp)
                out["template_layouts"] = bool(_t and _t & _imgs(prs))
            slides = list(prs.slides)
            if slides:
                _dflt = {"Title Slide", "Title and Content", "Section Header", "Two Content", "Comparison", "Title Only", "Blank",
                         "Content with Caption", "Picture with Caption", "Title and Vertical Text", "Vertical Title and Text"}
                out["cover_on_template"] = slides[0]._element.cSld.get("name") == "ov_cover" or (slides[0].slide_layout.name in want and slides[0].slide_layout.name not in _dflt)
                out["closing_on_template"] = slides[-1]._element.cSld.get("name") == "ov_closing" or bool(re.search(r"(?i)closing|thank|end|contact|back|disclaimer", slides[-1].slide_layout.name or "")) and slides[-1].slide_layout.name in want
    except Exception as e:  # noqa: BLE001 - a check that cannot run says nothing
        swallowed(e, "forge.engine.verify_deck")
    return out


def ensure_closing(pptx: str, template: str | None) -> bool:
    """A deck built on a client's master ends on the master's own closing layout (a layout named closing, thank you, end or
    contact) when it has one. True when a closing slide was added."""
    if not template:
        return False
    try:
        from pptx import Presentation
        prs = Presentation(str(pptx))
        sl = list(prs.slides)
        from engines.forge.client_frame import CLOSING_RX as pat
        if not sl or pat.search(sl[-1].slide_layout.name or "") or sl[-1]._element.cSld.get("name") == "ov_closing":
            return False
        want = {l.name for l in Presentation(str(template)).slide_layouts}
        lay = [l for l in prs.slide_layouts if pat.search(l.name or "") and l.name in want]
        if not lay:
            return False
        ns = prs.slides.add_slide(lay[0])
        ns._element.cSld.set("name", "arch:end")          # the checks hold a closing page to its own layout, not to the content pages'
        for ph in list(ns.placeholders):
            if "TITLE" in str(ph.placeholder_format.type):
                ph.text_frame.text = "Thank you"
            elif ph.has_text_frame and not ph.text_frame.text.strip():
                ph._element.getparent().remove(ph._element)
        prs.save(str(pptx))
        return True
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.engine.ensure_closing")
        return False


def verified_sentence(v: dict, template: str | None) -> str:
    """The reply's statement about the file, from verify_deck only."""
    bits = []
    if v.get("empty"):
        bits.append("NOT DONE: slide%s %s ha%s a title and no content" % ("s" if len(v["empty"]) > 1 else "", ", ".join(map(str, v["empty"])), "ve" if len(v["empty"]) > 1 else "s"))
    if template:
        ok = []
        if v.get("template_layouts"): ok.append("the template's layouts are in the file")
        if v.get("cover_on_template"): ok.append("the cover is on its cover layout")
        if v.get("closing_on_template"): ok.append("the closing slide is on its closing layout")
        miss = [m for m, k in (("the template's layouts", "template_layouts"), ("a cover on the template's cover layout", "cover_on_template"),
                               ("a closing slide on the template's closing layout", "closing_on_template")) if v.get(k) is False]
        if ok: bits.append("Checked in the file: " + ", ".join(ok))
        if miss: bits.append("Not found in the file: " + ", ".join(miss))
    return (" " + ". ".join(bits) + ".") if bits else ""


def look_notice(look: dict | None, pptx: str | None, asked_look: bool) -> str:
    """The shared layer every document maker goes through: a requested template or company look is never dropped silently.
    '' when it was applied (the output's slide layouts come from the template's master), else one plain sentence."""
    why = LOOK_PROBLEM.get("why")
    note = LOOK_PROBLEM.get("note")
    tpl = (look or {}).get("template")
    if tpl and pptx and not why:
        try:
            from pptx import Presentation
            want = {l.name for l in Presentation(str(tpl)).slide_layouts if l.name}
            got = {l.name for l in Presentation(str(pptx)).slide_layouts if l.name}
            if want and not (want & got):
                why = "the build did not carry the template's slide master through"
        except Exception as e:  # noqa: BLE001 - a check that cannot run says nothing
            swallowed(e, "forge.engine.look_notice")
    if not why:
        return f" Note: {note}." if note else ""
    return f" Note: the requested company template/look was NOT used ({why}); this file uses the default design instead."


def brand_from(task: str, files: list[str] | None = None) -> tuple[dict, dict | None]:
    """render arguments for the company look: decks attached to the request as the style to follow ('same format as
    the attached deck'), else the profile the request names or the active one (Settings > Company); colour words in
    the request ('ocean theme', 'accent #7C3AED') override its colours. ({...}, profile or None)."""
    asked = theme_from(task)
    own = _own_words(task)                             # the user's own words, when they came along with the request
    prof = None
    LOOK_PROBLEM["why"] = LOOK_PROBLEM["note"] = None
    try:
        from engines.forge import brand as B
        decks = [f for f in files or [] if str(f).lower().endswith((".pptx", ".potx"))]
        if asks_for_look(task, decks):                           # learned for this deck only, not saved
            from meshpool_harness import tempdirs          # its logo and master are used by the build that
            prof = B.clean(B.learn(decks, folder=tempdirs.short_lived("forge_look_")))   # follows, then removed
            if prof is not None:
                prof["source_deck"] = str(decks[0])                  # the attached file itself: its own first and last slides are the cover and closing
        else:
            prof = B.for_request(task)
            if not prof and B.index_problem() and not asked:       # a damaged settings file is not "no company"
                LOOK_PROBLEM["why"] = B.index_problem()
    except Exception as e:                                       # noqa: BLE001 - a broken profile never blocks a deck
        print(f"company look skipped: {type(e).__name__}: {e}", file=sys.stderr)
        LOOK_PROBLEM["why"] = f"it could not be read ({type(e).__name__})"
        prof = None
    if not prof:
        if not asked:                                            # Settings > Company: a style pack for new decks
            try:
                from engines.forge import brand as B, styles as ST
                chosen = B._index().get("style")
                if chosen in ST.names():
                    return {"theme": ST.theme(chosen)}, None
            except Exception as _swx:                                    # noqa: BLE001 - a broken index never blocks a deck
                swallowed(_swx, "forge.engine.brand_from")
        return {"theme": asked}, None
    gone = B.master_missing(prof)
    if gone:                                                     # the profile's master is gone: said, never silent
        LOOK_PROBLEM["why"] = gone
    if asked and own:                  # "navy theme" the agent wrote into its request is no wish of the user: a client's
        asked = _said(asked, own)      # deck came out navy on their own black and teal template (0.0.52)
    if asked:
        look = with_asked_colours(B, prof, asked)
    else:
        look = B.render_kwargs(prof)
    return look, prof


def _own_words(task: str) -> str:
    from engines.forge import units as UN
    words = UN.split_user_words(task)[1] or UN.user_words()
    return re.sub(r"(?m)^Attached files.*$", " ", words)       # a file called "navy.pptx" is not a colour


def _said(asked: dict, own: str) -> dict | None:
    """The part of a look that the user's own words name: "make it navy", "Georgia", "#7C3AED"."""
    t = own.lower()
    return {k: v for k, v in asked.items() if re.search(r"(?<![a-z0-9])" + re.escape(str(v).lower()) + r"(?![a-z0-9])", t)} or None


def with_asked_colours(B, prof: dict, asked: dict) -> dict:
    """The company template stays when the request also names colours ('ocean theme', 'accent #7C3AED', 'sans fonts'):
    the colours and fonts asked for go into the template's own theme, the rest of the profile is kept. A profile set to
    be followed exactly keeps its colours, and the reply says the asked colours were not applied and why. The old path
    dropped the template whenever a colour word was in the request, so a user's own template went unused silently."""
    from engines.forge.template import FONT_PAIRS, PALETTES, SLOTS
    base = B.render_kwargs(prof)
    words = ", ".join(x for x in (asked.get("palette") and f"the {asked['palette']} colours",
                                  asked.get("fonts") and f"{asked['fonts']} fonts",
                                  asked.get("accent1") and f"accent #{asked['accent1']}") if x) or "the colours asked for"
    if base.get("strict"):
        LOOK_PROBLEM["note"] = (f"{words} were not applied, because the company template is set to be followed exactly "
                                "(Settings > Company); the deck keeps the template's own colours")
        return base
    p2 = B.clean(prof)
    cols = dict(p2["colors"])
    if asked.get("palette") in PALETTES:
        cols.update({k: v for k, v in PALETTES[asked["palette"]].items() if k in SLOTS})
    for k in SLOTS:
        v = str(asked.get(k) or "").lstrip("#")
        if re.fullmatch(r"[0-9A-Fa-f]{6}", v):
            cols[k] = v.upper()
    fonts = p2["fonts"]
    if asked.get("fonts"):
        f_ = FONT_PAIRS.get(asked["fonts"], asked["fonts"])
        fonts = f_ if isinstance(f_, dict) else fonts
    look = B.render_kwargs({**prof, "colors": cols, "fonts": fonts})
    if asked.get("palette") in PALETTES and isinstance(look.get("theme"), dict):
        look["theme"]["palette"] = asked["palette"]
    if base.get("template") and not look.get("template") and not LOOK_PROBLEM["why"]:
        LOOK_PROBLEM["note"] = f"{words} were applied as colours only: the company template could not be used with them"
    return look


def icon_set_from(task: str, options: dict | None = None) -> str | None:
    """The deck's icon set: options["icon_set"], or 'icon set: phosphor', 'material icons', 'carbon icon style' in
    the request (engines/icons SETS). None keeps the default (Lucide)."""
    from engines.icons import SETS
    asked = (options or {}).get("icon_set")
    if asked:
        return str(asked).strip().lower() if str(asked).strip().lower() in SETS else None
    names = "|".join(re.escape(s) for s in sorted(SETS, key=len, reverse=True))
    m = re.search(r"\bicon(?:s| set| style)?\s*[:=]\s*(" + names + r")\b|\b(" + names + r")\s+icons?\b", task.lower())
    return (m.group(1) or m.group(2)) if m else None


ICON_STYLE_RE = re.compile(r"\b(outline|outlined|line|filled|solid|duotone)\s+icons?\b|\bicons?(?:\s+style)?\s*[:=]\s*(outline|filled|solid|duotone)\b")
_ICON_STYLE = {"outline": "outline", "outlined": "outline", "line": "outline", "filled": "filled", "solid": "filled", "duotone": "duotone"}
_NOT_MEANINGS = {"slide", "slides", "deck", "make", "build", "create", "with", "that", "this", "from", "into", "about", "for", "the",
                 "and", "icon", "icons", "style", "filled", "solid", "outline", "outlined", "duotone", "line", "page", "pages"}


def icon_set_for(task: str, options: dict | None = None, theme=None) -> str | None:
    """The one icon family the whole deck draws with, so strokes and corners match on every slide. Order: the set the
    user named (options or the request), the set the deck's own theme already carries, then, when the request asks for
    an icon style ("filled icons", "duotone icons") and no set, the set of that style that serves the deck's own words
    best (icons.best_set, offline). Anything else is None: Lucide, the engine's default, so a deck never changes look
    on a guess."""
    named = icon_set_from(task, options)
    if named:
        return named
    from engines.icons import SETS
    if isinstance(theme, dict) and str(theme.get("icon_set") or "").strip().lower() in SETS:
        return str(theme["icon_set"]).strip().lower()
    asked = (options or {}).get("icon_style")
    m = ICON_STYLE_RE.search(task.lower())
    style = _ICON_STYLE.get(str(asked).strip().lower()) if asked else (_ICON_STYLE.get(m.group(1) or m.group(2)) if m else None)
    if not style:
        return None
    words = list(dict.fromkeys(w for w in re.findall(r"[a-z]{4,}", task.lower()) if w not in _NOT_MEANINGS))[:14]
    try:
        from engines import icons as IC
        return IC.best_set(words or ["money", "growth", "risk"], style)
    except Exception:                                            # noqa: BLE001 - an icon choice never blocks a deck
        return None


def density_from(task: str, options: dict | None = None, density: str | None = None) -> str:
    """'for presenting', 'keynote', 'visual' -> present; 'send-ahead', 'pre-read', 'detailed', 'dense' -> read;
    otherwise balanced. An explicit density (argument, options["density"], or 'density: x' in the request) wins."""
    from engines.forge.density import detect
    return detect(task, density or (options or {}).get("density"))


ADD_RE = re.compile(r"^\[add to deck: ([^\]]+)\]\s*", re.S)


def _plain_office(deck: str) -> bool:
    """True for a deck in PowerPoint's stock look: the Office theme and colours, stock fonts, no logo in the master."""
    import zipfile
    try:
        with zipfile.ZipFile(deck) as z:
            theme = z.read("ppt/theme/theme1.xml").decode("utf-8", "replace")
            pics = [n for n in z.namelist() if n.startswith(("ppt/slideMasters/_rels", "ppt/slideLayouts/_rels"))
                    and b"relationships/image" in z.read(n)]
    except (OSError, KeyError, zipfile.BadZipFile):
        return False
    fonts = set(re.findall(r'<a:latin typeface="([^"]*)"', theme)[:2])
    stock = {"Calibri", "Calibri Light", "Aptos", "Aptos Display", "Arial", "Times New Roman", ""}
    return bool(re.search(r'<a:clrScheme name="Office', theme)) and fonts <= stock and not pics


_WORDN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}


# What the request asked of the deck's chrome (the client whose logo goes on the cover, the cover style, a draft tag),
# kept in the run so a revision keeps it: revise_slides rebuilt the cover of "with the CI Capital logo on the title
# slide" without the logo, and on another cover design (0.0.36 client run).
CHROME_FILE = "chrome.json"


def _keep_chrome(workdir, cl: dict) -> None:
    try:
        Path(workdir).mkdir(parents=True, exist_ok=True)
        (Path(workdir) / CHROME_FILE).write_text(json.dumps({k: v for k, v in cl.items() if isinstance(
            v, (str, int, float, bool)) or v is None}))
    except OSError as e:
        swallowed(e, "forge.engine.keep_chrome")


def _kept_chrome(run) -> dict:
    try:
        d = json.loads((Path(run) / CHROME_FILE).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _forge_look(deck: str) -> dict | None:
    """A deck this engine made carries its look in its theme: the added slides take those colours and fonts as they
    are, and its footer line. Learning the look from the slides instead made the most used colour (navy) the accent,
    and the added chart's bars came out navy, grey and pale amber (Daniel, 0.0.19)."""
    import zipfile
    try:
        with zipfile.ZipFile(deck) as z:
            theme = next((z.read(n).decode("utf-8", "replace") for n in z.namelist()
                          if re.match(r"ppt/theme/theme\d+\.xml$", n)), "")
        if '<a:clrScheme name="Forge"' not in theme:
            return None
        from engines.forge.requested import _theme
        cols, fonts = _theme(deck)
        from pptx import Presentation
        foot = None
        for sl in list(Presentation(deck).slides)[1:]:
            lab = next((sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.name == "Firm"), "")
            lab = re.sub(r"\s*\d{1,3}\s*$", "", lab).strip()
            if lab:
                foot = lab
                break
    except Exception:  # noqa: BLE001 - an unreadable deck: the look is learned the usual way
        return None
    look = {"theme": {"palette": "navy", **cols, **({"fonts": fonts} if len(fonts) == 2 else {})}}
    if foot:
        look["brand"] = {"footer": foot, "footer_every": True}
    return look


def insert_position(task: str) -> int | None:
    """Where the new slides go in the user's deck (1-based place of the first new slide), or None to append:
    "after slide 4" -> 5, "before slide 7" / "as slide 7" / "at slide 7" / "in position 7" -> 7, "at the start" -> 1."""
    t = (task or "").lower()
    if re.search(r"\b(at|to) the (start|beginning|front)\b|\bbefore (the )?first slide\b", t):
        return 1
    words = "|".join(_WORDN)
    m = re.search(r"\b(after|before|as|at|in position|into position)\s+(?:slide|page|position)\s*(?:number\s*)?"
                  r"(\d{1,3}|" + words + r")\b", t) or \
        re.search(r"\b(after|before)\s+the\s+(" + words + r")\s+(?:slide|page)\b", t)
    if not m:
        return None
    n = int(m.group(2)) if m.group(2).isdigit() else _WORDN[m.group(2)]
    return n + 1 if m.group(1) == "after" else max(1, n)


class _Built:
    """A finished file on disk in the shape fsio.save_office takes (an object that saves itself into a buffer)."""

    def __init__(self, path):
        self.path = Path(path)

    def save(self, buf) -> None:
        buf.write(self.path.read_bytes())


def put_deck(part, out) -> Path:
    """Move the finished deck (part) to out. A deck open in PowerPoint on Windows refuses the replace with a
    PermissionError even when no lock file showed beforehand (deck_target only sees the lock file), and that came at
    the very end of a whole build: the new deck is saved beside it as "<name> (2).pptx" instead and that path is
    returned, so the user gets the work and is told where it went (0.0.32 audit, S9)."""
    from meshpool_harness import fsio
    part, out = Path(part), Path(out)
    got = fsio.save_office(_Built(part), out, beside_if_locked=True)
    part.unlink(missing_ok=True)
    return Path(got)


def beside_note(out: Path, got: Path) -> str:
    """The sentence for a deck saved beside the one asked for, because that one was open in another app."""
    return (f" {out.name} is open in another app, so the new version was saved beside it as {got.name}; close "
            f"{out.name} and the new one can take its place." if Path(got) != Path(out) else "")


def add_to_deck(task: str, deck: str, *, workdir: str, task_id: str, client=None, files: list[str] | None = None,
                model: str | None = None, density: str | None = None, root: str | None = None) -> dict:
    """Slides added to a deck the user already has: forge builds them in that deck's look (its master and theme
    when it is 16:9, else its colours and fonts), then they are added to the deck itself, in place (Undo keeps the
    earlier version). A copy "<name> (updated).pptx" is made when the deck is outside the chat's folder (root, else
    MH_CHECKPOINT_ROOT, which the office job sets: Undo covers only that folder), is open in another app, or the
    request asks for one ("save as", "keep the original"): see deck_target."""
    from engines.forge.brief import slide_count
    from engines.forge.build import build
    from engines.forge.merge import append
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    n = min(max(slide_count(task) or 1, 1), 12)
    # A real brand (its own colours, fonts or logo) is followed; PowerPoint's stock Office theme is not a brand, and
    # copying it gave Calibri and stock colours: those decks get the forge design system instead.
    look = {} if _plain_office(deck) else (_forge_look(deck) or brand_from("same style as the attached deck", [deck])[0])
    from engines.forge import requested as RQ               # colours, fonts, footer the request spells out win
    look = RQ.merge(look, RQ.parse(task))
    mode = density_from(task, None, density)
    if density is None and mode == "read":
        # the deck's own body size (the owner's deck: 14pt body, the added slide came out at 12pt): the type scale
        # whose body matches, so the engine lays the slide out and fits it at that size
        try:
            from engines.forge.merge import deck_body_pt, density_for_body
            mode = density_for_body(deck_body_pt(str(deck))) or mode
        except Exception as e:  # noqa: BLE001 - the default scale stands
            swallowed(e, "forge.engine.add_to_deck.body_size")
    res = build(_brief(task, workdir, files), workdir, n, client=client, task_id=task_id,
                density=mode, insert=True, **look)
    src = Path(deck)
    # the job works on a copy in "Meshpool outputs/<job>/": save next to the user's own deck when it is there
    orig = src.parent.parent.parent / src.name
    home = orig.parent if src.parent.parent.name == "Meshpool outputs" and orig.is_file() else src.parent
    root = root or os.environ.get("MH_CHECKPOINT_ROOT") or None
    out, why = deck_target(home / src.name, task, root)
    at = insert_position(task)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")   # written whole, then moved into place:
    try:                                                  # a failed merge never leaves the user's deck half-written
        if at:                                            # "after slide 4", "before slide 7", "as slide 3"
            from engines.forge.merge import insert
            added = insert(str(src), res["pptx"], str(part), at)
        else:
            added = append(str(src), res["pptx"], str(part))
        from pptx import Presentation
        total = len(Presentation(str(part)).slides)
        first = min(at, total - added + 1) if at else total - added + 1   # insert() puts them no later than the end
        mine = list(range(first, first + added))
        try:                                              # the deck's own title size on the added slides
            from engines.forge.merge import carry_chrome, deck_title_bold, deck_title_pt, match_title_size
            if not _forge_look(str(src)):                 # a deck this engine did not build: its logo, background,
                carry_chrome(str(part), mine)             # rule and slide number, where its slides have them
            match_title_size(str(part), mine, deck_title_pt(str(src)), deck_title_bold(str(src)))
        except Exception as _e:  # noqa: BLE001 - the slides stand as built
            swallowed(_e, "forge.engine.add_to_deck.title_size")
        asked, out = out, put_deck(part, out)
    finally:
        if part.exists():
            part.unlink()
    # The checks ran on the new slides built on their own (slide 1, 2 ...): their findings are told by where the
    # slides sit in the user's deck (0.0.36 run: "slide 1" was flagged for a slide that went in as slide 13)
    res["unresolved"] = merged_findings(res.get("unresolved") or {}, first, added)
    _renumber_qa(Path(workdir) / "qa.json", first, added)
    _note_added(workdir, out, mine, total)
    left = sum(len(v) for v in (res.get("unresolved") or {}).values())
    where = " in this chat's folder" if root and out.parent != (home / src.name).parent else ""
    if out != asked:                                      # open in another app after all: saved beside it
        why = "locked"
    saved = (f" and saved it as {out.name} (the same deck, changed in place; Undo puts the earlier version back)"
             if why == "in_place" else
             f" and saved it as {out.name}{where}: {src.name} is open in another app"
             + (" (its lock file is next to it)" if out == asked else "") + ", so it was not changed" if why == "locked" else
             f" and saved it as {out.name}{where}, as asked; {src.name} is unchanged" if why == "save_as" else
             f" and saved them in a copy, {out.name}{where}: {src.name} is outside this chat's folder, where Undo "
             "could not put it back, so it was not changed")
    flagged = sorted({int(k) for k in res["unresolved"] if str(k).isdigit()})
    return {"ok": out.exists(), "artifacts": [str(out)], "evidence": [], "turns": res.get("calls"), "reason": None,
            "added_slides": mine, "deck_slides": total,
            "answer": (f"Added {added} slide{'s' if added != 1 else ''} to {src.name} as "
                       + slides_phrase(mine) + saved +
                       ". They follow the deck's look and were " + checked_phrase(res).rstrip(". ")
                       + (f"; {left} items are still flagged by the checks"
                          + (f" on {slides_phrase(flagged)}" if flagged else "") + " (listed in qa.json)."
                          if left else "."))}


def slides_phrase(nums: list[int]) -> str:
    """"slide 13", "slides 13-14", "slides 3, 7": where slides sit in a deck, numbered as the deck numbers them."""
    nums = sorted({int(n) for n in nums or []})
    if not nums:
        return "slides"
    if len(nums) == 1:
        return f"slide {nums[0]}"
    if nums == list(range(nums[0], nums[-1] + 1)):
        return f"slides {nums[0]}-{nums[-1]}"
    return "slides " + ", ".join(map(str, nums))


_SLIDE_NO = re.compile(r"(?i)\b(slides?\s+)(\d{1,3})\b")


def merged_findings(unresolved: dict, first: int, count: int) -> dict:
    """The checks' findings on slides built on their own, keyed and worded by where those slides sit in the deck they
    were added to: standalone slide k is slide first + k - 1 there. A key or a "slide N" that is not one of the new
    slides is left as it is."""
    off = int(first or 1) - 1

    def num(n: int) -> int:
        return n + off if 0 < n <= int(count or 0) else n

    def text(t):
        return _SLIDE_NO.sub(lambda m: m.group(1) + str(num(int(m.group(2)))), t) if isinstance(t, str) else t
    out: dict = {}
    for k, msgs in (unresolved or {}).items():
        if isinstance(k, int):
            key = num(k)
        else:
            key = re.sub(r"\d+", lambda m: str(num(int(m.group(0)))), str(k), count=1)
        out.setdefault(key, [])
        out[key] += [text(m) for m in (msgs if isinstance(msgs, list) else [msgs])]
    return out


def _renumber_qa(qa: Path, first: int, count: int) -> None:
    """The build's qa.json, with its open findings numbered by where the new slides sit in the user's deck."""
    try:
        data = json.loads(qa.read_text())
        if isinstance(data, dict) and isinstance(data.get("unresolved"), dict):
            data["unresolved"] = merged_findings(data["unresolved"], first, count)
            data["added_at"] = int(first)
            qa.write_text(json.dumps(data, indent=1, default=str))
    except (OSError, ValueError) as _e:
        swallowed(_e, "forge.engine.renumber_qa")


ADDED_FILE = "added.json"


def _note_added(workdir, deck: Path, slides: list[int], total: int, redrawn: bool = False) -> None:
    """Which slides of which deck this run added, in the run's own folder (meshpool's data, never the user's): a
    later revise_slides of one of them replaces just that slide (revise_deck), and the look shows those pages."""
    try:
        (Path(workdir) / ADDED_FILE).write_text(json.dumps({"deck": str(Path(deck).resolve()), "slides": list(slides),
                                                            "total": int(total), "redrawn": redrawn}))
    except OSError as _e:
        swallowed(_e, "forge.engine.note_added")


def added_record(run: Path | None) -> dict | None:
    """What add_to_deck recorded for a run ({"deck", "slides", "total"}), or None for a run that built a whole deck."""
    try:
        d = json.loads((Path(run) / ADDED_FILE).read_text()) if run else None
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("slides") else None


REVISE_RE = re.compile(r"^\[revise deck: ([^\]]+)\]\s*(?:\[slides: ([\d, ]*)\]\s*)?", re.S)


def _sha(p: Path) -> str:
    import hashlib
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def source_run(deck: str | Path, jobs: str | Path | None, skip_added: bool = False) -> Path | None:
    """The engine run that made this deck, newest first: a job folder of this chat (jobs: the chat's office-jobs
    folder) with slides.json, facts.json and storyline.json whose delivered.json names the deck, or whose own deck is
    the same file. None for a deck this engine did not build (or whose run is gone). skip_added: not a run that only
    added slides to the deck (add_to_deck): its plan is those slides, not the deck."""
    if not jobs or not Path(jobs).is_dir():
        return None
    want = str(Path(deck).resolve())
    sha = _sha(Path(deck))
    import json as _json
    from engines.forge.integrity import as_written
    kids = sorted((x for x in Path(jobs).iterdir() if x.is_dir()), key=lambda x: x.name, reverse=True)
    for d in kids + [Path(jobs)]:                    # `meshpool run --out X` builds into X itself, again and again
        if not ((d / "slides.json").is_file() and (d / "facts.json").is_file() and (d / "storyline.json").is_file()):
            continue
        if skip_added and (d / ADDED_FILE).is_file():
            continue
        if not all(as_written(d / f"{n}.json") for n in ("slides", "facts", "storyline")):   # changed after the build: not this deck's plan
            continue
        try:
            named = _json.loads((d / "delivered.json").read_text()).get("files") or []
        except (OSError, ValueError):
            named = []
        if want in [str(Path(f).resolve()) for f in named]:
            return d
        if sha and any(_sha(f) == sha for f in d.glob("*.pptx")):
            return d
    return None


def _named_deck(task: str, files, workdir) -> str:
    """The .pptx a request names that exists (a file given with it, or one in the work folder), else ""."""
    for m in re.finditer(r"[\w .()-]+\.pptx\b", task or ""):
        words = m.group(0).split()
        for i in range(len(words)):                      # "fix the funnel in Board deck.pptx": the shortest name
            name = Path(" ".join(words[len(words) - 1 - i:])).name    # that is a file, then longer ones
            for f in list(files or []) + [str(Path(workdir) / name)]:
                if Path(f).name == name and Path(f).is_file():
                    return str(f)
    return ""


def revise_slides_asked(task: str, n_slides: int, slides: list, given: str = "") -> list[int]:
    """Which slides a revision is about: the numbers given, what the user's latest message and the request say
    (slide_scope.py: "slide 2", "all but the last slide", "keep the first slide, shorten the rest", in English or
    Arabic), the slide whose diagram or title they name ("fix the funnel"), else every slide. Never a slide only an
    earlier message names: "less text" after "the last slide should say who buys" is the whole deck."""
    if given and given.strip():
        got = sorted({int(x) for x in re.findall(r"\d+", given) if 0 < int(x) <= n_slides})
        if got:
            return got
    said = slides_asked(task, n_slides)
    if said.slides:
        return list(said.slides)
    if n_slides <= 1:
        return [1] if n_slides else []
    from engines.forge.units import now_of
    words = {w for w in re.findall(r"[a-z]{4,}", " ".join(now_of(task)).lower())} - {
        "slide", "slides", "make", "look", "better", "deck", "this", "that", "with", "from", "more", "less", "text"}
    hits = []
    for i, sl in enumerate(slides, 1):
        blob = " ".join(str(sl.get(k) or "") for k in ("archetype", "title")).lower().replace("_", " ")
        if words & set(re.findall(r"[a-z]{4,}", blob)):
            hits.append(i)
    return hits or list(range(1, n_slides + 1))


_SLIDE_HEAD = re.compile(r"(?i)^[\s*#>-]*slides?\s+(\d{1,2}(?:\s*(?:,|and|&|-|to)\s*\d{1,2})*)\b")


def slide_asks(task: str, which: list[int]) -> dict[int, str]:
    """{slide: what the request asks of it}. A request written slide by slide ("Slide 1 (cover): ...", "Slide 2: ...")
    gives each slide its own part plus the lines that name no slide; otherwise every slide gets the whole request.
    Each revised slide used to get the whole request: in the 0.0.36 gate, slide 2 of a five-slide deck read the cover's
    instructions first and came back as a second cover."""
    general, parts, cur = [], {}, None
    for line in str(task or "").splitlines():
        m = _SLIDE_HEAD.match(line)
        if m:
            nums = [int(x) for x in re.findall(r"\d{1,2}", m.group(1))]
            if re.search(r"(?i)\d\s*(?:-|to)\s*\d", m.group(1)) and len(nums) == 2 and nums[0] < nums[1]:
                nums = list(range(nums[0], nums[1] + 1))
            cur = nums
        if cur is None:
            general.append(line)
        else:
            for n in cur:
                parts.setdefault(n, []).append(line)
    head = "\n".join(general).strip()
    out = {}
    for n in which:
        own = "\n".join(parts.get(n, [])).strip()
        out[n] = ((head + "\n\n" + own).strip() if own else task) if parts else task
    return out


def _slides_since_built(run: Path, deck: Path):
    """(slides in the run's plan, slides in the deck now) when they differ, else None. The 0.0.36 review: revising one
    of a built deck's own slides after slides were added rebuilt the whole deck from its old plan and lost them."""
    import json as _json
    try:
        plan = _json.loads((run / "slides.json").read_text())
        plan = plan.get("slides", plan) if isinstance(plan, dict) else plan
        from pptx import Presentation
        now = len(Presentation(str(deck)).slides)
    except Exception:  # noqa: BLE001 - no plan or an unreadable deck: the usual path says so
        return None
    return (len(plan), now) if isinstance(plan, list) and plan and now != len(plan) else None


def _plan_of(run) -> list:
    import json as _json
    try:
        got = _json.loads((Path(run) / "slides.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return got.get("slides", got) if isinstance(got, dict) else got


def _named_slides(task: str, given: str, deck) -> list[int]:
    """The slides the person named, [] when they named none."""
    from engines.forge.common import open_pptx
    total = len(open_pptx(str(deck)).slides)
    nums = sorted({int(x) for x in re.findall(r"\d+", given or "") if 0 < int(x) <= total})
    if nums:
        return nums
    said = slides_asked(task, total)
    return list(said.slides) if said.kind == "named" else []


def _in_their_place(run, here, new, due: dict) -> dict:
    """{slide of the person's file: page of the new plan} when only some pages were planned again, else {}: the whole deck is new."""
    from engines.forge import touch as T
    from engines.forge.common import open_pptx
    try:
        was, now = open_pptx(str(Path(run) / "deck.pptx")), open_pptx(str(here))
        at = T.pairs(was, now)
        if not due.get("pages") or len(open_pptx(str(new)).slides) != len(was.slides) or any(i not in at for i in due["pages"]):
            return {}
        return {at[i]: i for i in due["pages"]}
    except Exception as e:  # noqa: BLE001 - no deck to compare with: the new version is whole
        swallowed(e, "forge.engine.in_their_place")
        return {}


def _touched(task: str, deck: Path, want: dict | None, hand: list[dict], given: str, *, root=None) -> dict:
    """A small change made by exact steps on the deck itself; everything else in it stays byte for byte as it is."""
    from engines.forge import touch as T
    from meshpool_harness.agent import slide_ops as SO
    theirs = f" What was changed by hand is still there: {T.listed(hand)}." if hand else ""
    named = _named_slides(task, given, deck)
    steps, others = T.within((want or {}).get("edits") or [], named)
    left = [*(want or {}).get("left", []), *([f"the change would also touch {slides_phrase(others)}, which you did not name, so {'it is' if len(others) == 1 else 'they are'} as before"] if others else [])]
    rest = f" Tell the user: {'; '.join(x.rstrip('.') for x in left)}." if left else ""

    def no_picture(name):
        raise SO.NotDone("a picture is changed with edit_office_file")
    done, errors, out, part = [], [], deck, None
    if steps:
        out, why = deck_target(deck, task, root)
        part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
        done, errors, _n = SO.run(str(deck), str(part), steps, no_picture, lambda t: t)
    failed = f" Not done: {'; '.join(errors)}." if errors else ""
    if not done:
        reason = ("what is asked could not be read just now. Try again" if want is None else want["why"].rstrip(".") or "nothing in it was found to change. Ask the user which words or figures they mean")
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 1, "reason": "error", "answer": f"{deck.name} is unchanged: {reason}.{failed}{rest}{theirs}"}
    asked, out = out, put_deck(part, out)
    saved = (f"saved in place as {out.name} (Undo puts the earlier version back)" if why == "in_place" and out == asked
             else f"saved as {out.name}; {deck.name} is unchanged" + beside_note(asked, out))
    return {"ok": not errors, "artifacts": [str(out)], "evidence": [], "turns": 1, "reason": "done",
            "answer": f"Changed only what was asked in {deck.name}: {'; '.join(done)}. Everything else in it is untouched. The deck was {saved}.{failed}{rest}{theirs}"}


def revise_deck(task: str, deck: str, *, workdir: str, task_id: str, client=None, files: list[str] | None = None,
                model: str | None = None, density: str | None = None, root: str | None = None,
                slides_given: str = "") -> dict:
    """A follow-up on a deck this engine built ("fix the funnel", "no gray text", "the numbers don't add up",
    "make it look like think-cell"): the run that made it is found (source_run), the slides the request is about are
    rewritten as asked in the same layout family, with the chat's style rules, and the deck is drawn and checked
    again by the engine (build with FORGE_START_FROM and revise=). The deck is saved in place (the chat's Undo keeps
    the earlier version), or as a copy when deck_target says so. A deck with no plan to rebuild from gets the asked
    slides drawn again in place (redraw_slides), never hand-edited shapes."""
    import json as _json
    import shutil
    from engines.forge.build import build
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    src = Path(deck)
    orig = src.parent.parent.parent / src.name
    home = orig.parent if src.parent.parent.name == "Meshpool outputs" and orig.is_file() else src.parent
    user_deck = home / src.name
    root = root or os.environ.get("MH_CHECKPOINT_ROOT") or None
    jobs_dirs = (Path(workdir).parent, Path(workdir))
    added = next((a for a in (added_run(d, j) for j in jobs_dirs for d in (user_deck, src)) if a is not None), None)
    if added is not None:                           # slides add_slides put into this deck: revised in their place
        which_deck = _asked_slides(task, slides_given, added[1]["slides"], int(added[1].get("total") or 0))
        from engines.forge import lighten as _LT
        if which_deck and set(which_deck) <= set(added[1]["slides"]) and not (added[1].get("redrawn") and _LT.asked(task)):
            return _revise_added(task, user_deck if user_deck.is_file() else src, added[0], added[1], which_deck,
                                 workdir=workdir, task_id=task_id, client=client, model=model, density=density,
                                 root=root)
    run = next((r for r in (_whole_deck_run(d, j) for j in jobs_dirs for d in (user_deck, src)) if r is not None),
               None)
    from engines.forge import decide as _DEC, record as _REC, touch as _TCH
    here, due, hand = user_deck if user_deck.is_file() else src, None, []
    if run is not None and not (run / "deck_best.py").is_file():
        due, hand = _DEC.due(run, _plan_of(run), _REC.sheet(workdir)), _TCH.by_hand(run, here)
        if (hand or due) and not (due and due["sure"]):         # changed only where the request says so, on the file as it is now
            from meshpool_harness.core.models import role_model
            from engines.forge.build import MODEL as _model
            lim = f"The length asked for in this chat: {due['slides']}. {due['why']}.\n\n" if due and due["why"] else ""
            want = _TCH.read(client, role_model("write", model or os.environ.get("FORGE_MODEL") or _model), task, here, task_id, lim)
            if want is None or not want["again"]:
                return _touched(task, here, want, hand, slides_given, root=root)
            if not due and hand and _named_slides(task, slides_given, here):      # built again from their own words, in their place
                return redraw_slides(task, here, slides_given, workdir=workdir, task_id=task_id, client=client, files=files, model=model, density=density, root=root)
    if not due and (run is None or hand or _slides_since_built(run, here)) \
            and whole_deck_look(task, slides_given):     # the look of the whole deck: drawn again from its own words
        return redesign_deck(task, str(user_deck if user_deck.is_file() else src), workdir=workdir, task_id=task_id,
                             client=client, files=files, model=model, density=density, root=root)
    if run is None or not due and _slides_since_built(run, here):
        return redraw_slides(task, user_deck if user_deck.is_file() else src, slides_given, workdir=workdir,
                             task_id=task_id, client=client, files=files, model=model, density=density, root=root)
    if (run / "deck_best.py").is_file() and client is not None:      # a code-mode deck: edit its script in place
        from engines.forge import codedeck as CDK

        def _chat(system, user, mt):
            from meshpool_harness.core.models import role_model
            r_ = client.chat(model=role_model("write", model or os.environ.get("FORGE_MODEL") or ""),
                             messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                             max_tokens=mt, temperature=0.2, task_id=f"{task_id}-code-revise", role="worker")
            return r_["choices"][0]["message"].get("content") or ""
        out, _why = deck_target(user_deck, task, root)
        part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
        try:                                       # a lasting preference in the comment updates the company skill
            from engines.forge import company_skill as _CS
            _CS.learn_from_request(task)
        except Exception as _e:  # noqa: BLE001
            from meshpool_harness.core.swallowed import swallowed
            swallowed(_e, "forge.engine.learn_from_request")
        from engines.forge import deckedit as _DE  # an exact swap is done in place with python-pptx, no model call
        sim = _DE.simple_edit(task, run, part)
        if sim:
            got = put_deck(part, out)
            return {"ok": True, "answer": f"Changed {got.name}: {sim['changed']} place(s) edited in place, every other page untouched."
                    + beside_note(out, got),
                    "artifacts": [str(got)], "evidence": [], "turns": 0, "reason": "done"}
        got = CDK.revise(_chat, run, task, part)
        if got:
            saved = put_deck(part, out)
            return {"ok": True, "answer": f"Changed {saved.name}: only what you asked, the other pages are untouched."
                    + (f" {len(got['issues'])} layout notes remain." if got["issues"] else "") + beside_note(out, saved),
                    "artifacts": [str(saved)], "evidence": [], "turns": got["calls"], "reason": "done"}
    from engines.forge import parts as _PT
    _PT.use_pictures(workdir, run)                              # and those the deck was built with
    slides = _json.loads((run / "slides.json").read_text())
    slides = slides.get("slides", slides) if isinstance(slides, dict) else slides
    from engines.forge.notes import QA_KEY
    slides = [{k: v for k, v in s.items() if k != QA_KEY} if isinstance(s, dict) else s for s in slides]
    which = revise_slides_asked(task, len(slides), slides, slides_given)
    _learn_comment(task, client, model, str(user_deck))     # the user's comment teaches every later deck
    from engines.forge.diagrams.sizing import set_form       # "make the funnel look better" on a sizing slide:
    for n in which:                                          # nested circles, even if the rewrite does not come back
        if 0 < n <= len(slides) and isinstance(slides[n - 1], dict):
            set_form(slides[n - 1], task, keep=True)
    start = Path(workdir) / ".revise-from"
    start.mkdir(parents=True, exist_ok=True)
    for name in ("facts.json", "storyline.json"):
        shutil.copy2(run / name, start / name)
    (start / "slides.json").write_text(_json.dumps(slides, indent=1))
    look = _forge_look(str(user_deck if user_deck.is_file() else src)) or {}
    from engines.forge import requested as RQ               # the chat's style rules ride on the request
    look = RQ.merge(look, RQ.parse(task))
    from engines.forge.chrome import chrome_look
    cl = {**_kept_chrome(run), **chrome_look(task, None)}    # what the first request asked for (its logo, cover), plus
    if cl:                                                   # anything this request asks for
        look = {**look, "brand": {**cl, **(look.get("brand") or {})}}
        _keep_chrome(workdir, cl)
    brief = task + ("\n\nOne slide only: no cover slide and no closing slide." if len(slides) == 1 else "")
    old = os.environ.get("FORGE_START_FROM")
    if not due:
        os.environ["FORGE_START_FROM"] = str(start)
    try:
        if due:
            with _DEC.again(task, due["before"]):
                res = build(_DEC.brief_again(run, task, _TCH.listed(hand)), workdir, due["slides"], client=client, task_id=task_id,
                            density=density_from(task, None, density), **look)
        else:
            res = build(brief, workdir, len(slides), client=client, task_id=task_id,
                        density=density_from(task, None, density), revise=slide_asks(task, which), **look)
    finally:
        if old is None:
            os.environ.pop("FORGE_START_FROM", None)
        else:
            os.environ["FORGE_START_FROM"] = old
    fl = qa_after(Path(res["pptx"]).parent / "qa.json", None)
    failing = ({f.get("rule") for f in fl if f.get("rule")} if fl is not None
               else {k for k, v in (res.get("rules") or {}).items() if v == "fail"})
    hard = sorted(r for r in failing if r in HARD_RULES)
    named = user_deck if user_deck.is_file() else src
    clean = named.with_name(named.name.replace(DRAFT_TAG, "")) if DRAFT_TAG in named.stem else None
    # 0.0.36 gate: the revision of a draft was saved over "deck (DRAFT, failed checks).pptx" and reported as done
    # whether it passed or not. A revision that passes takes the deck's own name back; one that still fails a hard
    # check stays the draft and says so first.
    out, why = deck_target(clean if clean is not None and not hard else user_deck, task, root)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
    put = _in_their_place(run, here, res["pptx"], due) if due else {}
    if put:                                         # the other slides stay byte for byte as they are in the file
        from engines.forge import merge as _MG
        _MG.replace(str(here), res["pptx"], str(part), put)
        _DEC.keep_pages(run, Path(res["pptx"]).parent, list(put.values()))
    else:
        shutil.copy2(res["pptx"], part)
    lost = _TCH.missing(hand, part) if hand else []
    if lost and why == "in_place":                  # never over what the person did by hand
        beside = deck_target(user_deck, task, "/nowhere")[0].name
        out, why = home / beside, "hand"
        part = part.rename(out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}"))
    try:                                            # what the user's own deck and files carry stays theirs
        from engines.forge import brand_guard as _BG
        _keep = _BG.marks([deck, *(files or [])])
    except Exception as _e8:  # noqa: BLE001
        swallowed(_e8, "forge.engine.revise.brand_marks")
        _keep = None
    asked, out = out, put_deck(part, out)
    try:                                            # no firm or logo nobody asked for (owner, Dec 2026)
        from engines.forge import brand_guard as _BG
        _BG.scrub(str(out), task, keep=_keep)
    except Exception as _e9:  # noqa: BLE001
        swallowed(_e9, "forge.engine.revise.brand_guard")
    with contextlib.suppress(OSError):
        shutil.copy2(out, Path(workdir) / _TCH.BASE)
    if clean is not None and not hard and out == asked and named.is_file() and named != out and not lost:
        named.unlink(missing_ok=True)               # the draft became the deck (the chat's Undo keeps the draft)
    left = sum(len(v) for v in (res.get("unresolved") or {}).values())
    fam = sorted({str(slides[n - 1].get("archetype") or "") for n in which if 0 < n <= len(slides)} - {""})
    nums = ", ".join(map(str, which))
    saved = (f"saved as {out.name} in place of the draft {named.name}, now that it passes its checks"
             if clean is not None and not hard and out == asked and not named.exists() else
             f"saved in place as {out.name} (Undo puts the earlier version back)" if why == "in_place" and out == asked
             else f"saved as {out.name}; {user_deck.name} is unchanged"
             + (" because it is open in another app" if out != asked else "")
             + (f". Changed by hand in {user_deck.name} and not in the new version: {_TCH.listed(lost)}. Tell the user, and ask which file to go on with" if lost else ""))
    again_ = f"slide{'s' if len(put) != 1 else ''} {', '.join(map(str, sorted(put)))} of {user_deck.name}" if put else user_deck.name
    lead = (f"NOT READY TO SEND: the revised deck still fails checks that must pass "
            f"({'; '.join(HARD_RULES[r] for r in hard)}). It is saved as {out.name} for you to look at, not as the "
            "finished deck; the details are in qa.json. " if hard else "")
    return {"ok": out.exists() and not hard, "artifacts": [str(out)], "evidence": [], "turns": res.get("calls"),
            "reason": None,
            "answer": lead + ((f"Planned {again_} again" + (f", because {due['why']}" if due["why"] else ", as asked")
                        + f": {res.get('slides') or due['slides']} slide{'s' if due['slides'] != 1 else ''} now{'; the other slides are untouched' if put else ''}. It is {saved}. It was " if due else
                        f"Rebuilt slide{'s' if len(which) != 1 else ''} {nums} of {user_deck.name} with the slides "
                       f"engine, as asked, in the same layout family ({', '.join(fam) or 'as before'}), and "
                       f"{saved}. It was ") + checked_phrase(res).rstrip(". ")
                       + (f"; {left} items are still flagged by the checks (listed in qa.json)." if left else ".")
                       + open_points(res) + questions(res) + figures_sentence(res))}


# 0.0.50 (owner, Dec 2026: "visually uplift this ppt to make it look like a McKinsey style deck with 10/10 visuals and
# icons, with the whole deck"): a request about the look of the whole deck, with no slide named.
LOOK_ASK = re.compile(r"(?i)\b(re-?design|re-?style|uplift|up-?level|revamp|overhaul|re-?do the (?:design|look)|"
                      r"make (?:it|this|the deck|the slides|them|the whole deck|every slide) (?:look|more)|"
                      r"look (?:better|nicer|cleaner|sharper|more professional|professional|like)|mckinsey|bcg|bain|"
                      r"consult(?:ing|ant)[- ](?:style|grade|look|quality)|10/10|visual(?:ly|s)?\b|prettier|"
                      r"more (?:visual|polished|professional|modern)|polish (?:it|the deck|the slides|every slide)|"
                      r"(?:add|with|more) icons)")


def whole_deck_look(task: str, slides_given: str = "") -> bool:
    """True for a change to the look of the whole deck ("uplift this deck to McKinsey style with icons"): no slide
    numbers given or named now, and the request is about design, not one fact or one slide."""
    if (slides_given or "").strip() and re.search(r"\d", slides_given or ""):
        return False
    from engines.forge.units import now_of
    return slides_asked(task, 999).kind != "named" and bool(LOOK_ASK.search("\n".join(now_of(task, brief=True))))


def redesign_deck(task: str, deck: str, *, workdir: str, task_id: str, client=None, files: list[str] | None = None,
                  model: str | None = None, density: str | None = None, root: str | None = None) -> dict:
    """The whole deck drawn again by the slides engine, in its own consulting look (action titles, one exhibit per
    slide, an icon on every list item, native charts), from the deck's own words and figures, the same slides in the
    same order. For any deck: one this engine did not build (the user's own, or one edited by hand since), where
    revise_deck has no plan to rebuild from. Before 0.0.50 such a request ended in hand-edited slide XML that
    PowerPoint refused, and the deck came back unchanged. Saved in place (Undo keeps the earlier version), or beside
    it when deck_target says so. Never copies the old deck's look: the request is to change it."""
    import shutil
    from engines.forge.build import build
    src = Path(deck)
    try:
        from pptx import Presentation
        n = len(Presentation(str(src)).slides)
    except Exception as e:  # noqa: BLE001 - a deck python-pptx cannot open is said plainly
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "error",
                "answer": f"{src.name} could not be opened to redesign it ({type(e).__name__})."}
    if not n:
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "error",
                "answer": f"{src.name} has no slides to redesign."}
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    try:
        from meshpool_harness import docread
        text = docread.extract(src)
    except Exception as e:  # noqa: BLE001
        text = f"[could not read {src.name}: {type(e).__name__}]"
    guide = (f"Redesign {src.name}: {n} slides, the same slides in the same order, slide 1 stays the cover. Keep each "
             "slide's message, facts, figures and sources exactly; add no figure the deck does not give and drop none. "
             "Draw each slide again in a top consulting firm's style: a full-sentence action title that states the "
             "slide's point, one exhibit per slide (a process, cycle, timeline, matrix, cards, KPI row, chart or "
             "table, whichever proves the title), an icon on every step, stage, card and pillar, native charts for "
             "numbers, short labels, generous even spacing and nothing crowded. Never a slide of plain bullets.")
    others = [f for f in files or [] if Path(f).resolve() != src.resolve()]
    brief_text = _brief(f"{task}\n\n{guide}", workdir, others) + f"\n--- {_headed(src, 'the deck to redesign')} ---\n{text[:30000]}"
    look, _prof = brand_from(task, [])                    # the house look or the request's; never the old deck's
    from engines.forge import requested as RQ
    look = RQ.merge(look, RQ.parse(task))
    from engines.forge.chrome import chrome_look
    cl = chrome_look(task, None)
    if cl:
        look = {**look, "brand": {**(look.get("brand") or {}), **cl}}
        _keep_chrome(workdir, cl)
    iset = icon_set_for(task, None, look.get("theme"))
    if iset:
        th = look.get("theme")
        look["theme"] = {**(th if isinstance(th, dict) else {"palette": th} if th else {}), "icon_set": iset}
    from engines.forge.design import mode_from as design_mode
    from engines.forge.research import NeedFacts
    try:
        res = build(brief_text, workdir, n, client=client, task_id=task_id, density=density_from(task, None, density),
                    research=False, design=design_mode(task, None), **look)
    except NeedFacts as e:
        return facts_question(e)
    fl = qa_after(Path(res["pptx"]).parent / "qa.json", None)
    failing = ({f.get("rule") for f in fl if f.get("rule")} if fl is not None
               else {k for k, v in (res.get("rules") or {}).items() if v == "fail"})
    hard = sorted(r for r in failing if r in HARD_RULES)
    out, why = deck_target(src, task, root)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
    shutil.copy2(res["pptx"], part)
    try:                                                  # what the user's own deck carries stays theirs
        from engines.forge import brand_guard as _BG
        _keep = _BG.marks([deck, *others])
    except Exception as _e8:  # noqa: BLE001
        swallowed(_e8, "forge.engine.redesign.brand_marks")
        _keep = None
    asked, got = out, put_deck(part, out)
    try:
        from engines.forge import brand_guard as _BG
        _BG.scrub(str(got), task, keep=_keep)
    except Exception as _e9:  # noqa: BLE001
        swallowed(_e9, "forge.engine.redesign.brand_guard")
    built = len(Presentation(str(got)).slides) if got.is_file() else 0
    kept = slides_asked(task, n).kept                     # "redesign it, keep slide 1": every slide is drawn here
    saved = (f"saved in place as {got.name} (Undo puts the earlier version back)" if why == "in_place" and got == asked
             else f"saved as {got.name}; {src.name} is unchanged" + beside_note(asked, got))
    lead = (f"NOT READY TO SEND: the redesigned deck still fails checks that must pass "
            f"({'; '.join(HARD_RULES[r] for r in hard)}). " if hard else "")
    return {"ok": got.exists() and not hard, "artifacts": [str(got)], "evidence": [], "turns": res.get("calls"),
            "reason": None, "redesigned": True,
            "answer": lead + (f"Redesigned all {built} slides of {src.name} with the slides engine, from the deck's own "
                              f"words and figures, and {saved}. It was " + checked_phrase(res).rstrip(". ") + "."
                              + (f" The deck had {n} slides; the new one has {built}." if built != n else "")
                              + (f" The request was to leave {slides_phrase(list(kept))} as before, but a redesign "
                                 "draws every slide again: tell the user." if kept else ""))}


def _slide_words(slide, n: int) -> str:
    """One slide as text for a rebuild: its paragraphs, table rows, chart figures and notes."""
    from pptx.oxml.ns import qn

    def said(el):
        return "".join(t.text or "" for t in el.iter(qn("a:t"))).strip()

    def walk(shapes):
        for sh in shapes:
            if sh._element.tag == qn("p:grpSp"):
                yield from walk(sh.shapes)
            elif getattr(sh, "has_table", False):
                yield "Table:"
                yield from (" | ".join(said(c._tc) for c in row.cells) for row in sh.table.rows)
            elif getattr(sh, "has_chart", False):
                ch = sh.chart
                yield (f"Chart ({ch.chart_type.name.lower()})" + (f", {said(ch._chartSpace)}" if said(ch._chartSpace) else ""))
                try:
                    cats = [str(c) for c in ch.plots[0].categories]
                    for plot in ch.plots:
                        for ser in plot.series:
                            yield f"  {ser.name}: " + ", ".join(f"{c} {v}" for c, v in zip(cats or ser.values, ser.values))
                except Exception as e:  # noqa: BLE001 - a chart kind python-pptx cannot read: the rest stands
                    swallowed(e, "forge.engine.slide_words")
            else:
                yield from (t for p in sh._element.iter(qn("a:p")) if (t := said(p)))
    lines = [f"--- Slide {n} ---", *walk(slide.shapes)]
    if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
        notes = slide.notes_slide.notes_text_frame.text.strip()
        lines += [f"Speaker notes: {notes}"] if notes else []
    return "\n".join(lines)


def redraw_slides(task: str, deck, given: str = "", *, workdir: str, task_id: str, client=None,
                  files: list[str] | None = None, model: str | None = None, density: str | None = None,
                  root=None) -> dict:
    """The slides a request is about, of a deck no run has a plan for (the person's own, one from an earlier chat,
    one with slides added since): each is built again from its own words, figures and notes plus the request and the
    attached files, then put back in its place in the deck's own master (merge.replace). The others stay as they were."""
    import shutil
    from engines.forge.build import build
    from engines.forge.merge import carry_chrome, deck_title_bold, deck_title_pt, match_title_size, replace
    from engines.forge.research import NeedFacts
    from pptx import Presentation
    deck = Path(deck)
    try:
        prs = Presentation(str(deck))
        slides = list(prs.slides)
    except Exception as e:  # noqa: BLE001 - a deck python-pptx cannot open is said plainly
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "error",
                "answer": f"{deck.name} could not be opened to change it ({type(e).__name__})."}
    heads = [{"title": s.shapes.title.text if s.shapes.title is not None else ""} for s in slides]
    which = revise_slides_asked(task, len(slides), heads, given)
    if not which:
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "error",
                "answer": (f"{deck.name} has no slides to change, and it was not built by meshpool's slides engine "
                           "in this chat. Use add_slides to put slides in it.")}
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    _learn_comment(task, client, model, str(deck))
    from engines.forge import lighten as _LT
    if client is not None and _LT.asked(task):
        return _lighter(task, deck, prs, which, client=client, task_id=task_id, model=model, root=root)
    k = len(which)
    asks = slide_asks(task, which)
    guide = (f"Draw {k} slide{'s' if k != 1 else ''} of {deck.name} again, one new slide for each slide below, in that "
             "order, with no cover slide and no closing slide. Keep each slide's facts and figures; add no figure that "
             "neither the slide, the request nor the attached files give.\n\n"
             + "\n\n".join(_slide_words(slides[n - 1], n) + (f"\nAsked for this slide: {asks[n]}" if asks[n] != task
                                                             else "") for n in which))
    others = [f for f in files or [] if Path(f).resolve() != deck.resolve()]
    brief = _brief(f"{task}\n\n{guide[:30000]}", workdir, others)
    look = {} if _plain_office(str(deck)) else (_forge_look(str(deck)) or {})
    from engines.forge import requested as RQ
    look = RQ.merge(look, RQ.parse(task))
    try:
        res = build(brief, workdir, k, client=client, task_id=task_id, density=density_from(task, None, density),
                    insert=True, research=False, **look)
    except NeedFacts as e:
        return facts_question(e)
    built = len(Presentation(res["pptx"]).slides)
    done = which[:built]
    if not done:
        return {"ok": False, "artifacts": [], "evidence": [], "turns": res.get("calls"), "reason": "error",
                "answer": f"No new version of {slides_phrase(which)} was made, so {deck.name} is unchanged."}
    out, why = deck_target(deck, task, root)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
    try:
        replace(str(deck), res["pptx"], str(part), {n: i for i, n in enumerate(done, 1)}, keep=True)
        try:                                          # the deck's own title size and repeated pieces
            if not _forge_look(str(deck)):
                carry_chrome(str(part), done)
            match_title_size(str(part), done, deck_title_pt(str(deck)), deck_title_bold(str(deck)))
        except Exception as _e:  # noqa: BLE001 - the slides stand as built
            swallowed(_e, "forge.engine.redraw.title_size")
        asked, out = out, put_deck(part, out)
    finally:
        if part.exists():
            part.unlink()
    if done == list(range(done[0], done[0] + len(done))):
        res["unresolved"] = merged_findings(res.get("unresolved") or {}, done[0], len(done))
        _renumber_qa(Path(workdir) / "qa.json", done[0], len(done))
    _note_added(workdir, out, done, len(slides), redrawn=True)
    left = sum(len(v) for v in (res.get("unresolved") or {}).values())
    saved = (f"saved in place as {out.name} (Undo puts the earlier version back)" if why == "in_place" and out == asked
             else f"saved as {out.name}; {deck.name} is unchanged"
             + (" because it is open in another app" if out != asked else ""))
    missed = which[built:]
    from pptx.oxml.ns import qn
    shown = [n for n in done if next(slides[n - 1]._element.iter(qn("p:pic")), None) is not None]
    lost = (f" The pictures that were on {slides_phrase(shown)} are not on the new version: tell the user, and put back "
            "with add_picture (edit_office_file) the ones they want.") if shown else ""
    return {"ok": out.exists() and not missed, "artifacts": [str(out)], "evidence": [], "turns": res.get("calls"),
            "reason": None,
            "answer": (f"Rebuilt {slides_phrase(done)} of {deck.name} with the slides engine, from "
                       f"{'its' if len(done) == 1 else 'their'} own words and figures and the request, in the deck's own "
                       f"master; every other slide is untouched. The deck was {saved}. It was "
                       + checked_phrase(res).rstrip(". ")
                       + (f"; {left} items are still flagged by the checks (listed in qa.json)." if left else ".")
                       + (f" {slides_phrase(missed).capitalize()} did not get a new version, so ask for "
                          f"{'it' if len(missed) == 1 else 'them'} again." if missed else "")
                       + lost + figures_sentence(res))}


def _lighter(task: str, deck: Path, prs, which: list[int], *, client, task_id: str, model: str | None, root) -> dict:
    """Less on the slides named, on the slides themselves (lighten.py): nothing is drawn again and nothing is added."""
    from engines.forge import lighten as LT
    from engines.forge.units import now_of
    said = " ".join(x for x in now_of(task, brief=True) if x)
    done = {n: LT.lighten(prs, n, said, client, model or os.environ.get("FORGE_MODEL") or "", f"{task_id}-lighter") for n in which}
    changed = [n for n, d in done.items() if d["removed"] or d["shortened"]]
    if not changed:
        return {"ok": True, "artifacts": [], "evidence": [], "turns": len(which), "reason": "done",
                "answer": f"Nothing on {slides_phrase(which)} of {deck.name} can come off without losing its message, so the deck is "
                          "unchanged. Tell the user, and ask which part feels like too much."}
    out, why = deck_target(deck, task, root)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
    try:
        prs.save(str(part))
        asked, out = out, put_deck(part, out)
    finally:
        if part.exists():
            part.unlink()
    what = []
    for n in changed:
        d = done[n]
        bits = ([f"took off {', '.join(d['removed'][:6])}"] if d["removed"] else []) + (
            [f"shortened {d['shortened']} line{'s' if d['shortened'] != 1 else ''}"] if d["shortened"] else [])
        b, a = d["words"]
        what.append(f"slide {n}: {' and '.join(bits)}" + (f" ({b} words, now {a})" if a < b else ""))
    saved = (f"saved in place as {out.name} (Undo puts the earlier version back)" if why == "in_place" and out == asked
             else f"saved as {out.name}; {deck.name} is unchanged" + beside_note(asked, out))
    return {"ok": True, "artifacts": [str(out)], "evidence": [], "turns": len(which), "reason": "done",
            "answer": f"Made {slides_phrase(changed)} lighter by taking things off, nothing added: {'; '.join(what)}. Any words that came "
                      f"off are in the speaker notes. Every other slide is untouched. The deck was {saved}. This is what was asked: tell the "
                      "user what came off, and change nothing more."}


def _whole_deck_run(deck, jobs) -> Path | None:
    """source_run, never a run that only added slides to the deck: its plan is those slides, and rebuilding the deck
    from it would put them in place of the whole deck."""
    r = source_run(deck, jobs)
    if r is not None and (Path(r) / ADDED_FILE).is_file():
        r = source_run(deck, jobs, skip_added=True)
    return r


def added_run(deck: str | Path, jobs: str | Path | None) -> tuple[Path, dict] | None:
    """(the run, its record) of the newest add_to_deck run of this chat that added slides to this very deck, else
    None. The record names the deck as saved (in place, or the copy) and where the new slides went."""
    if not jobs or not Path(jobs).is_dir():
        return None
    want = os.path.normcase(str(Path(deck).resolve()))
    kids = sorted((x for x in Path(jobs).iterdir() if x.is_dir()), key=lambda x: x.name, reverse=True)
    for d in kids + [Path(jobs)]:
        rec = added_record(d)
        if rec and (d / "slides.json").is_file() and os.path.normcase(str(Path(rec["deck"]).resolve())) == want:
            return d, rec
    return None


def _asked_slides(task: str, given: str, added: list[int], total: int = 0) -> list[int]:
    """The deck's slide numbers a revision names (the numbers given, else "slide 13" or "the last slide" in the latest
    message or the request), else the slides that were added, without those the user asked to keep. total: how many
    slides the deck has."""
    nums = {int(x) for x in re.findall(r"\d+", given or "") if int(x) > 0}
    if nums:
        return sorted(nums)
    said = slides_asked(task, total or max(added or [999]))
    if said.kind == "named":
        return list(said.slides)
    return sorted(set(added) & set(said.slides or added)) or sorted(set(added))


def _revise_added(task: str, deck: Path, run: Path, rec: dict, which: list[int], *, workdir: str, task_id: str,
                  client=None, model: str | None = None, density: str | None = None, root=None) -> dict:
    """A revision of slides add_to_deck put into the user's deck: the add run's own plan is revised (build with
    FORGE_START_FROM and revise=, as revise_deck does for a whole deck), then each revised slide replaces the old one at
    its place in the deck (merge.replace). Every other slide of the deck stays exactly as it was."""
    import json as _json
    import shutil
    from engines.forge.build import build
    from engines.forge.merge import replace
    from pptx import Presentation
    deck = Path(deck)
    placed = [int(n) for n in rec["slides"]]
    now = len(Presentation(str(deck)).slides)
    if now != int(rec.get("total") or now):          # slides were added or taken out since: the places moved
        return redraw_slides(task, deck, ", ".join(map(str, which)), workdir=workdir, task_id=task_id, client=client,
                             model=model, density=density, root=root)
    first = placed[0]
    local = [placed.index(n) + 1 for n in which]     # the add run built the new slides on their own, from 1
    from engines.forge import parts as _PT
    _PT.use_pictures(workdir, run)                              # and those the deck was built with
    slides = _json.loads((run / "slides.json").read_text())
    slides = slides.get("slides", slides) if isinstance(slides, dict) else slides
    from engines.forge.notes import QA_KEY
    slides = [{k: v for k, v in s.items() if k != QA_KEY} if isinstance(s, dict) else s for s in slides]
    _learn_comment(task, client, model, str(deck))
    start = Path(workdir) / ".revise-from"
    start.mkdir(parents=True, exist_ok=True)
    for name in ("facts.json", "storyline.json"):
        if (run / name).is_file():
            shutil.copy2(run / name, start / name)
    (start / "slides.json").write_text(_json.dumps(slides, indent=1))
    look = {} if _plain_office(str(deck)) else (_forge_look(str(deck)) or {})
    from engines.forge import requested as RQ
    look = RQ.merge(look, RQ.parse(task))
    brief = task + ("\n\nOne slide only: no cover slide and no closing slide." if len(slides) == 1 else "")
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    old = os.environ.get("FORGE_START_FROM")
    os.environ["FORGE_START_FROM"] = str(start)
    try:
        res = build(brief, workdir, len(slides), client=client, task_id=task_id, density=density_from(task, None, density),
                    insert=True, revise=slide_asks(task, local), **look)
    finally:
        if old is None:
            os.environ.pop("FORGE_START_FROM", None)
        else:
            os.environ["FORGE_START_FROM"] = old
    out, why = deck_target(deck, task, root)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part{out.suffix}")
    try:
        replace(str(deck), res["pptx"], str(part), {n: k for n, k in zip(which, local)}, keep=bool(rec.get("redrawn")))
        try:                                          # the deck's own title size on the new versions, as add_to_deck
            from engines.forge.merge import carry_chrome, deck_title_bold, deck_title_pt, match_title_size
            if not _forge_look(str(deck)):
                carry_chrome(str(part), which)
            match_title_size(str(part), which, deck_title_pt(str(deck)), deck_title_bold(str(deck)))
        except Exception as _e:  # noqa: BLE001 - the slides stand as built
            swallowed(_e, "forge.engine.revise_added.title_size")
        asked, out = out, put_deck(part, out)
    finally:
        if part.exists():
            part.unlink()
    res["unresolved"] = {k: v for k, v in merged_findings(res.get("unresolved") or {}, first, len(placed)).items()
                         if not str(k).isdigit() or int(k) in placed}
    _renumber_qa(Path(workdir) / "qa.json", first, len(placed))
    _note_added(workdir, out, placed, now)
    left = sum(len(v) for v in res["unresolved"].values())
    saved = (f"saved in place as {out.name} (Undo puts the earlier version back)" if why == "in_place" and out == asked
             else f"saved as {out.name}; {deck.name} is unchanged"
             + (" because it is open in another app" if out != asked else ""))
    return {"ok": out.exists(), "artifacts": [str(out)], "evidence": [], "turns": res.get("calls"), "reason": None,
            "added_slides": placed, "deck_slides": now,
            "answer": (f"Rebuilt {slides_phrase(which)} of {deck.name} with the slides engine, as asked, and put "
                       f"{'it' if len(which) == 1 else 'them'} back in the same place; every other slide is "
                       f"untouched. The deck was {saved}. It was " + checked_phrase(res).rstrip(". ")
                       + (f"; {left} items are still flagged by the checks (listed in qa.json)." if left else ".")
                       + figures_sentence(res))}


def _learn_comment(task: str, client, model, deck: str):
    """A comment on a deck becomes the review team's lesson (engines/review/memory.learn_from_comment), in the
    background: the revision never waits on it or fails for it. Returns the thread (None when nothing runs)."""
    if client is None or len(str(task or "").strip()) < 12:
        return None
    try:
        from engines.forge import critics
        from engines.forge.common import load_rules
        from engines.review import memory as _MEM
        m = (critics.text_models(critics.settings(load_rules())) or [model or os.environ.get("FORGE_MODEL") or ""])[0]
    except Exception:  # noqa: BLE001 - no lesson, no harm
        return None
    if not m:
        return None
    import threading
    def _both():                  # the user's comment teaches the reviewers' rules and the analyst's own notes
        _MEM.learn_from_comment("slides", task, client, m, deck)
        _MEM.learn_from_comment("analyst", task, client, m, deck)
    t = threading.Thread(target=_both, daemon=True, name="deck-lesson")
    t.start()
    return t


_SAVE_AS = re.compile(r"(?i)\bsave (?:it |this |the deck |the result )?as\b|\bas a (?:new |separate )?(?:copy|file|"
                      r"version)\b|\b(?:new|separate) (?:copy|file|version)\b|\bkeep the original\b|"
                      r"\b(?:don'?t|do not|never) (?:change|overwrite|touch) the original\b|\bleave the original\b")


def _locked(p: Path) -> bool:
    """Open in PowerPoint (~$name, or ~$ and the name less one or two letters) or LibreOffice (.~lock.name#)."""
    n = p.name
    return any((p.parent / x).exists() for x in ("~$" + n, "~$" + n[1:], "~$" + n[2:], f".~lock.{n}#"))


def deck_target(deck: Path, task: str = "", root: str | Path | None = None) -> tuple[Path, str]:
    """Where slides added to a deck are saved: the deck itself, changed in place (the chat's Undo checkpoint keeps
    the earlier version), unless the deck is open in another app (its lock file is next to it), the request asks
    for a copy ("save as", "keep the original"), or the deck is outside root, the chat's folder that Undo covers
    (no root known: nothing covers it). Daniel, round 2: "update the same deck" made "Deck (updated).pptx" beside
    the original and took more prompts to merge the two. Release review: add_slides("~/Desktop/Board.pptx") changed
    that deck in place, where Undo cannot put it back. The copy of a deck outside root is made in root, else next to
    the deck. Returns (path, "in_place" | "locked" | "save_as" | "outside")."""
    deck = Path(deck)
    try:
        inside = root is not None and Path(root).resolve() in deck.resolve().parents
    except OSError:
        inside = False
    why = ("locked" if _locked(deck) else "save_as" if _SAVE_AS.search(task or "") else
           "in_place" if inside else "outside")
    if why == "in_place":
        return deck, why
    base = deck if inside or root is None else Path(root) / deck.name
    out, i = base.with_name(f"{base.stem} (updated){base.suffix}"), 2
    while out.exists():
        out = base.with_name(f"{base.stem} (updated {i}){base.suffix}")
        i += 1
    return out, why


def panel_sentence(panel: dict | None) -> str:
    """The reviewers in the answer: the storyboard rounds and research, each persona's final score and verdict
    ("Senior partner 8.4/10 signs off; MD 7.6/10: revise, top issue: ..."), or plainly why they could not run."""
    if not panel or panel.get("status") == "off":
        return ""
    out = ""
    sb = panel.get("storyboard") or {}
    rounds = sb.get("rounds") or []
    steps = (panel.get("research") or {}).get("steps") or []
    found = sum(len(s.get("new_facts") or []) for s in steps)
    asked = sum(len(s.get("questions") or []) for s in steps)
    if rounds and any(r.get("score") is not None for r in rounds):
        out += (f" Storyboard: {len(rounds)} review round{'s' if len(rounds) != 1 else ''} before any slide was "
                f"written, {'signed off' if sb.get('signed_off') else 'not signed off'}")
        out += (f"; research answered {sum(1 for s in steps for q in s.get('questions') or [] if q.get('status') == 'found')}"
                f" of {asked} reviewer questions with {found} sourced facts." if asked else ".")
    deck = panel.get("deck") or {}
    n = len(deck.get("rounds") or [])
    if panel.get("status") == "not_run":
        why = next((r.get("why_not_run") for r in reversed(deck.get("rounds") or []) if r.get("why_not_run")),
                   None) or "no reviewer answered"
        return out + (f" The senior partner and MD reviews could not run ({why}), so the deck has no review score; "
                      "it passed the automatic checks only.")
    if panel.get("line"):
        out += f" Review panel after {n} round{'s' if n != 1 else ''}: {panel['line']}."
    issues = (deck.get("final") or {}).get("open_issues") or []
    if panel.get("status") == "revise" and issues:            # at the cap the deck ships, and says what is still open
        top = [f"{i.get('where') or 'deck'}: {str(i.get('issue') or '').rstrip('. ')}"
               for i in issues if i.get("severity") == "blocking"][:3]
        top += [f"{i.get('where') or 'deck'}: {str(i.get('issue') or '').rstrip('. ')}"
                for i in issues if i.get("severity") != "blocking"][:max(0, 4 - len(top))]
        nb = sum(1 for i in issues if i.get("severity") == "blocking")
        out += (f" Not signed off: {len(issues)} open issue{'s' if len(issues) != 1 else ''}"
                + (f" ({nb} blocking)" if nb else "") + ", among them " + "; ".join(top)
                + (". The rest are in qa.json." if len(issues) > len(top) else "."))
    return out


def checked_phrase(res: dict) -> str:
    """"checked after rendering. ", or, when LibreOffice could not draw the slides, what was not checked and why. The
    answer never says the deck was checked after rendering when it was not (0.0.23: LibreOffice failed on a Mac)."""
    nc = [x for x in res.get("not_checked") or [] if isinstance(x, (list, tuple)) and len(x) == 2]
    if not nc:
        return "checked after rendering. "
    from meshpool_harness.checks import plain_reason
    bits = "; ".join(f"{what} was not checked ({plain_reason(why, what)})" for what, why in nc[:3])
    return f"checked, but {bits}. "


def open_points(res: dict, most: int = 8) -> str:
    """What is still wrong with pages a decision is taken from, in words: a chart that was left out and why, a figure without a source, a title that
    does not give the settled answer. A count would hide it."""
    if res.get("mode") != "decision":
        return ""
    said = [f"slide {k}: {' '.join(str(m).split())[:300].rstrip('.')}" for k, ms in sorted((res.get("unresolved") or {}).items(), key=lambda x: str(x[0])) for m in ms]
    more = f"; and {len(said) - most} more in qa.json" if len(said) > most else ""
    return f" Still open, so tell the user before they send it: {'; '.join(said[:most])}{more}." if said else ""


def questions(res: dict, most: int = 6) -> str:
    """What the files do not say and only the person can add, as the questions to put before the deck goes out."""
    qs = [q.rstrip() for q in res.get("asks") or []]
    return f" The files do not say this, so ask before you send it: {' '.join(q if q[-1] in '.?!\u061f' else q + '.' for q in qs[:most])}" if qs else ""


def design_sentence(dz: dict | None) -> str:
    """Design-first pages in the answer: how many slides were image-designed and rebuilt, how many fell back."""
    if not dz:
        return ""
    per = list((dz.get("slides") or {}).values())
    done = sum(1 for d in per if d.get("path") == "image")
    back = [d for d in per if d.get("path") != "image"]
    if not per:
        return ""
    out = f" {done} of {len(per)} content slides were image-designed and rebuilt as editable shapes (originals in design/)"
    if back:
        out += f"; {len(back)} kept the standard layout ({back[0].get('why') or 'no design'})"
    return out + "."


# what a banker names in a request -> the computed page that shows it, and how to find it in the built deck
EXHIBITS = [
    ("trading comps", r"\bcomps\b|comparable compan|trading comparables|peer (?:set|multiples|trading)",
     ("benchmark",), r"peers?|ev ?/ ?ebitda|comparable"),
    ("football field", r"football[- ]field|valuation (?:summary|range)", ("football_field",), r"enterprise value|per share|methods"),
    ("LBO returns", r"\blbo\b|sponsor returns?|\birr\b|returns? summary|leveraged buy", ("lbo",),
     r"\birr\b|sponsor|returns?"),
    ("returns sensitivity", r"sensitivit", ("returns_grid", "dcf_sensitivity"), r"sensitiv|irr (?:stays|ranges)|entry and exit"),
    ("DCF", r"\bdcf\b|discounted cash", ("dcf",), r"\bdcf\b|discounted"),
    ("precedent transactions", r"precedent", ("precedent",), r"precedent|deals paid"),
    ("risks", r"\brisks?\b", (), r"\brisks?\b|downside|could (?:go wrong|break)"),
    ("situation overview", r"situation overview|company overview|business overview", (),
     r"overview|situation|the (?:target|company|business)"),
]


def _page_kind(p: dict) -> str:
    t = str(p.get("title") or "").lower()
    a = p.get("archetype") or ""
    if a == "football_field":
        return "football_field"
    if a == "benchmark" or "peers are valued" in t:
        return "benchmark"
    if "precedent" in t or "deals paid" in t:
        return "precedent"
    if "sponsor earns" in t:
        return "lbo"
    if t.startswith("irr stays"):
        return "returns_grid"
    if "sensitiv" in t:
        return "dcf_sensitivity"
    if "dcf" in t:
        return "dcf"
    return a


def asked_first(pages: list[dict], words: str) -> list[dict]:
    """Computed pages the user named rank ahead of the rest (so a short deck keeps them), in the user's order."""
    w = str(words or "")
    order = []
    for label, ask, kinds, _ in EXHIBITS:
        m = re.search(ask, w, re.I)
        if m and kinds:
            order.append((m.start(), kinds))
    order.sort()
    for p in pages:
        k = _page_kind(p)
        hit = next((i for i, (_, kinds) in enumerate(order) if k in kinds), None)
        if hit is not None:
            p["rank"] = -100 + hit
    return pages


def missing_exhibits(words: str, pptx: str) -> list[str]:
    """Exhibits the user named that no slide title or body carries (the check is on the built file)."""
    try:
        from pptx import Presentation
        texts = []
        for sl in Presentation(pptx).slides:
            texts.append(" ".join(sh.text_frame.text for sh in sl.shapes if getattr(sh, "has_text_frame", False)
                                  and sh.has_text_frame))
        blob = "\n".join(texts).lower()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for label, ask, _, found in EXHIBITS:
        if re.search(ask, str(words or ""), re.I) and not re.search(found, blob, re.I):
            out.append(label)
    return out


METHODS = [("a DCF", r"\bdcf\b|discounted cash flow", r"\bdcf\b|discounted"),
           ("precedent transactions", r"precedent", r"precedent"),
           ("a sum-of-the-parts", r"sum[- ]of[- ](?:the[- ])?parts|\bsotp\b", r"sum[- ]of|sotp")]


def invented_methods(pptx: str, fixed: list[dict], words: str) -> list[str]:
    """Valuation methods the deck names that no computed page or football-field row has and the user did not ask for
    (DeepFinance's failure: a confident claim from nowhere)."""
    if not fixed:
        return []
    have = " ".join([str(p.get("title") or "") for p in fixed] + [
        c for p in fixed for c in ((p.get("chart") or {}).get("categories") or [])]).lower()
    try:
        from pptx import Presentation
        blob = " ".join(sh.text_frame.text for sl in Presentation(pptx).slides for sh in sl.shapes
                        if getattr(sh, "has_text_frame", False) and sh.has_text_frame).lower()
    except Exception:  # noqa: BLE001
        return []
    return [lab for lab, said, own in METHODS if re.search(said, blob) and not re.search(own, have)
            and not re.search(said, str(words or ""), re.I)]


PAGE_NAMES = {"football_field": "football field", "benchmark": "trading comps", "lbo": "LBO returns",
              "returns_grid": "IRR sensitivity", "dcf": "DCF", "dcf_sensitivity": "DCF sensitivity",
              "precedent": "precedent transactions", "grid": "financial summary", "table_focus": "table"}


CLAIMS_PROMPT = """You check an investment-banking deck against its financial model before an MD sees it. Below are
the model's facts (exact figures) and the text of each slide. Find every title, sentence or bullet that states
something the facts contradict: a wrong figure, a figure under the wrong label, a hurdle cleared or missed the wrong
way, a period mislabelled, a claim of growth or margin the model does not run, a method the model does not have.
For each, give a corrected replacement that keeps the same meaning and length, uses only figures that appear in the
facts or the request, and keeps the deck's style (no new claims). Leave correct text alone. Return ONLY JSON:
{"fixes": [{"slide": 2, "old": "exact text as it appears on the slide", "new": "corrected text", "why": "short"}]}"""


def _paras(prs):
    for n, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    yield n, para


def _computed_slides(prs, fixed) -> set[int]:
    """Slide numbers that are the model's own pages (their text holds a computed page's title): never edited."""
    titles = [re.sub(r"\s+", " ", str(p.get("title") or "")).strip().lower()[:50] for p in fixed or []]
    out = set(fixed_slides(getattr(prs, "_mp_path", "") or "")) if getattr(prs, "_mp_path", "") else set()
    for n, sl in enumerate(prs.slides, 1):
        t = re.sub(r"[\s\x0b]+", " ", " ".join(sh.text_frame.text for sh in sl.shapes
                                              if getattr(sh, "has_text_frame", False) and sh.has_text_frame)).lower()
        if any(x and x in t for x in titles):
            out.add(n)
    return out


def repair_claims(pptx: str, workdir: str, wbk: str, words: str, client=None, model: str | None = None,
                  fixed: list | None = None, lost: list | None = None) -> int:
    """One model call reads the model's facts and the deck's text and proposes corrections for what contradicts the
    model; a correction is applied only when the text is found on that slide, every number in it is in the facts or
    the request, and it is no more than a fifth longer (it must still fit). Returns the number applied.
    Final review, Dec 2026: "The base case clears 25% but not 20%" at a 27.1% IRR; "the price sits at the top of the
    EBITDA range" for an entry at the median."""
    try:
        from pptx import Presentation
        facts = json.loads((Path(workdir) / "facts.json").read_text())
        facts = facts if isinstance(facts, list) else facts.get("facts", [])
        ftxt = "\n".join(f"{f.get('id')}: {f.get('text')}" for f in facts if isinstance(f, dict))[:24000]
        ftxt = model_verdicts(wbk) + "\n" + ftxt
        prs = Presentation(pptx)
        prs._mp_path = pptx
        locked = _computed_slides(prs, fixed)
        slides_txt = {}
        for n, para in _paras(prs):
            if n in locked:
                continue
            t = re.sub(r"[\s\x0b]+", " ", para.text).strip()
            if len(t) > 12:
                slides_txt.setdefault(n, []).append(t)
        body = "\n\n".join(f"Slide {n}:\n" + "\n".join(f"- {t}" for t in ts) for n, ts in slides_txt.items())
        from meshpool_harness.core.client import LiveClient
        from meshpool_harness.providers import configured_model
        from engines.forge import timeline as _TLN    # the build's call policy and journal: a resumed job pays for it once
        c = _TLN.GuardedClient(client or LiveClient("forge_claims"))
        r = c.chat(model=configured_model(model), messages=[
            {"role": "system", "content": CLAIMS_PROMPT},
            {"role": "user", "content": f"Request:\n{str(words)[:3000]}\n\nModel facts:\n{ftxt}\n\nDeck:\n{body[:20000]}"}],
            max_tokens=4000, temperature=0.0, task_id="claims", extra={"response_format": {"type": "json_object"}})
        txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        fixes = json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get("fixes") or []
    except Exception as e:  # noqa: BLE001 - the deterministic checks still run
        print(f"claim repair skipped: {type(e).__name__}: {e}", file=sys.stderr)
        if lost is not None:
            lost.append({"what": "The check of the slides' sentences against the model",
                         "why": f"{type(e).__name__}: {str(e)[:80]}".rstrip(": ")})
        return 0
    allowed = set()
    for t in [ftxt, str(words)]:
        for x in re.findall(r"\d[\d,]*(?:\.\d+)?", t):
            allowed.add(float(x.replace(",", "")))

    def ok_numbers(text: str) -> bool:
        for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
            v = float(x.replace(",", ""))
            if not any(abs(v - a) <= max(0.051, abs(a) * 0.006) for a in allowed) and v not in (1, 2, 3, 4, 5):
                return False
        return True
    done = 0
    before = set(hurdle_claims(pptx, wbk))
    backup = Path(pptx).read_bytes()
    for f in fixes[:12]:
        if not isinstance(f, dict):
            continue
        old, new, n = str(f.get("old") or "").strip(), str(f.get("new") or "").strip(), f.get("slide")
        if not old or not new or old == new or len(new) > len(old) * 1.2 + 10 or not ok_numbers(new):
            continue
        if new.startswith(old) or re.sub(r"\s*\([^)]*\)", "", new).strip() == old:
            continue                                   # a qualifier added is not a correction
        for sn, para in _paras(prs):
            if sn != n or sn in locked:
                continue
            t = re.sub(r"[\s\x0b]+", " ", para.text).strip()
            if old in t and para.runs:
                para.runs[0].text = t.replace(old, new)
                for extra in para.runs[1:]:
                    extra._r.getparent().remove(extra._r)
                done += 1
                break
    if done:
        prs.save(pptx)
        if set(hurdle_claims(pptx, wbk)) - before:   # a correction that is itself wrong is undone (a live repair
            Path(pptx).write_bytes(backup)          # turned "clears 25% but not 20%" into "clears 20% but not 25%"
            return 0                                # at a 27.1% IRR)
    return done


def model_verdicts(wbk: str) -> str:
    """The figures the claims are judged on, computed here, never left to the reader: the base-case IRR against each
    hurdle, with the price that earns it."""
    try:
        from engines.sheets.qa import recalc_values
        v = recalc_values(wbk)

        def nm(n):
            loc = v.defined_names.get(n)
            sh, cell = str(loc.attr_text).replace("$", "").split("!")
            return float(v[sh.strip("'")][cell].value)
        irr, lo, hi = nm("lbo_irr"), nm("lbo_irr_low"), nm("lbo_irr_high")
        out = [f"VERDICT: base-case IRR {irr:.1%}; it {'clears' if irr >= lo else 'does not clear'} the {lo:.0%} "
               f"hurdle and {'clears' if irr >= hi else 'does not clear'} the {hi:.0%} hurdle."]
        try:
            new = "lbo_max_ev_at_hurdle_low" in v.defined_names             # older files: lbo_max_ev_high / _low
            at_lo, at_hi = nm("lbo_max_ev_at_hurdle_low" if new else "lbo_max_ev_high"), \
                nm("lbo_max_ev_at_hurdle_high" if new else "lbo_max_ev_low")
            out.append(f"VERDICT: most a sponsor could pay is ${at_lo:,.0f}m at the {lo:.0%} hurdle and "
                       f"${at_hi:,.0f}m at the {hi:.0%} hurdle.")
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.engine.model_verdicts")
        if "Valuation" in v.sheetnames:              # where the price sits against each method's range
            ws = v["Valuation"]
            rows = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value, ws.cell(row=r, column=3).value)
                    for r in range(1, ws.max_row + 1)]
            price = next((b for a, b, _ in rows if isinstance(a, str) and a.startswith("Purchase enterprise value")
                          and isinstance(b, (int, float))), None)
            for a, lo_, hi_ in rows:
                if price is not None and isinstance(lo_, (int, float)) and isinstance(hi_, (int, float)) and a \
                        and not str(a).startswith("Purchase"):
                    pos = ("below the range" if price < lo_ else "above the range" if price > hi_ else
                           "in the lower half of the range" if price <= (lo_ + hi_) / 2 else
                           "in the upper half of the range")
                    out.append(f"VERDICT: the ${price:,.0f}m price is {pos} of {a} (${lo_:,.0f}m-${hi_:,.0f}m).")
        if "LBO" in v.sheetnames:                    # how heavy the debt service is, first and last year
            ws = v["LBO"]
            lab = {str(ws.cell(row=r, column=1).value or ""): r for r in range(1, ws.max_row + 1)}
            ri = next((r for k, r in lab.items() if k.startswith("Cash interest")), None)
            re_ = next((r for k, r in lab.items() if k.startswith("EBITDA")), None)
            if ri and re_:
                vals = [(ws.cell(row=ri, column=c).value, ws.cell(row=re_, column=c).value) for c in range(3, ws.max_column + 1)]
                vals = [(-a, b) for a, b in vals if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b]
                if vals:
                    out.append(f"VERDICT: cash interest is {vals[0][0] / vals[0][1]:.0%} of EBITDA in the first year and "
                               f"{vals[-1][0] / vals[-1][1]:.0%} in the last.")
        return "\n".join(out)
    except Exception:  # noqa: BLE001
        return ""


def model_values_missing(wbk: str) -> str:
    """Why the model's recalculated values cannot be had here (no LibreOffice, with how to install it, or LibreOffice
    could not recalculate it), recorded as not checked; "" when they can. hurdle_claims and unmatched_money find
    nothing without them, which must not read as "the slides match the model"."""
    try:
        from engines.sheets.qa import values_or_why
        why = values_or_why(wbk)[1]
    except Exception as e:  # noqa: BLE001 - an unreadable model
        why = f"{type(e).__name__}: {e}"
    if why:
        try:
            from meshpool_harness import checks
            checks.not_checked("model_figures", "the figures on the slides against the model", why, Path(wbk).name)
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.engine.model_values_missing")
    return why


def hurdle_claims(pptx: str, wbk: str) -> list[str]:
    """Sentences that say the base case clears (or misses) a hurdle the model's IRR does not: "clears 25% but not
    20%" at a 27.1% IRR (final review)."""
    try:
        from engines.sheets.qa import recalc_values
        from pptx import Presentation
        from openpyxl.utils.cell import range_boundaries   # noqa: F401 - openpyxl present
        v = recalc_values(wbk)
        loc = v.defined_names.get("lbo_irr")
        sh, cell = str(loc.attr_text).replace("$", "").split("!")
        irr = float(v[sh.strip("'")][cell].value) * 100
        blob = " ".join(sh_.text_frame.text for sl in Presentation(pptx).slides for sh_ in sl.shapes
                        if getattr(sh_, "has_text_frame", False) and sh_.has_text_frame)
        blob = re.sub(r"[\s\x0b]+", " ", blob)           # titles break lines with a vertical tab
    except Exception:  # noqa: BLE001
        return []
    out = []
    for m in re.finditer(r"(?i)\b(clears?|meets?|beats?|above)\b[^.;:]{0,40}?(\d{1,2})%[^.;:]{0,30}?\b(?:but )?not "
                         r"(?:the )?(\d{1,2})%", blob):
        a, b = float(m.group(2)), float(m.group(3))
        if not (irr >= a and irr < b):
            out.append(f'"{m.group(0).strip()}" (the base-case IRR is {irr:.1f}%)')
    for m in re.finditer(r"(?i)\b(?:clears?|meets?|beats?)\b(?: the| a)? (\d{1,2})% hurdle", blob):
        if irr < float(m.group(1)):
            out.append(f'"{m.group(0).strip()}" (the base-case IRR is {irr:.1f}%)')
    return list(dict.fromkeys(out))


_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?(bn|b|billion|m|mm|million)\b", re.I)


def unmatched_money(pptx: str, wbk: str, words: str) -> list[str]:
    """Dollar amounts on the slides that are neither a value in the (recalculated) model nor in the user's request,
    within rounding: the narrative slides are written by the model, and a reviewer found "$562.5m of equity" where
    the model had $741m."""
    try:
        from engines.sheets.qa import recalc_values
        from pptx import Presentation
        v = recalc_values(wbk)
        vals = [abs(float(c)) for ws in v.worksheets for row in ws.iter_rows(values_only=True) for c in row
                if isinstance(c, (int, float)) and not isinstance(c, bool) and abs(float(c)) >= 1]
        blob = " ".join(sh.text_frame.text for sl in Presentation(pptx).slides for sh in sl.shapes
                        if getattr(sh, "has_text_frame", False) and sh.has_text_frame)
    except Exception:  # noqa: BLE001
        return []
    stated = {round(float(m.group(1).replace(",", "")) * (1000 if m.group(2).lower().startswith("b") else 1), 1)
              for m in _MONEY.finditer(str(words or ""))}
    out = []
    for m in _MONEY.finditer(blob):
        x = float(m.group(1).replace(",", "")) * (1000 if m.group(2).lower().startswith("b") else 1)
        tol = max(0.6, abs(x) * 0.006)                     # "$1,183m" for 1,183.3; "$1.2bn" for 1,183
        if m.group(2).lower().startswith("b"):
            tol = max(tol, 50.0)
        if any(abs(x - y) <= tol for y in vals) or any(abs(x - y) <= tol for y in stated):
            continue
        out.append(m.group(0))
    return list(dict.fromkeys(out))


def computed_pages(pptx: str, fixed: list[dict]) -> list[str]:
    """Plain names of the computed pages that made it into the file (a live answer said "football field, comps, DCF,
    statements" for a one-slide comps deck, and "5 of them computed" for a 4-slide deck)."""
    try:
        from pptx import Presentation
        texts = [re.sub(r"\s+", " ", " ".join(sh.text_frame.text for sh in sl.shapes if getattr(sh, "has_text_frame",
                                                                                                  False)
                                               and sh.has_text_frame)).lower() for sl in Presentation(pptx).slides]
    except Exception:  # noqa: BLE001
        return []
    fx = fixed_slides(pptx)
    if fx and len(fx) <= len(texts):
        return list(dict.fromkeys(PAGE_NAMES.get(_page_kind(x), "model page") for x in fx.values()))
    out = []
    for p in fixed or []:
        t = re.sub(r"\s+", " ", str(p.get("title") or "")).strip().lower()[:50]
        if t and any(t in x for x in texts):
            out.append(PAGE_NAMES.get(_page_kind(p), "model page"))
    return list(dict.fromkeys(out))


def plain_rules(codes: list[str]) -> str:
    """Failing rule ids in words ("slides are not too dense; every number has a source")."""
    from engines.forge.validate_pptx import RULE_NAMES
    more = {"P23": "Chart labels sit clear of the bars", "P24": "No empty boxes", "P25": "No sentence is cut off",
            "P26": "No single word left on a line of its own", "P27": "No stray stamps or markers",
            "P28": "The requested brand is applied", "P29": "No number the sources do not support",
            "P30": "Source lines are complete", "P31": "Nothing is crowded", "P32": "The cover is filled",
            "P33": "Text is legible against its background", "P34": "Market sizes add up",
            "P35": "Title shares are supported", "P36": "Arithmetic in the text is right",
            "P37": "Labels, lines and markers sit clear of text", "P38": "Table totals add up",
            "P39": "Each table line uses one unit and one number format", "P40": "Tables fit their slide",
            "P41": "Numbers in tables are right-aligned"}
    names = [RULE_NAMES.get(c) or more.get(c, c) for c in codes]
    return "; ".join(n[0].lower() + n[1:] for n in names) or "none"


def qa_after(qa_path: Path, kept) -> list | None:
    """The failing checks in qa.json, the same list the answer counts (review: the answer said 7 and the file had 8).
    After a one-slide trim (kept = the 1-based slide kept), the file keeps only that slide's findings, as slide 1."""
    try:
        qa = json.loads(Path(qa_path).read_text())
    except Exception:  # noqa: BLE001
        return None
    fl = [f for f in qa.get("failures") or [] if isinstance(f, dict)]
    if kept:
        fl = [dict(f, slide=1, message=re.sub(rf"\bSlide {kept}\b", "Slide 1", str(f.get("message") or "")))
              for f in fl if f.get("slide") in (None, kept)]
        qa["failures"] = fl
        qa["note"] = f"Trimmed to the one slide asked for (slide {kept} of the build)."
        try:                                         # the QA file names the deck that was delivered
            import hashlib
            deck = Path(qa_path).parent / "deck.pptx"
            if deck.exists():
                qa["sha256"] = hashlib.sha256(deck.read_bytes()).hexdigest()
        except OSError:
            pass
        try:
            Path(qa_path).write_text(json.dumps(qa, indent=1))
        except OSError as _swx:
            swallowed(_swx, "forge.engine.qa_after")
    return [f for f in fl if f.get("status") == "fail"]


def fixed_slides(pptx: str) -> dict[int, dict]:
    """The model's own pages in the built deck, by slide number, from the slides.json the build wrote beside it (a
    title can be reworded on the way, so a title match missed the comps page and a "one slide" deck kept four)."""
    try:
        from pptx import Presentation
        d = json.loads((Path(pptx).parent / "slides.json").read_text())
        sl = d if isinstance(d, list) else d.get("slides") or []
        if len(sl) != len(Presentation(pptx).slides):
            return {}
        return {i: x for i, x in enumerate(sl, 1) if isinstance(x, dict) and x.get("fixed")}
    except Exception:  # noqa: BLE001
        return {}


def keep_only(pptx: str, title: str, archetype: str | None = None) -> int | None:
    """Drop every slide but the one whose text starts with the title (the computed page the user asked for alone)."""
    try:
        from pptx import Presentation
        prs = Presentation(pptx)
        want = re.sub(r"\s+", " ", str(title)).strip().lower()[:60]
        fx = fixed_slides(pptx)
        pick = next((n for n, x in fx.items() if archetype and x.get("archetype") == archetype), None) or \
            next(iter(fx), None)
        idx = pick - 1 if pick else next((i for i, sl in enumerate(prs.slides) if want and want in re.sub(
            r"\s+", " ", " ".join(sh.text_frame.text for sh in sl.shapes if getattr(sh, "has_text_frame", False)
                                  and sh.has_text_frame)).lower()), None)
        if idx is None:
            return None
        ids = prs.slides._sldIdLst
        for i, sid in reversed(list(enumerate(list(ids)))):
            if i != idx:
                prs.part.drop_rel(sid.rId)
                ids.remove(sid)
        from engines.forge.merge import _renumber
        for sh in prs.slides[0].shapes:              # a lone page has no section number and is page 1
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                t = sh.text_frame.text.strip()
                runs = sh.text_frame.paragraphs[0].runs
                if sh.name.endswith("SectionNo") and t.isdigit() and runs:
                    runs[0].text = ""
                elif sh.name == "Firm" and t.isdigit():
                    _renumber(sh._element, 1)
        prs.save(pptx)
        try:                                         # slides.json describes the delivered deck
            sj = Path(pptx).parent / "slides.json"
            d = json.loads(sj.read_text())
            sl = d if isinstance(d, list) else d.get("slides") or []
            if idx < len(sl):
                keep = [sl[idx]]
                sj.write_text(json.dumps(keep if isinstance(d, list) else dict(d, slides=keep), indent=1))
        except (OSError, ValueError):
            pass
        return idx + 1
    except Exception as e:  # noqa: BLE001
        print(f"one-slide trim skipped: {type(e).__name__}: {e}", file=sys.stderr)
        return None


_SOURCE_AFTER = re.compile(r"(?i)[\s-]*(?:\w+[\s-]+)?(?:workbook|model|file|spreadsheet|sheet|excel|xlsx|attachment)s?\b")


def narrative_topics(words: str, fixed: list[dict]) -> list[str]:
    """Exhibits the user named that no computed page covers (a situation overview, the risks; comps when no peer
    could be sourced), in the user's order: the planner must write a slide for each."""
    w = str(words or "")
    have = {_page_kind(p) for p in fixed or []}
    hits = []
    for label, ask, kinds, _ in EXHIBITS:
        m = next((m_ for m_ in re.finditer(ask, w, re.I)   # "from my DCF workbook" names the source, not a slide
                  if not _SOURCE_AFTER.match(w, m_.end())), None)       # (0.0.37: it cut a 15-slide ask to 4)
        if m and not (set(kinds) & have):
            hits.append((m.start(), label))
    return [lab for _, lab in sorted(hits)] if fixed else []


def model_first(task: str, workdir: str, task_id: str, client=None, model: str | None = None) -> dict | None:
    """A deck about an LBO or take-private with no model attached: the model is built first by the sheets engine's
    LBO recipe (engines/sheets/recipe_deal.py), so every number on the deal pages is a formula output, never a figure
    the model wrote into a slide (owner, Dec 2026: a live deck quoted a 2.36x / 18.7% return from a web tutorial and
    said "8% EBITDA growth" against the user's 25%). None when it does not apply or the build fails."""
    from engines.sheets import recipe_deal
    deal, comps = recipe_deal.applies(task), recipe_deal.applies_comps(task)
    if os.environ.get("MH_DECK_MODEL_FIRST", "1") == "0" or not (deal or comps):
        return None
    try:
        from meshpool_harness.core.client import LiveClient
        from meshpool_harness.providers import configured_model
        c = client or LiveClient("forge_model")
        if not deal:                                   # comps on their own: peers from filings, not the model
            return recipe_deal.build_comps(recipe_deal.ask_peers(task, c, configured_model(model), task_id), workdir)
        spec = recipe_deal.source_peers(recipe_deal.clean(recipe_deal.ask_inputs(task, c, configured_model(model),
                                                                                  task_id)),
                                        want=recipe_deal.peers_wanted(task), task=task)
        return recipe_deal.build_from(spec, workdir)
    except Exception as e:  # noqa: BLE001 - the deck still builds, without computed deal pages
        print(f"model-first build skipped: {type(e).__name__}: {e}", file=sys.stderr)
        return None


_SLIDE_N = re.compile(r"\bslide\s*(?:no\.?\s*|number\s*|#)?(\d+)\b", re.I)
_TITLE_TO = re.compile(r"\b(?:title|heading|headline)\b.*?\bto\s*[:\"'\u201c]*(.+?)[\"'\u201d]*\s*$", re.I | re.S)


def edit_slide_title(task: str, deck: str, *, workdir: str) -> dict | None:
    """A plain title change on one slide of a deck the user already has ("change the title on slide 3 of Board.pptx
    to X"): only that slide's title shape changes, the other slides are untouched, the earlier file is kept in the
    work folder for Undo. None when the request is not a title change with a slide number and a new text."""
    n = _SLIDE_N.search(task or "")
    ask = re.sub(r"\s+of\s+(?:(?!\bof\b)[\w .()-])+\.pptx\b", "", task or "", flags=re.I)
    t = _TITLE_TO.search(ask)
    if not (t and t.group(1).strip()):
        return None
    import shutil
    from pptx import Presentation
    prs = Presentation(deck)
    named = named_slides(ask[:t.start(1)], len(prs.slides))      # "the second slide", never one the new title names
    if not n and len(named) != 1:
        return None
    i = named[0] if len(named) == 1 else int(n.group(1))
    if not 0 < i <= len(prs.slides):
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "error",
                "answer": f"{Path(deck).name} has {len(prs.slides)} slides; there is no slide {i}."}
    shapes = [sh for sh in prs.slides[i - 1].shapes if sh.has_text_frame and sh.text_frame.text.strip()]
    title = next((sh for sh in shapes if sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type).upper()),
                 None) or min(shapes, key=lambda sh: (sh.top or 0, sh.left or 0), default=None)
    if title is None:
        return None
    tf = title.text_frame
    runs = [r for para in tf.paragraphs for r in para.runs]
    new = t.group(1).strip()
    if runs:                                   # keep the first run's font, drop the rest
        runs[0].text = new
        for r in runs[1:]:
            r.text = ""
    else:
        tf.text = new
    backup = Path(workdir) / "undo"
    backup.mkdir(parents=True, exist_ok=True)
    shutil.copy(deck, backup / Path(deck).name)
    prs.save(deck)
    return {"ok": True, "artifacts": [str(deck)], "evidence": [], "turns": 0, "reason": "done",
            "answer": f"Changed the title of slide {i} in {Path(deck).name} to \"{new}\". Other slides are unchanged."}


SOFT_NOTES = {"P16": "the slide count is not the one asked for"}      # said in the answer; the deck is still the deck
HARD_RULES = {"P14": "a title or sentence states a figure its chart does not show"}
DRAFT_TAG = " (DRAFT, failed checks)"


def mark_draft(pptx: str, failing: list, made: int, wanted: int, answer: str, task: str = "") -> tuple[str, str, list]:
    """M61 (audit, 8 Dec 2026): a deck that fails a HARD check is still written, but it is never handed over as the result.
    It is renamed '... (DRAFT, failed checks).pptx', the answer leads with which checks failed and why, and ok is False, so
    the chat shows a refusal in words and the user's earlier file is untouched. qa.json is kept beside it."""
    hard = [r for r in failing or [] if r in HARD_RULES]
    at_most = bool(re.search(r"(?i)\b(at most|up to|no more than|maximum( of)?|max\.?|not more than)\s+\d+", task or ""))
    rng = re.search(r"(?i)\b(\d+)\s*(?:-|–|—|to)\s*(\d+)\s*(?:slides|pages|slide)\b", task or "") or re.search(r"(?i)\((\d+)\s*(?:-|–|—|to)\s*(\d+)\)", task or "")
    if rng and int(rng.group(1)) <= made <= int(rng.group(2)):     # a range is met by any count inside it
        at_most = True
        wanted = made
    elif rng and made > int(rng.group(2)):
        answer = f"Note: the deck has {made} slides, more than the {rng.group(1)} to {rng.group(2)} asked for. " + answer
    short = bool(wanted and made < wanted and not at_most) or ("P16" in (failing or []) and not (at_most and made <= (wanted or made)))
    if not hard:
        if short:                    # a different slide count is a note, never a refusal (restrictions audit, 9 Dec 2026)
            answer = f"Note: the deck has {made} slides, not the {wanted} asked for. " + answer
        return pptx, answer, []
    src = Path(pptx)
    dst = src.with_name(f"{src.stem}{DRAFT_TAG}{src.suffix}")
    try:
        os.replace(src, dst)
        pptx = str(dst)
    except OSError:
        pass
    why = "; ".join(HARD_RULES[r] for r in hard)
    return pptx, (f"NOT READY TO SEND: this deck failed checks that must pass ({why}). It is saved as {Path(pptx).name} for "
                  f"you to look at, not as the finished deck; the details are in qa.json. " + answer), hard


def _dropped(e: BaseException) -> bool:
    """A dropped connection or a wait that timed out: left to the caller, which runs the engine once more (cli) or
    resumes it from its last finished step (the office job), instead of being turned into a draft here."""
    import subprocess as _sp
    return isinstance(e, (ConnectionError, TimeoutError, _sp.TimeoutExpired)) and not isinstance(e, PermissionError)


def _steady(run, workdir: str):
    """run(), and when it stops on an error of its own, twice more from its journal: first without its last few steps,
    then without anything written since the plan. What broke it is nearly always one reply of the model, and the same
    question asked again gets another (0.0.52: one stray number in one chart ended a deck ten minutes into its build)."""
    from engines.forge.research import NeedFacts
    from meshpool_harness import checkpoint as CP
    was = os.environ.get("MH_RESUME")
    try:
        for go in range(3):
            try:
                return run()
            except NeedFacts:
                raise
            except Exception as e:  # noqa: BLE001 - see above
                cp = CP.Checkpoint(workdir, read=True)
                steps = cp.steps()
                if go == 2 or _dropped(e) or not steps:
                    raise
                at = max(0, len(steps) - 4)
                if go:                          # back to the plan: the replies the first slide was written from go too
                    at = next((i for i, s in enumerate(steps) if s.startswith(("slide:", "code"))), len(steps) // 2)
                    while at and steps[at - 1].startswith("call:"):
                        at -= 1
                n = cp.forget_from(steps[at])
                swallowed(e, "forge.engine.steady")
                print(f"BUILD: {type(e).__name__}: {str(e)[:200]}; {n} steps are done again", file=sys.stderr)
                os.environ["MH_RESUME"] = "1"
    finally:
        if was is None:
            os.environ.pop("MH_RESUME", None)
        else:
            os.environ["MH_RESUME"] = was


def facts_question(e: BaseException) -> dict:
    """Strict mode (MH_DECK_STRICT_FACTS=1) stops a deck that has too few sourced figures to stand on (NeedFacts).
    That is not a crash: the user is asked for the sources, through the job's "needs an answer" step (0.0.32 audit,
    S11: the build died with a traceback and the agent rebuilt the same thing)."""
    m = re.search(r"Only (\d+) sourced figures found, (\d+) needed", str(e))
    have = f"only {m.group(1)} sourced figures, and it needs about {m.group(2)}" if m else "too few sourced figures"
    return {"ok": False, "reason": "needs an answer", "artifacts": [], "evidence": [], "turns": 0,
            "answer": (f"I found {have} to build this deck on. Which reports, filings or data should the figures come "
                       "from? Attach them or say where to find them, and I will build the deck from those.")}


def crash_draft(e: BaseException, workdir: str) -> dict:
    """The build stopped on an error after it had drawn the deck (a later check or step failed). The deck so far is
    handed over as a draft, renamed so it is never taken for the finished one, with the reason in the answer; before,
    the job found whatever .pptx was in the folder and delivered it with no word of the error (0.0.32 audit, S5).
    Nothing drawn yet: the error goes up as before."""
    deck = Path(workdir) / "deck.pptx"
    try:
        from pptx import Presentation
        n = len(Presentation(str(deck)).slides) if deck.is_file() else 0
    except Exception:  # noqa: BLE001 - a deck python-pptx cannot open is not handed over
        n = 0
    if not n:
        raise e
    why = f"{type(e).__name__}: {e}"[:300]
    dst = deck.with_name(f"{deck.stem} (DRAFT, build stopped){deck.suffix}")
    try:
        os.replace(deck, dst)
        deck = dst
    except OSError:
        pass
    return {"ok": False, "reason": f"The slides engine stopped on an error: {why}", "artifacts": [str(deck)],
            "evidence": [], "turns": None, "partial": True,
            "answer": (f"NOT FINISHED: the build stopped on an error ({why}) after it had drawn {n} slide"
                       f"{'s' if n != 1 else ''}. The deck so far is saved as {deck.name} for you to look at, as a "
                       "draft: the checks after that point did not run on it.")}


def _on_named_deck(task: str, deck: str, *, workdir: str, task_id: str, client=None, files: list[str] | None = None,
                   model: str | None = None, density: str | None = None, options: dict | None = None) -> dict | None:
    """`meshpool run "less text in deck.pptx"`: no model picks a tool here, and a request on no word list was briefed as a
    new deck and saved over the deck it named. A new deck is built only when one is asked for (named_deck.job), and
    never over the deck it is made from. None: build a new deck, as asked. An office job of a chat (its folder has a
    job.json) is left alone: the model chose make_deck there, and the job's own folder is all it writes to."""
    import shutil
    from engines.forge import named_deck as ND
    if (Path(workdir) / "job.json").is_file():
        return None
    p = Path(deck)
    what = ND.job(task, p.name)
    kw = {"task_id": task_id, "client": client, "model": model, "density": density}
    if what == "add":
        return add_to_deck(task, deck, workdir=workdir, files=[f for f in files or [] if f != deck] + [deck], **kw)
    if what == "pdf":
        from engines.forge.common import soffice_convert
        got = Path(soffice_convert(str(p), "pdf", str(Path(workdir) / ".export")))
        out, i = p.with_suffix(".pdf"), 2
        while out.exists():
            out, i = p.with_name(f"{p.stem} ({i}).pdf"), i + 1
        shutil.move(str(got), str(out))
        shutil.rmtree(Path(workdir) / ".export", ignore_errors=True)
        return {"ok": True, "artifacts": [str(out)], "evidence": [], "turns": 0, "reason": "done",
                "answer": f"Saved {p.name} as {out.name}. The deck is unchanged."}
    over = p.resolve() == (Path(workdir) / "deck.pptx").resolve()        # where a new deck is written
    from meshpool_harness.office_intent import _DECK_OUT
    if what == "new":
        if not over or _DECK_OUT.search(task):                           # "make deck.pptx, 5 slides on tea"
            return None
        sub, i = Path(workdir) / "new deck", 2                           # "use deck.pptx for a new deck on pricing"
        while sub.exists():
            sub, i = sub.with_name(f"new deck {i}"), i + 1
        sub.mkdir(parents=True)
        return solve(task, workdir=str(sub), files=list(dict.fromkeys([*_inputs(workdir, files), str(p)])),
                     options=options, **kw)
    if what == "read":
        return {"ok": False, "artifacts": [], "evidence": [], "turns": 0, "reason": "a question, not a change",
                "answer": (f"Nothing was changed in {p.name}. This command makes and changes files; to ask about the "
                           "deck, ask in a chat or with meshpool -p.")}
    if not (over or any(source_run(deck, j) or added_run(deck, j) for j in (Path(workdir).parent, workdir))):
        return None
    return revise_deck(task, deck, workdir=workdir, files=files, **kw)


def solve(task: str, *, workdir: str, task_id: str, client=None, files: list[str] | None = None,
          model: str | None = None, density: str | None = None, options: dict | None = None, **_) -> dict:
    from engines.forge import units as _UN
    task, words = _UN.split_user_words(task or "")    # the user's own words: units and counts (units.py), and the
    _UN.set_user_words(words)                           # brief itself (lead_with_user_words), on every path below
    from engines.forge import parts as _PT
    _PT.use_pictures(workdir)                                   # the pictures the user attached
    m = REVISE_RE.match(task or "")
    if m:                                                       # revise_slides: the user's follow-up on a built deck
        name = m.group(1).strip()
        deck = next((f for f in files or [] if Path(f).name == Path(name).name), None) or str(Path(workdir) / name)
        if not Path(deck).is_file():
            return {"ok": False, "answer": f"The deck {name} was not found.", "artifacts": [], "reason": "error"}
        return revise_deck(_UN.lead_with_user_words(task[m.end():], words), deck, workdir=workdir, task_id=task_id,
                           client=client, files=files,
                           model=model, density=density, slides_given=m.group(2) or "")
    if not ADD_RE.match(task or ""):                            # `meshpool run` / `meshpool work`: "fix the funnel
        deck = _named_deck(task, files, workdir)                # in deck.pptx" on a deck this engine built
        if deck:
            from engines.forge.named_deck import makes_another
            from meshpool_harness.office_intent import deck_followup
            if deck_followup(task, deck) and not makes_another(task, Path(deck).name):
                if (source_run(deck, Path(workdir).parent) or source_run(deck, workdir)
                        or added_run(deck, Path(workdir).parent) or added_run(deck, workdir)):
                    return revise_deck(task, deck, workdir=workdir, task_id=task_id, client=client, files=files,
                                       model=model, density=density)
                if whole_deck_look(task):                       # "make this deck look McKinsey": redrawn, not
                    return redesign_deck(task, deck, workdir=workdir, task_id=task_id, client=client,   # copied
                                         files=files, model=model, density=density)
                edited = edit_slide_title(task, deck, workdir=workdir)     # the user's own deck: edit it in place
                if edited:
                    return edited
                if named_slides(task, 999):                     # never brief a new deck for an edit of a slide
                    return revise_deck(task, deck, workdir=workdir, task_id=task_id, client=client, files=files,
                                       model=model, density=density)
            done = _on_named_deck(task, deck, workdir=workdir, task_id=task_id, client=client, files=files,
                                  model=model, density=density, options=options)
            if done:
                return done
    m = ADD_RE.match(task or "")
    if m:                                                       # add_slides: into the user's own deck
        name = m.group(1).strip()
        deck = next((f for f in files or [] if Path(f).name == Path(name).name), None) or str(Path(workdir) / name)
        if not Path(deck).is_file():
            return {"ok": False, "answer": f"The deck {name} was not found.", "artifacts": [], "reason": "error"}
        return add_to_deck(_UN.lead_with_user_words(task[m.end():], words), deck, workdir=workdir, task_id=task_id,
                           client=client,
                           files=[f for f in files or [] if f != deck] + [deck], model=model, density=density)
    from engines.forge.build import build
    from engines.forge.brief import complete, slide_count
    task = _UN.lead_with_user_words(task, words)                 # the user's words lead the brief
    attached = _inputs(workdir, files)                          # the CLI passes no files: the work folder's inputs
    # an open brief (audience, density, length, look) gets the recommended answers (engines/forge/brief.py)
    n = (options or {}).get("slides")                           # an explicit slides field wins over the wording
    if not n and words:                                         # ...and so does a count in the user's latest message
        from engines.forge.brief import of_sheet                # ...or in the brief they attached, by the chat's job sheet
        own = of_sheet(None, words, task[-400:], 15.0)          # ("one slide", "2-page presentation"), over the agent's wording
        n = own.most_of() if own else None
    task = complete(task, attached, {"slides": n} if n else None)
    from engines.forge import follow as FW
    example = FW.example_in(words or task, attached) if client is not None else None
    follow_note = None
    if example:                                  # 0.0.43: an example deck is followed to a T, slide by slide (follow.py)
        try:
            fr = FW.build(_brief(task, workdir, files), example, workdir, client, task_id=task_id, model=model, slides=n)
            return {"ok": Path(fr["pptx"]).is_file() and fr["slides"] > 0,
                    "answer": f"Built {Path(fr['pptx']).name}: {fr['slides']} slides. " + " ".join(fr["notes"]),
                    "artifacts": [fr["pptx"]], "evidence": [], "turns": None, "reason": None, "quality": None,
                    "followed": Path(example).name}
        except Exception as e:  # noqa: BLE001 - the deck is still built, in the example's look, and the reply says why
            if _dropped(e):
                raise
            print(f"follow the example skipped: {type(e).__name__}: {e}", file=sys.stderr)
            follow_note = (f"the slides could not be copied from {Path(example).name} one by one "
                           f"({type(e).__name__}), so the deck uses its look with new layouts")
    if model:
        os.environ.setdefault("FORGE_MODEL", model)
    slides = slide_count(task) or 10
    mode = density_from(task, options, density)
    fixed, extra = [], []
    from engines.forge.finance_pages import finance_workbook, pages_from_workbook
    cands = list(files or []) + [str(p) for p in Path(workdir).glob("*.xls*") if not p.name.startswith("~$")]
    wbk = finance_workbook(cands)
    built_model = None
    if not wbk and not re.search(r"\b(no|without) (model|valuation) pages\b", task, re.I):
        built_model = model_first(task, workdir, task_id, client, model)   # an LBO deck: the model is built first
        wbk = (built_model or {}).get("path")
    if wbk and not re.search(r"\b(no|without) (model|valuation) pages\b", task, re.I):
        try:                                                    # banker pages computed from the model's outputs
            fixed, extra = pages_from_workbook(wbk)
            for line in [x for x in model_verdicts(wbk).splitlines() if x]:   # the hurdle verdicts, computed
                extra.append({"id": f"W{len(extra) + 1}", "text": line.replace("VERDICT: ", ""),
                              "source": f"{Path(wbk).name}, LBO tab"})
        except Exception as e:                                  # noqa: BLE001 - the deck still builds without them
            print(f"model pages skipped: {type(e).__name__}: {e}", file=sys.stderr)
    review = None
    if wbk and not re.search(r"\b(no|without) (model|valuation) pages\b", task, re.I):
        # 0.0.39: the model is read like a reviewer before any slide is planned: audited, stressed, and the level of
        # the driver at which the answer flips found (engines/forge/stress.py). Its pages and facts are computed.
        from engines.forge import stress as ST
        review = ST.analyse(wbk)
        if review:
            fixed = fixed + review["pages"]
            extra = extra + review["facts"]
    if fixed:                                                   # the pages the user named come first (owner, Dec
        fixed = asked_first(fixed, words or task)               # 2026: comps, football field, LBO were dropped)
        if re.search(r"(?i)illustrative", words or task):       # "numbers labelled as illustrative": on every page
            for p_ in fixed:
                if p_.get("archetype") == "benchmark":         # peers' figures are filed, not illustrative
                    continue
                p_["footnotes"] = list(p_.get("footnotes") or []) + [
                    "Illustrative: built on stated and assumed inputs, not company guidance"]
    expect = None
    try:                    # chart pages computed from the user's own csv/xlsx (the pivot the request asks for), P22
        from engines.forge import data_pages
        dpages, dfacts, expect = data_pages.pages(task, [f for f in attached if not (fixed and f == wbk)])
        fixed, extra = fixed + dpages, extra + dfacts
    except Exception as e:  # noqa: BLE001 - the deck still builds without them
        print(f"data pages skipped: {type(e).__name__}: {e}", file=sys.stderr)
    # The computed pages count inside the slides asked for: the model writes the rest (at least 3: cover, argument,
    # next steps). Asked for fewer than that leaves room for, the first pages (football field, DCF, comps) stay.
    # 0.0.39: a deck of 8 or more keeps a fourth page for the executive summary (12 slides from a DCF came back as cover,
    # agenda, nine model pages and next steps, with no summary, once the model review added its pages)
    room = slides - (4 if slides >= 8 else 3)
    if fixed and slides <= 3 and slide_count(task):
        # one to three slides asked for: the count holds. The writer makes them, each a page that argues for a decision, from the
        # model's figures (extra); a computed page stays only where the person named it, and one slide is left for the argument
        # (a two-page brief with a workbook beside it came to five slides)
        fixed = sorted([p for p in fixed if p.get("rank", 99) < 0], key=lambda p: p.get("rank", 99))[:slides - 1]
    elif fixed and len(fixed) > room:
        keep = {id(p) for p in sorted(fixed, key=lambda p: p.get("rank", 99))[:max(2, room)]}
        fixed = [p for p in fixed if id(p) in keep]               # the most useful pages, still in deck order
    look, prof = brand_from(task, attached)
    if follow_note:                                             # said in the reply (look_notice), never silent
        LOOK_PROBLEM["note"] = "; ".join(x for x in (LOOK_PROBLEM.get("note"), follow_note) if x)
    from engines.forge import requested as RQ               # hex colours, fonts, footer text the request spells out
    look = RQ.merge(look, RQ.parse(task))                   # go into the build, and its QA loop checks them (P28)
    from engines.forge.chrome import chrome_look                # draft tag, tracker tabs, cover style, dividers:
    cl = chrome_look(task, options)                            # what the request or the options ask for
    if cl:
        look = {**look, "brand": {**(look.get("brand") or {}), **cl}}
        _keep_chrome(workdir, cl)                              # a revision of this deck keeps them (CHROME_FILE)
    if prof and prof.get("template") and Path(str(prof["template"])).is_file():     # the fast path builds on the client's own master even
        _src = prof.get("source_deck")
        look = {**look, "brand": {**(look.get("brand") or {}), "template_file": str(_src if _src and Path(str(_src)).is_file() else prof["template"])}}   # when the look is applied as colours
    iset = icon_set_for(task, options, look.get("theme"))
    if iset:                                                    # one icon set for the whole deck
        th = look.get("theme")
        look["theme"] = {**(th if isinstance(th, dict) else {"palette": th} if th else {}), "icon_set": iset}
    from engines.forge.design import mode_from as design_mode
    from engines.forge import pick_select as SEL
    kw_ = dict(density=mode, fixed_pages=fixed, extra_facts=extra, data_expectations=expect or None,
               required_topics=narrative_topics(words or task, fixed) or None, research=(options or {}).get("research"),
               design=design_mode(task, options), **look)
    # One slide asked for ("Make a slide that shows the TAM, SAM and SOM"): that slide alone, no cover and no closing
    # slide around it. Release report, Nov 2026: a live build of it planned a cover and two content slides.
    one = slides == 1 and not fixed
    # the count asked for is the count (P16): a floor of 3 turned "slides: 2" into a cover, the slide and a closing
    # page nobody asked for (p3 battery, timeline and Mekko); the floor stays only for decks with computed pages
    wanted = 1 if one else max(slides, len(fixed) + 3) if fixed and slides > 3 else slides
    _tsrc = ((look or {}).get("brand") or {}).get("template_file")
    if _tsrc and prof and not one and wanted >= 6 and Path(str(_tsrc)).is_file():
        try:                                     # the template's closing slide is added after the build: the writer gets
            from engines.forge import template_ends as _TE0      # the rest (its cover replaces the deck's own)
            from pptx import Presentation as _P0
            from engines.forge.client_frame import closing_layout as _cl0
            _t0 = _P0(str(_tsrc))                # (a template with no slides of its own ends on its closing layout)
            wanted -= _TE0.closing_slide(_t0) is not None or _cl0(_t0) is not None
        except Exception as _e0:  # noqa: BLE001
            swallowed(_e0, "forge.engine.template_count")
    brief_text = _brief(task, workdir, files)
    if review and review.get("thesis"):
        from engines.forge import stress as ST
        brief_text += "\n\n" + ST.brief_note(review)
    if one:
        brief_text += "\n\nOne slide only: no cover slide and no closing slide."
    from engines.forge.research import NeedFacts
    try:
        if SEL.wanted() > 1:                                   # best of N builds, graded (MH_BEST_OF; off by default)
            res = SEL.best_of(brief_text, workdir, SEL.wanted(), build, client=client, slides_wanted=wanted, **kw_)
        else:
            res = _steady(lambda: build(brief_text, workdir, wanted, client=client, task_id=task_id, **kw_), workdir)
    except NeedFacts as e:
        return facts_question(e)
    except Exception as e:  # noqa: BLE001 - a drawn deck is a draft with the reason; anything else goes up
        if _dropped(e):
            raise
        return crash_draft(e, workdir)
    pptx = res["pptx"]
    kept = None
    if slides == 1 and fixed:                    # "one slide: trading comps": the computed page alone (a live run of
        top = sorted(fixed, key=lambda p: p.get("rank", 99))[0]
        kept = keep_only(pptx, top.get("title") or "", top.get("archetype"))   # (a live run of it made four)
    failing = [k for k, v in res["rules"].items() if v == "fail"]
    left = sum(len(v) for v in (res.get("unresolved") or {}).values())
    qa_fails = qa_after(Path(pptx).parent / "qa.json", kept)   # the counts come from the file the user gets
    if qa_fails is not None:
        failing = sorted({f.get("rule") for f in qa_fails if f.get("rule")}, key=lambda r: int(str(r)[1:] or 0))
        left = len(qa_fails)
    try:
        from pptx import Presentation
        made = len(Presentation(pptx).slides)               # what is in the file, not what was planned
    except Exception:  # noqa: BLE001
        made = wanted
    shown = computed_pages(pptx, fixed)                       # the model's pages that are in the file
    answer = (f"Built {Path(pptx).name}: {made} slide{'s' if made != 1 else ''}, "
              + (f"{len(shown)} of them drawn straight from {Path(wbk).name} ({', '.join(shown)}), "
                 if shown and wbk else "")
              + (f"{len(expect)} chart page{'s' if len(expect) != 1 else ''} computed from "
                 f"{', '.join(dict.fromkeys(e['file'] for e in expect))}, "
                 if expect else "")
              + (f"for the {prof.get('name') or 'company'} look (see the checks on the file below), " if prof else "")
              + checked_phrase(res)
              + (f"Checks that did not fully pass: {plain_rules(failing)} ({left} item{'s' if left != 1 else ''}; "
                 "the details are in qa.json next to the deck)." if left or failing else
                 "All checks that ran passed." if res.get("not_checked") else "All checks passed."))
    answer += open_points(res) + questions(res)
    answer += look_notice(look, pptx, bool(prof))
    answer += once_only(prof, answer)
    from engines.forge import timeline as TLN               # the finishing calls run under the build's call policy and
    gclient = TLN.GuardedClient(client) if client is not None else None   # journal (a resumed job pays for them once)
    post_lost: list = []
    # The finishing steps each run on their own: one that fails is noted and the rest still run (0.0.32 audit, S8: a
    # failed cover-word call skipped the closing page, the count, the template check and the deck gates).
    _tpl = ((look or {}).get("brand") or {}).get("template_file") or (look or {}).get("template")
    try:
        _src_t = ((look or {}).get("brand") or {}).get("template_file")
        if res.get("mode") != "decision" and _src_t and Path(str(_src_t)).is_file() and bool(prof):         # the attached template's own first and last slides, whatever path built the deck
            from engines.forge import template_ends as _TE
            from pptx import Presentation as _P3
            _titles = []
            for _s in list(_P3(str(pptx)).slides):
                try:
                    _titles.append(_s.shapes.title.text if _s.shapes.title is not None else "")
                except Exception:  # noqa: BLE001
                    _titles.append("")
            def _cw(sy, us, mt):
                from meshpool_harness.core.models import role_model
                _r = gclient.chat(model=role_model("write", model or ""),
                                 messages=[{"role": "system", "content": sy}, {"role": "user", "content": us}], max_tokens=mt,
                                 temperature=0.2, task_id=f"{task_id}-coverwords", role="worker")
                return _r["choices"][0]["message"].get("content") or ""
            _own = ""
            try:                                               # the storyline's own cover title, when the plan wrote one
                _sj = json.loads((Path(workdir) / "storyline.json").read_text())
                _sj = _sj if isinstance(_sj, list) else (_sj.get("slides") or [])
                _own = next((str(x.get("title") or "") for x in _sj if isinstance(x, dict) and x.get("archetype") == "cover"), "")
            except Exception as _e8:  # noqa: BLE001
                swallowed(_e8, "forge.engine.cover_own")
            _ttl, _sub = _TE.cover_words(_cw, [t for t in _titles if t], brief_text, _own)
            _TE.apply(pptx, _src_t, _ttl, _sub)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.engine.template_ends")
        post_lost.append({"what": "Putting the template's own cover and closing slides on the deck",
                          "why": type(_e).__name__})
    try:
        if res.get("mode") != "decision":                      # a page for each decision is the whole deck: no closing page inside its limit
            ensure_closing(pptx, _tpl)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.engine.ensure_closing")
    try:                                                       # the count in the reply is the file's count after every final step
        from pptx import Presentation as _P2
        _n2 = len(_P2(str(pptx)).slides)
        answer = re.sub(r"(Built [^:]+: )\d+ slides?", lambda m_: f"{m_.group(1)}{_n2} slide{'s' if _n2 != 1 else ''}", answer, count=1)
    except Exception as _e2:  # noqa: BLE001
        swallowed(_e2, "forge.engine.count")
    try:
        answer += verified_sentence(verify_deck(pptx, _tpl), _tpl)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.engine.verified")
    try:                                                       # a page that is still only a title after the repair passes is cut, and the reply says so
        from engines.forge import codedeck as _CDK
        from pptx import Presentation as _P4
        _bad = [n for n in _CDK.bare_pages(Path(str(pptx))) if n < len(_P4(str(pptx)).slides)]
        if _bad:
            _pr = _P4(str(pptx))
            _lst = _pr.slides._sldIdLst
            for _n in sorted(_bad, reverse=True):
                _sid = list(_lst)[_n - 1]
                _pr.part.drop_rel(_sid.rId)
                _lst.remove(_sid)
            from engines.forge.merge import renumber as _renum
            _renum(_pr)                                        # the pages after the cut move up
            _pr.save(str(pptx))
            _k = len(_pr.slides)
            answer = re.sub(r"(Built [^:]+: )\d+ slides?", lambda m_: f"{m_.group(1)}{_k} slide{'s' if _k != 1 else ''}", answer, count=1)
            answer += f" I removed slide{'s' if len(_bad) > 1 else ''} {', '.join(map(str, _bad))} because {'they' if len(_bad) > 1 else 'it'} had a title and no content."
    except Exception as _e5:  # noqa: BLE001
        swallowed(_e5, "forge.engine.cut_empty")
    try:
        from engines.forge import deck_gates as _DG
        _facts = []
        try:
            _fj = json.loads((Path(workdir) / "facts.json").read_text())
            _facts = _DG.dedupe_facts([f_ for f_ in (_fj if isinstance(_fj, list) else _fj.get("facts", [])) if isinstance(f_, dict)])
        except Exception as _e7:  # noqa: BLE001
            swallowed(_e7, "forge.engine.gate_facts")
        _src = []
        for _nm_ in ("storyline.json", "slides.json"):
            try:
                _src += _DG.source_texts(json.loads((Path(workdir) / _nm_).read_text()))
            except Exception as _e8:  # noqa: BLE001 - no working file, no source to compare with
                swallowed(_e8, "forge.engine.gate_sources")
        _lf = _DG.run(pptx, template=_tpl if _tpl and Path(str(_tpl)).is_file() else None, facts=_facts or None, sources=_src or None)
        if _lf:
            answer = re.sub(r" (All checks that ran passed\.|All checks passed\.|Checks that did not fully pass: none[^.]*\.)", "", answer)
            answer += " " + _DG.reply_lines(_lf)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.engine.deck_gates")
    answer += figures_sentence(res)
    from engines.forge import truth as _TT
    answer += _TT.in_words(res.get("truth"))
    from engines.forge import trace as TR
    answer += TR.reply_sentence(res.get("trace"))              # figures nothing traces: said plainly, with a question
    answer += design_sentence(res.get("design"))
    answer += panel_sentence(res.get("panel"))
    give_model = False
    if built_model:                                            # the Excel model behind the numbers: delivered only when
        from engines.review import job as _JOB                 # the request asks for a workbook too (owner, Dec 2026:
        give_model = ".xlsx" in _JOB.kinds_of(_JOB.load(os.environ.get("MH_CHAT_ID")))  # "I asked for one PowerPoint and got several files")
        answer = (" ".join((built_model.get("notes") or [])[:1]) + " " if built_model.get("notes") else "") + answer
        rest = " ".join((built_model.get("notes") or [])[1:])
        answer += (f" Every number on the deal pages comes from {Path(built_model['path']).name}, which is attached"
                   if give_model else
                   " Every number on the deal pages comes from an Excel model built for this deck; it is kept with "
                   "the build, and you can ask for it") + (f". {rest}" if rest else ".")
    miss = missing_exhibits(words or task, pptx)
    if miss:
        answer += " Not in the deck although asked for: " + ", ".join(miss) + "."
    if wbk and os.environ.get("MH_CLAIM_REPAIR", "1") != "0":   # titles and sentences checked against the model
        fixed_n = repair_claims(pptx, workdir, wbk, words or task, client, model, fixed=fixed, lost=post_lost)
        if fixed_n:
            answer += (f" I corrected {fixed_n} sentence{'s' if fixed_n != 1 else ''} on the slides that did not match "
                       "the model.")
    why_not = model_values_missing(wbk) if wbk else ""
    if why_not:                                                # the figure checks below need the model's values
        answer += f" Not checked: the figures on the slides against the model ({why_not.rstrip('.')})."
    loose = unmatched_money(pptx, wbk, words or task) if wbk and not why_not else []
    if loose:
        answer += (" Check before sending: " + "; ".join(loose[:4]) + (" (and more)" if len(loose) > 4 else "")
                   + " on the slides " + ("is" if len(loose) == 1 else "are") + " not a figure in the model.")
    wrong_h = hurdle_claims(pptx, wbk) if wbk and not why_not else []
    if wrong_h:
        answer += " Check before sending: " + "; ".join(wrong_h[:3]) + "."
    extra_m = invented_methods(pptx, fixed, words or task)
    if extra_m:
        answer += (" Check before sending: the deck mentions " + " and ".join(extra_m) + ", which the model does not "
                   "contain.")
    rv = res.get("review") or {}
    if rv.get("score") is not None:                            # the partner review's verdict, said plainly
        answer += (f" Partner review: {rv['score']}/10, "
                   + ("ready to send." if rv.get("verdict") == "ship" else
                      f"slides {', '.join(map(str, rv.get('fix') or []))} still need work"
                      + (f" (most common: {rv['top'][0]['example']})" if rv.get("top") else "") + "."))
    if rv.get("note"):                                         # the review did not run (or only in part): say why
        answer += f" ({rv['note']}.)" if rv.get("score") is not None else f" {rv['note'][0].upper()}{rv['note'][1:]}."
    if res.get("content_failed"):                              # said in the chat; never written into the file
        answer += " Not written: " + "; ".join(res["content_failed"]) + "."
    qual = res.get("quality")                                  # the quality gate (critics.gate_report), said plainly
    if qual and not qual.get("ready"):
        answer += " Not ready to send: " + qual.get("summary", "some slides are below the quality bar.")
    _tl = dict(res.get("timeline") or {})                      # rounds cut, fallbacks and lost steps: one plain line
    _tl["lost"] = list(_tl.get("lost") or []) + post_lost
    answer += TLN.reply_line(_tl)
    try:                                                       # owner, Dec 2026: no firm or logo nobody asked for, whatever
        from engines.forge import brand_guard as _BG           # the model wrote (a deterministic pass, not a prompt)
        from engines.forge import render as _R0
        _BG.scrub(str(pptx), words or task, [_R0.BRAND.get("client"), _R0.BRAND.get("advisor")],
                  keep=_BG.marks(files or []))
    except Exception as _e9:  # noqa: BLE001
        swallowed(_e9, "forge.engine.brand_guard")
    pptx, answer, hard = mark_draft(pptx, failing, made, wanted if not one else 1, answer, task)    # M61: a deck that fails
    return {"ok": Path(pptx).exists() and not hard and bool((res.get("trace") or {}).get("done", True)), "answer": answer,   # its own hard checks is a draft
            "artifacts": [pptx] + ([built_model["path"]] if built_model and give_model else []), "evidence": [],
            "turns": res.get("calls"), "reason": None,
            # {"ready": bool, "slides": [{"n", "ok", "title", "problems": [plain English], "codes"}], "summary": str};
            # ready is False while any slide is below the bar. None when the gate did not run (MH_QUALITY_GATE=0).
            "quality": qual}


from engines.forge.integrity import sealing as _sealing  # noqa: E402

solve = _sealing(solve)         # the check files next to what was built are signed once the engine is done
