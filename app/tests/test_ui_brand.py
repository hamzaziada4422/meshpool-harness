"""The UI is Meshpool's own: no other company's name or brand colour in the interface files. Comments may name sources
the code reads from, and the Models and providers page names the sign-ins it finds on the computer (a tool, an
environment variable), and the chat import names the services whose export files it reads: those lines are the only
allowed mentions."""
import re
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
FILES = ["app.js", "shell.js", "composer.js", "pages.js", "settings.js", "projects.js", "company.js", "app.css", "shell.css", "index.html"]
NAME = re.compile(r"claude|anthropic", re.I)
# "ChatGPT or Claude": the chat import names the two services whose export files it reads (Settings, Import), so the
# user knows which file to choose; round 3 asked for the names (test_round3_020).
# The Claude Code sign-in rows (Settings, Account and models; the Agents page) say in plain text that they run Claude
# Code, as Anthropic's naming rule asks, and use the claude-agent id and the lgClaude/claudeSignin/CLAUDE_TERMS helpers.
# NOT_FOR_CHAT is the filter that keeps skills with that name out of a chat's menu: the name is never shown.
ALLOWED = re.compile(r"claude_code|const NOT_FOR_CHAT|kind === \"claude\"|ANTHROPIC_API_KEY|Claude Code is installed|ChatGPT or Claude|"
                     r"claude-agent|CLAUDE_TERMS|claudeSigninLine|claudeRow|lgClaude|Sign out of Claude Code|"
                     r"Anthropic's sign-in page|Claude Code (could not save|is signed in)|Update Claude Code first|"
                     r"=== \"claude\.ai\"|"
                     r"^\s*(//|/\*|\*)")


def test_no_other_brand_names_in_the_ui():
    bad = []
    for f in FILES:
        for n, line in enumerate((UI / f).read_text(encoding="utf-8").splitlines(), 1):
            if NAME.search(line) and not ALLOWED.search(line):
                bad.append(f"{f}:{n}: {line.strip()[:100]}")
    assert not bad, "\n".join(bad)


def test_the_other_brand_colour_and_fonts_are_gone():
    css = (UI / "brand" / "tokens.css").read_text() + (UI / "app.css").read_text() + (UI / "shell.css").read_text()
    assert "d37358" not in css.lower() and "anthropic sans" not in css.lower()


def test_the_shell_files_are_served_and_loaded_in_order():
    html = (UI / "index.html").read_text()
    order = [html.index(f"/ui/{f}") for f in ("shell.js", "composer.js", "pages.js", "app.js", "projects.js", "settings.js", "company.js")]
    assert order == sorted(order), "shell.js, composer.js and pages.js define what app.js boots with"
    assert "/ui/shell.css" in html
    assert html.index("/brand/tokens.css") < html.index("/ui/app.css")          # the one token file, before the rest
    server = (UI / "server.py").read_text()
    for f in ("shell\\.js", "composer\\.js", "pages\\.js", "shell\\.css"):
        assert f in server, f"server.py must serve {f}"
