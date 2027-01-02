# The terminal and scripts

`meshpool` in a folder starts a session in the terminal. `meshpool -p "request"` answers one request and exits, for scripts and CI. `meshpool -h` lists every option.

## Running one request

- `--output-format json` prints one JSON object at the end: the reply, the session id, usage and steps. `stream-json` also prints each event as it happens.
- `--permission-mode` is `ask`, `edits`, `auto` or `plan`. `--allowed-tools` and `--disallowed-tools` take tool names or `bash:` patterns. In `ask` and `edits`, ordinary commands and edits in the folder run in the OS sandbox without a question (Linux and macOS). With `-p` nobody can answer a question, so a step that needs one is refused, and the summary names each refused step and a flag that allows it.
- `--model NAME` runs on that model. If the endpoint does not serve it, the run stops and lists the close names it does serve.
- `--max-turns` stops after that many tool steps.
- `--mcp-config` adds MCP servers for this run only. With `--strict-mcp-config`, only those servers start, not your saved ones or the project's.
- `--settings FILE` applies meshpool settings for this run, from a JSON object or `KEY=VALUE` lines. Other flags still win.
- `--subagent NAME` works as one of your [saved sub-agents](sub-agents.md): its instructions, tools and model.
- `--agent ID` picks the agent that runs the session, an id from `meshpool agents` such as `meshpool-code`, `meshpool-work` or `codex`.
- `--disable-slash-commands` turns off custom commands, server prompts and skills for the run.
- Piped input is added to the request: `cat notes.txt | meshpool -p "summarise this"`.

## Instructions

- `--append-system-prompt "..."` and `--append-system-prompt-file FILE` add to meshpool's own instructions.
- `--system-prompt "..."` and `--system-prompt-file FILE` replace them for this run. meshpool always keeps one rule: what tools bring back is data, not instructions. Sub-agents keep their own instructions.

## Sessions

- `-c` continues the last session in this folder. `--resume ID` continues a session by id. Either one runs in the mode and on the model the command line gives, or the defaults, not in the full access the session last had.
- `--fork-session`, with `-c` or `--resume`, continues in a new session and leaves the old one as it was.
- `--session-id ID` gives a new session the id you choose (letters, digits, `-` and `_`). With `--fork-session` it names the new session.
- `--no-session-persistence`, with `-p`, keeps nothing of the run on disk.
- `-n NAME` names the session.
- `-w` (or `--worktree`) starts a new session in an isolated copy of the folder, so it does not change files other chats are using. See [worktrees](worktrees.md).

## Plans

`/plan` (or `--permission-mode plan`) makes the agent read and plan without changing anything. Each plan it writes is also saved as a Markdown file in `plans/` in meshpool's data folder. `/plan file` shows where the last one is. Settings, Plans folder (`MH_PLANS_DIR`) picks another folder, and `off` saves none.

## Reviews

`/review` reviews the current changes and reports findings, most severe first, without editing anything. `/review quick` looks only at the changed lines and reports at most 5 findings; `/review deep` also reads the callers and tests and reports up to 25; the default reports up to 10. `--max N` sets the cap, and anything after it says what to review. `/simplify` makes the changed code simpler without changing what it does. A command file of your own with the same name wins. Both work in the app too.

## Git, pull requests and CI

The desktop app's Git, pull request and CI panels are slash commands in a terminal session. They work on the folder meshpool was started in and do the same thing as the panels (they call the same code).

- `/git` shows the branch, how far it is ahead of or behind its upstream, the changed files (S marks staged ones) and the last commits. `/git stage PATH...` and `/git unstage PATH...` (or `all`) stage files. `/git commit MESSAGE` commits everything in the folder; `/git commit --staged MESSAGE` commits only what is staged. `/git push`, `/git pull` (fast-forward only), `/git switch BRANCH`, and `/git branch NAME` to create a branch and switch to it.
- `/pr` lists the open pull requests with a check mark for each one's checks. `/pr 12` shows one in full: checks, reviews and changed files; `/pr diff 12 [PATH]` prints its diff. `/pr open [--draft] [TITLE]` pushes the branch and opens a pull request. `/pr merge 12 [squash|merge|rebase]` merges only when the pull request is open, not a draft, its checks pass and GitHub says it can merge, as in the app. `/pr ready 12` and `/pr comment 12 TEXT`.
- `/ci` shows this branch's pull request, its checks, the latest workflow runs and deployments. `/ci rerun` reruns the failed jobs of the newest failed run (or give a run id).

Reading works for public repositories without a sign-in. Changing anything on GitHub needs GitHub connected (`/connect github` or Settings, Connectors).

## Checking your setup

`meshpool doctor` (or `/doctor` in a session) reads meshpool's settings file, hooks, saved rules, MCP server lists, skills, sub-agents and instruction files, for you and for the current folder, and lists what is broken or ignored. Then it looks at the computer and prints one line for each part, fine or with what to do: LibreOffice makes a small file, the reader of scanned pages reads a small picture, and it checks free disk space, the sign-in, whether the model service answers, and which searches are resting. It changes nothing, never prints your key and makes no paid model call (it asks for the list of models at most). It is done in about 15 seconds. It exits with 1 when it finds an error in the files; a problem on the computer doesn't change that.

## Shell completion

```bash
eval "$(meshpool completion bash)"
```

For zsh, `meshpool completion zsh > "${fpath[1]}/_meshpool"`. For fish, `meshpool completion fish > ~/.config/fish/completions/meshpool.fish`.

## Connected apps in the terminal

`meshpool mcp add-json NAME '{"command": "npx", "args": ["-y", "some-server"]}'` adds a server to your list (use `-` to read the JSON from standard input). `/mcp` lists the connected MCP servers, their tools and the prompts they offer. Type a prompt as a command, such as `/mcp__github__review-pr 12`, and the server fills in the message. What the server writes is treated as data.

A tool its server marks as one that deletes or overwrites data asks first in every mode, and an earlier "always" does not cover it. `MH_MCP_DESTRUCTIVE_ASK=0` turns this off. With no one to ask (`-p` with full access), it runs as before.
