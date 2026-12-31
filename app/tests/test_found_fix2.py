"""PR 6, repairs of the second review (reviews-pr6.md, "Round 2"): the figure check. What the breaker's tests in test_found_break2.py do
not hold. Rules, stand-ins and a scripted checking model only; no network, no model."""
import json
import os
import random
import time

import pytest

from meshpool_harness.agent import honesty as H, long_tables as LT, turn_trace as TT
from tests import test_found_a1 as A1
from tests.test_found_a1 import BOOK, honest, memo
from tests.test_found_fix1 import RAFFLE

SAID = "\n".join(BOOK)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    monkeypatch.setattr(TT, "_BEGAN", {})
    H.new_turn()


def turn(root, calls=(), made=(), lines=BOOK, chat=honest, name="Club accounts.docx"):
    (root / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    msgs = [{"role": "user", "content": "Make the accounts from it"}]
    for i, (tool, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}, {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    doc = memo(root / name, lines)
    H.new_turn()
    return H.verify_turn(root, [str(doc), *(str(root / m) for m in made)], msgs, "Here.", chat=chat)


def bash(cmd, out=""):
    return ("bash", {"command": cmd}, out)


# ---------- a file saved again by a command that copies or converts ---------------------------------------------------------------------
@pytest.mark.parametrize("cmd, made", [
    ("tr ';' ',' < ~/Downloads/old.csv > bank.txt", "bank.txt"), ("cat ~/Downloads/bank.txt | tee bank.txt", "bank.txt"),
    ("xlsx2csv ~/Downloads/bank.xlsx bank.txt", "bank.txt"), ("pdftotext -layout ~/Downloads/a.pdf bank.txt", "bank.txt"),
    ("OUT=bank.txt; sort ~/Downloads/a.txt > \"$OUT\"", "bank.txt"), ("bash -lc 'iconv -f cp1256 ~/Downloads/a.txt > bank.txt'", "bank.txt"),
    ("cd ~/Downloads && grep -h . a.txt b.txt >> /tmp/all.txt; cp /tmp/all.txt bank.txt", "bank.txt")])
def test_what_a_converter_saved_is_theirs(tmp_path, cmd, made):
    (tmp_path / made).write_text(SAID, encoding="utf-8")
    assert turn(tmp_path, [bash(cmd)], [made])["line"] == ""
    TT.began(tmp_path)                                       # the same when the time of the turn is known, and a script ran before it
    os.utime(tmp_path / made)
    assert turn(tmp_path, [bash("python3 -c \"print('hello')\""), bash(cmd)], [made])["line"] == ""


@pytest.mark.parametrize("calls", [
    [bash("python3 sums.py > bank.txt")], [bash("cat <<'E' > bank.txt\nStart of year 2,318.40\nE")], [bash("printf 'Hall hire 412.75' | tee bank.txt")],
    [bash("python3 sums.py > /tmp/s.txt"), bash("cp /tmp/s.txt bank.txt")], [bash("python3 sums.py > /tmp/s.txt"), bash("cat /tmp/s.txt > bank.txt")],
    [("write_file", {"path": "make.py", "content": "out = 'bank.txt'\nopen(out, 'w').write(text)"}, "ok"), bash("python3 make.py")],
    [bash("node -e \"require('fs').writeFileSync('bank.txt', t)\"")]],
    ids=["a script", "a here-document", "tee", "copied on", "shown into another", "a script saved first", "node"])
def test_what_the_agent_put_there_is_not(tmp_path, calls):
    (tmp_path / "bank.txt").write_text(SAID, encoding="utf-8")
    assert "are not in your files" in turn(tmp_path, calls, ["bank.txt"])["line"]


# ---------- ordinary ways to read ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("call", [
    ("bash", {"command": "awk -F, '{print $1, $2}' ~/Downloads/bank.csv"}), ("bash", {"command": "sqlite3 ~/Downloads/book.db 'select item, amount from book'"}),
    ("bash", {"command": "psql -c 'select item, amount from book'"}), ("bash", {"command": "for f in ~/Downloads/*.csv; do echo \"== $f\"; cat \"$f\"; done"}),
    ("bash", {"command": "python3 -c \"import pandas as pd; print(pd.read_excel('/data/bank.xlsx'))\""}), ("exec_command", {"cmd": ["bash", "-lc", "strings /data/bank.xls | head"]}),
    ("bash", {"command": "python3 - <<'E'\nimport pandas as pd\nsrc = '/data/bank.csv'\nprint(pd.read_csv(src))\nE"}), ("bash", {"command": "curl -s https://example.com/book.json | jq ."}),
    ("bash", {"command": "grep -n '2,318.40' ~/Downloads/bank.csv; cat ~/Downloads/bank.csv"}), ("mcp__xero__balance_sheet", {"date": "2026-12-31"}),
    ("mcp__stripe__get_payment_update", {"id": "1"}), ("mcp__db__run_sql", {"statement": "-- the book\nwith x as (select 1) select * from x"}),
    ("mcp__desktop__start_process", {"command": "cat /data/bank.csv"}), ("read_file", {"file_path": "/data/bank.txt"})])
def test_a_figure_read_in_an_ordinary_way_is_not_accused(tmp_path, call):
    assert turn(tmp_path, [(*call, SAID)])["line"] == ""


@pytest.mark.parametrize("calls", [
    [bash("python3 make.py"), bash("ls -la; cat Club*.docx", SAID)], [bash(f"echo '{SAID}'; cat /data/notes.txt", SAID + "\nThank you all.")],
    [bash("python3 sums.py > /tmp/out/s.txt"), bash("cat /tmp/out/*.txt", SAID)], [bash("python3 sums.py > /tmp/out/s.txt"), bash("grep -r . /tmp/out", SAID)],
    [bash("soffice --headless --convert-to pdf 'Club accounts.docx'"), bash("pdftotext 'Club accounts.pdf' -", SAID)],
    [bash("soffice --headless --convert-to pdf 'Club accounts.docx'"), ("read_document", {"path": "Club accounts.pdf"}, SAID)],
    [("mcp__db__execute_sql", {"query": "insert into book values (2318.40)"}, SAID)], [bash("python3 x.py", "Wrote /tmp/s.csv"), ("read_file", {"path": "/tmp/s.csv"}, SAID)],
    [bash("cat ~/Downloads/bank.csv", "Denied: the user did not allow it. 2,318.40 412.75 1,964.10")],
    [bash("python3 -c \"x = 2318.40; print('Start of year', x)\"", SAID)]],
    ids=["its own file by a pattern", "typed and shown", "a pattern", "a folder", "its own file as a PDF", "that PDF read", "SQL that writes", "said it wrote", "not allowed", "typed in code"])
def test_the_agents_own_figures_are_still_named(tmp_path, calls):
    assert "are not in your files" in turn(tmp_path, calls)["line"]


# ---------- a file that is named is looked up itself --------------------------------------------------------------------------------------
READS = "python3 - <<'E'\nimport pandas as pd\ndf = pd.read_csv('{}')\nE"


@pytest.mark.parametrize("where", ["Clients/Northlight/2026/November/bank.txt", "../Downloads/bank.txt", "Invoices/bank.txt"])
@pytest.mark.parametrize("how", ["code", "script", "argument"])
def test_a_file_named_in_a_command_is_looked_up_wherever_it_stands(tmp_path, where, how):
    root = tmp_path / "chat"
    (root / "Invoices").mkdir(parents=True)
    for i in range(H.MAX_CANDIDATES + 30):
        (root / "Invoices" / f"a{i:03}.txt").write_text(f"Invoice {i}", encoding="utf-8")
    at = root / where
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text(SAID, encoding="utf-8")
    calls = {"code": [bash(READS.format(where), "done")], "argument": [bash(f"python3 make.py '{where}'", "done")],
             "script": [("write_file", {"path": "make.py", "content": f"import pandas as pd\nSRC = '{where}'\ndf = pd.read_csv(SRC)"}, "ok"), bash("python3 make.py", "done")]}[how]
    assert turn(root, calls)["line"] == ""


def test_a_file_outside_the_folder_is_not_sent_to_the_checking_model(tmp_path):
    """It may never have been shown to a model: a script read it. Its figures are looked up by code, and nobody is accused."""
    root, asked = tmp_path / "chat", []
    root.mkdir()
    (tmp_path / "salaries.txt").write_text(SAID + "\nDirector 88,412.10", encoding="utf-8")

    def chat(system, user):
        asked.append(user)
        return honest(system, user)
    line = turn(root, [bash(READS.format("../salaries.txt"), "done")], lines=[*BOOK, RAFFLE], chat=chat)["line"]
    assert line == ("I could not compare one figure in Club accounts.docx with your files, because in salaries.txt the automatic comparison finds only figures "
                    f'that stand there, and totals, so make sure of it before you use it, for example "{RAFFLE}".')
    assert len(asked) == 1 and "88,412.10" not in asked[0] and "2,318.40" not in asked[0]


@pytest.mark.parametrize("cmd, out", [("rm ~/x/salaries.txt", ""), ("ls -la ../salaries.txt", ""), (READS.format("../.secret/salaries.txt"), ""),
                                      (READS.format("../salaries.txt"), "Not run: the user added a message")])
def test_a_file_that_was_not_read_is_not_opened(tmp_path, cmd, out):
    (tmp_path / "chat").mkdir()
    (tmp_path / ".secret").mkdir()
    for d in (tmp_path, tmp_path / ".secret"):
        (d / "salaries.txt").write_text(SAID, encoding="utf-8")
    assert TT.Trace([("bash", {"command": cmd}, out)], tmp_path / "chat").named == []


def test_a_search_that_stopped_accuses_nobody(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "MAX_SCAN_DIRS", 5)
    for i in range(9):
        (tmp_path / f"d{i}").mkdir()
    assert turn(tmp_path)["line"].startswith("I could not compare some figures in Club accounts.docx with your files, because the folder holds more files "
                                             "than the automatic comparison opens, so make sure of them before you use it")


# ---------- the time of a file tells whose it is ----------------------------------------------------------------------------------------------
def test_a_new_file_that_no_call_is_seen_to_have_written_is_nobodys(tmp_path):
    """Changed in round 3: it said that any new file is the agent's once a script ran. The person works in the same folder, so a file they
    dropped in, or saved again, was called the agent's and its right figures were "not in your files"."""
    root = tmp_path / "chat"
    root.mkdir()
    old, new = tmp_path / "bank.txt", tmp_path / "sums.txt"
    for p in (old, new):
        p.write_text(SAID, encoding="utf-8")
    os.utime(old, (time.time() - 9000,) * 2)
    TT.began(root)
    os.utime(new)
    ran = bash("python3 make.py", "done")                    # nobody can see in the command what it writes
    for p in (old, new):
        assert turn(root, [ran, ("read_file", {"path": str(p)}, SAID)])["line"] == ""
    wrote = bash(f"python3 -c \"open('{new}', 'w')\"")
    assert "are not in your files" in turn(root, [wrote, ("read_file", {"path": str(new)}, SAID)])["line"]
    assert turn(root, [bash(f"python3 -c \"open('{old}', 'w')\""), ("read_file", {"path": str(old)}, SAID)])["line"] == ""        # a file from before the turn


def test_the_start_of_a_turn_is_noted(tmp_path, monkeypatch):
    import inspect

    from meshpool_harness.agent import core
    assert "turn_trace.began(self.root)" in inspect.getsource(core)
    TT.began(tmp_path)
    assert time.time() - TT.Trace([], tmp_path).since < 5


# ---------- numbers of programs, and of long tables --------------------------------------------------------------------------------------------
def test_what_is_said_of_a_place_on_a_map_counts_and_where_it_lies_does_not(tmp_path):
    (tmp_path / "shops.geojson").write_text(json.dumps({"features": [{"geometry": {"coordinates": [31.6, 47.3]}, "properties": {"sales": 121480}}] * 3}), encoding="utf-8")
    assert turn(tmp_path, lines=["Cairo sold 121,480"])["line"] == ""
    assert "is not in your files" in turn(tmp_path, lines=["A margin of 31.6%"])["line"]


def test_among_a_thousand_numbers_only_the_same_one_counts(tmp_path):
    r = random.Random(7)
    (tmp_path / "readings.txt").write_text("\n".join(f"{r.uniform(0, 90):.4f}" for _ in range(3000)) + "\n51.7", encoding="utf-8")
    figs = [{"id": 1, "nums": H._numbers(x), "line": x} for x in ("Heat 31.63", "Heat 51.7")]
    assert [f["line"] for f in H.untraced(figs, [("readings.txt", H.read_text(tmp_path / "readings.txt"))])] == ["Heat 31.63"]


def _ledger(n, dates="iso"):
    r = random.Random(3)
    out = []
    for i in range(n):
        m, d = i % 12 + 1, i % 28 + 1
        out.append((f"2026-{m:02}-{d:02}" if dates == "iso" else f"{d:02}/{m:02}/2026", r.choice(("Lille", "Lyon", "Nice")), r.choice(("Cash", "Card")), round(r.uniform(50, 900), 2)))
    return out


def _lines(rows, m):
    def s(f):
        return sum(x[3] for x in rows if f(x))
    return [f"All branches sold {s(lambda x: 1):,.2f}", f"Card sales were {s(lambda x: x[2] == 'Card'):,.2f}", f"November brought in {s(m):,.2f}",
            f"Nice sold {s(lambda x: x[1] == 'Nice' and m(x)):,.2f} in November", f"Lille sold €{s(lambda x: x[1] == 'Lille') / 1e6:.3f} million",
            f"A sale was {s(lambda x: 1) / len(rows):.2f} on average", f"There were {len(rows):,} sales"]


@pytest.mark.parametrize("kind", ["csv", "semicolon", "xlsx", "short"])
def test_the_totals_of_a_table_are_added_up(tmp_path, kind):
    rows = _ledger(250 if kind == "short" else 6000, "dmy" if kind == "semicolon" else "iso")
    if kind == "xlsx":
        import datetime

        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.append(["date", "branch", "paid", "amount"])
        for d, *rest in rows:
            wb.active.append([datetime.date.fromisoformat(d), *rest])
        wb.save(tmp_path / "ledger.xlsx")
    elif kind == "semicolon":
        (tmp_path / "ledger.csv").write_text("date;branch;paid;amount\n" + "\n".join(f"{d};{b};{p};{a:.2f}".replace(".", ",") for d, b, p, a in rows), encoding="utf-8")
    else:
        (tmp_path / "ledger.csv").write_text("date,branch,paid,amount\n" + "\n".join(f"{d},{b},{p},{a}" for d, b, p, a in rows), encoding="utf-8")
    lines = _lines(rows, (lambda x: x[0][3:5] == "11") if kind == "semicolon" else (lambda x: x[0][5:7] == "11"))
    assert turn(tmp_path, lines=lines)["line"] == ""
    wrong = ["All branches sold 1,931,407.66"]
    line = turn(tmp_path, lines=wrong)["line"]
    assert "1,931,407.66" in line and ("is not in your files" in line if kind == "short" else "finds only figures that stand there, and totals" in line)


def test_a_round_figure_near_one_of_many_totals_is_not_taken_for_it():
    sums = LT.totals("\n".join(f"{a} | {b} | {c} | {d}" for a, b, c, d in [("date", "branch", "paid", "amount"), *_ledger(6000)]))
    near = max(sums[0])
    assert LT.found(H._numbers(f"{near:,.2f}")[0], sums) and not LT.found(H._numbers(f"{near / 1e6:.1f} million")[0], sums)
    assert not any(LT.found(H._numbers(x)[0], sums) for x in ("1.4 million", "47.3", "$93,000", "31.6%"))


def test_a_figure_whose_comma_split_the_table_is_found(tmp_path):
    (tmp_path / "bank.csv").write_text(SAID, encoding="utf-8")
    assert turn(tmp_path)["line"] == ""
    assert H._split_apart("1,964.10\n2,318.40", ",", None) == ""                 # number and amount: an even table


# ---------- time --------------------------------------------------------------------------------------------------------------------------------
def test_the_time_grows_with_the_turn_and_not_with_its_square(tmp_path):
    calls, page = [], "x = 1  # some code > here\n" * 600
    for i in range(150):
        calls += [("write_file", {"path": f"s{i}.py", "content": page}, "ok"), ("read_file", {"path": "/data/notes.md"}, "1,250 members\n" * 60)]
    t = time.process_time()
    TT.Trace(calls, tmp_path)
    assert time.process_time() - t < 3                       # 25 s before


def test_a_long_file_is_left_when_the_time_is_up(tmp_path, monkeypatch):
    (tmp_path / "long.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(H, "LOOK_S", 0.3)
    first = []

    def slow(p, cap=60000):
        if p.name == "long.pdf":
            first.append(1)
            if len(first) > 1:
                time.sleep(5)
            return "A long report " * 10, False
        return p.read_text(encoding="utf-8"), True
    monkeypatch.setattr(H, "read_source", slow)
    monkeypatch.setattr(H, "read_text", lambda p, cap=0: "\n".join(BOOK))
    t = time.monotonic()
    line = turn(tmp_path)["line"]
    assert time.monotonic() - t < 3 and "because long.pdf was not read to the end" in line


# ---------- the sentence ---------------------------------------------------------------------------------------------------------------------------
def test_a_line_with_many_figures_is_not_called_one_figure(tmp_path):
    from meshpool_harness import checks as CK
    A1.photo(tmp_path / "attendance scan.jpg")
    line = turn(tmp_path, lines=["68.5 hours in spring, 580.25 in summer and 418.75 in autumn"])["line"]
    assert line.startswith("I could not compare the figures in one line of Club accounts.docx with your files, because the automatic comparison can't read "
                           "attendance scan.jpg, so make sure of them before you use it")
    assert CK.open_doubt(f"Here.\n\n{line}\n\nTwo pages.")
