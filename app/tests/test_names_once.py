"""No name is defined twice in one place. Two branches that each add `_words` to the same file merge without a conflict,
and the second definition silently replaces the first: that took the preview away from every deck, document and PDF
(UXPREVIEW with G8). ruff's F811 does not see it, because the first definition is used in between."""
from __future__ import annotations

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
DEF = re.compile(r"^([ \t]*(?:async def|def|class)[ \t]+\w+)", re.M)


def _twice(body: list, where: str) -> list[str]:
    seen, out = {}, []
    for n in body:
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if n.name in seen and not n.decorator_list:                 # @x.setter and @overload repeat a name on purpose
            out.append(f"{where}: {n.name} on lines {seen[n.name]} and {n.lineno}")
        seen[n.name] = n.lineno
        if isinstance(n, ast.ClassDef):
            out += _twice(n.body, f"{where} {n.name}")
    return out


def test_two_functions_with_one_name_are_found():
    assert _twice(ast.parse("def _w(a): ...\ndef m(): return _w(1)\ndef _w(a, b): ...").body, "x.py") == ["x.py: _w on lines 1 and 3"]
    assert _twice(ast.parse("class A:\n @property\n def a(self): ...\n @a.setter\n def a(self, v): ...").body, "x.py") == []


def test_no_python_file_defines_a_name_twice():
    files = [f for d in ("meshpool_harness", "engines") for f in sorted((APP / d).rglob("*.py"))]
    assert len(files) > 100
    out = []
    for f in files:
        src = f.read_text(encoding="utf-8")
        names = DEF.findall(src)
        if len(set(names)) < len(names):                            # only these need the slower parse
            out += _twice(ast.parse(src).body, str(f.relative_to(APP)))
    assert out == []


def test_no_two_scripts_of_the_page_define_the_same_name():
    """The page's scripts share one set of names, so a function in one file can replace another file's."""
    seen, out = {}, []
    for f in sorted((APP / "meshpool_harness" / "ui").glob("*.js")):
        for name in re.findall(r"^(?:async )?(?:function\*? |const |let |var |class )([\w$]+)", f.read_text(encoding="utf-8"), re.M):
            if name in seen:
                out.append(f"{name} in {seen[name]} and {f.name}")
            seen[name] = f.name
    assert len(seen) > 500 and out == []
