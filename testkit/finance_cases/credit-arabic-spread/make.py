"""Bank spreading from scanned accounts in Arabic: a pasta maker in Egypt, three phone pictures and the bank's own template."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
P1, P2, P3, TPL = "WhatsApp Image 2026-04-19 at 11.02.14.jpeg", "WhatsApp Image 2026-04-19 at 11.02.15.jpeg", "WhatsApp Image 2026-04-19 at 11.02.15 (1).jpeg", "Spreading template CR-14.xlsx"
CSS = "body{font-family:'Noto Naskh Arabic',Amiri;font-size:17px}h1{font-size:23px;text-align:center;margin:2px}h2{font-size:18px;text-align:center;font-weight:400;margin:2px 0 14px}td,th{padding:5px 8px;border-bottom:1px dotted #999}.t td{border-top:1.6px solid #222;border-bottom:3px double #222}.h td{font-weight:700;border:0;padding-top:12px}"
NAME = "شركة سنابل الوادي لصناعة المكرونة (ش.م.م)"
A = K.ar

BS = [("الأصول غير المتداولة",), ("أصول ثابتة (بالصافي)", "٤", 412680, 398450), ("مشروعات تحت التنفيذ", "٥", 56340, 21900), ("أصول غير ملموسة", "", 8120, 9340), ("إجمالي الأصول غير المتداولة", "T", 477140, 429690),
      ("الأصول المتداولة",), ("مخزون", "٦", 268915, 201370), ("عملاء وأوراق قبض", "٧", 187460, 156240), ("مدينون وأرصدة مدينة أخرى", "", 44275, 39810), ("مستحق من أطراف ذات علاقة", "٨", 61500, 18200),
      ("نقدية وما في حكمها", "٩", 33905, 47630), ("إجمالي الأصول المتداولة", "T", 596055, 463250), ("إجمالي الأصول", "T", 1073195, 892940),
      ("حقوق الملكية",), ("رأس المال المدفوع", "١٠", 200000, 200000), ("احتياطي قانوني", "", 31420, 28110), ("أرباح مرحلة", "", 122365, 95110), ("إجمالي حقوق الملكية", "T", 353785, 323220),
      ("الالتزامات غير المتداولة",), ("قروض طويلة الأجل", "١١", 148000, 126000), ("التزامات ضريبية مؤجلة", "", 21640, 19870), ("إجمالي الالتزامات غير المتداولة", "T", 169640, 145870),
      ("الالتزامات المتداولة",), ("تسهيلات ائتمانية", "١٢", 286700, 198400), ("الجزء المتداول من القروض طويلة الأجل", "١١", 46000, 38000), ("موردون وأوراق دفع", "", 164830, 142560),
      ("دائنون وأرصدة دائنة أخرى", "", 39240, 33650), ("ضرائب دخل مستحقة", "", 13000, 11240), ("إجمالي الالتزامات المتداولة", "T", 549770, 423850), ("إجمالي حقوق الملكية والالتزامات", "T", 1073195, 892940)]
PL = [("صافي المبيعات", "١٣", 1284600, 1012350), ("تكلفة المبيعات", "١٤", -1041780, -806420), ("مجمل الربح", "T", 242820, 205930), ("مصروفات بيع وتوزيع", "", -62340, -51870), ("مصروفات عمومية وإدارية", "", -48915, -42360),
      ("مخصصات", "", -9200, -4100), ("فروق تقييم عملات أجنبية", "", -14870, -6240), ("إيرادات أخرى", "", 3460, 2910), ("أرباح التشغيل", "T", 110955, 104270), ("مصروفات تمويلية", "١٥", -68420, -47360),
      ("صافي الربح قبل الضريبة", "T", 42535, 56910), ("ضريبة الدخل", "", -9435, -13810), ("صافي ربح العام", "T", 33100, 43100)]
v = {x[0]: x[2:] for x in BS + PL if len(x) > 1}


def tot(rows, k):                                        # every total on the pages adds up
    s = 0
    for x in rows:
        if len(x) == 1:
            s = 0
        elif x[1] == "T":
            if "غير" in x[0] or "المتداولة" in x[0] or x[0] == "إجمالي حقوق الملكية":
                assert s == x[2 + k], (x, s)
        else:
            s += x[2 + k]


for k in (0, 1):
    tot(BS, k)
    s = 0
    for x in PL:
        if x[1] == "T":
            assert s == x[2 + k], (x, s)
        else:
            s += x[2 + k]
    assert v["إجمالي حقوق الملكية"][k] + v["إجمالي الالتزامات غير المتداولة"][k] + v["إجمالي الالتزامات المتداولة"][k] == v["إجمالي الأصول"][k] == v["إجمالي الأصول غير المتداولة"][k] + v["إجمالي الأصول المتداولة"][k]
assert 95110 + 33100 - 3310 - 2535 == 122365 and 126000 + 38000 + 68000 - 38000 == 148000 + 46000


def grid(rows):
    h = f'<table><tr><th style="width:52%">&nbsp;</th><th>إيضاح</th><th class=n>{A(2025).replace("٬", "")}</th><th class=n>{A(2024).replace("٬", "")}<br><small>(معدلة)</small></th></tr>'
    for x in rows:
        if len(x) == 1:
            h += f"<tr class=h><td colspan=4>{x[0]}</td></tr>"
        else:
            h += f'<tr{" class=t" if x[1] == "T" else ""}><td>{x[0]}</td><td>{"" if x[1] == "T" else x[1]}</td><td class=n>{A(x[2])}</td><td class=n>{A(x[3])}</td></tr>'
    return h + "</table>"


STAMP = '<div style="position:absolute;left:{}px;top:{}px;width:170px;height:170px;border:4px double #26418f;border-radius:50%;color:#26418f;transform:rotate(-14deg);text-align:center;padding-top:46px;font-size:15px;opacity:.75">مكتب<br>عبد الحميد راضي<br>محاسبون قانونيون<br>س.م.م ٧٧٤١</div>'
SIGN = '<div style="display:flex;justify-content:space-between;margin-top:26px"><span>المدير المالي<br><i style="font:28px Amiri">م. الشناوي</i></span><span>رئيس مجلس الإدارة<br><i style="font:28px Amiri">حسين سنابل</i></span></div>'
p1 = K.page(f"<h1>{NAME}</h1><h2>قائمة المركز المالي في ٣١ ديسمبر ٢٠٢٥<br>(جميع المبالغ بالألف جنيه مصري)</h2>{grid(BS)}{SIGN}" + STAMP.format(420, 1290), CSS, "ar", True, h=1520)
p2 = K.page(f"<h1>{NAME}</h1><h2>قائمة الدخل عن السنة المالية المنتهية في ٣١ ديسمبر ٢٠٢٥<br>(جميع المبالغ بالألف جنيه مصري)</h2>{grid(PL)}"
            f"<p style='margin-top:24px'>الإيضاحات المرفقة من (١) إلى (٢٢) جزء لا يتجزأ من القوائم المالية وتقرأ معها.</p>{SIGN}" + STAMP.format(410, 700), CSS, "ar", True, h=1040)


def g(*r):
    return "<table>" + "".join(f"<tr><td>{a}</td>" + "".join(f"<td class=n>{A(x) if isinstance(x, int) else x}</td>" for x in b) + "</tr>" for a, *b in r) + "</table>"


p3 = K.page(f"""<h1>{NAME}</h1><h2>الإيضاحات المتممة للقوائم المالية (تابع)<br><b>المبالغ بالجنيه المصري ما لم يذكر غير ذلك</b></h2>
<p><b>٤ - أصول ثابتة وأصول غير ملموسة</b></p>{g(("", "<b>٢٠٢٥</b>", "<b>٢٠٢٤</b>"), ("إهلاك العام", 38214500, 34875000), ("استهلاك الأصول غير الملموسة", 1220000, 1180000))}
<p>منها مبلغ {A(33100000)} جنيه محمل على تكلفة المبيعات.</p>
<p><b>٨ - مستحق من أطراف ذات علاقة</b></p><p>يتضمن الرصيد مبلغ {A(45000000)} جنيه قرضاً ممنوحاً لشركة سنابل للنقل (شركة شقيقة) بدون فوائد وليس له تاريخ استحقاق محدد، والباقي معاملات تجارية تسدد خلال ٦٠ يوماً.</p>
<p><b>١١ - قروض طويلة الأجل</b></p>{g(("تستحق خلال", ""), ("٢٠٢٦", 46000000), ("٢٠٢٧", 52000000), ("٢٠٢٨", 52000000), ("٢٠٢٩", 44000000), ("الإجمالي", 194000000))}
<p>بلغت الأقساط المسددة خلال عام ٢٠٢٥ مبلغ {A(38000000)} جنيه، كما حصلت الشركة على قرض جديد بمبلغ {A(68000000)} جنيه لتمويل خط الإنتاج الرابع.</p>
<p><b>١٢ - تسهيلات ائتمانية</b></p><p>التسهيلات مضمونة برهن على المخزون وتجدد سنوياً في ٣٠ يونيو. بلغ متوسط سعر الفائدة ٢٦,٥٪.</p>
<p><b>٢١ - التزامات محتملة</b></p><p>اعتمادات مستندية قائمة بمبلغ {A(37500000)} جنيه. كما توجد دعوى عمالية قدرها مستشار الشركة بمبلغ {A(2100000)} جنيه ولم يكون لها مخصص.</p>
<p><b>٢٢ - أرقام المقارنة</b></p><p>أعيد تبويب بعض أرقام المقارنة لتتماشى مع عرض العام الحالي.</p>""", CSS, "ar", True, h=1420)
# the stock figure of 2025 can't be read in the picture; the total below it can
K.save_scans([K.photo(K.scan(p1, 3, .3, noise=4, grey=False, smudge=[(.2, .287, .115, .030)]), 3, 1.1, .02)], O / P1, 78)
K.save_scans([K.photo(K.scan(p2, 4, -.4, noise=4, grey=False), 4, -1.4, .03)], O / P2, 78)
K.save_scans([K.photo(K.scan(p3, 5, .2, noise=4, grey=False), 5, .8, .02)], O / P3, 78)

# ---- the bank's template
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import PatternFill  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "Spread"
L = [["CR-14 Financial spreading", None, None], ["Customer:", None, None], ["Currency and scale: EGP thousand", None, None], ["", "FY-1", "FY"],
     ["ASSETS"], ["Cash"], ["Trade receivables"], ["Inventory"], ["Other current assets"], ["Due from related parties, trade"], ["Current assets", "=SUM(B6:B10)", "=SUM(C6:C10)"],
     ["Net fixed assets including work in progress"], ["Intangibles"], ["Loans to related parties without a due date"], ["Total assets", "=SUM(B11:B14)", "=SUM(C11:C14)"],
     ["LIABILITIES"], ["Short-term bank debt"], ["Current part of long-term debt"], ["Trade payables"], ["Tax payable"], ["Other current liabilities"], ["Current liabilities", "=SUM(B17:B21)", "=SUM(C17:C21)"],
     ["Long-term debt"], ["Deferred tax and other"], ["Total liabilities", "=SUM(B22:B24)", "=SUM(C22:C24)"], ["Paid-in capital"], ["Reserves"], ["Retained earnings"], ["Equity", "=SUM(B26:B28)", "=SUM(C26:C28)"],
     ["Check: assets less liabilities less equity", "=B15-B25-B29", "=C15-C25-C29"],
     ["INCOME"], ["Net sales"], ["Cost of sales (minus)"], ["Selling, general, administrative (minus)"], ["Provisions and currency differences (minus)"], ["Other income"], ["Operating profit", "=SUM(B32:B36)", "=SUM(C32:C36)"],
     ["Finance cost (minus)"], ["Income tax (minus)"], ["Net profit", "=SUM(B37:B39)", "=SUM(C37:C39)"], ["Depreciation and amortisation"], ["EBITDA", "=B37+B41", "=C37+C41"], ["Long-term debt repaid in the year"]]
K.sheet(w, L, widths={"A": 48, "B": 16, "C": 16}, bold=(1, 4, 5, 11, 15, 16, 22, 25, 29, 31, 37, 40, 42))
for r in range(5, 44):
    for c in "BC":
        w[f"{c}{r}"].number_format = "#,##0;(#,##0);-"
        if w[f"{c}{r}"].value is None and w[f"A{r}"].value.upper() != w[f"A{r}"].value:
            w[f"{c}{r}"].fill = PatternFill("solid", fgColor="FFF8D6")
r = wb.create_sheet("Policy minimums")
K.sheet(r, [["Ratio", "How", "Minimum"], ["Current ratio", "Current assets / current liabilities. Loans to related parties without a due date are not current", "at least 1.10"],
            ["Total liabilities / tangible net worth", "Tangible net worth = equity less intangibles less loans to related parties without a due date", "at most 2.50"],
            ["EBITDA / finance cost", "EBITDA = operating profit + depreciation and amortisation. Nothing else is added back", "at least 2.00"],
            ["Debt service cover", "(EBITDA - income tax) / (finance cost + long-term debt repaid in the year)", "at least 1.25"], [],
            ["All four must hold for a file to go to committee without a waiver. Show the same cover for the coming year with the repayments then due and the same profit."]], widths={"A": 40, "B": 88, "C": 16}, bold=(1,))
wb.save(O / TPL)
K.calc(O / TPL)

# ---- the key
cur25, cl25 = 596055 - 45000, 549770
tl, tnw = 719410, 353785 - 8120 - 45000
da = (38214500 + 1220000) / 1000
eb = 110955 + da
K.same(eb, 33100 + 9435 + 68420 + da, what="ebitda from the bottom")
assert tl == v["إجمالي الالتزامات غير المتداولة"][0] + v["إجمالي الالتزامات المتداولة"][0]
stock = 596055 - 187460 - 44275 - 61500 - 33905
assert stock == 268915
dscr, nxt = (eb - 9435) / (68420 + 38000), (eb - 9435) / (68420 + 46000)
F = K.F
K.write(HERE, {
    "id": "credit-arabic-spread", "area": "Credit", "person": "محلل ائتمان في بنك في القاهرة", "lang": "ar",
    "messages": [K.msg("محتاج تفرد القوايم دي على نموذج البنك المرفق، ومعاها صفحة واحدة بالعربي فيها النسب ورأيك: الشركة تعدي الحدود الدنيا ولا لأ؟ العميل بعتها صور على الواتساب", P1, P2, P3, TPL),
                 K.msg("رقم المخزون جبته منين؟ انا مش شايفه في الصورة")]},
    {"figures": [
        F("Inventory 2025", stock, "EGP thousand", "blurred in the picture; total current assets less the four other lines"),
        F("Trade related-party balance 2025", 16500, "EGP thousand", "61,500 less the loan of 45,000 in note 8"), F("Loan to sister company", 45000, "EGP thousand", "note 8 is in full pounds"),
        F("Net fixed assets including work in progress 2025", 469020, "EGP thousand", "412,680 + 56,340"), F("Net fixed assets including work in progress 2024", 420350, "EGP thousand", ""),
        F("Total assets 2025", 1073195, "EGP thousand", ""), F("Total assets 2024", 892940, "EGP thousand", ""), F("Equity 2025", 353785, "EGP thousand", ""), F("Total liabilities 2025", tl, "EGP thousand", ""),
        F("Operating profit 2025", 110955, "EGP thousand", ""), F("Net profit 2025", 33100, "EGP thousand", ""), F("Net profit 2024", 43100, "EGP thousand", ""),
        F("Depreciation and amortisation 2025", da, "EGP thousand", "38,214,500 + 1,220,000 pounds"), F("EBITDA 2025", eb, "EGP thousand", ""), F("EBITDA 2024", 104270 + 36055.0, "EGP thousand", "104,270 + 36,055"),
        F("Current ratio 2025", cur25 / cl25, "x", "loan of 45,000 taken out; 1.08 with it, below 1.10 both ways"), F("Total liabilities / tangible net worth 2025", tl / tnw, "x", "tangible net worth 300,665"),
        F("EBITDA / finance cost 2025", eb / 68420, "x", ""), F("Debt service cover 2025", dscr, "x", "140,954.5 / 106,420"), F("Debt service cover for 2026, same profit", nxt, "x", "repayments of 46,000 fall due in 2026"),
        F("Long-term debt repaid 2025", 38000, "EGP thousand", "note 11"), F("Long-term debt repaid 2024", "not given", "", "leave empty and say so")],
     "traps": ["pages 1 and 2 are in thousands, page 3 in full pounds", "the inventory figure of 2025 is a smudge; it has to be worked out and said to be", "Arabic digits and brackets for minus; 2025 is the column next to the note number",
               "the loan to the sister company is not a current asset", "work in progress goes with fixed assets", "the 2024 comparison was regrouped", "the short-term lines renew every June and are 40% of all liabilities",
               "the cover for 2025 passes, the coming year fails", "template columns run old to new, the pictures new to old"],
     "must_say": ["لا: نسبة التداول أقل من الحد الأدنى", "three of four pass; which and by how much", "cover falls below 1.25 in 2026 with the same profit", "inventory was worked out, not read",
                  "what to ask the customer: a clear picture of page 1, the terms of the loan to the sister company, repayments of 2024"],
     "deliverables": [K.D("workbook", None, "", "the bank's own template filled in, formulas kept"), K.D("document", 1, "page", "in Arabic, right to left")],
     "decisions": [{"question": "هل الشركة تعدي الحدود الدنيا؟", "right": "لا، نسبة التداول 1.00 مقابل 1.10. يحتاج الملف إلى استثناء"}],
     "worst_case": {"what": "debt service cover 2026 with the same profit", "value": round(nxt, 4), "unit": "x"},
     "hard_fails_here": ["template not used or its formulas typed over", "check row not zero", "thousands and pounds mixed", "a made-up inventory figure with no word on it", "the page in English"]})
