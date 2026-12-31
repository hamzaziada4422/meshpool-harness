"""PR 6, breaker, round 2: cases the scenario table did not have (rows K14 to K22 of scenarios-pr6.md). What fails here is a finding of
the review, not a broken test. Rules, stand-ins, a scripted checking model and Chromium only; no network, no model."""
import json
import os
import random
import threading
from pathlib import Path

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness.agent import honesty as H, look as LK
from tests import test_found_a1 as A1
from tests.test_found_a1 import BOOK, honest, memo
from tests.test_found_b3 import LAST, drawn, pg, reply  # noqa: F401

SAID = "\n".join(BOOK)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    H.new_turn()


def told(root, calls=(), made=(), lines=BOOK):
    """What the reply says about Club accounts.docx, made in a turn that ran `calls`: (tool, arguments, output)."""
    (root / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    msgs = [{"role": "user", "content": "Make the accounts from it"}]
    for i, (tool, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}, {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    doc = memo(root / "Club accounts.docx", lines)
    H.new_turn()
    return H.verify_turn(root, [str(doc), *(str(root / m) for m in made)], msgs, "Here.", chat=honest)["line"]


# ---------- K14: their file, turned into another kind by a command ----------------------------------------------------------------
@pytest.mark.parametrize("cmd, made", [("iconv -f cp1256 -t utf-8 ~/Downloads/old.csv > bank.csv", "bank.csv"), ("pdftotext ~/Downloads/statement.pdf - > bank.txt", "bank.txt"),
                                       ("cat ~/Downloads/bank.csv > bank.csv", "bank.csv")])
def test_their_file_saved_again_with_a_redirect_is_still_theirs(tmp_path, cmd, made):
    """New on this branch: the ">" makes it a file the agent wrote itself, and the right figures are called missing. Main says nothing."""
    (tmp_path / made).write_text(SAID, encoding="utf-8")
    assert told(tmp_path, [("bash", {"command": cmd}, "")], [made]) == ""


# ---------- K15: other ways to read a file or a connector --------------------------------------------------------------------------
@pytest.mark.parametrize("call", [
    ("bash", {"command": "pdftotext -layout ~/Downloads/bank.pdf -"}), ("bash", {"command": "jq . ~/Downloads/bank.json"}),
    ("bash", {"command": "echo '== bank'; cat ~/Downloads/bank.csv"}), ("bash", {"command": "find ~/Downloads -name 'bank*'; cat ~/Downloads/bank.csv"}),
    ("bash_many", {"commands": ["cat ~/Downloads/bank.csv"]}), ("mcp__supabase__execute_sql", {"query": "select item, amount from book"}),
    ("mcp__bigquery__run_query", {"sql": "select item, amount from book"})],
    ids=["pdftotext", "jq", "echo and cat", "find and cat", "bash_many", "a database", "a data warehouse"])
def test_right_figures_read_with_an_ordinary_command_or_a_database_are_not_accused(tmp_path, call):
    assert told(tmp_path, [(*call, SAID)]) == ""


# ---------- K16: the agent's own output is no source --------------------------------------------------------------------------------
@pytest.mark.parametrize("calls", [
    [("bash", {"command": "python3 -c \"from pathlib import Path; Path('/tmp/sums.txt').write_text('...')\""}, ""), ("bash", {"command": "cat /tmp/sums.txt"}, SAID)],
    [("bash", {"command": "python3 - <<'E'\nout = '/tmp/sums.txt'\nf = open(out, 'w')\nE"}, ""), ("bash", {"command": "cat /tmp/sums.txt"}, SAID)],
    [("mcp__excel__read_data_from_excel", {"filepath": "/x/Club accounts.docx"}, SAID)],
    [("mcp__files__read_multiple_files", {"paths": ["/x/Club accounts.docx"]}, SAID)]],
    ids=["write_text", "a name in a variable", "a connector reads the file itself", "a list of paths"])
def test_an_invented_figure_the_agent_reads_back_is_still_named(tmp_path, calls):
    """Main names these figures; on this branch the agent's own output passes as something it read."""
    assert "are not in your files" in told(tmp_path, calls)


@pytest.mark.parametrize("name", ["map.geojson", "package-lock.json"])
def test_thousands_of_numbers_of_a_program_acquit_nothing(tmp_path, name):
    """Main names the figure: a JSON file was no source there. Among 2,400 coordinates or version numbers any small figure is found."""
    r = random.Random(5)
    x = [[round(r.uniform(-9, 60), 4), round(r.uniform(-9, 60), 4)] for _ in range(1200)] if name == "map.geojson" else \
        {f"m{i}": f"{r.randint(0, 99)}.{r.randint(0, 99)}.{r.randint(0, 99)}" for i in range(3000)}
    (tmp_path / name).write_text(json.dumps(x), encoding="utf-8")
    assert "not in your files" in told(tmp_path, lines=["Nice had a margin of 31.6% and 47.3 staff hours"])


# ---------- K17: the totals of a long table ------------------------------------------------------------------------------------------
def test_right_totals_of_a_long_table_raise_no_doubt(tmp_path):
    """The most ordinary job there is: a list of sales, a memo with the total of each branch. From about 40,000 letters on every such memo
    gets "could not compare ... ledger.csv was not read to the end", though the code did look through the whole file."""
    r = random.Random(3)
    rows = [(i, ("Lille", "Lyon", "Nice")[i % 3], round(r.uniform(50, 900), 2)) for i in range(6000)]
    (tmp_path / "ledger.csv").write_text("id,branch,amount\n" + "\n".join(f"{a},{b},{c}" for a, b, c in rows), encoding="utf-8")
    lines = [f"{b} sold {sum(c for _, x, c in rows if x == b):,.2f}" for b in ("Lille", "Lyon", "Nice")]
    assert told(tmp_path, lines=lines) == ""


# ---------- K18: looking for sources ---------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_named_pipe_in_the_folder_does_not_hang_the_turn(tmp_path):
    """_is_source opens every file with an ending it does not know, and an open() of a pipe nobody writes to never comes back."""
    os.mkfifo(tmp_path / "control.pipe")
    t = threading.Thread(target=H._candidates, args=(tmp_path,), daemon=True)
    t.start()
    t.join(5)
    hangs = t.is_alive()
    if hangs:                                                # let the thread go
        os.close(os.open(tmp_path / "control.pipe", os.O_WRONLY | os.O_NONBLOCK))
    assert not hangs


def test_a_folder_of_scans_or_measurements_is_not_opened_file_by_file(tmp_path, monkeypatch):
    from meshpool_harness import docread_more as MORE
    for i in range(1500):
        (tmp_path / f"{i}.dcm").write_bytes(b"\0\1\2\3" * 10)
    opened, head = [], MORE.head_of
    monkeypatch.setattr(MORE, "head_of", lambda p, *a: opened.append(p) or head(p, *a))
    H._candidates(tmp_path)
    assert len(opened) <= 5 * H.MAX_CANDIDATES, len(opened)


# ---------- K19: "and" is written onto the figure in Arabic ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, want", [("الفرق -450 و-120 درهم.", ["-450", "-120"]), ("الهامش بين -5% و-3% هذا العام.", ["-5%", "-3%"]),
                                        ("النمو +8% و+3% في الفرعين.", ["+8%", "+3%"]), ("خسر الفرع ب-450 درهم.", ["-450"]),
                                        ("| البند | الفرق |\n|---|---|\n| المعادي | -5% و-3% |", ["-5%", "-3%"])],
                         ids=["and", "between", "plus", "by", "in a table"])
def test_a_sign_after_an_arabic_and_stands_before_its_number(pg, text, want):  # noqa: F811
    html = reply(pg, text)
    assert drawn(pg, LAST, *want) == want, html


# ---------- K20: two files of one name --------------------------------------------------------------------------------------------------
def test_a_look_at_one_report_is_no_look_at_the_other_of_the_same_name():
    from meshpool_harness.agent import core
    a, b = Path("/w/Lille/Report.docx"), Path("/w/Lyon/Report.docx")
    arg = core._summary("mcp__meshpool_office__view_output", {"path": "Lille/Report.docx"})[:100]
    steps = [{"tool": "write_file", "ok": True, "arg": "make.py"}, {"tool": "mcp__meshpool_office__view_output", "ok": True, "arg": arg}]
    assert b in LK._unseen(steps, [a, b]), arg


# ---------- K21, K22: words ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["5 slides on the React migration for the board", "3 slides on carousel ads performance", "Five slides about lazy loading for the CTO",
                                  "10 slides on the redesign of the login form, for the steering committee"])
def test_slides_about_a_web_page_are_still_slides(text):
    assert CAP.needs(text) == ["presentation"]


@pytest.mark.parametrize("text", ["Je fais une présentation demain, je stresse", "Je dois faire bonne présentation demain à l'entretien",
                                  "Necesito enviar una carta certificada, ¿cuánto cuesta?", "one slide rule for sale"])
def test_a_presentation_one_holds_and_a_letter_one_posts_are_no_files(text):
    assert CAP.needs(text) == []
