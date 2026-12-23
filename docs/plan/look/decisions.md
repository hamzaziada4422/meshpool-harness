# Decisions

- 23 December, 21:00 UTC. The agents' worktrees are made by `tools/item`, on `design/<item>` branches, so `.claude/settings.local.json` is not changed. At most 8 agents at once (4 cores).
- No live key is set, so no paid call is made. Quality of real model writing is not measured; the report will say so.
- This session can publish artifacts, so the canvases are real Claude Design canvases. Only the lead publishes. They are private to the owner until the owner shares them.
- Artboards are kept in `docs/plan/look/boards/<canvas>/` as the source of what was published.
- The account has no design system yet, so the drawings use our own.
- 23 December. The owner approved, in this session, live model calls through llm.meshpool.ai up to 10 USD in total for the whole run. Only `testkit/live_run.py` may make them, one at a time, and it stops at 9.50. Every other shell keeps `swarm_env.sh` (blocked). Ledger: `live_calls.jsonl`. The first use is the "before" side of a small paired set on the code as it was at the start, so that "after" can be compared with it.
- The panel picks the direction, by the brief's rules, without waiting for the owner; the reasons go on the canvas and the owner can overrule it. The live set includes one cheap, weak model and one strong one, inside the same 10 USD.
- The "before" side of the live runs stops at 4.00 USD (not 4.50), so that the "after" side is sure to fit.
- Building order: tokens, type, icons and Arabic first, as no UX item touches them. A screen is rebuilt after its UX item has merged into swarm/integration.
- The ask set has 120 of 300 asks. A safety filter stopped its writer after two kinds, with the order not to write the stopped content again. Nobody works around that: documents, workbooks, decks and odd asks come from the swarm's own ask bank when it is merged, and the report gives the real number.
- The gateway's token counts leave out the tool list for deepseek-v4.1-flash and meshpool-max. The ledger counts the larger of the reported number and our own estimate, so the limit holds. "Fewer tokens" is claimed from our own count, not from theirs.
- Live runs show far more calls than a perfect scripted model needs: memo 18 (7), letter 12 (3), workbook 26 (7), report 45 (10). Most are the app sending the model back. Q1 to Q3 are judged on these real numbers in the "after" run.
- 21:52 UTC. Live calls stopped. Counted on the safe side (the higher of the reported input and 0.55 of the most the sent bytes can be), the "before" side has used about 5.68 USD, not the 2.43 in the ledger. "Before" is finished with what it has. "After" may use what is left under 9.50, counted the same way: the same asks, everyday ones first.
- "After" runs: one round, only once Q1, Q2 and Q3 are merged and proven on the scripted model. Only asks with a finished "before", same words, model and files, in this order: question, letter, memo, change to an existing file, workbook; report or deck only if money is left. Each run starts only if its worst case stays under 9.50. The 5.68 is lowered only by the owner's bill, never by an estimate.
