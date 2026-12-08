# Flutter front end: migration plan

Status: Phase 0 and the start of Phase 1 are on branch `claude/project-thread-je2ujc` (`flutter_app/`). The web UI is untouched and stays the shipped UI until parity.

## Architecture

The Python backend stays. Flutter replaces only what runs in the window.

- **Transport.** The Flutter app is a client of the existing local API on 127.0.0.1: JSON over HTTP with the `X-Meshpool-Token` header, and Server-Sent Events for a chat's live view (`/api/agent/<id>/events`). No WebSocket and no second protocol. The terminal (`/api/pty`), browser frames (`/api/browser/frame`) and deck previews are already plain HTTP.
- **Handshake.** The backend already serves its page with the token in an inline script for the one-time launch address (`/?k=KEY`). The Flutter app is started with that address (`--launch-url=` or `MESHPOOL_LAUNCH_URL`), fetches it and reads the token and language. This needed no backend change and opens no new way in: the key is still single use, the host and origin checks still apply, and the token stays in process memory. Verified against the real backend.
- **Process model.** `meshpool app` keeps owning the Python service. A `--ui=flutter` switch makes it start the Flutter binary with the launch address instead of the pywebview window, and quit with it. `--ui=web` (the current window) stays as the fallback until Phase 5.
- **Strings and language.** The Flutter app reads `/strings/en.json` and `/strings/ar.json` from the backend, so both front ends share one translation file and `T(key, vars)` semantics (`Strings` in `lib/strings.dart`). Nothing to translate twice.
- **State.** `ChangeNotifier` controllers per feature, a pure-Dart transcript model (`lib/chat/chat_model.dart`) that folds backend events into items. The model has no Flutter imports and is unit tested.
- **Design.** Colours come from `brand/tokens.css` (`lib/theme.dart`), IBM Plex Sans and Mono from `brand/fonts`.

## Packaging impact

| Platform | Today | With Flutter |
|---|---|---|
| macOS dmg | Python launcher in the .app, WKWebView | Flutter runner is the .app executable; the Python tree and bundled tools move to `Contents/Resources`; the Flutter runner starts them. One more Mach-O to sign (ad hoc today). Notarisation later covers both. |
| Windows NSIS | pythonw + WebView2 | `meshpool_ui.exe` plus its DLLs beside the Python tree. WebView2 stops being a requirement for the app window. |
| Linux tar | Chromium app window | GTK 3 runtime library is required (`libgtk-3-0`); this is new and must be checked on target distros. Bundle size grows by about 20 to 30 MB per platform. |

Build: `flutter build macos|windows|linux --release` per runner, then `packaging/build_all.py` copies the bundle in. This adds a Flutter step to each platform job in `release.yml`. Actions minutes are scarce, so the first CI run for it waits for the coordinator and runs once, after local builds pass on a Mac and a Windows machine. Not done yet: this container has no GTK, so only analysis, unit tests and the live-backend test run here. A Mac build needs the person's Mac (Remote Control).

## Arabic and RTL

Flutter handles this better than the web CSS does: `Directionality` and `AlignmentDirectional` flip layout from the locale, text shaping and bidi are in the engine. The app sets `Locale('ar')` from the backend's language and uses start/end alignments throughout. Open items: an Arabic UI font (IBM Plex Sans Arabic, OFL) to bundle, number and date formatting, and the Arabic string pass the web UI also still needs (settings and chat panel strings are English).

## Hard parts (no direct Flutter equivalent)

- Document and deck preview (`preview.js`, `deckview.js`): render server-made page images; no embedded Office. Needs a zoom/pan viewer.
- Terminal (`pty_term.py` + xterm in the page): `xterm` Dart package over `/api/pty`.
- Code editor and diff (`editor.js`, git PR views): a Dart code editor package, diff drawn from the API's hunks.
- Markdown with tables, code, math in replies: `flutter_markdown`-style renderer plus custom table widgets.
- Embedded browser view: backend streams frames; draw them and send input back.
- Drag and drop of files, native file pickers, notifications: plugin per platform.

## Feature parity inventory

The web UI is about 12,600 lines of JS across these areas. Each must reach parity before the web UI is retired.

1. Shell: sidebar of chats and projects, nav, search, command palette, keyboard shortcuts, toasts, dark/light.
2. First run and onboarding (`firstrun_api.py`, sign-in, provider, samples).
3. Home and composer: model menu, attachments, styles, effort, plan mode, internet toggle, slash commands.
4. Chat: streaming text, tool groups, approvals, questions, steer, take back, retry, rewind, fork, checkpoints, receipts, deck/office cards, goals.
5. Projects and Your work (`projects.js`, `yourwork.js`, `worktree.js`, `goal.js`).
6. Preview panel: files, images, PDFs, decks, spreadsheets, git changes, PRs, CI, terminal, browser.
7. Editor (`editor.js`).
8. Memory (`memory.js`) and company style (`company.js`).
9. Settings: models and providers, connectors and MCP, plugins and skills, capabilities, data, notifications, profile, slide library, harnesses.
10. Pages: artifacts, scheduler, insights, support, about.
11. Arabic and RTL, accessibility (focus, screen readers, high contrast).

## Phases

| Phase | Scope | Exit |
|---|---|---|
| 0 (done) | Toolchain, scaffold, handshake, API client, SSE, transcript model, strings, theme, shell with chat list and chat view | Analyzer clean, unit tests, live test against real backend (done) |
| 1 | Composer (attachments, model menu), markdown, tool groups polish, approvals, questions, stop, new/rename/delete/pin chat, first run | One real task start to finish in Flutter |
| 2 | Projects, search, command palette, settings (models, providers, connectors), memory | A new user can set up and work without the web UI |
| 3 | Preview panel: files, decks, sheets, git, terminal, browser; editor | Files and decks open and edit in Flutter |
| 4 | Packaging on all three platforms, `--ui=flutter` behind a setting, Arabic font and pass, accessibility | Installers run on clean Mac, Windows, Linux |
| 5 | Flutter becomes the default; web UI remains one release as `--ui=web`, then removed with pywebview and WebView2 handling | Parity checklist signed off |

## Risks

- Parity is a large job; the preview panel and editor are the longest.
- Linux needs GTK 3; some minimal distros lack it.
- Two UIs to keep working during the migration: new backend features must land in the API first, never only in the web page.
- Security: the native client must keep the current rules (token in memory only, no launch key in logs); web content shown inside Flutter must stay sandboxed as it is today.
