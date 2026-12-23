"""ENCSHELL: what an encoding check may believe. Sister encodings that differ in a few letters, encodings nobody can guess,
pages that name the wrong one, and Chinese, Japanese, Korean and Thai text whose bytes look like something else by chance."""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness import old_encodings as OE  # noqa: E402
from meshpool_harness.shell_encodings import NOTHING, check  # noqa: E402

CZECH = ("Status: Draft\nPříliš žluťoučký kůň úpěl ďábelské ódy.\nMěsíční zpráva o prodeji v Praze, děkuji.\n"
         "Přehled všech položek je v příloze.\n")
POLISH = ("Status: Draft\nSprawozdanie miesięczne o sprzedaży w Łodzi\nProszę przesłać listę książek do końca tygodnia.\n"
          "Żółw i źrebię są w ogrodzie, a część gości już wyszła.\n")
GREEK = "Status: Draft\nΜηνιαία έκθεση πωλήσεων\nΆννα και Άρης πήγαν στην Αθήνα την Κυριακή.\n"
GERMAN = "Status: Draft\nMonatsbericht für München: Größe und Übersicht\nPreis 35 €, schöne Grüße aus Köln.\n"
RUSSIAN = "Status: Draft\nОтчёт о продажах за месяц\nДиректор посетил город Казань в воскресенье.\n"
URDU = "Status: Draft\nماہانہ فروخت کي رپورٹ اچانک آپ کے گھر\n"
ARABIC = "Status: Draft\nتقرير المبيعات الشهري\nزار المدير مدينة القاهرة يوم الأحد.\n"
JAPANESE = "Status: Draft\n月次売上報告書\n部長は日曜日に東京を訪問しました。カタカナ\n"
CHINESE = "Status: Draft\n月度銷售報告\n經理星期日參觀了北京市。\n"
KOREAN = "Status: Draft\n월간 매출 보고서\n부장은 일요일에 서울을 방문했습니다.\n"
THAI = "Status: Draft\nรายงานการขายประจำเดือน\nผู้จัดการไปเยี่ยมกรุงเทพ\n"
FILES = [(CZECH, "iso8859-2"), (CZECH, "cp1250"), (CZECH, "cp852"), (POLISH, "iso8859-2"), (POLISH, "cp1250"), (GREEK, "iso8859-7"),
         (GREEK, "cp1253"), (GERMAN, "iso8859-15"), (GERMAN, "cp1252"), (GERMAN, "cp858"), (GERMAN, "mac-roman"), (RUSSIAN, "cp1251"),
         (RUSSIAN, "koi8-r"), (RUSSIAN, "cp866"), (RUSSIAN, "mac-cyrillic"), (URDU, "cp1256"), (ARABIC, "iso8859-6"), (JAPANESE, "cp932"),
         (JAPANESE, "euc_jp"), (CHINESE, "gb18030"), (CHINESE, "big5"), (KOREAN, "cp949"), (THAI, "cp874")]
each_file = pytest.mark.parametrize("text,enc", FILES, ids=[f"{e}-{i}" for i, (_, e) in enumerate(FILES)])


@pytest.fixture(autouse=True)
def _errors_show(monkeypatch):
    from meshpool_harness.core import swallowed as S

    def fail(e, where):
        raise AssertionError(f"{where}: {e!r}")
    monkeypatch.setattr(S, "swallowed", fail)


def _check(before: bytes, after: bytes, cmd: str = "python3 e.py f.txt", name: str = "f.txt"):
    return check("/x/" + name, before, after, cmd, in_git=False)


# ---- which encoding was it
@each_file
def test_the_right_text_goes_back_into_the_encoding_it_was_in(text, enc):
    new = text.replace("Draft", "Final")
    got = _check(text.encode(enc), new.encode())
    assert got.data == new.encode(enc) and got.note and not got.tell, got
    short = "".join(new.splitlines(True)[:2])               # and when lines went away
    assert _check(text.encode(enc), short.encode()).data == short.encode(enc)


@pytest.mark.parametrize("old,add,encs", [
    ("Dobrý den, děkuji.\n", "Příliš žluťoučký\n", ("cp1250", "iso8859-2")), ("Καλημέρα\n", "Άννα\n", ("cp1253", "iso8859-7")),
    ("Grüße aus Köln\n", "Preis 35 €\n", ("cp1252", "iso8859-15"))])
def test_two_encodings_fit_and_the_new_letters_differ(old, add, encs):
    """No line tells which one it was: the right UTF-8 text stays, and it is said. The command can tell."""
    for enc in encs:
        got = _check(old.encode(enc), (old + add).encode())
        assert got.data is None and got.tell and "UTF-8 now" in got.note, got
        got = _check(old.encode(enc), (old + add).encode(), f"open('f.txt', encoding='{enc}')")
        assert got.data == (old + add).encode(enc), got
        same = old + old.upper()[:3] + "x\n"
        assert _check(old.encode(enc), same.encode()).data == same.encode(enc)      # both write these letters the same way


def test_an_encoding_that_reads_one_letter_wrong_is_not_believed(monkeypatch):
    monkeypatch.setattr(OE, "CANDIDATES", tuple(e for e in OE.CANDIDATES if e not in ("iso8859-15", "iso8859-16")))
    got = _check(GERMAN.encode("iso8859-15"), GERMAN.replace("Draft", "Final").encode())
    assert got.data is None and got.tell and "not known for sure" in got.note, got
    late = "".join(f"{i} schöne Grüße\n" for i in range(9000))                # far behind what is looked at first
    raw = (late + "Preis 35 €\n").encode("iso8859-15")
    got = _check(raw, (late.replace("0 ", "0  ", 1) + "Preis 35 €\n").encode())
    assert got.data is None and got.tell, got.note


def test_random_edits_never_get_wrong_letters():
    rnd = random.Random(5)
    for text, enc in FILES:
        words = [w for w in text.split() if not w.isascii()]
        for _ in range(25):
            old = [" ".join(rnd.choices(words, k=rnd.randint(1, 5))) for _ in range(rnd.randint(1, 6))]
            new = list(old)
            new.insert(rnd.randrange(len(new) + 1), "title = " + rnd.choice(words))
            a, b = "\n".join(old) + "\n", "\n".join(new) + "\n"
            try:
                a.encode(enc).decode("utf-8")
                continue
            except UnicodeDecodeError:
                pass
            got = _check(a.encode(enc), b.encode())
            assert got.data in (None, b.encode(enc)), (enc, a, b, got)
            assert _check(a.encode(enc), b.encode(enc)) == NOTHING, (enc, a, b)


# ---- all letters lost, in an encoding nobody can guess
@each_file
def test_letters_lost_to_the_empty_sign_are_noticed_in_every_encoding(text, enc):
    raw = text.encode(enc)
    lost = raw.decode("utf-8", "replace").replace("Draft", "Final").encode()
    got = _check(raw, lost)
    assert got.data == raw and got.tell and "U+FFFD" in got.note, got
    got = _check(raw, lost, "python3 fix.py")
    assert got.data is None and got.tell and "damaged" in got.note, got


def test_a_utf8_log_with_a_bad_byte_is_not_an_old_file():
    raw = ("é" * 5 + "\n").encode() * 5 + b"\xff\n"
    assert _check(raw, raw.decode("utf-8", "replace").encode()) == NOTHING


# ---- UTF-16
EN = 'Welcome = "Welcome to the shop";\nCancel = "Cancel";\n'
WIDE_EDITS = {"zh": 'Welcome = "欢迎光临本店";\nCancel = "取消";\n', "ja": 'Welcome = "日本語の説明書";\n', "bullets": EN + "••••\n••••\n",
              "ko": EN + "사용자 오류\n", "pa": EN + "ਸਤ ਸ੍ਰੀ ਅਕਾਲ\n", "plain bytes": EN + "慢扡\n"}


@pytest.mark.parametrize("what", list(WIDE_EDITS))
@pytest.mark.parametrize("mark,enc", [(b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"), (b"", "utf-16-le")])
def test_a_right_edit_of_a_utf16_file_stays(what, mark, enc):
    before, after = mark + EN.encode(enc), mark + WIDE_EDITS[what].encode(enc)
    assert _check(before, after, "open('Localizable.strings','w',encoding='utf-16')", "Localizable.strings") == NOTHING


@pytest.mark.parametrize("line", ["one more line\n", "ok it\n", "سطر جديد من النص\n", "Total now 1250"])
@pytest.mark.parametrize("own", [EN, ARABIC, CHINESE])
def test_letters_of_one_byte_in_a_utf16_file_are_still_noticed(line, own):
    raw = b"\xff\xfe" + own.encode("utf-16-le")
    got = _check(raw, raw + line.encode(), f"printf '{line.strip()}\\n' >> f.txt")
    assert got.data == raw and got.tell, got


# ---- bytes that look like UTF-8 by chance
SMALL = {"gb18030": "北京市朝阳区建国路八十八号 这是一个测试文件 公司的地址已经更改 经理星期日参观了工厂 姓名 张 报告 用户 密码 不存在",
         "big5": "台北市的銷售情況說明如下 公司的地址已經更改 經理 姓名 標題 錯誤 檔案 不存在 使用者 密碼",
         "cp932": "東京都の売上について説明します 会社の住所が変わりました 部長 名前 エラー パスワード 説明書",
         "cp949": "서울 지역 매출에 대한 설명입니다 회사 주소가 변경되었습니다 부장 제목 오류 사용자 암호",
         "cp874": "รายงาน การขาย ประจำเดือน ผู้จัดการ ไป กรุงเทพ ชื่อ รหัส", "cp1251": "Отчёт о продажах Директор Казань изделий «Мир» №5"}


@pytest.mark.parametrize("enc", list(SMALL))
def test_a_right_edit_of_a_small_file_is_never_thrown_away(enc):
    rnd, words = random.Random(3), SMALL[enc].split()
    for cmd in (f"python3 e.py f.txt encoding={enc}", "python3 e.py f.txt"):
        for _ in range(150):
            old = "".join(f"k{i} = {rnd.choice(words)}\n" for i in range(rnd.randint(1, 3)))
            new = f"title = {rnd.choice(words)} {rnd.choice(words)}\n" + old
            assert _check(old.encode(enc), new.encode(enc), cmd) == NOTHING, (old, new)


@each_file
def test_a_line_in_utf8_is_still_noticed(text, enc):
    line = max(text.splitlines()[1:], key=len)
    raw = text.encode(enc)
    got = _check(raw, raw + (line + "\n").encode(), f"echo '{line}' >> f.txt")
    assert got.data == raw and got.tell and "two encodings" in got.note, got


@pytest.mark.parametrize("text,enc", [(CHINESE, "big5"), (JAPANESE, "cp932"), (KOREAN, "cp949"), (RUSSIAN, "cp1251")])
def test_a_line_in_utf8_the_command_does_not_say(text, enc):
    raw = text.encode(enc)
    got = _check(raw, raw + (text.splitlines()[2] + "\n").encode())
    assert got.data is None and got.tell and "two encodings" in got.note, got


# ---- pages that name an encoding they are not in
def _page(says: str, text: str) -> str:
    return f'<html><head><meta charset="{says}"><title>Draft</title></head><body>\n{text}</body></html>\n'


@pytest.mark.parametrize("says", ["iso-8859-1", "windows-1252", "windows-1251", "windows-1253", "gb2312"])
@pytest.mark.parametrize("text,enc", [(RUSSIAN, "cp1251"), (POLISH, "cp1250"), (GREEK, "cp1253"), (ARABIC, "cp1256"), (CHINESE, "gb18030")])
def test_a_repaired_page_is_kept(says, text, enc):
    old, new = _page(says, text), _page("utf-8", text)
    for cmd in (f"iconv -f {enc} -t utf-8 page.html > n && sed -i s/{says}/utf-8/ n && mv n page.html", "python3 fix.py page.html"):
        assert _check(old.encode(enc), new.encode(), cmd, "page.html") == NOTHING
    new = old.replace("Draft", "Final")                 # only edited: back into what it really is in
    assert _check(old.encode(enc), new.encode(), "e.py page.html", "page.html").data == new.encode(enc)


def test_a_page_that_names_its_own_encoding_is_believed():
    old = _page("windows-1251", RUSSIAN)
    raw = old.encode("cp1251")
    got = _check(raw, raw.decode("cp1250", "replace").encode(), "e.py page.html", "page.html")
    assert got.data == raw and got.tell and "encoding='cp1251'" in got.note, got


# ---- cost
@pytest.mark.parametrize("text,enc", [(CZECH, "iso8859-2"), (GERMAN, "cp1252"), (RUSSIAN, "cp1251"), (CHINESE, "gb18030")])
@pytest.mark.parametrize("shape", ["lines", "one line"])
def test_two_megabytes_stay_cheap(text, enc, shape):
    whole = "".join(f"{i} {text}" for i in range(1_900_000 // (len(text.encode(enc)) + 6)))
    whole = whole if shape == "lines" else whole.replace("\n", " ") + "\n"
    new, best = whole.replace("Draft", "Final"), 9.0
    for _ in range(3):                                   # the computer is shared: the best of three
        t = time.perf_counter()
        got = _check(whole.encode(enc), new.encode())
        best = min(best, time.perf_counter() - t)
    assert got.data == new.encode(enc) and best < 2.0, best
