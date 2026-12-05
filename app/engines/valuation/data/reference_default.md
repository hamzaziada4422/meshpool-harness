# Built-in exemplar: what a defensible DCF assumption memo reads like

Synthetic, written for meshpool's reviewer. "Example Industries" is not a real company and the numbers are
illustrative. The point is the standard: every assumption has a sourced basis, a stated reason, the alternates that
were weighed, and the cross-check that would make a reviewer change it.

## Cost of capital (EGP)

- Risk-free rate 18.3%: the 3-year fixed-coupon EGP government bond's accepted yield at the latest CBE auction (24.7%,
  30 November) less Egypt's sovereign default spread (6.4%, Damodaran, January 2026). Alternate weighed: the US 10-year
  carried over with the inflation difference (8.7%); rejected for the explicit years because it ignores today's EGP
  inflation, used as the long-run anchor for the terminal value. Cross-check: secondary-market T-bill yields (25-26%).
- Equity risk premium 4.4%: Damodaran's implied premium for the S&P 500 on 1 December less the US country premium.
  Alternates: Kroll's recommended 5.0%; the Fernandez survey median for Egypt. The implied premium is used because it
  is forward-looking.
- Country risk premium 9.7%: Damodaran's rating-based premium for Egypt (Caa1). 30% of revenue is exported to Europe,
  so a revenue-weighted premium of 7.0% is the alternate shown in the sensitivity.
- Beta 0.94 unlevered: median of seven listed EGX and GCC textile and home-furnishing peers, cross-checked against
  Damodaran's Emerging Markets industry figure (0.94); the company's own two-year regression (0.62) is not used
  because the stock trades thinly.
- Cost of debt 24.2%: the weighted rate on the company's EGP bank facilities (note 21), consistent with CBE corridor
  plus 1.5 to 2.5 points; synthetic rating from 4.1x interest cover (A3) as the cross-check.
- Target debt weight 15%: the company's stated net debt policy; peer median 15%.

## Forecast

- Revenue: 2026 growth of 21% from management guidance (FY2025 results call: volumes +6%, price +14%), fading to
  terminal growth by 2030. The fade is argued, not mechanical: export volumes are capacity-bound until the new line
  opens in 2027.
- EBITDA margin: 13.0% in 2026 (FY2025 actual 12.8%, three-year median 14.1%), rising to 14.0% as the 2024 energy
  cost shock unwinds; the peer median (14.5%) is the ceiling argued for, not assumed.
- Capex: EGP 1.1bn in 2026 per the board-approved plan (maintenance EGP 0.6bn, roughly D&A at replacement cost), then
  D&A plus the growth needed to keep sales to capital at its five-year level.
- Working capital: 45% of revenue, the three-year median of the level; inventory days are the swing factor and are
  shown in the sensitivity.
- Tax: 22.5% statutory; the effective rate (14%) reflects an export incentive that expires in 2028.

## Terminal value and checks

- Terminal growth 8.7%: Egypt's long-run nominal GDP growth (IMF WEO, 2031) capped by the long-run risk-free rate.
- Terminal value is 58% of enterprise value; the implied exit multiple is 6.1x EV/EBITDA against 8.2x for emerging
  market peers: the gap is explained by the higher EGP discount rate.
- Value per share against the market price and the consensus target, with the input that explains most of the gap.
- What would change the view: a sustained fall in EGP yields below 20%, or the new line slipping past 2027.
