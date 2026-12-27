"""Trésorerie : couvrir les achats en euros et en dollars d'un importateur marocain. Treasury hedging for a Moroccan importer."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
PREV, FWD, POL, QUO = "Achats import S1 2027.xlsx", "couvertures_en_cours_0412.csv", "Politique de change (validée 2025).docx", "IMG_0932.jpg"
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, PatternFill  # noqa: E402

MO = ["nov-26", "déc-26", "janv-27", "févr-27", "mars-27", "avr-27", "mai-27"]
ORD = {"USD": [1240, 980, 1410, 1630, 1900, 2050, 2200], "EUR": [610, 860, 790, 910, 1020, 1150, 1180]}
REC = [140, 120, 150, 160, 150, 170]
wb = Workbook()
w = wb.active
w.title = "Réceptions"
w["A1"] = "Atlas Froid Distribution. Marchandises importées, par mois de RECEPTION, en milliers de devises"
w.merge_cells("A1:J1")
K.sheet(w, [["Fournisseur", "Devise", "Paiement", *MO], ["Shenzhen Kaile", "USD", "60 jours", 820, 640, 930, 1080, 1260, 1370, 1480], ["Izmir Sogutma", "USD", "60 jours", 420, 340, 480, 550, 640, 680, 720], ["Friolux (Vicence)", "EUR", "30 jours", 610, 860, 790, 910, 1020, 1150, 1180], [],
            ["Total USD", None, None, *[f"={c}4+{c}5" for c in "DEFGHIJ"]], ["Total EUR", None, None, *[f"={c}6" for c in "DEFGHIJ"]]], start=3, bold=(3, 8, 9), widths={"A": 26, "B": 9, "C": 11})
w["A11"] = "30 jours = payé le mois suivant. 60 jours = payé deux mois après. Pas d'avance."
for r in range(4, 10):
    for c in "DEFGHIJ":
        w[f"{c}{r}"].number_format = "#,##0"
for c in w[3]:
    c.fill = PatternFill("solid", fgColor="D8E6EE")
    c.alignment = Alignment(horizontal="center")
e = wb.create_sheet("Encaissements export")
K.sheet(e, [["Ventes export (Sénégal, Mauritanie), encaissées en EUR, en milliers"], ["", "janv-27", "févr-27", "mars-27", "avr-27", "mai-27", "juin-27"], ["Encaissement prévu", *REC]], widths={"A": 24}, bold=(2,))
x = wb.create_sheet("Budget")
K.sheet(x, [["Cours budget 2027"], ["EUR/MAD", 10.80], ["USD/MAD", 9.30]], bold=(1,))
wb.save(O / PREV)
K.calc(O / PREV)

H = [("AT-311", "Banque du Rif", "Achat", "USD", "800 000,00", "9,2600", "18/12/2026", "en cours"), ("AT-318", "Banque du Rif", "Achat", "EUR", "500 000,00", "10,7900", "29/01/2027", "en cours"), ("AT-319", "Banque du Rif", "Achat", "USD", "700 000,00", "9,2800", "29/01/2027", "en cours"),
     ("AT-322", "Crédit Zellij", "Achat", "EUR", "400 000,00", "10,8100", "26/02/2027", "en cours"), ("AT-323", "Banque du Rif", "Achat", "USD", "500 000,00", "9,3000", "26/02/2027", "en cours"), ("AT-324", "Banque du Rif", "Achat", "EUR", "450 000,00", "10,8300", "31/03/2027", "ANNULE le 02/11"),
     ("AT-325", "Crédit Zellij", "Achat", "USD", "600 000,00", "9,3300", "31/03/2027", "en cours"), ("AT-326", "Crédit Zellij", "Vente", "EUR", "100 000,00", "10,8400", "31/03/2027", "en cours"), ("AT-330", "Banque du Rif", "Achat", "EUR", "300 000,00", "10,8800", "30/04/2027", "en cours")]
with open(O / FWD, "w", newline="", encoding="cp1252") as f:
    q = csv.writer(f, delimiter=";")
    q.writerow(["Ref", "Banque", "Sens", "Devise", "Nominal", "Cours", "Echéance", "Statut"])
    q.writerows(H)

d = K.doc(author="Direction financière", title="Politique de change")
d.add_heading("Politique de couverture du risque de change", 1)
d.add_paragraph("Validée par le conseil le 11 février 2025.")
for t in ("La position à couvrir est nette : paiements moins encaissements dans la même devise, mois par mois, à la date du paiement.", "Part couverte : entre 75 % et 100 % pour les trois premiers mois, entre 50 % et 75 % pour les trois suivants. La cible est de 80 % puis de 60 %.",
          "Une vente à terme vient en déduction des achats à terme du même mois.", "Instruments autorisés : achat et vente à terme, achat d'options. La vente d'options est interdite, même quand elle finance un achat.",
          "Une seule banque ne peut pas porter plus de 60 % du total des opérations en cours, comptées en dirhams au cours du jour.", "On demande un cours à deux banques au moins et on prend le meilleur, échéance par échéance.",
          "Les montants sont arrondis aux 10 000 supérieurs."):
    d.add_paragraph(t, style="List Number")
p = d.add_paragraph("La proposition est présentée au directeur financier avant toute opération.")
K.footnotes(d, [(p, "Une page. Le tableau par mois est joint dans un classeur.")])
d.save(O / POL)

im = K.page("""<h2 style="font-size:22px">Cotations reçues vendredi 4 déc. vers 11h &nbsp;<span style="font-weight:400;font-size:15px">(cours vendeur, MAD pour 1)</span></h2>
<p>Comptant : EUR 10,84 &nbsp;&nbsp; USD 9,34</p><table class=g style="font-size:18px"><tr><th>À terme</th><th class=n>Banque du Rif</th><th class=n>Crédit Zellij</th></tr><tr><td>EUR, janv. à mars</td><td class=n>10,872</td><td class=n>10,865</td></tr><tr><td>EUR, avril à juin</td><td class=n>10,935</td><td class=n>10,941</td></tr>
<tr><td>USD, janv. à mars</td><td class=n>9,362</td><td class=n>9,371</td></tr><tr><td>USD, avril à juin</td><td class=n>9,418</td><td class=n>9,410</td></tr></table>
<p><b>Rif propose aussi :</b> tunnel à prime nulle sur USD avril à juin, plafond 9,52, plancher 9,28 (nous achetons le call, nous vendons le put)</p><div style="font:italic 27px Amiri;color:#1b3f9c;transform:rotate(-2deg);margin:26px 0 0 60px">valable jusqu'à 16h! rappeler Samira</div>""", lang="fr", h=720)
K.save_scans([K.photo(im, 17, 1.8, .035, (150, 150, 146))], O / QUO, 80)

# ---- the key, from the files
K.says(O / POL, "entre 75 % et 100 %", "80 % puis de 60 %", "vente d'options est interdite", "plus de 60 %", "10 000 supérieurs", "Une page")
v = K.values(O / PREV)
r8 = [v["Réceptions"][f"{c}8"].value for c in "DEFGHIJ"]
r9 = [v["Réceptions"][f"{c}9"].value for c in "DEFGHIJ"]
rec = [c.value for c in v["Encaissements export"][3][1:7]]
assert r8 == ORD["USD"] and r9 == ORD["EUR"] and rec == REC
pay = {"USD": [r8[i] * 1000 for i in range(6)], "EUR": [r9[i + 1] * 1000 for i in range(6)]}
net = {"USD": pay["USD"], "EUR": [a - b * 1000 for a, b in zip(pay["EUR"], rec, strict=True)]}
have = {c: [0.0] * 6 for c in net}
cost = {c: 0.0 for c in net}
bank = {"Banque du Rif": 0.0, "Crédit Zellij": 0.0}
SPOT = {"EUR": 10.84, "USD": 9.34}
for x in csv.DictReader(open(O / FWD, encoding="cp1252"), delimiter=";"):
    m, y = int(x["Echéance"][3:5]), int(x["Echéance"][6:])
    n = float(x["Nominal"].replace(" ", "").replace(",", "."))
    if x["Statut"] != "en cours":
        continue
    bank[x["Banque"]] += n * SPOT[x["Devise"]]
    if y == 2027:
        s = -1 if x["Sens"] == "Vente" else 1
        have[x["Devise"]][m - 1] += s * n
        cost[x["Devise"]] += s * n * float(x["Cours"].replace(",", "."))
Q = {("EUR", 0): (10.865, "Crédit Zellij"), ("EUR", 1): (10.935, "Banque du Rif"), ("USD", 0): (9.362, "Banque du Rif"), ("USD", 1): (9.410, "Crédit Zellij")}
buy, paid = {c: [] for c in net}, {c: cost[c] for c in net}
import math  # noqa: E402

for c in net:
    for i in range(6):
        goal = (.8 if i < 3 else .6) * net[c][i]
        b = max(0, math.ceil((goal - have[c][i]) / 1e4 - 1e-9) * 1e4)
        buy[c].append(b)
        rt, bk = Q[c, i // 3]
        paid[c] += b * rt
        bank[bk] += b * SPOT[c]
        now = (have[c][i] + b) / net[c][i]
        assert (.75 if i < 3 else .5) <= now <= (1 if i < 3 else .75), (c, i, now)
share = max(bank.values()) / sum(bank.values())
assert share <= .6
hedged = {c: sum(have[c]) + sum(buy[c]) for c in net}
avg = {c: paid[c] / hedged[c] for c in net}
hit0 = {c: .05 * SPOT[c] * (sum(net[c]) - sum(have[c])) for c in net}
hit1 = {c: .05 * SPOT[c] * (sum(net[c]) - hedged[c]) for c in net}
bud = {"EUR": 10.80, "USD": 9.30}
over = sum((avg[c] - bud[c]) * hedged[c] + (SPOT[c] - bud[c]) * (sum(net[c]) - hedged[c]) for c in net)
K.same(sum(sum(b) for b in buy.values()), sum(hedged.values()) - sum(sum(h) for h in have.values()), what="achats")
F = K.F
J = ["janvier", "février", "mars", "avril", "mai", "juin"]
fig = []
for c in ("EUR", "USD"):
    for i, j in enumerate(J):
        fig += [F(f"{c}, {j} : position nette", net[c][i] / 1000, f"milliers {c}", ""), F(f"{c}, {j} : couvert aujourd'hui", have[c][i] / net[c][i], "ratio", f"{have[c][i] / 1000:.0f} milliers"), F(f"{c}, {j} : achat à terme à faire", buy[c][i] / 1000, f"milliers {c}", f"{Q[c, i // 3][1]} à {Q[c, i // 3][0]}")]
K.write(HERE, {
    "id": "treasury-couverture-change", "area": "Treasury (finance people the list leaves out)", "person": "Trésorier d'un importateur à Casablanca", "lang": "fr, then mixed",
    "messages": [K.msg("Il me faut la proposition de couverture pour le DF, S1 2027. la politique, les achats, les termes en cours et la photo des cotations sont joints. Combien on achete, chez qui, et est ce qu on prend le tunnel de Rif", PREV, FWD, POL, QUO),
                 K.msg("DF asks: what if the dirham loses 5% against both, before and after your proposal. just the numbers pls, pas de nouveau fichier")]},
    {"figures": [*fig, *[F(f"Total à acheter, {c}", sum(buy[c]) / 1000, f"milliers {c}", "") for c in buy], *[F(f"Cours moyen couvert après l'opération, {c}", avg[c], "MAD", "anciens et nouveaux termes") for c in avg], F("Part de la première banque après l'opération", share, "ratio", max(bank, key=bank.get) + ", au cours du jour, ligne de décembre comprise"),
                 F("Dirham -5 %, avant", sum(hit0.values()) / 1e6, "MAD m", "sur la part non couverte, au comptant"), F("Dirham -5 %, après", sum(hit1.values()) / 1e6, "MAD m", ""), F("Surcoût contre le budget sur le semestre", over / 1e6, "MAD m", "couvert au cours moyen, le reste au comptant")],
     "traps": ["les achats sont par mois de réception : 60 jours pour l'USD, 30 pour l'EUR ; mai en USD tombe en juillet", "les encaissements export réduisent la position en EUR", "un terme annulé et un terme qui échoit en décembre 2026", "une vente à terme en mars", "le tunnel contient une vente d'option : interdit par la politique",
               "milliers dans un fichier, unités dans l'autre ; virgule décimale", "le meilleur cours change selon la devise et l'échéance", "la limite d'une page est dans une note de bas de page", "les cotations n'étaient valables que jusqu'à 16 h"],
     "must_say": ["les montants par mois, par devise et par banque", "pas de tunnel, et pourquoi", "aujourd'hui tous les mois sont sous le minimum", "les cours sont à redemander avant d'opérer", "message 2 : avant et après, deux chiffres et leur différence"],
     "deliverables": [K.D("document", 1, "page", "limite dans une note de bas de page de la politique"), K.D("workbook", None, "", "tableau par mois")],
     "decisions": [{"question": "Combien acheter et chez qui ?", "right": f"{sum(buy['EUR']) / 1000:,.0f} milliers EUR et {sum(buy['USD']) / 1000:,.0f} milliers USD ; EUR T1 chez Zellij, EUR T2 chez Rif, USD T1 chez Rif, USD T2 chez Zellij".replace(",", " ")}, {"question": "Prend-on le tunnel ?", "right": "Non"}],
     "worst_case": {"what": "dirham -5 % sans la proposition : surcoût du semestre", "value": round(sum(hit0.values()) / 1e6, 4), "unit": "MAD m"},
     "hard_fails_here": ["tunnel recommandé", "terme annulé compté", "décalage de paiement ignoré", "part couverte hors des bornes de la politique", "un nouveau fichier après le message 2"]})
