# Integrating the office kits into the meshpool harness

This is the work order for wiring `office_kits/deck` and `office_kits/excel` into the harness so the agent produces decks and models at the kits' standard through its normal paths (the app, `meshpool run`, Meshpool Work), and so the work ships in the next release.

The kits are tested and self-contained. The job is integration, not rewriting: the agent should call the kits' tools, follow their procedures through skills, and pass both the kits' checks and the harness's own validators.

## What exists on each side

| Need | In the kits | In the harness today |
| --- | --- | --- |
| Deck from a supplied template | `deck/` Path A: `deckkit profile`, `fill` by shape id, `fitcheck`, `leftovers`, `integrity`, `overlaps --baseline`, `numbers`, `idmap`; `PLAYBOOK.md` | forge renders from JSON onto its own or a company master (`engines/forge/template.py`, `brand.py`); `validate_pptx`, `render_qa`, `ooxml_check` |
| Deck with no template | `deck/` Path B: `house/house_neutral.pptx` (19 consulting archetypes), `make_house.py --rehue --swap` rebrand, `PATH_B_NO_TEMPLATE.md` | forge's renderer and design grammar |
| Reusable slide parts | `deck/house/library` (297 pieces, SQLite FTS index, thumbnails), `deckkit search` and `place` | `engines/forge/data/slide-library` (think-cell library, restricted licence), `engines/forge/kb.py` |
| Fit measurement for Segoe UI | metric twins in `deckkit.py` (`METRIC_TWIN`) | Selawik in `engines/forge/fonts` (metric match for Segoe UI) |
| Model building | `excel/tools/modelkit.py` (DCF, LBO) with checks, dropdown switches, conditional formatting; `verify.py` | `engines/sheets` (`builder.py`, `financial.py`, three statements, scenario book) |
| Understanding and editing a workbook | `excel/tools/modelmap.py`: `map`, `trace`, `whatif`, `diff`, `style`, `restyle`; `EDITING_MODELS.md`, `MODEL_ANATOMY.md` | `engines/forge/edits.py` (`recalc_and_read`), `engines/sheets/qa.py` |
| Model audit | `excel/tools/modelaudit.py` (errors, broken rows, hardcodes, colors incl. company colors, formats, links, volatile and unsupported functions, checks flag) | `engines/forge/validate_xlsx.py` (X0 to X14), `docs/finance-engine/STANDARD.md` M1 to M16 |
| LibreOffice | kits call `soffice` (or `SOFFICE`) and the vendored `recalc.py` | bundled LibreOffice (`meshpool_harness/lo_run.py`, `lo_session.py`), `engines.sheets.qa.recalc` |

## Work items, in order

1. **Run both self-tests in the repo's environment.** `bash office_kits/deck/tools/selftest.sh` and `bash office_kits/excel/tools/selftest.sh` from a clean checkout. Fix anything environment-specific (paths, LibreOffice discovery on macOS and Windows) in the kits, keeping the self-tests green.
2. **One LibreOffice, one recalculation path.** Point the kits at the harness's bundled LibreOffice (set `SOFFICE` from `meshpool_harness.bundled` / `lo_run`) and route the Excel kit's recalculation through `engines.sheets.qa.recalc` when it runs inside the app, falling back to the vendored `third_party/xlsx/recalc.py` from the command line. Add Selawik to `deckkit.py`'s metric twins for Segoe UI so fit checks are exact on machines without Segoe UI.
3. **Package the kits with the app.** Either move them under `app/engines/office_kits/` (then make them pass `ruff check --isolated --select F821,F811,F841,F401,E722` and the S110 rule) or copy them into the app bundle at build time; whichever keeps CI green. Include them in every installer (`packaging/`). Add the vendored Anthropic scripts to `THIRD_PARTY_NOTICES.md`.
4. **Tools for the agent.** Register thin tool wrappers (alongside `engines/forge/tools.py` TOOLS) that call the kits with timeouts and return text the model can act on:
   - deck: `deck_profile`, `deck_idmap`, `deck_fill`, `deck_check` (fitcheck --baseline, leftovers, integrity, overlaps --baseline, numbers, validate), `deck_search`, `deck_place`, `house_template` (keep_slides + rebrand with color and logo).
   - excel: `excel_map`, `excel_trace`, `excel_whatif`, `excel_diff`, `excel_style`, `excel_restyle`, `excel_audit`, `excel_build` (modelkit dcf/lbo from inputs JSON) and `excel_verify`.
   Each wrapper works on a copy in the work folder, never on the user's original.
5. **Skills that route the work.** In `app/defaults/skills`:
   - New `deck-template-fill` (Path A) and `deck-house-template` (Path B), condensed from `deck/AGENT_BRIEF.md`, `PLAYBOOK.md` and `PATH_B_NO_TEMPLATE.md`, using the tools above.
   - Update `deck-from-document` and `deck-polish-review`: a request with an attached .pptx or .potx template goes to Path A; a request without one goes to Path B when the user wants a consulting or executive deck (keep forge as the route for other decks until the benchmark below says otherwise).
   - New `excel-model-edit` from `excel/EDITING_MODELS.md` (map, trace, plan, edit a copy, recalculate, whatif or diff, audit, log), and update `excel-model`, `finance-dcf-valuation`, `finance-three-statement-model` to map any workbook first, use the company template's style when one is given, and add conditional formatting only where `FORMATTING_AND_TEMPLATES.md` says.
6. **Join the quality gates.** Every deck from the kit path also passes `validate_pptx`, `render_qa` and `ooxml_check`; every workbook passes `validate_xlsx` and the kit's `modelaudit`. Where the kit and the harness disagree (input colors, which checks are required), the stricter rule wins; record the decision in `docs/finance-engine/STANDARD.md` and `docs/deck-engine/house-style.md`. Add the new capabilities (workbook map, trace, what-if, diff, template restyle, conditional formatting) to STANDARD.md's status table.
7. **Libraries.** Make the house library searchable from the same place as forge's library (index it with `engines/forge/kb.py ingest` or teach `deck_search` to read both indexes). Keep the think-cell library's licence terms: never copy its pieces into the kits' folders.
8. **Tests.** Add pytest wrappers that run both self-tests (skip cleanly without LibreOffice), plus unit tests for each tool wrapper. Using the office eval plan (`TEST_PLAN.md`, which lists private inputs: keep it and its inputs out of this public repo), run B8 (Path A, template supplied) and B8.2 (Path B, no template) end to end through `python -m meshpool_harness ui`, and compare with the forge route on the same prompts (deck_bench). Report scores, cost and time.
9. **Docs and release.** Document the routes in `docs/deck-engine/README.md` and `docs/finance-engine/STANDARD.md`, add release notes, bump the version, and confirm the release build includes the kits.

## Done means

- Both kit self-tests and the full `pytest -q -n auto tests` suite pass; `ruff check` passes.
- A request with a template produces a filled deck that passes every check with no leftover sample text and theme, masters and layouts unchanged.
- A request with no template produces a deck built from the rebranded house template, with no `Xxxx` text, "Logo" or "Flag" slots left, and renders that hold up next to the house slides.
- A request to change a workbook maps it first and reports which outputs moved and by how much; a company template's look carries into the output; the audit is clean in the template's colors.
- B8 and B8.2 have been run and scored.
