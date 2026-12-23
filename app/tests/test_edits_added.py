"""One more line, and every line there was. A weak model adds an item by writing the file again with "... existing items
..." in the place of the old ones; a person's workbook has its total as "=B2+B3" or above the list."""
from __future__ import annotations

import openpyxl
import pytest

from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.core.leftout import fill
from meshpool_harness.core.tools import Workspace

NAMES = ["Tea", "Coffee", "Juice", "Water"]
SECTION = '<section{}>\n  <h2>{}</h2>\n  <p>{}</p>\n</section>'
# how one entry is written, what stands before and after the list, the comment that stands for the old entries
FORMS = {
    "html-list": ("a.html", "  <li>{n} {p}</li>", "<ul>", "</ul>\n<p>End</p>\n", "  <!-- ... existing items ... -->"),
    "html-rows": ("a.html", "<tr>\n  <td>{n}</td>\n  <td>{p}</td>\n</tr>", "<table>", "</table>\n", "<!-- ... existing rows ... -->"),
    "html-cards": ("a.html", '  <div class="card">\n    <p>{n}</p>\n  </div>', '<div class="all">', "</div>\n<footer>F</footer>\n",
                   "  <!-- ... existing cards ... -->"),
    "html-links": ("a.html", '  <a href="{n}.html">{n}</a>', "<nav>", "</nav>\n", "  <!-- ... existing links ... -->"),
    "js-array": ("a.js", '  {{ name: "{n}", price: {p} }},', "const menu = [", "];\nexport default menu;\n", "  // ... existing items ..."),
    "js-objects": ("a.js", '  {{\n    name: "{n}",\n    price: {p},\n  }},', "const menu = [", "];\nexport default menu;\n",
                   "  // ... existing items ..."),
    "py-list": ("a.py", '    path("{n}", views.{n}),', "URLS = [", "]\n\nprint(URLS)\n", "    # ... existing code ..."),
    "yaml": ("a.yaml", "  - name: {n}\n    price: {p}", "items:", "", "  # ... existing items ..."),
    "css": ("a.css", "  --{n}: {p}px;", ":root {", "}\nbody { margin: 0 }\n", "  /* ... existing variables ... */"),
}


def page(form, names, extra=(), first=False):
    name, entry, top, end, mark = FORMS[form]
    old = [entry.format(n=n, p=10 + i) for i, n in enumerate(names)] if names else [mark]
    new = [entry.format(n=n, p=p) for n, p in extra]
    return "\n".join([top, *(new + old if first else old + new), end])


@pytest.mark.parametrize("first", [False, True], ids=["under", "over"])
@pytest.mark.parametrize("many", [1, 2, 4])
@pytest.mark.parametrize("form", FORMS)
def test_a_new_entry_leaves_every_old_one(form, many, first):
    """"Water" was gone after "Milk" was added: the new line was taken for the last old one, changed."""
    for extra in ([("Milk", 13)], [("Milk", 5), ("Cola", 7)]):
        got, said = fill(page(form, [], extra, first), page(form, NAMES[:many]), FORMS[form][0])
        assert got == page(form, NAMES[:many], extra, first) and "kept as it was" in said


@pytest.mark.parametrize("form", [f for f in FORMS if f not in ("html-cards", "html-links")])
def test_an_entry_with_a_new_price_is_changed_and_not_doubled(form):
    was = page(form, NAMES)
    assert fill(page(form, [], [("Water", 99)]), was, FORMS[form][0])[0] == was.replace("13", "99")
    assert fill(page(form, [], [("Tea", 99)], True), was, FORMS[form][0])[0] == was.replace("10", "99")


@pytest.mark.parametrize("mark", ["<!-- ... existing sections ... -->", "<!-- rest of the page unchanged -->"])
@pytest.mark.parametrize("ids", [True, False], ids=["with-id", "without"])
@pytest.mark.parametrize("words", [("Opening hours", "Every day from 8 to 6."), ("Hours", "9")])
@pytest.mark.parametrize("first", [False, True], ids=["under", "over"])
def test_a_new_section_is_whole_and_so_is_the_one_before(tmp_path, mark, ids, words, first):
    old = [SECTION.format(f' id="{h.lower()}"' if ids else "", h, p) for h, p in (
        ("Menu", "Tea and coffee."), ("About", "We opened in 1999."), ("Contact", "Call"))]
    new = SECTION.format(' id="hours"' if ids else "", *words)
    top, end = ["<html>", "<body>", "<h1>Cafe Nile</h1>"], ["<footer>Cairo</footer>", "</body>", "</html>", ""]
    (tmp_path / "i.html").write_text("\n".join([*top, *old, *end]))
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.read_file("i.html")
    ws.write_file("i.html", "\n".join([*top, *([new, mark] if first else [mark, new]), *end]))
    assert (tmp_path / "i.html").read_text() == "\n".join([*top, *([new, *old] if first else [*old, new]), *end])


@pytest.mark.parametrize("name, was, new, want", [
    ("a.md", "# Shopping\n\n- Buy tea\n- Buy milk\n- Buy bread\n\nEnd.\n", "# Shopping\n\n[rest of the text unchanged]\n- Buy sugar\n\nEnd.\n",
     "# Shopping\n\n- Buy tea\n- Buy milk\n- Buy bread\n- Buy sugar\n\nEnd.\n"),
    ("a.json", '[\n  {"n": "Tea"},\n  {"n": "Juice"}\n]\n', '[\n  // ... existing items ...\n  {"n": "Milk"}\n]\n',
     '[\n  {"n": "Tea"},\n  {"n": "Juice"},\n  {"n": "Milk"}\n]\n'),
    ("a.html", "<ul>\n  <li>شاي 20</li>\n  <li>ماء 10</li>\n</ul>\n",
     "<ul>\n  <!-- ... existing items ... -->\n  <li>لبن 10</li>\n</ul>\n",
     "<ul>\n  <li>شاي 20</li>\n  <li>ماء 10</li>\n  <li>لبن 10</li>\n</ul>\n"),
    ("a.py", "def a():\n    x = 1\n    return 0\n\ndef c():\n    z = 3\n    return 0\n", "# ... existing code ...\n\ndef d():\n    w = 3\n    return 0\n",
     "def a():\n    x = 1\n    return 0\n\ndef c():\n    z = 3\n    return 0\n\ndef d():\n    w = 3\n    return 0\n"),
    ("a.html", "<ul>\n  <li>Coffee 9</li>\n  <li>Tea 10</li>\n</ul>\n", "<ul>\n  <!-- ... existing items ... -->\n  <li>Green tea 25</li>\n</ul>\n",
     "<ul>\n  <li>Coffee 9</li>\n  <li>Tea 10</li>\n  <li>Green tea 25</li>\n</ul>\n"),
], ids=["markdown", "json-comma", "arabic", "function-with-the-same-end", "a-name-in-the-other"])
def test_a_new_line_goes_under_the_old_ones(name, was, new, want):
    assert fill(new, was, name)[0] == want


# ---- a total that is no range under the list ------------------------------------------------------------------------
@pytest.fixture()
def book(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(xl_values, "_compute", lambda *a, **k: None)

    def run(rows, op, other=None):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        if other:
            wb.create_sheet("Sum")["A1"] = other
        wb.save(tmp_path / "a.xlsx")
        msg, err = O.edit_office_file("a.xlsx", [{"sheet": "Sheet", **op}])
        assert not err, msg
        wb = openpyxl.load_workbook(tmp_path / "a.xlsx")
        return msg, [[c.value for c in r] for r in wb["Sheet"].iter_rows()], wb["Sum"]["A1"].value if other else None
    return run


HEAD, AB, NEW = ["Item", "Cost"], [["a", 1], ["b", 2]], {"op": "add_row", "values": ["c", 3]}


@pytest.mark.parametrize("rows, want", [
    ([HEAD, *AB, ["Total", "=B2+B3"]], [HEAD, *AB, ["c", 3], ["Total", "=B2+B3+B4"]]),
    ([HEAD, *AB, ["Everything", "=B2+B3"]], [HEAD, *AB, ["c", 3], ["Everything", "=B2+B3+B4"]]),
    ([HEAD, *AB, ["Total", "=SUM(B2,B3)"]], [HEAD, *AB, ["c", 3], ["Total", "=SUM(B2,B3,B4)"]]),
    ([HEAD, *AB, ["Total", "=$B$2 + $B$3"]], [HEAD, *AB, ["c", 3], ["Total", "=$B$2 + $B$3 + $B$4"]]),
    ([HEAD, ["a", 1], ["Total", "=B2"]], [HEAD, ["a", 1], ["c", 3], ["Total", "=B2+B3"]]),
    ([["Total", "=SUM(B3:B4)"], HEAD, *AB], [["Total", "=SUM(B3:B5)"], HEAD, *AB, ["c", 3]]),
    ([["Total", "=B3+B4"], HEAD, *AB], [["Total", "=B3+B4+B5"], HEAD, *AB, ["c", 3]]),
    ([HEAD, ["Total", "=SUM(B3:B4)"], *AB], [HEAD, ["Total", "=SUM(B3:B5)"], *AB, ["c", 3]]),
    ([["Budget", None], ["Total", "=SUM(B4:B5)"], HEAD, *AB], [["Budget", None], ["Total", "=SUM(B4:B6)"], HEAD, *AB, ["c", 3]]),
], ids=["plus", "no-label", "sum-of-cells", "fixed", "one-line", "over", "over-plus", "under-the-header", "title"])
def test_a_new_row_is_in_the_total_however_that_is_written(book, rows, want):
    msg, got, _ = book(rows, NEW)
    assert got == want and "NOT counted" not in msg, msg


def test_a_row_put_in_between_and_a_total_on_another_sheet_and_a_share(book):
    _, got, other = book([HEAD, *AB, ["Total", "=B2+B3"]], {"op": "insert_rows", "row": 3, "values": [["c", 3]]}, "=Sheet!B2+Sheet!B3")
    assert got[4] == ["Total", "=B2+B3+B4"] and other == "=Sheet!B2+Sheet!B3+Sheet!B4"
    _, got, _ = book([[*HEAD, "Share"], ["a", 1, "=B2/SUM(B$2:B$3)"], ["b", 2, "=B3/SUM(B$2:B$3)"]], NEW)
    assert [r[2] for r in got[1:]] == [f"=B{r}/SUM(B$2:B$4)" for r in (2, 3, 4)]


@pytest.mark.parametrize("formula", ["=SUM(B2:B3)+B4", "=(B2+B3+B4)/3", "=IF(B2>0,B2+B3+B4*1,0)"])
def test_a_total_that_cannot_be_made_longer_is_named(book, formula):
    """To the model, and in the line the person reads."""
    msg, got, _ = book([HEAD, *AB, ["d", 4], ["Total", formula]], NEW)
    assert got[5][1] == formula and f"NOT counted in Sheet!B6 ({formula})" in msg and "not counted in B6" in msg, msg


def test_what_is_no_total_of_the_list_is_left_alone(book):
    rows = [[*HEAD, "So far"], ["a", 1, "=SUM(B$2:B2)"], ["b", 2, "=SUM(B$2:B3)"], ["Subtotal", "=B2+B3"], ["x", 5], ["y", 6],
            ["Subtotal", "=B5+B6"], ["Total", "=B4+B7"]]
    msg, got, _ = book(rows, NEW)
    assert [r[1] for r in got[1:]] == [1, 2, "=B2+B3", 5, 6, 3, "=B5+B6+B7", "=B4+B8"] and got[2][2] == "=SUM(B$2:B3)", (msg, got)
    msg, got, _ = book([HEAD, *AB, ["Total", "=B2+B3"]], {"op": "add_row", "values": ["c", "to be agreed"]})
    assert got[4][1] == "=B2+B3" and "NOT counted" not in msg                     # words added with "+" would show #VALUE!


# ---- the tool a Work chat has for text files ------------------------------------------------------------------------
@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("first", ["", "*** Delete File: menu.html\n"], ids=["over", "deleted-first"])
def test_a_patch_that_writes_the_whole_file_again_leaves_every_item(tmp_path, first, eol):
    old, new = page("html-list", NAMES), page("html-list", [], [("Milk", 13)])
    (tmp_path / "menu.html").write_bytes(old.replace("\n", eol).encode())
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    said = ws.apply_patch("*** Begin Patch\n" + first + "*** Add File: menu.html\n"
                          + "".join(f"+{x}\n" for x in new.rstrip("\n").split("\n")) + "*** End Patch")
    want = page("html-list", NAMES, [("Milk", 13)]).rstrip("\n") + "\n"
    assert (tmp_path / "menu.html").read_bytes().decode() == want.replace("\n", eol) and "kept as it was" in said, said


def test_a_new_file_in_a_patch_is_written_as_given(tmp_path):
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.apply_patch("*** Begin Patch\n*** Add File: a.py\n+x = 1\n+# ... existing code ...\n*** End Patch")
    assert (tmp_path / "a.py").read_text() == "x = 1\n# ... existing code ...\n"
