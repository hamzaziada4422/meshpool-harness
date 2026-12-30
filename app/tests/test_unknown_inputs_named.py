"""An input that no formula takes up is named, with its value, wherever the person looks: in the result, on the Cover and in what is printed (30 Dec
2026: a litigation provision, minority interests and an earn-out were accepted and never mentioned again). A near name is suggested and never
applied. Inputs that are all taken up get no word."""
import copy
import json
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

from engines.forge.common import find_soffice
from engines.sheets import recipe_deal as R
from meshpool_harness import dcf_net as NET
from test_deal_structure import BASE

DATA = Path(__file__).parent / "data" / "dcf_kit" / "filled.json"
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _filled() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _cover(path) -> str:
    return "\n".join(str(c.value) for row in load_workbook(path)["Cover"].iter_rows() for c in row if c.value is not None)


def _put(o, path, value):
    *way, last = path
    for k in way:
        o = o[k]
    o[last] = value
    return value


def _shows(text, value) -> bool:
    """The value as given, as a percent or with its thousands marked."""
    forms = {f"{value:g}", f"{value:,}", str(value), f"{value * 100:g}%"}
    return any(re.search(rf"(?<![\d.]){re.escape(x)}(?![\d])", text) for x in forms)


# ------------------------------------------------------------------------------------------------ the DCF kit
# name: (where it is put, what is put there, the figure to look for)
DCF = {
    "litigation_provision": (("history", "litigation_provision"), [0, 0, 0, 40, 61], 61), "minority_interest_value": (("minority_interest_value",), {"value": 517, "source": "Annual report, page 12"}, 517),
    "pension_deficit": (("market", "pension_deficit"), {"value": 83, "source": "Note 20"}, 83), "loyalty_discount": (("drivers", "loyalty_discount"), {"value": 0.013, "source": "Plan"}, 0.013),
    "churn": (("segments", 0, "churn"), {"value": 0.071, "source": "Plan"}, 0.071), "liquidity_premium": (("wacc", "liquidity_premium"), {"value": 0.017, "source": "Board paper"}, 0.017),
    "fade_years": (("terminal", "fade_years"), {"value": 7, "source": "Plan"}, 7), "sales_adj_storm": (("scenarios", "sales_adj_storm"), {"value": -0.19, "source": "Plan"}, -0.19),
    "ev_sales": (("peers", 0, "ev_sales"), 1.37, 1.37), "stake_bought": (("precedents", 0, "stake_bought"), 0.63, 0.63), "asset_value": (("weights", "asset_value"), 0.21, 0.21)}


@pytest.mark.parametrize("name", DCF)
def test_the_dcf_kit_names_an_input_it_does_not_use(name, tmp_path, capsys):
    way, given, figure = DCF[name]
    cfg = _filled()
    _put(cfg, way, given)
    res = NET.kit().build(copy.deepcopy(cfg), str(tmp_path / "a.xlsx"))
    said = [p for p in res["open_points"] if name in p]
    assert said and _shows(said[0], figure), res["open_points"]
    assert name in _cover(tmp_path / "a.xlsx")
    (tmp_path / "in.json").write_text(json.dumps(cfg), encoding="utf-8")
    capsys.readouterr()
    assert NET.kit().main(["build", str(tmp_path / "in.json"), str(tmp_path / "b.xlsx")]) == 0
    out = capsys.readouterr().out
    assert name in out and "No open points" not in out, out


@pytest.mark.parametrize("given, means", [("tax", "income_tax"), ("debt", "total_debt"), ("capital_expenditure", "capex")])
def test_a_near_name_in_the_history_is_suggested_and_not_applied(given, means, tmp_path):
    cfg = _filled()
    values = cfg["history"].pop(means)
    cfg["history"][given] = values
    res = NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    said = [p for p in res["open_points"] if re.search(rf"\b{given}\b", p)]
    assert said and means in said[0], res["open_points"]


def test_many_unused_inputs_are_all_named(tmp_path):
    cfg = _filled()
    names = [f"extra_line_{k}" for k in range(12)]
    cfg["history"].update({n: [1, 2, 3, 4, 5 + k] for k, n in enumerate(names)})
    res = NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    cover = _cover(tmp_path / "a.xlsx")
    assert [n for n in names if n not in "\n".join(res["open_points"]) or n not in cover] == []


def test_the_right_dcf_inputs_get_no_word(tmp_path, capsys):
    (tmp_path / "in.json").write_text(json.dumps(_filled()), encoding="utf-8")
    assert NET.kit().main(["build", str(tmp_path / "in.json"), str(tmp_path / "a.xlsx")]) == 0
    assert "No open points." in capsys.readouterr().out


def test_notes_beside_an_input_are_not_inputs(tmp_path):
    """A source, a reason or a page number beside a figure explains it."""
    cfg = _filled()
    cfg["wacc"]["risk_free"].update(rationale="Ten year yield", date="14 Dec 2026", page=3)
    cfg["_comment"] = "Filled by hand"
    assert NET.kit().build(cfg, str(tmp_path / "a.xlsx"))["open_points"] == []


def test_a_named_line_changes_no_cell_of_the_model(tmp_path):
    """Named, not guessed: with tax and beta left over, every tab but the Cover and the Checks stays as it was."""
    cfg, plain = _filled(), _filled()
    cfg["history"]["tax"], cfg["beta"] = [9, 9, 9, 9, 9], 1.9
    NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    NET.kit().build(plain, str(tmp_path / "b.xlsx"))
    a, b = load_workbook(tmp_path / "a.xlsx"), load_workbook(tmp_path / "b.xlsx")
    for ws in b.worksheets:
        if ws.title != "Cover":
            assert [[c.value for c in r] for r in a[ws.title].iter_rows()] == [[c.value for c in r] for r in ws.iter_rows()], ws.title


ODD = {"a sixth year": (("history", "capex"), [-55, -60, -66, -72, -80, -91], ["6 values for 5 years", "-91"]),
       "a year short": (("history", "cash"), [100, 120, 150, 170], ["4 values for 5 years", "zero"]),
       "a multiple as text": (("peers", 1, "pe"), "16.5x", ["pe of Beta Snacks", "16.5x"]),
       "a multiple with its source": (("precedents", 0, "ev_ebitda"), {"value": 12.5, "source": "Press"}, ["ev_ebitda of Delta Cookies", "12.5"]),
       "a range beside a figure": (("wacc", "risk_free", "high"), 0.0517, ["high in wacc, risk_free", "0.0517"]),
       "a name with a capital": (("history", "Goodwill"), [1, 2, 3, 4, 77], ["Goodwill in history", "77"]),
       "a name in Arabic": (("\u0645\u062e\u0635\u0635",), 61, ["\u0645\u062e\u0635\u0635", "61"]),
       "a group": (("regions",), {"North": 0.6, "South": 0.4}, ["regions", "North 0.6", "South 0.4"]),
       "a figure under another word": (("market", "price", "amount"), 43.5, ["amount in market, price", "43.5", "Did you mean value?"])}


@pytest.mark.parametrize("case", ODD)
def test_what_the_dcf_kit_cannot_read_is_named_too(case, tmp_path):
    way, given, words = ODD[case]
    cfg = _filled()
    _put(cfg, way, given)
    res = NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    said = [p for p in res["open_points"] if all(w in p for w in words)]
    assert len(said) == 1 and [p for p in res["open_points"] if p not in said and "TO RESEARCH" not in p] == [], res["open_points"]
    assert said[0] in _cover(tmp_path / "a.xlsx")


def test_a_line_of_the_history_file_is_not_lost_on_the_way(tmp_path, capsys):
    """init took company, years and history from the file and dropped the rest."""
    given = {"company": "Harbor Biscuit Co", "currency": "USD", "unit": "millions", "years": [2024, 2025], "source": "Annual report",
             "history": {"revenue": [1120, 1250], "tax": [-48, -56]}, "net_debt": 317, "valuation_date": "2026-06-30"}
    (tmp_path / "h.json").write_text(json.dumps(given), encoding="utf-8")
    K = NET.kit()
    assert K.main(["init", str(tmp_path / "h.json"), str(tmp_path / "in.json")]) == 0
    first = capsys.readouterr().out
    assert K.main(["build", str(tmp_path / "in.json"), str(tmp_path / "a.xlsx")]) == 0
    second, cover = capsys.readouterr().out, _cover(tmp_path / "a.xlsx")
    for name, figure in (("net_debt", "317"), ("valuation_date", "2026-06-30"), ("tax", "-48, -56")):
        assert all(re.search(rf"\b{name}\b[^\n]*{figure}", t) for t in (first, second, cover)), (name, first, second)


def test_what_explains_a_figure_or_is_empty_gets_no_word(tmp_path):
    cfg = _filled()
    cfg.update(ticker="HBC", country="US", exchange="NYSE", sector="Food", prepared_by="J. Doe", extra=None, options=[], leases={"value": None, "source": ""})
    cfg["peers"][0].update(country="US", url="https://example.com", page=4, note="Closest in size", ev_sales=None)
    cfg["history"].update(goodwill=[None] * 5, revenue_source="Note 4")
    cfg["market"].update(date="14 Dec 2026", price_note="Closing price")
    assert NET.kit().build(cfg, str(tmp_path / "a.xlsx"))["open_points"] == []


def test_every_name_the_kit_knows_is_read(tmp_path):
    """The names come from the file init writes. One that no tab reads would be a line lost without a word."""
    K, seen = NET.kit(), set()

    class Seen(dict):
        way = ()

        def __getitem__(self, k):
            seen.add((*self.way, k))
            return super().__getitem__(k)

        def get(self, k, d=None):
            return self[k] if k in self else d

    def wrap(v, way=()):
        if isinstance(v, dict) and "value" not in v:
            out = Seen({k: wrap(x, (*way, k)) for k, x in v.items()})
            out.way = way
            return out
        return [wrap(x, way) for x in v] if isinstance(v, list) and v and isinstance(v[0], dict) else v
    cfg = _filled()
    model = K.Model(cfg)
    model.c = wrap(K.defaults_from({**K.blank_financials("X", years=cfg["hist_years"]), "history": cfg["history"]}))
    model.build(str(tmp_path / "a.xlsx"))
    known = {(*w, k) for w, k in K._places(K._tree(model.c))}
    unread = {k for k in known - seen if k[0] not in ("ticker", "country", "unit", "currency", "forecast_years", "history_warnings", "hist_years")}
    assert not unread          # those seven are text about the company, or read when the model is set up


def test_the_kit_and_the_recipes_name_lines_the_same_way():
    import inspect
    from engines.sheets import given as G
    K = NET.kit()
    for f in ("_norm", "_is_note", "_left", "_empty", "_shown", "_places", "_meant", "not_used"):
        assert inspect.getsource(getattr(K, f)) == inspect.getsource(getattr(G, f)), f
    assert (K._NOTE, K._BESIDE, K._ABOUT) == (G._NOTE, G._BESIDE, G._ABOUT)


# ------------------------------------------------------------------------------------------------ the buyout recipe
def _words(res) -> str:
    """What the result says, without the inputs it repeats."""
    return json.dumps({k: v for k, v in res.items() if k not in ("inputs", "path")}, default=str, ensure_ascii=False)


DEAL = {"earn_out": (("earn_out",), 250, 250), "senior_note_rate": (("senior_note_rate",), 0.21, 0.21), "management_fee": (("inputs", "management_fee"), {"value": 3.7, "source": "user request"}, 3.7),
        "floor": (("tranches", 0, "floor"), 0.013, 0.013), "vendor_loan": (("structure", "vendor_loan"), 41, 41)}


@needs_office
@pytest.mark.parametrize("name", DEAL)
def test_the_buyout_recipe_names_an_input_it_does_not_use(name, tmp_path):
    way, given, figure = DEAL[name]
    spec = copy.deepcopy(BASE)
    if way[0] == "structure":
        spec["structure"] = {}
    _put(spec, way, given)
    res = R.build_from(spec, tmp_path, name="deal.xlsx")
    assert name in _words(res) and _shows(_words(res), figure), _words(res)[:600]
    assert name in _cover(res["path"])


@needs_office
def test_a_near_name_in_the_buyout_inputs_is_suggested(tmp_path):
    spec = copy.deepcopy(BASE)
    spec["inputs"]["exit_multiple"] = {"value": 13, "source": "user request"}
    said = _words(R.build_from(spec, tmp_path, name="deal.xlsx"))
    assert re.search(r"(?<!lbo_)exit_multiple", said) and "lbo_exit_multiple" in said, said[:600]


@needs_office
def test_the_right_buyout_inputs_get_no_word(tmp_path):
    spec = copy.deepcopy(BASE)
    plain = R.build_from(copy.deepcopy(spec), tmp_path, name="a.xlsx")
    assert not re.search(r"(?i)not used|unused|did you mean", _words(plain) + _cover(plain["path"]))
    spec["structure"] = {"min_cash": 5}
    spec["title"] = "BaseCo buyout"
    full = R.build_from(spec, tmp_path, name="b.xlsx")
    assert not re.search(r"(?i)not used|unused|did you mean", _words(full) + _cover(full["path"]))


def _deal(**more):
    spec = copy.deepcopy(BASE)
    spec.update(more)
    return spec


NOTES = {"label": "Notes", "multiple": 0.5, "rate": 0.12}
ODD_DEALS = {
    "a fifth tranche": (_deal(tranches=BASE["tranches"] + [NOTES, NOTES, dict(NOTES, label="Mezzanine", multiple=0.7)]), ["Mezzanine in tranches", "0.7", "four tranches"]),
    "a tranche in money": (_deal(tranches=BASE["tranches"] + [{"label": "Vendor loan", "loan": 41, "rate": 0.07}]), ["Vendor loan in tranches", "loan 41", "multiple of EBITDA"]),
    "an option below zero": (_deal(structure={"min_cash": -5}), ["min_cash in structure", "-5"]),
    "a revenue multiple without its basis": (_deal(anchors={"entry_basis": "ebitda", "entry_rev_multiple": 6.5}), ["entry_rev_multiple", "6.5", "10x EBITDA"]),
    "twelve years": (_deal(years=12), ["years (12)", "built with 10"]),
    "a year of two digits": (_deal(first_year=27), ["first_year (27)"]),
    "peers without figures": (_deal(peers=[{"name": "Alpha Foods"}, {"name": "Beta Snacks", "ebitda": 7}]), ["Alpha Foods, Beta Snacks in peers"]),
    "an unknown anchor": (_deal(anchors={"net_income_ltm": 37}), ["net_income_ltm in anchors", "37"]),
    "a range beside a figure": (_deal(inputs={**BASE["inputs"], "tax_rate": {"value": 0.25, "high": 0.31}}), ["high in inputs, tax_rate", "0.31"])}


@needs_office
@pytest.mark.parametrize("case", ODD_DEALS)
def test_what_the_buyout_recipe_cannot_use_is_named_too(case, tmp_path):
    spec, words = ODD_DEALS[case]
    res = R.build_from(copy.deepcopy(spec), tmp_path, name="deal.xlsx")
    assert any(all(w in p for w in words) for p in res["open_points"]), res["open_points"]
    assert len(res["open_points"]) == 1
    assert all(p in _cover(res["path"]) and p in " ".join(res["notes"]) for p in res["open_points"])


def test_the_open_points_stand_right_under_the_cover_once_and_in_the_books_language():
    from engines.sheets import builder as B, given as G
    for title, head in (("Harbor Biscuit Co", "Open points"), ("\u0646\u0645\u0648\u0630\u062c", "\u0646\u0642\u0627\u0637 \u0645\u0641\u062a\u0648\u062d\u0629")):
        ws = B.banker_workbook(title, title)["Cover"]
        last = max(c.row for row in ws.iter_rows() for c in row if c.value)
        ws.cell(row=last + 9, column=2)                                  # a bare cell, as a style leaves it
        G.tell(ws.parent, ["one", "two"])
        G.tell(ws.parent, ["two", "three"])
        assert [ws.cell(row=last + k, column=2).value for k in range(1, 7)] == [None, head, "one", "two", "three", None]


@needs_office
def test_a_line_added_to_a_cleaned_deal_is_named(tmp_path):
    spec = dict(R.clean(copy.deepcopy(BASE)), earn_out=250)
    spec["inputs"]["management_fee"] = {"value": 3.7}
    res = R.build_from(spec, tmp_path, name="deal.xlsx")
    said = " ".join(res["open_points"])
    assert "earn_out (250)" in said and "management_fee in inputs (3.7)" in said
    assert not any("used as given" in n and "management_fee" in n for n in res["notes"])


@needs_office
def test_the_blank_lines_of_the_prompt_are_not_inputs(tmp_path):
    """The reply the prompt asks for carries empty anchors and names for peers nobody asked for."""
    spec = _deal(title="BaseCo LBO", anchors={"ebitda_ltm": None, "entry_basis": "ebitda", "entry_rev_multiple": None, "exit_basis": "ebitda", "exit_rev_multiple": None},
                 peers=[{"name": "Veeva Systems", "ticker": "VEEV"}])
    spec = R.source_peers(R.clean(spec), task="LBO of BaseCo at 10x EBITDA with 5.5x debt")
    assert R.build_from(spec, tmp_path, name="deal.xlsx")["open_points"] == []


def test_a_confirmed_peer_beyond_the_twelfth_is_named():
    names = [f"P{k}" for k in range(1, 15)]
    task = "Trading comps for BaseCo\nPeers: " + ", ".join(names)
    asked = R.ask_peers(task, None, "", "t")
    assert len(asked["peers"]) == 12 and "P13, P14" in asked["unused"][0]
    assert R.ask_peers("Comps\nPeers: " + ", ".join(names[:12]), None, "", "t")["unused"] == []


# ------------------------------------------------------------------------------------------------ the comps recipe
@needs_office
@pytest.mark.parametrize("name, spec, figure", [
    ("control_premium", {"control_premium": 0.27}, 0.27), ("size_discount", {"size_discount": {"value": 0.15}}, 0.15), ("beta_override", {"peer": {"beta_override": 1.43}}, 1.43)])
def test_the_comps_recipe_names_an_input_it_does_not_use(name, spec, figure, tmp_path):
    from test_peer_sources import TICKERS, TODAY, fetch_facts, fetch_filings
    peers = [{"ticker": t, "name": t} for t in ("AAPL", "MSFT", "EMR")]
    spec = dict(spec)
    peers[0].update(spec.pop("peer", {}))
    kw = dict(fetch_facts=fetch_facts, fetch_price=lambda t: (100.0, "2026-12-03", "USD"), tickers=TICKERS, as_of=TODAY, fetch_filings=fetch_filings)
    res = R.build_comps({"title": "Peers", "peers": peers, **spec}, tmp_path, name="c.xlsx", **kw)
    assert name in _words(res) and _shows(_words(res), figure), _words(res)[:600]
    plain = R.build_comps({"title": "Peers", "peers": [{"ticker": t, "name": t} for t in ("AAPL", "MSFT", "EMR")]}, tmp_path, name="d.xlsx", **kw)
    assert not re.search(r"(?i)not used|unused|did you mean", _words(plain))


# ------------------------------------------------------------------------------------- the pipeline's other two recipes
def _capital(change, tmp_path):
    from test_no_reply_can_crash_an_engine_0052 import CAP, cap
    given = copy.deepcopy(CAP)
    change(given)
    return cap([given], tmp_path)


ODD_CAPITAL = {
    "an unknown input": (lambda g: g["inputs"].update(litigation_reserve={"value": 730, "source": "10-K"}), ["litigation_reserve in inputs", "730"]),
    "a line at the top": (lambda g: g.update(pension_gap=415), ["pension_gap", "415"]),
    "twelve years": (lambda g: g.update(years=12), ["years (12)", "built with 10"]),
    "a near name": (lambda g: g["inputs"].update(buy_back={"value": 990}), ["buy_back in inputs", "990", "Did you mean buyback?"])}


@pytest.mark.parametrize("case", ODD_CAPITAL)
def test_the_capital_allocation_recipe_names_what_it_does_not_use(case, tmp_path):
    change, words = ODD_CAPITAL[case]
    res = _capital(change, tmp_path)
    assert len(res["open_points"]) == 1 and all(w in res["open_points"][0] for w in words), res["open_points"]
    assert res["open_points"][0] in _cover(res["path"]) and res["open_points"][0] in " ".join(res["notes"])


def test_the_right_capital_allocation_inputs_get_no_word(tmp_path):
    res = _capital(lambda g: None, tmp_path)
    assert res["open_points"] == [] and "Open points" not in _cover(res["path"]) + " ".join(res["notes"])


@needs_office
def test_the_three_statement_recipe_names_what_it_does_not_use(tmp_path):
    from test_recipe_threestatement_dcf import PICKS, _build
    odd = {**PICKS, "beta": 1.37, "terminal_growth": {**PICKS["terminal_growth"], "high": 0.0312}}
    res = _build(tmp_path, odd)
    assert len(res["open_points"]) == 2 and _shows(" ".join(res["notes"]), 1.37) and "0.0312" in _cover(res["path"])
    (tmp_path / "right").mkdir()
    assert _build(tmp_path / "right")["open_points"] == []


# --------------------------------------------------------------------------- the blocks a script calls (builder.py)
def _book(names):
    from engines.sheets import builder as B
    wb = B.banker_workbook("Harbor Biscuit Co", "Test", "", "", middle=("Inputs", "Model"))
    book = B.assumption_book(wb["Inputs"])
    for n in names:
        book.add(n, 0.1, "num", name=n, source="test")
    return B, wb


def _dcf(wb, B, driver=None, **kw):
    d = {"key": "rev", "label": "Revenue", "start": "rev_start", "growth": "rev_growth", "fmt": "usd", **(driver or {})}
    return B.dcf_block(wb["Model"], 3, [2027, 2028, 2029], [{k: v for k, v in d.items() if v}], **kw)


ODD_BLOCKS = {"a misspelled growth": (dict(driver={"growth": None, "growht": "rev_growth"}), ["growht in drivers", "rev_growth", "Did you mean growth?"]),
              "an unknown name": (dict(names={"earn_out": "rev_growth"}), ["earn_out in names"]),
              "growth and step": (dict(driver={"step": "rev_step"}), ["step of Revenue", "rev_step", "growth"])}


@pytest.mark.parametrize("case", ODD_BLOCKS)
def test_a_block_names_the_lines_it_does_not_read(case, tmp_path):
    kw, words = ODD_BLOCKS[case]
    from engines.sheets import builder as B
    B, wb = _book([*(v for v in B.DCF_NAMES.values() if v), "rev_start", "rev_growth", "rev_step", "ebitda_margin"])
    with pytest.warns(UserWarning, match="Not used"):
        out = _dcf(wb, B, **kw)
    assert len(out["open_points"]) == 1 and all(w in out["open_points"][0] for w in words), out["open_points"]
    wb.save(tmp_path / "a.xlsx")
    assert out["open_points"][0] in _cover(tmp_path / "a.xlsx")


def test_a_multiple_typed_on_a_peer_is_named_and_a_right_block_gets_no_word(recwarn):
    from engines.sheets import builder as B
    B, wb = _book([*(v for v in B.DCF_NAMES.values() if v), "rev_start", "rev_growth", "ebitda_margin"])
    peer = {"name": "Alpha Foods", "source": "10-K", "price": 41.2, "shares": 120, "debt": 800, "cash": 150, "revenue": 2400, "ebitda": 410}
    assert _dcf(wb, B)["open_points"] == []
    assert B.comps_table(wb["Model"], 90, [peer])["open_points"] == []
    assert not [w for w in recwarn if "Not used" in str(w.message)]
    with pytest.warns(UserWarning, match="ev_ebitda in peers .9.7 for Alpha Foods"):
        B.comps_table(wb["Model"], 120, [dict(peer, ev_ebitda=9.7)], prefix="second_")


def test_every_name_a_block_reads_is_a_name_it_knows():
    """A new N["..."] in builder.py without its place in the lists would call a used line unused."""
    from engines.sheets import builder as B
    src = Path(B.__file__).read_text(encoding="utf-8")
    known = {*B.DCF_NAMES, *B.DCF_STMT_NAMES, *B.TS_NAMES, *B.LBO_NAMES, *B.MA_NAMES, *B.CA_NAMES, *B._TAIL, "tax_start", "nwc_end"}
    assert set(re.findall(r"""\bN(?:\.get\(|\[)["'](\w+)["']""", src)) <= known
    assert {k for k, *_ in B.BRIDGE_ITEMS} == set(B._BRIDGE)
    assert set(re.findall(r"""\bp(?:\.get\(|\[)["'](\w+)["']""", src[src.index("def select_methods"):src.index("def tv_factor")])) <= set(B._PROFILE)


# ------------------------------------------------------------------------------------------------ a file of statements (scanned.financials_from_spec)
def _year(**more):
    return {"revenue": 100, "operating_income": 20, "pretax_income": 18, "income_tax": 4, "net_income": 14, "da": 5, "capex": 6, "cash": 9, "long_debt": 12, **more}


def _read(tmp_path, spec):
    from engines.sheets import scanned as SN
    fin, probs = SN.financials_from_spec(copy.deepcopy(spec), tmp_path / "s.json")
    assert fin is not None and not probs, probs
    return fin


@pytest.mark.parametrize("years, top, words", [
    ({"net_debt": 23, "fcf": 9}, {}, ("net_debt (23 in 2024, 23 in 2025)", "fcf (9 in 2024, 9 in 2025)")),
    ({"ebitda_margin": 0.25}, {}, ("ebitda_margin (0.25 in 2024",)),
    ({"short_debt": 3, "total_debt": 40}, {}, ("total_debt (40 in 2024",)),
    ({}, {"contingent": 44}, ("contingent (44)",)),
    ({}, {"pension_deficit": {"2025": 7}}, ("pension_deficit",))])
def test_a_line_of_a_statements_file_that_nothing_reads_is_named(tmp_path, years, top, words):
    fin = _read(tmp_path, {"source": "Annual report 2025", "unit": "m", "years": {"2024": _year(**years), "2025": _year(**years)}, **top})
    said = " ".join(fin.left)
    assert "Not used" in said and all(w in said for w in words), said


@pytest.mark.parametrize("spec", [
    {"years": {"2024": _year(note="audited"), "2025": _year()}, "company": "Nile Foods", "fiscal_year_end": "12-31", "tax_rate": 0.22},
    {"years": {y: {k: v for k, v in _year(ebitda=25, debt=12).items() if k not in ("operating_income", "long_debt")} for y in ("2024", "2025")}},      # both are taken up
    {"revenue": {"2024": 90, "2025": 100}, "operating_income": {"2024": 18, "2025": 20}, "pretax_income": {"2024": 16, "2025": 18}, "income_tax": {"2024": 4, "2025": 4},
     "da": {"2024": 5, "2025": 5}, "capex": {"2024": 6, "2025": 6}, "cash": {"2024": 8, "2025": 9}, "debt": 12}])
def test_a_statements_file_that_is_read_whole_gets_no_word(tmp_path, spec):
    assert _read(tmp_path, {"source": "Annual report 2025", "unit": "m", **spec}).left == []


def test_the_lines_left_of_an_attached_file_are_open_points_of_the_three_statement_model(tmp_path, monkeypatch):
    from engines.sheets import pipeline as PL
    from engines.sheets import recipe_threestatement as TS
    f = tmp_path / "nile_foods.json"
    f.write_text(json.dumps({"source": "Annual report 2025", "unit": "m", "contingent": 44, "years": {"2024": _year(), "2025": _year()}}), encoding="utf-8")
    got = {}
    monkeypatch.setattr(PL, "ask_target", lambda *a, **k: {"company": "Nile Foods"})
    monkeypatch.setattr(TS, "build", lambda company, ticker, out, **kw: got.update(kw) or {"path": out, "open_points": kw.get("left")})
    ws = type("WS", (), {"root": str(tmp_path)})()
    res = PL._build_three_statement("Build a three-statement model of Nile Foods", ws, None, "m", "t", files=[str(f)])
    assert any("contingent (44)" in p for p in got["left"]) and res["open_points"] == got["left"]
