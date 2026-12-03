"""The 0.0.21 CXO audit, items B2, B3, B6, B11, B12, S2 and C-copy-4:

 - B2: one malformed skill or markdown file (a macOS "._SKILL.md", a "__MACOSX" folder, a NUL byte, broken YAML)
   never breaks a chat; a skill that cannot be read is skipped and named in Settings, Skills.
 - B3: one key check for the model list, the connection test, onboarding and agent calls; a masked key gives the same
   words everywhere, and no value that HTTP cannot carry ever reaches a header.
 - B6 and C-copy-4: what a person reads never holds Python's own words; the technical text goes behind "Details".
 - B11: a GET to a route that only takes POST answers 405 with Allow: POST.
 - B12: GET /api/settings makes no network call.
 - S2: Settings, Connection says when the shell's MESHPOOL_API_KEY is used instead of the saved key.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
APPLE_DOUBLE = b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        \x00\x02\x00\x00\x00\x09\x00\x00\x00\x32"
MASKED = "sk-abc123••••••••"
PY_WORDS = ("codec", "ordinal", "Error", "Exception", "No module named", "#x0000", "Traceback")


@pytest.fixture(autouse=True)
def _restore_process_env(monkeypatch):
    """load_into_env writes the saved settings straight into os.environ (MESHPOOL_BASE_URL and the rest), and
    config.SHELL and config._INJECTED are module state. Put all of it back after each test, or an app started by a
    later test in the same process inherits the real endpoint instead of its own mock."""
    import os
    from meshpool_harness import config as C
    env, shell, injected = dict(os.environ), dict(C.SHELL), set(C._INJECTED)
    yield
    monkeypatch.undo()          # first: its undo would otherwise run last and put back a value load_into_env wrote
    os.environ.clear()
    os.environ.update(env)
    C.SHELL.clear()
    C.SHELL.update(shell)
    C._INJECTED.clear()
    C._INJECTED.update(injected)


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "mh"
    h.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(h))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(h / "meshpool.config"))
    for k in ("MESHPOOL_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "AZURE_OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    from meshpool_harness import skills as SK
    SK._ROWS.clear()
    SK._PROBLEMS.clear()
    monkeypatch.setattr(SK, "ensure_defaults", lambda: None)     # only the skills each test writes
    return h


def _skill(home: Path, name: str, text, extra: dict | None = None) -> Path:
    d = home / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    for rel, data in (extra or {}).items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(data)
    return d


# ---------------------------------------------------------------------------------------------------------- B2

def test_b2_apple_double_and_macosx_never_read_as_skills(home):
    from meshpool_harness import skills as SK
    _skill(home, "good", "---\nname: good\ndescription: A good skill.\n---\nDo it.\n", {"._SKILL.md": APPLE_DOUBLE,
                                                                                      "scripts/._run.py": APPLE_DOUBLE,
                                                                                      "scripts/run.py": b"print(1)\n"})
    mac = home / "skills" / "__MACOSX" / "good"
    mac.mkdir(parents=True)
    (mac / "SKILL.md").write_bytes(APPLE_DOUBLE)                 # __MACOSX/<name>/SKILL.md from a Finder zip
    rows = SK.load_all()
    assert [s["id"] for s in rows] == ["good"]
    assert rows[0]["files"] == ["scripts/run.py"]                # no ._x listed for the agent to read
    assert SK.problems() == []
    assert "good" in SK.catalog_text("anything")


def test_b2_a_broken_skill_is_skipped_and_named(home):
    from meshpool_harness import skills as SK
    _skill(home, "good", "---\nname: good\ndescription: A good skill.\n---\nDo it.\n")
    _skill(home, "broken", "---\nname: [broken\n  : : bad\n---\nbody\n")   # no YAML, no description line either
    _skill(home, "nul", b"---\nname: nul\x00\ndescription: Has a NUL byte.\n---\nbody\n")
    rows = {s["id"]: s for s in SK.load_all()}
    assert set(rows) == {"good", "nul"}                          # the NUL is stripped, the skill reads fine
    assert rows["nul"]["description"] == "Has a NUL byte."
    pb = SK.problems()
    assert [p["name"] for p in pb] == ["broken"]
    assert "front matter is not valid" in pb[0]["reason"]
    assert not any(w in pb[0]["reason"] for w in PY_WORDS)        # the parser's words go to detail only
    assert pb[0]["detail"]
    v = SK.view()
    assert [p["name"] for p in v["problems"]] == ["broken"] and {s["id"] for s in v["skills"]} == {"good", "nul"}
    (home / "skills" / "broken" / "SKILL.md").write_text("---\nname: broken\ndescription: Fixed.\n---\nbody\n")
    assert {s["id"] for s in SK.load_all()} == {"good", "nul", "broken"} and SK.problems() == []


def test_b2_parse_never_raises_on_nul_or_bad_yaml():
    from meshpool_harness import skills as SK
    meta, body = SK.parse("---\nname: x\x00\ndescription: \"quoted: value\"\n---\nbody")
    assert meta["description"] == "quoted: value" and body == "body"
    SK.parse(APPLE_DOUBLE.decode("utf-8", "replace"))
    SK.parse("---\n\x00: [\n---\n")
    assert SK._front_list("---\npaths: [a, b]\x00\n---\n", "paths") == ["a", "b"]


def test_b2_uploads_and_mirrors_leave_out_mac_metadata(home, tmp_path):
    import io
    import zipfile
    from meshpool_harness import skills as SK
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("pack/SKILL.md", "---\nname: pack\ndescription: From a zip.\n---\nx\n")
        z.writestr("pack/._SKILL.md", APPLE_DOUBLE)
        z.writestr("__MACOSX/pack/._SKILL.md", APPLE_DOUBLE)
    got = SK.add_files([("pack.zip", buf.getvalue()), ("._SKILL.md", APPLE_DOUBLE)])
    assert [s["id"] for s in got] == ["pack"]
    assert not (home / "skills" / "pack" / "._SKILL.md").exists()
    (home / "skills" / "pack" / "._notes.md").write_bytes(APPLE_DOUBLE)
    dst = tmp_path / "hermes-skills"
    SK.sync_to(dst)
    assert (dst / "pack" / "SKILL.md").is_file() and not (dst / "pack" / "._notes.md").exists()


def test_b2_agents_commands_and_rules_skip_bad_files(home, tmp_path):
    from meshpool_harness.agent import extras as EX
    from meshpool_harness.agent import subagents as SA
    (home / "agents").mkdir()
    (home / "agents" / "._helper.md").write_bytes(APPLE_DOUBLE + b"---\nname: \x00\n---\n")
    (home / "agents" / "helper.md").write_text("---\nname: helper\ndescription: Helps.\n---\nYou help.\n")
    defs = SA.definitions(tmp_path)                                   # the shipped ECC agents come along; ._helper.md does not
    assert "helper" in defs and all(d["path"].split("/")[-1].startswith("ecc-") for n, d in defs.items() if n != "helper")
    (home / "commands").mkdir()
    (home / "commands" / "._review.md").write_bytes(APPLE_DOUBLE)
    (home / "commands" / "ship.md").write_text("Ship it.")
    assert set(EX.commands(tmp_path)) == {"ship"}
    proj = tmp_path / "proj"
    rules = proj / ".claude" / "rules"
    rules.mkdir(parents=True)
    (proj / ".git").mkdir()
    (rules / "._style.md").write_bytes(APPLE_DOUBLE)
    (rules / "style.md").write_bytes(b"---\npaths: src/**\x00\n---\nUse tabs.\n")
    mac = rules / "__MACOSX"
    mac.mkdir()
    (mac / "x.md").write_bytes(APPLE_DOUBLE)
    assert [f.name for f in EX._rule_files(rules)] == ["style.md"]
    assert EX.rule_globs(rules / "style.md") == ["src/**"]
    EX.instruction_text(proj)                                    # reads every rules file: never raises


def test_b2_model_profiles_skip_apple_double(tmp_path, monkeypatch):
    from meshpool_harness import profiles as P
    d = tmp_path / "profiles"
    d.mkdir()
    for f in P.DIR.glob("*.yaml"):
        (d / f.name).write_bytes(f.read_bytes())
    (d / "._deepseek.yaml").write_bytes(APPLE_DOUBLE)            # a tar of the app made on a Mac
    (d / "broken.yaml").write_text("match: [\n")
    monkeypatch.setattr(P, "DIR", d)
    allp = P.load_all()
    assert "._deepseek" not in allp and "broken" not in allp and "deepseek" in allp
    assert P.for_model("deepseek-v4.1-flash")


def test_b2_skills_notice_in_settings_and_plugins():
    app, pages, shell = ((UI / n).read_text(encoding="utf-8") for n in ("app.js", "pages.js", "shell.js"))
    assert "could not be read: ${pb.map(p => p.name)" in app and 'id="skBad"' in app
    assert "skillProblemsHtml(G.plg.problems)" in pages
    assert "S.skillProblems = r.problems" in shell


def test_b2_api_skills_serves_problems(home):
    from meshpool_harness import skills as SK
    _skill(home, "broken", "---\nname: [x\n---\nbody\n")
    st, body = _get("/api/skills")
    assert st == 200 and [p["name"] for p in body["problems"]] == ["broken"]
    SK._PROBLEMS.clear()


# ---------------------------------------------------------------------------------------------- B3 and C-copy-4

def test_b3_model_list_says_the_key_looks_masked(home, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.ui import workbench as WB
    monkeypatch.setenv("MESHPOOL_API_KEY", MASKED)
    monkeypatch.setitem(WB._MODELS, "key", "")
    called = []
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", lambda *a, **k: called.append(a))
    out = WB.models(refresh=True)
    errs = [out["error"]] + [g.get("error", "") or g.get("note", "") for g in out["groups"]]
    text = " ".join(e for e in errs if e)
    assert "looks masked" in text and "MESHPOOL_API_KEY" in text
    assert not any(w in text for w in ("codec", "ordinal", "latin-1"))
    assert called == []                                          # nothing was sent with that key
    assert PV.key_problem(MASKED) in text


def test_b3_one_key_check_everywhere(home, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.ui import server as SV
    monkeypatch.setenv("MESHPOOL_API_KEY", MASKED)
    want = PV.key_problem(MASKED)
    assert want.startswith("The API key in MESHPOOL_API_KEY")
    assert SV.test_connection()["detail"] == want                # Settings, Test connection
    r = SV.onboard({"key": "sk-abc … def", "provider": "meshpool"})   # first run: a pasted masked key
    assert not r["ok"] and "looks masked" in r["detail"]
    for bad in ("sk-abc••", "sk-abc…", "sk-abc def"):
        assert PV.key_problem(bad)
    assert PV.key_problem("sk-abcdef0123456789") == ""


def test_b3_no_header_ever_carries_a_masked_key(monkeypatch):
    from meshpool_harness.core import http as H
    from meshpool_harness.core import endpoint as EP
    monkeypatch.setenv("MESHPOOL_API_KEY", MASKED)
    with pytest.raises(H.HeaderError) as e:
        H.check_headers({"Authorization": "Bearer " + MASKED})
    assert "looks masked" in str(e.value)
    req = urllib.request.Request("http://127.0.0.1:9/v1/models", headers={"Authorization": "Bearer " + MASKED})
    with pytest.raises(H.HeaderError):
        EP.urlopen(req, timeout=1)                               # refused before a connection is tried
    with pytest.raises(H.HeaderError):
        H.check_headers({"x-api-key": "sk ···"})     # latin-1, but a key never has these
    H.check_headers({"Authorization": "Bearer sk-abcdef0123456789", "Anthropic-Version": "2023-06-01",
                     "User-Agent": "Meshpool"})


def test_copy4_friendly_error_never_shows_python_words():
    from meshpool_harness import errors as E
    cases = [ModuleNotFoundError("No module named 'engines'"), ImportError("cannot import name 'x'"),
             UnicodeEncodeError("latin-1", "sk-•", 3, 4, "ordinal not in range(256)"), KeyError("turns"),
             RuntimeError("boom"), "'latin-1' codec can't encode characters in position 15-31: ordinal not in range(256)",
             'unacceptable character #x0000: special characters are not allowed in "<unicode string>", position 0']
    try:
        import yaml
        try:
            yaml.safe_load("a: [")
        except yaml.YAMLError as y:
            cases.append(y)
    except ImportError:
        pass
    for c in cases:
        msg, detail = E.friendly_error(c)
        assert msg and not any(w in msg for w in PY_WORDS), (c, msg)
        assert detail, c
    assert E.friendly_error(ModuleNotFoundError("No module named 'engines'")) == (
        "This feature is missing from this install. Reinstall meshpool.", "ModuleNotFoundError: No module named 'engines'")
    assert E.friendly_error("The AI service is busy. Try again.") == ("The AI service is busy. Try again.", "")
    from meshpool_harness.core import errtext as ET
    plain, raw = ET.outside('unacceptable character #x0000: special characters are not allowed')
    assert plain == E.BAD_FILE and "#x0000" in raw


# ---------------------------------------------------------------------------------------------------------- B6

def _serve():
    from meshpool_harness.ui import server as SV
    httpd = SV._Server(("127.0.0.1", 0), SV.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _get(path: str, method: str = "GET"):
    from meshpool_harness.ui import server as SV
    httpd = _serve()
    port = httpd.server_address[1]
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     headers={"X-Meshpool-Token": SV.TOKEN, "Host": f"127.0.0.1:{port}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raw = e.read()
            body = json.loads(raw) if raw else {}
            body["_allow"] = e.headers.get("Allow")
            return e.code, body
    finally:
        httpd.shutdown()


def test_b6_company_page_missing_module_reads_plainly(home, monkeypatch):
    from meshpool_harness.ui import company_api as CO

    def missing(*a, **k):
        raise ModuleNotFoundError("No module named 'engines'")
    monkeypatch.setattr(CO, "handle", missing)
    st, body = _get("/api/company")
    assert st == 500
    assert body["error"] == "This feature is missing from this install. Reinstall meshpool."
    assert body["detail"] == "ModuleNotFoundError: No module named 'engines'"      # whole, closing quote kept
    js = (UI / "company.js").read_text(encoding="utf-8")
    assert '<div class="res bad">${errHtml(e)}</div>' in js
    app = (UI / "app.js").read_text(encoding="utf-8")
    assert "er.detail = j.detail" in app and "<summary>Details</summary>" in app


# --------------------------------------------------------------------------------------------------------- B11

@pytest.mark.parametrize("path", ["/api/onboard", "/api/permissions", "/api/update/status", "/api/update/settings",
                                  "/api/firstrun/samples", "/api/summaries/catchup", "/api/receipt/feedback",
                                  "/api/agent/abc123/send"])
def test_b11_get_on_a_post_route_is_405(home, path):
    st, body = _get(path)
    assert st == 405, (path, st, body)
    assert body["_allow"] == "POST"


def test_b11_real_404s_stay_404(home):
    for path in ("/api/no-such-thing", "/api/agent/does-not-exist", "/api/firstrun", "/api/summaries"):
        st, body = _get(path)
        assert st == 404, (path, st, body)


def test_b11_routes_are_read_from_the_code():
    from meshpool_harness.ui import server as SV
    exact, pats = SV.post_routes()
    assert {"/api/onboard", "/api/permissions", "/api/update/status", "/api/update/settings"} <= exact
    assert SV.post_only("/api/agent/x1/stop") and not SV.post_only("/api/agent/x1")


# --------------------------------------------------------------------------------------------------------- B12

def test_b12_settings_make_no_network_call(home, monkeypatch):
    from meshpool_harness.core import context as CX
    from meshpool_harness.ui import server as SV
    calls = []

    def slow(*a, **k):
        calls.append(a)
        time.sleep(2)
        raise OSError("no network in this test")
    monkeypatch.setattr(CX, "_http_json", slow)
    monkeypatch.setattr(CX, "probe", lambda *a, **k: calls.append(a) or 0)
    CX._LISTS.clear()
    CX._PROBED.clear()
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-abcdef0123456789")
    monkeypatch.delenv("MESHPOOL_CONTEXT_WINDOW", raising=False)
    t = time.time()
    out = SV.get_settings()
    took = time.time() - t
    assert calls == [] and took < 1.5, (calls, took)
    assert any(r["name"] == "Context window" for r in out["system"])


# ---------------------------------------------------------------------------------------------------------- S2

def test_s2_settings_say_the_shell_key_is_used(home, monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness import provider_setup as PS
    C.write({"MESHPOOL_API_KEY": "sk-saved0123456789"})
    C._INJECTED.discard("MESHPOOL_API_KEY")
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-shell0123456789")   # as a login shell exports it
    C.load_into_env(override=True)                                # what the app does at start (the shell's is kept)
    cur = PS.current()
    assert cur["key_env"] == "MESHPOOL_API_KEY" and cur["key_overrides_saved"] is True
    C.SHELL.pop("MESHPOOL_API_KEY", None)                         # no key in the shell: the saved one, no note
    cur = PS.current()
    assert cur["key_env"] == "" and cur["key_overrides_saved"] is False
    js = (UI / "settings2.js").read_text(encoding="utf-8")
    assert "Using the key from your shell environment (${esc(cur.key_env)})." in js
