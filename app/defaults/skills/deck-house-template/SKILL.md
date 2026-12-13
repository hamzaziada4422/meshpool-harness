---
name: deck-house-template
description: Build a consulting or executive deck when the user supplies no template, from Meshpool's neutral house template rebranded to the user's colour and logo. Use for "make me an executive deck" with no .pptx attached.
---

# Deck with no template (Path B)

Never draw a consulting deck from nothing with a slide generator: the polish (panels with header tabs, icon rows, highlighted bars, growth arrows, status pills, source and hypothesis footers) comes from the house template, which carries 19 archetypes already balanced. Start with `office_find` if unsure.

1. **Brand.** Ask nothing the request already answers. Take the brand colour and logo from the user's files if given. No brand: keep the neutral navy look and replace the "Your logo" marks with the organisation's name, or delete them.
2. **Storyboard on archetypes.** Per slide: takeaway title, evidence, visual, the house archetype that proves the message, the source of every number. Lead with the answer. Match the slide count asked for.
3. **House file.** `house_template` with `slides` (the house slides you need, in order), `rehue` (brand colour hex) and `logo`. Then `deck_structure` for repeats, then `deck_profile` and keep a copy as the unfilled baseline.
4. **Pieces.** `deck_search` (category or words, scope) and `deck_place` to bring a chart, funnel, org chart or KPI row from another house slide, on the slide's own grid. Delete the parts of a house slide the story does not need. To find the best layout or part for a slide across the house kit and the slide libraries, use the slide asset registry (the `deck-library` skill, `scripts/lookup.py`): it lists candidates in lookup order with their anchors. A picture slot is filled through the picture cascade in `deck-library` (cheapest source first, 1 USD cap per deck) or deleted.
5. **Fill.** `deck_idmap`, a spec JSON, `deck_fill`. Every `Xxxx` box gets real text or is deleted; the bold first run of a title holds the finding, the regular second run the implication. Footers (source, note, status pills) are filled or deleted. Charts take new data through fill.
6. **Check and look.** `deck_check` with `template` and `baseline` set to the unfilled structure and `requested` set to the slide range. Render every slide and compare each with the house slide of the same archetype: a reader should not tell which deck came from a client template and which from the house file. At most two fix rounds.

Rules:
- No `Xxxx` text, "Logo" or "Flag" slot may remain.
- Every number comes from the user's files or a cited source; leave `[__]` for gaps.
- Plain words, no em dashes, no text typed in capitals.

## If a step fails

Read the message and fix the one thing it names (a wrong shape id comes back with the ids that exist; a missing LibreOffice is a stated limit, not a crash). Retry that step once. If the kit still cannot do it, do not stop and do not hand over a half-filled deck: fall back to the slides engine: `revise_slides` or `add_slides` on the supplied deck, or `make_deck` for a new one, then run `deck_check` on the result. Tell the user in one sentence which route made the final file and which check could not run.


The deck workflow rules (no all caps, no em dashes, plain wording, no invented numbers, the pre-render gates, the failure modes to avoid, what done means) come with office_find; the whole workflow is engines/office_kits/deck/DECK_WORKFLOW.md.
