"""PR 6, A4: a wish for a deck, a report, a workbook or a PDF counts in Arabic, French, German and Spanish as it does in
English (found.md c1, c15; pr5's two edits), ordinary messages in those languages bring no office tools, and a Code chat's
notes name no office tool the chat does not have. Rules and a scripted model only; no network."""
import re

import pytest

from meshpool_harness import capabilities as CAP
from tests.test_found_a2 import KINDS, ask, chat, proj  # noqa: F401
from tests.test_look_review import Model
from tests.test_phase2_routes import OfficeMCP

D, P, S, F = "document", "presentation", "spreadsheet", "pdf"
# (what the person writes, the same in English, what both ask for)
WANTED = [
    # Arabic, formal and Egyptian or Gulf
    ("اكتب تقرير من خمس صفحات عن المبيعات", "write a five page report on the sales", [D]),
    ("عايز تقرير وورد عن الربع الثالث", "I want a Word report on the third quarter", [D]),
    ("محتاج مذكرة من صفحة واحدة للإدارة", "I need a one-page memo for management", [D]),
    ("اكتبلي خطاب للبنك بطلب تأجيل القسط", "write me a letter to the bank asking to delay the instalment", [D]),
    ("اعمل عرض تقديمي من ست شرائح للمستثمرين", "make a presentation of six slides for the investors", [P]),
    ("عايز سلايد واحدة فيها رسم بياني", "I want one slide with a chart", [P]),
    ("جهز بوربوينت عن خطة 2027", "prepare a PowerPoint on the 2027 plan", [P]),
    ("محتاجين شرائح لاجتماع يوم الأحد", "we need slides for Sunday's meeting", [P]),
    ("اعمل ملف اكسل فيه المبيعات الشهرية", "make an Excel file with the monthly sales", [S]),
    ("أنشئ جدول بيانات للميزانية", "create a spreadsheet for the budget", [S]),
    ("سوي لي شيت إكسل للمصاريف", "make me an Excel sheet for the expenses", [S]),
    ("حوّل هذا إلى PDF", "turn this into a PDF", [F]),
    ("عايز الفاتورة دي بي دي اف", "I want this invoice as a PDF", [F]),
    ("اكتب تقريراً وعرضاً تقديمياً عن المشروع", "write a report and a presentation on the project", [P, D]),
    ("اعمل تقرير وورد وملف إكسل بالأرقام", "make a Word report and an Excel file with the numbers", [D, S]),
    # French
    ("Rédige un rapport Word de cinq pages", "write a five page Word report", [D]),
    ("Peux-tu écrire une lettre à la banque ?", "can you write a letter to the bank?", [D]),
    ("Prépare une note d'une page pour la direction", "prepare a one-page memo for management", [D]),
    ("Fais une présentation de six diapositives", "make a presentation of six slides", [P]),
    ("Il me faut un diaporama pour lundi", "I need a slideshow for Monday", [P]),
    ("J'ai besoin d'une diapo avec un graphique", "I need a slide with a chart", [P]),
    ("Crée un tableur avec les ventes par mois", "create a spreadsheet with the sales by month", [S]),
    ("Fais-moi un fichier Excel des cotisations", "make me an Excel file of the dues", [S]),
    ("Convertis ça en PDF", "convert this to PDF", [F]),
    ("Le tribunal veut un rapport de cinq pages maximum avec les tableaux, et six slides pour l'assemblée des créanciers.",
     "The court wants a report of five pages at most with the tables, and six slides for the creditors' meeting.", [P, D]),
    # German
    ("Schreib einen Bericht über das dritte Quartal", "write a report on the third quarter", [D]),
    ("Ich brauche ein Word-Dokument mit den Bedingungen", "I need a Word document with the terms", [D]),
    ("Bitte einen Brief an die Bank schreiben", "please write a letter to the bank", [D]),
    ("Erstelle eine Präsentation mit sechs Folien", "create a presentation with six slides", [P]),
    ("Mach mir eine Folie mit einem Diagramm", "make me a slide with a chart", [P]),
    ("Ich möchte eine Excel-Tabelle mit den Umsätzen", "I want an Excel sheet with the sales", [S]),
    ("Erstell eine Tabellenkalkulation für das Budget", "create a spreadsheet for the budget", [S]),
    ("Wandle das in ein PDF um", "turn this into a PDF", [F]),
    # Spanish
    ("Escribe un informe de cinco páginas sobre las ventas", "write a five page report on the sales", [D]),
    ("Necesito una carta para el banco", "I need a letter for the bank", [D]),
    ("Redacta un documento de Word con las condiciones", "write a Word document with the terms", [D]),
    ("Haz una presentación de seis diapositivas", "make a presentation of six slides", [P]),
    ("Quiero una diapositiva con un gráfico", "I want a slide with a chart", [P]),
    ("Crea una hoja de cálculo con las ventas", "create a spreadsheet with the sales", [S]),
    ("Prepárame un Excel con los gastos del mes", "prepare me an Excel with the expenses of the month", [S]),
    ("Convierte esto en PDF", "convert this to PDF", [F]),
    # mixed, and a wish with no verb
    ("عايز slide واحدة فيها chart", "I want one slide with a chart", [P]),
    ("اعملي report عن المبيعات please", "make me a report on the sales please", [D]),
    ("Mach mal ein paar slides für den call morgen", "make a few slides for the call tomorrow", [P]),
    ("Haz un deck para los inversores", "make a deck for the investors", [P]),
    ("محتاج الـ deck بالفرنسي", "I need the deck in French", [P]),
    # typing mistakes, no accents, no hamza, stretched and marked letters
    ("redige un raport word sur les ventes", "write a word report on the sales", [D]),
    ("fais une presentaion de 6 diapos", "make a presentation of 6 slides", [P]),
    ("cree un fichier exel des ventes", "create an excel file of the sales", [S]),
    ("erstelle eine praesentation zum budget", "create a presentation on the budget", [P]),
    ("haz una presentacion de 6 diapositvas", "make a presentation of 6 slides", [P]),
    ("اعمل تقريـــر عن المبيعات", "make a report on the sales", [D]),
    ("أُكتُب تَقريراً عن المبيعات", "write a report on the sales", [D]),
    ("اعمل عرض تقديمى عن المشروع", "make a presentation on the project", [P]),
    ("اعمل ملف ايكسيل بالمصاريف", "make an Excel file with the expenses", [S]),
    # found while repairing: other ways to ask, a greeting or a question before the wish, a file sent with it, no verb at all
    ("Pourriez-vous préparer un rapport pour le conseil ?", "could you prepare a report for the board?", [D]),
    ("J'ai pas de fichier, fais une présentation sur le café", "I have no file, make a presentation on coffee", [P]),
    ("Le rapport est joint. Fais une présentation de six diapos", "The report is attached. Make a presentation of six slides", [P]),
    ("Könntest du bitte den Quartalsbericht schreiben", "could you please write the quarterly report", [D]),
    ("Ich brauche einen Bericht und sechs Folien", "I need a report and six slides", [P, D]),
    ("Convertis rapport.docx en PDF", "convert report.docx to PDF", [F]), ("Hola, ¿me preparas un informe con estos datos?", "hello, can you prepare a report with this data?", [D]),
    ("كيف حالك؟ محتاج تقرير عن الربع الثالث", "how are you? I need a report on the third quarter", [D]),
    ("هل يمكنك إعداد تقرير عن المبيعات", "can you prepare a report on the sales", [D]), ("المطلوب: عرض تقديمي من ٦ شرائح", "needed: make a presentation of 6 slides", [P]),
    ("أحتاج مذكرة بصفحة واحدة عن هذا الخطاب", "I need a one-page memo about this letter", [D]), ("أريد مستحقاتهم في ملف إكسل", "I want an Excel file with their dues", [S]),
    ("شريحة واحدة فيها رسم بياني", "one slide with a chart", [P]), ("Trois diapos sur les ventes", "3 slides on the sales", [P]),
    ("Eine Folie mit einem Diagramm", "one slide with a chart", [P]), ("بوربوينت عن القهوة", "PowerPoint on coffee", [P]),
]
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
# Near misses: a word of the tables is in it, a wish for a file is not (some give a file in English: here they must not)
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


@pytest.mark.parametrize("text,english,want", WANTED, ids=[w[0][:40] for w in WANTED])
def test_a_wish_counts_as_the_same_wish_in_english(text, english, want):
    assert sorted(CAP.needs(english)) == sorted(want), "the bar is what English gives"
    assert sorted(CAP.needs(text)) == sorted(want)


@pytest.mark.parametrize("text,english", ORDINARY, ids=[w[0][:40] for w in ORDINARY])
def test_an_ordinary_message_asks_for_no_file(text, english):
    assert CAP.needs(english) == [] and CAP.needs(text) == []
    assert not CAP.edits(text)


@pytest.mark.parametrize("text", NEAR)
def test_a_word_of_the_tables_alone_asks_for_no_file(text):
    assert CAP.needs(text) == []


@pytest.mark.parametrize("text", [
    "عدّل الخلية B4 في plan.xlsx", "Corrige la faute sur la diapositive 3 de board.pptx",
    "غيّر العنوان في board.pptx", "ضيف عمود للضريبة في sales.xlsx", "Ajoute une colonne TVA dans sales.xlsx",
    "Supprime la dernière diapositive de board.pptx", "Ändere Zelle B4 in plan.xlsx", "Füge in sales.xlsx eine Spalte für die Steuer hinzu",
    "Cambia el título en board.pptx", "Añade una columna de IVA en sales.xlsx",
    "غير العنوان في board.pptx", "افتح plan.xlsx وغير المبلغ في B4", "ممكن تعدل التاريخ في memo.docx", "شيل آخر صفحة من memo.docx", "ترجم memo.docx للإنجليزي",
    "Peux-tu supprimer la colonne C de sales.xlsx ?", "Mets à jour les totaux dans sales.xlsx", "Kannst du in sales.xlsx die Spalte C löschen?", "Übersetze memo.docx ins Englische",
    "¿Puedes cambiar el título de board.pptx?", "Traduce memo.docx al inglés"])
def test_a_change_to_a_named_file_is_an_edit_and_nothing_new(text):
    assert CAP.edits("Change cell B4 in plan.xlsx") and CAP.needs("Change cell B4 in plan.xlsx") == []
    assert CAP.edits(text) and CAP.needs(text) == []


@pytest.mark.parametrize("text", [
    "الفواتير غير المدفوعة في sales.xlsx كام؟", "البيانات غير صحيحة في sales.xlsx", "ماذا حدث في plan.xlsx؟", "غيرت العنوان في board.pptx", "من غير المجموع في sales.xlsx كام",
    "لخص memo.docx", "Welche andere Blätter hat sales.xlsx?", "Ich habe plan.xlsx geändert", "Wie kann ich in sales.xlsx eine Spalte löschen?", "¿Qué cambia entre a.xlsx y b.xlsx?",
    "¿Cuál es la fila más baja de sales.xlsx?", "J'ai modifié sales.xlsx hier", "Comment ajouter une colonne dans sales.xlsx ?", "Résume memo.docx",
    "Corrige le bug dans report.py", "عدل الكود في main.py", "What is the total in Edita results 2025.xlsx?"])
def test_a_word_that_only_looks_like_a_change_is_no_edit(text):
    """"غير" is also "not", "حدث" also "happened", "andere" is not "ändere"; done is not asked, and how to do it is a question."""
    assert not CAP.edits(text) and CAP.needs(text) == []


@pytest.mark.parametrize("text", ["ما هو أعلى رقم في sales.xlsx؟", "Quel est le total dans sales.xlsx ?", "Was steht in board.pptx?",
                                  "¿Qué dice board.pptx?", "Fais une présentation à partir de sales.xlsx", "اعمل عرض تقديمي من sales.xlsx"])
def test_a_question_about_a_named_file_or_a_new_file_from_it_is_no_edit(text):
    assert not CAP.edits(text)
    assert CAP.needs(text) == ([P] if "sales.xlsx" in text and re.search("présentation|تقديمي", text) else [])


def test_every_arabic_noun_the_tool_lists_know_is_known_here():
    """agent/toolset.py decides the tools of a Work chat, this file those of a Code chat and the notes: one list of words."""
    from meshpool_harness.agent import toolset as TS
    nouns = {  # one real word for each alternative of toolset._AR, asked for with a making verb
        D: ["خطاب", "رسالة", "سيرة ذاتية", "سيرتي الذاتية", "سي في", "مذكرة", "مقترح", "بيان صحفي", "ملف وورد", "مستند وورد", "خطبة", "تقرير",
            "كلمة ترحيب", "خطة", "عقد", "اتفاقية", "محضر", "جدول أعمال", "سياسة", "دليل", "شهادة", "توصية", "وثيقة", "مستند", "إنذار", "إقرار",
            "طلب إجازة", "استقالة", "جواب", "نشرة", "برنامج", "فاتورة", "عرض سعر", "نموذج", "مقال", "إعلان"],
        P: ["عرض تقديمي", "عرض بوربوينت", "بوربوينت", "باوربوينت", "برزنتيشن", "بريزنتيشن", "شرائح", "شريحة", "سلايد", "سلايدات"],
        S: ["اكسل", "ايكسل", "اكسيل", "جدول بيانات", "ميزانية", "موازنة", "جدول", "كشف", "قائمة أسعار", "جرد", "حسابات"]}
    kind = {D: "document", P: "deck", S: "workbook"}
    plain = getattr(TS, "_plain")
    for cap, words in nouns.items():
        for rx in TS._AR_RX[kind[cap]]:                       # a word toolset learns later has to be added above and there
            assert any(rx.search(plain(w)) for w in words)
    assert [w for cap, words in nouns.items() for w in words if any(rx.search(plain(w)) for rx in TS._AR_RX[kind[cap]])
            and cap not in CAP.needs("اعمل لي " + w)] == []


@pytest.mark.parametrize("text", ["how do I sort a list in python?", "fix the failing test in cart.py", "صلح الخطأ في cart.py",
                                  "refactor the report module and run the tests"])
def test_words_only_ever_add(text):
    """What English gave stays: a word in another language takes nothing away."""
    assert CAP.needs(text) == []
    for english, want in [("make a deck on coffee", [P]), ("write a memo about the launch", [D]), ("export the results as xlsx", [S])]:
        assert CAP.needs(f"{english}\n\n{'شكرا'}") == want and CAP.needs(f"Bonjour, {english}") == want


def test_a_long_pasted_brief_that_names_tables_and_files_asks_for_what_it_asks():
    brief = ("Voici le contexte.\n" + "La table clients et le fichier ventes_2026.csv sont dans le dossier. Le rapport annuel est joint.\n" * 40
             + "\nFais une présentation de six diapositives.")
    assert P in CAP.needs(brief) and S not in CAP.needs(brief) and F not in CAP.needs(brief)


def test_a_long_message_is_read_quickly():
    import time
    t = time.perf_counter()
    for x in ("ا" * 200_000, "é" * 200_000, "تقرير " * 30_000, "rapport " * 30_000):
        CAP.needs(x), CAP.edits(x)
    assert time.perf_counter() - t < 5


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
@pytest.mark.parametrize("text", ["write a five page Word report on the sales", "Rédige un rapport Word de cinq pages sur les ventes",
                                  "اكتب تقرير وورد من خمس صفحات عن المبيعات", "Schreib einen Bericht über das dritte Quartal",
                                  "Escribe un informe de cinco páginas sobre las ventas"])
def test_a_wish_for_a_report_gets_the_office_tools_in_any_language(proj, monkeypatch, text, kind):  # noqa: F811
    listed, _ = sent(proj, monkeypatch, text, kind)
    assert "edit_office_file" in listed or "make_document" in listed, listed


def test_the_tools_and_their_notes_come_with_the_message_that_wants_a_file(proj, monkeypatch):  # noqa: F811
    """A Code chat that began with code is told of the office tools when it gets them: with a later wish, and at once
    when the first message names an office file."""
    m = Model(monkeypatch, [])
    s = chat(proj, KINDS[1])
    s.agent.mcp = OfficeMCP(proj, s.id)
    office = {f"mcp__meshpool_office__{k}" for k in ("edit_office_file", "make_deck")}
    assert "edit_office_file" not in ask(s, m, "fix the failing test in cart.py")
    said = ask(s, m, "Rédige un rapport Word sur les ventes")
    assert "make_document" in said and office <= {t["function"]["name"] for t in m.bodies[-1]["tools"]}
    m2 = Model(monkeypatch, [])
    s2 = chat(proj, KINDS[1])
    s2.agent.mcp = OfficeMCP(proj, s2.id)
    assert "edit_office_file" in ask(s2, m2, "what is the total in sales.xlsx")
    assert office <= {t["function"]["name"] for t in m2.bodies[0]["tools"]}
