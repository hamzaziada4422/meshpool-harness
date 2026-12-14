"""A deck is never built on figures for the user's own business that the chat agent made up. A live board deck on a
digital lending app carried a loan book, yields, credit losses and build costs the agent wrote itself and labelled
"illustrative planning assumptions"; the user had given none of them."""
from meshpool_harness.agent import office_mcp_server as OMS

ASKED = "make me a deck for our board on whether we (a mid-sized Egyptian bank) should launch a digital lending app"
REQUEST = """Board deck: should a mid-sized Egyptian bank launch a digital lending app?

Use these researched market facts with sources:
- Egypt online lending and BNPL market was worth USD 1,920 million in 2025 (Ken Research).
- Financial inclusion 77.6% end-2025; 46.3 million active mobile wallets.

Financial case (illustrative planning assumptions, clearly labelled as management assumptions to be validated, in EGP):
- Phase 1 (months 1-12): salary-transfer customers only, limit EGP 50,000, target book EGP 1.2bn, average yield 24%.
- Build and run cost: EGP 220m build over 18 months, EGP 95m annual run cost.

Structure: title slide; executive summary; the market; the plan over 3 phases and 18 months."""


def test_assumption_labelled_figures_the_user_never_gave_are_found():
    got = OMS.invented_figures(REQUEST, ASKED)
    assert len(got) == 2 and "EGP 1.2bn" in got[0] and "EGP 220m" in got[1]
    assert not any("Ken Research" in g or "77.6%" in g or "Structure" in g for g in got)   # sourced lines stay


def test_the_users_own_figures_and_a_request_for_illustrative_numbers_are_allowed():
    asked = ASKED + ". Our plan: phase 1 book EGP 1.2bn at 24% yield, limit EGP 50,000; build EGP 220m, run EGP 95m."
    assert OMS.invented_figures(REQUEST, asked) == []
    assert OMS.invented_figures(REQUEST, ASKED, ["Plan: 1.2bn book, 24%, 50,000 limit, 220m build, 95m run"]) == []
    assert OMS.invented_figures(REQUEST, ASKED + " - use illustrative numbers") == []
    assert OMS.invented_figures("A market deck: revenue grew 19.8% a year (company P&L).", ASKED) == []


def test_make_deck_refuses_and_tells_the_agent_to_ask(monkeypatch, tmp_path):
    monkeypatch.setattr(OMS, "_project", lambda: tmp_path)
    monkeypatch.setattr(OMS._CALL, "asked", ASKED, raising=False)
    called = []
    monkeypatch.setattr(OMS, "_engine", lambda *a, **k: called.append(a) or ("built", False))
    text, err = OMS.make_deck(REQUEST, brief_ok=True)
    assert err and text.startswith("Refused, nothing was built") and "ask_user" in text and "EGP 1.2bn" in text
    assert not called
    clean = REQUEST.split("Financial case")[0] + "Structure: title slide; executive summary; the market."
    text, err = OMS.make_deck(clean, brief_ok=True)
    assert called and not err


def test_a_public_market_sized_from_stated_assumptions_is_not_refused():
    """"One slide that shows TAM, SAM and SOM for EV charging in Europe": sizing a public market from research, with
    its assumptions stated, is the job, not the user's own figures. It was refused twice, which sent the agent back to
    research for about five minutes (staging stress, Dec 2026). The user's own business is still protected."""
    from meshpool_harness.agent.office_mcp_server import invented_figures
    req = ("One slide on TAM, SAM and SOM for EV charging in Europe.\n"
           "Sizing (illustrative assumptions):\n- SAM: 40% of the market is public fast charging, EUR 6.2bn\n"
           "- SOM: a 5% share by 2030, EUR 310m")
    assert invented_figures(req, "Latest message:\nOne slide that shows TAM, SAM and SOM for EV charging in Europe.") == []
    assert invented_figures(req, "Latest message:\nOne slide with TAM, SAM and SOM for our EV charging startup.")
