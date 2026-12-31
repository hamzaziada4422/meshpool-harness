"""PR 6, repairs of the first review (reviews-pr6.md, "Round 1"): what the breaker's tests in test_found_break1.py do not hold. Rules,
stand-ins and a scripted checking model only; no network, no model."""
import json
import zipfile

import pytest

from meshpool_harness import checks as CK
from meshpool_harness.agent import honesty as H
from tests import test_found_a1 as A1
from tests.test_found_a1 import BOOK, FILL, honest, memo, photo

RAFFLE = "Raffle £918,250.40"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    H.new_turn()


def turn(root, files, calls=(), final="Here.", lang="en", **kw):
    """The check at the end of a turn that made `files` and ran `calls`: (tool, arguments, output)."""
    msgs = [{"role": "user", "content": "Make the accounts"}]
    for i, (tool, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}, {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    H.new_turn()
    return H.verify_turn(root, [str(f) for f in files], msgs, final, chat=honest, lang=lang, **kw)


# ---------- a figure that could not be compared is said, and accuses nobody ----------------------------------------------------------
def _report(d):
    memo(d / "annual report.docx", FILL + FILL)


def _photo(d):
    photo(d / "team photo.jpg", [])


def _damaged(d):
    (d / "old.pdf").write_bytes(b"%PDF-1.4 broken")


def _export(d):
    (d / "ledger.csv").write_text("id,amount\n" + "\n".join(f"{i},{i * 7 + 1000}.25" for i in range(9000)), encoding="utf-8")


@pytest.mark.parametrize("beside, name, why", [(_report, "annual report.docx", "in annual report.docx the automatic comparison finds only figures that stand there, and totals"),
                                               (_photo, "team photo.jpg", "the automatic comparison can't read team photo.jpg"),
                                               (_damaged, "old.pdf", "the automatic comparison can't read old.pdf"), (_export, "ledger.csv", "in ledger.csv the automatic comparison finds only figures that stand there, and totals")])
def test_an_invented_figure_beside_a_file_not_read_whole_is_told(tmp_path, beside, name, why):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    beside(tmp_path)
    got = turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])], final="All figures match your files.")
    assert got["result"]["status"] == "not_compared" and got["result"]["open"] == [{"file": "Accounts.docx", "line": RAFFLE}]
    assert got["line"] == (f"I could not compare one figure in Accounts.docx with your files, because {why}, so make sure of it before you use it, "
                           f'for example "{RAFFLE}". It says above that they tie out, which I could not check.')
    assert CK.footer("Checked: looked at Accounts.docx; no problems found.", {}, reply=f"Here.\n\n{got['line']}\n\nTwo pages.")[0] == "Checked"
    ar = turn(tmp_path, [tmp_path / "Accounts.docx"], lang="ar")["line"]
    assert name in ar and "لم أتمكن من مقارنة أحد الأرقام" in ar and not A1.accused(ar)
    assert CK.footer("Checked: looked at Accounts.docx; no problems found.", {}, reply=f"تم.\n\n{ar}\n\nصفحتان.")[0] == "Checked"


@pytest.mark.parametrize("beside", [_report, _photo, _damaged, _export])
def test_and_nothing_when_every_figure_is_found(tmp_path, beside):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    beside(tmp_path)
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", BOOK)])["line"] == ""


def test_a_figure_far_down_a_long_export_is_found(tmp_path):
    _export(tmp_path)
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", ["The last entry was 63,993.25"])])["line"] == ""


def test_thank_you_notes_do_not_switch_the_check_off(tmp_path):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    for i in range(30):
        (tmp_path / f"a note {i:02}.txt").write_text("Dear all, thanks.", encoding="utf-8")
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", BOOK)])["line"] == ""
    line = turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])])["line"]
    assert "One figure in Accounts.docx is not in your files" in line and "918,250.40" in line


def test_what_the_checking_model_can_work_out_is_not_told(tmp_path):
    """A photo in the folder, and a share of two figures of the other file: the model that checks says "derived"."""
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    _photo(tmp_path)
    made = memo(tmp_path / "Accounts.docx", ["The hall takes 17.8% of it"])
    H.new_turn()
    assert H.verify_turn(tmp_path, [str(made)], [], "Here.", chat=lambda s, u: '{"items": [{"id": 1, "status": "derived"}]}')["line"] == ""


# ---------- what the turn made itself is no source, and no file that could not be read ------------------------------------------------
def test_a_chart_the_turn_drew_is_no_file_of_theirs(tmp_path):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    made = [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE]), photo(tmp_path / "chart.png")]
    draw = ("bash", {"command": "python3 - <<'E'\nimport matplotlib.pyplot as plt\nplt.savefig('chart.png')\nE"}, "")
    for calls in ([], [draw]):
        line = turn(tmp_path, made, calls)["line"]
        assert "One figure in Accounts.docx is not in your files" in line and "918,250.40" in line


@pytest.mark.parametrize("call", [("write_file", {"path": "work/data.csv", "content": "x"}, ""),
                                  ("bash", {"command": "python3 -c \"import csv; open('data.csv', 'w').write('Raffle;918250.40')\""}, ""),
                                  ("bash", {"command": "echo 'Raffle;918250.40' > data.csv"}, "")])
def test_a_table_the_agent_wrote_itself_is_no_source(tmp_path, call):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    (tmp_path / "data.csv").write_text("Raffle;918250.40\n", encoding="utf-8")
    line = turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE]), tmp_path / "data.csv"], [call])["line"]
    assert "is not in your files" in line


@pytest.mark.parametrize("call", [("bash", {"command": "unzip papers.zip"}, ""), ("bash", {"command": "cp ~/Downloads/raffle.csv ."}, ""),
                                  ("bash", {"command": "curl -s https://example.com/raffle.csv > raffle.csv"}, ""),
                                  ("mcp__gmail__download_attachment", {"id": "1", "filename": "raffle.csv"}, "saved raffle.csv")])
def test_a_table_the_turn_unpacked_or_fetched_still_is_one(tmp_path, call):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    (tmp_path / "raffle.csv").write_text("Raffle;918250.40\n", encoding="utf-8")
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE]), tmp_path / "raffle.csv"], [call])["line"] == ""


# ---------- what the agent read this turn ---------------------------------------------------------------------------------------------
SAID = "\n".join(BOOK)


def _read(tmp_path, *calls):
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    return turn(tmp_path, [memo(tmp_path / "Accounts.docx", BOOK)], calls)["line"]


@pytest.mark.parametrize("call", [
    ("bash", {"command": "cat ~/Downloads/bank.csv"}, SAID), ("bash", {"command": "cd /data && head -50 'bank slip.csv' | cut -d, -f1-4"}, SAID),
    ("read_file", {"path": "/data/bank.txt"}, SAID), ("mcp__meshpool_office__read_document", {"path": "/data/bank.pdf"}, SAID),
    ("mcp__notion__fetch", {"id": "x"}, SAID), ("mcp__crm__listDeals", {}, SAID), ("mcp__files__read_text_file", {"path": "/data/bank.csv"}, SAID)])
def test_what_a_reading_tool_showed_is_a_source(tmp_path, call):
    assert _read(tmp_path, call) == ""


@pytest.mark.parametrize("calls", [
    [("bash", {"command": "python3 make.py"}, SAID)], [("bash", {"command": f"echo '{SAID}'"}, SAID)], [("bash", {"command": "cat data.csv | python3 sums.py"}, SAID)],
    [("mcp__jupyter__run_code", {"code": "print(2318.40)"}, SAID)], [("mcp__docs__create_page", {"text": SAID}, SAID)],
    [("write_file", {"path": "/tmp/notes.txt", "content": SAID}, "ok"), ("read_file", {"path": "/tmp/notes.txt"}, SAID)],
    [("bash", {"command": "python3 sums.py > /tmp/out.csv"}, ""), ("bash", {"command": "cat /tmp/out.csv"}, SAID)],
    [("read_file", {"path": "make.py"}, SAID)], [("read_document", {"path": "Accounts.docx"}, SAID)]],
    ids=["script", "echo", "piped", "notebook", "a page it made", "its own note", "its own output", "its own script", "the file itself"])
def test_what_the_agent_made_up_itself_is_none(tmp_path, calls):
    assert "are not in your files" in _read(tmp_path, *calls)


# ---------- any kind of file ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["statement.940", "bank.qif", "export.yaml", "notes.rst", "events.ics", "log of the till.log"])
def test_a_text_file_of_any_ending_is_a_source(tmp_path, name):
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    (tmp_path / name).write_text(SAID, encoding="utf-8")
    made = memo(tmp_path / "Accounts.docx", BOOK)
    assert turn(tmp_path, [made])["line"] == ""
    assert "is not in your files" in turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])])["line"]


def test_programs_fonts_and_films_are_no_source_and_not_missed(tmp_path):
    (tmp_path / "book.txt").write_text(SAID, encoding="utf-8")
    (tmp_path / "make.py").write_text(f"text = '{RAFFLE}'", encoding="utf-8")
    for n in ("intro.mp4", "font.ttf", "app.exe", "state.xyz", "drawing.dwg"):
        (tmp_path / n).write_bytes(b"\0\1\2\3" * 300)
    line = turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])])["line"]
    assert "One figure in Accounts.docx is not in your files" in line


def test_a_folder_full_of_exports_does_not_push_their_table_out(tmp_path):
    (tmp_path / "a").mkdir()
    for i in range(H.MAX_CANDIDATES + 30):
        (tmp_path / "a" / f"{i:03}.json").write_text("{}", encoding="utf-8")
    (tmp_path / "z").mkdir()
    (tmp_path / "z" / "book.txt").write_text(SAID, encoding="utf-8")
    H.new_turn()
    assert H.source_texts(tmp_path, [], [])[0][0] == "book.txt" and len(H._candidates(tmp_path)) == H.MAX_CANDIDATES


def test_two_files_of_one_name_both_count(tmp_path):
    for d, text in (("a", SAID), ("b", "\n".join([*FILL, RAFFLE]))):
        (tmp_path / d).mkdir()
        (tmp_path / d / "notes.txt").write_text(text, encoding="utf-8")
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("y.txt", "y")
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])])["line"] == ""
