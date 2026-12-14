---
name: deck-template-fill
description: Build a deck on a supplied PowerPoint template or potx (a client or company master) by filling its own slides, keeping its theme, masters and layouts. Use when the request attaches a .pptx or .potx to follow.
---

# Deck on a supplied template (Path A)

The template file is the source of truth for colours, fonts and layout. You fill it; you never redraw it. Start with `office_find` if unsure which route fits.

1. **Inspect.** `deck_profile` on the template: every slide's shapes with ids, boxes, font sizes and text capacity. Render or look at the slides. Note which template slides are covers, dividers, content patterns and closings. The template's content is not the user's content: none of it survives.
2. **Storyboard first.** One line per slide: the takeaway title (a full sentence that states the finding), the evidence, the visual, the template slide it will come from, the source of every number. Lead with the answer; one message per slide. Use the slide count the user asked for.
3. **Structure.** `deck_structure` with the template slide numbers in storyboard order (a number twice duplicates that slide, unlisted slides are dropped). Then `deck_profile` the result and keep a copy as the unfilled baseline.
4. **Parts, not fixed pages.** If no template slide fits, look the slide up in the slide asset registry (the `deck-library` skill, `scripts/lookup.py`), which covers the house kit and every slide library in one lookup, then `deck_search` and `deck_place` a piece on the slide's own grid, then native shapes drawn to the template's look, last. A picture slot of the template is filled through the picture cascade in `deck-library` (cheapest source first, 1 USD cap per deck) or deleted.
5. **Fill by shape id.** `deck_idmap` shows every slot's id on the slide. Write a spec JSON and `deck_fill`. Charts stay native: new data goes in through fill. Titles carry the finding. Sample text shows the length the design expects: stay within about 20 percent of it.
6. **Check.** `deck_check` with `template` (the file you filled from), `baseline` (the unfilled structure) and `requested` (the slide range the user asked for). Fix every finding by cutting words, never by shrinking type below the template's size. At most two fix rounds, then deliver and list what is open.
7. **Look.** Render every slide and look at it next to the template slide it came from. Nothing from the template's own subject may remain: no sample text, no `Xxxx`, no Logo or Flag placeholder, no old names, images or notes. Theme, masters and layouts must be unchanged (`integrity` in deck_check says so).

Rules:
- Every number comes from the user's files or a cited source. Leave `[__]` and list anything missing.
- Never overwrite the user's template. The tools write new files.
- Plain words, no em dashes, no text typed in capitals.
- If a font in the template is not installed, say text fit is approximate.

## If a step fails

Read the message and fix the one thing it names (a wrong shape id comes back with the ids that exist; a missing LibreOffice is a stated limit, not a crash). Retry that step once. If the kit still cannot do it, do not stop and do not hand over a half-filled deck: fall back to the slides engine: `revise_slides` or `add_slides` on the supplied deck, or `make_deck` for a new one, then run `deck_check` on the result. Tell the user in one sentence which route made the final file and which check could not run.


The deck workflow rules (no all caps, no em dashes, plain wording, no invented numbers, the pre-render gates, the failure modes to avoid, what done means) come with office_find; the whole workflow is engines/office_kits/deck/DECK_WORKFLOW.md.
