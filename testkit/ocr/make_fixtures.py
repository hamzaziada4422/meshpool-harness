"""Generate the synthetic scanned-statement fixtures for the OCR tests (testkit/ocr/fixtures/, truth.json).

    python3 testkit/ocr/make_fixtures.py [outdir]

Needs Pillow with raqm, numpy, opencv-python-headless and reportlab; fonts Liberation (English) and Amiri / Noto Naskh
Arabic (apt: fonts-hosny-amiri fonts-noto-core; all SIL OFL). Only the generated pages are committed, not the fonts.
One small company ("Al Noor Industrial", SAR thousands) in three statements, so a DCF can be built from the pages. The
numbers foot: subtotals add up, assets equal liabilities plus equity, and the cash flow ties to the balance sheet.
Pages are US Letter portrait at 200 dpi (1700 x 2200) with scanner noise, blur, uneven light and a small skew.
"""
from __future__ import annotations

import io
import json
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

random.seed(11)
np.random.seed(11)
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "fixtures"
OUT.mkdir(parents=True, exist_ok=True)

LIB = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
LIBB = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
if not os.path.exists(LIB):
    LIB, LIBB = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
AMIRI = "/usr/share/fonts/opentype/fonts-hosny-amiri/Amiri-Regular.ttf"
AMIRIB = "/usr/share/fonts/opentype/fonts-hosny-amiri/Amiri-Bold.ttf"

# (kind, english, arabic, 2024, 2023). kind: line | total | head
PL = [
    ("line", "Revenue", "الإيرادات", 1284560, 1176230),
    ("line", "Cost of sales", "تكلفة المبيعات", -742310, -695880),
    ("total", "Gross profit", "إجمالي الربح", 542250, 480350),
    ("line", "Selling and administrative expenses", "مصروفات بيع وإدارية", -218940, -205115),
    ("line", "Depreciation and amortisation", "الاستهلاك والإطفاء", -61275, -58430),
    ("total", "Operating profit", "الربح التشغيلي", 262035, 216805),
    ("line", "Finance costs", "تكاليف التمويل", -34820, -39765),
    ("line", "Share of results of associates", "حصة في نتائج الشركات الزميلة", 8915, -2140),
    ("total", "Profit before tax", "الربح قبل الضريبة", 236130, 174900),
    ("line", "Income tax expense", "مصروف ضريبة الدخل", -47226, -34980),
    ("total", "Profit for the year", "ربح السنة", 188904, 139920),
    ("line", "Earnings per share (SAR)", "ربحية السهم (ريال)", 0.63, 0.47),
    ("line", "Weighted average number of shares ('000)", "المتوسط المرجح لعدد الأسهم (بالآلاف)", 300000, 300000),
]
BS = [
    ("head", "Current assets", "الأصول المتداولة", None, None),
    ("line", "Cash and cash equivalents", "النقد وما في حكمه", 185400, 162300),
    ("line", "Trade receivables", "ذمم مدينة تجارية", 214780, 198450),
    ("line", "Inventories", "المخزون", 143260, 131900),
    ("total", "Total current assets", "إجمالي الأصول المتداولة", 543440, 492650),
    ("head", "Non-current assets", "الأصول غير المتداولة", None, None),
    ("line", "Property, plant and equipment", "الممتلكات والآلات والمعدات", 618500, 585100),
    ("line", "Intangible assets", "الأصول غير الملموسة", 98500, 104700),
    ("total", "Total non-current assets", "إجمالي الأصول غير المتداولة", 717000, 689800),
    ("total", "Total assets", "إجمالي الأصول", 1260440, 1182450),
    ("head", "Liabilities", "المطلوبات", None, None),
    ("line", "Trade payables", "ذمم دائنة تجارية", 126450, 118300),
    ("line", "Short-term borrowings", "قروض قصيرة الأجل", 80000, 95000),
    ("total", "Total current liabilities", "إجمالي المطلوبات المتداولة", 206450, 213300),
    ("line", "Long-term borrowings", "قروض طويلة الأجل", 340000, 360000),
    ("total", "Total liabilities", "إجمالي المطلوبات", 546450, 573300),
    ("head", "Equity", "حقوق الملكية", None, None),
    ("line", "Share capital", "رأس المال", 300000, 300000),
    ("line", "Retained earnings", "الأرباح المبقاة", 413990, 309150),
    ("total", "Total equity", "إجمالي حقوق الملكية", 713990, 609150),
    ("total", "Total liabilities and equity", "إجمالي المطلوبات وحقوق الملكية", 1260440, 1182450),
]
CF = [
    ("head", "Operating activities", "الأنشطة التشغيلية", None, None),
    ("line", "Profit for the year", "ربح السنة", 188904, 139920),
    ("line", "Depreciation and amortisation", "الاستهلاك والإطفاء", 61275, 58430),
    ("line", "Finance costs", "تكاليف التمويل", 34820, 39765),
    ("line", "Increase in trade receivables", "الزيادة في الذمم المدينة", -16330, -9100),
    ("line", "Increase in inventories", "الزيادة في المخزون", -11360, -7200),
    ("line", "Increase in trade payables", "الزيادة في الذمم الدائنة", 8150, 5400),
    ("total", "Net cash from operating activities", "صافي النقد من الأنشطة التشغيلية", 265459, 227215),
    ("head", "Investing activities", "الأنشطة الاستثمارية", None, None),
    ("line", "Purchase of property, plant and equipment", "شراء ممتلكات وآلات ومعدات", -88475, -74300),
    ("total", "Net cash used in investing activities", "صافي النقد المستخدم في الأنشطة الاستثمارية", -88475, -74300),
    ("head", "Financing activities", "الأنشطة التمويلية", None, None),
    ("line", "Repayment of borrowings", "سداد قروض", -35000, -30000),
    ("line", "Interest paid", "فوائد مدفوعة", -34820, -39765),
    ("line", "Dividends paid", "توزيعات أرباح مدفوعة", -84064, -65000),
    ("total", "Net cash used in financing activities", "صافي النقد المستخدم في الأنشطة التمويلية", -153884, -134765),
    ("total", "Net increase in cash", "صافي الزيادة في النقد", 23100, 18150),
    ("line", "Cash at beginning of year", "النقد في بداية السنة", 162300, 144150),
    ("total", "Cash at end of year", "النقد في نهاية السنة", 185400, 162300),
]
STMT = {
    "pl": ("Consolidated Statement of Profit or Loss", "قائمة الربح أو الخسارة الموحدة", PL),
    "bs": ("Consolidated Statement of Financial Position", "قائمة المركز المالي الموحدة", BS),
    "cf": ("Consolidated Statement of Cash Flows", "قائمة التدفقات النقدية الموحدة", CF),
}
E2A = str.maketrans("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫")


def fmt(v, ar: bool, eastern: bool) -> str:
    s = f"{abs(v):,.2f}" if isinstance(v, float) and not float(v).is_integer() else f"{abs(int(v)):,}"
    if v < 0:
        s = f"({s})"
    return s.translate(E2A) if (ar and eastern) else s


def render(key: str, lang: str, eastern: bool = True, W: int = 1700, H: int = 2200):
    title_en, title_ar, rows = STMT[key]
    ar = lang == "ar"
    f, fb = (AMIRI, AMIRIB) if ar else (LIB, LIBB)
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    F, FB, FT = ImageFont.truetype(f, 36), ImageFont.truetype(fb, 36), ImageFont.truetype(fb, 46)
    kw = dict(direction="rtl", language="ar") if ar else {}
    y = 150
    d.text((W // 2, y), title_ar if ar else title_en, font=FT, fill=0, anchor="mm", **kw)
    d.text((W // 2, y + 60), "شركة النور الصناعية" if ar else "Al Noor Industrial Company", font=F, fill=0, anchor="mm", **kw)
    d.text((W // 2, y + 110), ("للسنة المنتهية في ٣١ ديسمبر ٢٠٢٤" if eastern else "للسنة المنتهية في 31 ديسمبر 2024") if ar
           else "For the year ended 31 December 2024", font=F, fill=0, anchor="mm", **kw)
    y = 330
    y24, y23 = ("٢٠٢٤", "٢٠٢٣") if (ar and eastern) else ("2024", "2023")
    if ar:
        d.text((1550, y), "(بآلاف الريالات)", font=FB, fill=0, anchor="ra", **kw)
        d.text((880, y), y24, font=FB, fill=0, anchor="ra", **kw)
        d.text((560, y), y23, font=FB, fill=0, anchor="ra", **kw)
    else:
        d.text((150, y), "(SAR '000)", font=FB, fill=0, anchor="la")
        d.text((1250, y), y24, font=FB, fill=0, anchor="ra")
        d.text((1520, y), y23, font=FB, fill=0, anchor="ra")
    d.line((100, y + 55, W - 100, y + 55), fill=0, width=3)
    y += 85
    truth = []
    pitch = 70 if len(rows) > 15 else 82
    for kind, en, arl, a, b in rows:
        fnt = FB if kind in ("total", "head") else F
        lab = arl if ar else en
        if ar:
            d.text((1550, y), lab, font=fnt, fill=0, anchor="ra", **kw)
        else:
            d.text((150, y), lab, font=fnt, fill=0, anchor="la")
        if a is not None:
            if ar:
                d.text((880, y), fmt(a, True, eastern), font=fnt, fill=0, anchor="ra", **kw)
                d.text((560, y), fmt(b, True, eastern), font=fnt, fill=0, anchor="ra", **kw)
            else:
                d.text((1250, y), fmt(a, False, False), font=fnt, fill=0, anchor="ra")
                d.text((1520, y), fmt(b, False, False), font=fnt, fill=0, anchor="ra")
            truth.append({"label": lab, "values": [a, b], "key": en})
        y += pitch
        if kind == "total":
            d.line((100, y - 10, W - 100, y - 10), fill=0, width=1)
    return im, truth


def text_page(kind: str, lang: str, W: int = 1700, H: int = 2200):
    ar = lang == "ar"
    f, fb = (AMIRI, AMIRIB) if ar else (LIB, LIBB)
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    kw = dict(direction="rtl", language="ar") if ar else {}
    if kind == "cover":
        t = ["التقرير السنوي ٢٠٢٤", "شركة النور الصناعية", "شركة مساهمة سعودية"] if ar else \
            ["Annual Report 2024", "Al Noor Industrial Company", "A Saudi joint stock company"]
        for i, s in enumerate(t):
            d.text((W // 2, 700 + i * 130), s, font=ImageFont.truetype(fb, 70 - i * 12), fill=0, anchor="mm", **kw)
    else:
        t = ["إيضاحات حول القوائم المالية الموحدة", "١ - معلومات عامة", "تأسست الشركة في المملكة العربية السعودية وتعمل في الصناعات الغذائية.",
             "٢ - أسس الإعداد", "أعدت هذه القوائم المالية وفقا للمعايير الدولية للتقرير المالي."] if ar else \
            ["Notes to the consolidated financial statements", "1. General information",
             "The Company is a Saudi joint stock company engaged in food manufacturing.",
             "2. Basis of preparation", "These statements are prepared under IFRS as endorsed in the Kingdom."]
        for i, s in enumerate(t):
            fnt = ImageFont.truetype(fb if i % 3 == 0 else f, 40)
            if ar:
                d.text((1550, 250 + i * 90), s, font=fnt, fill=0, anchor="ra", **kw)
            else:
                d.text((150, 250 + i * 90), s, font=fnt, fill=0, anchor="la")
    return im


def scan(im: Image.Image, angle=0.8, noise=7, blur=1.0, contrast=0.8, jpeg=42, scale=1.0, light=0.9) -> Image.Image:
    import cv2        # only the scan effects need OpenCV, so the statement data loads without it
    a = np.asarray(im.convert("L"))
    if scale != 1.0:
        a = cv2.resize(a, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = a.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    a = cv2.warpAffine(a, M, (w, h), borderValue=235, flags=cv2.INTER_LINEAR)
    a = cv2.GaussianBlur(a, (0, 0), blur).astype(np.float32)
    a = a * contrast + (1 - contrast) * 255 * 0.92
    a = a * np.linspace(light, 1.0, w)[None, :]
    a += np.random.normal(0, noise, a.shape)
    a = np.clip(a, 0, 255).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG", quality=jpeg)
    return Image.open(io.BytesIO(b.getvalue())).convert("L")


def save_jpg(im, name, jpeg=42):
    im.save(OUT / name, "JPEG", quality=jpeg)


def pdf_of(pages: list, name: str):
    """Image-only PDF, one Letter page per image (the JPEG is embedded as it is)."""
    pg = [p.convert("L") for p in pages]
    pg[0].save(OUT / name, "PDF", resolution=pages[0].size[0] / 8.5, save_all=True, append_images=pg[1:], quality=42)


def main():
    truth: dict = {"company": "Al Noor Industrial Company", "unit": "SAR thousands", "columns": [2024, 2023], "fixtures": {}}
    pages: dict = {}
    for key in ("pl", "bs", "cf"):
        for lang, east, tag in (("en", False, "en"), ("ar", True, "ar_east"), ("ar", False, "ar_west")):
            if key == "cf" and tag == "ar_west":
                continue
            im, tr = render(key, lang, east)
            s = scan(im)
            pages[f"{tag}_{key}"] = s
            save_jpg(s, f"{tag}_{key}.jpg")
            truth["fixtures"][f"{tag}_{key}.jpg"] = {"stmt": key, "lang": lang, "digits": "eastern" if east and lang == "ar" else "western",
                                                      "rows": tr}
    # a rotated page (a quarter turn plus a little skew), a 120 dpi noisy page, a page with a stamp over a number
    im, tr = render("bs", "en")
    rot = scan(im, angle=1.5).transpose(Image.ROTATE_270)
    save_jpg(rot, "rotated_en_bs.jpg")
    truth["fixtures"]["rotated_en_bs.jpg"] = {"stmt": "bs", "lang": "en", "digits": "western", "rows": tr, "turn": 90}
    im, tr = render("pl", "en")
    low = scan(im, angle=-1.2, noise=22, blur=1.3, contrast=0.65, jpeg=40, scale=0.6)
    save_jpg(low, "noisy120_en_pl.jpg", 40)
    truth["fixtures"]["noisy120_en_pl.jpg"] = {"stmt": "pl", "lang": "en", "digits": "western", "rows": tr}
    im, tr = render("pl", "en")
    st = im.convert("RGBA")
    ov = Image.new("RGBA", st.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse((1060, 395, 1560, 485), outline=(60, 60, 60, 200), width=7)
    od.text((1310, 440), "RECEIVED", font=ImageFont.truetype(LIBB, 44), fill=(60, 60, 60, 190), anchor="mm")
    ov = ov.rotate(8, center=(1310, 440))
    s = scan(Image.alpha_composite(st, ov).convert("L"))
    save_jpg(s, "stamp_en_pl.jpg")
    truth["fixtures"]["stamp_en_pl.jpg"] = {"stmt": "pl", "lang": "en", "digits": "western", "rows": tr,
                                             "stamp": "over the revenue figures"}
    # whole reports, scanned: a cover, three statements and a notes page
    for lang, tag in (("en", "en"), ("ar", "ar_east")):
        pgs = [scan(text_page("cover", lang)), pages[f"{tag}_pl"], pages[f"{tag}_bs"], pages[f"{tag}_cf"], scan(text_page("notes", lang))]
        pdf_of(pgs, f"report_{tag}.pdf")
        truth["fixtures"][f"report_{tag}.pdf"] = {"pages": ["cover", "pl", "bs", "cf", "notes"], "lang": lang}
    # a mixed PDF: a text page, a scanned balance sheet, a text page with the profit or loss table as a picture
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(OUT / "mixed.pdf"), pagesize=letter)
    c.setFont("Helvetica", 11)
    y = 720
    c.drawString(72, 750, "Management discussion and analysis")
    for ln in ("Revenue grew 9.2 percent in 2024, driven by higher volumes in the food segment and stable pricing.",
               "The board proposes a dividend of 0.28 riyals per share. Capital spending was held below depreciation",
               "in the second half. The balance sheet on the next page was received as a scanned copy from the",
               "auditor; the income statement is shown after it as a picture. All amounts are in SAR thousands.",
               "Finance costs fell as the company repaid 35,000 of borrowings during the year."):
        c.drawString(72, y, ln)
        y -= 16
    c.showPage()
    c.drawImage(ImageReader(str(OUT / "en_bs.jpg")), 0, 0, width=612, height=792)
    c.showPage()
    c.setFont("Helvetica", 11)
    c.drawString(72, 750, "Income statement (picture of the audited page)")
    c.drawString(72, 734, "The audited statement follows. See also note 14 on segments.")
    crop_path = OUT / "_crop_tmp.jpg"
    pages["en_pl"].crop((0, 120, 1700, 1500)).save(crop_path, "JPEG", quality=42)
    c.drawImage(ImageReader(str(crop_path)), 56, 330, width=500, height=500 * 1380 / 1700)
    c.showPage()
    c.save()
    crop_path.unlink()
    truth["fixtures"]["mixed.pdf"] = {"pages": ["text", "bs", "text+picture(pl)"], "lang": "en"}
    # the answers the DCF needs, from the English statements
    truth["dcf"] = {
        "revenue": [1284560, 1176230], "operating_profit": [262035, 216805], "da": [61275, 58430],
        "ebitda": [323310, 275235], "capex": [88475, 74300], "cash": [185400, 162300],
        "debt": [420000, 455000], "net_income": [188904, 139920], "shares_000": [300000, 300000],
        "receivables": [214780, 198450], "inventories": [143260, 131900], "payables": [126450, 118300],
    }
    (OUT / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in sorted(OUT.iterdir()):
        print(f"{p.name:28s} {p.stat().st_size // 1024:5d} KB")


if __name__ == "__main__":
    main()
