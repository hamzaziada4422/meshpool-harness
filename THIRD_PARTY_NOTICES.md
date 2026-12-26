# Third-party notices

meshpool desktop bundles the open-source software below. Each component stays under its own license. License texts ship inside each component's folder in the app.

## Bundled programs

| Component | License | Source |
|---|---|---|
| Hermes Agent 0.21.2 (Nous Research) | MIT | https://github.com/NousResearch/hermes-agent (meshpool's small patches to acp_adapter/server.py, hermes_constants.py, tools/approval.py and tools/skill_manager_tool.py: `packaging/hermes-acp-server.patch`) |
| Ponytail skills (ponytail, ponytail-review), commit ebd8654 (Dietrich Gebert) | MIT | https://github.com/DietrichGebert/ponytail (app/defaults/skills/ponytail*) |
| Node.js 22 | MIT and bundled licenses | https://nodejs.org |
| uv 0.13.7 (Astral), `uv` and `uvx` taken unmodified from the official PyPI wheels, SHA-256 checked (`uv/` beside the app; pins in `packaging/bundled_tools.py`), runs the uvx MCP servers | MIT or Apache-2.0 | https://github.com/astral-sh/uv |
| Python 3.12 (python-build-standalone) | PSF License and bundled licenses | https://github.com/astral-sh/python-build-standalone |
| Git for Windows, MinGit (Windows) | GPL-2.0 | Source: https://github.com/git-for-windows/git |
| Git 2.56.1, built unmodified from the official source (macOS: `git/`; build script `packaging/mac/build_git.sh`, licence `git/COPYING-git-GPL-2.0.txt`) | GPL-2.0 | Source: https://mirrors.edge.kernel.org/pub/software/scm/git/git-2.56.1.tar.xz |
| LibreOffice 26.2.7, binaries unmodified (unused parts such as help, Base, Math, extensions and other languages are removed: `packaging/lo_prune.py`), used for Office conversion and rendering (`app/vendor/libreoffice`; notice and licence in `app/defaults/licenses/libreoffice`) | MPL-2.0 and bundled licenses | Source: https://downloadarchive.documentfoundation.org/libreoffice/old/26.2.7.3/src/ |
| Microsoft Visual C++ runtime 14.44 (`vcruntime140.dll`, `vcruntime140_1.dll`, `msvcp140.dll`, `msvcp140_1.dll`, `msvcp140_2.dll`, x64), Windows only, beside LibreOffice in `app/vendor/libreoffice/program`: the copies LibreOffice's own installer carries, unmodified | Microsoft Visual C++ Redistributable terms (redistributable files) | https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist |
| bubblewrap 0.11.0, built unmodified from the official source and linked statically with libcap 2.76 (Linux: `app/vendor/bwrap`; build script `packaging/linux/build_bwrap.sh`, licences `app/vendor/bwrap/COPYING-bubblewrap-LGPL-2.0.txt` and `LICENSE-libcap.txt`), the command sandbox | LGPL-2.0-or-later (libcap: BSD-3-Clause, one of its two licences) | Source: https://github.com/containers/bubblewrap/releases/download/v0.11.0/bubblewrap-0.11.0.tar.xz and https://mirrors.edge.kernel.org/pub/linux/libs/security/linux-privs/libcap2/libcap-2.76.tar.xz |
| ffmpeg (static build taken unmodified from the imageio-ffmpeg 0.7.0 wheel, `app/vendor/ffmpeg`; FFmpeg 7.0 to 7.1 as configured by its builders, GPL because it includes libx264; build details in `ffmpeg -version`) | GPL-2.0-or-later (the wrapper package is BSD-2-Clause) | Source: https://ffmpeg.org/releases/ and https://github.com/imageio/imageio-binaries |
| pandoc 2.19.2, unmodified, from the pypandoc_binary 1.13 wheel (`app/vendor/pandoc`) | GPL-2.0-or-later | Source: https://github.com/jgm/pandoc/releases/tag/2.19.2 |
| JSZip 3.10.1 (Stuart Knightley, David Duponchel, Franz Buchinger, António Afonso), unmodified minified build from npm, loaded by the Office panel to read and write slide XML (`app/meshpool_harness/office/jszip.min.js`, licence `app/meshpool_harness/office/LICENSE-jszip.md`) | MIT (dual-licensed MIT or GPL-3.0; used under MIT) | https://github.com/Stuk/jszip |
| office-agents (hewliyang), main branch as read in December 2026: the tool set of its Excel, PowerPoint and Word add-ins (tool names, arguments, overwrite protection, the export, edit and re-insert method for slide XML, the guard on outside links, the screenshot tools, the workbook outline sent with each message, the slide chart and picture insert tools, and the slide master and layout tools) was followed in `app/meshpool_harness/agent/office_live.py` and `app/meshpool_harness/office/tools.js`; the code is written anew, no office-agents source is copied | MIT | https://github.com/hewliyang/office-agents |
| PaddleOCR PP-OCRv5 and v6 models | Apache-2.0 | https://github.com/PaddlePaddle/PaddleOCR |
| RapidOCR (Windows and Linux apps) | Apache-2.0 | https://github.com/RapidAI/RapidOCR |
| OpenCV (opencv-python-headless, Windows and Linux apps) | Apache-2.0 | https://github.com/opencv/opencv-python |
| python-bidi (Windows and Linux apps; a separate library the app loads, replaceable by the user) | LGPL-3.0 | https://github.com/MeirKriheli/python-bidi |
| OpenAI Codex CLI (commit 097558c1bdfc6318cb0ce80a64816ca4d61c7814): base instructions, apply_patch format description and grammar, update_plan tool definition, and the apply_patch parser and matching rules re-implemented in Python for meshpool's "codex" engine style (`app/defaults/engines/codex`, notice and licence in that folder), Copyright 2025 OpenAI; modified by meshpool (see the NOTICE comment in `prompt.md`); `prompt-core.md`, `prompt-core-readfirst.md` and `prompt-core-verify.md` are adapted from the base instructions at commit e351ffa4 | Apache-2.0 | https://github.com/openai/codex |
| OpenAI Codex CLI 0.171.0 (openai/codex), Copyright 2025 OpenAI: its base instructions and its `exec_command` tool definition and result format, as captured from one of its requests (`docs/results/codex171-request`), used by meshpool's "c171" harness profile, the default for code chats (`app/defaults/engines/codex/prompt-171.md`, `app/meshpool_harness/core/tools.py`); modified by meshpool (see the NOTICE comment in `prompt-171.md`) | Apache-2.0 | https://github.com/openai/codex |
| OpenAI Codex CLI (openai/codex), Copyright 2025 OpenAI: the idea of its macOS Seatbelt sandbox (writable folders listed, network off by a switch; meshpool's profile allows by default and denies writes, while Codex's denies by default) and its `shell_environment_policy` default excludes (drop variables named like KEY, SECRET, TOKEN unless allowed) were followed in `app/meshpool_harness/core/sandbox.py` and `config.py` (`scrub_env`); the code is written anew in Python, no Codex source is copied | Apache-2.0 | https://github.com/openai/codex |
| sharp-search 1.2.1, commit 980a0d1 (Belluxx): its way of loading pages behind bot checks (a Safari-impersonating session, the refusal and bot-check marks, the Slack and iMessage preview user agents, pinning curl to a checked address), adapted in `app/meshpool_harness/sharp_fetch.py`; its SearXNG search and JavaScript challenge solver are not included | MIT, Copyright (c) 2026 Belluxx | https://github.com/Belluxx/sharp-search |
| Keyless web services the app queries (no code included): You.com search, Tavily search, Context.dev search, Google News RSS, Crossref, OpenAlex, FRED, New York Fed markets data, US BLS public data API, World Bank open data, Exchange Rate API (open.er-api.com, attribution: https://www.exchangerate-api.com) | each service's terms for programs on a user's own machine | n/a |

## Agents downloaded on first use

These are not inside the app. The first message to one of these agents downloads its pinned version from the public registry with the app's own uv or Node.js, and it runs unmodified.

| Component | License | How it is run | Source |
|---|---|---|---|
| OpenHands CLI 1.16.0 (`openhands` on PyPI) and the OpenHands SDK it pins (`openhands-sdk`, `openhands-tools`, `openhands-workspace` 1.21.0 and 1.11.1), All Hands AI and the OpenHands contributors | MIT | the OpenHands engine meshpool runs for long coding tasks: downloaded on first use with uvx, pinned version (`uvx --exclude-newer 2026-11-14 --from openhands==1.16.0`), started by `app/meshpool_harness/harnesses/openhands_launch.py` | https://github.com/OpenHands/OpenHands-CLI and https://github.com/OpenHands/software-agent-sdk |
| Codex ACP adapter 2.6.0 (`@agentclientprotocol/codex-acp`), with OpenAI Codex | Apache-2.0 | downloaded on first use with npx, pinned version | https://github.com/agentclientprotocol/codex-acp and https://github.com/openai/codex |
| OpenCode 1.19.5 (`opencode-ai`), the opencode authors | MIT | downloaded on first use with npx, pinned version | https://github.com/sst/opencode |
| ms-365-mcp-server 0.197.0 (`@softeria/ms-365-mcp-server`), Softeria | MIT | the Microsoft 365 connector: downloaded on first use with npx, pinned version, signed in with Microsoft's device code through Softeria's registered app; Graph calls go from this computer to Microsoft | https://github.com/softeria/ms-365-mcp-server |
| Open Code Review 1.14.5 (`@alibaba-group/open-code-review`), Alibaba | Apache-2.0 | downloaded on first use with npx, pinned version | https://github.com/alibaba/open-code-review |

## Bundled content (icons and skills)

| Component | License | Source |
|---|---|---|
| Lucide icons 0.460.0 (`app/engines/icons/bundles/lucide.json.gz`, licence `LICENSE-lucide.txt` beside it) | ISC | https://lucide.dev (npm lucide-static) |
| Tabler Icons 3.51.0, outline set without brand logos (`app/engines/icons/bundles/tabler.json.gz`, licence `LICENSE-tabler.txt` beside it) | MIT | https://tabler.io/icons (npm @tabler/icons) |
| Tabler Icons 3.51.0, filled set without brand logos (`app/engines/icons/bundles/tabler-filled.json.gz`, licence `app/engines/icons/bundles/LICENSE-tabler.txt`) | MIT | https://tabler.io/icons (npm @tabler/icons) |
| Phosphor Icons 2.1.1, six weights without the Brands category (`app/engines/icons/bundles/phosphor.json.gz`, `LICENSE-phosphor.txt`), Copyright (c) 2023 Phosphor Icons | MIT | https://phosphoricons.com (npm @phosphor-icons/core) |
| Iconoir 7.12.2, regular and solid without brand logos (`app/engines/icons/bundles/iconoir.json.gz`, `LICENSE-iconoir.txt`), Copyright (c) 2021 Luca Burgio | MIT | https://iconoir.com (npm iconoir) |
| Heroicons 2.2.0, 24 px outline and solid (`app/engines/icons/bundles/heroicons.json.gz`, `LICENSE-heroicons.txt`), Copyright (c) Tailwind Labs, Inc. | MIT | https://heroicons.com (npm heroicons) |
| Bootstrap Icons 1.13.2 without brand logos (`app/engines/icons/bundles/bootstrap.json.gz`, `LICENSE-bootstrap-icons.txt`), Copyright (c) 2019-2024 The Bootstrap Authors | MIT | https://icons.getbootstrap.com (npm bootstrap-icons) |
| Material Symbols 0.49.0, outlined, rounded and sharp at weight 400, with fill, without product logos (`app/engines/icons/bundles/material.json.gz`, `LICENSE-material-symbols.txt`), by Google | Apache-2.0 | https://fonts.google.com/icons (npm @material-symbols/svg-400) |
| IBM Carbon icons 11.92.0, 32 px, without the Brand category and IBM product marks (`app/engines/icons/bundles/carbon.json.gz`, `LICENSE-carbon.txt`), Copyright IBM Corp. | Apache-2.0 | https://carbondesignsystem.com (npm @carbon/icons) |
| Simple Icons 16.40.0, and 16.41.0 for Odoo, Shopify and Egnyte: 40 one-colour brand marks for the connector list (`app/meshpool_harness/ui/brand/connectors.json`, entries with a `path`), shown only to identify each service; the drawings are CC0, the marks remain their owners' trademarks | CC0-1.0 | https://simpleicons.org (npm simple-icons) |
| Lucide icons 1.96.0, the drawings used in the interface (`app/meshpool_harness/ui/icons.js`), Copyright (c) 2026 Lucide Icons and Contributors; parts from Feather, Copyright (c) Cole Bemis | ISC License (parts MIT); text: `app/meshpool_harness/ui/brand/LICENSE-lucide.txt` |
| Selawik font, Regular and Bold, compiled unmodified from source (`app/engines/forge/fonts`): measures slides set in Segoe UI | SIL Open Font License 1.1 (`Selawik-LICENSE.txt` beside it) | https://github.com/microsoft/Selawik |
| markdown-it 15.1.0 with its footnote plugin 4.0.0 (`app/meshpool_harness/ui/vendor/markdown-it.min.js`, `markdown-it-footnote.min.js`, `LICENSE-markdown-it.txt`, `LICENSE-markdown-it-footnote.txt`; npm markdown-it and markdown-it-footnote, unmodified but for the source map line; the licence file also covers linkify-it, mdurl, uc.micro, entities and punycode.js, which are inside it): Markdown in chat and in file previews | MIT (entities: BSD-2-Clause) | https://github.com/markdown-it/markdown-it |
| DOMPurify 3.5.1 (`app/meshpool_harness/ui/vendor/purify.min.js`, `LICENSE-dompurify.txt`; npm dompurify, unmodified but for the source map line): what Markdown becomes is checked before it goes on the page | Apache-2.0 (or MPL-2.0; used under Apache-2.0) | https://github.com/cure53/DOMPurify |
| Mermaid 11.17.2 (`app/meshpool_harness/ui/vendor/mermaid.min.js`, `LICENSE-mermaid.txt`): diagrams in chat | MIT | https://mermaid.js.org |
| KaTeX 0.16.11 (`app/meshpool_harness/ui/vendor/katex.min.js`, CSS and fonts, `LICENSE-katex.txt`): maths in chat | MIT | https://katex.org |
| xterm.js 6.0.0 and its fit addon 0.11.0 (`app/meshpool_harness/ui/vendor/xterm.min.js`, `xterm.css`, `xterm-addon-fit.min.js`, `LICENSE-xterm.txt`, `LICENSE-xterm-addon-fit.txt`; npm @xterm/xterm and @xterm/addon-fit, unmodified but for the source map line): the Terminal panel | MIT | https://xtermjs.org |
| 7-Zip 25.01 (`7zr.exe`, inside the Windows installer: unpacks the program files appended to it) | LGPL-2.1-or-later (the unRAR code is not used) | https://www.7-zip.org |
| Taste Skill, method for building and reviewing user interfaces (`app/defaults/skills/build-ui`, `ui-review`; adapted, not copied), Copyright (c) 2026 Leonxlnx | MIT | https://github.com/Leonxlnx/taste-skill |
| Anthropic pptx and xlsx skill scripts (`app/engines/office_kits/deck/third_party/pptx`, `app/engines/office_kits/excel/third_party/xlsx`): add_slide, clean, validate, soffice, thumbnail, slide_text and recalc, copied with lint-only changes (a silent `except` now logs); licence beside each copy | Apache-2.0 | https://github.com/anthropics/skills |
| Anthropic knowledge-work plugins: finance, legal, sales and customer-support skills (`app/defaults/skills`) | Apache-2.0 | https://github.com/anthropics/knowledge-work-plugins |
| Anthropic financial-services skills, commit 18162e3: ic-memo, lbo-model, returns-analysis, merger-model, comps-analysis, audit-xls, variance-commentary, earnings-analysis, teaser, deck-refresh and ib-check-deck, shortened, rewritten and merged with meshpool's own guides (`app/defaults/skills/finance-*`; what was changed is in each folder's `NOTICE.md`, the licence in its `LICENSE`) | Apache-2.0 | https://github.com/anthropics/financial-services |
| ECC, "Everything Claude Code" (Affaan Mustafa), commit 4adeee6: 17 skills (`app/defaults/skills/ecc-*`) and 13 sub-agents (`app/defaults/agents/ecc-*.md`), copied unchanged apart from the `ecc-` name prefix and two reworded sentences in `ecc-tdd-workflow`; its hooks, scripts and installer are not included. Copyright (c) 2026 Affaan Mustafa; licence and notice in `app/defaults/licenses/ecc` | MIT | https://github.com/affaan-m/ecc |
| think-cell slide library (`app/engines/forge/data/slide-library`): slide layouts, chart styles and icons by think-cell, included in meshpool with think-cell's permission. It is not covered by meshpool's Apache-2.0 license, and it may not be reused outside meshpool. Notice in `app/engines/forge/data/slide-library/NOTICE.md` | think-cell's terms (not open source) | https://www.think-cell.com |
| Hermes Agent (Nous Research), Copyright (c) 2025 Nous Research: the skill folder rules of `tools/skill_manager_tool.py` (name pattern, size limits) and a subset of the scan rules and trust policy of `tools/skills_guard.py`, ported to `app/meshpool_harness/tools_store.py` (rules adapted, no Hermes code imported) | MIT | https://github.com/NousResearch/hermes-agent |

## Service marks in the connector list

The marks below were taken from each service's own site on 27 December 2026 and are kept in `app/meshpool_harness/ui/brand/connectors/`. They only identify the service a card connects to. They are not covered by meshpool's licence, they remain their owners' trademarks, and showing one does not mean that the owner endorses meshpool or works with it. The drawings are unchanged, apart from being scaled down, stripped of hidden data, or cut to the symbol where the table says so.

| Service | File | Taken from |
|---|---|---|
| S&P Capital IQ (the S&P Global mark) | `sp-global.png` | https://www.marketplace.spglobal.com/apple-touch-icon.png |
| FactSet | `factset.svg` | https://images.ctfassets.net/kd28algmhxt8/5qWi06DAuGWfvnsyXf6yR8/402bf1af0640c694215c5e3424a98afa/factset-logo_white.svg |
| Bloomberg | `bloomberg.png` | https://www.bloomberg.com/apple-touch-icon.png |
| LSEG | `lseg.svg` | https://www.lseg.com/content/dam/lseg/en_us/images/logos/bespoke/lseg-logo.svg |
| PitchBook | `pitchbook.png` | the logo in the header of https://pitchbook.com (https://k2-prod-pitchbook-prod.s3.us-east-1.amazonaws.com/brightspot/bc/07/de7fe26e4ad9aa3fe4f990ef52c0/pitchbook-a-morningstar-company-logo-rgb-white.png), the symbol cut from the full logo |
| Morningstar | `morningstar.png` | https://www.morningstar.com/favicon-512.png |
| Daloopa | `daloopa.png` | https://daloopa.com/wp-content/uploads/2026/02/cropped-Favicon-Light-192x192.png |
| Aiera | `aiera.png` | https://aiera.com/wp-content/uploads/2026/06/aiera-favicon.png |
| Chronograph | `chronograph.png` | https://www.chronograph.pe/wp-content/themes/chronograph/assets/images/favicon/apple-touch-icon.png |
| Microsoft 365 (the Microsoft mark) | `microsoft-365.png` | https://www.microsoft.com/favicon.ico?v2 |
| Slack | `slack.svg` | https://a.slack-edge.com/1f40066/marketing/img/nav/logo.svg |
| Salesforce | `salesforce.svg` | https://images.ctfassets.net/ct4bxoykjwgb/4d9QNKh54Xnpy6bT3mgffN/0da717aa8debd3941435a18bce842d80/logo-salesforce-no-type.svg |
| Docusign | `docusign.png` | https://www.docusign.com/assets/images/apple-touch-icon-180x180.png |
| Jam | `jam.svg` | https://framerusercontent.com/images/3zAY5a6TukbdTWkNAkTDO1Yqpc.svg |
| Context7 | `context7.svg` | https://context7.com/context7-icon-green.svg |
| DeepWiki (the mark of Devin, whose maker runs it) | `deepwiki.svg` | https://devin.ai/favicon.svg |
| monday.com | `monday.png` | https://cdn.prod.website-files.com/656da6fea306219773d04208/65af6bd6e742d497b5f23f69_645898132bbaac20f1963919_256x256.png |
| Granola | `granola.png` | https://www.granola.ai/favicon/apple-touch-icon.png |
| Fireflies | `fireflies.png` | https://fireflies.ai/icon.png |
| Otter | `otter.png` | https://cdn.prod.website-files.com/618e9316785b3582a5178502/618e943a80919a98b5e9bf69_apple-icon.png |
| tl;dv | `tldv.png` | https://assets.tldv.io/wv2/d/e5c56b22f570ae48f007c6ccd39f3d0d76acf0b8d056378263da93b769957d46/site-icon/apple-touch-180.006dea99.png |
| Pipedream | `pipedream.png` | https://pipedream.com/assets/favicon.svg (drawn at 96 px) |
| Attio | `attio.svg` | https://attio.com/brand/v2/attio-logomark.svg |
| Close | `close.svg` | https://cdn.prod.website-files.com/61717799a852418a278cfa9b/68793d8479790aec5ed95512_close-logo-color-atom.svg |
| Apollo | `apollo.png` | https://www.apollo.io/apple-icon.png |
| Lusha | `lusha.png` | https://www.lusha.com/wp-content/uploads/2020/09/cropped-Favicon-192x192.png |
| Instantly | `instantly.png` | https://cdn.prod.website-files.com/63860c8c65e7bef4a1eeebeb/63f62e4d1df86f1bf7f133d5_cleaned_rounded.png |
| Canva | `canva.png` | https://static.canva.com/static/images/apple-touch-120x120.png |
| Gamma | `gamma.svg` | https://static.gamma.app/favicons/favicon_light.svg |
| Exa | `exa.svg` | https://exa.ai/icon.svg |
| Firecrawl | `firecrawl.png` | https://docs.firecrawl.dev/mintlify-assets/_mintlify/favicons/firecrawl/XqnL63rz4lpKQF4P/_generated/favicon/android-chrome-192x192.png |

## Designs followed (no code copied)

| Source | License | Used for |
|---|---|---|
| Model Context Protocol specification, `notifications/cancelled` and initialize timeouts (modelcontextprotocol.io) | MIT | Cancelling an MCP call on Stop or timeout (`app/meshpool_harness/agent/mcp.py`) |
| Hermes Agent (Nous Research), `gateway/run_inbound.py` and `agent/context_references.py` | MIT | How attached files are announced to the agent: every file saved, one bracketed note per file by kind, text up to 100 KB inlined, images shown (`app/meshpool_harness/attach_notes.py`); notes written anew, no code copied |
| Hermes Agent (Nous Research), `agent/memory_manager.py` | MIT | The `<memory-context>` fence around recalled memory and a streaming scrubber that keeps it out of replies (`app/meshpool_harness/assistant.py`: the fence, `scrub`, `StreamScrubber`); written anew, no code copied. meshpool's fact store and recall (`memstore.py`, task recall) are its own |
| Hermes Agent (Nous Research), `agent/memory_provider.py` | MIT | The provider interface for recalled memory (prefetch, save, sync, health behind one small interface, failures contained) in `app/meshpool_harness/memory_providers.py`; written anew, no code copied |
| Hermes Agent (Nous Research), `tools/delegate_tool*.py` | MIT | Sub-agents for meshpool's own agent (`app/meshpool_harness/agent/delegate.py`): the tools a sub-agent may not use and the check that refuses a placeholder goal; written anew |
| Hermes Agent (Nous Research), `skills/productivity/xlsx/scripts/xlsx_recalc.py`, `skills/productivity/powerpoint/scripts/pptx_render.py` | MIT | LibreOffice used only through the plain `soffice --headless --convert-to` command, each run with a fresh profile and a clean environment, never LibreOffice's own Python: the `soffice` program every agent's shell gets (`app/meshpool_harness/soffice_cli.py`) and the one-off conversions on macOS and Windows (`lo_session.enabled`); written anew, no code copied |
| OpenAI Codex CLI sign-in (`auth.json`, token refresh, public client id) | Apache-2.0 | Sign in with ChatGPT (`app/meshpool_harness/core/chatgpt.py`, `core/chatgpt_relay.py`): reads the file `codex login` writes and refreshes it the way Codex does; no code copied |
| OpenHands software agent SDK, `openhands/sdk/utils/truncate.py` | MIT | Long tool output keeps its head and tail and is saved to a file whose path the model sees (`app/meshpool_harness/core/tools.py`, `Workspace._cap`); no code copied |
| Visual Studio Code, shell environment resolution (`src/vs/platform/shell/node/shellEnv.ts`, Microsoft) | MIT | Reading the login shell's environment once for MCP servers, with a recursion guard (`login_shell_env` in `agent/mcp.py`); re-implemented, not copied |
| OpenHands SDK 1.21.0 (`openhands-sdk`, OpenHands contributors), its stuck detector (`conversation/stuck_detector.py`: the same action and observation, the same action failing, two actions taking turns) | MIT | Refusing a web, MCP or sub-agent call that repeats one of those patterns, in meshpool's own agent loop (`_stuck_cycle` in `app/meshpool_harness/agent/core.py`); re-implemented, not copied |
| OpenHands SDK 1.21.0 (`openhands-sdk`, OpenHands contributors), its rolling summarizing condenser (`context/condenser/llm_summarizing_condenser.py` and `prompts/summarizing_prompt.j2`: each summary written from the previous one, the state it tracks, retrying on a smaller input) | MIT | How a long task's handoff note rolls forward across compactions (`app/meshpool_harness/agent/compaction.py`); re-implemented, not copied |
| OpenHands SDK 1.21.0 (`openhands-sdk`, OpenHands contributors), its critics (`critic/impl/empty_patch.py` and `agent_finished.py`: an agent that says it is done is judged by its patch, empty or not) | MIT | The rule-based finish critic for code tasks, no model call: no file changed after a request for a change, or source edited after the last test run (`app/meshpool_harness/agent/critic.py`, the finish checks in `app/meshpool_harness/agent/core.py`); re-implemented, not copied |
| OpenHands tools 1.21.0 (`openhands-tools`, OpenHands contributors), its task tracker (`task_tracker/definition.py`: a status and notes for each task) | MIT | The optional `notes` line on each step of the todo_write plan, shown with the current step and kept through compaction (`app/meshpool_harness/agent/planning.py`); re-implemented, not copied |

## Python packages

What the desktop builds install into the bundled Python, dependencies included (`packaging/python-packages.txt`
names them and how they were worked out; `app/tests/test_fix_pass2_open_engines.py` holds this table to it).

| Package | Version | License |
|---|---|---|
| courlan | 1.5.0 | Apache-2.0 |
| dateparser | 1.5.1 | BSD-3-Clause |
| htmldate | 1.11.0 | Apache-2.0 |
| onnxruntime | 1.19.2 | MIT |
| nbformat, nbclient, nbconvert, ipykernel | 5.11.1, 0.11.0, 7.17.2, 7.4.0 | BSD-3-Clause |
| debugpy | 1.8.5 | MIT |
| pillow-heif (with libheif and libde265 inside its wheel) | 1.8.1 | BSD-3-Clause, with LGPL-3.0 libheif and libde265 |
| matplotlib, contourpy, kiwisolver, fonttools | 3.11.2, 1.4.0, 1.5.1, 4.68.0 | PSF-based (matplotlib), BSD-3-Clause, BSD-3-Clause, MIT |
| agent-client-protocol | 0.9.0 | see package |
| annotated-doc | 0.0.6 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| bottle | 0.13.4 | MIT License |
| cairocffi | 1.7.1 | BSD License |
| CairoSVG | 2.9.1 | LGPL-3.0-or-later |
| certifi | 2026.5.20 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.2 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| clr_loader | 0.3.1 | see package |
| colorama | 0.4.6 | BSD License |
| concurrent-log-handler | 0.9.29 | Apache-2.0 |
| croniter | 6.0.0 | MIT License |
| cryptography | 50.0.0 | Apache-2.0 OR BSD-3-Clause |
| curl_cffi (with libcurl-impersonate, BoringSSL, nghttp2 and other libraries inside its wheel) | 0.17.0 | MIT, with MIT curl and BoringSSL's OpenSSL/ISC-style licences |
| cssselect2 | 0.10.1 | BSD License |
| defusedxml | 0.7.1 | Python Software Foundation License |
| distro | 1.9.0 | Apache Software License |
| et_xmlfile | 2.0.0 | MIT License |
| fastapi | 0.162.4 | MIT |
| fire | 0.7.1 | Apache-2.0 |
| firecrawl-anydoc | 0.2.4 | MIT |
| flatbuffers | 25.12.19 | Apache Software License |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.7.0 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.28.1 | BSD License |
| httpx2 | 2.7.0 | BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause |
| iniconfig (a pytest dependency) | 2.3.1 | MIT |
| Jinja2 | 3.1.6 | BSD License |
| jiter | 0.19.0 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| lxml | 6.1.3 | BSD-3-Clause |
| Markdown | 3.10.2 | BSD-3-Clause |
| markdown-it-py | 4.3.0 | MIT License |
| MarkupSafe | 3.0.4 | BSD-3-Clause |
| mcp | 2.0.0 | MIT License |
| mcp-types | 2.0.0 | MIT License |
| mdurl | 0.1.2 | MIT License |
| nemo-relay (a Hermes dependency on Linux, Windows and Apple silicon Macs) | 0.8.4 | Apache-2.0 |
| numpy | 2.5.3 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| olefile | 0.47 | BSD License |
| openai | 2.24.0 | Apache Software License |
| openpyxl | 3.1.5 | MIT License |
| opentelemetry-api | 1.45.2 | Apache-2.0 |
| packaging | 26.0 | Apache-2.0 OR BSD-2-Clause |
| pandas | 3.0.5 | BSD License |
| pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| pdfminer.six | 20260107 | MIT |
| pillow | 12.3.0 | MIT-CMU |
| pillow_heif | 1.8.1 | BSD-3-Clause |
| pip (comes with the bundled Python) | 24.1.2 | MIT License |
| playwright | 1.65.1 | Apache-2.0 |
| pluggy (a pytest dependency) | 1.7.0 | MIT |
| portalocker | 4.4.2 | BSD-3-Clause |
| prompt_toolkit | 3.0.52 | BSD License |
| protobuf | 7.36.2 (Mac: 6.33.5) | 3-Clause BSD License |
| proxy_tools | 0.1.0 | MIT License |
| psutil | 7.2.2 | BSD-3-Clause |
| ptyprocess | 0.7.0 | ISC License (ISCL) |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.13.4 | MIT |
| pydantic_core | 2.46.4 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| PyJWT | 2.13.0 | MIT |
| pyobjc-core | 13.0 | MIT |
| pyobjc-framework-Cocoa | 13.0 | MIT |
| pyobjc-framework-Quartz | 13.0 | MIT |
| pyobjc-framework-Security | 13.0 | MIT |
| pyobjc-framework-UniformTypeIdentifiers | 13.0 | MIT |
| pyobjc-framework-WebKit | 13.0 | MIT |
| pypdf | 7.0.1 | BSD-3-Clause |
| pypdfium2 | 5.15.2 (Mac: 4.30.1) | BSD-3-Clause, Apache-2.0, dependency licenses |
| pytest (runs a project's tests in Code chats with nothing to install) | 9.2.0 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| python-docx | 1.2.0 | MIT License |
| python-dotenv | 1.2.2 | BSD-3-Clause |
| python-multipart | 0.0.33 | Apache-2.0 |
| python-pptx | 1.0.2 | MIT License |
| pythonnet | 3.2.1 | MIT |
| pytz | 2026.6 | MIT License |
| pywebview | 6.2.1 | BSD License |
| pywin32 | 311 | Python Software Foundation License |
| pywinpty | 2.0.15 | MIT |
| PyYAML | 6.0.3 | MIT License |
| referencing | 0.37.0 | MIT |
| regex | 2026.12.8 | Apache-2.0 |
| reportlab | 5.1.0 | BSD License |
| requests | 2.33.0 | Apache Software License |
| rich | 14.3.3 | MIT License |
| rpds-py | 2026.9.1 | MIT |
| ruamel.yaml | 0.18.17 | MIT License |
| ruamel.yaml.clib | 0.2.15 | MIT License |
| sniffio | 1.3.1 | MIT License; Apache Software License |
| snowballstemmer | 3.1.1 | BSD-3-Clause |
| socksio | 1.0.0 | MIT License |
| sse-starlette | 3.7.0 | BSD-3-Clause |
| starlette | 1.3.1 | BSD-3-Clause |
| tenacity | 9.1.4 | Apache Software License |
| termcolor | 3.3.0 | MIT |
| tinycss2 | 1.5.1 | BSD License |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |
| trafilatura | 2.4.0 | Apache-2.0 |
| truststore | 0.10.5 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2025.3 | Apache-2.0 |
| tzlocal | 5.4.5 | MIT |
| urllib3 | 2.8.0 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |
| uvloop | 0.23.0 | Apache Software License; MIT License |
| watchfiles | 1.3.0 | MIT License |
| wcwidth | 0.9.4 | MIT License |
| webencodings | 0.6.1 | BSD License |
| websockets | 15.0.1 | BSD License |
| xlrd | 2.0.2 | BSD License |
| xlsxwriter | 3.3.1 | BSD-2-Clause |
| anthropic | 0.87.0 | MIT |
| appnope | 1.0.0 | BSD-2-Clause |
| coloredlogs | 15.0.1 | MIT License |
| docstring_parser | 0.18.0 | MIT License |
| humanfriendly | 10.0 | MIT License |
| mpmath | 1.3.0 | BSD License |
| pyreadline3 | 3.5.6 | BSD License |
| sympy | 1.14.0 | BSD License |
| asttokens | 3.0.2 | Apache 2.0 |
| beautifulsoup4 | 4.15.0 | MIT License |
| bleach | 6.4.0 | Apache Software License |
| comm | 0.2.3 | BSD License |
| cycler | 0.12.1 | BSD License |
| ddgs | 9.16.1 | MIT |
| duckdb | 2.0.1 | MIT License |
| executing | 2.3.0 | MIT |
| fastjsonschema | 2.22.3 | BSD-3-Clause |
| filelock | 4.3.0 | MIT |
| fsspec | 2026.9.0 | BSD-3-Clause |
| ipython | 9.19.1 | BSD-3-Clause |
| ipython_pygments_lexers | 1.1.1 | BSD License |
| jedi | 0.20.1 | MIT |
| jupyter_client | 8.10.0 | BSD License |
| jupyter_core | 5.9.1 | BSD-3-Clause |
| jupyterlab_pygments | 0.3.0 | BSD License |
| matplotlib-inline | 0.2.2 | BSD-3-Clause |
| mistune | 3.4.0 | BSD-3-Clause |
| nest-asyncio2 | 1.7.4 | BSD |
| pandocfilters | 1.5.1 | BSD-3-Clause |
| parso | 0.8.7 | MIT |
| pexpect | 4.9.0 | ISC license |
| platformdirs | 4.14.8 | MIT |
| primp | 2.0.1 | MIT License |
| pure_eval | 0.2.4 | MIT |
| pyparsing | 3.3.3 | MIT |
| pyzmq | 27.3.0 | BSD-3-Clause |
| ruff | 0.17.6 | MIT |
| soupsieve | 4.1.3 | MIT |
| stack-data | 0.6.3 | MIT |
| tornado | 6.6.1 | Apache-2.0 |
| traitlets | 5.16.1 | BSD License |

