---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

Work the case out before any page: the answer, two or three reasons each with its figure, the strongest case against it, what would change it. Write it as page titles, full sentences, answer first: alone they tell the whole case. Something to decide: the cover or first page says your advice. As few pages as carry it. Then one script. These parts are all there is (do not read deck.py); help(Page.table) answers for one.
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}, font="Calibri", rtl=False)   # their colours; paper="A4" only to print
d.given("facts.md", "accounts.xlsx")   # the files the figures come from; text=".." for a figure from the chat
f = d.figures({"ebitda": "EUR 8.9m", "budget": "EUR 10.5m", "gap": ("15%", "(10.5 - 8.9) / 10.5"), "leeds loss": "EUR 0.6m", "new rent": ("EUR 40k", "assumed")})   # each amount in the words, once, with its currency; one you worked out with its sum; one nobody gave: "not given". No years, dates or counts
d.options("Close Leeds", "Keep Leeds")   # only for a choice, your advice first; write the names alike in charts
d.limits([("Cash left, EUR m", "at least", 1, {"Close Leeds": "2.1 - 0.4", "Keep Leeds": 0.9})])   # limits a choice must keep, as sums; [] if nothing
d.outline("Close Leeds in June.", [("Leeds loses EUR 0.6m a year", "bars", ["leeds loss"]), ..])   # per page: title, proof, figures. Proof: numbers, bars, line, bridge, table, compare, timeline, steps, picture or text
d.cover(title, under); d.section(title); p = d.page(title, source="June accounts, finance team", notes="")
Boxes: a, b = p.body.cols(3, 2); top, low = p.body.rows(3, 1); l, m, r = low.cols(1, 1, 1)   # cut each page as its message needs: cols(1, 2), three short p.text() under a wide chart, one chart alone
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)   # a flat series: a dashed limit
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, title="", widths=None, total=False, mark=[])
p.compare(a, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m once", "EUR 0.6m a year")], title="", pick=0)
p.timeline(low, ("12 May", "Bank agrees", "CFO"), ("June", "Lease ends", "", "key"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..)
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..")   # one condition or term, once in a deck, never the decision
p.numbers(top, (f["ebitda"], "EBITDA", "budget 10.5"), ..); p.picture(b, file, about="")
A teaser or profile on one A4 page: d.profile(..), help(Deck.profile).
p.slide: the python-pptx slide. d.save("Name.pptx") says what is wrong and what readers notice.
What makes it good:
- The title carries the message. No box across the bottom that says it again.
- The message picks the layout: a change over time is a line, what moved a total a bridge, many of a kind bars, a choice compare, dates a timeline, tasks a table. Chart or table beside points is one layout: not three pages in a row, nor on most.
- A page proves its title against something (budget, last year, a limit) and says why and what follows, in under 110 words. A figure stands once, not in title, big number, chart and bullet.
- Asked how things compare: every measure given, in a table; a chart for the one that decides.
- A bold start names what its line says.
- "Only", "highest", "every" in a title must hold for each figure on the page.
- What is left out or assumed and could change the decision is a sentence on the page. The source line: only the source and its date.
Fix what save() says in one go, then look at every page as its reader (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Fix once, look at those again, stop.
Later: change the script, rerun it; a file they edited, with python-pptx.
