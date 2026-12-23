"""Which decks are a pitch, a lesson, a training day or a family occasion, and which only speak of one. The first reading
looked for the words anywhere: a choice of training providers was planned as a training session, a business plan for a
children's clothing brand as a lesson, a cemetery operator's results as a family occasion, an explanation of an IPO as a
pitch. The kind is now read from what the request asks to be made and for whom (engines/forge/occasion_read.py)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from engines.forge import frame as FR  # noqa: E402
from engines.forge import intent as IN  # noqa: E402
from test_deck_story import _prompts  # noqa: E402
from test_slides_resume import deck_env  # noqa: E402,F401

DECIDES = [
    "Decide between two training course providers for our 400 staff. Alpha costs $120k a year and 91% of learners pass; Beta "
    "costs $80k a year and 84% pass. 8 slides.",
    "Decide between two training course providers. 8 slides",
    "Make a deck comparing two providers for our staff training course and choose one",
    "Which onboarding pack vendor to pick: options, cost and risk",
    "Budget options for the school's meals for children: choose one",
    "Choose between two memorial designs for the town square, costs and risks",
    "Acme is raising $20m. Decide if we invest",
    "Slides for our training day: which of three venues to choose, options and cost",
    "Present the pros and cons of buying laptops for our students and recommend one",
    "Should we raise a seed round or take a bank loan?",
    "How to raise $5m without diluting: options for the board",
    "Board paper: should we close the funeral business? Options and a recommendation",
    "Which venue for our wedding? Compare three options on cost and pick one",
    "Decide whether to buy a funeral home group for $40m",
    "Compare three onboarding course suppliers and recommend one",
    "Retirement planning options for our employees",
    "Memo on Acme's pitch deck for our investment committee",
    "Presentation for my MBA class on Netflix's strategy: options and recommendation",
    "Pitch deck review: should we invest in Acme?",
]
BUSINESS = [
    "Business plan for a kids clothing brand in Cairo: 12 stores by 2028, revenue EGP 90m, gross margin 48%, needs EGP 25m. 9 slides.",
    "Market entry strategy for children's books in Saudi Arabia",
    "Go-to-market plan for a kids' learning app",
    "Pricing review for our software for students",
    "Investor deck for a kids education company",
    "Market sizing for diapers for children in Egypt",
    "Due diligence on a nursery chain for children",
    "Product launch: a new snack for kids, price and margin",
    "Growth strategy for a chain of kids play centres",
    "Marketing plan for a toy for children",
    "Revenue plan for an app for students",
    "Business case for a new building for students",
    "Costs of the student loans programme for undergraduates and what to do",
    "Review of our school presentation software market",
    "Deck on dental services for children in rural clinics",
    "Presentation on a mobile bank account for students",
    "Deck for a kids clothing brand",
    "Slides on our school project portfolio: 14 sites, 3 behind",
    "Deck on laptops for our students",
    "Make a deck about the birthday paradox",
    "Deck on the 50th anniversary of the moon landing",
    "Explain the Lincoln Memorial and how it was built",
    "Make a deck on funeral rites in ancient Egypt",
    "Company strategy for a birthday card maker",
    "Deck on what our wedding packages bring in",
    "Make a deck on memorial park performance for trustees",
    "Slides for our company's 50th anniversary: how the firm grew",
    "Deck on graduation rates in Egypt",
    "Presentation about our wedding bookings",
    "Explain how companies use an IPO to raise capital. 7 slides.",
    "How does a seed round work? A deck for new founders",
    "Plan to raise 3 warehouses' throughput",
    "Our costs are rising; plan to raise 10% more per customer",
    "The company is raising $300m in bonds; explain the terms to bondholders",
    "We are raising $300m in bonds; explain the terms to bondholders",
    "We are raising prices by 5%: what customers will do",
    "Annual report deck for a charity that is raising money for schools",
    "Explain what makes a good pitch deck",
    "Deck on how to raise money for a start-up",
    "Competitor analysis of our sales deck",
    "Market overview of the online course and training course market in KSA",
    "Deck on the cost of our training day",
    "Proposal for a training programme for our drivers",
    "Engagement deck: employee engagement scores fell to 61%",
    "Slides for our engagement with the ministry",
    "Slides for the retirement of the Suez plant in 2027",
    "One lesson for our board from the recall",
    "Sales deck for Q3: revenue by region",
    "Presentation for students on how to apply for the scholarship",
    "Workshop deck for the client: agree the scope",
    "Why switch to our servers? A cost comparison",
]
OTHER = [
    ("Customer churn at our tutoring company for students, why did it rise?", "diagnosis"),
    ("Diagnose why graduation numbers fell at our university from 80% to 71%", "diagnosis"),
    ("Make a deck on our sales pitch win rate: why did it fall from 40% to 28%?", "diagnosis"),
    ("Why did our training day attendance fall?", "diagnosis"),
    ("Why are our customers' kids leaving our classes for children?", "diagnosis"),
    ("Results: FY2025 full year results for the memorial park operator", "results"),
    ("FY2025 full year results of the memorial park operator Everrest: revenue $42m, up 8%.", "results"),
    ("Results for the wedding halls group: FY2025 results, revenue up 9%", "results"),
    ("Update on the wedding season at our hotels: bookings up 20%", "update"),
    ("Quarterly update on graduation ceremony logistics", "update"),
    ("Update on our graduation ceremony: 40 more guests than planned", "update"),
    ("Q3 update on our training course completion: 82% done, 4 sites behind", "update"),
    ("Q3 update for the leadership team on our training course completion: 82% done against a 90% target.", "update"),
    ("Company update for the all-hands: our 10th anniversary year, revenue up 12%", "update"),
    ("Update for parents on the new school building", "update"),
]
# market share, sales share by channel, student transport, a choice of supplier: business decks in Arabic
ARABIC_BUSINESS = [
    "عرض عن حصة الشركة من السوق في الربع الثالث 2025: الحصة 31% مقابل 27% قبل عام، والإيرادات 420 مليون جنيه، والمنافس الأول 35%. 8 شرائح.",
    "نتائج الربع الثالث وحصة الشركة من السوق",
    "ما حصة كل قناة من المبيعات؟ قارن القنوات",
    "حصة السوق للمصانع الثلاثة في مصر وتوصية للإدارة",
    "خطة التوسع لشركة نقل الطلاب، 40 حافلة وإيراد 12 مليون",
    "هل نشتري حافلات جديدة للطلاب؟ قارن الخيارات",
    "قرار: اختيار مورد لورشة عمل الموظفين",
    "خطة عمل لتطبيق تعليم للطلاب",
    "تحديث عن حصة السوق للربع الثالث",
    "عرض عن سوق حفلات الزفاف في مصر",
    "عرض عن تكلفة تدريب الموظفين في الشركة",
    "عرض للمستثمرين عن نتائج الربع الثالث",
    "عرض عن مبيعات قاعات الزفاف",
    "عرض عن حصة في السوق السعودي",
]
IS = [
    ("Make a slideshow for our wedding reception: Leila and Omar. We met in 2016. End with a toast.", "occasion"),
    ("A slideshow for my grandmother's memorial. Rose Adler, 1934 to 2025, chose nursing at 17 and ran a care business.", "occasion"),
    ("Slides for Margaret's retirement dinner. She joined ward 6 in 1987. End with a toast.", "occasion"),
    ("Create a wedding slideshow for Leila and Omar", "occasion"),
    ("Presentation about my grandparents' golden anniversary", "occasion"),
    ("Birthday slides for my son Adam, who turns 7", "occasion"),
    ("Slideshow for Emma's 30th birthday party", "occasion"),
    ("I need a presentation for my sister's wedding next month", "occasion"),
    ("My dad's funeral is on Friday. Make a slideshow of his life.", "occasion"),
    ("Slides for the graduation party of my daughter Mona", "occasion"),
    ("Slides for my dad's 60th", "occasion"),
    ("Create a PowerPoint presentation for the user's sister's wedding: Leila and Omar", "occasion"),
    ("Investor deck for our clinic group: 12 clinics, revenue $8m, raising $5m for 6 more", "pitch"),
    ("Presentation for high school students about volcanoes", "teaching"),
    ("Farewell deck for our colleague Sam, who leaves after 9 years", "occasion"),
    ("Slides for my brother's engagement party", "occasion"),
    ("Make a presentation for my year 8 biology class about how photosynthesis works. Why do plants need light?", "teaching"),
    ("Slides about volcanoes for my grade 5 pupils", "teaching"),
    ("Deck for kids about how bees make honey", "teaching"),
    ("A lesson on compound interest for year 10", "teaching"),
    ("A lesson plan about photosynthesis", "teaching"),
    ("Lecture slides on market structures for my economics students", "teaching"),
    ("Teach my kids about money", "teaching"),
    ("Explain fractions to my year 4 class", "teaching"),
    ("My school presentation on the pyramids, 6 slides", "teaching"),
    ("Training day slides for new warehouse staff on manual handling. Last year we had 14 incidents.", "training"),
    ("Safety induction for new warehouse starters", "training"),
    ("Onboarding deck for new hires at our clinic", "training"),
    ("Make a training presentation for our cashiers on how to choose the right till", "training"),
    ("Slides to train our new drivers on winter roads", "training"),
    ("Slides for a workshop on giving feedback", "training"),
    ("Pitch deck for seed investors for Tidepool. We are raising $2.5m to reach 150 towns.", "pitch"),
    ("Deck for investors: our start-up is raising $3m", "pitch"),
    ("We're raising a seed round for our bakery app. Make the slides.", "pitch"),
    ("Deck to get investors to put $2m in our company", "pitch"),
    ("Tidepool, flood alerts for towns. Tidepool is raising $2m. Make a deck for angel investors.", "pitch"),
    ("Sales deck for hotel owners: why switch to our linen service", "sales"),
    ("Convince hotel owners to switch to our linen service", "sales"),
    ("اعمل عرض لحفل زفاف أختي", "occasion"),
    ("اعمل عرضا لحفل زفاف ليلى وعمر. التقيا عام 2016.", "occasion"),
    ("اعمل عرضا عن حفل تخرج ليلى من كلية الطب في جامعة القاهرة.", "occasion"),
    ("شرائح لعيد ميلاد ابنتي", "occasion"),
    ("درس عن دورة الماء للصف الخامس", "teaching"),
    ("عرض لطلاب الصف الثامن عن البناء الضوئي", "teaching"),
    ("حصة علوم عن البراكين", "teaching"),
    ("عرض تدريب الموظفين الجدد على السلامة", "training"),
    ("شرائح لدورة تدريبية عن الإسعافات الأولية", "training"),
    ("عرض للمستثمرين لجمع ٢ مليون دولار", "pitch"),
]


@pytest.mark.parametrize("brief", DECIDES)
def test_a_choice_is_a_decision_whatever_it_is_about(brief):
    assert FR.kind_of(brief) == "decision"


@pytest.mark.parametrize("brief", BUSINESS)
def test_a_business_or_a_subject_is_not_the_occasion_it_names(brief):
    assert FR.kind_of(brief) == "explainer"


@pytest.mark.parametrize("brief,kind", OTHER)
def test_results_updates_and_diagnoses_stay_what_they_are(brief, kind):
    assert FR.kind_of(brief) == kind


@pytest.mark.parametrize("brief", ARABIC_BUSINESS)
def test_an_arabic_business_deck_is_no_lesson(brief):
    assert FR.kind_of(brief) not in IN._OCCASIONS


@pytest.mark.parametrize("brief,kind", IS)
def test_the_real_ones_are_still_recognised(brief, kind):
    assert FR.kind_of(brief) == kind


def test_the_people_a_choice_affects_are_not_its_reader():
    """ "Decide between two providers for our 400 staff" was written for "our 400 staff"."""
    from engines.forge import occasion as OC
    assert OC.reader(DECIDES[0]) == ""
    assert OC.reader("Pricing review for our software for students") == ""
    assert OC.reader("Update for parents on the new school building") == "parents"
    assert OC.reader("Slides about volcanoes for my grade 5 pupils") == "my grade 5 pupils"


def _reads(brief, model_kind):
    got = {"question": "What should we do about this now?", "must_answer": ["What is it?", "What does it cost?"], "kind": model_kind}
    return IN.read(lambda *_: got, brief, FR.kind_of(brief))["kind"]


def test_the_reading_of_the_request_may_correct_the_words():
    """The rules' occasion was forced on the model that read the request, so a misreading could not be put right."""
    lesson, wedding = next(b for b, k in IS if k == "teaching"), IS[0][0]
    assert _reads(lesson, "decision") == "decision" and _reads(lesson, "results") == "results"
    assert _reads(wedding, "explainer") == "occasion" and _reads(lesson, "diagnosis") == "teaching"


def test_a_choice_of_providers_is_planned_as_a_choice(tmp_path, deck_env):  # noqa: F811
    s, u = _prompts(deck_env, tmp_path, DECIDES[0], 8)[0]
    text = s + "\n" + u
    assert "this one is not for business" not in text and "Nobody is asked to fund" not in text
    assert "The options compared on the same measures" in text and "A case to practise on" not in text


@pytest.mark.parametrize("brief", [BUSINESS[0], ARABIC_BUSINESS[0]])
def test_a_business_deck_keeps_its_summary_and_its_sources(tmp_path, deck_env, brief):  # noqa: F811
    seen = _prompts(deck_env, tmp_path, brief, 8)
    text = "\n".join(seen[0])
    assert "it is a lesson" not in text and "The mistake people often make" not in text
    assert "Every data slide has a source" in seen[-1][0]


def test_the_length_asked_for_is_a_length_and_no_fact():
    """ "8 slides." became fact F4 of the deck, and the Arabic for it was not read: twelve slides were planned."""
    from engines.forge import brief as BR
    from engines.forge import build as B
    texts = [f["text"] for f in B.facts_from_brief(DECIDES[0])]
    assert any("$120k" in t for t in texts) and not any("8 slides" in t for t in texts), texts
    assert BR.slide_count(ARABIC_BUSINESS[0]) == 8 and not any("شرائح" in f["text"] for f in B.facts_from_brief(ARABIC_BUSINESS[0]))
    assert BR.slide_count("عرض عن 3 شرائح من العملاء") is None


@pytest.mark.parametrize("proof", [(1, 1, 0), (0, 0, 0), (1, 0, 1, 0, 1)])
def test_a_claim_with_no_evidence_does_not_push_a_cell_over_the_title(tmp_path, proof):
    """One summary row without evidence gave the other rows' cells all the air of the page: the first ran over the title."""
    from pptx import Presentation
    from engines.forge.render import render
    points = [{"lead": f"Store group {i} opened on time", "bullets": ["From 2 stores in 2026 to 12 in 2028"] * p} for i, p in enumerate(proof, 1)]
    out = tmp_path / "d.pptx"
    render([{"archetype": "cover", "title": "Plan"}, {"archetype": "executive_summary", "title": "Twelve stores by 2028", "points": points}], str(out))
    shapes = list(Presentation(str(out)).slides[1].shapes)
    cells = [s for s in shapes if s.name.startswith("ov_ClaimCell")]
    title = next(s for s in shapes if s.has_text_frame and s.text_frame.text == "Twelve stores by 2028")
    assert len(cells) == len(proof) and len({round(c.height / 9144) for c in cells}) == 1
    assert min(c.top for c in cells) >= title.top + title.height
