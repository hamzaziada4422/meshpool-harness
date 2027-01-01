"""The count of what there is to confirm in a workbook, on the page: closed, in Chat mode too, in both languages of the page, and still there when the
chat is opened again (31 Dec 2026). No model is called. The page part is skipped without Chromium."""
import json

import pytest

import audit_books as A
from engines.sheets import audit
from meshpool_harness import checks as CK
from meshpool_harness import filereply as FR
from meshpool_harness.ui import agent_api, server
from test_confirm_line import _ask
from test_rescore2_behaviour import _idle, _model, chat, home  # noqa: F401


def _event(asks, lang="en", sm=None, look="", warn=False):
    sm = {"line": "Checked the formulas.", "items": [{"label": "9 workbook rules"}], "details": [], "failed": 0, "confirm": FR.questions(asks, lang)[0], **(sm or {})}
    return {**agent_api.Session._checks_line(*CK.footer(look, sm), sm, look, warn), "i": 4}


def test_a_whole_turn_leaves_the_reply_alone_and_keeps_the_question(chat, monkeypatch):  # noqa: F811
    api, proj, made = chat
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setattr(audit, "points", lambda *a, **k: ([_ask()], "", []))
    reply = {"role": "assistant", "content": "The model is in model.xlsx."}
    _model(monkeypatch, [reply, reply, reply])
    v = api.create({"kind": "cowork", "harness": "meshpool-work", "task": "model", "workdir": str(proj)})
    made.append(v["id"])
    s = api.LIVE[v["id"]]
    send = s.agent.send

    def turn(*a, **k):
        A.small().save(proj / "model.xlsx")
        return send(*a, **k)
    monkeypatch.setattr(s.agent, "send", turn)
    s.send("Build me a three year model of the company in Excel")
    _idle(s)
    said = [e["text"] for e in s.events if e.get("type") in ("assistant", "reply_trim") and e.get("text")]
    assert said and not [t for t in said if "C3" in t or "nusual" in t], said
    s._persist()
    for events in (s.events, (api._transcript(s.id) or {})["events"]):                    # as it stands, and as it is read when the chat is opened after a restart
        ev = [e for e in events if e.get("type") == "checks_line"][-1]
        assert ev["text"].endswith("1 thing to confirm in model.xlsx") and "Model!C3" in ev["confirm"][0]["lines"][0], ev


# ------------------------------------------------------------------------------------------------ in the browser
sync_api = pytest.importorskip("playwright.sync_api")
from test_ui_audit023 import app, page  # noqa: E402,F401
from test_ui_bugs018 import _fake_chat  # noqa: E402

_SEEN = """() => { const w = document.querySelector('#col .chkwrap'), d = w.querySelector('.chkline'), on = e => e && e.checkVisibility();
    const words = e => [...e.querySelectorAll('span,p,li')].filter(x => !x.querySelector('span,p,li') && on(x)).map(x => x.textContent.replace(/[\\u2066-\\u2069]/g, ''));
    const closed = words(w), was = d.open; d.querySelector('summary').click(); return {closed, was, open: words(w), code: d.querySelector('.chkq code')?.dir || '', reply: document.querySelector('#col .msg-ai').textContent}; }"""


def _shown(page, ev, calm, lang="en", monkeypatch=None):  # noqa: F811
    if lang != page.evaluate("() => MP_LANG"):
        monkeypatch.setenv("MH_TEST_UI_LANG", lang)
        script = server.i18n_script()
        page.route("**/i18n.js*", lambda r: r.fulfill(body=script, content_type="text/javascript"))
        page.reload()
        page.wait_for_function("l => typeof S === 'object' && S.settings && S.settings.ready !== undefined && MP_LANG === l", arg=lang, timeout=30000)
    _fake_chat(page)
    page.evaluate("""([ev, calm]) => { [{type: 'user', text: 'go', i: 0}, {type: 'assistant', text: 'The model is in plan.xlsx.', i: 1}, {type: 'turn_end', i: 2}, ev].forEach(applyEv);
        document.body.classList.toggle('calm', calm); }""", [json.loads(json.dumps(ev)), calm])
    got = page.evaluate(_SEEN)
    assert got["reply"].strip() == "The model is in plan.xlsx." and page.errors == [], (got, page.errors)
    return got


def test_chat_mode_shows_the_count_and_nothing_of_the_checks(page):  # noqa: F811
    got = _shown(page, _event([("plan.xlsx", [_ask()])]), True)
    assert got["closed"] == ["1 thing to confirm in plan.xlsx"] and got["was"] is False
    assert len(got["open"]) == 2 and "Model!C3" in got["open"][1] and "it may be meant" in got["open"][1]


def test_the_code_tab_shows_it_after_what_was_checked(page):  # noqa: F811
    got = _shown(page, _event([("plan.xlsx", [_ask(said="`=B2*9` stands between typed figures"), _ask("Model!D3")])]), False)
    assert got["closed"] == ["Checked ·", "2 things to confirm in plan.xlsx"] and "9 workbook rules" in got["open"]
    assert [x.partition(",")[0] for x in got["open"][3:5]] == ["Model!C3", "Model!D3"], got


def test_a_warning_in_chat_mode_does_not_open_the_question(page):  # noqa: F811
    ev = _event([("plan.xlsx", [_ask()])], sm={"line": "Checked the formulas. One thing to look at: some formulas show errors.", "failed": 1}, warn=True)
    assert _shown(page, ev, True)["closed"] == ["1 thing to confirm in plan.xlsx"]


def test_the_page_in_arabic_and_a_chat_in_french(page, monkeypatch):  # noqa: F811
    got = _shown(page, _event([("plan.xlsx", [_ask()])], "ar"), True, "ar", monkeypatch)
    assert got["closed"] == ["نقطة للتأكيد في «plan.xlsx»"] and "Model!C3" in got["open"][1] and "غير معتاد" in got["open"][1], got
    assert _shown(page, _event([("plan.xlsx", [_ask()])], "fr"), True, "ar", monkeypatch)["closed"] == ["1 point à confirmer dans plan.xlsx"]


def test_the_line_stays_beside_the_card_of_a_deck(page):  # noqa: F811
    _shown(page, _event([("plan.xlsx", [_ask()])]), False)
    page.evaluate("() => applyEv({type: 'deck_preview', root: '/w', rel: 'deck.pptx', path: 'deck.pptx', name: 'deck.pptx', title: 'Deck', slides: 2, images: [], details: [], checks: '', i: 5})")
    left = page.evaluate("() => [...document.querySelectorAll('#col .chkwrap')].map(x => x.textContent)")
    assert page.errors == [] and len(left) == 1 and "1 thing to confirm" in left[0] and "workbook rules" not in left[0], (left, page.errors)
