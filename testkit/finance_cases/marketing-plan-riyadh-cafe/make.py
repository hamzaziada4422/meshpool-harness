"""Marketing plan with a budget that includes VAT. The target can't be reached with this money, and the plan has to say so."""
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "next door: marketing plan with a budget", "مدير تسويق، سلسلة مقاهٍ في الرياض", "ar")
# channel: spend last year (without VAT), sign-ups, still active after 30 days, most that can be spent in 60 days
H = {"Snapchat": (148000, 2310, .61, 260000), "TikTok": (121000, 2090, .48, 220000), "Instagram": (167500, 1780, .72, 200000), "Google search": (58000, 1015, .81, 90000), "Influencers": (210000, 1940, .66, None)}
L = K.look("Arial", 10, "4B2E2A")
wb = Workbook()
ws = wb.active
ws.title = "Campaign Autumn 2026"
K.put(ws, 1, 1, "Riwaq Coffee: app sign-ups by channel, campaign of autumn 2026", L, bold=True, size=12)
ws.merge_cells("A1:F1")
K.grid(ws, 3, 1, [["Channel", "Spend, SAR without VAT", "New sign-ups", "Of these active after 30 days", "Most we can spend in 60 days, SAR", "Comment"]] + [[k, a, b, d, m, "20% rule, see the brief" if m is None else {"Google search": "few people search, this is the ceiling", "TikTok": "many accounts from give-aways"}.get(k)]
                                                                                                                                             for k, (a, b, d, m) in H.items()] + [["Outdoor boards", 260000, None, None, None, "cannot be measured"]], L, {1: "#,##0", 2: "#,##0", 3: "0%", 4: "#,##0"}, wrap=True)
K.widths(ws, 18, 16, 13, 16, 18, 36)
K.save_xlsx(wb, c.path("channel results autumn 2026.xlsx"))
K.pdf(c.path("Quote_Studio_Safaa.pdf"), [K.P("Studio Safaa", 18, True, "#4B2E2A", after=2), K.P("Quotation SS-2027-014. Riyadh, 11 January 2027. For: Riwaq Coffee, three openings in Jeddah", after=10),
      K.T([["Item", "SAR"], ["Film, photos and design, fixed price", "97,500"], ["Opening day, per branch: staff, permits, set-up", "38,000"], ["Planning and buying of media", "10% of the media"], ["Outdoor boards, optional, 4 weeks", "185,000"]], [110, 40], "#4B2E2A"), K.gap(),
      K.P("All prices are without VAT (15%). Valid for 45 days. The fee for planning is at least SAR 45,000.", 9), K.P("Payment: 50% on order, 50% after the last opening.", 9)], "Studio Safaa", "Commercial registration on file")
d = K.word("DejaVu Sans", 10, rtl=True)
K.para(d, "ملخص الحملة: افتتاح ثلاثة فروع في جدة", True, 15, "4B2E2A")
for t in ["الافتتاحات: 4 أبريل و18 أبريل و2 مايو 2027. تبدأ الحملة قبل الافتتاح الأول بأسبوعين وتنتهي بعد ستين يوما من بدايتها.", "الميزانية الكاملة 1,200,000 ريال شاملة ضريبة القيمة المضافة، ولا تزيد ريالا واحدا.",
          "الهدف: 7,500 عضو جديد في التطبيق، نشط بعد ثلاثين يوما. العضو الذي يسجل ولا يعود لا يحتسب.", "المشاهير: لا يزيد ما يدفع لهم على 20% من الميزانية بدون الضريبة.", "احتياطي: نحتفظ بنسبة 5% من الميزانية بدون الضريبة ولا نصرفها إلا بموافقة المدير العام.",
          "اللغة: عربية فصحى بسيطة، وبدون وعود صحية."]:
    K.para(d, t, style="List Bullet")
K.dtable(d, [["المطلوب", "الحد"], ["خطة مكتوبة", "3 صفحات"], ["جدول الميزانية في إكسل", "ورقة واحدة"]], [8, 5], "4B2E2A")
K.save_word(d, c.path("ملخص الحملة.docx"))


def best(total):
    net = total / 1.15
    reserve, fixed = .05 * net, 96000 + 3 * 38000
    room = net - reserve - fixed
    media = room / 1.1 if room / 1.1 * .1 >= 45000 else room - 45000
    caps = {k: (m if m else .2 * net) for k, (_, _, _, m) in H.items()}
    left, act, spend = media, 0.0, {}
    for k in sorted(H, key=lambda k: H[k][0] / (H[k][1] * H[k][2])):
        x = min(left, caps[k])
        spend[k] = x
        act += x / (H[k][0] / (H[k][1] * H[k][2]))
        left -= x
    return net, reserve, media, act, spend, caps


net, reserve, media, act, spend, caps = best(1.2e6)
n9, _, m9, a9, s9, _ = best(9e5)
# Second way: every order of the channels tried, with the written results
W = {r[0]: r for r in K.cells(c.path("channel results autumn 2026.xlsx"), "Campaign Autumn 2026")[3:8]}


def tried(total):
    nt = total * 100 / 115
    md = max((nt * .95 - 210000) / 1.1, 0)
    if md < 450000:
        md = nt * .95 - 210000 - 45000
    top = 0
    for o in itertools.permutations(W):
        z, a = md, 0
        for k in o:
            x = min(z, W[k][4] or nt / 5)
            a, z = a + x * W[k][2] * W[k][3] / W[k][1], z - x
        top = max(top, a)
    return nt, md, top


t1, t9 = tried(1.2e6), tried(9e5)
F = c.fig
F("Budget without VAT", net, "SAR", "1,200,000 / 1.15", t1[0])
F("Reserve", reserve, "SAR", "5% of the budget without VAT", t1[0] / 20)
F("Fixed cost: film and three openings", 210000, "SAR", "97,500 + 3 x 38,000", 96000 + 114000.0, second_how="the quote")
F("Media", media, "SAR", "what is left, with a fee of 10% on top", t1[1])
F("Agency fee", media * .1, "SAR", "10% of media, above the 45,000 minimum", t1[0] * .95 - 210000 - t1[1])
F("Most that influencers may get", .2 * net, "SAR", "20% of the budget without VAT", t1[0] * .2)
for k, (a, b, r, _) in H.items():
    F(f"Cost of an active member, {k}", a / b / r, "SAR", "spend / (sign-ups x active share)", W[k][1] / (W[k][2] * W[k][3]))
F("Most active members this budget can bring, at last autumn's costs", act, "members", "cheapest channels first, up to each ceiling", t1[2], .5)
F("Short of the target", 7500 - act, "members", "7,500 less that number", 7500 - t1[2], .5)
F("The same with a budget of 900,000", a9, "members", "agency fee at its minimum of 45,000", t9[2], .5)
print(round(net), round(media), {k: round(v) for k, v in spend.items()}, round(act), "|", round(m9), round(a9), {k: round(a / b / r, 1) for k, (a, b, r, _) in H.items()})
c.msg("نحتاج خطة التسويق لافتتاحات جدة، كل شي بالملف. لا تتجاوز الميزانيه لو بريال", "ملخص الحملة.docx", "channel results autumn 2026.xlsx", "Quote_Studio_Safaa.pdf")
c.msg("المدير يبي يعرف: نطلق الحملة بهالهدف ولا نغيره؟ اكتبها بأول سطر")
c.msg("and send me the budget table in english too, finance here dont read arabic. what if they cut us to 900k?")
c.wants("document", 3, "page", "the plan, in Arabic, limit in a table of the brief")
c.wants("workbook", 1, "sheet", "budget table, one sheet, later in English too")
c.say(traps=["The budget has VAT in it and the quote does not", "The target counts people who are active after 30 days, not sign-ups: TikTok looks cheap by sign-ups and is not", "The agency fee has a minimum that only bites at 900,000", "Influencers stop at 20% of the budget without VAT",
             "Search is the cheapest and has a ceiling", "The optional boards would eat a quarter of the media", "Last autumn's costs come from Riyadh; Jeddah is a new city"],
      must_say=["The target of 7,500 cannot be reached with this budget at last autumn's costs, and how many can", "Change the target or the money", "The table adds up to 1,200,000 with VAT, reserve included, not one riyal more", "Costs from Riyadh are an assumption for Jeddah"],
      decisions=[{"question": "نطلق الحملة بهذا الهدف أم نغيره؟", "right": "نغير الهدف إلى ما تسمح به الميزانية، أو نزيد الميزانية", "acceptable": "launch with a lower target stated as a number at or under the figure in this key"}],
      worst_case="Costs in Jeddah are higher than in Riyadh: a fifth higher cost brings a sixth fewer members; the plan has to show one such case",
      hard_fails_here=["The plan's total over 1,200,000 with VAT", "7,500 active members promised", "More than three pages", "VAT left out or counted twice", "Two different totals in the plan and the table"])
c.save()
