One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**New in 0.0.21**
- **The `meshpool` terminal command works again on Mac, Windows and Linux.** On a Mac it no longer stops with "suspended (tty output)". On Windows, `meshpool` (however it is capitalised) opens the terminal app, not the desktop app.
- **meshpool finishes the whole ask**, and finds a missing tool in the same turn.
- **Bigger jobs run as a task graph:** steps that depend on each other, run in parallel where they can, each with a check that must pass.
- **A clear list of steps runs as a goal on its own.** Turn it off in Settings, Features.
- **Code mode for connected apps:** a short program calls your MCP tools in one step, with the usual approvals.
- **In the terminal app:** `/retry`, typing while the agent works, `/undo [turn] chat` and `/qa`.
- **Windows:** LibreOffice starts without the Visual C++ runtime installed.

Not yet checked on a real machine: the terminal command in macOS Terminal and iTerm, and in Windows Terminal, PowerShell and Command Prompt; `meshpool acp` in Zed, JetBrains and T3 Code.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

Meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your Meshpool API key ([meshpool.ai](https://meshpool.ai)) or sign in with ChatGPT. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
