---
name: finance-buy-side-deal-analysis
description: Build a merger model and the board or committee paper on one company buying another (what it is worth, what to pay, cash or shares, accretion and dilution, synergies, exchange ratio, funding). Use when the user asks whether a company should buy another, what to pay, how to fund it, or for an acquisition, merger, takeover, buy-side or merger-consequences page.
---

# One company buys another

Four questions, in this order: should we buy it, what is it worth to us, what do we pay and how, what could go wrong. EPS going up does not mean value is made: answer both.

## The model

Tabs: Inputs (sourced, dated), Offer, Sources and uses, Combined EPS, Value, Sensitivity, Checks.

- **Offer**: price per share x diluted shares **at the offer price** (options by the treasury method) = equity value; + net debt taken on = enterprise value. Premium against the price before any rumour. Take the options from the annual report note, not only from the summary. In a private sale a price given as a multiple of EBITDA is for the whole company with its debt: the sellers get that price - net debt, times the share they sell, also when the offer says "before net debt".
- **Sources and uses** tie: shares bought, target's debt repaid, fees; paid from cash, new loans, new shares. New shares = shares part / acquirer's price now.
- **Combined profit** = both net profits + synergies of that year x (1 - tax) - lost interest on cash used x (1 - tax) - interest on new loans x (1 - tax) - amortisation of acquired intangibles x (1 - tax). Fees are one-off.
- **What the accretion leaves out** stands beside it wherever it is named, in the files and in your reply: before or after amortisation of the acquired intangibles, fees and one-off costs. If their test is "before", give the figure after them too.
- **Combined EPS** = that / (acquirer's shares + new shares). **Accretion** = combined EPS / the acquirer's EPS alone - 1, for the same year end. Synergies come in over time: often a quarter to a half in year one.
- **Synergies needed to break even** = (EPS alone - combined EPS) x combined shares / (1 - tax).
- **Value**: today's value of synergies after tax and after the cost of getting them, against the premium paid. Return on the money in year three (operating profit after tax / enterprise value + fees) against the cost of capital.
- **The terms that would work**: solve for the exchange ratio, premium or cash part at which EPS and value break even. Change only the term they allow to change.
- **Who owns what**: the target's holders' share of the combined company against what they bring in profit.

Quick test: paying in shares adds to EPS when the acquirer's price-earnings ratio is above the one it pays; paying with a loan does when the target's earnings yield is above the loan's cost after tax. If the model says otherwise, find out why.

## Facts from outside

When it is a listed company and nothing was given: the latest annual and quarterly reports, prices on one stated date, news of the last six months including stakes and contracts between the two. Each with its date and source. Multiples: skill `finance-trading-comps` and `finance-precedent-transactions`; inputs: `finance-assumption-book`. A figure that is not public is a gap that you name.

## The pages

As many as they allow. The order: go or not at these terms, and at which terms yes; what we get that we can't build; price against value, with premium and synergies side by side; EPS and leverage after the deal; the worst case (synergies late, loan dearer, customers lost) and what it costs per share; decisions asked for, by whom and when.
