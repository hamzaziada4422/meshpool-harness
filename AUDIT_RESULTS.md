# meshpool-harness audit (2026-12-08)

Audit only. No product behavior was changed. Another agent should fix from this file.

Scope of what was executed: a Linux machine (Ubuntu, Python 3.12.3, no `python3-venv` / `ensurepip`, no PowerShell, not a Mac). The public installer was run. The CLI was run with no key and against a dead endpoint. Money functions were executed and compared with hand arithmetic and with the labs' and meshpool's published prices fetched the same day. Windows and macOS were read, not booted.

Overall verdict: a new person can install the terminal command, and the installer's checksum check works, but they cannot get a finance result without an account and a live key. There is no shadow-eval command. The default spend cap does not exist (`0` means unlimited), and a cap that is set does not stop the call that crosses it. Cache prices that the rate card does not publish are invented at 10% of input, so a fully cached call on the meshpool gateway is priced at one tenth of the published input rate. Savings versus list are omitted when they are negative and for most models on the meshpool card. Personal data (email, phone, US SSN, card number) is not removed from text that can leave the machine. The README's benchmark headline does not match `docs/COST.md`. Do not invent new benchmark results while fixing this.

## Top blockers

1. No first result without a meshpool key, and no shadow-eval that prices the prospect's own work offline (F-01, F-02).
2. Spend cap does not stop spending: default is off, a bad value turns it off, and the call that crosses a real cap is allowed (F-03).
3. Gateway cache cost is invented, and the savings line hides the cases where meshpool costs more than list (F-04, F-05).
4. Personal data is not scrubbed on the way to a model or a report (F-06).

Repro tests (they fail on purpose): `app/tests/test_audit_repro.py`. After the persona follow-up, that file is **13 failed** in 0.19s. The three added failures are F-18, F-19, and F-20.

```text
cd app && python -m pytest -q -p no:cacheprovider tests/test_audit_repro.py
# 10 failed in 0.18s on 2026-12-08
```

## Findings

| ID | Severity | Area | Title |
|---|---|---|---|
| F-01 | P0 | install, harness | Install finishes, then the user is stuck until they paste a meshpool key. Their own key is not offered. |
| F-02 | P0 | shadow-eval | There is no shadow-eval a prospect can run on their own work with nothing live. |
| F-03 | P0 | finance | The spend cap defaults to off, bad values turn it off, and the call that crosses a cap is allowed. |
| F-04 | P0 | finance | Missing cache prices are filled in as input/10 and input×1.25, including on the meshpool rate card which publishes none. |
| F-05 | P0 | finance | "Saved vs provider list" hides negative savings and is blank for most models the gateway sells. DeepSeek on the gateway costs more than DeepSeek's off-peak list. |
| F-06 | P0 | PII | Email, phone, SSN and card number survive the scrubbers. Nothing scrubs user text before a model call. |
| F-07 | P1 | finance | One cache-write price is used for every write duration. Long context and DeepSeek peak hours are not priced. |
| F-08 | P1 | finance | Reports do not say what is measured, what is estimated, and what is an invented cache rate. Sub-cent lines do not add up. |
| F-09 | P1 | install | A machine with Python 3.12 but no `ensurepip` is told it has no Python 3.10, and a private Python is downloaded. |
| F-10 | P1 | install | The Linux desktop download cannot open a native window: the bundled Python has neither GTK nor Qt bindings. |
| F-11 | P1 | Windows | `install.ps1` decides "ready" from `.meshpool-cli\meshpool.config`. The app stores the key under `%APPDATA%\meshpool`. |
| F-12 | P1 | harness | `meshpool check --live` against a dead host sleeps for up to 30 minutes. |
| F-13 | P1 | docs | The README comparison table and `docs/COST.md` disagree. The quick start is not one command to a report. |
| F-14 | P2 | install | The curl CLI and the Linux tarball keep data in different folders. |
| F-15 | P2 | Windows | Windows installer is x86_64 only, has no `MESHPOOL_SRC`, and deletes the old app tree before packages install. |
| F-16 | P2 | harness | A terminal install does not recalculate workbook formulas (no LibreOffice). |
| F-17 | P3 | docs | Some installer strings capitalize the product name. Keep it `meshpool`. |
| F-18 | P1 | finance | `claude-haiku-4-5` misses the gateway row `claude-haiku-4.5` and is billed at list. |
| F-19 | P1 | finance | A positive "saved" figure is stored when the same functions price the call above list. |
| F-20 | P1 | finance | A cap under one cent is shown as $0.00, and `record` keeps adding spend after the cap. |
| F-21 | P2 | finance | Zero prices disable a positive cap. Legacy `receipts.cost_of` rounds tiny calls to $0. |
| F-22 | P2 | harness | `meshpool check` says to pip-install faster-whisper when that package is already installed. |
| F-23 | P2 | Windows, docs | The README one-liner cannot pass `-App`, and a failed `install.ps1` still looks successful. |

## F-01 Install finishes, then the user is stuck on a key

Severity: P0. Area: install, harness.

Repro (Linux, this was run):

```sh
HOME=/tmp/mp-linux-user MESHPOOL_DIR=/tmp/mp-linux-user/.meshpool-cli \
  MESHPOOL_HOME=/tmp/mp-linux-user/data MESHPOOL_NO_SETUP=1 \
  bash -c 'curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh'
echo exit:$?
# exit 0. Log: checksum matches, "meshpool is installed. Type meshpool to set it up and start."
# Installed copy reports __version__ = "0.0.29". Release tag v0.0.29, SHA256SUMS.txt fetched.

PATH=/tmp/mp-linux-user/.local/bin:$PATH \
  MESHPOOL_HOME=/tmp/mp-fresh MESHPOOL_CONFIG=/tmp/mp-fresh/meshpool.config \
  meshpool check
# exit 1
# API key       : not set
# Ready to use  : nothing yet (run: meshpool setup)

meshpool -p "Say hello in one sentence"
# No API key. Run: meshpool login   (or add MESHPOOL_API_KEY=... to <config>)
```

`MESHPOOL_SRC=/workspace` install also exited 0 and stopped at the same sentence (`/tmp/mp-src-install.log`).

Expected: one command, then a result the user can read, with no account. Actual: the command installs and tells them to set up. Setup requires a terminal and a key.

Evidence:

- `app/meshpool_harness/agent/onboard.py` lines 363–367 build the provider list, then keep a row only when it is `meshpool`, the current provider, or `signins_on()`.
- `app/meshpool_harness/providers.py` lines 56–60: `signins_on()` is true only when `MESHPOOL_SIGNINS=1`. A new user therefore sees only "meshpool API key".
- `onboard.run` (`onboard.py` around 612–626) returns immediately when stdin is not a terminal: "meshpool setup needs a terminal."
- README line 113 says an OpenAI-compatible key works with no meshpool account. The first-run screen does not offer that choice.
- A fresh desktop config written by the app (`meshpool.config` from the Linux tarball run) contains `MESHPOOL_API_KEY=` empty and `MH_BUDGET_USD=0`.

Root cause: first-run is a key gate. The "another key" and ChatGPT choices are filtered out unless a flag is already on. There is no offline path that still produces a report.

Fix direction: on a machine with no key, `meshpool` (and the end of `install.sh`) should run the shadow-eval in F-02 and print its report. Offer "another API key" in the default setup list, not only after `MESHPOOL_SIGNINS=1`. Keep a meshpool key as a later step, not as the thing that blocks the first report.

Acceptance:

- A new Linux user, no key, non-interactive, gets a plain-language report and exit 0.
- Setup lists an OpenAI-compatible key without setting `MESHPOOL_SIGNINS`.
- `meshpool -p` with no key says what to do and does not pretend a live answer was produced.

## F-02 No shadow-eval

Severity: P0. Area: shadow-eval.

Repro:

```sh
cd /workspace/app && python3 -m meshpool_harness --help
```

The help text is a coding-agent CLI (`-p`, `acp`, `setup`, `login`, …). There is no `shadow`, `eval`, or `report` command. A search of `cli.py` subcommands and of `docs/` found no user-facing shadow-eval. The closest code is `testkit/bench3/`, which is an internal benchmark runner: it needs bench keys and spends money (`docs/BENCHMARKS.md`, `OWNER_ACTIONS.md` "P2 remeasure"). `testkit/bench3/arms.py` "shadow" is a source-tree copy for the bench, not a prospect flow.

Expected: one command prices the prospect's own work, nothing is sent live, a small cap applies if anything would be spent, personal data is scrubbed, and the report says what was measured versus estimated. Actual: the only priced output is a live model call, which cannot start without a key.

Root cause: the feature is not implemented. This is not a small bug in an existing command.

Fix direction: add `meshpool shadow [PATH]` (name it in the README quick start as the one command).

- No API key and no network.
- Input, in this order: a JSONL file of call rows (`model`, `in`, `out`, `cached`, `cache_write`, optional `cache_write_1h`), or a meshpool usage ledger directory (`usage/calls-*.jsonl`), or, if the path is omitted, the local ledger under the data folder. If there are no rows, write a report that says no usage was found and print the rate card. Do not invent a benchmark and do not fabricate the prospect's tokens.
- Run every free-text field through the scrubber in F-06 before it is written.
- Price with the rules in F-04 and F-05.
- State, in the first lines: currency USD; which figures are from provider-reported token counts; which are estimates (`est` on the ledger); which cache rates were not published; the cap, and that this run made no model call.
- Show spend, a list-price baseline, and savings as a signed USD amount (negative when the gateway costs more).
- Exit 0 when the report is written.

Acceptance: the repro in F-01 prints that report. A fixture JSONL with the rows in the finance section below produces the hand-calculated dollars, not the invented cache dollars.

## F-03 The spend cap does not stop spending

Severity: P0. Area: finance.

Repro (executed with `PYTHONPATH=app`, `MH_ENDPOINT_PRICES=0`):

```text
unset MH_BUDGET_USD
start_task(...).budget == 0.0
start_task with MH_BUDGET_USD in {not-a-number, -5, ""} -> budget 0.0
start_task(budget_usd=0.01); record claude-sonnet-5.5, 1_000_000 in + 100_000 out, base https://llm.meshpool.ai/v1
  -> cost 2.7, spent 2.7, budget 0.01, call was recorded
reserve(...) after that -> BudgetExceeded
reserve(claude-opus-5.5, request_chars=300_000, max_tokens=4096) on a fresh budget of 0.01
  -> ALLOWED (estimate already above $0.01)
reserve on budget 0 -> ALLOWED
```

`app/tests/test_audit_repro.py::test_default_spend_cap_is_one_dollar_when_unset`, `test_bad_spend_cap_does_not_turn_the_cap_off`, and `test_reserve_refuses_before_a_call_whose_estimate_exceeds_the_cap` fail the same way.

Expected: a new task stops at a small cap (this audit locks **$1.00** until the owner picks another number). A call whose estimate would pass the cap is refused before it is sent. `not-a-number` and negatives do not mean "unlimited". Actual: `0` means unlimited, invalid values become `0`, and `reserve` only looks at money already spent.

Root cause:

- `app/meshpool_harness/config.py` lines 111–112: default `"0"`, help text "0 means no limit."
- `app/meshpool_harness/core/usage.py` lines 815–821: `budget = 0.0 if parent else (_num(_setting("MH_BUDGET_USD")) or 0.0)`. `_num` rejects negatives and non-numbers as `None`, and `None or 0.0` is `0`.
- `usage.py` lines 956–974: the check is `spent + in-flight reservations >= budget` **before** adding this call's estimate. The docstring says the crossing call is allowed. A $0.01 cap recorded a $2.70 call.
- `app/tests/test_usage_wiring.py::test_a_chat_stops_after_the_call_that_crosses_the_limit` locks the "one call may cross" behavior. Update that test so an estimate that already exceeds the remaining cap is refused. A few cents of actual-over-estimate after a reservation that fit is acceptable; an unbounded crossing call is not.

Fix direction: default `MH_BUDGET_USD` to `1`. Treat blank, non-numeric, and negative as the default, not as unlimited. Explicit `0` may still mean unlimited, and the report must say "no cap". In `reserve`, refuse when `spent + in-flight + this estimate > budget`.

Acceptance: the three cap tests in `test_audit_repro.py` pass. A second call is not required to prove the cap. The first call whose estimate exceeds the cap does not run.

## F-04 Invented cache prices

Severity: P0. Area: finance.

`_mk` in `app/meshpool_harness/core/usage.py` lines 311–317 fills a missing cached price with `in/10` and a missing cache-write price with `in*1.25`. The host table in `app/defaults/prices.json` (`llm.meshpool.ai`) has no `cached` or `cache_write` on any model. The file's own note says the card has no cache prices and that a missing price is not guessed. `saved_vs_list` (lines 300–308) already refuses to claim cache savings for that reason, but `cost_of` still uses the guessed rates.

Executed vs hand calculation. Units are USD per 1M tokens. Gateway base is `https://llm.meshpool.ai/v1`. "Hand, no cache discount" bills cached and cache-write tokens at the published input rate, because that is what the card actually lists.

| Case | Hand | Code (executed) | Match |
|---|---|---|---|
| deepseek-v4.1-flash list, 1M fresh in + 1M out | (0.15+0.60) = **0.75** | 0.75, saved 0 | Yes. This is DeepSeek's off-peak cache-miss and output price. |
| same, gateway | (0.27+1.08) = **1.35** | 1.35, saved **−0.60** | In/out match the meshpool card. The user pays $0.60 more than off-peak list. |
| deepseek list, 1M in = 150k fresh + 800k cached + 50k write, 100k out | 150k×0.15 + 800k×0.003 + 50k×0.15 + 100k×0.60 = **0.0924** | 0.0924 | Yes for off-peak, using the table's write price (same as input). DeepSeek has no separate write SKU. |
| same mix, gateway, no cache discount | 150k×0.27 + 800k×0.27 + 50k×0.27 + 100k×1.08 = **0.378** | **0.186975** (cached invented 0.027, write invented 0.3375), saved −0.066 | No. Understated by $0.191. |
| gateway, 1M in all cached, 0 out | **0.27** if billed at the published input rate | **0.027** | No. Ten times too low. saved shown as −0 because cache tokens are excluded. |
| claude-sonnet-5.5 list, 1M+1M | 2+10 = **12** | 12 | Yes. Official list. |
| sonnet gateway, 1M+1M | 1.8+9 = **10.80**, save 1.20 | 10.80, saved 1.20 | Yes for fresh in/out (10% under list). |
| sonnet list, same cache mix, 5-minute write | 150k×2 + 800k×0.10 + 50k×2.50 + 100k×10 = **1.505** | 1.505 | Yes if the write is the 5-minute SKU. A 1-hour write is $4/MTok, not $2.50. |
| sonnet gateway, same mix, no cache discount | **2.70** | **1.4265** (cached 0.18, write 2.25), saved 0.13 | No. Understated by $1.27. The $0.13 "saving" is only on fresh tokens. |
| claude-haiku-4-5 list, 1M all cached | Official cache hit is 0.10, so **0.10** happens to equal in/10 | 0.10 | Accidental match for a cache hit. 1-hour write official is $2; the code uses $1.25. |
| haiku 4.5 gateway, 1M all cached | Published input 0.90 if no cache price | **0.09** | No. |
| gpt-6-luna list, 1M all cached | Official short-context cache hit $0.01 | 0.01 | Accidental match. 12-hour write is $0.25; the code uses $0.125. |
| gpt-6-luna gateway, 1M all cached | Published input 0.09 | **0.009** | No. |
| gpt-6-astra list, 1M cache write | 30-minute write $12.50; 12-hour write $25 | **12.50** | Matches 30-minute only. |
| claude-fable-5.2 list, 1M cache write | 5-minute write $10; 1-hour write $16 | **10** | Matches 5-minute only. |
| claude-fable-5 list, 1M+1M | Official 10+50 = **60** | **None** (no row) | No list price at all. |
| claude-fable-5 gateway, 1M+1M | Card 9+45 = **54** (10% under the $60 list) | 54, saved **None** | In/out match the card. The $6 saving is not reported. |
| meshpool-fast gateway, 1M+1M | 0.056+0.28 = **0.336** | 0.336, saved None | In/out match. `list: false` correctly refuses a lab comparison. Cache is still invented if present. |
| model `no-such-model`, 1M+1M | unknown | cost None, source unknown | Cost is not shown as $0. Good. Budget uses the dearest table price (`test_unknown_price_cost_none_budget_cost_conservative`). That does not help while the cap is 0. |
| gpt-6-luna, 3 in + 1 out | (3×0.10 + 1×0.50)/1e6 = **8e-7** | 8e-7, `fmt_cost` → `<$0.01` | Arithmetic matches. Display cannot be added up (F-08). |
| 1000 × (10k in + 10k out) luna vs one 10M+10M call | 1000 × 0.006 = **6** | sum 6.000000000000005, one call 6.0, dust 5e-15. Each receipt `<$0.01`, total `$6.00` | Totals match at cent display. Receipts do not. |

`_per_million({"prompt": 0.000002, "completion": 0.000008})` returns in 2.0, out 8.0. OpenRouter-style per-token fields are scaled to per 1M. The table's `in` / `out` fields are assumed to already be per 1M. Nothing in `prices.json` is per 1K. There is no unit field, so a per-1K number pasted into `in` would be treated as per 1M (1000× too low). Do not add a silent per-1K guess; reject a price object that does not say its unit, or document that `in`/`out` are per 1M and `prompt`/`completion` are per token.

Tests that currently lock the invention and must be updated, not "fixed" by weakening the new tests:

- `app/tests/test_usage_ledger.py::test_cost_math_cached_cache_write_reasoning_not_double_counted` (the second assertion expects cached = in/10 and write = in×1.25).
- `app/tests/test_usage_ledger.py::test_price_order_override_legacy_table` expects `cached == 0.3` when only `MH_PRICE_IN=3` and `MH_PRICE_OUT=9` are set.

Root cause: `_mk` always materializes cache prices. Host rows then look like real billed rates.

Fix direction: if `cached` or `cache_write` is absent, leave it absent. In `_formula` / `cost_of`, bill those tokens at the input rate and set a flag `cache_rate: "unpublished, counted at the input rate"`. Do not invent 0.1× or 1.25×. Where the lab publishes a cache price, put that number in the table explicitly (see F-07). `test_gateway_does_not_invent_a_cache_discount` must pass.

## F-05 Savings are hidden or missing

Severity: P0. Area: finance.

`app/meshpool_harness/ui/app.js` around line 3974 renders "Saved vs provider list" only when `t.saved > 0`. `app/meshpool_harness/ui/settings.js` around lines 659–666 does the same with `saved > 0`. A negative total is dropped. DeepSeek on the gateway is the worked example: saved −0.60 on a 1M/1M call, and the screen says nothing.

`list_price` reads only `prices.json` `models`, and skips `"list": false`. The host card sells many models that have no list row, so `saved_vs_list` returns None. Checked examples: `claude-fable-5` (official list $10/$50, gateway $9/$45, saving $6 per 1M/1M, reported as nothing), `gpt-5.4` (official short-context $2.50/$15, gateway $2.25/$13.50). `meshpool-fast` / `balanced` / `max` correctly have no lab list.

`saved_vs_list` also ignores cached and cache-write tokens (lines 307–308). A call that is entirely cached reports a saving of 0 even when the billed cache rate and the list cache rate differ.

Onboarding copy (`onboard.py` line 363) says the meshpool key is "below provider list prices". That is false for `deepseek-v4.1-flash` and `deepseek-v4-flash` against DeepSeek's off-peak list ($0.15/$0.60 vs gateway $0.27/$1.08, ratio 1.8). It is 10% under DeepSeek's **peak** list ($0.30/$1.20). The report never says which baseline it used.

Root cause: the UI filters to positive savings, and the list table covers only a handful of models.

Fix direction:

- Show a signed amount: "Saved $1.20 vs list" or "Cost $0.60 more than list". Name the baseline ("DeepSeek off-peak list, not peak").
- Add list rows for every gateway model whose lab publishes a price. Keep `list: false` on `meshpool-fast`, `meshpool-balanced`, and `meshpool-max`.
- Include cache tokens in the comparison only when both sides have a real cache price. Otherwise say cache was not compared.
- `test_usage_page_shows_when_the_gateway_costs_more_than_list` and `test_fable_5_list_price_is_the_published_lab_price` must pass.
- Do not change `test_saved_vs_list_only_where_the_list_price_is_known`'s assertion that the DeepSeek gateway saving is negative. That assertion is right. The bug is that the UI hides it.

## F-06 Personal data is not scrubbed

Severity: P0. Area: PII.

Executed sample:

```text
My name is Jane Doe, email jane.doe@company.com, phone +1 415 555 1212, ssn 123-45-6789, card 4242424242424242, key sk-abcdefghijklmnopqrstuvwxyz, path /home/jane/secret
```

| Function | What it is for | Result |
|---|---|---|
| `redact.redact` (`app/meshpool_harness/redact.py` lines 12–39) | Tool output and transcripts shown in the app | API key becomes `[hidden]`. Email, phone, SSN, card, and `/home/jane/secret` remain. |
| `incidents.scrub` (`incidents.py` lines 115–134) | Error log lines | Email becomes `<email>`, path becomes `<path>`, key hidden. Phone, SSN, and card remain. |
| `errtext.scrub` (`core/errtext.py` lines 51–61) | Error details | Key hidden. Email, phone, SSN, card, and path remain. |

`agent/core.py` lines 393 and 554 tell the model what to do if it sees `[redacted: phone number #1]` or `EMAIL_ADDRESS`. A search of `app/**/*.py` found no code that creates those tags. User text is not scrubbed before it is sent.

`test_personal_data_is_removed_from_text_that_can_leave_the_machine` fails on the email.

Fix direction: extend `redact.redact` (or one function it calls) so email addresses, phone numbers, US SSNs (`\d{3}-\d{2}-\d{4}`), and 13–19 digit card numbers are replaced, and so a home-directory path is replaced. Call it on user and tool text before a model request and before `meshpool shadow` writes a report. Do not leave the raw value in the ledger. Keep the existing API-key patterns. Add the phone, SSN, and card cases to `incidents.scrub` as well, since that log is the one that already tries to drop personal data.

Acceptance: the sample above contains none of those secrets after `redact()`. A shadow report written from a row that includes the sample does not contain them.

## F-07 Cache-write duration, long context, and peak hours

Severity: P1. Area: finance.

Official prices below were fetched 2026-12-08. The table matches the short-context or 5-minute column and has nowhere to put the other column. `normalize` (`usage.py` lines 179–227) sums cache-creation tokens into one `cache_write` number, so a 1-hour write is priced as a 5-minute write.

| Model | Official, fetched 2026-12-08 | What the code charges for a 1M "cache write" |
|---|---|---|
| Claude Fable 5.2 | 5-minute write $10, 1-hour write $16, cache hit $0.20, in $8, out $40. Source: https://platform.claude.com/docs/en/about-claude/pricing | $10. `test_one_hour_cache_writes_are_not_priced_as_five_minute_writes` fails. |
| Claude Sonnet 5.5 | 5-minute write $2.50, 1-hour write $4, cache hit $0.10, in $2, out $10. Same page. Also https://assets.claude.com/a04aca860a54b7323e33f449706e9b43680e1346.pdf effective 2026-11-09. | $2.50 |
| Claude Haiku 4.5 | cache hit $0.10, 5-minute write $1.25, 1-hour write $2, in $1, out $5. | Hit and 5-minute match the in/10 and in×1.25 invention. 1-hour does not. |
| GPT-6 Astra short context | cached $1, 30-minute write $12.50, 12-hour write $25, in $10, out $50. Long context in $16, out $75, cached $2. Source: https://developers.openai.com/api/docs/pricing | $12.50 (the 30-minute write). Long context is not represented. |
| GPT-6 Luna | short cached $0.01, 30-minute write $0.125, 12-hour write $0.25, in $0.10, out $0.50. Long context in $0.20. | Invention matches short cached and 30-minute write only. |
| GPT-5.4 short context | in $2.50, out $15, cached $0.25. Not in the list table. Gateway $2.25 / $13.50. | List saving not computed. |
| DeepSeek flash (`deepseek-flash`, legacy ids `deepseek-v4-flash` and the v4.1 name) | Off-peak cache hit $0.003, cache miss $0.15, out $0.60. Peak is double ($0.006 / $0.30 / $1.20). Peak hours 01:00–04:00 and 06:00–10:00 UTC, Monday–Friday, excluding Chinese public holidays. Source: https://api-docs.deepseek.com/quick_start/pricing/ | Always the off-peak miss and output. Peak is a silent 2× understatement for a direct DeepSeek key. |
| DeepSeek homepage banner | https://www.deepseek.com/en/platform/ showed V4-Flash near $0.14 / $0.28 on the same day. | Do not "correct" the table to this banner. The API docs are the billing page, and they disagree with the banner. Say so in the report. |
| meshpool card | https://meshpool.ai/pricing and https://meshpool.ai/catalogue , catalog **2026-11-12.1**, USD per 1M, retrieved 2026-12-08. deepseek-v4.1-flash $0.27 / $1.08, claude-fable-5 $9 / $45, sonnet 5.5 $1.80 / $9, haiku 4.5 $0.90 / $4.50, gpt-6-luna $0.09 / $0.45, gpt-6-astra $9 / $45, meshpool-fast $0.056 / $0.28. The card says no cache prices. | Host `in`/`out` in `prices.json` match this card for the models checked. Cache handling does not (F-04). |

Claude Fable 5 (not 5.2) official list is $10 in, $1 cache hit, $12.50 5-minute write, $20 1-hour write, $50 out. The models table has Fable 5.2 ($8/$0.20/$10/$40) and does not have Fable 5. The gateway card has Fable 5 and Fable 5.1 at $9/$45, not Fable 5.2.

Fix direction: store `cache_hit`, `cache_write_5m` (or 30m for OpenAI), and `cache_write_1h` (or 12h) as separate published numbers. Plumb the provider's usage fields through `normalize` without summing unlike durations. If the provider does not say which duration it was, bill at the higher published write price and say that. For DeepSeek direct (not the meshpool host), apply peak vs off-peak from the request timestamp, or label the figure "off-peak list; peak is 2×; this run did not check the hour."

Acceptance: `test_one_hour_cache_writes_are_not_priced_as_five_minute_writes` passes (`cache_write_1h` ≈ 16 on `claude-fable-5.2`). A report that uses off-peak DeepSeek prices says "off-peak".

## F-08 Reports do not say what the number is

Severity: P1. Area: finance.

- `record` sets `est: true` when usage was not reported and tokens were guessed as characters/3 (`usage.py` `estimate`, lines 230–234). The Usage page (`app.js` around 3975) says those calls' tokens "are estimated." The dollar total on the same card still adds that estimated cost with no word that the dollars are estimated.
- Invented cache rates (F-04) are not flagged. They look measured.
- `fmt_cost` (`receipts.py` lines 108–110) and `fmtCost` (`app.js` line 47) print `<$0.01` for any positive amount under a cent, otherwise two decimal places. One thousand luna calls of 10k/10k tokens are each `<$0.01` and together `$6.00`. A buyer cannot add the lines and reach the total.
- The spend page can also show "on the key" from `X-Litellm-Key-Spend` (`usage.py` lines 558–604). That header is a running key total, can move backwards, and is not the price of the call. The line does not say that.
- Currency is USD everywhere in the table. The UI prints `$` and does not say USD. There is no FX conversion. State "USD" on the report.

Fix direction: each money figure in the shadow report and on the Usage page gets one of: measured (provider token counts × a published rate), estimated (character-count tokens), or unpublished cache rate counted at the input rate. Print sub-cent totals with two more digits when the total itself is under $0.01, and do not expect a reader to add `<$0.01` lines. Label the key-header figure "gateway running total, not this call."

Acceptance: a report built from one estimated call and one measured call uses those two words. A $6 total is not described as the sum of `<$0.01` lines without the actual total beside it.

## F-09 Python is "missing" when ensurepip is missing

Severity: P1. Area: install.

`install.sh` `find_python` (lines 70–79) accepts a Python only if `import venv, ensurepip` works. On this machine `python3` is 3.12.3 and `import ensurepip` raises `ModuleNotFoundError`. The installer printed "Downloading Python (your computer does not have 3.10 or later)" and unpacked CPython 3.12.7 into `~/.meshpool-cli`. The install then succeeded. The message is false. A network that blocks the astral-sh Python tarball cannot install even though Python 3.12 is present. `install.ps1` does not use `ensurepip`; it only checks `venv`.

Fix direction: if `venv` imports and the version is ≥ 3.10, use that Python. If `ensurepip` is missing, say so in one sentence and either install `pip` another way or download the private Python, without claiming Python itself is absent.

Acceptance: on Ubuntu with `python3` 3.12 and no `python3-venv`, the log does not say the computer lacks Python 3.10. Install still completes.

## F-10 Linux desktop window

Severity: P1. Area: install.

The v0.0.29 Linux tarball was unpacked and its `install.sh` printed "Meshpool is set up." Launching it wrote `app.log`:

```text
[pywebview] GTK cannot be loaded
ModuleNotFoundError: No module named 'gi'
[pywebview] QT cannot be loaded
ModuleNotFoundError: No module named 'qtpy'
Native window failed (...); using a browser window.
```

Those imports failed inside the **bundled** Python (`.../Meshpool/python/lib/python3.12/site-packages/webview/...`), so this is not "the VM forgot to apt-get gi". Every user of this tarball hits the fallback. Chromium was started at `http://127.0.0.1:8765/`. Several minutes later that server process was gone and the port was closed while the browser process remained. There was no traceback after the fallback line, so treat the exit itself as unverified (a test process may have stopped the server). The missing native window is verified.

Fix direction: ship a window library that imports in the bundled interpreter, or document the browser fallback and keep the server alive until the user quits. Do not require a system `python3-gi`.

Acceptance: on a clean Linux x86_64, the published tarball opens a window that loads the UI, and the process is still listening after the window is up.

## F-11 Windows "ready" looks at the wrong file

Severity: P1. Area: Windows. Not executed: `pwsh` and `powershell` are not installed here. This is from reading `install.ps1`.

`install.ps1` lines 274–275 set `$Config` to `$Dir\meshpool.config` (`%USERPROFILE%\.meshpool-cli\meshpool.config`) and `Ready` searches that file for a key. The cmd shim (lines 254–255) sets `PYTHONPATH` and does not set `MESHPOOL_HOME`. `config.user_home_default` (`config.py` lines 277–279) on Windows is `%APPDATA%\meshpool` (or `Meshpool` if that folder already exists). Setup writes the key there. `Ready` does not look there, so the installer still says "Type meshpool to set it up" after a successful setup.

The checksum function (lines 59–67) and the latest-tag check (lines 71–88) match the Linux installer. The `-App` path is documented as a scriptblock because `irm | iex` does not forward arguments. That part matches `docs/SETUP.md`.

Fix direction: point `Ready` at the same path as `config.home()` / `config_path()`, including `%APPDATA%\meshpool\meshpool.config`.

Acceptance: a static test or a comment-free reading of both paths shows one path. After a simulated setup that writes only the AppData file, `Ready` is true.

## F-12 A dead endpoint sleeps for up to 30 minutes

Severity: P1. Area: harness.

```sh
MESHPOOL_API_KEY=sk-audit-not-real MESHPOOL_BASE_URL=http://127.0.0.1:1 \
  python3 -m meshpool_harness check --live
```

Connecting to `127.0.0.1:1` with a 3 second socket timeout returns `ConnectionRefusedError` in 0.001s. The check process was still in `hrtimer_nanosleep` after 10 minutes, and its stdout had not produced a "Live test FAILED" line. `gateway._recover_budget_s` (`core/gateway.py` lines 642–645) is `(MH_RECOVER_MIN or 30) * 60` seconds. `cli.ping` calls `led.chat(..., timeout=60, retries=1)` with `side` left false, so `GW.call` uses that 30 minute budget (`gateway.py` lines 649–664).

Expected: a refused connection prints a plain failure in a few seconds and exits non-zero. Actual: the process sleeps. Setting `MH_RECOVER_MIN=0.05` made the same command exit 1 in 3 seconds with "Couldn't reach 127.0.0.1:1". Setting `MH_RECOVER_MIN=0` does not turn the wait off, because `os.environ.get("MH_RECOVER_MIN") or 30` treats `0` as missing (`gateway.py` line 644).

Fix direction: `check --live` is a probe. Pass `side=True` or `recover_s=0` so a down endpoint fails immediately. Apply the same to the first-run key check so setup does not sit for half an hour on a typo in the URL.

Acceptance: `check --live` against `http://127.0.0.1:1` prints a failure and exits within 10 seconds.

## F-13 Docs do not match the product a buyer just ran

Severity: P1. Area: docs.

Do not invent a new 326-of-357 style result. The disagreement already in the tree:

- README lines 21 and 87–98, and `docs/RELEASE_HISTORY.md` around line 77: 326 vs 322 of 357, cost per solved task 0.51x–0.94x, Office-7 **42 vs 41 of 42 at 0.94x**.
- `docs/COST.md` lines 91–98: a later office route, Office-7 **41/42 vs 41/42 at 0.89x**, and the 0.0.16 row restated as 42/42 at 0.94x. The same file says the gateway bills about 2× list for this model and that the ratios do not depend on the price level.
- The arithmetic of the README table adds up (326 and 322 and 357). That does not make it the current measurement. A buyer who opens both pages cannot tell which number to trust.

Other doc mismatches:

- README "Start here" and the install block do not mention a no-key report. `docs/SETUP.md` is a signed-app walkthrough (DMG, SmartScreen), then a key.
- README line 113 and onboarding disagree about bringing your own key (F-01).
- `docs/dev/FLAGS.md` and `config.py` document `MH_BUDGET_USD` default `0` as no limit. After F-03 the docs must say the default is $1 (or the owner's number) and that explicit `0` means no cap.
- `docs/COST.md` prices ($0.15 / $0.003 / $0.60 per 1M) match the off-peak DeepSeek API docs and the list rows. They do not match the meshpool card ($0.27 / $1.08) and they do not mention peak. Say that next to any dollar figure that uses the list.
- Linux `docs/SETUP.md` says data stays in `~/.config/meshpool`. That is the tarball launcher only (F-14).

Fix direction: make the quick start three lines or fewer: install command, `meshpool` (or `meshpool shadow`), what the report is. Point the comparison section at one page, quote that page's caveats (one model, public samples, losses), and delete or mark stale the numbers that the other page replaced. Do not add a new score.

Acceptance: a person who only reads the README can finish install and produce the shadow report without opening `docs/SETUP.md`. The README no longer states two different Office-7 results.

## F-14 Two data folders on Linux

Severity: P2. Area: install.

The curl installer's shim does not set `MESHPOOL_HOME`. `config.user_home_default` uses `$XDG_DATA_HOME/meshpool` or `~/.local/share/meshpool` (`config.py` lines 272–280). The Linux tarball launcher (`meshpool` in the unpacked app, line 9) sets `MESHPOOL_HOME` to `$XDG_CONFIG_HOME/meshpool` or `~/.config/meshpool`. The same person can install both and have two keys and two ledgers. `install.sh` inside the tarball says uninstall keeps `~/.config/meshpool`, which matches the tarball and not the curl CLI.

Fix direction: one path. Prefer the path `config.user_home_default` already uses, and set it in both launchers. Mention that one path in the README.

## F-15 Windows installer limits

Severity: P2. Area: Windows. Static review only.

- Private Python URL and checksum (lines 26–27) are `x86_64-pc-windows-msvc` only. An ARM Windows PC cannot use that fallback. `install.sh` has arm64 and x86_64 macOS and Linux sums.
- No `MESHPOOL_SRC`. The Linux script can install from a local checkout. The Windows script cannot.
- Lines 224–225 delete `$Dir\app` before pip (lines 245–247). A failed pip leaves no previous app. Linux swaps `app.new` into place before pip too (`install.sh` lines 328–336), so a failed pip leaves a tree whose packages are missing. Both should keep the old tree until pip exits 0.

## F-16 Terminal install does not check formulas

Severity: P2. Area: harness.

`meshpool check` on the curl install printed: LibreOffice is not included, workbook formulas are not recalculated, decks are not rendered. The desktop tarball is supposed to carry LibreOffice. A finance user who followed the README's curl command and asks for a checked spreadsheet does not get a recalculated workbook. The check text is honest. The README quick start is not: it presents curl as the way in, then describes checked formulas as what the product does.

Fix direction: the shadow report and the terminal help should say "formulas were not recalculated" unless LibreOffice ran. Do not describe an unchecked total as checked.

## F-17 Capitalization

Severity: P3. Area: docs.

The product name is `meshpool`. The tarball installer prints "Meshpool is set up." Some comments in `config.py` say "Meshpool". User-visible strings should be lowercase `meshpool`.

## F-18 Hyphen and dot model ids are different prices

Severity: P1. Area: finance.

Executed:

```text
price_for("claude-haiku-4-5", https://llm.meshpool.ai/v1) -> in 1.0, out 5.0, cost of 1M+1M = $6.00
price_for("claude-haiku-4.5", same host)                -> in 0.9, out 4.5, cost of 1M+1M = $5.40
```

The host table key is `claude-haiku-4.5` (`prices.json` around line 49). The hyphen id is only in the lab list (`prices.json` around line 12, $1 / $5). `price_for` does not treat `-` and `.` as the same model, so a gateway call under the hyphen id is billed at list, $0.60 more per 1M/1M, and any saving versus list is zero because both sides are the list row.

Root cause: model-id matching is exact after lowercasing. The card and the labs spell the same model both ways (`claude-haiku-4-5` and `claude-haiku-4.5`, and the same pattern on other Claude ids that do have both rows).

Fix direction: when matching, treat a single `-` before a version digit as equivalent to `.` (and the reverse), and prefer the host row when `base` is the meshpool gateway. `test_hyphen_and_dot_model_ids_use_the_same_gateway_price` must pass. Check the other hyphen/dot pairs in `prices.json` the same way (Fable, Opus, Sonnet, Haiku).

## F-19 Savings can be positive while the bill is higher than list

Severity: P1. Area: finance. This is the cache-shaped case of F-05, with numbers.

Executed for `claude-sonnet-5.5`, 1,000,000 input tokens all cached, 50,000 output, base `https://llm.meshpool.ai/v1`:

| | USD |
|---|---|
| List bill (published cache hit $0.10, output $10) | 0.60 |
| Host bill (`cost_of`, invented cache $0.18, output $9) | 0.63 |
| `saved_vs_list` | **+0.05** |

The host bill is $0.03 **above** list. The stored saving is $0.05 because line 307 of `usage.py` ignores cached tokens and only compares the 50,000 output tokens at $10 vs $9. `test_audit023_core.py` line 186 locks a smaller version of this: 1,000 cached input and 10 output must save `+1e-5`. That assertion matches today's formula and disagrees with list-minus-host. Update it. Do not keep it.

`test_savings_are_not_positive_when_the_host_bill_is_higher` fails today (`saved` is 0.05).

Fix direction: `saved` is list cost minus host cost using the same token buckets and only published rates. If either side has no cache rate, do not emit a positive saving for that call. After F-04, recompute this row: both sides should count cached tokens at a real rate, and the sign should match list minus host.

## F-20 The cap message says $0.00, and record() ignores the cap

Severity: P1. Area: finance.

Executed:

```text
str(BudgetExceeded("t", 0.001, 12.0))
-> Spending limit reached: this task has used $12.00 of its $0.00 limit (Settings, Spending limit per task).
```

`BudgetExceeded.__str__` (`usage.py` lines 135–137) uses `.2f`. A cap of $0.001 prints as $0.00. A task started at `budget_usd=0.001` then `record` of a large unknown-price call stored `budget_cost` 12 and did not raise. A second `record` was appended and spent went to 24. `record` is written to never raise (`usage.py` around 1046–1050). The next `reserve` does raise, so a chat that reserves first will stop. Anything that only calls `record` will not.

`test_small_cap_is_not_printed_as_zero_dollars` fails today.

Fix direction: format the limit with enough digits that a sub-cent cap is not $0.00 (four decimal places, or the shortest form that round-trips). After a task is over budget, `record` may still store the call that already happened, and it must not accept another call's cost. The message and `test_small_cap_is_not_printed_as_zero_dollars` must show the real $0.001.

## F-21 Zero prices and the legacy receipt pricer

Severity: P2. Area: finance.

`MH_PRICE_IN=0` and `MH_PRICE_OUT=0` produced a price of `{in: 0, out: 0}`. A huge `record` against `budget_usd=0.001` had `budget_cost` 0, so `reserve` was allowed. A zero rate is a published rate of nothing, which disables the cap. Reject zero the same way negatives are rejected, and fall back to the default cap prices.

`receipts.cost_of` (`receipts.py` line 50) rounds each call to 4 decimal dollars. One thousand calls of 3 input and 1 output tokens each round to $0.0000 and sum to $0. One call with 3,000 input and 1,000 output rounds to $0.0008. The ledger sum of those thousand calls is $0.0008. Do not use the 4-decimal receipt pricer for a total. The live ledger path is the one the report should use.

## F-22 Speech check names the wrong fix

Severity: P2. Area: harness.

After the curl install, `faster-whisper` 1.2.1 is in the venv. `meshpool check` still says speech-to-text is missing and tells the user to `pip install faster-whisper`. The missing piece is the model weights (`MESHPOOL_WHISPER_MODEL`), not the package. On system Python, where the package really is absent, the same sentence is right. Say which of the two is missing.

## F-23 Windows command shape and a failed install that looks fine

Severity: P2. Area: Windows, docs. Not executed (no PowerShell). From reading `install.ps1`.

- README lines 55–56 are `irm ... | iex`. That invocation does not forward `-App`. `docs/SETUP.md` uses the scriptblock form so `-App` installs the desktop app. A person who follows the README on Windows gets the terminal CLI. The script header says this. The README does not.
- The `catch` sets `LASTEXITCODE` to 1 and then the scriptblock ends normally (`install.ps1` around 288–292), so PowerShell `$?` stays true after a failed install.

Fix direction: point the README Windows line at the same command `docs/SETUP.md` uses, and `exit 1` from the scriptblock on failure.

## What each persona did

### Linux, README only

1. Read the Install section and `docs/SETUP.md` Linux section.
2. Ran the documented `curl | sh` with a throwaway `HOME`. Exit 0. The script verified `Meshpool-src.tar.gz` against `SHA256SUMS.txt` for tag `v0.0.29`, installed packages, and said to type `meshpool` to set up.
3. It also claimed Python 3.10 was missing (F-09) even though Python 3.12.3 was on `PATH`.
4. `meshpool check` with no key: not ready, exit 1. With no terminal, `meshpool -p "Say hello in one sentence"` exits 1 and names the missing key. On a terminal, both `meshpool` and `meshpool -p` sit on "Paste your API key" and do not answer (left running 30 seconds, then killed, exit 124). The chooser never appears: `provider_step` keeps only the meshpool key. The desktop first screen is different: `app.js` `onbProviders` (around line 4033) always keeps `custom`, so the app does offer "Another API key" and the terminal does not.
5. Unpacked the Linux desktop tarball (about 1.2 GB, exit 0). Its installer said it was set up. The app log showed the native window failure (F-10). With a display, Chromium opened an `--app` window titled like the localhost address, not meshpool. The written config had an empty key and `MH_BUDGET_USD=0`. `meshpool check` on that install reported LibreOffice as present, and still exited 1 for the missing key. Speech-to-text on the curl install asked for a pip install of a package that was already there (F-22).
6. No report was produced.

After the fix: the same curl command, then one Enter or a non-interactive `meshpool`, prints the shadow report. No key. Cap stated. No live call.

### macOS, README only

Not executed. This environment is Linux. Static reading of `install.sh`: `--app` requires Darwin and `hdiutil`, picks `Meshpool.dmg` or `Meshpool-Intel.dmg`, checks `SHA256SUMS.txt`, and copies into `/Applications` or `~/Applications`. `find_python` skips `/usr/bin/python3` when Xcode Command Line Tools are missing (lines 73–74), which is right. Private Python checksums exist for `arm64` and `x86_64`. Settings path matches `~/Library/Application Support/meshpool`. The same key gate (F-01) and the same default cap (F-03) apply because they are Python, not shell. A Mac still needs a real launch before anyone claims the dmg opens (see owner item B in `OWNER_ACTIONS.md`).

### Windows, install.ps1

Not executed. No PowerShell. Read the whole script. Checksums and the latest-tag lookup match Linux. F-11, F-15, F-23, and the shared key gate and cap bugs apply. The `-App` example in the script header matches `docs/SETUP.md` and does not match the README one-liner.

### Finance / FinOps

Compared every case in the F-04 table by running `cost_of`, `price_for`, and `saved_vs_list`, and by adding the published per-1M rates by hand. In/out rates for models that are in the table match the sources dated above. Cache rates on the gateway do not. The cap does not enforce (F-03). The Usage page would have shown the Sonnet gateway's $1.20 saving and hidden the DeepSeek gateway's −$0.60. No non-USD currency exists in the table.

After the fix: the same inputs produce the "Hand, no cache discount" column for gateway cache, a signed saving, a $1 default cap that refuses the oversized estimate, and the words measured / estimated / unpublished on the report. `tests/test_audit_repro.py` passes. The older tests named in F-04 are updated to the new contract, not left expecting input/10.

### Engineer, harness and testkit

`python3 -m meshpool_harness check` from `app/` works without the full desktop bundle and lists missing LibreOffice, pandoc, and speech. `pytest` is not installed on the system Python. With dependencies on `PYTHONPATH`, `tests/test_usage_ledger.py`, `tests/test_audit023_core.py`, and `tests/test_usage_wiring.py` were **75 passed, 0 failed**. Those passes lock today's bugs (invented cache rate, crossing call, the positive cache "saving" at `test_audit023_core.py` line 186). `testkit/loop/small_offline.py` exited 0 in about 2 seconds with `BUDGETS OK` and printed list-price dollars for a scripted 6-step task (`code` and `work` $0.0012, `chat` $0.0007, `data` $0.0008) against a local fake server. That is an engineer bench, not a prospect report, and it does not scrub personal data. `testkit/bench3` was not run. There is still no user-facing shadow command (F-02). The curl venv ran `tests/test_audit_repro.py`: 10 failed, as intended, before F-18 through F-20 were added.

After the fix: `pytest tests/test_audit_repro.py` passes, and `meshpool shadow` on a fixture JSONL in `testkit/` prints the hand totals without a key.

### Adversarial

| Input | Result |
|---|---|
| No key, `check` and `-p` | Clear text, non-zero. No traceback. |
| Empty prompt, missing file | Clear text. |
| `MH_BUDGET_USD` `not-a-number`, `-5`, empty | Cap becomes 0. Unlimited. F-03. |
| Budget $0.01 then a $2.70 call | Call recorded. Next `reserve` stops. F-03. |
| Estimate already over a fresh $0.01 cap | `reserve` allows it. F-03. |
| `http://127.0.0.1:1` with `check --live` | Still sleeping after 10 minutes. With `MH_RECOVER_MIN=0.05`, the same command exited 1 in 3 seconds and printed "Couldn't reach 127.0.0.1:1". `MH_RECOVER_MIN=0` cannot turn the wait off (`0 or 30` is 30). F-12. |
| PII sample through `redact`, `incidents.scrub`, `errtext.scrub`, `assistant.scrub`, `support_api.redact` | Phone, SSN, and card survive all of them. Email survives `redact`, `errtext`, and the support-report scrub. F-06. |
| Unknown model | Cost `None`, not $0. Cap uses the dearest table price. Good. |
| `MH_PRICE_IN=0` and `MH_PRICE_OUT=0` | Cost 0, so a $0.001 cap does not stop. F-21. |
| `MH_PRICE_IN` without `MH_PRICE_OUT`, bad `MH_PRICES` JSON | Ignored. Falls through to the table or to unknown. No traceback. |
| Cap $0.001 then two `record` calls | Message says "$0.00 limit". Second record is stored. F-20. |

## Recommended fix order

1. F-02 and F-01, so a new user gets a real report with no key. Wire the quick start (F-13) to that command in the same change.
2. F-03 and F-20, so the cap refuses before the call, the message shows a sub-cent cap, and `record` does not keep adding spend. Default $1.
3. F-04, F-05, F-18, and F-19, so the report's dollars match the hand column, hyphen and dot ids share a price, and a saving cannot be positive when the bill is above list. Update the old tests that lock input/10 and `test_audit023_core.py` line 186.
4. F-06, and call the scrubber from the shadow report and from the model path.
5. F-07 and F-08, so durations, peak, and the words measured/estimated are in the same report.
6. F-12, so a bad URL fails in seconds. `MH_RECOVER_MIN=0` must mean no wait, not 30 minutes (`gateway.py` line 644, `or 30`).
7. F-09, F-10, F-11, F-14, F-15.
8. F-16, F-17, F-21, F-22, and F-23.

## Owner-only

Code cannot do these. They are not reasons to skip the fixes above.

1. Confirm the default cap. This audit locks **$1.00 per task** in `test_audit_repro.py`. Say if it should be a different number. Explicit `0` stays "no cap" only if you want that escape hatch.
2. Confirm how the gateway bills cache tokens. The public card (catalog 2026-11-12.1) has no cache price. Until you publish one, the harness should count cache tokens at the published input rate and say so. Do not leave the 10% invention in place.
3. Confirm DeepSeek peak. The harness uses off-peak list ($0.15 / $0.003 / $0.60). Peak is 2×. The meshpool card ($0.27 / $1.08) is 1.8× off-peak and 10% under peak. The report must name the baseline. Whether the card should change is a gateway decision (`OWNER_ACTIONS.md` items 9–11), not a silent edit to historical benchmark ratios.
4. Shadow-eval input. The fix above accepts a JSONL of token counts or an existing local ledger, and refuses to invent tokens. If you want a different input (for example a prospect's provider invoice CSV), say so. Do not block the JSONL path on that decision.
5. Do not refresh the README scoreboard (326 of 357, the 0.51x–0.94x band) until `testkit/remeasure_p2.sh` has been run with bench keys, as `OWNER_ACTIONS.md` already says. This audit did not run it and did not check the raw rows.
6. Still yours, unchanged by this audit: Apple and Windows signing (items 1–6), the arm64 Mac launch (item B), `security@meshpool.ai` and private vulnerability reporting (items 7–8), gateway caching and sign-in endpoints (items 9–12), Intune / privacy / terms URLs (items 13–14), Arabic review (item 16), branch protection (item 17), download filename case (item 19), and the think-cell slide-library questions. No secrets were changed and no release was published.
