"""The Arabic and English statement line dictionary: every wording of a line maps to the same standard line, and a label it
does not know is left unmapped rather than forced."""
import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import statement_checks as SC  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _load():
    argv = sys.argv
    sys.argv = [argv[0], str(ROOT / "testkit" / "ocr" / "_unused")]
    sys.path.insert(0, str(ROOT / "testkit" / "ocr"))
    try:
        spec = importlib.util.spec_from_file_location("mk_degraded_labels", ROOT / "testkit" / "ocr" / "make_degraded.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.argv = argv
        sys.path.remove(str(ROOT / "testkit" / "ocr"))


MD = _load()
ROWS = [r for _, _, rows in MD.MF.STMT.values() for r in rows]


def test_every_arabic_wording_maps_to_the_line_its_english_label_does():
    bad = []
    for kind, en, ar, _a, _b in ROWS:
        want = SC.role_of(en)
        for label in {ar, MD.ALT.get(en, ar)}:
            if SC.role_of(label) != want:
                bad.append((en, label, want, SC.role_of(label)))
    assert not bad, bad


# (label, role): wording seen in IFRS and Saudi SOCPA statements
EXTRA = [
    ("الإيرادات", "revenue"), ("إيرادات التشغيل", "revenue"), ("صافي المبيعات", "revenue"), ("المبيعات", "revenue"),
    ("تكلفة الإيرادات", "cogs"), ("تكلفة المبيعات", "cogs"), ("مجمل الربح", "gross_profit"), ("إجمالي الربح", "gross_profit"),
    ("مصاريف إدارية وعمومية", "sga"), ("مصاريف بيع وتسويق", "sga"), ("الربح التشغيلي", "operating_income"),
    ("الدخل من العمليات", "operating_income"), ("الربح من العمليات", "operating_income"), ("صافي الربح", "net_income"),
    ("صافي الدخل", "net_income"), ("ربح السنة", "net_income"), ("صافي ربح السنة", "net_income"),
    ("الدخل قبل الزكاة وضريبة الدخل", "pretax_income"), ("الزكاة وضريبة الدخل", "income_tax"), ("أعباء تمويلية", "interest_expense"),
    ("الموجودات المتداولة", ""), ("مجموع الموجودات المتداولة", "total_current_assets"), ("إجمالي الأصول المتداولة", "total_current_assets"),
    ("النقد وما في حكمه", "cash"), ("النقد في الصندوق ولدى البنوك", "cash"), ("الذمم المدينة", "receivables"),
    ("ذمم مدينة تجارية وأخرى", "receivables"), ("المخزون", "inventory"), ("مخزون", "inventory"), ("بضاعة", "inventory"),
    ("الممتلكات والآلات والمعدات", "ppe"), ("ممتلكات ومصانع ومعدات", "ppe"), ("الممتلكات والمعدات", "ppe"),
    ("موجودات غير ملموسة", "intangibles"), ("الشهرة", "intangibles"), ("مجموع الموجودات", "total_assets"), ("إجمالي الأصول", "total_assets"),
    ("الذمم الدائنة", "payables"), ("دائنون تجاريون", "payables"), ("مجموع المطلوبات المتداولة", "total_current_liabilities"),
    ("إجمالي الخصوم المتداولة", "total_current_liabilities"), ("قروض طويلة الأجل", "long_debt"), ("الجزء المتداول من القروض", "short_debt"),
    ("التزامات عقود الإيجار", "lease_liab"), ("مكافأة نهاية الخدمة", "employee_benefits"), ("منافع الموظفين", "employee_benefits"),
    ("مجموع المطلوبات", "total_liabilities"), ("إجمالي الخصوم", "total_liabilities"), ("رأس المال", "share_capital"),
    ("الاحتياطي النظامي", "reserves"), ("الأرباح المبقاة", "retained_earnings"), ("أرباح مدورة", "retained_earnings"),
    ("حقوق المساهمين", ""), ("مجموع حقوق المساهمين", "total_equity"), ("إجمالي حقوق الملكية", "total_equity"),
    ("مجموع المطلوبات وحقوق المساهمين", "total_liab_equity"), ("إجمالي المطلوبات وحقوق الملكية", "total_liab_equity"),
    ("صافي النقد الناتج من الأنشطة التشغيلية", "cfo"), ("صافي التدفقات النقدية من الأنشطة التشغيلية", "cfo"),
    ("صافي النقد المستخدم في الأنشطة الاستثمارية", "cfi"), ("صافي النقد المستخدم في الأنشطة التمويلية", "cff"),
    ("إضافات إلى ممتلكات ومصانع ومعدات", "capex"), ("شراء ممتلكات وآلات ومعدات", "capex"), ("المدفوع لشراء ممتلكات ومعدات", "capex"),
    ("توزيعات أرباح مدفوعة", "dividends"), ("صافي التغير في النقد وما في حكمه", "net_change_cash"),
    ("النقد وما في حكمه في بداية السنة", "cash_begin"), ("النقد وما في حكمه في نهاية السنة", "cash_end"),
    ("ربحية السهم", "eps"), ("ربح السهم الأساسي", "eps"),
    ("Revenue from contracts with customers", "revenue"), ("Net sales", "revenue"), ("Cost of revenues", "cogs"),
    ("Selling, general and administrative expenses", "sga"), ("Profit from operations", "operating_income"),
    ("Zakat and income tax", "income_tax"), ("Trade and other receivables", "receivables"), ("Goodwill", "intangibles"),
    ("Employees' end of service benefits", "employee_benefits"), ("Lease liabilities", "lease_liab"),
    ("Statutory reserve", "reserves"), ("Retained earnings", "retained_earnings"),
]


@pytest.mark.parametrize("label,role", EXTRA)
def test_known_wordings(label, role):
    assert SC.role_of(label) == role


@pytest.mark.parametrize("label", ["مصاريف متنوعة أخرى", "ملاحظات"])
def test_an_unfamiliar_line_is_left_unmapped_not_forced(label):
    assert SC.role_of(label) == ""


# owner-approved change (PR #58): the DCF keeps finance income, associates and other gains out of EBIT, so these
# lines now map to their own roles instead of being left unmapped; they are still never revenue
@pytest.mark.parametrize("label,role", [("Other gains", "other_income"), ("Share of results of associates", "associates_income"),
                                        ("الحصة في نتائج شركات زميلة", "associates_income"),
                                        ("حصة في نتائج الشركات الزميلة", "associates_income"),
                                        ("Interest income", "finance_income")])
def test_non_operating_lines_map_to_their_own_roles(label, role):
    assert SC.role_of(label) == role


@pytest.mark.parametrize("label", ["إيرادات أخرى", "إيرادات أخرى غير تشغيلية", "Other revenue", "Interest income", "Non-operating revenue"])
def test_other_income_is_never_mistaken_for_revenue(label):
    assert SC.role_of(label) in ("other_income", "finance_income", "")     # never "revenue"
