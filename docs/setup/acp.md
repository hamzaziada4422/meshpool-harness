# Use meshpool in other apps

`meshpool acp` runs the meshpool agent over the Agent Client Protocol, so an editor that hosts ACP agents can use it in its own chat panel. It uses your meshpool sign-in and settings. Run `meshpool setup` once first. None of these three apps has been checked with meshpool yet; the settings below follow each app's own documentation.

- **Zed.** In settings.json:

  ```json
  "agent_servers": {"meshpool": {"command": "meshpool", "args": ["acp"]}}
  ```

- **JetBrains IDEs** (AI Assistant). In the AI Chat menu choose Add Custom Agent, which opens `~/.jetbrains/acp.json`, and add:

  ```json
  {"agent_servers": {"meshpool": {"command": "meshpool", "args": ["acp"]}}}
  ```

- **T3 Code.** Settings, Providers, Add provider, Show more, Local ACP command. Enter `meshpool` as the command, `acp` as the one argument, and meshpool as the name.

If the app cannot find `meshpool`, give the full path: where the installer put it on macOS and Linux (usually `~/.local/bin/meshpool`), `%LOCALAPPDATA%\Programs\Meshpool\bin\meshpool.cmd` on Windows. Add `--profile work` for the Work agent, or `--auto` to let it run without asking for each edit and command.
