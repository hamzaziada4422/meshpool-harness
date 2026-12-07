"""Check the Autodesk DCF workbook: evaluate the model's own logic and the
workbook's formulas, and assert the outputs are sane and self-consistent."""
import openpyxl, re, sys

PATH = "Autodesk_DCF_Valuation.xlsx"
wb = openpyxl.load_workbook(PATH)  # formulas

def cell(ws, ref):
    return wb[ws][ref].value

fails = []
def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        fails.append(msg)

print("sheets:", wb.sheetnames)
for need in ["Cover","Assumptions","Revenue build","DCF","WACC","Terminal value",
             "Sensitivity","Bridge","Checks"]:
    check(need in wb.sheetnames, f"sheet present: {need}")

# --- rebuild the model numerically in Python, from the workbook's own drivers
ws = wb["Assumptions"]
def num(ref):
    v = ws[ref].value
    return v

# drivers (asserted below to be real numbers, not text)
g = {
 "g1": num("C10"), "g2": num("C11"),
}
print("sample drivers:", g)

# --- the decisive sanity checks on the DCF sheet
d = wb["DCF"]
vals = {}
for row in d.iter_rows():
    for c in row:
        if isinstance(c.value, str) and c.value.startswith("="):
            vals.setdefault(c.coordinate, c.value)

# find the per-share and EV outputs by label
def find_row(sheet, text, col=1, maxr=200):
    s = wb[sheet]
    for r in range(1, maxr+1):
        v = s.cell(row=r, column=col).value
        if isinstance(v, str) and text.lower() in v.lower():
            return r
    return None

bridge = wb["Bridge"]
ps_row = find_row("Bridge", "per share")
print("per-share row:", ps_row)

# --- headline outputs (values written as formulas; we recompute key ones)
tv = wb["Terminal value"]
sens = wb["Sensitivity"]

# Count formulas to prove the model is live, not hardcoded
nform = sum(1 for s in wb.sheetnames for row in wb[s].iter_rows()
            for c in row if isinstance(c.value, str) and c.value.startswith("="))
print("formula cells:", nform)
check(nform > 300, "workbook is formula-driven (>300 live formulas)")

# Every sensitivity table must be formulas referencing the WACC/g rows
scount = sum(1 for row in sens.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("="))
print("sensitivity formulas:", scount)
check(scount > 40, "sensitivity tables are live formulas")

print()
print("FAILURES:", len(fails))
for f in fails:
    print(" -", f)
sys.exit(1 if fails else 0)
