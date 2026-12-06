"""The think-cell boundary is stated wherever meshpool is handed over: README, THIRD_PARTY_NOTICES, the Windows
installer's first page and the installed app (which also carries the Apache-2.0 LICENSE)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _t(p):
    return (ROOT / p).read_text(encoding="utf-8")


def test_readme_and_notices_say_the_slide_library_is_not_apache():
    for p in ("README.md", "THIRD_PARTY_NOTICES.md"):
        t = _t(p)
        assert "app/engines/forge/data/slide-library" in t and "think-cell" in t and "not covered" in t, p


def test_windows_installer_welcome_states_the_boundary():
    m = re.search(r'MUI_WELCOMEPAGE_TEXT "([^"]*)"', _t("packaging/nsis/installer.nsi"))
    assert m and "Apache 2.0" in m.group(1) and "think-cell" in m.group(1) and "outside meshpool" in m.group(1)


def test_installed_app_carries_the_licence_and_the_notices():
    b = _t("packaging/build_all.py")
    assert 'ROOT / "LICENSE", dst / "LICENSE"' in b and 'ROOT / "THIRD_PARTY_NOTICES.md"' in b
