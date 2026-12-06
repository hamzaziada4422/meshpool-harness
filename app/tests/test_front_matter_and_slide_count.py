"""Two small readings that drifted from the rest of the app: a rules file's paths/globs are read with the skills'
front-matter parser (a byte order mark or a NUL byte hid the scope, so a scoped rule applied to every file), and a
deck's slides are counted from its slide list (sldId), not from the slideN.xml parts left in the zip."""
from __future__ import annotations

import time
import zipfile

from meshpool_harness.agent import core as K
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


def _deck(path, listed: int, parts: int):
    ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(listed))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ppt/presentation.xml", '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/'
                   '2006/main" xmlns:r="r"><p:sldIdLst>' + ids + "</p:sldIdLst></p:presentation>")
        for i in range(parts):
            z.writestr(f"ppt/slides/slide{i + 1}.xml", "<p:sld/>")


def test_slides_are_counted_from_the_slide_list(tmp_path):
    _deck(tmp_path / "deck.pptx", listed=3, parts=5)          # two removed slides left their parts behind
    with zipfile.ZipFile(tmp_path / "deck.pptx") as z:
        assert K._pptx_slide_count(z) == 3
    since = time.time() - 60
    note = K._slide_count_miss("Make deck.pptx, 4 to 6 slides on the market", tmp_path, since)
    assert "deck.pptx has 3 slides" in note
    _deck(tmp_path / "deck.pptx", listed=5, parts=3)          # slides whose parts are not named slideN.xml
    assert K._slide_count_miss("Make deck.pptx, 4 to 6 slides on the market", tmp_path, since) == ""
