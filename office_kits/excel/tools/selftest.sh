#!/usr/bin/env bash
# Self-test for the model kit: builds the example DCF and LBO, recalculates, verifies against plain
# Python for every scenario, audits them, and checks the auditor catches planted faults.
# Usage: bash tools/selftest.sh   (from the kit folder). Set XLSX_SKILL_DIR if the xlsx skill lives elsewhere.
set -e
KIT="$(cd "$(dirname "$0")/.." && pwd)"
T="$KIT/tools"
R="${XLSX_RECALC:-$KIT/third_party/xlsx/recalc.py}"
[ -f "$R" ] || R="${XLSX_SKILL_DIR:-/mnt/skills/public/xlsx}/scripts/recalc.py"
if [ ! -f "$R" ]; then R="$(find / -path /proc -prune -o -name recalc.py -path '*xlsx*' -print 2>/dev/null | head -1)"; fi
[ -f "$R" ] || { echo "FAIL: xlsx skill recalc.py not found; set XLSX_SKILL_DIR"; exit 1; }
# LibreOffice: SOFFICE, the meshpool app's bundled copy, /Applications/LibreOffice.app, then PATH (tools/kitenv.py)
eval "$(python3 "$KIT/tools/kitenv.py" --shell)"
PYTHONDONTWRITEBYTECODE=1 python3 "$KIT/tools/kitenv.py" >/dev/null || { echo "FAIL: LibreOffice not found; install it or set SOFFICE"; exit 1; }
W="$(mktemp -d "${TMPDIR:-/tmp}/kit.XXXXXX")"; cd "$W"
echo "== work dir $W, recalc $R"
python3 "$T/modelkit.py" dcf "$KIT/examples/dcf_inputs.json" -o dcf.xlsx >/dev/null
python3 "$T/modelkit.py" lbo "$KIT/examples/lbo_inputs.json" -o lbo.xlsx >/dev/null
python3 "$R" dcf.xlsx 90 | grep '"total_errors": 0' >/dev/null && echo "ok   DCF recalculates with zero errors"
python3 "$R" lbo.xlsx 90 | grep '"total_errors": 0' >/dev/null && echo "ok   LBO recalculates with zero errors"
python3 "$T/verify.py" dcf "$KIT/examples/dcf_inputs.json" dcf.xlsx --recalc "$R" | grep "^VERIFIED" >/dev/null && echo "ok   DCF matches Python in all three scenarios"
python3 "$T/verify.py" lbo "$KIT/examples/lbo_inputs.json" lbo.xlsx --recalc "$R" | grep "^VERIFIED" >/dev/null && echo "ok   LBO matches Python"
python3 "$T/modelaudit.py" dcf.xlsx --recalc "$R" | grep "AUDIT CLEAN" >/dev/null && echo "ok   DCF audit clean"
python3 "$T/modelaudit.py" lbo.xlsx --recalc "$R" | grep "AUDIT CLEAN" >/dev/null && echo "ok   LBO audit clean"
python3 - <<'EOF'
from openpyxl import load_workbook
from openpyxl.styles import Font
wb = load_workbook("dcf.xlsx"); M = wb["Model"]
M["F13"] = "=E13*(1+F12)*1.02"; M["G15"] = 5000
M["H17"] = "=H13*H16"; M["H17"].font = Font(name="Arial", color="0000FF"); M["I26"] = "=I20+I17+I22"
wb.save("broken.xlsx")
EOF
OUT="$(python3 "$T/modelaudit.py" broken.xlsx --recalc "$R" || true)"
for k in "BROKEN ROW   2" "HARDCODE     2" "COLOR        2" "CHECKS       1"; do
  echo "$OUT" | grep "$k" >/dev/null || { echo "FAIL: auditor missed planted fault ($k)"; exit 1; }
done
echo "ok   auditor catches all planted faults"
echo "== understanding and editing"
M="$T/modelmap.py"
python3 "$M" --recalc "$R" map dcf.xlsx -o map.md >/dev/null
grep "Circular references: 0" map.md >/dev/null && grep "Formula errors after recalculation: 0" map.md >/dev/null && grep "Inputs -> Model" map.md >/dev/null && echo "ok   map: roles, flows, outputs, problems"
grep -E "Inputs!B[0-9]+: list" map.md >/dev/null && grep "Checks!C5" map.md >/dev/null && echo "ok   map lists scenario dropdowns and conditional formats"
python3 "$M" --recalc "$R" trace dcf.xlsx "Summary!B6" --depth 2 | grep "typed input" >/dev/null && echo "ok   trace reaches the inputs"
OUT="$(python3 "$M" --recalc "$R" whatif dcf.xlsx --set "Inputs!B19=0.22" --watch "Summary!B6" -o rf.xlsx)"
echo "$OUT" | grep -E "^[0-9]+ cells changed" >/dev/null && echo "$OUT" | grep "Checks flag: 1 -> 1" >/dev/null && echo "ok   whatif: moves reported, checks still pass"
python3 "$M" diff dcf.xlsx rf.xlsx | grep "Inputs!B19" >/dev/null && echo "ok   diff shows the changed input"
python3 -c "from openpyxl import load_workbook; wb = load_workbook('dcf.xlsx'); wb['Model']['F13'] = 31000; wb.save('pasted.xlsx')"
python3 "$M" diff dcf.xlsx pasted.xlsx | grep "FORMULAS REPLACED BY TYPED VALUES (1)" >/dev/null && echo "ok   diff catches a formula pasted over with a number"
python3 "$KIT/tests/make_company_template.py" co.xlsx
python3 "$M" style co.xlsx -o co.json >/dev/null
python3 "$M" restyle dcf.xlsx --style co.json -o dcf_co.xlsx >/dev/null
python3 "$T/modelaudit.py" dcf_co.xlsx --recalc "$R" --input-color 1F4E79 --link-color 7030A0 | grep "AUDIT CLEAN" >/dev/null && echo "ok   restyled to a company template, audit clean in its colors"
echo "SELFTEST PASSED ($W)"
