"""A whole file written with a part left out ("... existing rows ...", "[rest of the document unchanged]") is never taken
for the file and never put together by guessing: the file stays byte for byte as it was and the answer says how to go on.
No word of the remark is read, so the languages below are the same case."""
from __future__ import annotations

import pytest

from meshpool_harness.core.tools import ToolError, Workspace

CSS = """body {
  margin: 0;
  font-family: Arial;
}

.btn {
  background: blue;
  color: white;
  padding: 8px;
}

.card {
  border: 1px solid #ccc;
  color: black;
}

.footer { color: white; }
"""
JSX = """import React from "react";

export function Header({ title }) {
  return <h1>{title}</h1>;
}

export function List({ items }) {
  const [open, setOpen] = React.useState(false);
  return (
    <ul>
      {items.map((i) => <li key={i}>{i}</li>)}
    </ul>
  );
}

export function Footer() {
  return <footer>Cairo</footer>;
}
"""
PY = "import os\n\nTAX = 0.14\n\ndef net(p):\n    return p\n\ndef gross(p):\n    tax = p * TAX\n    return p + tax\n\ndef main():\n    print(gross(10))\n"
MD = "# Offer\n\nWe are glad to offer you our service.\n\nThe price is 100 EGP per month.\n\nIt starts on 1 March.\n\nYou can cancel.\n\nRegards, Sara\n"
AR = "# عرض\n\nيسعدنا تقديم خدماتنا لكم.\n\nالسعر ١٠٠ جنيه في الشهر.\n\nيبدأ العمل في أول مارس.\n\nيمكنكم الإلغاء.\n\nمع التحية، سارة\n"
CSV = "name,price\nTea,20\nCoffee,30\nJuice,40\nWater,10\n"
HTML = ("<html>\n<head>\n  <title>Cafe</title>\n</head>\n<body>\n  <h1>Cafe Nile</h1>\n  <table>\n    <tr><td>Tea</td><td>20</td></tr>\n"
        "    <tr><td>Coffee</td><td>30</td></tr>\n    <tr><td>Water</td><td>10</td></tr>\n  </table>\n  <footer>Cairo</footer>\n</body>\n</html>\n")
FILES = {  # name: (text, remarks a model writes, [(old, new)])
    "a.css": (CSS, ["/* ... existing styles ... */", "/* rest unchanged */", "/* ... */"],
              [("blue", "green"), ("8px", "10px"), ("1px solid #ccc", "2px solid #000"), ("{ color: white; }", "{ color: gray; }"), ("margin: 0", "margin: 9px")]),
    "a.jsx": (JSX, ["// ... existing code ...", "// rest of the file stays the same", "{/* ... */}"],
              [("useState(false)", "useState(true)"), ("Cairo", "Giza"), ("<h1>{title}", "<h2>{title}")]),
    "a.py": (PY, ["# ... existing code ...", "# ... (unchanged)", "# ..."],
             [("0.14", "0.15"), ("return p + tax", "return round(p + tax)"), ("gross(10)", "gross(20)"), ("return p\n", "return float(p)\n")]),
    "a.md": (MD, ["[rest of the document unchanged]", "... (rest of the document stays the same)", "[...]"],
             [("100", "120"), ("1 March", "15 April"), ("glad", "happy"), ("Sara", "Omar"), ("You can cancel.", "You can cancel with 30 days notice.")]),
    "ar.md": (AR, ["[باقي المستند كما هو]", "... باقي النص بدون تغيير ...", "(الباقي زي ما هو)"],
              [("١٠٠", "١٢٠"), ("مارس", "أبريل"), ("سارة", "عمر"), ("يمكنكم الإلغاء.", "يمكنكم الإلغاء بإخطار شهر.")]),
    "a.csv": (CSV, ["... existing rows ...", "... (rest unchanged)", "...", "[الصفوف السابقة]"], [("20", "25"), ("Juice,40", "Juice,45"), ("Water,10", "Water,12")]),
    "a.html": (HTML, ["<!-- ... existing rows ... -->", "<!-- rest of the page unchanged -->", "<!-- باقي الصفحة كما هو -->"],
               [(">20<", ">25<"), ("Cairo", "Giza"), ("<title>Cafe<", "<title>Cafe Nile<")]),
}


def rewrites():
    """What a model writes for one small change: the changed line with some lines around it, the rest left out above,
    below or both."""
    for name, (was, marks, edits) in FILES.items():
        for a, b in edits:
            rows = was.replace(a, b, 1).rstrip("\n").split("\n")
            k = next(i for i, x in enumerate(rows) if b.strip() in x)
            for near in (0, 1, 3):
                lo, hi = max(0, k - near), min(len(rows), k + near + 1)
                for mark in marks:
                    yield name, was, rows[:hi] + ([mark] if hi < len(rows) else []), mark
                    yield name, was, ([mark] if lo else []) + rows[lo:], mark
                    yield name, was, ([mark] if lo else []) + rows[lo:hi] + ([mark] if hi < len(rows) else []), mark


def by_write(ws, name, new):
    ws.read_file(name)
    return ws.write_file(name, new)


def by_patch(ws, name, new):
    return ws.apply_patch(f"*** Begin Patch\n*** Add File: {name}\n" + "".join(f"+{x}\n" for x in new.rstrip("\n").split("\n")) + "*** End Patch")


@pytest.mark.parametrize("how", [by_write, by_patch], ids=["write_file", "apply_patch"])
def test_a_text_with_a_part_left_out_is_not_taken_for_the_file(tmp_path, how):
    """With three dots the file is left alone whenever a line would go; without them, when a run of five lines or more is missing at that place. Else the
    answer names the lines that are gone."""
    ws, kept, n = Workspace(str(tmp_path), str(tmp_path / "out")), 0, 0
    for name, was, rows, mark in rewrites():
        lost = len({x.strip() for x in was.split("\n") if x.strip()} - {x.strip() for x in rows}) - 1
        if mark not in rows or lost < 1:
            continue
        (tmp_path / name).write_text(was, encoding="utf-8")
        n += 1
        try:
            said = how(ws, name, "\n".join(rows) + "\n")
        except ToolError as e:
            assert "Nothing was written" in str(e) and (tmp_path / name).read_text(encoding="utf-8") == was
            kept += 1
            continue
        assert "..." not in mark and lost < 8, (name, mark, lost, rows, said)
        assert lost < 3 or "no longer in the file" in said, (name, mark, lost, said)
    assert n > 200 and kept > 0.8 * n, (n, kept)


README = "# Tool\n\nOld intro.\n\n## Use\n\nRun it.\n\n## License\n\nMIT\n"


@pytest.mark.parametrize("name, was, new", [
    ("a.md", README, README + "\n## Notes\n\n[...]\n"),                                                       # nothing goes
    ("a.js", "f(a);\ng(b);\n", "const next = {\n  ...rest,\n  a,\n};\ng(b);\n"),
    ("a.md", README, "# Tool\n\nExisting customers get 10% off.\n\n## Existing systems\n\n- Other costs: 5\n\nThe rest is history.\n"),
    ("ar.md", AR, "# عرض جديد\n\nالسعر الحالي ٢٠٠ جنيه.\n\nالنظام الموجود بطيء.\n"),
    ("a.md", "one ...\n[...]\ntwo\nthree\nfour\n", "one ...\n[...]\ntwo\n"),                                  # the file had that line
    ("a.py", PY, PY.replace("def gross(p):\n    tax = p * TAX\n    return p + tax\n", "# with the tax on top\ndef gross(p):\n    return p * (1 + TAX)\n")),
], ids=["added", "spread", "words", "arabic", "in-the-file", "comment"])
def test_an_ordinary_rewrite_is_written_as_asked(tmp_path, name, was, new):
    (tmp_path / name).write_text(was, encoding="utf-8")
    by_write(Workspace(str(tmp_path), str(tmp_path / "out")), name, new)
    assert (tmp_path / name).read_text(encoding="utf-8") == new


@pytest.mark.parametrize("how", [by_write, by_patch], ids=["write_file", "apply_patch"])
def test_many_lines_gone_without_a_word_are_named(tmp_path, how):
    (tmp_path / "a.md").write_text(MD)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    said = how(ws, "a.md", "# Offer\n\nThe price is 100 EGP per month.\n")
    assert "4 lines of the old text are no longer in the file" in said and "We are glad" in said and "Regards, Sara" in said, said
    (tmp_path / "a.md").write_text(MD)
    assert "no longer" not in how(ws, "a.md", MD.replace("100", "120"))


def test_a_patch_that_changes_a_part_writes_no_such_line_either(tmp_path):
    ws, head = Workspace(str(tmp_path), str(tmp_path / "out")), "*** Begin Patch\n*** Update File: a.py\n@@\n"
    (tmp_path / "a.py").write_text(PY)
    with pytest.raises(ToolError, match="a.py: line 5"):
        ws.apply_patch(head + "-TAX = 0.14\n-\n-def net(p):\n-    return p\n+TAX = 0.15\n+\n+# ... existing code ...\n*** End Patch")
    assert (tmp_path / "a.py").read_text() == PY
