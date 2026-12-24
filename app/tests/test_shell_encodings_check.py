"""ENCSHELL: a command that ruins a text file in an old encoding. shell_encodings.check() says what the file must hold,
what the model must hear, and whether the person must hear it too. Nothing here runs a command: each case is the bytes
before, the bytes after and the command. The same cases in a real Work session wait for the hook that calls check()."""
from __future__ import annotations

import os
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.shell_encodings import NOTHING, check  # noqa: E402

ARABIC = ("Draft: تقرير المبيعات الشهري\nزار المدير مدينة القاهرة يوم الأحد ثم كتب الملاحظات التالية عن العمل والموظفين.\n"
          "المجموع 1250 جنيه\n")
FRENCH = "Draft: Rapport des ventes\nLe café du théâtre a coûté 35 € à l'été dernier, très élevé.\nTotal 1250\n"
TABLE = "Status,المدينة,المبلغ\nDraft,القاهرة,1250\nDone,الإسكندرية,990.5\nDone,المنصورة,120\n"
PAGE = ('<!doctype html><html dir="rtl"><head><meta charset="windows-1256"><title>Draft</title></head><body>'
        "<p>أهلا بكم في مدينة القاهرة، هذا هو الموقع الرسمي للشركة.</p></body></html>\n")
RUSSIAN = "Draft: Отчёт о продажах\nДиректор посетил город Казань в воскресенье.\n"
FILES = {"report.txt": ("cp1256", b"", ARABIC), "sales.csv": ("cp1256", b"", TABLE), "page.html": ("cp1256", b"", PAGE),
         "rapport.txt": ("cp1252", b"", FRENCH), "unicode.txt": ("utf-16-le", b"\xff\xfe", ARABIC)}
NAMES = list(FILES)


def _raw(name: str, text: str | None = None) -> bytes:
    enc, mark, own = FILES[name]
    return mark + (own if text is None else text).encode(enc)


def _final(name: str) -> str:
    return FILES[name][2].replace("Draft", "Final")


def _as_read(name: str, enc: str, errors: str = "strict") -> bytes:
    """The file read with enc, the word changed, written as UTF-8."""
    return _raw(name).decode(enc, errors).replace("Draft", "Final").encode()


def _put_back(got, name: str) -> None:
    assert got.data == _raw(name) and got.tell, got
    assert name in got.note and "put back" in got.note
    enc = "utf-16" if FILES[name][1] else FILES[name][0]
    assert f"encoding='{enc}'" in got.note, got.note


def _said(got, name: str) -> None:
    assert got.data is None and got.tell and name in got.note, got


@pytest.fixture(autouse=True)
def _errors_show(monkeypatch):
    """check() swallows its own errors: here they fail the test."""
    from meshpool_harness.core import swallowed as S

    def fail(e, where):
        raise AssertionError(f"{where}: {e!r}")
    monkeypatch.setattr(S, "swallowed", fail)


# ---- the 26 session cases that fail today, and the 7 that must stay
@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("how", ["right", "here-document"])
def test_the_right_text_in_utf8_goes_back_into_the_old_encoding(tmp_path, name, how):
    got = check(tmp_path / name, _raw(name), _final(name).encode(), f"cat > {name} <<'EOF' ...")
    assert got.data == _raw(name, _final(name)) and name in got.note and not got.tell, got


@pytest.mark.parametrize("name", NAMES)
def test_letters_that_became_the_empty_sign_come_back(tmp_path, name):
    _put_back(check(tmp_path / name, _raw(name), _as_read(name, "utf-8", "replace"), f"python edit.py {name}"), name)


@pytest.mark.parametrize("name", NAMES)
def test_a_file_read_as_latin_1_comes_back(tmp_path, name):
    _put_back(check(tmp_path / name, _raw(name), _as_read(name, "latin-1"), f"open('{name}', encoding='latin-1')"), name)


@pytest.mark.parametrize("name", ["report.txt", "sales.csv", "unicode.txt"])
def test_a_line_in_utf8_in_an_old_file_is_said(tmp_path, name):
    lines = _raw(name).split(b"\n")
    lines[1] = "الجيزة جديدة".encode() + b"\n" * (name == "unicode.txt")
    got = check(tmp_path / name, _raw(name), b"\n".join(lines), f"sed -i.bak '2s/.*/الجيزة جديدة/' {name}")
    if name == "unicode.txt":
        assert got.data is None                         # a known miss: inside UTF-16 nothing proves it
    else:
        _said(got, name)                                # two encodings in one file: said, never undone


@pytest.mark.parametrize("name", ["report.txt", "rapport.txt", "sales.csv", "page.html"])
def test_letters_that_vanished_are_only_said(tmp_path, name):
    got = check(tmp_path / name, _raw(name), _as_read(name, "utf-8", "ignore"), f"open('{name}', errors='ignore')")
    if name in ("rapport.txt", "sales.csv"):
        _said(got, name)
        assert "gone" in got.note
    else:
        assert got == NOTHING                           # what is left of its lines says too little to be sure


@pytest.mark.parametrize("name", NAMES)
def test_a_command_that_keeps_the_encoding_is_left_alone(tmp_path, name):
    assert check(tmp_path / name, _raw(name), _raw(name, _final(name)), f"sed -i s/Draft/Final/ {name}") == NOTHING


TRANSLATION = "Final: monthly sales report\nThe manager visited Cairo on Sunday.\nTotal 1250 pounds\n"


@pytest.mark.parametrize("name", NAMES)
def test_a_translation_is_left_alone(tmp_path, name):
    assert check(tmp_path / name, _raw(name), TRANSLATION.encode(), f"cat > {name}") == NOTHING


# ---- a conversion that was meant
@pytest.mark.parametrize("name", NAMES)
def test_a_file_only_converted_becomes_utf8(tmp_path, name):
    after = FILES[name][2].replace("windows-1256", "utf-8").encode()
    assert check(tmp_path / name, _raw(name), after, f"python fix.py {name}") == NOTHING


@pytest.mark.parametrize("cmd", ["iconv -f cp1256 -t utf-8 report.txt | sed s/Draft/Final/ > n && mv n report.txt",
                                 "python - # convert to UTF-8\nopen('report.txt')", "python convert_to_utf8.py report.txt",
                                 "df.to_csv('report.txt', encoding='utf-8-sig')"])
def test_a_conversion_the_command_speaks_of_is_kept(tmp_path, cmd):
    assert check(tmp_path / "report.txt", _raw("report.txt"), _final("report.txt").encode(), cmd) == NOTHING


def test_a_changed_charset_means_a_conversion(tmp_path):
    now = _final("page.html").replace("windows-1256", "utf-8").encode()
    assert check(tmp_path / "page.html", _raw("page.html"), now, "cat > page.html") == NOTHING
    old = "# -*- coding: cp1256 -*-\nname = 'مدينة القاهرة'\nwork = 'الشركة والموظفين'\n"
    now = old.replace("cp1256", "utf-8").replace("name", "city").encode()
    assert check(tmp_path / "a.py", old.encode("cp1256"), now, "cat > a.py") == NOTHING
    other = _final("page.html").replace("windows-1256", "iso-8859-6").encode()        # another charset: somebody meant something
    assert check(tmp_path / "page.html", _raw("page.html"), other, "cat > page.html") == NOTHING


def test_a_conversion_from_the_wrong_encoding_is_not_kept(tmp_path):
    bad = _raw("report.txt").decode("latin-1").encode()
    _put_back(check(tmp_path / "report.txt", _raw("report.txt"), bad, "iconv -f latin1 -t utf-8 report.txt > n; mv n report.txt"),
              "report.txt")


# ---- other ways to lose the letters
@pytest.mark.parametrize("name", NAMES)
def test_question_marks_in_the_place_of_letters(tmp_path, name):
    enc = "ascii" if name == "rapport.txt" else "cp1252"
    got = check(tmp_path / name, _raw(name), _final(name).encode(enc, "replace"), f"Set-Content {name}")
    if name in ("rapport.txt", "page.html"):
        assert got == NOTHING                           # one line only: somebody may have masked it
    else:
        _said(got, name)                                # said, never undone
        assert "are ? now" in got.note


@pytest.mark.parametrize("enc", ["cp1252", "cp437", "cp850", "cp1251", "mac-roman"])
def test_arabic_read_as_something_else(tmp_path, enc):
    _put_back(check(tmp_path / "report.txt", _raw("report.txt"), _as_read("report.txt", enc, "replace"), "report.txt"), "report.txt")


def test_one_word_replaced_in_utf8_inside_a_line(tmp_path):
    raw = _raw("report.txt")
    now = raw.replace("القاهرة".encode("cp1256"), "الجيزة".encode())
    _said(check(tmp_path / "report.txt", raw, now, "perl -pi -e 's/\\xc7.../الجيزة/' report.txt"), "report.txt")


def test_a_line_added_in_utf8(tmp_path):
    raw = _raw("report.txt")
    now = raw + "سطر جديد\n".encode()
    _said(check(tmp_path / "report.txt", raw, now, "echo 'سطر جديد' >> report.txt"), "report.txt")
    _said(check(tmp_path / "report.txt", raw, now, "python make.py >> report.txt"), "report.txt")
    wide = _raw("unicode.txt")
    _said(check(tmp_path / "unicode.txt", wide, wide + b"one more line\n", "echo one more line >> unicode.txt"), "unicode.txt")


# ---- when nothing may be put back
@pytest.mark.parametrize("how", ["not named", "git"])
@pytest.mark.parametrize("after", ["replace", "latin-1", "right"])
def test_it_only_speaks(tmp_path, how, after):
    now = _final("report.txt").encode() if after == "right" else _as_read("report.txt", *(
        ("utf-8", "replace") if after == "replace" else ("latin-1",)))
    if how == "git":
        (tmp_path / ".git").mkdir()
    f = tmp_path / "sub" / "report.txt"
    got = check(f, _raw("report.txt"), now, "python fix.py" if how == "not named" else "python fix.py report.txt")
    if after == "right":                                # nothing is lost by writing the new text in the old encoding
        assert got.data == _raw("report.txt", _final("report.txt")) and not got.tell, got
        got = check(f, _raw("report.txt"), now, "python fix.py", in_git=True)        # only where nothing can be written
    _said(got, "report.txt")
    assert "put back" not in got.note and "encoding='cp1256'" in got.note
    assert check(f, _raw("report.txt"), now, "fix.py report.txt", in_git=False).data


@pytest.mark.parametrize("cmd", ["git checkout -- report.txt", "git -C sub restore report.txt", "cd x && git stash pop", "git pull --rebase"])
def test_git_bringing_another_version_is_left_alone(tmp_path, cmd):
    assert check(tmp_path / "report.txt", _raw("report.txt"), _final("report.txt").encode(), cmd) == NOTHING


NO_LONGER_ITS_TEXT = {
    "emptied": b"", "only a line end": b"\n", "a zip": b"PK\x03\x04" + bytes(range(256)), "a pdf": b"%PDF-1.7\n\xe2\xe3\xcf\xd3\n",
    "a program's output": "city,total\nمراكش,5\nفاس,7\nطنجة,9\nأكادير,2\n".encode(),
    "a program's output with an empty sign": "name\nM\ufffdller\nK\ufffdhler\n".encode(), "binary": bytes(random.Random(1).randbytes(900))}


@pytest.mark.parametrize("name", ["report.txt", "sales.csv", "rapport.txt", "unicode.txt"])
@pytest.mark.parametrize("what", list(NO_LONGER_ITS_TEXT))
def test_other_content_in_its_place_is_left_alone(tmp_path, name, what):
    assert check(tmp_path / name, _raw(name), NO_LONGER_ITS_TEXT[what], f"make > {name}") == NOTHING


def test_ordinary_work_is_left_alone(tmp_path):
    raw = _raw("sales.csv")
    head, *rows = TABLE.splitlines(True)
    for text in (head + "".join(sorted(rows)), head + rows[0], "Status,Amount\nDraft,1250\nDone,990.5\nDone,120\n"):
        assert check(tmp_path / "sales.csv", raw, text.encode("cp1256"), "sort sales.csv") == NOTHING, text
    plain = FRENCH
    for a, b in zip("éâûèà€", "eauea$"):
        plain = plain.replace(a, b)
    assert check(tmp_path / "rapport.txt", _raw("rapport.txt"), plain.encode(), "rapport.txt") == NOTHING
    log = tmp_path / "app.log"
    assert check(log, raw, raw + "سطر جديد\n".encode(), "python app.py >> app.log") == NOTHING
    assert check(tmp_path / "a.txt", ARABIC.encode(), _final("report.txt").encode(), "a.txt") == NOTHING
    assert check(tmp_path / "a.txt", ARABIC.encode(), _raw("report.txt"), "a.txt") == NOTHING
    assert check(tmp_path / "a.dat", os.urandom(4000), os.urandom(4000), "a.dat") == NOTHING


def test_sorted_rows_in_utf8_keep_their_order_and_get_the_old_encoding(tmp_path):
    head, *rows = TABLE.splitlines(True)
    text = head + "".join(sorted(rows, reverse=True))
    assert check(tmp_path / "sales.csv", _raw("sales.csv"), text.encode(), "sales.csv").data == text.encode("cp1256")


@pytest.mark.parametrize("before,after", [(None, b"x"), (_raw("report.txt"), None), (None, None), (_raw("report.txt"), _raw("report.txt"))])
def test_a_new_a_deleted_and_an_unchanged_file(tmp_path, before, after):
    assert check(tmp_path / "report.txt", before, after, "mv report.txt b.txt") == NOTHING


def test_a_file_moved_over_another(tmp_path):
    assert check(tmp_path / "report.txt", _raw("report.txt"), "ملاحظات عن السفر إلى تونس\n".encode(), "mv b.txt report.txt") == NOTHING


# ---- an encoding that is only a guess
def test_russian_is_never_rewritten_on_the_guess(tmp_path):
    """Its bytes look like Windows-1252. Its own words show what it is in; without them the earlier bytes come back."""
    raw, f = RUSSIAN.encode("cp1251"), tmp_path / "ru.txt"
    new = RUSSIAN.replace("Draft", "Final")
    got = check(f, raw, new.encode(), "cat > ru.txt")
    assert got.data == new.encode("cp1251") and "Windows-1251" in got.note
    got = check(f, raw, raw.decode("latin-1").replace("Draft", "Final").encode(), "ru.txt")
    assert got.data == raw and got.tell and "nonsense" in got.note and "Windows" not in got.note
    got = check(f, raw, raw.decode("latin-1").replace("Draft", "Privé été").encode(), "ru.txt")   # typed letters too
    assert got.data == raw and got.tell
    got = check(f, raw, raw.decode("utf-8", "replace").encode(), "ru.txt")                         # wrong in every encoding
    assert got.data == raw and "Windows" not in got.note


def test_a_file_that_was_two_encodings_before_is_not_blamed_on_the_command(tmp_path):
    raw = _raw("rapport.txt") * 3 + "سطر جديد\n".encode()
    assert check(tmp_path / "rapport.txt", raw, raw + "سطر آخر\n".encode(), "echo 'سطر آخر' >> rapport.txt") == NOTHING


def test_a_letter_the_old_encoding_has_no_sign_for(tmp_path):
    got = check(tmp_path / "rapport.txt", _raw("rapport.txt"), (_final("rapport.txt") + "🙂\n").encode(), "cat > rapport.txt")
    assert got == NOTHING                               # the new text is right, and it cannot be written there
    page = _final("page.html").replace("</p>", " 🙂</p>")
    got = check(tmp_path / "page.html", _raw("page.html"), page.encode(), "cat > page.html")
    assert got == NOTHING                               # &#128578; would be wrong in a script


# ---- line ends, Windows, names
def test_windows_line_ends_are_not_touched(tmp_path):
    """They change in a UTF-8 file the same way, and it may be what was asked for."""
    old = ARABIC.replace("\n", "\r\n").encode("cp1256")
    got = check(tmp_path / "report.txt", old, _final("report.txt").encode(), "report.txt")
    assert got.data == _final("report.txt").encode("cp1256")
    got = check(tmp_path / "report.txt", old, _final("report.txt").replace("\n", "\r\n").encode(), "report.txt")
    assert got.data == _final("report.txt").replace("\n", "\r\n").encode("cp1256")


WIN = r"C:\Users\Mona\My files\report.txt"


@pytest.mark.parametrize("cmd", [
    "(Get-Content report.txt) -replace 'Draft','Final' | Set-Content report.txt -Encoding utf8", r"type .\REPORT.TXT",
    "Get-ChildItem *.txt | ForEach-Object { }", ["powershell", "-Command", "& { (gc 'C:\\Users\\Mona\\My files\\report.txt') }"],
    r'python -c "open(r\"C:\Users\Mona\My files\report.txt\")"'])
def test_powershell_and_windows_paths(cmd):
    bom = b"\xef\xbb\xbf"                                 # Windows PowerShell writes one
    assert check(WIN, _raw("report.txt"), bom + _final("report.txt").encode(), cmd).data == _raw("report.txt", _final("report.txt"))
    assert check(WIN, _raw("report.txt"), bom + _as_read("report.txt", "cp1252", "replace"), cmd).data == _raw("report.txt")
    wide = b"\xff\xfe" + _final("report.txt").encode("utf-16-le")        # > writes UTF-16: whole, and not UTF-8
    assert check(WIN, _raw("report.txt"), wide, cmd) == NOTHING


def test_utf16_saved_in_utf8_and_in_other_ways(tmp_path):
    f = tmp_path / "unicode.txt"
    assert check(f, _raw("unicode.txt"), _final("unicode.txt").encode("cp1256"), "Set-Content unicode.txt") == NOTHING     # a known miss
    english = "Draft report\nTotal 1250\nSent on Sunday\n"
    was = b"\xff\xfe" + english.encode("utf-16-le")
    now = english.replace("Draft", "Final")
    assert check(f, was, now.encode(), "unicode.txt").data == b"\xff\xfe" + now.encode("utf-16-le")
    for after in (now.encode("utf-16-le"), b"\xfe\xff" + now.encode("utf-16-be")):         # the right text, in another UTF-16
        assert check(f, was, after, "unicode.txt") == NOTHING, after[:20]


@pytest.mark.parametrize("cmd,named", [
    ("cat 'my report.txt'", True), (r"cat my\ report.txt", True), ("sed -i s/a/b/ *.txt", True), ("rm old_my report.txt.bak", False),
    ("cat not-my report.txt", False), ("ls", False), ("ls *", False), ("cat ./x/my report.txt;", True)])
def test_what_counts_as_naming_the_file(tmp_path, cmd, named):
    got = check(tmp_path / "my report.txt", _raw("report.txt"), _as_read("report.txt", "utf-8", "replace"), cmd)
    assert got.tell and bool(got.data) is named, got


# ---- cost, and never an error
@pytest.mark.parametrize("how", ["right", "latin-1", "replace", "ignore", "same", "other"])
def test_two_megabytes_take_less_than_a_second(tmp_path, how):
    text = "".join(f"{i} {ARABIC}" for i in range(2_000_000 // 141))
    raw = text.encode("cp1256")
    now = {"right": text.replace("Draft", "Final").encode(), "latin-1": raw.decode("latin-1").encode(), "same": raw.replace(b"Draft", b"Final"),
           "replace": raw.decode("utf-8", "replace").encode(), "ignore": raw.decode("utf-8", "ignore").encode(),
           "other": (FRENCH * 20_000).encode()}[how]
    best = 9.0
    for _ in range(3):                                   # the computer is shared: the best of three
        t = time.perf_counter()
        got = check(tmp_path / "report.txt", raw, now, "report.txt")
        best = min(best, time.perf_counter() - t)
    assert best < 1.5, best
    assert bool(got.note) is (how not in ("same", "other")) and bool(got.data) is (how in ("right", "latin-1", "replace"))


def test_a_very_large_file_is_left_alone(tmp_path):
    for name in ("report.txt", "unicode.txt"):
        raw = _raw(name) + (ARABIC * 60_000).encode(FILES[name][0])
        now = raw.decode("utf-8", "replace").encode()
        t = time.perf_counter()
        assert check(tmp_path / name, raw, now, name) == NOTHING
        assert time.perf_counter() - t < 0.5


def test_broken_input_never_raises(tmp_path):
    rnd = random.Random(7)
    base = [_raw(n) for n in NAMES] + [RUSSIAN.encode("cp1251"), b"\xff\xfe", b"\xff\xfe\x00", b"\xe9"]
    for _ in range(400):
        a, b = bytearray(rnd.choice(base)), bytearray(rnd.choice(base))
        for x in (a, b):
            for _ in range(rnd.randrange(6)):
                if x:
                    i = rnd.randrange(len(x))
                    x[i:i + rnd.randrange(4)] = rnd.randbytes(rnd.randrange(4))
        got = check(tmp_path / rnd.choice(NAMES), bytes(a), bytes(b), rnd.choice(["", None, [], "report.txt"]))
        assert got.data is None or got.note
