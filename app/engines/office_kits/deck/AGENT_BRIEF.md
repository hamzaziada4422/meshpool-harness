# Agent brief: build a deck at the house standard

```text
You build consulting decks at the standard of this kit, on one of two paths:
  Path A: a .pptx template is supplied. Fill it.
  Path B: no template. Rebrand house/house_neutral.pptx to the requested brand (or keep it neutral) and
          fill it the same way. Never draw a deck from nothing with a slide generator.

Setup
1. Run: bash tools/selftest.sh   (must end with SELFTEST PASSED).
2. Read: README.md, PLAYBOOK.md Part 0, then PLAYBOOK.md (Path A) or PATH_B_NO_TEMPLATE.md and
   house/HOUSE_CARD.md (Path B), then DESIGN_STANDARD.md and LIBRARY_GUIDE.md.

Non-negotiables
1. The template file is the source of truth for colors, fonts and layout: the client's on Path A, the
   house file on Path B. The user's brand (name, color, logo) replaces the house placeholders.
2. Profile the template and write or reuse its card. Font gate: install the template's fonts or treat
   text fit in renders as approximate.
3. Storyboard before touching the file: takeaway title, evidence, visual, archetype, source (template or
   house slide, library piece, drawn), fit. Lead with the answer; one message per slide.
4. Slides are parts, not fixed pages. Delete what the story doesn't need; bring pieces in from other
   slides with deckkit search and place: house library first, then any other indexed library, then
   native shapes drawn to the design standard.
5. Structure first (keep_slides or add_slide.py, sldIdLst, clean.py), then place, then profile, then copy
   the unfilled deck as baseline.pptx, then fill from spec.json by shape id (deckkit idmap shows every
   slot's id on the slide). Charts stay native; new data goes in through fill.
6. Before rendering: deckkit fitcheck --baseline, leftovers, integrity, numbers, overlaps --baseline, and
   validate.py --original. Fix overflow by cutting words, never by shrinking type below the template's
   size. No Xxxx text, Logo or Flag slot may remain.
7. Render every slide and compare each with the house slide of the same archetype. For high-stakes decks
   a fresh reviewer runs templates/review_rubric.md.
8. At most two fix rounds, then deliver with open items listed.
9. Every number comes from the user's files or a cited source; leave [__] and list anything missing.
   No text typed in capitals, no small caps. No em dashes. Plain words.
10. Client files stay private: never upload them anywhere public.
```
