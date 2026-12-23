"""Proposals: the bid for Westgate Hospitals, fees, CVs and what the firm shows about itself."""
import csv
import json

from . import facts as F
from .kit import GREY, LOOK, Book, Deck, Doc, art, art_svg, html_pdf, office_pdf, plot, save_plot
from .parts import Item, ics, make_zip, md, web

K = "bids"
C = LOOK[K]
gbp = F.gbp
DAYS = sum(sum(r[3]) for r in F.RATES)
WHO = "Westgate Hospitals"


def proposal(path, it):
    d = Deck(K, it.title, "Proposal for Westgate Hospitals", it.at)
    d.cover("Shorter waits at Westgate Hospitals", "Our proposal for six outpatient clinics", "22 December 2026", art("building", K))
    s = d.slide("In sixteen weeks we can bring the longest waits down to about 13 weeks", "Westgate board papers, November 2026. Harlow & Reed estimate for 2027")
    n = list(F.WAITS)
    d.chart(s, "bar", n, [("Weeks now", [F.WAITS[k][0] for k in n]), ("Weeks after", [F.WAITS[k][1] for k in n])], .6, 1.5, 7.9, 5.4, colors=[C["soft"], C["main"]], fmt="0", size=15, gap=45)
    d.text(s, 9.1, 1.95, 3.5, 4.8, ["**Why people wait**", "One in ten appointments is missed. Nobody fills the gap.", "Clinics are booked six weeks ahead, so sick doctors mean cancelled days.", "Half of follow-up visits could be a phone call."], 18, gap=14)
    s = d.slide("Three steps, and your own staff run the last one", "Fee estimate, 22 December 2026")
    for i, ((name, long, start), t, out) in enumerate(zip(F.PHASES, ["Sit in 24 clinics. Follow 200 patients from letter to visit. Agree the three causes to fix.", "Redesign booking with nurses and clerks. Test the plan on last year's data.", "Run it in the eye clinic and in bones and joints. Hand over to your team in week 14."],
                                                      ["A short report and a list of causes", "A new booking plan, agreed by all six clinics", "Two clinics working the new way"])):
        x = .7 + i * 4.05
        d.rect(s, x, 1.75, 3.8, 4.85, C["pale"])
        d.text(s, x + .3, 2.0, 3.2, .6, f"{i + 1}. {name}", 26, C["ink"], "Cambria")
        d.text(s, x + .3, 2.65, 3.2, .4, f"{long}, from {start}", 14, GREY)
        d.text(s, x + .3, 3.2, 3.2, 1.8, t, 17)
        d.text(s, x + .3, 5.2, 3.2, 1.2, ["**You get**", out], 16, C["main"], gap=2)
    s = d.slide(f"The price is {gbp(F.FEE_NET)}, with a tenth off for public hospitals", "Fee estimate, 22 December 2026")
    d.table(s, ["Step", "Weeks", "Days of our time", "Fee"], [[p[0], p[1].split()[0], sum(r[3][i] for r in F.RATES), gbp(F.FEES[i])] for i, p in enumerate(F.PHASES)] + [
        ["Public hospital discount, 10%", "", "", "-" + gbp(F.FEES_ALL * F.DISCOUNT)], ["Travel and printing, at most", "", "", gbp(F.EXPENSES)], ["Total, without VAT", "16", DAYS, gbp(F.FEE_NET)]], .7, 1.8, [5.3, 1.8, 2.6, 2.2], .62, 18, right=(1, 2, 3), total=True)
    s = d.slide("Four people you will see every week", "Team CVs")
    for i, (n, job, _, _) in enumerate(F.RATES):
        x, days = .7 + i * 3.05, sum(F.RATES[i][3])
        c = d.rect(s, x, 1.9, 1.3, 1.3, [C["ink"], C["main"], C["accent"], C["soft"]][i], shape=9)
        d.fill_text(c.text_frame, "".join(w[0] for w in n.split()), 26, "FFFFFF", "Cambria", align=2, anchor=3)
        d.text(s, x, 3.45, 2.8, .4, n, 20, C["ink"], "Cambria", True)
        d.text(s, x, 3.9, 2.7, 2.6, [job, f"{days} days", ["Led waiting time work at nine hospitals", "Runs the team and is your daily contact", "Was a hospital booking manager for four years", "Builds the booking model and trains your staff"][i]], 16, gap=8)
    s = d.slide("What we need from you to start on 1 March")
    d.table(s, ["What", "By", "From"], [["A yes to this proposal", "29 January", "Dr Helen Carver"], ["Two years of booking data, without names", "12 February", "Your data team"], ["One nurse and one clerk from each clinic, half a day a week", "1 March", "Clinic leads"], ["A room for four people", "1 March", "Facilities"]], .7, 1.8, [7.0, 2.2, 2.7], .75, 18)
    d.save(path)


def fee(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("Fee", "Fee estimate", "Westgate Hospitals, outpatient waits. Pounds, without VAT. 22 December 2026.", [24, 24, 12, 11, 11, 11, 11, 14], tab=C["main"])
    b.head(ws, 4, ["Who", "Job", "Day rate"] + [p[0] for p in F.PHASES] + ["Days", "Fee"], right=range(2, 8))
    blue = dict(font_color="#1F4FBF", bg_color="#F3F6FD")
    for i, (n, job, rate, days) in enumerate(F.RATES):
        r = 5 + i
        b.cell(ws, r, 1, n), b.cell(ws, r, 2, job), b.cell(ws, r, 3, rate, "£#,##0", **blue)
        [b.cell(ws, r, 4 + j, x, "0", **blue) for j, x in enumerate(days)]
        b.cell(ws, r, 7, f"=SUM(E{r + 1}:G{r + 1})", "0", sum(days)), b.cell(ws, r, 8, f"=D{r + 1}*H{r + 1}", "£#,##0", rate * sum(days))
    b.total(ws, 9, 1, "All days"), b.total(ws, 9, 2, ""), b.total(ws, 9, 3, "")
    [b.total(ws, 9, 4 + j, f"=SUM({'EFG'[j]}6:{'EFG'[j]}9)", "0", sum(r[3][j] for r in F.RATES)) for j in range(3)]
    b.total(ws, 9, 7, "=SUM(H6:H9)", "0", DAYS), b.total(ws, 9, 8, "=SUM(I6:I9)", "£#,##0", F.FEES_ALL)
    b.cell(ws, 10, 1, "Fee for each step"), b.cell(ws, 10, 2, ""), b.cell(ws, 10, 3, ""), b.cell(ws, 10, 7, ""), b.cell(ws, 10, 8, "")
    [b.cell(ws, 10, 4 + j, f"=SUMPRODUCT($D$6:$D$9,{'EFG'[j]}6:{'EFG'[j]}9)", "£#,##0", F.FEES[j]) for j in range(3)]
    b.head(ws, 12, ["Price", "", "", "", "", "", "", ""])
    for i, (n, x, f, v, fm) in enumerate([("Fees", "", "=I10", F.FEES_ALL, "£#,##0"), ("Public hospital discount", F.DISCOUNT, "=-I14*D15", -F.FEES_ALL * F.DISCOUNT, "£#,##0;-£#,##0"), ("Travel and printing, at most", "", F.EXPENSES, F.EXPENSES, "£#,##0")]):
        [b.cell(ws, 13 + i, c, "") for c in range(1, 9)]
        b.cell(ws, 13 + i, 1, n)
        if x:
            b.cell(ws, 13 + i, 3, x, "0%", **blue)
        b.cell(ws, 13 + i, 8, f, fm, v, **(blue if isinstance(f, int) else {}))
    [b.total(ws, 16, c, "") for c in range(2, 8)]
    b.total(ws, 16, 1, "Price to Westgate"), b.total(ws, 16, 8, "=SUM(I14:I16)", "£#,##0", F.FEE_NET)
    ws.insert_chart(18, 1, b.chart("column", "Fee for each step", [("Fee", ["Fee", 10, 4, 10, 6])], ["Fee", 4, 4, 4, 6], (440, 250), labels="£#,##0", gap=70))
    ws.insert_chart(18, 4, b.chart("bar", "Days by person", [("Days", ["Fee", 5, 7, 8, 7])], ["Fee", 5, 1, 8, 1], (440, 250), colors=[C["accent"]], labels="0", gap=50), {"x_offset": 0})
    ws.set_column(1, 1, 30)
    b.save()


def cvs(path, it):
    d = Doc(K, "Team for Westgate Hospitals", "Team CVs")
    d.titles("Four people, and what each has done before", None)
    P = [("Ellen Brandt", "Partner, healthcare", "Ellen has worked with hospitals for 19 years. She answers for the quality of our work and joins every steering meeting.",
          [["2024 to 2025", "Northmere Hospitals", "Cut eye clinic waits from 26 to 14 weeks"], ["2022 to 2023", "St Alban's Children's Hospital", "New booking plan for 11 clinics"], ["2019 to 2021", "Kestrel Health", "Merged two outpatient teams"]], "Medicine, University of Leeds. MBA, Manchester."),
         ("Sara Haddad", "Engagement manager", "Sara runs the team day to day and is your first call. She speaks English and Arabic.",
          [["2026", "Harbourline Ports", "Found savings of £12.5 million a year"], ["2026", "Najd Grocers", "Three-year store opening plan"], ["2023 to 2025", "Gulf Care Group, Dubai", "Shorter waits in 14 clinics"]], "Industrial engineering, American University of Beirut."),
         ("Priya Nair", "Consultant", "Priya booked clinics for a living before she joined us. She knows why a good plan fails on a Monday morning.",
          [["2025", "Northmere Hospitals", "Trained 60 booking clerks"], ["2020 to 2024", "Riverside Hospital", "Booking manager, nine clinics"]], "Health policy, King's College London."),
         ("Daniel Okafor", "Analyst", "Daniel builds the model that tests a booking plan before anyone has to use it.",
          [["2026", "Harbourline Ports", "Matched crew shifts to ship arrivals"], ["2025", "City of Brackwell", "Planned 40 bus routes with live data"]], "Statistics, University of Warwick.")]
    for i, (n, job, t, rows, edu) in enumerate(P):
        d.h1(n)
        d.p(f"**{job}**", t)
        d.table(["When", "Where", "What came of it"], rows, [3.0, 5.4, 7.8])
        d.p("Studied: " + edu, color=GREY)
        if i == 1:
            d.page()
    d.save(path, it.at)


def cover_letter(path, it):
    d = Doc(K, "Cover letter to Westgate Hospitals", "", footer="Proposal for Westgate Hospitals")
    d.p("Dr Helen Carver", "Chief Operating Officer, Westgate Hospitals", "22 December 2026")
    d.h1("Shorter waits in your outpatient clinics")
    d.p("Dear Dr Carver,", "Thank you for the time you and your clinic leads gave us on 8 December. Two things stayed with us. Patients wait 23 weeks for the eye clinic, and in the same clinic one appointment in ten goes unused.",
        f"We propose sixteen weeks of work with four people. At the end, two clinics run in the new way and your own staff know how to bring it to the other four. The price is {gbp(F.FEE_NET)} without VAT, and it will not go up.")
    d.h2("Why us")
    d.bullets(["Ellen Brandt cut eye clinic waits at Northmere from 26 to 14 weeks.", "Priya Nair ran a hospital booking desk for four years.", "We do not leave a report behind. We leave a team that can do it."])
    d.p("We could start on 1 March if we hear from you by 29 January. I will call your office in the first week of January to answer questions.", "Yours sincerely,", "**Sara Haddad**", "Engagement manager, Harlow & Reed")
    d.save(path, it.at)


def credentials(path, it):
    foot = "Harlow &amp; Reed, 31 Cowcross Place, London EC1. hello@harlowreed.example"
    html_pdf(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Our work with hospitals</title><style>@page{{size:210mm 297mm;margin:0}}*{{box-sizing:border-box}}body{{margin:0;font:11.5pt/1.45 Carlito,Calibri,sans-serif;color:#22272E}}.top{{height:92mm;position:relative;overflow:hidden;background:#{C['dark']}}}.top svg{{position:absolute;right:0;top:0;width:92mm;height:109mm}}.top b{{position:absolute;left:20mm;top:16mm;color:#fff;font:700 15pt Caladea,serif}}h1{{position:absolute;left:20mm;bottom:13mm;width:92mm;color:#fff;font:400 34pt/1.08 Caladea,serif;margin:0}}
.in{{padding:12mm 20mm}}.k{{display:grid;grid-template-columns:repeat(3,1fr);gap:9mm;margin-bottom:10mm}}.k div{{color:#{GREY}}}.k b{{display:block;font:400 30pt/1.1 Caladea,serif;color:#{C['main']}}}.c{{display:grid;grid-template-columns:52mm 1fr;gap:3mm 8mm;border-top:.3mm solid #C9D1E4;padding:5mm 0}}h2{{font:700 14pt/1.2 Caladea,serif;color:#{C['ink']};margin:0}}p{{margin:0}}footer{{position:absolute;left:20mm;bottom:11mm;color:#{GREY};font-size:9.5pt}}</style>
<div class="top">{art_svg('building', K)}<b>Harlow &amp; Reed</b><h1>Our work with hospitals</h1></div><div class="in"><div class="k"><div><b>23</b>hospitals since 2012</div><div><b>11 weeks</b>average cut in the longest wait</div><div><b>9 in 10</b>still work the new way two years later</div></div>
<div class="c"><h2>Northmere Hospitals</h2><p>Eye clinic waits fell from 26 weeks to 14. Clerks now fill a missed appointment within the hour, from a list of people who live nearby.</p></div><div class="c"><h2>St Alban's Children's Hospital</h2><p>Eleven clinics share one booking plan. Families get one letter in place of three, and missed visits fell from 12% to 7%.</p></div><div class="c"><h2>Gulf Care Group, Dubai</h2><p>Fourteen clinics open two evenings a week. The team works in English and Arabic, and so did we.</p></div><div class="c"><h2>What clients say</h2><p>“They sat in our waiting room for a week before they said a word. That is why we listened.” Clinic lead, Northmere</p></div></div><footer>{foot}</footer></html>""", path)


def calculator(path, it):
    R = [dict(n=j, r=r) for _, j, r, _ in F.RATES]
    dd = [sum(r[3]) for r in F.RATES]
    rows = "".join(f'<div class="q"><label for="d{i}">{x["n"]}<span>{gbp(x["r"])} a day</span></label><input type="range" id="r{i}" min="0" max="120" value="{dd[i]}" aria-label="{x["n"]}, days"><input type="number" id="d{i}" min="0" max="300" value="{dd[i]}"><b id="f{i}"></b></div>' for i, x in enumerate(R))
    body = f"""<header><div><h1>Fee calculator</h1><p>Move the days and see the price. Rates of January 2027.</p></div></header>
<main><section>{rows}<div class="opt"><label><input type="checkbox" id="pub" checked> Public hospital or charity, 10% off</label><label>Travel and printing, at most <input type="number" id="ex" value="{F.EXPENSES}" step="500"></label></div></section>
<aside><span>Price, without VAT</span><b id="t"></b><dl><dt>Fees<dd id="a"><dt>Discount<dd id="b"><dt>Travel and printing<dd id="c"><dt>Days<dd id="e"><dt>Average day<dd id="g"></dl><button id="cp">Copy the price</button></aside></main>"""
    css = f"""main{{display:grid;grid-template-columns:1fr 340px;gap:56px;margin-top:34px;align-items:start}}.q{{display:grid;grid-template-columns:190px 1fr 84px 96px;gap:22px;align-items:center;padding:17px 0;border-bottom:1px solid #E3E7EB}}.q label{{font-weight:600;font-size:17px}}.q span{{display:block;font-weight:400;font-size:14px;color:#5B6470}}.q b{{text-align:right;font-size:17px}}input[type=range]{{accent-color:#{C['main']};width:100%}}input[type=number]{{font:inherit;padding:7px 10px;border:1px solid #C3CAD2;border-radius:8px;width:100%}}
.opt{{display:flex;gap:40px;align-items:center;margin-top:24px}}.opt input[type=number]{{width:110px;margin-left:10px}}.opt input[type=checkbox]{{width:17px;height:17px;vertical-align:-3px;margin-right:8px;accent-color:#{C['main']}}}aside{{background:#{C['pale']};border-radius:10px;padding:28px 30px}}aside>b{{display:block;font:500 46px/1.1 Cambria,Caladea,serif;color:#{C['main']};margin:4px 0 20px}}dl{{display:grid;grid-template-columns:1fr auto;gap:9px;margin:0 0 24px}}dd{{margin:0;text-align:right;font-weight:600}}
button{{font:600 16px Calibri,Carlito,sans-serif;width:100%;padding:12px;border:0;border-radius:8px;background:#{C['main']};color:#fff;cursor:pointer}}"""
    js = f"""const R={json.dumps([x['r'] for x in R])},$=i=>document.getElementById(i),p=v=>(v<0?'-£':'£')+Math.abs(Math.round(v)).toLocaleString('en-GB');
function go(){{let a=0,e=0;R.forEach((r,i)=>{{const d=+$('d'+i).value||0;a+=d*r;e+=d;$('f'+i).textContent=p(d*r)}});const b=$('pub').checked?-a*.1:0,c=+$('ex').value||0;$('t').textContent=p(a+b+c);$('a').textContent=p(a);$('b').textContent=p(b);$('c').textContent=p(c);$('e').textContent=e;$('g').textContent=e?p((a+b)/e):'none'}}
R.forEach((r,i)=>{{$('r'+i).oninput=()=>{{$('d'+i).value=$('r'+i).value;go()}};$('d'+i).oninput=()=>{{$('r'+i).value=$('d'+i).value;go()}}}});$('pub').onchange=$('ex').oninput=go;$('cp').onclick=async()=>{{try{{await navigator.clipboard.writeText($('t').textContent);$('cp').textContent='Copied'}}catch(e){{$('cp').textContent=$('t').textContent}}setTimeout(()=>$('cp').textContent='Copy the price',1500)}};go()"""
    web(path, "Fee calculator", K, body, css, js)


def pipeline(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("Bids", "Bid pipeline", "All open bids, December 2026", [30, 38, 14, 12, 15, 15, 16], tab=C["main"])
    rows = [("Westgate Hospitals", "Shorter outpatient waits", F.FEE_NET, .6, "Sent", "2027-01-29", "Sara Haddad"), ("City of Brackwell", "Bus routes, second phase", 148000, .7, "Talks", "2027-01-15", "Tom Ashdown"), ("Gulf Care Group", "Evening clinics in Abu Dhabi", 212000, .5, "Writing", "2027-01-22", "Ellen Brandt"),
            ("Marlin Foods", "Fewer delivery vans", 96000, .3, "Writing", "2027-02-05", "Tom Ashdown"), ("Oakhurst Schools", "Shared services for 14 schools", 74000, .4, "Sent", "2027-01-12", "Priya Nair"), ("Najd Grocers", "Manager school, 2027", 185000, .8, "Talks", "2027-02-15", "Sara Haddad"), ("Tern Water", "Leak repair planning", 131000, .2, "First call", "2027-02-26", "Ellen Brandt")]
    import datetime as dt
    b.head(ws, 4, ["Client", "Work", "Worth", "Chance", "Worth x chance", "Stage", "Answer by"], right=(2, 3, 4, 6))
    for i, (c, w, v, p, s, d, o) in enumerate(rows):
        r = 5 + i
        b.cell(ws, r, 1, c, bold=True), b.cell(ws, r, 2, w), b.cell(ws, r, 3, v, "£#,##0"), b.cell(ws, r, 4, p, "0%"), b.cell(ws, r, 5, f"=D{r + 1}*E{r + 1}", "£#,##0", v * p), b.cell(ws, r, 6, s), b.cell(ws, r, 7, dt.date.fromisoformat(d), "d mmm yyyy")
    n = 5 + len(rows)
    [b.total(ws, n, c, "") for c in (2, 4, 6, 7)]
    b.total(ws, n, 1, "All bids"), b.total(ws, n, 3, f"=SUM(D6:D{n})", "£#,##0", sum(r[2] for r in rows)), b.total(ws, n, 5, f"=SUM(F6:F{n})", "£#,##0", sum(r[2] * r[3] for r in rows))
    ws.insert_chart(n + 2, 1, b.chart("bar", "What each bid is worth, times the chance of winning", [("Pounds", ["Bids", 5, 5, n - 1, 5])], ["Bids", 5, 1, n - 1, 1], (1025, 260), labels="£#,##0", gap=45))
    b.save()


def waits_png(path, it):
    fig, ax = plot(7, 4.4)
    n = sorted(F.WAITS, key=lambda k: F.WAITS[k][0])
    for i, k in enumerate(n):
        a, z = F.WAITS[k]
        ax.plot([z, a], [i, i], color="#C9D1E4", lw=5, solid_capstyle="round", zorder=1)
        ax.scatter([a], [i], s=150, color="#" + C["soft"], zorder=2), ax.scatter([z], [i], s=150, color="#" + C["main"], zorder=2)
        ax.text(a + .75, i, f"{a:.0f}", va="center", fontsize=13), ax.text(z - .75, i, f"{z}", va="center", ha="right", fontsize=13, fontweight="bold")
    ax.set_yticks(range(len(n)), n, fontsize=13, color="#22272E"), ax.set_xticks([]), ax.spines["bottom"].set_visible(False)
    ax.set_xlim(6, 26), ax.set_ylim(-.6, len(n) - .4)
    h = [ax.scatter([], [], s=110, color="#" + C["soft"], label="Now"), ax.scatter([], [], s=110, color="#" + C["main"], label="After sixteen weeks")]
    fig.tight_layout(rect=(0, 0, 1, .8))
    fig.legend(handles=h, loc="upper left", bbox_to_anchor=(.01, .895), frameon=False, ncol=2, fontsize=12.5)
    fig.text(.02, .97, "Weeks to wait for a first appointment", fontsize=17, fontweight="bold", va="top")
    save_plot(fig, path)


def references(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Client", "Person", "Job", "What we did", "Year", "Happy to be called"])
        w.writerows([["Northmere Hospitals", "Judith Lowe", "Clinic lead, eyes", "Waits from 26 to 14 weeks", 2025, "Yes"], ["St Alban's Children's Hospital", "Dr Omar Siddiq", "Medical Director", "One booking plan for 11 clinics", 2023, "Yes"], ["Gulf Care Group", "Huda Al Marri", "Operations Director", "Evening clinics at 14 sites", 2025, "Yes, mornings"],
                     ["Kestrel Health", "Brian Foy", "Chief Executive", "Merged two teams", 2021, "By email only"], ["City of Brackwell", "Nina Hart", "Head of Transport", "40 bus routes replanned", 2025, "Yes"]])


def cred_deck(path, it):
    d = Deck(K, it.title, "About Harlow & Reed", it.at)
    d.cover("Who we are and what we do", "Forty people in London, with clients in Britain and the Gulf", "December 2026", art("building", K))
    s = d.slide("We are small on purpose")
    for i, (n, t) in enumerate([("40", "people, all in one office"), ("14 years", "since we began, in 2012"), ("7 in 10", "clients come back within two years"), ("6", "languages, Arabic among them")]):
        d.stat(s, .7 + i * 3.05, 2.4, 2.8, n, t, 48)
    d.save(path)


QS = """# Clarification questions

From Westgate Hospitals, 17 December. Our answers are due on **21 December**.

## 1. Can you start before 1 March?

Not with the full team. Priya can sit in clinics from 15 February, at no cost.

## 2. Who owns the booking model at the end?

Westgate does. You get the workbook, the notes and a two-day course.

## 3. What if a clinic lead says no?

We work with the clinics that want to start. The price stays the same for two clinics or three.

## 4. How do you handle patient data?

| What | How |
|---|---|
| Names and addresses | We never receive them |
| Where the data sits | On Westgate computers only |
| When we delete it | 30 days after the last day |

## Before we send

- [x] Ellen has read the answers
- [x] Data answer checked with our lawyer
- [x] Same dates as in the proposal
"""

FILES = [
    Item("Bid pipeline.xlsx", "2026-12-04 16:48", "Seven open bids and what they are worth", pipeline),
    Item("About Harlow and Reed.pptx", "2026-12-08 09:12", "Two slides about the firm", cred_deck),
    Item("Our work with hospitals.pdf", "2026-12-10 15:25", "One page of past hospital work", credentials),
    Item("Client references.csv", "2026-12-11 12:40", "Five clients who will speak for us", references),
    Item("Waiting times chart.png", "2026-12-17 14:28", "Waits in six clinics, now and after", waits_png),
    Item("Clarification questions.md", "2026-12-21 09:36", "Four questions from Westgate, answered", lambda p, it: md(p, QS)),
    Item("Team CVs.docx", "2026-12-21 13:50", "Four CVs for the Westgate bid", cvs, 2),
    Item("Fee estimate.xlsx", "2026-12-22 10:44", "£289,805 for sixteen weeks", fee, 1),
    Item("Fee calculator.html", "2026-12-22 11:32", "Move the days, see the price", calculator, 1),
    Item("Cover letter to Westgate Hospitals.docx", "2026-12-22 14:05", "The letter that goes with the proposal", cover_letter),
    Item("Proposal for Westgate Hospitals.pptx", "2026-12-22 15:38", "Six slides: shorter waits in 16 weeks", proposal, 3),
    Item("Proposal for Westgate Hospitals.pdf", "2026-12-22 15:44", "The proposal, ready to send", lambda p, it: office_pdf(p.with_suffix(".pptx"), p.parent)),
    Item("Westgate decision dates.ics", "2026-12-22 16:10", "When Westgate reads and decides", lambda p, it: ics(p, [
        ("Call Dr Carver's office", "2027-01-06 09:30", 15, "Phone", "Any questions about the proposal?"), ("Westgate interview", "2027-01-20 14:00", 60, "Westgate Hospitals, board room", "Ellen, Sara and Priya."), ("Westgate decides", "2027-01-29 12:00", 30, "", "Answer by email.")])),
    Item("Westgate bid as sent.zip", "2026-12-22 16:02", "Letter, proposal, fees and CVs as sent", lambda p, it: make_zip(p, ["Cover letter to Westgate Hospitals.docx", "Proposal for Westgate Hospitals.pdf", "Fee estimate.xlsx", "Team CVs.docx"], it.at)),
]
