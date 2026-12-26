"""Three invented memos as a good writer would hand them in, on the matters of decision_briefs.py. Used by test_decision_memos.py and for
the pictures in docs/plan/finance/pages."""
import json

import decision_briefs as B


def block(*exs) -> str:
    return "```exhibits\n" + json.dumps(list(exs), ensure_ascii=False, indent=1) + "\n```"


def _ex(brief, page, k, **kw):
    return dict(brief["pages"][page]["exhibits"][k], **kw)


_LOSS = _ex(B.LENDING, 0, 2, head="We lose only if the tenant leaves", source="Talmere model, sheets Coverage and Losses")
_LOSS["rows"] = [dict(r) for r in _LOSS["rows"]]
_LOSS["rows"][3]["label"] = "Forced sale"

LENDING = {"title": "Talmere Cold Storage: a €40 million loan", "file": "talmere_memo.docx", "limit": 2, "decisions": [
    dict(B.LENDING["decisions"][0], first=["Talmere signs a €4.0 million reserve, paid in by the end of 2029"]), B.LENDING["decisions"][1]],
    "ask": "A credit committee memo on the Talmere loan, 2 pages at most: do we lend, and at what price.",
    "md": f"""Credit committee, 10 December 2026. From: real estate lending.

## Two decisions for Thursday

| Decision | We recommend | Why | Worst case |
|---|---|---|---|
| Do we lend to Talmere? | Approve €40 million, senior and secured | Rents cover the debt until 2030; a forced sale at its lowest valuation still repays the loan | A loss of €7.5 million: the largest tenant leaves in 2030 and we sell in a hurry |
| At what price? | 4.25% over Euribor and a 1.50% fee | It earns 12.1% on capital against our hurdle of 10.0% | A 4.1% return if the largest tenant leaves |

## The rents carry the loan, except in 2030

Talmere owns six cold stores, all let, that pay €11.9 million of rent a year. That covers interest and repayments 1.42 times in 2027 and 1.31 times in 2029. In 2030 the largest lease ends. We assume three empty months before the store is let again, and cover falls to 1.08 times, under the covenant of 1.20 times. A reserve of €4.0 million, paid in before then, closes that gap.

{block(_ex(B.LENDING, 0, 0, head="Cash covers the debt until 2030", unit="Cash available over debt service", source=""), _LOSS)}

## We lose money only if the largest tenant leaves

The lowest valuation is a forced sale at €44 million to €52 million, above our €40 million today. The loss of €7.5 million, 19% of the loan, needs two things at once: the largest tenant leaves in 2030, and we sell the empty store within six months. If the tenant leaves and we have time to let the store again, we lose €1.8 million. If all rents fall by 20%, we lose nothing.

## The price clears our hurdle in three cases of four

At a margin of 4.25% and a fee of 1.50% (€0.6 million) the loan returns 12.1% on capital, and 10.6% if rents fall by 20%. Repaid in year 2 it still returns 10.2%, because the fee is paid at closing. The return is under the hurdle only when the largest tenant leaves.

{block(_ex(B.LENDING, 1, 1, head="Three cases of four clear our hurdle", source=""), _ex(B.LENDING, 0, 1, source="Talmere model, sheet Return; Hartwell valuation report, November 2026"))}

There is room in the fee, not in the margin. We can go down to a fee of 1.00% if the margin holds. Below 4.00%, an early repayment takes the return under the hurdle.

## Four conditions protect the loan

| Condition | Who | By |
|---|---|---|
| Talmere signs a €4.0 million reserve, paid in by the end of 2029 | Legal | 20 January 2027 |
| The largest tenant confirms in writing whether it will renew | Talmere | 15 January 2027 |
| First-ranking security over all six stores and the rent account | Legal | 29 January 2027 |
| Cover under 1.20 times stops payments to the owner | Legal | In the loan agreement |

## We can close on 29 January

We offer €40.0 million for 5 years, repaid at €2.0 million a year, and never more than 70% of the stores' value. If the committee approves on Thursday, the term sheet goes out on 11 December and we close on 29 January 2027.

Source: Talmere model of 3 December 2026; rent roll of 30 November 2026.
"""}

_GAP = _ex(B.BUDGET, 0, 0, source="")
BUDGET = {"title": "Budget review: the full-year forecast goes down to €41.5 million", "file": "budget_memo.docx", "limit": 1, "decisions": B.BUDGET["decisions"],
          "ask": "A one-page memo for the board on the budget review.",
          "md": f"""Board, 18 November 2026. From: finance.

## What we ask the board to decide

| Decision | We recommend | Why | Worst case |
|---|---|---|---|
| Do we change the full-year forecast? | Lower it to €41.5 million, and fix freight first | Freight is €4.6 million of the €6.5 million gap to the budget of €48.0 million | €39.4 million if the new carrier starts in April instead of January |

## Freight and lost volume took more than price gave back

The gap opened in July, when the freight rate changed. Price added €2.4 million. Volume took €3.1 million and wages €1.9 million, while overheads saved €0.7 million.

{block(_GAP)}

## Three steps win back €3.8 million a year from 2027

| Step | Worth, € million | Who | By |
|---|---|---|---|
| Move 60% of loads to the new carrier | 2.6 | Operations | 31 January |
| Pass the fuel charge to customers | 0.8 | Sales | 1 March |
| Hold 14 open posts | 0.4 | HR | Now |

## The bank covenant holds even in the worst case

Debt would stand at 2.9 times profit, against a limit of 3.5 times. The new carrier wants a contract of two years at €11.2 million a year, with a 90-day exit. No new hires outside safety roles until June.

Source: management accounts to October 2026; forecast workbook, sheet Bridge.
"""}

_RETURN = _ex(B.ARABIC, 0, 2, source="نموذج الواحة، ورقتا التغطية والعائد")
_RETURN["rows"] = [dict(r, label="إيجار أقل 10%") if "10%" in r["label"] else r for r in _RETURN["rows"]]
ARABIC = {"title": "مستودعات الواحة: الشراء بمبلغ 120 مليون ريال", "file": "waha_memo.docx", "limit": 1, "decisions": B.ARABIC["decisions"],
          "ask": B.ARABIC["ask"],
          "md": f"""لجنة الاستثمار، ديسمبر 2026

## القرار المطلوب من اللجنة

| القرار | توصيتنا | السبب | أسوأ حالة |
|---|---|---|---|
| هل نشتري مستودعات الواحة؟ | نشتري بمبلغ 120 مليون ريال | السعر أقل من كل تقييم، والعائد المتوقع 11.4% سنويا مقابل هدف 9.0% | عائد 3.2% إذا غادر المستأجر الأكبر سنة 2029، ولا نخسر رأس المال |

## الإيجار يغطي أقساط التمويل كل سنة

أدنى تغطية هي 1.29 مرة في سنة 2029، والحد الأدنى في اتفاقية التمويل 1.20 مرة. وترتفع التغطية إلى 1.55 مرة في سنة 2031.

{block(_ex(B.ARABIC, 0, 0, source=""), _RETURN)}

## السعر أقل من كل تقييم

أدنى تقييم هو 124 مليون ريال، من خصم الإيجارات. وصفقات المستودعات المشابهة بين 126 و141 مليون ريال. لذلك لا نتجاوز 120 مليون ريال في أي تفاوض.

## ثلاثة شروط قبل التوقيع

- تجديد عقد المستأجر الأكبر قبل التوقيع
- تقرير فني خال من عيوب في الأسقف
- الاحتفاظ باحتياطي 6 ملايين ريال لحالة مغادرة المستأجر

المصدر: نموذج الواحة؛ تقرير التقييم، نوفمبر 2026.
"""}

# A decision that holds today and turns on a date: what turns it, and when, stands beside the answer and has its own action
_SEATS = {"kind": "cases", "head": "From July 61.0% is no longer enough", "unit": "Seats we have to fill to cover our costs", "in": "%", "good": "below", "lang": "en",
          "rows": [{"label": "Today", "value": 58.3}, {"label": "July, same fare", "value": 66.7}, {"label": "July, £1.00 more", "value": 60.0}], "line": {"label": "Filled now", "value": 61.0}}
_RESULT = {"kind": "cases", "head": "Without the fare rise the route loses", "unit": "Result of the route, £000 a year", "in": "£000", "lang": "en",
           "rows": [{"label": "Today", "value": 58}, {"label": "July, same fare", "value": -122}, {"label": "July, £1.00 more", "value": 24}]}
FERRY = {"title": "Skerra route: keep it, with a higher fare", "file": "skerra_memo.docx", "limit": 1,
         "decisions": [{"id": "d1", "question": "Do we keep the Skerra route?", "answer": "Keep it, with £1.00 more on the fare from 1 July 2027", "worst": "A loss of £122,000 a year if the fare rise is refused"}],
         "ask": "A one-page memo for the board: do we keep the Skerra ferry route next year.",
         "md": f"""Board of Fennmoor Ferries, 14 December 2026. From: planning.

## One decision on Skerra

| Decision | We recommend | Why | Worst case |
|---|---|---|---|
| Do we keep the Skerra route? | Keep it, with £1.00 more on the fare from 1 July 2027 | We fill 61.0% of the seats and need 58.3% to cover our costs | A loss of £122,000 a year if the fare rise is refused |

This answer turns on 1 July 2027. The council's support then falls from £540,000 to £360,000 a year, and at today's fare we would have to fill 66.7% of the seats. We fill 61.0%.

{block(_SEATS, _RESULT)}

## With the council's support the route just covers its costs

| A year, at today's fare | Figure | What it counts |
|---|---|---|
| Passengers | 146,400 | Paid tickets, of 240,000 seats sailed |
| Earned on each passenger | £9.00 | Average fare £11.00, less £2.00 of fuel and port dues |
| Costs of the route | £1,800,000 | Crew, vessel, harbour; not £300,000 of head office |
| Support from the council | £540,000 | Until 30 June 2027 |

Costs less support, over £9.00, is 140,000 passengers: 58.3% of the seats. The head office costs stay if we close, so they are left out. We can lose 4.4% of our passengers at today's average fare, and only 3.3% if those we lose are summer visitors, who pay £14.00.

## Three actions, the first by 26 February

- Commercial files the £1.00 fare rise with the harbour authority by 26 February 2027: the authority needs four months.
- Planning counts passengers monthly from January: the rise pays only if we keep 98.4% of them.
- If the authority refuses, the board decides in June whether to give notice on the vessel lease.

Figures: Skerra route accounts to November 2026; council support agreement, schedule 2.
"""}

ALL = {"lending": LENDING, "budget": BUDGET, "arabic": ARABIC, "ferry": FERRY}
