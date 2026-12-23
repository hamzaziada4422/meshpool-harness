"""Harbourline cost review: a UK port operator looks for 12 million pounds of savings a year."""
import csv
import datetime as dt
import json

from . import facts as F
from .kit import GREY, LOOK, Book, Deck, Doc, art, art_svg, bars, html_pdf, stacked
from .parts import Item, ics, make_zip, md, web

K = "harbour"
C = LOOK[K]
m, gbp = F.m, F.gbp
ST = dict(zip(F.STATUSES, ("#1C6B50", "#1F5C8B", "#8FB1CB", "#CF5B2E")))
SUPPLIERS = {
    "Equipment maintenance": [("Calder Crane Services", .34), ("Portway Engineering", .23), ("Stanhope Hydraulics", .15), ("Mersea Tyres", .10), ("Kellness Workshops", .08), ("Others", 0)],
    "Dredging and marine": [("Van Houten Dredging", .52), ("Saltreach Pilots", .19), ("Bluewater Survey", .11), ("Others", 0)],
    "Energy": [("Northern Grid Supply", .61), ("Harrier Fuels", .28), ("Others", 0)],
    "Agency labour": [("Dockforce", .29), ("Tideway People", .22), ("Anchor Staffing", .17), ("Quayside Crew", .12), ("Shift Direct", .09), ("Others", 0)],
    "Property and rates": [("Eastmouth Council", .46), ("Harbour Estates", .31), ("Others", 0)],
    "IT and telecoms": [("Yardmaster Systems", .38), ("Clearline Mobile", .21), ("Fenwick IT", .16), ("Others", 0)],
    "Professional services": [("Aldous Pike LLP", .27), ("Marlowe Insurance Brokers", .24), ("Others", 0)],
    "Security and cleaning": [("Sentry North", .55), ("Brightway Cleaning", .29), ("Others", 0)]}


def tracker(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("Savings", "Savings tracker", "Harbourline Ports. Savings are pounds a year once in full effect. Updated 22 December 2026.", [6, 47, 24, 13, 16, 13, 13, 12], tab=C["main"])
    su = b.sheet("Summary", "Where we are", "All figures come from the Savings sheet.", [26, 15, 15, 15, 15], tab=C["accent"])
    b.head(ws, 4, ["No", "What we will do", "Kind of spend", "Terminal", "Owner", "Saving a year", "Status", "Due"], right=(5, 7))
    tone = {"Signed off": ("#DDF0E6", "#12543C"), "Agreed": ("#E3ECF8", "#1D4372"), "In progress": ("#EEF1F4", "#3F4852"), "At risk": ("#FBE3D6", "#8A3A12")}
    for i, a in enumerate(F.ACTIONS):
        for j, v in enumerate(a):
            bg, fg = tone[a[6]]
            kw = {5: {"fmt": "£#,##0"}, 6: {"bg_color": bg, "font_color": fg}, 7: {"fmt": "d mmm yyyy"}, 0: {"font_color": "#" + GREY}}.get(j, {})
            b.cell(ws, 5 + i, 1 + j, v * 1000 if j == 5 else dt.date.fromisoformat(v) if j == 7 else v, **kw)
    n = 5 + len(F.ACTIONS)
    for j in range(8):
        b.total(ws, n, 1 + j, "All savings found" if j == 1 else f"=SUM(G6:G{n})" if j == 5 else "", "£#,##0" if j == 5 else None, F.FOUND * 1e6)
    ws.autofilter(4, 1, n - 1, 8)
    ws.freeze_panes(5, 3)
    ws.data_validation(5, 7, n - 1, 7, {"validate": "list", "source": F.STATUSES})
    b.head(su, 4, ["Status", "Actions", "Saving a year", "Share"], right=(1, 2, 3))
    for i, s in enumerate(F.STATUSES):
        k = sum(a[6] == s for a in F.ACTIONS)
        b.cell(su, 5 + i, 1, s), b.cell(su, 5 + i, 2, f"=COUNTIF(Savings!$H$6:$H${n},B{6 + i})", "0", k)
        b.cell(su, 5 + i, 3, f"=SUMIF(Savings!$H$6:$H${n},B{6 + i},Savings!$G$6:$G${n})", "£#,##0", F.BY_STATUS[s] * 1e6)
        b.cell(su, 5 + i, 4, f"=D{6 + i}/$D$10", "0%", F.BY_STATUS[s] / F.FOUND)
    b.total(su, 9, 1, "All savings found"), b.total(su, 9, 2, "=SUM(C6:C9)", "0", len(F.ACTIONS)), b.total(su, 9, 3, "=SUM(D6:D9)", "£#,##0", F.FOUND * 1e6), b.total(su, 9, 4, "=SUM(E6:E9)", "0%", 1)
    b.cell(su, 10, 1, "Target"), b.cell(su, 10, 2, ""), b.cell(su, 10, 3, F.TARGET * 1e6, "£#,##0"), b.cell(su, 10, 4, "")
    b.cell(su, 11, 1, "Above target"), b.cell(su, 11, 2, ""), b.cell(su, 11, 3, "=D10-D11", "£#,##0;[Red]-£#,##0", (F.FOUND - F.TARGET) * 1e6), b.cell(su, 11, 4, "")
    b.head(su, 13, ["Kind of spend", "Spend a year", "Saving a year", "Share of spend"], right=(1, 2, 3))
    for i, (c, v) in enumerate(F.SPEND.items()):
        r = 14 + i
        b.cell(su, r, 1, c), b.cell(su, r, 2, v * 1e6, "£#,##0"), b.cell(su, r, 3, f"=SUMIF(Savings!$D$6:$D${n},B{r + 1},Savings!$G$6:$G${n})", "£#,##0", F.BY_CAT[c] * 1e6)
        b.cell(su, r, 4, f"=D{r + 1}/C{r + 1}", "0.0%", F.BY_CAT[c] / v)
    b.total(su, 22, 1, "All"), b.total(su, 22, 2, "=SUM(C15:C22)", "£#,##0", F.SPEND_ALL * 1e6), b.total(su, 22, 3, "=SUM(D15:D22)", "£#,##0", F.FOUND * 1e6), b.total(su, 22, 4, "=D23/C23", "0.0%", F.FOUND / F.SPEND_ALL)
    su.set_column(5, 5, 2)
    ch = b.chart("bar", "Saving a year by status", [("Saving a year", ["Summary", 5, 3, 8, 3])], ["Summary", 5, 1, 8, 1], (560, 220), labels='£0.0,,"m"', gap=45)
    su.insert_chart(4, 6, ch)
    c2 = b.chart("bar", "Saving a year by kind of spend", [("Saving a year", ["Summary", 14, 3, 21, 3])], ["Summary", 14, 1, 21, 1], (560, 290), colors=[C["accent"]], labels='£0.0,,"m"', gap=45)
    su.insert_chart(12, 6, c2, {"y_offset": 14})
    b.save()


def notes(path, it):
    d = Doc(K, "Interview notes", "Working paper, not for sharing")
    d.titles("What eleven people at Harbourline told us, 7 to 16 December", [("Written by", "Sara Haddad and Priya Nair"), ("Read with", "Savings tracker.xlsx"), ("Date", "17 December 2026")])
    d.h1("What we heard most")
    d.bullets(["**Cranes stop because parts are missing, not because they break.** Nine of eleven people said this without being asked.",
               "**Shifts start at six, ships do not.** On two days in five, a full crew waits for more than an hour at Eastmouth.",
               "**Nobody owns the supplier list.** Each terminal has its own contracts, sometimes with the same company at different prices."])
    d.h1("Steve Kerrigan, Engineering Manager, Eastmouth")
    d.p("Thursday 10 December, 50 minutes, in the crane workshop")
    d.box("In his words", "“I have two gearboxes on a shelf here and Kellness is paying for a third by air freight. We only found out because the driver told us.”")
    d.bullets(["Holds £2.1 million of spare parts. Thinks a shared store could cut that by a third.", "Services straddle carriers every 90 days, whatever they have done. Has asked to change this since 2024.",
               "Wants one crane contract, but only if Calder keep an engineer on site at night."])
    d.h1("Rob Tennant, Operations Director")
    d.p("Friday 11 December, 40 minutes, by video")
    d.bullets(["Agrees that shifts should follow the ships. Worried about the union, and wants to speak to them first.", "Doubts the dredging saving. The channel at Saltreach silted up twice in 2023.", "Happy to let five of the seven labour agencies go by the end of January."])
    d.h1("Gillian Marsh, Finance Director")
    d.p("Monday 7 December, 45 minutes, at head office")
    d.bullets(["Needs £12 million in the 2027 budget. The bank has seen that number.", "Will only count a saving once the invoice is lower.", "Asked us to look at insurance, which nobody has rebid since 2021."])
    d.h1("Who we spoke to")
    d.table(["Name", "Job", "Terminal", "Date"], INTERVIEWS, [4.4, 6.0, 3.2, 2.6])
    d.save(path, it.at)


INTERVIEWS = [["Gillian Marsh", "Finance Director", "Head office", "7 Dec"], ["Anita Shaw", "Head of Procurement", "Head office", "7 Dec"], ["Paul Denby", "Yard Manager", "Eastmouth", "8 Dec"], ["Carol Whitty", "Shift Lead", "Eastmouth", "8 Dec"],
              ["Steve Kerrigan", "Engineering Manager", "Eastmouth", "10 Dec"], ["Rob Tennant", "Operations Director", "Head office", "11 Dec"], ["Joanna Pell", "Terminal Manager", "Kellness", "14 Dec"], ["Mick Farrow", "Crane Driver", "Kellness", "14 Dec"],
              ["Deepa Rao", "IT Manager", "Head office", "15 Dec"], ["Alan Crewe", "Terminal Manager", "Saltreach", "16 Dec"], ["Ruth Hollis", "Marine Officer", "Saltreach", "16 Dec"]]


def report(path, it):
    big = max(F.BY_CAT.values())
    cat = "".join(f'<div class="r"><span>{c}</span><i style="width:{v / big * 100:.1f}%"></i><b>£{v:.1f}m</b></div>' for c, v in sorted(F.BY_CAT.items(), key=lambda t: -t[1]))
    seg = "".join(f'<div style="flex:{F.BY_STATUS[s]};background:{ST[s]};color:{"#14304A" if s == "In progress" else "#fff"}">£{F.BY_STATUS[s]:.1f}m</div>' for s in F.STATUSES)
    key = "".join(f'<span><u style="background:{ST[s]}"></u>{s}</span>' for s in F.STATUSES)
    top = "".join(f"<tr><td>{a[1]}<td>{a[4]}<td>{a[6]}<td class=n>{gbp(a[5] * 1000)}</tr>" for a in sorted(F.ACTIONS, key=lambda a: -a[5])[:8])
    foot = lambda n: f'<footer><span>Cost review, interim report</span><span>{n}</span></footer>'
    lead = '<div class="lh">Harlow &amp; Reed</div>'
    html_pdf(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Cost review, interim report</title><style>
@page{{size:210mm 297mm;margin:0}}*{{box-sizing:border-box}}body{{margin:0;font:10.6pt/1.5 Carlito,Calibri,sans-serif;color:#22272E}}section{{width:210mm;height:296.8mm;position:relative;overflow:hidden;padding:24mm 24mm 20mm;break-after:page}}
h1{{font:400 26pt/1.15 Caladea,Cambria,serif;color:#{C['ink']};margin:0 0 5mm}}h2{{font:700 14pt/1.25 Caladea,Cambria,serif;color:#{C['ink']};margin:8mm 0 2.5mm}}p{{margin:0 0 3mm}}.lh{{position:absolute;top:11mm;font:700 13pt Caladea,serif;color:#{C['ink']}}}
.cover{{background:#{C['dark']};color:#fff;padding:0}}.cover svg{{position:absolute;bottom:0;left:0}}.cover .t{{position:absolute;left:24mm;top:52mm;width:150mm}}.cover h1{{color:#fff;font-size:42pt;margin:0 0 5mm}}.cover .t p{{font-size:16pt;color:#{C['soft']};margin:0}}.cover .lh{{left:24mm;top:20mm;color:#fff;font-size:16pt}}.cover .d{{position:absolute;left:24mm;bottom:14mm;font-size:12pt}}
.big{{font:400 15.5pt/1.45 Caladea,serif;color:#{C['ink']};margin-bottom:7mm}}.k{{display:flex;gap:9mm;margin:0 0 4mm}}.k div{{flex:1;border-top:.5mm solid #{C['ink']};padding-top:3mm;color:#{GREY}}}.k b{{display:block;font:400 25pt/1.15 Caladea,serif;color:#{C['main']}}}
.bar{{display:flex;gap:.6mm;height:14mm;margin:3mm 0 2.5mm}}.bar div{{display:flex;align-items:center;padding-left:3mm;font-weight:700;font-size:11.5pt}}.key{{display:flex;gap:7mm;font-size:10pt}}.key u{{display:inline-block;width:3mm;height:3mm;margin-right:2mm}}
.r{{display:grid;grid-template-columns:46mm 92mm 1fr;gap:3mm;align-items:center;margin:2.2mm 0}}.r i{{height:5.4mm;background:#{C['main']};border-radius:0 1mm 1mm 0}}table{{border-collapse:collapse;width:100%}}th{{background:#{C['ink']};color:#fff;text-align:left;padding:2mm 3mm}}td{{padding:2mm 3mm;border-bottom:.25mm solid #D5DAE0}}.n{{text-align:right}}
footer{{position:absolute;left:24mm;right:24mm;bottom:9mm;display:flex;justify-content:space-between;color:#{GREY};font-size:9pt}}.box{{background:#{C['pale']};padding:5mm 6mm;margin:6mm 0}}.box b{{color:#{C['main']}}}ul{{margin:0;padding-left:5mm}}li{{margin-bottom:1.6mm}}</style>
<section class="cover">{art_svg('port', K, 794, 1123).replace('<svg ', '<svg style="width:210mm;height:297mm" ', 1)}<div class="lh">Harlow &amp; Reed</div><div class="t"><h1>Cost review</h1><p>Interim report for Harbourline Ports</p></div><div class="d">18 December 2026</div></section>
<section>{lead}<h1>We have found the £12 million, and half of it is safe</h1><p class="big">We looked at £{F.SPEND_ALL:.1f} million of yearly spend at three terminals. We found {len(F.ACTIONS)} actions worth £{F.FOUND:.1f} million a year.</p>
<div class="k"><div><b>£{F.FOUND:.1f}m</b>found, against a target of £12.0 million</div><div><b>£{F.SURE:.1f}m</b>signed off or agreed with its owner</div><div><b>£{F.BY_STATUS['At risk']:.1f}m</b>at risk, mostly dredging at Saltreach</div></div>
<h2>How sure we are</h2><div class="bar">{seg}</div><div class="key">{key}</div>
<h2>What we ask of the steering group</h2><ul><li><b>Choose one crane contract.</b> It is worth {gbp(1450000)} a year and the offer from Calder ends on 26 February.</li><li><b>Let us speak to the union in January.</b> The new shift pattern at Eastmouth cannot start before May without them.</li><li><b>Decide on dredging at Saltreach.</b> We need one more depth survey, at a cost of {gbp(38000)}, before anyone can sign.</li></ul>
<div class="box"><b>One thing to watch.</b> If everything at risk falls away, the total is £{F.FOUND - F.BY_STATUS['At risk']:.1f} million. That is £{F.TARGET - F.FOUND + F.BY_STATUS['At risk']:.1f} million short, so we are still looking at insurance and overtime.</div>{foot(2)}</section>
<section>{lead}<h1>Where the savings come from</h1><p>Equipment maintenance is the largest, because three terminals buy the same work separately. Labour comes next: crews are booked by the clock and not by the ship.</p><h2>Saving a year by kind of spend</h2>{cat}
<h2>The eight largest actions</h2><table><tr><th>What we will do<th>Owner<th>Status<th class=n>Saving a year</tr>{top}</table>{foot(3)}</section>
<section>{lead}<h1>What happens next</h1><table><tr><th>When<th>What<th>Who</tr><tr><td>8 January<td>Steering group chooses the crane contract<td>Gillian Marsh</tr><tr><td>13 January<td>First talk with the union at Eastmouth<td>Rob Tennant</tr><tr><td>22 January<td>Law firms move to fixed fees<td>Gillian Marsh</tr><tr><td>29 January<td>Five labour agencies leave<td>Anita Shaw</tr><tr><td>5 February<td>Depth survey at Saltreach<td>Ruth Hollis</tr><tr><td>26 March<td>Final report<td>Harlow &amp; Reed</tr></table>
<h2>How we count a saving</h2><p>A saving is the drop in yearly cost against the 2025 accounts, with prices held still. We count it only once, in the place where the invoice is paid. One-off costs are listed apart and come to £1.9 million.</p>
<h2>Who we spoke to</h2><p>{', '.join(x[0] for x in INTERVIEWS[:-1])} and {INTERVIEWS[-1][0]}. Thank you to all of them.</p>{foot(4)}</section></html>""", path)


def spend_csv(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Kind of spend", "Supplier", "Spend 2026 (GBP)", "Share of kind", "Contract ends", "Terminals"])
        ends = ["2027-03-31", "2026-12-31", "2028-06-30", "2027-09-30", "none", ""]
        for c, total in F.SPEND.items():
            left = round(total * 1e6)
            for i, (s, share) in enumerate(SUPPLIERS[c]):
                v = left if s == "Others" else round(total * 1e6 * share / 100) * 100
                left -= v
                w.writerow([c, s, v, f"{v / total / 1e4:.1f}%", "" if s == "Others" else ends[(i + len(c)) % 5], "" if s == "Others" else ["All", "Eastmouth", "Kellness, Saltreach", "Eastmouth, Kellness"][(i * 3 + len(s)) % 4]])


def dashboard(path, it):
    A = [dict(n=a[1], c=a[2], t=a[3], o=a[4], v=a[5], s=a[6], d=dt.date.fromisoformat(a[7]).strftime("%-d %b %Y")) for a in F.ACTIONS]
    body = f"""<header><div><h1>Savings dashboard</h1><p>Harbourline Ports, 22 December 2026</p></div><label>Terminal <select id="t"><option>All terminals</option>{''.join(f'<option>{x}</option>' for x in F.TERMINALS)}</select></label></header>
<section class="top"><div class="sum"><b id="k"></b><span id="k2"></span></div><div><div class="bar" id="bar"></div><div class="key" id="key"></div></div></section>
<main><section><h2>By kind of spend</h2><div id="cats"></div></section><section><h2>Next to finish</h2><table><thead><tr><th>Action<th>Owner<th class="n">Saving<th>Due<th>Status</tr></thead><tbody id="rows"></tbody></table></section></main>"""
    css = f"""select{{font:inherit;padding:7px 12px;border:1px solid #C3CAD2;border-radius:8px;margin-left:8px;background:#fff}}.top{{display:grid;grid-template-columns:250px 1fr;gap:44px;margin:30px 0 38px;align-items:end}}.sum b{{display:block;font:500 58px/1 Cambria,Caladea,serif;color:#{C['main']}}}.sum span{{color:#5B6470}}
.bar{{display:flex;gap:2px;height:52px}}.bar div{{display:flex;align-items:center;padding-left:12px;font-weight:600;color:#fff;min-width:3px;overflow:hidden;white-space:nowrap;transition:flex .25s}}.bar div:last-child{{border-radius:0 4px 4px 0}}.key{{display:flex;gap:24px;margin-top:10px;font-size:14px}}.key u{{display:inline-block;width:11px;height:11px;margin-right:7px}}
main{{display:grid;grid-template-columns:340px 1fr;gap:48px}}.row{{margin:0 0 13px}}.row span{{display:flex;justify-content:space-between}}.row i{{display:block;height:14px;margin-top:4px;border-radius:0 4px 4px 0;background:#{C['main']};transition:width .25s}}td{{vertical-align:top}}.st,td:nth-child(4),td:nth-child(2){{white-space:nowrap}}"""
    js = f"""const A={json.dumps(A)},S={json.dumps(ST)},$=i=>document.getElementById(i),mm=v=>'£'+(v/1000).toFixed(1)+'m',add=a=>a.reduce((t,x)=>t+x.v,0);
function show(){{const t=$('t').value,L=A.filter(a=>t=='All terminals'||a.t==t),all=add(L);$('k').textContent=mm(all);$('k2').textContent=t=='All terminals'?'a year found, target £12.0m':'a year at '+t+' alone';
$('bar').innerHTML=Object.keys(S).map(s=>[s,add(L.filter(a=>a.s==s))]).filter(x=>x[1]).map(([s,v])=>`<div title="${{s}}: ${{mm(v)}}" style="flex:${{v}};background:${{S[s]}};${{s=='In progress'?'color:#14304A':''}}">${{v/all>.06?mm(v):''}}</div>`).join('');
$('key').innerHTML=Object.entries(S).map(([s,c])=>`<span><u style="background:${{c}}"></u>${{s}}</span>`).join('');
const c={{}};L.forEach(a=>c[a.c]=(c[a.c]||0)+a.v);const e=Object.entries(c).sort((a,b)=>b[1]-a[1]);$('cats').innerHTML=e.map(([n,v])=>`<div class="row"><span>${{n}}<b>${{mm(v)}}</b></span><i style="width:${{v/e[0][1]*100}}%"></i></div>`).join('');
$('rows').innerHTML=L.filter(a=>a.s!='Signed off').sort((a,b)=>new Date(a.d)-new Date(b.d)).slice(0,9).map(a=>`<tr><td>${{a.n}}<td>${{a.o}}<td class="n">£${{a.v.toLocaleString("en-GB")}}k<td>${{a.d}}<td><span class="st s${{a.s=='At risk'?'A':a.s=='Agreed'?'L':'T'}}">${{a.s}}</span></tr>`).join('')}}$('t').onchange=show;show()"""
    web(path, "Savings dashboard", K, body, css, js)


def steering(path, it):
    d = Deck(K, it.title, "Harbourline steering group, 8 January 2027", it.at)
    d.cover("Steering group update", "Savings found, savings safe, and three decisions for today", "8 January 2027", art("port", K))
    s = d.slide(f"We have found £{F.FOUND:.1f} million. £{F.SURE:.1f} million of it is signed off or agreed", "Savings tracker, 22 December 2026")
    d.chart(s, "bar", F.STATUSES, [("£ million a year", [F.BY_STATUS[x] for x in F.STATUSES])], .6, 1.6, 7.6, 5.0, fmt='"£"0.0"m"', legend=False, size=17, gap=45)
    d.stat(s, 9, 1.9, 3.6, "£12.0m", "target for a full year", 38)
    d.stat(s, 9, 3.5, 3.6, f"£{F.FOUND - F.TARGET:.1f}m", "above target today", 38)
    d.stat(s, 9, 5.1, 3.6, f"£{F.BY_STATUS['At risk']:.1f}m", "at risk, in three actions", 38, C["accent"])
    s = d.slide("Three decisions we need from you today", "Cost review interim report, 18 December 2026")
    d.table(s, ["Decision", "Worth a year", "If we wait"], [["Choose Calder for all quay cranes", gbp(1450000), "The offer ends on 26 February"], ["Start talks with the union on shifts", gbp(1280000), "New shifts slip from May to September"], ["Pay for a depth survey at Saltreach", gbp(940000), "Dredging stays at today's cost for 2027"]], .7, 1.9, [5.2, 2.4, 4.3], .85, 18, right=(1,))
    d.save(path)


def energy(path, it):
    b = Book(path, K, it.at, it.title)
    ws = b.sheet("Energy", "Energy use by terminal", "Megawatt hours, January to November 2026", [14, 13, 13, 13, 13], tab=C["main"])
    mo = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November"]
    v = [[2140, 1985, 1960, 1790, 1720, 1655, 1690, 1705, 1760, 1905, 2060], [1310, 1240, 1195, 1080, 1010, 965, 980, 1000, 1045, 1160, 1265], [860, 825, 790, 720, 655, 610, 625, 640, 690, 765, 830]]
    b.head(ws, 4, ["Month"] + F.TERMINALS + ["All"], right=(1, 2, 3, 4))
    for i, n in enumerate(mo):
        b.cell(ws, 5 + i, 1, n)
        [b.cell(ws, 5 + i, 2 + j, v[j][i], "#,##0") for j in range(3)]
        b.cell(ws, 5 + i, 5, f"=SUM(C{6 + i}:E{6 + i})", "#,##0", sum(x[i] for x in v), bold=True)
    b.total(ws, 16, 1, "So far")
    [b.total(ws, 16, 2 + j, f"=SUM({'CDEF'[j]}6:{'CDEF'[j]}16)", "#,##0", sum(v[j]) if j < 3 else sum(map(sum, v))) for j in range(4)]
    ws.set_column(6, 6, 2)
    ws.insert_chart(4, 7, b.chart("line", "Megawatt hours a month", [(t, ["Energy", 5, 2 + j, 15, 2 + j]) for j, t in enumerate(F.TERMINALS)], ["Energy", 5, 1, 15, 1], (600, 330)))
    b.save()


def crane(path, it):
    d = Doc(K, "One contract for all quay cranes", "Options paper")
    d.titles("Three offers for the work that five suppliers do today", [("For", "Gillian Marsh and Steve Kerrigan"), ("From", "Sara Haddad"), ("Date", "14 December 2026")])
    d.box("What we suggest", f"Choose **Calder Crane Services**. They are not the cheapest, but they keep an engineer on site at night. The saving is {gbp(1450000)} a year.")
    d.table(["", "Calder", "Portway", "Stanhope"], [["Price a year", "£5.35 million", "£5.10 million", "£5.62 million"], ["Saving a year", "£1.45 million", "£1.70 million", "£1.18 million"], ["Engineer on site at night", "Yes", "No", "Yes"],
            ["Promised time to fix", "3 hours", "8 hours", "4 hours"], ["Shares spare parts between terminals", "Yes", "Yes", "No"], ["Length", "4 years", "3 years", "5 years"]], [5.7, 3.5, 3.5, 3.5], right=(1, 2, 3), bold_first=True)
    d.h1("Why not the cheapest")
    d.p("One hour of a stopped crane costs about £4,200 in delayed ships. Portway promise a repair in eight hours, Calder in three. With 22 stops a year, the slower offer costs £462,000 more than it looks.")
    d.h1("What to settle before signing")
    d.bullets(["A cap of 3% on yearly price rises.", "Our right to leave after two years with six months' notice.", "A shared list of spare parts by the end of March."])
    d.save(path, it.at)


def letter(path, it):
    d = Doc(K, "Letter to suppliers", "Draft for Anita Shaw", footer="Harbourline Ports, supplier letter")
    d.p("[Supplier name]\n[Address]", "4 January 2027")
    d.h1("How we will buy from you in 2027")
    d.p("Dear supplier,", "Today our three terminals each have their own contracts, often with the same companies. From 1 April 2027 we will have one contract for each kind of work. We would like you to be part of it.")
    d.h2("What we need from you by 22 January")
    d.bullets(["A list of the work you do for us, by terminal.", "Your current prices, and when they were last changed.", "One name we can call."])
    d.h2("What happens then")
    d.table(["Date", "Step"], [["22 January", "You send us the list"], ["5 February", "We send the new contract to everyone"], ["5 March", "You send your offer"], ["26 March", "We tell you our choice"]], [4, 12.2])
    d.p("Nothing changes for work that is already ordered. Please call me if anything is unclear.", "Yours sincerely,", "**Anita Shaw**\nHead of Procurement, Harbourline Ports")
    d.save(path, it.at)


def weekly(week, new, total, risk):
    return f"""# Weekly savings summary

**Week ending {week}**

{new[0]}

| Status | Saving a year |
|---|---|
{total}

## What changed

{chr(10).join('- ' + x for x in new[1:])}

## Needs attention

{chr(10).join('- ' + x for x in risk)}
"""


def interviews_csv(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Name", "Job", "Terminal", "Date", "Minutes", "Interviewer", "Notes written"])
        for i, x in enumerate(INTERVIEWS):
            w.writerow(x + [[45, 60, 40, 35, 50, 40, 55, 30, 45, 50, 40][i], ["Sara Haddad", "Priya Nair"][i % 2], "Yes"])




now = "\n".join(f"| {s} | £{F.BY_STATUS[s]:.2f} million |" for s in F.STATUSES) + f"\n| **All** | **£{F.FOUND:.2f} million** |"
FILES = [
    Item("Interview list.csv", "2026-12-04 10:15", "Eleven people at Harbourline, with dates", interviews_csv),
    Item("Energy use by terminal.xlsx", "2026-12-08 14:35", "Megawatt hours a month at three terminals", energy),
    Item("Supplier spend by category.csv", "2026-12-09 17:20", "£148.6 million of spend by supplier", spend_csv, 1),
    Item("Weekly savings summary 11 December.md", "2026-12-11 16:04", "What changed in the week to 11 December", lambda p, it: md(p, weekly("11 December 2026", [
        "We fixed the power price for three years. That is the largest saving signed so far.", "**Power price for 2027 to 2029** signed off, £1.12 million", "**Tyres and lubricants** signed off last Friday, £0.34 million", "One new action: let the north warehouse at Kellness, £0.36 million"],
        "| Signed off | £2.64 million |\n| Agreed | £3.90 million |\n| In progress | £4.72 million |\n| At risk | £1.22 million |\n| **All** | **£12.48 million** |", ["Dredging at Saltreach needs a depth survey before anyone will sign"]))),
    Item("Crane contract options.docx", "2026-12-14 11:48", "Three offers compared, with a suggestion", crane),
    Item("Interview notes.docx", "2026-12-17 17:35", "What eleven people told us", notes, 2),
    Item("Cost review interim report.pdf", "2026-12-18 13:05", "Four pages for the steering group", report, 3),
    Item("Weekly savings summary 18 December.md", "2026-12-18 16:03", "What changed in the week to 18 December", lambda p, it: md(p, weekly("18 December 2026", [
        f"We are at £{F.FOUND:.1f} million, £{F.FOUND - F.TARGET:.1f} million above target. £{F.SURE:.1f} million is signed off or agreed.", "**Empty office at Saltreach** closed and signed off, £0.52 million", "**One cleaning contract** signed off, £0.18 million", "**Cameras in place of night patrols** moved to at risk, £0.27 million"],
        now, ["The Calder crane offer ends on 26 February and needs a decision on 8 January", "The harbour authority has not answered about the pilot boat"]))),
    Item("Savings by kind of spend.png", "2026-12-18 11:22", "Where the £12.5 million comes from", lambda p, it: bars(*zip(*sorted(F.BY_CAT.items(), key=lambda t: -t[1])), C["main"], 7, 4.4, "£{:.1f}m", "Maintenance and labour save the most", "Saving a year by kind of spend", p, size=12.5)),
    Item("Letter to suppliers.docx", "2026-12-21 10:26", "Tells suppliers how buying changes in 2027", letter),
    Item("Savings tracker.xlsx", "2026-12-22 17:12", "22 actions worth £12.5 million a year", tracker, 2),
    Item("Savings dashboard.html", "2026-12-22 17:30", "Savings by status, kind and terminal", dashboard, 1),
    Item("Steering group update.pptx", "2026-12-22 18:20", "Three slides for 8 January", steering, 3),
    Item("Steering group meetings.ics", "2026-12-07 12:00", "Three steering group meetings", lambda p, it: ics(p, [
        ("Harbourline steering group", "2027-01-08 10:00", 60, "Harbourline head office, Eastmouth", "Crane contract, union talks, depth survey."), ("Harbourline steering group", "2027-02-05 10:00", 60, "Video call", "New supplier contract goes out today."), ("Harbourline final report", "2027-03-26 10:00", 90, "Harbourline head office, Eastmouth", "Final report and handover.")])),
    Item("Steering group papers.zip", "2026-12-22 18:31", "Report, tracker and slides for 8 January", lambda p, it: make_zip(p, ["Cost review interim report.pdf", "Savings tracker.xlsx", "Steering group update.pptx", "Crane contract options.docx"], it.at)),
]
