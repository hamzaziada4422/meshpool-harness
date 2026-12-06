# Polish decisions for the owner

Each item needs your call. The recommendation is what the branch does now, or what it will do unless you say
otherwise. Work carries on around each one.

## D1. The price line in onboarding

Onboarding says the meshpool key gives "every model on one key, 10 to 20% below provider list prices". A test pins
the wording to meshpool's stated pricing (test_cxo_onboarding_home.py, C-copy-1). It is a pricing claim made inside
the app, and the evaluations do not cover it.

Recommendation: keep it only if meshpool.ai/pricing states the same today; otherwise shorten it to "Every model on
one key." The branch keeps it unchanged.

## D2. Prices in the model picker

The picker shows no prices. app/defaults/prices.json has provider list prices per 1M tokens; the meshpool endpoint
lists models without prices.

Recommendation: show the price per 1M tokens (input and output). The branch now does this from app/defaults/prices.json:
on llm.meshpool.ai it shows meshpool's published rate card, elsewhere the provider's list price, and nothing when
neither is known. Open question: whether to label list prices as such on other endpoints.

## D3. Approvals on a first task

Work starts in "Asks before changes". The sample starter asked 8 times, including to delete its own preview files,
and a spreadsheet asked "Run a Python step?" 8 times (POLISH_AUDIT F1). A new user clicks Allow without reading, which
teaches them that approvals mean nothing.

Recommendation: in Work, inside the chat's own folder, run steps and write or delete files without asking. Keep
asking before anything outside that folder, before using the internet and before installing anything. Code and
folders the user picked keep today's behaviour. This changes a safety default, so the branch waits for your answer.

## D4. Download size

The installers are 705 MB (Mac), 818 MB (Windows) and 1,120 MB (Linux), mostly LibreOffice and Chromium.

Recommendation: download Chromium on first use of browsing or computer use, which removes about 150 to 200 MB. Keep
LibreOffice bundled, because the office checks need it on the first task. Needs a hosted download and a checksum,
so it waits for your answer.

## D5. Signing certificates

The release workflow will be ready for a Developer ID certificate with notarisation and stapling on macOS and an
Authenticode certificate on Windows, reading them from repository secrets. Nothing is signed until the certificates
exist.

Recommendation: buy both (an Apple Developer account, and an OV or EV code-signing certificate for Windows) and add
the secrets named in the workflow. Until then SETUP.md and the download page show the confirm steps.

## D6. Where meshpool works by default

You asked for a default meshpool folder with the option to pick another, as Codex and Claude Code do. The branch now:
Code works in ~/meshpool projects until another folder or a repository is picked; Work chats keep a private folder
each, with their files shown in the chat; onboarding asks nothing about folders.

Open question: should Work chats also save into a visible folder (for example one subfolder per chat inside
~/meshpool projects) so people can find their files in Finder or File Explorer? That changes what is deleted with a
chat and what an agent may do without asking, so it waits for your answer. Recommendation: yes, one subfolder per
chat named after the chat, never deleted with the chat.

## D7. Own key in onboarding

On 3 Dec 2026 onboarding was limited to the meshpool key. Your polish brief asks for the meshpool key or the user's
own OpenAI-compatible key. The branch follows the brief and keeps the ChatGPT sign-in hidden.

Recommendation: keep the brief's version.

## D8. The capitalised app and installer names

Every name a user reads in the app is lowercase: the page lowercases older saved names ("Meshpool Work") on display.
What stays capitalised is outside the page: the app bundle and window name (Meshpool.app, the Windows notification
name), the installer files (Meshpool.dmg, Meshpool-Intel.dmg, Meshpool-Setup.exe, Meshpool-Linux-x64.tar.gz), the data
folder an older install made (~/Library/Application Support/Meshpool, ~/Meshpool Projects, kept so nothing is lost),
the HTTP User-Agent and the X-Meshpool-Token header.

Recommendation: rename the bundle and the installer files to lowercase in one release, with the old download links
redirected (the README and the auto-updater both point at them), and keep the old data folders as they are. Renaming
breaks existing links and the updater's file lookup, so the branch leaves them unchanged.

## D9. Helper scripts left beside the user's files (F15)

On a real spreadsheet task the model wrote inspect_xlsx.py next to the workbook, and the turn listed it as a changed
file. The model is already told to put check scripts in $TMPDIR. A rule that hides or moves files would act on the
user's folder and could hide real work.

Recommendation: in Work chats only, list a new .py, .sh or .js file the turn created in the folder under "Helper
files" (collapsed) instead of with the results, and offer Delete helper files. Nothing is moved or deleted without
the click. The amber "2 to look at" on a one-slide summary needs a real run to see which checks fired; I left it for
the next run with a key.
