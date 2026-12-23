<img src="../app/meshpool_harness/ui/brand/mark.png" alt="Meshpool" width="44">

# Releasing an update

1. **Change the code** in `app/`. Then run the unit tests:

   ```sh
   cd app
   python -m pytest -q tests
   ```

2. **Bump the version** in one place: `__version__` in `app/meshpool_harness/__init__.py`.

   Everything else reads it. `packaging/build_all.py` and `packaging/mac/repack.sh` fill it into `Info.plist` and `installer.nsi`, which hold `@VERSION@` placeholders in the repo; versions starting with `0.` are labelled "beta" in the installer.

   `Meshpool.exe` carries the version too, compiled in from `packaging/win/launcher/winres/winres.json`. `build_all.py` stops if that file disagrees. To bring it in line:

   ```sh
   python packaging/build_all.py --winres          # rewrites winres.json from __version__
   go install github.com/tc-hib/go-winres@latest   # once
   cd packaging/win/launcher && go-winres make --arch amd64   # regenerates rsrc_windows_amd64.syso
   GOOS=windows GOARCH=amd64 go build -ldflags=-H=windowsgui -o Meshpool.exe   # into deps/win/Meshpool
   ```

   Commit `winres.json` and `rsrc_windows_amd64.syso` together.

   **Release notes:** `packaging/release-notes.md` holds only this release, kept short; it becomes the release page. Move the previous release's section to the top of [RELEASE_HISTORY.md](RELEASE_HISTORY.md). To change the page of a release that is already public, run the Release workflow on main with `notes`: it updates the text only.

3. **Build** the Windows installer and the Mac dmgs (see [BUILDING.md](BUILDING.md)). For a code-only update on a Mac that already has the app trees, run `packaging/mac/repack.sh`.

4. **Test** each build:
   - On a Mac, run `packaging/mac/test.sh`.
   - Install the Windows build once on a real PC.
   - Launch the Apple silicon (arm64) build on a real Apple silicon Mac before announcing: open it, add a key, send one message and make one file. No CI runner launches the arm64 app, so this is a person's check.
   - After a change to how chats run, open three chats on a Mac and run a task in each at the same time for ten minutes. The app must stay open.

5. **Publish** from a computer where `gh` is signed in:

   ```sh
   packaging/release.sh X.Y.Z notes.md Meshpool.dmg Meshpool-Intel.dmg Meshpool-Setup.exe
   ```

   The script:

   - stops unless the `tests` workflow passed on the commit of this checkout (see below);
   - writes SHA256SUMS.txt (the in-app update checks the downloaded installer against it);
   - creates the release as a draft;
   - uploads each file with retries, so a slow or shaky connection is fine (rerun the script to resume; a rerun skips files that are already up, re-uploads any that were rebuilt, and always re-uploads SHA256SUMS.txt);
   - publishes the release once every file is on GitHub.

   **The tests must be green on the release commit.** `packaging/tests_gate.py` asks GitHub for the `tests` run of that exact commit, in this script and in the Release workflow (before the Mac builds, and again before anything is published). A run that is missing, still going, cancelled or failed stops the release. So does a run of only some of the jobs. A commit that changed only docs or was marked `[skip ci]` has no run: start one with `gh workflow run tests.yml --ref main -f jobs=all`, wait until it is green, then release. In a stopped Release run, use "Re-run failed jobs": the builds that finished are kept. A release published by hand on GitHub's page is public before the workflow can check it, so run the workflow by hand instead.

   Keep the asset names exactly as they are. The download links in the README point to `releases/latest/download/<name>`, so they always serve the newest release.

   The terminal installers (`install.sh`, `install.ps1`) install the latest release's `Meshpool-src.tar.gz`, checked against its `SHA256SUMS.txt`. They read the tag from `latest.txt` (one line, `vX.Y.Z`), which the Release workflow publishes and lists in `SHA256SUMS.txt`. A release without `latest.txt` still works: the installers then follow the `releases/latest` redirect. A release without `Meshpool-src.tar.gz` breaks the terminal install, so always include it.

## Signing and notarization

Builds are signed only when these repository secrets exist (Settings → Secrets and variables → Actions); without
them the apps are ad hoc signed and users confirm the first launch. With any Mac secret missing, `packaging/mac/sign.sh`
prints which ones and exits 0; with `AZURE_SIGNING_ENDPOINT` empty, the Windows signing steps are skipped.

### Signing checklist

**Mac** (read by `packaging/mac/sign.sh`, passed in by the `mac` job of `.github/workflows/release.yml`):

| Secret | What it is | Where it comes from |
| --- | --- | --- |
| `MAC_CERT_P12_BASE64` | The Developer ID Application certificate and its private key, as a base64 `.p12` | Apple Developer account, Certificates: create a "Developer ID Application" certificate, export it from Keychain Access as `.p12`, then `base64 -i cert.p12 \| pbcopy` |
| `MAC_CERT_PASSWORD` | The password set when exporting the `.p12` | Chosen at export |
| `MAC_SIGN_IDENTITY` | The certificate's full name, e.g. `Developer ID Application: Company Name (TEAMID)` | `security find-identity -v -p codesigning` on the Mac that has the certificate |
| `APPLE_ID` | The Apple ID email of an account in the developer team | The Apple Developer account |
| `APPLE_APP_PASSWORD` | An app-specific password, for notarization | appleid.apple.com, Sign-in and security, App-specific passwords |
| `APPLE_TEAM_ID` | The 10-character team id | Apple Developer account, Membership details |

**Windows** (Azure Artifact Signing, formerly Trusted Signing; read by `azure/artifact-signing-action` in the `windows`
job, and by `packaging/win/sign-setup.ps1` and `packaging/win/sign-file.ps1` for the uninstaller):

| Secret | What it is | Where it comes from |
| --- | --- | --- |
| `AZURE_TENANT_ID` | The Microsoft Entra tenant id | Azure portal, Microsoft Entra ID, Overview |
| `AZURE_CLIENT_ID` | The app registration that signs | Azure portal, App registrations: create one, then give it the "Trusted Signing Certificate Profile Signer" role on the signing account (newer portals may call it "Artifact Signing Certificate Profile Signer") |
| `AZURE_CLIENT_SECRET` | A client secret of that app registration | The app registration, Certificates and secrets |
| `AZURE_SIGNING_ENDPOINT` | The signing account's region endpoint, e.g. `https://weu.codesigning.azure.net/` | The signing account's Overview page |
| `AZURE_SIGNING_ACCOUNT` | The signing account name | The Artifact Signing account you create |
| `AZURE_CERT_PROFILE` | The certificate profile name (a Public Trust profile, after identity validation) | The signing account, Certificate profiles |

`MP_DLIB` and `MP_SIGNTOOL` are not secrets: `sign-setup.ps1` finds the tools and sets them for `sign-file.ps1`.

**Check a signed build** before you publish it:

```sh
# Mac: the app inside the disk image, then the disk image (repeat for Meshpool-Intel.dmg)
hdiutil attach Meshpool.dmg -nobrowse -mountpoint /tmp/mp
codesign --verify --deep --strict --verbose=2 /tmp/mp/meshpool.app
spctl -a -vv /tmp/mp/meshpool.app                    # "accepted", "source=Notarized Developer ID"
hdiutil detach /tmp/mp
spctl -a -vv -t install Meshpool.dmg                 # the same for the disk image
xcrun stapler validate Meshpool.dmg                  # the notarization ticket is stapled
```

```powershell
# Windows: the installer, and the app after installing it
signtool verify /pa /v Meshpool-Setup.exe
signtool verify /pa /v "$env:LOCALAPPDATA\Programs\meshpool\Meshpool.exe"
Get-AuthenticodeSignature Meshpool-Setup.exe         # Status: Valid
```

`sign.sh` runs the codesign, stapler and spctl checks itself and stops the build when one fails; `sign-file.ps1`
checks the uninstaller with `Get-AuthenticodeSignature`. Run the commands above on a downloaded copy too, on a
computer that did not build it.
