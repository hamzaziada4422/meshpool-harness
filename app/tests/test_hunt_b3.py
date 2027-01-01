"""Faults the standing hunt found, round 3: each test does what the person did."""
from __future__ import annotations

import datetime
import io
import json
import re
import sys
import time
import types
import unicodedata
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from meshpool_harness import mdblocks as MB
from meshpool_harness.agent import honesty as HO
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent import slide_ops as SO
from meshpool_harness.agent import work_rule as WR
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.ui import workbench as WB

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_delivered_deck_0052 as CARDS  # noqa: E402
from test_wf_ui018 import app, page  # noqa: E402,F401


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    d = tmp_path / "work"
    d.mkdir()
    monkeypatch.chdir(d)
    monkeypatch.setattr(S, "_project", lambda: d)
    return d


# ----------------------------------------------------------------------------------- a number Word draws, and a date

LIST = "# Terms\n\n1. Rent\n2. Notice\n3. Deposit\n\nSigned today."


def written(markdown: str, *steps: tuple[str, str], op: str = "replace_text") -> tuple[str, str]:
    msg, err = S.make_document(markdown, "d.docx", _clarity=False, brand="")
    assert not err, msg
    msg, _ = S.edit_office_file("d.docx", [{"op": op, "find": a, "replace": b} for a, b in steps], in_place=True)
    return msg, S.read_document("d.docx")[0]


@pytest.mark.parametrize("old, new", [("31. Dezember 2026", "7. Jänner 2027"), ("14. mars 2026", "2. avril 2026"),
                                      ("1. Dezember 2026", "15. Dezember 2026"), ("31. Dezember 2026", "Ende 2026")])
def test_a_date_on_a_line_of_its_own_is_changed_to_the_new_date(folder, old, new):
    msg, text = written(f"Käse & Wein Köhler\n\n{old}\n\nSehr geehrte Frau Gruber,\n\nich kündige den Lagerraum.", (old, new))
    assert new in text.splitlines() and old not in text, (msg, text)


def test_the_date_in_a_letter_made_before_is_changed_too(folder, monkeypatch):
    monkeypatch.setattr(MB, "_alone", lambda lines, i: False, raising=False)     # the date is point 31 of a list there
    msg, text = written("Ort\n\n31. Dezember 2026\n\nBis Dezember 2026 gilt der Vertrag.", ("31. Dezember 2026", "7. Jänner 2027"))
    assert "7. Jänner 2027" in text and "Bis Dezember 2026 gilt" in text, (msg, text)


@pytest.mark.parametrize("op", ["replace_text", "tracked_replace"])
def test_a_number_word_counts_is_not_changed_without_a_word(folder, op):
    msg, text = written(LIST, ("2. Notice", "4. Notice period"), op=op)
    assert "nothing was changed" in msg and "without the number" in msg
    assert "1. Rent\n2. Notice\n3. Deposit" in re.sub(r"\n+", "\n", text), text
    msg, text = written(LIST, ("2. Notice", "2. Notice period"), op=op)
    assert "2. Notice period" in text and "3. Deposit" in text, (msg, text)


@pytest.mark.parametrize("op", ["replace_text", "tracked_replace"])
@pytest.mark.parametrize("old, new, line", [("2. Notice", "Notice of 90 days", "2. Notice of 90 days"), ("2. Notice", "2) Notice period", "2. Notice period"),
                                            ("3. Deposit", "No deposit is asked.", "3. No deposit is asked.")])
def test_new_words_without_a_number_or_with_the_same_one_keep_the_number_word_draws(folder, op, old, new, line):
    msg, text = written(LIST, (old, new), op=op)
    lines = text.splitlines()
    assert msg.startswith("Changed") and line in lines and "1. Rent" in lines and any(ln.startswith("3. ") for ln in lines), (msg, text)
    assert op == "tracked_replace" or ("is Word's own and stays" in msg) == (new[0] != "2"), msg


def test_a_bullet_is_no_number(folder):
    _, text = written("- Smith\n- Jones", ("- Smith", "J. Smith"))
    assert "- J. Smith" in text


@pytest.mark.parametrize("text", ["31. Dezember 2026", "Ort\n\n31. Dezember 2026\n\nSehr geehrte", "2026. What a year",
                                  "Die Übergabe ist am\n14. Jänner 2027 um 10 Uhr.",
                                  "31. Dezember 2026\n\nText\n\n1. Miete\n2. Kaution", "31. Dezember 2026\n\n1. Miete\n2. Kaution",
                                  "Die Übergabe ist am\n14. Jänner 2027 um 10 Uhr.\n\n1. Miete\n2. Kaution"])
def test_a_single_numbered_line_is_text(text):
    blocks = MB.read(text)[0]
    dates = [ln for b in blocks if b.kind == "para" for ln in b.lines]
    assert any(re.match(r"31\.|2026\.|14\.", ln) or " 14. " in ln for ln in dates), blocks


@pytest.mark.parametrize("text, numbers", [
    ("5. Rent\n6. Notice", [5, 6]), ("5. Rent\n7. Notice", [5, 7]), ("5. Rent\n\n7. Notice", [5, 7]),
    ("1. Rent\n\nWhat it means.\n\n2. Notice\n\nWhat it means.\n\n3. Deposit", [1, 2, 3]),
    ("3. Rent\n\nWhat it means.\n\n2. Notice\n\nWhat it means.\n\n1. Deposit", [3, 2, 1]),
    ("10. Ten\n9. Nine\n8. Eight", [10, 9, 8]), ("1. Only one", [1]), ("4. Rent, wrapped at\nthe margin\n5. Notice", [4, 5])])
def test_lists_clauses_and_countdowns_stay_lists(text, numbers):
    assert [it.number for b in MB.read(text)[0] if b.kind == "list" for it in b.items] == numbers


# ------------------------------------------------------------------------------- the figures of an answer, as it writes them

PRICES = {"Bergkäse": 48210.4, "Wein": 27643.1, "Brot": 3120.55, "Öl": 580.69, "Honig": 1234}


def way(v: float, thousands: str, point: str, places: int = 2) -> str:
    return f"{v:,.{places}f}".replace(",", "\0").replace(".", point).replace("\0", thousands)


def asked(tmp_path, monkeypatch, answer: str, rows=tuple(PRICES.items())) -> list:
    """What the check of the answer asks about, in a folder with one workbook."""
    book = openpyxl.Workbook()
    for r in rows:
        book.active.append(r)
    book.save(tmp_path / "Umsatz.xlsx")
    agent = types.SimpleNamespace(root=str(tmp_path), messages=[{"role": "user", "content": "Umsatz.xlsx?"}],
                                  ws=types.SimpleNamespace(turn_files=None), _turn_ask_is_own=lambda g: True)
    monkeypatch.setattr(WR, "_off", lambda a: False)
    monkeypatch.setattr(WR, "_calls", lambda a, start: [1])
    monkeypatch.setattr(WR, "_named", lambda a: ["Umsatz.xlsx"])
    return WR.not_there(agent, {"start": 0}, answer)


ARABIC = str.maketrans("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫")
WAYS = {"en": (",", ".", "Cheese made EUR {} and wine EUR {}, together EUR {}."),
        "de": (".", ",", "Käse brachte {} €, Wein {} €, zusammen {} €. Stand 31.12.2026, fällig am 15.01."),
        "fr": (" ", ",", "Le fromage a fait {} €, le vin {} €, ensemble {} €."),
        "fr, set": ("\u202f", ",", "| Fromage | Vin | Total |\n|---|---|---|\n| {}\u00a0€ | {}\u00a0€ | {}\u00a0€ |"),
        "ch": ("’", ".", "Käse brachte CHF {}, Wein CHF {}, zusammen CHF {}."),
        "ar": (",", ".", "بلغت مبيعات الجبن {} يورو والنبيذ {} يورو والمجموع {} يورو.")}


@pytest.mark.parametrize("lang", WAYS)
def test_a_right_answer_is_not_doubted_and_a_wrong_figure_is_named(tmp_path, monkeypatch, lang):
    thousands, point, text = WAYS[lang]

    def say(*values, places=2):
        put = [way(v, thousands, point, places) for v in values]
        return text.format(*[p.translate(ARABIC) if lang == "ar" else p for p in put])
    for a, b in ((48210.4, 27643.1), (3120.55, 580.69), (1234, 48210.4)):
        for places in (2, 1, 0):
            assert asked(tmp_path, monkeypatch, say(a, b, a + b, places=places)) == [], say(a, b, a + b, places=places)
    wrong = way(84210.4, thousands, point)
    got = asked(tmp_path, monkeypatch, say(84210.4, 27643.1, 75853.5))
    assert len(got) == 1 and (wrong.translate(ARABIC) if lang == "ar" else wrong) in got[0], got


def test_wrong_prices_in_a_german_answer_are_named(tmp_path, monkeypatch):
    rows = (("Bergkäse", 24.9), ("Grüner Veltliner", 11.5), ("Brot", 4.2))
    assert asked(tmp_path, monkeypatch, "Bergkäse 24,90 €, Grüner Veltliner 11,50 €, Brot 4,20 €. Zusammen 40,60 €.", rows) == []
    assert asked(tmp_path, monkeypatch, "Bergkäse 24,90 €, Grüner Veltliner 17,50 €, Brot 4,20 €. Zusammen 57,90 €.", rows) == ["17,50", "57,90"]
    assert asked(tmp_path, monkeypatch, "Le fromage a fait 84 210 €.", (("Fromage", 48210.4), ("Vin", 27643.1))) == ["84 210"]


@pytest.mark.parametrize("answer", ["Honig: 1.234 €", "Honey: 1,234", "Öl 580,690", "Oil 580.690", "Honig 1 234 Euro", "Honey is 1234.",
                                    "See slides 3,4 and 5: honey EUR 1,234.", "Brot 3.120,55 €, Honig 1.234 €, Öl 581 €",
                                    "| 48 210 | 27 643 |", "Käse 48,2 Tsd. €", "Honig: 1.234 €, gelesen am 31.12.2026 um 14:30."])
def test_a_figure_that_can_be_read_two_ways_is_not_doubted_when_one_fits(tmp_path, monkeypatch, answer):
    assert asked(tmp_path, monkeypatch, answer) == []


@pytest.mark.parametrize("answer, asked_about", [
    ("Bergkäse mit 20 % MwSt.: 29,88 €.", []), ("Mountain cheese with 20% VAT: €29.88.", []), ("Bergkäse mit 10 % Rabatt: 22,41 €", []),
    ("Le Bergkäse avec 20 % de TVA : 29,88 €", []), ("جبن الجبل مع ضريبة ٢٠٪: ٢٩٫٨٨ يورو", []), ("Of the 24.90, 20% is €4.98.", []),
    ("Without the 20% VAT the cheese is €20.75.", []), ("Cheese €29.88 and wine €13.80 with 20% VAT, together €43.68.", []),
    ("Bergkäse mit 20 % MwSt.: 28,99 €.", ["20 %", "28,99"]), ("Mountain cheese with VAT: €29.88.", ["€29.88"])])
def test_a_price_with_a_percentage_the_answer_states_follows_from_the_file(tmp_path, monkeypatch, answer, asked_about):
    assert asked(tmp_path, monkeypatch, answer, (("Bergkäse", 24.9), ("Wein", 11.5))) == asked_about


@pytest.mark.parametrize("answer, asked_about", [
    ("Margin is 43.7% this year.", ["43.7%"]), ("Cairo's share is 61%.", ["61%"]), ("Die Marge liegt bei 43,7 %.", ["43,7 %"]),
    ("With 20% VAT the Giza rent is €882.", []), ("With 20% VAT the Giza rent is €882, a margin of 83.9%.", ["83.9%"])])
def test_a_percentage_does_not_follow_from_itself(tmp_path, monkeypatch, answer, asked_about):
    """With 100 in the workbook every percentage passed: 43.7 is 43.7% of 100."""
    rows = (("Site", "Rent", "Staff"), ("Cairo", 100, 412.5), ("Giza", 735, 268.4), ("Luxor", 1290, 977.1))
    assert asked(tmp_path, monkeypatch, answer, rows) == asked_about


def test_a_source_written_the_german_or_french_way_holds_the_same_figures(tmp_path, monkeypatch):
    rows = (("Käse", "48.210,40 €"), ("Wein", "27 643,10 €"), ("Miete", "₹1,50,000"))
    assert asked(tmp_path, monkeypatch, "Cheese EUR 48,210.40, wine EUR 27,643.10, rent 150,000.", rows) == []
    figs = [{"id": 1, "nums": HO._numbers("Cheese EUR 48,210.40, wine EUR 27,643.10")}]
    assert HO.untraced(figs, [("a", "Käse 48.210,40 €\nWein 27 643,10 €")]) == []
    assert HO.untraced(figs, [("a", "Käse 84.210,40 €\nWein 27 643,10 €")]) == figs


def test_an_english_text_is_read_as_before():
    from engines.research.library import parse_numbers
    text = "Q3 2025: revenue $1,234.5 million, up 12.5%, 3 of 5 sites, 7.5x, slides 3,4, 14 May 2026, -4.2 and 5 000 (12,345)."
    old, new = parse_numbers(text), HO._numbers(text)
    assert [(n.value, n.raw, n.unit, n.decimals, n.scale) for n in old] == [(n.value, n.raw, n.unit, n.decimals, n.scale) for n in new]


def test_a_long_pasted_list_is_read_in_one_pass_with_every_other_reading():
    """5,000 lines pasted in the chat: 42 s at the end of the turn, because each figure was held against every other one."""
    row = "2026-03-04;Site {0};{0};580,690;1.234;75 854,05;12 345\n"
    one = [[[o.value for o in w] for w in n.other] for n in HO._numbers(row.format(7))]
    assert one[-4:] == [[[580690]], [[1.234]], [[75, 854, 5]], [[12, 345]]]
    began = time.process_time()
    got = HO._numbers("".join(row.format(7) for _ in range(4000)))
    assert time.process_time() - began < 8                                       # about 1 s; the old way took minutes
    assert [[[o.value for o in w] for w in n.other] for n in got] == one * 4000
    began = time.process_time()
    HO._numbers("123 " * 10000)                                                  # counts in one line, no figure with a comma among them
    assert time.process_time() - began < 3


# --------------------------------------------------------------------------- a file's name is no wish for a file of its kind

PDF = {"path": "Preise.pdf", "name": "Preise.pdf", "size": 9, "inside": True, "abs": "/x/Preise.pdf"}


@pytest.mark.parametrize("ask, there, want", [
    ("Mach mir aus Preise.xlsx ein PDF", ["Preise.xlsx"], ""), ("Fais-moi un PDF à partir de Preise.xlsx", ["Preise.xlsx"], ""),
    ("Schreib einen Brief zu den Preisen in Preise.xlsx", ["Preise.xlsx"], ""), ("Wie Preise.xlsx, aber als CSV", ["Preise.xlsx"], ""),
    ("Make a PDF of Preise.xlsx", ["Preise.xlsx"], ""), ("Save Board deck.pptx as a PDF", ["Board deck.pptx"], ""),
    ("Make a PDF of ./prices/PREISE.XLSX", ["prices/Preise.xlsx"], ""), ("Make a PDF of K\u00e4se.xlsx", ["Ka\u0308se.xlsx"], ""),
    ("Update plan.xlsx with the new prices", ["plan.xlsx"], ""),
    ("Make me a workbook", ["Preise.xlsx"], "no_excel"), ("Make a PDF of Preise.xlsx and a new spreadsheet", ["Preise.xlsx"], "no_excel"),
    ("From model.xlsx a deck please", ["model.xlsx"], "no_slide"), ("Save the numbers as plan.xlsx", ["Preise.xlsx"], "no_excel")])
def test_the_name_of_a_file_that_is_there_is_no_wish(page, ask, there, want):  # noqa: F811
    got = page.evaluate("([a, there]) => (PV_EXPECT.find(x => x.ask.test(pvAskText(a, there))) || {key: ''}).key", [ask, there])
    assert got == (want and "turn." + want)


@pytest.mark.parametrize("ask, turn, want", [
    ("Make a PDF of Preise.xlsx", {"there": ["Preise.xlsx"]}, ""), ("Make me a workbook", {}, "No Excel file was made"),
    ("Save the prices as Preise.xlsx", {}, "No Excel file was made")])
def test_a_pdf_of_a_workbook_has_no_line_about_excel(page, monkeypatch, ask, turn, want):  # noqa: F811
    monkeypatch.setattr(CARDS, "ASK", ask)
    turns = [{"n": 1, "changed": [{"path": "Preise.pdf", "status": "added"}], **turn}]
    got = CARDS._play(page, "t-h5-" + str(len(ask)), {"files": [PDF], "broken": [], "missing": []}, turns=turns)
    assert (want in got["miss"]) if want else got["miss"] == "", got


def test_the_page_is_told_which_named_files_were_there(tmp_path):
    for n in ("Preise.xlsx", "plan.xlsx", "other.xlsx"):
        (tmp_path / n).write_bytes(b"x")
    turn = {"n": 1, "title": "Make a PDF of preise.xlsx and save the numbers as plan.xlsx",
            "changed": [{"path": "plan.xlsx", "status": "added"}]}
    assert WB.own_changes([turn], tmp_path)[0]["there"] == ["Preise.xlsx"]
    assert "there" not in WB.own_changes([dict(turn, title="Make me a workbook")], tmp_path)[0]


@pytest.mark.parametrize("ask, there", [
    ("Hello,\n\nmake a PDF of Preise.xlsx please.", ["Preise.xlsx"]),
    ("We have the bank here tomorrow, and they would like to see our prices on paper, all of them, on one page if that is possible, so "
     "please make a PDF of Preise.xlsx", ["Preise.xlsx"]),
    ("Make a PDF of prices/May.xlsx", ["prices/May.xlsx"]), ("Make a PDF of Prices\\2026\\june.xlsx", ["prices/2026/June.xlsx"]),
    ("Make a PDF of May.xlsx", []), ("Make me a workbook", [])])
def test_a_file_named_anywhere_in_the_message_was_there(tmp_path, ask, there):
    """The page got only the message's first line, cut at 120 characters, and only the names at the top of the folder."""
    d = tmp_path / "work"
    (d / "prices" / "2026").mkdir(parents=True)
    for n in ("Preise.xlsx", "prices/May.xlsx", "prices/2026/June.xlsx"):
        (d / n).write_bytes(b"x")
    cp = Checkpoints(str(d), tmp_path / "cp", mode="scan")
    cp.begin_turn(ask.splitlines()[0], None, 0, named=WB.named_there(ask, d))
    (d / "Preise.pdf").write_bytes(b"%PDF-1.4")
    cp.end_turn()
    assert WB.own_changes(cp.turns(), d)[0].get("there", []) == there


def test_the_names_in_a_very_long_message_are_looked_up_at_its_two_ends(tmp_path, monkeypatch):
    """A pasted text of 3,000,000 letters in a folder of 4,000 files held the turn up for 9 seconds."""
    for n in ("first.xlsx", "middle.xlsx", "last.xlsx"):
        (tmp_path / n).write_bytes(b"x")
    looked, plain = [], WB._plain
    monkeypatch.setattr(WB, "_plain", lambda t: looked.append(len(t)) or plain(t))
    row = "Site 7; 580,690;1.234\n" * 20000
    assert sorted(WB.named_there(f"Take first.xlsx\n{row}middle.xlsx\n{row}and last.xlsx", tmp_path)) == ["first.xlsx", "last.xlsx"]
    assert max(looked) <= 2 * WB.NAMED_IN + 1


# ------------------------------------------------------------------------------------------- a name written on a Mac

NFC, NFD = (lambda s: unicodedata.normalize("NFC", s)), (lambda s: unicodedata.normalize("NFD", s))


def sheet(path: Path, value="Käse") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    book.active.append([value, 12480.5])
    book.save(path)
    return path


@pytest.mark.parametrize("name", ["Umsätze März–Mai (2) 100% #neu [1].xlsx", "Café.xlsx", "Año.xlsx", "أرباح.xlsx", "Geschäft/Übersicht.xlsx"])
@pytest.mark.parametrize("stored, asked", [(NFD, NFC), (NFC, NFD)])
def test_a_name_written_on_a_mac_is_found(folder, name, stored, asked):
    there = sheet(folder / stored(name))
    for path in (asked(name), str(folder / asked(name)), str(folder / "gone" / asked(Path(name).name))):
        text, err = S.read_document(path)
        assert not err and "12480.5" in text, text
    msg, err = S.edit_office_file(asked(name), [{"op": "set_cell", "sheet": "Sheet", "cell": "B1", "value": 1}], in_place=True)
    assert not err and openpyxl.load_workbook(there).active["B1"].value == 1, msg
    assert [p for p in folder.rglob("*.xlsx") if p != there] == []


def test_a_name_that_fits_two_files_or_is_written_to_is_not_guessed(folder, tmp_path):
    sheet(folder / "a" / NFD("Käse.xlsx"))
    sheet(folder / "b" / NFD("Käse.xlsx"))
    assert S.read_document(NFC("Käse.xlsx"))[1]
    sheet(folder / NFD("Müsli.xlsx"))
    assert S._resolve(NFC("Müsli.xlsx"), find=False).name == NFC("Müsli.xlsx")
    outside = sheet(tmp_path / "private" / NFD("Gehälter.xlsx"), "secret")
    text, err = S.read_document(str(outside.parent / NFC("Gehälter.xlsx")))
    assert err and "secret" not in text


# ----------------------------------------------------------------------- a folder without write rights, and a full disk

@pytest.mark.parametrize("raw, plain", [
    ("ERROR (tool call failed): Could not edit Preise.xlsx: PermissionError: [Errno 13] Permission denied: '/home/f/Nur lesen/.Preise.15769.1404.part.xlsx'",
     "ERROR: meshpool can't write Preise.xlsx in the folder Nur lesen. Choose another folder, or change the permissions of this one, then try again."),
    ("ERROR (tool call failed): PermissionError: [Errno 1] Operation not permitted: '/home/f/Nur lesen/.Preis.liste.docx.f50m1hkh.tmp'",
     "ERROR: meshpool can't write Preis.liste.docx in the folder Nur lesen. Choose another folder, or change the permissions of this one, then try again."),
    ("ERROR: PermissionError: [Errno 13] Permission denied: '/home/f/Nur lesen/.notes.md.12.34.tmp'",
     "ERROR: meshpool can't write notes.md in the folder Nur lesen. Choose another folder, or change the permissions of this one, then try again."),
    ("ERROR (tool call failed): Could not edit Preise.xlsx: OSError: [Errno 28] No space left on device",
     "ERROR: The disk is full, so Preise.xlsx was not saved. Free some space, then try again."),
    ("ERROR: OSError: [Errno 28] No space left on device", "ERROR: The disk is full. Free some space, then try again."),
    ("ERROR (tool call failed): Could not edit Preise.xlsx: PermissionError: [Errno 13] Permission denied: '/home/f/Preise.xlsx'",
     "ERROR: meshpool can't change Preise.xlsx. Check its permissions, or close the program that has it open, then try again."),
    ("ERROR: PermissionError: [Errno 13] Permission denied: '/home/f/x.docx'",
     "ERROR: meshpool is not allowed to open x.docx. Check its permissions, or close the program that has it open, then try again."),
    ("ERROR: PermissionError: [Errno 13] Permission denied: '/home/f/.cache.tmp'",
     "ERROR: meshpool is not allowed to open .cache.tmp. Check its permissions, or close the program that has it open, then try again."),
    ("ERROR: FileNotFoundError: [Errno 2] No such file or directory: '/home/f/.env.tmp'", "ERROR: No file or folder named .env.tmp was found."),
    ("ERROR: FileNotFoundError: [Errno 2] No such file or directory: '/home/f/notes.v2.tmp'", "ERROR: No file or folder named notes.v2.tmp was found."),
    ("ERROR (tool call failed): Could not edit a.xlsx: KeyError: 'Sheet9'", None), ("ERROR (tool call failed): no such tool", None),
    ("KeyError: 'x'", None)])
def test_a_file_that_could_not_be_written_is_named_in_plain_words(raw, plain):
    from meshpool_harness.errors import tool_card
    assert tool_card(raw + "\n[meshpool] More.") == (plain or raw) + "\n[meshpool] More."


def left(tmp_path, ask: str, *steps: tuple[str, dict, str]) -> list:
    sheet(tmp_path / "Preise.xlsx")
    messages = [{"role": "user", "content": ask}]
    for i, (tool, args, result) in enumerate(steps):
        messages += [{"role": "assistant", "tool_calls": [{"id": f"c{i}", "function": {"name": tool, "arguments": json.dumps(args)}}]},
                     {"role": "tool", "tool_call_id": f"c{i}", "content": result}]
    agent = types.SimpleNamespace(root=str(tmp_path), messages=messages, plan=None, _user_said=[ask], _turn_ask_is_own=lambda g: True)
    return WR.left_out(agent, {"msg0": 0})[1]


@pytest.mark.parametrize("written, value", [("26,90", 26.9), ("26.90", 26.9), ("1.234,50", 1234.5), ("1 234,50", 1234.5)])
def test_a_figure_of_a_call_that_failed_was_not_written(tmp_path, written, value):
    ask = f"Setz in Preise.xlsx den Bergkäse auf {written}"
    edit = ("mcp__meshpool-office__edit_office_file", {"path": "Preise.xlsx", "operations": [{"op": "set_cell", "cell": "B2", "value": value}]})
    failed = (*edit, f"ERROR (tool call failed): Could not write {value}: OSError: [Errno 28] No space left on device")
    assert left(tmp_path, ask, (*edit, "Changed Preise.xlsx.")) == []
    assert "".join(left(tmp_path, ask, failed)).endswith(written[-5:])
    assert left(tmp_path, ask, failed, (*edit, "Changed Preise.xlsx.")) == []
    assert left(tmp_path, ask, ("bash", {"command": f"python set.py Preise.xlsx {value}"}, "ERROR: exit code 1")) == []


# ----------------------------------------------------------------------------------- new figures, the same categories

def redrawn(categories, fmt=None, given=None, kind=XL_CHART_TYPE.LINE, series=None):
    """A chart before and after new figures: what stands in its category axis, and the message."""
    deck = Presentation()
    data = CategoryChartData()
    if isinstance(categories, dict):
        for group, parts in categories.items():
            top = data.add_category(group)
            for part in parts:
                top.add_sub_category(part)
    else:
        data.categories = categories
    if fmt:
        data.categories.number_format = fmt
    n = data.categories.leaf_count
    data.add_series("A", range(1, n + 1))
    chart = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_chart(kind, 0, 0, Inches(5), Inches(3), data).chart

    def axis():
        cat = next(chart._chartSpace.iter(qn("c:cat")))
        book = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)).active
        return ([(e.tag.rpartition("}")[2], e.get("idx"), e.text if len(e) == 0 else None) for e in cat.iter() if e.tag != qn("c:f")],
                [[c.value for c in r[:len(next(iter(categories.items())))]] if isinstance(categories, dict) else r[0].value for r in book.iter_rows()])
    before = axis()
    step = {"slide": 1, "series": series or {"A": [7] * n}, **({"categories": given} if given else {})}
    said = SO._set_chart_data(deck, step, {})
    assert list(chart.plots[0].series[0].values)[:n] == [7] * n
    return before, axis(), said


@pytest.mark.parametrize("categories, fmt", [
    ([datetime.date(2026, 1, 1), datetime.date(2026, 2, 1)], None), ([datetime.date(2026, 1, 1), datetime.date(2026, 2, 1)], "mmm yy"),
    ([2024, 2025, 2026], None), ([0.5, 1, 1.5], "0.0"), (["Jan", "Feb"], None), (["2024", "2025"], None),
    ({"2025": ["Q1", "Q2"], "2026": ["Q1", "Q2"]}, None), ({"Shop": ["Q1"], "Web": ["Q1", "Q2"]}, None)])
def test_new_figures_leave_the_categories_as_they_were(categories, fmt):
    def numbers(axis):
        return [(t, i, float(x) if t == "v" and x and x.replace(".", "").isdigit() else x) for t, i, x in axis[0]], axis[1]
    before, after, _ = redrawn(categories, fmt)
    assert numbers(after) == numbers(before)


def test_dates_given_back_as_they_were_read_stay_dates_and_new_names_are_used():
    dates = [datetime.date(2026, 1, 1), datetime.date(2026, 2, 1)]
    for given in (["46023.0", "46054.0"], ["2026-01-01", "2026-02-01"]):
        before, after, _ = redrawn(dates, given=given)
        assert [t for t, *_ in after[0]] == [t for t, *_ in before[0]]
    _, after, _ = redrawn(dates, given=["Mar", "Apr"])
    assert [x for t, _i, x in after[0] if t == "v"] == ["Mar", "Apr"]
