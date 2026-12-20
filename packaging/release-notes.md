One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.45**
- **Slide polish from a live market-entry deck.** We built a 9-slide go/no-go deck end to end, rendered every page and fixed what a partner would have sent back.
  - A deck trimmed to the slide count you asked for keeps a slide on every section your brief lists. Before, a brief that asked for "the options compared" and "what buyers need" lost exactly those two slides and kept a second slide on a point it never asked for.
  - Big numbers in euro, pound and other currency codes read the way you write them: "EUR 640m", not "640 EUR m".
  - A market-sizing chart no longer draws a band at a made-up value. A "SOM" of EUR 1m added only so the band could be drawn, when the sources give none, is left out, and the AI is told not to invent one.
  - The storyline treats the brief's "Include:" list as a checklist: every section it names gets a slide before any section gets a second one. A plan that left out "risks and mitigations" now holds it.
  - An executive summary point added from a section's slide no longer starts with that slide's topic label ("Group ARR | Lumora is ...").
  - The cover no longer repeats its topic ("Germany entry | Lumora Software | ...").
  - An options comparison the AI filled with amounts and words (EUR 18m, "Year 5") instead of scores is drawn as a table, not as Harvey balls that showed nothing.
  - A line chart over only two or three periods is drawn as columns, not as a page of bare numbers, and those numbers keep their currency ("EUR 84m", not "84m").
  - A difference arrow the app adds on its own is left out of a short chart, so the bars keep their height. Before, the arrow's headroom flattened them to slivers.
  - A slide that mentions markets in passing no longer counts as the market-size slide, so trimming keeps the slide that sizes the market.
  - Notes beside a chart keep a company name's capital letter ("15%: Tessaro list price below ours", not "tessaro") and no longer repeat a share the chart already shows.

**Known issues**
- Windows: a file whose full path is longer than 260 characters may not open or save. Move the project to a shorter folder path.
- Mac: in a long session LibreOffice can still, rarely, stop with an "uncaught exception". It was not seen in our 0.0.32 tests. meshpool retries once in a fresh LibreOffice and still delivers the file.
- Mac: the deck checks measure text set in Segoe UI with a slightly wider font, so a deck can get a "text runs past its box" note that PowerPoint would not show. The deck itself is unchanged.

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([get one at meshpool.ai](https://meshpool.ai)) or your own OpenAI-compatible key. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
