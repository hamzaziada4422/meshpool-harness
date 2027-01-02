"""Make a slide lighter by taking things off it, on the slide itself.

"Make slide 3 lighter, there is too much on it", said of a client's own slide with a title and one chart, was drawn again from
its words by the slides engine and came back with a callout, three points, a comparison row and a longer title, even when the
request said "no bullets, no cards" (24 December 2026). Here the slide is not drawn again. One model call says what goes and which
lines get shorter; code takes only removals and shorter lines whose figures were there before, so nothing can be added. What
comes off goes to the speaker notes, and a chart or picture left alone takes the room.

    asked(task) -> bool                       the user's own words ask for less on a slide, and for nothing else
    lighten(prs, n, said, client, model) -> {"removed": [...], "shortened": k, "words": (before, after)}     # changes prs in place
"""
from __future__ import annotations

import json
import re

_LESS = re.compile(
    r"(?i)\b(?:light(?:er|en)|declutter|less (?:text|on|crowded|busy|dense|cluttered|content|stuff|words?)|fewer (?:words|points|elements|things|items)|"
    r"too (?:much|busy|crowded|dense|full|cluttered|wordy|heavy)|simplif\w+|simpler|(?:cut|trim|strip|pare|slim) (?:it |this |the \w+ |slides? \d+ )?(?:right )?(?:down|back)|"
    r"reduce the (?:text|words|clutter|content))\b"
    r"|أخف|خفف|خفّف|بسّط|بسط|مزدحم|زحمة|(?:نص|كلام|محتوى)\w* (?:كثير|أقل|زائد)|قلل|قلّل|اختصر")
_MORE = re.compile(
    r"(?i)\b(?:add|insert|include|replace|swap|change|turn|convert|translate|redesign|redo|recolou?r|lighter (?:shade|colou?r|blue|grey|gray|green|tone|font|theme|background)|"
    r"(?:colou?r|background|font|theme|shade|blue|grey|gray|green)s?\b.{0,20}\blighter|make (?:it|them) (?:blue|red|green)|move|split|instead|update|new)\b"
    r"|أضف|غيّر|غير |ترجم|استبدل|بدّل|لون")
_FIG = re.compile(r"\d[\d,.]*")
_SOURCE = re.compile(r"(?i)^\s*(?:source|sources|note|المصدر)\b")

PROMPT = """A person says a slide of theirs has too much on it. You see its shapes: an id, what each is, where it sits and its
paragraphs. Say what comes off and which paragraphs get shorter. You cannot add anything.
Take off first: empty boxes and decoration, then what says again what the title or the chart says, then detail nobody needs in the
room. Shorten what stays: a point is one short line, at most ten words,
with no full stop. Keep the slide's message, its main chart, table or picture, and the figures the
message rests on. A wordy slide ends at about half its words; a slide that holds little loses only what is in the way.
Shortened text is in the paragraph's own language, uses only its own words and figures, and makes sense by itself.
Return ONLY JSON: {"remove": [shape ids], "shorten": [{"id": 5, "p": 0, "text": "the shorter paragraph"}], "drop": [{"id": 5, "p": 2}]}
"drop" takes a paragraph out of a shape that stays."""


def asked(task: str) -> bool:
    """Do the user's own words ask for less on the slide and for nothing else? A request with no words of the user in it is
    read itself."""
    from meshpool_harness.ui import message_files as MF

    from .units import now_of
    said, request = now_of(task, brief=True)
    said = MF.NOTE.split(said or re.sub(r"^\s*(?:\[[^\]]*\]\s*)+", "", request), maxsplit=1)[0]
    return bool(_LESS.search(said)) and not _MORE.search(said)


def _paras(sh) -> list:
    from pptx.oxml.ns import qn
    return [p for p in sh._element.iter(qn("a:p")) if "".join(t.text or "" for t in p.iter(qn("a:t"))).strip()]


def _said(p) -> str:
    from pptx.oxml.ns import qn
    return "".join(t.text or "" for t in p.iter(qn("a:t"))).strip()


def _kind(sh) -> str:
    from pptx.oxml.ns import qn
    if getattr(sh, "has_chart", False):
        return "chart"
    if getattr(sh, "has_table", False):
        return "table"
    tag = sh._element.tag
    if tag == qn("p:pic"):
        return "picture"
    if tag == qn("p:cxnSp"):
        return "line"
    if tag == qn("p:grpSp"):
        return "group"
    return "text" if _paras(sh) else "empty box"


_FURNITURE = {"dt", "ftr", "sldNum"}


def _body(slide, W: int, H: int) -> list:
    """The shapes a person sees as the slide's content: no title, footer, page number, source line or full-page background."""
    title = slide.shapes.title
    out = []
    for sh in slide.shapes:
        ph = sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}ph")
        if (title is not None and sh.shape_id == title.shape_id) or (ph is not None and ph.get("type") in _FURNITURE):
            continue
        if (sh.width or 0) > 0.95 * W and (sh.height or 0) > 0.95 * H and _kind(sh) in ("picture", "empty box"):
            continue
        ps = _paras(sh)
        if ps and _SOURCE.match(_said(ps[0])):
            continue
        out.append(sh)
    return out


def _words(shapes) -> int:
    return sum(len(_said(p).split()) for sh in shapes if _kind(sh) in ("text", "group") for p in _paras(sh))


def _inventory(slide, body, W: int, H: int) -> str:
    title = slide.shapes.title
    lines = [f"Title (stays as it is): {title.text_frame.text.strip() if title is not None else ''}"]
    for sh in body:
        x, y, w, h = (round(100 * (v or 0) / d) for v, d in ((sh.left, W), (sh.top, H), (sh.width, W), (sh.height, H)))
        lines.append(f"[{sh.shape_id}] {_kind(sh)}, {w}% x {h}% of the slide, at {x}% from the left and {y}% from the top")
        if _kind(sh) == "chart":
            try:
                ch = sh.chart
                lines.append("    " + "; ".join(f"{s.name}: " + ", ".join(f"{c} {v}" for c, v in zip(ch.plots[0].categories, s.values))
                                                for s in ch.plots[0].series)[:600])
            except Exception as e:  # noqa: BLE001 - a chart kind that cannot be read is still named
                from meshpool_harness.core.swallowed import swallowed
                swallowed(e, "forge.lighten.chart")
        elif _kind(sh) == "table":
            lines += ["    " + " | ".join(c.text.strip() for c in r.cells)[:200] for r in list(sh.table.rows)[:12]]
        else:
            lines += [f"    p{i}: {_said(p)}" for i, p in enumerate(_paras(sh))]
    return "\n".join(lines)


def _set(p, text: str) -> None:
    """The paragraph with that text, in the look of its first run."""
    from pptx.oxml.ns import qn
    runs = [r for r in p.iter(qn("a:r"), qn("a:fld"))]
    first = next((r for r in runs if (r.findtext(qn("a:t")) or "").strip()), runs[0])
    first.find(qn("a:t")).text = text
    for el in [*runs, *p.findall(qn("a:br"))]:
        if el is not first:
            el.getparent().remove(el)


def _shorter(old: str, new: str) -> bool:
    figs = {f.strip(".,") for f in _FIG.findall(new)} - {f.strip(".,") for f in _FIG.findall(old)}
    return bool(new) and len(new) < len(old) and not figs


def _grow(slide, body_before: tuple, gone: bool, W: int, H: int) -> None:
    """A chart or picture that is now the only thing across its rows takes the width the content had."""
    if not gone:
        return
    left, right, top, bottom = body_before
    now = _body(slide, W, H)
    shows = [s for s in now if _kind(s) in ("chart", "picture")]
    if len(shows) != 1:
        return
    sh = shows[0]
    beside = [s for s in now if s is not sh and s.shape_id != sh.shape_id and (s.top or 0) < sh.top + sh.height and (s.top or 0) + (s.height or 0) > sh.top]
    lo = max([left] + [s.left + s.width for s in beside if s.left + s.width <= sh.left + sh.width / 2])
    hi = min([right] + [s.left for s in beside if s.left >= sh.left + sh.width / 2])
    if hi - lo <= sh.width * 1.05:
        return
    if _kind(sh) == "chart":
        sh.left, sh.width = int(lo), int(hi - lo)
    else:                                                  # a picture keeps its shape: as large as fits, in the middle
        k = min((hi - lo) / sh.width, max(1.0, (bottom - top) / sh.height), 1.6)
        w, h = int(sh.width * k), int(sh.height * k)
        if sh.top + h > bottom:
            h = int(min(h, bottom - sh.top))
            w = int(h * sh.width / sh.height)
        sh.left, sh.width, sh.height = int(lo + (hi - lo - w) / 2), w, h


def _fit(slide, sh) -> None:
    """Text that still runs past its box after the cut is set a little smaller, all of it alike, down to 14 pt."""
    from pptx.oxml.ns import qn
    from pptx.util import Pt
    from .edits import fit_text
    body = sh._element.find(".//" + qn("a:bodyPr"))
    ps = _paras(sh)
    if not ps or body is None or not sh.has_text_frame or body.get("vert") not in (None, "horz"):
        return
    sizes = [int(e.get("sz")) / 100 for p in ps for e in p.iter(qn("a:rPr")) if e.get("sz")]
    now = max(sizes) if sizes else _inherited(slide, sh)
    if not now or len(set(sizes)) > 1:
        return
    auto = body.find(qn("a:normAutofit"))
    if auto is not None and auto.get("fontScale"):          # the scale fitted the longer text: PowerPoint works it out again
        auto.attrib.pop("fontScale")
        auto.attrib.pop("lnSpcReduction", None)
    inset = 0.4 if sh.is_placeholder else 0.2               # a list's text starts after its bullet
    gap = 0.25 * now / 72 * (len(ps) - 1)
    got = fit_text("\n".join(_said(p) for p in ps), sh.width / 914400 - inset, sh.height / 914400 - 0.1 - gap, max_pt=now, min_pt=14.0)
    if got["size_pt"] < now:
        for p in ps:
            for run in sh.text_frame.paragraphs:
                if run._p is p:
                    for x in run.runs:
                        x.font.size = Pt(got["size_pt"])


def _inherited(slide, sh) -> float:
    """The size a placeholder's first level takes from its layout or master, in points; 18 for a plain text box."""
    from pptx.oxml.ns import qn
    if not sh.is_placeholder:
        return 18.0
    idx, kind = sh.placeholder_format.idx, sh.placeholder_format.type
    for part in (slide.slide_layout, slide.slide_layout.slide_master):
        for q in part.placeholders:
            if q.placeholder_format.idx == idx or q.placeholder_format.type == kind:
                e = q._element.find(".//" + qn("a:lstStyle") + "/" + qn("a:lvl1pPr") + "/" + qn("a:defRPr"))
                if e is not None and e.get("sz"):
                    return int(e.get("sz")) / 100
    e = slide.slide_layout.slide_master._element.find(".//" + qn("p:bodyStyle") + "/" + qn("a:lvl1pPr") + "/" + qn("a:defRPr"))
    return int(e.get("sz")) / 100 if e is not None and e.get("sz") else 18.0


def _to_notes(slide, lines: list[str]) -> None:
    lines = [x for x in lines if x.strip()]
    if lines:
        tf = slide.notes_slide.notes_text_frame
        if tf is not None:
            tf.text = (tf.text.rstrip() + "\n\n" if tf.text.strip() else "") + "Taken off the slide:\n" + "\n".join(lines)


def lighten(prs, n: int, said: str, client, model: str, task_id: str = "lighten") -> dict:
    """Slide n (from 1) of an open presentation with less on it. {"removed": [what], "shortened": k, "words": (before, after)}."""
    from pptx.oxml.ns import qn
    slide = list(prs.slides)[n - 1]
    W, H = prs.slide_width, prs.slide_height
    body = _body(slide, W, H)
    before = _words(body)
    box = (min((s.left for s in body), default=0), max((s.left + s.width for s in body), default=W),
           min((s.top for s in body), default=0), max((s.top + s.height for s in body), default=H))
    by = {s.shape_id: s for s in body}
    plan: dict = {}
    from meshpool_harness.core.models import reviewer_models
    for m in [model, *reviewer_models(None, model)] if body else []:
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content":
                            f"What the person said: {said[:600]}\n\nTHE SLIDE\n{_inventory(slide, body, W, H)[:12000]}"}],
                            max_tokens=6000, temperature=0.1, task_id=task_id, role="worker", extra={"response_format": {"type": "json_object"}})
            txt = r["choices"][0]["message"].get("content") or ""
            plan = json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
            break
        except Exception as e:  # noqa: BLE001 - the next model; without any, the empty boxes still go
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "forge.lighten")
    remove = {int(i) for i in plan.get("remove") or [] if str(i).isdigit()} & set(by)
    remove |= {i for i, s in by.items() if _kind(s) == "empty box" and s.width * s.height > 0.01 * W * H
               and not any(o is not s and s.left <= o.left and s.top <= o.top and o.left + o.width <= s.left + s.width
                           and o.top + o.height <= s.top + s.height for i2, o in by.items() if i2 not in remove)}
    main = [i for i, s in by.items() if _kind(s) in ("chart", "table", "picture")]
    if main and set(main) <= remove:                       # the exhibit is what the slide is for: the largest one stays
        remove.discard(max(main, key=lambda i: by[i].width * by[i].height))
    if body and set(by) <= remove:
        remove.discard(max(by, key=lambda i: _words([by[i]])))
    off, short, removed, touched = [], 0, [], set()
    for key, act in (("shorten", "set"), ("drop", "cut")):
        cells = {(int(e["id"]), int(e["p"])): str(e.get("text") or "").strip() for e in plan.get(key) or []
                 if isinstance(e, dict) and str(e.get("id", "")).isdigit() and str(e.get("p", "")).isdigit()}
        for i in {i for i, _ in cells} & set(by) - remove:
            ps = _paras(by[i])
            if _kind(by[i]) not in ("text", "group"):
                continue
            for k, p in enumerate(ps):
                old = _said(p)
                if (i, k) not in cells or p.getparent() is None:
                    continue
                if act == "set" and _shorter(old, cells[i, k]):
                    _set(p, cells[i, k])
                elif act == "cut" and len(_paras(by[i])) > 1:
                    p.getparent().remove(p)
                else:
                    continue
                off.append(old)
                short += 1
                touched.add(i)
    for i in sorted(remove):
        s = by[i]
        off += [_said(p) for p in _paras(s)]
        removed.append(_kind(s) if not _paras(s) else f"\"{_said(_paras(s)[0])[:60]}\"")
        s._element.getparent().remove(s._element)
    root = slide._element
    for c in list(root.iter(qn("p:cxnSp"))):               # a line to a shape that is gone points at nothing
        ends = {e.get("id") for t in ("a:stCxn", "a:endCxn") for e in c.iter(qn(t))}
        if ends & {str(i) for i in remove} and c.getparent() is not None:
            c.getparent().remove(c)
    tm = root.find(qn("p:timing"))
    if tm is not None and any(e.get("spid") in {str(i) for i in remove} for e in tm.iter(qn("p:spTgt"))):
        root.remove(tm)
    _grow(slide, box, bool(remove), W, H)
    for i in touched - remove:
        if _kind(by[i]) == "text":
            _fit(slide, by[i])
    _to_notes(slide, off)
    return {"removed": removed, "shortened": short, "words": (before, _words(_body(slide, W, H)))}
