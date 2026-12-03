"""ECC (Everything Claude Code, MIT) ships as defaults: a fresh data folder gets its skills and sub-agents, they load
through the existing loaders, the licence travels with them, and no hook comes along."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness import plugins as PL  # noqa: E402
from meshpool_harness import skills as SK  # noqa: E402
from meshpool_harness.agent import subagents as SA  # noqa: E402

DEFAULTS = Path(__file__).resolve().parent.parent / "defaults"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    SK._DEFAULTS_SEEN.clear()
    return tmp_path


def test_fresh_folder_gets_ecc_skills_and_they_load(home):
    rows = {r["id"]: r for r in SK.load_all()}
    ecc = {k: r for k, r in rows.items() if k.startswith("ecc-")}
    assert len(ecc) >= 15 and "ecc-tdd-workflow" in ecc and "ecc-security-review" in ecc
    for sid, r in ecc.items():
        assert r["name"] == sid and len(r["description"]) >= 40 and r["enabled"], sid
        assert (home / "skills" / sid / "SKILL.md").is_file()


def test_fresh_folder_gets_ecc_agents_once(home):
    defs = SA.definitions(home / "project")
    for name in ("planner", "code-reviewer", "security-reviewer", "tdd-guide"):
        d = defs[name]
        assert d["description"] and d["prompt"] and d["own"] and d["model"] is None, name
        assert (home / "agents" / f"ecc-{name}.md").is_file()
    assert defs["code-reviewer"]["tools"] == ["Read", "Grep", "Glob", "Bash"]
    (home / "agents" / "ecc-planner.md").unlink()               # a deleted default stays deleted
    assert "planner" not in SA.definitions(home / "project")


def test_ecc_is_a_builtin_plugin_that_switches_on_and_off(home):
    g = next(p for p in PL.catalog() if p["id"] == "ecc")
    assert g["license"] == "MIT" and g["enabled"] and len(g["skills"]) >= 15
    assert not PL.enable_builtin("ecc", False)["enabled"]
    assert PL.enable_builtin("ecc", True)["enabled"]


def test_licence_ships_and_no_hooks_are_bundled():
    lic = DEFAULTS / "licenses" / "ecc"
    assert "MIT License" in (lic / "LICENSE").read_text(encoding="utf-8")
    assert "4adeee6732a12d1540f49a4d50a38ce8c97f9a53" in (lic / "NOTICE.md").read_text(encoding="utf-8")
    assert not list(DEFAULTS.rglob("hooks.json")) and not list((DEFAULTS / "skills").glob("ecc-*/**/*.js"))
