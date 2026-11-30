# The OpenHands engine against meshpool code, and long-task mechanisms (30 Nov 2026)

Model: DeepSeek V4.1 Flash on llm.meshpool.ai. Cost is estimated from the metered tokens at list prices ($0.15 in, $0.003 cached, $0.60 out per million).

## Engine: meshpool code (profile c171) against OpenHands 1.16.0

14 tasks of the v2 eval (`testkit/loop/suites/v2_eval.json`: 8 multi-file, 6 refactoring), one run each, the two engines side by side, graded by each task's own check:

    python testkit/loop/bench.py --arms profile:c171,openhands --suites v2_eval --tasks <the 14 ids> --parallel 4 --timeout 1500

| | Solved | Cost per solved task | Time per solved task | Cost for all 14 |
|---|---|---|---|---|
| meshpool code (c171) | 10 of 14 | $0.0038 | 33 s | $0.0385 |
| OpenHands | 13 of 14 | $0.0069 | 47 s | $0.0891 |

OpenHands solved 3 tasks meshpool code missed and missed none it solved (exact McNemar p = 0.25: not beyond chance at this size). It cost 1.82x as much per solved task (2.3x per task). The routing rule (at least as good on quality, at most 1.5x the cost) is not met, so Auto does not use it (`engines.openhands.route` is false in `app/defaults/routing.json`). OpenHands' one miss was the endpoint refusing a request ("The request was rejected as invalid"), counted as a miss.

| Task | meshpool code (c171) | OpenHands |
|---|---|---|
| v2-mf-config-layers | missed, 22 s, $0.0032 | solved, 41 s, $0.0067 |
| v2-mf-atomic-transfer | solved, 22 s, $0.0050 | solved, 47 s, $0.0059 |
| v2-mf-rate-limit | solved, 37 s, $0.0039 | solved, 67 s, $0.0075 |
| v2-mf-js-recipe-units | solved, 47 s, $0.0034 | solved, 66 s, $0.0076 |
| v2-mf-rename-module | solved, 40 s, $0.0053 | solved, 41 s, $0.0066 |
| v2-rf-dedupe-validation | solved, 16 s, $0.0016 | solved, 40 s, $0.0061 |
| v2-mf-i18n-plurals | solved, 29 s, $0.0029 | solved, 43 s, $0.0070 |
| v2-mf-manifest-validation | missed, 34 s, $0.0029 | solved, 38 s, $0.0065 |
| v2-mf-job-hooks | missed, 14 s, $0.0022 | missed, 45 s, $0.0050 |
| v2-rf-break-cycle | solved, 10 s, $0.0018 | solved, 24 s, $0.0045 |
| v2-rf-globals-to-instance | solved, 7 s, $0.0014 | solved, 30 s, $0.0055 |
| v2-rf-split-invoice | solved, 16 s, $0.0018 | solved, 47 s, $0.0071 |
| v2-rf-exporter-registry | solved, 20 s, $0.0020 | solved, 31 s, $0.0058 |
| v2-rf-sync-async-client | missed, 16 s, $0.0007 | solved, 51 s, $0.0074 |

## Long-task mechanisms in meshpool's own loop

**Stuck patterns** (after OpenHands' stuck detector), replayed with a scripted model (`app/tests/test_long_task_mechanisms.py`): how many of 10 looping calls really ran.

| Pattern | 0.0.24 | Now |
|---|---|---|
| The same web call, the same result | 10 | 3 |
| The same web or MCP call, failing with a different error each time | 10 | 3 |
| Two calls taking turns, the same results | 10 | 6 |
| The same shell command failing (already covered) | 3 | 3 |

**Rolling condenser** (after OpenHands' summarizing condenser), scripted with a summarizer that keeps every fact it is shown: facts from the first steps survive 6 compactions (0.0.24 lost them at the 2nd, when the previous note reached the summarizer cut to 1,200 characters), files changed since the start stay listed, and a failed summary keeps the previous one.

**One real long task** (build a 6-module package with tests and a NOTES.md, `meshpool -p`, meshpool code, the context window forced to 16,000 tokens so it compacts):

| | Done | Compactions | Time | Cost |
|---|---|---|---|---|
| 0.0.24 | all 7 steps, 19 tests pass, NOTES.md complete | 3 | 76 s | $0.029 |
| first version of this change | all 7 steps, 23 tests pass, NOTES.md complete | 7 | 156 s | $0.047 |

Both finished. The first version's notes restated the whole task under a "requirements" heading (7,043 characters against 5,121), so the small window filled faster. The prompt now says the task is kept word for word and is not to be repeated. That version could not be measured: the endpoint's team budget ran out during the run (HTTP 429, "Budget has been exceeded"), so this is not yet checked on a real task.
