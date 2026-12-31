"""The finance words a workbook is read with: measures, cases, directions, periods and units, in English, French and Arabic.

One place on purpose. A label only says what a row is called ("Interest rate", "Taux d'intérêt", "سعر الفائدة"); what is
right or wrong is decided by formulas and by what moves (logic.py, shake.py), never by a phrase in here."""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from functools import lru_cache

from openpyxl.styles.numbers import BUILTIN_FORMATS

_DIGITS = {ord(a): str(i % 10) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")}
_SAME = str.maketrans({"ة": "ه", "ى": "ي", "ـ": "", "œ": "oe", "ß": "ss", "\u2212": "-", "\u066b": ".", "\u066a": "%"})


def _stem(w: str) -> str:
    if "\u0600" <= w[0] <= "\u06ff":
        for p in ("وال", "بال", "ال"):
            if w.startswith(p) and len(w) - len(p) >= 2:
                return w[len(p):]
        return w
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


@lru_cache(maxsize=20000)
def norm(text) -> str:
    """' interest rate % ' : lower case, no accents, no article or plural, one space around each word."""
    t = unicodedata.normalize("NFKD", str(text).translate(_DIGITS).translate(_SAME))
    t = "".join(c for c in t if not unicodedata.combining(c)).translate(_SAME).lower().replace("&", " and ")
    out = [c if c.isalnum() or c in "%/" or (c == "." and 0 < i < len(t) - 1 and t[i - 1].isdigit() and t[i + 1].isdigit())
           else " " for i, c in enumerate(t)]
    words = "".join(out).replace("/", " / ").replace("%", " % ").split()
    return " " + " ".join(_stem(w) for w in words) + " "


def _phrases(text: str) -> tuple:
    return tuple(norm(p) for p in text.split("|"))


# (kind, its names). The first that is found names the row, so the particular stands before the general: "debt / ebitda"
# before "debt", "tax rate" before "tax". RATIO kinds have no currency; the others are amounts unless said.
_KINDS = [(k, _phrases(p)) for k, p in (
    ("time", "year to exit|year to sale|year to the|month to exit|month to sale|month to the|time to|runway|tenor|holding period|hold period|duree|مدة"),
    ("tax", "tax on|taxe on|cash taxe|impot sur les societe|impot sur le resultat|ضريبة على"),
    ("interest_income", "interest income|interest on cash|interest on average cash|interest on the cash|interest on deposit|interest earned|interest received|interet sur la tresorerie|income on deposit|produit financier|produit d'interet|دخل الفوائد|فوائد دائنة"),
    ("probability_default", "probability of default|default probability|probabilite de defaut|احتمال التعثر"),
    ("probability", "probability|probabilities|prob|likelihood|probabilite|احتمال|احتمالية|الاحتمالية|احتمالات"),
    ("lgd", "loss given default|lgd|perte en cas de defaut|الخسارة عند التعثر"),
    ("recovery", "recovery|recovery rate|recoveries|taux de recouvrement|recouvrement|معدل الاسترداد|نسبة الاسترداد|الاسترداد|المسترد"),
    ("dscr", "dscr|debt service coverage|debt service cover|debt service coverage ratio|llcr|plcr|adscr|couverture du service de la dette|"
             "ratio de couverture de la dette|تغطية خدمة الدين|نسبة تغطية الدين"),
    ("icr", "interest cover|interest coverage|icr|times interest earned|fixed charge cover|fixed charge coverage|fccr|couverture des interets|"
            "تغطية الفوائد|تغطية الفائدة"),
    ("leverage", "leverage|debt / ebitda|debt to ebitda|debt ebitda|borrowings / ebitda|gearing|levier|ratio de levier|dette / ebitda|dette nette / ebitda|"
                 "دين / ebitda|الرافعة|نسبة الرافعة"),
    ("ltv", "ltv|loan to value|loan / value|debt / value|quotite|ltc|loan to cost|نسبة القرض الى القيمة|القرض الى القيمة"),
    ("elasticity", "elasticity|elasticite|مرونة|price response|volume response"),
    ("growth", "growth|cagr|growth rate|yoy|taux de croissance|croissance|نمو|معدل النمو|معدل نمو|price increase|rent increase|indexation|escalation|escalator|inflation"),
    ("irr", "irr|internal rate of return|xirr|tri|taux de rendement interne|معدل العائد الداخلي|العائد الداخلي"),
    ("moic", "moic|money multiple|multiple of money|cash on cash|tvpi|dpi|multiple du capital investi|مضاعف راس المال"),
    ("discount", "wacc|discount rate|cost of capital|cost of equity|required return|cmpc|taux d'actualisation|cout du capital|cout des fonds propres|"
                 "معدل الخصم|تكلفة راس المال|تكلفة حقوق الملكية"),
    ("tax_rate", "tax rate|rate of tax|zakat rate|taux d'imposition|taux d'impot|taux is|taux de l'impot|معدل الضريبة|نسبة الضريبة|سعر الضريبة"),
    ("fx", "exchange rate|fx rate|fx|average rate|closing rate|spot rate|taux de change|cours moyen|cours de cloture|سعر الصرف"),
    ("base_rate", "risk free|sofr|euribor|sonia|sibor|eibor|libor|base rate|benchmark rate|policy rate|deposit rate|interest on cash rate|saibor"),
    ("discount", "cap rate|capitalisation rate|capitalization rate|taux de capitalisation|معدل الرسملة"),
    ("yield", "yield to maturity|ytm|yield|yield to worst|rendement|rendement actuariel|عائد الاستحقاق|العائد حتى الاستحقاق"),
    ("rate", "interest rate|cost of debt|loan rate|rate on debt|debt rate|borrowing rate|loan margin|credit spread|coupon rate|all in rate|profit rate|"
             "murabaha rate|taux d'interet|taux interet|taux du pret|taux de la dette|cout de la dette|سعر الفائدة|معدل الفائدة|نسبة الفائدة|هامش الربح على التمويل|"
             "تكلفة الدين|تكلفة الاقتراض"),
    ("exit_multiple", "exit multiple|exit ev / ebitda|terminal multiple|multiple de sortie|مضاعف التخارج|مضاعف الخروج"),
    ("entry_multiple", "entry multiple|purchase multiple|acquisition multiple|entry ev / ebitda|multiple d'entree|multiple d'acquisition|مضاعف الدخول|مضاعف الشراء"),
    ("pe", "p / e|pe ratio|price earning|price to earning|price earning ratio"),
    ("multiple", "multiple|ev / ebitda|ev / revenue|ev / sale|ev / ebit|مضاعف"),
    ("days", "receivable day|payable day|inventory day|debtor day|creditor day|stock day|dso|dpo|dio|days sales outstanding|delai client|delai fournisseur|"
             "ايام الذمم|ايام المخزون|day"),
    ("delay", "delay|slippage|month late|week late|retard|decalage|تاخير|التاخير"),
    ("cost", "sales and marketing|selling and marketing|marketing and sales|sales and distribution|sales commission|sales commissions|sales staff|sales team|frais commerciaux|loan loss|loan losses|credit loss|credit losses|expected credit loss|expected credit losses|impairment|provision|royalty|royalties|management fee|closure cost|"
             "vacancy loss|void loss|vacancy allowance|credit loss allowance|perte de vacance|خسارة الشغور"),
    ("vacancy", "vacancy|void rate|void|vacance|taux de vacance|الشغور|نسبة الشغور"),
    ("occupancy", "occupancy|utilisation|utilization|load factor|taux d'occupation|taux de remplissage|الاشغال|نسبة الاشغال"),
    ("churn", "churn|attrition|customer loss rate|taux d'attrition"),
    ("haircut", "haircut|decote|نسبة الخصم على الضمان"),
    ("advance_rate", "advance rate|taux d'avance|نسبة التمويل"),
    ("weight", "weight|weighting|allocation %|ponderation|poids|وزن|الوزن"),
    ("ownership", "ownership|stake|shareholding|% held|dilution|participation %|نسبة الملكية|حصة الملكية"),
    ("margin", "ebitda margin|ebit margin|gross margin|net margin|operating margin|profit margin|contribution margin|margin %|taux de marge|taux de marge brute|"
               "marge d'ebitda|marge ebitda|هامش|نسبة الهامش"),
    ("npv", "npv|net present value|van|valeur actuelle nette|صافي القيمة الحالية"),
    ("tv_pv", "pv of terminal value|present value of terminal value|discounted terminal value|pv of tv|valeur terminale actualisee|القيمة الحالية للقيمة النهائية"),
    ("tv", "terminal value|continuing value|perpetuity value|valeur terminale|القيمة النهائية"),
    ("discount_factor", "discount factor|facteur d'actualisation|معامل الخصم"),
    ("pv", "present value|pv|discounted|valeur actuelle|valeur actualisee|القيمة الحالية"),
    ("pre_money", "pre money|premoney|avant investissement"),
    ("post_money", "post money|postmoney|apres investissement"),
    ("eps", "earning per share|eps|benefice par action|ربحية السهم"),
    ("per_share", "value per share|equity value per share|price target|target price|fair value per share|implied share price|per share|valeur par action|"
                  "قيمة السهم|القيمة العادلة للسهم"),
    ("share_price", "share price|stock price|cours de l'action|cours de bourse|سعر السهم"),
    ("shares", "diluted share|share outstanding|number of share|share count|basic share|new share|nombre d'action|عدد الاسهم"),
    ("entry_price", "purchase price|entry price|acquisition price|price paid|offer price|prix d'achat|prix d'acquisition|سعر الشراء|سعر الاستحواذ|ثمن الشراء"),
    ("ev", "enterprise value|firm value|ev|exit ev|entry ev|valeur d'entreprise|قيمة المنشاة|قيمة المؤسسة"),
    ("net_debt", "net debt|dette nette|net borrowing|endettement net|صافي الدين|صافي المديونية"),
    ("net_cash", "net cash position|tresorerie nette"),
    ("invested", "equity invested|sponsor equity|equity cheque|equity check|equity contribution|equity investment|investment amount|new money|amount raised|round size|"
                 "apport en fonds propres|montant leve|حقوق الملكية المستثمرة|الاستثمار الجديد"),
    ("equity_value", "equity value|exit equity|equity at exit|equity proceed|value of equity|valeur des capitaux propres|valeur des fonds propres|valeur des titres|"
                     "قيمة حقوق الملكية|قيمة حقوق المساهمين"),
    ("minority", "minority interest|non controlling interest|interets minoritaires|حقوق الاقلية"),
    ("cfads", "cash for debt service|cash available|cash available for sweep|cash available before|cfads|cash available for debt service|cash flow available for debt service|cash flow for debt service|"
              "flux disponible pour le service de la dette|flux disponible|النقد المتاح لخدمة الدين|التدفق المتاح لخدمة الدين"),
    ("debt_service", "debt service|total debt service|service de la dette|خدمة الدين"),
    ("fcf", "free cash flow|fcf|fcff|fcfe|ufcf|unlevered free|flux de tresorerie disponible|flux de tresorerie libre|cash flow libre|التدفق النقدي الحر"),
    ("nwc_change", "increase in working capital|increase in nwc|increase in net working capital|investment in working capital|working capital outflow|"
                   "increase in receivable|increase in inventory|variation du bfr|augmentation du bfr|الزيادة في راس المال العامل"),
    ("nwc", "working capital|nwc|bfr|besoin en fonds de roulement|راس المال العامل"),
    ("cash_flow", "net cash flow|cash flow from|operating cash flow|cash from operation|cash generated|change in cash|movement in cash|variation de tresorerie|"
                  "flux de tresorerie|cash flow|net movement|net flow|التدفق النقدي|صافي التدفق"),
    ("capex", "capex|capital expenditure|growth capex|maintenance capex|purchase of ppe|investissement|النفقات الراسمالية|الانفاق الراسمالي"),
    ("invested", "investment|new investment|investissement initial|الاستثمار"),
    # spelled out, before the words they are made of
    ("ebitda", "earning before interest tax depreciation|earning before interest taxe depreciation|earning before interest and taxe depreciation|earning before interest and tax depreciation|profit before interest tax depreciation|profit before depreciation|"
               "resultat avant interet impot et amortissement|resultat avant interet impot amortissement|"
               "الارباح قبل الفوائد والضرائب والاهلاك|الارباح قبل الفائدة والضريبة والاهلاك|الارباح قبل الفوائد والضرائب والاستهلاك|الربح قبل الفوائد والضرائب والاهلاك"),
    ("ebit", "earning before interest and tax|earning before interest and taxe|earning before interest tax|profit before interest and tax|resultat avant interet et impot|الارباح قبل الفوائد والضرائب|الارباح قبل الفائدة والضريبة|الربح قبل الفوائد والضرائب"),
    ("da", "depreciation|d and a|depreciation and amortisation|depreciation and amortization|dotation aux amortissement|dotation|الاهلاك|الاستهلاك"),
    ("gross_profit", "gross profit|marge brute|مجمل الربح|اجمالي الربح"),
    ("ebitda", "ebitda|ebe|excedent brut d'exploitation|ebitdar|noi|net operating income|الارباح قبل الفوائد والضرائب والاهلاك|صافي الدخل التشغيلي"),
    ("nopat", "nopat|operating profit after tax"),
    ("ebt", "profit before zakat|income before zakat|earning before zakat|profit before income tax|income before income tax|profit before taxe|resultat avant zakat|resultat avant impot sur|الدخل قبل الزكاة|الارباح قبل الزكاة|الارباح قبل الضريبة|"
            "profit before tax|pbt|ebt|pre tax profit|earning before tax|income before tax|resultat avant impot|الربح قبل الضريبة|الدخل قبل الضريبة|الربح قبل الزكاة"),
    ("net_income", "net income|net profit|profit after tax|pat|net earning|profit for the year|profit for the period|resultat net|benefice net|صافي الربح|صافي الدخل"),
    ("ebit", "ebit|operating profit|operating income|profit from operation|resultat d'exploitation|resultat operationnel|الربح التشغيلي|ربح التشغيل"),
    ("tax", "tax|taxe|income tax|zakat|cash tax|impot|impot sur les societes|الضريبة|ضريبة|الزكاة"),
    ("interest", "interest expense|interest paid|cash interest|interest payable|interest charge|finance cost|finance charge|interest|financing cost|interet|"
                 "charge d'interet|charge financiere|frais financier|الفائدة|الفوائد|مصروف الفائدة|تكاليف التمويل|اعباء التمويل"),
    ("drawdown", "drawdown|draw|new borrowing|new debt|debt drawn|proceed from borrowing|debt raised|tirage|سحب|السحوبات"),
    ("repayment", "repayment|principal|principal repayment|debt repaid|scheduled amortisation|scheduled amortization|cash sweep|sweep|mandatory amortisation|"
                  "mandatory amortization|instalment|installment|remboursement|السداد|سداد|اقساط|القسط|سداد الاصل"),
    ("cost_price", "raw material price|input price|fuel price|feed price|gas price|energy price|cost per|cout unitaire|cout par|تكلفة الوحدة"),
    ("price", "selling price|unit price|average price|price per|rent per|rate per|tariff|arpu|adr|average daily rate|average selling price|price|prix de vente|prix unitaire|"
              "prix moyen|tarif|prix|سعر البيع|سعر الوحدة|متوسط السعر|السعر|سعر"),
    ("volume", "volume|unit sold|quantity|tonne sold|number of customer|customer served|active customer|subscriber|room night|volume vendu|quantite|nombre de client|الكمية|الكميات|حجم المبيعات|عدد العملاء"),
    ("cost", "cost of sale|cost of good|cost of revenue|cogs|operating cost|operating expense|opex|expense|cost|overhead|staff cost|payroll|salary|wage|purchase|"
             "charge|cout des vente|cout|achat|salaire|frais|depense|التكاليف|تكلفة|تكاليف|المصروفات|مصروفات|مصاريف|الرواتب|رواتب|المشتريات"),
    ("rent", "rent|rental|lease payment|loyer|الايجار|ايجار|الايجارات"),
    ("revenue", "revenue|net revenue|gross rent|net rent|rent received|rent receivable|rent roll|passing rent|rental revenue|loyer percu|loyer brut|total revenue|turnover|sale|net sale|rental income|top line|chiffre d'affaire|ca|vente|recette|produit d'exploitation|"
                "الايرادات|ايرادات|الايراد|المبيعات|مبيعات"),
    ("inflow", "customer receipt|cash receipt|total receipt|receipt|cash in|inflow|encaissement|متحصلات|المتحصلات|مقبوضات|التدفقات الداخلة"),
    ("outflow", "supplier payment|cash payment|total payment|payment|cash out|outflow|disbursement|decaissement|مدفوعات|المدفوعات|التدفقات الخارجة"),
    ("asset", "fixed asset|net book value|nbv|ppe|property plant|carrying amount|immobilisation|valeur nette comptable|الاصول الثابتة|القيمة الدفترية"),
    ("collateral", "collateral|collateral value|security value|property value|valeur de la garantie|قيمة الضمان|الضمان"),
    ("debt", "debt|loan|borrowing|term loan|facility|note|bond|tranche|revolver|rcf|senior|mezzanine|sukuk|murabaha|loan balance|dette|emprunt|pret|"
             "الدين|القرض|دين|قرض|الديون|القروض|التمويل|الصكوك"),
    ("cash", "cash|cash balance|cash and cash equivalent|bank balance|liquidity|tresorerie|disponibilite|solde de tresorerie|النقد|النقدية|رصيد النقد"),
    ("equity", "equity|shareholder|net asset|capitaux propres|fonds propres|حقوق الملكية"),
    ("value", "value|valuation|valeur|القيمة|قيمة"),
)]
_KINDS = [(k, tuple(sorted(set(p), key=len, reverse=True))) for k, p in _KINDS]

RATIOS = frozenset(("probability_default", "probability", "lgd", "dscr", "icr", "leverage", "ltv", "growth", "irr", "moic", "discount", "tax_rate", "yield",
                    "rate", "base_rate", "exit_multiple", "entry_multiple", "pe", "multiple", "vacancy", "occupancy", "churn", "haircut",
                    "advance_rate", "weight", "ownership", "margin", "discount_factor", "elasticity"))
MONEY = frozenset(("npv", "tv_pv", "tv", "pv", "pre_money", "post_money", "ev", "net_debt", "net_cash", "invested", "equity_value", "minority",
                   "cfads", "debt_service", "fcf", "nwc_change", "nwc", "cash_flow", "capex", "da", "gross_profit", "ebitda", "nopat", "ebt",
                   "net_income", "ebit", "tax", "interest", "drawdown", "repayment", "cost", "rent", "revenue", "asset", "collateral", "debt", "cash",
                   "equity", "entry_price", "inflow", "outflow"))
# what more of it means for the one who reads the result: better (1) or worse (-1)
GOOD = {**dict.fromkeys(("revenue", "gross_profit", "ebitda", "ebit", "ebt", "net_income", "margin", "fcf", "cfads", "dscr", "icr", "irr", "moic",
                         "equity_value", "per_share", "npv", "recovery"), 1), **dict.fromkeys(("leverage", "ltv", "lgd"), -1)}
WORSE = {**dict.fromkeys(("price", "rent", "volume", "occupancy", "revenue", "margin", "growth", "ebitda", "collateral", "value", "recovery", "exit_multiple"), -1),
         **dict.fromkeys(("rate", "base_rate", "cost", "cost_price", "vacancy", "delay", "churn"), 1)}
_OPENING = _phrases("opening|at the start|at start|start balance|on 1 january|at 1 january|1 january|1 jan|au 1er janvier|1er janvier|1 janvier|en debut|beginning|brought forward|b / f|start of|ouverture|debut|initial|initiale|رصيد اول|اول المدة|الافتتاحي|افتتاحي|بداية")
_CLOSING = _phrases("closing|at the end|at end|end balance|31 december|31 dec|31 decembre|en fin|ending|carried forward|c / f|end of|cloture|fin de|final|finale|رصيد اخر|اخر المدة|الختامي|ختامي|نهاية")
_TOTAL = _phrases("total|subtotal|sum of|cumulative|cumulated|aggregate|somme|cumul|الاجمالي|اجمالي|المجموع|مجموع")
_LIMIT = _phrases("covenant|threshold|limit|hurdle|benchmark|tolerance|required|target return|target irr|target dscr|target ltv|target leverage|target coverage|"
                  "target margin|minimum|maximum|plafond|seuil|cible|for reference|memo|guidance|consensus|peer|حد ادنى|الحد الادنى|الحد الاقصى|قصوي|دنيا|ادني|اقصي|المستهدف|تعهد")
_LAG = _phrases("prior|previous|last year|lag|lagged|precedent|n 1|السابق|السابقة|carried|opening|beginning|average|moyen|moyenne|متوسط|next|following|forward|suivant|التالي|change|variation|increase|decrease|"
                "ouverture|growth|croissance|نمو|collection|encaissement|paid|entry|exit|ltm")
_BASE = _phrases("base|base case|central|central case|management case|management|scenario central|cas de base|scenario de base|reference|"
                 "الاساس|الاساسي|الحالة الاساسية|السيناريو الاساسي")
_DOWN = _phrases("downside|stress|stressed|stress case|bear|bear case|low|low case|worst|worst case|severe|adverse|recession|pessimistic|defavorable|pessimiste|"
                 "degrade|scenario degrade|متشائم|المتشائم|الضغط|سيناريو الضغط|الحالة السلبية|الهبوط")
_UP = _phrases("upside|bull|bull case|high|high case|best|best case|optimistic|favorable|optimiste|متفائل|المتفائل|الحالة الايجابية")
_CASE = _phrases("case|scenario|cas|سيناريو|حالة|الحالة")
_FALL = _phrases("fall|falls|fell|drop|decline|decrease|lower|down|cut|reduction|reduced|loss of|lose|lost|baisse|recul|chute|diminution|انخفاض|تراجع|هبوط|نقص|ينخفض|تنخفض")
_RISE = _phrases("rise|rises|increase|higher|up|jump|hike|hausse|augmentation|ارتفاع|زيادة|صعود|يرتفع|ترتفع")
PAYABLE = _phrases("payable|creditor|supplier|dpo|fournisseur|الدائنين|الموردين|دائنون|deferred")
_TERMINAL = _phrases("terminal|normalised|normalized|perpetuity|n 1|normatif|steady state|final year|after forecast|next year|following year|year after|annee suivante|السنة التالية")


def _has(text: str, phrases: tuple) -> str:
    n = norm(text)
    return next((p for p in phrases if p in n), "")


@lru_cache(maxsize=20000)
def kind(text) -> str:
    """The measure a label names ("" when it names none): 'Interest rate on the term loan' is a rate. What stands in brackets
    ("EBITDA (operating profit + depreciation)") counts only when the rest names nothing."""
    t = str(text)
    bare = _bare(t, 0).strip(" :-,")
    head = _head(bare).strip(" ,)")                                 # "Final-year NOPAT: EBIT less tax on EBIT" is a NOPAT
    if head and head != bare:
        return _kind(head) or ("" if ":" not in bare and "=" not in bare else _kind(bare))
    if bare and bare != t:
        return kind(bare) or _kind(t)
    return _kind(t)


def _head(t: str) -> str:
    """A label up to what it is worked out from: ':', '=', 'less', 'net of'."""
    low = f"{t.lower()} "
    at = [low.find(p) for p in (":", "=", " less ", " excluding ", " excl ", " excl. ", " net of ", " hors ")]
    return t[:min((k for k in at if k > 0), default=len(t))]


def _kind(text) -> str:
    n = norm(text)
    if len(n) > 160:
        return ""
    if " per " in n and " per share " not in n and " per cent " not in n and any(p in n for k in ("revenue", "rent") for p in dict(_KINDS)[k]):
        return "price"
    for k, phrases in _KINDS:
        for p in phrases:
            if p in n:
                return k
    return ""


@lru_cache(maxsize=20000)
def _bare(t, keep: int = 2) -> str:
    """A label without what it explains in brackets; "Debt (opening)" keeps its one word."""
    out, *parts = str(t).split("(")
    for p in parts:
        said, end, after = p.partition(")")
        out += f"({p}" if not end or keep and len(said.split()) <= keep else f" {after}"
    return out


def opening(t) -> bool:
    return bool(_has(_bare(t), _OPENING))


def closing(t) -> bool:
    return bool(_has(_bare(t), _CLOSING)) and not opening(t)


def total(t) -> bool:
    return bool(_has(t, _TOTAL))


def lagged(t) -> bool:
    return bool(_has(t, _LAG))


def limit(t) -> bool:
    """A figure to compare with (a covenant, a hurdle, a peer), not one that drives the model."""
    return bool(_has(t, _LIMIT))


def base(t) -> bool:
    return bool(_has(t, _BASE))


def terminal(t) -> bool:
    return bool(_has(t, _TERMINAL))


@lru_cache(maxsize=20000)
def tokens(text) -> frozenset:
    """The words that tell one label from another, without those that all labels share."""
    return frozenset(w for w in norm(text).split() if w not in _PLAIN and not w.replace(".", "").isdigit())


_PLAIN = frozenset(" ".join(_phrases("the|of|a|and|in|for|per|to|by|on|at|from|with|de|la|le|les|du|des|et|en|m|k|bn|usd|eur|gbp|sar|aed|egp|%|/|x|total|value|amount|"
                                     "case|scenario|year|month|week|في|من|على|مليون|الف")).split())


# ------------------------------------------------------------------------------------------------ cases
def _amount(text) -> tuple | None:
    """(size, unit) of the change a case is named after: 'Rents fall 30%' -> (0.3, '%'); '+200bps' -> (0.02, 'pt')."""
    ws = norm("".join("." if c == "," else c for c in str(text).replace("(%)", ""))).split()
    k = next((k for k, w in enumerate(ws) if _cut(w)[1]), None)
    if k is None:
        return None
    a, num, u = _cut(ws[k])
    if u.startswith(".") and _cut(u[1:])[1]:                       # 7.5%
        _, more, u = _cut(u[1:])
        num += "." + more
    n, u = float(num), u or next(iter(ws[k + 1:]), "")
    if u == "%":
        return n / 100, "%"
    if u in ("bps", "bp", "pb", "نقطه"):
        return n / 1e4, "pt"
    if u in ("point", "pt", "pp"):
        return n / 100, "pt"
    if _STEP.get(u) not in ("M", "W") and u not in ("day", "days"):
        return None
    return n, "time"


@lru_cache(maxsize=20000)
def shock(text) -> dict | None:
    """What a case changes, from its name: {"driver": kind, "sign": -1 or 1, "size", "unit"}, or None."""
    t = str(text)
    if len(t) > 90:
        return None
    n = norm(t)
    k = kind(t)
    amount = _amount(t)
    down, up = any(p in n for p in _FALL), any(p in n for p in _RISE)
    if not down and not up:
        s = next((c for k, c in enumerate(t) if c in "-+\u2212" and t[k + 1:].lstrip()[:1].isdigit()), "")
        if not (s and amount and (k or " rate " in n)):
            return {"driver": k, "sign": 1, "size": amount[0] if amount else None, "unit": amount[1] if amount else ""} if k == "delay" else None
        down, up = s != "+", s == "+"
    if k == "growth" and up and not down:                          # "price increase": the driver is the price
        k = next((kk for kk, ph in _KINDS if kk in ("price", "rent", "cost", "volume") and any(p in n for p in ph)), k)
    if down == up:
        return None
    if not k and " rate " in n:                                    # "Rates +200bps"
        k = "rate"
    return {"driver": k, "sign": -1 if down else 1, "size": amount[0] if amount else None, "unit": amount[1] if amount else ""}


@lru_cache(maxsize=20000)
def case(text) -> str:
    """'base', 'down', 'up', 'shock' or 'named' ("Scenario 2") when a heading names a case, else ''."""
    if not isinstance(text, str) or not text.strip() or len(text) > 90:
        return ""
    n = norm(text)
    s = shock(text)
    if s and (s["size"] is not None or s["driver"] or len(n.split()) >= 3) and not (s["size"] is None and kind(text) in ("growth", "nwc_change", "cash_flow")):
        return "shock"
    few = len(n.split()) <= 5
    for name, phrases in (("base", _BASE), ("down", _DOWN), ("up", _UP)):
        if few and any(p in n for p in phrases) and kind(text) in ("", "value"):
            return name
    return "named" if few and any(p in n for p in _CASE) and not kind(text) else ""


# ------------------------------------------------------------------------------------------------ periods
_MONTHS = {}
for _i, _names in enumerate(("jan january janvier janv ene enero gen gennaio januar يناير", "feb february fevrier fevr febrero febbraio februar فبراير", "mar march mars marzo mrz marz مارس", "apr april avril avr abr abril aprile ابريل",
                             "may mai mayo mag maggio مايو", "jun june juin junio giu giugno juni يونيو", "jul july juillet juil julio lug luglio juli يوليو",
                             "aug august aout ago agosto اغسطس", "sep sept september septembre septiembre settembre سبتمبر",
                             "oct october octobre octubre ott ottobre okt oktober اكتوبر", "nov november novembre noviembre نوفمبر", "dec december decembre dic diciembre dicembre dez dezember ديسمبر"), 1):
    for _w in _names.split():
        _MONTHS[norm(_w).strip()] = _i
CHECK = _phrases("check|control|test|controle|verification|reconciliation|reconcile|tie out|integrity|تحقق|فحص|اختبار|مراجعة|تدقيق")
_STEP = {"Y": "year yr annee an exercice سنه عام", "M": "month mth mois شهر", "W": "week wk semaine sem اسبوع", "Q": "quarter qtr trimestre ربع",
         "N": "period periode فتره"}
_STEP = {norm(w).strip(): k for k, ws in _STEP.items() for w in ws.split()}
_FILL = frozenset(norm("a|e|f|b|p|act|actual|actuals|bud|budget|budgeted|fc|forecast|fcst|plan|planned|proj|projected|projection|estimate|est|estimated|reel|prevu|prevision|"
                       "ended|ending|end|year|to|ytd|ltm|fy|cy|exercice|clos|le|au|فعلي|متوقع|موازنه|منتهيه|في|سنه|عام|السنه|ميزانيه|تقدير|توقعات|31|30|28|29|q|m|h1|h2").split())


def _cut(w: str) -> tuple:
    """A word at its digits: 'fy27e' -> ('fy', '27', 'e'), '1q26' -> ('', '1', 'q26')."""
    i = next((k for k, c in enumerate(w) if c.isdigit()), len(w))
    j = next((k for k in range(i, len(w)) if not w[k].isdigit()), len(w))
    return w[:i], w[i:j], w[j:]


_YEAR_IS = ("fy", "cy", "fye")                                     # before the digits of a year, and after them
_YEAR_AS = ("a", "e", "f", "b", "p", "act", "est", "bud")


@lru_cache(maxsize=20000)
def _period_text(t: str) -> tuple | None:
    words = norm(t).split()
    if not words or len(words) > 6:
        return None
    y = m = q = half = step = n = None
    rest = []
    if "/" in words:
        d = [int(w) if w.isdigit() and len(w) <= 4 else -1 for w in words[::2]]
        if set(words[1::2]) != {"/"} or min(d) < 0:
            d = []
        if len(d) == 3 and max(d[:2]) <= 31 and min(d[:2]) <= 12:  # 30/06/2027, 6/30/2027
            return "M", (d[2] % 2000 + 2000) * 12 + (d[1] if d[1] <= 12 else d[0])
        if len(d) == 2 and 1950 <= d[0] <= 2100 and d[1] == (d[0] + 1) % 100:
            return "Y", d[0]                                       # 2026/27
    for w in words:
        a, num, z = _cut(w)
        v = int(num) if num else -1
        whole = a in ("", "y", "ex", *_YEAR_IS) and z in ("", *_YEAR_AS)
        if whole and len(num) == 4 and 1950 <= v <= 2100:
            y = y or v
        elif whole and len(num) == 2 and (a in _YEAR_IS or z and v > 15 or m or q or "fy" in words):
            y = y or 2000 + v
        elif a in ("q", "t") and 1 <= v <= 4 and not z:
            q = v
        elif not a and 1 <= v <= 4 and z[:1] in ("q", "t") and (len(z) == 1 or len(z) == 3 and z[1:].isdigit()):
            q, y = v, y or (2000 + int(z[1:]) if z[1:] else None)
        elif a in ("y", "yr", "m", "w", "wk", "s", "sem") and len(num) in (1, 2) and not z:
            step, n = {"y": "Y", "yr": "Y", "m": "M"}.get(a, "W"), v
        elif a in ("h", "hy") and num[:1] in ("1", "2") and len(num) in (1, 3) and not z:
            half, y = int(num[0]), y or (2000 + int(num[1:]) if num[1:] else None)
        elif not a and v in (1, 2) and z[:1] == "h" and (len(z) == 1 or len(z) == 3 and z[1:].isdigit()):
            half, y = v, y or (2000 + int(z[1:]) if z[1:] else None)
        elif w in _MONTHS:
            m = _MONTHS[w]
        elif w in _STEP and step is None:
            step = _STEP[w]
        elif w.isdigit() and step and n is None:
            n = int(w)
        elif w not in _FILL:
            rest.append(w)
    if rest:
        return None
    if q:
        return "Q", (y or 0) * 4 + q
    if half and y:
        return "M", y * 12 + 6 * half
    if m:
        return "M", (y or 0) * 12 + m
    if y is not None:
        return "Y", y
    return (step, n) if step and n is not None else None


def period(v) -> tuple | None:
    """('Y', 2027), ('M', months), ('W', 3), ('D', day) for a heading that is a period and nothing else, else None."""
    if type(v) is float:                                           # most of what a large workbook asks about
        return ("Y", int(v)) if 1950 <= v <= 2100 and v.is_integer() else None
    if isinstance(v, (_dt.datetime, _dt.date)):
        return ("D", v.toordinal())
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return ("Y", int(v)) if float(v).is_integer() and 1950 <= v <= 2100 else None
    return _period_text(v) if len(v) <= 48 else None


def step(text) -> bool:
    """A row or column that counts periods: 'Period', 'Year', 'Month'."""
    ws = norm(text).split()
    return 0 < len(ws) <= 3 and any(w in _STEP for w in ws)


@lru_cache(maxsize=20000)
def years(text) -> tuple:
    """The years a label names: 'Total EBITDA 2027-2029' -> (2027, 2029)."""
    t = str(text).translate(_DIGITS)
    words, out = norm(t).split(), []
    for k, w in enumerate(words):
        a, num, _ = _cut(w)
        num = next((r for r in "".join(c if c.isdigit() else " " for c in w).split() if len(r) == 4), num)     # 3Q2026
        if len(num) == 4 and num[:2] in ("19", "20") and "." not in w:
            out.append(int(num))
            after = [x for x in words[k + 1:k + 3] if x != "/"][:1]
            if after and len(after[0]) == 2 and after[0].isdigit() and int(after[0]) > out[-1] % 100 and any(f"{num}{c}{after[0]}" in t.replace(" ", "") for c in "-/\u2013"):
                out.append(out[-1] // 100 * 100 + int(after[0]))
        elif len(num) == 2 and w == num and words[k - 1:k] == ["fy"] or a == "fy" and w == f"fy{num}" and len(num) == 2:
            out.append(2000 + int(num))
    return tuple(out)


_IN_MONTH = _phrases("in|for|of|en|de|du|au|im|in the|في|شهر")
_PARTS = {frozenset(range(1, 7)): _phrases("first half|1st half|h1|first six months|premier semestre|1er semestre|primer semestre|primo semestre|erstes halbjahr|1. halbjahr|النصف الاول"),
          frozenset(range(7, 13)): _phrases("second half|2nd half|h2|last six months|second semestre|2e semestre|2eme semestre|segundo semestre|secondo semestre|zweites halbjahr|2. halbjahr|النصف الثاني"),
          **{frozenset(range(3 * q - 2, 3 * q + 1)): _phrases(f"q{q}|t{q}|{ws}") for q, ws in enumerate(("first quarter|1st quarter|premier trimestre|1er trimestre|الربع الاول", "second quarter|2nd quarter|deuxieme trimestre|2e trimestre|الربع الثاني",
                                                                                              "third quarter|3rd quarter|troisieme trimestre|3e trimestre|الربع الثالث",
                                                                                              "fourth quarter|4th quarter|quatrieme trimestre|4e trimestre|الربع الرابع"), 1)}}


@lru_cache(maxsize=20000)
def part_named(text) -> frozenset | None:
    """The months that a label is about: "Sales in March" -> {3}, "Net profit, second half" -> {7..12}; None when it names none, or more than one part."""
    n = norm(text)
    ws = n.split()
    out = {months for months, words in _PARTS.items() if _has(text, words)}
    for k, w in enumerate(ws):
        if w in _MONTHS and w not in _NO_MONTH and (k and f" {ws[k - 1]} " in _IN_MONTH and (len(w) > 3 or w == "may") or len(w) > 4 and k == len(ws) - 1 and k):
            out.add(frozenset((_MONTHS[w],)))
    return min(out) if len(out) == 1 and not _has(text, _MORE_THAN) else None


_NO_MONTH = frozenset(("mar", "gen", "mag", "ago"))
_MORE_THAN = _phrases("since|from|until|to|before|after|through|vs|versus|against|depuis|jusqu|avant|apres|contre|منذ|حتى|قبل|بعد|مقابل|week|semaine|end of|start of|at the end|closing|opening|fin|debut|نهاية|بداية")


def year_named(text) -> tuple:
    """(year, how) of a label that names one year. "own": the figure is of that year, "Cash 2028". "start": it stands where that year begins, so it is what
    the year before closed with, "Cash on 1 January 2028". "other": the year says something else of the figure, "Sales since 2025", "plan approved
    in 2025", "in 2025 prices". "": words that aren't known here stand before the year."""
    ys = years(text)
    if len(ys) != 1:
        return None, ""
    ws = norm(text).split()
    k = next((k for k, w in enumerate(ws) if len(years(w)) == 1 or w[-2:] == str(ys[0])[-2:] and ws[k - 1:k] == ["fy"]), None)
    if k is None:
        return ys[0], ""
    while k and ws[k - 1] in ("fy", "cy", "year", "exercice", "سنه", "عام", "العام", "لعام"):
        k -= 1
    before, after = " " + " ".join(ws[:k]) + " ", " " + " ".join(ws[k:][1:4]) + " "
    if any(before.endswith(p) for p in _STARTS) or any(after.startswith(p) for p in _BEGINS):
        return ys[0], "start"
    if any(before.endswith(p) for p in _NOT_OF) or any(after.startswith(p) for p in _PRICES):
        return ys[0], "other"
    last = before.split()[-1:]
    if last and last[0] in _IN:
        verb = before.split()[-2:-1]
        if verb and (verb[0] in _DECIDED or verb[0].endswith(("ed", "ee")) and verb[0] not in _EARNED):
            return ys[0], "other" if verb[0] in _DECIDED else ""
        return ys[0], "own"
    return ys[0], "" if last and last[0] in _LEADS else "own"


# what stands before a year without being the year of the figure
_STARTS = _phrases("start of|start of the|start|beginning of|beginning|begin of|opening|opening of|before|ahead of|into|1 january|1 jan|january 1|jan 1|1st january|1st of january|1 january of|brought forward to|debut|debut de|debut d|ouverture|ouverture de|"
                   "a l'ouverture de|avant|avant le debut de|1er janvier|1 janvier|بداية|اول|مطلع|قبل|افتتاح|1 يناير")
_BEGINS = _phrases("start|begin|open|opening|commence|beginning|ouvre|debute|commence")
_NOT_OF = _phrases("since|from|after|until|till|up to|versus|vs|against|compared with|compared to|than|over|on|as of the budget|based on|base|base year|depuis|a partir de|apres|jusqu en|jusqu a|par rapport a|contre|منذ|من|بعد|حتى|مقابل|مقارنة ب|مقارنة مع")
_PRICES = _phrases("price|prices|term|terms|money|dollar|dollars|euro|euros|prix")
_IN = frozenset("in en during of for at de pour في".split())
_LEADS = frozenset("by to with under through between as per par vers sous الى ب".split())
_DECIDED = frozenset(norm("approved|signed|agreed|set|made|dated|started|founded|opened|launched|built|bought|acquired|issued|adopted|decided|voted|written|prepared|drawn up|revised|updated|granted|registered|"
                          "approuve|approuvee|signe|signee|arrete|arretee|vote|votee|adopte|adoptee|decide|decidee|lance|lancee|cree|creee|acquis|acquise|معتمد|معتمدة|موقع|موقعة").replace("|", " ").split())
_EARNED = frozenset("earned received paid generated invested collected billed invoiced charged distributed repaid used needed produced expected planned budgeted recognised recognized realised realized raised spent accrued retained".split())
SOURCE = _phrases("source|sources|المصدر|المصادر")
ACTUAL = _phrases("actual|act|historical|reported|ltm|last twelve month|trailing|reel|realise|فعلي|فعلية|تاريخي")
BUDGET = _phrases("budget|budgeted|plan|prevu|budgete|الموازنة|موازنة|المخطط")


def actual(t) -> bool:
    ws = norm(t).split()
    return bool(_has(t, ACTUAL)) or any(len(_cut(w)[1]) in (2, 4) and (_cut(w)[::2] == ("", "a") or w.isdigit() and ws[k + 1:k + 2] == ["a"]) for k, w in enumerate(ws))


def names_check(t) -> bool:
    return bool(_has(t, CHECK))


def names_source(t) -> bool:
    return bool(_has(t, SOURCE))


def budget(t) -> bool:
    return bool(_has(t, BUDGET))


# ------------------------------------------------------------------------------------------------ units
_CUR = {"$": "USD", "usd": "USD", "dollar": "USD", "دولار": "USD", "€": "EUR", "eur": "EUR", "euro": "EUR", "يورو": "EUR", "£": "GBP", "gbp": "GBP",
        "sar": "SAR", "ريال": "SAR", "aed": "AED", "درهم": "AED", "egp": "EGP", "جنيه": "EGP", "qar": "QAR", "kwd": "KWD", "دينار": "KWD", "bhd": "BHD", "omr": "OMR",
        "jod": "JOD", "mad": "MAD", "chf": "CHF", "jpy": "JPY", "¥": "JPY", "cny": "CNY", "inr": "INR", "try": "TRY", "cad": "CAD", "aud": "AUD", "sgd": "SGD",
        "zar": "ZAR", "ngn": "NGN", "brl": "BRL", "sek": "SEK", "nok": "NOK", "tnd": "TND", "dzd": "DZD",
        "₹": "INR", "₺": "TRY", "pln": "PLN", "czk": "CZK", "huf": "HUF", "dkk": "DKK", "hkd": "HKD", "myr": "MYR", "krw": "KRW", "mxn": "MXN", "ils": "ILS", "kes": "KES",
        "us dollar": "USD", "us dollars": "USD", "dollars": "USD", "euros": "EUR", "pound sterling": "GBP", "pounds sterling": "GBP", "livre sterling": "GBP",
        "livres sterling": "GBP", "yen": "JPY", "yens": "JPY", "rupee": "INR", "rupees": "INR", "roupies": "INR", "swiss francs": "CHF", "francs suisses": "CHF",
        "canadian dollars": "CAD", "australian dollars": "AUD", "singapore dollars": "SGD", "hong kong dollars": "HKD", "dollars canadiens": "CAD",
        **{f"{al}{w}": c for w, c in (("دولار", "USD"), ("دولارات", "USD"), ("يورو", "EUR"), ("ريال", "SAR"), ("ريالات", "SAR"), ("ريال قطري", "QAR"), ("ريال عماني", "OMR"), ("ريال عُماني", "OMR"),
                                      ("درهم", "AED"), ("دراهم", "AED"), ("درهم مغربي", "MAD"), ("جنيه", "EGP"), ("جنيهات", "EGP"), ("جنيه استرليني", "GBP"), ("جنيه إسترليني", "GBP"),
                                      ("دينار", "KWD"), ("دينار اردني", "JOD"), ("دينار أردني", "JOD"), ("دينار بحريني", "BHD"), ("دينار تونسي", "TND"), ("فرنك سويسري", "CHF")) for al in ("", "ال")}}
_CODE = "|".join(sorted((re.escape(c) for c in _CUR), key=len, reverse=True))
_SCALE = {**dict.fromkeys(("k", "'000", "’000", "000", "000s", "'000s", "thousand", "thousands", "thousand of", "thousands of", "milliers", "milliers de", "milliers d'", "الف", "آلاف"), 1e3),
          **dict.fromkeys(("m", "mn", "mm", "mio", "million", "millions", "millions of", "million of", "millions de", "millions d'", "مليون", "ملايين"), 1e6),
          **dict.fromkeys(("bn", "b", "billion", "billions", "md", "mds", "milliard", "milliards", "milliards de", "milliards d'", "مليار", "مليارات"), 1e9),
          **dict.fromkeys(("lakh", "lakhs", "lac", "lacs", "lakh of", "lakhs of"), 1e5), **dict.fromkeys(("crore", "crores", "cr", "crore of", "crores of"), 1e7)}
_SPELT = {k: v for k, v in _SCALE.items() if len(k) > 2 and k.isalpha()}
_SC = "|".join(sorted((re.escape(c) for c in _SCALE), key=len, reverse=True))
_APART = str.maketrans("(),;.", "     ")
_UNIT = re.compile(rf"(?<![a-z])(?:(?P<c1>{_CODE})\s*(?P<s1>{_SC})?|(?P<s2>{_SC})\s*(?P<c2>{_CODE}))(?![a-z\u0621-\u064a])")


# what a name says about a currency, not in it: "Dollar rate effect", "Effet du dollar", "سعر الدولار"
_ABOUT = re.compile(r"\W*(?:exchange |fx )?(?:rates?|effects?|exposures?|impact|sensitivity)\b")
_ABOUT_IT = re.compile(r"(?:\b(?:effet|taux|cours|impact|baisse|hausse) (?:du |de l'|de |d')|(?:سعر|سعر صرف|أثر|اثر|تأثير) )$")


@lru_cache(maxsize=20000)
def money_unit(text) -> tuple | None:
    """(currency, scale) a text states: '$m' -> ('USD', 1e6), "SAR '000" -> ('SAR', 1e3), 'in thousands' -> ('', 1e3)."""
    t = str(text).translate(_DIGITS).lower().replace("us$", "$").replace("ريال سعودي", "ريال")
    said = [(_CUR[m.group("c1") or m.group("c2")], m.group("s1") or m.group("s2")) for m in _UNIT.finditer(t)
            if m.group("s1") or m.group("s2") or not (_ABOUT.match(t, m.end()) or _ABOUT_IT.search(t[:m.start("c1" if m.group("c1") else "c2")]))]
    if len({c for c, _ in said}) > 1:                              # "at the budget dollar rate, EGP m" is in EGP; "USD per EUR" in neither
        said = [x for x in said if x[1]] if len({c for c, s in said if s}) == 1 else []
        if not said:
            return None
    if said:
        c, s = said[0]
        return c, _SCALE[s] if s else 1.0
    ws = t.translate(_SAME).translate(_APART).split()
    for a, w in zip(["", *ws], ws):                                # "in thousands", "بالمليون"
        w = w if a in ("in", "en") else next((w[len(p):] for p in ("بال", "ب") if w.startswith(p)), "")
        if w in _SPELT:
            return "", _SPELT[w]
    return None


CONVERTED = _phrases("converted|translated|equivalent|constant currency|in group currency|at the average rate|at average rate|at the closing rate|at closing rate|at the budget rate|at budget rate|"
                     "converti|convertie|converties|contre valeur|au taux moyen|au taux de cloture|محول|محولة|ما يعادل|بما يعادل|بسعر الصرف")


@lru_cache(maxsize=4000)
def format_unit(fmt) -> tuple:
    """((currency, scale) or None, what one shown unit stands for) of a number format: '[$€-407] #,##0' -> (('EUR', 1), 1), '#,##0 "k€"' -> (('EUR', 1e3), 1),
    '#,##0,,' -> (None, 1e6). The dollar of Excel's own currency format says nothing: it turns into the currency of whoever opens the file."""
    text = str(fmt or "").split(";")[0]
    said = re.findall(r"\[\$([^\]-]+)", text) + re.findall(r'"([^"]*)"', text) + re.findall("[€£¥₹₺]", text)
    if text in _OWN_FORMATS:
        said = []
    cur = next((u for u in (money_unit(t) for t in said) if u and u[0]), None)
    digits = re.search(r"[0#?](,+)(?![,#0?])", re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", text))
    return cur, 1e3 ** len(digits[1]) if digits else 1.0


_OWN_FORMATS = frozenset(f.split(";")[0] for f in BUILTIN_FORMATS.values())


@lru_cache(maxsize=20000)
def unit(text) -> str:
    """'pct', 'bps', 'x', 'days', 'time', 'count' or 'money' for a unit cell ('%', 'x', 'days', '$m'), else ''."""
    t = " ".join(str(text).translate(_DIGITS).lower().strip(" ()[]").split())
    if not t or len(t) > 24:
        return ""
    if t in ("%", "pct", "percent", "per cent", "% p.a.", "% pa", "%/yr", "% per year", "pourcent", "نسبة", "٪", "% of revenue", "% of sales", "ratio %", "decimal"):
        return "pct"
    if t in ("bps", "bp", "basis points", "pb"):
        return "bps"
    if t in ("x", "times", "multiple", "ratio", "fois", "مرة", "×"):
        return "x"
    if t in ("days", "day", "jours", "يوم", "ايام"):
        return "days"
    if t in ("months", "month", "mois", "years", "year", "yrs", "weeks", "ans", "شهر", "سنة", "اسبوع", "date", "yyyy", "#", "no.", "number", "units", "count", "switch", "flag", "1/0",
             "m", "k", "mn", "bn", "million", "millions", "thousand", "thousands", "fte", "sqm", "m2", "tonnes", "kt", "mt", "mwh", "gwh", "mw", "unit", "unites", "عدد", "وحدة"):
        return "count"
    m = _UNIT.search(t)                                           # "$m", "SAR '000", not "Revenue ($m)"
    left = (t[:m.start()] + " " + t[m.end():] if m else t).translate(_APART).split()
    return "money" if (m or money_unit(t)) and not set(left) - {"in", "en", "of", "de"} - (set() if m else set(_SPELT) | {"amounts", "figures"} | set(left[-1:])) else ""
