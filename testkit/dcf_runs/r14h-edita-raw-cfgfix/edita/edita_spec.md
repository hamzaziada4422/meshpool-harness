# DCF spec for Edita Food Industries (EGX: EFID). EGP m. Valuation date 9 Dec 2026. Data and sources S1-S6 are in edita_inputs.md; cite source IDs beside inputs.
Sheets: Summary, Inputs, Historicals, Revenue, Margins_DA_Capex, NWC, UFCF, WACC, DCF, TV, Bridge, Sensitivity, Checks, Sources. Live formulas, blue inputs, no plugs, no hardcodes in formulas.
Forecast FY2027E-FY2033E; FY2026E base = 9M26 actual 19,500 + Q4 26E 7,000 (assumption) = 26,500. Mid-year discounting (0.5..6.5) from 31 Dec 2026; net debt at 30 Sep 2026 (state timing approximation).
REVENUE: Egypt = tons x price per ton. FY26E tons = 135.3k + 47.7k Q4E; price/ton derived so Egypt + International = 26,500. Tons growth 10,8,7,6,5,4,4%; price/mix growth 14,10,8,8,8,8,8%. International (Morocco+Iraq) FY26E 700, growth 25,20,15,12,10,8,8%. Segment mix FY24-25 as memo table.
MARGINS: EBITDA 18.8% FY26E then 18.6,18.5,18.5,18.3,18.0,18.0,18.0%; show gross margin 33.5% fading to 32.5% and opex % as reconciling build. D&A 2.2% of revenue. Tax 22.5% on EBIT.
CAPEX % revenue: 6.0,5.0,4.5,4.0,3.5,3.2,3.0%; PP&E roll-forward; capex/D&A.
NWC: days on FY25 year-end (DSO ~6 rising to 8, DIO ~61, DPO ~40 on COGS); change in NWC in UFCF. UFCF = EBIT(1-t)+D&A-capex-dNWC.
WACC (EGP nominal): Rf 5.01% (S4); mature ERP 13.94%-9.71%=4.23% (S3); CRP 9.71%; observed beta 0.45, Blume-adjust 0.63, relever at D/(D+E) 12%, tax 22.5%; USD Ke = Rf+beta*ERP+CRP; convert to EGP with (1+USD)*(1.08)/(1.025)-1; Kd = 20% CBE (S5,S6)+1.5%; note Egypt 10y govt yield not confirmed.
TV: Gordon g=7.0% (mid-year adjusted) and exit 7.0x EV/EBITDA FY33E; show implied multiple, implied g, TV % EV, flag if methods differ >25%; blended 50/50 input.
BRIDGE: EV - debt 6,503 + cash/ST inv 5,890 - minorities 349.9 - pension 120.2 = equity; / 2,069m shares; vs price 21.41 and analyst target 26.05; implied EV/EBITDA, P/E.
SENSITIVITY (live formulas): per share vs WACC(+/-3pts) x g (5-9%); WACC x exit multiple (5-9x); FY33 EBITDA margin x price/mix growth; upside vs price.
Checks sheet: bridge, TV, WACC>g, no errors.
