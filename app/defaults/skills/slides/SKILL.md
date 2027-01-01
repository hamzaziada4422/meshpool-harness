---
name: slides
description: Make a new PowerPoint deck by writing one short Python script with ready page parts (charts, bridges, tables, steps) that keep every page aligned and editable. Use when a deck, slides or a presentation is to be made from facts, notes or files.
---

# Slides

One script, one look for the whole deck, every chart and table a real one that can be edited. `deck.py` lies beside this file: in a chat with meshpool's own agent it is in `$TMPDIR` already; elsewhere put its folder in `sys.path`.

## Write it

Work the case out before any page: the answer, two or three reasons with figures, the strongest case against it, what would change it. Write it as page titles, full sentences, answer first. Something to decide: the cover or first page says your advice. As few pages as carry it. Then one script with these parts (not deck.py; help(Page.table) tells more):
import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37"}, font="Calibri", rtl=False)   # their colours, or template="their.pptx"; Arabic: rtl=True; paper="A4": print
d.given("facts.md", "pl.xlsx")   # sources; text="..": from the chat
f = d.figures({"margin": ("pl.xlsx", "Q2!C12"), "ebitda": ("pl.xlsx", "Q2!C9", "EUR 0.0m"), "budget": "EUR 10.5m", "gap": ("15%", "1.6 / budget"), "rent": ("EUR 40k", "assumed")})   # amounts with their currency: cell (third: the form), sum or "not given". No years, dates, counts
Then names, not figures: "ebitda" in charts, "{ebitda}" in words.
d.options("Close Leeds", "Keep Leeds")   # a choice, your advice first
d.limits([("Cash left", "at least", 1, {"Close Leeds": "2.1 - 0.4", "Keep Leeds": 0.9})])
d.outline("Close Leeds in June.", [("Price cost EUR 1.6m", "bridge", ["ebitda"]), ..])   # per page: title, proof, figures. Proof: numbers, bars, line, scatter, bridge, table, compare, reasons, case, plan, timeline, steps, picture or text
d.cover(title, under, company="", date=""); d.section(title); p = d.page(title, source="June accounts", notes="")
Boxes: a, b = p.body.cols(3, 2); top, low = p.body.rows(3, 1)   # cut each page as its message needs: cols(1, 2), three short p.text() under a wide chart, one chart alone
p.bars(a, names, {"Budget": [..], "Actual": [..]}, title="Revenue, EUR m")   # mark=["2024"]: one stands out; across=True: long names; stacked=True, stacked="100%"; split=True: a chart each; a flat series: a limit; pairs (62, 84): ranges
p.line(a, names, series, title="Cash, EUR m"); p.scatter(a, {"Leeds": (3, 0.6), ..}, x="Ease, 0 to 10", y="Saving, EUR m")   # corners=[four names]
p.bridge(a, [("Budget", "budget"), ("Price", -1.6), ("Actual", "ebitda")], title="EBITDA, EUR m")   # a cost: ("Rent", 0.4, "bad")
p.table(p.body, rows, title="", total=False)
p.compare(a, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m", "EUR 0.6m")], pick=0)   # weights=[60, 40]: scores
p.numbers(top, ("{ebitda}", "EBITDA", "budget {budget}"), ..)   # "-", "x", "=" between: a sum
p.plan(p.body, {"Site": [("Sign lease", "Jan", "Mar", "COO"), ..]}, gates=[("12 Mar", "Vote")]); p.timeline(low, ("12 May", "Bank agrees"), ("June", "Lease ends", "", "key"))
p.steps(low, ("12 May", "Call the bank", "CFO"), ..)
p.bullets(b, "**Price** fell in May", ".."); p.text(b, "..", head=""); p.panel(b, "..", ".."); p.reasons(a, ("Prices fell", "They took {gap} of it", "Price cost"), ..)   # claim, support, first words of its page's title
p.case(a, "Two sites, one job", ["Told clients"], ("{gap}", "less rent")); p.picture(b, file, about="")
A company on one page: d.profile(..), see help(Deck.profile).
p.slide: python-pptx's. d.save("Name.pptx") says what is wrong and what readers notice.
What makes it good:
- The message picks the layout: a change over time is a line, what moved a total a bridge, many of a kind bars, a choice compare, dates a timeline, tasks a table. Chart or table beside points is one layout: not three pages in a row, nor on most.
- A page proves its title against something (budget, last year, a limit) and says why and what follows, in at most 110 words. A figure stands once, not in title, big number, chart and bullet. No summary at the foot.
- Asked how things compare: every measure given, in a table; a chart for the one that decides.
- A bold start names what its line says.
- "Only", "highest", "every" in a title must hold for each figure on the page.
- What is left out or assumed and could change the decision is a sentence on the page. The source line: only the source and its date.
Fix what save() says in one go, then look at every page as its reader (view_output; without it, a PDF): title proved, nothing cut, crowded, empty or wrong? Fix once, look at those again, stop.
Later: change the script, rerun it; a file they edited, with python-pptx.
