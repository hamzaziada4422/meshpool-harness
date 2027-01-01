<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="app/meshpool_harness/ui/brand/logo-dark.png">
    <img src="app/meshpool_harness/ui/brand/logo-light.png" alt="meshpool" width="360">
  </picture>
</p>

<p align="center">Buying for a team? See <a href="https://meshpool.ai">meshpool.ai</a> for plans and pricing.</p>

<h1 align="center">meshpool</h1>

<p align="center"><strong>An agent for code and office work that runs on your own computer, with the model you choose.</strong></p>

<p align="center">
  <a href="https://github.com/hamzaziada4422/meshpool-harness/releases"><img alt="Latest version (beta)" src="https://img.shields.io/github/v/release/hamzaziada4422/meshpool-harness?include_prereleases&label=version%20(beta)&color=1670E8"></a>
  <img alt="Mac, Windows and Linux app" src="https://img.shields.io/badge/app-Mac%20%7C%20Windows%20%7C%20Linux-16181D">
  <img alt="Command line on macOS, Linux and Windows" src="https://img.shields.io/badge/CLI-macOS%20%7C%20Linux%20%7C%20Windows-16181D">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-16181D"></a>
</p>

meshpool is a cheaper way to run the models you already use. On the same model it solved 326 of 357 benchmark tasks against Codex CLI's 322, at 0.51x to 0.94x of Codex's cost per solved task, and it was faster on five of the eight suites ([how it compares](#how-it-compares-with-codex)).

It builds on open-source agents: the memory layer of Hermes Agent, the long-task layer of OpenHands, the coding and debugging engine of Codex CLI, and Hermes' sub-agents, with Pi, Hermes, Codex and OpenCode in the app as well ([what it takes from each project](docs/OPEN_SOURCE.md)). The one agent codes, researches with sources, and writes real Word, Excel (with live formulas), PowerPoint and PDF files that are checked before you get them. It runs on your own computer, with any model on the meshpool endpoint, your own OpenAI-compatible key, or your ChatGPT plan. Your chats, files, memory and keys are stored on your computer. What the model needs to answer is sent to it through meshpool ([exactly what goes where](docs/DATA.md)). It asks before real destruction or sending something private, and you can switch to Ask any time.

> [!NOTE]
> **meshpool is a beta (currently 0.0.57).** Sign in with your meshpool account to start: there is no API key to paste.

## Start here

Quick start, three lines on Mac or Linux (Windows: the [install section](#install)). No account is needed for the first report:

```sh
curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh
meshpool shadow --sample
meshpool
```

The second line prints a cost report on clearly labelled sample usage, with no model call. The third signs you in to your meshpool account once, then you can work.

| If you want to | Read |
|---|---|
| Install the app or the terminal command | [Install](#install), then the [setup guide](docs/SETUP.md) |
| Sign in and choose a model | [Connecting meshpool](docs/setup/connecting-a-model.md) |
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

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once: the [setup guide](docs/SETUP.md) shows each step with pictures. On first launch, press **Sign in with meshpool** and sign in with your meshpool account ([meshpool.ai](https://meshpool.ai)). There is nothing to copy or paste.

**Linux app.** Unpack the download, then run `~/.local/share/Meshpool/install.sh` to add the menu entry and the `meshpool` command (for your user only):

```sh
tar -xzf ~/Downloads/Meshpool-Linux-x64.tar.gz -C ~/.local/share
```

**Command line** (macOS, Linux, Windows): install, then type `meshpool` in any project folder.

```sh
curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh
```

```powershell
irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
```

The command line install is the terminal version: it cannot recalculate Excel formulas or render decks, because it does not carry LibreOffice. The app does. To install the app with a command instead of the download button, on a Mac add `| bash -s -- --app` to the line above (use `bash`, not `sh`), and on Windows run `$env:MESHPOOL_APP = "1"; irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex`. On Linux the app is the tar.gz above. To remove the terminal install: `meshpool uninstall` (your data stays).

**No key yet?** `meshpool shadow` prices usage offline: no key, no account, no model call. It reads a file of token counts or your own usage ledger and never invents numbers; `meshpool shadow --sample` shows an example, clearly labelled as one.

## What it does

| Work | What you get |
|---|---|
| **Code** | It reads your project, makes the change, runs the tests and shows every edit as a diff you can undo. |
| **Documents and decks** | It reads, edits and creates Word, PowerPoint and PDF files, built as real editable files and checked before you get them. Add your own slide templates and it uses them. |
| **Spreadsheets** | Excel models with live formulas, recalculated and checked. |
| **Data and research** | Answers and charts from CSV and Excel files, and web research with sources. |
| **Any agent, any model** | meshpool's own agents, Hermes, Codex and OpenCode (Codex and OpenCode are installed on first use) ([providers](docs/PROVIDERS.md)), 67 connectors, any MCP server, skills, memory you can see and edit, goals, scheduled tasks and sub-agents. |
| **Other apps** | Zed, JetBrains and T3 Code through `meshpool acp` ([setup](docs/setup/acp.md)). |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/home-dark.png">
    <img src="docs/screenshots/home.png" alt="meshpool: a new chat in Work mode, with starters for documents, spreadsheets, decks and research" width="900">
  </picture>
</p>

## How it works

1. **Pick.** In Auto, meshpool picks the agent that suits each request and sizes the effort to it. Your model stays the one you chose.
2. **Do.** It works in the folder you give it and asks before real destruction or sending something private (you can switch to Ask any time). Files stay on your computer, and the parts the agent reads go to the model ([details](docs/DATA.md)).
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
- **Office-7 is the 0.0.16 route.** The later office route is measured separately in [docs/COST.md](docs/COST.md); the two are not mixed here, and both wait for a remeasure before this headline changes.
- **Scope.** These results come from one model (DeepSeek V4.1 Flash) and, for some suites, public samples. They show how the two harnesses compare on that model, not on every model.
- **Raw data** and method: [docs/results](docs/results) and [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Questions people ask

### Does it work with any model?
Any model on your meshpool account. In the app it can also run Hermes, Codex and OpenCode as its agents. Codex and OpenCode download the first time you use them.

### Where do my files go?
They stay on your computer. Chats, memory and files live in meshpool's data folder. The model you choose sees what you send it.

### Do I need a meshpool account?
Yes. You sign in with it, and it gives you every model in one place. `meshpool shadow` needs no account at all.

## Honest limits

- **It is a beta.** Things break. **Copy diagnostics** in Settings, About and updates copies your version, system details and the errors the app met, never your chats or files. In a terminal, `meshpool doctor` checks your settings files, LibreOffice, disk space, sign-in and connection, and says what to do.
- **Not signed by Apple or Microsoft yet.** Your computer asks you to confirm it once.
- **The download is large,** because it carries what it runs: LibreOffice, a browser, Python and Node. The [releases page](https://github.com/hamzaziada4422/meshpool-harness/releases) shows the size for each computer. Add-on servers that download on first use are pinned to one version.
- **Scanned pages.** The Windows and Linux apps read scanned PDFs and pictures on your computer, with nothing to install. The Mac app does not have this part, and neither does the terminal install: there, your model reads those pages.
- **`meshpool acp` has not been checked inside Zed, JetBrains or T3 Code yet.** The protocol itself is tested end to end on every test run ([what is checked](docs/setup/acp.md#what-is-checked)).
- **The benchmarks** use one model (DeepSeek V4.1 Flash) and public samples of some suites. Read the losses as well as the wins.

## More

- **Next:** check the terminal command and `meshpool acp` on real Macs and Windows PCs and inside Zed and JetBrains (the protocol itself is tested on every run). The terminal app has the Git, pull request and CI panels as `/git`, `/pr` and `/ci`.
- **Developers:** `cd app && pip install -r requirements.txt && python -m meshpool_harness ui`.
- **License:** Apache 2.0 ([LICENSE](LICENSE)).
- **Open source:** what meshpool took from other projects, and how, is in [docs/OPEN_SOURCE.md](docs/OPEN_SOURCE.md).
- **The built-in slide library is not open source.** The think-cell slide layouts, chart styles and icons in `app/engines/forge/data/slide-library` are included with think-cell's permission. They are not covered by the Apache 2.0 license and may not be reused outside meshpool. If you fork or redistribute meshpool, remove that folder or get think-cell's permission.
- **Credits:** meshpool bundles open-source software under its own licenses ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). The meshpool name and logo belong to meshpool.
