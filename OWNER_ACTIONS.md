# Owner actions

Things only the project owner can do. Each section stands on its own.

## Slide library licensing (do this first)

The built-in slide library in `app/engines/forge/data/slide-library/` (about 50 MB) is think-cell material. Its
`NOTICE.md` says it is included with think-cell's permission, for use in meshpool only. It is not covered by the
Apache 2.0 license. But it sits in a public Apache 2.0 repo, so anyone can download it from GitHub, from every tag,
and from the `Meshpool-src.tar.gz` file attached to each release.

### Step 1. Ask think-cell in writing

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
