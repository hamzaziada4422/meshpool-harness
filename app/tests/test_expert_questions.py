"""What a senior reviewer would ask before signing is asked, once, with what hangs on it (30 Dec 2026: inputs without a source and an exit multiple
that names no peers were found and written to qa.json only). A list, a tracker, a budget and a layout of the person's own get no such question."""
import json
import re
import time
from pathlib import Path

import pytest
from openpyxl.styles import Font

import audit_books as A
from engines.forge.common import find_soffice
from meshpool_harness import dcf_net as NET
from meshpool_harness import office_finish as OF
from meshpool_harness.filereply import spelled

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
BLUE = Font(color="FF0000FF")


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _turn(root, save, request="Build me a valuation model of the company in Excel", reply="The model is in model.xlsx.", before=None):
    root.mkdir(exist_ok=True)
    since = time.time() - 2
    save(root / "model.xlsx")
    g = OF.Gate(root, since, request=request, before=before)
    sent = []
    while len(sent) < 6 and (msg := g.step(reply)):
        sent.append(msg)
    under = spelled(g.asks)                       # a question stands in the line of checks under the answer, and in no word of the app's own in it (31 Dec 2026)
    assert not [x for x in under if x in g.note], g.note
    return sent, "\n\n".join([g.note] * bool(g.note) + under)


def _sourced(gaps=("Growth", "Margin", "Tax rate")):
    """A model with a Source column, empty beside some inputs. The margin moves the answer most: a tenth more of it adds 10% to the value, a tenth more
    growth 2.7%, a tenth more tax takes 0.2% off."""
    rows = [("Sales in 2026 (USD m)", 200), ("Growth", 0.2), ("Margin", 0.3), ("Tax rate", 0.02), ("Discount rate", 0.09)]
    wb = A.book(Inputs=[("Item", "Value", "Source"), *[(n, v, None if n in gaps else "Annual report 2025, page 41") for n, v in rows]],
                DCF=[("USD m", 2026, 2027, 2028, 2029), ("Sales", "=Inputs!$B$2", *[f"={c}2*(1+Inputs!$B$3)" for c in "BCD"]), ("Profit", *[f"={c}2*Inputs!$B$4" for c in "BCDE"]),
                     ("Tax", *[f"=-{c}3*Inputs!$B$5" for c in "BCDE"]), ("Cash flow", *[f"={c}3+{c}4" for c in "BCDE"])], Summary=[("Value today (USD m)", "=NPV(Inputs!$B$6,DCF!B5:E5)")])
    for r in range(2, 7):
        wb["Inputs"][f"B{r}"].font = BLUE
    return wb


def _count(text, word) -> int:
    return len(re.findall(word, text))


def test_inputs_without_a_source_are_one_question_with_the_one_that_matters_most(tmp_path):
    sent, note = _turn(tmp_path / "w", _sourced().save)
    assert not [m for m in sent if "are not right yet" in m], sent
    assert re.search(r"(?i)\bsource", note), note
    assert re.search(r"\b3\b|\bthree\b", note) and "Margin" in note and "Value today" in note, note
    assert _count(note.lower(), "source") == 1 and "Growth" not in note, note


def test_a_model_with_all_its_sources_gets_no_question(tmp_path):
    assert _turn(tmp_path / "w", _sourced(gaps=()).save) == ([], "")


# ------------------------------------------------------------------------------------------------ an exit multiple and its peers
def _dcf(multiple, source, tmp_path):
    cfg = json.loads((Path(__file__).parent / "data" / "dcf_kit" / "filled.json").read_text(encoding="utf-8"))
    cfg["terminal"]["exit_multiple"] = {"value": multiple, "source": source, "rationale": ""}
    return lambda p: NET.kit().build(cfg, str(p))


def test_an_exit_multiple_without_peers_is_asked_about_with_what_a_turn_is_worth(tmp_path):
    sent, note = _turn(tmp_path / "w", _dcf(9.0, "Our own view, December 2026", tmp_path), "Build a DCF of Harbor Biscuit Co in Excel")
    assert not [m for m in sent if "names no peer set" in m], sent
    assert re.search(r"(?i)exit multiple|EV/EBITDA", note) and re.search(r"(?i)\bpeers?\b", note), note
    assert _count(note, r"(?i)\bpeers?\b") <= 2 and re.search(r"\b9(?:\.0)?x?\b", note), note
    assert re.search(r"(?i)one turn|1x|one more|a turn", note), note


def test_an_exit_multiple_from_named_peers_gets_no_question(tmp_path):
    _, note = _turn(tmp_path / "w", _dcf(10.5, "Median of Alpha Foods 10.5x, Beta Snacks 9.8x and Gamma Bakers 11.2x, 14 Dec 2026", tmp_path), "Build a DCF of Harbor Biscuit Co in Excel")
    assert not re.search(r"(?i)exit multiple|names no peer", note), note


# ------------------------------------------------------------------------------------------------ no question at all
def _list():
    wb = A.book(Guests=[("Name", "Table", "Seats"), ("Lena", 4, 2), ("Omar", 4, 1), ("Ines", 7, 3)])
    for r in (2, 3, 4):
        wb["Guests"][f"C{r}"].font = BLUE
    return wb


def _budget():
    wb = A.book(Budget=[("Line", "January", "February"), ("Rent", 900, 900), ("Food", 410, 380), ("Total", "=SUM(B2:B3)", "=SUM(C2:C3)")])
    for c in ("B2", "C2", "B3", "C3"):
        wb["Budget"][c].font = BLUE
    return wb


def _own_layout():
    """The person's model: blue inputs, no Source column anywhere."""
    wb = A.lender_case()
    for r in range(2, 9):
        wb["Inputs"][f"B{r}"].font = BLUE
    return wb


@pytest.mark.parametrize("make, request_, before", [
    (_list, "Make a guest list in Excel", None), (A.tracker, "Make me a tracker in Excel", None), (_budget, "Make a budget for January and February in Excel", None),
    (_own_layout, "Set the tax rate to 25% in model.xlsx", {"model.xlsx"})], ids=["a list", "a tracker", "a budget", "their own layout"])
def test_a_list_a_tracker_a_budget_and_their_own_layout_get_no_question(make, request_, before, tmp_path):
    sent, note = _turn(tmp_path / "w", make().save, request_, before=before)
    assert not [m for m in [*sent, note] if re.search(r"(?i)\bsources?\b|\bpeers?\b", m)], (sent, note)


def _lead_tracker():
    """Where a lead came from is no source of a figure."""
    wb = A.book(Pipeline=[("Lead", "Value", "Chance", "Weighted", "Source"), ("Halden", 40000, 0.5, "=B2*C2", "Trade fair"), ("Merrow", 25000, 0.2, "=B3*C3", None),
                          ("Tarn", 61000, 0.7, "=B4*C4", None), ("Total", "=SUM(B2:B4)", None, "=SUM(D2:D4)", None)], Forecast=[("Expected sales", "=Pipeline!D5")])
    for r in (2, 3, 4):
        wb["Pipeline"][f"B{r}"].font = BLUE
    return wb


def _choices():
    """The days of a year, the length of the plan and the case that runs are choices: nobody measured them."""
    wb = A.book(Inputs=[("Item", "Value", "Source"), ("Sales in 2026 (USD m)", 200, "Annual report 2025"), ("Receivable days", 45, "Annual report 2025"), ("Days in the year", 365, None), ("Scenario (1 to 3)", 2, None),
                        ("Growth", 0.05, "Order book, December 2026")],
                Model=[("USD m", 2026, 2027, 2028), ("Sales", "=Inputs!$B$2", "=B2*(1+Inputs!$B$6*Inputs!$B$5)", "=C2*(1+Inputs!$B$6*Inputs!$B$5)"),
                       ("Receivables", *[f"={c}2*Inputs!$B$3/Inputs!$B$4" for c in "BCD"])], Summary=[("Receivables in 2028 (USD m)", "=Model!D3")])
    return wb


@pytest.mark.parametrize("make, request_", [(_lead_tracker, "Make a tracker of our leads in Excel"), (_choices, "Build me a model of our receivables in Excel")], ids=["where leads came from", "choices"])
def test_what_is_no_measured_figure_gets_no_question(make, request_, tmp_path):
    sent, note = _turn(tmp_path / "w", make().save, request_, before=set())
    assert not [m for m in [*sent, note] if re.search(r"(?i)\bno source\b", m)], (sent, note)


# ------------------------------------------------------------------------------------------------ the same in other models and languages
def _hypotheses():
    """A French plan, nothing in blue, the source missing beside two figures; the price weighs more than the rent."""
    return A.book(**{"Hypothèses": [("Libellé", "Valeur", "Source"), ("Chambres", 80, "Permis de construire"), ("Prix de la chambre (€)", 120, None), ("Loyer annuel (€)", 300000, None), ("Taux d'occupation", 0.7, "Étude de marché 2026")],
                     "Compte": [("€", 2027, 2028), ("Chiffre d'affaires", *["='Hypothèses'!$B$2*'Hypothèses'!$B$3*'Hypothèses'!$B$5*365"] * 2), ("Loyer", *["=-'Hypothèses'!$B$4"] * 2), ("Résultat", "=B2+B3", "=C2+C3")],
                     "Synthèse": [("Résultat 2028 (€)", "=Compte!C4")]})


def _no_column():
    """An inputs sheet of a new model without a Source column at all, in blue as a bank has it."""
    wb = _sourced(gaps=())
    for r in range(1, 7):
        wb["Inputs"][f"C{r}"] = None
    return wb


@pytest.mark.parametrize("make, request_, wants", [
    (_hypotheses, "Construis un modèle d'hôtel dans Excel", ("2 chiffres", "Prix de la chambre", "Résultat 2028", "source")),
    (_no_column, "Build me a valuation model of the company in Excel", ("5 typed figures", "Value today", "source")),
    (_sourced, "اعمل نموذج تقييم للشركة في إكسل", ("مصدر", "Margin", "Value today", "وعددها 3"))], ids=["French, nothing blue", "no Source column", "asked in Arabic"])
def test_the_source_question_in_other_models_and_languages(make, request_, wants, tmp_path):
    sent, note = _turn(tmp_path / "w", make().save, request_, reply="", before=set())
    assert all(w in note for w in wants) and len(sent) == 1, note


def test_what_the_person_gave_in_the_chat_is_not_asked_for(tmp_path):
    _, note = _turn(tmp_path / "w", _sourced().save, "Build me a valuation model in Excel: growth 20%, margin 30%, tax rate 2%")
    assert "source" not in note, note
    _, note = _turn(tmp_path / "x", _sourced().save, "Build me a valuation model in Excel: growth 20%, margin 30%")
    assert note.startswith("Tax rate (Inputs!B5) in model.xlsx has no source. At 0.022 instead of 0.02, Value today (USD m) would be "), note


def test_the_question_is_asked_once_and_again_only_when_another_figure_joins(tmp_path):
    def turn(gaps, n):
        (tmp_path / "w").mkdir(exist_ok=True)
        since = time.time() - 2
        _sourced(gaps).save(tmp_path / "w" / "model.xlsx")
        g = OF.Gate(tmp_path / "w", since, session_dir=tmp_path / "s", request="Build me a valuation model of the company in Excel")
        while g.step("The model is in model.xlsx."):
            pass
        assert g.note == ""
        return "\n".join(spelled(g.asks))
    assert "3 typed figures" in turn(("Growth", "Margin", "Tax rate"), 1)
    assert turn(("Growth", "Margin", "Tax rate"), 2) == "" == turn(("Growth",), 3)
    assert "no source" in turn(("Growth", "Discount rate"), 4)


def test_an_answer_that_says_so_itself_is_not_followed_by_the_same_words(tmp_path):
    sent, note = _turn(tmp_path / "w", _sourced().save, reply="The model is in model.xlsx. The growth, margin and tax rate are my assumptions; send me your sources.")
    assert (sent, note) == ([], "")


# ------------------------------------------------------------------------------------------------ multiples
def _buyout(exit_, source, entry=8, names=("Entry multiple", "Exit multiple"), source_head="Source"):
    return A.book(Inputs=[("Input", "Value", source_head), ("EBITDA at entry ($m)", 24, "2026 accounts"), (names[0], entry, "Offer of 3 December 2026"), ("Debt at entry ($m)", 96, "Term sheet"),
                          ("EBITDA growth", 0.07, "Plan of the company"), (names[1], exit_, source), ("Years held", 5, "Fund rules")],
                  Returns=[("$m", "Value"), ("Equity invested", "=Inputs!B2*Inputs!B3-Inputs!B4"), ("EBITDA at exit", "=Inputs!B2*(1+Inputs!B5)^Inputs!B7"), ("Enterprise value at exit", "=B3*Inputs!B6"),
                           ("Equity value at exit", "=B4-Inputs!B4"), ("Money multiple", "=B5/B2"), ("IRR", "=B6^(1/Inputs!B7)-1")])


@pytest.mark.parametrize("exit_, source, names, head", [
    (10, "Sector view, December 2026", ("Entry multiple", "Exit multiple"), "Source"), (10.5, "Avis de la direction", ("Multiple d'acquisition", "Multiple de sortie"), "Source"),
    (11, "تقدير الإدارة", ("مضاعف الشراء", "مضاعف التخارج"), "المصدر"), (10, None, ("Entry multiple", "Exit multiple"), "Source")], ids=["a sector view", "French", "Arabic", "nothing beside it"])
def test_a_sale_above_the_price_paid_needs_companies_behind_it(exit_, source, names, head, tmp_path):
    _, note = _turn(tmp_path / "w", _buyout(exit_, source, names=names, source_head=head).save, "Build me a buyout model in Excel")
    assert f"{names[1]} (Inputs!B6) in model.xlsx is {exit_}x and names no peers. With one turn more, {exit_ + 1}x, " in note and "no source" not in note, note
    assert re.search(r"(Money multiple|IRR|Equity value at exit) would be", note), note


@pytest.mark.parametrize("exit_, source", [
    (8, "Prudence"), (7.5, "Our own view"), (10, "Halden 10,5x, Merrow 9,8x, 14 December 2026"), (10, "Halden trades at 10.5x and Merrow at 9.8x"), (10, "Median of Halden, Merrow and Osric, 14 Dec 2026"),
    (10, "10.5x Halden, 9.8x Merrow"), (10, "وسيط هالدن 10.5x وميرو 9.8x"), (10, "Agreed in the term sheet"), (10, "Damodaran, food processing, January 2026")],
    ids=["as bought", "below", "decimal comma", "trades at", "a list", "figure first", "Arabic", "agreed", "published table"])
def test_a_multiple_with_ground_under_it_gets_no_question(exit_, source, tmp_path):
    _, note = _turn(tmp_path / "w", _buyout(exit_, source).save, "Build me a buyout model in Excel")
    assert not re.search(r"(?i)peers|no source", note), note


def test_a_multiple_the_person_gave_gets_no_question(tmp_path):
    _, note = _turn(tmp_path / "w", _buyout(10, "Given in the request").save, "Build me a buyout model in Excel with an exit at 10x")
    assert "peers" not in note, note


# ------------------------------------------------------------------------------------------------ figures of a file that disagree
def _rates(kd_after=0.06, covenant=1.2):
    """A small DCF with its discount rate built up beside it, and a check on the cover of interest."""
    wb = A.book(Inputs=[("Item", "Value", "Source"), ("Sales in 2026 (USD m)", 200, "Annual report 2025"), ("Growth", 0.05, "Order book, December 2026"), ("Margin", 0.3, "Average of 2023 to 2025"),
                        ("Risk-free rate", 0.04, "Treasury, 14 December 2026"), ("Pre-tax cost of debt", 0.08, "Loan agreement"), ("Tax rate", 0.25, "Tax law"), ("After-tax cost of debt", kd_after, "Worked out by hand"),
                        ("Cost of equity", 0.11, "CAPM, 14 December 2026"), ("WACC", 0.095, "Half debt, half equity"), ("Lowest interest cover", covenant, "Loan agreement"), ("Interest a year (USD m)", 20, "Loan agreement")],
                DCF=[("USD m", 2026, 2027, 2028, 2029), ("Sales", "=Inputs!$B$2", *[f"={c}2*(1+Inputs!$B$3)" for c in "BCD"]), ("Profit", *[f"={c}2*Inputs!$B$4" for c in "BCDE"]), ("Tax", *[f"=-{c}3*Inputs!$B$7" for c in "BCDE"]),
                     ("Cash flow", *[f"={c}3+{c}4" for c in "BCDE"]), ("Interest cover", *[f"={c}3/Inputs!$B$12" for c in "BCDE"])],
                Summary=[("Value today (USD m)", "=NPV(Inputs!$B$10,DCF!B5:E5)")], Checks=[("Check", "Result"), ("Interest cover stays above the loan agreement", '=IF(MIN(DCF!B6:E6)>=Inputs!$B$11,"OK","FAIL")')])
    return wb


@pytest.mark.parametrize("request_, wants", [("Build a DCF of the company in Excel", ("tax is counted twice in the cost of debt (8.0% pre-tax, 4.5% after tax at a 25% rate)", "Unusual in model.xlsx, and it may be meant")),
                                             ("Construis un DCF de la société dans Excel", ("le taux d'actualisation ne découle pas de ses composantes", "Inhabituel dans model.xlsx, et peut-être voulu"))], ids=["English", "French"])
def test_a_discount_rate_that_does_not_follow_from_its_parts_is_asked_about(request_, wants, tmp_path):
    sent, note = _turn(tmp_path / "w", _rates(kd_after=0.045).save, request_)
    assert not [m for m in sent if "are not right yet" in m] and all(w in note for w in wants), note
    assert _turn(tmp_path / "x", _rates().save, request_) == ([], "")


def test_a_covenant_that_is_missed_is_told(tmp_path):
    _, note = _turn(tmp_path / "w", _rates(covenant=4).save, "Build a DCF of the company in Excel")
    assert "Unusual in model.xlsx" in note and "Checks!B2" in note and "Interest cover stays above the loan agreement" in note and "FAIL" in note, note


def test_a_word_a_checker_looks_for_and_does_not_find_is_no_question():
    """Rows, tabs and tables that the DCF rubric knows by an English name."""
    missing = ("revenue_build", "da", "nwc", "tv_gordon", "structure", "football_complete", "market_driven", "shares_sourced", "live_formulas")
    assert not [k for k in missing if OF._dcf_asks({"id": "M1", "key": k, "status": "fail", "detail": "not found", "where": "Inputs!B3"}, {"fails": []})]
    assert OF._dcf_asks({"id": "M8", "key": "wacc_build", "status": "fail", "detail": "the WACC build lacks: beta", "where": "Inputs!B3"}, {"fails": []}) is None
    asked = OF._dcf_asks({"id": "M41", "key": "one_date", "status": "fail", "detail": "the valuation date differs between tabs (Cover!B3 31 Dec 2026, DCF!B2 14 Dec 2026): keep one valuation date cell", "where": "Cover!B3"}, {"fails": []})
    assert asked["level"] == "question" and "keep one" not in asked["said"] and "DCF!B2" in asked["said"], asked
    from meshpool_harness.filereply import odd
    assert odd(asked, 2) == "la date d'évaluation n'est pas la même sur toutes les feuilles"


def test_a_disagreement_of_the_rubric_carries_the_cell_of_its_figure(tmp_path):
    """The rubric's own findings, not made up here: debt in the bridge against the balance sheet, and D&A that fades without a reason."""
    from engines.valuation import dcf_md, dcf_substance as S
    from meshpool_harness.filereply import odd
    A.book(Inputs=[("Input", "Unit", "Value", "Source"), ("Debt (USD m)", "m", 90, "Plan"), ("Cash (USD m)", "m", 12, "Plan"), ("Depreciation and amortisation / revenue", "%", 0.017, "Plan"),
                   ("Depreciation and amortisation / revenue, last forecast year", "%", 0.05, "Plan")],
           Historicals=[("USD m", 2024, 2025), ("Total borrowings", 120, 140), ("Cash and cash equivalents", 11, 12)]).save(tmp_path / "m.xlsx")
    bk = dcf_md._Book(str(tmp_path / "m.xlsx"), values=dcf_md.load_workbook(tmp_path / "m.xlsx", data_only=True))
    got = [OF._dcf_asks({**S._bridge_ties(bk), "id": "x"}, {"fails": []}), OF._dcf_asks({**S._history_tie(bk), "id": "x"}, {"fails": []})]
    assert [(x["where"], x["level"], odd(x, 0)) for x in got] == [("Inputs!C2", "question", got[0]["said"]), ("Inputs!C4", "question", got[1]["said"])], got
    assert got[0]["said"] == "debt 90 in the bridge against 140 in the statements, with no source" and "tie it" not in got[0]["said"]
