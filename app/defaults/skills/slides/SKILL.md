---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

Work the case out before any page: the answer, two or three reasons each with its figure, the strongest case against it, what would change it. Write it as page titles, full sentences, the answer first: read alone they tell the whole case. Each page proves its title with a chart or table against something (budget, last year, a limit), and beside it says in words what caused it and what follows. Only facts they gave or files show; figures worked out in the script, once. As few pages as carry it.
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck
d = Deck(colors={"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}, font="Calibri", rtl=False)   # their colours. paper="A4" only for a page they ask to have printed
d.cover(title, under); d.section(title); p = d.page(title, source="June accounts", notes="")
Boxes: a, b = p.body.cols(3, 2); top, low = p.body.rows(1, 2)   # heights settle by themselves
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)   # a flat series becomes a dashed limit
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, title="", widths=None, total=False, mark=[])
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..", head="Decision")   # beside a chart, never at the bottom
p.numbers(top, ("8.9m", "EBITDA", "budget 10.5"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..); p.picture(b, file, about="")
A teaser or profile on one A4 page: d.profile(..), see help(Deck.profile).
p.slide: the python-pptx slide, for anything else. d.save("Name.pptx") says what is wrong.
Fix that, then look at every page as its reader (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Fix it once, look again, and stop.
Later: change the script and run it again; if they edited the file, change that with python-pptx.
