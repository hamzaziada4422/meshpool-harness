# Internal move list

What should move to a private repo before the public repo is shown to clients. Nothing has been moved. Sizes are from `du -sh` and `find testkit -size +1M`.

| Path | Size | Action |
|---|---|---|
| `docs/HANDOFF.md` | 12K | Move. Internal handoff notes. |
| `docs/audit/` | 1.1M | Move. Internal audit reports. |
| `docs/plan/` | 6.9M | Move. Plans and working notes. |
| `docs/stack/review-data/` | 4.2M | Move. Reviewer data. Keep `best-setup.md`. |
| `docs/results/` (raw rows) | 17M | Move the raw rows. Keep the summary tables (`MESHPOOL_RESULTS.md`, `ALL_BENCHMARKS.md` and the dated summaries) and fix the README link to them. |
| `testkit/` (whole folder) | 46M | Keep the code. Move the large fixtures below. |

Large `testkit/` files (over 1 MB):

| File | Size |
|---|---|
| `testkit/ocr/real/oriental_weavers/OW_Consolidated_Financial_Statment_31_12_2025_a87aa13c3d.pdf` | 7.2M |
| `testkit/loop/suites/dabench.json` | 5.4M |
| `testkit/ocr/real/beltone/btfh_consol_FY2025_en.pdf` | 4.5M |
| `testkit/ocr/real/beltone/btfh_consol_FY2025_ar.pdf` | 4.2M |
| `testkit/bench3/public/data/officebench/1-19/testbed/data/paper.pdf` | 2.6M |
| `testkit/ocr/real/oriental_weavers/orwe_consol_FY2011_ar.pdf` | 2.3M |
| `testkit/ocr/fixtures/report_en.pdf` | 1.1M |

The real company reports under `testkit/ocr/real/` are third-party documents. Check their licence before they stay in any public repo, and note that tests and benchmark scripts that read these paths need updating when they move.

Git history keeps moved files. Removing them from history needs a separate decision, since it rewrites history.
