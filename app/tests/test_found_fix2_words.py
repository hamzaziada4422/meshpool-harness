"""PR 6, repairs of the second review: which messages ask for a file, and which change one (capabilities.needs and edits). Rules only."""
import time

import pytest

from meshpool_harness import capabilities as CAP

P, D, S = "presentation", "document", "spreadsheet"
short = lambda x: x[:40] if isinstance(x, str) else None  # noqa: E731


# ---------- an edit of the file that is named, or not --------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, english, want", [
    ("أحتاج مذكرة جديدة مثل مذكرة الربع الثاني.docx وترجمة الخطاب", "I need a new memo like Q2 memo.docx and a translation of the letter", [D]),
    ("أحتاج مذكرة قصيرة للوالد مثل memo.docx وأريد أيضا ترجمة كاملة لنص الخطاب", "I need a new short memo for my father like memo.docx and a full translation of the letter", [D]),
    ("محتاج عرض للمجلس زي عرض الربع الثاني.pptx وغير الأرقام للربع الثالث", "I need a board deck like Q2.pptx and change the numbers to Q3", [P]),
    ("Fais-moi le rapport de novembre comme octobre.docx et ajoute un tableau", "make me the November report like October.docx and add a table", [D]),
    ("Mach mir den Bericht wie Oktober.docx und füge eine Tabelle hinzu", "make me the report like October.docx and add a table", [D]),
    ("Hazme el informe como octubre.docx y añade una tabla", "make me the report like October.docx and add a table", [D]),
    ("أحتاج مذكرة قصيرة عن الخطاب @Documents/Fund III - Q3 letter.pdf مثل @Documents/مذكرة.docx", "I need a short memo about the letter @Documents/Fund III - Q3 letter.pdf like @Documents/memo.docx", [D]),
    ("ترجم letter.docx إلى العربية في ملف جديد", "Translate letter.docx into Arabic in a new file", []), ("Traduis contrat.docx en anglais dans un nouveau fichier", "Translate contract.docx into English in a new file", []),
    ("Übersetze Vertrag.docx ins Englische in einer neuen Datei", "Translate contract.docx into English in a new file", []), ("Traduce contrato.docx al inglés en un archivo nuevo", "Translate contract.docx into English in a new file", []),
    ("هل ترجمة contract.docx دقيقة", "Is the translation of contract.docx accurate", []), ("راجع ترجمة contract.docx وقل لي ملاحظاتك", "Review the translation of contract.docx and tell me your notes", []),
    ("ما رأيك في ترجمة contract.docx هل هي دقيقة؟", "What do you think of the translation of contract.docx?", []), ("ضع ملخص sales.xlsx في رسالة قصيرة", "Put a summary of sales.xlsx in a short message", []),
    ("Ajoute dans ta réponse les cinq meilleurs clients de ventes.xlsx", "Add in your reply the five best customers of sales.xlsx", []), ("أضف لي في الرد أعلى خمسة عملاء من sales.xlsx", "Add in your reply the top five customers of sales.xlsx", []),
    ("Füge in deiner Antwort die fünf besten Kunden aus kunden.xlsx hinzu", "Add in your reply the top five customers of customers.xlsx", [])], ids=short)
def test_what_goes_somewhere_else_is_no_edit_of_the_file(text, english, want):
    assert CAP.needs(english) == want and CAP.needs(text) == want
    assert not CAP.edits(english) and not CAP.edits(text)


@pytest.mark.parametrize("text", [
    "ممكن ترجمة contract.docx للإنجليزي", "يرجى ترجمة contract.docx إلى الإنجليزية", "هل يمكنك تعديل التاريخ في memo.docx", "ترجم العقد contract.docx إلى الإنجليزية",
    "زي ما قلت لك عدل التاريخ في memo.docx", "Change B4 in plan.xlsx so it looks like Q2.xlsx", "I'd like you to change the dates in plan.xlsx", "Corrige la date dans rapport.docx comme convenu",
    "Fix the typo in letter 2.docx", "Fix the reply date in letter.docx", "أضف فقرة في رسالة العميل.docx", "ضع القيمة 5 في الخلية B4 في plan.xlsx", "Ajoute une colonne dans le fichier ventes.xlsx",
    "Comme d'habitude corrige les dates de memo.docx"], ids=short)
def test_a_change_to_the_file_itself_still_is_one(text):
    assert CAP.edits(text) and CAP.needs(text) == []


def test_a_translation_of_a_file_is_a_new_one():
    assert CAP.needs("محتاج ترجمة عربي للعقد contract.docx") == CAP.needs("I need a translation of contract.docx") == [D]


# ---------- what do I do with it? -------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "J'ai reçu une lettre des impôts, je fais quoi ?", "Que faire de la lettre de la banque ?", "Qu'est-ce que je dois faire avec ce rapport ?", "Que puis-je faire de cette présentation ?",
    "On fait quoi avec le rapport du comptable ?", "Was mache ich mit dem Brief vom Finanzamt?", "Was soll ich mit dem Bericht machen?", "Was kann man mit so einem Brief machen?", "Was machen wir mit der Präsentation?",
    "¿Qué hacer con la carta del banco?", "¿Qué puedo hacer con este informe?", "¿Qué haces con las cartas viejas?",
    "وصلتني رسالة من البنك، أعمل إيه؟", "العميل بعت خطاب شكوى، اعمل ايه؟", "العرض التقديمي وقع مني، أعمل إيه دلوقتي؟", "شو أعمل بالتقرير؟", "ايش اسوي في الخطاب؟", "أعمل فيه إيه التقرير ده؟",
    "Mach dir keine Sorgen wegen des Berichts", "Mach dir nichts draus, der Bericht war gut", "Macht euch keine Gedanken über die Präsentation", "Mach dir bitte keinen Stress mit dem Brief",
    "بدي أعرف شو معنى المذكرة", "بدنا نفهم التقرير", "نفسي أعرف مين كتب التقرير", "Ich will den Brief vom Finanzamt verstehen",
    "Je fais une présentation demain, je stresse", "Je prépare un rapport depuis ce matin", "Ich mache morgen eine Präsentation, Hilfe", "Je dois faire bonne présentation demain à l'entretien",
    "Necesito enviar una carta certificada, ¿cuánto cuesta?", "Je voudrais envoyer une lettre recommandée, combien ça coûte ?", "Necesito firmar la carta del casero", "one slide rule for sale", "two slide projectors in good condition"], ids=short)
def test_a_question_or_ones_own_work_asks_for_no_file(text):
    assert CAP.needs(text) == []


@pytest.mark.parametrize("text, want", [
    ("Fais une lettre au bailleur", [D]), ("Peux-tu faire une présentation pour le conseil ?", [P]), ("Que faire de cette lettre ? Rédige une réponse sous forme de lettre", [D]), ("Je dois faire une présentation demain", [P]),
    ("Rédige une lettre recommandée de résiliation", [D]), ("Mach mir einen Bericht über die Sorgen der Kunden", [D]), ("Ich brauche einen Brief", [D]), ("Tengo que hacer una carta para el banco", [D]),
    ("Necesito enviar un informe a mi jefe", [D]), ("اعمل تقرير عن المبيعات", [D]), ("أعمل إيه؟ اكتب لي خطاب للبنك", [D]), ("بدي تقرير عن المبيعات", [D]), ("اعمل ملف اكسل جديد", [S])], ids=short)
def test_a_wish_beside_those_words_still_counts(text, want):
    assert CAP.needs(text) == want


# ---------- slides about a web page ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "8 slides, our web shop's results in Q3", "4 slides on the hero section test results", "One slide with a chart of button clicks by country", "6 slides for the board about our mobile sales",
    "5 slides about CSS for beginners", "3 slides on our Angular training", "4 slides with the pagination test results for the management team"], ids=short)
def test_slides_about_a_page_are_a_presentation(text):
    assert CAP.needs(text) == [P]


@pytest.mark.parametrize("text", [
    "3 slides in the carousel with autoplay", "3 slides on the homepage carousel", "5 slides on mobile, 3 on desktop", "two slides with buttons and arrows", "4 slides in React with lazy loading",
    "3 slides about our team in the hero section", "one slide with a chart in the page", "3 slides, the text overlaps", "2 slides on hover"], ids=short)
def test_slides_of_a_page_are_none(text):
    assert CAP.needs(text) == []


def test_files_that_are_attached_are_no_files_asked_for():
    from meshpool_harness import file_net as FN
    note = "\n\nAttached files (in this chat's folder): SAP_FBL3N_export.xls, plant.ppt, lease.pdf"
    assert FN.wanted("what have i got here, is any of this usable?? need rent and the Q3 numbers" + note) == []
    assert FN.wanted("Make a short memo from these" + note) == [D] and FN.wanted("Make a workbook of the rents" + note) == [S]


def test_a_long_message_is_still_read_quickly():
    t = time.perf_counter()
    for x in ("like a " * 30_000 + "b.docx add", "translation of " * 15_000, "que faire " * 20_000, "3 slides on " * 20_000, "@a " * 60_000, "x.docx add " * 20_000, "ترجمة " * 40_000, "مثل ملف " * 25_000):
        CAP.needs(x), CAP.edits(x)
    assert time.perf_counter() - t < 6
