"""Najd Grocers growth plan: a Riyadh supermarket chain opens stores, 2027 to 2029."""
import csv
import json

from . import facts as F
from .kit import ARABIC, GREY, LOOK, Book, Deck, Doc, art, bars, html_pdf, office_pdf, save_plot, stacked, plot
from .parts import Item, ics, make_zip, md, web

K = "najd"
C = LOOK[K]
m = F.m
YEARS = [str(y) for y in F.YEARS]
BOARD = "Board of Najd Grocers, 14 January 2027"


def openings_chart(**kw):
    return stacked(YEARS, [("Neighbourhood shops", F.OPEN_N), ("Supermarkets", F.OPEN_S)], [C["main"], C["accent"]], **kw)


def board_paper(path, it):
    d = Doc(K, "Store openings, 2027 to 2029", "Board paper 3")
    d.titles("A plan to open 26 stores in Riyadh and pay for most of it from our own cash", [
        ("For", BOARD), ("From", "Khalid Al Dossary, Property Director, with Harlow & Reed"), ("Date", "21 December 2026")])
    d.box("What we ask the board to decide", [
        f"Approve **SAR {m(F.CAPEX_ALL)} million** to open **{F.OPEN_ALL} stores** over three years, and a bank facility of up to "
        f"SAR {m(F.FACILITY, 0)} million. Only the first year, SAR {m(F.CAPEX[0])} million for six stores, is released now."])
    d.figures([(str(F.OPEN_ALL), "new stores, taking us from 42 to 68"), (f"SAR {m(F.CAPEX_ALL, 0)}m", "to build, fit out and stock them"),
               (f"{F.PAY_N:.1f} years", "for a typical store to pay back"), (f"{F.IRR_N * 100:.0f}%", "yearly return, against a 10% cost of money")])
    d.h1("Why now")
    d.p(f"Riyadh is growing fastest in the districts where we have the fewest shops. Eleven of our 42 stores are north of the Northern Ring Road, "
        f"yet four in ten new homes are being built there. Two rivals have signed {14} leases in those districts since June. "
        "Good sites agreed this winter cost about 12% less than the same sites asked for in autumn.")
    d.h1("What we would open")
    d.p("We tested two kinds of store. The neighbourhood shop is 600 square metres and serves people who walk or drive five minutes. "
        "The supermarket is 1,800 square metres and serves the weekly shop.")
    rows = [[y, n, s, n + s, m(c), e] for y, n, s, c, e in zip(YEARS, F.OPEN_N, F.OPEN_S, F.CAPEX, F.STORES_END)]
    rows.append(["Total", sum(F.OPEN_N), sum(F.OPEN_S), F.OPEN_ALL, m(F.CAPEX_ALL), ""])
    d.table(["Year", "Neighbourhood shops", "Supermarkets", "All openings", "Cost, SAR million", "Stores at year end"], rows,
            [2.2, 3.4, 2.7, 2.5, 2.8, 2.6], right=(1, 2, 3, 4, 5), total=True,
            note="Cost includes building work, equipment, opening stock and pre-opening staff. Source: Store economics model, sheet Plan.")
    d.h1("What it brings in")
    d.p(f"Group sales would rise from SAR {m(F.SALES_2026, 0)} million in 2026 to **SAR {m(F.GROUP_SALES[2], 0)} million in 2029**. "
        f"The new stores bring SAR {m(F.NEW_SALES[2], 0)} million of that. The rest is 3% growth a year in the stores we have. New stores take three years to reach full sales, so profit "
        f"follows later: they add only SAR {m(F.NEW_PROFIT[0])} million in 2027, and SAR {m(F.NEW_PROFIT[2])} million in 2029.")
    d.picture(stacked(["2026"] + YEARS, [("Stores we have today", [F.SALES_2026] + F.BASE_SALES), ("New stores", [0] + F.NEW_SALES)],
                      [C["main"], C["accent"]], fmt="{:,.0f}", w=6.6, h=2.75), "Group sales, SAR million")
    d.h1("What could go wrong")
    d.table(["Risk", "What we would see", "What we would do"], [
        ["Sales build slowly", "A new store under 50% of full sales after six months", "Pause the next four leases and review range and prices"],
        ["Building costs rise", "Quotes more than 8% over plan", "Open neighbourhood shops first, they cost less than half"],
        ["We take sales from ourselves", "A nearby store loses more than 6%", "Keep 2.5 km between supermarkets"],
        ["We cannot find managers", "Fewer than two trained managers per opening", "Start the manager school in February"]],
            [4.0, 6.0, 6.2], bold_first=True)
    d.h1("How we would pay")
    d.p(f"SAR {m(F.CAPEX_ALL - F.FACILITY)} million comes from cash the business makes. A Murabaha facility covers up to SAR {m(F.FACILITY, 0)} million. "
        "Debt stays under 1.0 times yearly profit in every year of the plan, against a limit of 2.5 in our bank agreement.")
    d.h1("Next steps")
    d.table(["By", "What", "Who"], [["28 January", "Sign leases for Al Narjis, Al Arid and Qurtubah", "Khalid Al Dossary"],
                                      ["15 February", "Agree the bank facility", "Noura Al Harbi"], ["1 March", "First 18 managers start training", "Faisal Al Otaibi"],
                                      ["October", "Report to the board before 2028 money is released", "Khalid Al Dossary"]], [3.2, 9.0, 4.0])
    d.save(path, it.at)


def model(path, it):
    b = Book(path, K, it.at, it.title)
    # Plan first: the page people open. Inputs and Per store feed it.
    ws = b.sheet("Plan", "Store openings plan", "SAR million unless it says otherwise. Change the blue cells on Inputs.", [36, 13, 13, 13, 13, 13], tab=C["main"])
    ip = b.sheet("Inputs", "Inputs", "Blue cells are ours to change. Everything else is worked out from them.", [36, 17, 17, 40], tab=C["accent"])
    ps = b.sheet("Per store", "What one store earns", "SAR million. Year 0 is the money spent before opening day.", [30] + [9] * 11, tab=C["soft"])
    blue = dict(font_color="#1F4FBF", bg_color="#F3F6FD")
    b.head(ip, 4, ["", "Neighbourhood", "Supermarket", "Where it comes from"], right=(1, 2))
    for i, (n, a, s, fmt, src) in enumerate([
            ("Size, square metres", F.AREA_N, F.AREA_S, "#,##0", "Store standards, November 2026"),
            ("Sales per square metre, SAR thousand", F.DENS_N, F.DENS_S, "0.0", "Average of our 12 newest stores"),
            ("Store profit in year three", F.MARGIN_N, F.MARGIN_S, "0.0%", "Finance, 2025 accounts"),
            ("Cost to open, SAR million", F.CAPEX_N, F.CAPEX_S, "0.0", "Quotes from three builders")]):
        r = 5 + i
        b.cell(ip, r, 1, n), b.cell(ip, r, 2, a, fmt, **blue), b.cell(ip, r, 3, s, fmt, **blue), b.cell(ip, r, 4, src, font_color="#" + GREY)
    b.total(ip, 9, 1, "Full sales per store, SAR million"), b.total(ip, 9, 2, "=C6*C7/1000", "0.0", F.SALES_N)
    b.total(ip, 9, 3, "=D6*D7/1000", "0.0", F.SALES_S), b.total(ip, 9, 4, "")
    b.head(ip, 11, ["How sales build up", "Share of full", "Store profit", ""], right=(1, 2))
    for i in range(3):
        b.cell(ip, 12 + i, 1, ["First year", "Second year", "Third year on"][i]), b.cell(ip, 12 + i, 2, F.RAMP[i], "0%", **blue)
        b.cell(ip, 12 + i, 3, F.RAMP_MARGIN[i] if i < 2 else "as above", "0.0%", **{**(blue if i < 2 else {}), "align": "right"})
        b.cell(ip, 12 + i, 4, "Stores opened 2022 to 2025" if i < 2 else "", font_color="#" + GREY)
    b.head(ip, 16, ["The company", "", "", ""])
    for i, (n, v, fmt) in enumerate([("Stores at the end of 2026", F.STORES_NOW, "0"), ("Sales in 2026, SAR million", F.SALES_2026, "#,##0.0"),
                                     ("Growth in the stores we have", F.LFL, "0.0%"), ("Profit on those sales", F.GROUP_MARGIN, "0.0%"), ("Cost of money", F.WACC, "0.0%")]):
        b.cell(ip, 17 + i, 1, n), b.cell(ip, 17 + i, 2, v, fmt, **blue), b.cell(ip, 17 + i, 3, ""), b.cell(ip, 17 + i, 4, "")
    # Per store
    b.head(ps, 4, ["Year"] + list(range(11)), right=range(1, 12))
    for k, (kind, n, col) in enumerate((("N", "Neighbourhood shop", "C"), ("S", "Supermarket", "D"))):
        r0, fl = 5 + k * 4, F.flows(kind)
        sales, mar, cap = f"Inputs!${col}$10", f"Inputs!${col}$8", f"Inputs!${col}$9"
        run = 0
        b.cell(ps, r0, 1, n, bold=True, font_color="#" + C["main"])
        [b.cell(ps, r0, 2 + y, "") for y in range(11)]
        b.cell(ps, r0 + 1, 1, "Money in and out"), b.total(ps, r0 + 2, 1, "Total so far")
        for y in range(11):
            L = "CDEFGHIJKLM"[y]
            f = f"=-{cap}" if y == 0 else f"={sales}*Inputs!$C${12 + y}*Inputs!$D${12 + y}" if y < 3 else f"={sales}*{mar}"
            run += fl[y]
            b.cell(ps, r0 + 1, 2 + y, f, "0.0;[Red]-0.0", fl[y])
            b.total(ps, r0 + 2, 2 + y, f"=SUM($C{r0 + 2}:{L}{r0 + 2})", "0.0;[Red]-0.0", run)
    b.head(ps, 13, ["Is it worth it?", "Return", "", "Value today", "", "Pays back"] + [""] * 6, right=(1, 3, 5))
    for k, (kind, n, r) in enumerate((("N", "Neighbourhood shop", 7), ("S", "Supermarket", 11))):
        fl = F.flows(kind)
        [b.cell(ps, 14 + k, j, "") for j in range(1, 13)]
        b.cell(ps, 14 + k, 1, n), b.cell(ps, 14 + k, 2, f"=IRR(C{r}:M{r})", "0.0%", F.irr(fl), bold=True)
        b.cell(ps, 14 + k, 4, f"=C{r}+NPV(Inputs!$C$22,D{r}:M{r})", "0.0", F.npv(fl), bold=True)
        b.cell(ps, 14 + k, 6, f"=COUNTIF(C{r + 1}:M{r + 1},\"<0\")-1-INDEX(C{r + 1}:M{r + 1},COUNTIF(C{r + 1}:M{r + 1},\"<0\"))/INDEX(C{r}:M{r},COUNTIF(C{r + 1}:M{r + 1},\"<0\")+1)",
               '0.0" yrs"', F.payback(fl), bold=True)
    ch = b.chart("line", "Total so far for one store, SAR million", [("Neighbourhood shop", ["Per store", 7, 2, 7, 12]), ("Supermarket", ["Per store", 11, 2, 11, 12])],
                 ["Per store", 4, 2, 4, 12], (905, 290), axis_fmt="0")
    ps.insert_chart(17, 1, ch)
    # Plan
    b.head(ws, 4, ["", 2026] + F.YEARS + ["Total"], right=range(1, 6))

    def line(r, name, vals, fs, fmt="#,##0.0", tot=None, tv=None, strong=False, inp=False):
        put = b.total if strong else b.cell
        put(ws, r, 1, name)
        for j, (v, f) in enumerate(zip(vals, fs)):
            put(ws, r, 2 + j, f if f else ("" if v is None else v), fmt, v, **(blue if inp and v is not None else {}))
        put(ws, r, 6, tot or "", fmt, tv)

    def group(r, name):
        ws.set_row(r, 24)
        ws.write(r, 1, name, b.f(bold=True, font_color="#" + C["main"], font_size=12, valign="bottom"))
    group(5, "Openings")
    line(6, "Neighbourhood shops", [None] + F.OPEN_N, [None] * 4, "0", "=SUM(D7:F7)", sum(F.OPEN_N), inp=True)
    line(7, "Supermarkets", [None] + F.OPEN_S, [None] * 4, "0", "=SUM(D8:F8)", sum(F.OPEN_S), inp=True)
    line(8, "All openings", [None] + F.OPEN, [None] + [f"={x}7+{x}8" for x in "DEF"], "0", "=SUM(D9:F9)", F.OPEN_ALL, strong=True)
    line(9, "Stores at year end", [F.STORES_NOW] + F.STORES_END, ["=Inputs!C18"] + [f"={p}10+{x}9" for p, x in zip("CDE", "DEF")], "0")
    group(10, "Cost to open")
    line(11, "Neighbourhood shops", [None] + [n * F.CAPEX_N for n in F.OPEN_N], [None] + [f"={x}7*Inputs!$C$9" for x in "DEF"], tot="=SUM(D12:F12)", tv=sum(F.OPEN_N) * F.CAPEX_N)
    line(12, "Supermarkets", [None] + [n * F.CAPEX_S for n in F.OPEN_S], [None] + [f"={x}8*Inputs!$D$9" for x in "DEF"], tot="=SUM(D13:F13)", tv=sum(F.OPEN_S) * F.CAPEX_S)
    line(13, "All money spent", [None] + F.CAPEX, [None] + [f"={x}12+{x}13" for x in "DEF"], tot="=SUM(D14:F14)", tv=F.CAPEX_ALL, strong=True)
    group(14, "Sales")
    line(15, "Stores we have today", [F.SALES_2026] + F.BASE_SALES, ["=Inputs!C19"] + [f"={p}16*(1+Inputs!$C$20)" for p in "CDE"])
    full = lambda x: f"({x}7*Inputs!$C$10+{x}8*Inputs!$D$10)"
    R = ["Inputs!$C$13", "Inputs!$C$14", "Inputs!$C$15"]
    ns = [f"={full('D')}*{R[0]}/2", f"={full('E')}*{R[0]}/2+{full('D')}*{R[1]}", f"={full('F')}*{R[0]}/2+{full('E')}*{R[1]}+{full('D')}*{R[2]}"]
    line(16, "New stores", [0] + F.NEW_SALES, [None] + ns)
    line(17, "Group sales", [F.SALES_2026] + F.GROUP_SALES, [f"={x}16+{x}17" for x in "CDEF"], strong=True)
    group(18, "Profit")
    M = ["Inputs!$D$13", "Inputs!$D$14"]
    mat = "(D7*Inputs!$C$10*Inputs!$C$8+D8*Inputs!$D$10*Inputs!$D$8)"
    pf = [f"={full('D')}*{R[0]}/2*{M[0]}", f"={full('E')}*{R[0]}/2*{M[0]}+{full('D')}*{R[1]}*{M[1]}", f"={full('F')}*{R[0]}/2*{M[0]}+{full('E')}*{R[1]}*{M[1]}+{mat}"]
    line(19, "Stores we have today", [F.SALES_2026 * F.GROUP_MARGIN] + F.BASE_PROFIT, [f"={x}16*Inputs!$C$21" for x in "CDEF"])
    line(20, "New stores", [0] + F.NEW_PROFIT, [None] + pf)
    line(21, "Group profit before interest and tax", [F.SALES_2026 * F.GROUP_MARGIN] + F.GROUP_PROFIT, [f"={x}20+{x}21" for x in "CDEF"], strong=True)
    ws.freeze_panes(5, 2)
    c1 = b.chart("column", "Group sales, SAR million", [("Stores we have today", ["Plan", 15, 2, 15, 5]), ("New stores", ["Plan", 16, 2, 16, 5])],
                 ["Plan", 4, 2, 4, 5], (500, 262), sub="stacked", axis_fmt="#,##0", gap=70)
    c2 = b.chart("column", "Openings", [("Neighbourhood shops", ["Plan", 6, 3, 6, 5]), ("Supermarkets", ["Plan", 7, 3, 7, 5])],
                 ["Plan", 4, 3, 4, 5], (500, 262), sub="stacked", labels="0", gap=70)
    ws.set_column(7, 7, 2)
    ws.insert_chart(4, 8, c1)
    ws.insert_chart(14, 8, c2, {"y_offset": 12})
    ws.print_area(0, 0, 25, 15)
    b.save()


def deck(path, it):
    d = Deck(K, it.title, "Najd Grocers board, 14 January 2027", it.at)
    d.cover("Growth plan for the board", "Twenty-six new stores in Riyadh, 2027 to 2029", "14 January 2027", art("city", K))
    s = d.slide("We can open 26 stores in three years and stay well inside our bank limits", "Store economics model, December 2026")
    d.chart(s, "col", YEARS, [("Neighbourhood shops", F.OPEN_N), ("Supermarkets", F.OPEN_S)], .6, 1.5, 7.4, 5.3, stacked=True, size=16)
    for i, (n, w) in enumerate([("42 to 68", "stores by the end of 2029"), (f"SAR {m(F.CAPEX_ALL)}m", "to build, fit out and stock them"),
                                (f"{F.PAY_N:.1f} years", "for a typical store to pay back")]):
        d.stat(s, 8.8, 1.95 + i * 1.6, 4, n, w, 36)
    s = d.slide(f"Sales grow by half to SAR {m(F.GROUP_SALES[2] / 1000, 2)} billion, most of it from the new stores", "Store economics model, sheet Plan")
    d.chart(s, "col", ["2026"] + YEARS, [("Stores we have today", [F.SALES_2026] + F.BASE_SALES), ("New stores", [0] + F.NEW_SALES)], .6, 1.5, 7.9, 5.3,
            stacked=True, fmt='[<100]"";#,##0', size=15)
    d.text(s, 9.1, 2.1, 3.6, 4.5, ["**What drives it**", f"New stores add SAR {m(F.NEW_SALES[2], 0)} million by 2029.", "The stores we have grow 3% a year, the same as the last three years.",
                                  f"Profit follows a year or two later: SAR {m(F.GROUP_PROFIT[2], 0)} million in 2029, up from {m(F.SALES_2026 * F.GROUP_MARGIN, 0)}."], 17, gap=12)
    s = d.slide("Both kinds of store pay back in under five years", "Store economics model, sheet Per store")
    d.table(s, ["", "Neighbourhood shop", "Supermarket"], [
        ["Size", "600 square metres", "1,800 square metres"], ["Full sales a year", f"SAR {m(F.SALES_N)} million", f"SAR {m(F.SALES_S)} million"],
        ["Cost to open", f"SAR {m(F.CAPEX_N)} million", f"SAR {m(F.CAPEX_S)} million"], ["Store profit in year three", "9.5% of sales", "8.2% of sales"],
        ["Pays back in", f"{F.PAY_N:.1f} years", f"{F.PAY_S:.1f} years"], ["Yearly return over ten years", f"{F.IRR_N * 100:.0f}%", f"{F.IRR_S * 100:.0f}%"]],
            .7, 1.85, [4.3, 3.8, 3.8], .62, 17, right=(1, 2))
    s = d.slide("North and East Riyadh come first, because that is where the homes are being built", "Site shortlist, 17 December 2026")
    d.chart(s, "bar", list(F.AREAS), [("Openings", [sum(v) for v in F.AREAS.values()])], .6, 1.5, 6.6, 5.2, size=16, legend=False, gap=45)
    d.table(s, ["First six sites", "Opens", "Score"], [[x[1], x[8], x[7]] for x in F.SITES[:6]], 7.7, 1.85, [2.6, 1.5, .9], .6, 16, right=(2,))
    s = d.slide("We stop and look again if any of these four things happen", "Board paper on store openings")
    for i, (a, t) in enumerate([("Sales build slowly", "A store is under half of full sales after six months. We pause the next four leases."),
                                ("Building costs rise", "Quotes come in more than 8% over plan. We open the smaller shops first."),
                                ("We take our own sales", "A nearby store loses more than 6%. We keep supermarkets 2.5 km apart."),
                                ("Too few managers", "Fewer than two trained managers per opening. The school starts in February.")]):
        x, y = .7 + (i % 2) * 6.1, 1.95 + (i // 2) * 2.45
        d.rect(s, x, y, 5.8, 2.15, C["pale"])
        d.text(s, x + .3, y + .28, 5.2, .5, a, 20, C["ink"], "Cambria", True)
        d.text(s, x + .3, y + .85, 5.2, 1.2, t, 16)
    s = d.slide("Today we ask you to release the first year only", "Board paper on store openings")
    d.table(s, ["", "2027", "2028", "2029", "All"], [["Stores"] + F.OPEN + [F.OPEN_ALL], ["Cost, SAR million"] + [m(x) for x in F.CAPEX] + [m(F.CAPEX_ALL)],
            ["When the board decides", "Today", "October 2027", "October 2028", ""]], .7, 1.95, [3.9, 2, 2, 2, 2], .7, 18, right=(1, 2, 3, 4))
    d.text(s, .7, 5.2, 11.5, 1.4, [f"**Decision:** approve SAR {m(F.CAPEX[0])} million for six stores in 2027, the plan for the years after, and a bank facility of up to SAR {m(F.FACILITY, 0)} million."], 20)
    d.save(path)


def arabic_summary(path, it):
    d = Doc(K, "ملخص خطة النمو", "ملخص لمجلس الإدارة", rtl=True, footer="ملخص خطة النمو")
    d.titles("افتتاح ستة وعشرين فرعًا في الرياض من 2027 إلى 2029", [("إلى", "مجلس إدارة نجد للبقالة"), ("من", "سارة حداد، هارلو آند ريد"), ("التاريخ", "22 ديسمبر 2026")])
    d.box("القرار المطلوب", [f"الموافقة على **{m(F.CAPEX_ALL)} مليون ريال** لافتتاح **{F.OPEN_ALL} فرعًا** خلال ثلاث سنوات. يُصرف الآن مبلغ السنة الأولى فقط، وهو {m(F.CAPEX[0])} مليون ريال لستة فروع."])
    d.figures([("26", "فرعًا جديدًا، من 42 إلى 68"), (f"{m(F.CAPEX_ALL, 0)} مليون", "ريال للبناء والتجهيز والمخزون"), (f"{F.PAY_N:.1f} سنة", "حتى يسترد الفرع تكلفته"), (f"{F.IRR_N * 100:.0f}%", "العائد السنوي للفرع")])
    d.h1("لماذا الآن")
    d.p("تنمو الرياض بأسرع وتيرة في الأحياء التي لدينا فيها أقل عدد من الفروع. أربعة من كل عشرة منازل جديدة تُبنى شمال المدينة، وقد وقّع منافسان أربعة عشر عقد إيجار هناك منذ يونيو.")
    d.h1("خطة الافتتاح")
    rows = [[y, n, s, n + s, m(c)] for y, n, s, c in zip(YEARS, F.OPEN_N, F.OPEN_S, F.CAPEX)] + [["المجموع", sum(F.OPEN_N), sum(F.OPEN_S), F.OPEN_ALL, m(F.CAPEX_ALL)]]
    d.table(["السنة", "متاجر الحي", "أسواق كبيرة", "كل الفروع", "التكلفة، مليون ريال"], rows, [2.8, 3.2, 3.2, 3.0, 4.0], right=(1, 2, 3, 4), total=True)
    d.h1("الأثر على المبيعات")
    d.p(f"ترتفع مبيعات المجموعة من {m(F.SALES_2026, 0)} مليون ريال في 2026 إلى **{m(F.GROUP_SALES[2], 0)} مليون ريال في 2029**، منها {m(F.NEW_SALES[2], 0)} مليون ريال من الفروع الجديدة.")
    d.h1("الخطوات التالية")
    d.bullets(["توقيع عقود النرجس والعارض وقرطبة قبل 28 يناير.", "الاتفاق مع البنك على التمويل قبل 15 فبراير.", "بدء تدريب أول 18 مديرًا في الأول من مارس."])
    d.save(path, it.at)


def arabic_book(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("الافتتاح", "جدول افتتاح الفروع", "أول عشرة مواقع حسب تاريخ الافتتاح", [12, 18, 18, 18, 14, 16, 16], rtl=True, tab=C["main"])
    ar = {"Al Narjis": "النرجس", "Al Arid": "العارض", "Qurtubah": "قرطبة", "Al Qirawan": "القيروان", "Al Rimal": "الرمال", "Dhahrat Laban": "ظهرة لبن",
          "Al Malqa": "الملقا", "Al Munsiyah": "المونسية", "Al Aziziyah": "العزيزية", "Al Yasmin": "الياسمين", "Supermarket": "سوق كبير", "Neighbourhood": "متجر حي",
          "North Riyadh": "شمال الرياض", "East Riyadh": "شرق الرياض", "West Riyadh": "غرب الرياض", "South Riyadh": "جنوب الرياض", "Lease agreed": "تم الاتفاق", "In talks": "قيد التفاوض", "Visited": "تمت الزيارة"}
    mon = {"Feb": "فبراير", "Mar": "مارس", "Apr": "أبريل", "May": "مايو", "Jun": "يونيو", "Aug": "أغسطس", "Oct": "أكتوبر", "Nov": "نوفمبر"}
    b.head(ws, 4, ["الرمز", "الحي", "المنطقة", "النوع", "المساحة، م²", "الافتتاح", "الحالة"], font=ARABIC, right=(4,))
    for i, x in enumerate(F.SITES[:10]):
        ws.set_row(5 + i, 24)
        mo, y = x[8].split()
        for j, v in enumerate([x[0], ar[x[1]], ar[x[2]], ar[x[3]], x[4], f"{mon[mo]} {y}", ar[x[9]]]):
            b.cell(ws, 5 + i, 1 + j, v, "#,##0" if j == 4 else None, font_name=ARABIC, align="right" if j != 4 else "left")
    r = 15
    ws.set_row(r, 26)
    for j in range(7):
        b.total(ws, r, 1 + j, "المجموع" if j == 0 else ("=SUM(F6:F15)" if j == 4 else ""), "#,##0", sum(x[4] for x in F.SITES[:10]), font_name=ARABIC, align="right" if j != 4 else "left")
    b.save()


def shortlist(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Site", "District", "Area", "Store type", "Square metres", "Rent SAR per sqm", "Homes within 1.5 km", "Score", "Opens", "Status"])
        w.writerows(F.SITES)


def prices(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("Prices", "How our prices compare", "Twenty everyday items, SAR, checked in Al Yasmin on 8 and 9 December 2026", [30, 12, 12, 12, 16], tab=C["main"], portrait=True)
    items = [("Milk, 2 litres", 11.5, 10.95, 11.75), ("Laban, 1 litre", 6.25, 5.95, 6.5), ("Eggs, tray of 30", 21.95, 19.95, 22.5), ("Basmati rice, 5 kg", 46.5, 44.95, 49), ("Chicken, fresh, 1 kg", 18.95, 17.5, 19.95),
             ("Flat bread, pack", 1.5, 1.5, 2), ("Dates, Sukkari, 1 kg", 24, 26.5, 28), ("Tomatoes, 1 kg", 5.95, 6.45, 6.95), ("Cucumbers, 1 kg", 4.95, 5.25, 5.5), ("Bananas, 1 kg", 6.5, 5.95, 6.95),
             ("Sunflower oil, 1.5 litres", 15.95, 14.5, 16.95), ("Sugar, 2 kg", 9.5, 8.95, 9.95), ("Tea, 100 bags", 16.95, 16.5, 17.95), ("Arabic coffee, 500 g", 32, 34.5, 36), ("Tuna, 3 tins", 17.95, 15.95, 18.5),
             ("Yoghurt, 1 kg", 7.95, 7.5, 8.25), ("Labneh, 400 g", 9.95, 10.5, 10.95), ("Water, 12 bottles", 11.95, 9.95, 12.5), ("Washing powder, 3 kg", 38.95, 34.95, 41), ("Nappies, 60", 62, 54.95, 64.5)]
    b.head(ws, 4, ["Item", "Najd", "Tamwin Mart", "Sahl", "Najd against cheapest"], right=(1, 2, 3, 4))
    for i, (n, *v) in enumerate(items):
        r = 5 + i
        b.cell(ws, r, 1, n)
        [b.cell(ws, r, 2 + j, x, "0.00") for j, x in enumerate(v)]
        g = v[0] / min(v[1:]) - 1
        b.cell(ws, r, 5, f"=C{r + 1}/MIN(D{r + 1}:E{r + 1})-1", '+0.0%;-0.0%;0.0%', g, font_color="#B23A1E" if g > .05 else "#1C6B50" if g < 0 else "#22272E")
    b.total(ws, 25, 1, "Whole basket")
    t = [sum(x[k] for x in items) for k in (1, 2, 3)]
    [b.total(ws, 25, 2 + k, f"=SUM({'CDE'[k]}6:{'CDE'[k]}25)", "0.00", t[k]) for k in range(3)]
    b.total(ws, 25, 5, "=C26/MIN(D26:E26)-1", "+0.0%;-0.0%", t[0] / min(t[1:]) - 1)
    b.save()


def chair(path, it):
    d = Doc(K, "Questions from the chair", "Note")
    d.titles("Answers to prepare before 14 January", [("Asked by", "Abdulaziz Al Rashed, by phone on 17 December"), ("Answers by", "Sara Haddad and Noura Al Harbi")])
    for q, a in [("Why not open more in the south, where rent is lower?", "Rent is about 40% lower there, but the average basket is smaller too. We open three in the south and look again after the first year."),
                 ("What if building costs go up by 10%?", f"The plan costs SAR {m(F.CAPEX_ALL * 1.1)} million instead of {m(F.CAPEX_ALL)} million. A neighbourhood shop then takes about {F.payback([-F.CAPEX_N * 1.1] + F.flows('N')[1:]):.1f} years to pay back instead of {F.PAY_N:.1f}."),
                 ("How sure are we about sales per square metre?", "The figure is the average of our 12 newest stores. The lowest of them reaches 29,400 riyals, which still pays back in under seven years."),
                 ("Who runs 26 new stores?", "We need 26 managers and 52 deputies. Half come from inside. The manager school takes 18 people at a time and starts on 1 March."),
                 ("What do we give up if we wait a year?", "Three of the first six sites. The landlords have other offers and will hold ours until 31 January.")]:
        d.h2(q)
        d.p(a)
    d.save(path, it.at)


def leases(path, it):
    d = Doc(K, "Lease terms side by side", "Working paper")
    d.titles("The three sites we want to sign in January", [("Prepared by", "Lina Qasim"), ("Date", "15 December 2026")])
    d.table(["", "Al Narjis", "Al Arid", "Qurtubah"], [["Store type", "Supermarket", "Neighbourhood", "Neighbourhood"], ["Size", "1,850 m²", "620 m²", "590 m²"],
            ["Rent per m² a year", "SAR 1,150", "SAR 1,050", "SAR 1,100"], ["Rent a year", "SAR 2.13 million", "SAR 0.65 million", "SAR 0.65 million"], ["Length", "15 years", "10 years", "10 years"],
            ["Rent-free months", "6", "4", "3"], ["Rent goes up", "10% every 5 years", "8% every 5 years", "10% every 5 years"], ["We can leave after", "Year 7", "Year 5", "Year 5"]], [4.2, 4, 4, 4], bold_first=True)
    d.h1("What to push for")
    d.bullets(["**Al Narjis.** Eight rent-free months instead of six. The building will not be ready before mid February.", "**Al Arid.** The right to put a sign on the main road side.",
               "**Qurtubah.** A cap of 8% on the first rent increase, to match Al Arid."])
    d.h1("What we should not accept")
    d.p("The draft for Al Narjis lets the landlord rent the next unit to another food shop. That clause has to go before we sign.")
    d.save(path, it.at)


def dashboard(path, it):
    data = [dict(code=x[0], d=x[1], a=x[2], t=x[3], sqm=x[4], homes=x[6], score=x[7], opens=x[8], st=x[9]) for x in F.SITES]
    body = f"""<header><div><h1>Store openings</h1><p>Najd Grocers, plan of 21 December 2026</p></div>
<div class="seg" id="seg"><button data-y="all" class="on">All years</button>{''.join(f'<button data-y="{y}">{y}</button>' for y in YEARS)}</div></header>
<section class="kpis"><div><b id="k1"></b><span>stores to open</span></div><div><b id="k2"></b><span>SAR million to spend</span></div>
<div><b id="k3"></b><span>SAR million of full-year sales</span></div><div><b id="k4"></b><span>stores at year end</span></div></section>
<main><section><h2>Openings by area</h2><div id="areas"></div></section><section><h2>Group sales, SAR million</h2><div id="sales"></div></section>
<section class="wide"><h2>Sites</h2><table id="sites"><thead><tr><th>District<th>Area<th>Store type<th class="n">Homes nearby<th class="n">Score<th>Opens<th>Status</tr></thead><tbody></tbody></table></section></main>"""
    css = f""".kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:0 40px;margin:26px 0 30px}}.kpis div{{border-top:2px solid #{C['ink']};padding-top:12px}}
.kpis b{{display:block;font:500 40px/1.1 Cambria,Caladea,serif;color:#{C['main']}}}main{{display:grid;grid-template-columns:1fr 1fr;gap:34px 48px}}.wide{{grid-column:1/3}}
.row{{display:grid;grid-template-columns:110px 1fr 34px;align-items:center;gap:12px;margin:12px 0}}.row i{{display:block;height:20px;border-radius:0 4px 4px 0;background:#{C['main']};transition:width .25s}}.row b{{text-align:right}}
.cols{{display:flex;gap:26px;height:172px;align-items:flex-end}}.cols div{{flex:1;text-align:center;font-size:13px}}.cols s{{display:block;margin:0 auto 2px;width:64px;background:#{C['main']}}}.cols s.n{{background:#{C['accent']};border-radius:4px 4px 0 0}}.cols b{{display:block;margin-bottom:5px;font-size:14px}}.cols em{{display:block;font-style:normal;color:#5B6470;margin-top:6px}}
.key{{font-size:13px;color:#5B6470;margin-top:12px}}.key u{{display:inline-block;width:11px;height:11px;margin:0 6px 0 0;background:#{C['main']}}}.key u+span+u{{background:#{C['accent']};margin-left:18px}}"""
    js = f"""const A={json.dumps(F.AREAS)},O={json.dumps(F.OPEN)},X={json.dumps(F.CAPEX)},S={json.dumps(F.FULL_SALES)},E={json.dumps(F.STORES_END)},T={json.dumps(data)},
B={json.dumps([F.SALES_2026] + F.BASE_SALES)},N={json.dumps([0] + F.NEW_SALES)};const $=i=>document.getElementById(i),f=(v,d=0)=>v.toLocaleString('en-GB',{{minimumFractionDigits:d,maximumFractionDigits:d}});
$('sales').innerHTML='<div class="cols">'+B.map((b,i)=>`<div title="${{f(b)}} from today's stores, ${{f(N[i])}} from new ones"><b>${{f(b+N[i])}}</b>${{N[i]?`<s class="n" style="height:${{N[i]/16}}px"></s>`:''}}<s style="height:${{b/16}}px"></s><em>${{2026+i}}</em></div>`).join('')+'</div><p class="key"><u></u><span>Stores we have today</span><u></u><span>New stores</span></p>';
function show(y){{const k=y=='all'?[0,1,2]:[y-2027],s=a=>k.reduce((t,i)=>t+a[i],0);$('k1').textContent=s(O);$('k2').textContent=f(s(X),1);$('k3').textContent=f(s(S),0);$('k4').textContent=E[k[k.length-1]];
$('areas').innerHTML=Object.entries(A).map(([n,v])=>`<div class="row"><span>${{n}}</span><i style="width:${{Math.max(s(v)/(y=='all'?11:4)*100,.5)}}%"></i><b>${{s(v)}}</b></div>`).join('');
document.querySelector('#sites tbody').innerHTML=T.filter(t=>y=='all'||t.opens.includes(y)).map(t=>`<tr><td><b>${{t.d}}</b><td>${{t.a}}<td>${{t.t}}<td class="n">${{f(t.homes)}}<td class="n">${{t.score}}<td>${{t.opens}}<td><span class="st s${{t.st[0]}}">${{t.st}}</span></tr>`).join('')}}
$('seg').onclick=e=>{{if(!e.target.dataset.y)return;document.querySelectorAll('#seg button').forEach(b=>b.classList.toggle('on',b==e.target));show(e.target.dataset.y)}};show('all')"""
    web(path, "Store openings", K, body, css, js)


def by_area(path, it):
    bars(list(F.AREAS), [sum(v) for v in F.AREAS.values()], C["main"], 7, 4.4, "{:.0f}", "Most new stores go north and east", "Openings by area, 2027 to 2029", path, size=13)


def site_map(path, it):
    """Not a real map: a sketch of where the sites sit around the centre, sized by homes nearby."""
    pos = {"Al Narjis": (1.5, 7.6), "Al Arid": (-.2, 8.6), "Qurtubah": (5, 5.6), "Al Qirawan": (-3, 8), "Al Rimal": (8, 4.4), "Dhahrat Laban": (-6.4, -1.2), "Al Malqa": (-2, 6.0), "Al Munsiyah": (7, 6.6),
           "Al Aziziyah": (2.5, -5.4), "Al Yasmin": (.2, 6.7), "Tuwaiq": (-7.2, -3), "Al Yarmuk": (5.6, 3.6), "Al Shifa": (-2, -6), "Al Sahafah": (.7, 5.3)}
    fig, ax = plot(7, 5.6)
    import matplotlib.pyplot as plt
    for r in (3, 6, 9):
        ax.add_patch(plt.Circle((0, 0), r, fill=False, color="#D5DAE0", lw=1))
        ax.text(0, -r - .1, f"{r * 3} km", ha="center", va="top", fontsize=9.5, color="#5B6470")
    ax.text(0, 0, "City centre", ha="center", va="center", fontsize=11, color="#5B6470")
    left = {"Al Qirawan", "Al Malqa", "Dhahrat Laban", "Tuwaiq", "Al Arid", "Al Yasmin", "Al Shifa"}
    for x in F.SITES:
        px, py = pos[x[1]]
        c = C["accent"] if x[3] == "Supermarket" else C["main"]
        ax.scatter(px, py, s=x[6] / 60, color="#" + c, alpha=.9, edgecolor="white", linewidth=1.5, zorder=3)
        s = -1 if x[1] in left else 1
        ax.text(px + s * .52, py, x[1], ha="left" if s > 0 else "right", va="center", fontsize=11, zorder=4)
    ax.set_xlim(-11, 11), ax.set_ylim(-10, 9.6), ax.set_aspect("equal"), ax.axis("off")
    h = [ax.scatter([], [], s=90, color="#" + C["main"], label="Neighbourhood shop"), ax.scatter([], [], s=90, color="#" + C["accent"], label="Supermarket")]
    fig.tight_layout(rect=(0, 0, 1, .88))
    fig.legend(handles=h, loc="upper left", bbox_to_anchor=(.01, .915), frameon=False, ncol=2, fontsize=11.5)
    fig.text(.02, .98, "Where the 14 sites are", fontsize=17, fontweight="bold", va="top")
    save_plot(fig, path)


VISITS = """# Site visits, 13 to 15 December

With Khalid Al Dossary and Lina Qasim. Six sites in three days.

## Best of the week: Al Narjis

- Corner plot, two entrances, 64 parking spaces
- School run passes the door twice a day
- Landlord will wait until **31 January**

## Good, with one problem each

| Site | What we liked | What worries us |
|---|---|---|
| Al Arid | New homes on three sides | No sign allowed on the main road yet |
| Qurtubah | Busy bakery next door | Loading bay is tight for our lorries |
| Al Qirawan | Lowest rent in the north | Half the homes are still empty |

## Not for us

Al Sahafah costs SAR 1,460 a square metre and has a rival 400 metres away. On hold.

## To do

- [x] Send photos to Noura
- [x] Ask for the traffic count at Al Narjis
- [ ] Check lorry turning space at Qurtubah
"""

FILES = [
    Item("Site shortlist.csv", "2026-12-03 11:20", "Fourteen possible sites with rent, homes nearby and score", shortlist),
    Item("Competitor price check.xlsx", "2026-12-10 09:45", "Twenty everyday items against two rivals", prices),
    Item("Site visit notes.md", "2026-12-15 18:05", "Notes from six site visits", lambda p, it: md(p, VISITS)),
    Item("Lease terms side by side.docx", "2026-12-15 16:30", "The three leases to sign in January", leases),
    Item("Site map.png", "2026-12-16 10:12", "Where the sites are, by store type", site_map),
    Item("Store economics model.xlsx", "2026-12-21 14:10", "Costs, sales and profit for 26 openings", model, 3),
    Item("Openings by year.png", "2026-12-18 12:02", "Stores to open each year",
         lambda p, it: openings_chart(out=p, w=7, h=4.4, title="Openings speed up each year", size=13)),
    Item("Openings by area.png", "2026-12-18 12:09", "Stores to open in each part of Riyadh", by_area),
    Item("Questions from the chair.docx", "2026-12-18 15:40", "Answers to prepare before the board meeting", chair),
    Item("Board paper on store openings.docx", "2026-12-21 16:42", "Asks the board for SAR 235.9 million to open 26 stores", board_paper, 3),
    Item("Board paper on store openings.pdf", "2026-12-21 16:50", "The board paper, ready to send", lambda p, it: office_pdf(p.with_suffix(".docx"), p.parent)),
    Item("Store openings dashboard.html", "2026-12-22 09:30", "Openings, money and sites, year by year", dashboard, 1),
    Item("جدول افتتاح الفروع.xlsx", "2026-12-22 11:15", "The first ten openings, in Arabic", arabic_book),
    Item("ملخص خطة النمو.docx", "2026-12-22 13:25", "One-page summary of the plan, in Arabic", arabic_summary, 2),
    Item("Board meeting 14 January.ics", "2026-12-16 09:05", "Board meeting in Riyadh, with a rehearsal", lambda p, it: ics(p, [
        ("Rehearsal for the Najd board", "2027-01-12 14:00", 90, "Harlow & Reed, Farringdon", "Bring the final deck."),
        ("Najd Grocers board meeting", "2027-01-14 10:00", 150, "Najd Grocers head office, Riyadh", "Agenda item 3: store openings.")])),
    Item("Growth plan for the board.pptx", "2026-12-23 09:18", "Seven slides for the board on 14 January", deck, 3),
    Item("Board pack for 14 January.zip", "2026-12-23 09:40", "Paper, deck, workbook and Arabic summary", lambda p, it: make_zip(p, [
        "Board paper on store openings.pdf", "Growth plan for the board.pptx", "Store economics model.xlsx", "ملخص خطة النمو.docx"], it.at)),
]
