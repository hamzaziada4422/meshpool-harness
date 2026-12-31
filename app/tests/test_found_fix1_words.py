"""PR 6, repairs of the first review: which messages ask for a file, in French, German and Spanish (capabilities.needs). Rules only."""
import pytest

from meshpool_harness import capabilities as CAP

P, D, S, F = "presentation", "document", "spreadsheet", "pdf"


@pytest.mark.parametrize("text, english, want", [
    ("Erstell eine Exceltabelle mit den Ausgaben", "make an Excel sheet with the expenses", [S]), ("Mach eine Exceldatei daraus", "make an Excel file of it", [S]),
    ("Pack das in eine Exceltabelle", "put this in an Excel sheet", [S]), ("Ich brauche ein Worddokument", "I need a Word document", [D]),
    ("Bitte eine Wordvorlage erstellen", "please create a Word document", [D]), ("Mach mir Powerpointfolien dazu", "make me PowerPoint slides on it", [P]),
    ("Mach eine Pdfdatei draus", "make a PDF of it", [F]), ("tu peux mettre ça dans un doc word ?", "can you put this in a Word doc?", [D]),
    ("Mets-moi tout ça dans un fichier Word", "put all this in a Word file for me", [D]), ("Ponlo en un documento de Word", "put it in a Word document", [D]),
    # and what stands beside the words that ask for none, below
    ("Il faut préparer un rapport", "prepare a report", [D]), ("Il faudrait deux diapos", "we need two slides", [P]), ("Il nous faut une lettre pour la banque", "we need a letter for the bank", [D]),
    ("Il faut faire une présentation", "make a presentation", [P]), ("Fais un rapport avec des tableaux", "make a report with tables", [D]),
    ("Fais le rapport avec les ventes", "make the report with the sales", [D]), ("Escribe las cartas para los clientes", "write the letters for the customers", [D]),
    ("Mach mir eine Folie über das Auto", "make me a slide about the car", [P]),
    ("3 slides about our mobile strategy", "3 slides about our mobile strategy", [P]), ("one slide on the website redesign", "one slide on the website redesign", [P]),
    ("5 slides on our app for investors", "5 slides on our app for investors", [P])], ids=lambda x: x[:36] if isinstance(x, str) else None)
def test_a_wish_counts(text, english, want):
    assert CAP.needs(english) == want and CAP.needs(text) == want


@pytest.mark.parametrize("text", [
    "¿Qué quiere decir este informe?", "Vamos a jugar a las cartas, haz las reglas", "Quiero ver la carta de vinos", "Haz caso al informe", "Fais attention au rapport",
    "Fais une pause, puis relis la lettre", "Mach die Präsentation zu", "Mach die Präsentation bitte auf.", "Ich brauche eine Folie für mein Handy", "Il faut relire le rapport",
    "Il faut les envoyer avec le rapport", "Je ne vois pas le rapport avec la facture, fais simple", "Mon doc word ne s'ouvre pas", "Il y a une erreur dans un fichier word", "Mets à jour le doc word",
    "Trois diapos dans le carrousel, avec autoplay", "2 page document in the DOM for testing pagination", "3 slides on mobile, 5 on desktop",
    "one slide with a login form in the page", "two slides in the gallery with captions", "سلايدر من ٣ شرائح في الصفحة"])
def test_no_file_is_asked_for(text):
    assert CAP.needs(text) == []
