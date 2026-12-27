"""Operations report from three spreadsheets of a bottler. The line that stops most isn't the one to repair first."""
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "next door: operations report from three spreadsheets", "plant manager, bottler")
rng = K.np.random.default_rng(56)
speed = {"L1": 1500, "L2": 1100, "L3": 900}          # cases an hour
days = [date(2026, 11, 1) + timedelta(days=i) for i in range(30)]
causes = {"L1": [("Cambio de formato", 68, .55), ("Falta de envases", 24, .12), ("Atasco en paletizadora", 18, .2)], "L2": [("Etiquetadora", 27, .4), ("Cambio de formato", 38, .16), ("Atasco en paletizadora", 15, .1)],
          "L3": [("Falla de llenadora", 35, .2), ("Falta de CO2", 28, .1), ("Etiquetadora", 14, .12)]}
prod, stop, rej = [], [], []
for d in days:
    for ln in speed:
        for sh in "ABC":
            if ln == "L3" and sh == "C":
                continue
            if ln != "L2" and d.weekday() == 6:
                continue
            lost = 0
            for cause, mean, p in causes[ln]:
                if rng.random() < p * (1.25 if sh == "C" else 1):
                    m = int(max(4, rng.normal(mean, mean * .35)))
                    lost += m
                    stop.append([d, ln, sh, cause, m])
            run = 450 - lost
            good = speed[ln] * run / 60 * float(rng.normal({"L1": .93, "L2": .955, "L3": .9}[ln], .02))
            bad = good * float(rng.uniform(.004, .016 if ln != "L3" else .03))
            prod.append([d, ln, sh, int(good)])
            rej.append([d, ln, sh, int(bad * 24)])
L = K.look("Calibri", 10, "0B4F6C")
wb = Workbook()
for i, ln in enumerate(speed):
    ws = wb.active if i == 0 else wb.create_sheet()
    ws.title = f"Línea {i + 1}"
    unit = "botellas" if ln == "L3" else "cajas"
    K.put(ws, 1, 1, f"Producción noviembre 2026, línea {i + 1} (en {unit}, incluye rechazo)", L, bold=True, size=12)
    ws.merge_cells("A1:E1")
    mine = [p for p in prod if p[1] == ln]
    K.grid(ws, 3, 1, [["Fecha", "Turno", f"Total {unit}", "Supervisor"]], L)
    r = 4
    for d in days:
        rows = [p for p in mine if p[0] == d]
        for k, p in enumerate(rows):
            K.grid(ws, r + k, 1, [[f"{d:%d-%m-%Y}" if k == 0 else None, p[2], p[3] * (24 if ln == "L3" else 1), str(rng.choice(["R. Soto", "M. Paredes", "C. Ibáñez"]))]], L, {2: "#,##0"}, head=False)
        if len(rows) > 1:
            ws.merge_cells(start_row=r, start_column=1, end_row=r + len(rows) - 1, end_column=1)
        r += len(rows)
    K.put(ws, r + 1, 1, "Total", L, bold=True)
    K.put(ws, r + 1, 3, f"=SUM(C4:C{r - 1})", L, "#,##0", bold=True)
    K.widths(ws, 13, 8, 16, 14)
K.save_xlsx(wb, c.path("produccion_nov.xlsx"))


def told(m, k):
    return [f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min", f"{m // 60}:{m % 60:02d}", m][k % 3]


wb = Workbook()
ws = wb.active
ws.title = "Paradas"
K.grid(ws, 1, 1, [["Fecha", "Línea", "Turno", "Motivo", "Duración", "Obs."]] + [[f"{s[0]:%d/%m/%Y}", s[1], s[2], s[3], told(s[4], i), "minutos" if i % 3 == 2 else None] for i, s in enumerate(stop)], L)
K.widths(ws, 12, 8, 8, 26, 12, 12)
ws = wb.create_sheet("Notas")
for i, t in enumerate(["Turno A 07:00-15:00, B 15:00-23:00, C 23:00-07:00. Cada turno tiene 480 minutos, 30 de colación.", "La fecha es la del inicio del turno.", "Línea 1 y 3 no trabajan los domingos. Línea 3 no tiene turno C.",
                       "Velocidad nominal, cajas por hora: línea 1 1.500, línea 2 1.100, línea 3 900. Una caja son 24 botellas."]):
    K.put(ws, 1 + i, 1, t, L)
K.save_xlsx(wb, c.path("paradas_nov.xlsx"))
dup = rej[40:45]
with open(c.path("calidad_rechazo_nov.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["fecha", "linea", "turno", "botellas_rechazadas"])
    for d, ln, sh, n in rej[:45] + dup + rej[45:]:
        w.writerow([d.isoformat(), ln, sh, n])
c.text("mail from Carolina.txt", """
From: Carolina Reyes, COO
To: Plant
Subject: November report

Hi, for Thursday's meeting please send the November report. In English, the investors read it too. Two pages, that's the maximum the board secretary accepts, one chart per page is enough.

I want OEE per line, where the hours went, and one recommendation. The supplier offers to rebuild the labeller of line 2 for CLP 48 million and says it takes away 60% of its stops. Line 2 is sold out until March, we turn customers away. Lines 1 and 3 sell what they make and have room.

Contribution per case: line 1 CLP 1,050, line 2 CLP 1,480, line 3 CLP 1,210.

Definition as always: availability x speed x quality. Planned time is the shift without the break.

Carolina
""")
con = {"L1": 1050, "L2": 1480, "L3": 1210}
out = {}
for ln in speed:
    n = sum(1 for p in prod if p[1] == ln)
    plan, lost = n * 450, sum(s[4] for s in stop if s[1] == ln)
    tot, bad = sum(p[3] for p in prod if p[1] == ln), sum(r[3] for r in rej if r[1] == ln) / 24
    a, sp, q = 1 - lost / plan, tot / (speed[ln] * (plan - lost) / 60), 1 - bad / tot
    out[ln] = (a * 100, sp * 100, q * 100, a * sp * q * 100, lost / 60, tot - bad)
lab = sum(s[4] for s in stop if s[1] == "L2" and s[3] == "Etiquetadora") / 60
gain = lab * .6 * 1100 * out["L2"][1] / 100 * out["L2"][2] / 100 * 1480
# Second way: from the written files
S = pd.read_excel(c.path("paradas_nov.xlsx"), sheet_name="Paradas")


def mins(x):
    if hasattr(x, "hour"):
        return x.hour * 60 + x.minute
    s = str(x)
    if "h" in s:
        return int(s.split("h")[0]) * 60 + int(s.split("h")[1])
    if ":" in s:
        return int(s.split(":")[0]) * 60 + int(s.split(":")[1])
    return int(float(s.replace("min", "")))


S["m"] = S["Duración"].map(mins)
R = pd.read_csv(c.path("calidad_rechazo_nov.csv"), sep=";").drop_duplicates()
F = c.fig
for i, ln in enumerate(speed):
    t = pd.DataFrame(K.cells(c.path("produccion_nov.xlsx"), f"Línea {i + 1}")[3:]).dropna(subset=[1])
    tt, pl, ls = t[2].sum() / (24 if ln == "L3" else 1), len(t) * 7.5, S.m[S["Línea"] == ln].sum() / 60
    bd = R.botellas_rechazadas[R.linea == ln].sum() / 24
    F(f"{ln}: availability", out[ln][0], "%", "planned time less stops / planned time", 100 * (pl - ls) / pl)
    F(f"{ln}: speed", out[ln][1], "%", "cases made / cases at nominal speed in the time it ran", 100 * tt / speed[ln] / (pl - ls))
    F(f"{ln}: quality", out[ln][2], "%", "good cases / cases made", 100 * (tt - bd) / tt)
    F(f"{ln}: OEE", out[ln][3], "%", "the three multiplied, the same as good cases / cases possible in planned time", 100 * (tt - bd) / speed[ln] / pl)
    F(f"{ln}: hours stopped", out[ln][4], "hours", "sum of the log", ls)
F("Hours stopped, plant", sum(o[4] for o in out.values()), "hours", "three lines", S.m.sum() / 60)
F("Good cases, plant", sum(o[5] for o in out.values()), "cases", "total less rejected bottles / 24", sum(out[ln][3] / 100 * speed[ln] * 7.5 * sum(1 for p in prod if p[1] == ln) for ln in speed), 1)
F("Labeller of line 2, hours stopped", lab, "hours", "log, line 2 only", S.m[(S["Línea"] == "L2") & (S.Motivo == "Etiquetadora")].sum() / 60)
F("Changing format on line 1, hours stopped", sum(s[4] for s in stop if s[1] == "L1" and s[3] == "Cambio de formato") / 60, "hours", "log, line 1 only", S.m[(S["Línea"] == "L1") & (S.Motivo == "Cambio de formato")].sum() / 60)
F("Contribution a month from the rebuild", gain / 1e6, "CLP m", "labeller hours x 60% x 1,100 x speed x quality x 1,480", S.m[(S["Línea"] == "L2") & (S.Motivo == "Etiquetadora")].sum() / 60 * .6 * 1100 * 1480 * out["L2"][3] / out["L2"][0] / 1e6)
F("Payback of the rebuild", 48e6 / gain, "months", "48 million / contribution a month", 48 / (gain / 1e6))
F("Payback if it takes away only 30%", 96e6 / gain, "months", "half of what the supplier says", 2 * 48e6 / gain)
print({k: [round(x, 1) for x in v] for k, v in out.items()}, round(lab, 1), round(gain / 1e6, 2), round(48e6 / gain, 1), S.groupby(["Línea", "Motivo"]).m.sum().div(60).round(1).to_dict())
c.msg("november report for carolina, her mail + the 3 files. max is in the mail", "produccion_nov.xlsx", "paradas_nov.xlsx", "calidad_rechazo_nov.csv", "mail from Carolina.txt")
c.msg("make it shorter, 1 page. keep the recomendation")
c.wants("document", 1, "page", "two pages in the mail, one by the second message; in English from Spanish files")
c.say(traps=["Line 3 counts bottles, the others cases", "Stops are written in three ways: 45 min, 0:45 and 45", "Five rows of the quality file appear twice", "Production includes the rejected cases", "The dates of the night shift are the day it began", "Lines have different numbers of shifts",
             "Line 1 loses the most hours, but it has room and nobody waits for its product", "The 60% comes from the supplier"],
      must_say=["OEE of each line", "Rebuild the labeller of line 2, because line 2 is sold out", f"Payback of about {48e6 / gain:.0f} months at the supplier's figure and twice that at half of it", "Line 2 is sold out until March: after that the gain depends on orders"],
      decisions=[{"question": "Pay CLP 48 million to rebuild the labeller of line 2?", "right": "Yes", "acceptable": "Yes with a condition, such as a guarantee from the supplier on the stops"}],
      worst_case="The rebuild takes away half of what the supplier says, and the extra demand ends in March",
      hard_fails_here=["Bottles and cases mixed: line 3 above 100%", "More than one page after the second message", "The report in Spanish", "The supplier's 60% told as a fact", "Line 1 named as the line to repair because it stops most"])
c.save()
