"""CXO audit of meshpool desktop 0.0.21, onboarding and home items (U-OB1 to U-OB9, U-H1 to U-H5, U-M1, C-copy-1).
The copy, the links and the server's titles and key messages are checked directly; what a person sees and clicks is
checked in the real app in Chromium (the fixtures of tests/test_ux018.py), skipped when no Chromium can start here."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import pytest

from meshpool_harness.ui import agent_api as A
from meshpool_harness.ui import server as SV
from tests.test_provider_setup import home  # noqa: F401  (fixture)
from tests.test_ux018 import app, page, sync_api  # noqa: F401  (the fixtures start the real server and a browser)

PKG = Path(__file__).resolve().parents[1] / "meshpool_harness"
UI = PKG / "ui"
APP_JS = (UI / "app.js").read_text(encoding="utf-8")
SIGNUP, SIGNIN, PRICING = "https://meshpool.ai/auth/signup", "https://meshpool.ai/auth/signin", "https://meshpool.ai/pricing"


# ================================================================================================ copy and links
def test_c_copy_1_the_price_line_matches_meshpools_stated_pricing():
    """C-copy-1: onboarding said "Every model on one key, 20% cheaper." The price line has no number now: the gateway's
    note is shown when it gives one (core/meshpool_info.py), and no "20% cheaper" is left."""
    # M10/D1: no "below provider list prices" claim (not true for the default DeepSeek model against its off-peak list)
    assert "below provider list prices" not in APP_JS
    onboard = (PKG / "agent" / "onboard.py").read_text(encoding="utf-8")
    assert "10 to 20%" not in onboard and "meshpool_info" in onboard
    for p in list(UI.glob("*.js")) + [PKG / "agent" / "onboard.py", UI / "index.html"]:
        assert "20% cheaper" not in p.read_text(encoding="utf-8"), p


def test_u_ob1_links_go_to_sign_up_and_pricing_and_never_to_chat_meshpool_ai():
    """U-OB1: "No key yet?" opened the marketing home page. It goes to sign-up, with the pricing page beside it, and no
    link anywhere points at chat.meshpool.ai."""
    from meshpool_harness.agent import onboard as OB
    assert f'const MP_SIGNUP = "{SIGNUP}"' in APP_JS and f'MP_PRICING = "{PRICING}"' in APP_JS
    i = APP_JS.index('id="oCredit"')
    line = APP_JS[i:APP_JS.index("</p>", i)]
    assert "${MP_SIGNUP}" in line and "${MP_PRICING}" in line and "onb.sign_up_at_meshpoolai" in line, line
    assert OB.KEY_URL == SIGNUP
    for p in PKG.rglob("*"):
        if p.suffix in (".py", ".js", ".html", ".json", ".md") and p.is_file():
            assert "chat.meshpool.ai" not in p.read_text(encoding="utf-8", errors="replace"), p


# ================================================================================================ U-OB4
@pytest.mark.parametrize("which,base,key,want,never", [
    ("meshpool", "", "sk-mp-1234", "That key was not recognised", "llm.meshpool.ai"),
    ("meshpool", "", "sk-ant-1234", "This looks like an Anthropic key. Choose Another API key", "llm.meshpool.ai"),
    ("custom", "https://api.openai.com/v1", "sk-1234", "api.openai.com did not accept this key", "meshpool"),
    ("custom", "https://api.openai.com/v1", "gsk_1234", "This looks like a Groq key, so api.openai.com", "meshpool"),
])
def test_u_ob4_a_refused_key_gets_a_short_message_for_the_chosen_provider(home, monkeypatch, which, base, key, want,  # noqa: F811
                                                                         never):
    """U-OB4: the 401 message was long and named llm.meshpool.ai even when the user picked "Another API key". The first
    run says it in two short sentences about the provider the user picked."""
    long = ("The key was rejected (401). Check that the key is the one for llm.meshpool.ai (not copied from another "
            "provider), that it is not masked or expired, and that you pasted all of it.")
    monkeypatch.setattr(SV, "test_connection", lambda vals, fresh=False: {"ok": False, "status": 401, "detail": long})
    r = SV.onboard({"provider": which, "key": key, "base_url": base, "model": "m" if which == "custom" else ""})
    assert not r["ok"] and r["status"] == 401
    assert r["detail"].startswith(want), r["detail"]
    assert never not in r["detail"] and len(r["detail"]) <= 130, r["detail"]


def test_u_ob4_other_failures_keep_their_own_explanation(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(SV, "test_connection", lambda vals, fresh=False: {"ok": False, "status": 429, "detail": "Busy (429)."})
    assert SV.onboard({"provider": "meshpool", "key": "sk-1"})["detail"] == "Busy (429)."


# ================================================================================================ U-H4 titles
@pytest.mark.parametrize("first,reply,want", [
    ("Ok", "Sure! Here is a summary of the Q3 numbers. Revenue rose 4%.", "A summary of the Q3 numbers"),
    ("hi", "## Weekly sales report\nThe numbers are in.", "Weekly sales report"),
    ("yes please", "**Got it.** I will draft the cover letter for the Berlin job.", "I will draft the cover letter for the Berlin job"),
    ("Ok", "Okay! What would you like to do?", ""),                       # nothing to name it by: the title stays
    ("Summarise the Q3 report for me", "Here it is: the Q3 report says...", ""),   # a first message that names the chat
])
def test_u_h4_a_thin_first_message_is_named_from_the_first_reply(first, reply, want):
    """U-H4: titles copied the first message, so Recents filled with "Ok", "Ok". A first message too thin to name the
    chat is named from the first reply; a first message that says what the chat is about keeps its title."""
    assert A.reply_title(first, reply) == want


def test_u_h4_same_titles_get_a_number_oldest_first_and_names_people_gave_are_left():
    rows = [{"id": "c", "title": "Ok", "created": 30}, {"id": "a", "title": "Ok", "created": 10},
            {"id": "b", "title": "ok", "created": 20}, {"id": "d", "title": "Ok", "created": 5, "renamed": True},
            {"id": "e", "title": "Invoice"}]
    got = {r["id"]: r["title"] for r in A.dedupe_titles(rows)}
    # QA report 7 Dec: the name the user gave is kept and counts as taken, so no other chat shows as "Ok" beside it
    assert got == {"a": "Ok (2)", "b": "ok (3)", "c": "Ok (4)", "d": "Ok", "e": "Invoice"}, got
    src = Path(A.__file__).read_text(encoding="utf-8")
    assert "return dedupe_titles(sorted(" in src        # the sidebar list is the one that is numbered (Office chats left out)


class _Agent:
    title = "Ok"


class _Chat:
    """What Session._title_after_reply reads: the chat's events and its agent."""
    incognito = False
    id = "t1"

    def __init__(self, reply):
        self.lock = threading.Lock()
        self.agent = _Agent()
        self.events = [{"type": "user", "text": "Ok"}, {"type": "assistant", "text": reply}]


def test_u_h4_the_title_is_written_once_after_the_first_reply(monkeypatch):
    meta, writes = {}, []
    monkeypatch.setattr(A, "read_meta", lambda sid: dict(meta))
    monkeypatch.setattr(A, "write_meta", lambda sid, **kw: (writes.append(kw), meta.update(kw)))
    c = _Chat("Sure. I made a price list for the spring bouquets.")
    assert A.Session._title_after_reply(c) == "I made a price list for the spring bouquets"
    assert writes[-1]["auto_title"] is True and writes[-1]["reply_titled"] is True
    assert A.Session._title_after_reply(c) == "" and len(writes) == 1          # once: a later reply never renames it
    meta.clear()
    meta["renamed"] = True
    assert A.Session._title_after_reply(c) == ""                              # never over the user's own name
    meta.clear()
    c.incognito = True
    assert A.Session._title_after_reply(c) == ""


# ================================================================================================ in the app
def _onb_clear(page):
    page.evaluate("() => { document.querySelector('#onb')?.remove(); store('onbDone', 1); store('onbFull', 0); }")


def test_u_ob1_c_copy_1_the_provider_step_links_sign_up_and_pricing(app, page):  # noqa: F811
    page.evaluate("() => { store('onbFull', 1); showOnboarding(); }")
    page.wait_for_selector("#onbKey")
    links = page.evaluate("() => [...document.querySelectorAll('#oCredit a')].map(a => [a.textContent, a.href])")
    assert links == [["Sign up at meshpool.ai", SIGNUP], ["Pricing", PRICING]], links
    assert page.locator("[data-prov]").count() == 0 and page.locator("#oMpSign").count() == 1   # 0.0.47: sign in, no provider list
    assert "chat.meshpool.ai" not in page.content()
    _onb_clear(page)
    assert page.errors == [], page.errors


def test_u_ob3_an_accepted_meshpool_key_says_where_to_add_credit(app, page):  # noqa: F811
    """U-OB3: nothing said what happens with an empty wallet. After a meshpool key is accepted, one short line links to
    the account page (sign in), where credit is added."""
    page.evaluate("() => permStep(null, {keyOk: true})")
    page.wait_for_selector("#onbPerm")
    a = page.evaluate("() => { const a = document.querySelector('#oKeyOk a'); return a && [a.textContent, a.href]; }")
    assert a == ["Add credit or manage your account at meshpool.ai", SIGNIN], a
    _onb_clear(page)
    page.evaluate("() => permStep()")                                           # another provider, or no key step
    page.wait_for_selector("#onbPerm")
    assert page.locator("#oKeyOk").count() == 0
    _onb_clear(page)
    assert page.errors == [], page.errors


def test_the_first_start_says_in_which_mode_new_chats_start(app, page):  # noqa: F811
    """A new person reads on the last set-up step that agents work without asking, and where to change that."""
    page.evaluate("() => { S.settings.new_chat_mode = 'skip'; permStep(); }")
    page.wait_for_selector("#onbPerm")
    said = page.locator("#oMode").text_content()
    assert "Skip permissions" in said and "does not catch every command, or what goes out by email or a connected app" in said and "Asks before risky steps" in said and "Settings, Permissions" in said, said
    assert page.locator("#oMode").is_visible()
    _onb_clear(page)
    page.evaluate("() => { S.settings.new_chat_mode = 'ask'; permStep(); }")          # a saved mode, or a company's limit
    page.wait_for_selector("#onbPerm")
    assert page.locator("#oMode").count() == 0
    _onb_clear(page)
    assert page.errors == [], page.errors


def test_the_first_start_does_not_promise_that_the_folder_is_a_limit(app, page):  # noqa: F811
    """In Skip permissions agents may work outside the folder, so the step does not say that they never do."""
    said = {}
    for mode in ("skip", "ask"):
        page.evaluate("(m) => { S.settings.new_chat_mode = m; permStep(); }", mode)
        page.wait_for_selector("#onbPerm")
        said[mode] = page.locator("#onbPerm .onb-body > p").first.text_content()
        _onb_clear(page)
    assert "only works in the places you allow" in said["ask"] and "only works" not in said["skip"], said
    assert "outside" in said["skip"], said
    assert page.errors == [], page.errors


def test_the_start_of_the_page_shows_the_notice(app, page):  # noqa: F811
    """The page itself starts the notices, not only a test."""
    page.route("**/api/settings", lambda r: r.fulfill(json={**r.fetch().json(), "ready": True, "mode_notice": {"old": "ask", "new": "skip", "text": "New chats now start in Skip."}})
               if r.request.method == "GET" else r.continue_())
    try:
        page.reload()
        page.wait_for_function("() => (document.querySelector('.scrim')?.textContent || '').includes('New chats now start in Skip.')")
        page.locator(".scrim button", has_text="OK").click()
    finally:
        page.unroute("**/api/settings")
        page.reload()
        page.wait_for_function("() => typeof S !== 'undefined' && S.settings")


def test_the_notice_about_the_mode_waits_for_an_open_dialog(app, page):  # noqa: F811
    """Another dialog is open when the notice is due: it comes when that one is closed, and the one about storage after it."""
    page.evaluate("""() => { S.settings.mode_notice = {old: "ask", new: "skip", text: "New chats now start in Skip."};
        S.settings.storage_notice = {bytes: 9e9}; window.__other = ask({title: "Something else", text: "first", ok: "Fine", cancel: "No"}); startNotices(20); }""")
    page.wait_for_timeout(300)
    assert "Something else" in page.locator(".scrim").text_content() and page.locator(".scrim").count() == 1
    page.locator(".scrim button", has_text="Fine").click()
    page.wait_for_function("() => (document.querySelector('.scrim')?.textContent || '').includes('New chats now start in Skip.')")
    page.locator(".scrim button", has_text="OK").click()
    page.wait_for_function("() => { const t = document.querySelector('.scrim')?.textContent || ''; return t && !t.includes('Skip.'); }")
    page.evaluate("() => { S.settings.storage_notice = null; document.querySelectorAll('.scrim').forEach(x => x.remove()); }")
    assert page.errors == [], page.errors


def choices_in_view(page):
    """The three choices of the last set-up step, with the list Windows shows below them: how far the last one ends above the
    lower edge of what is in view. The list itself may scroll."""
    said = json.dumps({"platform": "win32", "note": "", "asking": False, "rows": [
        {"id": "shell", "name": "Bash shell", "ok": True, "why": "Agents run commands with Git Bash. " * 4}]})
    page.route("**/api/permissions", lambda r: r.fulfill(status=200, content_type="application/json", body=said))
    try:
        page.evaluate("() => { document.querySelector('#onb')?.remove(); S.settings.new_chat_mode = 'skip'; S.pj = []; permStep(); }")
        page.wait_for_selector("#oPermH:not([hidden])", state="attached")
        page.wait_for_function("() => document.querySelector('.onb-card').getAnimations({subtree: true}).every(a => a.playState !== 'running')")
        assert page.locator("#onbPerm #oMode").count() == 1 and page.locator("#onbPerm [data-scope]").count() == 3
        return page.evaluate("""() => document.querySelector('.onb-body').getBoundingClientRect().bottom
            - Math.max(...[...document.querySelectorAll('#onbPerm [data-scope]')].map(b => b.getBoundingClientRect().bottom))""")
    finally:
        page.unroute("**/api/permissions")


@pytest.mark.parametrize("width,height", [(1440, 900), (1280, 720)])
def test_the_sentence_about_the_mode_hides_none_of_the_choices(app, page, width, height):  # noqa: F811
    """The notes above the choices leave room for all three of them, so nobody has to find out that the list goes on."""
    before = page.viewport_size
    page.set_viewport_size({"width": width, "height": height})
    try:
        left = choices_in_view(page)
        assert left >= 16, left                    # the last 16 px of the list fade out
    finally:
        _onb_clear(page)
        page.set_viewport_size(before)
    assert page.errors == [], page.errors


@pytest.mark.parametrize("height", [900, 720])
def test_the_lines_of_the_last_step_stand_apart_after_signing_in(app, page, height):  # noqa: F811
    before = page.viewport_size
    page.set_viewport_size({"width": 1280, "height": height})
    try:
        page.evaluate("() => { S.settings.new_chat_mode = 'skip'; S.pj = []; permStep(null, {keyOk: true}); }")
        page.wait_for_selector("#onbPerm #oKeyOk")
        gap = page.evaluate("() => document.querySelector('#oKeyOk').getBoundingClientRect().top - document.querySelector('#oCap').getBoundingClientRect().bottom")
        assert gap >= 0, gap
    finally:
        _onb_clear(page)
        page.set_viewport_size(before)
    assert page.errors == [], page.errors


def test_u_ob5_u_ob6_safest_choice_is_selected_and_home_folder_is_last_and_quiet(app, page):  # noqa: F811
    page.evaluate("() => { S.pj = []; permStep(); }")
    page.wait_for_selector("#onbPerm [data-scope]")
    got = page.evaluate("""() => { const bs = [...document.querySelectorAll('#onbPerm [data-scope]')], cs = b => getComputedStyle(b);
        return {order: bs.map(b => b.dataset.scope), checked: bs.map(b => b.getAttribute('aria-checked')),
                ring: bs.map(b => cs(b).borderTopColor), shadow: bs.map(b => cs(b).boxShadow),
                bg: bs.map(b => cs(b).backgroundColor), title: bs.map(b => cs(b.querySelector('b')).color),
                risk: document.querySelector('[data-scope=home] .risk')?.textContent || '',
                cont: !document.querySelector('#oDone').disabled, helper: document.querySelector('#oScope').textContent}; }""")
    assert got["order"] == ["later", "pick", "home"], got
    assert got["checked"] == ["true", "false", "false"], got
    assert got["ring"][0] != got["ring"][1] and got["shadow"][0] != "none" and got["shadow"][1] == "none", got   # it shows
    assert got["risk"] == "Agents can read and change all of it.", got
    assert got["bg"][2] == got["bg"][1] and got["title"][2] == got["title"][1], got      # equally clickable (the risk line warns)
    assert got["cont"] and "Click Folders I choose" not in got["helper"], got
    _onb_clear(page)
    assert page.errors == [], page.errors


def test_u_ob7_macos_permissions_are_not_all_asked_for_in_onboarding(app, page):  # noqa: F811
    """U-OB7: "Allow all" asked macOS for Screen Recording, Accessibility, files and notifications at once. Onboarding
    asks for none of them; it says the Mac asks for each one when its feature is first used. Choosing the whole home
    folder (the feature that needs Desktop, Documents and Downloads) asks for those folders only."""
    asked = []

    def perms(route, request):
        asked.append(json.loads(request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"platform": "darwin", "rows": [], "note": ""}))
    page.route(re.compile(r"/api/permissions$"), perms)
    page.route(re.compile(r"/api/projects$"), lambda route, request: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"projects": [], "picked": ""})))
    page.evaluate("() => { window.__plat = S.settings.platform; S.settings.platform = 'darwin'; S.pj = []; permStep(); }")
    page.wait_for_selector("#onbPerm")
    page.wait_for_timeout(300)
    assert page.locator("#oAll").count() == 0 and page.locator("#oPerms li").count() == 0
    assert "the first time a feature needs it" in page.inner_text("#oPermLater")
    page.click("[data-scope=later]")
    page.wait_for_timeout(200)
    assert asked == [], asked                                                   # nothing asked for at all
    page.click("[data-scope=home]")
    page.wait_for_function("() => document.querySelector('[data-scope=home]').getAttribute('aria-checked') === 'true'")
    page.wait_for_timeout(300)
    assert asked == [{"id": "folders"}], asked
    page.evaluate("() => { S.settings.platform = window.__plat; }")
    _onb_clear(page)
    assert "id: \"all\"" not in APP_JS[APP_JS.index("function permStep"):APP_JS.index("function endOnboarding")]
    assert page.errors == [], page.errors


@pytest.mark.parametrize("width,height", [(700, 600), (940, 620)])
def test_u_ob8_the_line_under_the_choices_is_never_clipped(app, page, width, height):  # noqa: F811
    """U-OB8: at 700px the helper line under the choices was cut off under the fold of the step's scrolling body. After
    a choice its line is whole and on screen, inside the body and above its faded edge."""
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("() => { S.pj = []; permStep(null, {keyOk: true}); }")
    page.wait_for_selector("#onbPerm [data-scope]")
    page.click("[data-scope=later]")
    page.wait_for_timeout(400)
    got = page.evaluate("""() => { const r = document.querySelector('#oScope'), b = document.querySelector('#onbPerm .onb-body');
        const rr = r.getBoundingClientRect(), br = b.getBoundingClientRect();
        return {text: r.textContent, top: rr.top, bottom: rr.bottom, btop: br.top, bbottom: br.bottom, sw: r.scrollWidth, cw: r.clientWidth,
                inner: innerHeight}; }""")
    assert got["text"] == "Add your own folders any time from the sidebar.", got
    assert got["top"] >= got["btop"] and got["bottom"] <= got["bbottom"] - 12 and got["bottom"] <= got["inner"], got
    assert got["sw"] <= got["cw"], got
    _onb_clear(page)
    assert page.errors == [], page.errors


def test_u_ob9_onboarding_ends_on_the_folder_step_and_import_is_one_optional_link(app, page):  # noqa: F811
    """U-OB9: "Bring your setup" was a third, long step. Onboarding now ends on the folder step ("Step 2 of 2", Start
    using meshpool); importing is one "Import (optional)" link to a page without a step number."""
    page.evaluate("() => { store('onbDone', null); store('onbFull', 1); S.pj = []; permStep(); }")
    page.wait_for_selector("#onbPerm")
    assert page.inner_text("#onbPerm .onb-steps small") == "Step 2 of 2"
    assert page.inner_text("#oDone") == "Start using meshpool" and page.inner_text("#oImp") == "Import (optional)"
    page.click("#oImp")
    page.wait_for_selector("#onbSetup")
    assert page.inner_text("#onbSetup h1") == "Import (optional)" and page.locator("#onbSetup .onb-steps").count() == 0
    page.evaluate("() => { document.querySelector('#onb').remove(); store('onbFull', 1); permStep(); }")
    page.wait_for_selector("#onbPerm")
    page.click("#oDone")
    page.wait_for_selector("#onb", state="detached")
    assert page.evaluate("() => store('onbDone')") == 1
    assert ">1. Get your" not in APP_JS and ">2. Drop the export" not in APP_JS     # no numbering that restarts
    assert page.errors == [], page.errors


def test_u_h1_composer_icons_show_their_name_on_hover_and_on_keyboard_focus(app, page):  # noqa: F811
    # Polish 2026-12: the composer keeps + and send; memory moved into the + menu and the lock shows only while
    # Incognito is on.
    page.evaluate("() => { S.mode = 'chat'; newThread(); S.draft.incognito = true; renderBar(); }")
    page.wait_for_selector("#attBtn")
    assert page.locator("#xrayBtn").count() == 0
    for sel in ("#attBtn", "#incogBtn"):
        tip = page.get_attribute(sel, "data-tip")
        assert tip and page.get_attribute(sel, "aria-label"), sel
        page.hover(sel)
        page.wait_for_selector(".tip.on", timeout=3000)
        assert page.inner_text(".tip").startswith(tip), (sel, page.inner_text(".tip"))
        page.mouse.move(5, 5)
        page.wait_for_selector(".tip", state="detached", timeout=3000)
    page.focus("#input")
    seen = {}
    for _ in range(8):
        page.keyboard.press("Tab")
        page.wait_for_timeout(80)
        cur = page.evaluate("() => [document.activeElement.id, document.querySelector('.tip')?.textContent || '']")
        if cur[0] in ("attBtn", "incogBtn"):
            seen[cur[0]] = cur[1]
    for i in ("attBtn", "incogBtn"):
        assert seen.get(i, "").startswith(page.get_attribute("#" + i, "data-tip")), seen
    assert page.errors == [], page.errors


def test_u_h2_model_and_permission_buttons_look_like_controls(app, page):  # noqa: F811
    page.evaluate("() => { S.mode = 'code'; syncMode?.(); newThread(); }")     # the access chip is on Code's composer
    page.wait_for_selector("#mPill")
    for sel in ("#mPill", "#aPill"):
        assert page.locator(f"{sel} svg").count() == 1, sel                    # a chevron
        before = page.evaluate(f"() => getComputedStyle(document.querySelector('{sel}')).backgroundColor")
        page.hover(sel)
        page.wait_for_timeout(250)
        after = page.evaluate(f"() => getComputedStyle(document.querySelector('{sel}')).backgroundColor")
        assert before != after, (sel, before, after)                           # and a hover state
        page.mouse.move(5, 5)
    assert page.errors == [], page.errors


def test_u_h3_the_header_has_no_report_button(app, page):  # noqa: F811
    # 0.0.47: "Report a problem" is removed from the app, the header flag included.
    page.evaluate("() => { S.mode = 'chat'; newThread(); }")
    page.wait_for_selector("#topbar")
    assert page.locator("#flagBtn").count() == 0 and "Report a problem" not in page.content()
    assert page.errors == [], page.errors


def test_u_h5_the_projects_card_waits_for_three_chats(app, page):  # noqa: F811
    show = """n => { S.mode = 'chat'; newThread(); store('cards_off', ['mail', 'office']); S.pj = [];     // the two first steps are closed
 S.settings.ready = true;
        S.threads = Array.from({length: n}, (_, i) => ({id: 'x' + i, title: 'Chat ' + i, state: 'saved', updated: i}));
        renderHero(); return !!document.querySelector('.setupcard[data-card=project]'); }"""
    assert page.evaluate(show, 0) is False
    assert page.evaluate(show, 2) is False
    assert page.evaluate(show, 3) is True
    page.evaluate("() => loadThreads()")
    assert page.errors == [], page.errors


def test_u_m1_the_model_menu_is_auto_then_one_list_then_advanced(app, page):  # noqa: F811
    """U-M1: one popover mixed "Your default model", "From your meshpool endpoint", Effort, More models, Advanced and
    Other agents. It reads Auto, then one "Choose a model" list, then one "Advanced" entry that holds Effort and the
    agents. Every function is still there, and only one row is ever checked."""
    # the app's own first model load (/api/models) must have landed: arriving after the stand-in list below, it
    # replaced it with the server's catalogue (seen on a fast first page load)
    page.wait_for_function("() => !!(S.models && Array.isArray(S.models.models))", timeout=30000)
    page.evaluate("""() => { S.mode = 'chat'; newThread(); S.draft.model = ''; S.draft.effort = ''; S.draft.harness = 'meshpool-auto';
        S.models = {default: 'deepseek-v4.1-flash', favorites: [], groups: [], models: [{id: 'deepseek-v4.1-flash'}, {id: 'qwen3-coder'}]}; renderBar(); }""")
    page.click("#mPill")
    page.wait_for_selector("#ctx")
    rows = page.evaluate("() => [...document.querySelectorAll('#ctx > *')].map(e => e.className.includes('mhead') ? '#' + e.textContent : e.className.includes('msep') ? '-' : (e.querySelector('.ml')?.firstChild?.textContent || '') + (e.getAttribute('aria-checked') === 'true' ? '*' : ''))")
    assert rows == ["#Model · new chats", "Automatic*", "#Choose a model", "DeepSeek V4.1 Flash", "Qwen3 Coder",
                    "All models", "-", "Access", "Advanced"], rows
    txt = page.inner_text("#ctx")
    for gone in ("From your meshpool endpoint", "More models", "Effort", "Other agents"):
        assert gone not in txt, (gone, txt)
    page.click("#ctx .mi:has-text('Advanced')")
    assert "Effort" in page.inner_text("#ctx") and "Other agents" not in page.inner_text("#ctx")     # 0.0.30: one agent
    page.click("#ctx .mi:has-text('Effort')")
    page.click("#ctx .mi:has-text('High')")
    assert page.evaluate("() => cfg().effort") == "high"
    page.click("#mPill")
    page.wait_for_selector("#ctx")
    checked = page.evaluate("() => [...document.querySelectorAll('#ctx [aria-checked=true] .ml')].map(e => e.firstChild.textContent)")
    assert checked == ["DeepSeek V4.1 Flash"], checked                          # Auto is no longer what runs
    page.click("#ctx .mi:has-text('Automatic')")
    assert page.evaluate("() => [cfg().effort || 'auto', modelIsAuto()]") == ["auto", True]
    page.click("#mPill")
    page.wait_for_selector("#ctx")
    page.click("#ctx .mi:has-text('Qwen3 Coder')")
    assert page.evaluate("() => [cfg().model, modelIsAuto()]") == ["qwen3-coder", False]
    page.click("#mPill")
    page.wait_for_selector("#ctx")
    page.click("#ctx .mi:has-text('All models')")
    page.wait_for_selector(".pop, .listpop, #ctx", timeout=5000)                 # the full list still opens
    page.keyboard.press("Escape")
    assert page.errors == [], page.errors
