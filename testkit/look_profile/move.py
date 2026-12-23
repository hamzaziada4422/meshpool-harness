"""Office move: Harlow & Reed goes from Farringdon to Aldgate, 19 to 22 March 2027."""
import csv
import json

from . import facts as F
from .kit import GREY, LOOK, Book, Deck, Doc, art, html_pdf, page_png, plot, save_plot
from .parts import Item, ics, md, web

K = "move"
C = LOOK[K]
gbp = F.gbp
TEAMS = {"Clients": 16, "Research": 8, "Partners": 5, "Office": 5, "Free to book": 6}
TONE = {"Clients": "#D9A48F", "Research": "#8DBFC3", "Partners": "#A5482F", "Office": "#E3C98F", "Free to book": "#F0EDEA"}
LEFT = F.BUDGET_ALL - F.COMMITTED


def memo(path, it):
    d = Doc(K, "We are moving to Aldgate", "Memo to everyone", by="Marcus Webb")
    d.titles("New office from Monday 22 March 2027", [("To", "Everyone at Harlow & Reed"), ("From", "Sara Haddad and Marcus Webb"), ("Date", "16 December 2026")])
    d.p("After nine years we are leaving Farringdon. From **Monday 22 March 2027** we work at **Mitre Yard, 14 Leman Row, Aldgate**. "
        "The new office is on one floor, has daylight on three sides, and has four meeting rooms in place of two.")
    d.box("What you need to do", ["Pack your desk by **Thursday 18 March at 17:00**. Take your laptop home. Work from home on Friday 19 March."])
    d.h1("What changes")
    d.table(["", "Farringdon today", "Aldgate from March"], [["Desks", "38, all fixed", "40, of which 6 are free to book"], ["Meeting rooms", "2", "4, all with a screen"], ["Phone booths", "None", "3"],
            ["Bike places", "6", "18, with showers"], ["Nearest stations", "Farringdon, 4 minutes", "Aldgate East, 3 minutes. Tower Hill, 9 minutes"]], [3.6, 5.2, 7.4], bold_first=True)
    d.h1("The move weekend")
    d.table(["When", "What happens"], [["Thursday 18 March, 17:00", "Desks packed. One crate each, with your name on it"], ["Friday 19 March", "Everyone works from home. Movers load from 08:00"],
            ["Saturday 20 March", "Desks and screens are set up in Aldgate"], ["Sunday 21 March", "We test the network, phones and doors"], ["Monday 22 March, 08:30", "Doors open. Breakfast in the kitchen"]], [5.0, 11.2])
    d.h1("What it costs")
    d.p(f"The budget is {gbp(F.BUDGET_ALL)}, which includes {gbp(17500)} kept back for surprises. Rent stays about the same, because we pay less for each square metre.")
    d.page()
    d.h1("The new floor")
    d.p("Clients and research teams sit in the middle. Rooms are at the edges, so every one has daylight. The three phone booths are next to reception.")
    d.picture(plan_png(), "Mitre Yard, third floor, 28 by 15 metres")
    d.h1("Choose where you sit")
    d.p("Marcus will send a link to the seating page on 11 January. Tell him before then if you need a desk that goes up and down, a quiet corner, or step-free access.")
    d.p("Questions? Speak to Marcus, or read Questions and answers in the project folder.")
    d.save(path, it.at)


def budget(path, it):
    b = Book(path, K, it.at, it.title, "Marcus Webb")
    ws = b.sheet("Budget", "Move budget", "Pounds, without VAT. Updated 21 December 2026.", [24, 32, 12, 13, 12, 22, 34], tab=C["main"])
    b.head(ws, 4, ["Group", "What", "Budget", "Ordered", "Left", "Supplier", "Note"], right=(2, 3, 4))
    last = None
    for i, (g, w, bu, co, su, no) in enumerate(F.BUDGET):
        r = 5 + i
        b.cell(ws, r, 1, g if g != last else "", bold=True, font_color="#" + C["main"])
        last = g
        b.cell(ws, r, 2, w), b.cell(ws, r, 3, bu, "£#,##0"), b.cell(ws, r, 4, co, '£#,##0;-£#,##0;"none yet"', **({"font_color": "#" + GREY} if not co else {}))
        b.cell(ws, r, 5, f"=D{r + 1}-E{r + 1}", "£#,##0;[Red]-£#,##0", bu - co), b.cell(ws, r, 6, su), b.cell(ws, r, 7, no, font_color="#" + GREY)
    n = 5 + len(F.BUDGET)
    for j, (v, x) in enumerate([("Total", None), ("", None), (f"=SUM(D6:D{n})", F.BUDGET_ALL), (f"=SUM(E6:E{n})", F.COMMITTED), (f"=SUM(F6:F{n})", LEFT), ("", None), ("", None)]):
        b.total(ws, n, 1 + j, v, "£#,##0" if x else None, x)
    ws.freeze_panes(5, 0)
    groups = list(dict.fromkeys(x[0] for x in F.BUDGET))
    # A small table under the budget feeds the chart, in plain sight.
    s = b.sheet("By group", "Budget by group", "Added up from the Budget sheet", [26, 14, 14, 14], tab=C["accent"])
    b.head(s, 4, ["Group", "Budget", "Ordered", "Share ordered"], right=(1, 2, 3))
    first = {g: 6 + min(i for i, x in enumerate(F.BUDGET) if x[0] == g) for g in groups}
    for i, g in enumerate(groups):
        k = sum(x[0] == g for x in F.BUDGET)
        bu, co = sum(x[2] for x in F.BUDGET if x[0] == g), sum(x[3] for x in F.BUDGET if x[0] == g)
        a, z = first[g], first[g] + k - 1
        b.cell(s, 5 + i, 1, g), b.cell(s, 5 + i, 2, f"=SUM(Budget!D{a}:D{z})", "£#,##0", bu), b.cell(s, 5 + i, 3, f"=SUM(Budget!E{a}:E{z})", "£#,##0", co), b.cell(s, 5 + i, 4, f"=D{6 + i}/C{6 + i}", "0%", co / bu)
    b.total(s, 11, 1, "Total"), b.total(s, 11, 2, "=SUM(C6:C11)", "£#,##0", F.BUDGET_ALL), b.total(s, 11, 3, "=SUM(D6:D11)", "£#,##0", F.COMMITTED), b.total(s, 11, 4, "=D12/C12", "0%", F.COMMITTED / F.BUDGET_ALL)
    c = lambda size: b.chart("bar", "Budget and what is ordered so far", [("Budget", ["By group", 5, 2, 10, 2]), ("Ordered", ["By group", 5, 3, 10, 3])], ["By group", 5, 1, 10, 1], size, colors=[C["soft"], C["main"]], axis_fmt="£#,##0", gap=50)
    ws.insert_chart(n + 2, 1, c((1076, 290)))
    s.insert_chart(13, 1, c((520, 320)))
    b.save()


def checklist(path, it):
    d = Doc(K, "Moving day checklist", "Friday 19 to Monday 22 March 2027", by="Marcus Webb")
    d.titles("Marcus Webb leads. Call him first: 020 7946 0182", None)
    d.box("If something goes wrong", "Lift stops: call the building desk on 020 7946 0119. Something breaks: take a photo and tell Pellam the same day, or the insurance does not pay.")
    d.h1("Friday 19 March, Farringdon")
    d.tick([("07:30", "Open the loading bay and turn off the alarm", "Marcus Webb"), ("08:00", "Movers arrive. Check there are two lorries and six people", "Marcus Webb"), ("08:15", "Hand over the crate list: 40 desks, 62 crates", "Sara Haddad"),
            ("10:00", "Take down the meeting room screens. Label each cable", "Northlight Networks"), ("13:00", "First lorry leaves. Count the crates out", "Daniel Okafor"), ("16:30", "Walk every room with the landlord. Take photos", "Marcus Webb"), ("17:00", "Hand back 38 door cards and 4 keys", "Marcus Webb")])
    d.h1("Saturday 20 March, Aldgate")
    d.tick([("08:00", "Cover the lift and the corridor floor", "Pellam Removals"), ("09:00", "Desks go in first, window side to door side", "Daniel Okafor"), ("12:00", "Lunch for 14 people", "Priya Nair"), ("15:00", "Put each crate at its desk, using the seating plan", "Sara Haddad")])
    d.h1("Sunday 21 March, Aldgate")
    d.tick([("10:00", "Test wifi at every desk and in every room", "Northlight Networks"), ("11:30", "Call a mobile from each phone booth", "Priya Nair"), ("12:00", "Try all door cards. Order missing ones", "Marcus Webb"), ("14:00", "Put up signs and door names", "Kite Signs")])
    d.h1("Monday 22 March, Aldgate")
    d.tick([("07:45", "Coffee on, breakfast out", "Priya Nair"), ("08:30", "Doors open. Two people greet at reception", "Sara Haddad"), ("10:00", "Short tour, every half hour", "Marcus Webb"), ("16:00", "Collect empty crates by the lift", "Everyone")])
    d.save(path, it.at)


# ---- the floor, drawn once and used in the PDF, the desk page and the welcome guide. 1 unit = 5 cm, so 560 x 300 is 28 x 15 metres.
ROOMS = {
    "A": [(0, 0, 100, 90, "Tower room", 10), (100, 0, 80, 90, "Mint room", 6), (460, 0, 100, 80, "Kitchen", 0), (460, 200, 100, 100, "Royal room", 12), (380, 230, 80, 70, "Garden room", 4), (0, 210, 110, 90, "Reception", 0), (0, 128, 34, 26, "", -1), (0, 154, 34, 26, "", -1), (0, 180, 34, 30, "", -1)],
    "B": [(190, 100, 90, 100, "Tower room", 10), (280, 100, 70, 50, "Mint room", 6), (280, 150, 70, 50, "Garden room", 4), (0, 0, 110, 90, "Kitchen", 0), (460, 190, 100, 110, "Royal room", 12), (0, 210, 110, 90, "Reception", 0), (0, 128, 34, 26, "", -1), (0, 154, 34, 26, "", -1), (0, 180, 34, 30, "", -1)]}
BANKS = {"A": [(206, 34, 5, "Clients"), (206, 104, 5, "Clients"), (206, 174, 3, "Free to book"), (76, 122, 4, "Office"), (320, 174, 0, ""), (206, 238, 5, "Research"), (400, 104, 2, "Partners"), (330, 174, 2, "Partners")],
         "B": [(136, 28, 6, "Clients"), (330, 28, 6, "Clients"), (136, 238, 5, "Research"), (330, 238, 4, "Research"), (60, 122, 4, "Office"), (384, 118, 3, "Partners"), (478, 118, 2, "Free to book")]}


def desks():
    """40 desks of option A with a team each: (number, x, y, team). Banks of two rows, back to back."""
    out, order = [], []
    spots = []
    for bx, by, n in ((204, 22, 8), (204, 98, 8), (128, 226, 8)):
        spots += [(bx + i * 30, by + r * 18, r) for i in range(n) for r in (0, 1)]
    spots = spots[:16] + spots[16:32] + spots[32:40]
    team = ["Clients"] * 16 + ["Research"] * 6 + ["Partners"] * 5 + ["Office"] * 5 + ["Research"] * 2 + ["Free to book"] * 6
    team = ["Clients"] * 16 + ["Research"] * 8 + ["Partners"] * 5 + ["Office"] * 3 + ["Office"] * 2 + ["Free to book"] * 6
    for i, ((x, y, r), t) in enumerate(zip(spots, team)):
        out.append((i + 1, x, y, r, t))
    return out


def plan(option="A", names=True, w=560, ids=False):
    """The floor as SVG. Option A keeps rooms at the edges, option B puts them in the middle."""
    ink = "#" + C["ink"]
    o = [f'<svg viewBox="-3 -3 566 306" xmlns="http://www.w3.org/2000/svg" font-family="Carlito,Calibri,sans-serif"><rect x="0" y="0" width="560" height="300" fill="#fff"/>']
    for x, y, rw, rh, name, seats in ROOMS[option]:
        fill = "#EDF4F4" if seats > 0 else "#FBF6EC" if name in ("Kitchen", "Reception") else "#F3F1EF"
        o.append(f'<rect x="{x}" y="{y}" width="{rw}" height="{rh}" fill="{fill}" stroke="{ink}" stroke-width="2"/>')
        cx, cy = x + rw / 2, y + rh / 2
        if seats > 0:
            tw, th = (rw * .5, 15) if rw >= rh * .95 else (18, rh * .46)
            ty = cy + (10 if rh > 60 else 9)
            th = 11 if rh <= 60 else th
            tw = min(tw, rw - 26)
            per = seats // 2 - (1 if seats > 6 else 0)
            tall = th > tw
            if tall:
                th = rh - 48
                ty = y + 34 + th / 2
            for k in range(seats // 2 if tall else per):
                if tall:
                    sy = ty - th / 2 + th * (k + .5) / (seats // 2)
                    o.append(f'<circle cx="{cx - tw / 2 - 5:.1f}" cy="{sy:.1f}" r="3.1" fill="#8DBFC3"/><circle cx="{cx + tw / 2 + 5:.1f}" cy="{sy:.1f}" r="3.1" fill="#8DBFC3"/>')
                    continue
                sx = cx - tw / 2 + tw * (k + .5) / per
                o.append(f'<circle cx="{sx:.1f}" cy="{ty - th / 2 - 5:.1f}" r="3.1" fill="#8DBFC3"/><circle cx="{sx:.1f}" cy="{ty + th / 2 + 5:.1f}" r="3.1" fill="#8DBFC3"/>')
            if seats > 6 and not tall:
                o.append(f'<circle cx="{cx - tw / 2 - 5:.1f}" cy="{ty}" r="3.1" fill="#8DBFC3"/><circle cx="{cx + tw / 2 + 5:.1f}" cy="{ty}" r="3.1" fill="#8DBFC3"/>')
            o.append(f'<rect x="{cx - tw / 2:.1f}" y="{ty - th / 2:.1f}" width="{tw:.1f}" height="{th:.1f}" rx="3" fill="#fff" stroke="#2F7F86" stroke-width="1"/>')
        elif name == "Kitchen":
            o.append(f'<rect x="{x + 5}" y="{y + 5}" width="{rw - 10}" height="12" fill="#E3C98F"/>' + "".join(f'<circle cx="{x + rw * f:.0f}" cy="{y + rh - 20}" r="8" fill="#fff" stroke="#B9A06A"/>' for f in (.25, .5, .75)))
        elif name == "Reception":
            o.append(f'<path d="M{x + 30} {y + rh - 16} h44 v-18" stroke="#B9A06A" stroke-width="7" fill="none"/><rect x="{x + rw - 34}" y="{y + 12}" width="24" height="10" rx="4" fill="#E3C98F"/>')
        elif seats < 0:
            o.append(f'<circle cx="{cx}" cy="{cy}" r="4" fill="#C9BFB8"/><rect x="{cx - 9}" y="{cy + 5}" width="18" height="4" fill="#C9BFB8"/>')
        if names and name:
            ly = y + (16 if rh > 60 else 13) if name != "Kitchen" else cy + 1
            ly = cy if name == "Reception" else ly
            o.append(f'<text x="{cx}" y="{ly}" text-anchor="middle" font-size="10.5" font-weight="700" fill="{ink}">{name}</text>')
            if seats > 0 and rh > 60:
                o.append(f'<text x="{cx}" y="{ly + 10}" text-anchor="middle" font-size="8.5" fill="#{GREY}">seats {seats}</text>')
        dx, dy = (x + rw, y + rh * .62) if x < 200 and option == "A" or x == 0 else (x, y + rh * .62)
        if seats and name:
            o.append(f'<path d="M{dx} {dy} v18" stroke="{"#fff"}" stroke-width="3"/>')
    pts = desks() if option == "A" else None
    if option == "B":
        base = [(130, 22, 9), (130, 236, 9), (400, 108, 2)]
        sp = [(bx + i * 30, by + r * 18, r) for bx, by, n in base for i in range(n) for r in (0, 1)]
        t = ["Clients"] * 16 + ["Free to book"] * 2 + ["Research"] * 8 + ["Partners"] * 5 + ["Office"] * 5 + ["Free to book"] * 4
        pts = [(i + 1, x, y, r, a) for i, ((x, y, r), a) in enumerate(zip(sp, t))]
    for n, x, y, r, t in pts:
        g = f' class="desk" data-n="{n}" data-t="{t}" tabindex="0" role="button" aria-label="Desk {n}, {t}"' if ids else ""
        o.append(f'<g{g}><circle cx="{x + 13}" cy="{y - 6 if r == 0 else y + 22}" r="4.2" fill="#C9BFB8"/><rect x="{x}" y="{y}" width="26" height="16" rx="1.5" fill="{TONE[t]}" stroke="#8C7A73" stroke-width=".7"/>'
                 + (f'<text x="{x + 13}" y="{y + 11}" text-anchor="middle" font-size="7.5" fill="{"#fff" if t == "Partners" else ink}">{n}</text>' if ids else "") + "</g>")
    o.append(f'<path d="M0 0H560V300H0Z" fill="none" stroke="{ink}" stroke-width="5"/>')
    for a in range(20, 540, 58):
        o.append(f'<path d="M{a} 0h40" stroke="#BFDDE0" stroke-width="3"/>' + (f'<path d="M{a} 300h40" stroke="#BFDDE0" stroke-width="3"/>' if a > 110 else ""))
    for a in range(16, 280, 48):
        o.append(f'<path d="M560 {a}v32" stroke="#BFDDE0" stroke-width="3"/>')
    o.append(f'<path d="M42 300h26" stroke="#fff" stroke-width="6"/><path d="M42 300v-24a24 24 0 0 1 26 24" fill="none" stroke="{ink}" stroke-width="1"/>')
    return "".join(o) + "</svg>"


def legend():
    return "".join(f'<span><u style="background:{TONE[t]}"></u>{t}, {n}</span>' for t, n in TEAMS.items())


PDF_CSS = f"""*{{box-sizing:border-box}}@page{{size:297mm 210mm;margin:0}}body{{margin:0;font:11.5pt/1.45 Carlito,Calibri,sans-serif;color:#22272E}}section{{width:297mm;height:209.8mm;position:relative;padding:13mm 16mm;break-after:page;overflow:hidden}}
h1{{font:400 24pt/1.1 Caladea,Cambria,serif;color:#{C['ink']};margin:0}}.s{{color:#{GREY};margin:1.5mm 0 8mm;font-size:13pt}}.g{{display:grid;grid-template-columns:211mm 1fr;gap:9mm}}.g svg{{display:block;width:100%}}.lg{{display:flex;gap:7mm;margin-top:3mm;font-size:10.5pt}}.lg u{{display:inline-block;width:3.4mm;height:3.4mm;margin-right:2mm;border:.2mm solid #8C7A73;vertical-align:-.4mm}}
.f b{{display:block;font:400 25pt/1.1 Caladea,serif;color:#{C['main']}}}.f div{{border-top:.3mm solid #D5C8C1;padding:2.6mm 0 3mm;color:#{GREY}}}.f p{{margin:2mm 0 0}}footer{{position:absolute;left:16mm;right:16mm;bottom:8mm;display:flex;justify-content:space-between;color:#{GREY};font-size:9.5pt}}
table{{border-collapse:collapse;width:100%;font-size:13pt}}th{{background:#{C['ink']};color:#fff;text-align:left;padding:3mm 4mm}}td{{padding:3mm 4mm;border-bottom:.25mm solid #DDD3CD}}td:first-child{{font-weight:700}}.box{{background:#{C['pale']};padding:5mm 7mm;margin-top:8mm;font-size:13.5pt}}"""


def plan_png():
    import io
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        page_png(f"<style>*{{margin:0}}svg{{display:block;width:1000px}}</style>{plan('A')}", Path(t) / "p.png", 1000, 541, 1.6)
        return io.BytesIO((Path(t) / "p.png").read_bytes())


def floor_pdf(path, it):
    foot = lambda n: f'<footer><span>Harlow &amp; Reed, office move. Drawings to scale: the floor is 28 by 15 metres.</span><span>{n}</span></footer>'
    fact = lambda a: "".join(f"<div><b>{n}</b>{t}</div>" for n, t in a)
    html_pdf(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Floor plan options</title><style>{PDF_CSS}</style>
<section><h1>Option A: rooms at the edges</h1><p class="s">Mitre Yard, third floor, Aldgate</p><div class="g"><div>{plan('A')}<div class="lg">{legend()}</div></div><div class="f">{fact([('40', 'desks, all within 6 metres of a window'), ('4', 'meeting rooms, 32 seats in all'), ('£36,800', 'to build the rooms'), ('5 weeks', 'of building work')])}<p>Quiet in the middle, because people walk around the outside.</p></div></div>{foot(1)}</section>
<section><h1>Option B: rooms in the middle</h1><p class="s">Mitre Yard, third floor, Aldgate</p><div class="g"><div>{plan('B')}<div class="lg">{legend()}</div></div><div class="f">{fact([('40', 'desks, in two long rows'), ('4', 'meeting rooms, three without daylight'), ('£44,200', 'to build the rooms'), ('7 weeks', 'of building work')])}<p>Rooms are close to everyone, but voices carry into both rows.</p></div></div>{foot(2)}</section>
<section><h1>We suggest option A</h1><p class="s">It costs less, is ready sooner, and gives every room daylight</p><table><tr><th><th>Option A<th>Option B</tr><tr><td>Cost of the rooms<td>£36,800<td>£44,200</tr><tr><td>Building work<td>5 weeks, ready on 5 March<td>7 weeks, ready on 19 March</tr><tr><td>Rooms with daylight<td>3 of 4<td>1 of 4</tr><tr><td>Longest walk to a room<td>19 metres<td>11 metres</tr><tr><td>Noise at desks<td>Low<td>Medium</tr><tr><td>Easy to change later<td>Yes, walls stand on the raised floor<td>No, air ducts run inside the walls</tr></table>
<div class="box"><b>Decision by 8 January.</b> Brightwell need nine weeks between our yes and the move. After that date option B is no longer possible.</div>{foot(3)}</section></html>""".replace("3 of 4", "4 of 4"), path, landscape=True)


def desk_page(path, it):
    who = {1: "Priya", 2: "Daniel", 3: "Lina", 4: "Tom", 5: "Aisha", 7: "Jonas", 8: "Mei", 10: "Oliver", 11: "Sofia", 13: "Ravi", 17: "Hannah", 18: "Yusuf", 20: "Clara", 25: "Ellen", 26: "Tom A.", 30: "Marcus", 31: "Beth"}
    body = f"""<header><div><h1>Choose your desk</h1><p>Aldgate office, third floor. Your choice is kept until 5 February.</p></div><div class="who"><label for="n">Your name</label><input id="n" value="Sara" maxlength="14"></div></header>
<div class="plan" id="plan">{plan('A', ids=True)}</div><div class="foot"><div class="lg">{legend()}</div><div class="you" id="you" aria-live="polite">Pick a desk to begin.</div></div>"""
    css = f""".who label{{color:#5B6470;margin-right:10px}}input{{font:inherit;padding:8px 12px;border:1px solid #C3CAD2;border-radius:8px;width:170px}}.plan{{margin:22px -12px 10px}}.plan svg{{display:block;width:100%}}.desk{{cursor:pointer}}.desk:hover rect{{stroke:#{C['ink']};stroke-width:1.8}}.desk:focus{{outline:none}}.desk:focus-visible rect{{stroke:#2F7F86;stroke-width:2.4}}.desk.taken{{cursor:default}}.desk.taken circle{{fill:#{C['ink']}}}.desk.mine rect{{fill:#2F7F86;stroke:#1D5A60}}.desk.mine circle{{fill:#2F7F86}}.desk.mine text{{fill:#fff;font-weight:700}}
.foot{{display:flex;justify-content:space-between;align-items:center}}.lg{{display:flex;gap:22px}}.lg u{{display:inline-block;width:14px;height:14px;margin-right:7px;border:1px solid #8C7A73;vertical-align:-2px}}.you{{font-size:18px;color:#1D5A60;font-weight:600}}"""
    js = f"""const taken={json.dumps(who)},D=[...document.querySelectorAll('.desk')],K='desk',you=document.getElementById('you'),N=document.getElementById('n');let mine=12;try{{mine=+localStorage.getItem(K)||12}}catch(e){{}}
D.forEach(d=>{{const n=+d.dataset.n;if(taken[n]){{d.classList.add('taken');d.setAttribute('aria-label',`Desk ${{n}}, taken by ${{taken[n]}}`)}}const t=document.createElementNS('http://www.w3.org/2000/svg','title');t.textContent=taken[n]?taken[n]+' sits here':'Desk '+n+' is free';d.prepend(t);
const go=()=>{{if(taken[n])return;mine=n;try{{localStorage.setItem(K,n)}}catch(e){{}}draw()}};d.onclick=go;d.onkeydown=e=>{{if(e.key=='Enter'||e.key==' '){{e.preventDefault();go()}}}}}});
function draw(){{D.forEach(d=>d.classList.toggle('mine',+d.dataset.n==mine));const d=D.find(x=>+x.dataset.n==mine);you.textContent=`${{N.value||'You'}}, desk ${{mine}} is yours. ${{D.length-Object.keys(taken).length-1}} desks are still free.`}}N.oninput=draw;draw()"""
    web(path, "Choose your desk", K, body, css, js)


def quotes(path, it):
    b = Book(path, K, it.at, it.title, "Marcus Webb")
    ws = b.sheet("Quotes", "Removals quotes", "Pounds, without VAT, for one weekend. Three firms visited between 7 and 10 December.", [34, 18, 18, 18], tab=C["main"])
    rows = [("Lorries and people", 5400, 6100, 4900), ("Packing the kitchen and store", 850, 900, 1100), ("Taking desks apart and putting them up", 1650, 1850, 2400), ("Insurance", 450, 380, 620), ("Weekend rate", 600, 1200, 0)]
    b.head(ws, 4, ["", "Pellam Removals", "Crossway Moves", "Citylift"], right=(1, 2, 3))
    for i, r in enumerate(rows):
        b.cell(ws, 5 + i, 1, r[0]), [b.cell(ws, 5 + i, 2 + j, v, '£#,##0;-£#,##0;"included"') for j, v in enumerate(r[1:])]
    b.total(ws, 10, 1, "Total"), [b.total(ws, 10, 2 + j, f"=SUM({'CDE'[j]}6:{'CDE'[j]}10)", "£#,##0", sum(r[1 + j] for r in rows)) for j in range(3)]
    for i, r in enumerate([("People on the day", "6", "8", "5"), ("Done by", "Saturday 18:00", "Saturday 16:00", "Sunday 13:00"), ("Can store crates", "Yes", "Yes", "No"), ("Two firms who used them said", "Very good", "Good", "Late once")]):
        b.cell(ws, 11 + i, 1, r[0]), [b.cell(ws, 11 + i, 2 + j, v, align="right") for j, v in enumerate(r[1:])]
    ws.merge_range(16, 1, 16, 4, "We chose Pellam on 11 December: the lowest total, and they can store crates until April.", b.f(bold=True, font_color="#" + C["main"]))
    ws.print_area(0, 0, 17, 4)
    b.save()


def timeline(path, it):
    import datetime as dt
    fig, ax = plot(7, 4.4)
    rows = [("Choose the floor plan", "2026-12-14", "2027-01-08"), ("Build meeting rooms", "2027-01-29", "2027-03-05"), ("Cables and internet", "2027-02-08", "2027-03-01"), ("Choose desks", "2027-01-11", "2027-02-05"), ("Furniture arrives", "2027-03-08", "2027-03-16"), ("Pack and move", "2027-03-15", "2027-03-21"), ("Put Farringdon back", "2027-03-22", "2027-04-16")]
    d = lambda s: dt.date.fromisoformat(s).toordinal()
    for i, (n, a, z) in enumerate(rows):
        ax.barh(-i, d(z) - d(a), left=d(a), height=.5, color="#" + (C["main"] if n == "Pack and move" else C["soft"]))
        ax.text(d("2026-12-10") - 2, -i, n, ha="right", va="center", fontsize=12.5)
    x = d("2027-03-22")
    ax.plot([x, x], [.6, -6.5], color="#" + C["ink"], lw=1.4)
    ax.text(x + 1.5, .75, "First day, 22 March", ha="center", fontsize=12, fontweight="bold", color="#" + C["ink"], bbox=dict(fc="white", ec="none", pad=2))
    months = ["2027-01-01", "2027-02-01", "2027-03-01", "2027-04-01"]
    ax.set_xticks([d(q) for q in months], ["January", "February", "March", "April"], ha="left", fontsize=12)
    ax.grid(axis="x", color="#E7EAEE")
    ax.set_yticks([]), ax.set_xlim(d("2026-12-10"), d("2027-04-20")), ax.set_ylim(-6.6, 1.3)
    ax.spines["bottom"].set_visible(False)
    fig.subplots_adjust(left=.265, right=.98, top=.87, bottom=.08)
    fig.text(.02, .97, "Fourteen weeks to the first day", fontsize=17, fontweight="bold", va="top")
    save_plot(fig, path)


QA = """# Questions and answers

Collected by Marcus. Last changed 22 December.

## Getting there

**Is it step-free?** Yes. There is a lift from the street, and the nearest step-free station is Tower Hill.

**Where do I put my bike?** In the basement, 18 places. Showers are next to it.

## The office

**Do I keep my own desk?** Yes, if you come in three days a week or more. Six desks are free to book by the day.

**Can I bring my chair?** Yes. Put your name on it by 12 March.

**Will there be a quiet room?** The Garden room is kept free for quiet work before 11:00.

## The move

| Day | Where do I work? |
|---|---|
| Thursday 18 March | Farringdon, pack by 17:00 |
| Friday 19 March | Home |
| Monday 22 March | Aldgate, from 08:30 |

## Still open

- [ ] Can we keep the Farringdon phone number?
- [ ] Who waters the plants that weekend?
- [x] Will the coffee machine come with us? Yes.
"""


# One name for each desk that is not free to book. The desk page shows the people who have picked so far.
NAMES = ["Priya Nair", "Daniel Okafor", "Lina Qasim", "Tom Reeve", "Aisha Khan", "Ben Marsden", "Jonas Weil", "Mei Tan", "Kate Lowry", "Oliver Grant", "Sofia Marin", "Sara Haddad", "Ravi Menon",
         "Isla Boyd", "Karim Aziz", "Ruth Ellery", "Hannah Voss", "Yusuf Demir", "Petra Lang", "Clara Bone", "Sam Whitlock", "Noor Rahman", "Ivan Petrov", "Grace Udo", "Ellen Brandt", "Tom Ashdown",
         "Helen Reed", "James Harlow", "Miriam Stone", "Marcus Webb", "Beth Collier", "Dev Anand", "Lucy Penn", "Omar Said"]


def seating(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Desk", "Team", "Name", "Days in office", "Desk that goes up and down", "Side"])
        for n, x, y, r, t in desks():
            nm = NAMES[n - 1] if n <= len(NAMES) else ""
            w.writerow([n, t, nm, [4, 3, 5, 3, 2][n % 5] if nm else "", "Yes" if n in (3, 8, 13) else "No", "Window" if y < 60 or y > 220 else "Middle"])


def guide(path, it):
    html_pdf(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Welcome to Aldgate</title><style>@page{{size:210mm 297mm;margin:0}}*{{box-sizing:border-box}}body{{margin:0;font:12pt/1.45 Carlito,Calibri,sans-serif;color:#22272E}}.top{{background:#{C['main']};color:#fff;padding:20mm 20mm 16mm}}.top b{{font:700 14pt Caladea,serif}}h1{{font:400 40pt/1.05 Caladea,serif;margin:22mm 0 3mm}}.top p{{margin:0;font-size:15pt}}
.in{{padding:11mm 20mm}}svg{{width:100%;display:block;margin-bottom:9mm}}.g{{display:grid;grid-template-columns:1fr 1fr;gap:5mm 12mm}}h2{{font:700 14pt Caladea,serif;color:#{C['ink']};margin:0 0 1mm}}p{{margin:0}}</style>
<div class="top"><b>Harlow &amp; Reed</b><h1>Welcome to Aldgate</h1><p>Mitre Yard, 14 Leman Row. Third floor.</p></div><div class="in">{plan('A')}<div class="g"><div><h2>Getting in</h2><p>Your door card works from 07:00 to 21:00. At other times, ring the building desk.</p></div><div><h2>Coffee and lunch</h2><p>The kitchen is by the east window. The market on Goulston Street is four minutes away.</p></div>
<div><h2>Meeting rooms</h2><p>Book in Outlook by name: Tower, Mint, Royal or Garden. Each has a screen and a camera.</p></div><div><h2>Help</h2><p>Marcus sits at desk 30, next to reception. For wifi and screens, call Northlight on 020 7946 0155.</p></div></div></div></html>""", path)


def notice(path, it):
    d = Doc(K, "Notice to end our lease", "Copy for our files", footer="Notice to end our lease")
    d.p("Clerkenwell Estates\n8 Turnmill Yard, London EC1", "2 December 2026")
    d.h1("Third floor, 31 Cowcross Place, Farringdon")
    d.p("Dear Ms Ainsley,", "Please take this letter as our notice to end the lease on 16 April 2027. The lease asks for four months' notice, so this letter reaches you in time.", "We will move out on 19 March 2027. Between that day and 16 April our builders will put the floor back as it was.")
    d.h2("Please could you")
    d.bullets(["Confirm the end date in writing by 18 December.", "Join us for a survey on 14 January at 10:00.", "Tell us where to send the final meter readings."])
    d.p("Thank you for nine good years.", "Yours sincerely,", "**Tom Ashdown**\nPartner, Harlow & Reed")
    d.save(path, it.at)


def kit(path, it):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Item", "How many", "Comes with us", "Goes to", "Note"])
        w.writerows([["Office chairs", 38, "Yes", "All desks", "Two new ones ordered"], ["Desks", 38, "No", "Charity", "Collected on 22 March"], ["Large screens", 2, "Yes", "Mint and Garden rooms", ""], ["Laptop stands", 26, "Yes", "All desks", ""], ["Coffee machine", 1, "Yes", "Kitchen", "Clean before moving"], ["Fridge", 1, "No", "Recycling", "Twelve years old"],
                     ["Printer", 1, "Yes", "By reception", "Lease ends 2028"], ["Bookshelves", 6, "Yes", "Royal room", "Take apart"], ["Plants", 14, "Yes", "Windows", "Carry by hand"], ["Whiteboards", 5, "Yes", "Meeting rooms", ""], ["Archive boxes", 47, "No", "Storage", "Until April"]])


def kickoff(path, it):
    d = Deck(K, it.title, "Harlow & Reed, all-hands meeting, 16 December 2026", it.at, "Marcus Webb")
    d.cover("Hello, Aldgate", "What happens between now and 22 March", "16 December 2026", art("building", K))
    s = d.slide("More rooms, more light, about the same rent")
    for i, (n, t) in enumerate([("4", "meeting rooms, up from 2"), ("3", "phone booths, up from none"), ("18", "bike places, up from 6"), ("40", "desks on one floor")]):
        d.stat(s, .7 + i * 3.05, 2.4, 2.8, n, t, 66)
    d.text(s, .7, 5.3, 11, 1, "Pick your desk from 11 January. The page opens to everyone at 09:00.", 20)
    s = d.slide("One weekend, four days", "Moving day checklist")
    d.table(s, ["Thursday 18", "Friday 19", "Saturday 20", "Sunday 21", "Monday 22"], [["Pack by 17:00", "Work from home", "Desks set up", "We test it all", "Doors open 08:30"]], .7, 2.2, [2.38] * 5, .9, 18)
    d.save(path)


FILES = [
    Item("Notice to end our lease.docx", "2026-12-02 15:10", "Letter to the landlord in Farringdon", notice),
    Item("Kit list.csv", "2026-12-07 13:22", "What comes with us and what does not", kit),
    Item("Removals quotes.xlsx", "2026-12-11 10:50", "Three firms compared, Pellam chosen", quotes),
    Item("Floor plan options.pdf", "2026-12-14 17:45", "Two layouts for the new floor, side by side", floor_pdf, 3),
    Item("Move timeline.png", "2026-12-15 09:18", "What happens when, until April", timeline),
    Item("Aldgate kickoff.pptx", "2026-12-16 08:55", "Three slides for the all-hands meeting", kickoff),
    Item("Office move memo.docx", "2026-12-16 11:30", "Tells everyone about the move to Aldgate", memo, 2),
    Item("Seating plan.csv", "2026-12-17 12:14", "Forty desks, teams and names", seating),
    Item("Choose your desk.html", "2026-12-17 15:02", "A page where people pick a desk", desk_page, 1),
    Item("Moving day checklist.docx", "2026-12-18 14:20", "Who does what, hour by hour", checklist, 2),
    Item("Move budget.xlsx", "2026-12-21 12:33", "£186,400, with £118,320 ordered", budget, 2),
    Item("Welcome to Aldgate.pdf", "2026-12-21 17:05", "One-page guide for the first day", guide),
    Item("Questions and answers.md", "2026-12-22 10:08", "What people ask about the move", lambda p, it: md(p, QA)),
    Item("Move weekend.ics", "2026-12-16 12:00", "The key dates of the move", lambda p, it: ics(p, [
        ("Survey with the landlord", "2027-01-14 10:00", 60, "Farringdon office", "With Ms Ainsley of Clerkenwell Estates."), ("Pack your desk", "2027-03-18 15:00", 120, "Farringdon office", "One crate each. Take your laptop home."), ("Movers load", "2027-03-19 08:00", 540, "Farringdon office", "Everyone else works from home."), ("First day in Aldgate", "2027-03-22 08:30", 60, "Mitre Yard, 14 Leman Row", "Breakfast in the kitchen.")])),
]
