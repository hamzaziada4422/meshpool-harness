# Use meshpool in other apps

`meshpool acp` runs the meshpool agent over the Agent Client Protocol, so an editor that hosts ACP agents can use it in its own chat panel. It uses your meshpool sign-in and settings. Run `meshpool setup` once first. The protocol side is tested on every run of the test suite (see "What is checked" below). The settings for each app follow that app's own documentation; a check inside each real editor is still an owner step, listed in [OWNER_ACTIONS.md](../../OWNER_ACTIONS.md) (section "ACP in real editors").

- **Zed.** In settings.json:

  ```json
  "agent_servers": {"meshpool": {"command": "meshpool", "args": ["acp"]}}
  ```

- **JetBrains IDEs** (AI Assistant). In the AI Chat menu choose Add Custom Agent, which opens `~/.jetbrains/acp.json`, and add:

  ```json
  {"agent_servers": {"meshpool": {"command": "meshpool", "args": ["acp"]}}}
  ```

- **T3 Code.** Settings, Providers, Add provider, Show more, Local ACP command. Enter `meshpool` as the command, `acp` as the one argument, and meshpool as the name.

If the app cannot find `meshpool`, give the full path: where the installer put it on macOS and Linux (usually `~/.local/bin/meshpool`), `%LOCALAPPDATA%\Programs\meshpool\bin\meshpool.cmd` on Windows. Add `--profile work` for the Work agent, or `--auto` to let it run without asking for each edit and command.

## What is checked

`app/tests/test_acp_server_e2e.py` starts the real `meshpool acp` command in its own process and drives it over stdin and stdout the way an editor does, against a scripted model on localhost (no network, no editor). Each run checks:

- `initialize` returns protocol version 1, the agent name and its capabilities.
- `session/new` opens a session in the given folder, for the Code agent and for `--profile work`.
- `session/prompt` streams text, reports a tool call and its result, and ends with `end_turn`.
- An edit or command is put to the editor with `session/request_permission` (Allow, Allow for this session, Deny). Deny leaves the file untouched; `--auto` runs it without asking.
- Embedded files and file links in the prompt reach the model.
- `session/cancel` ends a long turn with `cancelled`, and the next prompt in that session still works.
- An unknown session or method gets a JSON-RPC error; lines that are not JSON are skipped.
- Nothing but protocol messages is written to stdout, and the process exits cleanly when the editor closes it.

Not supported yet: `session/load` (resuming an earlier session from the editor) and client-side file reads and writes (`fs/read_text_file`, `fs/write_text_file`); meshpool reads and writes the files itself.

## Troubleshooting

- **The editor shows no reply.** Run `meshpool acp` in a terminal and type `{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1}}` then Enter. A JSON line back means meshpool is fine and the editor's command or path is wrong.
- **Sign-in errors.** `meshpool acp` uses the same settings as the app and CLI. Run `meshpool setup` or `meshpool login` once in a terminal.
- **Every edit asks.** That is the default. Add `--auto` to the args, or switch the session mode to auto if the editor offers it.
