"""Copy rules from the 0.0.21 audit, checked on every string people or agents read.

C-copy-3: no em dash (U+2014) in a UI string or in a message the server sends to the page or to an agent ("— Closed
when meshpool restarted." on an approval card). A period or a colon is used instead.
C-copy-5: one style for a path through settings: "Settings, Permissions" (commas), not "Settings → Permissions" beside
"Settings > Capabilities > Browser".

Only strings are read: code comments and docstrings may say anything, and third-party files (ui/vendor) are left out.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from test_unslop018 import js_strings

PKG = Path(__file__).resolve().parents[1] / "meshpool_harness"
EM = "—"

# Strings that hold an em dash as data, not as punctuation: regular expressions and character tables that find or
# replace dashes in text the user gave (a table cell that is only a dash, an RTF \emdash, a hyphen look-alike).
EM_DATA = {
    ("agent/lookreview.py", r";\s|:\s|,\s|\s[-–—]\s|\s\(|\s(?:so|because|which|but)\s"),
    ("agent/office_mcp_server.py", r"^[-+(]?\s*[$€£¥]?\s*[\d.,]+\s*(%|x|bn|m|k|mm|b)?\)?$|^(n/?a|nm|-|—)$"),
    ("agent/office_mcp_server.py", EM),
    ("agent/tui_render.py", EM),
    ("core/applypatch.py", "‐‑‒–—―−"),
    ("numnorm.py", "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u058a\ufe58\ufe63\uff0d\u2796"),  # dashes a scanned
    ("numnorm.py", "-\u2212\u2012\u2013\u2014\ufe63\uff0d"),                                 # page prints for nil or minus
    ("docread.py", EM),
    ("replytext.py", EM),                    # the reply rewriter looks for em dashes to remove them (phase 2)
    ("ui/agent_api.py", EM),                 # ... and the session checks a reply for one before calling it
}

# A path through settings written with arrows or ">" (System Settings on a Mac counts too).
ARROW_PATH = re.compile(r"\b(?:Settings|Preferences)\s*(?:→|>|›|»)\s*[A-Z]")


def _ui_files(suffix: str):
    return [p for p in sorted(PKG.rglob(f"*{suffix}")) if "vendor" not in p.parts and "__pycache__" not in p.parts]


def _js_texts():
    for p in _ui_files(".js"):
        for s in js_strings(p.read_text(encoding="utf-8")):
            yield p.relative_to(PKG).as_posix(), s.replace("\\u2014", EM)
    for p in sorted((PKG / "ui" / "strings").glob("*.json")):       # the texts T() shows, in every language
        for s in json.loads(p.read_text(encoding="utf-8")).values():
            yield p.relative_to(PKG).as_posix(), str(s)


def _html_texts():
    for p in _ui_files(".html"):
        yield p.relative_to(PKG).as_posix(), re.sub(r"<!--.*?-->", "", p.read_text(encoding="utf-8"), flags=re.S)


def _py_texts():
    """Every string constant in the package's Python code except docstrings (the server's messages, the agents'
    notes and prompts), with its file."""
    for p in sorted(PKG.rglob("*.py")):
        if "vendor" in p.parts:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        docs = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    docs.add(id(first.value))
        rel = p.relative_to(PKG).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                yield rel, node.value


def test_no_em_dash_in_ui_strings_or_server_messages():
    bad = [f"{f}: {s[:100]!r}" for f, s in (*_js_texts(), *_html_texts()) if EM in s or "&mdash;" in s]
    bad += [f"{f}: {s[:100]!r}" for f, s in _py_texts() if EM in s and (f, s) not in EM_DATA]
    assert not bad, bad[:20]


def test_the_em_dash_check_sees_the_approval_note_and_a_server_message():
    """The check reads template literals and f-strings, where the two cases in the audit were."""
    assert EM in "".join(js_strings('x = `<div class="note">— ${a ? "Closed when meshpool restarted." : b}</div>`'))
    tree = ast.parse('m = f"Plan: step {n} of {k} — {what}."')
    assert any(isinstance(c, ast.Constant) and EM in str(c.value) for c in ast.walk(tree))
    from meshpool_harness.agent import planning
    line = planning.reminder([{"content": "read the file", "status": "completed"},
                              {"content": "fix the parser", "status": "in_progress"}])
    assert line.startswith("Plan: step 2 of 2: fix the parser.") and EM not in line


def test_settings_paths_use_commas():
    bad = [f"{f}: {s[:100]!r}" for f, s in (*_js_texts(), *_html_texts(), *_py_texts()) if ARROW_PATH.search(s)]
    assert not bad, bad[:20]
    assert any("any time in Settings, Permissions." in s for f, s in _js_texts() if f == "ui/strings/en.json")
    from meshpool_harness import browser_use as BU
    assert "Settings, Capabilities, Browser" in BU.attach_hint("http://127.0.0.1:9222")


def test_hermes_skill_messages_carry_no_em_dash_after_our_patch():
    """C-copy-3: Hermes's own skill_manage messages ("Description is 237 chars — new skills must ...") reached the
    agent and the user. The patch the build applies to the pinned Hermes rewrites them without the dash."""
    patch = (Path(__file__).resolve().parents[2] / "packaging" / "hermes-acp-server.patch").read_text(encoding="utf-8")
    sec = patch.split("diff --git a/tools/skill_manager_tool.py", 1)[1].split("\ndiff --git ", 1)[0]
    added = [ln for ln in sec.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    assert any("chars. New skills must fit the" in ln for ln in added)
    assert any("Create, update, or delete skills: your procedural memory" in ln for ln in added)
    assert not [ln for ln in added if "—" in ln]
