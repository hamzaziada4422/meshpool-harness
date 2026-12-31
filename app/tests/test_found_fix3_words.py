"""PR 6, repairs of the third review (reviews-pr6.md, "Round 3"): what a message asks for, in Arabic, French, German, Spanish and English.
Rules only: no network, no model."""
import time

import pytest

from meshpool_harness import capabilities as CAP, file_net as FN

D, P, S = "document", "presentation", "spreadsheet"


def short(x):
    return x[:40] if isinstance(x, str) else None


# ---------- a file is asked for only when it is what the verb asks for ----------------------------------------------------------------------
NO_FILE = """Hazme saber si llegó la carta
Haz una pausa, luego vemos la presentación
¿Me haces el favor de leer la carta?
Le document s'ouvre pas, fais quelque chose
Erstell mir einen Überblick, was in der Präsentation steht
جهز نفسك للعرض التقديمي
Schreib mir kurz, ob der Brief angekommen ist
Escríbeme si el informe ya está aprobado
اكتب لي رأيك في العرض التقديمي
اكتبلي ملاحظاتك على المذكرة
J'ai reçu une lettre, fais quelque chose
Fais relire le rapport par Paul
Écris à Paul que la lettre est partie
Prépare-toi pour la présentation de demain
Crée une tâche pour relire le rapport
Fais une liste des points du rapport
Mach eine Liste der Fehler im Bericht
Schreib Paul, dass der Brief fertig ist
Kannst du in der Präsentation die Titel größer machen?
Haz una lista de los errores del informe
Haz que Paul lea el informe
Crea una tarea para revisar el informe
اعمل حسابك التقرير بكره
اكتب لأحمد إن الخطاب جاهز
اعمل قائمة بالأخطاء في التقرير
اعمل لي معروف وبص على الخطاب
هل المذكرة محتاجة توقيع؟
التقرير محتاج مراجعة قبل ما أبعته؟
محتاجة أطبع الخطاب إزاي؟
La lettre a besoin d'un timbre ?
Braucht der Brief eine Unterschrift?
¿El informe necesita una firma?
Voy a hacer una presentación mañana, ¿algún consejo?
Je vais faire une présentation demain, un conseil ?
Muss ich jeden Monat einen Bericht schreiben?
¿Tengo que escribir un informe cada mes?
هل لازم اكتب تقرير كل شهر؟""".splitlines()


@pytest.mark.parametrize("text", NO_FILE, ids=short)
def test_a_verb_that_asks_for_something_else_asks_for_no_file(text):
    assert CAP.needs(text) == [] and FN.wanted(text) == []


@pytest.mark.parametrize("text, want", [
    ("Fais-moi, s'il te plaît, un beau rapport sur les ventes", [D]), ("Prépare pour lundi un rapport sur les ventes", [D]), ("Fais-moi un rapport et une présentation", [P, D]),
    ("Je dois envoyer une lettre au bailleur, rédige-la", [D]), ("Peux-tu m'écrire la lettre de résiliation ?", [D]), ("J'ai besoin d'un rapport sur les ventes", [D]),
    ("Mets les chiffres de ventes.xlsx dans un rapport et rédige-le", [D]), ("Rédige-moi la réponse au courrier de la banque", [D]), ("Que peux-tu faire comme présentation ? Fais-en une de 5 pages", [P]),
    ("Kannst du mir bis morgen einen Bericht über die Verkäufe schreiben?", [D]), ("Kannst du den Brief an die Bank schreiben?", [D]), ("Kannst du aus dem Bericht eine Präsentation machen?", [P]),
    ("Prepara para mañana una presentación de 5 diapositivas", [P]), ("Necesito una carta para el casero, escríbela", [D]), ("Haz un modelo de carta", [D]),
    ("اكتبلي خطاب للبنك بخصوص الشيك", [D]), ("ممكن تعملي عرض من خمس شرائح للمدير عن المبيعات", [P]), ("اعمل لي نسخة من تقرير أكتوبر لشهر نوفمبر", [D]), ("اعمل لي تقرير وعرض تقديمي", [P, D]),
    ("اكتب الأرقام دي في تقرير", [D]), ("Je fais un point avec le client demain, rédige-moi une note Word d'une page", [D]), ("Quiero leer un informe de ventas en Word, prepáralo", [D]),
    ("عايز اشوف المبيعات في شيت اكسل", [S]), ("A one-page memo on the login form redesign", [D])], ids=short)
def test_what_the_verb_asks_for_is_still_seen(text, want):
    assert CAP.needs(text) == want


# ---------- a change of a file ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Seems like the total in sales.xlsx is wrong, correct it", "Tell me in the chat what changed after you update sales.xlsx", "Translate letter.docx into French and answer in this chat if a word is unclear",
    "Remove the logo from deck.pptx in slides 4 and 5", "Which rows in sales.xlsx are doubled? Delete them", "I like the second table of plan.xlsx, move it up and change its title",
    "Mets à jour ventes.xlsx et dis-moi dans le chat ce qui a changé", "Kürze bericht.docx und nenn mir die Wortzahl in deiner Antwort", "Actualiza ventas.xlsx y dime en el chat qué cambió",
    "¿Puedes corregir el total en conciliacion.xlsx?", "حدث sales.xlsx وقولي في الشات إيه اللي اتغير", "غيري الرقم في recon.xlsx", "غير الرقم في recon.xlsx لـ 500", "عدلي العنوان في memo.docx",
    "لو سمحت عدل recon.xlsx، وراجعيه بعدها", "يا أحمد عدل recon.xlsx، وقولي لما تخلص", "المجموع غلط في recon.xlsx، صححه",
    "يا مدير عدل recon.xlsx", "أستاذ عدل recon.xlsx لو سمحت", "في recon.xlsx عدل المجموع، وراجع الباقي", "من فضلك صحح المبلغ في recon.xlsx، وراجعه", "افتح recon.xlsx وعدل المجموع"], ids=short)
def test_a_wish_to_change_a_file_is_one(text):
    assert CAP.edits(text)


@pytest.mark.parametrize("text", [
    "مين غير الرقم في recon.xlsx؟", "مين اللي غير الرقم في recon.xlsx؟", "من غيّر الرصيد في recon.xlsx؟", "مين مسح الصف من recon.xlsx؟", "إمتى عدل المدير recon.xlsx؟", "هو اللي عدل recon.xlsx؟",
    "المدير عدل recon.xlsx، راجعيه وقوليلي إيه اللي اتغير", "أحمد صحح المبلغ في recon.xlsx امبارح، المجموع مظبوط دلوقتي؟", "زميلتي عدلت recon.xlsx، شوفي إيه اللي اتغير",
    "Ajoute les chiffres de ventes.xlsx à ta réponse", "Füg die Zahlen aus umsatz.xlsx zu deiner Antwort hinzu", "Agrega las cifras de ventas.xlsx a tu respuesta", "Add the figures of sales.xlsx to your reply",
    "ضيف أرقام sales.xlsx لردك", "Combien de lignes ajoute ventes.xlsx par mois ?", "How many rows does sales.xlsx add a month?", "¿Cuántas filas agrega ventas.xlsx al mes?", "كم صف يضيف sales.xlsx كل شهر؟",
    "Who changed recon.xlsx?", "Add the five best customers of sales.xlsx in your answer", "In your reply, add the five best customers of sales.xlsx", "Tell me in your reply which customers of sales.xlsx to add",
    "A memo like last quarter.docx and a translation of the letter"], ids=short)
def test_what_changes_no_file_is_no_edit(text):
    assert not CAP.edits(text)


def test_long_pastes_are_read_quickly():
    t = time.process_time()
    for x in ("3 slides on " * 20_000, "make one report " * 15_000, "and list " * 30_000 + "x.docx add in your reply", "عدل " * 60_000):
        CAP.needs(x), CAP.edits(x)
    assert time.process_time() - t < 12
