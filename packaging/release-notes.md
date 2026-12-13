One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.34**
- **Valuations of Egyptian-listed companies change: read this before comparing with 0.0.33.** The risk-free rate is now the local government yield as published, with no country premium added on top (it counted the country twice), and Egypt's tax rate is the 22.5% statutory rate (the staff profit share was counted twice). Expect a lower WACC and a different value per share for every EGX model. `MH_RF_POLICY=damodaran` and `MH_EG_PROFIT_SHARE_TAX=1` give the old build.
- **DCFs start from the audited history.** For a listed company the build reads the audited annual reports and the latest interim statements, six years back. A results release given as "the statements" no longer replaces them. `MH_DCF_AUDITED=0` turns it off.
- **A fuller DCF workbook.** New tabs: Three statements (tied to the DCF, the balance sheet ties by construction), Fixed assets by asset class, Debt schedule, Working capital, Cost structure, Segments (from the results release) and Notes with page references. The bridge takes off leases, minorities, staff obligations and dividends paid since the year end, and the debt weight follows the company's own market values when they differ from the industry average.
- **Checks year by year.** Cash in the cash flow statement ties to the balance sheet after bank overdrafts in every year, and only a year that does not tie is marked. Share prices for Cairo and Gulf listings fall back to a second free source when the first is out of date.
- **"Make me a DCF for ..."** in a chat goes to the spreadsheet tools, not a code reply.
- **Decks without overlaps.** Cycle step badges sit clear of the arrows and inside the diagram, and a new check finds short labels that run into each other when drawn (axis ticks such as 1,000,000 and 10,000,000) so the page is fixed before it is sent. Complete phrases that end on a small word ("0.49% of that", "the water we draw on") are no longer reported as cut off, so a good deck is not marked not ready to send.
- **White space, not grey boxes.** Panels, callouts and row bands are drawn open on white, with a rule under each heading; layout and type sizes are unchanged. Arrows and lines never have shadows, and a step or row that has an icon no longer gets a number beside it. A cover listing the deck's sections sizes each line to fit, so long section titles no longer run into each other. `MH_PANEL_BOXES=1` brings the grey boxes back and `MH_ICON_NUMBERS=1` the numbers.
- **Black text, plain axes.** Text on slides and in charts is black, never grey, and chart axes are a line only, without tick marks. `MH_GREY_TEXT=1` and `MH_AXIS_TICKS=1` bring the old look back.
- **Flow and matrix slides.** The text of a flow step is written into its chevron, so it moves and edits with the shape. A long footnote on a dense matrix no longer runs past its box.
- **Fuller slides.** Each slide has one composition that fills its body, and a render check stops slides with dead space. Shares of one whole are drawn as a waffle, area squares or a doughnut; shares of different wholes as 0-100% tracks; figures keep their icons.
- **More slides from your templates.** Every slide kind searches every template in every library by its structure; round and tall layouts are drawn at their own width with the words beside them; part-of-whole slides can use dot-grid templates with their own shares. Cycles, pyramids, funnels and other diagrams now come from the built-in slide library first, re-counted to your content and drawn in your theme's colours with the library's sample text, logos and colours left out. If a library slide fails a layout check (dead space, overlap, text past its box), that slide is drawn natively instead before the deck is sent. Tables take their header, banding and rule style from the library's table designs. A SWOT keeps a matrix layout, and titles longer than two lines are cut to their lead clause, keeping the figure. `MH_LIBRARY_DIAGRAMS=0` draws diagrams natively as in 0.0.33.
- **A deck-library skill and one index over every slide asset.** Layouts, parts of layouts, chart styles and icons from every library are filed once in your data folder, so the agent can look up a layout by what a slide needs and re-count or re-space it. Decks built without the skill are drawn as before. The index is built in the background the first time it is needed. `MH_ASSET_REGISTRY=0` turns it off.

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
