---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: copy it into the folder of your script first. In a chat with meshpool's own agent it is in `$TMPDIR` already.

## Write it

Work the case out before any page: what happened, each cause with its figure, what it means for these readers, what to decide, what speaks against it. Write it as the page titles, full sentences, the answer first: read alone they tell the whole case, and none would fit another company. Each page proves its title with a chart, table or few lines against something (budget, last year, a limit), and gives the cause or consequence in words. Only facts they gave or files show; work figures out in the script, once. As many pages as asked, else as few as carry it.
from deck import Deck     # deck.py is in $TMPDIR: save the script there and run it from this folder
d = Deck(colors={"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}, font="Calibri", rtl=False)   # colours to suit them; paper="A4" (or "Letter"): upright sheets to print, a teaser or fact sheet
d.cover(title, under); d.section(title); p = d.page(title, source="June accounts", notes="")
Boxes: a, b = p.body.cols(3, 2); top, low = p.body.rows(1, 2)
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)   # a flat series (a covenant) becomes a dashed limit
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, widths=None, total=False, mark=[])
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..", head="Decision"); p.numbers(top, ("8.9m", "EBITDA", "budget 10.5"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..); p.picture(b, file, about="")
p.slide is the python-pptx slide for anything else. d.save("Name.pptx") prints what overlaps or does not fit.
Fix that, then look at every page as its reader would (view_output; without it, a PDF): is the title proved, anything cut, crowded, empty or wrong? Fix it once, look at those pages again, and stop.
Later: change the script and run it again; if they edited the file, change the file itself with python-pptx.
