"""Consolidated audit M31 to M43 (UI and UX): what a first-time buyer sees. Source-level checks of the web UI plus the
doctor line. They start no browser; the live behaviour was driven with Playwright and axe against a mock-model app."""
import json
import re
from pathlib import Path

from meshpool_harness import doctor
from meshpool_harness.ui import workbench

UI = Path(workbench.__file__).parent


def _src(name):
    return (UI / name).read_text(encoding="utf-8")


def _strings(lang):
    return json.loads((UI / "strings" / f"{lang}.json").read_text(encoding="utf-8"))


def test_m31_starter_that_says_attach_does_not_send_without_a_file():
    app, comp = _src("app.js"), _src("composer.js")
    assert "function missingFile" in comp and "I attach" in comp
    send = app.split("async function sendNow", 1)[1][:900]
    assert "missingFile(text)" in send and send.index("missingFile(text)") < send.index("rememberSent(typed)")
    assert "fileHint(b.dataset.s)" in _src("home.js")    # the first-run starters; Home has no other preset buttons


def test_m31_every_starter_prompt_that_needs_a_file_is_caught():
    en = _strings("en")
    rx = re.compile(r"\b(I attach|I have attached|I've attached|attached (file|report|statements?))\b", re.I)
    for k in ("deck", "spread", "dcf", "summary"):
        assert rx.search(en[f"starter.{k}_prompt"]), k      # the guard matches the wording of all four starters


def test_m32_sample_card_asks_before_it_spends():
    home = _src("home.js")
    body = home.split('$("#fcSample", el).onclick', 1)[1].split('$("#fcOwn"', 1)[0]
    assert "await sendNow" in body                                   # sending exists ...
    assert body.index('id="fcGo"') < body.index("await sendNow")     # ... only behind the second button
    assert "spendCap()" in body and "sample.cap_" in body          # and the cap is stated, as Settings reads it
    assert "It starts right away" not in _strings("en")["composer.try_it_on_a_sample_desc"]


def test_m33_a_turn_without_the_asked_file_says_so():
    pv = _src("preview.js")
    assert "pvExpectNote(cur, foot, turn, paths)" in pv and "turn.no_excel" in pv and "turn.no_slide" in pv
    assert "cur.ask = String(ev.text" in _src("app.js")
    assert "scores" in _src("chat.js")                 # the route's score dict never reaches the receipt tooltip


def test_m34_billing_follows_the_host_and_never_mentions_a_key():
    src = _src("settings.js")
    assert "isMesh && cur.key_set" not in src
    assert "isMeshHost(baseHost())" in src               # billing follows the host, not the provider label
    body = src.split("function billingText", 1)[1].split("// What the key can still spend", 1)[0]
    en = json.loads(_src("strings/en.json"))
    said = [en[k] for k in ("signin.billing_other", "signin.billing_in", "signin.billing_out")]
    assert all(f"'{k}'" in body for k in ("signin.billing_other", "signin.billing_in", "signin.billing_out"))
    assert "!isMeshHost(host)" in body and "billed there" in said[0]
    assert "key" not in (body.split("{", 1)[1].replace("key.set", "") + " ".join(said)).lower()   # 0.0.47: sign-in only, no key wording


def test_m35_account_is_reloaded_after_sign_in():
    app, shell = _src("app.js"), _src("shell.js")
    assert "async function refreshAccount" in shell and "paintAccount()" in shell.split("async function refreshAccount", 1)[1][:80]
    assert "await refreshAccount()" in app.split("async function mpSignedIn", 1)[1][:120]
    onb = app.split("const ok = await mpSignIn(say, ", 1)[1].split("endOnboarding(", 1)[0]      # before the next step opens
    assert "refreshAccount()" in onb
    assert "await mpSignedIn()" in _src("settings.js")


def test_m36_approval_note_is_on_its_own_line_and_the_card_says_what_deny_does():
    app, css = _src("app.js"), _src("app.css")
    assert 'class="apnote"' in app and "approval.why" in app
    assert re.search(r"\.appr input\.apnote\{[^}]*width:100%", css)
    assert "Note for the agent (optional)" not in app


def test_m37_a_warning_check_line_opens_its_reason():
    chat = _src("chat.js")
    assert 'openChk = ev.warn || /not checked|to look at/i.test' in chat and '${openChk ? " open" : ""}' in chat


def test_m38_tablet_width_starts_with_the_sidebar_closed():
    shell = _src("shell.js")
    assert 'store("sidehidden") === null && innerWidth > 760 && innerWidth <= 900' in shell


def test_m39_first_plugins_view_is_a_short_curated_set():
    pages = _src("pages.js")
    # since 0.0.55 the first view is the first cards of three groups, in the order of mcp_apps.py, not a list of its own
    assert 'of(6, "Market data and research")' in pages and "plMoreAll" in pages
    assert "G.plgMoreAll" in pages


def test_m40_doctor_names_the_missing_key(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "machine", lambda root=".": [])          # the computer itself: test_doctor_machine.py
    monkeypatch.setattr(doctor, "_no_model_ready", lambda: True)
    monkeypatch.setattr(doctor, "check", lambda root=".": [])
    text, code = doctor.report(str(tmp_path))
    assert "No API key yet. Run meshpool setup." in text and "No problems found" not in text
    # hook and MCP problems are still reported next to it
    monkeypatch.setattr(doctor, "check", lambda root=".": [{"level": "error", "file": "hooks.json", "problem": "bad hook"}])
    text, code = doctor.report(str(tmp_path))
    assert "No API key yet" in text and "bad hook" in text and code == 1
    # with a key, the old sentence stays
    monkeypatch.setattr(doctor, "_no_model_ready", lambda: False)
    monkeypatch.setattr(doctor, "check", lambda root=".": [])
    assert doctor.report(str(tmp_path)) == ("No problems found in meshpool's settings, hooks, rules, MCP servers, skills or sub-agents.", 0)


def test_m41_permissions_page_has_no_path_git_or_dangerously():
    app = _src("app.js")
    page = app.split("const saved = defaultMode()", 1)[1].split("$$(\"[data-perm]\", b)", 1)[0]
    assert "Dangerously" not in page and "git cannot" not in page
    assert "chats_folder" not in page and "set.skip_every_chat" in page       # the words are in strings/en.json


def test_m42_resize_handles_live_inside_a_landmark():
    app = _src("app.js")
    assert 'wrap.setAttribute("role", "region")' in app and 'wrap.appendChild(h)' in app


def test_m43_dropped_reply_is_marked_and_can_be_retried():
    app = _src("app.js")
    assert "function markStopped" in app and "function retryLine" in app
    assert app.count("markStopped(cur)") >= 2
    assert "retry.report" not in app                     # 0.0.47: no "Report an issue" anywhere


def test_new_strings_exist_in_arabic_too():
    en, ar = _strings("en"), _strings("ar")
    keys = ["composer.need_file_report", "composer.need_file_statements", "composer.need_file_files", "composer.need_file_add",
            "settings.key_saved_heading", "settings.key_other_host", "settings.billed_by_provider", "approval.why",
            "approval.note_ph", "approval.note_label", "plugins.show_more", "turn.no_excel", "turn.no_slide", "sample.ready",
            "sample.cap_set", "sample.cap_none", "sample.go", "sample.not_now", "sample.label",
            "retry.stopped", "a11y.resize_region"]
    for k in keys:
        assert k in en and k in ar and ar[k] != en[k], k


def test_calm_ux_hides_machinery_for_chat_users_and_home_is_only_the_prompt_bar():
    """Hamza, 8 Dec: no review rounds, checker findings or tool names for non-technical users. Hamza, 10 Dec: no
    company-name box and no preset buttons on Home, only the prompt bar."""
    shell, css, comp = _src("shell.js"), _src("memory.css"), _src("composer.js")
    assert 'classList.toggle("calm", chatMode() && localStorage.getItem("mp_dev") !== "1")' in shell
    hidden = css.split("body.calm ", 1)[1].split("{", 1)[0]
    for sel in (".chkwrap", ".chk010", ".goalcheck", ".rev010", ".note.receipt"):
        assert sel in hidden, sel
    assert 'id="homeDrop"' not in comp and "bindDropZone" not in comp and "drop.prompt_company" not in comp
    assert "STARTERS.map" not in comp.split("function renderHero", 1)[1].split("\nfunction ", 1)[0]
    en, ar = _strings("en"), _strings("ar")
    for k in ("calm.retrying",):
        assert k in en and k in ar and ar[k] != en[k], k


def test_model_pill_shows_the_model_name_with_automatic_only_as_a_small_tag():
    comp = _src("composer.js")
    assert 'auto && mid && plainChat ? modelName(mid)' in comp                       # the label is the model, not the word "Recommended"
    assert 'class="rectag"' in comp and 'composer.auto_tag' in comp
    assert "composer.auto_tag" in _strings("en") and "composer.auto_tag" in _strings("ar")


def test_only_the_meshpool_agent_is_offered_and_old_picks_move_to_it():
    shell, comp, app = _src("shell.js"), _src("composer.js"), _src("app.js")
    body = shell.split("async function loadHarnesses", 1)[1].split("S.defaults = r.defaults", 1)[0]
    assert 'S.allHarnesses.filter(userAgent)' in body and 'store("harness_default", null)' in body
    assert 'S.draft.harness = "meshpool-auto"' in body and 'h.id === "meshpool-auto" ? "meshpool"' in body
    assert "...(devOn() ? [agent] : [])" in comp                          # no "Other agents" outside developer mode
    for text in (app, _src("settings.js"), json.dumps(_strings("en")), json.dumps(_strings("ar"))):
        assert "Pi, Hermes" not in text and "Hermes and Codex" not in text and "وHermes" not in text
