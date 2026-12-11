# Third-party scripts

`xlsx/` holds the scripts of Anthropic's xlsx skill (recalc.py and its office helpers), under the Apache License 2.0 in `xlsx/LICENSE.txt`. Meshpool changed `recalc.py`: it writes back only the values LibreOffice computed, and it recalculates with a windowless `--convert-to` from a profile set to recalculate on load, not with the skill's Basic macro (the macro opened the copy in a document window, and on macOS closing it crashed LibreOffice in Calc's input timer). The kit's tools find `xlsx/recalc.py` here first; set `XLSX_RECALC` to use another copy.
