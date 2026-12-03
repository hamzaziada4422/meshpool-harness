# Open source in meshpool

meshpool is open source under the Apache 2.0 license, and it is built on the work of other open-source projects. This page says what meshpool took from each one, how it took it, where it lives in the code, what meshpool built on top, and under which licence the original is released. Paths are under `app/meshpool_harness` unless they start with another folder.

There are four ways meshpool uses another project:

- **Bundled:** the program ships inside the app and runs as it is, sometimes with a small patch.
- **Run as an agent:** meshpool starts the project's own agent and drives it, so you can choose it in the app.
- **Code ported:** meshpool rewrote part of the project's code in its own language.
- **Design followed:** meshpool took the idea and wrote its own code.

Every licence text ships with the component it belongs to. The full list, with versions and sources, is in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Hermes Agent (Nous Research, MIT)

- **Bundled, with a patch.** Hermes Agent 0.21.2 ships inside the app (`app/vendor/hermes`). meshpool's small patch (`packaging/hermes-acp-server.patch`) changes four files so that a cancelled turn frees the session, MCP servers come back after a restart, every command asks meshpool for approval, and saved skills avoid em dashes.
- **Run as an agent.** You can pick Hermes in the app. meshpool drives it over the Agent Client Protocol (`harnesses/acp.py`), points it at your model and key, lets meshpool's permission mode decide each command, shares meshpool's skills, and keeps Hermes's own memory files across chats.
- **Code ported.** The skill folder limits and a subset of the scan rules of Hermes's skills guard are ported to `tools_store.py`. meshpool applies them to tools the agent saves, next to its own risk scan and a sandboxed test run.
- **Design followed.** meshpool's memory follows Hermes's memory layer: recalled memory is wrapped in a `<memory-context>` fence, and a streaming scrubber keeps it out of replies (`assistant.py`). Sub-agents follow Hermes's delegate_task: a sub-agent cannot ask the user, change memory, schedule work or start further sub-agents, and a placeholder goal is refused (`agent/delegate.py`). LibreOffice is run the way Hermes's office skills run it: only the plain `soffice --headless --convert-to` command, each time with a fresh profile and a clean environment, and never LibreOffice's own Python (`soffice_cli.py`, the `soffice` every agent's shell gets).
- **Built on top.** meshpool's own fact store and recall (kinds, scopes, history, Undo, a Memory page), and sub-agents that run inside the chat's turn with Undo and Stop, and get their own work folder when they edit.

## Codex CLI (OpenAI, Apache-2.0)

- **Code ported.** The apply_patch parser and matching rules are translated to Python (`core/applypatch.py`), with the same markers and the same fallback from exact to looser matching.
- **Design followed.** The coding engine uses adapted Codex base instructions, the shell, apply_patch and update_plan tool definitions, and the exec_command format of Codex CLI 0.171 (`app/defaults/engines/codex`, `core/tools.py`). This is the default for code chats. The Seatbelt sandbox idea (writable folders, network off by a switch) and the default removal of secret-named environment variables follow Codex too (`core/sandbox.py`, `config.py`).
- **Run as an agent.** You can pick Codex in the app. It is installed on first use at a pinned version with the app's own Node.js, and meshpool drives it over the Agent Client Protocol.
- **Compatible with.** Sign in with ChatGPT reads the file `codex login` writes and refreshes it the way Codex does (`core/chatgpt.py`, `core/chatgpt_relay.py`). No Codex code is copied there.
- **Built on top.** All-or-nothing patch writes, a refusal when an edit would leave code that no longer parses, a re-run of the last short check, permission modes, loop guards and compaction, and a ledger of cost for each chat.

## Pi (Mario Zechner, MIT)

- **Bundled.** The Pi coding agent ships inside the app (`app/vendor/pi`) and runs on the bundled Node.js.
- **Run as an agent.** You can pick Pi in the app. meshpool drives it over Pi's RPC mode (`harnesses/pi_rpc.py`).
- **Built on top.** meshpool writes Pi's configuration for your model and key, and puts its own approval gate in front of Pi's actions (`harnesses/pi_gate.js`). No Pi code is copied into meshpool.

## OpenCode (the OpenCode authors, MIT)

- **Run as an agent.** You can pick OpenCode in the app. It is installed on first use at a pinned version with npx, and meshpool drives it over the Agent Client Protocol (`harnesses/__init__.py`).
- **Built on top.** A configuration for each chat that sets edits, commands and web fetches to ask first, and your model and key.

## OpenHands (All Hands AI and the OpenHands contributors, MIT)

- **Design followed.** OpenHands' long-task layer is part of meshpool's own agent, on automatically:
  - **Stuck detection.** A call that keeps repeating, fails the same way, or takes turns with another call with the same results is stopped with the reason, so the agent changes course.
  - **Rolling summaries.** As a long session is summarised, the plan, the files changed and the errors from the first steps carry forward, and from the second summary on each note builds on the one before it.
  - **Finish critic.** On a long code task the agent is sent back once when it says it is done but changed nothing that was asked for, or changed code after its last test run (`agent/critic.py`, after OpenHands' critics).
  - **Task tracker.** Each step of the plan can carry a note that stays in view as the agent works (`agent/planning.py`).
  - **Requirement check.** Before a long task ends, the agent re-reads the request and checks each requirement against its work.
  - **Long output.** Long tool output keeps its head and tail and is saved to a file (`core/tools.py`).
- **Run as an engine.** meshpool can run the OpenHands engine for long coding tasks, installed on first use at a pinned version (`harnesses/openhands_launch.py`). In a measurement on 14 multi-file and refactoring tasks it solved 13 against 10 for meshpool's own coding agent, at 1.82 times the cost per solved task. Its long-task layer now runs inside meshpool's own agent at meshpool's cost, so the separate engine stays out of Auto and the app menus. The numbers are in [docs/results/2026-11-30-openhands-engine.md](results/2026-11-30-openhands-engine.md).
- **Built on top.** meshpool's approvals, Stop, Undo, cost ledger and per-chat settings apply to the OpenHands engine like any other agent.

## ECC, Everything Claude Code (Affaan Mustafa, MIT)

- **Bundled.** 17 general engineering skills (test-driven development, verification loop, security review, coding standards, API and backend patterns, Python patterns and testing, E2E testing, git workflow, error handling, database migrations, Postgres, codebase onboarding, architecture decision records, search first) and 13 sub-agents (planner, architect, code reviewer, security reviewer, TDD guide, build-error resolver, refactor cleaner, doc updater, Python, TypeScript and database reviewers, silent-failure hunter, code simplifier). They are copies of upstream commit `4adeee6732a12d1540f49a4d50a38ce8c97f9a53` with their contents unchanged, except that each skill's folder and `name:` line gain an `ecc-` prefix so they cannot clash with the user's own, and two sentences of `ecc-tdd-workflow` that quoted the phrases they warn against are reworded with the same meaning so meshpool's skill scan does not flag them (`app/defaults/skills/ecc-*`, `skills.py`).
- **Where they appear.** The skills are offered on first run like the other shipped skills, and the Plugins page lists them as one built-in plugin, "Everything Claude Code (ECC)", that switches them on or off together (`plugins.py`). The sub-agents are opt-in: a second built-in plugin, "ECC sub-agents", is off by default. Switching it on copies them into the data folder's `agents/`, where they can be edited or deleted. Switching it off removes the ones the user has not edited (`plugins.py`, `agent/subagents.py`).
- **Left out.** ECC's hooks run shell commands on events, so none is installed or shipped, not even switched off. Its scripts, installer, slash commands, rules (meshpool reads rules per project from `.claude/rules`) and the many language- and domain-specific skills are not included either. Nothing from ECC runs at load time.
- **Licence.** MIT; the text and a notice are in `app/defaults/licenses/ecc`.

## Claude Code formats

- **Compatible with.** meshpool reads Claude Code's plugins and hooks, `.claude/agents` sub-agent files, `CLAUDE.md` and `.claude/rules`, so a project set up for Claude Code keeps working. No Claude Code code is copied.
- **Run as an agent.** You can pick Claude Code in the app when the `claude` command is installed. meshpool starts it through the ACP adapter `@agentclientprotocol/claude-agent-acp` (Zed Industries, Apache-2.0), installed on first use at a pinned version, and drives it over the Agent Client Protocol. It runs on Claude Code's own sign-in; see [Claude Code sign-in](PROVIDERS.md#claude-code-sign-in).

## Meshpool Bot (Meshpool sp. z o.o., PolyForm Noncommercial 1.0.0)

- **Design followed.** The Claude Code sign-in follows how Meshpool Bot handles it: the `claude auth login --claudeai` and `claude auth logout` commands, the "couldn't save your login" failure, the 2.1.232 minimum version, reading `claude auth status --json` with a time limit and an output cap, removing the variables a parent Claude Code session leaves, and the sandbox rules (on, fail when unavailable, no unsandboxed commands, writes only in the chat's folders). meshpool wrote its own Python (`core/claude_signin.py`, `harnesses/__init__.py`, `harnesses/acp.py`). No Meshpool Bot code was copied: its licence does not allow it in an Apache-2.0 project. Meshpool Bot's reader of Claude Code's stored credentials was not followed at all.

## Other projects

| Project | What meshpool took |
|---|---|
| Model Context Protocol | Cancelling a call on Stop or timeout, and the connector protocol itself |
| Visual Studio Code (MIT) | The idea of reading the login shell's environment once for MCP servers |
| Anthropic knowledge-work plugins (Apache-2.0) | Finance, legal, sales and customer-support skills |
| Ponytail skills (MIT) | Two bundled skills |
| Taste Skill (MIT) | A method for building and reviewing interfaces, adapted into two skills |
| Agent Client Protocol | The protocol meshpool uses to drive Hermes, Codex, OpenCode and OpenHands, and to work inside Zed, JetBrains and T3 Code |
| Office, data and interface libraries | python-pptx, python-docx, openpyxl, pandas, pywebview, FastAPI, Playwright, xterm.js, Mermaid and KaTeX, each under its own licence |
| Icon sets | Lucide, Tabler, Phosphor, Iconoir, Heroicons, Bootstrap Icons, Material Symbols and Carbon |

meshpool also reads the settings and skills of other agents when you import them, which is compatibility only.

## Programs bundled with the app

| Program | Licence | Used for |
|---|---|---|
| LibreOffice 26.2.7 | MPL-2.0 | Converting and rendering Office files |
| Hermes Agent 0.21.2 | MIT | The Hermes agent |
| Pi coding agent | MIT | The Pi agent |
| Node.js 22 | MIT | Running Pi, add-on servers and Codex and OpenCode |
| Python 3.12 | PSF | Running meshpool and its tools |
| uv | MIT or Apache-2.0 | Running Python add-on servers and the OpenHands engine |
| Git | GPL-2.0 | Checkpoints and diffs |
| bubblewrap with libcap (Linux) | LGPL-2.0 or later; BSD-3-Clause | The command sandbox |
| ffmpeg and pandoc | GPL-2.0 or later | Audio, video and document conversion |
| 7-Zip (Windows installer) | LGPL-2.1 or later | Unpacking the installer |
| Whisper base and PaddleOCR models | MIT; Apache-2.0 | Speech to text and reading scans |
| think-cell slide library (not open source) | think-cell's permission, not Apache-2.0 | The built-in slide library: layouts, chart styles and icons for decks |

Codex, OpenCode and the OpenHands engine are not inside the app. They download on first use at a pinned version and run unmodified.

## Full notices

[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) lists every component with its version, licence and source. The meshpool name and logo belong to meshpool.
