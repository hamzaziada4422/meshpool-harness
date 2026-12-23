"""0.0.52, the last of the design review: the keyboard, the project page, the app's own fold arrows and tick boxes."""
import pytest

pytest.importorskip("playwright.sync_api")
from test_ws09_ui import app, page  # noqa: F401 - app and page are fixtures


def _threads(page, n=5):  # noqa: F811
    page.evaluate("""n => { S.threads = Array.from({length: n}, (_, i) => ({id: "k" + i, title: "Chat " + i, workdir: "", updated: Date.now() / 1000 - i, state: "idle"}));
      S.mode = "chat"; renderSide(); }""", n)


def test_the_chat_list_is_one_stop_and_the_arrow_keys_move_in_it(page):  # noqa: F811
    _threads(page)
    stops = "() => $$('#sideList .th, #sideList .th button').filter(x => x.tabIndex === 0).map(x => x.dataset.id)"
    assert page.evaluate(stops) == ["k0"]
    page.evaluate("() => $('#sideList .th').focus()")
    page.keyboard.press("ArrowDown")
    assert page.evaluate(stops) == ["k1"] and page.evaluate("() => document.activeElement.dataset.id") == "k1"
    page.keyboard.press("Shift+F10")
    assert page.locator("#ctx").is_visible()


def test_the_shortcut_sheet_opens_and_closes_with_the_same_keys(page):  # noqa: F811
    key = page.evaluate("() => isMac") and "Meta+/" or "Control+/"
    page.keyboard.press(key)
    assert "New chat" in page.inner_text("#keysDlg")
    page.keyboard.press(key)
    page.wait_for_selector("#keysDlg", state="detached")


def test_a_project_gives_its_chats_the_room(page):  # noqa: F811
    page.set_viewport_size({"width": 1440, "height": 900})
    page.evaluate("""async () => { const r = await post("/api/pj", {action: "create", name: "Launch"}); await loadPj(); openProject(S.pj[0].id); }""")
    page.wait_for_selector("#mwCatch", state="attached")
    main, side = page.evaluate("() => ['.pjmain', '.pjside'].map(s => $(s).getBoundingClientRect().width)")
    assert main >= 560 and main > side * 1.6, (main, side)
    said = page.inner_text("#pjBrief")
    assert "Nothing yet" not in said and "None yet" not in said and "Catch me up" not in said, said


def test_folds_and_tick_boxes_are_the_apps_own(page):  # noqa: F811
    got = page.evaluate("""() => { const d = document.createElement("div");
      d.innerHTML = '<details><summary>More</summary>x</details><label class="switchrow"><input type="checkbox" checked>a</label>'; document.body.append(d);
      const s = $("summary", d), b = getComputedStyle(s, "::before"), i = getComputedStyle($("input", d));
      return {marker: getComputedStyle(s).listStyleType, arrow: b.width, box: i.appearance, tick: i.backgroundImage.startsWith("url(")}; }""")
    assert got == {"marker": "none", "arrow": "6px", "box": "none", "tick": True}, got


def test_the_cost_line_starts_with_a_capital(page):  # noqa: F811
    line = page.evaluate("""() => { S.today = {cost: 0.02, calls: 2, unpriced_calls: 0}; S.cur = {id: "x", view: {id: "x", title: "A"}, log: []};
      const d = document.createElement("div"); d.innerHTML = spendLine(); return d.textContent; }""")
    assert line.startswith("Today"), line


def test_every_page_keeps_its_main_button_in_one_place(page):  # noqa: F811
    """The button that makes something new sat in three different places; the sidebar's last icon stood in mid row."""
    at = {}
    for name, sel in (("projects", "#gNew"), ("scheduled", "#tkNew"), ("memory", "#memAdd"), ("plugins", "#plAdd")):
        page.evaluate("n => goPage(n)", name)
        page.wait_for_selector(".gh " + sel, timeout=20000)
        page.wait_for_timeout(300)
        at[name] = page.evaluate("""s => { const b = document.querySelector(s).getBoundingClientRect(), h = document.querySelector('.gh h1').getBoundingClientRect();
            return [Math.round(b.right), Math.round(b.top + b.height / 2), Math.round(h.left), Math.round(h.top)]; }""", sel)
    first = at["projects"]
    assert all(abs(x - y) <= 1 for v in at.values() for x, y in zip(v, first)), at
    foot = page.evaluate("() => { const b = document.querySelector('#footBtn').getBoundingClientRect(), s = document.querySelector('.side-foot').getBoundingClientRect(); return [b.width, s.right - b.right]; }")
    assert foot[0] <= 40 and foot[1] <= 16, foot


def test_a_settings_page_has_the_name_it_is_listed_under(page):  # noqa: F811
    """Appearance opened as "General", Features as "Capabilities", More options as "Advanced"."""
    for tab, name in (("appearance", "Appearance"), ("caps", "Features"), ("advanced", "More options"), ("mcp", "Custom tools"), ("connectors", "Directory"), ("skills", "Skills")):
        page.evaluate("t => openSettings(t)", tab)
        page.wait_for_function("n => document.querySelector('#mbody h3')?.textContent.trim() === n", arg=name, timeout=15000)


def test_usage_lists_the_days_with_calls_in_words(page):  # noqa: F811
    """Usage listed raw dates ("2026-12-20") and a line of zeros for every quiet day."""
    page.route("**/api/spend", lambda r: r.fulfill(json={"key": {"available": False}, "days": [
        {"day": "2026-12-22", "in": 900, "out": 100, "calls": 3, "cost": 0.01}, {"day": "2026-12-21", "in": 0, "out": 0, "calls": 0, "cost": 0}]}))
    page.evaluate("openSettings('usage')")
    page.wait_for_selector("#spDays li")
    assert page.eval_on_selector_all("#spDays .cn", "xs => xs.map(x => x.textContent)") == ["Tue, Dec 22"]


def test_a_project_says_its_description_once(page):  # noqa: F811
    """The description stood under the title and again in the first card beside it."""
    pid = page.evaluate("post('/api/pj', {action: 'create', name: 'Relaunch', description: 'Plan the spring relaunch'}).then(r => r.id || r.project.id)")
    page.evaluate("async id => { await loadPj(); openProject(id); }", pid)
    page.wait_for_selector("#mwCatch", state="attached")
    assert page.inner_text("#main").count("Plan the spring relaunch") == 1
