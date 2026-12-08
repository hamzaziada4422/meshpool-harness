# UI and UX audit — meshpool 0.0.29

Audit only. Product code was not changed. Failing repros are in `app/tests/test_audit_ui_repro.py` (7 failed, 0 passed on this tree). Screenshots are in `audit-artifacts/ui/`.

This report is written so a coding agent can fix each item without any other context. Read a finding’s **Fix direction** and **Acceptance** and implement that. Do not treat the local test model’s words as meshpool’s finance quality. Where a reply came from `testkit/mock_llm.py`, the finding says so.

## Summary

**Verdict: not ready for a non-technical finance buyer.** The visual design is calm and the empty states are written in plain language. The journey in front of that design is not the one the owner asked for (one command, one Enter, no account, a small default spending cap, plain guidance).

A person who follows the README still has to create an account and paste an API key before they can type. The onboarding card says “Step 1 of 2” and then, once the key works, closes. The second step (where meshpool may work) is never shown. The spending limit defaults to `0`, which the setting itself describes as no limit, and it is buried under Settings → Advanced → Code → More options. Searching settings for “budget” does not open it. On the terminal installer, pressing Enter with no key opens a signup page and, on this machine, dumped a Chrome crash into the prompt.

**Top blockers**

1. **UI-01.** First run is an account and a pasted key, not one command and one Enter.
2. **UI-02.** There is no small default spending cap. The default is no limit, and the control is hidden.
3. **UI-03.** The promised second setup step never appears, so a new user never chooses a folder.
4. **UI-05.** After a working key that is not on meshpool.ai, Settings says both “No key yet? Sign up” and “A meshpool key is saved.”
5. **UI-09.** The Linux one-line install cannot check Excel formulas or render decks. `meshpool check` says so only after install.

What already feels good, and should be kept: the home layout, dark theme, empty-state copy, the bad-key sentence, “Answers can be wrong. Check what matters.”, Undo on a file card, and reopening the app onto the last chat.

## How this was run

Date: 8 December 2026. Machine: Linux, Python 3.12.3, Chrome 157. Product version read from the installed command: `meshpool 0.0.29`.

| Path | What happened |
|---|---|
| Web UI from this tree | `python -m meshpool_harness ui` in a clean `HOME` / `MESHPOOL_HOME`, driven with Playwright against Chrome. First launch had no key. A later launch used `testkit/mock_llm.py` on localhost so a key could be checked without a paid account. |
| Installer | `install.sh` with `MESHPOOL_SRC` pointed at this checkout and `MESHPOOL_NO_SETUP=1`, into a fresh `HOME`. This is the installer’s own local-checkout hook, not a download of the GitHub release tarball. It finished, wrote `~/.local/bin/meshpool`, and told the shell to open a new terminal. A cold download of `Meshpool-src.tar.gz` was not timed. |
| CLI | The command that installer wrote: `--version`, `help`, `-p` with no key, `doctor`, `check`, `route`, `usage`, `models`, `settings get MH_BUDGET_USD`, `office status`, `scheduler status`, `uninstall`, and `setup` in a pseudo-terminal with one Enter and no key. |
| Links | `https://meshpool.ai`, `/auth/signup`, `/pricing`, `/privacy`, `/terms`, and the GitHub latest release all returned HTTP 200. Latest release tag: `v0.0.29`. |
| Accessibility | axe-core 4.10.3, after the page’s Content-Security-Policy was stripped so the script could run. One moderate `region` violation on onboarding, home, settings, and the dark home. Element list was not saved. Keyboard focus on onboarding showed a 2px solid outline. |
| Not run | Windows, macOS, the signed desktop app, a real meshpool or OpenAI key, LibreOffice rendering, the Office add-in inside Excel, and a paid model. Nothing below claims those were clicked. |

Viewports that were screenshotted: 1440×900, 768×900, 390×844, and the dark theme at 1440×900.

## Findings

| ID | Sev | Screen or flow | Title |
|---|---|---|---|
| UI-01 | P0 | Discovery, install, first run | First run still requires an account and a pasted key |
| UI-02 | P0 | Settings, first run, spend | Default spending cap is “no limit” and is hidden |
| UI-03 | P0 | Web onboarding | “Step 1 of 2” never shows step 2 |
| UI-04 | P1 | Home starters | Starters talk about attached files and send with none |
| UI-05 | P1 | Settings → Key, Plan and billing | A working key is described as missing and as a meshpool account |
| UI-06 | P1 | Sidebar after first-run | “No API key” stays on screen after the key is saved |
| UI-07 | P1 | Chat approval | Approval card is jargon, and the note field is clipped |
| UI-08 | P1 | Reply footer / checks | “1 not checked” does not say what failed until it is opened |
| UI-09 | P1 | Linux install, `meshpool check` | The one-line install cannot check Excel or decks |
| UI-10 | P1 | Uninstall | There is no uninstall; `meshpool uninstall` asks for an API key |
| UI-11 | P1 | `meshpool setup` | Terminal setup hides “another API key” and dumps a browser crash |
| UI-12 | P2 | Home → Try it on a sample | Sample starts a billed run immediately; this run produced no slide |
| UI-13 | P2 | DCF starter | A DCF ask with no file became a Word file named spend |
| UI-14 | P2 | Layout at 768px | The sidebar does not collapse, so the chat is a side column |
| UI-15 | P2 | Plugins | The first plugins screen is a developer directory |
| UI-16 | P2 | Cost lines | Money is “<$0.01”, “at least <$0.01”, and “$0.0000” |
| UI-17 | P2 | `meshpool doctor` | Doctor reports no problems when there is no key |
| UI-18 | P2 | Settings → Permissions | Raw data-folder path, “Dangerously skip”, and git |
| UI-19 | P2 | Web vs terminal setup | Web says 2 steps, the terminal says 3, and neither matches |
| UI-20 | P3 | Every page | axe reports one moderate `region` landmark gap |
| UI-21 | P3 | Settings → More options | The cap sits in a wall of environment-variable fields |
| UI-22 | P3 | Errors | A dropped reply leaves a half sentence and a retry, with no report control on that line |

---

### UI-01 — First run still requires an account and a pasted key

**Severity:** P0. **Flow:** README → install → first launch.

**Repro**

1. Read `README.md` “Install” and “Do I need a meshpool account?”.
2. Read `docs/SETUP.md` section 4.
3. Launch the UI with an empty data folder. Screenshot: `audit-artifacts/ui/02-onboard-desktop.png` (also `01-onboard-mobile.png`).
4. In a terminal, run `meshpool setup` with no key and press Enter. Transcript: `audit-artifacts/ui/cli-setup.txt`.

**Expected:** One command, then one Enter. No account. A small cap is already on. The next thing on screen is a task, in plain language.

**Actual:** The web card title is “Choose what meshpool runs on”. The recommended row is “meshpool API key”. Under it: “No key yet? Sign up at meshpool.ai · Pricing”. Continue with an empty box says “Paste your API key first.” (`03-onboard-empty-key.png`). A nonsense key says “That key was not recognised. Check you copied all of it.” (`04-onboard-bad-key.png`), which is a good sentence. The terminal says “Three quick steps”, then “No key yet? Sign up at https://meshpool.ai/auth/signup” and “Press Enter with nothing typed to open it.” Enter did open that URL. `meshpool -p hello` with no key exits 1: `No API key. Run: meshpool login`.

The README FAQ says an account is not required and that an OpenAI-compatible key works. The first screen and the terminal setup both send a new person to meshpool.ai to sign up. The terminal does not even list “Another API key” (UI-11). The web card does list it (`06-onboard-custom.png`).

**Evidence:** `README.md` lines 47 and 112–113. `docs/SETUP.md` lines 81–89. `app/meshpool_harness/ui/app.js` around 4027–4046 (`PROVIDERS`, `showOnboarding`, signup URL `https://meshpool.ai/auth/signup`). `app/meshpool_harness/agent/onboard.py` lines 23 and 356–370. Screenshots above. `cli-setup.txt`.

**Root cause:** Setup is built around a meshpool API key. “No account” is a sentence in the FAQ, not a path on the first screen. Hypothesis: a gateway trial key was meant to remove this and was never wired (see owner item 12 in `OWNER_ACTIONS.md`). The UI as shipped still blocks on a pasted key.

**Fix direction:** Make the first screen match the promise. One primary action that does not send the person away to create an account. If a meshpool key is still one option, put “Use a key I already have” beside it in the same words on the web and in the terminal, with no flag to turn the second option on. After that single confirmation, land on the home card with the sample, and show the cap from UI-02. Do not open a browser when the user presses Enter unless they asked to sign up.

**Acceptance:** From a clean machine, the documented install plus one confirmation reaches a home screen where a message can be typed. No signup page is required for that. The same path exists in `meshpool setup` and in the web card. A wrong key still gets the current plain error.

---

### UI-02 — Default spending cap is “no limit” and is hidden

**Severity:** P0. **Flow:** First run, Settings, spend display.

**Repro**

1. `meshpool settings get MH_BUDGET_USD` on a fresh data folder. It prints `MH_BUDGET_USD=0`.
2. In the app, open Settings and search for `budget`. Screenshot: `audit-artifacts/ui/47-settings-search-budget.png` was taken in the pass; the nav text was only “Account and models”.
3. Open Settings → Advanced → Code → More options and scroll. The field “Spending limit per task (USD)” is below “Key header”, “Key scheme”, and “Azure api-version”. The top of that page is `48-settings-more-options.png`. The help text in the page source is “0 means no limit.”
4. Plan and billing (`45-settings-billing.png`) has no cap. It says plans and invoices are on the meshpool account.

**Expected:** A small default cap is already on, visible during first run, in dollars, and easy to change. A task stops at the cap and says so in plain language.

**Actual:** Default is `0`. The field’s own help says that means no limit. It needs prices (`MH_PRICE_IN` and `MH_PRICE_OUT`) before it can stop a task, and that requirement is in the same help sentence. Nothing on the home screen, the onboarding card, or Plan and billing mentions a cap. Search does not open the field.

**Evidence:** `app/meshpool_harness/config.py` lines 111–112. `app/meshpool_harness/ui/settings.js` `SET_WORDS` (the `advanced` entry is `"More options"`, with no spend or budget words) and the advanced renderer in `app.js` around 4008–4016, which dumps raw fields. `app/meshpool_harness/core/usage.py` treats `MH_BUDGET_USD` of 0 as no limit. Repro: `tests/test_audit_ui_repro.py::test_default_task_spend_cap_is_small_and_on` and `test_settings_search_finds_the_spending_limit`.

**Root cause:** The cap was added as an advanced setting with default `"0"`. It was not added to the first-run card or to settings search words.

**Fix direction:** Pick a small default in USD (the owner should name the number; until then use something a buyer would notice, on the order of a few dollars, and show it). Show it on the first-run card and on Plan and billing as “Stop each task at $X. Change”. Searching “budget”, “spend”, or “cap” opens that control. When a task hits it, the chat says “Stopped at your $X limit” and how to raise it. Do not leave the only control in More options next to Azure headers.

**Acceptance:** A fresh config has a positive cap of at most $5 unless the user changed it. The home or billing screen shows the dollars. The repro tests above pass. A task that would exceed the cap stops with that sentence and does not keep calling the model.

---

### UI-03 — “Step 1 of 2” never shows step 2

**Severity:** P0. **Flow:** Web onboarding.

**Repro**

1. Open the UI with no key. The card says “Step 1 of 2” (`02-onboard-desktop.png`).
2. Choose “Another API key”, enter a working OpenAI-compatible endpoint, model, and key, and press Continue.
3. The card disappears. The home screen is next (`07-after-key.png`). There is no “Choose where meshpool can work”.
4. Settings → Permissions → “Folders meshpool works in” says “No folders yet.” (`21-settings-04-permissions.png`).

**Expected:** Step 2 is the folder choice described in `docs/SETUP.md` lines 85–88: start without a folder, folders the user picks, or the whole home folder, with the risk of the last one written out. The user can still start with no folder, on purpose.

**Actual:** `finish()` in the key card calls `endOnboarding()`, which removes the card and sets `MH_ONBOARDED` to 1. `permStep()`, which draws the folder choices, is never called from that path. The step counter still says 2 because `onbSteps` uses `store("onbFull")`.

**Evidence:** `app/meshpool_harness/ui/app.js` line 4094 (`finish` calls `endOnboarding`), lines 4425–4427 (`endOnboarding` removes the overlay), lines 4358–4380 (`permStep`, never referenced except its definition). `docs/SETUP.md` lines 85–88. Screenshots `02` and `07`. Repro: `test_web_onboarding_opens_the_folder_step_it_counts`.

**Also in this dead step:** the radio group is built as `aria-label=T('onb.where_meshpool_can_work')` with no quotes (`app.js` line 4372). The accessible name would be the first word of the translated string. Repro: `test_folder_step_aria_label_is_a_real_attribute`. Fix the quotes when the step is wired back up.

**Root cause:** The folder step was written and then disconnected. `finish` ends setup on the key.

**Fix direction:** After a key is accepted, call `permStep` and leave the card up until the user presses “Start using meshpool”. “Start without a folder” stays the default. Quote the `aria-label`. If product decides there is only one step, delete the “Step 1 of 2” line and the dead function, and update `docs/SETUP.md` so it does not describe a screen that does not exist.

**Acceptance:** A new browser profile that completes the key step sees the folder choices before the home screen. Choosing “Start without a folder” reaches home. Choosing folders adds those folders under Settings → Permissions. The step label matches the number of steps the user sees. The aria-label repro passes.

---

### UI-04 — Starters talk about attached files and send with none

**Severity:** P1. **Flow:** Home, first task.

**Repro**

1. On a new chat, click “Build a DCF from this annual report”.
2. The box fills with “Build a DCF valuation in Excel from the annual report I attach…” (`09-dcf-starter-filled.png`). No file is attached. No warning appears. Send is enabled.
3. The same pattern is on “Make a pitch deck from these files”, “Spread financials into Excel”, and “Summarize this report” (`app/meshpool_harness/ui/strings/en.json` keys `starter.*_prompt`).

**Expected:** A starter either asks for the file first, or it is disabled until a file of the right kind is attached. The sentence does not say “I attach” when nothing is attached.

**Actual:** The click only fills the box. Send is allowed. A finance buyer will send it and wait.

**Evidence:** `en.json` lines 276–283. `app.js` `STARTERS` around 1283–1285. `home.js` wires starter clicks to fill `#input` only. Screenshot `09`.

**Root cause:** Starters are prompt strings. Nothing checks attachments before send.

**Fix direction:** If the prompt mentions an attached file, open the file picker or show “Add the annual report first” and do not send. Offer the bundled samples (the ones “Try it on a sample” copies) as the other path, labeled as samples.

**Acceptance:** Clicking a starter that says “I attach” does not send until a file is attached, and the empty state says which file is missing. A starter that uses a bundled sample says that it is a sample.

---

### UI-05 — A working key is described as missing and as a meshpool account

**Severity:** P1. **Flow:** Settings → Key and connection, Plan and billing.

**Repro**

1. Save a working key whose base URL is not `meshpool.ai` (this audit used the local test model).
2. Open Settings → Key and connection (`43-settings-key.png`).
3. Open Plan and billing (`45-settings-billing.png`).

**Expected:** The key page shows that a key is saved (masked), names the provider, and does not tell the person to sign up. Billing describes that provider, not a meshpool account they do not have. There is no spending control here today; UI-02 adds one.

**Actual:** Key and connection is titled “meshpool API key”, shows an empty “Paste your meshpool key” box, and the line “No key yet? Sign up at meshpool.ai · Add credit”. Under that, Connection says “Using DeepSeek V4.1 Flash.”, so the app is in fact connected. The advanced block (“Base URL”, “vLLM, LiteLLM proxy”) is open. Plan and billing says “A meshpool key is saved on this computer” and “meshpool.ai shows your credit.” Those two pages disagree with each other, and the key page disagrees with the working connection.

**Evidence:** `app/meshpool_harness/ui/settings.js` lines 216–220. The saved-key mask is rendered only when `isMesh && cur.key_set`. The “No key yet” paragraph is unconditional. `billingText()` (lines 156–164) talks about a meshpool account whenever `provider` is not `"custom"` or `"chatgpt"`. Repro: `test_key_page_does_not_say_no_key_when_one_is_saved`.

**Root cause:** The key form assumes the host is meshpool.ai. A different host fails the `isMesh` test, so the page falls back to the empty signup form even when `key_set` is true. Billing uses a different notion of “who is the provider”.

**Fix direction:** If a key is saved, show the masked key and “Change” for every host. Hide “No key yet? Sign up” when a key is saved. Billing copy follows the host: meshpool host → meshpool account; anything else → “Billed by the provider at this address”, with the host name, and no “Open my account” that goes to meshpool.ai.

**Acceptance:** With a non-meshpool key that can complete a chat, Key and connection shows the masked key and does not say “No key yet”. Plan and billing does not say a meshpool key is saved. With a meshpool.ai key, the meshpool wording remains. The repro test passes.

---

### UI-06 — “No API key” stays on screen after the key is saved

**Severity:** P1. **Flow:** First-run card → sidebar.

**Repro**

1. Complete the key step in the same page load that showed onboarding (UI-03 repro).
2. Read the sidebar footer on later screens in that same session. Code mode, settings, and chats in that session included the text “Settings · No API key”.
3. Quit and open the app again with the key already in the config. The footer no longer says “No API key” (`40-fresh-home-with-key.png`; the account plan element was empty).

**Expected:** The moment the key is saved, the footer stops saying there is no key.

**Actual:** `finish()` reloads settings, harnesses, and models. It does not reload the account object. `paintAccount()` prints “· No API key” whenever `S.acct.key_set` is false (`shell.js` lines 319–321). That flag was set when the page loaded, before the key existed.

**Evidence:** `app.js` line 4094. `shell.js` lines 319–321. `ui/hub.py` `account()` lines 153–157 (`key_set` is `bool(key())` at request time). Session text captured during the first browser run. Second launch screenshot `40`.

**Root cause:** Hypothesis confirmed by the two launches: the badge is stale for the rest of the first session because nothing refreshes `S.acct` after onboarding. A process that starts with the key already saved paints the badge correctly.

**Fix direction:** After a successful onboard, call `loadAccount()` and `paintAccount()`. Do the same after Save on the key page.

**Acceptance:** In one session, saving a key clears “· No API key” without a reload.

---

### UI-07 — Approval card is jargon, and the note field is clipped

**Severity:** P1. **Flow:** First reply, when the agent wants to run something.

**Repro**

1. With the local test model, send “Say hello in one short sentence.”
2. Wait. At 60 seconds there was still no assistant sentence. The screen was the card in `28-hello-result.png`.

**Expected:** A buyer sees what will happen, in plain words, and can allow or refuse it. A note field, if present, is fully visible. A greeting that needs no tools does not ask to run code. (That last part depends on the model. The card chrome does not.)

**Actual:** The card said “2 steps”, “meshpool will ask before it runs steps on your computer.”, and “Read hello.py and run a calculation?”. Buttons: “Allow just this”, “Allow for this whole chat”, “Deny”. The note box showed “Note for the agent (opt” and was cut off. The placeholder in source is “Note for the agent (optional)”. The test model is what chose to write `hello.py` for a message containing “hello” (`testkit/mock_llm.py`). A real model may answer in prose. The card the user has to get past is the product.

**Evidence:** Screenshot `28`. `app/meshpool_harness/ui/app.js` line 2214 (the button row and the note input are one template string).

**Root cause:** The approval row is a single line of buttons plus an input with no room to shrink, so the placeholder is clipped at desktop width. The question text is the tool’s own summary (“run a calculation”) rather than a sentence a buyer can judge.

**Fix direction:** Put the note on its own line under the buttons. Ask in plain language: what will run, in which folder, and that Deny keeps the chat usable. Keep Allow and Deny. Do not require the user to understand “steps” or a file they did not ask for.

**Acceptance:** At 1440px and at 768px the note placeholder is fully visible. The card names the action in a full sentence. Deny returns the user to the composer with a one-line explanation, not a spinner.

---

### UI-08 — “1 not checked” does not say what failed until it is opened

**Severity:** P1. **Flow:** Reading a result. This is the user-visible check. There is no screen named “shadow eval”.

**Repro**

1. Finish a turn that records a check which could not run. In this audit the DCF turn’s footer was the example (`33-dcf-result.png`).
2. Read the line under the reply.

**Expected:** If something was not checked, the line says what, and why, without an extra click. The README promises a check that could not run is shown as not checked, with the reason (`README.md` lines 82–83).

**Actual:** The visible line was “Checked · 1 not checked” with a warning icon. The reason is in a collapsed `<details>` (`chat.js` lines 137–149, fed by `checks.py` `footer()` lines 603–651). The short line counts the failure and does not name it.

**Evidence:** Screenshot `33`. `app/meshpool_harness/checks.py` lines 603–651. `app/meshpool_harness/ui/chat.js` lines 137–149. `README.md` lines 82–83.

**Root cause:** The footer was shortened to one muted line. The reason was moved into the fold. For a warning, the fold is the wrong default.

**Fix direction:** When the line contains “not checked” or “to look at”, show the first reason on the line, or open the details. Keep “Checked · all good” collapsed.

**Acceptance:** A turn whose check could not run shows the reason without a click. “Checked · all good” stays one quiet line.

---

### UI-09 — The one-line install cannot check Excel or decks

**Severity:** P1. **Flow:** Linux install, then a finance task.

**Repro**

1. Install with `install.sh` (this audit used `MESHPOOL_SRC` so it did not download the release).
2. Run `meshpool check`.

**Expected:** A person who installs “meshpool” and asks for an Excel model or a deck gets files that are recalculated and looked at, or the installer tells them, before they start, that this command is the terminal tool and the desktop app is the one that checks office files.

**Actual:** `meshpool check` printed: LibreOffice is “not included in this terminal install. Decks are not rendered for review and workbook formulas are not recalculated.” Computer use: “Computer use is not supported on Linux yet.” pandoc: not found. The README one-liner is the terminal install. The desktop Linux app is a separate tar.gz in `docs/SETUP.md` section 3b. The installer success text says “Type meshpool to set it up” and does not mention LibreOffice.

**Evidence:** `install.sh` (terminal path; `--app` is macOS only, lines 133–134 and 274–283). `meshpool check` output captured in this audit. `README.md` lines 49–53. `docs/SETUP.md` lines 61–79.

**Root cause:** The curl install and the desktop app are different artifacts. The curl path is what “one command” points at, and it omits the office checker.

**Fix direction:** On Linux, the success message of `install.sh` should say, in one sentence, that Excel formulas and deck review need the desktop app, and give the tar.gz command. Or install the desktop app from that same command. Do not leave the fact for `meshpool check`.

**Acceptance:** After the one-line install, the next thing printed tells a finance user whether decks and workbooks will be checked. `meshpool check` still reports the same facts.

---

### UI-10 — There is no uninstall; `meshpool uninstall` asks for an API key

**Severity:** P1. **Flow:** Uninstall.

**Repro**

1. After the terminal install, run `meshpool uninstall`.
2. Look for an uninstall in `install.sh` (the curl script). The Linux desktop instructions in `docs/SETUP.md` line 73 do mention `install.sh --uninstall` for the unpacked app, which is a different script (`packaging/linux/install.sh`).

**Expected:** One command, or one settings button, removes the `meshpool` command and says that chats and keys in the data folder were left in place, with the path.

**Actual:** Exit code 1. Stdout: `No API key. Run: meshpool login (or add MESHPOOL_API_KEY=... to …/meshpool.config)`. `uninstall` is not in `COMMANDS` (`cli.py`), so the word is parsed as a chat request. The curl `install.sh` has no `--uninstall`. Settings → About (`21-settings-10-about.png`) can check for updates and turn on automatic download. It has no uninstall.

**Evidence:** Command output from this audit. `app/meshpool_harness/cli.py` `COMMANDS` around line 178 and the fall-through at line 571. `install.sh` has no uninstall branch. Repro: `test_uninstall_is_a_real_command`.

**Root cause:** Uninstall was implemented for the desktop packages and not for the curl-installed command. Unknown words start a chat.

**Fix direction:** `meshpool uninstall` removes the shim and prints the data-folder path it did not delete, plus how to delete it. `install.sh --uninstall` does the same. Unknown commands print “unknown command” and the help list, and do not ask for an API key. About gets a “Remove meshpool” row with the same explanation.

**Acceptance:** On a machine installed by `install.sh`, `meshpool uninstall` exits 0, the command is gone, and the data folder is still there until the user deletes it. `meshpool not-a-command` does not say “No API key”. The repro test passes.

---

### UI-11 — Terminal setup hides “another API key” and dumps a browser crash

**Severity:** P1. **Flow:** `meshpool setup`.

**Repro**

1. Fresh data folder, `meshpool setup`, press Enter at the key prompt.
2. Read `audit-artifacts/ui/cli-setup.txt`.

**Expected:** The same choices as the web card: meshpool key, or another provider’s key. Enter with nothing typed either opens signup cleanly or explains how, without a stack trace. Then the folder step (the terminal’s step 2 in `onboard.py` `_where_step`) still runs after a key.

**Actual:** The banner says “Three quick steps”. Step 1 is titled “Choose how meshpool runs” and then immediately asks for a meshpool key. There is no numbered list. `provider_step` drops “Another API key” and “ChatGPT subscription” unless that provider is already selected or sign-ins are switched on (`onboard.py` lines 363–370). Enter opened the signup URL and then the terminal filled with Chrome errors: D-Bus connection refused, “Missing X server or $DISPLAY”, “The platform failed to initialize. Exiting.” The prompt then asked for the key again.

**Evidence:** `cli-setup.txt`. `onboard.py` lines 356–396 and 219–245 (empty key opens the browser). Repro: `test_cli_setup_offers_another_providers_key`.

**Root cause:** The terminal filter is stricter than the web card, which always includes `custom` (`app.js` `onbProviders`). `webbrowser.open` on a machine with no display still launches Chrome, and Chrome writes to the terminal.

**Fix direction:** Show the same two choices as the web card. If opening the browser fails, print the URL and nothing else. Do not let the browser’s stderr join the setup prompt.

**Acceptance:** `meshpool setup` on a clean config prints “Another API key” as a choice. Pressing Enter with no key on a machine with no display prints the signup URL and a normal prompt, with no `ERROR:` lines from Chrome. The repro test passes.

---

### UI-12 — Sample starts a billed run immediately; this run produced no slide

**Severity:** P2. **Flow:** Home → Try it on a sample.

**Repro**

1. Home with a working key and no chats (`40-fresh-home-with-key.png`).
2. Read the card, then click it.
3. Screenshot after the reply: `42-sample-after.png`.

**Expected:** The card is honest about cost. The click produces the one-slide summary it names, or it says the sample could not be made and does not look like success.

**Actual:** The card says “meshpool copies three small sample files and turns a sales workbook into a one-slide summary. It starts right away. It uses your model, so it is billed like any chat.” That matches `home.js` `firstCards` (lines 36–51): the click copies samples and calls `sendNow`. In this run the reply was the local test model echoing the prompt (`testkit/mock_llm.py` default text, cut at 80 characters): “Hello from the mock model. I read your message: Summarize Q3_sales.xlsx…”. No slide file was shown. Cost line: “<1 s · <$0.01”. This does **not** prove a real model fails to build the slide. It does prove the button spends money on the first click, and that a non-answer is presented as an ordinary cheap reply.

**Evidence:** Screenshots `40` and `42`. `home.js` lines 33–51. `firstrun_api.py` `SAMPLE_PROMPT`. `OWNER_ACTIONS.md` item 15 already asks the owner whether the teams sample card should start a paid request on its own. It does.

**Root cause:** The card is specified to run immediately. The UI has no “this did not produce the slide” state separate from a normal reply.

**Fix direction:** Keep the cost sentence. Require one more click (“Make the sample slide”) unless the owner confirms item 15. If the turn ends without a slide file, say “No slide was made” and why, instead of a normal cost line alone.

**Acceptance:** A new user can read the cost before anything is sent. A turn that produces no slide does not look like a finished sample.

---

### UI-13 — A DCF ask with no file became a Word file named spend

**Severity:** P2. **Flow:** Analyst asks for a DCF. **Test model, not a paid model.**

**Repro**

1. Send the DCF starter text with no annual report attached (UI-04).
2. Read `33-dcf-result.png`.

**Expected:** The product asks for the report, or it says it cannot build a DCF without one. It does not present an unrelated file as the result.

**Actual, in this run only:** The chat was titled “spend”. The reply was “The answer is 42.” A card offered `spend.docx` (“Document · docx”) with Undo. The footer said “Checked · 1 not checked” (UI-08) and showed a chip “One-slide summary”. Cost “<1 s · <$0.01”. Those words and that file came from the local test model’s tool choices (`mock_llm.py` answers some prompts with a finish tool and a spend document). Do not ship a fix that special-cases the string “42”. Do fix the product chrome: a request that names Excel and an attachment should not be presented as done when the only file is a Word document and no spreadsheet check ran.

**Evidence:** Screenshot `33`. UI-04 for the missing file. `meshpool route` on the same sentence returned engines `research` and `sheets` with confidence 0.9 and a reason string that is an internal score dict (`scores {'research': 1.5, ...}`). That JSON is fine for an engineer. It must not be shown to a buyer.

**Root cause:** Hypothesis: the office path treats any produced file as the deliverable and titles the chat from that file. The missing-attachment hole is UI-04.

**Fix direction:** If the user asked for an Excel DCF and no spreadsheet was written, the result card says what is missing. Do not title the chat from an unrelated file. Keep route’s JSON on the CLI; in the app, say “Spreadsheet” rather than the score dict.

**Acceptance:** Sending the DCF starter with no file does not end on a success card for a Word document. With a real spreadsheet fixture and a model that writes xlsx, the card says “Excel” and the check line follows UI-08. Not verified here with a paid model.

---

### UI-14 — The sidebar does not collapse at 768px

**Severity:** P2. **Flow:** Layout.

**Repro:** Open the home screen at 768×900. Screenshot `35-home-768.png`. Compare with 1440px `08-home-desktop.png` and 390px onboarding `01-onboard-mobile.png`.

**Expected:** At tablet width the sidebar can be hidden, and the composer and starters use the width. Report a problem stays readable.

**Actual:** The full sidebar stays open. The chat column is the leftover strip. “Report a problem” is only a flag icon. Onboarding at 390px did fit: the card, both provider choices, the key box, and Continue were on screen.

**Evidence:** Screenshots `35`, `08`, `01`.

**Root cause:** Hypothesis: the sidebar has a fixed width and no breakpoint that collapses it between the phone overlay and the desktop columns.

**Fix direction:** At widths under about 900px, start with the sidebar closed, with the existing hide control (`shell.js` `#hideSide`) as the way back. Keep the flag’s accessible name and a visible “Report” label when there is room.

**Acceptance:** At 768px the starters and the composer are the main column. The sidebar opens from a button. At 1440px the current layout stays.

---

### UI-15 — The first plugins screen is a developer directory

**Severity:** P2. **Flow:** More → Plugins. A finance buyer opens this from the same More menu as Memory and Recap.

**Repro:** Open Plugins (`18-plugins.png`).

**Expected:** The first screen offers the connectors a buyer or analyst would use, in words, with a short empty state. Developer tools are behind “More” or search.

**Actual:** The list starts with skills named by a letter tile (“A Analyse data”, “A Automate task”, “B Blog post”…) and “Analyse data, Automate task, Blog post and 148 more”. Below that, “Available to connect” leads with GitHub, GitLab, Linear, Jira, Sentry, and Vercel. “Skill · On this computer” does not say what the skill does.

**Evidence:** Screenshot `18`. `pages.js` `pagePlugins`.

**Root cause:** The page is a catalog of every bundled skill and connector, sorted in a way that puts developer services first.

**Fix direction:** Default the tab to a short set (files, spreadsheets, mail, calendar) with one-line descriptions. Put the other 148 behind search. Fix “Analyse” to the product’s usual spelling if the rest of the UI is American English, or be consistent.

**Acceptance:** A new user’s first Plugins view shows a handful of labeled tools, not 148 skills and Sentry.

---

### UI-16 — Money is “<$0.01”, “at least <$0.01”, and “$0.0000”

**Severity:** P2. **Flow:** Cost under a reply, Usage, CLI.

**Repro**

1. Read the cost under a short reply (`42-sample-after.png`, `49-markdown-result.png`): “<1 s · <$0.01” and “This chat <$0.01 · today at least <$0.01”.
2. Settings → Usage (`46-settings-usage.png` text): “8,360 tokens · 2 calls · <$0.01”, “19% Served from cache”, sources “Chat” and “Helpers”.
3. `meshpool usage` on an empty folder prints `cost $0.0000`.

**Expected:** One money format. A buyer can tell “less than one cent” from “at least something”. “Today” is a sum they can trust. The CLI matches the app.

**Actual:** `fmtCost` in `app.js` line 47 prints `<$0.01` for any positive amount under one cent, and `$` plus two decimals otherwise. The today line prefixes “at least ” when there are unpriced calls (`composer.js` around line 222), so the user reads “at least <$0.01”. The CLI prints four decimals. “Helpers” is not explained. Usage is otherwise a clear table (by day, by model, by source).

**Evidence:** `app.js` line 47. `composer.js` around 222. Screenshots `42`, `46` (text captured), CLI output.

**Root cause:** Three formatters. The “at least” prefix was added for unpriced calls and then applied in front of a “less than” amount.

**Fix direction:** Use one function. Under one cent, say “less than $0.01”. If some calls have no price, say “plus calls with no price” on a second line, not “at least <$0.01”. CLI `usage` uses the same function. Rename “Helpers” to “Checks and tools” or whatever those calls are.

**Acceptance:** The same chat shows the same dollars in the reply footer, Usage, and `meshpool usage`. No line reads “at least <$0.01”.

---

### UI-17 — Doctor reports no problems when there is no key

**Severity:** P2. **Flow:** `meshpool doctor` vs `meshpool check`.

**Repro:** Fresh config. `meshpool doctor .` prints “No problems found in meshpool's settings, hooks, rules, MCP servers, skills or sub-agents.” `meshpool check` on the same folder says “API key: not set” and “Ready to use: nothing yet”.

**Expected:** The command a person runs to “see if it is set up” mentions the missing key. Doctor can stay quiet about hooks and still say the key is missing, or `check` is the command the help text points at first.

**Actual:** Doctor’s success sentence sounds like the product is ready. Check is honest and well written, including the LibreOffice paragraph (UI-09).

**Evidence:** Both outputs from this audit. `cli.py` doctor branch around line 709.

**Root cause:** Doctor does not look at the provider key. Check does.

**Fix direction:** Add one line to doctor when no key is set: “No API key yet. Run meshpool setup.” Keep the rest of the “no problems” sentence for hooks and MCP.

**Acceptance:** `meshpool doctor` on a fresh config exits non-zero or prints the missing-key line. It still reports hook and MCP problems when those exist.

---

### UI-18 — Permissions shows a raw path, “Dangerously skip”, and git

**Severity:** P2. **Flow:** Settings → Permissions.

**Repro:** Open Settings → Permissions and privacy (`21-settings-04-permissions.png`).

**Expected:** Plain language. The data folder is described, not printed as a temp path. The dangerous switch is available and hard to flip by mistake, without naming git.

**Actual:** “Chats without a folder” includes the absolute path `/tmp/ui-audit-home/mh/chats` (on a real machine this will be the data folder, still a raw path). The dropdown “Only for risky actions (recommended)” is good. Under it, a checkbox “Dangerously skip all permissions” and the sentence “deletes Undo and git cannot bring back, the internet, installs, paths outside the folder.” “No folders yet.” is the consequence of UI-03.

**Evidence:** Screenshot `21-settings-04-permissions.png`. The strings are rendered by the permissions section in `app.js` (search “Dangerously skip”).

**Root cause:** The help text was written for people who know git and filesystem paths.

**Fix direction:** Say “Files in a chat with no folder stay in meshpool’s private folder on this computer” and offer “Show the folder”. Change the checkbox label to “Do not ask me (not recommended)” and the help to “Deletes, the internet, and installs will run without a question. This cannot be fully undone.”

**Acceptance:** The permissions page contains no absolute path until the user asks to see the folder, and it does not use the words “git” or “Dangerously”.

---

### UI-19 — Web says 2 steps, the terminal says 3, and neither matches

**Severity:** P2. **Flow:** Onboarding copy.

**Repro:** Compare `02-onboard-desktop.png` (“Step 1 of 2”), `cli-setup.txt` (“Three quick steps”, “Step 1 of 3”), and `docs/SETUP.md` section 4 (key, folder, then ask).

**Expected:** One count, and that count is the number of screens the user actually sees.

**Actual:** Web counts 2 and shows 1 (UI-03). Terminal counts 3. The setup guide counts a key screen, a folder screen, and then the main window. After a key, the terminal still has `_where_step` (folder) in `onboard.py` line 401. The web app does not.

**Evidence:** Screenshots and files above.

**Root cause:** The two setups diverged and the step counters were not updated.

**Fix direction:** After UI-01 and UI-03, set both counters from the same list of steps. Delete a step that is not shown.

**Acceptance:** A new user who finishes setup on the web and one who finishes it in the terminal have seen the same decisions, and the “step i of n” label matches.

---

### UI-20 — axe reports one moderate `region` landmark gap

**Severity:** P3. **Flow:** Accessibility.

**Repro:** Load axe-core 4.10.3 in the page (the app’s Content-Security-Policy blocks an inline script; this audit stripped CSP to run it). Run it on onboarding, home, settings, and the dark home.

**Expected:** No serious or critical violations. Landmarks wrap the main regions.

**Actual:** Each of those four runs reported one moderate violation, id `region`. The element list was not saved. Keyboard Tab on the onboarding card moved through Show, Continue, and the two provider buttons, each with a 2px solid outline (`05-onboard-focus.png`). Theme buttons in Appearance have `aria-label`s (`settings.js` line 126) even though they look like icons. Dark theme at 1440px is a full theme, not a half-inverted page (`34-home-dark.png`).

**Evidence:** axe ids recorded in the audit log. `settings.js` line 126. Screenshots `05` and `34`.

**Root cause:** Hypothesis: a region of text is not inside `main`, `nav`, or another landmark. Confirm with axe and fix the node it names.

**Fix direction:** Run axe, wrap the reported node in the existing `<main id="main">` or give it a role. Do not weaken CSP to make the test easy; run axe from the test harness the way `tests/test_ux018.py` launches the page.

**Acceptance:** axe reports zero serious or critical violations on onboarding, home, and settings, in light and dark, at 1440 and 390. The `region` item is gone or documented as a false positive with the node quoted.

---

### UI-21 — The cap sits in a wall of environment-variable fields

**Severity:** P3. **Flow:** Settings → Advanced → Code → More options. Related to UI-02.

**Repro:** Open that page (`48-settings-more-options.png`) and read the first fields.

**Expected:** “Most people never need to change these” is true, and the one control people do need (the cap) is not here.

**Actual:** The page leads with “Teams: the Fast model”, “Teams: the Best model”, “Key header”, “Key scheme”, “Azure api-version”, and help that names `MH_PROFILE=teams`, `deepseek-v4.1-flash`, `Authorization: Bearer`, and `api-key`. The spending limit is further down the same form.

**Evidence:** Screenshot `48`. `app.js` around 4008–4016 renders every remaining setting as a labeled input.

**Root cause:** Advanced is an automatic form over the settings table.

**Fix direction:** Move the cap out (UI-02). Leave this page for the fields that are truly advanced. Hide empty team fields unless the teams profile is on.

**Acceptance:** More options no longer contains the spending limit. The first screen of it does not mention Azure unless the endpoint is Azure.

---

### UI-22 — A dropped reply leaves a half sentence and a retry

**Severity:** P3. **Flow:** Errors.

**Repro:** The local test model was asked for “error demo”, which closes the stream halfway (`mock_llm.py` `FAILMID`). Screenshot `31-error-demo.png`.

**Expected:** The user sees that the answer stopped, a plain next step, and a way to report it. The README says “Report this” sits next to an error.

**Actual:** The partial sentence “Here is the start of the answer. The first point is that” stays up. Under it: “Can't reach the model right now. Trying again (1 of 5)…”. The composer said “Writing 2 s”. “Report a problem” is in the top bar (`21-settings-10-about.png` also has “Report a problem” and “Copy diagnostics”). There was no report control on the error line itself. The retry sentence is plain and useful. The half sentence makes it look like the model is still talking.

**Evidence:** Screenshot `31`. `README.md` lines 26 and 117.

**Root cause:** Hypothesis: the stream paints tokens as they arrive and the retry banner is a separate line, so the fragment is never marked as incomplete.

**Fix direction:** When a retry starts, mark the fragment as unfinished (“This answer stopped here.”) and put “Report this” on that banner. Keep the “Trying again (1 of 5)” sentence.

**Acceptance:** A dropped stream does not look like a finished paragraph. The banner includes a report action that does not attach the chat transcript (the product already promises that).

---

## Journey map

Scores are 1 (poor) to 5 (easy, or delightful). Times are measured in this audit unless marked “not timed”. “Drop” is where this persona would leave.

### 1. Discovery and the README

| | |
|---|---|
| Persona | Finance buyer, then an engineer |
| Steps | Open the repo README. See the install table, the curl command, the benchmark table, and the FAQ. |
| Time | Not a stopwatch. The page is long. |
| Effort | 3 |
| Satisfaction | 2 |
| Friction | Two install stories (download the app, or curl the terminal tool). FAQ says no account; the install section says paste a meshpool key. Benchmarks are useful to an engineer and noise to a buyer. |
| Drop | Buyer who cannot tell which download is “the app”. |
| Delight | The “Honest limits” section is unusually clear, including the unsigned app and the large download. |

### 2. Install (Linux, this audit)

| | |
|---|---|
| Persona | Anyone on Linux following the one-liner |
| Steps | Run `install.sh`. It finds Python, copies the app, installs packages, writes the shim, edits `~/.bashrc`, and prints that a new terminal is required. |
| Time | Not a cold release download. With `MESHPOOL_SRC` and a warm pip cache, the script reached “meshpool is installed.” |
| Effort | 3 |
| Satisfaction | 2 |
| Friction | The command is not on `PATH` in the same terminal. The success text does not say this build will not check Excel or decks (UI-09). |
| Drop | Person who types `meshpool` in the same window and gets “command not found”, or who expects the desktop app. |
| Delight | The script’s own errors (checksum, missing curl) are written as sentences. This run did not hit them. |

### 3. First run, web

| | |
|---|---|
| Persona | Finance buyer |
| Steps | Open the UI. Read step 1 of 2. Paste nothing → error. Paste a bad key → “That key was not recognised.” Paste a working key → home. No step 2. |
| Time | First paint about 2.6 s from process start in this run. Empty-key error immediate. Bad key under 4 s. Local working key to home about 0.08 s (localhost, not meshpool.ai). |
| Effort | 4 |
| Satisfaction | 2 |
| Friction | UI-01, UI-03, UI-06. |
| Drop | No key, and no wish to open meshpool.ai. |
| Delight | The card is quiet, the errors are short, and the home that follows is understandable (`08-home-desktop.png`). |

### 4. First run, terminal

| | |
|---|---|
| Persona | Engineer, or a buyer who was told to paste the curl command |
| Steps | `meshpool setup`. Read “Three quick steps”. Get a key prompt titled “Choose how meshpool runs”. Press Enter. Browser errors. Prompt returns. |
| Time | Seconds to the first prompt. |
| Effort | 4 |
| Satisfaction | 2 |
| Friction | UI-11, UI-19. No “another API key”. |
| Drop | Enter-key user who then sees Chrome `ERROR:` lines and assumes install failed. |
| Delight | “Your key stays on this computer” is the right sentence. |

### 5. Connecting a key and a model

| | |
|---|---|
| Persona | Analyst with an existing API key; engineer comparing models |
| Steps | Web: choose “Another API key”, fill address, model, key. Or Settings → Key and connection, Models, Plan and billing. |
| Time | Local check was under a second. A remote check was not measured. |
| Effort | 4 for “another key”, 2 if you already know it is under Settings |
| Satisfaction | 2 |
| Friction | UI-05. Models page itself is clear: names, “Make default”, “reads images” (text captured from the Models tab). |
| Drop | Person who believes “No key yet” and signs up a second time. |
| Delight | “Show” on the key field works (type switched to text in the audit). Model list is human-readable. |

### 6. Running a task, and the check the user sees

| | |
|---|---|
| Persona | Buyer clicking the sample; analyst sending a sentence |
| Steps | Click “Try it on a sample”, or send a sentence. If the agent wants a tool, stop on the approval card. Read the cost line and the check line. |
| Time | “markdown demo” showed an assistant message in 1.86 s (test model). “Say hello…” was still on the approval card at 60.9 s. |
| Effort | 4 |
| Satisfaction | 2 |
| Friction | UI-07, UI-08, UI-12. There is no screen called “shadow eval”. The check is the footer line. |
| Drop | Buyer who will not click Allow on “Read hello.py and run a calculation?”. |
| Delight | “Answers can be wrong. Check what matters.” The markdown reply rendered a heading, a list, and a table without obvious breakage (`49-markdown-result.png`). |

### 7. Finance outputs (DCF, Excel, decks, spend)

| | |
|---|---|
| Persona | Analyst |
| Steps | Click the DCF starter or ask for a deck. `meshpool route` for an engineer. |
| Time | The DCF screenshot was taken after a 90 s wait that matched an older message first; do not treat 90 s as the model time. |
| Effort | 5 until a file is attached (UI-04) |
| Satisfaction | 1 in this run |
| Friction | No file asked for. Test-model result was “The answer is 42.” and `spend.docx` (UI-13). Terminal install will not recalculate formulas (UI-09). |
| Drop | Analyst who needed an Excel file and received a Word file with no explanation. |
| Delight | Route is fast and structured for an engineer. The file card has Undo (`33`). |
| Not claimed | A real DCF or a real deck from a paid model. Those were not run. |

### 8. Reading and sharing results

| | |
|---|---|
| Persona | Buyer the next hour |
| Steps | Open Artifacts, the file card, Usage. |
| Time | Instant once the pages load. |
| Effort | 2 |
| Satisfaction | 3 |
| Friction | UI-16. Artifacts empty state is good (`11-artifacts.png`): “Nothing made yet. Ask meshpool for a document, a sheet or a deck.” |
| Drop | Unlikely on an empty page. Likely if the only file is the wrong type (UI-13). |
| Delight | Artifacts explains that files open in their own app. Usage separates day, model, and source. |

### 9. Settings and caps

| | |
|---|---|
| Persona | Buyer who wants a ceiling; engineer who wants a model |
| Steps | Settings from the sidebar or Ctrl/Cmd+comma. Search. Advanced. |
| Time | Each main page painted in under a second. |
| Effort | 5 to find the cap |
| Satisfaction | 2 |
| Friction | UI-02, UI-05, UI-18, UI-21. |
| Drop | Buyer who cannot find a spending limit and closes the product. |
| Delight | Appearance is understandable (theme, text size, density, motion, contrast) and the theme icons have accessible names (`21-settings-01-appearance.png`). About shows 0.0.29 beta, “You have the latest version”, and automatic download (`21-settings-10-about.png`). |

### 10. Recovering from errors

| | |
|---|---|
| Persona | Anyone |
| Steps | Empty key, bad key, dropped stream, missing display during setup. |
| Effort | 2 for a bad key, 5 for the Chrome dump |
| Satisfaction | 3 for the key errors, 1 for the Chrome dump |
| Friction | UI-11, UI-22. |
| Drop | Terminal user who thinks the `ERROR:` lines mean the install is corrupt. |
| Delight | “That key was not recognised. Check you copied all of it.” |

### 11. Updating or uninstalling

| | |
|---|---|
| Persona | Anyone a week later |
| Steps | Settings → About → Check for updates. Then try to remove it. |
| Time | Update check returned “latest” in this run. |
| Effort | 2 to update, 5 to uninstall |
| Satisfaction | 3 for update, 1 for uninstall |
| Friction | UI-10. The apps menu (`26-apps-menu.png`) offers “Install the command line tool”, “Download meshpool apps”, and “Check for updates”. No remove. |
| Drop | Someone who wants it gone and types `meshpool uninstall`. |
| Delight | “Download updates automatically. An update that is ready installs when you quit meshpool, or when you press Restart.” |

### 12. Coming back the next day

| | |
|---|---|
| Persona | Anyone |
| Steps | Open the same origin again. |
| Time | One page load. |
| Effort | 1 |
| Satisfaction | 4 |
| Friction | The last chat opens immediately (`50-second-open.png`), which is right for continuity and surprising if they wanted a blank page. Onboarding does not return. |
| Drop | None observed. |
| Delight | The previous reply is there. No second signup. |

### 13. Windows user

| | |
|---|---|
| Persona | Windows finance buyer |
| Steps | Not executed. This machine is Linux. |
| Effort | Not scored |
| Satisfaction | Not scored |
| What the docs say they will hit | `docs/SETUP.md` section 3: run `Meshpool-Setup.exe`, click More info, then Run anyway, because the app is unsigned (`OWNER_ACTIONS.md` items 4–6). A PowerShell one-liner is the other path. `meshpool check` on Linux already says computer use “runs on macOS and Windows”, so a Windows user is the one who gets that feature. Office panel: `meshpool office status` here printed “Certificate: none yet (run: meshpool office install)”. A Windows user who wants the Excel task pane has that extra command. |
| Drop | SmartScreen, if they follow the download button and do not find “Run anyway”. That screen was not captured here. |
| Do not invent | No Windows screenshot, no SmartScreen timing, no installer click-through. |

### Persona scores (what they would feel)

| Persona | Where they stall | Effort | Satisfaction | Note |
|---|---|---|---|---|
| Non-technical finance buyer | UI-01, UI-02, UI-04, UI-07 | 5 | 1 | The home looks trustworthy. The path to a first paid click does not. |
| Analyst who wants a DCF or a deck | UI-04, UI-09, UI-13 | 4 | 1 | Routing knows the task is a spreadsheet. The UI does not hold the line when no file is attached. Real model output was not seen. |
| Engineer evaluating routing | `meshpool route`, Models, doctor vs check | 2 | 3 | `route` is immediate JSON. Doctor under-reports. The score dict in `reason` is internal. |
| Windows user | Unsigned install, then the same web UI | Not run | Not run | After the app is open, UI-01 through UI-08 apply. The SmartScreen steps are only in the setup guide. |

## Step-by-step first run (what actually happened)

Web, clean data folder, then a local test model so the key could succeed.

1. Start the UI. About 2.6 s later the browser shows “Step 1 of 2 / Choose what meshpool runs on”.
2. Press Continue with an empty key. Immediate: “Paste your API key first.”
3. Paste a bad key and Continue. Within 4 s: “That key was not recognised. Check you copied all of it.”
4. Choose “Another API key”. The previous key stays in the box (`06-onboard-custom.png`). Fill a working endpoint and Continue.
5. About 0.08 s later (localhost) the card is gone. Home: “Try it on a sample”, “Use my own files”, and four starters. Sidebar can still say “· No API key” for the rest of this session (UI-06).
6. Click a starter. The box fills. Nothing warns that no file is attached.
7. Click “Try it on a sample”. It sends immediately. This run’s reply was the test model’s echo, not a slide, with a cost under one cent (UI-12).
8. A later reopen shows the last chat and does not ask for a key again.

Terminal, clean data folder:

1. `meshpool setup` prints the banner and “Step 1 of 3”.
2. Enter with no key opens the signup URL and, here, a Chrome crash log, then asks again.
3. There is no folder prompt until a key is accepted. That later step was not completed, because completing it needs a key the audit did not spend.

Counted clicks to a first on-screen reply in the web app, after a key already exists: one click on “Try it on a sample”. Counted clicks to get a key into the product from a cold start: install, new terminal, setup, signup in a browser, create a key, paste, Continue. That is not one Enter.

## Prioritized UX changes (what would make people happy)

1. Land a new person on the home card without an account, with the cap already on and written in dollars.
2. Show the folder step the card already counts, and use the same steps in the terminal.
3. Put the spending cap on Plan and billing and in settings search. Stop the task at that cap and say so.
4. Make every starter either attach a file or admit it is a sample. Do not bill a click that says “starts right away” until the user has seen the cost and confirmed, unless the owner explicitly keeps item 15 in `OWNER_ACTIONS.md`.
5. Make Key and billing agree, and clear “No API key” the moment the key is saved.
6. When a check cannot run, say what and why on the line the user is already reading.
7. Tell Linux curl users, in the installer, that Excel and decks are checked in the desktop app.
8. Add uninstall that does not ask for an API key.
9. Keep the current home, empty states, dark theme, bad-key sentence, and “Answers can be wrong.”

## Recommended fix order

1. UI-03 and UI-19 together (one setup, the steps it counts). Wire `permStep`, quote the aria-label, mirror it in `onboard.py`.
2. UI-02 and UI-21 (default cap, move it, make search find it).
3. UI-01 and UI-11 (no forced signup; same “another key” choice; no browser crash text).
4. UI-05 and UI-06 (key copy and the stale badge).
5. UI-04, then UI-12 and UI-13 (do not send file prompts with no file; do not present the wrong file as success).
6. UI-07 and UI-08 (approval card, check line).
7. UI-09 and UI-10 (installer honesty, uninstall).
8. UI-16, UI-17, UI-18 (money format, doctor, permissions language).
9. UI-14, UI-15, UI-20, UI-22.

Repros to turn green, in `app/tests/test_audit_ui_repro.py`:

- `test_default_task_spend_cap_is_small_and_on`
- `test_web_onboarding_opens_the_folder_step_it_counts`
- `test_folder_step_aria_label_is_a_real_attribute`
- `test_cli_setup_offers_another_providers_key`
- `test_key_page_does_not_say_no_key_when_one_is_saved`
- `test_settings_search_finds_the_spending_limit`
- `test_uninstall_is_a_real_command`

All seven failed on this tree (`pytest tests/test_audit_ui_repro.py` from `app/` with `PYTHONPATH=.`).

## Owner-only items

These block a truthful “happy user” launch and cannot be fixed only in this repo.

1. **Apple and Microsoft signing** (`OWNER_ACTIONS.md` items 1–6 and the “Before you tell customers” list). Until then, Mac and Windows users hit Gatekeeper and SmartScreen. The setup guide already explains the clicks. Those clicks were not re-tested here.
2. **The dollar amount of the default cap.** The code should ship a small non-zero default (UI-02). The owner should name the number and whether it is per task, per day, or both.
3. **Whether “Try it on a sample” may spend money on the first click** (`OWNER_ACTIONS.md` item 15). It does spend, and the card says so. Confirm or change it.
4. **Gateway sign-in and pricing** (`OWNER_ACTIONS.md` items 11 and 12). Until the sign-in endpoints exist and the flags are on, the product cannot offer “Sign in with meshpool” as the one-Enter path. Until pricing info is on, setup “shows no number.”
5. **Privacy and terms URLs** (item 14). They returned HTTP 200 on 8 December 2026. Someone still needs to confirm the pages say what Settings implies.
6. **Arabic copy** (item 16). Not reviewed in this audit. The file is marked a machine draft. A native speaker is still required before an Arabic launch.
7. **A paid-model pass of one DCF and one deck** on a real machine with LibreOffice, after UI-04 is fixed. This audit cannot sign that output. Do not update the README benchmark table from the mock replies above.

## Screenshot index

| File | What it shows |
|---|---|
| `audit-artifacts/ui/01-onboard-mobile.png` | Onboarding at 390px |
| `audit-artifacts/ui/02-onboard-desktop.png` | Step 1 of 2 |
| `audit-artifacts/ui/03-onboard-empty-key.png` | Empty key error |
| `audit-artifacts/ui/04-onboard-bad-key.png` | Unrecognised key |
| `audit-artifacts/ui/05-onboard-focus.png` | Keyboard focus on the key card |
| `audit-artifacts/ui/06-onboard-custom.png` | Another API key; previous key still in the box |
| `audit-artifacts/ui/07-after-key.png` | Home, step 2 skipped |
| `audit-artifacts/ui/08-home-desktop.png` | Home at 1440px |
| `audit-artifacts/ui/09-dcf-starter-filled.png` | DCF prompt, no file |
| `audit-artifacts/ui/10-projects.png` | Projects empty |
| `audit-artifacts/ui/11-artifacts.png` | Artifacts empty |
| `audit-artifacts/ui/12-search.png` | Search dialog |
| `audit-artifacts/ui/15-scheduled.png` | Scheduled tasks empty |
| `audit-artifacts/ui/16-memory.png` | Memory |
| `audit-artifacts/ui/17-recap.png` | Recap empty |
| `audit-artifacts/ui/18-plugins.png` | Plugins catalog |
| `audit-artifacts/ui/19-code-mode.png` | Code mode |
| `audit-artifacts/ui/20-settings-open.png` | Settings shell |
| `audit-artifacts/ui/21-settings-00-account.png` | Profile |
| `audit-artifacts/ui/21-settings-01-appearance.png` | Appearance |
| `audit-artifacts/ui/21-settings-04-permissions.png` | Permissions, no folders |
| `audit-artifacts/ui/21-settings-10-about.png` | About and updates |
| `audit-artifacts/ui/26-apps-menu.png` | Install CLI / download apps |
| `audit-artifacts/ui/28-hello-result.png` | Approval card, clipped note |
| `audit-artifacts/ui/31-error-demo.png` | Partial reply and retry |
| `audit-artifacts/ui/33-dcf-result.png` | Test-model DCF turn |
| `audit-artifacts/ui/34-home-dark.png` | Dark theme |
| `audit-artifacts/ui/35-home-768.png` | 768px with sidebar open |
| `audit-artifacts/ui/40-fresh-home-with-key.png` | Home when the key existed at launch |
| `audit-artifacts/ui/42-sample-after.png` | Sample click, test-model reply |
| `audit-artifacts/ui/43-settings-key.png` | Key page says no key |
| `audit-artifacts/ui/45-settings-billing.png` | Plan and billing |
| `audit-artifacts/ui/46-settings-usage.png` | Usage |
| `audit-artifacts/ui/47-settings-search-budget.png` | Settings search for “budget” |
| `audit-artifacts/ui/48-settings-more-options.png` | Advanced fields |
| `audit-artifacts/ui/49-markdown-result.png` | A rendered reply |
| `audit-artifacts/ui/50-second-open.png` | Second open resumes the chat |
| `audit-artifacts/ui/cli-setup.txt` | Terminal setup, Enter, browser errors |
