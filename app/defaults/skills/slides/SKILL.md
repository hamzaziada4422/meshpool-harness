---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: copy it into the folder of your script first. In a chat with meshpool's own agent it is in `$TMPDIR` already.

## Write it

First read what they sent and settle each page: one page, one message, and the title says it in a sentence. The answer comes first. Only facts they gave or files show; work figures out in the script, once, so each has one value on every page. As many pages as they asked for, else as few as carry it.
from deck import Deck     # deck.py is in $TMPDIR: save the script there and run it from this folder
d = Deck(colors={"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}, font="Calibri", rtl=False)   # colours that suit them and the subject
d.cover(title, under); d.section(title); p = d.page(title, source="where the figures come from", notes="")
Boxes, side by side or stacked: a, b = p.body.cols(3, 2); top, low = p.body.rows(1, 2)
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)   # a series with one figure all along (a covenant, a minimum) becomes a dashed limit
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, widths=None, total=False, mark=[])
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..", head="Decision"); p.numbers(top, ("8.9m", "EBITDA", "budget 10.5"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..); p.picture(b, file, about="")
p.slide is the python-pptx slide for anything else. d.save("Name.pptx") prints what overlaps or does not fit.
Fix that, then look at every page (view_output; without it, save a PDF and read that) as its reader would: is the message proved, is anything cut, crowded, empty or wrong? Fix it in the script once, look again at the pages you changed, and stop.
To change a deck you made here, change that page in its script and run it again; if they have edited the file since, or the script is gone, change the file itself with python-pptx.
