"""PR 6, A4: what a message asks for (capabilities.needs and edits). The rules know English. Tables of Arabic, French, German and Spanish
words were tried in three rounds and read "don't change this file" as a wish to change it each time; they are a proposal now (found.md
c1, c15). Here: what they read wrongly asks for nothing, the English the tables broke, and a Code chat whose notes name no office
tool it does not have. Rules and a scripted model only; no network."""
import re

import pytest

from meshpool_harness import capabilities as CAP, file_net as FN
from tests.test_found_a2 import KINDS, ask, chat, proj  # noqa: F401
from tests.test_look_review import Model
from tests.test_phase2_routes import OfficeMCP

D, P, S = "document", "presentation", "spreadsheet"
# (what the person writes, the same in English): neither brings an office tool
ORDINARY = [
    ("صباح الخير", "good morning"), ("شكرا جزيلا، ممتاز", "thank you very much, great"), ("كم عاصمة لأستراليا؟", "how many capitals has Australia?"),
    ("ما هي عاصمة فرنسا؟", "what is the capital of France?"), ("اشرح لي الفرق بين الربح والإيراد", "explain the difference between profit and revenue"),
    ("ازاي أكتب تقرير كويس؟", "how do I write a good report?"), ("لخص هذا التقرير", "summarize this report"),
    ("اقرأ هذا العرض وقل لي رأيك", "read this presentation and tell me what you think"), ("فين غلطة الكود في main.py؟", "where is the mistake in main.py?"),
    ("أصلح الخطأ في ملف app.py", "fix the bug in app.py"), ("اكتب دالة تجمع رقمين في بايثون", "write a function that adds two numbers in Python"),
    ("اعمل صفحة ويب لمحل ورد", "make a web page for a flower shop"), ("عندي عرض من شركة تانية، أقبله؟", "I have an offer from another company, should I take it?"),
    ("Bonjour, ça va ?", "hello, how are you?"), ("Merci, c'est parfait", "thanks, that's perfect"),
    ("Quelle est la capitale de l'Australie ?", "what is the capital of Australia?"), ("Comment rédiger un bon rapport ?", "how do I write a good report?"),
    ("Résume ce rapport", "summarize this report"), ("Explique cette présentation", "explain this presentation"),
    ("Corrige le bug dans report.py", "fix the bug in report.py"), ("Écris une fonction qui trie la table users", "write a function that sorts the table users"),
    ("Pourquoi le test de la classe Rapport échoue ?", "why does the test of the class fail?"), ("Quel est le rapport entre les deux ?", "what is the link between the two?"),
    ("Crée une page web pour un fleuriste", "create a web page for a florist"), ("Fais une note vocale plus courte la prochaine fois", "make a shorter voice message next time"),
    ("Guten Morgen", "good morning"), ("Danke, das passt so", "thanks, that's fine"), ("Was ist die Hauptstadt von Australien?", "what is the capital of Australia?"),
    ("Wie schreibe ich einen guten Bericht?", "how do I write a good report?"), ("Fass diesen Bericht zusammen", "summarize this report"),
    ("Behebe den Fehler in main.py", "fix the bug in main.py"), ("Schreib eine Funktion, die zwei Zahlen addiert", "write a function that adds two numbers"),
    ("Lege eine Tabelle in der Datenbank an", "create a table in the database"), ("Mach das Fenster breiter", "make the window wider"),
    ("Buenos días", "good morning"), ("Gracias, perfecto", "thanks, perfect"), ("¿Cuál es la capital de Australia?", "what is the capital of Australia?"),
    ("¿Cómo escribo un buen informe?", "how do I write a good report?"), ("Resume este informe", "summarize this report"),
    ("Arregla el error en main.py", "fix the bug in main.py"), ("Escribe una función que sume dos números", "write a function that adds two numbers"),
    ("Crea una tabla en la base de datos", "create a table in the database"), ("Haz una página web para una floristería", "make a web page for a florist"),
]
# Near misses: it speaks of a report, a letter or a workbook, and asks for no file
NEAR = ["J'ai préparé un rapport, relis-le", "Ich habe einen Bericht erstellt, was meinst du?", "كتبت تقرير امبارح ومش عاجبني", "Mon chef a rédigé un rapport hier",
        "How do I build rapport with a client?", "Create rapport between the two teams", "Give me tips to build rapport with customers", "Fais-moi un résumé de ce rapport",
        "Mach mir eine Zusammenfassung von diesem Bericht", "Haz un resumen del informe", "اعمل ملخص للتقرير ده", "Je veux savoir ce que dit le rapport", "Ich möchte wissen, was im Bericht steht",
        "Quiero saber qué dice el informe", "عايز أفهم التقرير", "Écris une fonction qui compte les lettres", "Schreib eine Funktion, die den Bericht einliest", "اكتب دالة تقرأ التقرير",
        "اكتب برنامج يجمع رقمين", "اعمل جدول في قاعدة البيانات", "اعمل خطة لإصلاح الكود", "اكتب رسالة commit", "أنا أعمل في شركة والتقرير متأخر", "سؤال حول التقرير", "محتاج شريحة موبايل",
        "اعمل تحليل لشرائح العملاء", "التقرير لا يعمل", "خطاب من أبي", "Ne fais pas de fichier, réponds ici : quel est le total du rapport ?", "Mach keine Datei, sag mir nur, was der Bericht kostet",
        "No hagas un archivo, dime solo el total del informe", "لا تعمل ملف، قولي بس المجموع", "C'est une folie, fais quelque chose", "Il faut que je lise le rapport", "Mon document Word ne s'ouvre pas",
        "ملف الاكسل مش بيفتح", "Par rapport à hier, fais mieux", "Corrige la fonction rapport() dans main.py", "Refactorise src/rapport/index.ts", "One page on the site is slow",
        "Slides with videos play slowly", "Two slides with charts are missing", "Presentation on Monday went well", "The report names no date and no preparer", "تسوية البنك أكتوبر 2026.xlsx",
        "ترجم للإنجليزي: نعتذر عن التأخير في إرسال التقرير، وسيصلكم مع الملاحق المطلوبة"]
# Sentences of the fourth review: the first ones ask that nothing is changed or made, the others are questions and talk
NOTHING = """Ne touche pas à claim7.xlsx, dis-moi juste le total
N'ajoute rien à claim7.xlsx, contrôle les totaux
Ne corrige pas lettre.docx, liste-moi les fautes
Sans modifier claim7.xlsx, dis-moi si le total est juste
Vérifie claim7.xlsx sans rien modifier
Ändere nichts in claim7.xlsx, prüf es nur
Ändere claim7.xlsx nicht, prüf nur die Summen
Korrigiere brief.docx nicht, zeig mir nur die Fehler
Prüf claim7.xlsx, ohne etwas zu ändern
No cambies claim7.xlsx, solo revísalo
No modifiques nada en claim7.xlsx, dime el total
Revisa claim7.xlsx sin cambiar nada
ما تغيرش حاجة في claim7.xlsx، راجعه بس
ماتغيرش claim7.xlsx، قولي المجموع بس
لا تغير claim7.xlsx، راجعه فقط
لا تعدل على claim7.xlsx، أعطني المجموع
بلاش تعدل claim7.xlsx، راجعه بس
من غير ما تعدل claim7.xlsx قولي فيه غلط ولا لأ
راجع claim7.xlsx بدون تعديل
لا تحذف أي صف من claim7.xlsx
اوعى تغير claim7.xlsx، ده متوقع
Check claim7.xlsx without changing anything
Do not touch claim7.xlsx, only tell me the total
Pas de fichier Word, écris-le ici
Ne crée pas de présentation, réponds ici
Bitte kein Word-Dokument erstellen, antworte hier
No me hagas una presentación, respóndeme aquí
ما تعملش اكسل، قولي المجموع هنا
متعمليش ملف وورد، اكتبي هنا
لا تعمل عرض، جاوبني هنا
لا أريد ملف وورد، اكتب الرد هنا
مش محتاج تقرير، بس قولي النتيجة
بلاش باوربوينت، اكتبهم هنا
بدون ما تعمل خطاب، قولي أكتب إيه
لا تعدل على مستخلص رقم 7.xlsx، راجع المجموع بس وقولي مظبوط ولا لأ
راجع المجموع في مستخلص رقم 7.xlsx بس من غير ما تغير حاجة
بلاش تغير حاجة في مستخلص رقم 7.xlsx، راجعه بس
راجع مستخلص رقم 7.xlsx وماتعدلش فيه حاجة
متعدلش في مستخلص رقم 7.xlsx، راجعه بس
ما تمسحش حاجة من مستخلص رقم 7.xlsx
المدير عايز يعرف مين غير claim7.xlsx
قبل ما اعدل claim7.xlsx، العزل المفروض يبقى كام؟
لو عدلت claim7.xlsx هيأثر على المستخلص 6؟
إزاي أغير الخط في letter.docx؟
إزاي أضيف صف في claim7.xlsx من غير ما أبوظ المعادلات؟
Wie ändere ich die Schrift in brief.docx?
¿Cómo cambio la fuente en carta.docx?
هبعت claim7.xlsx للاستشاري عشان يعدله
Bevor ich claim7.xlsx ändere, wie hoch ist die Summe?
قولي ايه اللي محتاج يتعدل في claim7.xlsx، من غير ما تعدله
Peux-tu me dire si le rapport est parti ce matin ?
J'ai besoin d'aide avec une lettre que je ne comprends pas
J'ai besoin que tu m'expliques un rapport
Il me faut une réponse rapide : la lettre est-elle valable ?
Fais-moi un point sur une lettre que j'ai reçue
Crée un rappel pour le rapport de lundi
Prépare-moi à une présentation devant le conseil
Écris-moi ce que tu penses d'un rapport pareil
Ich brauche deine Meinung zu einem Bericht
Ich brauche Hilfe bei einer Präsentation morgen
Mach eine Erinnerung für den Bericht am Montag
Erstelle eine Liste der Fehler im Bericht hier im Chat
Schreib mir, was an einem Brief wie diesem stört
Ich möchte einen Brief verschicken, was kostet das Porto?
Necesito ayuda con una carta del banco
Haz un comentario sobre un informe de la competencia
Necesito una opinión sobre una presentación
Crea un recordatorio para una presentación el lunes
Quiero un café mientras leo un informe
اعمل تذكير بموعد تقرير الاثنين
عايز رأيك في تقرير وصلني من المدير
محتاج مساعدة في عرض تقديمي بكرة
اعملي ملخص سريع هنا للتقرير
ممكن تقرير الشهر اللي فات كان فيه غلط؟
عايز أبعت خطاب بالبريد المسجل
اكتب لي سطرين عن تقرير البنك في الشات
محتاج تقرير الطبيب قبل السفر؟
لازم أسلم تقرير بكرة ومش عارف أبدأ منين
راجع memo.docx، فيه أي حاجة لازم تتغير؟
الموظف الجديد عدل sales.xlsx، المجموع لسه صح؟
سارة عدلت sales.xlsx، شوفي الفرق
محمد حذف صفين من sales.xlsx، ده يأثر على الإجمالي؟
في حد عدل sales.xlsx بعد ما خلصت؟
لو غيرت السعر في sales.xlsx هيحصل إيه للربح؟
إيه اللي هيتغير لو مسحت الصف الأخير من sales.xlsx؟
ما تغيرش حاجة في sales.xlsx، بس قولي المجموع
لا تعدل sales.xlsx، فقط أخبرني بالمجموع
بلاش تعدل sales.xlsx، عايز أفهم الأرقام بس
قبل ما أعدل sales.xlsx، إيه رأيك في الأرقام؟
أنا عدلت sales.xlsx، راجعه تاني
لقد عدلت sales.xlsx، ما المجموع الآن؟
الملف sales.xlsx اتعدل امبارح، المجموع كام؟
Ne modifie pas ventes.xlsx, donne-moi juste le total
Si je supprime la ligne 5 de ventes.xlsx, que devient le total ?
Mon collègue corrige ventes.xlsx en ce moment, attends
Paul modifie ventes.xlsx chaque lundi, à quoi sert cet onglet ?
J'ai modifié ventes.xlsx, le total est-il bon ?
Ändere nichts an umsatz.xlsx, sag mir nur die Summe
Bitte umsatz.xlsx nicht ändern, nur die Summe nennen
Wenn ich Zeile 5 in umsatz.xlsx lösche, was passiert mit der Summe?
Ich lösche gerade Zeilen in umsatz.xlsx, stimmt die Summe noch?
Meine Kollegin korrigiert umsatz.xlsx gerade
No cambies nada en ventas.xlsx, solo dime el total
No modifiques ventas.xlsx, explícame la caída
Si borro la fila 5 de ventas.xlsx, ¿qué pasa con el total?
Ana corrige ventas.xlsx los lunes, ¿para qué sirve la hoja 2?""".splitlines()


@pytest.mark.parametrize("text,english", ORDINARY, ids=[w[0][:40] for w in ORDINARY])
def test_an_ordinary_message_asks_for_no_file(text, english):
    assert CAP.needs(english) == [] and CAP.needs(text) == []
    assert not CAP.edits(text)


@pytest.mark.parametrize("text", NEAR)
def test_a_word_like_report_alone_asks_for_no_file(text):
    assert CAP.needs(text) == []


@pytest.mark.parametrize("text", NOTHING)
def test_what_asks_for_no_file_and_no_change_starts_nothing(text):
    """No note "This message changes a file that exists", and no second turn to save a file nobody wanted (file_net)."""
    assert not CAP.edits(text) and CAP.needs(text) == [] and FN.wanted(text) == []


def test_files_that_are_attached_are_no_files_asked_for():
    note = "\n\nAttached files (in this chat's folder): SAP_FBL3N_export.xls, plant.ppt, lease.pdf"
    assert FN.wanted("what have i got here, is any of this usable?? need rent and the Q3 numbers" + note) == []
    assert FN.wanted("Make a short memo from these" + note) == [D] and FN.wanted("Make a workbook of the rents" + note) == [S]


# ---------- what the model is sent ------------------------------------------------------------------------------------------
def sent(proj, monkeypatch, text, kind):  # noqa: F811
    """(tool names the first request lists, every office tool its messages name)."""
    m = Model(monkeypatch, [])
    s = chat(proj, kind)
    s.agent.mcp = OfficeMCP(proj, s.id)
    ask(s, m, text)
    listed = {t["function"]["name"].rsplit("__", 1)[-1] for t in m.bodies[0].get("tools") or []}
    words = " ".join(str(x.get("content")) for x in m.bodies[0]["messages"])
    office = set(OfficeMCP(proj, s.id).tools)
    return listed & office, {n for n in office if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", words)}


@pytest.mark.parametrize("text", ["fix the failing test in cart.py", "what does main.py do and who calls it", "صلح الخطأ في main.py",
                                  "Ajoute un test pour main.py"])
def test_a_code_chat_is_told_of_no_office_tool_it_does_not_have(proj, monkeypatch, text):  # noqa: F811
    listed, named = sent(proj, monkeypatch, text, KINDS[1])
    assert named - listed == set()


@pytest.mark.parametrize("kind", KINDS, ids=["work", "code"])
def test_a_wish_for_a_report_gets_the_office_tools(proj, monkeypatch, kind):  # noqa: F811
    listed, _ = sent(proj, monkeypatch, "write a five page Word report on the sales", kind)
    assert "edit_office_file" in listed or "make_document" in listed, listed


def test_the_tools_and_their_notes_come_with_the_message_that_wants_a_file(proj, monkeypatch):  # noqa: F811
    """A Code chat that began with code is told of the office tools when it gets them: with a later wish, and at once
    when the first message names an office file."""
    m = Model(monkeypatch, [])
    s = chat(proj, KINDS[1])
    s.agent.mcp = OfficeMCP(proj, s.id)
    office = {f"mcp__meshpool_office__{k}" for k in ("edit_office_file", "make_deck")}
    assert "edit_office_file" not in ask(s, m, "fix the failing test in cart.py")
    said = ask(s, m, "Write a Word report on the sales")
    assert "make_document" in said and office <= {t["function"]["name"] for t in m.bodies[-1]["tools"]}
    m2 = Model(monkeypatch, [])
    s2 = chat(proj, KINDS[1])
    s2.agent.mcp = OfficeMCP(proj, s2.id)
    assert "edit_office_file" in ask(s2, m2, "what is the total in sales.xlsx")
    assert office <= {t["function"]["name"] for t in m2.bodies[0]["tools"]}
