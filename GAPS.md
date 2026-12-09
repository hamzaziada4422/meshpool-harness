# Deck and template gaps to cover in office_kits (client-free summary)

Already done on claude/office-kits-gaps (b0950c8a, d5212210), off office-kits 294cbb66; do not redo:
1. Cover and closing: the template's own first and last slides are kept and cloned after the build (template_ends.apply, whole-word cover text; closing "Thank you"; duplicate zip entry names fixed by renaming kept slide parts).
2. Render-based overlap and broken words (render_text_check: LibreOffice PDF plus pypdfium2 boxes).
3. Numbers: every figure must come from the facts file (unit aware, operands exempt); outside sources and citations not in the facts are findings.
4. Contrast: text unreadable on its own fill or the fill behind it.
5. Empty or half-empty bodies, charts with no data, empty filled boxes, text on text, tables taller than their frame.
6. Slide count: the requested range is honoured (content_slides gives the writer its count; template builds ask for requested minus 2).

Not yet ported to office-kits (deck thread is doing 7 and 8 on the combined head):
7. Reply honesty (verify_deck): never say "used the template" unless pictures or layouts from it are present.
8. kit_template: prefer the attached deck (the template's source deck) over a slide-less learned master; strip leftover template text; blank layouts without a title placeholder get a drawn title.

Open, for whoever has time: tile and caption collisions under the so-what bar; repeated graphics on neighbouring pages; the fast path falls back on writer errors; closing text beyond "Thank you".

Entry point: deck_gates.report(pptx, template=, facts=, requested=); call it from the deck_check wrapper beside the kit's fitcheck, leftovers, integrity and overlaps.
