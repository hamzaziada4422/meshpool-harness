# Audit: DCF models and Excel

Audit only. No product code was changed. Failing repros are in `app/tests/test_audit_dcf_excel_repro.py`. Sample workbooks built during the audit are in `audit_samples/dcf/`.

Date of the run: 8 December 2026. Tree: `meshpool-harness` `main`. LibreOffice used for recalculation: 24.2.7.2 at `/usr/bin/soffice`, with `MH_SOFFICE=/usr/bin/soffice` (the product's own default does not use a system LibreOffice; see F8). No model API key was available, so the path that asks a model to write a Python build script was not run to a finished workbook. Every number below was read from a workbook after a LibreOffice recalculation, or computed independently from those inputs. Nothing here is estimated.

## Summary

The formula engine can build a banker-style workbook, and when it does the arithmetic is right. A person who asks for a DCF or a three-statement model does not get that workbook in one clear step, and the DCF the engine does build for a US company is not one they should send.

**Verdict.** Not ready for a non-expert. The next release has to (1) build or ask one short question, (2) stop valuing developed-market companies on Emerging Markets industry tables, and (3) stop calling a model "passed" when its own cover says the two terminal values disagree by more than half.

**What was verified as correct**, so a fix should not rip it out:

- WACC build-up matches an independent CAPM calculation exactly (Harbor Tools, 11.333981118951%).
- Unlevered free cash flow equals EBITDA + tax on EBIT (signed negative) + capex (negative) + the increase in working capital (negative). The same total equals NOPAT + D&A − capex − increase in NWC. Harbor year 1: 129.9622836 either way.
- Mid-year discount periods are 0.5, 1.5, 2.5, 3.5, 4.5. With a flat WACC the discount factor equals `1/(1+WACC)^(t−0.5)` to the last stored digit.
- Enterprise value − debt + cash equals equity at the year end, to the cent, then the stub roll `(1+cost of equity)^(days/365.25)` matches the sheet.
- The centre of the WACC × growth grid equals the base value per share. The centre of the WACC × exit-multiple grid equals the exit-multiple value per share. Both Checks rows say OK.
- A full three-statement forecast (revenue, EBITDA, net income, cash, WACC, EV, value per share, terminal-value share) matches an independent Python model to about 1e-12. LibreOffice reported no `#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?` or `#NUM!` on either built workbook.
- Inputs are blue on a yellow fill, formulas are black, cross-sheet links are green. Forecast years are labelled `2026E`. Sources sit on the Inputs tab and, for a scanned-style DCF, on Assumption research.

**Top blockers**

1. "Build a DCF for Microsoft" writes no file. With a country of United States the tool returns about 7,000 characters telling the model not to build the workbook. With no country it searches the Egyptian exchange.
2. A DCF that does get built for a US company uses Damodaran's Emerging Markets beta, debt weight, margin and exit multiple. Harbor Tools (constructed, balanced statements, so the engine could be checked) comes out at **$23.39 Gordon vs $75.43 exit**. The shipped Autodesk run in this repo is **$100.65 vs $257.26**. Both covers say "Not ready to send". The MD rubric still scores them 9.2 and 9.7 and marks them passed.
3. "Build a 3-statement model" has no code recipe. It needs a model key and then a model that writes Python. With no key the user sees `The sheets engine failed. error: no API key.` The integrated builder, when called directly, leaves the entire actual-year income statement below revenue blank.
4. "Edit this existing workbook" can replace a formula with a typed number, or delete a row and leave a circular `#VALUE!`, and the reply only says the edit was done.

## How a request is routed

There is no single "make a DCF" button that runs the formula engine. What runs depends on which tool the agent calls.

| User words | What the code decides | What actually runs |
|---|---|---|
| "build a DCF for a public company" | `styled_deliverable` true, `pipeline.applies` is `None` | If the agent follows the tool list, `dcf_from_scanned`. That tool does not build a US company. If the agent calls `make_spreadsheet`, the sheets engine asks a model to write `build_workbook.py`. No recipe covers a DCF (`app/engines/sheets/pipeline.py` lines 58–72). |
| "build a 3-statement model" | same: a "build" job, no recipe | `make_spreadsheet` → sheets engine → model. Measured here: fails at once with no API key. |
| "edit this existing workbook" (file attached) | `derive_job` true | Either `edit_office_file` (a short list of cell operations) or the derive prompt, which tells the model to keep the source sheets and not add Cover or Checks. |
| "sensitivity table on WACC and terminal growth" | not a table job (`table_job` is false because the word "sensitivity" marks it as a model) | No file: a full model build, which needs a model. With `model.xlsx` attached: a derive job. The WACC × g grid is only written by `dcf_block` / `dcf_from_statements`. |

`make_spreadsheet`'s description says a DCF goes to `dcf_from_scanned` (`app/meshpool_harness/agent/office_mcp_server.py` lines 2318–2319). The function itself does not redirect. It calls the sheets engine (`office_mcp_server.py` lines 325–329).

The sheets prompt tells the model to spread filings and call `B.three_statement` then `B.dcf_from_statements` (`app/engines/sheets/engine.py` lines 73–80). The dedicated DCF tool does not do that. `scanned.build_dcf` calls `B.dcf_block` (`app/engines/sheets/scanned.py` line 1453), which is a margin, D&A percent, capex percent and working-capital percent forecast, not an integrated balance sheet.

`app/engines/sheets/pipeline.py` lines 1–8 record why that agent path is fragile: a small model wrote `'=B{ocf_row}'` into whole columns, then a `#VALUE!` chain, then a skeleton with no formulas. DCF and three-statement were never added to the recipes that avoid that (capital allocation, LBO, comps only).

## Findings

| ID | Severity | Title |
|---|---|---|
| F1 | P0 | A US public-company DCF is not built. The reply is a manual for the model. |
| F2 | P0 | Omitting the country searches the Egyptian exchange, including for Microsoft. |
| F3 | P0 | A US company is valued on Emerging Markets industry data, so Gordon and the exit multiple disagree by about 3×. |
| F4 | P1 | The MD rubric marks that model passed. The cover says it is not ready to send. |
| F5 | P1 | A three-statement model is not built in code. With no model key the error is a config path. |
| F6 | P1 | The last-actual year of a three-statement model has revenue and blank costs and profit. |
| F7 | P1 | Editing a workbook can destroy a formula and the reply does not say so. |
| F8 | P1 | "Add a sensitivity table" has no builder. The grids inside a DCF do work. |
| F9 | P2 | The three-statement equity bridge drops other non-current liabilities, and the share line always says "diluted". |
| F10 | P2 | Dividends since the year end default to last year's dividends before anyone answers. |
| F11 | P3 | Matching the exit multiple to the Gordon multiple still leaves a 3.3% gap, and the readout does not mention timing. |
| F12 | P2 | A source checkout does not recalculate formulas even when LibreOffice is installed. |

### F1. A US public-company DCF is not built

**Severity.** P0.

**Repro.** From `app/`, with `MH_NO_INTERNET=1`, `MH_DCF_MD_CONSULT=0`, `MH_DCF_MD_REVIEW=0`:

```python
from meshpool_harness.agent.office_mcp_server import _dcf_from_scanned_now
text, failed = _dcf_from_scanned_now(
    company="Microsoft Corporation", ticker="MSFT",
    country="United States", industry="Software (System & Application)")
```

**Expected.** A workbook, or one short question the user can answer (which filing, which years).

**Actual.** `failed` is true. No `.xlsx`. The reply is 7,062 characters. It starts:

> Microsoft Corporation's statements are not filed as a scanned report this tool can find. Do not build the DCF in make_spreadsheet or by hand: research the last two or three fiscal years … then call dcf_from_scanned again with company, ticker, country, industry, revenue_build and financials.

It then pastes the DCF masterclass and a JSON schema (`SPEC_ASK`, `office_mcp_server.py` lines 870–875). `_local_filings` (`office_mcp_server.py` lines 878–886) is true only for Egypt and the Gulf tickers (`.CA`, `.SR`, `.AD`, `.DU`, `.KW`, `.QA`). Everywhere else, including the United States, the tool refuses.

A call with financials but no `revenue_build` does not say what is wrong with the statements. It returns the same masterclass paragraph (`office_mcp_server.py` lines 904–909), measured at the start of a  reply that begins "Not built: a DCF of a company needs its revenue built from drivers…".

**Root cause.** Confirmed. US and other non-covered filers are an agent research task, and the message is written to the agent (`call dcf_from_scanned again`), not to the person who typed the request. SEC company-facts spreading exists (`app/engines/sheets/spreading.py` `fetch_companyfacts`, `cik_for_ticker`) and is what the sheets prompt tells a model to use. `dcf_from_scanned` never calls it.

**Fix direction.** For a US ticker, download company facts (the spreader is already there), map them into the financials spec, and build. If a line is missing, ask the user one sentence naming the line. Do not tell the agent to avoid `make_spreadsheet` unless a file is about to be written. Keep `revenue_build` as a question ("units and price, or subscribers and ARPU?") when the filing does not make the driver obvious.

**Acceptance.** `test_us_public_company_dcf_either_builds_or_asks_the_user_a_short_question` passes. A request "DCF for Microsoft" with a working network either writes an `.xlsx` whose Historicals tie to the 10-K, or returns under 800 characters that a user can answer without seeing tool names. The reply does not contain `call dcf_from_scanned`.

### F2. No country means Egypt

**Severity.** P0.

**Repro.**

```python
from engines.valuation import filings as FL
FL.locate("Microsoft", ticker="MSFT", country="", search=search, fetch=fetch)
```

`search` recorded:

- `"Microsoft" investor relations`
- `Microsoft results center financial statements`
- `site:egx.com.eg/downloads Microsoft financial statements`
- `site:english.mubasher.info Microsoft MSFT financial statements`
- `site:enterprise.press Microsoft MSFT financial statements`

**Expected.** Ask which country, or infer the United States from `MSFT`. Do not query the Egyptian exchange.

**Actual.** `filings.locate` defaults `country` to `"EG"` (`app/engines/valuation/filings.py` line 113). `country_code("") or "EG"` (`filings.py` line 125) does the same. The EGX query is `filings.py` lines 203–213. `_dcf_from_scanned_now` calls `_find_filing`, which calls `locate(..., country=country or "EG")` (`office_mcp_server.py` line 843). `_local_filings` treats a blank country as covered (`office_mcp_server.py` line 885, `return not c or ...`), so a missing country does not take the "ask for financials" path. It searches.

**Root cause.** Confirmed. Blank country is treated as Egypt in two places.

**Fix direction.** If country and ticker suffix are both empty, do not search. Ask. A ticker with no suffix that is in SEC `company_tickers.json` is a US filer (F1). Never default the exchange to EGX.

**Acceptance.** `test_a_company_with_no_country_is_not_looked_up_on_the_egyptian_exchange` passes. No query contains `egx.com.eg` or `mubasher` for Microsoft with an empty country.

### F3. Emerging Markets data on a US company

**Severity.** P0.

**Repro.** Build with `dcf_from_scanned` / `scanned.build_dcf`, offline (`MH_VALUATION_LIVE=0`), for a constructed US machinery company so every statement line is known. The file is `audit_samples/dcf/Harbor_Tools_DCF.xlsx`. Statements are in $ millions, two years, balance sheet balances, volume 10 million units × $100 = $1,000m revenue in the last year, 52 million diluted shares supplied by the caller, market price $40 (an input, not a market close). Industry passed as `Machinery`, country `United States`.

This case is not a real company and not a filing. It exists so the engine's choices can be checked. The same choice is in the shipped Autodesk workbook, which is a real run (see the sample review).

**Expected.** For the United States, unlevered beta and the exit multiple come from a US or global developed-market peer set, named, with a date. The margin path stays inside the company's own history unless a sourced reason takes it outside. Gordon and the exit multiple are in the same neighbourhood, or the file is not handed over as the answer.

**Actual.** Inputs tab, after LibreOffice recalculation:

| Input | Cell value | Source text on the Inputs tab |
|---|---|---|
| Risk-free | 5.31% | "U.S. Department of the Treasury, 2026-12-03". The sentence quotes the yield as 5.1% and then adds a 0.23% country risk premium. 5.08% + 0.23% = 5.31%. |
| ERP | 4.23% | Damodaran implied mature-market ERP, 2026-01-05 |
| Unlevered beta | 1.4956 | "Damodaran's Emerging Markets unlevered beta for Machinery, corrected for cash (1.50, 987 firms)" |
| Debt weight | 10.8717% | "the Emerging Markets industry average" |
| Pre-tax cost of debt | 5.48% | risk-free plus a synthetic default spread |
| Tax | 25% | Damodaran country table, "United States corporate tax rate". The snapshot at `app/engines/valuation/data/damodaran.json` line 1200 is `"tax": 0.25`. The US federal statutory rate is 21%. The file does not say federal versus federal plus state. |
| EBITDA margin, year 5 | 18.70% | Starts at the two-year median 23.36% and moves a third of the way to the Emerging Markets industry margin of 9.38% |
| Exit multiple | 23.0153× | Emerging Markets Machinery EV/EBITDA of 17.7× (`damodaran.json` Machinery `ev_ebitda` 17.711938), scaled up for this company's cost of capital |

Results, DCF sheet, LibreOffice:

| Line | Value |
|---|---|
| WACC | 11.333981118951% |
| UFCF 2026E–2030E | 129.96, 122.90, 114.03, 103.42, 91.17 |
| PV of explicit FCF | 442.24 |
| PV of Gordon terminal value | 764.46 |
| Enterprise value, Gordon | 1,206.70 |
| Enterprise value, exit multiple | 3,635.92 |
| Terminal value share of EV | 63.4% |
| Equity value at the valuation date | 1,216.23 |
| Value per share, Gordon | **23.39** |
| Value per share, exit multiple | **75.43** |
| Implied exit multiple of the Gordon value | 5.22× |
| Gap text | "Exit multiple is 201% above: it prices growth of 9.5% a year in perpetuity against 3.7% assumed" |

Free cash flow falls every year while revenue rises (1,060.8 to 1,269.3), because the margin is walked toward the EM industry margin and capex/revenue rises from 5.53% to 7.42%. The Checks tab marks four rows REVIEW, including "Implied exit multiple against the sector" and "Forecast revenue growth against the company's history". The cover says:

> Not ready to send: The Gordon value (23.39 a share) and the exit-multiple value (75.43) differ by 69%. One of the terminal assumptions is wrong.

The tool reply still begins "Saved the DCF workbook" and later says "This workbook is the deliverable".

**Hand check (Harbor, year 1).**

- Revenue = 10 × 1.04 × 100 × 1.02 = 1,060.8. Sheet: 1,060.8.
- EBITDA = 1,060.8 × 23.3611% = 247.8145. Sheet: 247.8145488.
- EBIT = 247.8145 − 47.4411 = 200.3735. Tax at 25% = 50.0934.
- Capex = 1,060.8 × 5.5278% = 58.6389. NWC investment = (1,060.8 − 1,000) × 15% = 9.12.
- UFCF = 247.8145 − 50.0934 − 58.6389 − 9.12 = **129.9623**. Sheet formula `=B12+B15+B17+B18` = 129.9622836.
- NOPAT + D&A − capex − ΔNWC = (200.3735 − 50.0934) + 47.4411 − 58.6389 − 9.12 = **129.9623**. Same number. D&A is correctly left out of the EBITDA-based sum because tax is on EBIT.
- Relevered beta = 1.4956 × (1 + (1−0.25) × 0.108717 / (1−0.108717)) = 1.63242. Sheet: 1.6324228260833.
- Cost of equity = 0.0531 + 1.63242 × 0.0423 = 0.122151. Sheet: 0.122151485543324.
- WACC = (1−0.108717)×0.122151 + 0.108717×0.0548×(1−0.25) = **0.11333981118951**. Sheet: the same, delta 0.
- Year-1 discount factor = 1/1.11333981118951^0.5 = 0.947733278252237. Sheet: the same.
- Equity at 31 Dec 2025 = 1,206.69946 − 190 + 120 = 1,136.69946. Debt 190 is short 30 + long 160. Cash 120. Both match the statements.
- Stub to 8 Dec 2026 is 342/365.25 years. Roll = 1.122151485543324^0.936345 = 1.11394938914717. Sheet: 1.11394938914716.
- Equity today = 1,136.69946 × 1.113949389 − 50 = 1,216.22567. Per share = 1,216.22567 / 52 = **23.388955**. Sheet: 23.3889551738743.
- Sensitivity centre (WACC 11.33% × g 3.70%) = 23.3889551738743, equal to the base value. The Checks row "sensitivity centre equals base value per share" is OK. The exit-multiple grid centre check is OK.

So the spreadsheet math is doing what the formulas say. The formulas are fed an Emerging Markets beta and a scaled Emerging Markets multiple for a company the caller said was American, and the margin is pulled toward an Emerging Markets industry margin of 9.4%.

**Root cause.** Confirmed in code, not only in this run.

- `beta_unlevered` always writes "Damodaran's Emerging Markets unlevered beta" (`app/engines/valuation/derive.py` lines 369–378). The industry table in `damodaran.json` is the EM table (`fetchers.py` lines 6 and 280).
- `exit_multiple` always starts from that EM EV/EBITDA and then scales it (`derive.py` lines 720–735 and `_risk_adjusted_multiple` from line 742). For a US WACC below the EM reference WACC the scale is greater than 1, so the exit multiple moves further from the Gordon multiple. Harbor: 17.7× becomes 23.0× while Gordon implies 5.2×.
- `ebitda_margin` sets the last year to `start + (1/3) × (EM industry margin − start)` (`derive.py` lines 27 and 636–638). Harbor median 23.3611% toward 9.3768% lands on 18.6997%. Sheet: 0.186997.
- The code knows this is wrong for a developed market. `dcf_md.py` lines 741–744 tell the model to pass a developed-market beta and exit multiple in `answers`. The workbook is still saved with the EM figures if the model does not.

**Fix direction.** Split the Damodaran snapshot into developed-market and emerging-market industry rows, or refuse to apply the EM row when `country` is the United States or another developed market. Until a developed-market beta and a named peer multiple are present, do not fade the margin toward the EM margin and do not scale the EM multiple. Show one primary value. Keep the other method as a cross-check only when it is within a stated band (the cover already uses "more than half"). The masterclass text at `dcf_md.py` lines 741–744 can stay as the rule the engine enforces, not a note the model may ignore.

**Acceptance.** A US Machinery case built with the same statements does not contain the words "Emerging Markets" on the beta, debt-weight, margin or exit-multiple rows unless the user typed that source. Gordon and exit value per share differ by less than half, or the function does not return the file as the deliverable. `test_a_dcf_whose_terminal_values_differ_by_more_than_half_does_not_pass_the_rubric` passes (that test is the gate; the data fix is what makes a new build pass it for real).

### F4. The rubric passes a model the cover rejects

**Severity.** P1.

**Repro.** `python -m engines.valuation.dcf_md` on the two workbooks:

| Workbook | Score | Passed | Blocking fails | M19 |
|---|---|---|---|---|
| `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx` | 9.2 | true | 0 | fail, major: Gordon implies 6.5× against a 23.1× exit multiple, "disagree by more than half" |
| `audit_samples/dcf/Harbor_Tools_DCF.xlsx` | 9.7 | true | 0 | fail, major: 5.2× against 23.0× |

Harbor's cover release gate is "Not ready to send" at a 69% per-share gap. Autodesk's cover is "Not ready to send" at a 61% gap ($100.65 vs $257.26).

**Expected.** If M19 says the two terminal values disagree by more than half, `passed` is false, the tool reply does not say the rubric passes, and the file is not described as the deliverable.

**Actual.** `passed` is `blocking == 0 and score >= 8.5` (`app/engines/valuation/dcf_md.py` lines 673–676). M19's severity is `"major"`, not `"blocking"` (`dcf_md.py` lines 62–63). A major fail does not block. Score weight for a major fail is 0 (`WEIGHT` and lines 667–672), which is not enough to drop a 9-plus score under 8.5. `tool_note` then says "passes" (`dcf_md.py` lines 715–717).

**Root cause.** Confirmed. The sign-off rule ignores major fails. The release-gate text and the rubric disagree, and the tool quotes the rubric.

**Fix direction.** A fail of M19 (terminal values more than half apart, or an implied multiple outside a stated band) sets `passed` false. The sentence returned to the user matches the cover. Do not say "this workbook is the deliverable" while the cover says "Not ready to send".

**Acceptance.** The test above passes for both the Autodesk file and `audit_samples/dcf/Harbor_Tools_DCF.xlsx`.

### F5. Three-statement models are not built in code

**Severity.** P1.

**Repro.** `make_spreadsheet("Build a three-statement model for a US industrial company")` with no `MESHPOOL_API_KEY`.

**Expected.** A workbook with an income statement, balance sheet and cash flow linked together, or a short statement of what is missing (the company, the years).

**Actual.** `(failed=true)` and:

> The sheets engine failed. error: no API key. Put MESHPOOL_API_KEY=... in /home/ubuntu/.local/share/meshpool/meshpool.config

`pipeline.applies` returns `None` for "build a 3-statement model" and for "Build a three-statement model and DCF for ACME including share buybacks". Those strings match `_OTHER_MODEL` and are excluded from the capital-allocation recipe (`pipeline.py` lines 28–29 and 58–72). The skill `app/defaults/skills/finance-three-statement-model/SKILL.md` and the sheets system prompt describe `B.three_statement`. Nothing calls it unless a model writes the script. The pipeline file's own header says small models fail at that script.

The deterministic DCF path does not fill this gap. It uses `dcf_block`, not `three_statement` (`scanned.py` line 1453 versus the prompt at `engine.py` lines 73–80).

**Root cause.** Confirmed. The integrated model is a library the model is asked to call. There is no recipe.

**Fix direction.** Add a three-statement recipe next to `recipe_deal.py`: filings in, `three_statement` + `dcf_from_statements` out, model used only to pick drivers and cite sources. Same pattern as capital allocation. Until that exists, `make_spreadsheet` on a three-statement or DCF request should say, in one sentence, that it cannot build the model yet, not a filesystem path to a config file.

**Acceptance.** With no API key, the reply does not contain a config-file path. With a key, one request produces an `.xlsx` whose Checks tab passes the balance-sheet and cash-tie checks without the model writing Python. This audit did not run the model-written path. After the recipe exists, run one live prompt and recalculate in LibreOffice.

### F6. The actual year of the income statement is blank

**Severity.** P1.

**Repro.** `test_sheets_statements.build_model` writes `audit_samples/dcf/three_statement_model.xlsx`. Header row on Model is `Line item | 2025A | 2026E | 2027E | 2028E | 2029E | 2030E`.

**Expected.** 2025A shows revenue, cost of revenue, gross profit, EBITDA, EBIT and net income, as formulas back to the drivers or as linked actuals.

**Actual.** 2025A revenue is `=B11+B15` = 1,240 (Devices 1,000 + Subscriptions 240). These actual-year cells are empty:

- Cost of revenue: Devices
- Cost of revenue: Subscriptions
- Cost of revenue
- Gross profit, gross margin
- SG&A, R&D
- EBITDA, EBITDA margin
- D&A, EBIT, net income

`three_statement` writes an `actual` formula for revenue (`builder.py` lines 1330 and 1344) and passes none for COGS (`builder.py` lines 1333–1336) or for opex percent rows (`builder.py` lines 1349–1351). `line()` leaves column B empty when `actual` is `None` (`builder.py` lines 1262–1278). Forecast years are fine. LibreOffice matched an independent recomputation of 2026E–2030E revenue, EBITDA, net income and cash to within 1e-12 (see the sample review).

**Root cause.** Confirmed. The actual-year argument is omitted for every cost and profit row.

**Fix direction.** Pass the same forecast expression as `actual` wherever it does not need a prior-year forecast column (COGS, opex as a percent of revenue, gross profit, EBITDA, margins). D&A in the actual year is the opening depreciation, not a blank. A reader should be able to see 2025A EBITDA next to 2026E EBITDA.

**Acceptance.** `test_three_statement_actual_year_shows_the_income_statement` passes. After a LibreOffice recalc, 2025A EBITDA equals the independent figure for the opening year, and gross margin is not blank.

### F7. Edits can break formulas silently

**Severity.** P1.

**Repro.** `edit_office_file` on a two-line budget, then on the three-statement model. LibreOffice recalculated each result.

1. Set `Budget!B2` from 100 to 120. Profit `=B2-B3` becomes 80. Margin becomes 0.6667. Reply: "Budget!B2 set". This path works, and named ranges on the big model survived the same kind of edit.
2. Set the profit cell `B4` from `=B2-B3` to `999`. The formula is gone. Reply: "Budget!B4 set". The word formula is not in the reply.
3. Delete row 3 (Cost, 40) while profit is `=B2-B3`. After the delete, the profit formula sits on `B3` and reads `=B2-B3`. LibreOffice returns `#VALUE!` on that cell and on the margin. Reply: "deleted 1 row(s) from row 3 on Budget". It does not mention a broken formula.
4. On the three-statement model, set the base terminal-growth input from 2.5% to 1% (`Inputs!C56`, the `terminal_growth_base` name). Value per share moved from 128.8051 to 107.9640. `dcf_per_share` and `terminal_growth` still resolve. A plain input edit of a real model works.

**Expected.** Replacing a formula with a number is refused unless the operation says so. Deleting a row that a formula uses returns the broken cells (`#REF!`, `#VALUE!`, or a self-reference) in the reply. The file is not described as simply "changed".

**Actual.** `set_cell` assigns `ws[cell] = value` (`office_mcp_server.py` lines 1435–1439). `delete_rows` calls `ws.delete_rows` (lines 1459–1466). The reply lists what was done (lines 1549–1552) and never opens the workbook to look for broken formulas.

**Root cause.** Confirmed. The editor does not look at formula dependencies.

**Fix direction.** Before saving, if a `set_cell` target starts with `=` and the new value does not, require `replace_formula: true` or refuse. After `delete_rows` / `set_cell`, scan formulas for `#REF!` and for a cell that refers to itself. Put those addresses in the reply and set the failure flag if any exist. Recalculate when LibreOffice is available (F12) and include `#VALUE!` and `#DIV/0!`.

**Acceptance.** `test_deleting_a_row_a_formula_uses_is_reported` passes. A follow-up: setting `B4` to `999` over `=B2-B3` is a failure return unless the caller set a flag, and the formula is unchanged.

### F8. A sensitivity request does not build the grid

**Severity.** P1 for the request, with the grid itself working once a DCF exists.

**Repro.** Classification only (no model was called):

- "sensitivity table on WACC and terminal growth" → `styled_deliverable` false, `table_job` false, `derive_job` false, so the sheets engine treats it as a full model build (`engine.py` lines 1257–1261). `pipeline.applies` is `None`.
- The same sentence with `model.xlsx` attached → `derive_job` true. The derive prompt says to keep the source's sheets and not add Cover or Checks (`engine.py` lines 226–230).

**Expected.** A 5×5 (or similar) table of value per share, WACC down the side, terminal growth across the top, the centre equal to the base case, built in code from the model the user already has or from a DCF just built.

**Actual.** Nothing in `pipeline.py` builds a sensitivity. `edit_office_file` has no "add a grid" operation (`XLSX_OPS` at `office_mcp_server.py` lines 1260–1261). The grid exists only inside `dcf_block` / `_dcf_tail` (`builder.py` from line 939).

When that grid is present it is right:

- Harbor centre = 23.3889551738743 = Gordon value per share. Check OK.
- Three-statement model centre = 128.805112680044 = `dcf_per_share`. Exit grid centre = 116.088930193453 = `dcf_per_share_exit`. Both checks OK.
- Corner of the Harbor grid (lower WACC, lower g) is 26.3008, so the grid is not a copy of the centre cell.

**Root cause.** Confirmed. The grid is an implementation detail of a full DCF build. The words a user says do not reach it.

**Fix direction.** If the open workbook already has `dcf_wacc`, `dcf_per_share` and the forecast FCF row, write the same grid ` _dcf_tail` writes, on a new sheet, and run the centre check. If it does not, build the DCF (F1–F3) and the grid is already there. Do not send this sentence through the derive prompt.

**Acceptance.** Given `audit_samples/dcf/three_statement_model.xlsx` and the sentence "sensitivity table on WACC and terminal growth", the result is a sheet whose centre equals `dcf_per_share` after LibreOffice, with no `#REF!`. The derive prompt is not the path.

### F9. Equity bridge and the word "diluted"

**Severity.** P2.

**Repro.** `audit_samples/dcf/three_statement_model.xlsx`, DCF bridge after LibreOffice:

| Line | Formula | Value |
|---|---|---|
| Enterprise value | `=B37` | 6,670.2556 |
| Less: total debt | `=-(term_debt_open+revolver_open)` | −310 |
| Plus: cash | `=cash_open` | 80 |
| Equity value | `=SUM(...)` | 6,440.2556 |
| Diluted shares | `=diluted_shares` | 50 |
| Value per share | equity / shares | 128.8051 |

`other_ncl_open` is 60. It is a balance-sheet liability ("Other non-current liabilities, held flat"). It is not in the bridge. Equity is higher by 60, about $1.20 a share on a $128.81 value. `dcf_from_statements` sets debt to term debt plus revolver and cash to opening cash (`builder.py` lines 1558–1560). Minorities, leases, preferred and pensions are written only when the caller passes those names (`BRIDGE_ITEMS`, `builder.py` lines 770–774, and the loop at 903–906).

The share row is labelled "Diluted shares (m)" even though `build_model` stored a typed 50 and never called `diluted_shares()` (`builder.py` lines 2008–2038). The scanned DCF path is more honest: it labels a weighted-average count as "not the period-end diluted count" and asks (`scanned.py` around lines 1366–1385). On Harbor, passing `shares_outstanding_m=52` did replace the statement average of 50. That part works when the caller knows to pass it.

**Expected.** Every liability that is not working capital, tax or trade payables is a line on the bridge, or a line that says it was left out and why. The share label says "diluted" only after `diluted_shares()` has run, or when the input's source says the count is diluted.

**Root cause.** Confirmed. The bridge list is opt-in. The label is hardcoded.

**Fix direction.** For `dcf_from_statements`, add a bridge line "Other non-current liabilities (classify: leases, pensions, deferred tax, or operating)" linked to `other_ncl_open`, subtracted by default, with a note. Call `diluted_shares()` when option inputs exist. Otherwise label the row with whatever the input actually is.

**Acceptance.** `test_three_statement_equity_bridge_includes_other_non_current_liabilities` passes. On the sample model, equity falls by 60 relative to today's 6,440.26 if other non-current liabilities are treated as a claim, and the sheet shows that line.

### F10. Stub dividends default to a full extra year

**Severity.** P2.

**Repro.** Harbor, valuation date 8 December 2026, last year end 31 December 2025. The bridge subtracts 50, which is the whole of the constructed year's dividends, described on the tool reply as "taken as paid again after this year's AGM". The user is asked `dividends_since_m` only inside the long tool reply. The file is already saved with −50.

**Expected.** Dividends since the year end are 0 until the user or a filing says a dividend was paid. The question is the first thing the user sees, and the value per share shown before they answer does not subtract a guessed dividend.

**Actual.** Per share is 23.39 including the −50. Without it, equity would be 50 higher, about $0.96 a share (50/52), before the roll. The question is real (`scanned.py` around lines 1426–1436) and the assumption is written on the sheet. A user who never sees the tool reply still gets the lower number.

**Root cause.** Hypothesis, supported by the reply text and the bridge: the default treats last year's dividend as paid again in the stub so the model is not blank. That is a large assumption to bake in before the answer.

**Fix direction.** Default the stub dividend to 0, label it "not yet entered", and put the question in the first sentence of the user-visible reply. When a post-year-end dividend is in the filing, use that figure and cite it.

**Acceptance.** A build with no `dividends_since_m` answer shows 0 on that bridge line, and the reply's first paragraph asks the question in plain language.

### F11. Half-year timing between Gordon and the exit multiple

**Severity.** P3.

**Repro.** Harbor's Gordon implied multiple was 5.22116×. The exit-multiple input was overwritten to that number and the file recalculated (`/tmp/dcf-audit` timing run).

**Expected.** The two values per share match, or the gap sentence says the remaining gap is the half year (Gordon discounted on the mid-year clock, exit multiple at year end).

**Actual.** Gap of enterprise value is −3.31% (`dcf_tv_gap` −0.03311). Exit value per share 22.533 versus Gordon 23.389. The readout says "Within 25%: the two methods agree". It does not mention timing. The formulas are deliberate: Gordon uses the final mid-year discount period (`builder.py` lines 827–830), the exit multiple uses the year-end exponent (`builder.py` lines 862–866, `disc_exp(..., year_end=True)`). The three-statement model's own test recomputes Gordon at `n − 0.5` and the exit multiple at `n` (`app/tests/test_sheets_statements.py` lines 312–318), so the tests lock this in.

This is not the 69% gap in F3. That gap remains if this timing is aligned.

**Root cause.** Confirmed as designed. The readout attributes every gap to growth and returns (`builder.py` lines 885–891). A 3% timing gap is inside the 25% "they agree" band, so it stays invisible. A larger economic gap is described as if timing were not part of it.

**Fix direction.** Discount both terminal values on the same clock, or add a clause to the readout when the methods differ by about `(1+WACC)^0.5 − 1` on the terminal-value portion. Keep one convention and state it on the sheet in a sentence, which the mid-year row already starts to do.

**Acceptance.** With the exit multiple set to the Gordon implied multiple, the per-share gap is under 0.5%, or the gap sentence contains "mid-year" or "timing".

### F12. Formula results are not checked unless LibreOffice is opted in

**Severity.** P2 for a source checkout and for an install whose bundle is missing. The packaged app is written to ship its own LibreOffice and ignore a system copy (`app/meshpool_harness/office_runtime.py` lines 1–9).

**Repro.** On this machine `/usr/bin/soffice` is LibreOffice 24.2.7.2. `app/vendor/libreoffice` does not exist. `office_runtime.resolve()` with the default environment returns `(None, "")` and:

> meshpool's bundled LibreOffice is not available; a system LibreOffice is installed but is used only with MH_ALLOW_SYSTEM_SOFFICE=1

With `MH_SOFFICE=/usr/bin/soffice`, recalculation works. Every workbook in this audit was recalculated that way.

**Expected.** If the app was installed from the release, LibreOffice is inside it and formulas are checked. If someone is running from a checkout, the error says the one command that turns the system copy on, which it already does. A missing bundle must not be reported as "the formulas were checked".

**Actual.** The message is accurate. `qa.recalc` raises `Unavailable` rather than skipping quietly (`app/engines/sheets/qa.py` lines 28–29). The sheets finish sentence says the formulas were not recalculated when LibreOffice is missing (`engine.py` lines 293–304). That part is honest. The risk is an install whose `vendor/libreoffice` failed to unpack: the user is told meshpool will not use the LibreOffice they already have, and the workbook's cached values (often empty) are what they see.

**Root cause.** Confirmed as policy. The bundle is not in the git tree. Packaging is supposed to add version 26.2.7 (`office_runtime.py` line 18). This audit could not open a packaged app.

**Fix direction.** No change to the "do not pick a random LibreOffice" rule for the packaged app. Do make a missing bundle impossible to miss in Settings, and make the source-checkout message the one already in `describe()`. Do not let a finish line say results were checked when `find_soffice()` is empty. That last part already holds. The owner item is to confirm the installer still contains the bundle.

**Acceptance.** On a machine with no bundle and no `MH_SOFFICE`, a built workbook's user-visible reply contains "not recalculated" and does not contain "every check passes". On the release artifact, `office_runtime.resolve()` returns the bundled binary without `MH_ALLOW_SYSTEM_SOFFICE`.

## Sample-output quality

Three workbooks were recalculated in LibreOffice. Error counts below ignore a label that contains the characters `#N/A` ("#N/A unless growth is below WACC"). Those cells are text, not errors. After that exclusion, formula errors are zero on all three.

### Harbor Tools DCF (this audit)

`audit_samples/dcf/Harbor_Tools_DCF.xlsx`. Built by `dcf_from_scanned` from a constructed US machinery spec. Sheets: Cover, Inputs, Assumption research, Spread, Historicals, DCF, Market check, Reverse DCF, Checks.

| Check | Result |
|---|---|
| `#REF!` `#DIV/0!` `#VALUE!` `#NAME?` `#NUM!` | 0 |
| Checks tab | 15 OK, 4 REVIEW (price gap, WACC band, implied multiple vs sector, forecast growth vs history) |
| Colour | 130 blue inputs, all of them on the yellow input fill; 987 black formulas; 267 green cross-sheet links |
| Hardcoded forecast numbers | none that are magic constants. The digits in formulas are row anchors (`$B$4`, `$B$5`) and `1` / `365`-style structure |
| Sources | every WACC and margin row has a source and a rationale. Several of those sources are the wrong market (F3) |
| Estimates | years say `2026E`. The word "estimate" is not on the DCF sheet. The cover gate is the warning |
| Number format | `$#,##0;($#,##0);"-"`. Row labels say "USD m". A cell shows `$1,061` for 1,061 million. A banker can read that if they read the label. There is no separate Sources tab. Assumption research is that tab |
| Two answers | $23.39 and $75.43. Cover says not ready. Rubric says 9.7, passed |

A user who opens this file sees a finished-looking model, a release gate in red on the cover, and two values per share with no single number circled. That is not a file people are happy to send.

### Three-statement model (this audit)

`audit_samples/dcf/three_statement_model.xlsx`. Built by the library the skill tells the model to call (`test_sheets_statements.build_model`), not by a live model. Sheets include Cover, Inputs, Model, DCF, Outputs, Valuation inputs, Base case, Bull case, Bear case, Checks.

Independent recomputation of the base case, compared with LibreOffice:

| Item | Sheet | Independent | Abs delta |
|---|---|---|---|
| WACC | 8.9625% | 8.9625% | 0 |
| Enterprise value | 6,670.255634 | 6,670.255634 | ~1e-12 |
| Value per share, Gordon | 128.805113 | 128.805113 | ~1e-13 |
| Value per share, exit | 116.088930 | 116.088930 | ~1e-12 |
| Terminal value / EV | 78.010720% | 78.010720% | ~1e-16 |
| Revenue, five years | matches | matches | < 1e-11 |

Checks that say they must be OK were OK (balance sheet, cash tie, net income tie, grid centres). No formula errors.

What a banker would send back: the 2025A column shows revenue of 1,240 and blank EBITDA (F6). Terminal value is 78% of EV, over the 75% alert in `builder.alerts`, and this build never calls `alerts()`, so there is no REVIEW row for it. The bridge ignores 60 of other non-current liabilities (F9). The case tabs and the scenario switch do exist. Changing base terminal growth from 2.5% to 1% moved the value from 128.81 to 107.96, so the case input is live.

The forecast math is good enough to keep. The page a person reads first is not.

### Autodesk DCF already in the repo

`testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx`. Recalculated in this audit. Not rebuilt.

| Item | Value |
|---|---|
| WACC | 9.5725426647% |
| Enterprise value | 23,349.14 |
| Value per share, Gordon | 100.6497 |
| Value per share, exit | 257.2634 |
| Terminal value share | 57.71% |
| Exit multiple on Inputs | 23.1006×, text: EM Software (System & Application) 14.4×, scaled |
| Unlevered beta | 1.04, source "Given by the user" (rubric M9 fails: that phrase is not a peer set) |
| Formula errors | 0 |
| Checks | 19 rows. Three REVIEW: price gap, consensus-target gap, implied multiple vs sector |
| Cover | "Not ready to send… differ by 61%… The reference reviewer scored the model 4/10" |
| Rubric in this audit | 9.2, passed true, M19 fail, M9 fail |

This is the same failure as Harbor, on a file the project already stored as a DCF run. Beta was overridden (1.04, not the EM software beta) and the exit multiple was still the scaled EM multiple. The two values are 2.6× apart. The cover and an earlier reviewer said 4/10 and not ready. The programmatic rubric says 9.2 and passed.

### Formatting a banker expects

Present on the DCF builds: blue font, yellow input fill, black formulas, green cross-sheet links, a Cover legend that says so, a Checks tab, year labels with `E`, an Inputs column for source and rationale, both terminal values, a WACC build, mid-year labelled on the discount-period row, a bridge, and both sensitivity grids.

Missing or easy to misread: no tab titled Sources (Assumption research covers it), dollar format with the millions only in the row label, "diluted" used for a typed share count, actual-year profit blank on the integrated model, and no single circled answer when the two methods disagree.

### What a non-expert has to do

| Request | Steps before a usable file | If it goes wrong |
|---|---|---|
| DCF for a US company | No file on the first call. The agent is told to research a 10-K, invent a `revenue_build` JSON object, pass developed-market beta and exit multiple with 30-character sources, call the tool again, then ask about minorities, leases, investments and dividends, then possibly an MD review. | The first message is several thousand characters of internal instructions. A wrong country searches Egypt. |
| DCF once the JSON is supplied | One call writes the file, then a list of questions, and the cover may already say not ready. | Two values per share. The rubric says passed. |
| Three-statement model | One call. Without a key, it stops. With a key, a model must write and debug Python inside a turn budget. | `no API key` plus a path under `.local/share/meshpool`. |
| Edit a number in a model | One `set_cell`. The value flows. | Works, as the 2.5% → 1% growth edit showed. |
| Delete a row or type over a formula | One call. The file is wrong. | The reply says the edit happened. |
| Sensitivity table | Not built by code. | Depends entirely on the model. |

## Recommended fix order

1. **F2 then F1.** Stop the Egypt default. Build a US DCF from SEC company facts, or ask one short question. This is the request the owner described.
2. **F3.** Developed-market industry data, or no EM margin fade and no EM exit multiple, for a developed-market country. This is what makes the number something a user is happy to look at.
3. **F4.** `passed` is false when the terminal values disagree by more than half. The reply and the cover use the same sentence. Do not call the file the deliverable while the cover says not ready.
4. **F6.** Fill the actual-year income statement. Small, local, and it makes the three-statement page readable.
5. **F7.** Report broken formulas from `edit_office_file`. Users who already have a workbook hit this immediately.
6. **F5 and F8.** A code recipe for three-statement + DCF, and a sensitivity sheet when a model is already open, so those requests stop depending on the model writing Python.
7. **F9 and F10.** Bridge line for other non-current liabilities, honest share label, stub dividend defaults to 0.
8. **F11.** One sentence on timing, or one discount clock.
9. **F12.** Confirm the installer. No code change required if the bundle is present in the release artifact.

## Owner-only items

These need a person, a key, or a release artifact. This audit did not do them.

1. **Confirm the installer still contains LibreOffice.** `app/vendor/libreoffice` is not in the git tree. `office_runtime.VERSION` is `26.2.7`. This machine's system LibreOffice is 24.2.7.2 and the app refused to use it until `MH_SOFFICE` was set. Open one installed build, run a DCF, and confirm Settings shows the bundled binary and that Checks were recalculated.
2. **Live market data.** This run set `MH_VALUATION_LIVE=0`. The US 10-year used here is the snapshot path: cell 5.31% (Treasury yield quoted as 5.1% on 2026-12-03, plus 0.23% country risk). Confirm a customer build with the live flag on shows a yield the Treasury site will match that day, and that the sentence and the cell are the same number.
3. **Damodaran US tax rate of 25%** in `app/engines/valuation/data/damodaran.json` (United States, `tax` 0.25, `as_of` 2026-01-05). Decide whether the workbook should say "Damodaran statutory-plus-state, 25%" or "US federal 21% plus a stated state rate". The audit did not change the snapshot.
4. **OWNER_ACTIONS.md item 21** says PR 58 (DCF research engine) was not part of that release and should be merged separately. The engine is in this tree (`app/engines/valuation/`, `dcf_from_scanned`). Decide whether F1–F4 ship in the next release or wait on that review. The Autodesk sample shows the current engine already produces a file whose cover says not ready.
5. **One live model run after F5.** No `MESHPOOL_API_KEY` was available. The path "model writes `build_workbook.py`" was not executed. `pipeline.py` already says that path has produced `#VALUE!` workbooks. After a recipe exists, run "build a 3-statement model for a named US filer" and "add a WACC and terminal-growth sensitivity to this file" on a key, then recalculate in LibreOffice and count `#REF!`, `#DIV/0!`, `#VALUE!` and `#NAME?`.
6. **Do not publish, tag, or rotate secrets from this audit.** None of that was done.

## Files a fixer should open first

- `app/meshpool_harness/agent/office_mcp_server.py` — `dcf_from_scanned`, `make_spreadsheet`, `edit_office_file`
- `app/engines/valuation/filings.py` — country default
- `app/engines/valuation/derive.py` — beta, margin, exit multiple
- `app/engines/valuation/dcf_md.py` — what "passed" means
- `app/engines/sheets/builder.py` — `three_statement`, `dcf_from_statements`, `_dcf_tail`
- `app/engines/sheets/scanned.py` — `build_dcf` calls `dcf_block`
- `app/engines/sheets/pipeline.py` — recipes that exist today
- `app/tests/test_audit_dcf_excel_repro.py` — the six failing checks
- `audit_samples/dcf/Harbor_Tools_DCF.xlsx` and `audit_samples/dcf/three_statement_model.xlsx`
- `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx` — already in the tree
