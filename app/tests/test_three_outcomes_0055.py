"""An objection of the reader has three outcomes and no fourth (engines/review/claims.py). Shown: the files contradict the sentence at the very place
it speaks of. Refuted: they bear it out there, and it is dropped. Neither: the agent looks at it once, and what stays is told as one that could not
be confirmed. A reader found 50 of 50 wrong lines, and the proof lost or garbled 26 of them; another run put 126 wrong objections to right lines, and
92 passed, because the proof took the cell the reader named on trust."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))

openpyxl = pytest.importorskip("openpyxl")

from engines.review import claims as C  # noqa: E402
from engines.review import together as T  # noqa: E402
from engines.sheets import said as S  # noqa: E402

GRID = {"en": ("Quarry Bakers, plan, EUR million", {"Sales": (61.2, 66.8, 70.3), "EBITDA": (9.4, 8.7, 11.6), "Net debt": (28.5, 24.9, 19.7)}, "{} is €{} million in {}."),
        "fr": ("Quarry Bakers, plan, EUR million", {"Ventes": (61.2, 66.8, 70.3), "Dette nette": (28.5, 24.9, 19.7), "Loyers": (9.4, 8.7, 11.6)}, "{} : {} millions d'euros en {}."),
        "ar": ("Quarry Bakers, plan, EUR million", {"المبيعات": (61.2, 66.8, 70.3), "صافي الدين": (28.5, 24.9, 19.7), "الإيجار": (9.4, 8.7, 11.6)}, "بلغ {} {} مليون يورو في {}.")}
YEARS = ("2026", "2027", "2028")


def _write(path, *sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)


def _said(lang, x):
    return str(x).replace(".", ",") if lang == "fr" else str(x)


@pytest.fixture
def grid(tmp_path):
    for lang, (title, rows, _) in GRID.items():
        (tmp_path / lang).mkdir()
        _write(tmp_path / lang / "Plan.xlsx", ("Plan", [[title], ["", *YEARS], *([k, *v] for k, v in rows.items())]))
    return tmp_path


def _ask(root, quote, figure, lang="en", reply="", **p):
    job = T.Job([], "How do things stand?", root, None, reply or quote, lang)
    for t in C.given(job).tables:
        for k in ("at", "calc"):
            p[k] = p.get(k, "").replace(t.sheet + "!", t.id + "!")
    got = C.holds(dict({"kind": "claim", "quote": quote, "figure": figure}, **p), job)
    return got, job.claims_log[-1]


def _outcome(got):
    return "refuted" if got is False else "open" if isinstance(got, C.Ask) else "shown"


# ---- every cell of a table against a right and a wrong sentence ----------------------------------------------------------------------
@pytest.mark.parametrize("lang", GRID)
def test_no_cell_that_a_reader_may_name_makes_a_right_sentence_wrong(grid, lang):
    rows, form = GRID[lang][1], GRID[lang][2]
    cells = [(f"Plan!{'BCD'[i]}{r}", v) for r, vs in enumerate(rows.values(), 3) for i, v in enumerate(vs)]
    for name, vs in rows.items():
        for year, v in zip(YEARS, vs):
            quote = form.format(name, _said(lang, v), year)
            for at, other in cells:
                got, log = _ask(grid / lang, quote, _said(lang, v), lang, at=at, right=_said(lang, other))
                assert got is False, (quote, at, got, log)


@pytest.mark.parametrize("lang", GRID)
def test_a_wrong_sentence_is_shown_by_its_own_cell_and_by_no_other(grid, lang):
    rows, form = GRID[lang][1], GRID[lang][2]
    for r, (name, vs) in enumerate(rows.items(), 3):
        for i, (year, v) in enumerate(zip(YEARS, vs)):
            quote, own = form.format(name, _said(lang, 43.1), year), f"Plan!{'BCD'[i]}{r}"
            for q, others in enumerate(rows.values(), 3):
                for j, other in enumerate(others):
                    at = f"Plan!{'BCD'[j]}{q}"
                    got, log = _ask(grid / lang, quote, _said(lang, 43.1), lang, at=at, right=_said(lang, other))
                    assert _outcome(got) == ("shown" if at == own else "open"), (quote, at, got, log)
                    if at == own:
                        assert at.split("!")[1] in got and str(v) in got and name in got and year in got


@pytest.mark.parametrize("quote, figure, at, right, outcome", [
    ("Sales are 61.2 in 2026 and 66.8 in 2027.", "66.8", "Plan!B3", "61.2", "refuted"), ("Sales are 61.2 in 2026 and 61.2 in 2027.", "61.2 in 2027", "Plan!C3", "66.8", "refuted"),
    ("Sales are 61.2, 70.3 and 66.8 in 2026, 2027 and 2028.", "70.3", "Plan!C3", "66.8", "open"), ("Sales are 61.2, 65.8 and 70.3 in 2026, 2027 and 2028.", "65.8", "Plan!C3", "66.8", "shown"),
    ("Sales are €66.8 million in 2027, and EBITDA is €9.7 million.", "€9.7 million", "Plan!C4", "€8.7 million", "shown"),
    ("Sales are €66.8 million in 2027, and EBITDA is €8.7 million.", "€8.7 million", "Plan!C3", "€66.8 million", "refuted")])
def test_of_two_names_or_years_the_one_that_belongs_to_the_figure_counts(grid, quote, figure, at, right, outcome):
    if figure == "61.2 in 2027":                           # the same number twice: its first place counts, so the second is for the reader's words
        figure = "61.2"
    got, log = _ask(grid / "en", quote, figure, at=at, right=right)
    assert _outcome(got) == outcome, (got, log)


# ---- a result, and other cases of it beside it ---------------------------------------------------------------------------------------
@pytest.fixture
def cases(tmp_path):
    _write(tmp_path / "Value.xlsx", ("Result", [["Halden Optics, USD million unless stated"], ["Enterprise value", 905.4], ["Net cash", 88.0], ["Equity value", 993.4], ["Per share, USD", 23.65]]),
           ("Cases", [["Growth in 2027", "Low", "Middle", "High"], ["Value per share, USD", 22.91, 23.71, 24.52]]))
    return tmp_path


@pytest.mark.parametrize("at, right", [("Cases!B2", "USD 22.91"), ("Cases!D2", "USD 24.52"), ("Result!B4", "1,214.7"), ("Result!B4", "993.4"), ("Result!B2", ""), ("Cases!C2", "")])
@pytest.mark.parametrize("quote", ["Value per share: USD 23.65, the equity value divided by 42 million shares.", "The model gives a value per share of USD 23.65."])
def test_the_value_of_another_case_or_of_another_kind_corrects_nothing(cases, quote, at, right):
    got, log = _ask(cases, quote, "USD 23.65", at=at, right=right)
    assert got is False, (got, log)


@pytest.mark.parametrize("quote, at, right, outcome", [
    ("In the low case the value per share is USD 22.19.", "Cases!B2", "USD 22.91", "shown"), ("In the low case the value per share is USD 22.19.", "Cases!D2", "USD 24.52", "open"),
    ("The value per share is USD 26.35.", "Result!B5", "USD 23.65", "shown"), ("The value per share is USD 26.35.", "Cases!B2", "USD 22.91", "open"),
    ("The value per share is USD 26.35.", "Result!B4", "USD 993.4", "open")])
def test_a_cell_counts_only_when_its_row_and_case_are_those_of_the_sentence(cases, quote, at, right, outcome):
    got, log = _ask(cases, quote, S.mentions(quote)[0].text, at=at, right=right)
    assert _outcome(got) == outcome, (got, log)


# ---- the label of an objection ------------------------------------------------------------------------------------------------------
WORDS = [("en", "EBITDA halved in 2027.", "halved"), ("en", "Net debt is a third less in 2028.", "a third less"), ("en", "EBITDA doubled in 2028.", "doubled"),
         ("fr", "Les loyers ont été divisés par deux en 2027.", "divisés par deux"), ("fr", "La dette nette a baissé d'un tiers en 2028.", "d'un tiers"), ("fr", "Les ventes ont doublé en 2028.", "doublé"),
         ("ar", "انخفض الإيجار إلى النصف في 2027.", "إلى النصف"), ("ar", "انخفض صافي الدين بمقدار الثلث في 2028.", "الثلث"), ("ar", "تضاعفت المبيعات في 2028.", "تضاعفت")]


@pytest.mark.parametrize("kind", [*T.FAULTS, "claim", "cause", "chart", "", "wrong number"])
@pytest.mark.parametrize("lang, quote, figure", WORDS)
def test_a_word_for_a_proportion_is_asked_about_under_every_label(grid, lang, quote, figure, kind):
    got, _ = _ask(grid / lang, quote, figure, lang, kind=kind, calc="Plan!C5/Plan!B5-1", right="")
    assert isinstance(got, C.Ask) and got.read and "Plan C5" in got.reader and "T1" not in got.reader and S.mentions(got.reader)


@pytest.mark.parametrize("kind", [k for k in (*T.FAULTS, "claim", "cause", "chart", "wrong number") if k != "order"])
@pytest.mark.parametrize("lang, quote, figure", [WORDS[0], WORDS[4], WORDS[8]])
def test_the_joint_reading_keeps_it_under_every_label_and_counts_what_it_drops(grid, lang, quote, figure, kind):
    import json
    note, right = {}, GRID[lang][2].format(list(GRID[lang][1])[0], _said(lang, 66.8), "2027")
    answer = {"problems": [{"kind": kind, "file": C.REPLY, "quote": quote, "figure": figure, "calc": "T1!C5/T1!B5-1", "against": "words that are in no file", "fix": "work it out"},
                           {"kind": kind, "file": C.REPLY, "quote": right, "figure": _said(lang, 66.8), "at": "T1!B3", "right": _said(lang, 61.2)},
                           {"kind": kind, "file": C.REPLY, "quote": "a sentence that nobody wrote", "figure": "5"}]}
    job = T.Job([], "?", grid / lang, None, f"{quote} {right}", lang)
    got = T.read(lambda s, u: json.dumps(answer), [], "?", grid / lang, None, note, job.reply, lang, [C.for_reader(job)])
    found = [x for v in got.values() for x in v]
    assert [x["said"] for x in found] == [quote] and "C5" in found[0]["message"]
    assert len(note["dropped"]) == 2 and any("it stands there" in x for x in note["dropped"]) and all(x.startswith((kind, "claim")) for x in note["dropped"])


# ---- a field that is empty or odd drops nothing ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["chart", "worst", "figure", "wrong number"])
@pytest.mark.parametrize("lang, quote", [("en", "EBITDA rose to 6.9 in 2027."), ("fr", "Les loyers montent à 15,3 en 2027."), ("ar", "ارتفع الإيجار إلى 15.3 في 2027.")])
def test_an_objection_with_its_figures_in_another_field_is_not_dropped(grid, lang, quote, kind):
    """The reader found that a value rose which fell, called it a fault of the chart and gave the two values of the file: no proof took it on."""
    import json
    note, p = {}, {"kind": kind, "file": C.REPLY, "quote": quote, "against": "", "against_file": "Plan.xlsx", "values": ["9.1", "6.9"], "fix": "It fell."}
    job = T.Job([], "?", grid / lang, None, quote, lang)
    got = T.read(lambda s, u: json.dumps({"problems": [p]}), [], "?", grid / lang, None, note, quote, lang, [C.for_reader(job)])
    assert [x["said"] for v in got.values() for x in v] == [quote] and note["dropped"] == []


def test_what_is_right_in_one_year_is_not_right_in_a_sentence_without_a_year(grid):
    """The row has five years. A figure of an earlier one is asked about; the last one is what the sentence means."""
    row = GRID["en"][1]["Net debt"]
    assert _outcome(_ask(grid / "en", f"Net debt is {row[1]}.", str(row[1]), at="nowhere")[0]) == "open"
    assert _outcome(_ask(grid / "en", f"Net debt is {row[-1]}.", str(row[-1]), at="nowhere")[0]) == "refuted"
    assert _outcome(_ask(grid / "en", f"Net debt is {row[1]}.", str(row[1]), at="Plan!F5", right=str(row[-1]))[0]) == "open"


def test_the_right_figure_in_a_wrong_sentence_is_asked_about(grid):
    """"It fell to 26.3": the figure is right, and the objection is to the word."""
    x = GRID["en"][1]["Net debt"][2]
    assert _outcome(_ask(grid / "en", f"Net debt rose to {x} in 2027.", str(x), at="Plan!D5", right=f"Net debt fell to {x}")[0]) == "open"


@pytest.mark.parametrize("figure", ["", "nowhere", "2027", "EBITDA", "€ million", "€7.8 million"])
@pytest.mark.parametrize("more, outcome", [({"at": "Plan!C4"}, "shown"), ({"at": "nowhere"}, "open"), ({}, "open"), ({"at": "C99"}, "open"), ({"calc": "no sum"}, "open")])
def test_an_odd_field_drops_nothing(grid, figure, more, outcome):
    got, log = _ask(grid / "en", "EBITDA is €7.8 million in 2027.", figure, right="€8.7 million", **more)
    assert got and (_outcome(got) == outcome or figure in ("EBITDA", "2027") and _outcome(got) == "open"), (got, log)


def test_the_sentence_is_found_by_its_figure_when_the_reader_leaves_it_out(grid):
    got, _ = _ask(grid / "en", "", "€7.8 million", reply="Sales grow. EBITDA is €7.8 million in 2027.", at="Plan!C4")
    assert _outcome(got) == "shown" and "8.7" in got


# ---- a sum refutes only when the sentence or the reader names it --------------------------------------------------------------------------
def test_a_sum_that_happens_to_fit_refutes_nothing(grid):
    got, _ = _ask(grid / "en", "The bridge loan is €37.9 million.", "€37.9 million", at="nowhere")         # 28.5 + 9.4
    assert _outcome(got) == "open"
    assert _ask(grid / "en", "The bridge loan is €37.9 million.", "€37.9 million", at="nowhere", reply="The bridge loan is €37.9 million. (28.5 + 9.4 = €37.9 million)")[0] is False
    assert _ask(grid / "en", "EBITDA and net debt make €37.9 million in 2026.", "€37.9 million", calc="Plan!B4+Plan!B5", right="€39.7 million")[0] is False


def test_the_values_of_a_calculation_stand_beside_their_cells_in_its_order(grid):
    got, _ = _ask(grid / "en", "Net debt over EBITDA is 3.9x in 2027.", "3.9x", calc="Plan!C5/Plan!C4", right="2.9x")
    assert _outcome(got) == "shown" and got.index("C4") < got.index("8.7") < got.index("C5") < got.index("24.9") < got.index("2.9x") < got.index("3.9x")


@pytest.mark.parametrize("quote, calc, right", [("Net debt over EBITDA is 3.9x.", "Plan!C5/Plan!C4", "2.9x"), ("The cover is 3.9x in 2027.", "Plan!C5/Plan!C4", "2.9x"),
                                                ("Net debt over EBITDA is 3.9x in 2027.", "Plan!C3/Plan!C4", "7.7x"), ("Net debt over EBITDA is 3.9x in 2027.", "Plan!C5/Plan!C4", "4.4x")])
def test_a_calculation_of_which_the_sentence_does_not_speak_is_a_question(grid, quote, calc, right):
    got, log = _ask(grid / "en", quote, "3.9x", calc=calc, right=right)
    assert _outcome(got) == "open", (got, log)


# ---- what the person reads ----------------------------------------------------------------------------------------------------------
def test_three_at_most_the_proven_ones_first_and_the_rest_counted(grid):
    root, points = grid / "en", []
    for n, (quote, at) in enumerate([("The bank fee is 1.7%.", "nowhere"), ("The 43 ovens run.", "nowhere"), ("The lease ends in 2031.", "nowhere"), ("EBITDA is €7.8 million in 2027.", "Plan!C4"), ("Loans cost 6.1%.", "nowhere")]):
        got, _ = _ask(root, quote, (S.mentions(quote) or [type("m", (), {"text": "2031"})])[0].text.strip(), at=at)
        points.append({"said": quote, "told": got, "problem": {"figure": "", "quote": quote}, "message": ""})
    line = C.told(points)
    assert line.startswith("Please check: \u201cEBITDA is €7.8 million in 2027\u201d: Plan.xlsx, Plan C4 (EBITDA, 2027): €8.7m, not €7.8 million.") and line.count("could not be confirmed in the files") == 2 and line.endswith("And 2 more.")
