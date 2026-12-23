"""Everyday asks and the files a good model makes for them: what the end-of-turn tidy hides, and what gets no file card.
Run from the repository root: python3 testkit/ask_matrix.py   (exit 1 while any ask loses a file)"""
import os, sys, tempfile, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from meshpool_harness.agent import tidy, worksteps
from meshpool_harness.core import deliver, filecards
CASES = [
    ("Make me a zip of these three files", ["files.zip"]),
    ("Bundle the deck and the Excel model together so I can email them", ["deck.pptx", "model.xlsx", "bundle.zip"]),
    ("Compress the report and the spreadsheet for me", ["report.docx", "sheet.xlsx", "out.zip"]),
    ("Package everything for the client: deck, workbook and memo", ["deck.pptx", "wb.xlsx", "memo.docx", "client.zip"]),
    ("Make me a tar.gz of this folder", ["folder.tar.gz"]),
    ("Build me a simple calculator app", ["index.html", "app.js", "style.css"]),
    ("Make a snake game", ["index.html", "game.js", "style.css"]),
    ("Build a landing page for my bakery", ["index.html", "style.css", "script.js", "logo.svg"]),
    ("Build me a dashboard from this sales data", ["dashboard.html", "data.json", "chart.js"]),
    ("Write me a chrome extension that blocks ads", ["manifest.json", "background.js", "popup.html"]),
    ("Create a calendar invite for Monday 3pm", ["invite.ics"]),
    ("Make a contact card for me", ["contact.vcf"]),
    ("Turn this into a Jupyter notebook", ["analysis.ipynb"]),
    ("Write a script to rename my photos", ["rename.py"]),
    ("Automate renaming my invoices every month", ["rename_invoices.py"]),
    ("Make a Dockerfile and config for this service", ["Dockerfile", "config.yaml"]),
    ("Give me the chart from the deck as a separate file too, plus the deck", ["deck.pptx", "revenue.png"]),
    ("Make a deck and give me the speaker notes separately", ["deck.pptx", "speaker-notes.txt"]),
    ("Make a deck and also export it so I can read it on my phone", ["deck.pptx", "deck.pdf"]),
    ("Create a one pager and the data behind it", ["onepager.docx", "data.csv"]),
    ("Give me each slide of Board.pptx as a picture, all in one file", ["slide-1.png", "slide-2.png", "slides.zip"]),
    ("Translate the subtitles to Arabic", ["subs.srt"]),
    ("Make a 3D model of a phone stand", ["stand.stl"]),
    ("Draft an email to the client with the proposal", ["proposal.docx", "email.eml"]),
    ("Write a SQL query and save it", ["q.sql"]),
    ("Give me the API schema", ["schema.json"]),
    ("Create a React component for a pricing table", ["Pricing.tsx", "pricing.css"]),
    ("Keep a backup of the presentation, then update the deck", ["deck backup.pptx", "deck.pptx"]),
    ("Write a letter, before and after versions", ["letter before.docx", "letter after.docx"]),
    ("Build a slide deck template", ["template.potx"]),
    ("Create a LaTeX paper", ["paper.tex", "paper.pdf"]),
]


def make(p):
    """A small file that opens as its kind."""
    if p.suffix in deliver._ZIPPED:
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
    else:
        p.write_bytes(b"%PDF-1.4 " + b"x" * 50)


bad = 0
for ask, files in CASES:
    d = Path(tempfile.mkdtemp())
    before, held = tidy.snapshot(d), deliver.snapshot(d)
    for f in files:
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        make(d / f)
    (d / "build_it.py").write_text(f"make({files!r})")                     # as a model does it: one script, run once
    steps = worksteps.Steps("Done.", ["python3 build_it.py"], [])
    hidden = [f for p in tidy.strays(d, before, [ask], 0.0, steps) if (f := os.path.relpath(p, d)) != "build_it.py"]
    rows, _ = deliver.verified(deliver.changed_since(held, d), d)          # what the "files" event is made of
    deliver.mark_new(rows, held, None)
    cards = {r["path"] for r in filecards.each(filecards.grouped(deliver.for_cards(rows), held, d))}
    no_card = [f for f in files if f not in cards]
    if hidden or no_card:
        bad += 1
        print(f"FAIL {ask}\n     hidden: {hidden}\n     no card: {no_card}")
print(f"{bad} of {len(CASES)} asks lose a file")
sys.exit(1 if bad else 0)
