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
