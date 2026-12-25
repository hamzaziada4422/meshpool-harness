"""Follow-up edits of text, code, HTML and CSV files: `old` text that reads the same but is typed differently is found,
the file keeps its encoding and line endings, and a rewrite that says "the rest is unchanged" loses nothing."""
from __future__ import annotations

import unicodedata

import pytest

from meshpool_harness.core.tools import ToolError, Workspace


def _ws(tmp_path, name, content):
    (tmp_path / name).write_bytes(content if isinstance(content, bytes) else content.encode())
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.read_file(name)
    return ws


@pytest.mark.parametrize("name, text, old, new, want", [
    ("a.html", "<h1>It\u2019s here</h1>\n<p>b</p>\n", "<h1>It's here</h1>", "<h1>Now open</h1>", "<h1>Now open</h1>\n<p>b</p>\n"),
    ("a.md", "He said \u201cyes\u201d.\nb\n", 'He said "yes".', 'He said "no".', None),
    ("a.md", "Total:\u00a0100 EGP\nb\n", "Total: 100 EGP", "Total: 120 EGP", None),
    ("a.md", "Phase one \u2014 design\nb\n", "Phase one - design", "Phase one - build", None),
    ("a.md", unicodedata.normalize("NFD", "Café menu\nb\n"), "Café menu", "Café list", None),
    ("a.html", "<p>Terms &amp; conditions</p>\nb\n", "<p>Terms & conditions</p>", "<p>Terms</p>", "<p>Terms</p>\nb\n"),
    ("a.md", "We are a small team that\nmakes bread every day.\nb\n", "We are a small team that makes bread every day.",
     "We bake every day.", "We bake every day.\nb\n"),
], ids=["apostrophe", "quotes", "no-break-space", "dash", "accents", "entity", "wrapped"])
def test_old_text_that_reads_the_same_is_found(tmp_path, name, text, old, new, want):
    """apply_patch already takes the first four of these; `edit` takes none."""
    _ws(tmp_path, name, text).edit(name, old, new)
    got = (tmp_path / name).read_bytes().decode()
    assert got != text and got.endswith(text.splitlines()[-1] + "\n") and (want is None or got == want), got


@pytest.mark.parametrize("enc, row, old, new", [("cp1252", "café,1\n", ",1", ",é"), ("utf-16", "café,1\n", ",1", ",2"),
                                                ("cp1256", "قهوة,1\n", ",1", ",شاي")])
@pytest.mark.parametrize("how", ["edit", "patch"])
def test_a_csv_from_excel_keeps_its_encoding(tmp_path, enc, row, old, new, how):
    """"CSV" in Excel saves Windows-1252 (or 1256 on an Arabic computer), "Unicode text" saves UTF-16: the new words
    went in as UTF-8, so the file held two encodings and Excel showed "Ã©"."""
    was = "name,v\n" + row
    ws = _ws(tmp_path, "a.csv", was.encode(enc))
    line = row.strip()
    if how == "edit":
        ws.edit("a.csv", old, new)
    else:
        ws.apply_patch(f"*** Begin Patch\n*** Update File: a.csv\n@@\n-{line}\n+{line.replace(old, new)}\n*** End Patch")
    assert (tmp_path / "a.csv").read_bytes().decode(enc) == was.replace(old, new)


def test_an_arabic_csv_from_excel_is_readable(tmp_path):
    ws = _ws(tmp_path, "a.csv", "اسم,سعر\nقهوة,1\n".encode("cp1256"))
    assert "قهوة" in ws.read_file("a.csv")


def test_lines_that_were_not_changed_keep_their_ending(tmp_path):
    _ws(tmp_path, "a.txt", b"a\r\nb\r\nc\nd\r\n").edit("a.txt", "b", "B")
    assert (tmp_path / "a.txt").read_bytes() == b"a\r\nB\r\nc\nd\r\n"


@pytest.mark.parametrize("name, gap", [
    ("page.html", "<!-- rest of the page unchanged -->"), ("app.js", "// ... existing code ..."),
    ("app.py", "# ... rest of the code stays the same ..."), ("notes.md", "[The rest of the document is unchanged]"),
    ("notes.md", "[باقي المستند كما هو]"),
], ids=["html", "js", "py", "md", "arabic"])
def test_a_rewrite_that_leaves_the_rest_out_does_not_delete_it(tmp_path, name, gap):
    """A weak model writes the changed top of the file and a line that says the rest is the same. Taken as the whole
    file, 40 lines were gone and the tool said "wrote page.html"."""
    lines = [f"x{i} = {i}" for i in range(40)]
    ws = _ws(tmp_path, name, "\n".join(lines) + "\n")
    try:
        ws.write_file(name, f"x0 = 100\n{gap}\n")
    except ToolError:
        pass
    got = (tmp_path / name).read_text(encoding="utf-8").splitlines()
    assert got[1:] == lines[1:], got[:5]


def test_a_patch_that_fits_two_places_says_which_one_it_changed(tmp_path):
    """"Not that one, the other one": the first of two equal lines is changed and the reply does not say there are two."""
    ws = _ws(tmp_path, "a.md", "Price: 10\nfoo\nPrice: 10\n")
    try:
        said = ws.apply_patch("*** Begin Patch\n*** Update File: a.md\n@@\n-Price: 10\n+Price: 20\n*** End Patch")
    except ToolError as e:
        said = str(e)
    assert "2 places" in said or "line 3" in said or "lines 1, 3" in said, said


# ---- true today, and to stay true -----------------------------------------------------------------------------------
def test_a_change_the_person_made_by_hand_is_not_written_over(tmp_path):
    ws = _ws(tmp_path, "a.md", "one\ntwo\nthree\n")
    (tmp_path / "a.md").write_text("ONE by hand\ntwo\nthree\n")
    for call in (lambda: ws.edit("a.md", "three", "3"), lambda: ws.write_file("a.md", "one\ntwo\n3\n")):
        with pytest.raises(ToolError, match="changed since"):
            call()
    ws.read_file("a.md")
    ws.edit("a.md", "three", "3")
    assert (tmp_path / "a.md").read_text() == "ONE by hand\ntwo\n3\n"


def test_two_equal_places_are_never_guessed_by_edit(tmp_path):
    ws = _ws(tmp_path, "a.md", "Price: 10\nfoo\nPrice: 10\n")
    with pytest.raises(ToolError, match="lines 1, 3"):
        ws.edit("a.md", "Price: 10", "Price: 20")
    ws.edit("a.md", "foo\nPrice: 10", "foo\nPrice: 20")
    assert (tmp_path / "a.md").read_text() == "Price: 10\nfoo\nPrice: 20\n"


def test_a_csv_total_is_corrected_and_the_rest_is_byte_for_byte(tmp_path):
    ws = _ws(tmp_path, "a.csv", b"\xef\xbb\xbfa,1\r\nb,2\r\nTotal,4\r\n")
    ws.edit("a.csv", "Total,4", "Total,3")
    assert (tmp_path / "a.csv").read_bytes() == b"\xef\xbb\xbfa,1\r\nb,2\r\nTotal,3\r\n"
