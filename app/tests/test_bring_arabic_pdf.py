"""Arabic PDFs: the words come in the order they are read, whichever way the program drew them, and what can't be trusted is said.
A right Arabic PDF raises nothing. The samples are drawn here the way Chrome (glyph by glyph, words out of order), Word (cells one
after the other) and old programs (backwards, wrong letters) do it."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from meshpool_harness import docread as D
from meshpool_harness import pdf_arabic as A
from meshpool_harness import pdfium_lock as PL
from meshpool_harness import pdfpages, rtl
from meshpool_harness.agent import doc_pdf, office_mcp_server as O

TEXT = ["عقد توريد بين شركة النيل للأغذية (الطرف الأول) وشركة Delta Mills Ltd (الطرف الثاني)", "أُبرم هذا العقد في القاهرة بتاريخ 12/03/2026، ومدته 24 شهرًا.",
        "يلتزم الطرف الثاني بتوريد 1,250 طن من القمح خلال 30 يومًا، بنسبة 12.5% من الإنتاج.", "ولا يحق له التنازل عن العقد إلا بموافقة كتابية من الطرف الأول.",
        "الهاتف: 0100 555 1234، البريد: info@delta-mills.example"]
ROWS = [("اسم المنشأة", "شركة مخازن السدرة التجارية"), ("رقم السجل", "2050998811"), ("رأس المال", "8,000,000 ريال"), ("الشركاء", "نورة السدري 40%"),
        ("تاريخ التأسيس", "12/03/2011")]


@pytest.fixture
def font(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    name = O._pdf_font("عقد توريد")[0]
    if not doc_pdf._draws(name, "ﻋ"):
        pytest.skip("no font with Arabic letters here")
    return name


def _glyphs(line):
    """The shaped letters of a line from left to right, as they stand on paper."""
    return rtl.visual(line, True)


def _draw(path, lines, font, how, size=12):
    """how(text): [(the letters, where from the left)] in the order they are drawn."""
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    for i, line in enumerate(lines):
        shown = _glyphs(line)
        left = 540 - pdfmetrics.stringWidth(shown, font, size)
        for text, x in how(shown, lambda s: pdfmetrics.stringWidth(s, font, size)):
            t = c.beginText(left + x, 780 - 22 * i)
            t.setFont(font, size)
            t.textOut(text)
            c.drawText(t)
    c.save()


def whole(shown, width):
    return [(shown, 0)]


def letters_from_the_right(shown, width):
    return [(ch, width(shown[:i])) for i, ch in reversed(list(enumerate(shown)))]


def words_from_the_left(shown, width):
    out, at = [], 0
    for w in shown.split(" "):
        out.append((w, width(shown[:at])))
        at += len(w) + 1
    return out


def words_from_the_right_without_spaces(shown, width):
    return words_from_the_left(shown, width)[::-1]


def _read(path):
    return D._pdf(path, ocr_mode="never")


@pytest.mark.parametrize("how", [whole, letters_from_the_right, words_from_the_left, words_from_the_right_without_spaces])
def test_the_words_come_in_the_order_they_are_read(tmp_path, font, how):
    _draw(tmp_path / "a.pdf", TEXT, font, how)
    said = _read(tmp_path / "a.pdf")
    for line in TEXT:
        assert line in said, said
    assert "trusted" not in said


@pytest.mark.parametrize("cells", [lambda r: r, lambda r: r[::-1]], ids=["label first", "value first"])
def test_a_value_stays_beside_its_label(tmp_path, font, cells):
    """found.md, a commercial register printed from a browser: "البيانالتفاصيل", and a partner's share beside the wrong name."""
    c = canvas.Canvas(str(tmp_path / "r.pdf"), pagesize=(595, 842))
    c.setFont(font, 11)
    for i, row in enumerate(ROWS):
        for text, right in cells([(row[0], 540), (row[1], 330)]):
            c.drawRightString(right, 760 - 24 * i, _glyphs(text))
    c.save()
    said = _read(tmp_path / "r.pdf")
    for label, value in ROWS:
        assert f"{label}   {value}" in said, said


def test_spaces_that_have_no_width_are_still_spaces():
    """The hidden text over a scan: its letters are as wide as the picture's words, so no gap can be seen between two of them. A real
    report read "شركةالنساجونالشرقيون"."""
    def line(text):
        units, spaces, x, at = [], [], 500.0, 0
        for run in re.findall(r"\d+|\D", text):                 # from the right, a number from the left
            for k, ch in enumerate(run):
                if ch == " ":
                    spaces.append((x, 700.0, 0, at))
                else:
                    left = x - 5 * (len(run) - k)
                    units.append(A._Unit(ch, left, left, left + 5, 700.0, 10.0, 0, at))
                at += 1
            x -= 5 * len(run) * (run != " ")
        return A._line(units, spaces, True)

    for text in ("عن السنة المنتهية في 31 ديسمبر 2011", "الفرع 5 في طنطا", "شركة النيل", "المادة(12)من العقد", "رقم31ب"):
        assert line(text) == text
    real = Path(__file__).resolve().parents[2] / "testkit/ocr/real/oriental_weavers/orwe_consol_FY2011_ar.pdf"
    if real.exists():
        with PL.document(real) as doc:
            assert A.page_text(doc[22]).startswith("شركة النساجون الشرقيون للسجاد\nتابع الإيضاحات المتممة للقوائم المالية")


def test_a_number_with_spaces_in_it_is_not_turned_round(tmp_path, font):
    """A real balance sheet: "1 624 174 417" was read 417 174 624 1."""
    c = canvas.Canvas(str(tmp_path / "n.pdf"), pagesize=(595, 842))
    c.setFont(font, 11)
    rows = [("الأصول الثابتة", "1 624 174 417", "39 997 000"), ("أسهم خزينة", "(14 596 505)", "(9 250)"), ("قروض", "88 160", "478 393")]
    phones = ["الهاتف: 0100 555 1234", "جوال: 500 123 456", "للتواصل +966 500 123 456 يوميًا", "في 2011 بلغ العدد 250 فقط", "بين 2025 و 300 طن"]
    for i, row in enumerate(rows):
        for text, right in zip(row, (540, 330, 200)):
            c.drawRightString(right, 760 - 24 * i, _glyphs(text) if text == row[0] else text)
    for i, line in enumerate(phones):
        c.drawRightString(540, 600 - 24 * i, _glyphs(line))
    c.save()
    said = _read(tmp_path / "n.pdf")
    for row in rows:
        assert "   ".join(row) in said, said
    for line in phones:
        assert line in said, said


RANGES = ["مدة السداد 30-45 يوم عمل", "السعر المتوقع 100-200 جنيه للوحدة", "السنة المالية 2025-2026 منتهية", "تاريخ التوقيع 2026-03-14 في القاهرة", "مدة السداد 30–45 يوم عمل",
          "الهامش 12.5%-14% هذا العام", "المادة 4-2 من العقد", "المادة (4-2) من العقد", "من ٣٠-٤٥ يوم", "بين 1,250-3,400 طن", "البنود 1-3-7 و 2-8",
          "صافي الدين -250 مليون", "النسبة 1:3 بين الطرفين", "بتاريخ 12/03/2026 في طنطا", "الهامش 12.5% هذا العام", "المنتج AB-12-7 متاح", "مرض COVID-19 انتهى", "عدد 31-ب من الجدول"]


@pytest.mark.parametrize("line", RANGES)
def test_a_range_in_an_arabic_line_is_read_from_the_right(line):
    """A browser prints 30-45 in an Arabic line as 45-30, as the Unicode rules say, and it was read "45-30". A point, comma, colon or slash keeps
    figures together, so a date with slashes is printed from the left."""
    shown, runs = [], re.findall(r"[A-Za-z][A-Za-z0-9-]*|[0-9٠-٩]+(?:[.,:/][0-9٠-٩]+)*|.", line)
    for run in reversed(runs):
        shown.append({"(": ")", ")": "("}.get(run, run))
    glyphs = list("".join(shown))
    gaps = []
    out = []
    for g in glyphs:
        if g == " ":
            gaps[-1] = " "
        else:
            out.append(g)
            gaps.append("")
    assert A._logical(out, gaps[:-1], True) == line


def test_a_range_in_an_english_line_stays(tmp_path):
    for line in ("Pay within 30-45 days", "FY 2025-2026", "12.5%-14% margin"):
        glyphs = line.split(" ")
        flat = [g for w in glyphs for g in w]
        gaps = [" " if k == len(w) - 1 else "" for w in glyphs for k in range(len(w))][:-1]
        assert A._logical(flat, gaps, False) == line


def test_a_real_balance_sheet_is_read_as_it_is_printed():
    """Letters that overlap ("إستثما ارت"), numbers with spaces, and a line that is in the file twice."""
    real = Path(__file__).resolve().parents[2] / "testkit/ocr/real/oriental_weavers/orwe_consol_FY2011_ar.pdf"
    if not real.exists():
        pytest.skip("the report is not here")
    with PL.document(real) as doc:
        said = A.page_text(doc[3])
    for line in ("الأصول الثابتة (بالصافى)   (٥)   ١ ٦٢٤ ١٧٤ ٤١٧   ١ ٦١٨ ٢١٩ ٢٨٧", "إستثمارات فى شركات تابعة   (٧)   ٣٩ ٩٩٧ ٠٠٠   ٣٩ ٩٩٧ ٠٠٠",
                 "إجمالي الأصول طويلة الأجل   ٣ ٠٨٩ ٥٢١ ٤٩٥   ٣ ٠٠٤ ٥٦٢ ٩٧١", "رأس المال العامل   ٤٠٣ ٥٩١ ٨٧٦   ٥٧٥ ٢٤٠ ١٤٧",
                 "مجمع أرباح غير محققة عن استثمارات مالية متاحة للبيع   ٤٥١ ٦٢٥   ٤٥١ ٦٢٥", "أقساط ضرائب مبيعات مؤجلة   (٢٠)   ٨٨ ١٦٠   ٤٧٨ ٣٩٣",
                 "أسهم خزينة   (٢٦)   (١٤ ٥٩٦ ٥٠٥)   (١٤ ٥٩٦ ٥٠٥)"):
        assert line in said, said
    assert said.count("دائنون وحسابات دائنة أخرى") == 1 and not A.doubt(said)
    with PL.document(real) as doc:                    # the last page prints 2011 and stores 1133: the one page of 23 to doubt
        assert [i for i in range(len(doc)) if A.doubt(A.page_text(doc[i]))] == [22]


KIT = {"عرض مقهى فناجين.pdf": ("خالية من الشواغل في تاريخ البدء", "رسوم خدمات البناية كاملة ويدفعها", "٤٢٠ متراً مربعاً", "١٬٩٠٠ درهم للمتر المربع"),
       "لائحة العمل الداخلية.pdf": ("لا تُحسب فترات الراحة والصلاة", "إلى ثلاثين يوماً إذا أمضى في الشركة خمس سنوات", "على عشرين يوماً في مجموعها"),
       "السجل التجاري.pdf": ("الشركاء   عبدالرحمن السدري 60%، نورة السدري 40%", "مستخرج إلكتروني، لا يحتاج إلى توقيع"),
       "مستخلص رقم 6 معتمد.pdf": ("خرسانة مسلحة   م٣   ٧٨٠   ٤٬٩٠٠   ٣٬٨٢٢٬٠٠٠", "يخصم: استرداد الدفعة المقدمة ١٠٪   ٩٨٥٬٨٥٠"),
       "إقرار الربع السابق.pdf": ("١. مبيعات بالنسبة الأساسية   ١٤٢٬٣٠٠   ٧٬١١٥", "عكسي في الخانتين ٣ و٥"),
       "نشرة المبيعات أكتوبر 2026.pdf": ("أكتوبر   4,470   4,620   39,020", "بسبب شهر رمضان، الذي جاء في 2026 قبل موعده")}


@pytest.mark.parametrize("name", KIT)
def test_the_arabic_pdfs_of_the_test_kit_read_as_they_look(name):
    """Two letters drawn as one sign ("تارخي" for "تاريخ"), and words with next to no room between them."""
    real = next((Path(__file__).resolve().parents[2] / "testkit").rglob(name), None)
    if real is None:
        pytest.skip("the file is not here")
    with PL.document(real) as doc:
        said = "\n".join(A.page_text(doc[i]) for i in range(len(doc)))
    for line in KIT[name]:
        assert line in said, said
    assert not A.doubt(said)


def test_two_columns_stay_two_columns(tmp_path, font):
    c = canvas.Canvas(str(tmp_path / "c.pdf"), pagesize=(595, 842))
    c.setFont(font, 10)
    for col, right in ((0, 540), (1, 280)):
        for i, line in enumerate(["شركة النيل للأغذية تبيع القمح", "في القاهرة والإسكندرية وطنطا"]):
            c.drawRightString(right, 700 - 16 * i, _glyphs(line + (" كل يوم" if col else "")))
    c.save()
    said = _read(tmp_path / "c.pdf")
    at = [said.index(x) for x in ("تبيع القمح\n", "وطنطا\n", "تبيع القمح كل يوم", "وطنطا كل يوم")]
    assert at == sorted(at)


def test_a_page_on_its_side_and_an_english_page_with_an_arabic_name(tmp_path, font):
    from pypdf import PdfReader, PdfWriter
    c = canvas.Canvas(str(tmp_path / "s0.pdf"), pagesize=(595, 842))
    c.setFont(font, 11)
    c.translate(300, 20)
    c.rotate(90)
    for i, line in enumerate(TEXT[1:4]):
        c.drawRightString(700, 100 - 20 * i, _glyphs(line))
    c.showPage()
    c.setFont(font, 11)
    c.drawString(60, 700, "The buyer is " + _glyphs("شركة النيل للأغذية") + ", Cairo (since 2011).")
    c.drawString(60, 680, "Delivery takes 30 days, at 12.5% less.")
    c.save()
    said = _read(tmp_path / "s0.pdf")
    assert all(x in said for x in TEXT[1:4]), said
    assert "The buyer is شركة النيل للأغذية, Cairo (since 2011).\nDelivery takes 30 days, at 12.5% less." in said, said
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "s0.pdf")))
    w.pages[0].rotate(90)
    w.write(str(tmp_path / "s1.pdf"))
    assert TEXT[2] in _read(tmp_path / "s1.pdf")


def test_make_pdf_in_arabic_is_read_back_and_a_mail_address_does_not_turn_the_line(tmp_path, font):
    """The line with the address was laid out from the left: "الهاتف" stood in the middle and the full stop at the wrong end."""
    said, failed = O.make_pdf("# عقد توريد\n\n" + "\n\n".join(TEXT), "arabic.pdf")
    assert not failed, said
    got = " ".join(_read(tmp_path / "arabic.pdf").split())
    for line in TEXT:
        assert " ".join(line.split()) in got, got


def _wrong_letters(line):
    a = "ابتثجحخدذرزسشصضطظعغفقكلمنهويةىأإ"
    return line.translate({ord(x): y for x, y in zip(a, "ةىبتثجحخدذرزسشصضطظعغفقكلمنهويأإا")})[::-1]


BAD = {"backwards": lambda line: line, "wrong letters": _wrong_letters}


@pytest.mark.parametrize("name", BAD)
def test_letters_that_are_wrong_in_the_file_are_said(tmp_path, font, name):
    c = canvas.Canvas(str(tmp_path / "b.pdf"), pagesize=(595, 842))
    c.setFont(font, 12)
    for i, line in enumerate(TEXT):
        c.drawString(60, 780 - i * 20, BAD[name](line))
    c.save()
    said = _read(tmp_path / "b.pdf")
    assert "The Arabic text stored in page 1 can't be trusted" in said, said


def test_arabic_in_the_letters_of_an_old_windows_is_said(tmp_path):
    c = canvas.Canvas(str(tmp_path / "w.pdf"), pagesize=(595, 842))
    c.setFont("Helvetica", 12)
    for i, line in enumerate(TEXT[1:4]):
        c.drawString(60, 780 - i * 20, line.encode("cp1256", "ignore").decode("latin-1"))
    c.save()
    assert "can't be trusted" in _read(tmp_path / "w.pdf")


RIGHT = ["\n".join(TEXT), "\n".join(f"{a} {b}" for a, b in ROWS), "أيضًا أولا مثلا كاملا فضلا إلا خلالا حلالا سهلا جميلا قليلا طويلا أصلا",
         "إلى على مستشفى هدى منى ليلى مصطفى موسى عيسى يحيى كبرى صغرى مبنى معنى", "قرارداد خرید گندم میان شرکت نیل و شرکت دلتا در تهران بسته شد و تا پایان سال ۱۴۰۴ اعتبار دارد",
         "یہ معاہدہ نیل فوڈز اور ڈیلٹا ملز کے درمیان لاہور میں طے پایا اور ایک سال تک رہے گا", "Été élevé à Évry: créée où, déjà là, élève réélu, préféré, dévoué, éthéré, noël, île, maïs, août",
         "Þórður Árnason ræðir við Björk á Ísafirði og það er gott veður í dag, segir hún", "Договор поставки пшеницы между компаниями заключён в Каире на срок двенадцать месяцев",
         "العدد 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15"]


@pytest.mark.parametrize("text", RIGHT)
def test_right_text_raises_nothing(text):
    assert not A.doubt(text) and not A.doubt(text * 6) and not pdfpages.layer_problem(text)


def test_a_page_without_arabic_is_left_to_the_other_readers(tmp_path):
    c = canvas.Canvas(str(tmp_path / "e.pdf"))
    c.drawString(60, 700, "Supply agreement between Nile Foods and Delta Mills")
    c.save()
    with PL.document(tmp_path / "e.pdf") as doc:
        assert A.page_text(doc[0]) == ""
