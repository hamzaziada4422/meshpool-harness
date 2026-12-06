<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="app/meshpool_harness/ui/brand/logo-dark.png">
    <img src="app/meshpool_harness/ui/brand/logo-light.png" alt="meshpool" width="360">
  </picture>
</p>

<h1 align="center">meshpool</h1>

<p align="center"><strong>An agent for code and office work that runs on your own computer, with the model you choose.</strong></p>

<p align="center">
  <a href="https://github.com/hamzaziada4422/meshpool-harness/releases"><img alt="Latest version (beta)" src="https://img.shields.io/github/v/release/hamzaziada4422/meshpool-harness?include_prereleases&label=version%20(beta)&color=1670E8"></a>
  <img alt="Mac, Windows and Linux app" src="https://img.shields.io/badge/app-Mac%20%7C%20Windows%20%7C%20Linux-16181D">
  <img alt="Command line on macOS, Linux and Windows" src="https://img.shields.io/badge/CLI-macOS%20%7C%20Linux%20%7C%20Windows-16181D">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-16181D"></a>
</p>

meshpool writes code and makes real Word, Excel, PowerPoint and PDF files, then checks them before you get them. It is good at four things:

- **Office files that are checked.** Decks, documents and spreadsheets are built as real, editable files. Layout, overlaps, contrast, formulas and totals are checked, and anything that could not be checked is shown as not checked.
- **Memory you can see.** What meshpool remembers is on a Memory page you can read, edit and undo. It stays on your computer.
- **Cost you can see.** Every chat shows what it cost, and so does every day.
- **Your computer, your model.** It runs locally and works with any model on the meshpool endpoint or your own OpenAI-compatible key. Your files stay on your computer, and it asks before anything risky.

> [!NOTE]
> **meshpool is a beta (currently 0.0.28).** When something breaks, **Report this** opens a GitHub issue with your version and system filled in. Your chats and files are never included.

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

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once: the [setup guide](docs/SETUP.md) shows each step with pictures. On first launch, paste a meshpool API key ([get one at meshpool.ai](https://meshpool.ai)) or your own OpenAI-compatible key.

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
2. **Do.** It works in the folder you give it and asks before anything risky. Your files stay on your computer.
3. **Check.** Code gets its tests run. Office files are opened, measured and checked: layout, overlaps, contrast, formulas and numbers that must add up.
4. **Say what it checked.** A check that could not run is shown as not checked, with the reason. It is never passed off as fine.
5. **Show.** Every edit is a diff you can undo, with the cost of the chat and the day.

## How it compares with Codex

On the same model, meshpool and Codex CLI solve about the same number of tasks, and meshpool cost less per solved task on every suite. In all, meshpool solved 344 and Codex 349 of 378 task runs, at 0.51x to 0.94x of Codex's cost per solved task. The table is from meshpool 0.0.16 against Codex CLI 0.171, both on DeepSeek V4.1 Flash, on the same gateway and graders. Later releases have not been measured again.

| Suite | Tasks x runs | Solved, meshpool vs Codex | Cost per solved task vs Codex | Time vs Codex |
|---|---|---|---|---|
| SWE-bench Verified (SymPy) | 12 x 2 | 22 vs 22 | 0.76x | 0.93x |
| Coding tasks, dev set | 21 x 2 | 39 vs 38 | 0.79x | 0.99x |
| Coding tasks, eval set and harder sets | 78 x 2 | 144 vs 145 | 0.71x | 1.03x |
| Data analysis (DABench and data tasks) | 27 x 2 | 45 vs 44 | 0.51x | 0.81x |
| Office-7: Word, Excel, PowerPoint, PDF | 7 x 6 | 42 vs 41 | 0.94x | 0.76x |
| SpreadsheetBench (public sample) | 6 x 6 | 31 vs 35 | 0.90x | 1.07x |
| OfficeBench (public sample) | 4 x 6 | 21 vs 24 | 0.83x | 0.87x |

**Where Codex is ahead.** Codex solved more SpreadsheetBench runs (35 vs 31), OfficeBench runs (24 vs 21) and one more eval-set coding run (145 vs 144), and was faster on the eval set (1.03x) and SpreadsheetBench (1.07x). In an earlier single-run batch of the 52-task coding eval, Codex solved 50 and meshpool 0.0.7 solved 46, and Codex was about twice as fast ([EVAL52_FINAL.md](docs/results/v3/EVAL52_FINAL.md)). Gaps of a few tasks are within run-to-run noise, and every number comes from one model. Raw rows and method: [docs/results](docs/results) and [docs/results/MESHPOOL_RESULTS.md](docs/results/MESHPOOL_RESULTS.md).

## Questions people ask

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
- **Credits:** meshpool bundles open-source software under its own licenses ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). The meshpool name and logo belong to meshpool.
- **The built-in slide library is not open source.** The think-cell slide layouts, chart styles and icons in `app/engines/forge/data/slide-library` are included with think-cell's permission. They are not covered by the Apache 2.0 license and may not be reused outside meshpool. If you fork or redistribute meshpool, remove that folder or get think-cell's permission.
