# Where your data goes

This page says what stays on your computer, what is sent to the model, what web search sends, and what "Report this" sends. Items marked "(to be confirmed)" are controls on the meshpool gateway that the gateway owner has not yet confirmed.

## What stays on your computer

meshpool keeps these in its data folder (`MESHPOOL_HOME`, or the per-user folder: `~/Library/Application Support/meshpool` on a Mac, `%APPDATA%\meshpool` on Windows, `~/.local/share/meshpool` on Linux):

| What | Where |
|---|---|
| Settings and your API key | `meshpool.config`, readable only by your user |
| Chats and the files a chat makes | `runs/` |
| Memory (facts meshpool remembers) | `memory/` |
| Projects and folder permissions | `projects.json` |
| Skills, connectors and MCP settings | `skills/`, `connectors.json`, `mcp.json`, `mcp-auth.json` |

Search finds chats and files by meaning, in English and Arabic, with word lists that are part of the app: no model and no network. What it reads is kept in `cache/search.sqlite` in the data folder: chats, the files they made and the files in projects. Incognito chats, and files dropped into a chat, are never in it. A deleted chat or project file leaves it at once. It can be deleted at any time and is made again.

Your files stay in the folders you allow. meshpool does not upload them anywhere on its own. Chats can be deleted after a number of days you choose in Settings, Your data.

New chats start in Skip permissions, unless you chose another mode. In that mode meshpool does not ask before commands, edits, installs, the internet or paths outside the folder. It still asks once before real destruction: deleting a database, deleting a folder recursively outside the working folder (or the home, root or working folder itself), a force push or history rewrite on a shared branch, losing uncommitted work, formatting a disk, deleting cloud resources, and before a command or a web address sends a file, or something private it read, to another computer. It does not ask before a web search.

meshpool keeps its own folder tidy (0.0.43). A chat started without a folder of yours works in its own folder, `chats/<id>` in the data folder. Temp files there (`tmp/`, caches, files named `tmp_*` or `*.tmp`, and meshpool's own working copies in `.meshpool/work`) are deleted once the chat has not used them for 6 hours (`MH_TEMP_KEEP_HOURS`). Temp folders that a meshpool process left in the system temp folder when it crashed are deleted too. The data folder stays under a storage limit, 15 GB by default (Settings, Your data, Storage; `MH_STORAGE_LIMIT_GB`). When it goes over, meshpool deletes more temp files, then the oldest Undo copies, then the app window's cache. It never deletes outputs, chats or files you attached. If only those are left, the Storage card says so and leaves the choice to you. Folders you chose yourself are never cleaned.

Undo copies are kept in the data folder. File contents sit in `runs/checkpoints/`, shared by chats that work in the same folder. Each chat keeps its turn list in `runs/sessions/<id>/checkpoints/`. The copies include files of the chat's folder, including `chats/<id>` when the chat has no folder of yours.

The quick window. meshpool takes a picture of the screen, or copies the text you selected in another app, only when you press that button in the quick window. It shows you what it took, and nothing is sent until you send your message. Until then it is kept on this computer with the window, so that it is still there when the window loads again; it is removed when you send it, take it off, or start meshpool again. The text comes through the clipboard, and what was on the clipboard before is put back. The shortcut you chose is kept in `quick.json` in the data folder.

Odoo and Shopify (0.0.52). When you connect one, meshpool on this computer talks straight to the address you entered, with the key you made there. The address is in `connectors.json` and the key in `mcp-auth.json`, which only your user account can read. Chats can read what your key allows, and meshpool asks before it changes anything, except in Skip permissions and Bypass permissions.

Sign in with meshpool (0.0.44). At start-up the app asks meshpool's sign-in service for the gateway it uses (`id.meshpool.ai`, or `id.stg.meshpool.ai` for staging) whether it accepts the desktop app. The request carries no account details and no key. The yes or no is kept in `signin_probe.json` in the data folder. When you sign in, the service sends back a meshpool key for this computer, which is saved like a pasted key; it appears on your API keys page at meshpool.ai, and revoking it there signs this computer out. From 0.0.46 signing in is the only way to connect a meshpool account; the app can point at meshpool's staging server for testing (Production / Staging under the Sign in button), which only changes the address it uses. `MH_MESHPOOL_SIGNIN=0` turns all of this off and brings back the key box.

## What goes to the model

To answer, meshpool sends the model:

- your messages, and the conversation so far;
- the parts of files and web pages the agent reads while it works, and the output of commands it runs;
- the names and results of the tools it uses;
- the memory items it recalls for the request;
- what you say with the microphone button or key, as sound, to be turned into words. meshpool listens only while you use it,
  puts the words in the message box without sending them, and keeps no recording. Sound cannot be searched for personal data
  before it goes. With faster-whisper on this computer and no speech model at your service, the sound stays here.

Read aloud uses this computer's own voices only; the text of a reply goes nowhere to be read.

This travels through the meshpool gateway (`https://llm.meshpool.ai/v1`) to the model provider that serves the model you chose. If you set your own endpoint and key in Settings, it goes to that endpoint instead, and its terms apply. Connectors you turn on send requests to those services as well.

## Web search

Search words go from this computer straight to outside search engines. By default meshpool asks Exa, You.com, Tavily, Context.dev, a metasearch library (Brave, Yahoo, Mojeek and Startpage), Bing, Yahoo, Brave, DuckDuckGo and Mwmbl. A search key in Settings (Brave, Tavily, Serper or a SearXNG address) is tried first. Turn web access off with Use the internet in Settings, Capabilities (`MH_INTERNET=0`), or with No internet for this chat. No internet in this project is for the chats you start after that.

## What "Report this" sends

Today, **Report this** opens a new issue on GitHub in your browser, with a form pre-filled with:

- the app version and your operating system;
- the agent and model of the open chat;
- the error text, cut to 1,500 characters, when you reported from an error.

Nothing is sent until you press Submit on GitHub. Your chats and files are not added. Read the form before you submit, because error text can contain a file name.

## Personal data on this computer

Tool output and tool cards in the chat, incident logs and error details hide email addresses, phone numbers, US social
security numbers, card numbers (13 to 19 digits that pass the Luhn check) and the user name in a home folder path
(`/home/jane` becomes `~`), next to keys and passwords (`redact.py`). Names and addresses written as words are not
detected. Your messages, the replies and the files keep the real values, on the screen and in the saved chat. Copy diagnostics
hides keys, the home folder, email addresses, phone numbers and card numbers.

Every chat request to a model has email addresses and US social security numbers (written with dashes) taken out before it
leaves this computer: in your messages, tool results, tool calls and file text. How depends on the kind of chat:

- **Most chats** (the ChatGPT sign-in included) replace each address and social security number with a numbered word such as
  `[email-1]`. When the answer comes back, meshpool puts the real value in again, so the reply reads normally and a file or
  command the model writes holds the real value. **Phone numbers, card numbers and the user name in a home folder path are sent
  as they are written:** the rules for them also take plain figures in a table for a phone or card number, and the model has to
  read those. An address written so that it cannot be told where it begins or ends, or that is part of the name of a file, is
  sent as it is too, also when the same address was taken out elsewhere (examples below).
- **Chats with a model that is set to the Responses interface, the summary of a long chat, and the parts of meshpool that build
  slides, workbooks and documents on their own** use the plain words `[email]`, `[phone]`, `[SSN]`, `[card]`, and `~` for the
  home folder. These are not put back: the model may write `[email]` into the answer or into a file, and a summary keeps the
  plain word in place of the value.

What a connected tool server says about its own tools (their descriptions and default values) goes to the model as it is.

What is not taken out: pictures and scanned pages, names and postal addresses, keys and passwords in a file (an agent may
need them to fix that file), an address or number written in a way the rules do not know, an address right behind a backslash
(`list\nina@...` may be a folder, or a line break as program code writes it), one with something else written against it (a character written as a
code, an accented letter, a name in two scripts, `o'brien@...`), and a file named after an address (`nina@corp.test.csv`). Most chats
send all of this as it is; the chats with the plain words mostly replace such an address with `[email]`. Web search words are not taken out either. Another agent in the app (Hermes, Codex,
OpenCode, Pi, Claude Code) gets your request as you wrote it. That includes Office work: where Hermes is set up, meshpool
hands requests for workbooks and other Office files to it by itself. "Hide personal data from the model" in Settings (`MH_SCRUB_PERSONAL`) is on by default; `2` hides only social
security numbers, and card numbers in the places above, and `0` hides nothing. This happens on this computer. It does not replace masking on the gateway (below).

## Gateway controls (to be confirmed)

These are set on the gateway, not in the app. We have not confirmed how each works, so none is promised here.

| Control | Status | Owner action |
|---|---|---|
| Retention: how long the gateway keeps prompts and replies, if at all | (to be confirmed) | Confirm with gateway owner |
| Zero data retention, by model provider | (to be confirmed) | Confirm with gateway owner |
| EU region: serving EU customers from EU infrastructure | (to be confirmed) | Confirm with gateway owner |
| PII masking, set per key | (to be confirmed) | Confirm with gateway owner |

The spec for the gateway owner is in [gateway-requirements.md](gateway-requirements.md).
