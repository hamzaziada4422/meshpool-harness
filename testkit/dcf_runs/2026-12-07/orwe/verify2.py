# sanity: actual FY2025 / LTM working capital days from reported balances
rev_fy25=26623.0; cogs_fy25=rev_fy25-3350
inv_fy25=10153.0; ar_fy25=4535.0; ap_fy25=2793.0
print('FY25 DSI %.0f  DSO %.0f  DPO %.0f'%(inv_fy25/(cogs_fy25/365),ar_fy25/(rev_fy25/365),ap_fy25/(cogs_fy25/365)))
rev_ltm=28541.0; cogs_ltm=rev_ltm-2838*4/3
inv=13178.0; ar=4813.0; ap=4384.0
print('LTM DSI %.0f  DSO %.0f  DPO %.0f'%(inv/(cogs_ltm/365),ar/(rev_ltm/365),ap/(cogs_ltm/365)))
print('LTM NWC (inv+ar-ap) %.0f'%(inv+ar-ap))
print('LTM NWC as % of revenue %.1f%%'%((inv+ar-ap)/rev_ltm*100))
