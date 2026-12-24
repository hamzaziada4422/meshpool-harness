"""ENCSHELL: letters that went without a trace, and UTF-16 read as something else. The commands are what a weak model runs
after a UnicodeDecodeError: errors="ignore", errors="replace", iconv -c, node's readFileSync(f, "utf8")."""
from __future__ import annotations

import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.shell_encodings import NOTHING, check  # noqa: E402

NAMES = ["أحمد علي", "سارة محمد", "خالد حسن", "منى سعيد", "ياسر عمر", "ليلى يوسف"]
CITIES = ["القاهرة", "جدة", "الرياض", "أسوان", "دبي"]
LISTS = {
    "names.txt": "".join(NAMES[i % 6] + "\n" for i in range(200)),
    "people.csv": "الاسم,المدينة\n" + "".join(f"{NAMES[i % 6]},{CITIES[i % 5]}\n" for i in range(200)),
    "words.txt": "\n".join(CITIES * 20) + "\n", "one.txt": "قائمة العملاء\nأحمد علي\nسارة محمد\n",
    "letter.txt": "السيد المدير\n\nتحية طيبة وبعد\n\nنرجو منكم الموافقة\n\nمع الشكر\n", "short.txt": "تقرير المبيعات\nالقائمة\nمرحبا\n",
    "dialog.srt": "1\n00:00:01,000 --> 00:00:04,000\nمرحبا\n\n2\n00:00:05,000 --> 00:00:09,000\nكيف حالك\n"}
EAST = {"gb18030": "每月销售报告\n请在周末之前发送清单。\n团队会议在星期天上午十点。\n客户：光明贸易公司\n合计 1200 元\n",
        "big5": "每月銷售報告\n請在週末之前發送清單\n團隊會議在星期天上午十點\n客戶：光明貿易公司\n",
        "cp932": "月次売上報告書\n週末までに一覧を送ってください。\n合計 1200 円\n", "cp949": "월간 판매 보고서\n주말까지 목록을 보내 주세요.\n",
        "cp874": "รายงานยอดขาย\nกรุณาส่งรายการก่อนสิ้นสัปดาห์\nการประชุมทีมในวันอาทิตย์\n"}
WIDE = {"app.reg": 'Windows Registry Editor Version 5.00\r\n\r\n[HKEY_CURRENT_USER\\X]\r\n"Name"="تقرير المبيعات"\r\n"A"="1"\r\n',
        "en.txt": "Status: Draft\r\nMonthly report\r\nTotal 1\r\n", "ar.txt": "تقرير المبيعات الشهري\r\nالإجمالي 1\r\n",
        "Localizable.strings": '"cancel" = "إلغاء";\n"save" = "حفظ 1";\n', "fr.txt": "Réunion de l’équipe\r\nTotal 1\r\n",
        "zh.txt": "每月销售报告\n请在周末之前发送清单\nTotal 1\n", "tab.csv": "الاسم\tالمبلغ\r\nأحمد علي\t1\r\nسارة\t800\r\n"}
MARKS = pytest.mark.parametrize("enc,mark", [("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")])


@pytest.fixture(autouse=True)
def _errors_show(monkeypatch):
    from meshpool_harness.core import swallowed as S

    def fail(e, where):
        raise AssertionError(f"{where}: {e!r}")
    monkeypatch.setattr(S, "swallowed", fail)


def _check(before: bytes, after: bytes, name: str = "f.txt", cmd: str = ""):
    return check("/x/" + name, before, after, cmd or f"python3 e.py {name}", in_git=False)


def _gone(got) -> None:
    assert got.data is None and got.tell and "are gone" in got.note, got


# ---- nothing is left of the letters
@pytest.mark.parametrize("name", list(LISTS))
@pytest.mark.parametrize("more", ["", "total,200\n", "هدى سالم\n"])
def test_a_text_of_letters_only_that_became_blanks_is_left_alone(name, more):
    """A known miss: nothing but blanks is left of such lines, and they may have been emptied."""
    raw = LISTS[name].encode("cp1256")
    lost = raw.decode("utf-8", "ignore")
    for new in (lost + more, (lost + more).replace("\n", "\r\n"), more + lost):
        assert _check(raw, new.encode(), name) == NOTHING, new


MIXED = "Name: أحمد علي, Cairo\nPhone 0100 هاتف\nName: سارة محمد, Aswan\nTotal 1200 جنيه\n"


@pytest.mark.parametrize("enc", ["cp1256", "utf-16"])
def test_letters_gone_from_lines_with_plain_words_are_said(enc):
    raw = MIXED.encode(enc)
    lost = "".join(c for c in MIXED if c.isascii())
    _gone(_check(raw, (lost + "Extra line\n").encode()))
    assert _check(raw, "Name: Ahmed Ali, Cairo\nPhone 0100\nName: Sara, Aswan\nTotal 1200 pounds\n".encode()) == NOTHING     # translated


@pytest.mark.parametrize("enc", list(EAST))
@pytest.mark.parametrize("more", ["", "Extra line\n"])
def test_dropped_letters_in_east_asian_text_are_never_undone(enc, more):
    """A known miss: a few signs are left, and nobody can tell them from a new text."""
    raw = EAST[enc].encode(enc)
    got = _check(raw, (raw.decode("utf-8", "ignore").replace("1200", "1500") + more).encode())
    assert got.data is None and "damaged" not in got.note, got


def test_a_very_long_list_of_names_is_cheap():
    raw = (LISTS["names.txt"] * 500).encode("cp1256")
    t = time.perf_counter()
    assert _check(raw, raw.decode("utf-8", "ignore").encode() + b"total\n").data is None
    assert time.perf_counter() - t < 3


@pytest.mark.skipif(not shutil.which("iconv"), reason="no iconv here")
def test_the_real_iconv_c(tmp_path):
    f, cmd = tmp_path / "f.txt", "iconv -c -f UTF-8 -t UTF-8 f.txt > o; mv o f.txt"
    f.write_bytes(raw := MIXED.encode("cp1256"))
    subprocess.run(["bash", "-c", cmd], cwd=tmp_path, check=False, timeout=30)
    _gone(check(f, raw, f.read_bytes(), cmd, in_git=False))


ENGLISH = ["Monthly sales report", "Please send the list", "Team meeting on Sunday", "Notes", "Total 1200"]


@pytest.mark.parametrize("enc,text", [("cp1256", LISTS["one.txt"]), ("cp1256", LISTS["letter.txt"]), ("cp1256", LISTS["short.txt"]),
                                      ("cp1256", "مرحبا\n"), ("cp1256", "# notes\nمرحبا\nأهلا\n"), *((e, t) for e, t in EAST.items())])
def test_other_text_with_blank_lines_is_not_called_a_loss(enc, text):
    raw, lines, rnd = text.encode(enc), text.splitlines(), random.Random(4)
    odd = [i for i, ln in enumerate(lines) if not ln.isascii()]
    edits = {"emptied": "\n", "a title": "\n# Report\n\n", "without them": "".join(ln + "\n" for ln in lines if ln.isascii()),
             "one blanked": "".join(("" if i == odd[0] else ln) + "\n" for i, ln in enumerate(lines)),
             "translated": "".join((rnd.choice(ENGLISH) if i in odd else ln) + "\n" for i, ln in enumerate(lines)),
             "with blank lines between": "".join(rnd.choice(ENGLISH) + "\n\n" for _ in lines)}
    for what, new in edits.items():
        for e in ("utf-8", enc):
            if what == "one blanked" and e == "utf-8" and len(odd) > 1:
                continue                                # that is a file saved in UTF-8
            assert _check(raw, new.encode(e)) == NOTHING, (what, e)


# ---- UTF-16 read as something else
@MARKS
@pytest.mark.parametrize("name", list(WIDE))
@pytest.mark.parametrize("read", ["utf-8 replace", "latin-1 strict", "cp1252 replace"])
@pytest.mark.parametrize("how", ["plain", "line in front", "zero bytes taken out", "saved as UTF-16", "saved as utf16le"])
def test_utf16_read_wrongly_is_always_put_back(name, enc, mark, read, how):
    raw = mark + WIDE[name].encode(enc)
    text = raw.decode(*read.split()).replace("1", "2")
    text = "New first line\n" + text if how == "line in front" else text.replace("\0", "") if how == "zero bytes taken out" else text
    after = text.encode({"saved as UTF-16": "utf-16", "saved as utf16le": "utf-16-le"}.get(how, "utf-8"))
    got = _check(raw, after, name)
    assert got.data == raw and got.tell and "encoding='utf-16" in got.note, got
    got = _check(raw, after, name, "python3 all.py")
    assert got.data is None and got.tell and "damaged" in got.note, got


@MARKS
@pytest.mark.parametrize("name", list(WIDE))
@pytest.mark.parametrize("more", ["", "x\0", "Extra line\n"])
def test_utf16_that_lost_its_mark_is_never_made_up(name, enc, mark, more):
    """errors="ignore": the mark goes, and with it every byte that is not UTF-8. A known miss: a program that writes utf-16-le
    leaves the same, and that text is right. Never junk with a mark in front."""
    raw = mark + WIDE[name].encode(enc)
    after = raw.decode("utf-8", "ignore").encode() + more.encode()
    got = _check(raw, after, name)
    assert got == NOTHING, got
    same = _check(raw, after, name, f"iconv -c -f UTF-8 -t UTF-8 {name} > o; mv o {name}")
    assert same == got, same


@MARKS
def test_utf16_saved_without_its_mark_is_left_alone(enc, mark):
    for text in WIDE.values():
        lines = text.replace("1", "2")
        assert _check(mark + text.encode(enc), lines.encode(enc)) == NOTHING        # the new text is right


@MARKS
def test_right_edits_of_utf16_with_signs_that_end_in_a_zero_byte(enc, mark):
    """U+4E00 (the Chinese "one") and U+3000 (the wide blank) look like letters that slipped by one byte."""
    for text in WIDE.values():
        for new in ("第一　一月一日\n", "一\n", "\u2000\u3000\n", "œ•\u200f\n", "\ufffd\n"):
            assert _check(mark + text.encode(enc), mark + (text + new).encode(enc)) == NOTHING, new
            assert _check(mark + text.encode(enc), mark + (new + text).encode(enc)) == NOTHING, new


@pytest.mark.skipif(not shutil.which("node"), reason="no node here")
@MARKS
@pytest.mark.parametrize("name", list(WIDE))
def test_the_real_node(tmp_path, name, enc, mark):
    f = tmp_path / name
    f.write_bytes(raw := mark + WIDE[name].encode(enc))
    js = f"const fs=require('fs');fs.writeFileSync('{name}',fs.readFileSync('{name}','utf8').replace('1','2'))"
    subprocess.run(["node", "-e", js], cwd=tmp_path, check=True, timeout=60)
    got = check(f, raw, f.read_bytes(), ["node", "-e", js], in_git=False)
    assert got.data == raw and got.tell, got


def test_two_megabytes_of_utf16_stay_cheap():
    text = "Draft: été à la plage\nTotal 1250\n" * 32_000
    raw, best = b"\xff\xfe" + text.encode("utf-16-le"), {}
    for how, after in (("nomark", text.encode("utf-16-le") + b"x\0"), ("ignore", raw.decode("utf-8", "ignore").encode()),
                       ("right", text.replace("Draft", "Final").encode()), ("latin-1", b"x\n" + raw.decode("latin-1").encode())):
        for _ in range(3):                                   # the computer is shared: the best of three
            t = time.perf_counter()
            assert bool(_check(raw, after).data) is (how in ("right", "latin-1"))
            best[how] = min(best.get(how, 9.0), time.perf_counter() - t)
    assert max(best.values()) < 2.0, best
