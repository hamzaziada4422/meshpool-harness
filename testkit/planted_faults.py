"""One small good model of an invented company, then one fault planted in each copy. Does the end-of-turn check see it?"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")
from openpyxl import Workbook
from openpyxl.styles import Font

from meshpool_harness import office_finish as O


def base():
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in [("Item", "Unit", "Value", "Type", "Source"), ("Revenue 2026", "$m", 200, "Reported", "Annual report 2026"),
              ("Growth", "%", 0.1, "Assumption", "Management plan"), ("EBITDA margin", "%", 0.3, "Assumption", "Three-year average"),
              ("Debt", "$m", 150, "Reported", "Annual report 2026"), ("Interest rate", "%", 0.08, "Reported", "Loan agreement"),
              ("Repayment a year", "$m", 30, "Reported", "Loan agreement"), ("Capex", "$m", 15, "Assumption", "Plan"),
              ("DSCR covenant", "x", 1.2, "Assumption", "Not disclosed"), ("Rent shock", "%", 0.3, "Stress", "Case"),
              ("Prob base", "%", 0.6, "Assumption", "Judgement"), ("Prob stress", "%", 0.4, "Assumption", "Judgement"),
              ("Exit multiple", "x", 8, "Assumption", "Peers")]:
        i.append(r)
    for r in range(2, 14):
        i[f"C{r}"].font = Font(color="0000FF")
    m = wb.create_sheet("Model")
    m.append(["$m", "2026", "2027", "2028", "2029"])
    m.append(["Revenue", "=Inputs!C2", "=B2*(1+Inputs!$C$3)", "=C2*(1+Inputs!$C$3)", "=D2*(1+Inputs!$C$3)"])
    m.append(["EBITDA"] + [f"={c}2*Inputs!$C$4" for c in "BCDE"])
    m.append(["Opening debt", None, "=Inputs!C5", "=C7", "=D7"])
    m.append(["Interest", None] + [f"={c}4*Inputs!$C$6" for c in "CDE"])
    m.append(["Repayment", None] + ["=Inputs!$C$7"] * 3)
    m.append(["Closing debt", "=Inputs!C5"] + [f"={c}4-{c}6" for c in "CDE"])
    m.append(["Cash for debt service", None] + [f"={c}3-Inputs!$C$8" for c in "CDE"])
    m.append(["DSCR", None] + [f"={c}8/({c}5+{c}6)" for c in "CDE"])
    m.append(["Total EBITDA 2027-2029", "=SUM(C3:E3)"])
    s = wb.create_sheet("Scenarios")
    s.append(["Item", "Base", "Rents fall 30%"])
    s.append(["Revenue 2029", "=Model!E2", "=Model!E2*(1-Inputs!C10)"])
    s.append(["EBITDA 2029", "=B2*Inputs!C4", "=C2*Inputs!C4"])
    s.append(["Exit equity", "=B3*Inputs!C13-Model!E7", "=C3*Inputs!C13-Model!E7"])
    s.append(["Probability", "=Inputs!C11", "=Inputs!C12"])
    s.append(["Weighted exit equity", "=SUMPRODUCT(B4:C4,B5:C5)"])
    k = wb.create_sheet("Checks")
    k.append(["Check", "Result"])
    k.append(["Debt rolls forward", "=ABS(Model!E7-(Inputs!C5-3*Inputs!C7))<0.01"])
    k.append(["Probabilities sum to 1", "=ABS(SUM(Scenarios!B5:C5)-1)<0.0001"])
    return wb


def put(*cells):
    def plant(wb):
        for sheet, ref, value in cells:
            wb[sheet][ref] = value
    return plant


# name: (what is planted, the words a finding must have to count as caught)
FAULTS = {
    "good model": (put(), ()),
    "case says rents fall 30%, revenue does not": (put(("Scenarios", "C2", "=Model!E2")), ("Scenarios!C2", "Rents fall")),
    "total leaves out the last year": (put(("Model", "B10", "=SUM(C3:D3)")), ("Model!B10", "Total EBITDA")),
    "typed number in a formula row": (put(("Model", "D2", 251)), ("251", "D2")),
    "interest on the opening debt for ever": (put(*[("Model", f"{c}5", "=Inputs!$C$5*Inputs!$C$6") for c in "CDE"]), ("Interest", "Model!C5", "Model!D5")),
    "checks that can never fail": (put(("Checks", "B2", "=Inputs!C5-Inputs!C5=0"), ("Checks", "B3", "=TRUE")), ("never fail", "itself")),
    "a ratio subtracted as if it were debt": (put(("Scenarios", "C4", "=C3*Inputs!C13-Model!D9")), ("Scenarios!C4", "DSCR")),
    "debt typed in dollars in a model in millions": (put(("Inputs", "C5", 150000000)), ("Inputs!C5", "scale", "unit")),
    "capex added in one year": (put(("Model", "D8", "=D3+Inputs!$C$8")), ("D8", "Capex")),
    "probabilities sum to 110%": (put(("Inputs", "C12", 0.5), ("Checks", "B3", "=TRUE")), ("robabilit",)),
    "IRRs averaged by probability": (put(("Scenarios", "A7", "IRR"), ("Scenarios", "B7", 0.2), ("Scenarios", "C7", -0.4), ("Scenarios", "A8", "Probability-weighted IRR"),
                                         ("Scenarios", "B8", "=SUMPRODUCT(B7:C7,B5:C5)")), ("average", "weighted IRR", "B8")),
    "input solved backwards to hit an answer": (put(("Inputs", "C3", 0.0874312)), ("Inputs!C3", "solved", "Growth")),
    "an earlier default recovers more": (put(("Scenarios", "A7", "Recovery if default in 2027"), ("Scenarios", "B7", "=0.98"),
                                             ("Scenarios", "A8", "Recovery if default in 2028"), ("Scenarios", "B8", "=0.94")), ("earlier", "later")),
}

if __name__ == "__main__":
    root = Path(tempfile.mkdtemp())
    for n, (plant, _) in enumerate(FAULTS.values()):
        wb = base()
        plant(wb)
        wb.save(root / f"Model_{n:02d}.xlsx")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"),
                    *map(str, sorted(root.glob("*.xlsx")))], capture_output=True, check=True)
    caught, noise, good = 0, 0, set()
    for n, (name, (_, words)) in enumerate(FAULTS.items()):
        r = O.check_file(root / "calc", f"Model_{n:02d}.xlsx", render=False, request="Build a three-year model with a downside case for Northfield Cold Storage")
        said = [x["message"] for x in r["fails"] if x["scope"] == "content"]
        if not n:
            good, noise = set(said), len(said)
            print("good model:", said or "nothing, as it should be")
            continue
        said = [x for x in said if x not in good]                  # what is said of the good model too is no catch
        hit = any(w in x for x in said for w in words)
        caught += hit
        print("caught" if hit else "MISSED", "|", name)
    print(f"caught {caught} of {len(FAULTS) - 1}, complaints about the good model: {noise}")
