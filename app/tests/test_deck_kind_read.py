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
    # people meet in a workshop to work: only one on a skill trains them
    "Slides for our strategy workshop next week: where we stand, 3 priorities for 2026",
    "Deck for our annual planning workshop. Revenue was $40m in 2025, up 11%, operating margin 12%. Plan for 2026 is $48m.",
    "Slides for the risk workshop",
    "Workshop on the merger integration plan",
    "Workshop on writing our 2026 roadmap",
    "Workshop on handling supply chain risk",
    "Presentation for an innovation workshop: 5 ideas ranked by return",
    "Deck for our strategy workshop on 2026 priorities: revenue $40m, margin 12%",
    "Show managers how much overtime costs us",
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
    # "for a class" is also how "for a deal", "for a separation", "for a page" and "for queues" begin
    "عرض لصفقة الاستحواذ على مصنع أسمنت في أسوان. الثمن 40 مليون دولار، والإيرادات 62 مليون دولار، وربح التشغيل 7 ملايين دولار. 8 شرائح.",
    "عرض لصفقة الاندماج بين البنكين",
    "عرض لفصل قطاع التجزئة عن الشركة الأم. إيراد القطاع 900 مليون جنيه وهامشه 6%، وتكلفة الفصل 45 مليون جنيه. 8 شرائح.",
    "عرض لفصل النفايات في المدينة",
    "عرض لصفحة الشركة الجديدة على الإنترنت",
    "عرض لصفوف الانتظار في المستشفى",
    "عرض لصف السيارات في المول",
    "عرض للصف الأول من القيادات في الشركة",
    "عرض حصة شركتنا عن عام 2025",
    "عرض لتخرج 12 شركة ناشئة من المسرعة",
    "عرض لتخرج الدفعة الأولى من حاضنة الشركات",
    "عرض لعيد ميلاد الشركة العاشر",
    "عرض لطلاب الجامعة عن فرص التوظيف في شركتنا",
    "عرض لورشة عمل عن دمج الفرق بعد الاندماج",
    "درس لمجلس الإدارة من أزمة 2008",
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
    ("Slides for a workshop for managers on giving feedback", "training"),
    ("Workshop on time management", "training"),
    ("First aid workshop for volunteers", "training"),
    ("Slides for our onboarding workshop for new hires", "training"),
    ("عرض لورشة عمل عن مهارات التواصل", "training"),
    ("عرض لصفي عن الكواكب", "teaching"),
    ("عرض للصف الثامن عن البناء الضوئي", "teaching"),
    ("عرض لصف العلوم عن البراكين", "teaching"),
    ("شرائح لفصلي عن التاريخ الإسلامي", "teaching"),
    ("عرض عن الكواكب لطلاب الصف الرابع", "teaching"),
    ("اعمل حصة للصف الثالث عن الكسور", "teaching"),
    ("اعمل عرضا لطلاب الصف السابع عن النسبة المئوية. تاجر ربح 20 جنيها من بيع قميص.", "teaching"),
    ("اشرح دورة الماء للأطفال", "teaching"),
    ("عرض لحفل زفاف ليلى وعمر، التقيا في شركة اتصالات عام 2016", "occasion"),
    ("شرائح لتخرجي من كلية الهندسة", "occasion"),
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


def test_a_session_the_words_misread_is_put_right_by_the_reading():
    """ "Training" was forced on the model that read a strategy workshop as an update or an explanation."""
    session = next(b for b, k in IS if k == "training")
    assert [_reads(session, k) for k in ("explainer", "update", "decision", "training")] == ["explainer", "update", "decision", "training"]
    lesson, pitch = next(b for b, k in IS if k == "teaching"), next(b for b, k in IS if k == "pitch")
    assert _reads(lesson, "explainer") == "explainer" and _reads(pitch, "explainer") == "pitch"


@pytest.mark.parametrize("plain,own", [
    ("Make a market overview of data centres in the GCC with the latest figures",
     "I need a market overview of data centres in the GCC with the latest figures"),
    ("Make a deck about climate change in Egypt", "I need a deck about climate change in Egypt"),
    ("Make a deck about climate change in Egypt", "I need a deck about climate change in Egypt. My boss will read it on Monday."),
    ("Make a deck about climate change in Egypt", "I need a deck about climate change in Egypt. We have never covered it before."),
    ("Presentation on the EV market in Saudi Arabia. Research it, to present live",
     "Can you make us a presentation on the EV market in Saudi Arabia? Research it, to present live"),
    ("Growth strategy deck for a coffee chain in Riyadh", "Make a growth strategy deck for our coffee chain in Riyadh"),
    ("Growth strategy deck for a coffee chain in Riyadh", "Growth deck for our coffee chain. We have 12 shops and want 40 by 2030."),
    ("Business plan for a kids clothing brand in Cairo", "Business plan for our kids clothing brand in Cairo"),
    ("Go-to-market plan for a startup", "Go-to-market plan for my startup"),
    ("Competitor analysis for a bank against its 5 rivals. Use the web", "Competitor analysis for our bank against its 5 rivals. Use the web"),
    ("Slides about new parking rules", "Slides about our new parking rules"),
])
def test_i_and_our_in_the_asking_do_not_shorten_a_deck(plain, own):
    from engines.forge import brief as BR
    assert BR.slide_count(BR.complete(own)) == BR.slide_count(BR.complete(plain)) >= 8


def test_a_team_with_little_to_tell_still_gets_a_short_deck():
    from engines.forge import brief as BR
    few = "Make a deck for the all-hands on our move. We moved the head office to Riyadh in May. 40 people moved. The lease is 5 years."
    many = few + " We kept 9 of 11 suppliers. Rent fell 18%. 3 teams share a floor. The canteen seats 60. Parking has 25 places."
    # 8 at most, not 6: it is a ceiling, and a business deck cut to 5 or 6 lost what the request did not think to tell
    assert BR.slide_count(BR.complete(few)) == 8 < BR.slide_count(BR.complete(many)) and BR.ceiling(BR.complete(few))


@pytest.mark.parametrize("brief", [
    "Make a long, detailed deck about our city's water system. 38 towns, 2 plants.",
    "I need a comprehensive deck on our supply chain resilience. We have 40 suppliers in 12 countries.",
    "Deep dive on our customer service: 40 agents, 1,200 calls a day, 6 minutes wait. Full detail please.",
    "Prepare a detailed board deck about our AI programme. Budget is $4m, 12 use cases, 3 live.",
    "Make an in-depth deck on our office move. We moved in May. 40 people moved. The lease is 5 years.",
    "We are a logistics firm with 900 trucks in 4 countries. Explain electric trucks to our leadership: costs, range, charging.",
    "We are a bank with 200 branches. We employ 9,000 people. Explain open banking to our managers.",
    "Our fleet drove 2m km. Fuel cost us $4m. We bought 3 vans. Explain electric trucks to our leadership.",
    "Make a deck on our digital transformation. We have 3 plants and 400 staff.",
    "Make a deck on our office move, covering the reasons, the cost and the new floor plan. We moved in May.",
])
def test_a_deck_asked_for_in_detail_or_on_a_wider_subject_is_not_cut(brief):
    """Two figures about the firm ("38 towns, 2 plants") were read as all there is to say: a long deck got five slides."""
    from engines.forge import brief as BR
    assert BR.slide_count(BR.complete(brief)) == 12


def test_not_too_long_is_no_request_for_a_long_deck():
    from engines.forge import brief as BR
    t = "Make a deck on our office move, not too detailed. We moved in May. How long it takes to settle is open. 40 people moved."
    assert BR.slide_count(BR.complete(t)) == 8


@pytest.mark.parametrize("brief,figure", [
    ("Project update for the Aswan plant. Costs so far are $14m. 3 of 5 lines run. End with a request for another $6m to finish "
     "lines 4 and 5 by June 2027. 4 slides.", "$6m"),
    ("Board update for Nile Foods. Revenue was EGP 1,240m in 2025. Finish with the ask: approve EGP 45m for the Assiut line.", "EGP 45m"),
    ("Slides on our donations drive. We raised $18,000 from 240 people. End with the target of $25,000 by December 2027.", "$25,000"),
    ("Update on the clinic. 12 rooms are open. Close the deck with 3 next steps and the $2.5m we need.", "$2.5m"),
])
def test_a_figure_in_the_ending_asked_for_is_given(brief, figure):
    """The ending was dropped from the facts with its figures, so the slide that carried it was told to write [GAP]."""
    from engines.forge import build as B
    facts = B.facts_from_brief(brief, brief)
    holds = [f["id"] for f in facts if figure in f["text"]]
    assert holds and not any(f["text"].lower().startswith(("end with", "finish with", "close the")) for f in facts), facts
    slide = {"archetype": "grid", "title": f"We ask for {figure}", "title_prov": holds, "parts": [{"type": "text", "lead": figure, "prov": holds}]}
    assert B.number_checks([slide], facts, B.load_rules()) == {}


@pytest.mark.parametrize("end", ["End with 3 quiz questions", "Close with a 5-minute Q&A", "Finish with 2 slides of photos", "End with a toast"])
def test_a_count_of_what_the_ending_holds_is_no_fact(end):
    from engines.forge import build as B
    texts = [f["text"] for f in B.facts_from_brief(f"Update on the clinic. 12 rooms are open. {end}.")]
    assert texts == ["Update on the clinic.", "12 rooms are open."]


def test_an_ending_keeps_its_decimals():
    """ "End with a request for $2.5m" was planned as an ending on "a request for $2"."""
    from engines.forge import occasion as OC
    assert OC.ending("Update on the clinic. End with a request for $2.5m by June 2027. 4 slides.") == "a request for $2.5m by June 2027"


def test_a_class_or_a_session_has_no_board_and_a_strategy_workshop_no_students():
    from engines.forge import brief as BR
    for t in ("عرض للصف الثامن عن البناء الضوئي", "Workshop on time management"):
        assert "Leadership or board" not in BR.complete(t) and BR.recommend(t)["audience"] == "Students or a training"
    got = BR.recommend("Slides for the risk workshop")
    assert got["audience"] != "Students or a training" and got["density"] == "read"


def test_a_choice_of_providers_is_planned_as_a_choice(tmp_path, deck_env):  # noqa: F811
    s, u = _prompts(deck_env, tmp_path, DECIDES[0], 8)[0]
    text = s + "\n" + u
    assert "this one is not for business" not in text and "Nobody is asked to fund" not in text
    assert "The options compared on the same measures" in text and "A case to practise on" not in text


WORKSHOP = next(b for b in BUSINESS if "planning workshop" in b)
DEAL = next(b for b in ARABIC_BUSINESS if "أسوان" in b)


@pytest.mark.parametrize("brief", [BUSINESS[0], ARABIC_BUSINESS[0], WORKSHOP, DEAL])
def test_a_business_deck_keeps_its_summary_and_its_sources(tmp_path, deck_env, brief):  # noqa: F811
    seen = _prompts(deck_env, tmp_path, brief, 8)
    text = "\n".join(seen[0])
    assert "it is a lesson" not in text and "The mistake people often make" not in text
    assert "it is a training session" not in text and "A case to practise on" not in text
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
