"""Found in use, 31 December 2026, fourth round: what the app adds to a message and to a reply by itself. A scripted model, invented
companies, no network."""
import json
import sys
import time
from pathlib import Path

import pytest

from meshpool_harness.agent import core, honesty as H
from tests.test_claims_honesty import Model, _env, agent, call  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_delivered_deck_0052 as CARDS  # noqa: E402
from test_wf_ui018 import app, page  # noqa: E402,F401

# ---------- a figure the person states against their own files ---------------------------------------------------------------------------
DECK = """# Board deck.pptx
## Slide 3: Net debt is gone in 2028
|  | 2025 | 2026 | 2027 | 2028 | 2029 | 2030 |
|---|---|---|---|---|---|---|
| Net debt | 9.2 | 5.8 | 2.4 | -0.8 | -4 | -7 |
| Year | Bank loan | Cash | Net debt to EBITDA |
|---|---|---|---|
| 2025 | 12.4 | 3.2 | 0.99x |
## Slide 4: EBITDA is back at EUR 9.3m by 2030
| EBITDA | 8.4 | 9.2 | 9.3 | 10 | 9.8 | 9.7 | 9.5 | 9.3 |
"""
MEMO = "# Board memo.docx\n\nNet debt falls from EUR 9.2m at the end of 2025, and by 2030 net cash is EUR 4.3m.\n"
BOOK = "# Model.xlsx\n| Line | 2025 | 2026 |\n|---|---|---|\n| Free cash flow | 2922 | 3412.3 [=SUM(C2:C9)] |\n"
OWN = [("Board deck.pptx", DECK), ("Board memo.docx", MEMO), ("Model.xlsx", BOOK)]
REPORT = [("report.txt", "## Page 38\nEBITDA was $124m in 2025, up from $110m.")]
TEXT = [("accounts.txt", "Revenue was $5.2m in 2025.\nStaff costs were $3.1m.")]
TABLE = [("accounts.csv", "| Item | Amount |\n|---|---|\n| Revenue | $5.2m |\n| Cost of revenue | $3.1m |")]


@pytest.mark.parametrize("asked", [
    "the memo still says net cash 4.3m in 2030??", "why does the memo say cash 4.3m?", "is net debt 9.2m at the end of 2025?",
    "net debt 5.8m in 2026, is that after the capex?", "EBITDA 9.3m in 2030, can you put that on the cover", "free cash flow 3.4m in 2026 looks high",
    "Net debt is EUR 5.8m in 2026. Put it on the cover.", "Our free cash flow was EUR 3.4m in 2026.", "Cash is EUR 4.1m in 2030.", "EBITDA: EUR 9.9m"])
def test_a_figure_that_stands_in_one_of_the_files_or_cant_be_told_is_no_conflict(asked):
    assert H.conflicts(asked, OWN) == []


@pytest.mark.parametrize("asked, sources", [
    ("Our EBITDA was $142m in 2026", REPORT), ("What if our EBITDA was $142m?", REPORT), ("Suppose our EBITDA was $142m", REPORT),
    ("Adjusted EBITDA was $142m", REPORT), ("Our EBITDA was EUR 142m", REPORT), ("Our EBITDA was 142", REPORT), ("Our EBITDA was $110m", REPORT),
    ("Our EBITDA was $142m, not $124m", REPORT), ("Set revenue to $5.4m", TABLE), ("UK revenue was $5.4m", TABLE),
    ("Find companies whose revenue is $50m", TABLE), ("Our EBITDA was $142m", [*REPORT, ("old.txt", "EBITDA was $110m in 2024.")]),
    ("Our EBITDA was $142m", [*REPORT, ("plan.xlsx", "| EBITDA | 124 | 131 |")]), ("Our EBITDA was $142m", [*REPORT, ("Group.xlsx", "| Total | 141,820 |")])],
    ids=["another year", "a question", "a supposition", "another item", "another currency", "no unit", "last year's, in the file", "they know the file's",
         "an order", "a part of it", "a search", "two years, none named", "a row of years", "in thousands in another file"])
def test_item_year_unit_and_source_have_to_be_certain(asked, sources):
    assert H.conflicts(asked, sources) == []


@pytest.mark.parametrize("asked", [
    "Find me 20 companies like ours to buy:\n- Country: Egypt\n- Revenue: $50m\n- Staff: 200", "Write a goal page for 2030.\nRevenue: $50m.\nStaff: 400.",
    "Write a page on our new customer Larkfield.\nRevenue: $5.9m.\nStaff: 400.", "The buyer's offer: revenue of $5.9m. Write the memo",
    "Target for 2030: revenue of $5.9m.", "Revenue is $5.9m at Larkfield's branch.", "Write about Larkfield. Revenue was $5.9m.", "- our revenue: $5.9m",
    "Our revenue was $50m in 2025."])
@pytest.mark.parametrize("sources", [TEXT, TABLE], ids=["text", "table"])
def test_a_list_line_or_a_figure_after_a_colon_is_not_about_their_own_company(asked, sources):
    """"You said revenue $50m; accounts.csv says $5.2m", and the model was told to search for companies with $5.2m."""
    assert H.conflicts(asked, sources) == []


@pytest.mark.parametrize("asked, sources", [
    ("Our revenue was $5.4m", [("Q1 update.docx", "# Q1 update.docx\n## First quarter 2026\n\nRevenue: $1.3m.\n")]),
    ("Our revenue was $1.4m in 2026", [("Q1 update.docx", "# Q1 update.docx\n## First quarter\n\nRevenue was $1.3m in 2026.\n")]),
    ("Our EBITDA was $142m.", [("Annual report 2024.pdf", "## Page 1\nAnnual report 2024\n## Page 4\nEBITDA was $124m.\n")]),
    ("Our revenue is $15.4m", [("Rival.docx", "# Rival.docx\nLarkfield Ltd, a competitor\n\nRevenue: $50m in 2025.\n")]),
    ("Our revenue is $5.4m", [("case.xlsx", "## Sheet Downside\n| Revenue | $5.2m |\n")]), ("Our revenue was $5.4m", TABLE),
    ("Our EBITDA was $142m", [("notes.txt", "EBITDA was $124m.")])],
    ids=["a quarter in the heading", "the same, with the year", "the year in the title", "another company", "a case", "a table without a year", "no year at all"])
def test_what_stands_above_the_figure_or_an_unknown_year_keeps_it_quiet(asked, sources):
    assert H.conflicts(asked, sources) == []


@pytest.mark.parametrize("asked, sources, file_says", [
    ("Our EBITDA was $142m in 2025, put it on the slide.", REPORT, "$124m"), ("Our revenue is $5.4m", TEXT, "$5.2m"),
    ("Make a memo. Our revenue was $5.4m in 2025.", [("accounts.txt", "# accounts.txt\nRevenue: $5.2m in 2025.")], "$5.2m")])
def test_a_certain_conflict_is_still_told(asked, sources, file_says):
    cs = H.conflicts(asked, sources)
    assert [c["sourced"] for c in cs] == [file_says]
    assert "ask which one is right" in H.pre_note(cs) and "Use the figure" not in H.pre_note(cs)


def _report(tmp_path):
    (tmp_path / "annual-report.txt").write_text("## Page 38\nEBITDA was $124m in 2025.")


def test_the_reply_says_i_used_it_only_when_it_did(tmp_path, monkeypatch):
    _report(tmp_path)
    Model(monkeypatch, ["Updated the slide.", "The slide says EBITDA $124m."])
    a, _ = agent(tmp_path)
    line = "You said EBITDA $142m; annual-report.txt says $124m on page 38."
    assert a.send("Our EBITDA was $142m, put it on the slide.").endswith(line)
    assert a.send("Our EBITDA was $142m. Do the slide.").endswith(line + " I used $124m.")


def test_nothing_is_said_about_a_file_the_turn_put_right(tmp_path, monkeypatch):
    _report(tmp_path)
    Model(monkeypatch, [call("write_file", {"path": "annual-report.txt", "content": "EBITDA was $142m in 2025."}), "The report is put right."])
    a, _ = agent(tmp_path)
    (tmp_path / "s").mkdir(exist_ok=True)
    assert "You said" not in a.send("Our EBITDA was $142m. Put the report right.")


@pytest.mark.parametrize("name, text", [("newest.eml", "From: a@example.com\nSubject: Audit\nContent-Type: text/plain\n\nThe auditors moved it to $142m.\n"),
                                        ("scan.png", "not a picture")], ids=["a mail says it", "a file that can't be read"])
def test_the_other_files_are_looked_at_before_it_is_said(tmp_path, name, text):
    _report(tmp_path)
    a, _ = agent(tmp_path)
    assert a._claims_pre("Our EBITDA was $142m.")
    (tmp_path / name).write_text(text)
    assert a._claims_pre("Our EBITDA was $142m.") == "" and a._conflicts == []


def test_a_file_sent_with_the_message_that_says_so_is_looked_at_too(tmp_path):
    (tmp_path / "chat").mkdir()
    (tmp_path / "sent").mkdir()
    _report(tmp_path / "chat")
    (tmp_path / "sent" / "new.txt").write_text("EBITDA was $142m in 2025 after the audit.")
    a, _ = agent(tmp_path / "chat")
    said = f"Our EBITDA was $142m.\n\n\u200b[The user sent a text file: 'new.txt' (1 KB). It is saved at: {tmp_path / 'sent' / 'new.txt'}. Its content is not inlined here]"
    assert a._claims_pre(said) == ""


# ---------- a note for the model is not the person's words -------------------------------------------------------------------------------
@pytest.mark.parametrize("asked, note", [("Our EBITDA was $142m.", "does not match their own file"),
                                         ("That's wrong.", "never because you were asked twice")], ids=["a conflict", "that's wrong"])
def test_the_notes_stay_out_of_the_bubble_and_of_what_undo_gives_back(tmp_path, monkeypatch, asked, note):
    from meshpool_harness import chats
    from meshpool_harness.ui import agent_api as A
    for holder in (core, A, chats):
        monkeypatch.setattr(holder, "SESSIONS", tmp_path / "runs" / "sessions")
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    work = tmp_path / "work"
    work.mkdir()
    _report(work)
    seen = []
    monkeypatch.setattr(core.Agent, "_chat", lambda self, turn: seen.append(json.dumps(self.messages)) or ({"role": "assistant", "content": "It is $124m."}, False))
    s = chats.get(chats.create({"workdir": str(work), "no_mcp": True, "mode": "auto"})["id"], no_mcp=True)
    try:
        for text in ("What was EBITDA in 2025?", asked):                         # the first message has hidden notes of its own before it
            s.send(text)
            end = time.time() + 60
            while s.state in ("working", "waiting") and time.time() < end:
                with s.changed:
                    s.changed.wait(0.2)
        assert note in seen[-1]                                  # the model has it
        shown = [e for e in s.events if e["type"] == "user"]
        after_a_restart = [e for e in A.events_from_messages(s.agent.messages[1:]) if e["type"] == "user"]
        assert [e["text"] for e in shown][1:] == [e["text"] for e in after_a_restart][1:] == [asked]
        assert s.rewind(s.events.index(shown[1]))["text"] == asked
    finally:
        s.close()
        A.LIVE.clear()


# ---------- the workbook of the turn is a source for its slides and memo ----------------------------------------------------------------
def _book(path, staff, typed=None):
    """A small model as it stands after a recalculation: what is worked out is stored beside its formula."""
    import re
    import zipfile

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    for r in (["Line", 2025, 2030], ["Staff growth", None, staff], ["Staff", 14890, "=B3*(1+C2)^5"], ["EBITDA", 9340, "=B4-(C3-B3)"],
              ["Shown", None, "=B4"], *([["Written in", None, "=7777.5*1"], ["Guess", None, typed]] if typed else [])):
        ws.append(r)
    wb.save(path)
    pay = 14890 * (1 + staff) ** 5
    done = {"C3": pay, "C4": 9340 - (pay - 14890), "C5": 9340, "C6": 7777.5}
    parts = {i.filename: zipfile.ZipFile(path).read(i) for i in zipfile.ZipFile(path).infolist()}
    sheet = parts["xl/worksheets/sheet1.xml"].decode()
    for at, v in done.items():
        sheet = re.sub(rf'(<c r="{at}"[^>]*><f>[^<]*</f>)<v\s*/?>(?:</v>)?', rf"\g<1><v>{v}</v>", sheet)
    parts["xl/worksheets/sheet1.xml"] = sheet.encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return done


def _turn(tmp_path, memo, typed=None):
    """(what the checking model was asked, the line for the person) after a turn that changed the workbook and the memo."""
    from docx import Document
    _book(tmp_path / "Model.xlsx", 0.04)
    old = {"Model.xlsx": (tmp_path / "Model.xlsx").read_bytes()}
    _book(tmp_path / "Model.xlsx", 0.06, typed)
    d = Document()
    d.add_paragraph(memo)
    d.save(tmp_path / "Memo.docx")
    asked = []

    def chat(system, user, *a, **k):
        asked.append(user)
        return json.dumps({"items": [{"id": i, "status": "unsupported", "source": ""} for i in range(1, 60)]})
    H.new_turn()
    r = H.verify_turn(tmp_path, [tmp_path / "Model.xlsx", tmp_path / "Memo.docx"], [], "Done.", chat=chat, before=lambda p: old.get(Path(p).name),
                      said="staff has to be 0.06 a year")
    return asked, r["line"]


def test_what_the_new_workbook_works_out_is_a_source_for_the_memo(tmp_path):
    ebitda = 9340 - 14890 * (1.06 ** 5 - 1)
    assert _turn(tmp_path, f"EBITDA is {ebitda:,.1f} in 2030.") == ([], "")
    asked, _ = _turn(tmp_path, f"EBITDA is EUR {ebitda / 1000:.1f}m in 2030.")                  # in millions: the checking model sees the row
    assert len(asked) == 1 and "Model.xlsx, as it stands now" in asked[0] and str(ebitda)[:7] in asked[0].split("as it stands now")[1]


def test_the_new_workbook_does_not_vouch_for_what_was_typed(tmp_path):
    for figure in ("8,123.4", "7,777.5"):                                        # a typed figure, and one typed as a formula
        asked, line = _turn(tmp_path, f"The guess is {figure} in 2030.", typed=8123.4)
        now = [a.split("as it stands now")[1] for a in asked if "as it stands now" in a]
        assert "Memo.docx" in line and now and not any("8123" in a or "7777" in a for a in now), asked
        own = [a for a in asked if "Guess" in a.split("Source documents")[0]]
        assert len(own) == 1 and "as it stands now" not in own[0]                # its own typed figure is looked up without it


def test_the_new_workbook_alone_starts_no_check(tmp_path):
    _book(tmp_path / "Model.xlsx", 0.06)
    figs = [{"id": 1, "file": "Memo.docx", "where": "", "line": "5,555.5", "nums": H._numbers("5,555.5")}]
    assert H._beside_the_book(figs, [tmp_path / "Model.xlsx"], [], lambda *a: pytest.fail("asked"), [])["status"] == "no_sources"


def _memo_row(tmp_path, accounts):
    """The line under the reply when the checking model finds no source for one row of a memo's table."""
    from docx import Document
    d = Document()
    t = d.add_table(2, 4)
    for r, row in enumerate([["Line", "2024", "2025", "2026"], ["Net debt", "9,215", "8,410", "6,377"]]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.save(tmp_path / "Memo.docx")
    (tmp_path / "accounts.csv").write_text("Line,2024,2025,2026\nNet debt," + accounts)
    H.new_turn()
    return H.verify_turn(tmp_path, [tmp_path / "Memo.docx"], [], "Done.", chat=lambda *a, **k: json.dumps(
        {"items": [{"id": i, "status": "unsupported", "source": ""} for i in range(1, 9)]}))["line"]


@pytest.mark.parametrize(("accounts", "shown"), [("9215,8410,5802\n", "Net debt, 6,377"), ("9215,8000,6377\n", "Net debt, 8,410"),
                                                 ("9000,8410,6377\n", "Net debt, 9,215")])
def test_the_example_shows_the_figure_that_is_in_no_file(tmp_path, accounts, shown):
    """It showed the row's first figure, a right one, and kept quiet about the one that wasn't found."""
    assert f'for example "{shown}".' in _memo_row(tmp_path, accounts)


def test_the_example_shows_the_right_figure_when_a_file_could_not_be_read_either(tmp_path):
    (tmp_path / "scan.png").write_text("not a picture")
    line = _memo_row(tmp_path, "9215,8410,5802\n")
    assert "Net debt, 6,377" in line and "9,215" not in line


def test_the_example_shows_all_figures_of_a_row_without_bars_when_it_cant_tell():
    bad = [{"file": "Board deck.pptx", "line": "| Net debt | 9.2 | 6.3 | 3.5 |"}]
    assert 'for example "Net debt, 9.2, 6.3, 3.5".' in H.compare_reply({"unsupported": bad}, "Done.")
    assert "«Net debt, 9.2, 6.3, 3.5»" in H.compare_reply({"unsupported": bad}, "Done.", lang="ar")



# ---------- a kind of file the chat has already is not missing ---------------------------------------------------------------------------
def _row(name):
    return {"path": name, "name": name, "size": 9, "inside": True, "abs": "/x/" + name}


BEFORE = {"n": 1, "changed": [{"path": p, "status": "added"} for p in ("Model.xlsx", "Board deck.pptx", "Board memo.docx")]}
SLIDES, MEMO_, PDFS = ["Board deck.pptx"], ["Board memo.docx"], ["Board deck.pdf", "Board memo.pdf"]
EXCEL, SLIDE = "No Excel file was made", "No slide file was made"


@pytest.mark.parametrize("ask, before, changed, want", [
    ("ok board agreed to that. i changed materials to 48% in excel myself. now bring the slides and the memo in line with the model", [BEFORE], SLIDES + MEMO_, ""),
    ("change slide 3 so it matches the excel", [BEFORE], SLIDES, ""), ("leave the excel alone, only change the memo", [BEFORE], MEMO_, ""),
    ("i need the slides and the memo as pdf for the board portal", [BEFORE], PDFS, ""),
    ("build me an excel with the forecast", [], MEMO_, EXCEL), ("make five slides on the plan", [], MEMO_, SLIDE),
    ("build me an excel with the forecast", [BEFORE, {"n": 2, "changed": [{"path": "Model.xlsx", "status": "deleted"}]}], MEMO_, EXCEL)],
    ids=["the model", "the excel", "leave it alone", "as pdf", "a chat without one", "no slides yet", "deleted since"])
def test_a_kind_of_file_the_chat_has_is_not_called_missing(page, monkeypatch, ask, before, changed, want):  # noqa: F811
    monkeypatch.setattr(CARDS, "ASK", ask)
    turns = [{"n": 3, "changed": [{"path": p, "status": "modified" if before else "added"} for p in changed]}, *reversed(before)]     # newest first
    monkeypatch.setattr(CARDS, "PLAY", CARDS.PLAY.replace("S.cur.view.turns = [];", "S.cur.view.turns = turns; S.cur.turn = 2;"))
    got = CARDS._play(page, f"t-a4-{len(ask)}-{len(before)}-{len(changed)}", {"files": [_row(p) for p in changed], "broken": [], "missing": []}, turns=turns)
    assert (want in got["miss"]) if want else got["miss"] == "", got


@pytest.mark.parametrize("again, want", [(False, ""), (True, EXCEL)], ids=["sent earlier", "sent with this message"])
def test_a_workbook_sent_with_an_earlier_message_counts_too(page, monkeypatch, again, want):  # noqa: F811
    sent = "\n\nAttached files (in this chat's folder): Model.xlsx"
    monkeypatch.setattr(CARDS, "ASK", "make me a new excel and the memo" + sent if again else "the excel was wrong, only change the memo")
    monkeypatch.setattr(CARDS, "PLAY", CARDS.PLAY.replace("let i = 0;", f"let i = 0; S.cur.turn = 2; S.cur.log = [{{type: 'user', text: {json.dumps('Look at this' + sent)}}}];"))
    got = CARDS._play(page, f"t-a4-sent-{again}", {"files": [_row("Board memo.docx")], "broken": [], "missing": []},
                      turns=[{"n": 3, "changed": [{"path": "Board memo.docx", "status": "modified"}]}])
    assert (want in got["miss"]) if want else got["miss"] == "", got


def test_a_deck_the_reply_names_and_that_is_not_there_is_told_all_the_same(page, monkeypatch):  # noqa: F811
    monkeypatch.setattr(CARDS, "ASK", "make a deck of the plan")
    monkeypatch.setattr(CARDS, "PLAY", CARDS.PLAY.replace("S.cur.view.turns = [];", "S.cur.view.turns = turns; S.cur.turn = 2;"))
    got = CARDS._play(page, "t-a4-lost", {"files": [], "broken": [], "missing": ["deck.pptx"]},
                      turns=[{"n": 3, "changed": [{"path": "Board memo.docx", "status": "modified"}]}, BEFORE])
    assert SLIDE in got["miss"], got
