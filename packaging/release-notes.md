One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**New in 0.0.24**
- **Slides that hold up.** "Make a slide" now makes a real, editable PowerPoint slide (it used to draw a picture). One slide means one slide. A market sizing slide shows TAM, SAM and SOM as nested circles, and its numbers are checked before it is drawn: the tiers must nest and every sum, share and conversion must hold. A sized market without sources is sized from assumptions that are labelled, with the method on the slide.
- **Charts draw as what you asked for.** Mekko, 100% stacked, doughnut, pie, scatter, combo, tornado and area charts no longer come out as plain columns. Bar, column and line charts can carry stack totals, CAGR arrows, difference arrows (dashed when implied), level differences, value lines and sum brackets. New: Venn diagrams, KPI rings and progress bars.
- **Your own slide library.** Add your templates in Settings, Slide library, or with `meshpool library add PATH`. meshpool imports the slides, chart styles and icons, keeps them on your computer, and uses a layout from them only when it beats its own on the checks.
- **Checks you can trust.** Each deck is checked for overlaps, text crossing shapes, low contrast, empty space and numbers that do not add up. A rule you state in a chat, such as no gray text, holds for the rest of the chat. A check that could not run says "not checked" and why; it is never passed off as fine, and the answer cannot claim "no overlaps" when a check found one. Slide previews and the checks that ran show under the answer. Check pictures stay out of your folder.
- **Revisions go through the deck engine.** "Fix the funnel" or "the numbers don't add up" rebuilds the slide with the same layout and your rules, instead of moving shapes by hand.
- **LibreOffice on a Mac.** It starts with a clean environment, gets more time on its first start, replaces a background copy that died, uses its own profile even when your LibreOffice is open, and clears the download mark macOS puts on it. When it still fails, the reason is in plain words.
- **Models and cost.** The model chip names the model (for example DeepSeek V4.1 Flash). meshpool's own models have prices and names, Usage shows what you saved against provider list prices where a list price is known, and the key check shows what the key has spent, with a link to add credit.
- **Sturdier.** The memory and sequential-thinking servers start again after a stale npm cache, and any add-on server that cannot start says so. An outage stops once with Try again; only scheduled tasks keep retrying. No browser is left running after meshpool closes, and the app only uses its own browser. Idle Pi and Hermes chats give their helpers back after 2 minutes. Settings and the first page load faster.
- **Long tasks hold up better, after OpenHands.** meshpool's own agent now stops a web, MCP or sub-agent call that keeps repeating (the same result 3 times, 3 failures, or two calls taking turns), and its handoff notes roll forward across summaries so the plan, files and errors from the first steps stay. Both are automatic. OpenHands itself ships as an engine for long coding tasks: measured on 14 multi-file and refactoring tasks it solved 13 against meshpool code's 10, at 1.8 times the cost, so Auto does not use it yet and it stays out of the agent menus until it costs less. Codex and OpenCode now run in the installed app, installed on first use.
- **Smaller things.** Replies have no em dashes and act instead of offering when the next step is clear. The Mac app has Window and Help menus. A large data folder gets one prompt to set how long chats are kept. Skills that cannot be read are listed by name. One warning when every step of a turn failed. meshpool is now open source under the Apache 2.0 license.
- **Not yet checked on a real machine:** the LibreOffice and browser fixes on a Mac, the Mac menus, Pi and Hermes giving their helpers back with the real agents, Codex, OpenCode and the OpenHands engine inside the installed app on a Mac or Windows, and a rolling model summary for long tasks, which stays off until it is measured on one.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([meshpool.ai](https://meshpool.ai)) or sign in with ChatGPT. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
