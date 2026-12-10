"""A DCF a reviewer would not sign off does not go out as finished (the owner, 10 Dec 2026): the Cover says "Not ready
to send" and lists each point highlighted, no score is written anywhere in the file, and the engine finds its own way
round the gaps it can (developed-market beta and debt weight from Damodaran's US or Global table)."""
import datetime as dt

from engines.valuation import fetchers as F

TODAY = dt.date(2026, 12, 10)


def _params(**kw):
    from engines.sheets import market_check as MC
    base = dict(rb=1000.0, g=0.08, m=0.25, da=0.04, capex=0.06, nwc=0.10, tax=0.25, gt=0.03, debt=200.0, cash=100.0,
                shares=100.0, rf=0.045, bu=0.9, erp=0.05, kd=0.06, dw=0.2, n=5, fade=1.0, gtf=0.03, dm=0.0,
                dcx=-0.015)
    base.update(kw)
    return MC.Params(**base)


def test_a_low_review_blocks_with_its_points_and_never_a_score():
    from engines.valuation import gate as GT
    g = GT.evaluate(_params(), extras={"review_score": 3, "review_points": ["Revenue has no volume driver.",
                                                                            "Peers are not named"]})
    msg = next(x["message"] for x in g["block"] if x["code"] == "review")
    assert "Revenue has no volume driver." in msg and "Peers are not named." in msg
    assert "/10" not in msg and "score" not in msg.lower()
    assert "/100" not in GT.summary(g) and "score" not in GT.summary(g).lower()
    assert GT.headline(g) == "Not ready to send"
    ok = GT.evaluate(_params(), extras={"review_score": 7})
    assert not any(x["code"] == "review" for x in ok["block"])


def _cover():
    from engines.sheets import builder as B
    return B.banker_workbook("X DCF", "A DCF", "meshpool", "10 Dec 2026")


def test_the_cover_lists_each_point_highlighted_and_the_tab_links_follow(tmp_path):
    from openpyxl import load_workbook
    from engines.sheets import scanned as SN
    wb = _cover()
    c = wb["Cover"]
    before = {x.value: x.hyperlink.target or x.hyperlink.location for row in c.iter_rows() for x in row if x.hyperlink}
    g = {"status": "blocked", "passed": False, "review": [{"code": "q", "message": "Give the share count."}],
         "block": [{"code": "review", "message": "Margins have no peer support."}]}
    SN._cover_points(c, g)
    p = tmp_path / "m.xlsx"
    wb.save(p)
    c = load_workbook(p)["Cover"]
    assert c["C7"].value == "Not ready to send: 2 points to resolve before it is sent"
    assert [c.cell(r, 3).value for r in (8, 9)] == ["Margins have no peer support.", "Give the share count."]
    assert all(c.cell(r, 3).fill.fgColor.rgb.endswith("FCE4E4") for r in (8, 9))
    after = {x.value: x.hyperlink.target or x.hyperlink.location for row in c.iter_rows() for x in row if x.hyperlink}
    assert after == before and all(c[x.hyperlink.ref] is x for row in c.iter_rows() for x in row if x.hyperlink)
    assert SN.cover_not_ready(str(p), ["Revenue has no volume driver.", "Give the share count."])
    c = load_workbook(p)["Cover"]
    pts = [c.cell(r, 3).value for r in range(8, 11)]
    assert pts == ["Revenue has no volume driver.", "Give the share count.", "Margins have no peer support."]
    assert c["C7"].value.startswith("Not ready to send: 3 points")
    assert not any("/10" in str(x.value or "") for row in c.iter_rows() for x in row)


def test_a_developed_market_gets_damodarans_us_or_global_beta_and_debt_weight():
    from engines.valuation import derive as DV
    from engines.valuation.engine import Context
    for country, ind, table in (("United States", "Computers/Peripherals", "US"), ("Germany", "Machinery", "Global")):
        name, row, t = F.dm_row(ind, country == "United States")
        assert row and t and name
        ctx = Context.__new__(Context)
        ctx.company = type("C", (), {"country": country, "industry": ind})()
        b, d = DV._dm(ctx, "beta_unlevered"), DV._dm(ctx, "debt_weight")
        assert 0.3 < b.value < 2.5 and 0 <= d.value < 0.8
        assert table in b.reason and b.evidence[0].source.source_id == "damodaran_betas"
    name, row, _ = F.dm_row("", True)
    assert name.startswith("Total Market") and row


class _Fin:
    years = ["FY2026"]

    def __init__(self, **v):
        self.v = v

    def value(self, k, y):
        return self.v.get(k)


def test_the_cost_of_capital_default_only_covers_capital_that_could_not_be_read():
    from engines.sheets import scanned as SN
    apple = _Fin(revenue=478834, receivables=43817, inventory=14541, payables=82252)       # no fixed assets read
    assert SN._capital_unread(apple)
    assert SN._capital_unread(_Fin())
    orwe = _Fin(revenue=26622, ppe=3000, receivables=4534, inventory=10152, payables=2792)  # read: the gate judges it
    assert not SN._capital_unread(orwe)


def test_the_reply_says_a_workbook_is_not_ready_and_lists_its_points_whatever_the_model_wrote(tmp_path, monkeypatch):
    import time
    from meshpool_harness.agent import core as K
    from engines.sheets import scanned as SN
    t0 = time.time() - 5
    wb = _cover()
    SN._cover_points(wb["Cover"], {"status": "blocked", "passed": False, "review": [],
                                   "block": [{"code": "review", "message": "Peers are not named."}]})
    wb.save(tmp_path / "Apple_DCF.xlsx")
    ready = _cover()
    SN._cover_points(ready["Cover"], {"status": "ready", "passed": True, "review": [], "block": []})
    ready.save(tmp_path / "Other_DCF.xlsx")
    a = K.Agent.__new__(K.Agent)
    a.root, a._tidy_t0, out = str(tmp_path), t0, []
    a.ws = type("W", (), {"turn_files": set()})()
    a.emit = out.append
    a._not_ready_notice()
    assert len(out) == 1 and out[0]["append"] and out[0]["not_ready"] == "Apple_DCF.xlsx"
    t = out[0]["text"]
    assert t.startswith("**Apple_DCF.xlsx is not ready to send.**") and "1. Peers are not named." in t
    assert "/10" not in t and "score" not in t.lower()
    monkeypatch.setenv("MH_NOT_READY_NOTICE", "0")
    out.clear()
    a._not_ready_notice()
    assert out == []


def test_a_whole_sector_name_finds_its_one_industry_and_a_shared_word_is_still_asked():
    assert F.industry_row("Technology Hardware")[0] == "Computers/Peripherals" and F.industry_matched("Technology Hardware")
    assert F.industry_close("Technology Hardware")[0] == "Computers/Peripherals"
    for shared in ("Retail", "Banking", "Software"):
        assert not F.industry_matched(shared)


def test_the_cover_points_read_as_plain_sentences_without_rubric_codes_or_tool_syntax():
    from engines.sheets import scanned as SN
    a = SN._plain_point("Revenue grows at one rate. The rubric flags M1 because there is no segment build.")
    assert a == "Revenue grows at one rate. There is no segment build."
    assert SN._plain_point("No peer set is given, and the rubric flags M27.") == "No peer set is given."
    c = SN._plain_point("Estimated until answered: Do you confirm these, or will you correct them? Answer "
                        "confirm={code: true} for light items. Items: capex_solve: the solved capex (value 1.00 a "
                        "share with it, 2.00 without) [name 13% in the why]; tax_ramp: the tax rate rising "
                        "(used not confirmed: the file stays a draft).")
    assert "confirm=" not in c and "capex_solve" not in c and "[" not in c
    assert c == ("Estimated until confirmed: Confirm or correct the model's judgements: the solved capex (value 1.00 a "
                 "share with it, 2.00 without); the tax rate rising.")
