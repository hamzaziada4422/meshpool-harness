"""Everyday asks and the files a good model makes for them: none is put away, and each has a card (B1 and B2 of the brief).
30 of these 31 lost a file or its card before."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import tidy  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402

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
    ("ارسم لي عرضا عن الشاي وصدّره لأقرأه على الهاتف", ["عرض الشاي.pptx", "عرض الشاي.pdf"]),
    ("ضع الملفات كلها في ملف مضغوط واحد", ["تقرير.docx", "الملفات.zip"]),
]


def _made(root, files):
    before, mark = tidy.snapshot(root), DL.snapshot(root)
    for f in files:
        (root / f).write_bytes(b"x" * 50)
    page = root / "index.html"
    if page.exists():
        page.write_text(" ".join(f'src="{f}"' for f in files), encoding="utf-8")
    return before, mark, [f for f in files if not (page.exists() and f != "index.html")]


def _cards(root, mark, reply):
    return set(DL.changed_since(mark, root)) | set(DL.also_named(mark, root, reply))


@pytest.mark.parametrize("ask,files", CASES)
def test_what_was_made_stays_and_has_a_card(tmp_path, ask, files):
    before, mark, main = _made(tmp_path, files)
    reply = "Done. I made " + ", ".join(main) + "."
    assert tidy.strays(tmp_path, before, [ask], 0.0, reply) == []
    assert set(main) <= _cards(tmp_path, mark, reply)                       # a page's own script comes with the page
    assert tidy.strays(tmp_path, before, [ask], 0.0, "Done.") == []         # a model that says no names
    assert _cards(tmp_path, mark, "Done.")


def test_seventy_scratch_files_are_still_put_away(tmp_path):
    """The chat that started the rule: one deck asked for, about 70 files left."""
    before = tidy.snapshot(tmp_path)
    scratch = [f"sweep{i}.py" for i in range(40)] + [f"sheet{i}.csv" for i in range(20)] + ["map.json", "Model copy.xlsx", "check.pdf"]
    for f in ["Ferrari.pptx", *scratch]:
        (tmp_path / f).write_bytes(b"x")
    ask = ["make a deck about Ferrari", {"from": "model", "files": [{"kind": "deck", "state": "asked"}]}]      # the words, and the chat's job sheet
    assert {p.name for p in tidy.strays(tmp_path, before, ask, 0.0, "Ferrari.pptx is ready.")} == set(scratch)
    assert {p.suffix for p in tidy.strays(tmp_path, before, ask, 0.0, "")} == {".py", ".json", ".pdf"}     # stopped: finished kinds stay


def test_a_helper_script_beside_a_deck_has_no_card(tmp_path):
    mark = DL.snapshot(tmp_path)
    for f in ("Deck.pptx", "make_deck.py", "slides.json"):
        (tmp_path / f).write_bytes(b"x")
    assert DL.also_named(mark, tmp_path, "Deck.pptx is ready.") == []


def test_the_reply_of_every_chat_in_the_folder_counts():
    class A:
        def __init__(self, *m):
            self.messages = list(m)
    user, call = {"role": "user", "content": "x"}, {"role": "assistant", "content": "", "tool_calls": [1]}
    assert tidy.last_reply(A(user, call, {"role": "assistant", "content": "Here is a.zip"})) == "Here is a.zip"
    assert tidy.last_reply(A({"role": "assistant", "content": "old"}, user, call)) == ""
    assert tidy.last_reply(object()) is None


def test_the_page_draws_a_card_for_what_the_reply_names():
    rows = [{"name": n} for n in ("Deck.pptx", "speaker-notes.txt", "facts.json")]
    DL.mark_named(rows, "I made Deck.pptx and speaker-notes.txt.")
    assert [r["name"] for r in rows if r.get("named")] == ["Deck.pptx", "speaker-notes.txt"]
    only = [{"name": "schema.json"}]
    DL.mark_named(only, "Done.")
    assert only[0].get("named")


def test_a_file_the_person_asked_for_by_name_has_a_card_when_the_reply_only_says_done():
    """"Put my notes in Notes.txt and the figures in Sheet2.csv" was answered with "Done": only the table had a card."""
    rows = [{"name": n, "new": new} for n, new in (("Sheet2.csv", True), ("Notes.txt", True), ("facts.json", True), ("old.txt", False))]
    DL.mark_named(rows, "Done.", "Put my notes in notes.txt and the figures in Sheet2.csv. old.txt has the figures.")
    assert [r["name"] for r in rows if r.get("named")] == ["Sheet2.csv", "Notes.txt"]
