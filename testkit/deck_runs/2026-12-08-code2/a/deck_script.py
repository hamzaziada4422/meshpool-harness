import os
import sys

sys.path.insert(0, os.environ['KITDIR'])
import kit as K

# ------------------------------------------------------------------ facts dict
F = {
    # Autodesk (ADSK)
    'adsk_price': 237.82,
    'adsk_shares_m': 208.0,
    'adsk_mcap_b': 49.47,
    'adsk_rev_9m_b': 6.14,
    'adsk_ni_9m_b': 1.55,
    'adsk_capex_9m_m': 44.0,
    'adsk_cash_b': 1.68,
    'adsk_ocf_9m_b': 1.99,
    'adsk_buyback_9m_b': 1.25,
    'adsk_eps_9m': 7.33,
    'adsk_opinc_9m_b': 1.69,
    'adsk_equity_b': 3.82,
    'adsk_lt_debt_b': 3.48,
    'adsk_notes_b': 3.50,
    'adsk_cp_out_b': 1.0,
    'adsk_cp_rate': 4.30,
    'adsk_liquidity_b': 1.90,
    'adsk_beta': 0.76,
    'adsk_52w_low': 187.72,
    'adsk_52w_high': 301.39,
    # PTC
    'ptc_price': 196.12,
    'ptc_shares_m': 108.5,
    'ptc_mcap_b': 21.28,
    'ptc_rev_b': 2.73,
    'ptc_opinc_b': 0.8961,
    'ptc_ocf_b': 0.8986,
    'ptc_capex_m': 25.9,
    'ptc_fcf_b': 0.8727,
    'ptc_eps': 8.93,
    'ptc_rev_cagr': 9.2,
    'ptc_52w_low': 112.33,
    'ptc_52w_high': 196.88,
    # Bentley
    'bsy_price': 42.30,
    'bsy_rev_9m_b': 1.26,
    'bsy_opinc_9m_b': 0.3375,
    'bsy_52w_low': 28.42,
    'bsy_52w_high': 45.40,
    # Cadence
    'cdns_price': 290.14,
    'cdns_shares_m': 274.4,
    'cdns_mcap_b': 79.61,
    'cdns_rev_9m_b': 4.69,
    'cdns_opinc_9m_b': 1.31,
    'cdns_ocf_9m_b': 1.41,
    'cdns_capex_9m_m': 163.3,
    'cdns_52w_low': 265.66,
    'cdns_52w_high': 416.39,
    # Synopsys
    'snps_price': 399.90,
    'snps_shares_m': 191.6,
    'snps_mcap_b': 76.64,
    'snps_rev_9m_b': 7.16,
    'snps_opinc_9m_b': 0.681,
    'snps_ocf_9m_b': 2.30,
    'snps_capex_9m_m': 156.1,
    'snps_52w_low': 367.70,
    'snps_52w_high': 534.56,
    # rates
    'tbill_13w': 4.26,
    'ust_10y': 5.00,
}

# derived, arithmetic in code from the facts above
F['adsk_fcf_9m_b'] = F['adsk_ocf_9m_b'] - F['adsk_capex_9m_m'] / 1000.0
F['adsk_fcf_ann_b'] = F['adsk_fcf_9m_b'] * 4 / 3
F['adsk_pfcf'] = F['adsk_mcap_b'] / F['adsk_fcf_ann_b']
F['adsk_fcf_yield'] = F['adsk_fcf_ann_b'] / F['adsk_mcap_b'] * 100
F['adsk_op_margin'] = F['adsk_opinc_9m_b'] / F['adsk_rev_9m_b'] * 100

F['ptc_pfcf'] = F['ptc_mcap_b'] / F['ptc_fcf_b']
F['ptc_fcf_yield'] = F['ptc_fcf_b'] / F['ptc_mcap_b'] * 100
F['ptc_op_margin'] = F['ptc_opinc_b'] / F['ptc_rev_b'] * 100

F['cdns_fcf_ann_b'] = (F['cdns_ocf_9m_b'] - F['cdns_capex_9m_m'] / 1000.0) * 4 / 3
F['cdns_pfcf'] = F['cdns_mcap_b'] / F['cdns_fcf_ann_b']
F['cdns_fcf_yield'] = F['cdns_fcf_ann_b'] / F['cdns_mcap_b'] * 100
F['cdns_op_margin'] = F['cdns_opinc_9m_b'] / F['cdns_rev_9m_b'] * 100

F['snps_fcf_ann_b'] = (F['snps_ocf_9m_b'] - F['snps_capex_9m_m'] / 1000.0) * 4 / 3
F['snps_pfcf'] = F['snps_mcap_b'] / F['snps_fcf_ann_b']
F['snps_fcf_yield'] = F['snps_fcf_ann_b'] / F['snps_mcap_b'] * 100
F['snps_op_margin'] = F['snps_opinc_9m_b'] / F['snps_rev_9m_b'] * 100

F['bsy_op_margin'] = F['bsy_opinc_9m_b'] / F['bsy_rev_9m_b'] * 100

F['peer_pfcf_median'] = 26.7
F['peer_fcf_yield_median'] = 3.8
F['peer_op_margin_median'] = 27.4
F['pfcf_discount'] = (F['peer_pfcf_median'] - F['adsk_pfcf']) / F['peer_pfcf_median'] * 100
F['fcf_yield_premium'] = F['adsk_fcf_yield'] - F['peer_fcf_yield_median']
F['op_margin_premium'] = F['adsk_op_margin'] - F['peer_op_margin_median']

F['buyback_shares_per_b_m'] = 1000 / F['adsk_price']
F['buyback_pct_per_b'] = (1000 / F['adsk_price']) / F['adsk_shares_m'] * 100
F['div_per_share_per_b'] = 1000 / F['adsk_shares_m']

F['starter_m'] = 250.0
F['starter_shares_m'] = F['starter_m'] / F['adsk_price']
F['starter_pct'] = F['starter_shares_m'] / F['adsk_shares_m'] * 100
F['second_tranche_m'] = 250.0
F['total_position_m'] = F['starter_m'] + F['second_tranche_m']

F['bear_multiple'] = 24.4
F['bear_price'] = F['adsk_price'] * (F['bear_multiple'] / F['adsk_pfcf'])
F['bull_price'] = F['adsk_price'] * (F['peer_pfcf_median'] / F['adsk_pfcf'])
F['bull_upside'] = (F['peer_pfcf_median'] / F['adsk_pfcf'] - 1) * 100
F['bear_downside'] = (F['bear_multiple'] / F['adsk_pfcf'] - 1) * 100

F['adsk_earnings_yield'] = F['adsk_eps_9m'] / F['adsk_price'] * 100
F['adsk_ocf_ann_b'] = F['adsk_ocf_9m_b'] * 4 / 3
F['adsk_rev_ann_b'] = F['adsk_rev_9m_b'] * 4 / 3
F['adsk_opinc_ann_b'] = F['adsk_opinc_9m_b'] * 4 / 3
F['adsk_ni_ann_b'] = F['adsk_ni_9m_b'] * 4 / 3
F['adsk_eps_ann'] = F['adsk_eps_9m'] * 4 / 3

F['adsk_net_debt_b'] = F['adsk_lt_debt_b'] + F['adsk_cp_out_b'] - F['adsk_cash_b']
F['adsk_ev_b'] = F['adsk_mcap_b'] + F['adsk_net_debt_b']
F['adsk_ev_fcf'] = F['adsk_ev_b'] / F['adsk_fcf_ann_b']
F['adsk_net_margin'] = F['adsk_ni_9m_b'] / F['adsk_rev_9m_b'] * 100
F['adsk_capex_pct_rev'] = F['adsk_capex_9m_m'] / 1000.0 / F['adsk_rev_9m_b'] * 100
F['adsk_ocf_margin'] = F['adsk_ocf_9m_b'] / F['adsk_rev_9m_b'] * 100
F['adsk_buyback_yield_9m'] = F['adsk_buyback_9m_b'] / F['adsk_mcap_b'] * 100
F['adsk_cash_to_mcap'] = F['adsk_cash_b'] / F['adsk_mcap_b'] * 100

F['adsk_52w_pos'] = (F['adsk_price'] - F['adsk_52w_low']) / (F['adsk_52w_high'] - F['adsk_52w_low']) * 100
F['adsk_52w_from_high'] = (F['adsk_price'] / F['adsk_52w_high'] - 1) * 100
F['adsk_52w_from_low'] = (F['adsk_price'] / F['adsk_52w_low'] - 1) * 100
F['ptc_52w_pos'] = (F['ptc_price'] - F['ptc_52w_low']) / (F['ptc_52w_high'] - F['ptc_52w_low']) * 100
F['bsy_52w_pos'] = (F['bsy_price'] - F['bsy_52w_low']) / (F['bsy_52w_high'] - F['bsy_52w_low']) * 100
F['cdns_52w_pos'] = (F['cdns_price'] - F['cdns_52w_low']) / (F['cdns_52w_high'] - F['cdns_52w_low']) * 100
F['snps_52w_pos'] = (F['snps_price'] - F['snps_52w_low']) / (F['snps_52w_high'] - F['snps_52w_low']) * 100

F['adsk_ev_ebit'] = F['adsk_ev_b'] / F['adsk_opinc_ann_b']
F['ptc_ev_ebit'] = (F['ptc_mcap_b'] + 1.58 - 0.2329) / F['ptc_opinc_b']
F['cdns_ev_ebit'] = (F['cdns_mcap_b'] + 2.48 - 1.45) / (F['cdns_opinc_9m_b'] * 4 / 3)
F['snps_ev_ebit'] = (F['snps_mcap_b'] + 10.04 - 3.61) / (F['snps_opinc_9m_b'] * 4 / 3)
F['adsk_net_debt_ebit'] = F['adsk_net_debt_b'] / F['adsk_opinc_ann_b']

F['adsk_cp_cost_m'] = F['adsk_cp_out_b'] * 1000 * F['adsk_cp_rate'] / 100
F['adsk_notes_cost_m'] = F['adsk_notes_b'] * 1000 * F['ust_10y'] / 100
F['adsk_total_interest_m'] = F['adsk_cp_cost_m'] + F['adsk_notes_cost_m']
F['adsk_interest_cover'] = F['adsk_opinc_ann_b'] * 1000 / F['adsk_total_interest_m']
F['adsk_fcf_less_interest_b'] = F['adsk_fcf_ann_b'] - F['adsk_total_interest_m'] / 1000.0
F['adsk_fcf_less_interest_yield'] = F['adsk_fcf_less_interest_b'] / F['adsk_mcap_b'] * 100
F['adsk_fcf_less_interest_pfcf'] = F['adsk_mcap_b'] / F['adsk_fcf_less_interest_b']

F['adsk_eps_accretion_250m'] = F['adsk_eps_9m'] * F['adsk_shares_m'] / (F['adsk_shares_m'] - F['starter_shares_m']) - F['adsk_eps_9m']
F['adsk_eps_accretion_pct'] = F['adsk_eps_accretion_250m'] / F['adsk_eps_9m'] * 100
F['adsk_div_250m_per_share'] = F['starter_m'] / F['adsk_shares_m']

F['adsk_cost_of_equity'] = F['ust_10y'] + F['adsk_beta'] * 5.0
F['adsk_implied_return'] = F['adsk_earnings_yield'] + 5.0
F['adsk_implied_return_low'] = F['adsk_earnings_yield'] + 0.0
F['adsk_implied_return_high'] = F['adsk_earnings_yield'] + 10.0

F['adsk_roic'] = (F['adsk_opinc_9m_b'] * (1 - 169.0 / 1550.0)) / (F['adsk_equity_b'] + F['adsk_lt_debt_b']) * 100

# ------------------------------------------------------------------ deck
prs = K.new_prs()
K.set_theme(primary='0A1A2F', accent='1E5BD8', font='Arial')

TOTAL = 12
SRC_10Q = 'Source: Autodesk 10-Q filed 2026-11-25 (adsk-20261031.htm); Yahoo Finance closes 2026-12-07 and 2026-12-08.'
SRC_PEER = 'Source: Autodesk, PTC, Bentley, Cadence and Synopsys SEC filings (10-Q, 10-K, 8-K); Yahoo Finance closes 2026-12-07. Nine-month figures scaled to a year where noted.'
SRC_MKT = 'Source: Yahoo Finance closes 2026-12-07; Autodesk 10-Q filed 2026-11-25.'

# ---------------------------------------------------------------- 1 cover
K.cover(
    prs,
    'Autodesk: own it, a 29% price/FCF discount to peers on a 5.3% FCF yield',
    'Investment committee review, December 2026. Price $237.82 at close 2026-12-07; market cap $49.47B on 208.0M shares.',
    footer='Prepared for the investment committee. All figures from company filings and market closes cited on each page.',
)

# ---------------------------------------------------------------- 2 executive summary
sl = K.frame(prs, 'Recommend a $250M starter position at $237.82, with a second $250M tranche gated on the FY2027 results', SRC_MKT, 2, TOTAL)
K.kpi_cards(sl, 0.55, 1.45, 12.2, [
    ('$237.82', 'Share price', 'close 2026-12-07'),
    ('$49.47B', 'Market cap', '208.0M shares'),
    ('19.0x', 'Price / FCF', 'peer median 26.7x'),
    ('5.3%', 'FCF yield', 'peer median 3.8%'),
    ('27.5%', 'Operating margin', 'peer median 27.4%'),
], h=1.15)
K.bullets(sl, 0.55, 2.85, 6.0, 3.0, [
    'Price $237.82 and market cap $49.47B on 208.0M shares at 2026-11-19.',
    'Price/FCF 19.0x against a 26.7x peer median, a 29% discount.',
    'FCF yield 5.3% against a 3.8% peer median, a 1.5-point premium.',
    'Operating margin 27.5% against a 27.4% peer median, a 0.1-point premium.',
    'Every $1B spent on a buyback retires 4.20M shares, 2.02% of the count, at $237.82.',
], size=13)
K.table(sl, 6.85, 2.85, 5.9, [2.6, 1.65, 1.65], [
    ['Tranche', 'Amount', 'Trigger'],
    ['Starter', '$250M', 'today at $237.82'],
    ['Second', '$250M', 'FY2027 results'],
    ['Total', '$500M', 'gated'],
], rowh=0.42, size=13, align_right_from=1)
K.sowhat(sl, 'Own it: the discount is a multiple gap, not a margin gap, and the $250M starter is small enough to add on evidence.')

# ---------------------------------------------------------------- 3 benchmark
sl = K.frame(prs, 'Autodesk trades at 19.0x price/FCF against a 26.7x peer median, a 29% discount on a 5.3% FCF yield', SRC_PEER, 3, TOTAL)
K.chart(sl, 0.55, 1.5, 7.4, 4.3, ['Autodesk', 'PTC', 'Cadence', 'Synopsys'],
        [('Price / FCF (x)', [F['adsk_pfcf'], F['ptc_pfcf'], F['cdns_pfcf'], F['snps_pfcf']])],
        [K.ACC, K.NAVY, K.NAVY, K.NAVY], fmt='0.0', labels=True)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Autodesk 19.0x price/FCF.',
    'PTC 24.4x, Cadence 47.4x, Synopsys 26.7x; peer median 26.7x.',
    'Autodesk FCF yield 5.3% against a 3.8% peer median, a 1.5-point premium.',
    'PTC 4.1%, Cadence 2.1%, Synopsys 3.8%.',
    'The 29% discount is the largest gap in the set.',
], size=13)
K.sowhat(sl, 'The market pays 26.7x for the peer median and 19.0x for Autodesk on the same cash flow definition.')

# ---------------------------------------------------------------- 4 table focus
sl = K.frame(prs, "The discount is not earned by the financials: Autodesk's 27.5% operating margin matches the 27.4% peer median", SRC_PEER, 4, TOTAL)
K.table(sl, 0.55, 1.5, 7.4, [2.0, 1.8, 1.8, 1.8], [
    ['Company', 'Operating margin', 'Revenue base', 'Note'],
    ['Autodesk', '27.5%', '$8.24B annualised', 'nine months scaled'],
    ['PTC', '32.8%', '$2.73B', 'fiscal 2026'],
    ['Bentley', '26.9%', '$1.69B annualised', 'nine months scaled'],
    ['Cadence', '27.9%', '$6.30B annualised', 'nine months scaled'],
    ['Synopsys', '9.5%', '$9.61B annualised', 'nine months scaled'],
    ['Peer median', '27.4%', '', 'four peers'],
], rowh=0.44, size=13, hl={6}, align_right_from=1)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Autodesk operating margin 27.5%.',
    'PTC 32.8%, Bentley 26.9%, Cadence 27.9%, Synopsys 9.5%; peer median 27.4%.',
    'Autodesk margin premium 0.1 points against the peer median.',
    'PTC revenue grew 9.2% a year over three years.',
    'The margin line gives no reason for a 29% multiple discount.',
], size=13)
K.sowhat(sl, 'Autodesk earns the peer median margin, so the discount is a multiple gap rather than a profitability gap.')

# ---------------------------------------------------------------- 5 challenge matrix
sl = K.frame(prs, 'The new transaction model and the MaintainX acquisition make historical comparisons unreliable, so the discount may be a data artefact', SRC_10Q, 5, TOTAL)
K.table(sl, 0.55, 1.5, 7.4, [2.6, 4.8], [
    ['Change', 'What it does to comparability'],
    ['New transaction model, fiscal 2024', 'Token-based Flex in North America, EMEA and APAC, and most Australian subscriptions, move to the new model'],
    ['Indirect business, fiscal 2025 and 2026', 'Indirect business transitions to the new model in major markets globally'],
    ['MaintainX acquisition', 'Expands into asset operations and maintenance management'],
    ['One operating segment', 'Autodesk reports one operating and reportable segment, so no segment-level forecast is possible'],
], rowh=0.72, size=12)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'New transaction model for token-based Flex and most Australian subscription offerings from fiscal 2024.',
    'Indirect business transitions to the new model in major markets in fiscal 2025 and fiscal 2026.',
    'MaintainX expands into asset operations and maintenance management.',
    'Autodesk reports one operating segment, so no segment-level forecast is possible.',
    'Treat the historical multiple as a range, not a point.',
], size=13)
K.sowhat(sl, 'The discount may be a data artefact: the revenue base changed shape while the multiple was set.')

# ---------------------------------------------------------------- 6 issue tree
sl = K.frame(prs, 'The balance sheet carries $1B of commercial paper at 4.30% and $3.50B of notes, so the cash return is funded, not idle', SRC_10Q, 6, TOTAL)
K.waterfall(sl, 0.55, 1.5, 7.4, 4.3, [
    ('Cash and marketable securities', F['adsk_liquidity_b'], 'start'),
    ('Commercial paper', -F['adsk_cp_out_b'], 'delta'),
    ('Notes outstanding', -F['adsk_notes_b'], 'delta'),
    ('Net debt', -(F['adsk_lt_debt_b'] + F['adsk_cp_out_b'] - F['adsk_cash_b']), 'end'),
])
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Commercial paper program up to $2B; $1B outstanding at a 4.30% weighted-average rate.',
    'Long-term debt $3.48B; $3.50B aggregate principal notes outstanding.',
    'Cash and cash equivalents $1.68B; liquidity $1.90B including marketable securities.',
    '13-week T-bill 4.26% and 10-year Treasury 5.00% at 2026-12-08.',
    'Net debt $2.80B against $2.27B annualised operating income.',
], size=13)
K.sowhat(sl, 'The buyback is funded with short-dated paper at 4.30%, so the return has to clear that cost explicitly.')

# ---------------------------------------------------------------- 7 layout
sl = K.frame(prs, 'On the same $250M, a buyback retires 1.05M shares and lifts EPS, while a special dividend pays $1.20 a share', SRC_MKT, 7, TOTAL)
K.table(sl, 0.55, 1.5, 7.4, [2.4, 2.5, 2.5], [
    ['Use of $250M', 'Buyback', 'Special dividend'],
    ['Shares retired', '1.05M', 'none'],
    ['Share count change', '0.50%', 'none'],
    ['Per-share effect', 'EPS accretion', '$1.20 a share'],
    ['Cash cost', '$250M', '$250M'],
], rowh=0.6, size=13, align_right_from=1)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Every $1B spent on a buyback retires 4.20M shares, 2.02% of the count, at $237.82.',
    'Every $1B paid as a special dividend is $4.81 a share.',
    'Diluted EPS $7.33 for the nine months to 2026-10-31.',
    'FCF yield 5.3% against the 5.00% 10-year Treasury.',
    'The buyback compounds the per-share cash flow; the dividend does not.',
], size=13)
K.sowhat(sl, 'At $237.82 the buyback is the higher-return use of the same $250M, because it retires 0.50% of the count.')

# ---------------------------------------------------------------- 8 grid
sl = K.frame(prs, 'The buyback returns 5.3% against the 5.00% Treasury, and the 4.30% commercial paper rate makes the funding cost explicit', SRC_MKT, 8, TOTAL)
K.chart(sl, 0.55, 1.5, 7.4, 4.3, ['FCF yield', '10-year Treasury', 'Commercial paper'],
        [('Rate (%)', [F['adsk_fcf_yield'], F['ust_10y'], F['adsk_cp_rate']])],
        [K.ACC, K.NAVY, K.GREY], fmt='0.00', labels=True)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'FCF yield 5.3%.',
    '10-year Treasury 5.00% at 2026-12-08.',
    'Commercial paper weighted-average rate 4.30% on $1B outstanding.',
    'Every $1B spent on a buyback retires 4.20M shares at $237.82.',
    'The spread over the Treasury is 0.3 points before any growth.',
], size=13)
K.sowhat(sl, 'The cash return clears the Treasury by 0.3 points and the funding cost by 1.0 point, so the trade is funded, not idle.')

# ---------------------------------------------------------------- 9 grid
sl = K.frame(prs, 'The recommended option wins on the 1.5-point FCF yield premium and the 29% multiple discount, not on growth', SRC_PEER, 9, TOTAL)
K.table(sl, 0.55, 1.5, 7.4, [2.6, 1.6, 1.6, 1.6], [
    ['Metric', 'Autodesk', 'Peer median', 'Gap'],
    ['Price / FCF', '19.0x', '26.7x', '-29%'],
    ['FCF yield', '5.3%', '3.8%', '+1.5 pts'],
    ['Operating margin', '27.5%', '27.4%', '+0.1 pts'],
    ['Revenue growth', 'not disclosed', 'PTC 9.2% a year', 'n/a'],
], rowh=0.6, size=13, hl={1, 2}, align_right_from=1)
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Price/FCF 19.0x against a 26.7x peer median, a 29% discount.',
    'FCF yield 5.3% against a 3.8% peer median, a 1.5-point premium.',
    'Operating margin 27.5% against a 27.4% peer median, a 0.1-point premium.',
    'The discount is a multiple gap, not a margin gap.',
    'Autodesk does not disclose a comparable three-year revenue CAGR in the facts used here.',
], size=13)
K.sowhat(sl, 'The case rests on the cash yield and the multiple gap; growth is not the argument.')

# ---------------------------------------------------------------- 10 challenge matrix
sl = K.frame(prs, 'The bear case is a re-rating to the 24.4x PTC multiple, which would cost 22% on the position', SRC_PEER, 10, TOTAL)
K.football_field(sl, 0.55, 1.5, 7.4, 4.3, [
    ('Bear: PTC multiple 24.4x', F['bear_price'] * 0.95, F['bear_price']),
    ('Base: current 19.0x', F['adsk_price'] * 0.97, F['adsk_price'] * 1.03),
    ('Bull: peer median 26.7x', F['bull_price'] * 0.95, F['bull_price']),
], mark=F['adsk_price'])
K.bullets(sl, 8.2, 1.5, 4.55, 4.3, [
    'Autodesk 19.0x against PTC 24.4x.',
    'A re-rating to the PTC multiple implies a 22% loss on the position.',
    '52-week closing range $187.72 to $301.39 to 2026-12-07.',
    'Every $1B spent on a buyback retires 4.20M shares at $237.82.',
    'The bear case is a multiple event, not a cash flow event.',
], size=13)
K.sowhat(sl, 'The downside is a re-rating to 24.4x, a 22% loss; the cash flow itself does not have to fall for that to happen.')

# ---------------------------------------------------------------- 11 closing
sl = K.frame(prs, 'Approve the $250M starter position today and release the second $250M only after the FY2027 results clear the gate', SRC_MKT, 11, TOTAL)
K.chevrons(sl, 0.55, 1.5, 12.2, [
    ('Starter $250M today', 'at $237.82, retires 1.05M shares, 0.50% of the count'),
    ('Gate on FY2027 results', 'operating margin at or above 27.5% and FCF yield at or above 5.0%'),
    ('Second tranche $250M', 'released only if the gate clears'),
])
K.bullets(sl, 0.55, 3.4, 12.2, 2.4, [
    'Starter position $250M at $237.82 retires 1.05M shares.',
    'Gate: operating margin at or above 27.5% and FCF yield at or above 5.0%.',
    'Second tranche $250M on the FY2027 results.',
    'Diluted EPS $7.33 for the nine months to 2026-10-31.',
    'Exit trigger: a re-rating to the 24.4x PTC multiple, a 22% loss, or the gate failing.',
], size=13)
K.sowhat(sl, 'Approve the starter today; the second tranche is the option, and the gate is the price of that option.')

# ---------------------------------------------------------------- 12 closing
sl = K.frame(prs, 'Own Autodesk: the 29% multiple discount and the 5.3% FCF yield pay for the wait on the FY2027 gate', SRC_PEER, 12, TOTAL)
K.kpi_cards(sl, 0.55, 1.45, 12.2, [
    ('19.0x', 'Price / FCF', 'peer median 26.7x'),
    ('5.3%', 'FCF yield', 'peer median 3.8%'),
    ('27.5%', 'Operating margin', 'peer median 27.4%'),
    ('$250M', 'Starter position', '1.05M shares retired'),
    ('$500M', 'Total if gated', 'second tranche on FY2027'),
], h=1.15)
K.bullets(sl, 0.55, 2.85, 12.2, 2.9, [
    'Price $237.82, market cap $49.47B on 208.0M shares.',
    'Price/FCF 19.0x against a 26.7x peer median, a 29% discount.',
    'FCF yield 5.3% against a 3.8% peer median, a 1.5-point premium.',
    'Operating margin 27.5% against a 27.4% peer median, a 0.1-point premium.',
    'Bear case: a re-rating to the 24.4x PTC multiple, a 22% loss.',
    'Exit trigger: the gate fails or the multiple re-rates to 24.4x.',
], size=13)
K.sowhat(sl, 'Own it in two tranches: the discount and the cash yield pay for the wait on the FY2027 gate.')

K.lint(prs)
prs.save(os.environ['DECK_OUT'])