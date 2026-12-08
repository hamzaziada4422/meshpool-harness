# Memory on low-end laptops

Measured on Linux (Python 3.13, headless, mock model), 2026-12-08. RSS is resident memory, PSS counts shared pages once.

| Process | When it runs | Memory |
|---|---|---|
| meshpool backend (Python) | always | 89 MB idle |
| Office, web, assistant, browser MCP servers (Python) | on first tool call, stopped after 60 s idle (browser: per chat) | 33-42 MB each at start, more after a call imports openpyxl and pandas |
| LibreOffice (shared, one for all chats) | on first conversion, stopped after 120 s idle | 230 MB after an xlsx, 280 MB after a pptx |
| Browser: Chromium plus Playwright's node driver | per chat, on first browser call | 410-480 MB (driver 121 MB, Chromium 290-360 MB) |
| Outside agent (Codex, Pi, Hermes) with its helpers | per chat, parked after 120 s idle | not measured here |
| Window (WKWebView or WebView2) | always | not measurable in the cloud; WebView2 runs several processes |

## What changed

- `lowmem.py`: the level comes from total RAM (8.5 GB or less = low, 4.5 GB or less = tight; `MH_LOW_MEMORY=0|1|2` forces it).
  Low halves and tight quarters the idle limits of LibreOffice, helper servers, outside agents and idle chats. A setting
  the user made is never changed.
- The chat's own hidden browser now closes after `MH_BROWSER_IDLE_S` (300 s; less when low) and reopens on the same page.
  Before, it stayed until the chat closed (15 min of idle chat) and cost 400+ MB the whole time. Measured: 863 MB of
  process RSS before the close, 1 MB after, next call reopened on the same URL. Sign-ins stay in the profile folder.
  Not closed: a browser window the user chose to show, the user's own browser, the in-app sign-in browser.
- Hidden Chromium on a low-memory computer starts without GPU process, extensions and background traffic (about 30-40 MB).
  Site isolation is left on: the agent browses untrusted pages.

## Rust

A rewrite would shrink the backend from about 90 MB to perhaps 15 MB, a saving of about 75 MB. The same machine runs
LibreOffice (230-280 MB), a browser (410-480 MB) and a window (WebView2 or WKWebView), none of which Rust changes.
The office engines depend on openpyxl, python-pptx, python-docx and pandas, which have no equivalent in Rust.
Moving the front end to Flutter removes the window's web engine and is the larger structural saving.
