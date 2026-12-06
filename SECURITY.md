<img src="app/meshpool_harness/ui/brand/mark.png" alt="meshpool" width="44">

# Security

## Reporting a problem

Please report security problems privately. Do not open a public issue.

- On GitHub: open the repository's **Security** tab and choose **Report a vulnerability** (private vulnerability reporting).
<!-- add security@meshpool.ai once the mailbox exists (OWNER_ACTIONS.md) -->

Tell us what you found, how to reproduce it, and which version you use (in the terminal, `meshpool --version` prints it). We confirm that we got it and tell you when a fix is out.

## Which versions get fixes

Only the latest release gets security fixes. The app updates itself, so the fix reaches you with the next update. If you install by hand, install the latest release from https://github.com/hamzaziada4422/meshpool-harness/releases/latest.

## How the downloads are checked

Every release publishes `SHA256SUMS.txt` next to its files. The app's updater and both terminal installers (`install.sh`, `install.ps1`) check each download against it and stop if it does not match. `SHA256SUMS.txt` comes from the same GitHub release as the archive, so it catches corrupted or mismatched downloads but not a compromised release; code signing (see docs/RELEASING.md) covers that once in place. The terminal installers install the latest release by default. `MESHPOOL_REF` installs a branch instead; that is for testing only and is not checked against a checksum.

## For people who use the app

meshpool's agent reads files and runs commands on your computer to do the work you ask for. These are the protections, and what each access mode changes.

**The sandbox.** On macOS and Linux, the agent's commands run in a sandbox. A command can read files, but it can write only in the project folder, the temporary folders and the usual tool caches. So a mistaken command cannot change the rest of your computer. Windows has no sandbox: there, Ask mode asks before commands instead. Settings, `MH_SANDBOX`, turns the sandbox on or off; `MH_SANDBOX_NETWORK=0` also cuts the network inside it.

**Access modes.** Each chat runs in one of three modes:

- **Ask** (the default): works in the folder on its own where commands are sandboxed, and Undo keeps every change. It always asks before deleting, using the internet, installing software or going outside the folder.
- **Accept edits**: file edits in the folder and local git commits never ask. Commands follow the same rules as Ask.
- **Full access**: works on its own until the task is done, without the sandbox. Its commands can change anything your user account can change. It still stops before deleting something Undo and git cannot bring back. Use it only in a folder you trust, for a task you understand.

A chat that was left in Full access resumes in your default mode, unless you made Full access your default in Settings.

**What is sent to the model.** To answer, meshpool sends the model your messages, the chat so far, and what the agent reads or runs for the task: file contents, command output and web results. It goes to the endpoint in Settings (by default `https://llm.meshpool.ai/v1`). Keys, tokens and passwords are hidden in what the chat shows you, but the model sees what the agent reads, so keep secrets out of the folders you work in. The agent's commands do not get your keys: variables named like a key, token, secret or password are removed from their environment unless you list them in `MH_SHELL_ENV_ALLOW`.

**What stays on your computer.** Settings and keys are in `meshpool.config` in your meshpool folder, readable only by your user account. The app's window talks to a local server on 127.0.0.1 that needs a token made fresh at each launch. OpenTelemetry export is off unless you turn it on.

## For developers

- Never put API keys in code, issues or pull requests. Use `.env` locally and repository secrets in CI.
- When you run the harness from a checkout, the same sandbox and access modes apply. For experiments with untrusted prompts or repositories, use a disposable checkout.
