"""P14: words that mean the same thing beside a chart, and the parts a series can play.

A chart of "Employees" is spoken of as staff, people, jobs and the workforce; "Emissions by site" as what the sites emit.
one_word() gives every such word one stem, so that the rule sees they are about the chart. side() says which part a series or
a word plays when a chart sets two against each other: the plan ("budget", "target") or what came of it ("actual", "sold")."""
from __future__ import annotations

import re

_SAME = """
staff: staff employee employees employ employs employed headcount workforce team worker workers personnel people person job jobs role roles post posts hire hires hired hiring recruit recruited
sale: sale sales sell sells sold selling
earn: earn earns earned earning earnings
leave: lose loses losing lost leave leaves leaving leaver leavers depart departs departure departures exit exits quit quits churn
miss: miss misses missed missing absent absence absences
happy: satisfied satisfaction satisfy happy happier happiness content pleased unhappy dissatisfied
visit: attendance attendances visit visits visited visitor visitors guest guests tourist tourists arrival arrivals
power: electricity power energy
wait: wait waits waited waiting queue queues
home: home homes house houses housing dwelling dwellings
owe: debt debts owe owes owed borrowing borrowings repay repays repaid repayment
give: donation donations donate donates donated donor donors give gives gave given giving gift gifts raise raises raised
build: build builds built building construction completion completions
kilo: kilo kilos kg kilogram kilograms
emit: carbon co2 footprint emission emissions emit emits emitted
make: output production produce produces produced producing make makes made
deliver: arrive arrives arrived deliver delivers delivered delivery deliveries
use: use uses used using usage consume consumes consumed consumption
stop: breakdown breakdowns downtime stoppage stoppages outage outages
pupil: student students pupil pupils
reader: subscriber subscribers subscription subscriptions reader readers
client: customer customers client clients buyer buyers shopper shoppers
crash: injury injuries injured hurt accident accidents crash crashes incident incidents
fault: defect defects defective fault faults faulty error errors
stock: stock stocks inventory inventories
resolve: resolve resolves resolved resolving resolution settle settles settled settling solve solves solved
play: performance performances show shows
road: road roads
member: member members membership memberships
crop: crop crops harvest harvests harvested
vacant: vacancy vacancies vacant
rain: rain rainfall rained rains rainy
bike: bike bikes bicycle bicycles cycle cycles cycled cycling cyclist cyclists
forget: forget forgets forgot forgotten forgetting
occupy: fill fills filled full fuller taken occupancy occupied occupy occupies
spend: spend spends spent spending
cost: cost costs costing costed
grow: grow grows grew grown growth
fly: flight flights fly flew flown
"""
# a country, as its people and its goods are called
_LANDS = """germany german germans|france french|italy italian italians|spain spanish spaniards|britain british|netherlands dutch|poland polish poles|sweden swedish swedes
norway norwegian norwegians|denmark danish danes|finland finnish finns|portugal portuguese|greece greek greeks|ireland irish|austria austrian austrians|belgium belgian belgians
switzerland swiss|china chinese|japan japanese|india indian indians|korea korean koreans|vietnam vietnamese|indonesia indonesian indonesians|turkey turkish turks|egypt egyptian egyptians
morocco moroccan moroccans|jordan jordanian jordanians|lebanon lebanese|kuwait kuwaiti kuwaitis|qatar qatari qataris|nigeria nigerian nigerians|kenya kenyan kenyans|brazil brazilian brazilians
mexico mexican mexicans|canada canadian canadians|america american americans|australia australian australians|russia russian russians|europe european europeans|asia asian asians|africa african africans"""
WORD = {w: line.split(":")[0] for line in _SAME.strip().splitlines() for w in line.split(":")[1].split()} | {w: g.split()[0] for g in re.split(r"[|\n]", _LANDS) for w in g.split()}
PLAN = set("plan plans planned planning budget budgets budgeted target targets targeted goal goals forecast forecasts forecasted expected estimate estimates estimated quoted quote allowed allowance limit limits quota".split())
DONE = set("actual actuals actually achieved outturn result results real".split())
# measures said in more than one way: revenue beside a chart of sales is the same measure
_MEASURE = {"revenue": "sales", "earnings": "profit", "spend": "cost", "spending": "cost", "capex": "cost", "employees": "headcount", "salary": "wage",
            "salaries": "wage", "pay": "wage", "budget": "cost"}

# the words that name each of them, for a chart whose heading says only one
_SAID_AS = {"sales": "sales revenue turnover income takings", "profit": "profit profits earnings earned", "cost": "cost spend budget outlay expense capex",
            "headcount": "staff", "wage": "wage wages salary pay"}
OURS = set("""company firm business school college university charity club group bank city town country plant factory hospital clinic museum airline chain
shop store restaurant hotel project programme program team department ministry agency range list fund association farm brewery bakery""".split())      # says "we"
CROWD = {"staff", "client", "visit", "pupil", "reader", "adult", "patient", "user", "voter", "respondent", "household", "member", "home", "women", "men", "commuter", "driver", "parent"}
PEOPLE = {"customers", "users", "headcount", "employees"}

# what a bar does with its value: has it, brings it, takes it, causes it
HOLDS = set("""is are was were be has have had hold holds held bring brings brought make makes made earn earns earned generate generates generated deliver
delivers delivered contribute contributes contributed add adds added account accounts accounted represent represents represented supply supplies supplied
provide provides provided take takes took give gives gave sell sells sold drive drives drove cause causes caused explain explains explained reach reaches
reached hit hits stand stands stood get gets got see sees saw produce produces produced ship ships shipped carry carries carried handle handles handled
send sends sent come comes came push pushes pushed form forms formed cover covers covered attract attracts attracted draw draws drew pay pays
paid use uses used collect collects collected average averages averaged end ends ended start starts started open opens close closes closed finish finishes finished total totals totalled totaled yield yields yielded raise raises raised lose loses lost
serve serves served win wins won need needs needed fall falls fell drop drops dropped rise rises rose slip slips slipped sink sinks sank climb climbs climbed jump jumps jumped dip dips dipped trail trails trailed lead leads led follow follows followed fill fills filled peak peaks peaked bottom bottomed amount amounts remain remains
remained emit emits emitted employ employs employed score scores scored host hosts hosted teach teaches taught treat treats treated""".split())

# two words that do the work of one
_TWO = [(re.compile(rf"(?i)\b{a}\b"), b) for a, b in (
    (r"turn(?:s|ed)? over(?= [$€£\d])", "sells"), (r"turn(?:s|ed)? out(?= [$€£\d])", "produced"), (r"pa(?:y|ys|id) (?:off|down|back)", "repaid"), (r"put(?:s)? up(?= [$€£\d])", "built"), (r"put(?:s)? in(?= [$€£\d])", "gave"),
    (r"(?:bring|brings|brought) in", "brought"), (r"took on(?= \d)", "hired"), (r"make(?:s)? up", "makes"), (r"(?:takes?|took|eats?|uses?|used) up", "takes"), (r"(?<=was |ere )up(?= \d[\d.]*% of)", "at"), (r"made up", "made"))]


def plainly(text: str) -> str:
    """"We paid off $330M" as "we repaid $330M", "turned out 90 pallets" as "produced 90 pallets"."""
    for a, b in _TWO:
        text = a.sub(b, text)
    return text


def said_as(measures: set) -> list[str]:
    return [w for m in measures for w in _SAID_AS.get(m, "").split()]


def one_measure(said: set) -> set:
    return {_MEASURE.get(m, m) for m in said}


def side(text) -> str | None:
    """'plan' or 'done' for a series named after its part in a comparison."""
    w = set(re.findall(r"[a-z]+", str(text or "").lower()))
    return "plan" if w & PLAN else "done" if w & DONE else None
