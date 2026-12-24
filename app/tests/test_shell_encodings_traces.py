"""ENCSHELL: what a wrong encoding leaves behind, in files of a normal length. ? in the place of letters, rows of one byte per
letter in a UTF-16 file, and UTF-8 lines in a file of an old Latin encoding; and right edits that look a little like them."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.shell_encodings import NOTHING, check  # noqa: E402

ARABIC = """عقد إيجار شقة سكنية
الطرف الأول: محمود حسن، والطرف الثاني: ليلى فؤاد
قيمة الإيجار الشهري 4500 جنيه تدفع أول كل شهر
مدة العقد سنة واحدة تبدأ من 1/3/2024
Contact: office@example.com
لا يجوز للمستأجر التنازل عن العقد أو التأجير من الباطن
يلتزم المؤجر بصيانة المصعد والسلم والمدخل
اجتمع مجلس الإدارة يوم الأحد لمناقشة نتائج الربع الثالث وخطة التوسع في الأسواق الخليجية
عرض المدير المالي تقرير الأرباح والخسائر وأوضح أسباب ارتفاع المصروفات التشغيلية
طلب الأعضاء إعداد دراسة جدوى قبل نهاية الشهر وتقديمها إلى اللجنة المختصة
وافق الجميع على تعيين مراجع حسابات خارجي وتجديد عقد التأمين الصحي للموظفين
حرر هذا العقد من نسختين بيد كل طرف نسخة للعمل بموجبها عند اللزوم
"""
RUSSIAN = """Протокол собрания от 12 февраля
Присутствовали: Иванов, Петрова и Сидоров
Бюджет на год составляет 4500 рублей
Следующий шаг: подготовить «макет» и проверить расходы
Кофе будет подан в 10 часов в соседнем зале
Решение перенесено на следующую неделю
Где найти ключи от склада
Руководитель отдела продаж представил отчет о выполнении плана
Участники обсудили новые условия договора поставки оборудования
Бухгалтерия подготовит документы для налоговой проверки
"""
FRENCH = """Compte rendu de la réunion du 12 février
Présents : Élodie Lefèvre, François Müller, Zoé Garçon
Budget prévu : 4500 € pour l’année
Prochaine étape : créer la maquette et vérifier les coûts
Le café sera servi à 10 h dans la salle à côté
"""
JAPANESE = "二月十二日の会議の記録\n出席者：山田太郎、鈴木花子\n年間の予算は 4500 円です\n次の手順：見本を準備して費用を確認する\n"
CHINESE = "二月十二日会议记录\n出席人员：王小明、李华、张伟\n全年预算为 4500 元\n咖啡十点在隔壁大厅供应\n"
PAGES = {"ar": (ARABIC, "cp1256"), "ru": (RUSSIAN, "cp1251"), "fr": (FRENCH, "cp1252"), "ja": (JAPANESE, "cp932"), "zh": (CHINESE, "gb18030"),
         "ar16": (ARABIC, "utf-16"), "ru16": (RUSSIAN, "utf-16"), "fr16": (FRENCH, "utf-16")}


@pytest.fixture(autouse=True)
def _errors_show(monkeypatch):
    from meshpool_harness.core import swallowed as S

    def fail(e, where):
        raise AssertionError(f"{where}: {e!r}")
    monkeypatch.setattr(S, "swallowed", fail)


def _check(before: bytes, after: bytes, name: str = "notes.txt", cmd: str = ""):
    return check("/x/" + name, before, after, cmd or f"python3 e.py {name}", in_git=False)


# ---- ? in the place of letters
READS = {"read right": lambda raw, enc: raw.decode(enc), "read as UTF-8": lambda raw, enc: raw.decode("utf-8", "replace")}
EDITS = {"a number": lambda t: t.replace("4500", "4700"), "a new line": lambda t: "New line\n" + t + "Total 3\n", "sorted": lambda t: "\n".join(
    sorted(t.split("\n"))), "every line": lambda t: "".join(f"- {ln}\n" for ln in t.splitlines()), "the first half": lambda t: t[:len(t) // 2]}


@pytest.mark.parametrize("page", list(PAGES))
@pytest.mark.parametrize("read", list(READS))
@pytest.mark.parametrize("edit", list(EDITS))
@pytest.mark.parametrize("times", [1, 20])
def test_question_marks_for_letters_are_never_undone(page, read, edit, times):
    """Said when most of the letters went and the lines are the same otherwise. Never undone: ? can be typed."""
    text, enc = PAGES[page][0] * times, PAGES[page][1]
    raw = text.encode(enc)
    got = _check(raw, EDITS[edit](READS[read](raw, enc)).encode("ascii", "replace"))
    assert got.data is None and "damaged" not in got.note and got.tell is bool(got.note), got
    if page in ("ar", "ru") + ("ar16", "ru16") * (read == "read right") and edit in ("a number", "a new line", "sorted"):
        assert got.tell and "are ? now" in got.note, got


@pytest.mark.parametrize("page,to", [("ar", "cp1252"), ("ar16", "cp1252"), ("ru", "cp1252"), ("ru16", "cp1252"), ("ru", "cp1256"), ("fr16", "cp1251")])
def test_the_letters_the_other_encoding_has_do_not_hide_it(page, to):
    raw = PAGES[page][0].encode(PAGES[page][1])
    got = _check(raw, PAGES[page][0].replace("4500", "4700").encode(to, "replace"))
    assert got.data is None and got.tell and "are ? now" in got.note, got


@pytest.mark.skipif(not shutil.which("iconv") or not shutil.which("perl"), reason="no iconv or perl here")
@pytest.mark.parametrize("cmd", ["iconv -f {enc} -t ASCII//TRANSLIT notes.txt > t; mv t notes.txt",
                                 "perl -MEncode -0777 -i -pe '$_=encode(\"ascii\",decode(\"{enc}\",$_)); s/4500/4700/' notes.txt"])
@pytest.mark.parametrize("page", ["ar", "ru", "ar16"])
def test_real_commands_that_write_question_marks(tmp_path, cmd, page):
    f, cmd = tmp_path / "notes.txt", cmd.format(enc=PAGES[page][1])
    f.write_bytes(raw := PAGES[page][0].encode(PAGES[page][1]))
    subprocess.run(["bash", "-c", cmd], cwd=tmp_path, check=False, timeout=30)
    if f.read_bytes() and b"?" in f.read_bytes():           # another system's iconv writes nothing at all
        got = check(f, raw, f.read_bytes(), cmd, in_git=False)
        assert got.data is None and got.tell, got


def test_one_lost_name_and_a_masked_one_are_left_alone():
    text = FRENCH * 20 + "Nom : Αλέξης Παππάς\n"
    raw = text.encode("utf-16")
    got = _check(raw, text.encode("cp1252", "replace"))
    assert got == NOTHING, got
    old = (ARABIC * 5).encode("cp1256")
    masked = (ARABIC * 5).replace("محمود", "?????").encode("cp1256")
    assert _check(old, masked, cmd="sed -i 's/محمود/?????/' notes.txt") == NOTHING
    assert _check(old, masked) == NOTHING                   # a script did it


@pytest.mark.parametrize("page", ["ar", "ru", "fr", "ja", "zh", "ar16"])
def test_questions_are_no_lost_letters(page):
    text, enc = PAGES[page]
    raw = text.encode(enc)
    for new in ("What is this??\nReally???\nWho? Me? ????\nTotal 4500\n", "TODO: ???\n", "?\n??\n"):
        assert _check(raw, new.encode()) == NOTHING, new
        assert _check(raw, (text + new).encode(enc)) == NOTHING, new
        assert _check(raw, (new + text.replace("4500", "??")).encode(enc)) == NOTHING, new
    ask = "هل وصلت الرسالة؟\nنعم\n"
    assert _check(ask.encode("cp1256"), ask.replace("؟", "?").encode("cp1256")) == NOTHING


# ---- rows of one byte per letter in a UTF-16 file
TABLES = {"ar": "الاسم,المدينة,المبلغ\r\nأحمد علي,القاهرة,1500\r\nسارة محمد,جدة,800\r\n", "en": "Name,City,Amount\r\nSara,Jeddah,800\r\n",
          "fr": "Nom,Ville,Montant\r\nÉlodie,Orléans,1500\r\nZoé,Nîmes,800\r\n", "zh": "姓名,城市,金额\r\n王小明,北京,1500\r\n"}
ROWS = ["4,Omar,2200", "total,2300", "status=done", "timeout=60", "total;2300", "- done", '"Omar","Cairo","2200"', "key = value", "2024-05-01", "<br/>",
        "}", "100%", "a,b", "notifications", "5,Huda,30\n6,Ali,7", "Omar,Giza,2200\nHuda,Aswan,300"]
MARKS = pytest.mark.parametrize("enc,mark", [("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")])


@MARKS
@pytest.mark.parametrize("table", list(TABLES))
@pytest.mark.parametrize("row", [x for r in ROWS for x in (r, r + "0")])
def test_a_row_added_after_reading_with_errors_ignore_is_not_judged(enc, mark, table, row):
    raw = mark + TABLES[table].encode(enc)
    for end in ("\n", "\r\n", ""):
        for new in ((raw.decode("utf-8", "ignore") + row + end), row + "\n" + raw.decode("utf-8", "ignore")):
            assert _check(raw, new.encode(), "people.csv") == NOTHING, end        # a known miss: its mark is gone, and the rest may be right


@MARKS
@pytest.mark.parametrize("table", list(TABLES))
@pytest.mark.parametrize("row", ["4,Omar,2200", "5,Huda,30", "5,Huda,30\n6,Ali,7", "Omar,Giza,2200\nHuda,Aswan,300", "4,عمر,2200", "5,عمر,2200", "7,李华,10",
                                 "Zoé,Nice,7", "status=done", "notifications"])
def test_rows_from_another_file_are_noticed(enc, mark, table, row):
    raw = mark + TABLES[table].encode(enc)
    for end in ("\n", "\r\n"):
        got = _check(raw, raw + (row + end).encode(), "people.csv", "cat new.csv >> people.csv")
        assert got.data is None and got.tell is (len((row + end).encode()) % 2 > 0), got      # UTF-16 never has an odd number of bytes
        got = _check(raw, raw + (row + end).encode(), "people.csv", f"echo '{row}' >> people.csv")
        assert got.data is None and got.tell and "two encodings" in got.note, got             # and here the command says the words


@pytest.mark.parametrize("table", list(TABLES))
def test_the_real_csv_writer(table):
    raw, out = b"\xff\xfe" + TABLES[table].encode("utf-16-le"), io.StringIO()
    csv.writer(out, lineterminator="\n").writerow([4, "Omar", 2200])
    got = _check(raw, (raw.decode("utf-8", "ignore") + out.getvalue()).encode(), "people.csv", "python3 - <<'E' ... people.csv")
    assert got == NOTHING, got


@MARKS
def test_a_digit_replaced_byte_by_byte_also_swaps_letters(enc, mark):
    """2 for 8 makes "\u0444\u0435\u0432\u0440\u0430\u043b\u044f" say "\u0444\u0435\u0438\u0440\u0430\u043b\u044f": every letter is a real one, and the text is wrong."""
    for text in ("Собрание 12 февраля\nВсего 25\n", "لا يجوز التنازل 12\nالمجموع 25\n"):
        raw = mark + text.encode(enc)
        for after in (raw.replace(b"2", b"8"), raw.decode("utf-8", "ignore").replace("2", "8").encode()):
            assert _check(raw, after) == NOTHING                # a known miss: these may be a person's own words
        assert _check(raw, mark + text.replace("2", "8").encode(enc)) == NOTHING
    old, new = "مدرسه جديده 12\n", "مدرسة جديدة 15\n"         # a person's own correction of letters
    assert _check(mark + old.encode(enc), mark + new.encode(enc)) == NOTHING


NEW_TEXT = ["来来来\n", "慢扡\n", "以上\n", "北京市朝阳区建国路八十八号\n", "これはのんびりした日本語です。\n", "カタカナ\n", "사용자 오류\n", "फ़्रेंच जर्मन हिन्दी\n", "ਫਰਾਂਸੀਸੀ ਜਰਮਨ\n",
            "ഫ്രഞ്ച് ജർമ്മൻ\n", "ફ્રેન્ચ જર્મન\n", "ฝรั่งเศส เยอรมัน\n", "••••\n", "→ ✓ ☐ ─── €5\n", "「はい」、『いいえ』\n"]


@MARKS
@pytest.mark.parametrize("table", list(TABLES))
@pytest.mark.parametrize("new", NEW_TEXT)
def test_right_edits_in_any_language_stay(enc, mark, table, new):
    raw = mark + TABLES[table].encode(enc)
    for text in (TABLES[table] + new, new + TABLES[table], TABLES[table] + new * 40, new, TABLES[table] + new.strip()):
        if text.endswith("慢扡"):
            continue                                    # two letters that are "baba" too, and no line end: nobody can tell
        assert _check(raw, mark + text.encode(enc), "people.csv") == NOTHING, text


# ---- UTF-8 lines in a file of an old Latin encoding
OLD = {"cp1252": ("Compte rendu de la réunion\nLe café sera servi à 10 h\n", "Décision prise à Orléans\nÉlodie a validé le café\n"),
       "cp1250": ("Zápis z porady\nPřítomni: Jiří Novák, Žaneta Křížová\n", "Káva je v sále, příští týden\n"),
       "cp1254": ("Toplantı tutanağı\nKatılanlar: Ayşe Yılmaz, Çağrı Öztürk\n", "Karar alındı, görüşme bitti\n"),
       "iso8859-15": ("Compte rendu de la réunion\nPrix 35 €\n", "Le menu est prêt\n"), "mac-roman": ("Résumé de l’été\nDéjà vu\n", "Le menu est prêt\n"),
       "cp850": ("Größe und Übersicht\n", "schöne Grüße aus Köln\n"), "cp1256": (ARABIC, "Décision prise à Orléans\n")}


@pytest.mark.parametrize("enc", list(OLD))
@pytest.mark.parametrize("times", [1, 5, 100])
def test_a_utf8_line_in_an_old_latin_file_is_said(enc, times):
    old, new = OLD[enc]
    raw = (old * times).encode(enc)
    lines = raw.split(b"\n")
    for after in (raw + new.encode(), new.encode() + raw, b"\n".join([lines[0], new.strip().encode(), *lines[1:]]), raw + new.encode().replace(b"\n", b"\r\n")):
        for cmd in ("cat new.txt >> notes.txt", "python3 add.py"):
            got = _check(raw, after, cmd=cmd)
            if enc == "cp1256":                         # a known miss: in Arabic these bytes could be letters
                assert got == NOTHING, got
                continue
            assert got.data is None and got.tell and "two encodings" in got.note, got
        got = _check(raw, after, cmd=f"python3 - <<'E'\nopen('notes.txt','a').write('''{new}''')\nE")
        assert got.data is None and got.tell is (enc != "cp1256"), got


@pytest.mark.parametrize("line", ["Il buffer non è un terminale", "Prix « spécial »", "Nom,Zoë,2200", "Total 35 €", "l’heure", "علي,قنا,2200"])
def test_one_letter_or_sign_in_utf8_is_enough(line):
    raw = (FRENCH * 3).encode("cp1252")
    got = _check(raw, raw + (line + "\n").encode(), cmd="cat new.txt >> notes.txt")
    assert got.data is None and got.tell and "two encodings" in got.note, got


@pytest.mark.parametrize("enc", list(OLD))
def test_the_same_lines_in_the_right_encoding_stay(enc):
    old, new = OLD[enc]
    if enc != "cp1256":
        for text in (old + new, new + old, new, old + new * 30, old + new.upper()):
            assert _check(old.encode(enc), text.encode(enc)) == NOTHING, text


def test_a_file_that_already_held_two_encodings_and_a_log_are_left_alone():
    raw = FRENCH.encode("cp1252") + "Déjà en UTF-8\n".encode()
    assert _check(raw, raw + "Encore : créé\n".encode(), cmd="cat new.txt >> notes.txt") == NOTHING
    raw = FRENCH.encode("cp1252")
    assert _check(raw, raw + "Démarré à midi\n".encode(), "app.log", "python3 app.py") == NOTHING


# ---- cost
@pytest.mark.parametrize("page", list(PAGES))
def test_two_megabytes_stay_cheap(page):
    text, enc = PAGES[page]
    text *= 1_900_000 // len(text.encode(enc))
    raw = text.encode(enc)
    for after, noticed in ((text.replace("4500", "4700").encode("ascii", "replace"), None if page in ("ja", "zh") else True), (raw + "4,Omar,2200?\n".encode(enc)[-26:], None),
                           (raw + "Créé à midi\n".encode(), True if page == "fr" else None)):
        best = 9.0
        for _ in range(3):                                   # the computer is shared: the best of three
            t = time.perf_counter()
            got = _check(raw, after)
            best = min(best, time.perf_counter() - t)
        assert best < 1.5 and (noticed is None or got.tell is noticed), (best, got.note)
