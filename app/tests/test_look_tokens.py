"""The work log look in the app (docs/plan/look, item TOKENS): the approved colours in brand/tokens.css read on every
surface, the two dark blocks are the same, the fonts are here with their licences, and every icon has one meaning."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_unslop018 import DARK, LIGHT, UI, _css, _rgb, ratio

TOKENS = _css("brand/tokens.css")
SURFACES = ("--bg", "--side", "--mat", "--surface", "--raise", "--fill", "--hover", "--track", "--sel", "--pool-soft",
            "--add-bg", "--del-bg", "--warn-bg")


@pytest.mark.parametrize("name, theme", [("light", LIGHT), ("dark", DARK)])
def test_every_text_colour_reads_on_every_surface(name, theme):
    low = [(fg, bg, round(ratio(_rgb(theme[fg]), _rgb(theme[bg])), 2)) for bg in SURFACES
           for fg in ("--ink", "--ink-2", "--ink-3", "--pool-text", "--add", "--del", "--warn")
           if ratio(_rgb(theme[fg]), _rgb(theme[bg])) < 4.5]
    low += [("--pool-ink", bg) for bg in ("--pool", "--pool-hi", "--pool-lo") if ratio(_rgb(theme["--pool-ink"]), _rgb(theme[bg])) < 4.5]
    low += [("--bg on ink", ink) for ink in ("--ink", "--ink-2") if ratio(_rgb(theme["--bg"]), _rgb(theme[ink])) < 4.5]
    assert not low, (name, low)


@pytest.mark.parametrize("name, theme", [("light", LIGHT), ("dark", DARK)])
def test_control_edges_and_the_focus_ring_are_3_to_1(name, theme):
    low = [(edge, bg) for edge in ("--line-3", "--focus") for bg in SURFACES if ratio(_rgb(theme[edge]), _rgb(theme[bg])) < 3]
    assert not low, (name, low)


def test_dark_has_three_clear_depths():
    """Each level is lighter than the one below it, by a step the eye sees."""
    steps = [_rgb(DARK[k]) for k in ("--side", "--bg", "--raise")]
    assert sum(steps[0]) < sum(steps[1]) < sum(steps[2])
    assert ratio(steps[0], steps[1]) >= 1.1 and ratio(steps[1], steps[2]) >= 1.25


def test_both_dark_blocks_are_the_same():
    """Dark from the computer and dark from Settings are written twice (CSS cannot share them): never two versions."""
    a = re.search(r':root:not\(\[data-theme="light"\]\)\{(.*?)\}\}', TOKENS, re.S).group(1)
    b = re.search(r':root\[data-theme="dark"\]\{(.*?)\}', TOKENS, re.S).group(1)
    assert a.split() == b.split()


def test_every_variable_a_rule_reads_exists():
    """A name with no value draws nothing, or the browser's own colour."""
    src = "\n".join(p.read_text(encoding="utf-8") for p in [*UI.glob("*.js"), *UI.glob("*.css"), UI / "brand" / "tokens.css"])
    read = set(re.findall(r"var\((--[\w-]+)", src))
    known = set(re.findall(r"(--[\w-]+)\s*:", src)) | set(re.findall(r"""["'](--[\w-]+)["']""", src))
    assert not read - known


def test_the_fonts_are_here_with_their_licences_and_plex_sans_is_gone():
    fonts = UI / "brand" / "fonts"
    named = set(re.findall(r"/brand/fonts/([\w.-]+)", TOKENS))
    assert named == {p.name for p in fonts.glob("*.woff2")}                       # none missing, none left over
    assert set(re.findall(r"/brand/fonts/([\w.-]+)", (UI / "index.html").read_text())) <= named
    assert "http" not in TOKENS and not list(fonts.glob("ibm-plex-sans*"))
    notices = (UI.parents[2] / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for f in ("OFL-archivo.txt", "OFL-noto-kufi-arabic.txt", "OFL-ibm-plex.txt"):
        assert "SIL OPEN FONT LICENSE" in (fonts / f).read_text(encoding="utf-8") and f in notices, f
    assert not [p.name for p in UI.glob("*.js") if "Plex Sans" in p.read_text(encoding="utf-8")]


def test_every_icon_is_its_own_drawing_and_every_call_finds_one():
    """V14: projects, bundles and Office had the same drawing. Each name of the set has its own now, and a call for a
    name that is not there would print "undefined" on the screen."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = (UI / "icons.js").read_text(encoding="utf-8")
    out = subprocess.run([node, "-e", js + "\nconsole.log(JSON.stringify(ICON))"], capture_output=True, text=True, check=True).stdout
    icon = json.loads(out)
    own = re.findall(r"^  (\w+): I\(", js, re.M)
    assert len(own) == len({icon[k] for k in own}) and len(own) >= 72
    calls = {m for p in UI.glob("*.js") for m in re.findall(r"\bICON\.(\w+)", p.read_text(encoding="utf-8"))} - {"name"}
    # names given as text: the page buttons, the menus of pages and settings, the kinds of file, the theme buttons
    text = {n: (UI / n).read_text(encoding="utf-8") for n in ("pages.js", "shell.js", "settings.js", "company.js")}
    for m in re.findall(r'gBtn\("\w+", ([^,]+),', text["pages.js"]):
        calls |= set(re.findall(r'"(\w+)"', re.sub(r'=== "\w+"', "", m)))
    calls |= set(re.findall(r'"([\w]+)"\s*[,}]', re.search(r"const TYPE_IC = \{(.*?\})", text["pages.js"]).group(1)))
    calls |= set(re.findall(r'\["\w+", T\("[\w.]+"\), "(\w+)"', text["shell.js"] + text["settings.js"] + text["company.js"]))
    calls |= set(re.findall(r'\["(?:system|light|dark)", "([a-z]\w+)", "', text["settings.js"]))
    assert len(calls) > 60
    assert not calls - set(icon)
    assert not [k for k, v in icon.items() if not str(v).startswith("<svg")]
