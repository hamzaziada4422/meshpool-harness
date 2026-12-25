"""A small reading that drifted from the rest of the app: a rules file's paths/globs are read with the skills'
front-matter parser (a byte order mark or a NUL byte hid the scope, so a scoped rule applied to every file)."""
from __future__ import annotations

from meshpool_harness.agent import extras as X


def test_a_rules_file_with_a_byte_order_mark_keeps_its_scope(tmp_path):
    f = tmp_path / "ts.mdc"
    f.write_text("﻿---\nglobs: src/**/*.ts, lib/*.js\nalwaysApply: false\n---\nUse strict types.\n", encoding="utf-8")
    assert X.rule_globs(f) == ["src/**/*.ts", "lib/*.js"]


def test_a_yaml_list_of_paths_and_a_nul_byte(tmp_path):
    f = tmp_path / "api.md"
    f.write_text('---\npaths:\n  - "src/api/**/*.py"\n  - tests/*.py\n---\nKeep\x00 handlers thin.\n', encoding="utf-8")
    assert X.rule_globs(f) == ["src/api/**/*.py", "tests/*.py"]
    g = tmp_path / "all.md"
    g.write_text("---\nalwaysApply: true\nglobs: '*.py'\n---\nx\n", encoding="utf-8")
    assert X.rule_globs(g) == []
    h = tmp_path / "manual.mdc"
    h.write_text("---\nalwaysApply: false\n---\nx\n", encoding="utf-8")
    assert X.rule_globs(h) == ["(only when asked for)"]
