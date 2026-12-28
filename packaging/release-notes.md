One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.56**
- **A loss is drawn as a loss.** In the preview and in PDFs, a negative bar could stand above the axis, so a loss of 640 looked like a profit of 640, and a bridge below zero was empty or upside down. The figures in the files were right, the picture was not. Charts that meshpool makes in decks and workbooks are now drawn the right way, and their axes no longer cut a loss off.
- **One figure has one value on every slide.** The slides of a deck are compared with each other, and a new deck written slide by slide is also read once for statements that cannot both be true. If two slides disagree, the reply names them. The deck is not changed for it, so look at those slides. The reading adds up to about 35 seconds to a deck.
- **A file you attached is never called missing.** A message with a Word file attached could be answered with "I could not find a usable file". A file that was promised and not saved is asked for once more, and if it still isn't there you get a "Make it now" button.
- **"Give me that as a PDF" converts the file you have**, with the same layout. Before, it could write a new PDF that looked different.
- **Arabic pages:** a title or heading that stands on the wrong side is now found by the check.
- **Smaller repairs.** Slide titles no longer break inside an amount ("EGP" / "95m"), a deck whose figures are right gets no warning under it, and the guide on company sales now covers taking net debt off the price.

**0.0.55 brought** finance work that is thought through before it is written, decks written slide by slide, fewer needless messages from the app, and Arabic pages that read from the right. The [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md) lists it all.

**Known issues**
- A chart in a file you bring yourself, or in one a script writes without meshpool's own helpers, can still show a negative bar above the axis in the preview and the PDF. The file itself is right.
- The comparison of slides is careful on purpose and does not find every contradiction. A long deck may not be read in time; the reply then says so.
- The finance work was tried with a small test model. The default model has not been measured on finance work yet: read a paper or a model before you send it on.
- A deck takes minutes, not seconds, and a long one can take more than ten.
- The last check of a deck reads what can be worked out from a table. In a deck with no table and no document of yours, facts come from the model or its web sources: read them before you send it.
- Windows: a file whose full path is longer than 260 characters may not open or save. Move the project to a shorter folder path.
- Mac: in a long session LibreOffice can still, rarely, stop with an "uncaught exception". It was not seen in our 0.0.32 tests. meshpool retries once in a fresh LibreOffice and still delivers the file.
- Mac: the deck checks measure text set in Segoe UI with a slightly wider font, so a deck can get a "text runs past its box" note that PowerPoint would not show. The deck itself is unchanged.

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, sign in with your meshpool account ([create one at meshpool.ai](https://meshpool.ai)). There is nothing to copy or paste. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
