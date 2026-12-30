"""The kinds of fault that whole decks showed in the check of the figures (defaults/skills/slides/deck.py): right figures that
were called wrong, and wrong ones that got through. The decks are in deck_trace_cases.py; testkit/deck_trace_bench.py measures
all of them. Each kind stands here with other sentences than the one it was found in, and with right ones that must stay silent."""
import os

import deck_trace_cases as K
import pytest

import deck as D


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _trace(files, say=(), title="How the year went", tables=(), sheets=None):
    """The trace of one slide by hand: its title, lines of words, and tables as (what stands over it, rows)."""
    parts = [("table", head, rows) for head, rows in tables] + ([("words", list(say))] if say else [])
    c = K.Case("one", "", "", {}, [(title, parts)], made="plain", source="Files of the person")
    K.write_files(os.getcwd(), files)
    path = K.make(c, os.getcwd())
    from pptx import Presentation
    with D._books_open():
        return D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())


def _wrong(t):
    return [D._wrong_said(x) for x in t.wrong]


def _states(t):
    return {x.item.shown: x.state for x in t.found}


# ------------------------------------------------------------------------------- right figures that were called wrong
@pytest.mark.parametrize("source,say", [
    ("40 volunteers, 31 of them are over 65\n", "31 of the 40 volunteers are over 65"),
    ("120 patients took part, 48 of them women\n", "48 of the 120 patients were women, most of them aged 70"),
    ("Residents: 18,420, of them 3,130 pensioners\n", "3,130 of 18,420 residents are pensioners, people over 65 who live at home"),
    ("We asked 600 members; 210 answered\n", "210 of 600 members answered, more of those under 30"),
])
def test_an_age_is_no_figure_to_look_up(here, source, say):
    """"Over 65" was held against the 40 volunteers of the source."""
    t = _trace({"n.md": source}, [say])
    assert not t.wrong, _wrong(t)
    assert not {"65", "70", "30"} & set(_states(t))


@pytest.mark.parametrize("rows,say", [
    ("Fuel (USD per tonne),842,768", "Fuel: USD 768 per tonne, 9% less than in 2024"),
    ("Orders (thousand),412,455", "Orders: 455 thousand, 10% more than in 2024"),
    ("Net debt (EUR m),31.5,28.2", "Net debt is EUR 28.2m, down from EUR 31.5m in 2024"),
    ("Price per ton (EUR),310,295", "Price per ton of EUR 295, compared with EUR 310 in 2024"),
])
def test_a_year_after_than_is_not_the_year_of_the_figure_before_it(here, rows, say):
    t = _trace({"traffic.csv": f"Metric,2024,2025\n{rows}\n"}, [say])
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("name,sign,last,wrong", [("Debt paid down", "+", 323, False), ("Loan written down", "+", 323, False), ("Debt paid down", "+", 219, True), ("Prices down", "-", 219, False)])
def test_the_sign_of_a_step_counts_for_more_than_its_name(here, name, sign, last, wrong):
    """"Debt paid down, +52" lifts the value of the equity. It was taken off, and the right total was called wrong."""
    from trace_fixture import Deck, saved
    d = Deck()
    p = d.page("The value of the equity grows", source="Deal model")
    p.bridge(p.body, [("Entry", 114.0), ("Profit", 137.0), ("Multiple", 20.0), (name, 52.0 if sign == "+" else -52.0), ("Exit", last)], title="Equity value, EUR m")
    saved(d, "b.pptx")
    assert bool(d._trace.wrong) is wrong, _wrong(d._trace)


# ------------------------------------------------------------------------------- names with a word more or less, totals, units, signs
# Each source stands with right figures that are about something near to it, and with wrong ones of the item itself.
SOURCES = {
    'sites': {'sites.csv': 'Site,Capacity (MW),Output 2025 (GWh)\nDune Point,60,132\nRed Mesa,45,98\nSalt Flat,30,61\nOld Quarry,20,39\nTotal,155,330\n'},
    'pnl': {'pnl.csv': 'Metric,2024,2025\nRevenue (EUR k),48200,51300\nProfit before tax (EUR k),2385,2715\nOperating costs (EUR k),41100,43900\n'},
    'notes': {'n.md': 'Net promoter score: 41 (2024: 36)\nDelivery within two days matters most to 62% of shoppers.\nAn inverter fault at Dune Point cost 4.1 GWh in July.\nNorthgate has 6.2% of the motor market and 4.8% of the home market.\nNew plant in Al Ain: AED 85 million, opens in March 2027.\nThe hotel has 252 rooms and 96 staff.\n'},
    'fleet': {'t.md': 'Electric vehicles make up 18% of the fleet at the end of 2025, against 11% at the end of 2024.\n'},
    'group': {'g.xlsx': K.Book({'Group': [['Harbour & Finch, trading results'], ['EUR k', '2024', '2025'], ['Net sales', 126850, 134210], ['Online sales', 19035, 23480], ['EBITDA', 10152, 12079]], 'France': [['Harbour & Finch, trading results'], ['EUR k', '2024', '2025'], ['Net sales', 31200, 33900], ['EBITDA', 2100, 2480]]})},
    'signs': {'o.csv': 'Cost,2023,2024,2025\nLoan losses,-24.5,-29.8,-37.2\nFees,18.1,19.4,20.2\n'},
    'signs 2': {'o.csv': 'Result,2023,2024,2025\nNorth,-2.5,-1.8,0.4\n'},
    'signs 2 2': {'o.csv': 'Cost,2023,2024,2025\nLoan losses,-24.5,-29.8,-37.2\n'},
    'values': {'p.csv': 'Asset,Value 31 December 2025 (EUR m)\nQuay House,48.5\nMill Yard,31.2\n'},
    'two scripts': {'m.csv': 'Category / الفئة,2025 (AED m)\nDairy / الألبان,342.5\nBakery / المخبوزات,221.8\n'},
    'regions': {'r.csv': 'Region,Stores,Sales 2025 (EUR m)\nNorth,48,61.2\nCentre,61,72.5\n'},
    'rights': {'b.md': 'The unit made EUR 12.6m in 2025.\nThe rights cost EUR 12.6k a month.\n'},
    'rights 2': {'b.csv': 'Item,2025 (EUR m)\nRevenue,12.61\nRevenue per head,0.01261\n'},
    'posts': {'q.docx': K.Doc(['Nurse vacancies fell from 58 to 41 posts over the year.'])},
    'hr': {'hr.csv': 'Team,Staff 2024,Staff 2025,Leavers 2025\nSales,120,131,14\nService,85,92,9\nTechnology,64,78,6\nTotal,269,301,29\n'},
    'french': {'ventes.csv': 'Pays;Ventes 2024 (M EUR);Ventes 2025 (M EUR)\nFrance;42,5;44,8\nBelgique;11,2;12,9\nSuisse;8,6;9,3\nTotal;62,3;67,0\n'},
    'german': {'bericht.md': 'Der Umsatz stieg von 41,2 Mio. EUR im Jahr 2024 auf 46,4 Mio. EUR im Jahr 2025.\nDas Werk in Ulm beschäftigt 380 Menschen.\nDie neue Halle kostet 12,5 Mio. EUR und öffnet im Mai 2027.\n'},
    'arabic': {'تقرير.md': 'بلغت الإيرادات 420 مليون ريال في 2025 مقابل 385 مليون ريال في 2024.\nيعمل في الشركة 1,240 موظفا.\nتبلغ حصة السوق 23% في الرياض.\n'},
    'notes 2': {'notes.md': 'Water use fell from 5.8 to 5.1 litres per bottle in 2025.\nThe pilot saved EUR 1.4m in its first year.\nChurn is 1.9% a month.\nWe run 48 lines in 7 plants.\nThe loan of EUR 125m falls due in June 2028.\nOn-time delivery was 94% in 2025, up from 91% in 2024.\nThe order book stands at EUR 212m, of which EUR 88m is for 2026.\n'},
    'beds': {'beds.xlsx': K.Book({'Hospital North': [['Ward', 'Beds', 'Patients'], ['Surgery', 45, 1820], ['Children', 30, 1410], ['Total', 75, 3230]], 'Hospital South': [['Ward', 'Beds', 'Patients'], ['Surgery', 38, 1490], ['Children', 24, 1105], ['Total', 62, 2595]]})},
    'assets': {'assets.csv': 'Asset,City,Area (sq m),Rent 2025 (EUR k)\nQuay House,Leeds,12400,3150\nMill Yard,Leeds,8300,1980\nDock 9,Hull,6100,1240\nDock 9,Leeds,5200,1010\n'},
    'clinic': {'c.md': 'The clinic saw 18,400 patients in 2025 and 16,900 in 2024.\nWaiting time fell from 21 to 14 days.\n3 in 10 patients book online.\nStaff costs are 58% of revenue.\nThe new wing cost EUR 6.4m, EUR 0.4m over budget.\nNo-shows cost EUR 210k a year.\n'},
    'bank': {'b.xlsx': K.Book({'Loans': [['Loans, USD m'], ['Segment', 'Q3 2024', 'Q3 2025'], ['Mortgages', 5240, 5610], ['Small firms', 1980, 2105], ['Consumer', 870, 815], ['Total', 8090, 8530]], 'Risk': [['Ratios'], ['Ratio', 'Q3 2024', 'Q3 2025'], ['CET1 ratio', 0.142, 0.147], ['Cost to income', 0.523, 0.498]]})},
    'telecom': {'t.csv': 'KPI,2024,2025,2026 plan\nMobile customers (m),8.2,8.7,9.1\nARPU (SAR a month),68.4,67.1,66.5\nChurn (% a month),1.6,1.4,1.3\nRevenue (SAR m),6820,7240,7600\nCapex (SAR m),1410,1350,1250\n'},
    'aid': {'n.csv': 'Programme;Budget 2025 (EUR);Spent 2025 (EUR);People reached\nWater;420000;398500;31200\nSchools;610000;587300;12800\nHealth;350000;361900;22450\nTotal;1380000;1347700;66450\n'},
    'farm': {'farm.xlsx': K.Book({'Harvest': [['Crop', 'Field', 'Area (ha)', 'Yield 2024 (t)', 'Yield 2025 (t)'], ['Wheat', 'East', 120, 840, 912], ['Barley', 'East', 60, 330, 318], ['Rape', 'West', 45, 140, 155], ['Total', '', 225, 1310, 1385]]}), 'diary.md': 'Rain in May was 84 mm.\nDiesel cost EUR 38,400, and seed EUR 21,900.\nWe sold 900 t of wheat at EUR 212 a tonne.\nTwo tractors were replaced for EUR 186,000.\n'},
    'shop': {'shop.csv': 'Month,Orders,Revenue (EUR),Returns (%)\n2025-01,1210,84700,6.1\n2025-02,1155,80200,5.8\n2025-03,1390,98100,5.2\nTotal,3755,263000,5.7\n', 'plan.md': 'The aim is 5,000 orders a quarter.\nAn order is worth EUR 70 on average.\nThe site had 98,000 visits, 3.8% of them ended in an order.\n'},
    'law': {'law.docx': K.Doc(['The firm has 46 lawyers and 19 other staff.', 'Fees came to EUR 12.4m in 2025, up from EUR 11.6m in 2024.', 'Each lawyer billed 1,460 hours in 2025.', 'Offices in Lyon (28 lawyers) and Nice (18 lawyers).'])},
    'rail': {'rail.csv': 'Ligne;Voyageurs 2024 (M);Voyageurs 2025 (M);Ponctualité 2025\nA;18,4;19,2;91,2%\nB;12,7;12,1;88,4%\nC;6,3;7,0;93,9%\n', 'note.md': 'Les travaux de la ligne B coûtent 34 M EUR et durent 14 mois.\nLe billet moyen vaut 2,40 EUR.\n'},
    'port': {'port.docx': K.Doc(['The port handled 2.4m containers in 2025.', 'Quay 3 is closed for repair until May 2026.', 'A crane costs EUR 9.5m and lasts 25 years.', 'The port employs 1,150 people, 62% of them on the quays.', 'Ships waited 11 hours on average, down from 17 hours.'])},
    'brewery': {'brew.xlsx': K.Book({'Brands': [['Brand', 'Country', 'Volume 2024 (khl)', 'Volume 2025 (khl)', 'Price (EUR per hl)'], ['Lagern', 'Austria', 820, 865, 96], ['Alt Hafen', 'Germany', 410, 388, 104], ['Bruno', 'Italy', 265, 291, 118]], 'Costs': [['Item, EUR m', '2024', '2025'], ['Malt', 21.4, 23.9], ['Glass', 17.8, 16.2], ['Energy', 9.6, 8.8], ['Total', 48.8, 48.9]]})},
    'app': {'app.md': '# Mobile app\n\n| Measure | March | June |\n|---|---|---|\n| Downloads | 41,200 | 56,800 |\n| Active users | 18,300 | 24,700 |\n| Rating | 4.1 | 4.4 |\n\nHalf of the active users open the app every day.\nSupport answered 2,310 questions, 88% of them within an hour.\n'},
    'grants': {'grant.csv': 'Grant,Holder,Amount (GBP),Ends\nOcean,Physics,1250000,2027\nSoil,Biology,840000,2026\nMemory,Medicine,2100000,2028\n', 'text.md': 'The university won 14 of 52 bids in 2025.\nA bid takes 31 days of work.\n'},
    'arabic 2': {'أرقام.csv': 'البند,2024,2025\nالمبيعات (مليون درهم),310,352\nالتكاليف (مليون درهم),228,241\nعدد الفروع,24,29\n'},
    'sites and roles': {'staff.csv': 'Site,Country,Role,Staff,Average pay (EUR k)\nLyon,France,Drivers,120,38.2\nLyon,France,Mechanics,45,42.5\nTurin,Italy,Drivers,98,34.1\nTurin,Italy,Mechanics,31,39.8\nGhent,Belgium,Drivers,64,41.0\n'},
    'tenants': {'rent.xlsx': K.Book({'Rents': [['Tenant', 'Sector', 'Floor', 'Area (sq m)', 'Rent (EUR k)', 'Until'], ['Alder Bank', 'Finance', '3', 2100, 630, '2029'], ['Birch Law', 'Legal', '5', 850, 289, '2027'], ['Cedar Labs', 'Health', '1', 3200, 768, '2031'], ['Total', '', '', 6150, 1687, '']]})},
    'shoes': {'news.md': 'The company opened 14 shops in 2025 and closed 5.\nIt sold 2.3m pairs of shoes at EUR 64 on average.\nOnline orders are 31% of sales, against 26% in 2024.\nThe Lisbon warehouse ships 9,400 parcels a day.\nEUR 18m went into new shops, EUR 7m into software.\nThe loan costs 4.2% a year.\n'},
    'trial': {'trial.docx': K.Doc(['In the trial 212 of 340 patients had less pain after 12 weeks.', 'Side effects were seen in 9% of patients on the drug and in 7% on placebo.', 'The dose was 20 mg a day.'])},
    'airline': {'air.xlsx': K.Book({'Routes': [['Route', 'Haul', 'Flights 2025', 'Load factor 2025', 'Revenue 2025 (USD m)'], ['Oslo', 'Short', 1460, 0.812, 38.4], ['Dakar', 'Long', 520, 0.774, 61.9], ['Tunis', 'Short', 980, 0.841, 22.7], ['Total', '', 2960, '', 123.0]]}), 'ops.md': 'Fuel was 31% of costs in 2025 and 35% in 2024.\nThe fleet has 28 aircraft, 6 of them leased.\nDelays cost USD 5.2m in 2025.\n'},
    'wine': {'cave.csv': 'Vin;Bouteilles 2024;Bouteilles 2025;Prix moyen (EUR)\nRouge;182000;176500;9,40\nBlanc;96500;104200;8,10\nRosé;41000;47800;6,90\nTotal;319500;328500;\n', 'cave.md': "Le domaine compte 64 hectares de vignes et 22 salariés.\nL'export pèse 37 % des ventes en 2025, contre 33 % en 2024.\nLa récolte 2025 a coûté 1,2 M EUR.\n"},
    'site in German': {'bau.docx': K.Doc(['Das Projekt kostet 84,5 Mio. EUR und dauert 30 Monate.', 'Der Rohbau war im März 2026 zu 65 % fertig.', 'Auf der Baustelle arbeiten 240 Menschen.'])},
    'insurer': {'claims.xlsx': K.Book({'Claims': [['USD k', '2023', '2024', '2025'], ['Premiums', 18200, 19650, 21300], ['Claims paid', -11900, -13100, -12700], ['Running costs', -4100, -4350, -4600], ['Result', 2200, 2200, 4000]]})},
}
# Wrong figures that still get through are not here: they are told in the output of the bench and in the notes of the package.
RIGHT = [
    ('assets', ('Rent 2025, EUR k', [['Asset', 'Rent 2025'], ['Quay House', '3,150'], ['Mill Yard', '1,980'], ['Dock 9', '2,250'], ['Dock 12', '870']])),
    ('assets', 'The rent of Quay House in Hull is EUR 940k in 2025'),
    ('assets', 'Dock 7 has 4,400 sq m'),
    ('notes', 'An inverter fault at Dune Point cost 0.9 GWh in Peru in July'),
    ('notes', '48% of shoppers in Spain say delivery within two days matters most'),
    ('notes', '48% of Zenith shoppers say delivery within two days matters most'),
    ('sites', 'Capacity of 65 MW stands ready at two sites'),
    ('sites', 'Capacity rose by 12 MW, and 105 MW is in the south'),
    ('sites', '**Dune Point:** capacity is 75 MW after the works'),
    ('sites', 'The capacity of the rivals is 210 MW'),
    ('sites', 'Capacity, three sites: 95 MW'),
    ('sites', 'Capacity: 210 MW', 'Dune Point leads the field'),
    ('pnl', 'Profit after tax was EUR 2.04m in 2025'),
    ('pnl', 'Profit was EUR 2.04m in 2025'),
    ('pnl', 'Net profit was EUR 1.98m in 2025'),
    ('pnl', 'Revenue passed EUR 50m in 2025'),
    ('pnl', 'Revenue topped EUR 48m in 2024'),
    ('pnl', 'Revenue crossed EUR 40m in 2025 for the first time in May'),
    ('pnl', 'Marketing costs reached EUR 1.2m in 2025'),
    ('pnl', 'Costs came to EUR 45.2m in 2025'),
    ('pnl', 'Revenue lost to rivals came to EUR 1.4m in 2025'),
    ('notes', 'Net promoter score rose from 24 to 36 in 2024'),
    ('notes', 'The score of the app rose from 36 to 44'),
    ('notes', 'Net promoter score rose from 36 to 52 among members'),
    ('notes', '71% of shoppers over 60 say delivery within two days matters most'),
    ('notes', 'Delivery within one day matters most to 18% of shoppers'),
    ('notes', 'An inverter fault at Red Mesa cost 2.2 GWh in July'),
    ('notes', 'An inverter fault at Dune Point cost 0.9 GWh in August'),
    ('notes', 'Storms at Dune Point cost 0.9 GWh in July'),
    ('notes', '6.2% of the motor market and 4.8% of the home market are ours'),
    ('notes', 'Southgate has 7.1% of the home market'),
    ('notes', 'The new plant in Al Ain costs AED 12m a year to run'),
    ('notes', 'The new plant in Al Ain employs 85 people'),
    ('notes', 'The second new plant in Al Ain costs AED 60m'),
    ('notes', 'The hotel has 40 rooms with a view of the sea'),
    ('notes', 'The hotel sold 218 rooms a night'),
    ('fleet', 'Electric vehicles make up 18% of the fleet at the end of 2025'),
    ('fleet', 'Electric vans make up 18% of the fleet at the end of 2024'),
    ('fleet', '18% of new vehicles were electric in 2024'),
    ('group', 'Net sales in France: EUR 33.9m in 2025'),
    ('group', 'EBITDA in France is EUR 2.5m in 2025'),
    ('group', ('Results, EUR m', [['EUR m', '2024', '2025'], ['Net sales', '126.9', '134.2'], ['Online sales', '19.0', '23.5'], ['EBITDA', '10.2', '12.1'], ['EBITDA before one-offs', '11.0', '13.4']])),
    ('group', 'EBITDA of the shops alone is EUR 7.9m in 2025', '', [('Results, EUR m', [['EUR m', '2024', '2025'], ['Net sales', '126.9', '134.2'], ['Online sales', '19.0', '23.5']])]),
    ('signs', ('Results, EUR m', [['EUR m', '2023', '2024', '2025'], ['Loan losses', '24.5', '29.8', '37.2'], ['Fees', '18.1', '19.4', '20.2']])),
    ('signs 2', ('Result, EUR m', [['EUR m', '2023', '2024', '2025'], ['North', '(2.5)', '(1.8)', '0.4']])),
    ('values', 'Quay House was valued at EUR 47.1m in June 2025'),
    ('values', 'Quay House: EUR 48.5m in December 2025'),
    ('two scripts', 'Dairy sales in Oman: AED 21.4m in 2025'),
    ('two scripts', ('Sales 2025, AED m', [['', '2025'], ['Dairy', '342.5'], ['Bakery', '221.8'], ['Frozen dairy', '12.7']])),
    ('regions', 'The North opened 12 stores and the Centre 5', 'The North opens the most stores'),
    ('rights', 'The rights cost EUR 12.6k a month'),
    ('rights 2', 'Revenue per head is EUR 12.6k in 2025'),
    ('posts', 'Nurse vacancies fell from 58 to 49 posts by June'),
    ('hr', 'Staff grew by 32 people in 2025'),
    ('hr', 'The three teams have 301 staff in 2025'),
    ('hr', 'The new site has 45 staff in 2025'),
    ('hr', 'Two teams have 170 staff in 2025'),
    ('hr', 'Staff in sales and service: 223 in 2025'),
    ('hr', '29 people left in 2025, 14 of them in sales'),
    ('hr', 'Leavers were 10% of all staff in 2025'),
    ('hr', 'The plan has 340 staff in 2027'),
    ('hr', 'Staff at the end of June 2025: 288'),
    ('hr', 'Contract staff: 57 in 2025'),
    ('french', 'Les ventes atteignent 67,0 M EUR en 2025'),
    ('french', 'Les ventes en ligne atteignent 9,4 M EUR en 2025'),
    ('french', 'Les ventes de décembre atteignent 7,1 M EUR'),
    ('french', 'Les ventes hors de France font 22,2 M EUR en 2025'),
    ('french', 'Les ventes progressent de 7,5 % en 2025'),
    ('german', 'Der Umsatz erreichte 46,4 Mio. EUR im Jahr 2025'),
    ('german', 'Der Umsatz stieg von 41,2 auf 46,4 Mio. EUR'),
    ('german', 'Der Umsatz im Ausland erreichte 18,3 Mio. EUR im Jahr 2025'),
    ('german', 'Das Werk in Kassel beschäftigt 210 Menschen'),
    ('german', 'Das Werk in Ulm beschäftigt 40 Lehrlinge'),
    ('german', 'Die neue Halle bringt 2,5 Mio. EUR im Jahr'),
    ('arabic', 'بلغت الإيرادات 420 مليون ريال في 2025'),
    ('arabic', 'بلغت إيرادات التصدير 96 مليون ريال في 2025'),
    ('arabic', 'يعمل في فرع جدة 310 موظفين'),
    ('arabic', 'تبلغ حصة السوق 17% في جدة'),
    ('notes 2', 'Water use fell to 5.1 litres per bottle'),
    ('notes 2', 'Water use fell from 5.8 to 5.4 litres per bottle in the first half of 2025'),
    ('notes 2', 'The pilot costs EUR 0.3m a year'),
    ('notes 2', 'The pilot is to save EUR 2.1m in its second year'),
    ('notes 2', 'Churn is 20% a year'),
    ('notes 2', 'We run 12 lines around the clock'),
    ('notes 2', 'We run 9 lines in Spain'),
    ('notes 2', 'The second loan of EUR 60m falls due in 2030'),
    ('notes 2', 'On-time delivery was 97% in December 2025'),
    ('notes 2', 'On-time delivery in Spain was 89% in 2025'),
    ('notes 2', 'The order book for 2027 is EUR 41m'),
    ('notes 2', 'EUR 88m of the order book is for 2026'),
    ('notes 2', 'The order book covers 9 months of sales'),
    ('beds', 'Beds: 75', 'Hospital North is full'),
    ('beds', 'Beds: 137'),
    ('beds', 'Surgery has 83 beds'),
    ('beds', 'Patients: 5,825'),
    ('beds', 'Surgery: 45 beds', 'Hospital North is full'),
    ('beds', 'The two hospitals have 137 beds'),
    ('beds', 'Beds: 80 after the works', 'Hospital North is full'),
    ('clinic', 'The clinic saw 9,700 patients in the first half of 2025'),
    ('clinic', 'The clinic turned away 1,150 patients in 2025'),
    ('clinic', 'The clinic saw 1,500 more patients in 2025'),
    ('clinic', 'Waiting time fell by 7 days'),
    ('clinic', 'Waiting time fell to 14 days'),
    ('clinic', 'Waiting time for children fell from 18 to 9 days'),
    ('clinic', '30% of patients book online'),
    ('clinic', 'Rent costs are 9% of revenue'),
    ('clinic', 'The new wing cost EUR 6.4m against a budget of EUR 6.0m'),
    ('clinic', 'The new wing has 24 beds'),
    ('clinic', 'No-shows cost EUR 17.5k a month'),
    ('clinic', 'The clinic saw 71 patients a day in 2025'),
    ('clinic', 'The clinic saw about 18,000 patients in 2025'),
    ('bank', 'Loans reached USD 8.5bn in Q3 2025'),
    ('bank', 'Loans grew by USD 440m'),
    ('bank', 'Loans to small firms reached USD 2.1bn'),
    ('bank', 'Mortgages are 66% of all loans'),
    ('bank', 'New mortgages came to USD 640m in Q3 2025'),
    ('bank', 'Bad loans are USD 96m in Q3 2025'),
    ('bank', 'Loans, two segments: USD 7,715m in Q3 2025'),
    ('bank', 'The CET1 ratio is 14.7%, 4.2 points above the 10.5% it must hold'),
    ('bank', 'Cost to income fell below 50%'),
    ('bank', 'The aim for cost to income is 45%'),
    ('bank', 'Mortgages and small firms: USD 7,715m in Q3 2025'),
    ('telecom', 'Mobile customers rise to 9.1m in 2026'),
    ('telecom', 'ARPU was SAR 805 a year in 2025'),
    ('telecom', 'Revenue grows 5% to SAR 7.6bn in 2026'),
    ('telecom', 'Capex falls from SAR 1,350m in 2025 to SAR 1,250m in 2026'),
    ('telecom', 'Capex on masts is SAR 520m in 2025'),
    ('telecom', 'Business revenue is SAR 1.9bn in 2025'),
    ('telecom', 'Prepaid churn is 3.1% a month'),
    ('telecom', 'Churn of 1.4% a month is 16% a year'),
    ('telecom', 'Fixed customers: 1.2m in 2025'),
    ('telecom', 'Revenue passes SAR 7bn'),
    ('telecom', 'Revenue in Q4 2025 was SAR 1,890m'),
    ('telecom', 'Revenue: 19% of sales go to capex'),
    ('aid', 'The programmes reached 66,450 people'),
    ('aid', 'EUR 1.35m was spent in 2025'),
    ('aid', 'Health went EUR 11,900 over its budget'),
    ('aid', 'Water reached 31,200 people, 47% of all'),
    ('aid', 'The budget for 2026 is EUR 1.5m'),
    ('aid', 'Two programmes stayed under budget by EUR 44,200'),
    ('aid', 'Donors gave EUR 1.6m in 2025'),
    ('aid', 'Fundraising cost EUR 96,000 in 2025'),
    ('aid', 'The three programmes reached 66,450 people'),
    ('aid', 'The programmes reached 5,300 people in camps'),
    ('aid', ('Budget 2025, EUR k', [['Programme', 'Budget', 'Spent', 'Left'], ['Water', '420', '399', '22'], ['Schools', '610', '587', '23'], ['Health', '350', '362', '(12)']])),
    ('telecom', ('Plan', [['', '2025', '2026', 'Change'], ['Revenue, SAR bn', '7.2', '7.6', '5.0%'], ['Capex, SAR bn', '1.4', '1.3', '-7.4%'], ['Capex to revenue', '18.6%', '16.4%', '-2.2 pts']])),
    ('bank', ('Loans, USD bn', [['', 'Q3 2024', 'Q3 2025'], ['Mortgages', '5.2', '5.6'], ['Small firms', '2.0', '2.1'], ['Consumer', '0.9', '0.8'], ['All loans', '8.1', '8.5']]), 'Consumer loans shrink'),
    ('farm', 'Wheat gave 7.6 t per hectare in 2025'),
    ('farm', 'The harvest reached 1,385 t in 2025'),
    ('farm', 'The East fields gave 1,230 t in 2025'),
    ('farm', 'Yield of the neighbours: 1,520 t in 2025'),
    ('farm', 'We kept 12 t of wheat for seed'),
    ('farm', 'Diesel cost EUR 170 per hectare'),
    ('farm', 'Diesel and seed cost EUR 60,300'),
    ('farm', 'Rain in June was 41 mm'),
    ('farm', 'Four tractors are left after the two were replaced'),
    ('farm', 'Each new tractor cost EUR 93,000'),
    ('farm', 'Area of the two East fields: 180 ha'),
    ('farm', 'We rent 35 ha more from 2026'),
    ('farm', 'Organic wheat was sold at EUR 288 a tonne'),
    ('shop', 'Orders reached 3,755 in the first quarter'),
    ('shop', 'March had 1,390 orders'),
    ('shop', 'Orders fell by 55 in February'),
    ('shop', 'Revenue of January and February: EUR 164,900'),
    ('shop', 'The plan needs 1,245 orders more'),
    ('shop', 'An order in March is worth EUR 70.6'),
    ('shop', 'Mobile orders: 2,130'),
    ('shop', 'Orders from abroad came to 410 in March'),
    ('shop', 'The site had 31,000 visits from phones'),
    ('shop', 'The aim is 6,000 orders a quarter by 2026'),
    ('shop', 'Orders on the best day: 96'),
    ('shop', 'Returns fell to 5.2% in March 2025'),
    ('shop', 'We sent 3,540 orders on time'),
    ('law', 'The firm has 65 people'),
    ('law', 'The firm hired 7 lawyers in 2025'),
    ('law', 'The office in Lyon has 28 lawyers'),
    ('law', 'Fees per lawyer came to EUR 270k in 2025'),
    ('law', 'Partners billed 1,210 hours in 2025'),
    ('law', 'Fees in Nice came to EUR 4.1m in 2025'),
    ('law', 'Fees rose by EUR 0.8m'),
    ('law', 'Lyon has ten lawyers more than Nice'),
    ('law', 'The firm wants 52 lawyers by 2027'),
    ('law', 'The firm had 41 lawyers in 2023'),
    ('law', '12 of the 46 lawyers are partners'),
    ('rail', 'La ligne A transporte 19,2 M de voyageurs en 2025'),
    ('rail', 'Les trois lignes transportent 38,3 M de voyageurs en 2025'),
    ('rail', 'La ligne B perd 0,6 M de voyageurs'),
    ('rail', 'Les travaux de la ligne C coûtent 9 M EUR'),
    ('rail', 'Le billet moyen vaut 1,10 EUR pour les étudiants'),
    ('rail', 'La ponctualité de la ligne A était de 89,5 % en 2024'),
    ('rail', 'Les travaux durent 14 mois'),
    ('rail', 'Le week-end, la ligne A transporte 2,8 M de voyageurs en 2025'),
    ('port', 'The port handled 0.6m containers in Q1 2025'),
    ('port', 'The port handled 2.2m containers in 2024'),
    ('port', 'The second crane costs EUR 7.2m'),
    ('port', 'Repair of a crane costs EUR 0.4m'),
    ('port', 'The port employs 85 drivers'),
    ('port', 'The port employed 1,020 people in 2023'),
    ('port', 'The port employs 713 people on the quays'),
    ('port', 'Large ships waited 19 hours on average'),
    ('port', 'Ships waited 6 hours less'),
    ('port', 'Ships should wait 8 hours at most'),
    ('port', 'The port of Lund employs 640 people'),
    ('port', 'Trucks waited 2 hours on average'),
    ('port', 'The port could handle 3.1m containers'),
    ('port', 'The new quay costs EUR 88m'),
    ('port', 'A used crane costs EUR 3.5m'),
    ('port', 'The port employs 40 people per crane'),
    ('brewery', 'Lagern sold 865 khl in 2025'),
    ('brewery', 'Volume of the three brands: 1,544 khl in 2025'),
    ('brewery', 'Lagern costs EUR 109 per hl abroad'),
    ('brewery', 'Malt costs EUR 212 a tonne'),
    ('brewery', 'Costs were EUR 48.9m in 2025'),
    ('brewery', 'Costs of transport were EUR 6.3m in 2025'),
    ('brewery', 'Total costs with transport were EUR 55.2m in 2025'),
    ('brewery', 'Energy costs fell to EUR 8.8m'),
    ('brewery', 'Costs of glass and energy: EUR 25.0m in 2025'),
    ('brewery', 'The price of Bruno goes up to EUR 124 per hl next year'),
    ('brewery', 'Lagern Light sold 74 khl in 2025'),
    ('brewery', 'In Italy Bruno sold 260 khl in 2025'),
    ('brewery', 'Bruno sold 31 khl abroad in 2025'),
    ('brewery', 'Costs, two items: EUR 40.1m in 2025'),
    ('brewery', 'Costs were EUR 11.9m in Q4 2025'),
    ('app', 'Downloads grew by 15,600 between March and June'),
    ('app', 'Active users in June: 24,700'),
    ('app', '12,350 active users open the app every day'),
    ('app', 'Downloads on tablets reached 9,100 in June'),
    ('app', 'The rating of the old app was 3.6'),
    ('app', 'The rating rose from 4.1 to 4.4'),
    ('app', 'Support answered 2,033 questions within an hour'),
    ('app', 'Support answered 410 calls'),
    ('app', 'The aim is 30,000 active users'),
    ('app', 'Active users reached 27,900 in August'),
    ('app', 'Downloads passed 50,000 in June'),
    ('grants', 'The three grants are worth GBP 4.19m'),
    ('grants', 'The Ocean grant pays GBP 310,000 a year'),
    ('grants', 'The Soil grant pays for 6 posts'),
    ('grants', 'The university won 11 of 47 bids in 2024'),
    ('grants', 'A large bid takes 60 days of work'),
    ('grants', '38 bids were lost in 2025'),
    ('grants', 'The university sent 52 bids in 2025'),
    ('grants', 'Biology won 3 of 9 bids in 2025'),
    ('arabic 2', 'بلغت المبيعات 352 مليون درهم في 2025'),
    ('arabic 2', 'بلغت المبيعات عبر الإنترنت 48 مليون درهم في 2025'),
    ('arabic 2', 'زاد عدد الفروع بخمسة فروع إلى 29'),
    ('arabic 2', 'بلغت تكاليف النقل 19 مليون درهم في 2025'),
    ('sites and roles', ('Drivers by site', [['Site', 'Drivers'], ['Lyon', '120'], ['Turin', '98'], ['Ghent', '64']])),
    ('sites and roles', ('Staff by site', [['Site', 'Staff'], ['Lyon', '165'], ['Turin', '129'], ['Ghent', '64']])),
    ('sites and roles', 'Lyon has 165 staff'),
    ('sites and roles', 'France: 165 staff'),
    ('sites and roles', 'Drivers earn EUR 37.4k on average'),
    ('sites and roles', 'Drivers in Turin earn EUR 34.1k'),
    ('sites and roles', 'Lyon plans to have 180 staff'),
    ('sites and roles', 'Mechanics: 76 at two sites'),
    ('sites and roles', 'Office staff in Ghent: 12'),
    ('sites and roles', 'Ghent has 7 mechanics on loan'),
    ('tenants', ('Rents, EUR k', [['Tenant', 'Rent'], ['Alder Bank', '630'], ['Birch Law', '289'], ['Cedar Labs', '768'], ['Dogwood (from 2027)', '410']])),
    ('tenants', 'The three tenants pay EUR 1.69m of rent'),
    ('tenants', 'Alder Bank pays EUR 300 per sq m'),
    ('tenants', 'Rent of the parking: EUR 74k'),
    ('tenants', 'Cedar Labs pays EUR 64k a month'),
    ('tenants', 'Alder Bank takes another 400 sq m'),
    ('tenants', 'Rent, new tenants: EUR 410k'),
    ('tenants', 'Finance and legal tenants pay EUR 919k of rent'),
    ('tenants', 'Rent before 2025 was EUR 1,540k'),
    ('tenants', 'Area: 7,900 sq m with the cellar'),
    ('tenants', 'Empty area: 1,750 sq m'),
    ('shoes', 'The company opened 9 more shops than it closed'),
    ('shoes', 'The company opened 11 shops in 2024'),
    ('shoes', 'The company opened 6 shops in Spain in 2025'),
    ('shoes', 'It sold 0.4m pairs of boots'),
    ('shoes', 'Boots cost EUR 112 on average'),
    ('shoes', 'Online orders are 44% of sales in Spain'),
    ('shoes', 'The Porto warehouse ships 3,100 parcels a day'),
    ('shoes', 'The Lisbon warehouse ships 47,000 parcels a week'),
    ('shoes', 'The Lisbon warehouse can ship 12,000 parcels a day'),
    ('shoes', 'EUR 25m went into shops and software'),
    ('shoes', 'EUR 3m went into training'),
    ('shoes', 'The second loan costs 5.1% a year'),
    ('shoes', 'Online orders grew by 5 points'),
    ('shoes', 'Online orders grew 19%'),
    ('shoes', 'Online orders will be 40% of sales in 2028'),
    ('trial', '62% of patients had less pain after 12 weeks'),
    ('trial', '128 of 340 patients had no less pain'),
    ('trial', 'The dose was 10 mg a day for children'),
    ('trial', 'Side effects were seen in 3% of patients on half the dose'),
    ('trial', 'Side effects were 2 points more common on the drug'),
    ('trial', 'After 24 weeks 190 of 340 patients had less pain'),
    ('trial', 'Severe side effects were seen in 1% of patients on the drug'),
    ('airline', 'Oslo had 1,460 flights in 2025'),
    ('airline', 'Oslo and Tunis had 2,440 flights in 2025'),
    ('airline', 'Cargo flights: 310 in 2025'),
    ('airline', 'Fuel was USD 41m in 2025'),
    ('airline', 'Staff was 27% of costs in 2025'),
    ('airline', 'The fleet has 22 aircraft of its own'),
    ('airline', 'The fleet of the partner has 40 aircraft'),
    ('airline', 'The fleet grows to 31 aircraft in 2027'),
    ('airline', 'Strikes cost USD 1.1m in 2025'),
    ('airline', 'Delays cost USD 6.0m in 2024'),
    ('airline', 'Delays cost USD 1,757 per flight in 2025'),
    ('airline', 'Revenue on short routes was USD 61.1m in 2025'),
    ('airline', 'Revenue reached USD 123.0m in 2025'),
    ('airline', 'Load factor of the rivals: 79.6%'),
    ('airline', ('Routes, 2025', [['Route', 'Flights', 'Load factor', 'Revenue per flight, USD k'], ['Oslo', '1,460', '81.2%', '26.3'], ['Dakar', '520', '77.4%', '119.0'], ['Tunis', '980', '84.1%', '23.2']])),
    ('wine', 'Le domaine vend 328 500 bouteilles en 2025'),
    ('wine', 'Le rouge perd 5 500 bouteilles'),
    ('wine', 'Le domaine loue 9 hectares de plus'),
    ('wine', "L'export vers la Suisse pèse 6 % des ventes en 2025"),
    ('wine', 'La récolte 2024 a coûté 1,1 M EUR'),
    ('wine', 'Le domaine compte 15 salariés dans les vignes'),
    ('wine', 'Le bio pèse 21 % des ventes en 2025'),
    ('wine', 'Le rosé pétillant fait 3 200 bouteilles en 2025'),
    ('wine', ('Bouteilles, en milliers', [['Vin', '2024', '2025'], ['Rouge', '182,0', '176,5'], ['Blanc', '96,5', '104,2'], ['Rosé', '41,0', '47,8']])),
    ('site in German', 'Das Projekt kostet 84,5 Mio. EUR'),
    ('site in German', 'Das zweite Projekt kostet 31,0 Mio. EUR'),
    ('site in German', 'Der Rohbau war im Juni 2026 zu 88 % fertig'),
    ('site in German', 'Das Dach war im März 2026 zu 10 % fertig'),
    ('site in German', 'Auf der Baustelle in Bremen arbeiten 95 Menschen'),
    ('site in German', 'Auf der Baustelle arbeiten bald 300 Menschen'),
    ('site in German', 'Der Rohbau kostet 22,4 Mio. EUR'),
    ('insurer', ('Result, USD m', [['USD m', '2023', '2024', '2025'], ['Premiums', '18.2', '19.7', '21.3'], ['Claims paid', '11.9', '13.1', '12.7'], ['Running costs', '4.1', '4.4', '4.6'], ['Result', '2.2', '2.2', '4.0']])),
    ('insurer', 'Claims fell by USD 0.4m in 2025'),
    ('insurer', 'Claims are 60% of premiums in 2025'),
    ('insurer', 'Fire claims paid were USD 3.1m in 2025'),
    ('insurer', 'Premiums per customer are USD 412 in 2025'),
    ('insurer', 'The result nearly doubled to USD 4.0m'),
    ('airline', 'The fleet has 22 aircraft without the leased ones'),
    ('airline', 'The fleet has 22 other aircraft'),
    ('airline', 'The remaining fleet is 22 aircraft'),
    ('airline', 'Fuel excluding hedges was 34% of costs in 2025'),
    ('airline', 'The fleet has 3 aircraft left for hire'),
    ('airline', 'Fuel, all but the hedges: 34% of costs in 2025'),
    ('site in German', 'Das Projekt kostet ohne Dach 71,2 Mio. EUR'),
    ('wine', "L'export hors Europe pèse 12 % des ventes en 2025"),
    ('wine', 'Le domaine compte 51 hectares de vignes sans les terres louées'),
    ('wine', 'Le domaine compte 40 hectares de vignes en propre'),
]
WRONG = [
    ('assets', ('Rent 2025, EUR k', [['Asset', 'Rent 2025'], ['Quay House', '3,510'], ['Mill Yard', '1,980']])),
    ('sites', 'Capacity: 210 MW'),
    ('sites', 'Capacity of the four sites is 175 MW'),
    ('pnl', 'Profit reached EUR 2,751k in 2025'),
    ('pnl', 'Revenue passed EUR 51.3k in 2025'),
    ('notes', 'The net promoter score rose from 36 to 47'),
    ('notes', '26% of shoppers say delivery within two days matters most'),
    ('notes', 'Dune Point lost 1.4 GWh to an inverter fault in July'),
    ('notes', 'Northgate has 6.2% of the home market'),
    ('notes', 'The new plant in Al Ain costs AED 58m'),
    ('notes', 'The hotel has 225 rooms'),
    ('fleet', 'Electric vehicles make up 18% of the fleet at the end of 2024'),
    ('group', ('Results, EUR m', [['EUR m', '2024', '2025'], ['Net sales', '126.9', '134.2'], ['Online sales', '19.0', '25.3'], ['EBITDA', '10.2', '12.1']])),
    ('signs 2 2', ('Results, EUR m', [['EUR m', '2023', '2024', '2025'], ['Loan losses', '(24.5)', '(29.8)', '37.2']])),
    ('values', ('Value 2025, EUR m', [['Asset', 'Value 2025'], ['Quay House', '45.8'], ['Mill Yard', '31.2']])),
    ('two scripts', ('Sales 2025, AED m', [['', '2025'], ['Dairy', '324.5'], ['Bakery', '221.8']])),
    ('posts', 'Nurse vacancies fell from 58 to 14 posts'),
    ('hr', 'The three teams have 311 staff in 2025'),
    ('french', 'Les ventes atteignent 76,0 M EUR en 2025'),
    ('french', 'Les ventes atteignent 67,0 k EUR en 2025'),
    ('german', 'Der Umsatz stieg auf 44,6 Mio. EUR im Jahr 2025'),
    ('arabic', 'بلغت الإيرادات 402 مليون ريال في 2025'),
    ('arabic', 'تبلغ حصة السوق 32% في الرياض'),
    ('notes 2', 'The loan of EUR 152m falls due in June 2028'),
    ('notes 2', 'On-time delivery was 91% in 2025'),
    ('notes 2', 'The pilot saved EUR 4.1m in its first year'),
    ('notes 2', 'The order book stands at EUR 221m'),
    ('beds', 'Surgery: 54 beds', 'Hospital North is full'),
    ('clinic', 'The clinic saw 14,800 patients in 2025'),
    ('clinic', 'Waiting time fell from 21 to 17 days'),
    ('clinic', 'Staff costs are 85% of revenue'),
    ('clinic', 'The clinic saw 18,400 patients in 2024'),
    ('clinic', 'No-shows cost EUR 210m a year'),
    ('bank', 'Loans reached USD 8.35bn in Q3 2025'),
    ('bank', 'Consumer loans fell from USD 870m to USD 851m'),
    ('telecom', 'Mobile customers reached 7.8m in 2025'),
    ('telecom', 'ARPU was SAR 76.1 a month in 2025'),
    ('telecom', 'Revenue passed SAR 7.2m in 2025'),
    ('telecom', 'Churn fell to 4.1% a month in 2025'),
    ('aid', 'Water reached 13,200 people'),
    ('aid', 'The budget was EUR 1.83m in 2025'),
    ('aid', 'Health spent EUR 319,600 in 2025'),
    ('farm', 'Rain in May was 48 mm'),
    ('farm', 'Diesel cost EUR 34,800'),
    ('farm', 'We sold 900 t of wheat at EUR 221 a tonne'),
    ('farm', 'The two tractors were replaced for EUR 168,000'),
    ('shop', 'The site had 89,000 visits'),
    ('shop', ('Orders', [['Month', 'Orders'], ['January 2025', '1,210'], ['February 2025', '1,515'], ['March 2025', '1,390']])),
    ('law', 'The firm has 64 lawyers'),
    ('law', 'Fees came to EUR 14.2m in 2025'),
    ('law', 'Each lawyer billed 1,640 hours in 2025'),
    ('rail', 'Les travaux de la ligne B coûtent 43 M EUR'),
    ('rail', 'Le billet moyen vaut 4,20 EUR'),
    ('rail', ('Voyageurs, M', [['Ligne', '2024', '2025'], ['A', '18,4', '19,2'], ['B', '12,1', '12,7'], ['C', '6,3', '7,0']])),
    ('port', 'The port handled 4.2m containers in 2025'),
    ('port', 'A crane costs EUR 5.9m'),
    ('port', 'The port employs 1,510 people'),
    ('port', 'Ships waited 14 hours on average'),
    ('brewery', 'Costs were EUR 49.8m in 2025'),
    ('brewery', 'Malt costs reached EUR 29.3m in 2025'),
    ('brewery', ('Volume 2025, khl', [['Brand', 'Volume 2025'], ['Lagern', '865'], ['Alt Hafen', '291'], ['Bruno', '388']])),
    ('brewery', 'Glass costs fell from EUR 17.8m to EUR 12.6m in 2025'),
    ('app', 'Support answered 3,210 questions'),
    ('app', ('Mobile app', [['Measure', 'March', 'June'], ['Downloads', '41,200', '58,600'], ['Active users', '18,300', '24,700']])),
    ('grants', 'A bid takes 13 days of work'),
    ('grants', ('Grants, GBP', [['Grant', 'Amount'], ['Ocean', '1,250,000'], ['Soil', '2,100,000'], ['Memory', '840,000']])),
    ('arabic 2', 'بلغت المبيعات 325 مليون درهم في 2025'),
    ('arabic 2', 'بلغ عدد الفروع 92 في 2025'),
    ('sites and roles', ('Average pay of drivers, EUR k', [['Site', 'Drivers'], ['Lyon', '38.2'], ['Turin', '41.0'], ['Ghent', '34.1']])),
    ('tenants', 'Cedar Labs pays EUR 786k of rent'),
    ('tenants', ('Area, sq m', [['Tenant', 'Area'], ['Alder Bank', '2,100'], ['Birch Law', '580'], ['Cedar Labs', '3,200']])),
    ('shoes', 'Online orders are 13% of sales in 2025'),
    ('shoes', 'The Lisbon warehouse ships 4,900 parcels a day'),
    ('shoes', 'The loan costs 2.4% a year'),
    ('shoes', 'Online orders are 31% of sales in 2024'),
    ('airline', 'Oslo had 1,640 flights in 2025'),
    ('airline', 'Fuel was 35% of costs in 2025'),
    ('airline', 'The fleet has 82 aircraft'),
    ('airline', 'Delays cost USD 2.5m in 2025'),
    ('airline', ('Load factor 2025', [['Route', 'Load factor 2025'], ['Oslo', '77.4%'], ['Dakar', '81.2%'], ['Tunis', '84.1%']])),
    ('wine', "L'export pèse 73 % des ventes en 2025"),
    ('wine', 'Le domaine compte 46 hectares de vignes'),
    ('wine', 'La récolte 2025 a coûté 2,1 M EUR'),
    ('wine', ('Bouteilles', [['Vin', '2024', '2025'], ['Rouge', '182 000', '167 500'], ['Blanc', '96 500', '104 200'], ['Rosé', '41 000', '47 800']])),
    ('site in German', 'Das Projekt kostet 48,5 Mio. EUR'),
    ('site in German', 'Der Rohbau war im März 2026 zu 56 % fertig'),
    ('site in German', 'Auf der Baustelle arbeiten 420 Menschen'),
    ('insurer', ('Result, USD m', [['USD m', '2023', '2024', '2025'], ['Premiums', '18.2', '19.7', '21.3'], ['Claims paid', '(11.9)', '(13.1)', '12.7'], ['Running costs', '(4.1)', '(4.4)', '(4.6)'], ['Result', '2.2', '2.2', '4.0']])),
    ('insurer', 'Premiums reached USD 23.1m in 2025'),
    ('insurer', 'The result was USD 4.0bn in 2025'),
    ('insurer', 'Running costs were USD 4.6m in 2024'),
    ('airline', 'The fleet has 38 aircraft'),
    ('airline', 'Fuel was only 13% of costs in 2025'),
]


def _said(source, say, title="", tables=()):
    return _trace(SOURCES[source], [say] if isinstance(say, str) else (), title or "How the year went", tables if isinstance(say, str) else [say])


@pytest.mark.parametrize("case", RIGHT, ids=lambda c: f"{c[0]}: {c[1] if isinstance(c[1], str) else c[1][1][1][0]}"[:80])
def test_a_figure_about_something_near_is_not_accused(here, case):
    t = _said(*case)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("case", WRONG, ids=lambda c: f"{c[0]}: {c[1] if isinstance(c[1], str) else c[1][1][1][0]}"[:80])
def test_a_wrong_figure_under_a_longer_or_shorter_name_is_named(here, case):
    t = _said(*case)
    assert t.wrong, [(x.item.shown, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- the whole decks, without the finished files and the large one
def test_the_decks_are_all_there():
    """Nobody makes the numbers better by leaving a deck out."""
    planted = [c for c in K.CASES if c.plants]
    assert len(K.CASES) >= 37 and len(planted) >= 12 and sum(len(c.plants) for c in planted) >= 105


@pytest.mark.parametrize("name", [c.name for c in K.CASES])
def test_nothing_is_wrong_in_a_right_deck(here, name):
    t = K.trace_of(next(c for c in K.CASES if c.name == name), here)
    assert not t.wrong, _wrong(t)


def test_the_planted_numbers_are_caught(tmp_path, monkeypatch):
    """The aim is 95 of 100 with a readable label. What gets through has its reason in the output of testkit/deck_trace_bench.py."""
    states, alarms = [], []
    for c in K.CASES:
        if c.plants:
            folder = tmp_path / c.name
            folder.mkdir()
            monkeypatch.chdir(folder)
            got, beside = K.judge(c, K.trace_of(c, folder, K.planted(c)))
            states += [j.state for j in got if j.plant.clear]
            alarms += [(c.name, a) for a in beside]
    assert not alarms
    assert states.count("wrong") >= 0.95 * len(states), {s: states.count(s) for s in set(states)}


def test_a_name_that_is_a_number_picks_its_row_of_a_large_ledger(here):
    """"Accounts" and "North" are on every row: a deck that says them speaks of none of the 7,000 rows, and "Account 000417" of one."""
    items = [D._Seen(frozenset(("account", "north", "000417")), frozenset(), "", "1", 1.0, 1.0, 1.0, "", "", "2025")]
    need = D._need_of(items)
    assert need.wants(["Account 000417", "North"])
    assert not need.wants(["Account 000418", "North"])
    rows = "".join(f"Account {i:06d},{('North', 'South')[i % 2]},{40000 + i * 37},{50000 + i * 41}\n" for i in range(1, 7001))
    t = _trace({"ledger.csv": "Account,Region,2024 (EUR k),2025 (EUR k)\n" + rows}, ["The accounts in the North grew"], tables=[
        ("EUR k", [["Account", "2024", "2025"], ["Account 000417", f"{40000 + 417 * 37:,}", f"{50000 + 417 * 41:,}"], ["Account 006001", f"{40000 + 6001 * 37:,}", "296,401"]])])
    assert [x.item.shown for x in t.wrong] == ["296,401"] and len(t.traced) == 3
