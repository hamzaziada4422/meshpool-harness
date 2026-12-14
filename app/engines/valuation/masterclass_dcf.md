# DCF playbook, phase by phase (the authority; the full text is dcf_playbook.md, read a phase before you build it)

Two tracks at once: the Excel model (phases 0-18) gives the number, the research deck (19-20) explains why it holds. Work the
phases in order, each schedule feeds the next. GOLDEN RULE: every forecast number traces to a researched driver (a volume, a
price, a capacity, a rate) and a source with a date. If you cannot say where a growth rate came from, it is not finished.
This is a general baseline, not a rigid form: adapt it to the company and the ask (skip FX for a domestic business, the FTE
build where staff cost is immaterial, and so on) and write on the Cover what you adapted and why. The golden rule and the
checks still always apply.
You build freely; a reviewer checks the gates below and sends work back. A file always comes out. Never label a figure "Given
by the user" unless the prompt holds it; never stamp the file simulated. The valuation date is today's system date.

VALUE = PRESENT VALUE OF FREE CASH FLOW. Decide the cash-flow basis first and write it, with the reasons, on the Cover and the
Summary; never mix the bases (FCFF goes with WACC and gives enterprise value, then the bridge; FCFE goes with the cost of equity
and gives equity value directly). Work the questions in order and stop at the first that decides:
  a. Bank, insurer, broker or lender (debt is raw material, regulated capital)? Equity basis: excess return on book equity with
     the dividend discount as cross-check (FCFE is not measurable when debt is the product).
  b. Leverage set to change a lot on a known path (LBO or sponsor recap, a stated deleveraging plan, project or asset finance
     with a fixed amortisation schedule, a large debt-funded acquisition or capex programme)? FCFE at the cost of equity, with the
     debt schedule forecast tranche by tranche and the cost of equity relevered year by year; APV as the cross-check. A WACC with
     constant weights misprices this case.
  c. Net cash or debt immaterial (net debt under about 0.5x EBITDA, debt weight under about 10%)? FCFF at WACC: the two bases
     converge and FCFF needs no debt forecast.
  d. Otherwise, leverage stable or moving gradually toward a target (the normal industrial or consumer company): FCFF at WACC
     with target market-value weights; a forward WACC by year when leverage or inflation changes on the way.
  Then check the choice against: dividend capacity (FCFE far above dividends paid means cash builds, say how it is treated);
  negative FCFE for several years (FCFE is unreliable, use FCFF); minorities and associates (FCFF plus the bridge handles them
  cleanly); hyperinflation (real flows or one consistent nominal currency for both cash flow and rate).
TERMINAL VALUE = Gordon growth on the normalised cash flow of the chosen basis. The exit-multiple method is NOT used unless the
user asks for it: it prices the business at what peers trade at instead of valuing its cash flows. Show the implied EV/EBITDA
of the Gordon value against the sector only as a sanity check.

THE WORKFLOW (what makes a DCF trustworthy; follow it in order).
1 Sources first: the company's own investor-relations results centre (audited statements for each year; each annual report
  also gives the prior year, so every other report is enough) plus its earnings releases for segment volumes, prices and
  the cost split. Use the audited basis that exists for every year (local GAAP when IFRS is missing for some).
2 Scanned PDFs: no text layer means OCR. Re-run sideways pages (PP&E schedule, equity statement) rotated, and
  ambiguous notes at higher resolution.
3 Tie out before building: rebuild every reported total from its parts (profit before tax, net profit, assets =
  equity + liabilities, each cash-flow subtotal and closing cash, every PP&E column: opening + additions - disposals +
  transfers + FX = closing, and NBV = balance sheet). Where one fails, solve the misread figure from the totals. Where the
  source itself does not add up, keep it as printed and show a reconciling line. Pass the tied numbers in.
4 Today's price: from the company's IR page or the exchange, with its date (a quote more than two weeks old is not
  today's price). Shares outstanding from the latest statements.
5 Forecast: segments as volume x price where the company reports them so; the first forecast year anchored on the
  latest interim year-on-year rates; costs as ratios of revenue excluding depreciation, with depreciation from the
  PP&E roll-forward; real cash costs booked through equity (an employee profit share) deducted in free cash flow.
6 Discount rate: where rates are expected to move (a high-inflation market easing), state the path and why; the
  terminal value uses the long-run rate. Terminal value by the value-driver formula (growth funded by reinvestment at a
  stated return), never free growth.
7 Valuation date: the latest balance sheet, the stub period's cash flow = full-year estimate less the interim actual,
  and the per-share value rolled forward to the price date.
8 Check before sending: zero formula errors, every check row zero, each sensitivity grid's centre equals the base case,
  and the rendered sheets looked at (no overlapping headers, no stray fills, units right). Then THE ANSWER.

THE ANSWER. A valuation asked for a decision ends with one: BUY, HOLD or DON'T BUY, the value per share against today's price
(upside or downside in %), the price at which the call would change, the two or three assumptions it rests on, and what would
change it. Give it even when inputs are estimated: say which, and how far the value moves if they are wrong. Never end by asking
the user for something research can find (today's share price and its date, the share count, the latest results): research it,
pass it in (answers market_price with price_date and its source, shares_outstanding_m with its source) and build. A quote more
than two weeks old is not today's price.

0 Architecture. 5 historical years (3 minimum), 5 forecast years, 10 when not at steady state (ramp, high growth, high-inflation
  currency, deleveraging). Header rows on every sheet: year label, period end, historical flag, year counter, stub fraction, mid-year
  period; same column = same year on every tab. One unit, printed under each title. Blue inputs, black formulas, green links, red
  flags. One sign convention. One formula per row, no hardcodes inside formulas, no merged cells. One scenario switch (base, upside,
  downside) via CHOOSE or INDEX. Circularity toggle for interest on average balances. Checks sheet summed into one cell shown at the
  top of every sheet. Sheets: Cover, Inputs, Hist_IS/BS/CF, Notes, Market, Revenue, Costs, WC, PPE, Debt, Tax_Equity, IS, BS, CF,
  WACC, DCF, Bridge, Comps, Precedents, Sens, Checks, Output (Summary first).
1 Research (start from research_pack; research only its gaps). Last 5 annual reports, interims, prospectus, presentations, calls,
  exchange disclosures, ratings. One-page business map; cost structure; asset base; funding; industry (size, growth, pricing
  mechanism, regulation, cycle); 5-10 competitors; macro (GDP, CPI, FX, policy rate, sector demand series); management guidance and
  broker consensus; 5-7 investment questions the model must answer, each becoming a driver or scenario. Find the latest annual
  results AND the latest interim or LTM; a past year is never labelled an estimate (gate M35).
2 Spread the historicals as reported with page references, restated figures, mapped to the standard template; mine the notes
  (segments, PP&E roll, each facility, leases, provisions, tax reconciliation, headcount, FX sensitivity); normalise one-offs with a
  bridge to adjusted EBITDA; pick ONE IFRS 16 treatment and keep it; LTM = FY + YTD - prior YTD; historical ratios as forecast
  anchors; BS balances, CF cash ties. Gates M33 (no empty core line), M2.
3 Revenue by segment from physical drivers, never one growth rate: capacity x utilisation x price; units x occupancy x yield;
  customers x ARPU; stores x sales per store; backlog x burn; market size x share. Rebuild history so volume x price ties to
  reported revenue. Size the market, forecast market growth from named sources, share, volume capped at capacity x max
  utilisation, price linked to CPI, commodity, tariff or USD at forecast FX, mix. Sanity: revenue CAGR vs market CAGR, implied
  share, revenue per FTE, guidance, consensus. History only sanity-checks growth (gates M1, M34). Answers: market_cagr,
  market_cagr_source, revenue_method, market_triangulation.
4 COGS bottom-up: split by materials, packaging, energy, labour, overhead, freight, D&A in COGS; variable = unit cost x volume;
  fixed grows with CPI and steps with capacity; input price paths from World Bank, IMF, futures or contracts at forecast FX;
  pass-through speed decided; D&A from the PP&E schedule; margin bridge (price, volume, input cost, FX, operating leverage).
5 Opex and FTE: variable selling costs, fixed G&A with CPI; FTE build by function, cost per FTE with CPI plus real wage; end of
  service; employee profit share is a cost; SBC is a real cost, never added back; recurring other income only.
6 FX: exposure matrix; pegged currencies hold the peg, floating use parity or consensus plus a devaluation scenario; FX debt
  revalued, loss non-cash; pick the valuation currency and stay in it (local nominal flows with local rate and inflation, or USD
  flows at forecast FX with a USD WACC); check IAS 29.
7 Working capital by days: receivables on revenue, inventory and payables on COGS, others on revenue or opex; exclude cash, debt,
  dividends and tax payable; change in NWC sign; cash conversion cycle vs history and peers.
8 PP&E roll-forward by class; maintenance capex anchored on depreciation grown with inflation; expansion capex by named project
  in CWIP until completion, linked to capacity; existing-asset run-off plus a vintage waterfall; capex/D&A moves toward about
  1.0-1.3x by the terminal year (gate M31).
9 Debt by tranche: rate, currency, amortisation, covenants; base-rate forward curve (SOFR via Chatham or CME, EGP policy path);
  rate = base + margin, new debt at today's market rate; debt path decided from evidence; revolver to hold minimum cash; optional
  sweep; interest on average balances with the switch; capitalised interest; fees amortised; covenant tests flagged.
10 Tax (statutory rate, losses, holidays, cash vs book), leases, provisions and end-of-service roll, dividends by stated policy,
  share capital, NCI, associates, diluted shares by treasury method.
11 Three statements integrated, no plug: every BS line changes via the CF exactly once; ending cash links back; retained earnings
  roll; the balance sheet balances in every year (walk the first forecast year first).
12 UFCF = EBIT(1-t) + D&A - capex - change in NWC, tax on EBIT, no interest. Stub for a mid-year valuation date; mid-year
  discounting at t-0.5. Run to steady state; normalise the terminal year (mid-cycle margin, capex above D&A when growing, NWC
  growing). Gordon TV = UFCF(N+1)/(WACC-g), g not above long-run nominal GDP in the valuation currency; value-driver form
  NOPAT x (1 - g/RONIC)/(WACC-g) (answers ronic, ronic_source). Exit-multiple TV only when the user asks for it. Show the
  implied EV/EBITDA of the Gordon value against the sector as a sanity check; terminal share of EV 60-80% usual, above 85%
  explained (gates M10-M13, M26, M27). On the FCFE basis: FCFE = net income + D&A - capex - change in NWC + net borrowing,
  discounted at the cost of equity, terminal value on normalised FCFE at the terminal debt ratio.
13 WACC: Ke = Rf + beta x ERP + lambda x CRP, in the cash-flow currency. Rf: spot 10- or 20-year Treasury, or local 10-year less
  default spread, or USD grossed up for inflation. One consistent ERP source (Damodaran or Kroll). CRP from Damodaran, once. Beta:
  5-15 peers' levered betas unlevered, median, relevered at target D/E (table on the sheet); cross-check Damodaran industry. Size
  premium only for small caps (Kroll); company-specific rarely and with a written reason. Kd is today's marginal cost (traded
  bond, Rf + rating spread, synthetic rating, latest facility), tax-effected. Weights at target structure and market values.
  Historical WACC vs ROIC schedule; forward WACC by year when leverage or inflation changes; WACC vs debt weight curve. The tax
  shield lives in WACC only. Checks: Ke above after-tax Kd, WACC vs peers and brokers (gates M8, M9, M28).
14 Bridge: EV - borrowings - leases (only if FCF post-IFRS 16) - preferred - NCI - pension and end-of-service deficit - debt-like
  provisions - declared unpaid dividends + cash (less trapped and minimum) + associates + non-operating assets + tax losses not
  in FCF = equity value / diluted shares. Balance sheet closest to the valuation date, each line sourced (gates M14, M15, M24,
  M25). Show the DCF's implied EV/EBITDA and P/E beside the peer range.
15 Sensitivities: WACC (or cost of equity on FCFE) x g, revenue growth x margin, price x key input cost, FX x export share; scenarios
  written as stories then every driver set to match; tornado at +-10%; reverse DCF (growth or margin the price implies).
16 Multiples: 6-15 peers by business model, region, size and growth in tiers; EV = market cap + debt + leases + NCI + preferred
  - cash - associates; LTM and forward multiples calendarised; same IFRS 16 treatment; sector-appropriate multiples; median,
  mean and 25th-75th percentile; run the bridge to per share. Precedents of 5-10 years: date, acquirer, target, stake, EV, LTM
  metrics, control premium noted (gate M36; tabs Multiples and Precedents; answers peer_multiples, precedents).
17 Football field: DCF range from the WACC and growth table, trading comps 25th-75th, precedents, 52-week range, broker target
  range, current price line. Pick a primary method and say why; do not average without a reason. Conclusion: EV, equity value,
  value per share range and point estimate, upside, implied multiples. If more than 25% from market, a written sourced bridge
  (gate M32). Answers: primary_method, primary_method_reason, price_range_52w, broker_targets.
18 QA before anyone sees a number: Checks zero every year; no hardcodes on calculation sheets; one formula per row; units and
  signs per Cover; circularity switch works both ways; revenue drivers reproduce history; plausible vs history, peers, guidance,
  consensus; volume never above capacity; terminal capex vs D&A, NWC and ROIC vs WACC consistent with g; terminal share
  explained; implied rate matches forecast rate, covenants flagged; FX, inflation, Rf and g in one currency; bridge items at the
  right date and not double counted; implied multiples near peers or explained; extreme inputs (zero growth, 30% devaluation)
  give sensible outputs with no errors; data tables recalculated.
19-20 Deck: parallel research workstreams (overview, operations, edge, market, competition, ratios, news and catalysts, macro and
  FX, risks and ESG), every fact with source and date in a fact base; then a 26-slide storyline led by the answer, each title a
  takeaway with a number, each slide with a source line, every deck number linked to the workbook's Output.

Mistakes MDs send back: one growth rate on total revenue; growth taken from history alone; the same input held twice with
different values; a past year labelled an estimate; an exit multiple the user never asked for; FCFF discounted at the cost of equity or FCFE at WACC; scenarios that change only WACC;
"user provided" on a figure the user never gave; ESTIMATE with no named basis; interest inside UFCF; book-weighted WACC; a
sensitivity centre that differs from the model; text where a formula belongs; a deck figure not in the workbook.

How to work: research first (research_pack), then build, by dcf_from_scanned with financials, revenue_build and answers when it
helps or by writing the workbook yourself in pieces; ask the MD (ask_md) before committing an assumption you cannot source; when a
review sends something back, fix it with better sourced inputs. The user's own instructions override this page where specific.
