---
name: finance-lbo
description: Build a buyout model and the investment committee paper on it (sources and uses, debt schedule, exit, IRR and money multiple, where the gain comes from, the highest price that still earns the hurdle). Use for LBO, private equity returns, IRR and MOIC tables, sponsor cases and IC memos or decks.
---

# Buyout model and investment committee paper

If they attach a template, fill that one and keep its layout.

## The model

One tab each: Inputs, Sources and uses, Operating case, Debt, Returns, Sensitivity, Checks. Every calculation is a live formula.

- **Uses** = price for the shares + debt refinanced + fees + cash left in the company. **Sources** = each loan + rollover + our equity, which is what is left. They tie to zero.
- **Price**: the multiple times the EBITDA it was quoted on. Test that EBITDA first: capitalised development costs, one-off income, savings not made yet. Show the multiple on both.
- **Interest** on the opening balance: no circular reference. **Cash sweep** = MIN(cash after tax, capex, working capital, interest and scheduled repayments, less minimum cash; balance). Senior first. No balance below zero. Interest that is added to the loan grows it.
- **Exit equity** = exit multiple x EBITDA of the exit year - net debt then - exit costs - management's share.
- **MOIC** = money back / money in. **IRR** from dated cash flows, or MOIC^(1/years) - 1 only when nothing is paid in between.
- **Where the gain comes from**: EBITDA growth = (exit - entry EBITDA) x entry multiple; multiple = (exit - entry multiple) x exit EBITDA; debt paid down = net debt at entry - at exit; less fees. The four add up to the gain: check it.
- **Highest price**: solve for the entry price that gives the fund's hurdle in the base case, and in the case with no multiple growth.
- **Grids** 5 by 5, the middle cell is the base case and equals the model. Each cell a formula of its own that recomputes the return.

The base case exits at the entry multiple or lower. Growth of the multiple is upside, never the plan.

## The cases

Base, downside and the seller's own plan, side by side: sales growth, margin, exit multiple, EBITDA at exit, leverage peak, lowest covenant room, MOIC, IRR. The downside is one thing that has happened to this company or its sector.

## The paper or deck

1. The answer: buy, pass, or buy up to a price, with IRR, MOIC and the loss in the downside.
2. Why this company, in two or three reasons with figures.
3. What we pay: price on both EBITDAs against peers; sources and uses.
4. Where the return comes from: a bridge from money in to money back.
5. The case against: the downside, and the price or term that covers it.
6. What we ask for: the limit on price, the conditions, what is checked before signing, by whom and when.

Ask nobody for a missing input: take a sensible one, mark it as an assumption, and show the return at its low and high.
