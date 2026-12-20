"""UI audit, Dec 2026: GitHub refusals in plain words, no pip command for desk staff, the first-run screen holds Tab,
skill names read as titles, and the Arabic strings cover the sidebar and the home screen."""
import json
from pathlib import Path

from meshpool_harness.ui import account_api, workbench

UI = Path(workbench.__file__).parent


def test_github_refusals_never_show_githubs_json():
    body = json.dumps({"message": "This GitHub API path is not available", "documentation_url": "https://docs.github.com"})
    for code in (401, 403, 404, 500):
        msg = workbench._gh_plain(code, body)
        assert "{" not in msg and "documentation_url" not in msg and "GitHub said" not in msg, msg
    assert "Try again in a few minutes" in workbench._gh_plain(403, json.dumps({"message": "API rate limit exceeded"}))
    # a 422 keeps GitHub's own reason, which is a plain sentence ("A pull request already exists")
    assert "A pull request already exists" in workbench._gh_plain(422, json.dumps({"message": "A pull request already exists"}))


def test_browser_use_missing_names_no_command(monkeypatch):
    import importlib.util
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a, **k: None)
    why = account_api.unavailable_reason("browser")
    assert why and "pip" not in why and "run:" not in why


def test_first_run_screen_is_a_dialog_for_tab():
    js = (UI / "shell.js").read_text(encoding="utf-8")
    assert 'querySelectorAll("body > .scrim, body > .onb")' in js


def test_skill_folder_names_read_as_titles():
    js = (UI / "pages.js").read_text(encoding="utf-8")
    assert "<b>${esc(skillTitle(s.name))}</b>" in js          # the skill row on the Plugins page (0.0.43 layout)


def test_arabic_covers_sidebar_home_and_starters():
    en = json.loads((UI / "strings" / "en.json").read_text(encoding="utf-8"))
    ar = json.loads((UI / "strings" / "ar.json").read_text(encoding="utf-8"))
    keys = [k for k in en if k.startswith(("shell.", "starter."))]
    assert len(keys) >= 20
    for k in keys:
        assert ar.get(k) and ar[k] != en[k], k
    assert "—" not in "".join(en[k] for k in keys)
