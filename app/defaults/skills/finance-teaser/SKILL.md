---
name: finance-teaser
description: Write a blind teaser (an anonymous company profile for buyers) and the buyer list for a sale. Use for teasers, blind profiles, one-page company profiles, buyer long lists and "who do we call first".
---

# Teaser and buyer list

The teaser has one job: a good buyer signs the confidentiality agreement. It must not show who the company is.

## Rules first

Read the mandate or the client's rules for what may not be shown, who may not be called, the length and the language. They win over everything below.

## Hide the company

Leave out: names of the company, brands, products, owners, managers, customers and partners; the city; the founding year; exact counts that only one company has; pictures, colours and file properties that give it away. Give a region, a range ("over 300 staff") and shares in place of names. Then test it: could somebody in the sector name the company in a minute from what is left, or by searching two facts together? If so, make the telling fact wider.

## The page

One printed A4 page unless they say otherwise, with the figures and a chart in the first half: it has to sell. Make it with the page parts (`$TMPDIR/deck.py`), not as a Word page: `Deck(paper="A4")`, with `rtl=True` in Arabic, then `d.profile(...)`; `help(Deck.profile)` shows how. Hand over the .pptx and a PDF of it. A Word file only when they ask for one.

1. Title: what it is and why a buyer should care, with a figure ("A clinic group that doubled its profit in two years and owes nothing to banks"). The project name, not a slogan.
2. Three or four figures: sales, EBITDA and margin, growth, and one the sector looks at.
3. What it does, for whom, and how it earns, in three sentences.
4. Three to five reasons to buy, each with its proof. No "leading" or "unique" without one.
5. Sales and EBITDA over three years as a chart; a small table with growth, margin, capex and debt.
6. What is for sale, why now, the steps and dates, whom to contact at the adviser.

Rounded figures are rounded by code from the exact ones, never by eye: 87.6 to the nearest 5 is 90. Say which figures are audited, which are adjusted and by what. A weak point that buyers will find in a week (one large customer, the owner runs it all) is told in one calm line.

## The buyer list

Take out who may not be called, and duplicates. Rank by fit (why they would want this one), means (size, cash, past deals) and speed. Make it with `$TMPDIR/sheet.py`, one row for each buyer, the first calls in a table of their own at the top. Columns: rank, buyer, type, why them, what they bought before, contact, risk, order of calls. The first three get a sentence each: why first, and the opening line. Beware the direct competitor who only wants to look: last, or never.
