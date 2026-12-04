"""Repro for the deck defects from the live run (artifact: scratchpad/qa1/p1_deck_final.pptx, rendered p1_deck_final.pdf, p1_deck_contact.png).
Run: python3 qa1_deck_checks.py DECK.pptx. Exit 1 if a defect is present."""
import sys
from pptx import Presentation
p = Presentation(sys.argv[1]); bad = []
for i, sl in enumerate(p.slides, 1):
    for sh in sl.shapes:
        if sh.has_text_frame:
            t = sh.text_frame.text
            if 'January to;' in t or 'January to ' in t and t.strip().endswith('to'): bad.append((i, 'cut-off sentence', t[:80]))
            if t.rstrip().endswith('…'): bad.append((i, 'ellipsis cut', t[:80]))
        if sh.has_chart:
            for pl in sh.chart.plots:
                names = {s.name: list(s.values) for s in pl.series}
                if 'Range' in names and not any(names['Range']): bad.append((i, 'football field has an all-zero Range series: no floating bars', names))
print(*bad, sep='\n'); sys.exit(1 if bad else 0)
