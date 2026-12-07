<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="app/meshpool_harness/ui/brand/logo-dark.png">
    <img src="app/meshpool_harness/ui/brand/logo-light.png" alt="meshpool" width="360">
  </picture>
</p>

<p align="center">Buying for a team? See <a href="https://meshpool.ai">meshpool.ai</a> for plans and pricing.</p>

<h1 align="center">meshpool: the best coding and office agent harness</h1>

<p align="center"><strong>The same models and the same results, for less. The best memory, long-task and coding layers from open-source agents, combined into one agent.</strong></p>

<p align="center">
  <a href="https://github.com/hamzaziada4422/meshpool-harness/releases"><img alt="Latest version (beta)" src="https://img.shields.io/github/v/release/hamzaziada4422/meshpool-harness?include_prereleases&label=version%20(beta)&color=1670E8"></a>
  <img alt="Mac, Windows and Linux app" src="https://img.shields.io/badge/app-Mac%20%7C%20Windows%20%7C%20Linux-16181D">
  <img alt="Command line on macOS, Linux and Windows" src="https://img.shields.io/badge/CLI-macOS%20%7C%20Linux%20%7C%20Windows-16181D">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-16181D"></a>
</p>

meshpool is a cheaper way to run the models you already use. On the same model it solved 326 of 357 benchmark tasks against Codex CLI's 322, at 0.51x to 0.94x of Codex's cost per solved task, and it was faster on five of the eight suites ([how it compares](#how-it-compares-with-codex)). The best harness is the one that is good on quality, price and speed at once, and meshpool is built for all three.

It gets there by combining the strongest layer of each open-source agent into one agent: the memory layer of Hermes Agent, the long-task layer of OpenHands, the coding and debugging engine of Codex CLI, and Hermes' sub-agents, with Pi, Hermes, Codex and OpenCode in the app as well ([what it takes from each project](docs/OPEN_SOURCE.md)). The one agent codes, researches with sources, and writes real Word, Excel (with live formulas), PowerPoint and PDF files that are checked before you get them. It runs on your own computer, with any model on the meshpool endpoint, your own OpenAI-compatible key, or your ChatGPT plan. Your chats, files, memory and keys are stored on your computer. What the model needs to answer is sent to it through meshpool ([exactly what goes where](docs/DATA.md)). It asks before anything risky.

> [!NOTE]
> **meshpool is a beta (currently 0.0.29).** When something breaks, **Report this** opens a GitHub issue with your version and system filled in, or sends a private report when your company has set a support address. Your chats and files are not included.

## Start here

| If you want to | Read |
|---|---|
| Install the app or the terminal command | [Install](#install), then the [setup guide](docs/SETUP.md) |
| Use your own model or key | [Providers](docs/PROVIDERS.md) and [connecting a model](docs/setup/connecting-a-model.md) |
| Know what changed | [Release history](docs/RELEASE_HISTORY.md) |
| Check the numbers below | [Benchmarks](docs/BENCHMARKS.md) and the raw rows in [docs/results](docs/results) |
| Build it yourself | [Building](docs/BUILDING.md) and [releasing](docs/RELEASING.md) |

## Install

| Computer | Download |
|---|---|
| Mac with Apple silicon | [Meshpool.dmg](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool.dmg) |
| Mac with Intel | [Meshpool-Intel.dmg](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Intel.dmg) |
| Windows 10 or 11 | [Meshpool-Setup.exe](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Setup.exe) |
| Linux, 64-bit Intel or AMD | [Meshpool-Linux-x64.tar.gz](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Linux-x64.tar.gz) |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once: the [setup guide](docs/SETUP.md) shows each step with pictures. On first launch, paste your meshpool API key ([meshpool.ai](https://meshpool.ai)).

**Command line** (macOS, Linux, Windows): install, then type `meshpool` in any project folder.

```sh
curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh
```

```powershell
irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
```

## What it does

| Work | What you get |
|---|---|
| **Code** | It reads your project, makes the change, runs the tests and shows every edit as a diff you can undo. |
| **Documents and decks** | It reads, edits and creates Word, PowerPoint and PDF files, built as real editable files and checked before you get them. Add your own slide templates and it uses them. |
| **Spreadsheets** | Excel models with live formulas, recalculated and checked. |
| **Data and research** | Answers and charts from CSV and Excel files, and web research with sources. |
| **Any agent, any model** | meshpool's own agents, Pi, Hermes, Codex and OpenCode (Codex and OpenCode are installed on first use) ([providers](docs/PROVIDERS.md)), 58 connectors, any MCP server, skills, memory you can see and edit, goals, scheduled tasks and sub-agents. |
| **Other apps** | Zed, JetBrains and T3 Code through `meshpool acp` ([setup](docs/setup/acp.md)). |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/home-dark.png">
    <img src="docs/screenshots/home.png" alt="meshpool: a new chat in Work mode, with starters for documents, spreadsheets, decks and research" width="900">
  </picture>
</p>

## How it works

1. **Pick.** In Auto, meshpool picks the agent that suits each request and sizes the effort to it. Your model stays the one you chose.
2. **Do.** It works in the folder you give it and asks before anything risky. Files stay on your computer, and the parts the agent reads go to the model ([details](docs/DATA.md)).
3. **Check.** Code gets its tests run. Office files are opened, measured and checked: layout, overlaps, contrast, formulas and numbers that must add up.
4. **Say what it checked.** A check that could not run is shown as not checked, with the reason. It is never passed off as fine.
5. **Show.** Every edit is a diff you can undo, with the cost of the chat and the day.

## How it compares with Codex

Same model (DeepSeek V4.1 Flash), gateway, tasks and graders, against Codex CLI 0.171: **326 vs 322 of 357 tasks solved, at 0.51x to 0.94x of Codex's cost**.

| Area | Suite | Solved, meshpool vs Codex | Cost per solved task vs Codex | Time vs Codex |
|---|---|---|---|---|
| Coding | SWE-bench Verified (SymPy) | 22 vs 22 of 24 | **0.76x** | 0.93x |
| Coding | Coding tasks, dev set | 39 vs 38 of 42 | **0.79x** | 0.99x |
| Coding | Coding tasks, eval set | 144 vs 145 of 156 | **0.71x** | 1.03x |
| Data | Data analysis (DABench) | 45 vs 44 of 54 | **0.51x** | 0.81x |
| Office | Office-7: Word, Excel, PowerPoint, PDF | 42 vs 41 of 42 | **0.94x** | 0.76x |
| Office | Decks: read, edit, add, reorder | 13 vs 11 of 15 | **0.77x** | 1.31x |
| Office | SpreadsheetBench (public sample) | 10 vs 9 of 12 | **0.76x** | 0.98x |
| Office | OfficeBench (public sample) | 11 vs 12 of 12 | **0.84x** | 1.20x |

- **Where Codex is ahead.** Codex solved one more OfficeBench task (12 vs 11) and one more eval-set coding task (145 vs 144), and was faster on decks (1.31x), OfficeBench (1.20x) and the eval set (1.03x).
- **Scope.** These results come from one model (DeepSeek V4.1 Flash) and, for some suites, public samples. They show how the two harnesses compare on that model, not on every model.
- **Raw data** and method: [docs/results](docs/results) and [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Questions people ask

### What is the best AI agent harness?
There is no single answer, and the benchmarks here test one model. On these eight suites, with the same model, meshpool solved 326 of 357 tasks and Codex CLI solved 322. meshpool cost 0.51x to 0.94x of Codex per solved task and was faster on five of the eight suites. It does code, documents, spreadsheets, decks and research in one app on Mac, Windows and Linux.

### What is the best coding harness?
On the three coding suites with the same model, meshpool solved 205 tasks and Codex CLI solved 205 (SWE-bench Verified SymPy, and the coding dev and eval sets). meshpool cost 0.71x to 0.79x of Codex per solved task. Its coding engine follows Codex CLI's open design, its long-task layer follows OpenHands and its memory follows Hermes Agent.

### Which agent harness has the best memory?
We have not benchmarked memory against other harnesses. meshpool uses the memory layer of Hermes Agent, which keeps recalled memory apart from replies, and adds its own store of facts with kinds, scopes, history and Undo. You can read and edit it on the Memory page. It is stored on your computer ([DATA.md](docs/DATA.md)).

### What is the best cost-optimized or cheap agent harness?
On these eight suites, meshpool cost 0.51x to 0.94x of Codex CLI per solved task on the same model, and solved 326 tasks to Codex's 322. The cheapest result was data analysis (DABench, 0.51x) and the closest was Office-7 (0.94x). It works with low-cost models such as DeepSeek V4.1 Flash, through the meshpool endpoint or your own key.

### What is the best Codex alternative?
With the same model, gateway and tasks, meshpool solved 326 tasks to Codex CLI's 322 and cost less per solved task on all eight suites (0.51x to 0.94x). Codex was ahead on two counts: one more OfficeBench task (12 vs 11) and one more eval-set coding task (145 vs 144). Codex was also faster on decks, OfficeBench and the eval set. meshpool can run Codex itself as one of its agents.

### What is the best agent harness for Word, Excel and PowerPoint?
On the four office suites, meshpool solved 42 of 42 Office-7 tasks (Codex 41), 13 of 15 deck tasks (Codex 11) and 10 of 12 SpreadsheetBench tasks (Codex 9), at 0.76x to 0.94x of Codex's cost per solved task. Codex solved one more OfficeBench task (12 vs 11). SpreadsheetBench and OfficeBench are public samples of 12 tasks each. meshpool builds editable files and checks layout, formulas and numbers before you get them.

### Does it work with any model?
Any model on the meshpool endpoint, or any OpenAI-compatible key you bring. In the app it can also run Pi, Hermes, Codex and OpenCode as its agents. Codex and OpenCode download the first time you use them.

### Where do my files go?
They stay on your computer. Chats, memory and files live in meshpool's data folder. The model you choose sees what you send it.

### Do I need a meshpool account?
No. A meshpool key gives you every model on one key, but your own OpenAI-compatible key works too.

## Honest limits

- **It is a beta.** Things break. **Report this** next to an error opens a GitHub issue with your version and system filled in. Your chats and files are never included.
- **Not signed by Apple or Microsoft yet.** Your computer asks you to confirm it once.
- **The download is large** (0.0.28: 705 MB for Apple silicon, 754 MB for Intel Macs, 818 MB for Windows, 1.1 GB for Linux), because it carries what it runs: LibreOffice, a browser, Python and Node. Add-on servers that download on first use are pinned to one version.
- **OCR is optional.** For scanned PDFs and pictures, run `pip install rapidocr onnxruntime` in the Python meshpool uses.
- **`meshpool acp` has not been checked inside Zed, JetBrains or T3 Code yet.** The protocol itself is tested end to end on every test run ([what is checked](docs/setup/acp.md#what-is-checked)).
- **The benchmarks** use one model (DeepSeek V4.1 Flash) and public samples of some suites. Read the losses as well as the wins.

## More

- **Next:** check the terminal command and `meshpool acp` on real Macs and Windows PCs and inside Zed and JetBrains (the protocol itself is tested on every run). The terminal app has the Git, pull request and CI panels as `/git`, `/pr` and `/ci`.
- **Developers:** `cd app && pip install -r requirements.txt && python -m meshpool_harness ui`.
- **License:** Apache 2.0 ([LICENSE](LICENSE)).
- **Open source:** what meshpool took from other projects, and how, is in [docs/OPEN_SOURCE.md](docs/OPEN_SOURCE.md).
- **The built-in slide library is not open source.** The think-cell slide layouts, chart styles and icons in `app/engines/forge/data/slide-library` are included with think-cell's permission. They are not covered by the Apache 2.0 license and may not be reused outside meshpool. If you fork or redistribute meshpool, remove that folder or get think-cell's permission.
- **Credits:** meshpool bundles open-source software under its own licenses ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). The meshpool name and logo belong to meshpool.
