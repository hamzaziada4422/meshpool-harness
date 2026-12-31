"""PR 6, repairs of the third review (reviews-pr6.md, "Round 3"): the figure check. What the breaker's tests in test_found_break3.py do not
hold. Rules, stand-ins and a scripted checking model only; no network, no model."""
import json
import os
import random
import re
import sys
import time
import zipfile

import pytest

from meshpool_harness.agent import honesty as H, long_tables as LT, turn_trace as TT
from tests.test_found_a1 import BOOK, memo
from tests.test_found_fix1 import RAFFLE
from tests.test_found_fix2 import SAID, _env, _ledger, bash, turn  # noqa: F401

CSV = "item,amount\nStart of year,2318.40\nHall hire,412.75\nMatch fees,1964.10\n"
MISSING = "not in your files"


def told(root, calls, late=None, **k):
    """The files that stand in the folder now are from before the turn; `late` writes those that reach it during the turn."""
    for p in root.rglob("*"):
        os.utime(p, (time.time() - 900,) * 2)
    TT.began(root)
    if late:
        late(root)
    return turn(root, calls, **k)["line"]


# ---------- whose a new file is ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("call", ["python3 export_bank.py", "make export", "./export.sh", "bash export.sh"])
def test_what_the_persons_own_export_made_is_theirs(tmp_path, call):
    (tmp_path / "export_bank.py").write_text("open('bank.csv', 'w').write(rows())\nprint('saved bank.csv')", encoding="utf-8")
    (tmp_path / "export.sh").write_text("python3 export_bank.py > bank.csv\necho Saved bank.csv", encoding="utf-8")
    assert told(tmp_path, [bash(call, "saved bank.csv, 3 rows"), bash("cat bank.csv", CSV)], lambda r: (r / "bank.csv").write_text(CSV), made=["bank.csv"]) == ""


@pytest.mark.parametrize("call", [bash("python3 -c \"import pandas as pd; d = pd.read_csv('bank.csv').sort_values('item'); d.to_csv('bank.csv')\""),
                                  ("edit_file", {"path": "bank.csv", "old": "Hal hire", "new": "Hall hire"}, "ok")], ids=["sorted", "a typing mistake"])
def test_their_table_put_right_where_it_lies_stays_theirs(tmp_path, call):
    (tmp_path / "bank.csv").write_text(CSV, encoding="utf-8")
    assert told(tmp_path, [call], lambda r: (r / "bank.csv").write_text(CSV), made=["bank.csv"]) == ""


def test_a_figure_the_agent_added_to_their_table_is_still_told(tmp_path):
    (tmp_path / "bank.csv").write_text(CSV, encoding="utf-8")
    add = ("edit_file", {"path": "bank.csv", "old": "Hall", "new": "Raffle,918250.40\nHall"}, "ok")
    line = told(tmp_path, [add], lambda r: (r / "bank.csv").write_text(CSV + "Raffle,918250.40\n"), made=["bank.csv"], lines=[*BOOK, RAFFLE])
    assert RAFFLE in line and MISSING in line


@pytest.mark.parametrize("target", ["'sums.csv'", "OUT / 'sums.csv'", "f'{out}/sums.csv'"])
def test_the_sums_of_a_script_of_this_turn_are_the_agents(tmp_path, target):
    code = f"import pandas as pd\nd = pd.DataFrame(rows)\nd.to_csv({target})\n"
    calls = [("write_file", {"path": "calc.py", "content": code}, "ok"), bash("python3 calc.py", "ok"), bash("cat sums.csv", RAFFLE)]
    assert MISSING in told(tmp_path, calls, lambda r: ((r / "calc.py").write_text(code), (r / "sums.csv").write_text(RAFFLE)), made=["sums.csv", "calc.py"], lines=[RAFFLE])


def test_a_file_that_a_script_read_and_nobody_can_find_is_said(tmp_path):
    line = told(tmp_path, [bash("python3 - <<'E'\nimport pandas as pd\nd = pd.read_excel(BASE + '/bank.xlsx')\nfmt = '#,##0.00'\nE")])
    assert line.startswith("I could not compare some figures in Club accounts.docx with your files, because the automatic comparison can't read bank.xlsx, so")
    root = tmp_path / "chat"
    (tmp_path / "papers").mkdir()
    root.mkdir()
    (tmp_path / "papers" / "bank.txt").write_text(SAID, encoding="utf-8")
    assert told(root, [bash(f"python3 - <<'E'\nbase = '{tmp_path}/papers'\nx = open(f'{{base}}/bank.txt').read()\nE")]) == ""


# ---------- archives -------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cmd", ["unzip -p 'Club accounts.docx' word/document.xml | sed 's/<[^>]*>//g'", "mkdir -p x && unzip -oq 'Club accounts.docx' -d x && cat x/word/document.xml",
                                 "mkdir -p p && cd p && unzip -oq '../Club accounts.docx' && grep -o '<w:t>[^<]*' word/document.xml",
                                 "python3 -c \"import zipfile; print(zipfile.ZipFile('Club accounts.docx').read('word/document.xml'))\""])
def test_what_comes_out_of_the_agents_own_file_is_its_own(tmp_path, cmd):
    (tmp_path / "bank.csv").write_text(CSV, encoding="utf-8")
    memo(tmp_path / "Club accounts.docx", [RAFFLE])
    assert MISSING in told(tmp_path, [bash(cmd, RAFFLE)], lines=[*BOOK, RAFFLE])


def test_an_archive_vouches_only_for_what_was_in_it(tmp_path):
    with zipfile.ZipFile(tmp_path / "pack.zip", "w") as z:
        z.writestr("bank.csv", CSV)
    code = "open('calc.csv', 'w').write(text)"
    calls = [bash("unzip -o pack.zip", "inflating: bank.csv"), ("write_file", {"path": "calc.py", "content": code}, "ok"), bash("python3 calc.py", "ok"), bash("cat calc.csv", RAFFLE)]

    def late(r):
        (r / "bank.csv").write_text(CSV)
        (r / "calc.csv").write_text(RAFFLE)
    assert told(tmp_path, calls[:1], late, made=["bank.csv", "calc.csv"]) == ""
    (tmp_path / "pack.zip").unlink()                         # an archive is never read to its end, and then nobody is accused
    assert MISSING in told(tmp_path, calls, late, made=["bank.csv", "calc.csv"], lines=[*BOOK, RAFFLE])


# ---------- programs, guides, helpers, typed figures --------------------------------------------------------------------------------------------
DECK = TT._GUIDES / "slides" / "deck.py"


@pytest.mark.parametrize("call", ["sed -n 1,9999p {}", "cat {}", "cat {0}; cat bank.csv", "grep -n . {}", "cat ~/.meshpool/skills/slides/SKILL.md"])
def test_the_text_of_a_program_or_a_guide_acquits_nothing(tmp_path, call):
    text = DECK.read_text(encoding="utf-8")
    figure = next(x for x in re.findall(r"\d{2,3}\.\d+", text) if x + "0" not in SAID)
    out = "\n".join(f"{DECK}:{i}: {x}" for i, x in enumerate(text.splitlines())) if call.startswith("grep") else text + ("\n" + CSV if "bank.csv" in call else "")
    (tmp_path / "bank.csv").write_text(CSV, encoding="utf-8")
    line = told(tmp_path, [bash(call.format(DECK), out)], lines=[*BOOK, f"Margin {figure}%"])
    assert "One figure in Club accounts.docx is not in your files" in line


def test_a_line_that_a_search_found_in_the_agents_own_notes_is_its_own(tmp_path):
    calls = [("write_file", {"path": "notes.md", "content": RAFFLE}, "ok"), bash("grep -rn 'Raffle\\|Hall' .", f"./notes.md:1:{RAFFLE}\n./bank.csv:2:Hall hire,412.75")]
    assert MISSING in told(tmp_path, calls, lambda r: (r / "notes.md").write_text(RAFFLE), made=["notes.md"], lines=[RAFFLE])
    assert told(tmp_path, calls, made=["notes.md"], lines=["Hall hire 412.75"]) == ""


def test_a_skill_the_person_wrote_is_theirs(tmp_path):
    assert told(tmp_path, [bash("cat ~/.meshpool/skills/our-rates/SKILL.md", SAID)]) == ""


def test_a_helper_that_worked_on_the_agents_own_file_settles_nothing(tmp_path):
    line = told(tmp_path, [("delegate_task", {"tasks": [{"goal": "Check the sums in Club accounts.docx"}]}, SAID)])
    assert line.startswith("I could not compare some figures in Club accounts.docx with your files, because the automatic comparison can't read what a helper reported")
    typed = ("delegate_task", {"tasks": [{"goal": "Is a raffle of 918,250.40 likely?"}]}, "A raffle of 918,250.40 is high.")
    assert MISSING in told(tmp_path, [typed], lines=[RAFFLE])


def test_a_program_without_a_connector_shows_no_source(tmp_path):
    ran = ("run_code", {"code": "import json\nrows = [2000 + 318.4]\nprint(json.dumps(rows), rows.count(1))"}, SAID)
    assert MISSING in told(tmp_path, [ran])
    assert told(tmp_path, [("run_code", {"code": "for m in mail.search(query='bank'):\n    print(m)"}, SAID)]) == ""


@pytest.mark.parametrize("typed, out", [("online = 47350.18\nprint(d.amount.sum(), online)", "4695.25 47350.18"), ("print(f'{d.amount.sum()} {47350.18:,.2f}')", "4695.25 47,350.18"),
                                        ("x = [('Raffle', 47350.18)]\nprint('Total', d.amount.sum(), x)", "Total 4695.25 [('Raffle', 47350.18)]")])
def test_a_typed_figure_beside_a_real_one_is_no_source(tmp_path, typed, out):
    (tmp_path / "bank.csv").write_text(CSV, encoding="utf-8")
    call = bash(f"python3 - <<'E'\nimport pandas as pd\nd = pd.read_csv('bank.csv')\n{typed}\nE", out)
    assert MISSING in told(tmp_path, [call], lines=["Online orders added 47,350.18"])
    assert told(tmp_path, [call], lines=["In all 4,695.25"]) == ""


def test_a_limit_in_the_code_is_no_typed_figure():
    text = "Fees 500.00 and 1,000.00"
    assert TT._without(text, "d = d[d.amount >= 500]; print(d.head(1000))") == text
    assert "1,000" not in TT._without(text, "fees = 1000.0") and "500.00" in TT._without(text, "fees = 1000.0")


# ---------- places on a map ----------------------------------------------------------------------------------------------------------------------
def test_only_the_place_is_left_out_of_a_json_file():
    shape = {"type": "Polygon", "coordinates": [[[1.5, 2.5], [3.5, 4.5]]]}
    text = json.dumps({"geometry": shape, "sales": [7.25, 8.75], "coordinates": [9.5, 9.75], "more": [6.5, 5.5]})
    left = H._without_places(text, False)
    assert all(x in left for x in ("7.25, 8.75", "6.5, 5.5")) and not any(x in left for x in ("1.5", "4.5", "9.75"))
    t = time.process_time()
    H._without_places('{"coordinates": [1.5, 2.5], "sales": [1, 2]},' * 60_000, False)
    assert time.process_time() - t < 3


# ---------- numbers in other languages, and more totals --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("written, read", [
    ("121 480,50 €", "121,480.50 €"), ("121\u202f480,50", "121,480.50"), ("121.480,50", "121,480.50"), ("١٢١٬٤٨٠٫٥٠", "121,480.50"), ("1'234.50", "1,234.50"),
    ("12,34,567.50", "1,234,567.50"), ("1.234.567", "1,234,567"), ("46,5 %", "46.5 %"), ("٢٫٥٪", "2.5%"), ("121,480.50", "121,480.50"), ("in 2026 450 came", "in 2026 450 came"),
    ("12.10.2026", "12.10.2026"), ("580,690,13900", "580,690,13900"), ("1,234 of 5,678", "1,234 of 5,678"), ("1.234", "1.234")])
def test_a_number_is_read_as_its_language_writes_it(written, read):
    assert LT.plain(written, LT.writes_comma(written)) == read


@pytest.mark.parametrize("lines, source", [(["Umsatz 1.234 Stück"], "1234 pieces"), (["Umsatz 1.234 Stück und 46,5 %"], "1.234 Stück, 46,5 %"), (["Ventes de 5,3 millions"], "5300000 euros"),
                                           (["Umsatz 5,3 Mio. €"], "Mio. € | 5,3"), (["Lille sold 1,234 pieces"], "1234 pieces"), (["المبيعات ١٢٫٥ مليون"], "12,500,000")])
def test_the_same_amount_in_another_form_is_found(tmp_path, lines, source):
    (tmp_path / "book.txt").write_text(source, encoding="utf-8")
    assert turn(tmp_path, lines=lines)["line"] == ""


def test_months_in_a_row_shares_and_several_files_are_added_up(tmp_path):
    rows = _ledger(6000)

    def total(f):
        return sum(x[3] for x in rows if f(x))
    lines = [f"January to November: {total(lambda x: x[0] < '2026-12'):,.2f}", f"Lille from April to September: {total(lambda x: x[1] == 'Lille' and '2026-04' <= x[0] < '2026-10'):,.2f}",
             f"The first half came to {total(lambda x: x[0] < '2026-07'):,.2f}", f"Lille made up {total(lambda x: x[1] == 'Lille') / total(bool) * 100:.1f}% of sales",
             f"The year came to {total(bool):,.2f}"]
    for m in range(1, 13):
        (tmp_path / f"{m:02}.csv").write_text("date,branch,paid,amount\n" + "\n".join(",".join(map(str, x)) for x in rows if x[0][5:7] == f"{m:02}"), encoding="utf-8")
    assert turn(tmp_path, lines=lines)["line"] == ""
    assert "47,350.18" in turn(tmp_path, lines=["Online orders added 47,350.18"])["line"]


@pytest.mark.parametrize("shops", [3, 5, 8, 12])
@pytest.mark.parametrize("n", [60, 300, 6000])
def test_a_right_share_is_never_called_missing(tmp_path, shops, n):
    """Among many shops of one size a share can't be told from a wrong one near it: then it is doubted at most."""
    r = random.Random(7)
    rows = [(f"2026-{r.randint(1, 12):02}-{r.randint(1, 28):02}", f"Shop {'ABCDEFGHIJKL'[r.randrange(shops)]}", round(r.uniform(50, 900), 2)) for _ in range(n)]
    (tmp_path / "s.csv").write_text("date,shop,amount\n" + "\n".join(",".join(map(str, x)) for x in rows), encoding="utf-8")
    share = sum(x[2] for x in rows if x[1] == "Shop B") / sum(x[2] for x in rows) * 100
    assert MISSING not in turn(tmp_path, lines=[f"Shop B made up {share:.1f}% of sales"])["line"]


@pytest.mark.parametrize("rows", [250, 1000, 3500])
def test_a_workbook_of_a_middle_size_is_added_up_too(tmp_path, rows):
    import openpyxl
    wb, data = openpyxl.Workbook(), _ledger(rows)
    for x in [("date", "branch", "paid", "amount"), *data]:
        wb.active.append(x)
    wb.save(tmp_path / "sales.xlsx")
    right = [f"{b} sold {sum(x[3] for x in data if x[1] == b):,.2f}" for b in ("Lille", "Lyon", "Nice")]
    assert turn(tmp_path, lines=right)["line"] == "" and "47,350.18" in turn(tmp_path, lines=["Online orders added 47,350.18"])["line"]


def test_two_tables_of_a_sheet_are_two_and_a_short_row_is_none():
    text = "date | branch | amount | note\n2026-01-05 | Lille | 10.5 | late\n2026-01-06 | Lyon | 20.25\n2026-01-07 | Lille | 30\nbranch | rent\nLille | 100.5\nLyon | 200\nLille | 5"
    first, second = LT._tables(text)
    assert [len(r) for r in first] == [4] * 4 and second[0] == ["branch", "rent"]
    assert LT.found(H._numbers("60.75")[0], LT.totals(text)) and LT.found(H._numbers("305.5")[0], LT.totals(text))


def test_an_average_or_a_share_is_not_found_by_chance():
    sums, r = LT.totals("\n".join(" | ".join(map(str, x)) for x in [("date", "branch", "paid", "amount"), *_ledger(6000)])), random.Random(9)
    for low, high, form in ((1, 90, "{:.1f}%"), (1, 9, "${:.2f} million"), (400, 550, "{:.1f}"), (1000, 900000, "{:,.0f}")):         # 25 and 34 in a hundred before
        assert sum(LT.found(H._numbers(form.format(r.uniform(low, high)))[0], sums) for _ in range(1000)) < 40, form


# ---------- whole turns: the commands really run, the model is a script ------------------------------------------------------------------------
BUILD = """import csv, docx
d = docx.Document()
for r in list(csv.reader(open("bank.csv")))[1:]:
    d.add_paragraph(f"{r[0]} £{float(r[1]):,.2f}")
d.save("Club accounts.docx")
"""


def whole_turn(tmp_path, monkeypatch, commands, before, during=lambda r: None):
    """The agent's last answer. `during` happens while it works, after its first command was sent for."""
    from meshpool_harness.agent import core
    for k, v in (("MESHPOOL_API_KEY", "k"), ("MH_LEAN_WORK", "0"), ("MH_DOC_CACHE", "0")):
        monkeypatch.setenv(k, v)
    root = tmp_path / "work"
    root.mkdir()
    (root / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    before(root)
    for p in root.iterdir():
        os.utime(p, (time.time() - 900,) * 2)
    todo = [("bash", {"command": c}) for c in commands]
    seen = []

    def post(self, base, key, body, stream):
        if len(todo) == len(commands) - 1:
            during(root)
        msg = {"role": "assistant", "content": "The accounts are in Club accounts.docx."}
        if todo:
            tool, args = todo.pop(0)
            msg = {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{len(todo)}", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}}, False

    def checker(system, user, model=""):
        seen.append(user)
        ids = re.findall(r"(?m)^\[(\d+)\] ", user.split("\n\nSource documents:\n", 1)[0])
        return json.dumps({"items": [{"id": int(i), "status": "unsupported"} for i in ids]})
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setattr(core.Agent, "_post", post)
    monkeypatch.setattr(H, "_chat", checker)
    agent = core.Agent(str(root), emit=lambda e: None, mode="auto", sessions_dir=str(tmp_path / "s"))
    agent.send("Make a one-page Word memo of the club accounts from the bank export")
    assert (root / "Club accounts.docx").is_file() and not todo, [str(m.get("content"))[:600] for m in agent.messages if m.get("role") == "tool"]
    return next(str(m["content"]) for m in reversed(agent.messages) if m.get("role") == "assistant" and not m.get("tool_calls"))


def py(code):
    return f"{sys.executable} - <<'E'\n{code}\nE"


LOOK = py("print('looking')")
TURNS = {"their own export script makes the file": ([f"{sys.executable} export_bank.py", py(BUILD)], lambda r: (r / "export_bank.py").write_text(f"open('bank.csv', 'w').write({CSV!r})\nprint('bank.csv, 3 rows')\n"), lambda r: None),
         "they drop the file in while it works": ([LOOK, py(BUILD)], lambda r: None, lambda r: (r / "bank.csv").write_text(CSV)),
         "they save a newer one while it works": ([LOOK, py(BUILD)], lambda r: (r / "bank.csv").write_text("item,amount\nOpening,1.10\n"), lambda r: (r / "bank.csv").write_text(CSV))}


@pytest.mark.parametrize("name", TURNS)
def test_a_whole_turn_on_a_file_that_came_while_it_worked_accuses_nobody(tmp_path, monkeypatch, name):
    said = whole_turn(tmp_path, monkeypatch, *TURNS[name])
    assert MISSING not in said and "could not compare" not in said, said


def test_a_whole_turn_on_a_table_the_agent_made_up_is_told(tmp_path, monkeypatch):
    made = py(f"open('bank.csv', 'w').write({CSV!r})")
    assert MISSING in whole_turn(tmp_path, monkeypatch, [made, py(BUILD)], lambda r: None)
