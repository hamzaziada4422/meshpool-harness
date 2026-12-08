# meshpool-harness audit (8 December 2026)

Audited tree: `eac0560eee77611d05edd23f9d5c2873b1299530` (version `0.0.29` from `app/meshpool_harness/__init__.py`).
No product code was changed. Failing repros are in `testkit/audit_repro/test_finance_repro.py`. Paid benchmarks in the README were not re-run. Do not treat those README numbers as confirmed by this audit.

This report is the whole brief. A coding agent can fix from it without the chat that produced it.

## 1. Summary

**Verdict: not ready for a real user.** The install can finish, and a one-shot against a local mock does return a reply and a cost. The product a new user actually gets is not the product this release is supposed to be, and the finance numbers a buyer would trust are wrong or hidden on the default path.

The bar used here, from the owner: one command and one Enter, no account, a default spending cap of about $5, automatic personal-data scrubbing, plain-language guides. meshpool (always lowercase) is an AI spend-governance and inference-routing product. This repo is its coding-agent harness plus a shadow-eval that runs on a prospect's own work with nothing live at stake. Finance (cost, spend, savings, pricing, budgets, caps, cost per task, billing, reports) is the top priority.

What a new user gets today:

- The documented command installs a terminal agent that will not run a turn until an API key is pasted. There is no shadow-eval command anywhere in the repo.
- The default cap is off (`MH_BUDGET_USD=0`). When a cap is set, the call that crosses it is allowed, and an independent review (`/grade`) gets a second full cap.
- The default model on the default endpoint (`deepseek-v4.1-flash` at `https://llm.meshpool.ai/v1`) is priced at the meshpool rate card, which is 1.8 times DeepSeek's current off-peak list. Savings versus list are negative. The usage page hides that loss.
- The rate card has no cache prices. The ledger invents them (10% of input for a cache read, 1.25 times input for a cache write). Most of a coding turn's tokens are cached, so most of the displayed bill is an invented rate, and the savings figure ignores cache tokens entirely.
- Personal data (email, phone, SSN, card number) is not scrubbed from text the user sees or from what the model is sent. Secret shapes are scrubbed in the UI only.

### Top blockers

| ID | Why it blocks the release |
|---|---|
| F01 | No keyless, one-Enter, capped shadow-eval. A new user cannot get value without an account and a key. |
| F02 | Default-model "savings" are a loss, and the report hides the loss. |
| F03 | Cache prices on the meshpool host are invented. Cached calls, the common case, are mis-priced, and savings do not include them. |
| F04 | The spend cap does not stop spending at the limit. |
| F05 | Personal data is not scrubbed. |

## 2. Findings

| ID | Severity | Area | Title |
|---|---|---|---|
| F01 | P0 | First run | No shadow-eval and no keyless start; default cap is off |
| F02 | P0 | Finance | Default model costs more than list, and the savings line hides the loss |
| F03 | P0 | Finance | Host cache prices are invented; savings ignore cache tokens |
| F04 | P1 | Finance | Cap allows the crossing call, defaults to off, and grading gets a second cap |
| F05 | P1 | Privacy | Emails, phones, SSNs and card numbers are not scrubbed |
| F06 | P1 | Windows install | Installer looks for the key in the wrong file, and `irm \| iex` drops `-App` |
| F07 | P1 | Linux and macOS install | README omits the Linux app steps; the installer mis-reports a missing Python |
| F08 | P1 | Network | `meshpool check --live` can sit for up to 30 minutes on a dead endpoint |
| F09 | P2 | Finance | Price table misses DeepSeek peak, Haiku 5.5 long context, and 1-hour cache writes |
| F10 | P2 | Finance | Sub-cent receipts show `<$0.01`, so the figure cannot be checked |
| F11 | P2 | Install | CLI and desktop app keep different data folders; the CLI has no LibreOffice |

## 3. Findings in detail

### F01. No shadow-eval and no keyless start

**Severity:** P0. **Area:** First run.

**Repro**

```sh
# after the terminal install in F07, with a clean home and no key
meshpool -p "say hi" --auto
echo exit:$?
rg -n "shadow-eval|shadow_eval" --glob '!testkit/dcf_runs/**' --glob '!**/transcript.json'
```

**Expected:** One command, then one Enter, with no account and no API key, runs a shadow evaluation on the user's own work, spends nothing live (or stops at about $5), scrubs personal data, and prints a plain result.

**Actual:** Exit 1. stderr: `No API key. Run: meshpool login   (or add MESHPOOL_API_KEY=... to <home>/.local/share/meshpool/meshpool.config)`. A search of product code and docs finds no shadow-eval flow. The nearest things are unrelated: a Pi source copy in `testkit/bench3/arms.py`, a "shadow DCF" sheet in the finance workbooks, and benchmark runners (`testkit/realworld/run.py`, `testkit/bench3/run.py`) whose default upstream is `https://llm.meshpool.ai/v1`.

`meshpool check` on a fresh home prints `API key: not set`, `Ready to use: nothing yet (run: meshpool setup)`, and exits 1. `meshpool route` does run without a key (it only classifies the sentence). That is not a result the user asked for.

The seeded settings file is `app/defaults/meshpool.config`:

```
MESHPOOL_BASE_URL=https://llm.meshpool.ai/v1
MH_MODEL=deepseek-v4.1-flash
MH_BUDGET_USD=0
```

`0` means the cap is off (`app/meshpool_harness/config.py` around the `MH_BUDGET_USD` field, and `core/usage.py` `start_task`).

**Evidence:** `app/meshpool_harness/cli.py` `_run_request` exits when `_endpoint_ready()` is false. `app/meshpool_harness/agent/onboard.py` `key_step` does not continue with an empty key. README line 47 tells the user to paste a meshpool API key. README lines 112–113 say "No" to "Do I need a meshpool account?" which is only true if the user brings some other key. `docs/SETUP.md` section 4 is the same key screen.

**Root cause:** The shipped product is a keyed coding agent. The shadow-eval, the keyless start, and the default $5 cap were not built. This is not a hypothesis.

**Fix direction:** Add the promised entry point (one command, one confirmation, no key) that evaluates the user's files locally or against a mock, with `MH_BUDGET_USD` defaulting to about 5, personal-data scrubbing on (F05), and a plain report of what it checked and what it would have spent. Until that exists, the README must not imply a new user can start without a key. Do not point a first run at the live gateway.

**Acceptance:** A clean Linux user runs the documented command, presses Enter once, and gets a finished plain-language result with no API key in the environment or the settings file. The run's spend stays inside the default cap. `test_default_task_budget_is_about_five_dollars` passes.

### F02. Default model costs more than list, and the loss is hidden

**Severity:** P0. **Area:** Finance.

**Repro**

```sh
cd app
python3 - << 'PY'
from meshpool_harness.core import usage as U
M, GW = "deepseek-v4.1-flash", "https://llm.meshpool.ai/v1"
norm = {"in": 1_000_000, "cached": 0, "cache_write": 0, "out": 200_000}
print("host price", U.price_for(M, GW))
print("list price", U.price_for(M, ""))
print("host cost", U.cost_of(M, norm, GW))
print("list cost", U.cost_of(M, norm, ""))
print("saved", U.saved_vs_list(M, norm, GW))
PY
```

**Expected:** For the default model, during off-peak hours, a buyer comparing meshpool with DeepSeek's own list sees a discount (the meshpool site says about 10% off), or the report says clearly that this route costs more and by how much. The usage page shows that signed amount.

**Actual** (this run, 8 December 2026, 14:34 UTC, which is off-peak; see the finance section):

| | USD |
|---|---|
| Tool host cost | 0.486 |
| Tool list cost | 0.270 |
| Tool `saved_vs_list` | −0.216 (−80% versus list) |

`app/meshpool_harness/ui/settings.js:666` builds the savings sentence only when `saved > 0` (`id="spSaved"`). `app/meshpool_harness/ui/app.js:3974` does the same for the "Saved vs provider list" stat (`t.saved > 0`). A negative total is omitted. The page still shows a cost, with no word that the calls cost more than list.

**Evidence:** `app/defaults/prices.json` model `deepseek-v4.1-flash` is `in: 0.15`, `out: 0.6`. Host `llm.meshpool.ai` for the same id is `in: 0.27`, `out: 1.08`. `core/usage.py` `price_for` prefers the host row. `saved_vs_list` (`core/usage.py:300-308`) is `(fresh * (list_in - billed_in) + out * (list_out - billed_out)) / 1e6`. Gates: `settings.js:666`, `app.js:3974`.

**Root cause:** Two layers.

1. The published meshpool card (`https://meshpool.ai/catalogue`, catalog `2026-11-12.1`, fetched 8 December 2026) really is $0.2700 / $1.08 for this model. That is exactly 90% of DeepSeek's **peak** list ($0.30 / $1.20) and 180% of the **off-peak** list ($0.15 / $0.60). The harness baseline in `models` is the off-peak list only. So every off-peak hour the savings number is negative. Peak hours are 01:00–04:00 and 06:00–10:00 UTC, Monday–Friday, excluding Chinese public holidays (DeepSeek's pricing page). Most hours, including all weekend, are off-peak.
2. The UI drops `saved <= 0`. That part is entirely in this repo.

Changing what the gateway bills is an owner item (section 7). Showing the signed difference, and saying which list (peak or off-peak) it was compared with, is a harness fix.

**Fix direction:** Persist the signed savings amount. On the usage page, when the sum is negative, say the calls cost more than list and show the amount (do not omit the line). Label the baseline as off-peak or peak, matching the hour of the call, or stop calling a peak-priced card a saving against the off-peak list. Do not clamp the stored number to zero; reports that sum `saved` must not pretend a loss is zero.

**Acceptance:** The repro above still prints host cost 0.486 and list cost 0.270 until the card or the baseline changes, and the usage page shows a loss of $0.22 (or the exact −0.216) for that call. `test_savings_line_shows_a_loss` passes. A day that is a net loss does not render a blank savings line.

### F03. Host cache prices are invented; savings ignore cache tokens

**Severity:** P0. **Area:** Finance.

**Repro:** same interpreter session as F02.

```python
norm = {"in": 1_000_000, "cached": 1_000_000, "cache_write": 0, "out": 0}
print(U.price_for("deepseek-v4.1-flash", GW))
print("host cost", U.cost_of("deepseek-v4.1-flash", norm, GW))
print("list cost", U.cost_of("deepseek-v4.1-flash", norm, ""))
print("saved", U.saved_vs_list("deepseek-v4.1-flash", norm, GW))
```

**Expected:** The catalogue says the card has no cache prices (`prices.json` hosts note: "The card has no cache prices."). A missing price stays unknown (the call is unpriced, not guessed), or it uses DeepSeek's published cache-hit rate. Savings include the cache tokens that were actually billed.

**Actual:**

| Reading of 1,000,000 cache-hit tokens, 0 output | USD |
|---|---|
| Tool host cost | 0.027 |
| Tool list cost | 0.003 |
| Tool saved | 0.0 (fresh and output are both 0, so the formula adds nothing) |
| Official DeepSeek off-peak cache hit | 0.003 |
| Official DeepSeek peak cache hit | 0.006 |
| Card input rate with no cache discount | 0.270 |

`price_for` returned `cached: 0.027` and `cache_write: 0.3375` with `source: "table"`. Those are `0.27 / 10` and `0.27 * 1.25`, filled in by `_mk` in `core/usage.py` when the host row omits `cached` and `cache_write`.

A second shape, 900,000 cache-hit + 100,000 fresh + 50,000 output:

| | USD |
|---|---|
| Tool host cost | 0.1053 |
| Hand, no cache discount at the card rate (all input at $0.27) | 0.324 |
| Hand, official off-peak (fresh $0.15, hit $0.003, out $0.60) | 0.0477 |
| Tool saved | −0.036 (cache tokens excluded) |

`docs/COST.md` says both agents get 86–95% of input from the cache. The invented rate is therefore most of a normal bill. Whether the gateway bills cache hits at all is **not known from this audit** (hypothesis: the card's silence means full input price). The code's invention is measured either way: it is 9 times the official off-peak hit, and it is one tenth of a no-discount reading of the card.

**Evidence:** `core/usage.py:316-317` (`_mk`): `cached = i / 10 if c is None else c`, `cache_write = i * 1.25 if w is None else w`. `saved_vs_list` (`core/usage.py:300-308`) counts only fresh input and output. `prices.json` host rows for `deepseek-v4.1-flash` and the other catalogue models have `in` and `out` only.

**Root cause:** A helper written for rows that omit a cache column fills Anthropic-style defaults (cache read at 10% of input, cache write at 1.25 times input). The host card omits the column because it has no cache price, and the helper treats "absent" as "use the default". Savings then skip those tokens on purpose ("the rate card has no cache prices, so no saving is claimed on them"), which also hides an overcharge.

**Fix direction:** If a host row has no `cached` or `cache_write`, do not synthesize one. Price those tokens as unknown, or at the same `in` rate the card did publish, and say which. Apply the same rule in `_budget_from` (it also forces `cache_write = pin * 1.25`). Include cache tokens in `saved_vs_list` once both sides have a real rate. Models that already publish explicit cache rates (the Claude rows in `models`) should keep those explicit numbers.

**Acceptance:** `price_for("deepseek-v4.1-flash", "https://llm.meshpool.ai/v1")["cached"]` is `None` or `0.003`, not `0.027`. `test_host_card_does_not_invent_a_cache_price` passes. A 1,000,000-token cache hit is not reported as $0.027 while savings say $0.

### F04. The spend cap does not stop at the limit

**Severity:** P1. **Area:** Finance.

**Repro**

```sh
cd app
python3 - << 'PY'
from meshpool_harness.core import usage as U
fresh = U.start_task(chat="fresh")
print("default budget", fresh.budget)
cap = U.start_task(chat="cap", budget_usd=0.10)
rsv = U.reserve("claude-fable-5-2", request_chars=10, max_tokens=3000, task=cap)
print("reserve of a $0.12 estimate against $0.10:", "ALLOWED")
rsv.close()
rec = U.record("claude-fable-5-2", {"input_tokens": 0, "output_tokens": 3000}, task=cap)
print("recorded", rec["cost"], "spent", cap.spent(), "budget", cap.budget)
try:
    U.reserve("claude-fable-5-2", request_chars=10, max_tokens=16, task=cap)
    print("next reserve ALLOWED")
except U.BudgetExceeded as e:
    print("next reserve BLOCKED:", e)
PY
```

With `MH_BUDGET_USD=5`, a parent task that records 130,000 output tokens of `claude-fable-5-2` spends $5.20. A child task (`parent=` that task) is then refused. A new task with `label="grade"` and no parent is allowed, and its own budget is $5.

**Expected:** The default cap is about $5 for the user's run, not per hidden task. A call whose estimate is already over the remaining budget is not sent. The call that would cross the cap is refused, or the generation stops at the cap. `/grade` and sub-agents share the same remaining money. After the cap is hit, nothing else is billed.

**Actual:**

- Default budget printed `0.0`. A reserve against that task is allowed with no limit (`reserve` returns immediately when no task in the chain has `budget > 0`).
- Reserve of an estimate that is already $0.12 against a $0.10 cap is allowed. `record` then stores `cost` 0.12 and `spent` 0.12. The docstring of `reserve` says the crossing call is allowed.
- The following reserve raises `BudgetExceeded: Spending limit reached: this task has used $0.12 of its $0.10 limit`. So the cap stops the **next** call only, after the overshoot is already recorded.
- A parent at $5.20 of $5 blocks a child reserve (the chain check works). `grade_now` in `app/meshpool_harness/agent/agent_guards.py` calls `usage.start_task(chat=self.id, label="grade")` with no parent, so it gets a new root budget equal to `MH_BUDGET_USD` again. Grading can spend another $5.
- Each new chat is its own root task, so N chats can spend N times the cap. The setting text says "per task", which a buyer will read as "my cap".

**Evidence:** `core/usage.py:819` sets `budget = 0.0 if parent else (_num(_setting("MH_BUDGET_USD")) or 0.0)`. `core/usage.py:956-974` `reserve` raises only when `spent + in-flight >= budget` **before** this call's estimate is added; the docstring says the crossing call is allowed. The estimate itself is `budget_cost(..., estimate(request_chars, min(max_tokens or 1024, 4096) * 3), ...)` at line 968, so a large `max_tokens` is capped at 4,096 then tripled, and that estimate is still not compared with the remaining budget. `app/defaults/meshpool.config:18` is `MH_BUDGET_USD=0`. `config.py:111` default is `"0"`. `agent/agent_guards.py:298` is `usage.start_task(chat=self.id, label="grade")` with no parent.

**Root cause:** The cap is a per-task meter checked before a call, and the check uses "already at the limit", not "this call would pass the limit". Grade starts a task that is not on the chain. The default value is 0.

**Fix direction:** Default `MH_BUDGET_USD` to 5 in `app/defaults/meshpool.config:18` and in `config.py:111`. In `reserve` (`core/usage.py:970-974`), refuse when `spent + in-flight + this estimate > budget`. Thread the chat's existing task as `parent` from `grade_now` (`agent_guards.py:298`). Say in the settings sentence that the cap is per task, or make it one cap for the install, and enforce that one number. The message already names the limit; keep it, and make the number true.

**Acceptance:** `test_default_task_budget_is_about_five_dollars`, `test_reserve_refuses_a_call_whose_estimate_already_exceeds_the_cap`, and `test_grade_cannot_spend_a_second_cap` pass. A run with the cap at $5 never records a task total above $5.

### F05. Personal data is not scrubbed

**Severity:** P1. **Area:** Privacy.

**Repro**

```sh
cd app
python3 - << 'PY'
from meshpool_harness.redact import redact
from meshpool_harness.incidents import scrub
samples = [
    "Email sam.rivera@acme.com about invoice 1043",
    "Call +1 (415) 555-0199 tomorrow",
    "SSN 123-45-6789",
    "Visa 4111 1111 1111 1111 exp 12/28",
    "notes are in /home/sam/Documents/tax-return.pdf",
    "key sk-abcdefghijklmnopqrstuvwxyz123456",
]
for s in samples:
    print("REDACT   ", redact(s))
    print("INCIDENT ", scrub(s))
PY
```

**Expected:** On a prospect run, emails, phone numbers, national IDs, payment card numbers, and home paths are removed before text is sent to a model, written into a transcript, or shown back. Secrets are removed too.

**Actual** (this run):

| Input | `redact()` (UI / transcript display) | `incidents.scrub` (error snippets only) |
|---|---|---|
| email | unchanged | `<email>` |
| phone | unchanged | unchanged |
| SSN | unchanged | unchanged |
| card | unchanged | unchanged |
| home path | unchanged | `<path>` |
| `sk-...` key | `[hidden]` | `[hidden]` |

`redact.py` lines 1–4 say the model's own read of a file is not changed, and the model's words are not filtered. `incidents.py` applies the email and path replacements only to short error snippets, and the module says it does not store prompts, replies, or file contents. Nothing in the send path strips personal data from a prospect's files.

**Root cause:** Scrubbing was built for credentials and for incident text, not for personal data in the user's work. `MH_REDACT=0` turns even the secret scrub off.

**Fix direction:** On the shadow-eval / prospect path, run a scrubber over file text and prompts before they leave the machine, and over transcripts and reports. Cover email, phone, SSN-shaped numbers, and card-shaped numbers, and keep the existing secret scrub. Do not claim this in the README until a test shows those four samples gone. Incident scrub can stay narrower, but it is not a substitute.

**Acceptance:** `test_personal_data_is_scrubbed` passes. A file containing those four samples can be evaluated without the raw values appearing in the outbound request body or the saved transcript.

### F06. Windows installer looks in the wrong file, and `-App` is dropped

**Severity:** P1. **Area:** Windows install.

**Repro:** Static. `pwsh` is not installed in this environment, so `install.ps1` was not executed. Read `install.ps1` and `config.py`.

The README command is:

```powershell
irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
```

The script's own comment says `-App` only works as:

```powershell
& ([scriptblock]::Create((irm .../install.ps1))) -App
```

**Expected:** After setup saves a key, the installer says meshpool is ready. `irm ... | iex -App` from a README-style command installs the desktop app. The key file the installer checks is the file the app writes.

**Actual:**

- `Ready` (`install.ps1:274-275`) looks at `%USERPROFILE%\.meshpool-cli\meshpool.config` (`$Config = Join-Path $Dir "meshpool.config"`). `config.py:277-279` `user_home_default` on Windows is `%APPDATA%\meshpool`. `meshpool.cmd` does not set `MESHPOOL_HOME`. After a successful setup the key is in AppData, `Ready` stays false, and the script says "Type meshpool to set it up". A setup error is swallowed by `catch {}`.
- `irm | iex` runs the script block without forwarding `-App`. The working form is only the comment at `install.ps1:7`. The switch itself is `install.ps1:159`. The README does not show the `scriptblock` form. A user who adds `-App` to the README line still gets the terminal install.
- `Install-App` runs `Meshpool-Setup.exe /S` and, if `Meshpool.exe` is missing, starts `shell:AppsFolder` with no error.

**Root cause:** The PowerShell `Ready` function was not updated when settings moved to AppData. `install.sh` `settings_file` was updated and matches `config_path`. The `-App` switch is on `$args` of the script block, which `iex` does not populate from the pipeline.

**Fix direction:** Make `Ready` use the same path as `config.py` (`$env:APPDATA\meshpool\meshpool.config`, and `MESHPOOL_HOME` / `MESHPOOL_CONFIG` when set). Do not swallow setup failures. Document one Windows command that actually passes `-App`, or accept `-App` from an environment variable so `irm | iex` can install the app. If the exe is missing after `/S`, print the install directory and exit 1.

**Acceptance:** A Windows test (or a PowerShell test of the path function) shows `Ready` true when only `%APPDATA%\meshpool\meshpool.config` contains `MESHPOOL_API_KEY=sk-test`. The README command with the app switch installs the app.

### F07. Linux and macOS first-run gaps

**Severity:** P1. **Area:** Install.

**Repro (Linux, this machine):**

```sh
# system python is 3.12.3 but the debian package has no ensurepip
python3 -c 'import ensurepip'    # ModuleNotFoundError

# same installer the README runs, pointed at this tree so the 264 MB
# release tarball is not downloaded again. MESHPOOL_NO_SETUP skips the key prompt.
HOME=/tmp/mp-user MESHPOOL_NO_SETUP=1 MESHPOOL_SRC=/path/to/meshpool-harness \
  bash install.sh

HOME=/tmp/mp-user bash install.sh --app
```

The release the README command would download was checked, not fully fetched: `latest.txt` is `v0.0.29`, and `Meshpool-src.tar.gz` responds `content-length: 264055698`.

**Expected:** The README is enough. A machine that already has Python 3.10+ uses it. Linux app install steps are in the README. `--app` on Linux points at the Linux app, or the README does not invite that flag. The first sentence the user sees is true.

**Actual:**

- Install from `MESHPOOL_SRC` finished in about 37 seconds, exit 0, and printed `meshpool is installed. Type meshpool to set it up and start.` The command `meshpool --version` printed `meshpool 0.0.29`. Then `meshpool -p "say hi" --auto` exited 1 with the no-key line in F01. Settings landed in `~/.local/share/meshpool/meshpool.config` with `MH_BUDGET_USD=0`.
- The installer printed `Downloading Python (your computer does not have 3.10 or later)` even though `python3` is 3.12.3. `find_python` in `install.sh` requires `import venv, ensurepip`. This image has no `ensurepip`, so a working Python was rejected and a private CPython 3.12.7 was downloaded. The message is false.
- `install.sh --app` on Linux exits 1: `--app installs the macOS app.` The README does not mention `--app`. `docs/SETUP.md` does, for Macs only.
- README lines 40–45 give the Linux tarball URL and no unpack command. The unpack and `install.sh` steps are only in `docs/SETUP.md` section 3b. A README-only user with the tarball has no next step.
- macOS was not executed (this host is Linux x86_64). From `install.sh` `app_mac`: arm64 downloads `Meshpool.dmg`, x86_64 downloads `Meshpool-Intel.dmg`, checksum is checked, `hdiutil` mounts it, quarantine is stripped, the app is opened. Gatekeeper on a browser-downloaded dmg is a separate path, described in SETUP.md, and was not run here.

**Root cause:** `find_python` (`install.sh:75`) treats "cannot import ensurepip" as "no Python", and the message at `install.sh:295` was written for the second case. `install.sh:134` rejects `--app` on Linux. The README and SETUP.md describe different Linux and macOS entry points.

**Fix direction:** If `python3` exists but `venv` or `ensurepip` does not, say that and how to install the distro package (`python3-venv`), and still offer the private Python. Put the Linux `tar` and `install.sh` lines in the README next to the download. Do not leave `--app` as a dead end on Linux without a Linux command beside it.

**Acceptance:** On a machine with Python 3.12 and no `ensurepip`, the installer does not say Python is missing. The README Linux row includes the unpack commands from SETUP.md section 3b. `meshpool --version` works after install, and the next line tells the user a key is required until F01 is done.

### F08. A dead endpoint can stall `check --live` for 30 minutes

**Severity:** P1. **Area:** Network.

**Repro**

```sh
MESHPOOL_API_KEY=test-key-1234 MESHPOOL_BASE_URL=http://127.0.0.1:9/v1 \
  python -m meshpool_harness check --live
```

**Expected:** Within a few seconds, one sentence that the endpoint could not be reached, and exit 1. No retry loop a person has to kill.

**Actual:** The command printed the settings (`Endpoint: http://127.0.0.1:9/v1`, `API key: set`) and then produced no further output. It was killed after 617 seconds. It did not print `Live test FAILED`.

By contrast, with `MH_RECOVER_MIN=0` against the testkit mock:

- Wrong key: `Live test FAILED: ... The key was rejected (401).` in 0.0 s, exit 1.
- Key `test-key-1234`: `Live test OK: model replied: 'ok'` in 0.0 s, exit 0.

**Evidence:** `app/meshpool_harness/core/gateway.py:642-646` `_recover_budget_s` is `(MH_RECOVER_MIN or 30) * 60` seconds. `call` (`gateway.py:649`) waits out an outage for that budget unless `recover_s` is 0. `cli.py` `ping` passes `timeout=60`, but `core/wire.py:556`, when streaming is on (the default), replaces that timeout with `MH_STREAM_FIRST_S` (default 120) before the gateway wait.

**Root cause (hypothesis, strong):** The closed port was treated as an outage and `call` waited on the 30-minute recovery budget. The 617 seconds of silence match that wait, and the code default is 30 minutes. This audit did not wait the full 30 minutes.

**Fix direction:** `meshpool check --live` and the first-run key test must pass `recover_s=0` (fail at once). A turn the user is watching should say "the endpoint is not answering" within a few seconds, not sit silent for half an hour. Keep the long recovery only for an unattended job that has already told the user it is waiting.

**Acceptance:** The repro exits 1 in under 5 seconds with a sentence that names the endpoint and says it could not be reached.

### F09. Price table versus current official lists

**Severity:** P2. **Area:** Finance. Detail and sources are in section 4. This finding is the set of mismatches a fixer should close in `app/defaults/prices.json` and in `cost_of`.

**Expected:** Every billed model uses the provider's current list, in USD per 1,000,000 tokens, including cache reads, cache writes, and time-of-day or prompt-length tiers. A tier the table does not know stays unpriced.

**Actual:**

- Claude Opus 5.5, Sonnet 5.5, Haiku 4.5, and Fable 5.2 base rates in `models` match `https://platform.claude.com/docs/en/about-claude/pricing` as fetched on 8 December 2026. Haiku 5.5 in the table is only the short-prompt rate ($0.10 / $0.50). Official long prompts (over 100,000 tokens) are $0.50 / $2.50, with cache writes and hits scaled the same way. A coding prompt over that size is priced at one fifth of the official rate. The meshpool catalogue also lists only $0.09 / $0.45 (10% off the short rate).
- The table stores one `cache_write`. For Claude that matches the 5-minute write (Opus 5.5: $5), not the 1-hour write (Opus 5.5: $8). A 1-hour write billed with the 5-minute rate is high.
- DeepSeek V4.1 Flash off-peak ($0.15 / $0.003 hit / $0.60) matches `models`. Peak is double, all day parts listed in section 4, and is not in the table. The host card is the peak-minus-10% rate at every hour (F02).
- `deepseek-v4-flash` in `models` is priced as Flash. DeepSeek's page says that legacy name is served by V4.1 Flash and billed at the Flash price, so this row is consistent.
- Models with no row stay `source: "unknown"` and cost `None`. That part is right. The budget fallback `_top_prices` then uses the maximum `in` and `out` in the whole `models` map (currently the GPT-6 Astra $10 / $50 row, above the comment's $8 / $40 fallback). An unknown model can burn a cap at that rate. Say so in the receipt.

**Fix direction:** Add the Haiku 5.5 long-context tier (price the call from its prompt length). Store 5-minute and 1-hour cache writes as separate fields and pick from the usage payload. Price DeepSeek with the peak schedule, or label every DeepSeek figure "off-peak list". Leave unknown models unpriced in the user-visible total; do not let the budget fallback look like a real price.

**Acceptance:** A 200,000-token Haiku 5.5 prompt is not costed at $0.10 per million input. A DeepSeek call at 02:00 UTC Monday uses the peak list or is labeled off-peak if the table has only one rate. Section 4's hand table matches `cost_of` after the change.

### F10. Sub-cent receipts cannot be checked

**Severity:** P2. **Area:** Finance.

**Repro:** One real harness turn, not a live model. Testkit mock on `127.0.0.1:8923`, key `test-key-1234`, `MH_BUDGET_USD=5`, `MH_RECOVER_MIN=0`:

```sh
meshpool -p "Reply with exactly: hello" --auto --max-turns 2
```

The process exited 0 in about 6 seconds. The receipt line was `4 s · <$0.01 · DeepSeek V4.1 Flash`.

The outcome row (`routing/outcomes.jsonl`) and the turn record were:

- tokens in 14,852, cached 1,600, out 100, calls 2
- `cost` / turn_end `0.0020526`
- outcome `cost_usd` `0.002053` (`round` to 6 places)

**Hand calculation** at the list table (this base is `127.0.0.1`, which is not in `hosts`, so the list table is what the code uses):

```
fresh = 14852 - 1600 - 0 = 13252
(13252 * 0.15 + 1600 * 0.003 + 100 * 0.60) / 1_000_000 = 0.0020526
```

That matches the ledger. The same tokens at the meshpool host card with the invented cache rate would be `(13252 * 0.27 + 1600 * 0.027 + 100 * 1.08) / 1e6 = 0.00372924`, which `fmt_cost` would also print as `<$0.01`.

The mock chose a shell tool and wrote `hello.py`. That is the mock's script, not a live-model result. The file was removed after the run. Do not cite it as a quality score.

**Expected:** The receipt shows the ledger amount, enough digits to match a hand calculation (here `$0.0021` or `$0.002053`).

**Actual:** `receipts.fmt_cost` and `ui/app.js` `fmtCost` print `<$0.01` for every positive amount under one cent. `0.486` prints `$0.49`.

**Root cause:** Display rounding in `receipts.py:108-110` (`fmt_cost`) and `ui/app.js:47` (`fmtCost`), not the formula. The formula divides by 1,000,000, which is the right unit (per 1M, not per 1K).

**Fix direction:** Show at least four decimal places under one cent, or the exact ledger figure, and keep the cent rounding for larger amounts. Do not sum the displayed strings; the day total already sums the raw floats, which is right.

**Acceptance:** `test_receipt_shows_a_sub_cent_amount` passes. The turn above prints a figure that rounds back to `0.0020526` within `0.0001`.

### F11. Two data folders, and the CLI cannot check office files

**Severity:** P2. **Area:** Install.

**Expected:** One install, one settings file, one spend ledger. Office checks that the README promises (formulas recalculated, decks reviewed) run after the documented install.

**Actual:**

- Linux CLI (`install.sh`, no `MESHPOOL_HOME`) stores data in `~/.local/share/meshpool` (`config.py` `user_home_default`). The desktop launcher `packaging/linux/meshpool` sets `MESHPOOL_HOME` to `~/.config/meshpool`. Two installs on one machine do not share the key, the cap, or the ledger.
- `meshpool check` after the terminal install: LibreOffice is "not included in this terminal install". Spreadsheet formulas are not recalculated and decks are not rendered. The README's office claims depend on the desktop app.
- Speech: `faster_whisper` imports in the install's venv, and `meshpool check` still says the speech model is not here and tells the user to `pip install faster-whisper`. The weights are missing; the sentence names the wrong fix.

**Fix direction:** Use one data directory for the CLI and the Linux app. Point the speech check at the missing model weights. Say in the terminal install output that office review needs the desktop app.

**Acceptance:** CLI and Linux app read the same `meshpool.config`. `meshpool check` does not tell a user who already has `faster-whisper` installed to pip-install it again.

## 4. Finance: hand calculation, sources, and the cap

Units everywhere in `app/defaults/prices.json` and `core/usage.py` are **USD per 1,000,000 tokens**. The cost formula is:

```
fresh = max(0, in - cached - cache_write)
cost  = (fresh * price_in + cached * price_cached + cache_write * price_cache_write + out * price_out) / 1_000_000
```

`in` includes cached and cache-write tokens. There is no per-1K division. Currency is USD. `round` in the ledger is bankers' rounding. `fmt_cost` then collapses anything under $0.01 (F10).

`price_for` order: `MH_PRICES` override, then a cached `GET /models` price if `MH_ENDPOINT_PRICES` is not `0`, then `hosts[hostname][model]`, then `models[model]`, else unknown. Unknown user-visible cost is `None`, not zero. The budget meter can still price an unknown model at the dearest row in the table (F09).

### Worked calls (tool output from this audit)

Model `deepseek-v4.1-flash`. "Tool" is `cost_of` / `saved_vs_list` with `MH_ENDPOINT_PRICES=0`.

**Call A.** 1,000,000 fresh input, 200,000 output. No cache.

| Source | USD |
|---|---|
| Hand, DeepSeek off-peak list ($0.15 / $0.60) | 0.270 |
| Hand, DeepSeek peak list ($0.30 / $1.20) | 0.540 |
| Hand, meshpool card ($0.27 / $1.08), no cache fields | 0.486 |
| Tool list cost (`base=""`) | 0.270 |
| Tool host cost (`https://llm.meshpool.ai/v1`) | 0.486 |
| Tool saved versus list | −0.216 |

Tool host matches the card. Tool list matches off-peak. Saved is list minus host on fresh and output only.

**Call B.** 1,000,000 cache-hit input, 0 output.

| Source | USD |
|---|---|
| Hand, DeepSeek off-peak cache hit ($0.003) | 0.003 |
| Hand, DeepSeek peak cache hit ($0.006) | 0.006 |
| Hand, card input rate, no cache discount ($0.27) | 0.270 |
| Tool list cost | 0.003 |
| Tool host cost | 0.027 |
| Tool saved | 0.0 |

The tool host number matches none of the three honest readings except "10% of the card input rate", which is not published.

**Call C.** The mock harness turn in F10. Tool list cost `0.0020526` matches the hand formula exactly. Displayed as `<$0.01`.

### Does the cap enforce?

**No, not as a buyer would mean it.**

| Check | Result in this audit |
|---|---|
| Default cap | `0`. Spending is not stopped. |
| Estimate already over the cap | Call is reserved and, once recorded, the total is over the cap ($0.12 recorded against $0.10; $5.20 recorded against $5.00). |
| Call after the total is already over | Refused with `BudgetExceeded`. |
| Sub-agent whose parent is over | Refused (the chain is checked). |
| `/grade` after the parent is over | Allowed. New task, own copy of `MH_BUDGET_USD`. |
| Several chats | Each root task has its own cap. |

Gateway HTTP 402 / 429 on the key's own budget is a separate stop (`ui/account_api.py`). It is not `MH_BUDGET_USD`. A key whose `max_budget` is `0` is falsy in the usage-page bar (`settings.js` `k.budget ? ...`), so the bar can say "No spending limit is set on this key" while `creditLeft` says the account has no credit (`budget > 0` is required for the "credit left" sentence). `app/tests/test_credit_messages.py` already notes that a limit of 0 reads as no limit on the page.

### Pricing sources (fetched 8 December 2026)

| What | URL | What it says | Versus this repo |
|---|---|---|---|
| DeepSeek list | https://api-docs.deepseek.com/quick_start/pricing/ | Per 1M tokens. Flash (`deepseek-flash`, legacy `deepseek-v4-flash` billed as Flash): cache hit off-peak $0.003, peak $0.006; cache miss off-peak $0.15, peak $0.30; output off-peak $0.60, peak $1.20. Peak is 01:00–04:00 and 06:00–10:00 UTC, Monday–Friday, excluding Chinese public holidays. V4-Pro is a different, higher card. | `models` matches **off-peak Flash only**. No peak schedule. No separate cache-write product on DeepSeek's page; a cache miss is the input price. |
| Claude list | https://platform.claude.com/docs/en/about-claude/pricing | Opus 5.5 $4 / $20, cache hit $0.20, 5-minute write $5, 1-hour write $8. Sonnet 5.5 $2 / $10, hit $0.10, 5-minute write $2.50, 1-hour write $4. Haiku 5.5 $0.10 / $0.50 up to 100k prompt tokens, $0.50 / $2.50 above that. Haiku 4.5 $1 / $5. Fable 5.2 $8 / $40 (model overview pages linked from that doc). | Base rates and 5-minute writes for the models that have rows match. Long-context Haiku 5.5 and 1-hour writes do not. |
| meshpool card | https://meshpool.ai/catalogue and https://meshpool.ai/ | Catalog `2026-11-12.1`, USD per 1M, standard non-batch. `deepseek-v4.1-flash` and `deepseek-v4-flash` $0.2700 / $1.08. `gpt-6-astra` $9 / $45. `claude-opus-5.5` $3.60 / $18. `claude-sonnet-5.5` $1.80 / $9. `claude-haiku-4.5` $0.90 / $4.50. `claude-haiku-5.5` $0.09 / $0.45. Routers: fast $0.056 / $0.28, balanced $0.616 / $1.96, max $0.644 / $2.00. The homepage states about 10% off the lab list for the Best / Balanced / Fast sets, using off-peak-style lab prices for Claude and GPT and the same DeepSeek-shaped gap as F02. | The `hosts["llm.meshpool.ai"]` numbers checked against that page match (the rows named here). The card has no cache column. |
| OpenAI | https://developers.openai.com/api/docs/pricing and https://developers.openai.com/codex/pricing | The pricing-page scrape did not yield one clean flagship table cell for `gpt-6-astra`. The Codex credit table prices GPT-6.2 Astra at $8 / $0.40 cached / $40 per 1M, and GPT-6 Astra at 250 / 25 / 1,250 credits against GPT-6.2 Astra's 200 / 10 / 1,000. That ratio is consistent with $10 / $1 / $50. | `models` has `gpt-6-astra` at $10 / $50, and the host row at $9 / $45, which matches the meshpool homepage ($10 / $50 list, $9 / $45 on meshpool). Cache on the list row is the synthesized 10% ($1), which matches the 25/250 credit ratio, not a figure copied from a single OpenAI table cell in this audit. |

`testkit/bench3/prices.json` is a third table (its note says a 2.2 times factor on an older list). Benchmark scripts that read it are not the harness ledger. `docs/COST.md` prices the benchmark at $0.15 / $0.003 / $0.60 and says the gateway has billed about twice list. That is a different number from the host card's $0.27 / $1.08 (1.8 times off-peak). Do not mix them in a customer report.

meshpool's own routers are marked `"list": false` and are excluded from savings. That part is consistent with the code and with `list_price`.

## 5. What each persona saw

### First-timer on Linux, README only

1. Read the install table. The Linux row is a tarball URL. No unpack command on that page.
2. Used the command-line block instead (`curl | sh` equivalent). Confirmed the release pointer is `v0.0.29` and the source archive is 264,055,698 bytes. Did not download that archive; ran the same `install.sh` with `MESHPOOL_SRC` set to this tree and `MESHPOOL_NO_SETUP=1`.
3. The script said Python 3.10+ was missing. The machine has Python 3.12.3 without `ensurepip`. It downloaded a private Python 3.12.7 and installed 113 packages. Exit 0, about 37 seconds. Message: installed, type `meshpool` to set it up.
4. `meshpool --version` printed `meshpool 0.0.29`.
5. `meshpool check` printed no API key, endpoint `https://llm.meshpool.ai/v1`, model `deepseek-v4.1-flash`, and exit 1. The new settings file has `MH_BUDGET_USD=0`.
6. `meshpool -p "say hi" --auto` exited 1: `No API key. Run: meshpool login`.
7. There was no shadow-eval, no scrubbed sample, and no spend report with a cap. LibreOffice is absent, so the office checks in the README would not run.
8. `install.sh --app` exited 1 and told them to download the Linux tarball, which the README also does not explain how to install.

### First-timer on macOS, README only

Not executed. This host is Linux. From the files:

1. README offers `Meshpool.dmg` or `Meshpool-Intel.dmg`, then "paste your meshpool API key", and points at SETUP.md for the Gatekeeper clicks.
2. SETUP.md's one-command path is `bash -s -- --app`. The README command without `--app` installs the terminal CLI, not the app.
3. `install.sh` `app_mac` checks the checksum, strips quarantine, and opens the app. Whether Gatekeeper still blocks a browser download was not run.
4. The same key step and `MH_BUDGET_USD=0` apply after the app opens (`docs/SETUP.md` section 4, `ui` onboarding).

### Windows user, `install.ps1`

Not executed (`pwsh` is not on this host). From the script:

1. README: `irm .../install.ps1 | iex`. That cannot pass `-App`. The working form is only in a comment at the top of `install.ps1`.
2. The script checks HTTPS, can download an embedded Python, checks `SHA256SUMS.txt`, and needs `tar.exe`.
3. After setup, `Ready` reads `%USERPROFILE%\.meshpool-cli\meshpool.config`. The app writes `%APPDATA%\meshpool\meshpool.config`. The success line does not run. Setup errors are discarded.
4. Default cap in the seeded file is still 0. No shadow-eval.

### FinOps buyer

1. Asked for every cost figure to match a hand calculation and a current list price. Section 4 is that check.
2. Call A matches the formula and the card, and is 80% **above** DeepSeek's off-peak list. The product would not show the loss.
3. Call B, a full cache hit, matches none of the official cache-hit price, the peak cache-hit price, or the card's input rate. Savings print 0.
4. A real harness turn's ledger (`0.0020526`) matches the hand formula and was displayed as `<$0.01`.
5. Set a cap and watched a call record $0.12 against $0.10, then a later call stop. Grade can spend another full cap. The default cap does not exist.
6. Did not re-run the README benchmark. Those cost-per-solved multiples are not confirmed here. `docs/COST.md`'s $0.15 / $0.003 / $0.60 metering price is not the host card.

### Engineer, harness and testkit

1. `python -m meshpool_harness check` with no key exits 1, as above.
2. `python -m meshpool_harness route "add a total row to budget.xlsx"` exits 0 and selects `sheets`, with no model call.
3. `testkit/mock_llm.py` on port 8922: bad key fails live check in 0.0 s with a 401 sentence; `test-key-1234` returns `ok`.
4. Installed `meshpool -p` against the mock (port 8923, `--auto`, `--max-turns 2`) exited 0, ran the mock's shell tool, and printed a receipt. Cost math is F10. This was not `testkit/run_all.sh`.
5. `testkit/run_all.sh` was not run. It needs a fixture home (`QA_DIR` with `proj-src/` and `fakehome/`), Node, and several UI ports. `testkit/preflight.sh` wants `~/.venvs/meshpool/bin/python`, which this machine does not have.
6. There is still no shadow-eval entry point to run end to end.

### Adversarial tester

| Case | What happened |
|---|---|
| No key, `-p` | Exit 1, one sentence, no traceback. |
| Empty `meshpool run` | Exit 2, `run: the request is required`. |
| Bad key on the mock | 401, plain sentence, 0.0 s (`MH_RECOVER_MIN=0`). |
| Dead endpoint `127.0.0.1:9` | Silent for 617 s, then killed. See F08. |
| `MESHPOOL_RELEASE_BASE=http://example.com` | Exit 1, must start with `https://`. |
| `install.sh --windows` | Exit 1, unknown option. |
| Cap already exceeded | Next reserve refused. Crossing call itself allowed. Grade not covered. |
| Email, phone, SSN, card in `redact()` | All unchanged. API-key shape was hidden. |
| `MH_REDACT=0` | `redact()` returns the input unchanged, including secrets. |

## 6. Recommended fix order

1. **F02 and F03 together.** Stop inventing cache prices. Show signed savings, including losses, and name the baseline (DeepSeek off-peak versus the card). This is the finance blocker a buyer hits on the default model.
2. **F04.** Default the cap to about $5, refuse a call that would cross it, and put grade and sub-agents on that same remaining budget.
3. **F01.** One command, no key, a local or shadow run, plain output, cap already on. Do not send that run to the live gateway.
4. **F05.** Scrub email, phone, SSN, and card numbers on that path before anything is stored or sent.
5. **F08.** First-run and `check --live` fail in a few seconds when the endpoint is down.
6. **F06 and F07.** Windows `Ready` path and `-App`; README Linux steps; the false "no Python" message.
7. **F09 and F10.** Haiku long context, DeepSeek peak, 1-hour cache writes, and sub-cent receipts.
8. **F11.** One data directory; honest speech and LibreOffice check text.

Run the repros after each step:

```sh
cd app && python -m pytest -q ../testkit/audit_repro/test_finance_repro.py -p no:cacheprovider
```

Today that file is 7 failed. It should become 7 passed. It is not collected by `cd app && python -m pytest tests`.

## 7. Owner-only items

These are not harness patches. They still block a customer who trusts the numbers.

1. **DeepSeek price on the card.** `https://meshpool.ai/catalogue` (catalog `2026-11-12.1`) lists Flash at $0.27 / $1.08. That is 10% under DeepSeek peak and 80% over DeepSeek off-peak. The homepage's "about 10% off" is not true for this model most hours. The owner decides whether the card changes. The harness must not paper over it by hiding a negative saving.
2. **Cache billing on the gateway.** The card publishes no cache rates. Confirm whether `llm.meshpool.ai` bills cache hits at the input rate, at DeepSeek's hit rate, or not at all. Then the harness can show that rate instead of inventing one. `docs/gateway-requirements.md` already asks for a pricing field on the gateway, and `OWNER_ACTIONS.md` item 11 says `MH_GATEWAY_PRICING_INFO` stays off until the gateway returns it.
3. **Personal-data masking at the gateway.** `docs/DATA.md` marks PII masking per key as "to be confirmed". A local scrub (F05) does not replace that confirmation.
4. **Signing, before any customer is told to download.** `OWNER_ACTIONS.md` items 1–6. Mac Gatekeeper and Windows SmartScreen are still the first-run experience. Item A says the release stays unsigned until those secrets exist.
5. **Do not announce from the README benchmark table** until someone re-measures. This audit did not. `OWNER_ACTIONS.md` "P2 remeasure" is still the right owner step, and it needs bench keys and a spend cap of its own.
6. **Windows silent install and the pages Settings links to** (`OWNER_ACTIONS.md` items 13–14) were not re-checked here. Privacy, terms, and the Intune "User" install behavior remain owner checks on a real Windows machine.
7. **`install.sh` is downloaded from `main`.** `OWNER_ACTIONS.md` item 22. A release can change while `main`'s installer has not, or the reverse. Pin the command to a release asset if the install script must match the build.

Do not publish a release, push a tag, or rotate secrets as part of fixing this report.
