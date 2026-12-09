# Office kits: decks and Excel models at a consulting and banking standard

Two self-contained kits, each with a process, a standard, tested tools and a self-test. They are the method the meshpool agent should follow for office work; `HARNESS_INTEGRATION.md` says how they plug into the harness.

| Kit | For | Start with |
| --- | --- | --- |
| `deck/` | Consulting-grade decks. Path A fills a supplied template by shape id; Path B builds from a client-free house template (`deck/house/house_neutral.pptx`) rebranded to the user's color and logo. Every house slide is also cut into 297 reusable pieces | `deck/README.md`, `bash deck/tools/selftest.sh` |
| `excel/` | Excel financial models: building (DCF, LBO), understanding any workbook (map, trace), editing safely (what-if, diff), company-template styling and conditional formatting, auditing and independent verification | `excel/README.md`, `bash excel/tools/selftest.sh` |

Both self-tests pass from a clean checkout in a Linux sandbox with LibreOffice, `pdftoppm` and Python 3 (`python-pptx`, `openpyxl`, `lxml`, `Pillow`, `numpy`).

Nothing in these folders comes from a client: the house template was neutralized (every word, figure, logo, flag, chart value, comment, think-cell data frame, edit history and document property replaced or removed) and scanned for client names. The `third_party/` folders hold Anthropic's pptx and xlsx skill scripts under the Apache License 2.0.
