---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

Work the case out before any page: the answer, two or three reasons each with its figure, the strongest case against it, what would change it. Write it as page titles, full sentences, answer first: alone they tell the whole case. As few pages as carry it. Then one script. The parts below are all there is: do not read deck.py; help(Page.table) answers for one part.
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}, font="Calibri", rtl=False)   # their colours; paper="A4" only to print
d.given("facts.md", "accounts.xlsx")   # the files the figures come from
f = d.figures({"ebitda": "EUR 8.9m", "budget": "EUR 10.5m", "gap": ("15%", "(10.5 - 8.9) / 10.5"), "leeds loss": "EUR 0.6m", "new rent": ("EUR 40k", "assumed")})   # each amount in the words, once, with its currency; one you worked out with its sum. One nobody gave is written "not given". Years, dates and counts stay out; sign, unit and rounding are forgiven
d.options("Close Leeds", "Keep Leeds")   # only for a choice: the one you advise first. Each has one colour in the whole deck; write the names alike in charts
d.outline("Close Leeds in June.", [("Leeds loses EUR 0.6m a year", "bars", ["leeds loss"]), ..])   # per page: title, proof, figures. Proof: numbers, bars, line, bridge, table, compare, timeline, steps, picture or text
d.cover(title, under); d.section(title); p = d.page(title, source="June accounts, finance team", notes="")
Boxes: a, b = p.body.cols(3, 2); top, low = p.body.rows(1, 2)
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)   # a flat series: a dashed limit
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, title="", widths=None, total=False, mark=[])
p.compare(a, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m once", "EUR 0.6m a year"), ..], title="", pick=0)
p.timeline(low, ("12 May", "Bank agrees", "CFO"), ("June", "Lease ends", "", "key"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..)
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..")   # for one condition or term, once in a deck; never a summary or the decision, and never under the rest
p.numbers(top, (f["ebitda"], "EBITDA", "budget 10.5"), ..); p.picture(b, file, about="")
A teaser or profile on one A4 page: d.profile(..), see help(Deck.profile).
p.slide: the python-pptx slide, for anything else. d.save("Name.pptx") says what is wrong and what a reader will notice.
What makes it good:
- The message picks the layout: a change over time is a line, what moved a total a bridge, many of one kind bars, a choice compare, dates a timeline, who does what a table. Three pages in a row never look alike.
- A page proves its title with one chart or table against something (budget, last year, a limit) and says beside it what caused it and what follows, in at most 110 words. A figure stands once: not in the title, a big number, the chart and a bullet.
- "Only", "highest", "every" in a title must hold for each figure on the page.
- What is left out or assumed and could change the decision is a sentence on the page. The source line only names the source, in words and with its date.
Fix what save() says in one go, then look at every page as its reader (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Fix it once, look at those pages again, and stop.
Later: change the script and rerun it; a file they edited, with python-pptx.
