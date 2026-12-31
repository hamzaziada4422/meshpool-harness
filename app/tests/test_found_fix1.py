"""PR 6, repairs of the first review (reviews-pr6.md, "Round 1"): what the breaker's tests in test_found_break1.py do not hold. Rules,
stand-ins and a scripted checking model only; no network, no model."""
import json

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


@pytest.mark.parametrize("beside, name", [(_report, "annual report.docx"), (_photo, "team photo.jpg"), (_damaged, "old.pdf"), (_export, "ledger.csv")])
def test_an_invented_figure_beside_a_file_not_read_whole_is_told(tmp_path, beside, name):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    beside(tmp_path)
    got = turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, RAFFLE])], final="All figures match your files.")
    assert got["result"]["status"] == "not_compared" and [f["line"] for f in got["result"]["unsupported"]] == [RAFFLE]
    assert got["line"] == (f"I could not compare one figure in Accounts.docx with your files, because the automatic comparison could not read all of {name}, "
                           f'so make sure of it before you use it, for example "{RAFFLE}". It says above that they tie out, which I could not check.')
    assert CK.footer("Checked: looked at Accounts.docx; no problems found.", {}, reply=f"Here.\n\n{got['line']}\n\nTwo pages.")[0] == "Checked"
    ar = turn(tmp_path, [tmp_path / "Accounts.docx"], lang="ar")["line"]
    assert name in ar and "لم أتمكن من مقارنة أحد الأرقام" in ar and not A1.accused(ar)
    assert CK.footer("Checked: looked at Accounts.docx; no problems found.", {}, reply=f"تم.\n\n{ar}\n\nصفحتان.")[0] == "Checked"


@pytest.mark.parametrize("beside", [_report, _photo, _damaged, _export])
def test_and_nothing_when_every_figure_is_found(tmp_path, beside):
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    beside(tmp_path)
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", BOOK)])["line"] == ""


def test_what_the_checking_model_can_work_out_is_not_told(tmp_path):
    """A photo in the folder, and a share of two figures of the other file: the model that checks says "derived"."""
    (tmp_path / "book.txt").write_text("\n".join(BOOK), encoding="utf-8")
    _photo(tmp_path)
    made = memo(tmp_path / "Accounts.docx", ["The hall takes 17.8% of it"])
    H.new_turn()
    assert H.verify_turn(tmp_path, [str(made)], [], "Here.", chat=lambda s, u: '{"items": [{"id": 1, "status": "derived"}]}')["line"] == ""


# ---------- what the check never does: say more than main does (the fourth review) -----------------------------------------------------------
SAID = "\n".join(BOOK)
FETCH = {
    "a sheet in the cloud": "rows = gspread.oauth().open('Club').sheet1.get_all_values()", "a bucket": "rows = list(csv.reader(boto3.client('s3').get_object(Bucket='c', Key='b')['Body']))",
    "a mailbox": "rows = parse(imaplib.IMAP4_SSL('mail.club.org').fetch('1', '(RFC822)'))", "the clipboard": "rows = [r.split('\t') for r in pyperclip.paste().splitlines()]",
    "the newest download": "rows = csv.reader(open(max(Path.home().glob('Downloads/*'), key=os.path.getmtime)))", "a database": "rows = pymongo.MongoClient(U).club.bank.find()"}


@pytest.mark.parametrize("fetch", FETCH.values(), ids=list(FETCH))
@pytest.mark.parametrize("saved", ["bank.csv", "bank.txt"])
def test_a_table_a_script_fetched_is_theirs_wherever_it_came_from(tmp_path, fetch, saved):
    """The check that asked who had saved a file accused ten right memos of ten: it is on the branch local/pr6-figure-check."""
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    (tmp_path / saved).write_text("\n".join(f'"{x}"' for x in BOOK) if saved.endswith(".csv") else SAID, encoding="utf-8")
    calls = [("write_file", {"path": "get.py", "content": f"{fetch}\nsave(rows, '{saved}')"}, "ok"), ("bash", {"command": "python3 get.py"}, "done")]
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", BOOK), tmp_path / saved, tmp_path / "get.py"], calls)["line"] == ""


@pytest.mark.parametrize("name", ["mail.eml", "page.html", "old.xls", "scan.heic"])
def test_a_mail_a_page_or_a_picture_sent_from_the_terminal_starts_no_check(tmp_path, name):
    (tmp_path / name).write_text("Subject: hello\n\nSee you on Sunday at 1,250.75", encoding="utf-8")
    H.new_turn()
    pic = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "accounts please"}, pic]}]
    assert H.verify_turn(tmp_path, [str(memo(tmp_path / "Accounts.docx", BOOK))], msgs, "Here.", chat=honest)["line"] == ""


@pytest.mark.parametrize("title", ["Net debt (axis starts at 1,900,000)", "صافي الدين (المحور يبدأ من 1,900,000)"])
def test_the_note_about_the_axis_of_a_chart_is_no_figure(tmp_path, title):
    """The slides skill writes it into the title itself, and it was called missing from the person's files."""
    (tmp_path / "book.txt").write_text(SAID, encoding="utf-8")
    assert turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, title])])["line"] == ""
    assert "2,450,000" in turn(tmp_path, [memo(tmp_path / "Accounts.docx", [*BOOK, title.replace("(", "2,450,000 (")])])["line"]
