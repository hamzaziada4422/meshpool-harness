"""What a message needs a harness to be able to make, and which harnesses can make it.

A chat asking for a PowerPoint must get one, whichever agent the chat runs on: the chat checks every message here (not
only the first), gives the agent the tools and a plain note that it can do it, and hands the chat over, with its
history, to an agent that can when the current one cannot. Only when no agent Meshpool has can do it does the chat say
so (see ui/agent_api.Session._capability_turn).

needs() is plain rules, no model call: a file type named outright (PowerPoint, ppt, xlsx, Word document) counts on its
own; a general word (deck, slides, report, spreadsheet, PDF) counts with a request to make something ("make", "need",
"turn this into"). A false positive costs little: the agent gets office tools it does not use. Arabic, French, German and
Spanish are read through the same rules: _english() puts their words for these things in English first.
"""
from __future__ import annotations

import functools
import re
import unicodedata

# capability -> (what the user calls it, how Meshpool's office tools make it)
CAPS: dict[str, tuple[str, str]] = {
    "presentation": ("PowerPoint presentations", "as said below"),
    "document": ("Word documents", "make_document"),
    "spreadsheet": ("Excel workbooks", "a script that writes the workbook with live formulas (skill excel-model), "
                                       "then recalc_and_read"),
    "pdf": ("PDF files", "make_pdf"),
}
OFFICE = frozenset(CAPS)

# A file type named outright: enough on its own.
_STRONG = {
    "presentation": r"power ?points?|pptx?s?|keynotes?|google slides|slide ?decks?|pitch ?decks?|slideshows?",
    # "docx" alone, not "doc" or "docs": in a code chat "docs" means documentation (docs/, "update the docs")
    "document": r"word (?:docs?|documents?|files?)|docxs?|google docs?",
    # 0.0.34: "make me a DCF for Edita" names no file type; a DCF or a valuation model is a workbook all the same
    "spreadsheet": r"excel(?: (?:files?|workbooks?|sheets?|models?))?|xlsx?s?|google sheets?|dcfs?|"
                   r"discounted cash ?flows?|valuation models?|three[- ]statement models?|lbo models?",
    "pdf": r"pdfs?",
}
# A general word: counts when the message asks for something to be made.
_WEAK = {
    # "an exhibit" is a consulting slide; "Exhibit B to the agreement" is part of a contract, not a slide
    "presentation": r"decks?|slides?|presentations?|exhibits?(?!\s+(?:[a-h]|\d{1,2}|[ivx]+|to)\b)",
    "document": r"documents?|doc|memos?|reports?|proposals?|one[- ]pagers?|one[- ]page (?:summary|summaries|brief|"
                r"briefs|overview)|briefs?|letters?|white ?papers?",
    "spreadsheet": r"spreadsheets?|workbooks?|financial models?|trackers?",
    "pdf": r"",
}
_MAKE = re.compile(r"\b(make|makes|making|create|creating|build|building|generate|produce|prepare|put together|draft|"
                   r"write|design|turn (?:this|it|that|these|them|[\w().-]+(?: [\w().-]+){0,3}) into|convert|export|save (?:it )?as|needs?|wants?(?! to know)|asked for|"
                   r"give me|send me|can you do|could you do|help me (?:make|build|create|with))\b", re.I)
_READ_ONLY = re.compile(r"\b(read|open|summari[sz]e|what(?:'s| is) in|explain|review|look at|check) (?:this|the|my|"
                        r"attached|that)\b", re.I)


# A how-to or explain question, or a request for a summary, is about reading, not making, unless it names a making verb.
_QUESTION = re.compile(r"^\W*(?:how (?:do|can|should|would|could|to)\b|what(?:'s| is| are| does)\b|why\b|explain\b|where\b)", re.I)
_SUMMARY = re.compile(r"\b(?:summary|summaries|summari[sz]e|tl;?dr|overview) ?(?:of|for)?\b", re.I)
_DO_MAKE = re.compile(r"\b(make|create|build|generate|produce|prepare|put together|draft|write|design|convert|export|"
                      r"turn (?:this|it|that|these|them) into|save (?:it )?as)\b", re.I)


def _rx(words: str) -> re.Pattern | None:
    """A whole word that is not part of a path or a file name: "report" in report.py, "docs" in docs/index.md and
    "slides" in src/slides/ name code, not a file to make. ".docx" on its own still counts."""
    return re.compile(r"(?<![a-z0-9/\\])(?:" + words + r")(?![a-z0-9])(?![./\\]\w)", re.I) if words else None


_STRONG_RX = {k: _rx(v) for k, v in _STRONG.items()}
_WEAK_RX = {k: _rx(v) for k, v in _WEAK.items()}
SEP = "\n\n​"                       # notes only the model sees follow this (pace.SEP)


# ---------------------------------------------------------------------------------------------- the same in other languages
# The words of a request for a file in French, German, Spanish and Arabic, and the English word that stands for them in the
# rules above and below. They only ever add: what the message gives as it is written stays (needs, edits). A row is
# (English, pattern); the first row that fits wins. Written as one writes them: _fold() takes accents off both sides.
_FILM = r"(?! (?:vom|von|für|fürs|auf|am|aufs|zum)(?: \w+){0,2} (?:handy\w*|smartphone|display|tablet|fenster|pool|teich|backblech|salat|abdecken|einpacken))"      # to stick on a phone
_FILE_NOUN = r"(?:fichier|document|doc|classeur|datei|dokument|kopie|archivo|documento|copia|hoja)"
_LATIN = [
    # where the result goes: the file that is named stays as it is (edits)
    ("in a new file", rf"(?:dans|en|in|als|comme) (?:(?:une?|ein\w{{0,2}}) )?(?:nouve(?:au|lle|l)|neue\w?|nuev[oa]|autre|andere\w?|separate\w?|eigene\w?|otr[oa]) {_FILE_NOUN}|(?:dans|en) una? {_FILE_NOUN} (?:nuev[oa]|separe|a part|aparte)"),
    ("in your reply", r"(?:dans|en|in|a|zu) (?:ta|votre|la|tu|su|deiner|der|ihrer|eurer) (?:reponse|respuesta|antwort)|zur antwort|(?:dans le|en el|im) chat"),
    # "don't make a file"; "I want to know"; a summary of a file is an answer, not that file once more
    ("don't make a file", r"ne (?:fais|cree|genere|redige|produis)[rsz]? pas (?:de |d'|un )?(?:nouveau )?(?:fichier|document)s?|sans (?:creer|faire) de fichiers?|"
                          r"(?:mach|erstell|schreib)e? (?:mir )?keine? (?:neuen? )?(?:datei|dokument)(?:en|e)?|no (?:hagas|crees|generes|escribas) (?:un |ningun )?(?:archivo|documento)s?"),
    # what to do with a file, or that one does something with it oneself: "je fais quoi ?", "je fais une présentation demain", "mach dir keine Sorgen"
    ("do", r"(?:dois |doit |peux |vais )?fai(?:s|t|re|sons) quoi|(?:que|quoi|qu'est-ce qu(?:e |'))(?: ?(?:dois|puis|peut|faut|doit|veux)(?:-\w+)?| ?(?:je|on|tu|nous)(?: \w+)?)? ?fai(?:s|t|re)(?! (?:une?|des|un)\b)|"
           r"(?:je (?:fais|prepare|redige|cree|vais (?:faire|preparer|rediger|creer|ecrire))|j'ecris)(?!-)|(?:dois-je|faut-il) (?:\w+ )?(?:faire|ecrire|rediger|preparer)|(?:voy|vas|va|van) a (?:hacer|dar|escribir|preparar)|"
           r"¿ ?(?:tengo|tenemos|hay) que (?:hacer|escribir|redactar|preparar)|(?:muss|mussen|muessen|soll|sollen) (?:ich|wir|man) [^.,;:?!\n]{1,60} (?:schreiben|machen|erstellen|vorbereiten)|fai(?:s|re|tes) (?:bonne|mauvaise|belle|une? bonne|une? mauvaise) (?:presentation|figure|impression)|"
           r"was (?:(?:soll|kann|muss|darf|sollen|konnen|konnten|koennen|wollen) )?(?:(?:ich|man|wir|du) )?mach(?:e|en|t|st)?|was (?:soll|kann|muss|darf|sollen|können) (?:ich|man|wir) [^.,;:?!\n]{1,60}? machen|ich (?:mache|schreibe|erstelle)|mach(?:e|en|t)? (?:dir|euch|ihnen|sie sich|uns) (?:\w+ )?(?:keine?n?|nichts|nix)|"
           r"(?<!tengo )(?<!tienes )(?<!tenemos )(?<!hay )que (?:(?:puedo|debo|podemos|debemos|tengo que|hay que|se puede) )?hac(?:er|es)(?! (?:una?|el|la|los|las)\b)"),
    # one that is posted
    ("post", r"(?:envi|mand|recib|recog)(?:ar|ir|er) (?:una |la |mi )?carta(?: \w+)? certificada|(?:envoyer|poster|recevoir) (?:une |la |ma )?lettre (?:en )?recommande\w*|(?:necesit|quier)\w+ (?:firmar|leer|abrir|recoger|encontrar|imprimir|revisar|entender)"),
    ("want to know", r"(?:je |j'|on |ich |wir |me )?(?:veux|veut|veulent|voudrais|aimerais|möchten?|will|wollen|quier(?:o|e|en)|quisiera|gustaria)(?: \w+){0,2} (?:savoir|comprendre|wissen|verstehen|saber|entender)|(?:ich |wir )(?:will|wollen|möchten?) [^.,;:?!\n]{1,60}? (?:verstehen|wissen|lesen)"),
    ("", r"(?:resumes?|resumen(?:es)?|zusammenfassung(?:en)?|syntheses?)(?: (?:de|du|del|des|von|der|vom|zu|zum|sobre))?(?: d'| l'| (?:ce|cet|cette|ces|la|le|les|el|los|las|dem|den|das|"
         r"dies\w{1,2}|este|esta|mon|ma|mi|notre|unser\w{0,2}|mein\w{0,2}) )\w+|(?:resumes?|resumen|zusammenfassung|synthese) (?:de|du|del|des|von|vom|zum|sobre) \w+"),
    ("did", r"(?:j'ai|tu as|on a|(?:nous )?avons|(?:vous )?avez|ils ont)(?: deja| bien)? (?!besoin)\w+e"),
    # "faire", "hacer" and "machen" that make nothing, "quiere decir" ("means"), cards to play with
    ("do", r"(?:fai(?:s|re|tes)|haz(?:me|nos|lo)?|hag(?:a|an)|hac(?:er|es|e)) (?:(?:les?|la|las?|los|des|du|une?|el) )?(?:clic|click|courses|attention|semblant|confiance|menage|cuisine|vaisselle|lit|plein|"
           r"sport|queue|pause|sieste|signe|defiler|caso|falta|scroll|zoom|cola|fila|ejercicio|deporte|trampas?|compras?|cama|cena|comida|maletas?|siesta|pausa)|"
           r"mach(?:e|en|st)?(?= [^.,;:!?\n]{1,60} (?:ab|auf|zu|aus|an|weg|leiser|lauter|sauber|kaputt)(?:[.,;:!?\n]|\s*$))"),
    ("means", r"qui(?:ere|eren|so) decir"),
    ("play cards", r"(?:jug\w+|jueg\w+|baraj\w+)(?: (?:a|al|de|con|las?|unas?|nuestras|mis)){0,3} cartas|cartas? (?:del? )?(?:tarot|poker|naipes|baraja|la baraja|uno|juego|juegos|memoria|vinos|menu|restaurante|astral)"),
    # making verbs
    ("write", r"redige[rsz]?(?:-(?:moi|nous))?|ecri(?:s|re|vez)(?:-(?:moi|nous))?|schreib(?:e|en|st)?|verfass(?:e|en)?|escrib(?:e|es|a|an|ir|irme|eme|enos)|redact(?:a|as|ar|e|ame|arme)(?:l[oa]s?)?|escrib(?:e|ir)(?:me|nos)?l[oa]s?"),
    ("make", r"(?:fai(?:s|re|tes)|cree[rsz]?|preparez?|preparer(?= (?:une?|les?|la|des|mon|ma|notre|cet?|cette|\d+|deux|trois|six)\b)|genere[rsz]?|elabore[rsz]?|etabli(?:s|r|ssez)|realise[rsz]?|produi(?:s|re|sez)|concevoir)(?:-(?:moi|nous))?|mach(?:e|en|st)?|"
             r"erstell(?:e|en|st)?|(?:vor)?bereite[nt]?|erzeug(?:e|en)|generier(?:e|en)|entw(?:irf|erfen)|haz(?:me|nos|lo)?|hag(?:a|an)(?:me|nos)?|hac(?:es|er(?:me|nos)?)|cre(?:a|as|ar|ame|anos|arme)|"
             r"(?:prepar|gener|elabor|disen)(?:a|as|ar|ame|arme|anos|en)(?:l[oa]s?)?|crea(?:me|nos|r)?l[oa]s?"),
    ("need", r"il (?:me |nous |lui |leur )?(?:faut|faudrait)(?! qu)(?! (?!avoir|obtenir|recevoir)(?:(?:la|le|les|lui|leur|nous|vous|en|y|se|aussi|juste) |l'|s'|d'abord )?(?!une\b)\w+(?:er|ir|re)\b)|(?<!pas )besoin|(?:je |on )?(?:veux|veut|voudrai[st])(?! dire)|veulent|voulons|voudrions|j'aimerais|souhait(?:e|ons|ent|erais)|"
             r"brauch(?:e|en|t)|benötig(?:e|en|t)|möcht(?:e|en)|ich will|wir wollen|wollen wir|hätten? gern\w*|necesit(?:o|a|an|amos)|quier(?:o|e|en)|queremos|quisiera(?:mos)?|me gustaria"),
    ("give me", r"(?:donne|envoie|envoye)[rz]?-(?:moi|nous)|(?:gib|schick) (?:mir|uns)|(?:dame|danos)(?= (?:una?|el|la|los|las)\b)|manda(?:me|nos)|envia(?:me|nos)"),
    ("save as", r"(?:enregistre|sauvegarde|speicher|guarda)\w{0,3}(?: \w+){0,3} (?:en|als|como|au format)"),
    ("convert", r"(?:converti(?:s|r|ssez)|transforme[rsz]?|exporte[rsz]?)(?:-(?:moi|le|la))?|wandle|wandeln?|umwandeln|konvertier(?:e|en)|exportier(?:e|en)|conviert(?:e|elo|eme)|convertir(?:lo|me)?|exporta(?:r|lo|me)?"),
    # a change to a file that is there (edits)
    ("change", r"(?:ajoute|supprime|enleve|retire|modifie|corrige|remplace|insere|renomme|deplace|trie|filtre|formate|surligne|arrondi[st]?|raccourci[st]?)[rsz]?|tradui(?:s|re|sez)|met(?:s|tre|tez) a jour|"
               r"(?:änder|lösch|ersetz|korrigier|aktualisier|entfern|sortier|verschieb|formatier|übersetz|kürz|ergänz|rund|markier|(?:hinzu|ein)?füg)(?:e|en)?|benenne|"
               r"(?<!que )(?:cambi|añad|agreg|elimin|borr|corrig|corrij|correg|reemplaz|sustitu[iy]|actualiz|modific|insert|orden|filtr|traduc|traduzc|rellen|quit|renombr|redonde|acort)(?:a|e|ar|er|ir)(?:me|lo|la)?|editar|editame"),
    ("put", r"met(?:s|tre|tez)|pon(?:er|lo|la|los|las|me)?|pasa(?:r|lo|la|los|me)|(?:pack|setz|stell)(?:e|en)?"),
    # what is asked for
    ("word document", r"word-?(?:dokument|datei|vorlage|text)(?:e|en|s)?|docs? word|(?:fichiers?|documents?|archivos?|documentos?)(?: de)? word|(?:en|als|im|au format|formato) word|(?:notes?|lettres?|rapports?|memos?|courriers?|comptes?[- ]rendus?|cartas?|notas?|informes?) word"),
    ("powerpoint", r"power ?point-?(?:folien?|präsentation(?:en)?|datei(?:en)?|vorlagen?)"), ("pdf", r"pdf-?datei(?:en)?"),
    ("presentation", r"pr(?:ä|a|e)sent\w{1,3}ion(?:en|es|s)?(?! (?:du|de la|de notre|de mon|del|vom|unseres) (?:bebe|baby|nouveau-ne|babys))|diaporamas?"),
    ("slides", r"diapos?|diaposi?ti?v[aeo]s?|(?:titel|schluss|start|agenda)?folien"),
    ("one slide", r"(?:eine[rn]?|pro) (?:\w+ )?(?:titel|schluss)?folie" + _FILM), ("the slide", r"(?:die|der|dieser?|letzten?|ersten?) (?:\w+ )?(?:titel|schluss)?folie" + _FILM),
    ("excel", r"exc?ell?(?:-?(?:tabelle|datei|liste|blatt|mappe|arbeitsmappe|vorlage|auswertung|übersicht|modell|sheet)(?:n|en|s)?)?|ecxel"),
    ("spreadsheet", r"tableurs?|feuilles? de calcul|classeurs?|hojas? de calculo|planillas?|tabellenkalkulation(?:en)?|arbeitsmappen?"),
    ("memo", r"notes? (?:de (?:synthese|service)|d'(?:information|une page)|de \w+ pages?|interne|pour (?:la direction|le conseil|le comite))|aktennotiz|vermerk|memorandos?|(?:une?|ein(?:e[nm])?|das|le|el) memorandum|"
             r"nota (?:interna|informativa|de \w+ paginas?)"),
    ("report", r"comptes?[- ]rendus?|\w{0,15}bericht(?:e|s|en)?|informes?(?![-'])(?! (?:le|la|les|moi)\b)|reportes?(?! (?:le|la|les)\b)"),
    ("letter", r"reponse (?:a la|au|a un|a une|a ce|a cette|a sa|a leur) (?:lettre|courrier)|respuesta a (?:la|una|su) carta|antwort auf (?:den|das|einen|ihren) (?:brief|schreiben)|(?<!toutes )lettres?|courriers?(?! elec)|brief(?:e|es|en)|anschreiben|cartas?"),
    ("proposal", r"propuestas?|(?:proposition|offre) commerciale|angebotsschreiben"),
    ("document", r"documentos?|dokument(?:e|en|s)?"),
    ("function", r"fonctions?|funktion(?:en)?|funcion(?:es)?|clases?|klassen?|requetes?|abfragen?|consultas?|methodes?|metodos?"),
    # a file they have, and where the figures come from
    ("attached", r"(?:ci-)?joint(?:e|s|es)?|en (?:piece jointe|annexe)|im anhang|anbei|angehängt|beigefügt|beiliegend|adjunt[oa]s?"),
    ("based on", r"basee?s? sur|basierend auf|auf (?:der )?basis|basad[oa]s? en"),
    ("from", r"a partir (?:du|de|d')|d'apres|depuis|ausgehend von|aus"), ("about", r"sur|über|sobre"), ("in the", r"im"), ("in", r"dans|en"),
    ("one", r"une?|ein(?:e|en|er|es)?|una"), ("3", r"deux|trois|quatre|cinq|sept|huit|dix|zwei|drei|vier|fünf|sechs|sieben|acht|zehn|dos|tres|cuatro|cinco|seis|siete|ocho|diez"),
    ("the", r"cet?|cette|ces|le|la|les|mon|ma|mes|notre|nos|der|die|das|den|dem|dies\w{1,2}|mein\w{0,2}|unser\w{0,2}|el|los|las|mis?|nuestr[oa]s?|est[eao]s?"),
    # a question or a wish to have something explained
    ("how many", r"combien|cuant[oa]s?|wie ?viele?"),
    ("how to", r"comment(?= (?:je |on |tu )?\w+(?:er|re|ir)\b| (?:dois|puis|peut|est)-)|wie(?= (?:schreib|mach|erstell|verfass|kann|soll|bereit|funktionier))|como(?= (?:escrib|hag|hac|pued|deb|se |cre|prepar|redact))"),
    ("explain", r"expli(?:que[rz]?|ca|came)(?:-(?:moi|nous))?|erklär(?:e|en)?"), ("why", r"pourquoi|warum|wieso|por que"), ("where", r"ou (?:est|sont)|wo (?:ist|sind|steht)|donde"),
    ("what is", r"(?:que|was|quel(?:le)?s?|cual(?:es)?) (?:est|sont|ist|sind|steht|bedeutet|es|son|dit|dice|significa)|qu'est-ce qu\w{1,2}"),
    ("like", r"comme|wie|como|igual que|genauso wie|selon le modele de"),
]
_AR_SAID = [                                            # may carry "and", "so" in front, and who it is for behind
    ("don't make a file", r"(?:لا|ما|بدون|من غير) ?(?:ما )?ت?(?:عمل|كتب|سوي|نشي|انشاء)\w{0,2} (?:لي )?(?:اي )?ملف(?:ات)?|متعمل\w{0,3} (?:اي )?ملف(?:ات)?"),
    ("in a new file", r"(?:(?:في|الي|ك) ?)?(?:ملف|نسخة|مستند|وثيقة) (?:جديد|منفصل|مستقل|اخر|تاني)ة?"),
    ("in your reply", r"(?:هنا )?(?:في|ب|ل|الي|علي) ?(?:ال)?(?:رد(?:ك|كم)?|اجابت?ك?|جوابك|شات|محادثة|دردشة)(?!\.\w)"),
    ("change", r"(?:(?:من ال)?ممكن|يمكن\w{0,3}|تقدر\w?|تستطيع\w?|بامكانك|ارجو|يرجي|برجاء|الرجاء|رجاء)(?: منك)? (?:تعديل|تغيير|تصحيح|تحديث|اضافة|حذف|استبدال|تنسيق|اختصار)"),
    # "what do I do with ...?", "do I have to write ...?"
    ("do", r"هل (?:انا )?(?:لازم|يجب|المفروض|ضروري|علي)(?: ان)? [ان](?:كتب|عمل|جهز|حضر|سلم|قدم)|[اتن]?(?:عمل|سوي|كتب)(?: (?:فيه?ا?|معاه?ا?|بيه?ا?|انا|دلوقتي))? (?:ايه|ايش|شو|وش|ازاي)|(?:ايه|ايش|شو|وش|ماذا) (?:ممكن |لازم |المفروض |راح |بدي |اقدر )?[اتن](?:عمل|سوي|كتب)"),
    # "I want to see the sales in an Excel sheet"
    ("need", r"(?:عايز|عاوز|محتاج|اريد|ابغي|ابغا|ابي|ودي|حاب|بد|نفس)\w{0,2}(?: ان)? [ان]?شوف\w{0,2}(?= [^.,;:،؛؟?!\n]{1,60} (?:في|علي) (?:(?:ملف|شيت|جدول|عرض) )?(?:اي?كسي?ل|وورد|(?:باور|بور) ?بوي?نت))"),
    ("want to know", r"(?:عايز|عاوز|محتاج|اريد|ابغي|ابغا|ابي|ودي|حاب|بد|نفس)\w{0,2}(?: ان)? [ان]?(?:عرف|فهم|قرا|شوف|سال|راجع|تاكد)\w{0,2}"),
    ("", r"(?:ملخص|تلخيص|لخص)\w{0,3}(?: (?:عن|من))?(?: (?:هذا|هذه))? \w+"),
    ("make", r"(?:ارجو|يرجي|برجاء|الرجاء|ممكن|يمكن\w{0,3}|تقدر\w?|تستطيع\w?|مطلوب|عايز\w?|عاوز\w?|اريد|محتاج\w{0,2})(?: منك)? (?:اعداد|كتابة|انشاء|تصميم|تجهيز|تحضير|عمل)"),
    ("write", r"[اتن]كتب"), ("make", r"(?<!انا )[اتن]عمل(?! (?:في|لدي|مع)\b)|[تن]?(?:جهز|صمم)|(?<!من )[تن]?حضر(?! (?:ال)?(?:اجتماع|جلسة|حفل))|[اتن]نشيء?|ن?سوي?|تسوي(?!ه)|صغ|ابني?(?= ?لي)|"
                                      r"طلع|اعد(?! (?:قراء|المحاول|محاول|تشغيل|كتاب|صياغ|النظر))"),
    ("need", r"عايز(?:ة|ين)?|عاوز(?:ة|ين)?|محتاج(?:ة|ين)?|[ان]حتاج|[اني]ريد|ابغ[يا]|نبغي|(?<!من )(?<!عن )(?<!مع )(?<!الي )ابي|نبي|بد(?:ي|نا)|(?:(?:ال)?مطلوب|ممكن)(?= ?:| (?:عرض|تقرير|ملف|شيت|سلايد|مذكرة|خطاب))"),
    ("change", r"[تن]?غير(?! (?:ال)?(?:م(?!بلغ|جموع|بيعات|يزاني|حتو|كان|عادل|خطط|صروف)|صحيح|ذلك|كاف|قابل|دقيق|واضح|نشط|خاضع|ضروري))(?<!من غير)|(?<!ما )(?<!ماذا )(?<!اللي )(?<!الذي )[تن]?حدث|"
               r"[تن]?(?:عدل|صحح|صلح|بدل|رتب|ترجم|نسق|لون(?= ال))|ا?[تن]?(?:حذف|مسح|ستبدل|ضيف|ضف|ختصر|نقل|جعل)|شيل|زود|زد|خلي|حط|ضع|كبر|صغر|املا"),
    ("give me", r"(?:ا?عط|اد)ي?ني|هات(?:لي)?|(?:ارسل|ابعت|ابعث)ي? ?(?=لي|لنا)"),
    ("convert", r"حول(?=(?:ه|ها|لي)\b)|(?<=\n)حول|حول(?= .{1,60} (?:الي|ل) ?(?:ملف )?(?:pdf|word|excel|power|بي دي|وورد|اكسل|بور|باور|عرض))"),
]
_AR_THING = [                                           # may carry "and", "with", "for" and "the" in front
    ("word document", r"وورد|(?:ملف|مستند|وثيقة) (?:ال)?ورد"),
    ("presentation", r"عرضا? (?:ال)?(?:تقديميا?|(?:باور|بور) ?بوي?نت)|عروض تقديمية|(?:باور|بور) ?بوي?نت|ب[او]?ري?زي?نتي?شن"),
    ("slides", r"(?:شرائح|شريح(?:ة|تين)|سلايد(?:ات|ين|ز)?)(?! (?:ال|لل)?(?:عملاء|عميل|موبايل|جوال|اتصال|انترنت|سوق|مجتمع|دخل|ضريب|سكان|عمر|لحم|زبائن))"),
    ("report", r"تقرير|تقارير"), ("memo", r"مذكر(?:ة|تين)"), ("proposal", r"مقترح"), ("excel", r"اي?كسي?ل"), ("spreadsheet", r"جد(?:ول|اول) بيانات|شيت"),
    ("letter", r"خطاب(?!ات)|رسالة(?! (?:خطا|نصية|واتس|ايميل|بريد|sms|commit|صوتية|ترحيب))"), ("financial model", r"نموذج (?:ال)?مالي"),
    ("document", r"سير(?:ة|تي) (?:ال)?ذاتية|سي ?في|بيان صحفي|خطبة|وثيقة|مستند(?!ات)"), ("pdf", r"بي ?دي ?اف|بدف"),
    ("function", r"دالة|فنكشن|كلاس|استعلام"),
]
_AR_REST = [
    ("like", r"(?:مثل|زي)(?! ما\b)|(?:ب?نفس|علي) (?:ال)?(?:شكل|تنسيق|نمط|غرار|طريقة)|شبه"),
    ("attached", r"(?:ال)?مرفق(?:ة|ات)?"), ("based on", r"بناء علي"), ("from", r"من"), ("about", r"عن|علي"), ("in", r"في"), ("the", r"هذا|هذه"), ("one", r"واحدة?"),
    ("3", r"ثلاثة?|تلات|اربعة?|خمسة?|ستة?|سبعة?|ثماني?ة?|تسعة?|عشرة?"),
    ("how many", r"كم"), ("how to", r"ازاي|شلون|كيف(?:ية)?(?! (?:ال)?(?:حال|صحة|اخبار))"), ("explain", r"(?:اشرح|وضح)(?:ي|لي)?"), ("why", r"ليه|ليش|لماذا"),
    ("where", r"فين|وين|اين"), ("what is", r"(?:ما|ايه|ايش|شو) (?:هو|هي|هذا|معني|الفرق)"),
]
# agent/toolset.py's other nouns. English has none of them, and each means more than a file: they count right behind
# "make" or "write" only, and never in a message about code.
_AR_ALSO = {
    "document": r"كلمة(?= (?:ل|عن |في |بمناسب|ترحيب|شكر|افتتاح|تخرج))|خطة|عقد|اتفاقية|محضر|جدول اعمال|سياسة|دليل|شهادة|توصية|انذار|اقرار|طلب(?= (?:اجازة|استقالة|نقل|وظيفة|توظيف|سلفة))|"
                r"استقالة|جواب(?! (?:ال|عن|علي))|نشرة|برنامج(?= (?:ال)?(?:حفل|مؤتمر|ندوة|رحلة|زيارة|تدريب|يوم|معرض|ورشة)|\s*$)|فاتورة|عرض سعر|نموذج(?! (?:تعلم|لغوي|ذكاء))|مقال|اعلان",
    "spreadsheet": r"ميزانية|موازنة|جدول(?! (?:مقارن|بسيط|في (?:ال)?رد|اعمال|ضرب))|كشف|قائمة اسعار|جرد|حسابات(?! (?:مستخدم|للمستخدم|جديد|علي))",
}
_AR_CODE = re.compile(r"كود|بايثون|برمج|دالة|دوال|اختبار|تطبيق|موقع|صفحة ويب|قاعدة (?:ال)?بيانات|\b(?:python|java\w*|html|css|sql|api|react|code|app)\b|\.(?:py|jsx?|tsx?|go|rs|java|html|css|sql)\b".translate(
    {0x629: "ه"}), re.I)


def _fold(t: str) -> str:
    """One form for letters people write in several ways: no accents or vowel signs (German umlauts as ae, oe, ue, so
    that "ändere" is not "andere"), أ إ آ as ا, ة as ه, ى as ي, no stretched or invisible letters."""
    t = unicodedata.normalize("NFC", t).translate({0xE4: "ae", 0xF6: "oe", 0xFC: "ue", 0xC4: "Ae", 0xD6: "Oe", 0xDC: "Ue", 0xDF: "ss", 0x2019: "'"})
    t = re.sub(r"[\u0300-\u036f\u0640\u064b-\u065f\u0670\u200c-\u200f\u202a-\u202e\u2066-\u2069]", "", unicodedata.normalize("NFKD", t))
    return t.translate({0x629: "ه", 0x649: "ي", 0x671: "ا", 0x6A9: "ك", 0x6CC: "ي"})


def _rows(rows: list, before: str = "", after: str = "") -> tuple[re.Pattern, list]:
    each = "|".join(f"(?P<w{i}>{_fold(words)})" for i, (_, words) in enumerate(rows))
    return re.compile(rf"(?<!\w){before}(?:{each}){after}(?!\w)", re.I), [en for en, _ in rows]


_TONGUES = [_rows(_LATIN), _rows(_AR_SAID, "[وف]?", "(?:ي|وا?|لي|لنا|يلي|ولي|ه|ها|هم|ني)?"),
            _rows(_AR_THING, "[وف]?[بكل]?(?P<the>ال|(?<=ل)ل)?", "(?:ا|ي|ين|ان|ه|ك|نا|ات)?"), _rows(_AR_REST, "[وف]?")]
_ALSO_RX = {en: re.compile(rf"\b(make|write)(?: (?:لي|لنا|me))? (?:{_fold(words)})(?:ا|ي|ين)?(?!\w)") for en, words in _AR_ALSO.items()}
_RAPPORT = re.compile(r"(?<!par )(?<!quel est le )(?<!quoi le )(?<!vois pas le )(?<!vois le )(?<!quel )(?<!aucun )(?<!\w)rap?ports?(?!\w)(?! (?:entre|qualite|with|between))", re.I)     # "build rapport" is English
_FRENCH = re.compile(r"(?<!\w)(?:une?|les?|des|du|de|pour|avec|ce|mon|notre|moi|fais|redige[rz]?)(?!\w)", re.I)


# "ترجمة", a translation, is no "translate" ("ترجم"), but asked for politely it is: "ممكن ترجمة letter.docx". Its last letter tells, before _fold.
_AR_NOUN = re.compile(r"(?<!\w)((?:(?:من ال)?ممكن|يمكن\w{0,3}|تقدر\w?|تستطيع\w?|بإ?ا?مكانك|[أا]رجو|يرجى|برجاء|الرجاء|رجاء)(?: منك)? )?(?<!\w)[وفبكل]{0,2}(?:ال)?ترجم(?:ة|ات)(?!\w)")
_TRANSLATION = re.compile(r"\btranslation(?: (?!in\b|from\b)\w+){0,4}? ([\w()-]+\.(?:xlsx?|xlsm|docx?|pptx?)(?!\w))")
# The Arabic for "change it" is also the one for "he changed it": who, when or why in front, or the person who did it, tells. A name can be
# any word, so it needs more: "yesterday", or a question about the change right after it.
_AR_VERBS = r"(?:غير|عدل|صحح|صلح|بدل|رتب|ترجم|نسق|لون|حذف|مسح|نقل|زود|حدث|شال|حط|ا?ضاف|اختصر|استبدل)"
_AR_ROLE = "(?:مدير|رئيس|محاسب|زميل|شريك|عميل|زبون|موظف|مهندس|دكتور|استاذ|محامي|مراجع|سكرتير)"
_AR_DONE = re.compile(r"(?<!\w)(?<!يا )(?:(?:مين|امتي|متي|ليه|ليش|لماذا)(?: (?:اللي|الذي|هو|هي))?|من(?= (?:عدل|صحح|صلح|بدل|رتب|حذف|مسح))|من (?:اللي|الذي)|"
                      rf"ال{_AR_ROLE}(?:ه|ين)?|{_AR_ROLE}(?:ي|تي|نا|تنا)|(?:اخو|ابو|اخت|ام|ابن|بنت|مرات|جوز|صاحب|صديق)(?:ي|يا|ك)|(?:هو|هي|هم|حد|احد|شخص)(?: (?:اللي|الذي))?)"
                      rf" {_AR_VERBS}(?:ت|وا|ته|ه|ها)?(?!\w)|"
                      rf"(?:^|(?<=[\n,;:،؛؟?!])|(?<=\. ))\s*(?!(?:من|في|علي|الي|عن|شكرا|تمام|طيب|اوك\w*|بس|كمان|ايضا|ثم|بعدين|بعدها|اولا|ثانيا|الان|دلوقتي|رجاء|برجاء|فضلا|نعم|ايوه|ممكن|لازم|يا|لو)\b)[\u0621-\u064a]+(?: [\u0621-\u064a]+)? {_AR_VERBS}(?:ت|وا)?"
                      r"(?= (?:[^.,;:،؛؟?!\n]|\.(?=\w)){1,80}(?: (?:امبارح|امس|البارح\w*|من (?:يوم|يومين|اسبوع|شهر)|(?:ال)?(?:اسبوع|شهر) (?:اللي فات|الماضي))|[،,.] ?و?(?:راجع|شوف|بص|قول|قل|اشرح|وضح|فهم)))")
_OPINION = re.compile(r"(?<!\w)(?:راجع|راي\w*|هل|دقيق\w?|دقه|صحيح\w?|قيم|افحص|ملاحظات\w*)(?!\w)")


@functools.lru_cache(maxsize=8)
def _english(t: str) -> str:
    """t with the words of the tables above in English: "Rédige un rapport Word" is "write one report Word". Of a very
    long paste the start and the end: that is where the request stands, and it is read before every message goes out."""
    t = t if len(t) <= 40_000 else t[:20_000] + "\n" + t[-20_000:]
    t = re.sub(r"(?<=\w{3})(?<!résum)(?<!resum)ée?s?(?!\w)", "ed", unicodedata.normalize("NFC", t))     # "j'ai préparé" is done, "prépare" is asked
    for verb, en in (("حول", "convert"), ("غير", "change")):               # with its sign the verb, not "about" or "not"
        t = re.sub(rf"(?<!\w)[وف]?{verb[:2]}\u0651[\u064b-\u0650]?{verb[2]}(?=ها?|ي|لي|\s)", f" {en} ", t)
    t = re.sub(r"(?<!\w)(?:من|مين)(?: (?:اللي|الذي))?  ?change ", " did ", t)                               # "من غيّر ...؟"
    t = _AR_NOUN.sub(lambda m: f"{m[1] or ''}{'ترجم' if m[1] else ' translation'}", t)
    t = _AR_DONE.sub(" did ", "\n" + _fold(t))
    if _FRENCH.search(t):
        t = _RAPPORT.sub("report", t)
    for rx, names in _TONGUES:
        t = rx.sub(lambda m, names=names: ("the " if "the" in rx.groupindex and m["the"] else "") + names[int(m.lastgroup[1:])], t)
    if not _AR_CODE.search(t):
        for en, rx in _ALSO_RX.items():
            t = rx.sub(rf"\1 {en}", t)
    return t if _OPINION.search(t) else _TRANSLATION.sub(r"translation of \1", t)


# A word, then name characters, then an office extension. The match may start only where a run of name characters
# starts, so one long run (a pasted blob) is scanned once, not once per character: linear, not quadratic.
_FILE = re.compile(r"(?<![\w .()-])[ .()-]*\w[\w .()-]*\.(?:xlsx?|xlsm|docx?|pptx?)(?![\w])", re.I)
_EDIT = re.compile(r"\b(add|raise|lower|change|fix|update|replace|edit|modify|rename|delete|remove|insert|set|correct|"
                   r"adjust|increase|decrease|fill|append|reformat|format|sort|filter|swap|highlight|translate|"
                   r"proofread|tidy|clean up|shorten|rewrite|tweak|bump|apply)\b", re.I)
_NEW = re.compile(r"\b(new|another|fresh|from scratch|create|build|generate|make|produce|draft|design|put together|"
                  r"turn (?:this|it|that|these|them) into|convert|export|save (?:it )?as)\b", re.I)


def edits(text: str) -> bool:
    """The message changes an office file that exists ("In inventory.xlsx add a Value column"): a named .xlsx, .docx or
    .pptx with an edit verb and no ask for a new file. That is edit_office_file's job (or python on the file), never
    the engines that build a file from nothing (make_spreadsheet, make_deck: minutes and many model calls)."""
    t = str(text or "").split(SEP)[0]
    return _edits(t) or _edits(_english(t)) and not _QUESTION.search(_english(t))


# "A memo like last quarter.docx and a translation of the letter": that file is the pattern for a new one. Not "I'd like plan.xlsx sorted", nor
# "I like memo.docx, but ...", "it looks like report.docx has two typos".
_LIKE = re.compile(r"(?<!\w)(?<!d )(?<!\bI )(?<!\bwe )(?<!\bthey )(?<!\bboth )(?<!\breally )(?<!\bdo )(?<!look )(?<!looks )(?<!looked )(?<!seems )(?<!seem )(?<!feels )(?<!sounds )(?<!reads )(?<!appears )"
                   r"(?:like|same (?:form|format|style|layout|structure|look) as)(?: (?!(?:" + _EDIT.pattern[3:-3].strip("()") + r")\b)[^\s,;:،؛]+){0,6}?"
                   r" [^\s,;:،؛]*\.(?:xlsx?|xlsm|docx?|pptx?)(?!\w)", re.I)
_REPLY = r"(?:in|to|into) (?:your|the|this) (?:reply|answer|response|chat)\b"
# The result goes somewhere else than into the file: "add in your reply the five best customers of sales.xlsx", "put a summary of it in a message".
# "In slides 3 and 7" says where in the file.
_ELSEWHERE = re.compile(rf"\b{_REPLY}|\.(?:xlsx?|xlsm|docx?|pptx?)\b[^.\n]* in (?:one )?(?:letter|presentation|memo|report|word document|powerpoint|slides(?! (?:\d|3\b|with\b|where\b)))"
                        r"(?!\w)(?! *\.\w)(?!(?: [\w()-]+){1,3}\.\w)|"
                        r"\b(?:document|excel|spreadsheet|presentation|powerpoint) (?:nouveau|neu|nuevo|جديده?)(?!\w)", re.I)
_CLAUSE = r"(?:[^,;:،؛.!?؟\n]|\.(?=\w))"                    # the dot of a file name ends no sentence
# A second wish, for the reply, beside the change: "fix the typos in memo.docx and list them in your reply"
_TOLD = re.compile(rf"(?:^|[,;:،؛.!?؟\n]\s*|\b(?:and|then|also|et|puis|und|dann|y|luego|e)\s+|(?<!\w)[وف]?(?=[اذقلوشب])|(?=\bwrite\b))(?:(?:please|just|also|then|bitte|puis|dann|luego)\s+)*"
                   r"(?:tell|say|list|give|show|explain|answer|reply|paste|put|write|mention|note|summari[sz]e|report|send|describe|let|name|quote|copy|post|"
                   r"dis|dites|listez?|montre[rz]?|indique[rz]?|note[rz]?|resume[rz]?|cite[rz]?|sag|sagen?|nenn|nenne|liste|zeig|zeige|gib|fass|dime|di|lista(?:lo|la|los|las)?|muestra(?:me)?|indica(?:me)?|resume(?:me)?|enumera(?:lo|la|los|las)?|"
                   r"اذكر\w*|قو?ل\w*|وضح\w*|لخص\w*|رد\w?|بلغ\w*|وري\w*|شرح\w*|بين\w?)(?!\w)"
                   rf"(?:(?! (?:after|once)\b){_CLAUSE}){{0,300}}?\b{_REPLY}(?:(?! (?:after|once)\b){_CLAUSE})*", re.I)
# "Who changed recon.xlsx?", "How many rows does sales.xlsx add a month?" ask about the file and change nothing
_ASKS = re.compile(rf"(?:^|(?<=[.!?؟\n]))\W*(?:how (?:many|much)|who|when (?:did|was|were|does|has|is)|which|what (?:did|was|were|has|changed)|did)\b{_CLAUSE}*(?:[?؟]|$)", re.I)


def _edits(t: str) -> bool:
    if not (_FILE.search(t) and _EDIT.search(t)) or _NEW.search(t):
        return False
    t = _TOLD.sub(" ", t) if _ELSEWHERE.search(t) else t
    return bool(_FILE.search(_LIKE.sub(" ", t)) and _EDIT.search(_ASKS.sub(" ", t))) and not _ELSEWHERE.search(t)


# A file the user already has, named by its type: "the PDF in this folder", "my Excel file from the bank". Not a file
# to make unless the message also asks to make one (Maya: "an invoice (it's the PDF in this folder). How much do I owe
# them?" got the hidden "make this PDF" note, and the reply talked about it).
_HAVE = re.compile(r"\b(?:the|this|that|my|attached|your|their|our)\s+(?:attached\s+)?(?:" + "|".join(_STRONG.values())
                   + r")\b(?=\s+(?:in|on|from|attached|here|above|below|you|i|they|she|he|we|that|which)\b)", re.I)


# A file the user names by its name is one they have: "Which region in orders.xlsx sells most?" asks a question and
# "Write a Word report on orders.xlsx" asks for a document, not a workbook (0.0.36 stress: the first got a workbook it
# did not want, the second a false "No workbook was saved"). A bare ".xlsx" or "an xlsx" still names a type to make.
# The names are the ones r"\w[\w()-]*\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w)" finds, each put out as one space,
# found by a scan instead: that pattern, tried at every letter of a pasted 300,000-character token, took minutes
# (0.0.36 CI). A name ends at the first dot after its first letter, so each dot is looked at once: linear.
_RUN = re.compile(r"[\w().-]+")
_LETTER = re.compile(r"\w")
_NAMED_EXT = re.compile(r"(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w)", re.I)


def _strip_named(t: str) -> str:
    """t with every named file ("orders.xlsx", "(Q3 report).docx") put out as one space."""
    out, last = [], 0
    for run in _RUN.finditer(t):
        pos, end = run.span()
        while True:
            dot = t.find(".", pos, end)
            if dot < 0:
                break
            first, ext = _LETTER.search(t, pos, dot), _NAMED_EXT.match(t, dot + 1)
            if first and ext:                      # from its first letter to the end of the extension
                out += [t[last:first.start()], " "]
                last = pos = ext.end()
            else:                                  # no name ends at this dot: none that starts before it ends later
                pos = dot + 1
    out.append(t[last:])
    return "".join(out)


_INPUT_NAMED = re.compile(r"\b(?:on|from|of|about|using|based on|for|summari[sz]ing|analy[sz]ing|convert|turn|export)\s+(?:the\s+|my\s+|this\s+|"
                          r"that\s+|attached\s+)?(?:file\s+)?\w[\w()-]*\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?![\w])", re.I)
_POINTED = re.compile(r"(?<!\w)@[^@\n]{1,200}?\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w)", re.I)              # "@Documents/Q3 letter.pdf" is one they have
# "a deck from the attached pdf", "a memo based on my Excel file": the type of a file the user has, not one to make
_INPUT_TYPE = re.compile(r"\b(?:on|from|of|about|using|based on|summari[sz]ing|analy[sz]ing)\s+(?:the|this|that|my|attached|"
                         r"your|their|our)\s+(?:attached\s+)?(?:" + "|".join(_STRONG.values()) + r")\b"
                         # "do what Henrik asks for in the brief": it holds the task, and was told to be a Word document to make
                         r"|\b(?:in|from|what)\s+(?:the|this|that|my|his|her|their|our)\s+(?:[\w-]+\s+)?(?:" + _WEAK["document"] + r")\b", re.I)
# "Just tell me, don't make a file": an answer in the chat, whatever else the message names. Only a "no" on a making
# verb counts: "No files attached, use the web" and "I have no files yet" still ask for the deck they name.
_NO_FILE = re.compile(r"\b(?:do not|don'?t|dont|no need to|without)\s+(?:make|making|create|creating|build|building|write|"
                      r"writing|save|saving|produce|producing|generate|generating)\s+(?:me\s+)?(?:a\s+|an\s+|any\s+)?"
                      r"(?:new\s+|other\s+|more\s+)?(?:files?|workbooks?|documents?|spreadsheets?|decks?|excel|word)\b",
                      re.I)
# "An updated version of budget.xlsx", "a translation of brochure.pdf", "a new model based on old_model.xlsx": a new
# file of the named file's type. Counts only when nothing else is asked for ("a Word report based on orders.xlsx" is a
# document).
_DERIVED = re.compile(r"\b(?:(?:versions?|cop(?:y|ies)|translations?|updates?|revisions?|editions?|variants?)\s+of|"
                      r"based on)\s+(?:the\s+|my\s+|this\s+|that\s+|our\s+|attached\s+)?(?:file\s+)?\w[\w()-]*"
                      r"\.(xlsx?|xlsm|docx?|pptx?|pdf)(?!\w)", re.I)
_EXT_CAP = {"xls": "spreadsheet", "xlsx": "spreadsheet", "xlsm": "spreadsheet", "doc": "document", "docx": "document",
            "ppt": "presentation", "pptx": "presentation", "pdf": "pdf"}


# "draft cert, letter and the SFA definitions attached": a clause that ends in "attached" lists what was sent, unless it asks for something
_SENT = re.compile(r"(?:^|(?<=[.;:!?\n]))(?:(?!" + _MAKE.pattern.replace("draft|", r"draft (?:an?|the|me|us|up|this|one)\b|")
                   + r")[^.;:!?\n])*\b(?:attached|enclosed)\b(?=\s*(?:[.;:!?,\n]|$))", re.I)
_ATTACHED = re.compile(r"(?m)^Attached files \(in [^)\n]*\):.*$")


def _no_file(t: str) -> bool:
    """The message says not to make a file, and does not also ask, with a making verb, for a file type by name ("Make
    a PowerPoint on Acme, don't make any other files")."""
    if not _NO_FILE.search(t):
        return False
    rest = _NO_FILE.sub(" ", t)
    if not _MAKE.search(rest):
        return True
    rest = _strip_named(rest)
    return not any(rx and rx.search(rest) for rx in _STRONG_RX.values())


# Code to write, whatever it is about ("Écris une fonction qui compte les lettres")
_CODE_TO_WRITE = re.compile(r"\b(?:make|write|need|give me)(?: me)?(?: (?:one|a|the))?(?: \w+)? functions?\b", re.I)
# Asked for with no verb: the message opens with how many slides or pages ("one slide with a chart", "a two-page memo on
# the lease"), or, in another language, with "presentation about". Not when it goes on to say something of them.
_LEAD = re.compile(r"^\W*(?:(?:please|just|a),? )*(?:(?:one|two|three|four|five|six|seven|eight|nine|ten|single|\d{1,2})[- ](?:\w+ )?(?:slides?(?! (?:rules?|projectors?|doors?|locks?|switch\w*|phones?|valves?|whistles?)\b)|"
                   r"page (?:reports?|memos?|letters?|documents?|briefs?|proposals?))|slides? one|(?:one )?(?:presentation|power ?point|word document|spreadsheet)(?= about))"
                   r" (?:\w+ )?(?:with|on|about|for|showing|that shows?|in|avec|mit|con|من|فيه?ا?)(?!\w)"
                   r"(?!.*(?:\?|؟|\b(?:is|are|was|were|has|have|had|does|do|did|can|not|\w+n't|\w*crash\w*|fail\w*|look\w*|est|sont|ist|sind|es|son|ne|nicht|no|مش|لا)\b))", re.I)
# ... nor when the slides are those of a web page ("3 slides in the carousel with autoplay"): that is code
_WEB = re.compile(r"\b(?:[ck]ar+[ou]+ss?el+s?|swiper|sliders?|hero (?:section|banner|image)|react|vue|svelte|angular|next\.?js|jsx|css|html|dom|div|tailwind|"
                  r"javascript|typescript|lazy[- ]?load\w*|auto[- ]?play\w*|login form|buttons?|navbar|breakpoints?|pagination|viewport|swipe|on (?:mobile|desktop|hover|click|scroll|load)(?=\W*(?:$|[\n,.;]))|"
                  r"in (?:the|our|my) (?:\w+ )?(?:page|website|site|component|section|banner|modal|gallery))\b|سلايدر|كاروسيل", re.I)
# "put this in a Word document": the type named with "in" is asked for, in another language too
_INTO = re.compile(r"\bput\b[^.?!\n]{0,60}\bin (?:one )?(?:word document|excel|power ?point)\b", re.I)


# "5 slides on the React migration for the board": what follows "on" and "about" is the subject, and a board or a chart is no web page. Those words
# are of a page only where they say where the slides stand or how they move.
_SUBJECT = re.compile(r"\bslides? (?:\w+ )?(?:on(?! (?:mobile|desktop|hover|click|load|scroll|swipe)\b)|about|showing|that shows?)\b|\bfor (?:the|our|my|a) (?:\w+ ){0,2}(?:board|committee|c[efot]o|investors?|management|team|"
                      r"meeting|client|customers?|partners?|council|shareholders?)\b|\bslides? (?:\w+ )?with (?:an?|the) (?:\w+ )?(?:chart|graph|table|diagram|timeline|map)\b|"
                      r"\bpage (?:reports?|memos?|letters?|documents?|briefs?|proposals?) (?:on|about|for)\b", re.I)
_ON_PAGE = re.compile(r"\b(?:in|inside|into) (?:the|our|my|an?) (?:[\w-]+ ){0,2}(?:[ck]ar+[ou]+ss?el+s?|swiper|slider|page|website|site|component|section|banner|modal|gallery|dom|div)\b|"
                      r"\bin (?:react|vue|svelte|angular|html|css|jsx)\b|\bon (?:the|our|my) (?:[\w-]+ ){0,2}(?:carousel|swiper|slider|gallery)\W*(?:$|[\n,.;]|with\b)|"
                      r"\bwith (?:[\w-]+ ){0,3}(?:auto[- ]?play|lazy[- ]?load\w*|swipe|pagination|arrows|dots)\b(?! (?:test|results?|figures|numbers|data|performance|usage))|\bon (?:mobile|desktop)\W*(?:$|[\n,.;])", re.I)
_RESULTS = re.compile(r"^\W*(?:\w+ )?slides?(?: \w+)?, (?:our|my|the) [^,.:;?!\n]{0,60}\b(?:results|figures|numbers|sales|plans?|strategy|budget|performance|update|overview|story)\b(?!.*\b(?:is|are|was|were|not|\w+n't)\b)", re.I)


def _lead(t: str) -> bool:
    return bool(_LEAD.search(t) or _RESULTS.search(t)) and not (_ON_PAGE.search(t) if _SUBJECT.search(t) or _RESULTS.search(t) else _WEB.search(t))


# In another language a general word counts only when it is what the verb asks for: "rédige une lettre", "mach mir bitte einen Bericht", "اكتب لي
# تقرير", or the form of the result ("dans un rapport"). "Hazme saber si llegó la carta" and "اكتب لي رأيك في العرض" want no file.
_KIND = {c: re.compile(rf"(?<![\w/\\.])(?:{_STRONG[c]}{'|' + _WEAK[c] if _WEAK[c] else ''})(?!\w)(?![./\\]\w)", re.I) for c in CAPS}
_POLITE = re.compile(r"[,،]? ?(?<!\w)(?:s'il (?:te|vous) plait|stp|svp|bitte(?: mal)?|por favor|porfa|please|لو سمحت\w?|من فضلك|معلش)(?!\w) ?[,،]?", re.I)
_SPLIT = re.compile(r"[,،;؛!?؟\n]|\.(?!\w)")
_ONE = re.compile(r"(?:^|[\s'])(one|an?|two|three|four|five|six|seven|eight|nine|ten|\d{1,3})(?=\s)", re.I)
_OTHER = re.compile(r"(?<![\w-])(?:in|about|from|like|attached|based on|how to|how many|explain|why|where|what is|did|do|in the|in your reply|de|du|des|del|d|von|vom|zu|zum|zur|au|aux|al|mit|avec|con|pour|para|por|fuer|an|auf|bei|nach|by|of|for|to|with|on|"
                    r"et|und|y|e|and|ou|oder|o|or|si|ob|se|que|qu|qui|dass|wenn|quand|cuando|wann|als|ne|pas|nicht|kein\w*|no|sin|sans|ohne|lire|relire|signer|verifier|envoyer|suivre|voir|savoir|saber|leer|llegar|enviar|firmar|ver)(?![\w-])", re.I)
_PREP = re.compile(r"about|from|for|attached|based on|de|du|des|del|d|von|vom|zu|zum|zur|au|a|al|mit|avec|con|pour|para|por|fuer|an|auf|bei|nach|by|of|to|with|on|que|qu|qui|dass|si|ob|se|sans|sin|ohne|in", re.I)
_DRAFT = re.compile(r"(?<!\w)(?:modele|modelo|muster|vorlage|brouillon|borrador|entwurf|ebauche|exemple|ejemplo|projet|version|copie|copia|sorte|texte?|نسخه|مسوده|نموذج|قالب|صيغه|نص) (?:(?:de|d'|du|del|von|fuer|for|from)(?: |(?<=')))?", re.I)
_FORM = re.compile(r"(?:^|[\s-])(?:in|als|like|(?:sous |en )?form[ea]?(?: (?:de|von|d'))?)$", re.I)                     # "in a report", "sous forme de lettre"
_AR_BETWEEN = re.compile(r"(?:ال|لي|لنا|له|لها|منك|كده|بس|بسرعه|حالا|دلوقتي|الان|احسن|افضل|اجمل|اول|نسخه|مسوده|نموذج|قالب|صيغه|نص|مشروع|ملف|كل|and|the|one|3|\d+)$")
_AT_END = re.compile(rf"(?:{_MAKE.pattern[2:].replace(')' + chr(92) + 'b', ')')})(?: (?:kannst|koennen|koenntest|lassen|wuerdest))?\W*$", re.I)
_THEM = re.compile(r"^(?:[- ]?(?:en|in) one|-?(?:the|l[ae]s?|l[oa]s?)|ihn|sie|es|it)?(?:[ -]?(?:me|moi|mir|nous|uns))?\s*(?:$|(?:in|for|to|de|pour|para|avant|antes|bis|fuer|avec|con|mit|heute|aujourd|hoy|vite|schnell|rapid\w*|rapido)(?!\w))", re.I)


_OF_FILE = re.compile(r"(?<!\w)(?:de|du|des|del|von|vom) (?=[\w()-]+\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?!\w))", re.I)


def _object(gap: str, need: bool) -> bool:
    """What stands between a verb and a kind of file leaves that file as the thing asked for."""
    gap = _DRAFT.sub(" ", gap)
    one, words = None, gap.split()
    if _FORM.search(gap.rstrip()) and len(words) < 9:         # "اكتب الأرقام في تقرير"
        return True
    for one in _ONE.finditer(gap):
        pass
    if one:                                                  # "one ... letter": new. Not "for one letter"
        front, back = gap[:one.start(1)].rstrip(" '-"), gap[one.end():]
        before = front.rsplit(" ", 1)[-1].lower()
        return not _OTHER.search(back) and len(back.split()) < 5 and (not _PREP.fullmatch(before) or bool(_FORM.search(front)) or need and before in ("de", "d"))
    if need and words[:1] in (["de"], ["du"], ["d'"]):
        words = words[1:]
    return len(words) < 6 and not _OTHER.search(" ".join(words)) and all(_AR_BETWEEN.match(w) for w in words if re.search(r"[\u0621-\u064a]", w))


def _asked(t: str) -> set[str]:
    """The kinds of file that `t`, words of another language put in English (_english), asks for."""
    got: set[str] = set()
    named: set[str] = set()                                  # new ones the clause before speaks of: "je dois envoyer une lettre, rédige-la"
    listing = False
    for clause in _SPLIT.split(_strip_named(_POLITE.sub(" ", t))):
        verbs = [m.span() for m in _MAKE.finditer(clause)]
        kinds = sorted((m.start(), m.end(), c) for c in CAPS for m in _KIND[c].finditer(clause))
        here, last, new, at = set(), None, set(), 0
        for start, end, cap in kinds:
            while at < len(verbs) and verbs[at][1] <= start:
                at += 1
            left = verbs[at - 1] if at and start - verbs[at - 1][1] < 200 else None
            gap = clause[left[1]:start].lstrip("-: ") if left else ""
            word = clause[slice(*left)].lower() if left else ""
            lead, rest = clause[max(0, start - 200):start], clause[end:end + 200]
            if _object(lead, False) and _ONE.search(" " + lead) or re.search(r"\blike $", lead):
                new.add(cap)
            ok = left is not None and _object(gap, word.startswith(("need", "want")))
            if ok and word.startswith("need") and re.match(r" one \w", rest) and re.search(r"\bthe\b", gap):       # "braucht der Brief eine Unterschrift?"
                ok = False
            if not ok and last is not None:                   # "a report and a presentation"
                mid = clause[last:start].split()
                ok = len(mid) < 5 and (not mid or mid[0].lower() in ("and", "et", "und", "y", "e", "plus", "+", "&", "the")) and not _OTHER.search(" ".join(mid[1:]))
            if not ok and listing and not left:               # "a report, a presentation"
                ok = bool(re.fullmatch(r"\s*(?:and |et |und |y )?(?:one|an?|six|\d+)(?: [\w-]+){0,2}\s*", lead, re.I))
            if not ok and not left and (done := _AT_END.search(rest)):                         # German: the verb comes last
                between = rest[:done.start()].split()
                ok = cap in new or not _OTHER.search(re.sub(r"(?i)\bdu\b", "", " ".join(lead.split()[-2:]))) and (not between or bool(_OTHER.fullmatch(between[0])))
            if not ok and left and cap == "presentation" and re.search(r"(?:from|de|von|of|with|mit|avec|con|in) (?:3|\d{1,2})$", gap.rstrip()):         # "عرض من 5 شرائح"
                ok = len(gap.split()) < 6
            if ok:
                here.add(cap)
                last = end
        if not here and any(_THEM.match(clause[b:b + 80].lstrip()) for _, b in verbs):
            here = named | new
        got |= here
        named, listing = new or (named if not clause.strip() else set()), bool(here) or listing and not clause.strip()
    return got


def needs(text: str) -> list[str]:
    """The capabilities a message asks for, in CAPS order. Empty for a question about a file the user already has
    ("summarize this pdf", "it's the PDF in this folder") unless it also asks to make one."""
    t = str(text or "").split(SEP)[0]
    said, same = _needs(t), _english(t)
    if (_MAKE.search(same) or _lead(same) or _INTO.search(same)) and not _CODE_TO_WRITE.search(same):    # another language: a file type alone
        more = set(_needs(_OF_FILE.sub("of ", same))) - set(said)                                              # is no request ("mon Excel ...")
        more -= {c for c in more if not (_STRONG_RX[c].search(same) or _lead(same))} - _asked(same)
        said = [c for c in CAPS if c in said or c in more]
    return said


def _needs(t: str) -> list[str]:
    if not t.strip() or _edits(t) or _no_file(t):
        return []
    make = bool(_MAKE.search(t)) or _lead(t)
    derived = [_EXT_CAP[m.group(1).lower()] for m in _DERIVED.finditer(t)] if make else []
    t = _INPUT_TYPE.sub(" ", _INPUT_NAMED.sub(" ", _POINTED.sub(" ", t))) if make else _strip_named(t)
    t = _SENT.sub(" ", t)
    if not make:
        t = _HAVE.sub(" ", t)
    if _QUESTION.search(t) or (_SUMMARY.search(t) and not _DO_MAKE.search(t)):
        return []
    if not make and _READ_ONLY.search(t):
        return []
    def named(words: str) -> list:
        return [cap for cap in CAPS
                if (_STRONG_RX[cap].search(words) and (make or not _READ_ONLY.search(words)))
                or (make and _WEAK_RX[cap] and _WEAK_RX[cap].search(words))]
    # the person's own words first: the files they sent are not files they ask for ("5 slides" with a workbook, a Word
    # note and a PDF attached was told how to make all four, 26 Dec 2026)
    return named(_ATTACHED.sub(" ", t)) or named(t) or [c for c in CAPS if c in derived]


def of_harness(h: dict) -> frozenset:
    """What a harness can make. Meshpool's own agents and every outside agent that gets the meshpool-office server
    (Pi, Hermes and the ACP agents, unless their manifest says office: false) make all four."""
    if not isinstance(h, dict):
        return frozenset()
    if h.get("type") == "auto":
        return OFFICE
    if h.get("id") in ("meshpool-work", "meshpool-code"):
        return OFFICE
    if h.get("type") in ("pi", "acp"):
        return OFFICE if h.get("office", True) else frozenset()
    return frozenset()


def labels(caps) -> str:
    names = [CAPS[c][0] for c in caps if c in CAPS]
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


EDIT_NOTE = (SEP + "[meshpool] To change a file that exists, use edit_office_file (it keeps the formatting and "
             "formulas), add_slides for new slides in an existing deck, or edit it directly with openpyxl, "
             "python-docx or python-pptx. Do not rebuild it.")


def one_slide_note(asked: str) -> str:
    """For a message that asks for one slide ("Make a timeline slide of ..."): the deck is that slide alone. p3
    battery: the agent passed slides 2 "title + the slide", and the user got a cover, the slide and a closing page."""
    try:
        from meshpool_harness.office_intent import _ONE_SLIDE
        from engines.forge.brief import one_slide
    except Exception:  # noqa: BLE001 - engines not shipped
        return ""
    t = str(asked or "").split(SEP)[0]
    if not (_ONE_SLIDE.search(t) and one_slide(t)):
        return ""
    from meshpool_harness.chat_text import company_look
    return (" The user asks for one slide: that one slide is the whole file" + (" (make_deck: slides 1)" if company_look() else "") + ", with no "
            "cover, agenda or closing slide.")


# How every agent works on an office turn (a deck, workbook, document or DCF), from the owner, 15 Dec 2026, after a
# 29-minute turn for one slide (three rebuilds, a disk search for the engine, review rounds on the user's own slides).
WORK_RULES = SEP + """[meshpool] How to work on this file. Work in the fewest steps that give a correct, finished file.
Before you start:
- The files the user attached are named in the message with their full path. Open that path directly. Never search the disk for a file, an app folder or an engine.
- Use the tools you have been given. If a tool you expect (edit_office_file, read_document, check_deck, the DCF kit) is missing, say so in one line and stop. Do not look for a command-line way to run meshpool's engines, and do not read meshpool's own program files.
- "Continue where you left off" means carry on with the user's last real request, with the same tools.
Building:
- Decide the approach once, then build once. Do not rebuild the same slide or workbook to compare versions. Fix what is wrong in the file you have.
- A new deck is made as the note with this message says: one script, or make_deck when a company look is set up. research_pack is for a DCF or comps workbook only.
- To add slides to a deck the user has, call add_slides once with the full content and the position ("before slide 8"). It keeps the deck's look. Do not rebuild the deck.
- For a DCF, follow the kit steps in order: fetch the financials, init and build, fill the open inputs from one research pass, build again, recalculate and read once, reply. Never write the workbook by hand.
- Reading a CSV in Python: find its separator (; tab | or comma, or a "sep=" first line) and its decimal sign, and read codes with leading zeros, numbers of more than 15 digits and phone numbers as text (pandas: dtype=str for those columns), so no digit is lost.
- Do not copy files, rename them or clean up work folders unless the user asked. Never combine a cleanup with another command.
- Do not write notes, request files, logs or summaries to disk unless the user asked for them.
Checking:
- Run each check (check_deck, check_workbook, check_document) once on the final file. Run it again only after a real fix.
- Fix only what this turn made or changed. Findings on the user's own slides or sheets that you did not touch are not yours: mention them in one line at most, and do not offer to fix them unless asked.
- Do not re-raise a point you already raised in this chat.
Replying:
- When the file is saved, reply with its name and full path, what it says or what changed in two or three sentences, and what the user must still fill in, confirm or fix. Then stop. The checks are for you: do not write about them, their results or tool names.
- When the user says "give me the file", reply with the file name and path only.
- Ask the user something only when you cannot go on without the answer. In Bypass mode, pick the sensible option and keep going.
- Never say a file was made unless it is on disk now."""


def work_rules(chat: bool) -> str:
    """WORK_RULES for an agent without meshpool's Chat instructions. chat: the Chat tab, where the person is no developer:
    no path in the reply (assistant.CHAT_MODE says so too), and a missing tool is not the end of the job."""
    if not chat:
        return WORK_RULES
    return WORK_RULES.replace("is missing, say so in one line and stop.", "is missing, take the next best way you have and "
                              "say so in one line.").replace("reply with its name and full path,", "reply with its name,") \
        .replace("reply with the file name and path only", "reply with the file name only")


def note(caps, harness: dict | None = None, asked: str = "") -> str:
    """The hidden note that goes with a message asking for a file, for the agents without meshpool's Chat instructions
    (those get chat_text.file_note): the agent can make it, with which tools, and must not answer that it cannot."""
    if list(caps or []) == ["edit"]:
        return EDIT_NOTE
    caps = [c for c in caps if c in CAPS]
    if not caps:
        return ""
    # Release report, Nov 2026: "Make a slide that shows the TAM, SAM, and SOM" came back as a PNG drawn with Python,
    # with overlapping and gray text no check could see. A slide is a .pptx; a picture only when the user asks for one.
    deck = ""
    if "presentation" in caps:                       # the way meshpool's own agent makes one (owner, 26 Dec 2026)
        from meshpool_harness import chat_text as CHAT
        deck = "\nThe presentation: " + CHAT.deck_way().rstrip() + "\n"
    how = "; ".join(f"{CAPS[c][0]}: {CAPS[c][1]}" for c in caps)
    return (SEP + f"[meshpool] The user asks for {labels(caps)}. Make "
            + ("these files" if len(caps) > 1 else "this file")
            + f" with the office tools ({how}), save in the project folder under the name the user gave, check it, "
            "and say where it is. Do not answer that you cannot, or hand over code to paste. For open details use "
            "the recommended defaults and say which; ask at most one question, only if "
            "it changes the whole file. Fix real defects only; rebuild at most once." + deck
            + (one_slide_note(asked) if "presentation" in caps else "") + " If the message does "
            "not ask for a new file, ignore this note.")


def pick(caps, current: str, ranked: list[str], ready: dict) -> str | None:
    """The harness to run a message that needs `caps`: the current one when it can; else the first in `ranked`
    (Auto's order for the task) that is ready and can; else any ready one that can; else None (no agent can)."""
    need = set(caps)
    if not need:
        return current
    if need <= of_harness(ready.get(current) or {}):
        return current
    for hid in [*ranked, *ready]:
        h = ready.get(hid)
        if h and h.get("type") != "auto" and need <= of_harness(h):
            return hid
    return None
