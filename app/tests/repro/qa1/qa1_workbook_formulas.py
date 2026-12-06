"""Repro: the margin and growth cells of a spread statement are typed numbers, not formulas (artifact p4_workbook.xlsx).
Run: python3 qa1_workbook_formulas.py WORKBOOK.xlsx. Exit 1 if no formula exists."""
import sys, openpyxl
wb = openpyxl.load_workbook(sys.argv[1]); n = sum(1 for ws in wb for r in ws.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith('='))
print('formula cells:', n); sys.exit(0 if n else 1)
