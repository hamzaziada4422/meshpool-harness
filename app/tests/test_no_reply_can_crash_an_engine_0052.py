"""0.0.52: a malformed reply of the model never crashes the workbook, credit or research engine. Every reply is put in
its shape where it arrives (core/reply.py); what is left is a file, or one plain sentence."""
import copy
import json
import random
from types import SimpleNamespace as NS

import pytest
from openpyxl import Workbook, load_workbook

from engines.credit import engine as CE
from engines.research import dossier as D
from engines.research import grid as G
from engines.review import maker_md, personas
from engines.sheets import follow as FS
from engines.sheets import pipeline as PL
from engines.sheets import recipe_deal as RD
from engines.valuation import analyst, consult, guidance
from meshpool_harness.core import reply as RP
from tests import test_credit_engine as TC
from tests import test_recipe_deal as TD
from tests import test_research_dossier as TR
from tests import test_sheets_pipeline as TP
from tests.reply_damage_0052 import Client, Says

pytestmark = pytest.mark.fast

CAP = json.loads(TP.Inputs().chat(model="m", messages=[])["choices"][0]["message"]["content"])
PEERS = {"title": "Trading comps", "target": "Acme", "peers": [{"name": f"Peer {i}", "ticker": f"P{i}"} for i in range(4)]}
ASKED = {"borrower": "Acme", "ticker": None, "amount_musd": 10, "rate": 0.07, "amort_years": 7,
         "refinance_existing": False, "purpose": "a new plant"}
MEMO = {"business": "Acme makes parts.", "risks": ["Sales may fall."], "mitigants": ["Orders are firm."]}
PLAN = {"inputs": {"Model!B2": "2400 * 1.06", "Model!B3": 0.08},
        "labels": {"Model!A1": "Beta model", "Model!A2": "Revenue 2026", "Model!B4": 2027, "Model!C4": 2028},
        "notes": ["n1"]}
PLAIN = (RuntimeError, PL.Ask) if hasattr(PL, "Ask") else (RuntimeError,)


# ---- a valid reply is not changed
@pytest.mark.parametrize("value, shape", [
    (CAP, "INPUTS_SHAPE"), (TD.SPEC, RD.__name__), (PEERS, None), (PLAN, "PLAN")])
def test_a_valid_reply_is_read_exactly_as_before(value, shape):
    shape = {"INPUTS_SHAPE": PL.INPUTS_SHAPE, RD.__name__: RD.DEAL_SHAPE, None: RD.PEERS_SHAPE, "PLAN": FS.PLAN_SHAPE}[shape]
    txt = json.dumps(value)
    old = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])           # how every engine read it until now
    got = RP.read({"choices": [{"message": {"content": txt}}]}, shape)
    assert json.dumps(got) == json.dumps(old)


def test_a_reply_is_found_in_whatever_the_model_wrapped_it():
    want = {"a": 1, "b": [2]}
    t = json.dumps(want)
    for txt in (t, f"Sure:\n```json\n{t}\n```\nTell me {{if}} it helps.", f"[{t}]", t[:-1] + ",}", t + t, json.dumps(t),
                "{'a': 1, 'b': [2]}".replace("'", '"')):
        assert RP.object_in(txt) == want, txt
    for txt in ("", "I cannot do that.", t[:-4], None, 5, "{" * 5000):
        assert RP.object_in(txt) is None
    for r in (None, {}, {"choices": []}, {"choices": None}, {"choices": [None]}, {"choices": [{"message": None}]}, "x"):
        assert RP.text_of(r) == ""
    assert RP.text_of({"choices": [{"message": {"content": [{"type": "text", "text": "a"}, {"text": "b"}]}}]}) == "ab"


def test_a_value_that_is_not_its_shape_is_left_out_and_text_no_file_can_hold_is_cleaned():
    got = RP.shaped({"n": float("nan"), "big": 10 ** 30, "t": {"text": "hi\x00 \ud83d\ude00 \ud800"}, "l": "one",
                     "f": "=1+1", "o": [{"x": "3"}]},
                    {"n": RP.NUM, "big": RP.NUM, "t": RP.TEXT, "l": [RP.TEXT], "f": RP.LINE, "o": {"x": RP.REAL}})
    assert got == {"t": "hi \U0001f600 ", "l": ["one"], "f": "1+1", "o": {"x": 3.0}}


# ---- each crash the fuzzer found, with the reply that caused it
def cap(reply, tmp_path):
    return PL.build("Build a capital allocation model for Costco", NS(root=tmp_path), Says(*reply), "m")


def test_capital_allocation_inputs(tmp_path):
    bad = copy.deepcopy(CAP)
    bad["company"], bad["inputs"]["cash"]["source"] = "Costco\x0b", "F5 \ud800"
    assert load_workbook(cap([bad], tmp_path)["path"])
    with pytest.raises(RuntimeError, match="left these inputs out: revenue_base"):
        cap([dict(CAP, inputs=[1, 2])], tmp_path)


def test_one_unreadable_input_is_asked_for_again_and_the_rest_kept(tmp_path):
    bad, again = copy.deepcopy(CAP), copy.deepcopy(CAP)
    bad["inputs"]["dps"]["value"] = None
    again["inputs"]["cash"]["value"] = 1                              # only the missing one is taken from the second reply
    r = cap([bad, again], tmp_path)
    assert r["inputs"]["dps"]["value"] == 5.88 and r["inputs"]["cash"]["value"] == 20210


@pytest.mark.parametrize("change", [
    {"inputs": 3.5}, {"tranches": 7}, {"peers": True}, {"first_year": float("nan")}, {"first_year": 1e18},
    {"tranches": [{"label": "3.5x senior", "multiple": 3.5, "rate": 0.08, "sweep": True}]}, {"title": "a\x0b\ud800"}])
def test_lbo_reply(change, tmp_path):
    client = Says(dict(TD.SPEC, **change))
    try:
        s = RD.clean(RD.ask_inputs("an LBO", client, "m", "t"))
    except RuntimeError as e:
        assert "left these inputs out" in str(e) or "no debt tranches" in str(e)
        return
    assert 1900 <= s["first_year"] <= 2200
    if "tranches" in change:                                          # its name in the workbook cannot start with a digit
        assert load_workbook(RD.build_from(dict(s, peers=[]), tmp_path)["path"]).defined_names["debt_3_5x_senior_x"]


@pytest.mark.parametrize("industry", ["", None, "  "])
def test_a_valuation_with_no_industry_is_one_question(industry, tmp_path):
    from tests import test_recipe_threestatement_dcf as TT
    res = TT._build(tmp_path, dict(TT.PICKS, industry=industry))
    assert "Which industry" in res["question"]


def test_peers_reply_is_asked_twice_then_said_plainly():
    assert RD.ask_peers("comps", Says("{\"peers\": [", PEERS), "m", "t") == PEERS
    assert RD.ask_peers("comps", Says({"peers": ["Veeva"]}), "m", "t") == {"peers": [{"name": "Veeva"}]}
    with pytest.raises(RuntimeError, match="did not name the peers"):
        RD.ask_peers("comps", Says("no"), "m", "t")


@pytest.fixture
def example(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    for ref, v in {"A1": "Acme model", "A2": "Revenue 2025", "B2": 2000, "A3": "Growth", "B3": 0.06, "B4": 2026,
                   "C4": 2027, "A5": "Revenue", "B5": "=B2*(1+B3)", "C5": "=B5*(1+B3)"}.items():
        ws[ref] = v
    wb.save(tmp_path / "acme_example.xlsx")
    return str(tmp_path / "acme_example.xlsx")


@pytest.mark.parametrize("change", [
    {"inputs": [1]}, {"inputs": {"Model!B2": {"a": 1}}}, {"inputs": {"Model!B2": "9**9**9"}},
    {"inputs": {"Model!B2": "(" * 3000}}, {"inputs": {"Model!B2": "\ud800"}}, {"labels": 4}, {"labels": {"Model!A1": "x\x0b"}},
    {"notes": 5}, {"inputs": {"Model!B2": float("inf")}}])
def test_follow_an_example_workbook(change, example, tmp_path, monkeypatch):
    monkeypatch.setattr(FS, "errors_after", lambda p: [])
    r = FS.build("2024 revenue was 2400", example, str(tmp_path), Says(dict(PLAN, **change)), "m")
    assert load_workbook(r["xlsx"])["Model"]["B5"].value == "=B2*(1+B3)"


@pytest.mark.parametrize("change", [
    {"rate": "about 7%"}, {"rate": [0.07]}, {"amort_years": "seven"}, {"amort_years": {"a": 1}}, {"borrower": ["Acme"]},
    {"purpose": ["plant"]}, {"purpose": "a\x0b\ud800"}, {"rate": 7}])
def test_credit_request(change, tmp_path):
    f = tmp_path / "acme.csv"
    f.write_text(TC.CSV)
    r = CE.solve("Credit memo on a loan", workdir=str(tmp_path / "out"), task_id="t", files=[str(f)],
                 client=Says(dict(ASKED, **change)), model="m")
    assert r["ok"] and len(r["artifacts"]) >= 3, r["reason"]
    if change == {"rate": 7}:
        assert json.loads(open(r["artifacts"][-1]).read())["loan"]["rate"] == pytest.approx(0.07)


def test_a_cited_passage_that_is_no_list_costs_one_cell_not_the_grid():
    p = NS(id="S1.p1", text="Revenue was $10.5 billion in 2025.", source=NS(label="10-K"))
    for cites in (5, True, {"id": "S1.p1"}, "S1.p1", None):
        c = G._cell(Says({"answer": "Revenue was $10.5 billion [S1.p1]", "citations": cites, "quote": "Revenue was $10.5 billion"}), "m", "revenue?", [p])
        assert (c.ok and c.citations == ["S1.p1"]) or (cites == 5 and "was not given: 5" in c.note)


def test_company_and_changes_of_a_dossier():
    got = D.identify("a deck", Says({"companies": ["Acme", {"name": ["Beta"], "ticker": 5}, 7], "market": "SME lending",
                                     "questions": 3}), ["m"])
    assert [c.get("name") for c in got["companies"]] == ["Acme", "Beta", "7"]
    assert got["market"]["name"] == "SME lending" and got["questions"] == ["3"]


def test_reviewers_and_valuation_replies():
    for d in ({"scores": [1, 2]}, {"scores": {"clarity": 8}, "issues": 5, "strengths": 3, "research_requests": True}):
        assert personas.parse_review(json.dumps(d), "md", "deck")["status"] == "ok"
    assert consult.consult(Says({"objections": 5, "to_research": 7}), "m", "plan")["status"] == "ok"
    assert maker_md._call(Says({"brief": ["a"], "assumptions": 5}), "m", "s", "u", "t", maker_md.BRIEF) == \
        {"brief": "a", "assumptions": ["5"]}
    assert guidance._ask(Says({"items": 5}), "s", "u", "t", ["m"]) == []
    got = RP.read(Says({"choices": {"years": 7, "nwc": {"value": "5%", "reason": ["x"]}}}).chat(),
                  {"choices": {"*": RP.item(value=RP.REAL, reason=RP.TEXT, evidence=[RP.TEXT])}})
    assert got == {"choices": {"years": {"value": 7}, "nwc": {"value": 0.05, "reason": "x"}}}
    assert analyst._num(got["choices"]["years"]) == 7


# ---- and hundreds of damaged replies, each engine: a file or a plain sentence, never anything else
def test_hundreds_of_damaged_replies(example, tmp_path, monkeypatch):
    monkeypatch.setattr(FS, "errors_after", lambda p: [])
    monkeypatch.setenv("MH_RESEARCH_EDGAR", "0")
    rows = [{"name": f"P{i}", "ticker": f"P{i}", "price": 50.0, "shares": 100.0, "debt": 100.0, "cash": 50.0,
             "revenue": 1000.0, "ebitda": 200.0, "source": "10-K", "notes": []} for i in range(4)]

    def sourced(names, labels=None, **kw):
        return copy.deepcopy(rows[:len(names)]), []
    monkeypatch.setattr(RD, "peer_data", sourced)
    csv = tmp_path / "acme.csv"
    csv.write_text(TC.CSV)
    passage = NS(id="S1.p1", text="Revenue was $10.5 billion in 2025.", source=NS(label="10-K"))
    dossier = TR.Model()

    def asked(messages):
        return json.loads(dossier.chat(model="m", messages=messages)["choices"][0]["message"]["content"])

    def run(what, rnd, out):
        ws = NS(root=out)
        if what == "cap":
            return PL.build("capital allocation model for Costco", ws, Client(lambda m: CAP, rnd), "m")["path"]
        if what == "comps":
            return PL.build("Trading comps", ws, Client(lambda m: PEERS, rnd), "m", recipe="comps")["path"]
        if what == "lbo":
            return RD.clean(RD.ask_inputs("an LBO", Client(lambda m: TD.SPEC, rnd), "m", "t")) and None
        if what == "follow":
            return FS.build("2024 revenue was 2400", example, str(out), Client(lambda m: PLAN, rnd), "m")["xlsx"]
        if what == "credit":
            r = CE.solve("Credit memo on a loan", workdir=str(out), task_id="t", files=[str(csv)], model="m",
                         client=Client(lambda m: MEMO if "bank credit analyst" in m[0]["content"] else ASKED, rnd))
            assert r["ok"] or r["reason"]
            return r["artifacts"][0] if r["ok"] else None
        if what == "dossier":
            D.build_dossier("Build a valuation model for Cleopatra Hospitals Group.", [], client=Client(asked, rnd),
                            models=["m"], out_dir=str(out), search_fn=TR.search, fetch_fn=TR.fetch, now="2026-11-15",
                            max_questions=2)
            assert (out / "dossier.md").read_text(encoding="utf-8")
            return None
        G._cell(Client(lambda m: {"answer": "It was $10.5 billion [S1.p1]", "citations": ["S1.p1"]}, rnd), "m", "q", [passage])

    for what, rounds in (("cap", 40), ("comps", 60), ("lbo", 400), ("follow", 100), ("credit", 20), ("dossier", 40),
                         ("grid", 300)):
        files = 0
        for i in range(rounds):
            out = tmp_path / f"{what}{i}"
            out.mkdir()
            try:
                path = run(what, random.Random(f"{what}{i}"), out)
            except PLAIN:                                   # said in words
                continue
            files += bool(path and load_workbook(path))
        assert files or what in ("lbo", "dossier", "grid"), what
