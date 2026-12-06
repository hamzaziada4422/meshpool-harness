# Owner actions

Steps only the owner can take (they need keys, money or hardware this repository's agents do not have). Newest first.
Remove an item once it is done.

## P2 remeasure: office and coding with repeats (needs bench keys, US$5 to US$10)

Why: the finished-product plan's P2 asks for office and coding numbers re-measured on today's tree, with repeats and
intervals, before README claims are strengthened and before 0.1.0. The agent that prepared this had no
`~/.meshpool-bench.env`, so nothing was run.

What to run, on a machine with Codex CLI 0.171, Pi, Hermes and LibreOffice:

```sh
testkit/remeasure_p2.sh --dry-run          # prints every command, spends nothing
testkit/remeasure_p2.sh                    # writes docs/results/<date>-remeasure/ and its REPORT.md
```

Spend estimate (DeepSeek V4.1 Flash list prices, from the last rounds' raw rows; the gateway has billed up to 2x list):

| Step | Runs | Basis | List | At 2x |
|---|---|---|---|---|
| Office-7, 7 tasks x 3, Meshpool Work and Codex | 42 | release018 o7 $0.0084/run; Codex $0.0103/run | $0.39 | $0.78 |
| Decks, 5 x 3, both arms | 30 | release018 decks018 | $0.18 | $0.36 |
| SpreadsheetBench sample, 6 x 3, both arms | 36 | release018 sb018 x1.5 | $0.24 | $0.48 |
| OfficeBench sample, 4 x 3, both arms | 24 | release018 ob018 | $0.11 | $0.22 |
| V2 eval, 52 x 2, Meshpool Code, Codex, Pi, Hermes | 416 | final22 and EVAL52 per-run cost, x2.2 for today's price table | $3.30 | $6.60 |
| DABench, 24 x 2, four agents | 192 | release016 work per-run cost, x2.2 | $0.63 | $1.26 |
| **Total** | | | **about $4.90** | **about $9.70** |

The office rows already use today's price table (in $0.33, cached $0.0066, out $1.32 per 1M); the 0.0.16 coding
rounds used one 2.2x lower, hence the factor. Each step has a hard cap in the script (they add up to US$14), inside the US$20 limit set for this work.

After the run:

1. Add the new `results.jsonl` files to `testkit/routing_evidence.json` (documents: o7, decks, sb, ob; code: code;
   data: data), then `python testkit/routing_evidence.py --write` and review the `app/defaults/routing.json` diff.
   Pi and Hermes get code and data scores only from these rows.
2. Refresh the README comparison table and `docs/BENCHMARKS.md` from `REPORT.md`, losses included.
3. Run `python -m pytest -q -p no:cacheprovider tests/test_routing_evidence.py tests/test_router.py` from `app/`.

## Research, gtm and general stay out of Auto until a suite exists

Since routing table v5 these categories have no scores (no agent was ever measured on them), so Auto uses the chat
mode's default agent and says "No benchmark yet". Measuring them needs a graded suite that does not exist yet
(research with sources, sales copy). That is a decision for the owner, not a run: building one is new work, and the
plan allows leaving the categories out of Auto instead.
