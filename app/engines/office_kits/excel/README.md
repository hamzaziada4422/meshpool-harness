# Model kit: Excel financial models at the house standard

## What this is

The process, standards and tested tools for building, understanding, editing, restyling and auditing Excel financial models (DCF, LBO, three-statement, operating) to a banker's standard: live formulas, one formula per row, a checks sheet, sourced inputs, conditional formatting that signals something, the company's look when there is a template, and outputs verified against an independent recomputation.

## Start here

| If you are | Read |
| --- | --- |
| An agent | `AGENT_BRIEF.md`, then run `bash tools/selftest.sh` |
| A reviewer | `MODEL_ANATOMY.md`, `PLAYBOOK.md` Parts 1 to 3, then `STANDARDS.md` |

## Contents

| Path | What it is |
| --- | --- |
| `AGENT_BRIEF.md` | Paste-ready instructions for a fresh agent session |
| `PLAYBOOK.md` | What house quality means, lessons from past models, how Excel calculates, the build process, DCF, LBO and three-statement methods, spreading client files, failure modes |
| `STANDARDS.md` | Colors, number formats, signs, sheet structure, required checks, sources, naming |
| `MODEL_ANATOMY.md` | What each part of a model means, how DCF, three statements and LBO connect, what moves when an input changes, why things sit where they do |
| `EDITING_MODELS.md` | The edit loop (map, trace, plan, edit a copy, recalculate, what changed, audit, log), each kind of edit and where it goes, structural edits, other people's models |
| `FORMATTING_AND_TEMPLATES.md` | House format, working to a company template, when to use conditional formatting and how, number formats by kind, print |
| `tools/modelmap.py` | `map` (the whole workbook on one page), `trace` (precedents and dependents), `whatif` (change inputs, see every value that moved), `diff` (two versions, including formulas pasted over with numbers), `style` and `restyle` (read a company template's look and apply it by cell role) |
| `tools/modelaudit.py` | Audits any workbook: each fault with its cell, reason, effect and fix, the costliest first; then questions, what was checked and what was not, and last how the file looks |
| `tools/selftest.sh` | Recalculates and audits both examples, confirms the auditor catches planted faults, and tests map, trace, whatif, diff, style and restyle |
| `tests/` | A stand-in company template for the style test |
| `examples/` | Example inputs and the workbooks built from them (`Example_DCF.xlsx`, `Example_LBO.xlsx`). The numbers are illustrative |

## What the tools cover, and what they don't

- Models are built by hand with openpyxl, following `STANDARDS.md`; the playbook gives the method for each kind.
- `modelaudit.py` and `modelmap.py` work on any .xlsx, including clients' files and company templates.

## Requirements

Python 3 with `openpyxl`; LibreOffice, which `modelmap.py` runs through the app (or through a `recalc.py` named in `XLSX_RECALC`); for the other tools the xlsx skill's `recalc.py`, found through `XLSX_RECALC`, the kit's `third_party/xlsx/`, or `/mnt/skills/public/xlsx/scripts/`. All are present in a Claude cloud session.
