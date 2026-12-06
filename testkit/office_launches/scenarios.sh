#!/bin/bash
# The audit's scenarios: a forge deck and a sheets workbook through the engine CLI, in Mac/Windows mode (RESIDENT=0)
# and Linux mode (1). Needs a model endpoint (MESHPOOL_BASE_URL / MESHPOOL_API_KEY).
HERE=$(cd "$(dirname "$0")" && pwd)
DECK="Make a 6-slide board deck on whether Northwind Coffee should open 40 new stores in 2027, with a 5-year DCF financial model workbook behind it. Revenue 2026 is \$120M growing 12% a year, EBITDA margin 18%, capex \$1.2M per store, WACC 9%, terminal growth 2.5%."
BOOK="Build an Excel workbook: a 5-year three-statement model for a SaaS company with \$20M ARR growing 35% a year slowing 5 points a year, 78% gross margin, opex 70% of revenue falling 4 points a year. Inputs, calculations and outputs on separate sheets."
for RES in ${1:-0 1}; do
  "$HERE/measure.sh" "deck_res$RES" "$RES" -- timeout 2400 python3 -m meshpool_harness run "$DECK" --engine forge --out out
  "$HERE/measure.sh" "book_res$RES" "$RES" -- timeout 1800 python3 -m meshpool_harness run "$BOOK" --engine sheets --out out
done
