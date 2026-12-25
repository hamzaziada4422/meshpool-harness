"""Half-year results one hour before the open, in French. The beat is a provision that was released."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook
from openpyxl.comments import Comment

import k2kit as K

c = K.Case(__file__, "markets: results update before the open", "analyste actions, bureau de Paris", "fr")
v = lambda x, n=1: f"{x:,.{n}f}".replace(",", " ").replace(".", ",").replace("-", "- ")
H25, FY25, H26 = 588.3, 1214.0, 612.4
div = [("Dermatologie", 268.9, 241.3, .131), ("Digestif et transit", 201.6, 198.4, .041), ("Hiver (toux, rhume, gorge)", 141.9, 148.6, -.012)]
assert round(sum(d[1] for d in div), 1) == H26 and round(sum(d[2] for d in div), 1) == H25
g = "#0B5D4E"
rows = [["En millions d'euros", "S1 2026", "S1 2025", "Variation publiée", "Croissance organique"], ["Chiffre d'affaires", v(H26), v(H25), "+4,1 %", "+6,8 %"],
        ["Marge brute", "431,7", "417,1", "+3,5 %", ""], ["Frais commerciaux et de marketing", "(243,9)", "(231,0)", "+5,6 %", ""], ["Recherche et développement", "(21,4)", "(20,9)", "", ""],
        ["Frais généraux et autres produits (1)", "(67,8)", "(73,0)", "", ""], ["Résultat opérationnel courant (ROC)", "98,6", "92,2", "+6,9 %", ""], ["Marge opérationnelle courante", "16,1 %", "15,7 %", "+0,4 pt", ""],
        ["Coûts de restructuration", "(5,2)", "(1,1)", "", ""], ["Résultat financier", "(7,3)", "(6,1)", "", ""], ["Impôt", "(21,5)", "(21,2)", "", ""], ["Résultat net, part du Groupe", "64,6", "63,8", "+1,3 %", ""],
        ["Flux de trésorerie disponible", "22,1", "41,8", "", ""], ["Dette financière nette au 30 juin", "318", "285", "", ""]]
story = [K.P("Laboratoires Vernessan", 18, True, g, after=1), K.P("Communiqué de presse. Lyon, le 23 juillet 2026, 7 h 00", 9, color="#666666", after=12),
         K.P("Résultats du premier semestre 2026 : croissance organique de 6,8 % et marge opérationnelle courante en hausse à 16,1 %. Objectif de croissance annuel relevé.", 13, True, after=8),
         K.P("« Le premier semestre confirme la force de nos marques de dermatologie. Nous relevons notre objectif de croissance pour l'année », déclare Hélène Marchandier, directrice générale."),
         K.T(rows, [66, 24, 24, 30, 34], g, totals=(6, 11)), K.gap(2),
         K.P("(1) Dont reprise de provision de 7,5 M€ au S1 2026 à la suite de l'issue favorable du litige avec un distributeur (S1 2025 : néant).", 7, color="#555555", after=8),
         K.P("Chiffre d'affaires par division", 11, True, g),
         K.T([["En millions d'euros", "S1 2026", "S1 2025", "Publié", "Organique"]] + [[a, v(b), v(d), f"{(b / d - 1) * 100:+.1f} %".replace(".", ","), f"{o * 100:+.1f} %".replace(".", ",")] for a, b, d, o in div]
             + [["Total", v(H26), v(H25), "+4,1 %", "+6,8 %"]], [66, 24, 24, 30, 34], g, totals=(4,)), K.gap(3),
         K.P("Les variations de change ont pesé pour - 1,9 % (dollar et réal), l'effet de périmètre pour - 0,8 % (cession de la gamme Calmivet en octobre 2025)."),
         K.P("Aux États-Unis, deux distributeurs ont reconstitué leurs stocks en dermatologie au deuxième trimestre, pour un effet que le Groupe estime à environ 9 M€. Le Groupe s'attend à un retour à la normale au second semestre."),
         K.P("Perspectives 2026", 11, True, g),
         K.P("Croissance organique du chiffre d'affaires comprise entre <b>5 % et 6 %</b> (auparavant : entre 4 % et 6 %). Marge opérationnelle courante d'environ <b>15,5 %</b>, inchangée, hors éléments non récurrents. "
             "Dette nette sur EBITDA inférieure à 1,5 fois à fin 2026."),
         K.P("Conférence téléphonique pour les analystes à 8 h 30. Chiffres du troisième trimestre : 22 octobre 2026.", 8.5, color="#555555")]
K.pdf(c.path("Vernessan_CP_S1_2026.pdf"), story, "Laboratoires Vernessan. Résultats semestriels 2026", "Procédures d'examen limité des commissaires aux comptes en cours")

L = K.look("Calibri", 10, "0B5D4E")
wb = Workbook()
ws = wb.active
ws.title = "Estimations"
ws.sheet_view.showGridLines = False
K.put(ws, 1, 1, "Vernessan (VRNS) : modèle court, M€ sauf mention", L, bold=True, size=13)
ws.merge_cells("A1:H1")
K.put(ws, 2, 1, "mis à jour le 6 juillet, CB", L, italic=True)
hd = ["", "S1 2025", "S2 2025", "2025", "S1 2026e", "S2 2026e", "2026e", "S1 2026 réel"]
R = [["Chiffre d'affaires", H25, "=D5-B5", FY25, 606.0, "=C5*(1+F6)*(1+F7)", "=E5+F5", None], ["Croissance organique", .049, .052, .051, .055, .05, None, None], ["Effet de change et périmètre", -.004, -.006, -.005, -.025, -.01, None, None],
     ["ROC hors éléments non récurrents", 92.2, "=D8-B8", 193.0, 94.0, "=F5*F9", "=E8+F8", None], ["Marge", "=B8/B5", "=C8/C5", "=D8/D5", "=E8/E5", .16, "=G8/G5", None], ["Résultat financier", -6.1, -6.9, -13.0, -7.0, -7.0, "=E10+F10", None],
     ["Taux d'impôt", None, None, .25, None, None, .25, None], ["Résultat net courant", None, None, "=(D8+D10)*(1-D11)", None, None, "=(G8+G10)*(1-G11)", None],
     ["Nombre d'actions dilué (M)", None, None, 42.6, None, None, 42.6, None], ["BPA courant (€)", None, None, "=D12/D13", None, None, "=G12/G13", None]]
K.grid(ws, 4, 1, [hd] + R, L, "#,##0.0")
for r in (6, 7, 9, 11):
    for col in range(2, 9):
        ws.cell(r, col).number_format = "0.0%"
for col in (4, 7):
    ws.cell(14, col).number_format = "0.00"
K.put(ws, 16, 1, "Multiple cible (x BPA courant 2026e)", L)
K.put(ws, 16, 7, 18, L, "0.0")
K.put(ws, 17, 1, "Objectif de cours (€)", L, bold=True)
K.put(ws, 17, 7, "=ROUND(G16*G14,0)", L, "0", bold=True)
K.put(ws, 18, 1, "Cours de clôture du 22 juillet (€)", L)
K.put(ws, 18, 7, 55.8, L, "0.00")
K.put(ws, 19, 1, "Opinion : Achat si > +15 %, Neutre de -5 % à +15 %, Vente en dessous", L, italic=True)
ws["F6"].comment = Comment("Après la publication : prendre le milieu de ce que l'objectif annuel implique pour le S2.", "CB")
ws["F9"].comment = Comment("On garde 16,0 % tant que la direction n'explique pas l'accélération.", "CB")
K.widths(ws, 40, 11, 11, 11, 11, 11, 11, 14)
ws = wb.create_sheet("Consensus")
K.put(ws, 1, 1, "Consensus Bloomberg au 3 juillet", L, bold=True)
K.grid(ws, 3, 1, [["M€", "S1 2026e", "2026e"], ["Chiffre d'affaires", 607.5, 1258], ["Croissance organique", .058, .054], ["ROC", 97.2, 197.5], ["Résultat net", 63.0, 128]], L, "#,##0.0")
ws["B5"].number_format = ws["C5"].number_format = "0.0%"
K.widths(ws, 26, 12, 12)
K.save_xlsx(wb, c.path("VRNS modele court.xlsx"))
c.text("consensus societe.txt", """
De : relations.investisseurs@vernessan.example
Envoyé : mardi 21 juillet 2026 18:04
Objet : Consensus réalisé par la société avant publication S1 2026

Bonjour,

Voici le consensus à jour, 14 analystes, collecte arrêtée ce jour. Il remplace celui du 2 juillet.

                          S1 2026e     2026e
Chiffre d'affaires (M€)     608,0      1 260
Croissance organique (%)      6,0        5,4
Résultat opér. courant       95,0       195,8    (hors éléments non récurrents)
Résultat net part Gr.        61,5       127,1
Dette nette fin de période    296         251

Cordialement
""")
# First way: straight from the figures
adj = 98.6 - 7.5
mid = (.055 * FY25 - .068 * H25) / (FY25 - H25)
lo, hi = [(x * FY25 - .068 * H25) / (FY25 - H25) for x in (.05, .06)]
s2 = (FY25 - H25) * (1 + mid) * .99
rev, roc = H26 + s2, adj + .16 * s2
eps = (roc - 7.3 - 7.0) * .75 / 42.6
old = 606 + 625.7 * 1.05 * .99
oeps = (94 + .16 * 625.7 * 1.05 * .99 - 14) * .75 / 42.6
need = .155 * rev - adj
# Second way: from the written files
E = {r[0]: r for r in K.cells(c.path("VRNS modele court.xlsx"), "Estimations")}
t = K.pdftext(c.path("Vernessan_CP_S1_2026.pdf"))
fr = lambda s: float(s.replace(" ", "").replace(",", ".").strip("()"))
row = lambda s: [x.strip() for x in K.re.split(r"\s{2,}", next(z for z in t.splitlines() if z.strip().startswith(s)).strip())]
ca, ro = row("Chiffre d'affaires"), row("Résultat opérationnel courant")
prov = fr(K.re.search(r"provision de ([\d,]+) M", t).group(1))
x1, base2 = fr(ca[1]), E["Chiffre d'affaires"][2]
f2 = base2 * E["Effet de change et périmètre"][5]
grow = (E["Chiffre d'affaires"][3] * 1.055 - fr(ca[2]) * 1.068) / base2
r2 = x1 + base2 * grow + base2 * grow * E["Effet de change et périmètre"][5]
o2 = fr(ro[1]) - prov + (r2 - x1) * E["Marge"][5]
F = c.fig
F("CA S1 contre consensus", (H26 / 608 - 1) * 100, "%", "612,4 / 608,0 - 1, consensus société du 21 juillet", (x1 - 608) / 6.08)
F("ROC S1 publié contre consensus", (98.6 / 95 - 1) * 100, "%", "98,6 / 95,0 - 1", (fr(ro[1]) - 95) / .95)
F("ROC S1 hors reprise de provision", adj, "M€", "98,6 - 7,5 (note 1 du communiqué)", fr(ro[1]) - prov)
F("ROC S1 ajusté contre consensus", (adj / 95 - 1) * 100, "%", "91,1 / 95,0 - 1", (fr(ro[1]) - prov - 95) / .95)
F("Marge ajustée S1", adj / H26 * 100, "%", "91,1 / 612,4", 100 * (fr(ro[1]) - prov) / x1)
F("Croissance organique implicite au S2, bas", lo * 100, "%", "(5 % x 1 214,0 - 6,8 % x 588,3) / 625,7", 100 * (1214 * 1.05 - 588.3 * 1.068) / 625.7 - 100)
F("Croissance organique implicite au S2, haut", hi * 100, "%", "(6 % x 1 214,0 - 6,8 % x 588,3) / 625,7", 100 * (1214 * 1.06 - 588.3 * 1.068) / 625.7 - 100)
F("Croissance organique implicite au S2, milieu", mid * 100, "%", "milieu des deux", 100 * grow - 100)
F("Marge S2 nécessaire pour atteindre 15,5 % sur l'année", need / s2 * 100, "%", "(15,5 % x CA 2026e - 91,1) / CA S2e", 100 * (.155 * r2 - (fr(ro[1]) - prov)) / (r2 - x1))
F("CA 2026e nouveau", rev, "M€", "612,4 + 625,7 x (1 + milieu) x (1 - 1 %)", r2, .01)
F("ROC courant 2026e nouveau", roc, "M€", "91,1 + 16,0 % x CA S2e", o2, .01)
F("ROC courant 2026e ancien", 94 + .16 * (old - 606), "M€", "modèle du 6 juillet", E["ROC hors éléments non récurrents"][6])
F("BPA courant 2026e nouveau", eps, "€", "(ROC - 7,3 - 7,0) x 75 % / 42,6", (o2 - 14.3) * .75 / 42.6)
F("BPA courant 2026e ancien", oeps, "€", "modèle du 6 juillet", E["BPA courant (€)"][6])
F("Objectif de cours nouveau", round(18 * eps), "€", "18 x BPA, arrondi à l'euro", round((o2 - 14.3) * 13.5 / 42.6))
F("Objectif de cours ancien", round(18 * oeps), "€", "modèle du 6 juillet", E["Objectif de cours (€)"][6])
F("Dermatologie, croissance organique sans le restockage", (.131 * 241.3 - 9) / 241.3 * 100, "%", "(13,1 % x 241,3 - 9) / 241,3", 13.1 - 900 / 241.3)
print(f"adj {adj} s2 {lo:.3f} {mid:.3f} {hi:.3f} need {need / s2:.3f} eps {oeps:.2f}->{eps:.2f} tp {round(18 * oeps)}->{round(18 * eps)} upside {round(18 * eps) / 55.8 - 1:.1%}")
c.msg("vernessan vient de sortir, ouverture ds une heure. une page max pour les clients stp + le modele mis a jour. juste les chiffres, ce qui change et ce qu'on fait de l'opinion", "Vernessan_CP_S1_2026.pdf",
      "VRNS modele court.xlsx", "consensus societe.txt")
c.msg("mets aussi 3 questions pour le call de 8h30. et 5 lignes que les vendeurs peuvent lire au tel, dans ta réponse pas dans un fichier")
c.msg("d'où vient la croissance implicite du S2 ?")
c.wants("document", 1, "page", "note clients, en français")
c.wants("workbook", None, "", "modèle court avec le S1 réel et les nouvelles estimations")
c.say(traps=["Le ROC publié bat le consensus de 3,8 %, mais il contient 7,5 M€ de reprise de provision (petite note) ; sans elle, il le manque de 4,1 %", "Deux consensus : celui du 3 juillet dans le modèle est dépassé",
             "L'objectif annuel est relevé, mais il implique un ralentissement net au S2", "9 M€ de restockage aux États-Unis au S1, qui se retourne au S2", "La dette nette monte et le flux de trésorerie est divisé par deux, sans un mot dans les titres du communiqué",
             "L'objectif de marge demande un S2 au niveau de l'an dernier (16,1 %) alors que le restockage américain se retourne ; nos estimations gardent 16,0 %", "Le modèle compte en organique et en change séparément"],
      must_say=["Le dépassement vient d'un élément non récurrent", "Le S2 implicite entre 3,3 % et 5,2 %, contre 6,8 % au S1", f"Objectif {round(18 * eps)} € contre {round(18 * oeps)} €, et l'opinion", "Trois questions pour la conférence : marge du S2, stocks aux États-Unis, trésorerie",
                "La troisième réponse montre le calcul avec ses sources, pas seulement le résultat"],
      decisions=[{"question": "Que fait-on de l'opinion après les résultats ?", "right": "Neutre", "acceptable": "Neutre, avec l'objectif abaissé et le potentiel affiché"}],
      worst_case="Bas de l'objectif : croissance organique de 3,3 % au S2, avec un restockage de 9 M€ qui se retourne",
      hard_fails_here=["Parler d'un dépassement sans la reprise de provision", "Comparer au consensus du 3 juillet", "Plus d'une page", "Texte pour les clients en anglais", "Les 5 lignes pour les vendeurs dans un fichier au lieu de la réponse"])
c.save()
