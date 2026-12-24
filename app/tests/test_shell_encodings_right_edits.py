"""ENCSHELL: a right edit is never thrown away and never called damaged. Random right edits in 45 languages, in the encodings
people have such files in: saved in the file's own encoding they are left alone, saved in UTF-8 they come out as the very
same text in the old encoding, or are left alone. And the marks, lists and tables that earlier versions took for damage."""
from __future__ import annotations

import base64
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.shell_encodings import NOTHING, check  # noqa: E402

# language: (old encodings, phrases with a bar between them)
WORDS = {
    "ar": ("cp1256 iso8859-6", "علي|محمود حسن|تقرير المبيعات|القاهرة|يوم الأحد|زيارة سارة|مدينة جدة|شراء خبز"),
    "fa": ("cp1256", "گزارش فروش|تهران|روز جمعه|پروژه جدید|کتاب خوب|چای گرم|ژاله و پرویز"),
    "ur": ("cp1256", "ماہانہ رپورٹ|لاہور|گھر کا کام|چائے|آپ کا شکریہ|بڑا شہر"),
    "he": ("cp1255 iso8859-8", "דוח מכירות|ירושלים|יום ראשון|שרה כהן|לקנות לחם|בית ספר"),
    "ru": ("cp1251 koi8-r cp866 iso8859-5", "Отчёт о продажах|Иван Петров|Казань|в воскресенье|купить хлеб|Анна|Где ключи"),
    "uk": ("cp1251 koi8-u", "Звіт про продажі|Київ|у неділю|купити хліб|Оксана|їжа|ґанок"),
    "be": ("cp1251", "Справаздача|Мінск|у нядзелю|купіць хлеб|ўчора|Алесь"),
    "bg": ("cp1251", "Отчет за продажбите|София|в неделя|купи хляб|Иван|ъгъл"),
    "sr": ("cp1251 cp855", "Извештај о продаји|Београд|у недељу|купи хлеб|Ђорђе|љубав и њива"),
    "mk": ("cp1251", "Извештај за продажба|Скопје|во недела|купи леб|Ѓорѓи|ќерка"),
    "cs": ("cp1250 iso8859-2 cp852", "Zpráva o prodeji|Příliš žluťoučký kůň|v neděli|Úžasný den|Šárka|dalších šest"),
    "sk": ("cp1250 iso8859-2", "Správa o predaji|Košice|v nedeľu|kúpiť chlieb|Ľubica|päť dní"),
    "pl": ("cp1250 iso8859-2 cp852", "Sprawozdanie miesięczne|Łódź|w niedzielę|kupić chleb żytni|Żółw i źrebię|część gości"),
    "hu": ("cp1250 iso8859-2", "Értékesítési jelentés|Győr|vasárnap|kenyeret venni|Ödön|tűzifa és őszibarack"),
    "ro": ("cp1250 iso8859-2", "Raport de vânzări|Iaşi|duminică|cumpără pâine|Ştefan|înţelegere"),
    "hr": ("cp1250 iso8859-2", "Izvještaj o prodaji|Čakovec|u nedjelju|kupiti kruh|Željko|đak i ćup"),
    "sl": ("cp1250", "Poročilo o prodaji|Škofja Loka|v četrtek|kupiti sveže|Žiga|češnje"),
    "fr": ("cp1252 iso8859-15 cp850 mac-roman latin-1", "Réunion du 12 février|Zoé Garçon|théâtre|déjà créée|coût élevé|René|à côté"),
    "de": ("cp1252 iso8859-15 cp850 mac-roman", "Größe und Übersicht|Köln|schöne Grüße|Straße 5|Jürgen Müller|Öl für Ämter"),
    "es": ("cp1252 cp437 iso8859-15", "Informe de reunión|Málaga|el sábado|señor Núñez|¿Dónde está?|¡Qué niño!"),
    "pt": ("cp1252 cp850", "Relatório de vendas|São Paulo|no sábado|comprar pão|João Gonçalves|três irmãs"),
    "it": ("cp1252", "Perché è così|Città di Forlì|lunedì|caffè|più tardi|Niccolò"),
    "ca": ("cp1252", "Informe de reunió|Lleó|dilluns següent|què és això|Núria|col·lecció"),
    "nl": ("cp1252", "België|coördinatie|één dag|geïnteresseerd|Zoë|reünie"),
    "da": ("cp1252 cp850", "Møde på torsdag|København|købe brød|Søren Ærø|årsrapport|små æbler"),
    "nb": ("cp1252", "Møte på lørdag|Tromsø|kjøpe brød|Pål Ås|årsrapport|små bær"),
    "sv": ("cp1252", "Möte på lördag|Malmö|köpa bröd|Åsa Öberg|årsrapport|små bär"),
    "fi": ("cp1252", "Myyntiraportti tänään|Jyväskylä|lauantaina päivällä|Väinö|hyvää yötä|työpöytä"),
    "is": ("cp1252", "Skýrsla um sölu|Þórður|á sunnudag|kaupa brauð í búð|Æsa|þýða þýðingu"),
    "ga": ("cp1252", "Tuarascáil díolacháin|Baile Átha Cliath|Dé Domhnaigh|arán úr|Séamus|é féin"),
    "et": ("cp1257 iso8859-13", "Müügiaruanne|Võru|pühapäeval|osta leiba tänavalt|Õnne|šokolaad"),
    "lv": ("cp1257 iso8859-13", "Pārdošanas pārskats|Rēzekne|svētdien|nopirkt maizi rīt|Žanis|šķērsiela"),
    "lt": ("cp1257 iso8859-13", "Pardavimų ataskaita|Šiauliai|sekmadienį|nusipirkti duonos čia|Žygimantas|ąžuolas ėjo"),
    "tr": ("cp1254 iso8859-9 cp857", "Satış raporu|İzmir|pazar günü|ekmek alınacak|Çağrı Öztürk|çığlık ve öğüt"),
    "az": ("cp1254", "Satış hesabatı|Bakı|bazar günü|çörək al|Gülşen|İlqar"),
    "vi": ("cp1258", "bán hàng|nhà máy|thư viện|người bạn|đường|cà phê"),
    "el": ("cp1253 iso8859-7 cp737", "Έκθεση πωλήσεων|Αθήνα|την Κυριακή|αγορά ψωμιού|Άννα και Άρης|ώρα"),
    "th": ("cp874", "รายงานการขาย|กรุงเทพ|วันอาทิตย์|ซื้อขนมปัง|สมชาย|เกม"),
    "zh": ("gb18030", "月度销售报告|北京市|星期日|买面包|王小明|需要确认|客户：光明公司"),
    "zht": ("big5", "月度銷售報告|台北市|星期日|買麵包|王小明|需要確認|客戶：光明公司"),
    "ja": ("cp932 euc_jp", "月次売上報告書|東京都|日曜日に会議|パンを買う|山田太郎|カタカナ|ソース表示"),
    "ko": ("cp949", "월간 매출 보고서|서울시|일요일 회의|빵 사기|김철수|확인 필요"),
    "hi": ("", "बिक्री रिपोर्ट|दिल्ली|रविवार को|रोटी खरीदना|सीता|हिन्दी"),
    "ka": ("", "გაყიდვების ანგარიში|თბილისი|კვირას|პურის ყიდვა|ნინო|ქართული"),
    "hy": ("", "Վաճառքի հաշվետվություն|Երևան|կիրակի|հաց գնել|Անի|հայերեն"),
}
PLAIN = ["Name = 12", "What is this??", "total;12", "# notes", "", "Draft"]
EDITS = {
    "?": lambda new, j, p, r: new.__setitem__(j, new[j] + "?"), "??": lambda new, j, p, r: new.__setitem__(j, new[j] + "??"),
    "?? twice": lambda new, j, p, r: [new.__setitem__(i, new[i] + "??") for i in {j, len(new) - 1}],
    "?? everywhere": lambda new, j, p, r: new.__setitem__(slice(None), [x + " ??" for x in new]),
    "base64": lambda new, j, p, r: new.insert(j, f'{p} <img src="data:image/bmp;base64,{base64.b64encode(r.randbytes(90) + bytes(900)).decode()}">'),
    "masked": lambda new, j, p, r: new.__setitem__(j, new[j].replace((new[j].split() or ["x"])[0], r.choice(["???", "?" * len(new[j]), "****"]))),
    "sorted": lambda new, j, p, r: new.sort(), "turned round": lambda new, j, p, r: new.reverse(),
    "added": lambda new, j, p, r: new.append(p), "put in": lambda new, j, p, r: new.insert(j, p), "taken out": lambda new, j, p, r: new.pop(j),
    "replaced": lambda new, j, p, r: new.__setitem__(j, p), "questions": lambda new, j, p, r: new.extend(["What? " + p + "?", "Who??", "Why?"]),
    "indented": lambda new, j, p, r: new.__setitem__(slice(None), ["  - " + x for x in new])}


@pytest.fixture(autouse=True)
def _errors_show(monkeypatch):
    from meshpool_harness.core import swallowed as S

    def fail(e, where):
        raise AssertionError(f"{where}: {e!r}")
    monkeypatch.setattr(S, "swallowed", fail)


def _check(before: bytes, after: bytes, name: str = "notes.txt"):
    return check("/x/" + name, before, after, f"python3 e.py {name}", in_git=False)


def test_there_are_45_languages():
    assert len(WORDS) == 45


@pytest.mark.parametrize("lang", list(WORDS))
def test_random_right_edits(lang):
    encs, words = WORDS[lang][0].split(), WORDS[lang][1].split("|")
    rnd, kept, wrote = random.Random(lang), 0, 0
    for enc in [*encs, "utf-16-le", "utf-16-be"]:
        mark = {"utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(enc, b"")
        own = []
        for w in words:
            try:
                own.append(w.encode(enc) and w)
            except UnicodeEncodeError:
                continue
        assert len(own) > 1, enc
        for edit in EDITS:
            for size in (1, 2, 3, 8, 40):
                old = [rnd.choice(own) if rnd.random() < 0.8 else rnd.choice(PLAIN) for _ in range(size)]
                new = list(old)
                EDITS[edit](new, rnd.randrange(size), rnd.choice(own), rnd)
                a, b = "\n".join(old) + "\n", "\n".join(new) + "\n"
                before, after = mark + a.encode(enc), mark + b.encode(enc)
                if a == b or a.isascii() and not mark:
                    continue
                assert _check(before, after) == NOTHING, (enc, edit, old, new)
                got = _check(before, b.encode())
                assert got == NOTHING or got.data == after and not got.tell, (enc, edit, old, new, got)
                kept, wrote = kept + 1, wrote + bool(got.data)
    assert wrote * 10 >= kept * 6, (wrote, kept)            # the rest: all lines are new, or two encodings fit


# ---- what earlier versions took for damage
@pytest.mark.parametrize("enc", ["cp1256", "utf-16"])
def test_a_mark_behind_a_name(enc):
    for old, a, b in (("علي\nمحمود\nسارة\n", "علي", "علي??"), ("علي\nمحمود\nسارة\nليلى\nيوسف\nخالد\nمنى\nهدى\n", "علي", "علي??"),
                      ("شراء خبز\nزيارة علي\nكتابة التقرير\nزيارة محمود\n", "علي", "علي??"), ("Name: علي\nName: ليلى\nName: منى\n", "ى", "ى?")):
        new = old.replace(a, b)
        assert _check(old.encode(enc), new.encode(enc)) == NOTHING, new
        assert _check(old.encode(enc), new.encode()).data == new.encode(enc), new


QUOTED = "„Spaß“ und „Größe“\nTaste „Ä“ oder „Ö“, „MENÜ“ und „é“\nCHÂTEAU» À» ¿Qué?\nMENÜ–Liste, À—Ö\n"


def test_quotes_behind_a_letter_are_not_utf8():
    old = "Größe und Übersicht\nschöne Grüße\n"
    assert _check(old.encode("cp1252"), (old + QUOTED).encode("cp1252")) == NOTHING
    assert _check((old + QUOTED).encode("cp1252"), (old + QUOTED + "Köln\n").encode()).data == (old + QUOTED + "Köln\n").encode("cp1252")


TABLES = ["a = 'àâä'\ne = 'éèêë'\ni = 'îï'\no = 'ôöò'\nu = 'ùûü'\n", "map('ÀÁÂÃÄÅ', 'A'); map('èéêë', 'e'); map('öôòó', 'o'); map('üûùú', 'u')\n",
          "ÀÉÈ ÇÊË ÔÙÜ\n", "'éèà' in s\nfor c in 'âêîôû': pass\n", "ñññ ééé ááá ööö\n", "½ ¼ ¾ ° ² ³ × ÷ ±\n"]


@pytest.mark.parametrize("table", TABLES)
def test_a_table_of_letters_is_not_nonsense(table):
    old = "# Draft\n" + table
    new = old.replace("Draft", "Final")
    assert _check(old.encode("cp1252"), new.encode("cp1252"), "t.js") == NOTHING
    got = _check(old.encode("cp1252"), new.encode(), "t.js")
    assert got.data in (None, new.encode("cp1252")) and not got.tell, got


def test_a_file_that_only_changed_its_encoding_or_is_utf8_by_its_kind():
    text = '{"city": "القاهرة", "name": "علي حسن"}\n'
    assert _check(text.encode("cp1256"), text.replace("علي", "عمر").encode(), "a.json") == NOTHING
    for enc in ("cp1256", "utf-16"):
        assert _check(text.encode(enc), text.encode()) == NOTHING


@pytest.mark.parametrize("cmd", ["git pull && ls notes.txt", "cd x; git checkout main -- notes.txt", "sudo git -C /x stash pop", "bash -c 'git restore notes.txt'"])
def test_another_version_from_git_stays(cmd):
    old, new = "علي\nمحمود\n", "علي\nمحمود\nسارة\n"
    assert check("/x/notes.txt", old.encode("cp1256"), new.encode(), cmd, in_git=False) == NOTHING


@pytest.mark.parametrize("cmd", ["python3 e.py notes.txt; git status", "echo 'lancez git clone' ; python3 e.py notes.txt", "python3 git_notes.py", "git stash list; python3 e.py",
                                 "git checkout -b fix && python3 e.py"])
def test_git_that_brings_no_other_version_hides_nothing(cmd):
    old, new = "علي\nمحمود\n", "علي\nمحمود\nسارة\n"
    assert check("/x/notes.txt", old.encode("cp1256"), new.encode(), cmd, in_git=False).data == new.encode("cp1256")


# ---- never slow: the time goes up in a straight line
PAGE = "<h1>Réunion du 12 février</h1>\n<p>Le café est très bon</p>\n"
LONG = {"a picture": "<p>Résumé validé</p><img src='data:image/bmp;base64," + "A" * 900_000 + "'>\n", "one letter": "é" * 450_000 + "\n",
        "marks": "é" + "?" * 900_000 + "\n", "blanks": "é" + " " * 900_000 + "x\n", "signs": "é" + "-" * 900_000 + "\n", "lines": "é\n" * 300_000}


@pytest.mark.parametrize("what", list(LONG))
def test_a_long_run_does_not_hang(what):
    old = PAGE.encode("cp1252")
    for before, after in ((old, (PAGE + LONG[what]).encode()), (old, old + LONG[what].encode()), (old, (PAGE + LONG[what]).encode("cp1252")),
                          ((PAGE + LONG[what]).encode("cp1252"), (PAGE.replace("bon", "cher") + LONG[what]).encode()),
                          ((PAGE + LONG[what]).encode("utf-16"), (PAGE.replace("bon", "cher") + LONG[what]).encode())):
        best = 9.0
        for _ in range(3):                               # the computer is shared: the best of three
            t = time.perf_counter()
            _check(before, after)
            best = min(best, time.perf_counter() - t)
            if best < 1.0:
                break
        assert best < 1.5, best


@pytest.mark.parametrize("part", ["utf ", "to ", "convert ", "git ", "git -a ", " ", "*", "\\", "cp-", "windows", "'a*b' ", "notes.txt", "utf-8 ./x "])
def test_a_long_command_does_not_hang(part):
    t = time.perf_counter()
    check("/x/notes.txt", PAGE.encode("cp1252"), PAGE.replace("bon", "cher").encode(), part * (900_000 // len(part)))
    assert time.perf_counter() - t < 1.5
