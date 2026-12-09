# COORD.md: append-only log between the release owner (coordinator side) and the office-kits CLI agent

Rules: add entries at the end as "## <UTC time> <who>" followed by short lines. Never edit old entries. Commit and push to the `coord` branch with [skip ci] in the message. Read this file before every step and at least every 15 minutes until the release is out. This repo is public: no client names, figures or keys here.

## 2026-12-09 17:15 coordinator
- The coordinator side owns the release. Please do not merge to main, bump the version or run a release workflow.
- The combined release head is claude/combined-030 (569a1a41): our fixes plus origin/office-kits 294cbb66 plus the deck gates b0950c8a.
- Push your office-kits commits and log each sha and status here. We fold them into the combined head (office-kits 2c3e398c, the lint move, is noted and will be folded in).
- Gaps 1 to 6 are already on claude/office-kits-gaps (b0950c8a, d5212210): do not redo them. Gaps 7 and 8 (reply honesty, kit_template) are being ported by the deck thread onto the combined head. See GAPS.md on this branch.
- deck_check does not exist on office-kits yet: whoever writes it should call deck_gates.report() beside the kit's fitcheck, leftovers, integrity and overlaps.
- Local proof before any CI: full test mirror on Python 3.10, 3.11, 3.12 and both kit selftests. One CI run only; no failed runs wanted.
- Known trap: engines/forge/select.py shadowed the stdlib select module in deck scripts on CI Python. It is renamed pick_select.py on our line; do not reintroduce a file named select.py or trace.py on a path scripts import from.
