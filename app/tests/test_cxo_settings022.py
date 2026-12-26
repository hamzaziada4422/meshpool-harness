"""CXO audit of meshpool desktop 0.0.21, settings and navigation (U-S1, U-S3, U-S4, U-S5, U-S6, U-N1, U-N2, U-C3, P2,
S4). The first tests read the UI files or call the server code directly; the rest drive the real app in Chromium (no
model is called) and are skipped when no Chromium can start here."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
UI = APP / "meshpool_harness" / "ui"
JS = {p.name: p.read_text(encoding="utf-8") for p in sorted(UI.glob("*.js"))}
SIGNIN = "https://meshpool.ai/auth/signin"


# ------------------------------------------------------------------------------------------------ U-S1 account links
def test_every_account_and_billing_link_goes_to_the_signin_page():
    """U-S1: "Open your account" opened the meshpool.ai homepage. Every account and billing link goes to the
    sign-in page now; a new user's "No key yet?" goes to sign-up (U-OB1); nothing links to chat.meshpool.ai."""
    from meshpool_harness.agent import onboard
    from meshpool_harness.ui import account_api as SV
    assert SV.BILLING_URL == SIGNIN and onboard.KEY_URL == "https://meshpool.ai/auth/signup"
    assert f'const ACCOUNT_URL = "{SIGNIN}"' in JS["app.js"]
    s2 = JS["settings.js"]
    assert 'sp.billing_url || ACCOUNT_URL' in s2 and '"https://meshpool.ai")' not in s2
    assert """${T('signin.no_account')} <a href="${MP_SIGNUP}\"""" in JS["app.js"]                  # onboarding: sign up
    hub = (UI / "hub.py").read_text(encoding="utf-8")
    assert '"billing_url": SV.BILLING_URL, "keys_url": SV.BILLING_URL' in hub
    for p in list(UI.glob("*.js")) + list(UI.glob("*.py")) + [APP / "meshpool_harness" / "agent" / "onboard.py"]:
        assert not re.search(r"https?://chat\.meshpool\.ai", p.read_text(encoding="utf-8")), p.name


# ------------------------------------------------------------------------------------------------ U-S3 about
def test_about_has_no_releases_link_and_says_made_by_meshpool():
    """U-S3: About offered "All releases" (the public GitHub repo) and said "Made by Meshpool". Updates still come
    from GitHub; the page no longer links the repo, and the name is lowercase."""
    a = JS["app.js"]
    about = a[a.index('} else if (sec === "about") {'):a.index('} else if (sec === "web") {')]
    assert "All releases" not in about and "github.com" not in about and "/releases" not in about
    assert "Made by meshpool." in about and "a.author" not in about


# ------------------------------------------------------------------------------------------------ U-S4 model names
def test_model_lists_never_show_the_raw_provider_prefixed_id():
    """U-S4: the provider's model list showed "anthropic/claude-haiku-4.5" under the name, the default-model toast
    named the id, and tooltips carried it. The pretty name everywhere now."""
    s2, a = JS["settings.js"], JS["app.js"]
    assert "<small>${esc(m.id)}</small>" not in s2 and "T('signin.new_chats_use', {model: esc(modelName(dm))})" in s2
    assert 'title="${esc(dm)}"' not in s2 and 'title="${esc(m.id)}"' not in a and '<td title="${esc(m)}">' not in a
    assert "${bareModel(id)}" not in a                       # a shared name adds the source in words, not the id
    assert "window.modelName(m.name)" in JS["yourwork.js"]


# ------------------------------------------------------------------------------------------------ U-S5, U-N1, U-N2
def test_one_home_for_plugins_scheduled_tasks_and_files():
    """U-S5, U-N1, U-N2: two pages called Plugins, two Scheduled entry points with different layouts, and "Your
    work" next to Artifacts. Settings' Plugins page is "Connectors and tools" (its bundle tab "Plugin bundles"),
    Settings' Scheduled tasks opens the sidebar page, and Your work is Recap, which points to Artifacts for files."""
    s2, a, pages, shell = JS["settings.js"], JS["app.js"], JS["pages.js"], JS["shell.js"]
    en = json.loads((UI / "strings" / "en.json").read_text(encoding="utf-8"))       # 0.0.52: the names come from the strings
    assert '["plugins", T("set.tools"), "plug"' in s2 and en["set.tools"] == "Connectors and tools" and en["set.plugins"] == "Plugin bundles"
    assert "const SET_PAGES = {scheduled: \"scheduled\"}" in s2
    assert 'sec === "scheduled"' not in a                     # the Settings copy of the page is gone
    assert '["cron", "Custom (cron)"]' in pages and 'id="tkCron"' in pages and 'id="tkKind"' in pages and 'id="tkFolder"' in pages
    assert '["work", T("shell.recap"), "recap"]' in shell and 'work: T("shell.recap")' in pages and en["shell.recap"] == "Recap" and "Your work" not in shell + pages
    assert '<h1>${T("shell.recap")}</h1>' in JS["yourwork.js"] and 'id="mwArt"' in JS["yourwork.js"]


# ------------------------------------------------------------------------------------------------ U-C3 today's spend
def test_today_spend_adds_only_todays_priced_calls(tmp_path, monkeypatch):
    """U-C3: the running total for the day comes from the call ledger: today's calls only, known prices only, and
    the unpriced ones counted apart (never as $0)."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    from meshpool_harness.ui import account_api as SV
    now = time.time()
    lt = time.localtime(now)
    midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    recs = [{"ts": midnight + 5, "cost": 0.5, "model": "m"}, {"ts": now - 1, "cost": 0.25, "model": "m"},
            {"ts": now - 2, "cost": None, "model": "m"}, {"ts": midnight - 60, "cost": 9.0, "model": "m"}]
    d = tmp_path / "usage"
    d.mkdir()
    for r in recs:
        f = d / f"calls-{time.strftime('%Y-%m', time.localtime(r['ts']))}.jsonl"
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(r) + "\n")
    t = SV.today_spend(now)
    assert t["day"] == time.strftime("%Y-%m-%d", lt)
    assert t["calls"] == 3 and t["unpriced_calls"] == 1 and abs(t["cost"] - 0.75) < 1e-9, t
    comp = JS["composer.js"]
    assert "function spendLine()" in comp and '"_least"' in comp and "saved" not in comp[comp.index("function spendPart"):comp.index("async function loadToday")].lower()


# ------------------------------------------------------------------------------------------------ P2 free up space
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.delenv("MH_RUNS_DIR", raising=False)
    monkeypatch.delenv("MH_CHECKPOINT_MAX_MB", raising=False)
    from meshpool_harness.ui import account_api as SV
    return SV


def _store(root: Path, name: str, chat: Path, size: int, used: float) -> Path:
    d = root / "runs" / "checkpoints" / name
    (d / "objects" / "ab").mkdir(parents=True)
    (d / "objects" / "ab" / "cdef").write_bytes(b"x" * size)
    chat.mkdir(parents=True, exist_ok=True)
    (chat / "turns.json").write_text('{"turns": []}')
    (chat / "seq").write_text("3")
    (d / "chats.json").write_text(json.dumps({str(chat): {"time": used, "root": "/w"}}))
    return d


def test_the_undo_history_limit_clears_the_oldest_folders_only_past_the_limit(tmp_path, monkeypatch):
    """P2: old checkpoints go automatically only past a limit the user set: none by default, then the oldest first
    until the total is under it. A chat whose copies went keeps its turn counter but no Undo list."""
    SV = _home(tmp_path, monkeypatch)
    old_chat, new_chat = tmp_path / "runs" / "sessions" / "a" / "checkpoints", tmp_path / "runs" / "sessions" / "b" / "checkpoints"
    old = _store(tmp_path, "old", old_chat, 700_000, 1000.0)
    new = _store(tmp_path, "new", new_chat, 700_000, 2000.0)
    assert SV.prune_checkpoints() == 0 and old.exists() and new.exists()          # no limit set: nothing goes
    assert SV.prune_checkpoints(1) > 0                                            # 1 MB: the older folder goes
    assert not old.exists() and new.exists()
    assert not (old_chat / "turns.json").exists() and (old_chat / "seq").read_text() == "3"
    assert (new_chat / "turns.json").exists()


def test_free_space_reports_each_part_and_deletes_only_what_was_chosen(tmp_path, monkeypatch):
    """P2: Free up space shows sessions, chat files, Undo history and the window profile with their sizes, and the
    window action clears only the cache folders (the window's own storage stays)."""
    SV = _home(tmp_path, monkeypatch)
    wp = tmp_path / "runs" / "window-profile" / "Default"
    (wp / "Cache" / "Cache_Data").mkdir(parents=True)
    (wp / "Cache" / "Cache_Data" / "f_000001").write_bytes(b"c" * 50_000)
    (wp / "Local Storage").mkdir()
    (wp / "Local Storage" / "leveldb.log").write_bytes(b"s" * 1000)
    store = _store(tmp_path, "k", tmp_path / "runs" / "sessions" / "z" / "checkpoints", 20_000, 1.0)
    st = SV.storage()
    by = {p["id"]: p for p in st["parts"]}
    assert set(by) == {"sessions", "chat_files", "checkpoints", "window", "other"}
    assert by["window"]["bytes"] >= 51_000 and by["window"]["free"] >= 50_000 and by["checkpoints"]["bytes"] >= 20_000
    assert st["keep_days"] == 0 and st["checkpoint_max_mb"] == 0                   # the defaults keep everything
    with pytest.raises(ValueError):
        SV.free_space([])
    with pytest.raises(ValueError):
        SV.free_space(["old_chats"], 0)                                            # an age must be chosen
    SV.free_space(["window"])
    assert not (wp / "Cache").exists() and (wp / "Local Storage" / "leveldb.log").exists()
    assert store.exists()                                                          # not chosen: untouched


def test_retention_settings_default_to_keep_everything_and_stay_out_of_advanced():
    """P2: "Keep chat files for" and the Undo history limit default to keeping everything; they are set in Your data,
    where a value asks first, not as plain boxes in Advanced."""
    from meshpool_harness import config as C
    f = {k: d for k, _l, d, _h in C.FIELDS}
    assert f["MH_KEEP_DAYS"] == "0" and f["MH_CHECKPOINT_MAX_MB"] == "0"
    s2 = JS["settings.js"]
    assert '[[0, "Keep everything"]' in s2 and '[[0, "No limit"]' in s2
    assert 'if (v > 0 && !await ask(msg(v)))' in s2 and 'await ask({title: "Delete these?"' in s2
    assert '"MH_KEEP_DAYS", "MH_CHECKPOINT_MAX_MB", "MH_BUDGET_USD",' in JS["app.js"]   # the limit moved to Plan and billing


# ================================================================================================ in the app
sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)


def _mh(app) -> Path:
    return Path(app["work"]).parent / "mh"


def test_billing_about_and_model_names_in_the_app(page):
    page.evaluate("() => { window.__opened = []; window.openExternal = u => window.__opened.push(u); }")
    # the button goes to a meshpool account, so it is there for a meshpool key (M34: a key for another host has none)
    page.evaluate("() => { S.settings = Object.assign({}, S.settings, {provider: 'meshpool', fields: (S.settings.fields || []).filter(f => f.key !== 'MESHPOOL_BASE_URL')}); }")
    page.evaluate("() => openSettings('billing')")
    page.click("#bOpen")
    assert page.evaluate("() => window.__opened") == [SIGNIN]
    page.evaluate("() => openSettings('about')")
    page.wait_for_selector("#updCheck")
    txt = page.inner_text("#mbody")
    assert "Made by meshpool." in txt and "All releases" not in txt
    assert page.eval_on_selector_all("#mbody a", "as => as.filter(a => /github\\.com/.test(a.href)).length") == 0
    labels = page.evaluate("""() => { const l = [{id: 'anthropic/claude-haiku-4.5', provider: 'Anthropic'}, {id: 'claude-haiku-4.5', provider: 'Acme'}, {id: 'deepseek-v4.1-flash'}];
        return l.map(m => modelLabel(m.id, l)); }""")
    assert labels == ["Claude Haiku 4.5 · Anthropic", "Claude Haiku 4.5 · Acme", "DeepSeek V4.1 Flash"], labels
    page.wait_for_function("() => !!(S.models && Array.isArray(S.models.models))", timeout=30000)   # the app's own first model load has landed, so it cannot replace the list below
    page.evaluate("""() => { S.models = {models: [{id: 'anthropic/claude-haiku-4.5', provider: 'Anthropic'}, {id: 'openai/gpt-5.1', provider: 'OpenAI'}],
        favorites: [], default: 'anthropic/claude-haiku-4.5', base_url: 'https://llm.example/v1', groups: []}; openSettings('models'); }""")
    page.wait_for_selector("#sml li")
    shown = page.inner_text("#sml")
    assert "Claude Haiku 4.5" in shown and "GPT 5.1" in shown and "/" not in shown, shown
    assert page.eval_on_selector_all("#sml [title]", "xs => xs.filter(x => x.title.includes('/')).length") == 0
    assert page.errors == [], page.errors


def test_one_home_each_for_plugins_scheduled_and_recap(page):
    page.evaluate("() => openSettings()")
    nav = page.evaluate("() => Object.fromEntries([...document.querySelectorAll('.mnav [data-g]')].map(b => [b.dataset.g, b.textContent.trim()]))")
    assert nav["plugins"] == "Connectors and tools" and nav["scheduled"] == "Scheduled tasks"
    page.click(".mnav [data-g='plugins']")
    page.wait_for_selector("#subtabs [data-sub='plugins']")
    assert page.inner_text("#subtabs [data-sub='plugins']") == "Plugin bundles"
    page.click("#madv summary")                               # Scheduled tasks is under Advanced (polish 2026-12)
    page.click(".mnav [data-g='scheduled']")                  # opens the one Scheduled page, Settings closes
    page.wait_for_function("() => !document.querySelector('.modal') && S.view === 'page' && S.page === 'scheduled'")
    page.wait_for_selector(".gh h1:has-text('Scheduled tasks')")
    page.evaluate("() => openSettings('scheduled')")         # old callers and #settings/scheduled land there too
    page.wait_for_function("() => !document.querySelector('.modal') && S.page === 'scheduled'")
    page.click("#tkNew")                                      # its dialog has what the Settings form had
    page.wait_for_selector("#tkWhen")
    assert "cron" in page.eval_on_selector_all("#tkWhen option", "os => os.map(o => o.value)")
    page.select_option("#tkWhen", "cron")
    assert page.is_visible("#tkCron") and page.is_visible("#tkKind") and page.is_visible("#tkFolder")
    page.click(".dlg [data-a='0']")
    side = page.evaluate("() => [...document.querySelectorAll('.nav [data-nv]')].map(b => b.textContent.trim())")
    assert "Your work" not in side and side.count("Plugins") <= 1, side
    page.click(".nav [data-nv='more']")                       # Recap and Plugins are under More (polish 2026-12)
    page.wait_for_selector("#ctx .mi")
    more = page.inner_text("#ctx")
    assert "Recap" in more and "Your work" not in more and (side + [more]).count("Plugins") <= 1, more
    page.keyboard.press("Escape")
    data = {"empty": False, "range": 3, "totals": {"chats": 1, "turns": 1, "deliverables": 1}, "usage": {"tokens": 1, "measured_turns": 1, "note": "n"},
            "topics": [], "kinds": [], "agents": [], "models": [{"name": "anthropic/claude-haiku-4.5", "chats": 1}], "when": {"hour": [0] * 24, "busiest_hour": None, "busiest_weekday": ""},
            "gallery": [{"name": "Deck.pptx", "path": "Deck.pptx", "root": page.app["work"], "type": "Slides", "updated": 1, "title": "t"}],
            "skills": [], "connectors": [], "taught": [], "suggestions": [], "privacy": "p"}
    page.route(re.compile(r".*/api/work\?.*"), lambda r: r.fulfill(json=data))
    page.evaluate("() => goPage('work')")
    page.wait_for_selector("#mwArt")
    assert page.inner_text(".gh h1") == "Recap" and page.inner_text(".mw-files h2") == "Files from this period"
    page.click("#mwArt")
    page.wait_for_function("() => S.page === 'artifacts'")
    assert page.errors == [], page.errors


def test_permissions_explains_the_chats_folder_and_warns_on_home_with_full_access(page):
    page.evaluate("() => openSettings('permissions')")
    page.wait_for_selector("#permChats")
    t = page.inner_text("#permChats")
    assert "private folder" in t and "chats" in t, t
    assert not page.query_selector("#permRisk")
    page.click("#permChatsOpen")                              # opens the folder in the app, Settings closes
    page.wait_for_function("() => !document.querySelector('.modal') && typeof PVX === 'object' && PVX.path === 'chats'")
    # S4: the whole home folder plus Full access warns, next to the message box and in Settings, Permissions
    home = page.evaluate("() => S.settings.user_home")
    page.evaluate("async () => { const r = await post('/api/projects', {action: 'home'}); S.projects = r.projects; }")
    try:
        page.evaluate("h => { newThread(); S.draft.project = h; S.draft.mode = 'auto'; renderBar(); }", home)
        page.wait_for_selector("#riskNote:not([hidden])")
        assert "whole home folder" in page.inner_text("#riskNote")
        page.click("#riskAsk")
        page.wait_for_selector("#riskNote[hidden]", state="attached")
        assert page.evaluate("() => cfg().mode") == "ask"
        page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'auto'}}); await loadSettings(); openSettings('permissions'); }")
        page.wait_for_selector("#permRisk")
        assert "whole home folder" in page.inner_text("#permRisk")
        page.evaluate("h => { S.draft.project = 'elsewhere'; S.draft.mode = 'auto'; renderBar(); }", home)
        assert page.is_hidden("#riskNote")                    # Full access on another folder: no warning
    finally:
        page.evaluate("async h => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'ask'}}); await post('/api/projects', {action: 'remove', path: h}); await loadProjects(); await loadSettings(); }", home)
    assert page.errors == [], page.errors


def test_the_running_total_shows_this_chat_and_today(page, app):
    """U-C3: under the message box in Code: what this chat cost and what today cost, from the costs the app has. In Chat the
    cost stands under each reply and in Usage, so it is not said a third time under the box (UXCOMPOSER 7 and 8)."""
    before = page.evaluate("() => api('/api/spend/today')")
    usage = _mh(app) / "usage"
    usage.mkdir(exist_ok=True)
    with open(usage / f"calls-{time.strftime('%Y-%m')}.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": time.time() - 1, "cost": 1.25, "model": "m"}) + "\n")
    after = page.evaluate("() => api('/api/spend/today')")
    assert abs(after["cost"] - before["cost"] - 1.25) < 1e-6 and after["calls"] == before["calls"] + 1
    page.evaluate("() => { newThread(); S.today = {cost: 3.1, calls: 4, unpriced_calls: 0}; renderBar(); }")
    assert page.evaluate("() => S.mode") == "chat" and not page.query_selector("#spendTxt")
    page.evaluate("() => { S.mode = 'code'; renderBar(); }")
    page.wait_for_selector("#spendTxt")
    assert page.inner_text("#spendTxt") == "Today $3.10"
    page.evaluate("""() => { openThread('t-spend', true); if (S.cur.pollT) { clearTimeout(S.cur.pollT); clearInterval(S.cur.pollT); } S.cur.pollT = null;
        stopStream(S.cur); S.cur.stage = null; S.cur.view.state = 'idle'; S.cur.view.usage = {calls: 3, cost: 0.42, unpriced_calls: 1}; renderBar(); }""")
    page.wait_for_function("() => document.querySelector('#spendTxt')?.textContent === 'This chat at least $0.42 · today $3.10'")
    page.evaluate("() => { S.cur.view.usage = {calls: 2, cost: 0, unpriced_calls: 2}; S.today = {cost: 0, calls: 2, unpriced_calls: 2}; renderBar(); }")
    assert not page.query_selector("#spendTxt")               # nothing priced: no number is made up
    page.evaluate("() => { S.mode = 'chat'; renderBar(); }")


def test_your_data_asks_before_deleting_and_frees_only_what_was_ticked(page, app):
    mh = _mh(app)
    cache = mh / "runs" / "window-profile" / "Default" / "Code Cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "js").write_bytes(b"j" * 40_000)
    keep = mh / "runs" / "window-profile" / "Default" / "Preferences"
    keep.write_text("{}")
    page.evaluate("() => openSettings('data')")
    page.wait_for_selector("#dKeep")
    assert page.eval_on_selector("#dKeep", "s => s.value") == "0" and page.eval_on_selector("#dCpMax", "s => s.value") == "0"
    page.select_option("#dKeep", "30")                        # a retention deletes data: it asks, and No keeps all
    page.wait_for_selector(".dlg:has-text('Delete chats older than 30 days?')")
    page.click(".dlg [data-a='0']")
    assert page.eval_on_selector("#dKeep", "s => s.value") == "0"
    assert page.evaluate("() => api('/api/data').then(d => d.keep_days)") == 0
    page.click("#dFree")
    page.wait_for_selector("#dParts li[data-part='window']")
    names = page.eval_on_selector_all("#dParts li b", "bs => bs.map(b => b.textContent)")
    assert names[:4] == ["Chat history", "Files of chats without a folder", "Undo history", "Window profile"], names
    assert page.is_disabled("#dFreeGo")
    page.check("[data-free='window']")
    page.click("#dFreeGo")
    page.wait_for_selector(".dlg:has-text('Delete these?')")
    assert "cache" in page.inner_text(".dlg .asklist")
    page.click(".dlg [data-a='0']")                           # No: nothing goes
    assert cache.exists()
    page.click("#dFreeGo")
    page.click(".dlg [data-a='1']")
    page.wait_for_selector("#dRes.ok")
    assert not cache.exists() and keep.exists()
    assert page.errors == [], page.errors
