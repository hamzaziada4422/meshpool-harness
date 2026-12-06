# Owner actions

Things only the repository owner can do: accounts, certificates, secrets and settings that code cannot create. Each
item says what to do and where the result goes. Until an item is done, the part it unlocks stays off or unsigned; the
builds keep working without it.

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
8. Create the mailbox `security@meshpool.ai` and make sure someone reads it. SECURITY.md lists it.
