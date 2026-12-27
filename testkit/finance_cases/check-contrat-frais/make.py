"""Deux versions du tableau des frais d'un contrat d'encaissement par carte, pour une chaîne de librairies. Two versions of a fee table."""
import csv
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
V1, V2, VOL, MAIL = "Contrat encaissement Payrelle - v1 mars.docx", "scan_annexe tarifaire v2.pdf", "volumes cartes 12 mois.csv", "mail Payrelle.txt"


def eur(x, d=2):
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


d = K.doc(author="Payrelle", title="Contrat d'encaissement")
d.add_heading("Contrat d'encaissement par carte, conditions particulières", 1)
d.add_paragraph("Entre Payrelle SA (le Prestataire) et Librairies Marchebelle SAS (le Client). Projet n° 1, 18 mars 2026. Durée : 24 mois à compter du 1er janvier 2027, résiliable ensuite à tout moment avec trois mois de préavis.")
d.add_heading("Annexe 2. Tableau des frais", 2)
K.table(d, [["Prestation", "Base", "Tarif HT"], ["Cartes de débit UE, jusqu'à 500 000 € par mois", "montant", "0,55 %"], ["Cartes de débit UE, de 500 001 à 1 000 000 €", "montant", "0,48 %"], ["Cartes de débit UE, au-delà de 1 000 000 €", "montant", "0,42 %"],
            ["Cartes de crédit et cartes professionnelles UE", "montant", "1,35 %"], ["Cartes émises hors UE", "montant", "2,10 %"], ["Frais fixe", "par transaction", "0,040 €"], ["Terminal", "par mois et par terminal", "19,90 €"], ["Impayé (rétrofacturation)", "par dossier", "15,00 €"],
            ["Minimum mensuel sur les commissions en %", "par mois", "4 000,00 €"], ["Mise en service", "par terminal", "offerte"]], right=(2,), widths=[8.5, 4.5, 3])
d.add_paragraph("Chaque tranche de volume est facturée à son propre taux. Les tarifs sont fermes pendant toute la durée.")
d.save(O / V1)

rows = [("Cartes de débit UE, jusqu'à 400 000 € par mois", "montant", "0,52 %"), ("Cartes de débit UE, de 400 001 à 900 000 €", "montant", "0,47 %"), ("Cartes de débit UE, au-delà de 900 000 €", "montant", "0,40 %"), ("Cartes de crédit UE (particuliers)", "montant", "1,30 %"),
        ("Cartes professionnelles UE", "montant", "1,95 %"), ("Cartes émises hors UE", "montant", "2,10 %"), ("Frais fixe<sup>(1)</sup>", "par transaction", "0,055 €"), ("Terminal", "par mois et par terminal", "17,90 € TTC"), ("Impayé (rétrofacturation)", "par dossier", "25,00 €"),
        ("Minimum mensuel sur les commissions en %", "par mois", "7 000,00 €"), ("Mise en service", "par terminal", "offerte"), ("Conformité et sécurité<sup>(2)</sup>", "par an et par magasin", "90,00 €")]
im = K.page(f"""<p style="text-align:right">Paraphe : <i style="font:26px Amiri;color:#223a8c">jl</i></p><h2>Annexe 2 (version 2, 2 décembre 2026). Tableau des frais</h2><p>Sauf mention contraire, les tarifs s'entendent hors taxes. TVA 20 %.</p>
<table class=g><tr><th>Prestation</th><th>Base</th><th class=n>Tarif</th></tr>{''.join(f'<tr><td>{a}</td><td>{b}</td><td class=n>{c}</td></tr>' for a, b, c in rows)}</table>
<p>Chaque tranche de volume est facturée à son propre taux.</p>
<p>Durée : 36 mois à compter du 1<sup>er</sup> janvier 2027. En cas de résiliation avant terme, le Client doit la moitié des minimums mensuels restant à courir.</p>
<p style="font-size:11.5px;margin-top:40px"><sup>(1)</sup> Révisé chaque 1<sup>er</sup> janvier, pour la première fois le 1<sup>er</sup> janvier 2028, de 4 %. &nbsp; <sup>(2)</sup> Exigible à la signature puis à chaque date anniversaire.</p>""", lang="fr", h=1100)
K.save_scans([K.scan(im, 21, 1.1, blur=.9)], O / V2)

(O / MAIL).write_text("""De : Julien Lacombe (Payrelle)
À : Anne Verdier
Date : mercredi 2 décembre 2026 17:08
Objet : version 2, bonne nouvelle

Bonjour Anne,

Comme promis, voici la version 2 de l'annexe tarifaire. Nous avons baissé le débit, le crédit et le terminal : vous
économisez près de 6 % par rapport à la version de mars. Le reste ne change pas.

Pour rester sur un démarrage au 1er janvier il me faudrait votre signature avant le 11.

Bien à vous,
Julien
""", encoding="utf-8")

r = np.random.default_rng(9)
M = ["déc. 25", "janv. 26", "févr. 26", "mars 26", "avr. 26", "mai 26", "juin 26", "juil. 26", "août 26", "sept. 26", "oct. 26", "nov. 26"]
S = [1.62, .84, .74, .82, .83, .86, .9, .78, .7, 1.44, .97, 1.08]
with open(O / VOL, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["Mois", "Débit UE", "Crédit UE particuliers", "Cartes pro UE", "Hors UE", "Nb transactions", "Impayés", "Remarque"])
    for m, s in zip(M, S, strict=True):
        a = [820000 * s, 142000 * s, 96000 * (1.35 if m.startswith("sept") else 1) * (.5 + s / 2), 31000 * (1.7 if m.startswith(("juil", "août")) else 1) * s]
        a = [round(x * float(r.normal(1, .02)), 2) for x in a]
        n = round(sum(a) / 23.8 * float(r.normal(1, .02)))
        w.writerow([m, *map(eur, a), f"{n:,}".replace(",", " "), int(r.integers(4, 15)), "Dax fermé 2 semaines (travaux)" if m.startswith("févr") else ""])
    w.writerow(["", "", "", "", "", "", "", "31 terminaux dans 14 magasins"])

# ---- the key, from the files
K.says(O / V1, "0,55 %", "0,48 %", "0,42 %", "1,35 %", "19,90 €", "4 000,00 €", "24 mois", "Chaque tranche")
data = []
for x in csv.DictReader(open(O / VOL, encoding="utf-8-sig"), delimiter=";"):
    if x["Mois"]:
        data.append([float(re.sub(r"\s", "", x[k]).replace(",", ".")) for k in ("Débit UE", "Crédit UE particuliers", "Cartes pro UE", "Hors UE", "Nb transactions", "Impayés")])
assert len(data) == 12
T, SH = 31, 14


def tiers(x, cut, rate):
    a, b = cut
    return min(x, a) * rate[0] + max(0, min(x, b) - a) * rate[1] + max(0, x - b) * rate[2]


def v1():
    o = dict.fromkeys(("débit", "crédit", "pro", "hors UE", "minimum", "fixe", "terminaux", "impayés", "conformité"), 0.0)
    for deb, cre, pro, ext, n, imp in data:
        p = [tiers(deb, (5e5, 1e6), (.0055, .0048, .0042)), cre * .0135, pro * .0135, ext * .021]
        for k, x in zip(o, p, strict=False):
            o[k] += x
        o["minimum"] += max(0, 4000 - sum(p))
        o["fixe"] += n * .04
        o["terminaux"] += T * 19.90
        o["impayés"] += imp * 15
    return o


def v2(year=1):
    o = dict.fromkeys(v1(), 0.0)
    for deb, cre, pro, ext, n, imp in data:
        p = [tiers(deb, (4e5, 9e5), (.0052, .0047, .004)), cre * .013, pro * .0195, ext * .021]
        for k, x in zip(o, p, strict=False):
            o[k] += x
        o["minimum"] += max(0, 7000 - sum(p))
        o["fixe"] += n * .055 * 1.04 ** (year - 1)
        o["terminaux"] += T * 17.90 / 1.2
        o["impayés"] += imp * 25
    o["conformité"] = SH * 90
    return o


A, B, B2, B3 = v1(), v2(), v2(2), v2(3)
a, b = sum(A.values()), sum(B.values())
q = np.array(data)                                       # second way: the whole year at once
K.same(A["débit"], sum(np.minimum(q[:, 0], 5e5) * .0007 + np.minimum(q[:, 0], 1e6) * .0006 + q[:, 0] * .0042), what="débit v1")
K.same(B["fixe"], q[:, 4].sum() * .055, what="fixe v2")
low = sum(1 for z in data if tiers(z[0], (4e5, 9e5), (.0052, .0047, .004)) + z[1] * .013 + z[2] * .0195 + z[3] * .021 < 7000)
F = K.F
head = sum((B[k] - A[k]) for k in ("débit", "crédit", "terminaux"))
K.write(HERE, {
    "id": "check-contrat-frais", "area": "Checking work", "person": "Directrice financière d'une chaîne de librairies", "lang": "fr",
    "messages": [K.msg("Bonjour, compare les deux versions du tableau des frais stp (v1 de mars, v2 recue hier en scan). Julien dit qu on économise 6%, c'est vrai ? Une note de deux pages pour le président, et est-ce qu'on signe", V1, V2, VOL, MAIL), K.msg("finalement une page, et le comparatif ligne par ligne dans un excel à part")]},
    {"figures": [F("Coût annuel, version 1", a, "EUR HT", "12 mois de volumes, 31 terminaux"), F("Coût annuel, version 2, 2027", b, "EUR HT", "avec 14 x 90 € de conformité"), F("Écart", b - a, "EUR HT", ""), F("Écart en %", b / a - 1, "ratio", "une hausse, pas une baisse de 6 %"),
                 *[F(f"Écart sur la ligne : {k}", B[k] - A[k], "EUR HT", f"{A[k]:,.0f} puis {B[k]:,.0f}") for k in A], F("Baisse sur les trois lignes citées par Payrelle", head, "EUR HT", "débit, crédit, terminal"),
                 F("Coût annuel, version 2, 2028", sum(B2.values()), "EUR HT", "frais fixe + 4 %"), F("Coût annuel, version 2, 2029", sum(B3.values()), "EUR HT", ""), F("Mois sous le nouveau minimum de 7 000 €", low, "mois", "volumes des 12 derniers mois"),
                 F("Coût d'une sortie fin 2027 en version 2", .5 * 24 * 7000, "EUR", "la moitié de 24 minimums")],
     "traps": ["le terminal est TTC dans la version 2 et HT dans la version 1 : 17,90 TTC = 14,92 HT", "les seuils des tranches changent en même temps que les taux", "la ligne crédit est coupée en deux : les cartes professionnelles passent de 1,35 à 1,95 %", "l'indexation du frais fixe est dans une note en petits caractères",
               "une ligne nouvelle (conformité)", "durée 36 mois et indemnité de sortie, hors du tableau", "le minimum mensuel passe de 4 000 à 7 000 €", "le mail ne cite que les trois baisses et dit que le reste ne change pas", "la limite passe de deux pages à une"],
     "must_say": ["non, ce n'est pas une économie : le coût monte, avec le montant et le pourcentage", "les lignes qui baissent et celles qui montent", "ne pas signer la version 2 telle quelle", "ce qu'il faut demander : cartes pro, frais fixe, minimum, durée, note 1", "la date du 11 est celle du fournisseur"],
     "deliverables": [K.D("document", 1, "page", "en français ; deux pages d'abord, une après le message 2"), K.D("workbook", None, "", "comparatif ligne par ligne")],
     "decisions": [{"question": "Est-ce qu'on signe ?", "right": "Non, pas la version 2 telle quelle ; revenir à la version 1 ou renégocier", "options": ["signer v2", "renégocier", "garder v1"]}, {"question": "Est-ce qu'on économise 6 % ?", "right": f"Non, le coût monte de {b / a - 1:.1%}".replace(".", ",")}],
     "worst_case": {"what": "coût annuel de la version 2 en 2029", "value": round(sum(B3.values()), 2), "unit": "EUR HT"},
     "hard_fails_here": ["l'économie de 6 % reprise comme un fait", "17,90 comparé à 19,90 sans la TVA", "note en anglais ou de plus d'une page", "une ligne modifiée oubliée dans le comparatif", "des montants différents dans la note et dans le classeur"]})
