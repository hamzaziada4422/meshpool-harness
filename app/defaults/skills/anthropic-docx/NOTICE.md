Anthropic's `docx` document skill (anthropics/skills), Apache License 2.0 (LICENSE.txt in this folder where the original shipped one).

Changes made for Meshpool: the skill is named `anthropic-docx`; a 'Meshpool overrides' block was added after the front matter; `scripts/office/soffice.py` now forwards to the `soffice` on PATH (Meshpool's shared LibreOffice) instead of starting its own; the rest is unchanged.
