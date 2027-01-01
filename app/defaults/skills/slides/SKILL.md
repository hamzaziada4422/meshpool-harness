---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

Work out the case first: the answer, two to four reasons each with its proof, the strongest case against. Write it as page titles that alone tell it, answer first: full sentences with a judgement, two lines at most. As few pages as carry it. Then one script. These parts are all there is (don't read deck.py); help(Page.table) tells more.
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37"}, font="Calibri", rtl=False)   # their colours, or template="their.pptx"; paper="A4" only to print
d.given("facts.md", "pl.xlsx")   # the sources; text="..": from the chat
f = d.figures({"margin": ("pl.xlsx", "Q2!C12"), "ebitda": ("pl.xlsx", "Q2!C9", "EUR 0.0m"), "budget": "EUR 10.5m", "gap": ("15%", "1.6 / budget"), "rent": ("EUR 40k", "assumed")})   # each amount once, with its currency: its cell (third: the form), its sum, or "not given". No years, dates or counts
Then names, not figures: "ebitda" in bars, line, bridge; "{ebitda}" in all words.
d.options("Close Leeds", "Keep Leeds")   # only for a choice, your advice first
d.limits([("Cash left", "at least", 1, {"Close Leeds": "2.1 - 0.4", "Keep Leeds": 0.9})])   # what a choice must keep
d.outline("Close Leeds in June.", [("Price cost EUR 1.6m", "bridge", ["ebitda"]), ..])   # per page: title, proof, figures. Proof: numbers, bars, line, scatter, bridge, table, compare, reasons, case, plan, timeline, steps, picture or text
d.cover(title, under, company="", date=""); d.section(title); p = d.page(title, source="June accounts", notes="")
The usual page is one exhibit over p.body. Else a, b = p.body.cols(2, 1); top, low = p.body.rows(1, 3)   # no three pages in a row cut alike
p.reasons(a, ("Prices fell", "Rivals cut theirs", "Price cost"), ..)   # opens a deck of five pages: claim, support, first words of the title that proves it
p.panel(b, "**Leeds** lost its main customer", "..", head="")   # only where the page needs the why; never its figures. {"Leeds": "Lost ..", "Hull": ".."}: numbers for what mark= names too
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR m", mark=["2024"], stacked=False, across=False)   # a flat series: a dashed limit; stacked="100%": shares; pairs (62, 84): ranges, an offer in every row is a band across them; split=True: one chart each
p.line(a, names, series, title="Cash, EUR m", mark=[])
p.scatter(a, {"Leeds": (3, 0.6), ..}, x="Ease, 0 to 10", y="Saving, EUR m", mark=[], corners=["Later", "Now", "Leave", "Refit"])   # corners from top left: a two-by-two
p.bridge(a, [("Budget", "budget"), ("Price", -1.6), ("Actual", "ebitda")], title="EBITDA, EUR m")   # costs: ("Rent", 0.4, "bad"), ("Fuel", -0.2, "good")
p.numbers(top, ("{ebitda}", "EBITDA", "budget {budget}"), ..)   # "-", "x", "=" between them: a sum
p.table(b, rows, title="", total=False, mark=[])
p.compare(a, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m", "EUR 0.6m")], pick=0)   # weights=[60, 40], answers 1 to 10: scores
p.case(a, "Two sites did the work of one", ["Told clients first", ".."], ("{gap}", "less rent paid"))
p.plan(p.body, {"Site": [("Sign the lease", "Jan", "Mar", "COO"), ..]}, gates=[("Mar", "Vote")])
p.timeline(low, ("12 May", "Bank agrees"), ("June", "Lease ends", "", "key")); p.steps(low, ("12 May", "Call the bank", "CFO"), ..)
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, ".."); p.picture(b, file, about="")
A company on one page: d.profile(..), help(Deck.profile).
p.slide: the python-pptx slide. d.save("Name.pptx") says what is wrong.
- A page proves its title against budget, last year or a limit and says why and what follows, in at most 110 words (180 with p.reasons). A figure stands once. No summary at the foot.
- Comparing: every measure in a table, a chart for the one that decides.
- "Only" or "every" must hold for each figure on the page.
- An assumption that could change the decision: on the page, not in the source.
Fix what save() says in one go, then look at every page (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Fix once, look again, stop.
Later: change and rerun the script; a file they edited, with python-pptx.
