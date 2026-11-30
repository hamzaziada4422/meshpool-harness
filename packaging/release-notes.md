One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**New in 0.0.23**
- **Clearer when something goes wrong.** Errors read as plain sentences, with the technical text under Details. A masked or pasted key gets the same clear message everywhere. When the model service is down, the chat names the service, gives up after about 3 minutes and offers Retry now, Stop and Open Settings. A reply that claims success when every step failed now says so.
- **Sturdier.** A stray file from a Mac zip in your skills or profiles folder no longer breaks chats. Helper processes no longer pile up. The app no longer writes into its own folder on a Mac, so its signature stays valid. Add-on servers that download on first use are pinned and fail cleanly offline.
- **First run.** Two steps instead of three. "Start without a folder" is chosen by default, and the whole home folder comes with a warning. The Mac asks for each permission only when a feature first needs it. The price line now reads "10 to 20% below provider list prices".
- **Settings.** Keep chat files for a number of days, and Free up space with a list of what each part takes; nothing is deleted without asking. A note shows when your shell's key is used instead of the saved one. A warning shows for the whole home folder with Full access. Account links go to meshpool.ai.
- **Everywhere.** The name is lowercase: meshpool. The composer's buttons have labels, the model menu is simpler, the chat shows a running cost for the chat and the day, and short first messages get a proper chat title.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([meshpool.ai](https://meshpool.ai)) or sign in with ChatGPT. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
