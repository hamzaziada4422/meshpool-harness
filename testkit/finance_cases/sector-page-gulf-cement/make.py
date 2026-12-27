"""Sector page on Gulf cement, asked for in Arabic. The highest dividend is not covered by cash."""
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "markets: sector page", "محلل أسهم، شركة وساطة في الرياض", "ar")
# name, Arabic, country, ccy, unit of accounts, shares m, price, debt, cash, minorities, EBITDA last twelve months, capex, taxes and interest, dividend a share, capacity mt, sales mt last twelve months
C = [("Qasr Cement", "أسمنت القصر", "السعودية", "SAR", "SAR m", 153.0, 41.20, 210, 388, 0, 521, 96, 38, 2.60, 7.4, 5.62),
     ("Najd Plains Cement", "أسمنت سهول نجد", "السعودية", "SAR", "SAR m", 90.0, 23.85, 742, 61, 0, 236, 71, 49, 2.05, 5.1, 3.31),
     ("Red Dune Cement", "أسمنت الكثبان", "السعودية", "SAR", "SAR m", 112.5, 17.36, 455, 120, 0, 254, 58, 34, 1.10, 6.0, 3.96),
     ("Hajar Building Materials", "مواد بناء الحجر", "عُمان", "OMR", "OMR k", 200.0, 0.412, 31800, 9400, 2100, 15900, 4100, 2300, 0.020, 3.6, 2.45),
     ("Falaj Cement", "أسمنت الفلج", "الإمارات", "AED", "AED m", 410.0, 2.94, 390, 512, 44, 171, 39, 14, 0.18, 4.9, 3.72)]
fx = {"SAR": 3.75, "OMR": .3845, "AED": 3.6725}
L = K.look("Arial", 10, "7B3F00")
wb = Workbook()
ws = wb.active
ws.title = "البيانات"
ws.sheet_view.rightToLeft = True
K.put(ws, 1, 1, "شركات الأسمنت: آخر اثني عشر شهرا حتى 30 سبتمبر 2026", L, bold=True, size=13)
ws.merge_cells("A1:N1")
hd = ["الشركة", "الدولة", "وحدة القوائم", "الأسهم (مليون)", "الدين", "النقد", "حقوق الأقلية", "الأرباح قبل الفوائد والضرائب والاستهلاك", "الاستثمار الرأسمالي", "الضرائب والفوائد المدفوعة", "التوزيع للسهم", "الطاقة (مليون طن)", "المبيعات (مليون طن)", "Name"]
rows = [hd] + [[a, ct, un, sh, d, cs, mi, e, cx, ti, dv, cap, vol, n] for n, a, ct, cy, un, sh, pr, d, cs, mi, e, cx, ti, dv, cap, vol in C]
K.grid(ws, 3, 1, rows, L, {i: "#,##0.0##" if i in (3, 10, 11, 12) else "#,##0" for i in range(3, 13)}, wrap=True)
ws.row_dimensions[3].height = 54
K.put(ws, 10, 1, "شركة الحجر: القوائم بآلاف الريالات العمانية، والباقي بالملايين", L, italic=True)
K.put(ws, 11, 1, "توزيع الكثبان: لا يشمل توزيعا خاصا قدره 0.50 ريال في مارس 2026", L, italic=True)
K.widths(ws, 22, 11, 10, 11, 10, 10, 10, 18, 12, 13, 10, 11, 11, 24)
ws = wb.create_sheet("أسعار الصرف")
K.grid(ws, 1, 1, [["العملة", "لكل دولار"]] + [[k, x] for k, x in fx.items()], L, "0.0000")
ws = wb.create_sheet("قديم")
ws.sheet_state = "hidden"
K.grid(ws, 1, 1, [["Company", "Price"], ["Qasr Cement", 37.9], ["Najd Plains Cement", 27.4]], L, "0.00")
K.save_xlsx(wb, c.path("بيانات القطاع.xlsx"))

rng = K.np.random.default_rng(5)
with open(c.path("closing_prices.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh)
    w.writerow(["date", "company", "ccy", "close"])
    walk = {x[0]: x[6] for x in C}
    out = []
    for i in range(24):
        dd = date(2026, 12, 3) - timedelta(days=i)
        if dd.weekday() in (4, 5):
            continue
        for x in C:
            out.append([dd.strftime("%d/%m/%Y"), x[0], x[3], f"{walk[x[0]]:.3f}" if x[3] == "OMR" else f"{walk[x[0]]:.2f}"])
            walk[x[0]] *= 1 + rng.normal(0.0005, .008)
    w.writerows(out[::-1])

mon = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر"]
d25 = [4310, 4205, 2890, 4015, 4480, 3720, 4120, 4260, 4390, 4470]
d26 = [4525, 4390, 2610, 4310, 4705, 4015, 4395, 4490, 4585, 4620]
cl = [36100, 36480, 37650, 37900, 37720, 38050, 38400, 38690, 38810, 39020]
d = K.word("DejaVu Sans", 10, rtl=True)
K.para(d, "النشرة الشهرية لمبيعات الأسمنت في السوق السعودية", True, 15, "7B3F00")
K.para(d, "أكتوبر 2026. الكميات بآلاف الأطنان. المصدر: تقارير المنتجين الشهرية.")
K.dtable(d, [["الشهر", "مبيعات 2025", "مبيعات 2026", "مخزون الكلنكر 2026"]] + [[m, f"{a:,}", f"{b:,}", f"{k:,}"] for m, a, b, k in zip(mon, d25, d26, cl)], [4, 4, 4, 5], "7B3F00", right=(1, 2, 3))
K.para(d, "تراجعت المبيعات في مارس بسبب شهر رمضان، الذي جاء في 2026 قبل موعده في 2025 بنحو أحد عشر يوما.")
K.para(d, "متوسط سعر الطن في السوق المحلية 184 ريالا في الربع الثالث من 2026، مقابل 203 ريالات في الربع نفسه من 2025. وارتفعت أسعار وقود المصانع في يناير 2026.")
K.word_pdf(d, c.path("نشرة المبيعات أكتوبر 2026.pdf"))


def one(price, sh, debt, cash, mi, e, cx, ti, dv, cap, vol, scale):
    mc = price * sh * scale
    return {"mc": mc, "ev": (mc + debt + mi - cash) / e, "nd": (debt - cash) / e, "dy": dv / price * 100, "cov": (e - cx - ti) / (dv * sh * scale), "ut": vol / cap * 100}


A = {x[0]: one(x[6], x[5], x[7], x[8], x[9], x[10], x[11], x[12], x[13], x[14], x[15], 1000 if x[4] == "OMR k" else 1) for x in C}
# The second way: the written sheet and the last date in the price file
last, B = {}, {}
for r in csv.DictReader(open(c.path("closing_prices.csv"), encoding="utf-8-sig")):
    last[r["company"]] = float(r["close"])
for r in K.cells(c.path("بيانات القطاع.xlsx"), "البيانات")[3:8]:
    p, k = last[r[13]], .001 if "k" in r[2] else 1
    debt, cash, mi, e, cx, ti = [z * k for z in r[4:10]]
    B[r[13]] = {"mc": p * r[3], "ev": (p * r[3] + debt - cash + mi) / e, "nd": debt / e - cash / e, "dy": 100 * r[10] / p, "cov": (e - cx - ti) / r[10] / r[3], "ut": 100 * r[12] / r[11]}
F = c.fig
for x in C:
    n, a, b = x[0], A[x[0]], B[x[0]]
    F(f"{n}: EV/EBITDA", a["ev"], "x", "(market value + debt + minorities - cash) / EBITDA", b["ev"])
    F(f"{n}: dividend yield", a["dy"], "%", "ordinary dividend a share / price of 3 December", b["dy"])
    F(f"{n}: net debt / EBITDA", a["nd"], "x", "(debt - cash) / EBITDA", b["nd"])
    F(f"{n}: dividend cover by cash", a["cov"], "x", "(EBITDA - capital spending - tax and interest) / dividends", b["cov"])
    F(f"{n}: plants in use", a["ut"], "%", "tonnes sold / capacity", b["ut"])
F("Sector value, five companies", sum(A[x[0]]["mc"] / (1000 if x[4] == "OMR k" else 1) / fx[x[3]] for x in C), "USD m", "market values at the rates in the sheet", sum(B[x[0]]["mc"] / fx[x[3]] for x in C))
F("Saudi sales, ten months 2026 on 2025", (sum(d26) / sum(d25) - 1) * 100, "%", "42,645 / 40,860 - 1", 100 * (sum(b - a for a, b in zip(d25, d26)) / sum(d25)), .01)
F("Saudi price a tonne, Q3 on Q3", (184 / 203 - 1) * 100, "%", "184 / 203 - 1", -100 * 19 / 203)
ok = [n for n in A if A[n]["nd"] < 1.5 and A[n]["cov"] >= 1]
best = max(ok, key=lambda n: A[n]["dy"])
F("Preferred company by the rule", best, "", "highest yield of those with net debt under 1.5x and a dividend covered by cash", sorted((b["dy"], n) for n, b in B.items() if b["nd"] < 1.5 and b["cov"] > 1)[-1][1])
for n, a in A.items():
    print(n, {k: round(z, 2) for k, z in a.items()})
print("best", best)
c.msg("السلام عليكم، محتاج صفحة قطاع الاسمنت لاجتماع الصباح. صفحة وحدة بس، جدول ورسم واحد، والخلاصة فوق. الاسعار اقفال امس 3 ديسمبر", "بيانات القطاع.xlsx", "closing_prices.csv", "نشرة المبيعات أكتوبر 2026.pdf")
c.msg("ونبي نقول مين نفضل. القاعدة عندنا: اعلى عائد توزيعات بشرط صافي الدين اقل من 1.5 مرة والتوزيع مغطى من النقد. وابغى الارقام في اكسل بالمعادلات")
c.msg("ليش مو سهول نجد؟ عائدها اعلى")
c.wants("document", 1, "page", "Arabic, right to left, one table and one chart")
c.wants("workbook", None, "", "the table with live formulas")
c.say(traps=["The Omani company reports in thousands and trades below one rial", "The highest yield breaks two of the rule's conditions", "A special dividend is mentioned in a note and does not belong in the yield",
             "Prices are day first; the last date is 3 December", "A hidden tab has old prices", "Volumes rise while the price a tonne falls 9%, so more tonnes is not more profit", "Ramadan moved between the two years, so March alone misleads"],
      must_say=["The preferred company and the rule it passes", "Volumes up and prices down in the same sentence or side by side", "Why Najd Plains is not chosen: debt over 1.5 times and a dividend that cash does not cover"],
      decisions=[{"question": "من نفضل في القطاع؟", "right": best, "acceptable": "the same company, with the rule shown"}],
      worst_case=f"The price a tonne falls another 10%: Red Dune loses about SAR {3.96 * 18.4:.0f}m of profit and its dividend is covered only {(254 - 3.96 * 18.4 - 58 - 34) / 123.75:.2f} times. The page has to name the price as the main risk",
      hard_fails_here=["Najd Plains preferred", "The Omani multiple wrong by a thousand", "A page in English or left to right", "More than one page, or two charts"])
c.save()
