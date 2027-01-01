---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

First the case: the answer, two to four reasons with proof, the strongest case against. Page titles alone tell it, answer first: full sentences with a judgement, two lines at most. As few pages as carry it.
- The usual page is one exhibit over all of p.body, the why in its title.
- The exhibit shows all that the title names: figure, budget, limit. A change: p.bridge, or bars before and after.
- Two or three figures, ranges and offers are drawn, not tabulated. A table of one or two rows never carries a page.
- p.panel only for what the exhibit can't say, on one page in four at most, each claim with its figure.
- Only, every, largest, most, never: check each against the page's figures.
- An assumption that could change the decision stands on the page.
One script with these parts (don't read deck.py; help(Page.table) tells more):
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37"}, font="Calibri", rtl=False)   # their colours, or template="their.pptx"; paper="A4": print
d.given("facts.md", "pl.xlsx")   # sources; text="..": from the chat
f = d.figures({"margin": ("pl.xlsx", "Q2!C12"), "ebitda": ("pl.xlsx", "Q2!C9", "EUR 0.0m"), "budget": "EUR 10.5m", "gap": ("15%", "1.6 / budget"), "rent": ("EUR 40k", "assumed")})   # amounts with their currency: cell (third: the form), sum or "not given". No years, dates, counts
Then names, not figures: "ebitda" in charts, "{ebitda}" in words.
d.options("Close Leeds", "Keep Leeds")   # a choice: your advice first, then its limits
d.limits([("Cash left", "at least", 1, {"Close Leeds": "2.1 - 0.4", "Keep Leeds": 0.9})])
d.outline("Close Leeds in June.", [("Price cost EUR 1.6m", "bridge", ["ebitda"]), ..])   # per page: its exact title, proof, figures. Proof: numbers, bars, line, scatter, bridge, table, compare, reasons, case, plan, timeline, steps, picture or text
d.cover(title, under, company="", date=""); d.section(title); p = d.page(title, source="June accounts", notes="")
p.reasons(p.body, ("Prices fell", "They took {gap} of it", "Price cost"), ..)   # opens five pages or more: claim, support, first words of its page's title
p.bars(p.body, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR m")   # mark=["2024"]: the one the title names; across=True: long names; stacked=True, stacked="100%": shares; split=True: a chart each; a flat series: a limit; pairs (62, 84): ranges, an offer in each row: a band
p.line(p.body, names, series, title="Cash, EUR m")   # six dates or more; p.bars writes each figure
p.bridge(p.body, [("Budget", "budget"), ("Price", -1.6), ("Actual", "ebitda")], title="EBITDA, EUR m")   # a cost: ("Rent", 0.4, "bad")
p.scatter(p.body, {"Leeds": (3, 0.6), ..}, x="Ease, 0 to 10", y="Saving, EUR m", corners=["Later", "Now", "Leave", "Refit"])
p.table(p.body, rows, title="", total=False)
p.compare(p.body, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m", "EUR 0.6m")], pick=0)   # then draw the measure that decides. weights=[60, 40]: answers 1 to 10
p.case(p.body, "Two sites, one job", ["Told clients"], ("{gap}", "less rent"))
p.plan(p.body, {"Site": [("Sign lease", "Jan", "Mar", "COO"), ..]}, gates=[("Mar", "Vote")])
Two parts: top, low = p.body.rows(1, 3); a, b = p.body.cols(3, 1)
p.numbers(top, ("{ebitda}", "EBITDA", "budget {budget}"), ..)   # "-", "x", "=" between: a sum
p.timeline(top, ("12 May", "Bank agrees"), ("June", "Lease ends", "", "key")); p.steps(low, ("12 May", "Call the bank", "CFO"), ..)   # few steps: under the chart they follow from
p.panel(b, "**Leeds** lost {gap} of its orders", "..")
p.bullets(b, "..", ".."); p.text(b, ".."); p.picture(b, file, about="")
A company on one page: help(Deck.profile), d.profile(..).
p.slide: python-pptx's. d.save("Name.pptx") says what is wrong.
At most 110 words a page, a figure or date once, no summary at the foot.
Fix what save() says in one go, then look at every page (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Take one thing away from each, look again, stop.
Later: change the script, rerun it; a file they edited, with python-pptx.
