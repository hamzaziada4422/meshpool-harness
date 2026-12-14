# Third-party scripts

`pptx/scripts/` are the scripts of Anthropic's pptx skill (add_slide.py, clean.py, slide_text.py, thumbnail.py and the office helpers: soffice.py, validate.py), copied under the Apache License 2.0 in `pptx/LICENSE.txt`. Meshpool changed `office/soffice.py` as in the excel kit: inside meshpool, LibreOffice runs through `run_watched` (meshpool's `lo_run.watched_run`) so it dies with the script that started it, and its temporary profile is named `meshpool-lo-kit-...`. The kit's tools find them here first; set `PPTX_SKILL_DIR` to use another copy.
