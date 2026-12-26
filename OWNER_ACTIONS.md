# Owner actions

Things only the repository owner can do: accounts, certificates, secrets and settings that code cannot create. Each
item says what to do and where the result goes. Until an item is done, the part it unlocks stays off or unsigned; the
builds keep working without it.

## Before you tell customers about a release

A. The release this branch prepares is unsigned until items 1 to 6 are done: Mac users see Gatekeeper and Windows users
   see SmartScreen. Sign before a customer rollout.
B. Launch the Apple silicon (arm64) Mac app from the release on a real Mac before announcing it: open it, add a key,
   send one message, make one file. No CI runner here launches the arm64 app.
C. Mac stress check for the multi-chat fix (PR 61): on a real Mac, open three chats and run a task in each at the same
   time for ten minutes. The app must not quit.
D. Run `python testkit/gateway_probe.py` with a real meshpool key (`MESHPOOL_API_KEY`, `MESHPOOL_BASE_URL`). It checks
   that repeated prompts hit the cache and compares billed cost with list cost. Exit 1 means the gateway is not
   caching as promised; see [docs/gateway-requirements.md](docs/gateway-requirements.md).

## Mac signing and notarization

1. Join the Apple Developer Program as an organization (developer.apple.com/programs). Identity checks can take a few days.
2. Create a "Developer ID Application" certificate, export it with its private key as a `.p12`, and add these
   repository secrets (Settings, Secrets and variables, Actions): `MAC_CERT_P12_BASE64`, `MAC_CERT_PASSWORD`,
   `MAC_SIGN_IDENTITY`, `APPLE_ID`, `APPLE_APP_PASSWORD`, `APPLE_TEAM_ID`. Where each comes from:
   [docs/RELEASING.md, Signing checklist](docs/RELEASING.md#signing-checklist).
3. After the next release build, check a downloaded `Meshpool.dmg` with the commands in that checklist.

## Windows signing

4. Create an Azure Artifact Signing (Trusted Signing) account and a Public Trust certificate profile in the Azure
   portal, and finish its identity validation.
5. Create an app registration with the Certificate Profile Signer role on that account, and add these repository
   secrets: `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_SIGNING_ENDPOINT`,
   `AZURE_SIGNING_ACCOUNT`, `AZURE_CERT_PROFILE`. Details: [docs/RELEASING.md](docs/RELEASING.md#signing-checklist).
6. After the next release build, run `signtool verify /pa /v Meshpool-Setup.exe` on a downloaded copy.

## Security reporting

7. Turn on private vulnerability reporting: repository Settings, Code security, Private vulnerability reporting, Enable.
   [SECURITY.md](SECURITY.md) tells people to use it.
8. Create the mailbox `security@meshpool.ai` and make sure someone reads it. Then add it to SECURITY.md (a comment
   there marks the spot).

## Gateway (meshpool.ai), owned outside this repository

9. Build what [docs/gateway-requirements.md](docs/gateway-requirements.md) asks for: sticky routing per conversation,
   cached-token counts, one spend counter for the budget stop and the spend header, the intermittent HTTP 400 on
   streamed chat completions, the pricing info field, the sign-in endpoints, and company accounts.
10. Confirm each gateway data control that [docs/DATA.md](docs/DATA.md) marks "to be confirmed": retention, zero data
    retention by provider, the EU region, and PII masking per key. Edit DATA.md to match.
11. Once the gateway returns `{"meshpool": {"discount_pct": ..., "pricing_note": "..."}}` on `GET /v1/models` or
    `GET /v1/meshpool/info`, turn on `MH_GATEWAY_PRICING_INFO=1` (off by default). Until then setup shows no number.
12. Sign in with meshpool: build the endpoints in [docs/dev/signin-contract.md](docs/dev/signin-contract.md). The
    redirect must accept any port on 127.0.0.1 at `/oauth/callback`. Then set `MH_SIGNIN_AUTHORIZE_URL`,
    `MH_SIGNIN_TOKEN_URL`, `MH_SIGNIN_DEVICE_URL`, `MH_SIGNIN_CLIENT_ID` and turn on `MH_MESHPOOL_SIGNIN=1`.

## Sign-in clients: one click for Gmail, Slack, HubSpot and others

These services sign in only apps they know. Until meshpool is registered with them, each customer has to make a client
of their own (the app shows them how, on the service's card). Register meshpool once per service and nobody has to.
Every one is off today: its value in `app/defaults/build.json` is empty.

How it works for every service below:

- Put the client ID in `app/defaults/build.json` under the key named in its last step, and make a release. Nothing else
  changes. People who already use a client of their own keep it. If you replace an ID later, people are asked to sign
  in again when their access runs out, and get the new one.
- Register exactly one redirect address: `http://127.0.0.1:8765/oauth/callback`. When port 8765 is taken, the app runs
  on the next free port and listens on 8765 only while someone signs in, so no other port needs registering. If a
  service accepts only the localhost spelling, register `http://localhost:8765/oauth/callback` and add a line such as
  `"slack_redirect": "http://localhost:8765/oauth/callback"` to `build.json`.
- **Never put a client secret in `build.json`, except Google's.** This repository and the installers are public, so
  anyone could read it. meshpool signs in with PKCE, which needs no secret when the service allows a public client. If a
  service insists on a secret, leave its value empty: customers keep using their own client, or you decide to run a
  small server that holds the secret (not built).
- Try it before a release: `MESHPOOL_SLACK_CLIENT_ID=<the id> python -m meshpool_harness ui` from `app/`, then connect
  the service in Directory. The same variable works in a company's config file.
- The steps were written without opening any of these sites. Page names may have moved, and points marked "check" are
  not confirmed.

### Google (Gmail, Google Calendar, Google Drive)

1. Open https://console.cloud.google.com and create a project named meshpool, owned by the company account.
2. Under APIs and services, Library, turn on the Gmail API, Google Calendar API and Google Drive API. Turn on the Gmail
   MCP, Calendar MCP and Drive MCP APIs too if they are listed (check).
3. Under OAuth consent screen, choose External, and fill in the name, logo, support address, https://meshpool.ai,
   https://meshpool.ai/privacy and https://meshpool.ai/terms.
4. Add the scopes `https://www.googleapis.com/auth/gmail.modify`, `https://www.googleapis.com/auth/calendar` and
   `https://www.googleapis.com/auth/drive`.
5. Submit it for verification. Gmail and Drive scopes are restricted: Google also asks for a yearly security assessment
   by an outside firm, which costs money. Until it is verified, at most 100 people can sign in and they see a warning.
6. Under Credentials, create an OAuth client ID of type Desktop app. It takes no redirect address: any port at
   `http://127.0.0.1/oauth/callback` works.
7. Put the ID in `google_client_id` and the secret in `google_client_secret`. Google's own guidance says the secret of a
   desktop client is not confidential.

### Slack

1. Open https://api.slack.com/apps and create an app from scratch in the company workspace.
2. Under OAuth and permissions, add the redirect address `http://127.0.0.1:8765/oauth/callback`, and turn on PKCE so
   that no secret is needed (check).
3. Add the user token scopes for searching, reading and posting, and turn on the Slack MCP server for the app.
4. Submit the app to the Slack Marketplace. Slack lets only listed apps, or apps used in their own workspace, use its
   MCP server (check), so other companies cannot sign in before that.
5. Put the client ID in `slack_client_id`.

### HubSpot

1. Open https://developers.hubspot.com and sign in to the company's developer account.
2. Under Development, MCP auth apps, create an app named meshpool with the redirect address
   `http://127.0.0.1:8765/oauth/callback`.
3. See whether it signs in without its secret (check: try it with only the client ID, as above). If HubSpot asks for the
   secret, stop here and leave the value empty.
4. Put the client ID in `hubspot_client_id`.

### Box

1. Open https://app.box.com/developers/console and create a custom app with user authentication (OAuth 2.0).
2. Add the redirect address `http://127.0.0.1:8765/oauth/callback` and the scopes to read and write files.
3. See whether it signs in without its secret (check). Box normally asks for one: then leave the value empty.
4. Publish the app, so that administrators of other Box accounts can allow it.
5. Put the client ID in `box_client_id`.

### Docusign

1. Open https://developers.docusign.com and create an app under Apps and keys, with an integration key.
2. Choose Authorization code grant, and answer No to whether the app can keep a secret: that makes it a public client
   with PKCE.
3. Add the redirect address `http://127.0.0.1:8765/oauth/callback`.
4. Make the required test calls, then ask for go-live. Only then does the key work for real accounts.
5. Put the integration key in `docusign_client_id`.

### Mailchimp

1. Sign in to Mailchimp and open https://admin.mailchimp.com/account/oauth2/ (Account, Extras, Registered apps).
2. Register an app named meshpool with the redirect address `http://127.0.0.1:8765/oauth/callback`.
3. See whether it signs in without its secret (check). Mailchimp normally asks for one: then leave the value empty.
4. Put the client ID in `mailchimp_client_id`.

### Crunchbase

1. Sign in at https://www.crunchbase.com with the company account and look for apps in the API settings. If there are
   none, ask Crunchbase how a desktop app registers for its MCP server (check: no public page was known).
2. Register meshpool with the redirect address `http://127.0.0.1:8765/oauth/callback`, as a public client if they offer it.
3. Put the client ID in `crunchbase_client_id`, unless it needs a secret.

### Salesforce

1. Check the address first, since it is the one connector never tried against the live service: run
   `python testkit/connectors_live.py --connectors` and look at the `salesforce` line. If it says BROKEN, correct the
   address in `app/meshpool_harness/mcp_apps.py` from Salesforce's documentation of its hosted MCP servers.
2. Open https://login.salesforce.com with an administrator of an org you own (a free Developer Edition works), then
   Setup, External Client App Manager, New External Client App.
3. Turn on OAuth, add the callback address `http://127.0.0.1:8765/oauth/callback`, add the scopes `mcp_api` and
   `refresh_token`, require PKCE, and turn off "Require secret for web server flow".
4. Package it so that other orgs can allow it. Their administrator still has to turn on the MCP server in their Setup.
5. Put the consumer key in `salesforce_client_id`.

### LSEG

1. Open https://www.lseg.com/en/solutions/ai-finance-solutions/lseg-mcp and press Request details. Ask to have meshpool
   added as an app that LSEG customers can use with its MCP server. The page has no form where you register an app
   yourself, and LSEG's sign-in service refused to register one (tried on 27 December 2026).
2. Give them the redirect address `http://127.0.0.1:8765/oauth/callback`, and ask for a public client with PKCE.
3. Put the client ID in `lseg_client_id`, unless it needs a secret.

### PitchBook

1. PitchBook signs in only AI platforms that it approved (https://pitchbook.com/help/getting-started-with-pitchbook-premium-connector
   lists them). Its sign-in service refused to register meshpool on 27 December 2026. Ask PitchBook to approve it.
2. Give them the redirect address `http://127.0.0.1:8765/oauth/callback`, and ask for a public client with PKCE.
3. Put the client ID in `pitchbook_client_id`, unless it needs a secret.

### Asana

1. Open https://app.asana.com/0/my-apps, press Create new app and choose MCP app.
2. Under OAuth, add the redirect address `http://127.0.0.1:8765/oauth/callback`.
3. Under Manage distribution, choose Any workspace.
4. See whether it signs in without its secret (check). Asana's sign-in service says that it takes a client with a
   secret: then leave the value empty.
5. Put the client ID in `asana_client_id`.

### Odoo and Shopify

Nothing to register. Every customer has an address of their own and makes a key there; the app shows how. Both were
tested against stand-ins only. Before announcing them, connect a real Odoo (one of version 19 or later and one older) and a
real Shopify store once, and ask for the last five orders.

## Company rollout

13. Try the silent Windows install (`Meshpool-Setup.exe /S`) and the Intune steps in
    [docs/setup/it-deployment.md](docs/setup/it-deployment.md) on a real Windows machine. The installer is per user,
    so the Intune install behavior must be "User".
14. Confirm these pages exist, since Settings links to them: https://meshpool.ai/privacy, https://meshpool.ai/terms,
    and docs/DATA.md on GitHub (live once this branch is on main).
15. Decide whether the teams profile's sample card should start a paid request on its own. It does now ("It starts
    right away" on the card); the old rule was that it waits for a click on Send.
16. Arabic: have a native speaker review `app/meshpool_harness/ui/strings/ar.json` (marked machine draft). Only the
    sidebar, composer and message bubbles are mirrored for right-to-left so far.

## Repository settings

17. Make the `pr-fast` check required for pull requests to main (Settings, Branches, branch protection).
18. On the first pull request after this lands, confirm `tests.yml`'s `paths` filter runs tests for a change to
    `packaging/release-notes.md` and skips other Markdown-only changes.

## Decisions

19. Download file names still say `Meshpool.dmg`, `Meshpool-Setup.exe` and so on. Decide whether to rename them to
    lowercase; installers, the updater and docs would all change together.
20. [docs/internal-move-list.md](docs/internal-move-list.md) lists internal docs and large fixtures that could move to
    a private repository, with sizes. Nothing was moved.
21. PR 58 (DCF research engine) was not part of this release. Review and merge it separately.
22. The one-line install command downloads `install.sh` itself from `main`. The script then installs the latest
    release, verified. Point the command at a release asset if you want the script pinned too.

## Slide library licensing

**Decision, 6 December 2026:** the owner chose to keep the slide library bundled in the app and the repo, and to
leave the external asset mode off. Releases ship the library inside the installers as before. Step 1 below is a
recommended follow-up, not a blocker. Step 2 applies only if think-cell's answer requires it.

The built-in slide library in `app/engines/forge/data/slide-library/` (about 50 MB) is think-cell material. Its
`NOTICE.md` says it is included with think-cell's permission, for use in meshpool only. It is not covered by the
Apache 2.0 license. But it sits in a public Apache 2.0 repo, so anyone can download it from GitHub, from every tag,
and from the `Meshpool-src.tar.gz` file attached to each release.

### Step 1. Ask think-cell in writing (recommended)

Ask think-cell for written confirmation of these points:

1. Is public redistribution in a public GitHub repo under an Apache 2.0 license covered by the permission?
2. Is it covered inside the published installers and `Meshpool-src.tar.gz` release files?
3. If not: may the files stay in the git history, or must the history be rewritten?

Keep the answer with the project records. If the answer is yes to 1 and 2, nothing else in this section is needed.

### Step 2. If public redistribution is not covered

Do all of the following, in this order.

**a. Build the archive and its checksum.** From the repo root (needs `tar`, `zstd` and `gzip`):

```sh
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/meshpool_harness/__init__.py)
A="slide-library-$VER"
tar -C app/engines/forge/data --sort=name --owner=0 --group=0 --numeric-owner \
    --mtime='2020-01-01 00:00Z' -cf "$A.tar" slide-library
zstd -q -19 -T0 -o "$A.tar.zst" "$A.tar"
gzip -9 -n -c "$A.tar" > "$A.tar.gz"
sha256sum "$A.tar.zst" > "$A.tar.zst.sha256"
sha256sum "$A.tar.gz"  > "$A.tar.gz.sha256"
```

The release workflow can do the same: run it by hand with `platforms: both` and `library_asset: true`. That attaches
the four files to the release. Do not use it on a public release while the library must stay private: release files
on a public repo are public.

The installed app can read `.tar.gz` without extra packages. It reads `.tar.zst` only when the `zstandard` package
is installed (or on Python 3.14). The bundled runtime does not ship `zstandard` today, so point the app at the
`.tar.gz` file. If the address ends in `.tar.zst` and no zstd decoder is installed, the app tries the `.tar.gz` file
with the same name.

**b. Host the archive privately.** Put `$A.tar.gz` and `$A.tar.gz.sha256` on storage that only meshpool customers can
reach (for example a private bucket behind a signed or customer-only address). Do not attach them to a public GitHub
release.

**c. Turn the asset mode on.** The app downloads the archive once, checks its SHA-256, refuses it if it does not match,
and unpacks it into the data folder (`<data folder>/slide-library-asset/<version>/`). Set it in one of two ways.

In the environment (for testing, or a launcher):

```sh
export MH_LIBRARY_ASSET_URL="https://your-private-host/slide-library-$VER.tar.gz"
export MH_LIBRARY_ASSET_SHA256="$(cut -d' ' -f1 slide-library-$VER.tar.gz.sha256)"   # optional
```

Without `MH_LIBRARY_ASSET_SHA256`, the app reads the checksum from the same address plus `.sha256`.

In packaging, so every installed app has it: write this file before the build packs the app folder.

```sh
printf '{"url": "%s", "sha256": "%s"}\n' \
  "https://your-private-host/slide-library-$VER.tar.gz" \
  "$(cut -d' ' -f1 slide-library-$VER.tar.gz.sha256)" \
  > app/meshpool_harness/library_asset.defaults.json
```

Do not commit that file if the address must stay private. The environment variables win over the file.

The download runs on the first deck build and from Settings (the slide library action `download_asset`). A failed
download never stops a build. Until the library is installed, decks are built without it.

**d. Check it works.** On a test machine with the setting in place:

```sh
cd app
python -c "from meshpool_harness import library_asset as LA; print(LA.ensure())"
python -c "from engines.forge import kb; print(kb.builtin_root())"
```

The second line must print a folder inside `slide-library-asset`.

**e. Remove the folder from the repo in a normal commit.** Keep the files on disk for building the archive:

```sh
git rm -r --cached app/engines/forge/data/slide-library
echo "app/engines/forge/data/slide-library/" >> .gitignore
git add .gitignore
git commit -m "Ship the built-in slide library as a separate download"
```

Tests that expect the bundled library (for example `app/tests/test_forge_builtin_library.py`) then need the library
on disk or the asset mode set. Check them before you merge.

**f. Decide about the git history.** After step e, the files are gone from the current code but still in every
older commit, tag and `Meshpool-src.tar.gz` release file. Either:

- accept that the history still holds them, if think-cell agrees; or
- rewrite the history, if think-cell asks for it. This changes every commit hash. Every clone and fork keeps the old
  history, and open pull requests break. Do it from a fresh mirror clone:

```sh
pip install git-filter-repo
git clone --mirror https://github.com/hamzaziada4422/meshpool-harness.git
cd meshpool-harness.git
git filter-repo --invert-paths --path app/engines/forge/data/slide-library/
git remote add origin https://github.com/hamzaziada4422/meshpool-harness.git
git push --force --mirror origin
```

Then delete the `Meshpool-src.tar.gz` files from old releases (or the old releases themselves), and ask GitHub
support to purge cached views of the removed files and of old pull requests.

### What must stay inside the library

Everything made from the library stays inside the library folder or inside the asset: thumbnails, labels
(`labels.sqlite`), derived layouts, chart presets and icons. Do not copy any of it into other folders of the repo,
into tests, docs or examples. Caches the app writes at run time go to the user's data folder
(`slide-library-cache`, `slide-library-asset`), never into the repo.

## Slide library: publishing a new online version

The app downloads `dist/meshpool-slide-library.zip` from the public repository `hamzaziada4422/meshpool-slide-library`
(branch `main`) into `<data folder>/online-library`, and checks for a newer one once a day by its checksum. To publish
a new version: from `app/`, with `MESHPOOL_KB` set to a checkout of the library repository and `MH_ONLINE_LIBRARY=0`,
run `python -c "from engines.forge import library_share as SH; SH.export_library('meshpool-slide-library.zip')"`,
write the archive's SHA-256 to `meshpool-slide-library.zip.sha256`, copy both into the library repository's `dist`
folder, commit them to `main` and push. Every installed app picks it up within a day; nothing in this repository changes. Keep
the repository public, and keep logos, brand colours and the source decks' content out of it (the user's rule,
13 Dec). `MH_ONLINE_LIBRARY=0` turns the download off on one computer; `MH_ONLINE_LIBRARY=https://...` points it at
another archive.

## Slide library: other decisions for the owner

### Optional: label the uncertain layouts with a vision model (about US$0.03)

Every layout is labelled in code. 64 usable layouts could not be placed with certainty by the rules and keep their
ingest category. To label them with the cheapest vision model, set a key and run:

```
cd app && MH_VISION_API_KEY=... python ../testkit/library_label.py --vision
```

The script prints its estimate first (8 contact sheets, about US$0.03) and stops if it is above what is left of the
US$5 budget. Results are cached in the library folder, so a rerun makes no call. No model call was made in this work.

### Optional: ship a slimmer library

`docs/deck-engine/library-report.md` lists what a slimmer asset could drop: 214 unusable layouts (23.4 MB), 164
undrawn PNG and EMF icons (0.7 MB) and 2 denied layouts. Together that takes the library from 53 MB to about 29 MB.
Nothing was deleted. Decide together with the licensing question above.

### Optional: trace the PNG icons

152 of the 153 PNG library icons are simple one-colour shapes. With `potrace` installed they could be traced to SVG
and drawn as shapes. It is not installed in the build environment, so nothing was converted.

### No original decks needed

All 498 rejected per-slide files are accounted for: 497 are slides of decks the library already holds, and 1 is not
a slide file. You do not need to send any original deck.

### Left out on purpose

- Table styles from the library. 7 of its 8 tables carry no fills, only lines; the eighth has a light header tint.
  The engine's own tables already do this with checked number alignment, so nothing was taken over.
- Gantt layouts. The picker fills words, never positions, so a library gantt would keep the template's bars at the
  wrong dates. The engine draws its own gantt.

## P2 remeasure: office and coding with repeats (needs bench keys, US$5 to US$10)

Why: the finished-product plan's P2 asks for office and coding numbers re-measured on today's tree, with repeats and
intervals, before README claims are strengthened and before 0.1.0. The agent that prepared this had no
`~/.meshpool-bench.env`, so nothing was run.

What to run, on a machine with Codex CLI 0.171, Pi, Hermes and LibreOffice:

```sh
testkit/remeasure_p2.sh --dry-run          # prints every command, spends nothing
testkit/remeasure_p2.sh                    # writes docs/results/<date>-remeasure/ and its REPORT.md
```

Spend estimate (DeepSeek V4.1 Flash list prices, from the last rounds' raw rows; the gateway has billed up to 2x list):

| Step | Runs | Basis | List | At 2x |
|---|---|---|---|---|
| Office-7, 7 tasks x 3, Meshpool Work and Codex | 42 | release018 o7 $0.0084/run; Codex $0.0103/run | $0.39 | $0.78 |
| Decks, 5 x 3, both arms | 30 | release018 decks018 | $0.18 | $0.36 |
| SpreadsheetBench sample, 6 x 3, both arms | 36 | release018 sb018 x1.5 | $0.24 | $0.48 |
| OfficeBench sample, 4 x 3, both arms | 24 | release018 ob018 | $0.11 | $0.22 |
| V2 eval, 52 x 2, Meshpool Code, Codex, Pi, Hermes | 416 | final22 and EVAL52 per-run cost, x2.2 for today's price table | $3.30 | $6.60 |
| DABench, 24 x 2, four agents | 192 | release016 work per-run cost, x2.2 | $0.63 | $1.26 |
| **Total** | | | **about $4.90** | **about $9.70** |

The office rows already use today's price table (in $0.33, cached $0.0066, out $1.32 per 1M); the 0.0.16 coding
rounds used one 2.2x lower, hence the factor. Each step has a hard cap in the script (they add up to US$14), inside the US$20 limit set for this work.

After the run:

1. Add the new `results.jsonl` files to `testkit/routing_evidence.json` (documents: o7, decks, sb, ob; code: code;
   data: data), then `python testkit/routing_evidence.py --write` and review the `app/defaults/routing.json` diff.
   Pi and Hermes get code and data scores only from these rows.
2. Refresh the README comparison table and `docs/BENCHMARKS.md` from `REPORT.md`, losses included.
3. Run `python -m pytest -q -p no:cacheprovider tests/test_routing_evidence.py tests/test_router.py` from `app/`.

## Research, gtm and general stay out of Auto until a suite exists

Since routing table v5 these categories have no scores (no agent was ever measured on them), so Auto uses the chat
mode's default agent and says "No benchmark yet". Measuring them needs a graded suite that does not exist yet
(research with sources, sales copy). That is a decision for the owner, not a run: building one is new work, and the
plan allows leaving the categories out of Auto instead.

## ACP in real editors

The protocol is covered by `app/tests/test_acp_server_e2e.py` on every test run. What the tests cannot see is each editor's own window. Do each check once on a signed-in machine with meshpool installed, then note the result, editor version and meshpool version in the table below.

For each editor:

1. Add meshpool with the settings in [setup/acp.md](docs/setup/acp.md).
2. Open a small project folder and start a meshpool chat in the editor's agent panel.
3. Ask: "Create hello.txt containing hi". The editor should show a permission prompt; choose Allow. hello.txt appears with "hi".
4. Ask again for a second file and choose Deny. No file is created and the chat says so.
5. Ask for something long ("Explain every file in this folder in detail") and press the editor's Stop. The turn ends within a few seconds, and a new message still gets an answer.
6. Undo the first edit with the editor's own undo or revert (meshpool has no ACP undo method; the editor owns this). hello.txt goes back to how it was.
7. Restart with `--profile work` in the args and ask for a short Word document. The .docx is written in the folder.

| Editor | Version | meshpool | Steps passed (1-7) | Date | Notes |
|---|---|---|---|---|---|
| Zed | | | | | |
| JetBrains AI Assistant | | | | | |
| T3 Code | | | | | |

## Decisions made on the owner's behalf (8 December 2026)

Hamza asked for every open decision to be researched and settled. Each line is the choice and its reason. Items that
need an account, a certificate or money stay in the lists above.

23. D7a, LibreOffice in the installer: no change. `release.yml` runs `packaging/verify_lo_prune.py` on the pruned
    LibreOffice (draw a deck, recalculate a workbook, convert a document) before it publishes, so a build without it
    fails. The one check left is a real run on an installed build (item B).
24. D9, signing: ship unsigned until items 1 to 6 exist. README and `docs/SETUP.md` already show the Gatekeeper and
    SmartScreen steps with pictures, which is the safest thing for non-technical users until then. Certificates cost
    money and need identity checks, so they stay with the owner.
25. D10, download file names stay `Meshpool.dmg`, `Meshpool-Setup.exe` (item 19): renaming breaks the updater and every
    saved link for no user benefit. Prose and UI copy are lowercase "meshpool".
26. D10, `install.sh` stays on `main` (item 22): the script only installs the latest verified release, and a pinned
    copy would go stale. Revisit when the script needs to match one build.
27. D10, privacy and terms pages (item 14): all returned HTTP 200 on 8 December 2026, so Settings keeps linking to
    them. Someone must still read that they say what Settings implies. No code can check that.
28. D10, Arabic (item 16), security mailbox (item 8), private reporting (item 7), branch protection (item 17), gateway
    endpoints (items 9 to 12): accounts or a native speaker are needed, so they stay open. Sign in with meshpool stays
    off (`MH_MESHPOOL_SIGNIN` unset) until the endpoints exist, so the first run asks for a key, with `meshpool shadow`
    as the no-key way to see costs.

## Spend cap, pricing and personal data (audit M05 to M18, 8 December 2026)

Decisions the coordinator made for you, and what is still yours:

- **D2, default cap.** Done as $5 per task (each message you send is one task; `/grade` and helpers share it). Typing 0 still means no limit. An install whose config already holds `MH_BUDGET_USD=0` from the old shipped file keeps "no limit": the app cannot tell that from a deliberate 0. Goals (`MH_GOAL_USD`) inherit this number when it is set in the config. Say if the cap should also be per day or per install.
- **D1, DeepSeek prices on the gateway.** Not changed. The app shows a signed difference against the lab list (a loss when the card is dearer) and no longer says "below provider list prices". Decide whether the card changes (items 9 to 11 above).
- **D3, cache tokens on the gateway.** Counted at the card's input rate and labelled "unpublished" (`cache_rate` on each call record). Confirm what `llm.meshpool.ai` really bills for cache hits and publish a cache column; then add `cached` and `cache_write` to `hosts["llm.meshpool.ai"]` in `app/defaults/prices.json`.
- **D6, personal data (decided for you).** Local scrub on by default for social security and card numbers in every request (`MH_SCRUB_PERSONAL` empty), all personal data with `1`, off with `0`. Emails and phones stay readable by default because a model told to write to an address needs it. Gateway-side masking per key needs your gateway account: confirm it and publish it. GPT-6 Astra cache prices stay out of the table until confirmed (C5).
- **DeepSeek peak hours.** Costs are the off-peak list and are labelled so; a call in peak hours (01:00 to 04:00, 06:00 to 10:00 UTC, Monday to Friday) is marked `peak_hour` and costs twice as much on a DeepSeek key. Pricing by the hour was left out so recorded costs do not depend on when a test runs.
