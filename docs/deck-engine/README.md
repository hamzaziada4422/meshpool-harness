# Forge: consulting-grade decks and workbooks for the Meshpool agent

Forge is the Meshpool agent's deck engine and its deck/workbook quality layer. The model writes structured content only. A
deterministic renderer builds native OOXML, and deterministic validators decide whether a file ships. That way the
quality doesn't depend on which model writes the content.

| Document | What it holds |
|---|---|
| [design-grammar.md](design-grammar.md) | the design system every deck gets, and what keeps it from breaking |
| [house-style.md](house-style.md) | the consulting rules every deck follows (storyline, titles, visuals, spacing) and where each is enforced |
| [spacing.md](spacing.md) | the spacing spec: title zone, rhythm, type sizes, measure, and the audit that checks a built deck (S1-S7) |
| [engine-spec.md](engine-spec.md) | slide JSON schema, archetype library, renderer contract, workbook block schema, all rules (P0–P20, X0–X14) |
| [kb.md](kb.md) | the private slide knowledge base: what it is, how to fetch it, what degrades without it, ingest, licensing |
| [reference-measurements.md](reference-measurements.md) | 130 published decks measured: title, words, empty space, margins, type sizes, colours |

## Use it

Every deck request to the Meshpool agent uses forge: `meshpool run "…" --engine slides` (or `--engine forge`) and
Meshpool Work's office task both go through it. There is no other deck engine: a forge failure is reported as an
error.

From the command line (in `app/`):

```bash
python -m engines.forge.build brief.md out_dir --slides 10          # brief -> checked deck.pptx
python -m engines.forge.validate_pptx deck.pptx --text [--brief brief.json --provenance provenance.json]
python -m engines.forge.validate_xlsx model.xlsx --text [--recompute recompute.json --before old.xlsx]
python -m engines.forge.ooxml_check deck.pptx report.docx model.xlsx   # opens in Office without repair?
python -m engines.forge.ooxml_check --install-schemas                   # once: fetch the ECMA-376 schemas
python -m engines.forge.measure_pptx deck.pptx --summary
python -m engines.forge.measure_pdf reference.pdf [--pages 53-76]
python -m pytest tests/test_forge.py
```

Knowledge base (optional, private; see [kb.md](kb.md)), with `MESHPOOL_KB` set:

```bash
python -m engines.forge.kb search "process flow 5 steps" --limit 5    # library items, best first
python -m engines.forge.kb priors risk_matrix                          # what strong slides of a kind measure
python -m engines.forge.kb ingest ~/new-templates                      # add template packs to the library
python ../testkit/forge_kb_eval.py OUT --split dev                     # renderer-only A/B on the frozen briefs
python ../testkit/forge_kb_eval.py OUT --fixtures swarm_briefs --split all   # the same on another folder of briefs (a name or a path)
python ../testkit/brief_check.py tests/fixtures/swarm_briefs             # are the briefs themselves valid and consistent
```

Thresholds: `app/engines/forge/rules.yaml`. Pass a client override with `--rules client.yaml`.

## Routes

| Request | Route | Tools | Skill |
| --- | --- | --- | --- |
| A .pptx or .potx template is attached | Path A: fill the template | `deck_profile`, `deck_structure`, `deck_search`, `deck_place`, `deck_idmap`, `deck_fill`, `deck_check` | `deck-template-fill` |
| No template; consulting or executive deck | Path B: rebranded house template | `house_template`, then the same tools | `deck-house-template` |
| Any other deck (summary, report-style, research-led) | forge | `make_deck`, `add_slides`, `revise_slides` | `deck-from-document` |
| "Which route?" | lookup | `office_find` | |

`office_find` is a lookup table: describe the task in a few words and it returns the route, the skill, the checks that must pass and the pitfalls, drawn from the recipes, the skills and the tools. The house slide library and forge's library are searched together by `deck_search` (the think-cell pieces are read in place and never copied into the kits).
