"""The template's own cover and closing slides, put into a finished deck after the build (whatever path built it).

The kit keeps them while it builds when it can; this is the guarantee for the paths that cannot (a writer that never called K.cover, a
fallback that built on the default design): the template's first slide is cloned in front, its last slide at the end, pictures and all, and
only their words are replaced (Hamza, 9 Dec 2026: 'the exact same landing page, only the title changed')."""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _clone(src_slide, dst_prs, layout):
    """A copy of src_slide inside dst_prs: shapes (pictures re-embedded), background, on the given layout."""
    new = dst_prs.slides.add_slide(layout)
    for ph in list(new.placeholders):
        ph._element.getparent().remove(ph._element)
    for el in list(new.shapes._spTree):
        if el.tag.endswith("}sp") or el.tag.endswith("}pic") or el.tag.endswith("}grpSp") or el.tag.endswith("}cxnSp"):
            new.shapes._spTree.remove(el)
    for el in src_slide.shapes._spTree:
        if el.tag.endswith(("}sp", "}pic", "}grpSp", "}cxnSp", "}graphicFrame")):
            new.shapes._spTree.append(copy.deepcopy(el))
    def remap(root, src_part, dst_part):
        for node in root.iter():
            for attr in (R + "embed", R + "link"):
                rid = node.get(attr)
                if rid and rid in src_part.rels:
                    rel = src_part.rels[rid]
                    if rel.is_external:
                        continue
                    try:
                        _, nrid = dst_part.get_or_add_image_part(__import__("io").BytesIO(rel.target_part.blob))
                        node.set(attr, nrid)
                    except Exception as e:  # noqa: BLE001
                        swallowed(e, "forge.template_ends.remap")
    remap(new.shapes._spTree, src_slide.part, new.part)
    bg = src_slide._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
    if bg is not None:
        nb = copy.deepcopy(bg)
        remap(nb, src_slide.part, new.part)
        new._element.cSld.insert(0, nb)
    return new


def _layout(prs, src_slide):
    """The deck's layout for a cloned slide: the one it had in the template, whose placeholders and background its words
    inherit their place, size and colours from. On a blank layout a cover lost its field and its large title and opened
    the deck as a small line on a white page. Blank stays the choice for a deck built on another design."""
    want = src_slide.slide_layout.name or ""
    return (next((l for l in prs.slide_layouts if want and l.name == want), None)
            or next((l for l in prs.slide_layouts if (l.name or "").lower() == "blank"), None)
            or min(prs.slide_layouts, key=lambda l: len(l.placeholders)))


def closing_slide(prs):
    """The template's closing slide, or None: its last slide when the layout or the words say so, or when it is a picture
    page. A last slide with body text in a content layout is a sample page, not a closing one."""
    slides = list(prs.slides)
    if len(slides) < 2:
        return None
    last = slides[-1]
    words = " ".join(sh.text_frame.text for sh in last.shapes if sh.has_text_frame)
    if re.search(r"(?i)closing|thank|\bend\b|contact|back ?cover|disclaimer|legal notice", f"{last.slide_layout.name or ''} {words}"):
        return last
    sample = any(sh.is_placeholder and re.match(r"BODY|OBJECT|CHART|TABLE", str(sh.placeholder_format.type))
                 for sh in last.shapes)
    return None if sample or len(words.split()) > 60 else last


def _own_cover(prs):
    """The cover the engine drew itself, which the template's cover replaces; None when the deck opens on another page."""
    first = next(iter(prs.slides), None)
    if first is None:
        return None
    ours = str(first._element.cSld.get("name") or "").startswith("arch:cover ")      # whatever its design draws (openings.py)
    return first if ours or any(sh.name == "CoverRule" for sh in first.shapes) else None


def _drawings(slide) -> int:
    return sum(not sh.is_placeholder for sh in slide.shapes)


def _on_client_layout(prs, src):
    """The cover drawn in the template's cover layout (client_frame.py) when the template's own first slide shows more than the
    layout does (a photo, a coloured field): that slide replaces it. None when the drawn cover is complete already."""
    first = next(iter(prs.slides), None)
    same = first is not None and first._element.cSld.get("name") == "ov_cover" and first.slide_layout.name == src.slide_layout.name
    return first if same and _drawings(src) > _drawings(first) else None


def _move(prs, slide, to_index):
    lst = prs.slides._sldIdLst
    for sid in list(lst):
        if prs.part.related_part(sid.rId) is slide.part:
            lst.remove(sid)
            lst.insert(to_index, sid) if to_index < len(lst) else lst.append(sid)
            return


def apply(pptx, template, title: str, subtitle: str = "") -> dict:
    """Make sure the deck opens on the template's cover and ends on its closing. Returns what was done."""
    done = {"cover": False, "closing": False}
    try:
        from pptx import Presentation
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import kit as K
        tpl = Presentation(str(template))
        prs = Presentation(str(pptx))
        ts = list(tpl.slides)
        if not ts:
            return done
        names = [s._element.cSld.get("name") for s in prs.slides]
        drawn = _on_client_layout(prs, ts[0])
        if "ov_cover" not in names or drawn is not None:
            own = drawn if drawn is not None else _own_cover(prs)
            if own is not None:
                subtitle = subtitle or next((sh.text_frame.text for sh in own.shapes if sh.name.startswith("Subtitle")
                                             and sh.has_text_frame), "")
            cv = _clone(ts[0], prs, _layout(prs, ts[0]))
            K._set_texts(cv, title, subtitle or None)
            cv._element.cSld.set("name", "ov_cover")
            _move(prs, cv, 1 if own is not None else 0)
            done["cover"] = True
        end = closing_slide(tpl)
        if "ov_closing" not in names and end is not None:
            cl = _clone(end, prs, _layout(prs, end))
            K._set_texts(cl, "Thank you")
            cl._element.cSld.set("name", "ov_closing")
            _move(prs, cl, len(prs.slides._sldIdLst))
            done["closing"] = True
        if done["cover"] and own is not None:      # last of all: a page added after one is removed takes a name in use, and
            lst = prs.slides._sldIdLst             # the file would hold two parts of one name
            prs.part.drop_rel(lst[0].rId)
            lst.remove(lst[0])
        if done["cover"] or done["closing"]:
            from engines.forge.merge import renumber
            renumber(prs)
            prs.save(str(pptx))
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.template_ends")
        print(f"template ends could not be added: {type(e).__name__}: {e}", file=sys.stderr)
    return done


def _whole(t: str, n: int = 8) -> str:
    """A phrase of at most about n words that ends at a clause or sentence boundary, never on a joining word and never inside a
    bracket. With no boundary in reach it keeps up to twice n whole words (a long title shrinks to fit) instead of a cut."""
    from .fit import shorten
    full = re.sub(r"\s+", " ", str(t or "")).strip()
    full = re.sub(r"\s*\([^)]*\)", "", full)                    # a bracketed aside is not part of a title
    full = re.sub(r"\s*\([^)]*$", "", full).strip()               # an unclosed bracket and what follows it
    if len(full.split()) <= n:
        return full.rstrip(" ,;:-")
    got = shorten(full, n, 3)
    if full.startswith(got) and not re.match(r"[,;:.!?]", full[len(got):len(got) + 1]):
        wide = shorten(full, 2 * n, 3)                         # no boundary inside n words: look further, up to 2n
        if wide and len(wide.split()) > len(got.split()) and re.match(r"[,;:.!?]", full[len(wide):len(wide) + 1] or "."):
            return wide
        got = shorten(full, 2 * n, 3)
    return got


def cover_words(chat, titles: list[str], brief: str, own: str = "") -> tuple[str, str]:
    """A short cover title and subtitle. The storyline's own cover title wins when it is a short whole phrase; otherwise one
    cheap call from the deck's titles; the fallback is a whole short phrase, never the first words of a sentence."""
    own = re.sub(r"\s+", " ", str(own or "")).strip()
    if own and 2 <= len(own.split()) <= 12 and not own.rstrip(" .").lower().endswith(("and", "or", "to", "of", "the", "a", "in", "for", "with")):
        return own.rstrip(" ."), ""
    fallback = (_whole(titles[0] if titles else "Overview", 8), "")
    try:
        got = chat("You write cover slides. Reply with exactly two lines: line 1 the cover title (at most 8 words, no full stop), line 2 the subtitle "
                   "(at most 14 words: audience and date if the brief gives them). No numbers that are not in the brief.",
                   "BRIEF:\n" + brief[:1200] + "\n\nTHE DECK'S SLIDE TITLES:\n" + "\n".join(f"- {t}" for t in titles[:10]), 200)
        lines = [re.sub(r"^\W+|\W+$", "", x) for x in str(got).strip().splitlines() if x.strip()]
        if lines:
            def _fit(s, n_words):                                  # whole words only: never cut mid-word
                w = s.split()
                return " ".join(w[:n_words]).rstrip(" ,;:-")
            return _whole(lines[0], 9), (_whole(lines[1], 16) if len(lines) > 1 else "")
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.template_ends.words")
    return fallback
