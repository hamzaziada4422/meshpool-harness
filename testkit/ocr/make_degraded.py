"""A harder, messier test set for scanned statements: Arabic, mixed Arabic and English, and English pages in other layouts,
each degraded the way real files are (100 to 150 dpi, blur, skew, JPEG 30 to 50, faint photocopy, stamps and signatures over
numbers, phone-photo perspective). Same company and numbers as make_fixtures.py, so every page has a truth.

    python3 testkit/ocr/make_degraded.py [outdir]        # writes degraded/*.jpg and degraded/truth.json

Layouts: "std" (label and two year columns), "notes" (a notes column between the label and the numbers), "merged" (one header
spanning both years, dotted leaders, tighter rows), "bilingual" (English label left, Arabic label right, numbers between).
Arabic wording alternates between two house styles (IFRS and Saudi SOCPA wording) so the label dictionary is exercised.
"""
from __future__ import annotations

import io
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
_argv = sys.argv
sys.argv = [_argv[0]]
sys.path.insert(0, str(HERE))
import make_fixtures as MF  # noqa: E402
sys.argv = _argv

SEED = None
NPAGES = 24
PREFIX = "h"
for _a in list(sys.argv[1:]):
    if _a.startswith("--seed="):
        SEED = int(_a[7:])
        sys.argv.remove(_a)
    elif _a.startswith("--n="):
        NPAGES = int(_a[4:])
        sys.argv.remove(_a)
    elif _a.startswith("--prefix="):
        PREFIX = _a[9:]
        sys.argv.remove(_a)
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / ("degraded" if SEED is None else "heldout")
OUT.mkdir(parents=True, exist_ok=True)
random.seed(5 if SEED is None else SEED)
np.random.seed(5 if SEED is None else SEED)

# a second wording for many Arabic lines (Saudi SOCPA and common alternatives)
ALT = {
    "Revenue": "المبيعات", "Cost of sales": "تكلفة الإيرادات", "Gross profit": "مجمل الربح",
    "Selling and administrative expenses": "مصاريف بيع وتسويق وإدارية وعمومية",
    "Depreciation and amortisation": "استهلاك وإطفاء", "Operating profit": "الدخل من العمليات الرئيسية",
    "Finance costs": "أعباء تمويلية", "Share of results of associates": "الحصة في نتائج شركات زميلة",
    "Profit before tax": "الدخل قبل الزكاة وضريبة الدخل", "Income tax expense": "الزكاة وضريبة الدخل",
    "Profit for the year": "صافي الدخل للسنة", "Earnings per share (SAR)": "ربح السهم الأساسي (ريال سعودي)",
    "Weighted average number of shares ('000)": "المتوسط المرجح لعدد الأسهم العادية (بالآلاف)",
    "Current assets": "الموجودات المتداولة", "Cash and cash equivalents": "النقد في الصندوق ولدى البنوك",
    "Trade receivables": "الذمم المدينة التجارية", "Inventories": "بضاعة",
    "Total current assets": "مجموع الموجودات المتداولة", "Non-current assets": "الموجودات غير المتداولة",
    "Property, plant and equipment": "ممتلكات ومصانع ومعدات", "Intangible assets": "موجودات غير ملموسة",
    "Total non-current assets": "مجموع الموجودات غير المتداولة", "Total assets": "مجموع الموجودات",
    "Liabilities": "المطلوبات", "Trade payables": "الذمم الدائنة التجارية",
    "Short-term borrowings": "الجزء المتداول من القروض", "Total current liabilities": "مجموع المطلوبات المتداولة",
    "Long-term borrowings": "قروض طويلة الأجل", "Total liabilities": "مجموع المطلوبات",
    "Equity": "حقوق المساهمين", "Share capital": "رأس المال", "Retained earnings": "أرباح مبقاة",
    "Total equity": "مجموع حقوق المساهمين", "Total liabilities and equity": "مجموع المطلوبات وحقوق المساهمين",
    "Operating activities": "التدفقات النقدية من الأنشطة التشغيلية", "Increase in trade receivables": "الزيادة في الذمم المدينة التجارية",
    "Increase in inventories": "الزيادة في البضاعة", "Increase in trade payables": "الزيادة في الذمم الدائنة التجارية",
    "Net cash from operating activities": "صافي النقد الناتج من الأنشطة التشغيلية",
    "Investing activities": "التدفقات النقدية من الأنشطة الاستثمارية",
    "Purchase of property, plant and equipment": "إضافات إلى ممتلكات ومصانع ومعدات",
    "Net cash used in investing activities": "صافي النقد المستخدم في الأنشطة الاستثمارية",
    "Financing activities": "التدفقات النقدية من الأنشطة التمويلية", "Repayment of borrowings": "المسدد من القروض",
    "Interest paid": "أعباء تمويلية مدفوعة", "Dividends paid": "أرباح موزعة مدفوعة",
    "Net cash used in financing activities": "صافي النقد المستخدم في الأنشطة التمويلية",
    "Net increase in cash": "صافي التغير في النقد وما في حكمه", "Cash at beginning of year": "النقد وما في حكمه في بداية السنة",
    "Cash at end of year": "النقد وما في حكمه في نهاية السنة",
}
NOTE_NO = {"Revenue": 5, "Cost of sales": 6, "Trade receivables": 8, "Inventories": 9, "Property, plant and equipment": 10,
           "Short-term borrowings": 14, "Long-term borrowings": 14, "Income tax expense": 12, "Share capital": 16}
TITLE_ALT = {"pl": "قائمة الدخل الشامل الموحدة", "bs": "قائمة المركز المالي الموحدة", "cf": "قائمة التدفقات النقدية الموحدة"}


def _font(path, size):
    return ImageFont.truetype(path, size)


def render(key: str, lang: str, layout: str, eastern: bool, alt: bool, W=1700, H=2200):
    title_en, title_ar, rows = MF.STMT[key]
    ar = lang in ("ar", "mix")
    f, fb = (MF.AMIRI, MF.AMIRIB) if lang == "ar" else (MF.LIB, MF.LIBB)
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    F, FB, FT = _font(f, 34), _font(fb, 34), _font(fb, 44)
    FA, FAB = (_font(MF.AMIRI, 28), _font(MF.AMIRIB, 28)) if lang == "mix" else (_font(MF.AMIRI, 34), _font(MF.AMIRIB, 34))
    FE, FEB = _font(MF.LIB, 32), _font(MF.LIBB, 32)
    kw = dict(direction="rtl", language="ar")
    num_ar = lang == "ar" and eastern
    y = 140
    if lang == "ar":
        d.text((W // 2, y), TITLE_ALT[key] if alt else title_ar, font=FT, fill=0, anchor="mm", **kw)
        d.text((W // 2, y + 60), "شركة النور الصناعية (شركة مساهمة سعودية)", font=F, fill=0, anchor="mm", **kw)
        d.text((W // 2, y + 110), "للسنة المنتهية في ٣١ ديسمبر ٢٠٢٤م" if eastern else "للسنة المنتهية في 31 ديسمبر 2024م",
               font=F, fill=0, anchor="mm", **kw)
    elif lang == "mix":
        d.text((W // 2, y), title_en, font=_font(MF.LIBB, 40), fill=0, anchor="mm")
        d.text((W // 2, y + 55), title_ar, font=_font(MF.AMIRIB, 40), fill=0, anchor="mm", **kw)
        d.text((W // 2 - 200, y + 112), "Al Noor Industrial Company", font=FE, fill=0, anchor="mm")
        d.text((W // 2 + 250, y + 110), "شركة النور الصناعية", font=_font(MF.AMIRI, 32), fill=0, anchor="mm", **kw)
    else:
        d.text((W // 2, y), title_en, font=FT, fill=0, anchor="mm")
        d.text((W // 2, y + 60), "Al Noor Industrial Company (a Saudi joint stock company)", font=F, fill=0, anchor="mm")
        d.text((W // 2, y + 110), "For the year ended 31 December 2024", font=F, fill=0, anchor="mm")
    # columns
    if lang == "ar":
        lab_x, note_x, c1, c2 = 1580, 1130, 880, 560
        if layout == "notes":
            c1, c2 = 860, 540
    elif lang == "mix":
        lab_x, note_x, c1, c2 = 1640, 1000, 1110, 850
    else:
        lab_x, note_x, c1, c2 = 130, 800, 1230, 1500
    y = 340
    y24, y23 = ("٢٠٢٤", "٢٠٢٣") if num_ar else ("2024", "2023")
    unit = "(بآلاف الريالات السعودية)" if ar else "(SAR '000)"
    if layout == "merged":
        mid = (c1 + c2) / 2 - (60 if lang == "ar" else -60 if lang == "en" else 0)
        txt = "للسنة المنتهية في ٣١ ديسمبر" if num_ar else ("للسنة المنتهية في 31 ديسمبر" if ar else "Year ended 31 December")
        d.text((mid, y), txt, font=FB if lang == "ar" else FEB if lang == "mix" else FB, fill=0, anchor="ma", **(kw if ar else {}))
        d.line((min(c1, c2) - 230, y + 50, max(c1, c2) + 20, y + 50), fill=0, width=2)
        y += 62
    hdr_font = FB if lang != "mix" else FEB
    d.text((c1, y), y24, font=hdr_font, fill=0, anchor="ra", **(kw if ar and lang == "ar" else {}))
    d.text((c2, y), y23, font=hdr_font, fill=0, anchor="ra", **(kw if ar and lang == "ar" else {}))
    if lang == "ar":
        d.text((lab_x, y), unit, font=FB, fill=0, anchor="ra", **kw)
        if layout == "notes":
            d.text((note_x, y), "إيضاح", font=FB, fill=0, anchor="ma", **kw)
    elif lang == "mix":
        d.text((130, y), "(SAR '000)", font=FEB, fill=0, anchor="la")
        d.text((lab_x, y), "(بآلاف الريالات)", font=FAB, fill=0, anchor="ra", **kw)
    else:
        d.text((lab_x, y), unit, font=FB, fill=0, anchor="la")
        if layout == "notes":
            d.text((note_x, y), "Note", font=FB, fill=0, anchor="ma")
    d.line((100, y + 55, W - 100, y + 55), fill=0, width=3)
    y += 85
    truth, ypos = [], {}
    pitch = 62 if (layout == "merged" or len(rows) > 15) else 76
    for kind, en, arl, a, b in rows:
        fnt_ar = FAB if kind in ("total", "head") else FA
        fnt_en = FEB if kind in ("total", "head") else FE
        lab_ar = ALT.get(en, arl) if alt else arl
        if lang == "ar":
            d.text((lab_x, y), lab_ar, font=fnt_ar, fill=0, anchor="ra", **kw)
            if layout == "merged" and kind == "line":      # dotted leaders to the first number
                d.text((c1 + 330, y + 6), "." * 30, font=F, fill=90, anchor="ra")
        elif lang == "mix":
            d.text((130, y), en, font=fnt_en, fill=0, anchor="la")
            d.text((lab_x, y), lab_ar, font=fnt_ar, fill=0, anchor="ra", **kw)
        else:
            d.text((lab_x, y), en, font=(FEB if kind in ("total", "head") else FE) if False else (FB if kind in ("total", "head") else F), fill=0, anchor="la")
        if layout == "notes" and en in NOTE_NO and lang != "mix":
            nn = str(NOTE_NO[en])
            nn = nn.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")) if num_ar else nn
            d.text((note_x, y), nn, font=F, fill=0, anchor="ma")
        if a is not None:
            nf = fnt_ar if lang == "ar" else (fnt_en if lang == "mix" else (FB if kind in ("total", "head") else F))
            d.text((c1, y), MF.fmt(a, ar, num_ar), font=nf, fill=0, anchor="ra", **(kw if num_ar else {}))
            d.text((c2, y), MF.fmt(b, ar, num_ar), font=nf, fill=0, anchor="ra", **(kw if num_ar else {}))
            lab = lab_ar if ar else en
            truth.append({"label": lab, "values": [a, b], "key": en})
            ypos[en] = y
        y += pitch
        if kind == "total":
            d.line((100, y - 8, W - 100, y - 8), fill=0, width=1)
    return im, truth, {"c1": c1, "c2": c2, "ypos": ypos, "pitch": pitch}


def stamp(im: Image.Image, cx: int, cy: int, signature: bool = False, ar: bool = True) -> Image.Image:
    base = im.convert("RGBA")
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    if signature:
        pts = [(cx - 160 + i * 14, cy + int(40 * np.sin(i / 1.7)) + (i % 3) * 6) for i in range(24)]
        od.line(pts, fill=(30, 30, 30, 230), width=5)
        od.line([(cx - 170, cy + 55), (cx + 190, cy - 30)], fill=(30, 30, 30, 230), width=4)
    else:
        od.ellipse((cx - 260, cy - 55, cx + 260, cy + 55), outline=(70, 70, 70, 215), width=8)
        txt = "مستلم  RECEIVED" if ar else "RECEIVED"
        od.text((cx, cy), txt if not ar else "RECEIVED", font=_font(MF.LIBB, 46), fill=(70, 70, 70, 205), anchor="mm")
    ov = ov.rotate(7, center=(cx, cy))
    return Image.alpha_composite(base, ov).convert("L")


def perspective(img: Image.Image, k: float = 0.035) -> Image.Image:
    import cv2        # only the phone-photo warp needs OpenCV, so the label dictionary loads without it
    a = np.asarray(img.convert("L"))
    h, w = a.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * k, h * k * 0.6], [w * (1 - k * 0.4), 0], [w * (1 - k * 0.9), h * (1 - k * 0.5)], [0, h * (1 - k * 0.2)]])
    M = cv2.getPerspectiveTransform(src, dst)
    return Image.fromarray(cv2.warpPerspective(a, M, (w, h), borderValue=200))


SPECS = [
    # name, statement, language, layout, eastern digits, alt wording, degradation, extras
    ("ar_notes_pl", "pl", "ar", "notes", True, False, dict(scale=0.65, angle=2.0, noise=12, blur=1.0, contrast=0.75, jpeg=40), {}),
    ("ar_notes_bs", "bs", "ar", "notes", True, False, dict(scale=0.65, angle=-2.5, noise=12, blur=1.1, contrast=0.75, jpeg=40), {}),
    ("ar_notes_cf", "cf", "ar", "notes", True, True, dict(scale=0.6, angle=1.5, noise=14, blur=1.2, contrast=0.7, jpeg=38), {}),
    ("ar_merged_pl", "pl", "ar", "merged", False, True, dict(scale=0.6, angle=-3.0, noise=10, blur=1.4, contrast=0.5, jpeg=35, light=0.72), {}),
    ("ar_merged_bs", "bs", "ar", "merged", False, True, dict(scale=0.6, angle=3.0, noise=10, blur=1.3, contrast=0.5, jpeg=35, light=0.72), {}),
    ("ar_merged_cf", "cf", "ar", "merged", False, False, dict(scale=0.55, angle=-1.0, noise=12, blur=1.4, contrast=0.55, jpeg=33, light=0.75), {}),
    ("ar_stamp_pl", "pl", "ar", "std", True, True, dict(scale=0.7, angle=3.5, noise=12, blur=1.0, contrast=0.8, jpeg=45), {"stamp": ("Revenue", 0)}),
    ("ar_sign_bs", "bs", "ar", "notes", True, False, dict(scale=0.7, angle=-3.5, noise=10, blur=1.0, contrast=0.8, jpeg=45), {"sign": ("Total current assets", 0)}),
    ("ar_photo_pl", "pl", "ar", "std", True, False, dict(scale=0.75, angle=1.0, noise=14, blur=1.3, contrast=0.7, jpeg=40, light=0.65), {"persp": 0.04}),
    ("ar_photo_cf", "cf", "ar", "std", True, True, dict(scale=0.75, angle=-1.0, noise=14, blur=1.3, contrast=0.7, jpeg=40, light=0.65), {"persp": 0.035}),
    ("mix_pl", "pl", "mix", "bilingual", False, False, dict(scale=0.6, angle=-2.0, noise=12, blur=1.2, contrast=0.7, jpeg=30), {}),
    ("mix_bs", "bs", "mix", "bilingual", False, True, dict(scale=0.6, angle=2.0, noise=12, blur=1.2, contrast=0.7, jpeg=30), {}),
    ("mix_cf", "cf", "mix", "bilingual", False, False, dict(scale=0.55, angle=3.0, noise=12, blur=1.3, contrast=0.65, jpeg=32), {}),
    ("en_notes_pl", "pl", "en", "notes", False, False, dict(scale=0.55, angle=3.0, noise=14, blur=1.3, contrast=0.6, jpeg=35), {}),
    ("en_notes_bs", "bs", "en", "notes", False, False, dict(scale=0.55, angle=-3.0, noise=14, blur=1.3, contrast=0.6, jpeg=35), {}),
    ("en_notes_cf", "cf", "en", "notes", False, False, dict(scale=0.55, angle=2.0, noise=14, blur=1.3, contrast=0.6, jpeg=35), {}),
    ("en_stamp_pl", "pl", "en", "merged", False, False, dict(scale=0.65, angle=-1.5, noise=12, blur=1.1, contrast=0.55, jpeg=38, light=0.7), {"stamp": ("Revenue", 0)}),
    ("en_photo_bs", "bs", "en", "std", False, False, dict(scale=0.7, angle=1.5, noise=14, blur=1.2, contrast=0.65, jpeg=40, light=0.65), {"persp": 0.04}),
]


def random_specs(n: int = None) -> list:
    n = NPAGES if n is None else n
    """The held-out set: the same kinds of page as SPECS, but layout, wording, digits and every degradation drawn at random."""
    rows_of = {k: [r for r in MF.STMT[k][2] if r[3] is not None] for k in ("pl", "bs", "cf")}
    out = []
    for i in range(n):
        key = ("pl", "bs", "cf")[i % 3]
        lang = random.choice(["ar", "ar", "ar", "mix", "en"])
        layout = "bilingual" if lang == "mix" else random.choice(["std", "notes", "merged"])
        east = lang == "ar" and random.random() < 0.6
        deg = dict(scale=round(random.uniform(0.5, 0.78), 2), angle=round(random.uniform(-4, 4), 1), noise=round(random.uniform(8, 16), 1),
                   blur=round(random.uniform(0.9, 1.5), 2), contrast=round(random.uniform(0.45, 0.85), 2), jpeg=random.randint(30, 50),
                   light=round(random.uniform(0.62, 0.95), 2))
        extra = {}
        r = random.random()
        if r < 0.3:
            extra["stamp"] = (random.choice(rows_of[key])[1], random.randint(0, 1))
        elif r < 0.45:
            extra["sign"] = (random.choice(rows_of[key])[1], random.randint(0, 1))
        if random.random() < 0.25:
            extra["persp"] = round(random.uniform(0.03, 0.05), 3)
        out.append((f"{PREFIX}{i:02d}_{lang}_{layout}_{key}", key, lang, layout, east, random.random() < 0.5, deg, extra))
    return out


def main():
    specs = SPECS if SEED is None else random_specs()
    truth = {"company": "Al Noor Industrial Company", "unit": "SAR thousands", "columns": [2024, 2023], "fixtures": {}}
    for name, key, lang, layout, east, alt, deg, extra in specs:
        im, tr, geo = render(key, lang, layout, east, alt)
        ar = lang != "en"
        cover = None
        for kind, (en, col) in (("stamp", extra.get("stamp", (None, 0))), ("sign", extra.get("sign", (None, 0)))):
            if en:
                x = geo["c1"] - 120 if col == 0 else geo["c2"] - 120
                im = stamp(im, x, geo["ypos"][en] + 20, signature=(kind == "sign"), ar=ar)
                cover = en
        s = MF.scan(im, **{k: v for k, v in deg.items()})
        if "persp" in extra:
            s = perspective(s, extra["persp"])
        s.save(OUT / f"{name}.jpg", "JPEG", quality=deg["jpeg"])
        truth["fixtures"][f"{name}.jpg"] = {
            "stmt": key, "lang": "ar" if lang == "ar" else ("mix" if lang == "mix" else "en"), "layout": layout,
            "digits": "eastern" if (lang == "ar" and east) else "western", "alt_wording": alt, "rows": tr,
            "degradation": {**deg, **{k: v for k, v in extra.items() if k == "persp"}}, "covered_row": cover,
            "dpi": int(200 * deg["scale"])}
    (OUT / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in sorted(OUT.iterdir()):
        print(f"{p.name:24s} {p.stat().st_size // 1024:5d} KB")


if __name__ == "__main__":
    main()
