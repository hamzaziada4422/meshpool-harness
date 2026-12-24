"""A whole file written with a part left out ("... existing rows ...", "[rest of the document unchanged]") costs one more
call at most, and never a line. The lines go back only where there is one place for them; else the file stays as it is."""
from __future__ import annotations

import pytest

from meshpool_harness.core.leftout import said_in, stands_for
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
    """What a model writes for one small change: the changed line with none, one or two lines around it, the rest left out
    above, below or both."""
    for name, (was, marks, edits) in FILES.items():
        for a, b in edits:
            want = was.replace(a, b, 1)
            rows = want.rstrip("\n").split("\n")
            k = next(i for i, x in enumerate(rows) if b.strip() in x)
            for near in (0, 1, 3):
                for mark in marks:
                    lo, hi = max(0, k - near), min(len(rows), k + near + 1)
                    yield name, was, want, "\n".join(rows[:hi] + ([mark] if hi < len(rows) else [])) + "\n", mark
                    yield name, was, want, "\n".join(([mark] if lo else []) + rows[lo:]) + "\n", mark
                    yield name, was, want, "\n".join(([mark] if lo else []) + rows[lo:hi] + ([mark] if hi < len(rows) else [])) + "\n", mark
                    if lo > 1:
                        yield name, was, want, "\n".join([rows[0], mark] + rows[lo:]) + "\n", mark
                    if hi < len(rows) - 1:
                        yield name, was, want, "\n".join(rows[:hi] + ["", mark, "", rows[-1]]) + "\n", mark


def by_write(ws, name, new):
    ws.read_file(name)
    return ws.write_file(name, new)


def by_patch(ws, name, new):
    return ws.apply_patch(f"*** Begin Patch\n*** Add File: {name}\n" + "".join(f"+{x}\n" for x in new.rstrip("\n").split("\n")) + "*** End Patch")


@pytest.mark.parametrize("how", [by_write, by_patch], ids=["write_file", "apply_patch"])
def test_no_line_is_lost_whatever_was_left_out(tmp_path, how):
    ws, done, n = Workspace(str(tmp_path), str(tmp_path / "out")), 0, 0
    for name, was, want, new, mark in rewrites():
        (tmp_path / name).write_text(was, encoding="utf-8")
        try:
            said = how(ws, name, new)
        except ToolError as e:
            said = str(e)
        got, n = (tmp_path / name).read_text(encoding="utf-8"), n + 1
        assert mark not in got.replace(was, ""), (name, new, got)
        if got == was != want:
            assert "stands for text that was left out" in said and "old and new text" in said, (new, said)
        else:
            assert got.split() == want.split(), (new, got, said)
            done += 1
    assert n > 700 and done > 150, (n, done)            # and where there is one place, it is done at once


@pytest.mark.parametrize("name, was, new, want", [
    ("a.css", CSS, "body {\n  margin: 0;\n/* ... existing styles ... */\n.footer { color: white; }\n\n.new {\n  color: red;\n}\n", CSS + "\n.new {\n  color: red;\n}\n"),
    ("a.md", MD, MD.split("\n\nThe price")[0] + "\n\n[rest of the letter unchanged]\n\nRegards, Sara\n\nP.S. Bring your card.\n", MD + "\nP.S. Bring your card.\n"),
    ("a.csv", CSV, "name,price\nTea,20\n... existing rows ...\nWater,10\nMilk,15\n", CSV + "Milk,15\n"),
    ("ar.md", AR, "# عرض\n\n... باقي النص كما هو ...\n\nمع التحية، سارة\n\nملحوظة: السعر شامل الضريبة.\n", AR + "\nملحوظة: السعر شامل الضريبة.\n"),
    ("a.py", PY, "import os\nimport sys\n\nTAX = 0.14\n\n# ... existing code ...\n\n    print(gross(10))\n", PY.replace("import os\n", "import os\nimport sys\n")),
], ids=["css", "markdown", "csv", "arabic", "python"])
@pytest.mark.parametrize("how", [by_write, by_patch], ids=["write_file", "apply_patch"])
def test_a_part_with_one_place_is_put_back(tmp_path, how, name, was, new, want):
    (tmp_path / name).write_text(was, encoding="utf-8")
    said = how(Workspace(str(tmp_path), str(tmp_path / "out")), name, new)
    assert (tmp_path / name).read_text(encoding="utf-8") == want and "put back in the place of" in said, said


@pytest.mark.parametrize("name, was, new", [
    ("a.js", "f({\n  a,\n  b,\n});\ng();\n", "f({ x });\n  a,\n// ...\ng();\n"),                              # brackets would not match
    ("a.css", CSS, "body {\n  margin: 0;\n/* ... */\n  color: black;\n}\n"),                               # the last rule is missing too
    ("a.md", "a\n\nPrice\n\nb\n\nPrice\n\nc\n\nd\n", "a\n\nPrice\n\n[...]\n\nd\n"),                           # "Price" is there twice
    ("a.md", "a\nb\nc\nd\ne\n", "a\nd\n...\nb\ne\n"),                                                        # not in the file's order
    ("a.md", "a\nb\nc\nd\ne\nf\n", "a\n...\ne\nc\n"),                                                        # a line of the part stands elsewhere
    ("a.py", PY, PY.replace("    return p\n", "    ...\n").replace("def main():\n    print(gross(10))\n", "")),
    ("a.js", "function a() {\n  one();\n  two();\n}\nb();\n", "function a() { /* unchanged */ }\nb();\n"),
], ids=["brackets", "end-missing", "twice", "order", "moved", "stub", "within-a-line"])
@pytest.mark.parametrize("how", [by_write, by_patch], ids=["write_file", "apply_patch"])
def test_a_part_with_no_sure_place_leaves_the_file_alone(tmp_path, how, name, was, new):
    (tmp_path / name).write_text(was)
    with pytest.raises(ToolError, match="stands for text that was left out"):
        how(Workspace(str(tmp_path), str(tmp_path / "out")), name, new)
    assert (tmp_path / name).read_text() == was


README = "# Tool\n\nOld intro.\n\n## Use\n\nRun it.\n\n## License\n\nMIT\n"


@pytest.mark.parametrize("name, was, new", [
    ("README.md", README, "# Tool\n\nNew intro.\n\n## Use\n\n```python\nx = load()\n# ...\nsave(x)\n```\n\n## License\n\nMIT\n"),
    ("GUIDE.md", README, "# Tool\n\nAdd this:\n\n```js\n// existing code\nfoo();\n```\n\n## License\n\nMIT\n"),
    ("a.md", "He said:\n\na\n\nb\n", "He said:\n\n> first part\n\n[...]\n\n> last part\n\nEnd of quote.\n"),
    ("rules.md", README, "# Rules\n\nPlay with two dice.\n\n(The rest is the same as before.)\n\nWin at ten.\n"),
], ids=["dots", "existing-code", "quotation", "remark"])
def test_a_complete_text_with_such_a_line_takes_two_calls_and_mixes_nothing(tmp_path, name, was, new):
    (tmp_path / name).write_text(was)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    with pytest.raises(ToolError, match="can be added after that"):
        by_write(ws, name, new)
    assert (tmp_path / name).read_text() == was
    mark = next(x for x in new.split("\n") if stands_for(x))
    before = new[:new.index(mark)].rstrip("\n").split("\n")[-1]
    ws.write_file(name, new.replace(mark + "\n", "", 1))              # what the answer says
    gap = "\n" * (len(new[:new.index(mark)]) - len(new[:new.index(mark)].rstrip("\n")))
    ws.edit(name, before + gap, before + gap + mark + "\n")
    assert (tmp_path / name).read_text() == new


@pytest.mark.parametrize("name, was, new", [
    ("a.md", README, README + "\n## Notes\n\n[...]\n"),                                                       # nothing goes
    ("a.js", "f(a);\ng(b);\n", "const next = {\n  ...rest,\n  a,\n};\ng(b);\n"),
    ("a.md", README, "# Tool\n\nExisting customers get 10% off.\n\n## Existing systems\n\n- Other costs: 5\n\nThe rest is history.\n"),
    ("ar.md", AR, "# عرض جديد\n\nالسعر الحالي ٢٠٠ جنيه.\n\nالنظام الموجود بطيء.\n"),
    ("a.md", "one ...\n[...]\ntwo\nthree\nfour\n", "one ...\n[...]\ntwo\n"),                                  # the file had that line
], ids=["added", "spread", "words", "arabic", "in-the-file"])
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
    ws.apply_patch(head + "-TAX = 0.14\n+# existing rate\n+TAX = 0.15\n*** End Patch")                       # it says what goes: a plain remark is one
    assert "# existing rate\nTAX = 0.15" in (tmp_path / "a.py").read_text()


@pytest.mark.parametrize("first", ["", "*** Delete File: a.csv\n"], ids=["over", "deleted-first"])
def test_a_patch_over_a_file_keeps_its_line_endings(tmp_path, first):
    (tmp_path / "a.csv").write_bytes(CSV.replace("\n", "\r\n").encode())
    said = Workspace(str(tmp_path), str(tmp_path / "out")).apply_patch(
        "*** Begin Patch\n" + first + "*** Add File: a.csv\n+name,price\n+... existing rows ...\n+Water,10\n+Milk,15\n*** End Patch")
    assert (tmp_path / "a.csv").read_bytes() == (CSV + "Milk,15\n").replace("\n", "\r\n").encode() and "put back" in said, said


def test_a_new_file_is_written_as_given(tmp_path):
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.apply_patch("*** Begin Patch\n*** Add File: a.py\n+x = 1\n+# ... existing code ...\n*** End Patch")
    assert (tmp_path / "a.py").read_text() == "x = 1\n# ... existing code ...\n"


YES = """...|…|[...]|(...)|# ...|// ...|<li>...</li>|- ...|"..."|// existing code|// rest of the code|/* rest unchanged */|/* existing styles */
<!-- body unchanged -->|<!-- navigation... -->|*rest of the letter unchanged*|...existing rows...|The rest of the document is unchanged.
// ... (keep existing code)|# (keep the rest as is)|// same as before|# no changes here|"...": "rest unchanged"|// ... 40 more lines
# --- rest of code unchanged ---|[Existing content]|[Sections 2-5 unchanged]|<!-- content goes here -->|# remaining functions omitted for brevity
[بقية الخطاب كما هي]|/* باقي التنسيقات زي ما هي */|# ... الكود الموجود ...|(الباقي بدون تغيير)|// باقي الكود|[الصفوف السابقة]|باقي النص كما هو
<!-- نفس المحتوى السابق -->|[باقي الفقرات دون أي تغيير]""".replace("\n", "|").split("|")
PART = ["def b(): ...  # unchanged", ".b { /* ... */ }", ".b { ... }", '  "scripts": { ... },', "function b() { /* unchanged */ }"]
NO = """return {...state, x}|  ...props,|  ...rest|const [a, ...rest] = b;|We are waiting for you...|- Existing customers get 10% off|# skip existing rows
print("Loading...")|The price stays the same for everyone.|## Existing systems|path = "../../x"|See https://a.b/...|foo(...args)|rest = x[1:]|Other,20
"other": 1,|**Other notes**|سعر المنتج 20 جنيه|السعر الحالي 20 جنيه|* Previous work: 3 years""".replace("\n", "|").split("|")


def test_the_form_of_the_line_decides():
    assert [x for x in YES if stands_for(x) != 2] == [] and [x for x in PART if stands_for(x) != 1] == []
    assert [x for x in NO if stands_for(x)] == []


def test_a_memo_with_a_code_sample_is_no_memo_with_a_hole():
    assert said_in("# Memo\n\n```\n// ... existing code ...\n```\n\n[...]\n") == ""
    assert said_in("# Memo\n\n[rest of the memo unchanged]\n") == "[rest of the memo unchanged]"
