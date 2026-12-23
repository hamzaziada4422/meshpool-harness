"""Which way an axis runs. Most run from low to high; a writer may turn one round ("Relative share, high -> low", "Unit
cost, 60 -> 10", "Effort, hard -> easy"), and then what has the most of it stands at the axis's start, not at its end."""
from __future__ import annotations

import re


def _rx(*words) -> re.Pattern:
    return re.compile(r"(?i)(?<!\w)(?:" + "|".join(w.replace(" ", "|") for w in words) + r")(?!\w)")


# the end where there is most of a thing, and the end where there is least of it
_MUCH = _rx("high higher highest large larger largest big bigger biggest many much more most long longer longest strong stronger strongest wide deep",
            "heavy rich good better best great major likely certain frequent severe critical catastrophic", "مرتفع مرتفعة عال عالي عالية أعلى الأعلى كبير كبيرة أكبر الأكبر كثير كثيرة أكثر الأكثر قوي قوية طويل طويلة جيد جيدة")
_LITTLE = _rx("low lower lowest small smaller smallest few fewer little less least short shorter shortest weak weaker weakest narrow shallow light thin",
              "poor bad worse worst minor minimal none zero unlikely rare negligible", "منخفض منخفضة أدنى الأدنى صغير صغيرة أصغر الأصغر قليل قليلة أقل الأقل ضعيف ضعيفة قصير قصيرة سيئ سيئة")
# a burden (effort, cost, risk, time) grows from its easy end to its hard end; what is the reverse of a burden the other way
_HARD = _rx("hard harder hardest difficult complex costly costlier expensive dear slow slower slowest risky riskier dangerous",
            "صعب صعبة معقد معقدة مكلف مكلفة غالي غالية بطيء بطيئة خطر خطرة")
_EASY = _rx("easy easier easiest simple simpler cheap cheaper cheapest fast faster fastest quick quicker quickest safe safer safest",
            "سهل سهلة بسيط بسيطة رخيص رخيصة سريع سريعة آمن آمنة")
_BURDEN = _rx("effort difficulty complexity cost costs price prices spend expense risk risks time duration delay weeks months days", "الجهد جهد الصعوبة صعوبة التعقيد التكلفة تكلفة"
              " السعر سعر المخاطر مخاطر الخطر الوقت وقت المدة مدة")
_RELIEF = _rx("ease speed safety simplicity affordability feasibility saved saving savings competitiveness reduction control advantage", "السهولة سهولة السرعة سرعة الأمان الوفر توفير")
_ORDER = _rx("rank ranking priority place position tier order", "الترتيب ترتيب الأولوية أولوية المركز")


def is_end(word: str) -> bool:
    """A word for one end of an axis: "low", "hard", "very long"."""
    return len(word.split()) <= 3 and any(rx.search(word) for rx in (_MUCH, _LITTLE, _HARD, _EASY))


def turned(label: str, low: str, high: str, figures: bool = True) -> bool:
    """Whether the words at an axis's two ends say that it runs from the most of its measure to the least. figures: its
    values are numbers (place 1 in a ranking or a list of priorities is the first, whatever the words at the ends)."""
    if figures and _ORDER.search(label):
        return False
    burden = bool(_BURDEN.search(label)) and not _RELIEF.search(label)

    def runs(least, most):
        up = least.search(low) and most.search(high)
        down = most.search(low) and least.search(high)
        return 0 if bool(up) == bool(down) else 1 if up else -1
    way = runs(_LITTLE, _MUCH)
    if way:                                              # "Ease: high effort -> low effort": the ends name the reverse of the measure
        other = _BURDEN.search(low) and _BURDEN.search(high) and not burden
        return way < 0 and not other or way > 0 and bool(other and _RELIEF.search(label))
    way = runs(_EASY, _HARD)
    return way < 0 and burden or way > 0 and not burden and bool(_RELIEF.search(label))
