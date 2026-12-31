"""What the app says about a file is in the person's language: why it cannot be read and what to save it as, that a part of
a table is shown and its totals, that it is read only for its encoding, what an archive or a database holds. Python makes
these sentences (meshpool_harness/said.py) with a key and its values beside the English, and the page shows the string of
that key. What the model reads stays English, letter for letter."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api
from meshpool_harness import docread
from meshpool_harness import docread_more as MORE
from meshpool_harness import project_store as PS
from meshpool_harness.said import Said, counted, error, fields, join, say, wire
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W
from tests.files_people_open import make

HERE = Path(P.__file__).parent
STRINGS = {x: json.loads((HERE / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar")}
# Names of programs and formats, which are written this way in Arabic too
NAMES = set("""meshpool PDF CSV Excel Word PowerPoint PNG DXF EPUB xlsx zip RAR Zstandard AutoCAD Photoshop Illustrator InDesign Sketch Figma
Adobe XD EPS CorelDRAW SketchUp Revit Visio Microsoft Project OneNote Publisher XPS DjVu Kindle Safari Access Outlook SPSS Stata Feather Arrow
Avro ORC pickle Python Pages Keynote Numbers SQLite Office LibreOffice macOS""".split())
# The model is told what to ask the user, or how to run a command; the person reads what to do themselves.
REWORDED = {"read.office_locked", "read.office_renamed", "read.office_old", "read.damaged", "read.locked", "read.huge", "read.packed_other",
            "read.bytes", "read.table_unnamed"}


def shown(items: list, lang: str) -> list:
    """SAY(item) for each, as the page of this language runs it."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    prog = ("global.window = global; global.document = {documentElement: {}}; window.MP_STRINGS = "
            + json.dumps({"lang": lang, "en": STRINGS["en"], "cur": STRINGS[lang]}) + ";\n" + (HERE / "i18n.js").read_text(encoding="utf-8")
            + f"\nconsole.log(JSON.stringify({json.dumps(items)}.map(x => SAY(x))));")
    out = subprocess.run([node, "-"], input=prog, capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-800:]
    said = json.loads(out.stdout)
    for x, s in zip(items, said, strict=True):                       # each sentence says which way its line runs
        assert s.count("\u200f") == (sum(not isinstance(p, str) for p in x) if lang == "ar" else 0), s
    return [s.replace("\u200f", "") for s in said]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    d = tmp_path_factory.mktemp("files")
    return d, make(d)


@pytest.fixture
def answers(folder, monkeypatch):
    """{file: every text the page gets about it, with its parts}"""
    d, names = folder
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(W, "known_roots", lambda: [d])
    monkeypatch.setattr(P, "_office_state", lambda p: {"state": "working"})
    out = {}
    for n in names:
        got = []
        for ask in (P.meta, FA.read, W.read_file):
            try:
                r = ask(str(d), n)
            except ValueError as e:
                r = fields("error", e.args[0])
            got += [(k, r[k], r.get(k + "_say")) for k in ("note", "error") if r.get(k)]
            if r.get("text_say") or r.get("read"):
                got.append(("text", r["text"], r.get("text_say")))
        why = PS._words_of(d / n)[1]
        out[n] = got + ([("why", str(why), wire(why))] if why else [])
    return out


def _keys(parts) -> set:
    out = set()
    if isinstance(parts, dict):
        parts = list(parts.values())
    for p in parts or []:
        if isinstance(p, list) and len(p) == 2 and isinstance(p[1], dict):
            out |= {p[0]} | _keys(p[1])
        elif isinstance(p, (list, dict)):
            out |= _keys(p)
    return out


def test_every_sentence_about_a_file_comes_with_its_key(answers):
    text_only = {"budget.numbers", "letter.pages", "long.pages", "old.key", "old.pages", "talk.key"}        # nothing but the file's words
    seen = [(n, k, t) for n, got in answers.items() for k, t, say_ in got if not say_ and not (k == "text" and n in text_only)]
    assert not seen, seen[:5]
    keys = set().union(*(_keys(s) for got in answers.values() for _, _, s in got))
    assert len([k for k in keys if k.startswith("read.is.")]) >= 38 and len(keys) > 100
    for need in ("read.rows_shown", "read.rows_all", "read.figures", "read.wal", "read.views", "read.unsafe", "read.link", "read.huge", "read.locked",
                 "read.more_files", "read.rest", "read.not_utf8", "read.words_only", "read.bomb", "read.why.password", "read.slide_hidden",
                 "read.more_tables", "read.cell_bytes", "read.no_view_book_locked", "read.part"):
        assert need in keys, need


def test_no_english_is_left_in_arabic(answers):
    parts = [(n, p) for n, got in answers.items() for _, _, s in got for p in s or [] if not isinstance(p, str)]
    for (n, p), a in zip(parts, shown([[p] for _, p in parts], "ar"), strict=True):
        bare = re.sub("[\u2066\u2068][^\u2069]*\u2069", "", a)
        left = [w for w in re.findall(r"[A-Za-z]{2,}", bare) if w not in NAMES]
        assert not left, (n, a)
        assert "{" not in bare and "undefined" not in a and (re.search("[\u0600-\u06ff]", bare) or p[0] in ("read.figures_sep", "read.link")), (n, a)
        assert not re.search(r"(?<![\u2066\d])-\d", bare), (n, a)              # a sign outside an isolate moves behind its number


def test_what_changes_from_file_to_file_is_kept_and_reads_left_to_right(answers):
    note = next(s for k, _, s in answers["plan.dwg"] if k == "note")
    assert shown([note], "ar")[0].count("\u2066plan.dwg\u2069") == 1
    text = shown([next(s for k, _, s in answers["long.parquet"] if k == "text")], "ar")[0]
    assert "\u2068city (VARCHAR)\u2069\u060c \u2068total (BIGINT)\u2069" in text
    assert "من 1 إلى 200 من أصل 1,000" in text and "\u2066497500\u2069" in text and "\u2066-2\u2069" in text and "| City 1 | -2 |" in text
    assert "[بايتان]" in text                                                      # a cell that holds two bytes of a picture
    text = shown([next(s for k, _, s in answers["unsafe.zip"] if k == "text")], "ar")[0]
    assert "\u2066link\u2069 \u2190 \u2066../../etc/passwd\u2069" in text and "وعددها 2" in text


def test_the_english_page_says_what_python_wrote(answers):
    rows = [(n, t, s) for n, got in answers.items() for _, t, s in got if s and not _keys(s) & REWORDED]
    assert len(rows) > 200
    for (n, t, _), e in zip(rows, shown([s for *_, s in rows], "en"), strict=True):
        assert e == t, n


def test_the_person_is_told_what_to_do_and_not_what_to_tell_the_user(answers):
    rows = [(n, s) for n, got in answers.items() for _, _, s in got if s]
    for (n, _), e in zip(rows, shown([s for _, s in rows], "en"), strict=True):
        assert not re.search(r"\bthe user\b|soffice|Error:|then read that|/files", e), (n, e[:300])


@pytest.mark.parametrize("n,rows,size", [
    (0, "لا صفوف", "0 بايت"), (1, "صف واحد", "بايت واحد"), (2, "صفان", "بايتان"), (3, "3 صفوف", "3 بايت"), (10, "10 صفوف", "10 بايت"),
    (11, "11 صفًا", "11 بايت"), (99, "99 صفًا", "99 بايت"), (100, "100 صف", "100 بايت"), (103, "103 صفوف", "103 بايت"), (1000, "1,000 صف", "1,000 بايت")])
def test_counted_words_have_their_arabic_form(n, rows, size):
    assert shown([wire(counted("read.rows", n, "row")), wire(MORE._bytes(n))], "ar") == [rows, size]
    assert shown([wire(counted("read.rows", n, "row"))], "en") == [counted("read.rows", n, "row")] == [f"{n:,} row{'' if n == 1 else 's'}"]


def test_every_key_has_a_string_with_the_same_values_in_both_languages():
    src = "".join((HERE.parent / f).read_text(encoding="utf-8") for f in (
        "docread.py", "docread_more.py", "pdf_kind.py", "iwork_read.py", "project_store.py", "ui/previews.py", "ui/files_api.py", "ui/workbench.py",
        "ui/desktop.py", "ui/preview.js", "ui/editor.js", "ui/projects.js"))
    used = {k for k in re.findall(r'"((?:read|save)\.[a-z0-9_.]*[a-z0-9_])"', src)}
    for what, way in [*MORE.SAY.values(), *MORE._OPEN_AS.values()]:
        used |= {MORE._what(what).bits[0][1], MORE._what(way).bits[0][1]}
    used |= {MORE._name_of(real).bits[0][1] for real in MORE.IS}
    used |= {MORE._what(what).bits[0][1] for what, _ in MORE._GOOGLE.values()}
    used |= {MORE._what(what).bits[0][1] for what in MORE._INSTEAD.values()}
    forms = lambda k, lang: [STRINGS[lang][x] for x in (k, *(f"{k}.{f}" for f in ("zero", "one", "two", "few", "many", "other"))) if x in STRINGS[lang]]  # noqa: E731
    named = lambda xs: set(re.findall(r"\{(\w+)\}", " ".join(xs)))  # noqa: E731
    for k in used:
        en, ar = forms(k, "en"), forms(k, "ar")
        assert en and ar, k
        assert named(en) - named(ar) <= ({"why"} if k == "read.no_office" else set()) and named(ar) <= named(en), k
    known = {re.sub(r"\.(zero|one|two|few|many|other)$", "", k) for k in STRINGS["en"] if k.startswith(("read.", "save."))}
    assert not {k for k in known - used if not k.startswith("read.a.") and k not in ("read.header", "read.footer", "read.gb", "read.mb", "read.kb")}


def test_the_model_reads_the_same_english(folder, monkeypatch):
    d, names = folder
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    for n in names:
        try:
            out = str(MORE.for_model(docread.extract(d / n)))
        except ImportError:
            continue
        assert MORE._BLOB not in out and not re.search("[\u2066-\u2069]", out), n
        assert not re.search("لا يستطيع|الصفوف|بايت", out), n
    said = str(MORE.for_model(docread.extract(d / "plan.dwg")))
    assert said == ("plan.dwg is an AutoCAD drawing, which meshpool cannot read: export it as PDF or DXF, and attach that file.\nNothing in this file "
                    "was read. Tell the user what this says, and do not guess what is in the file.")
    top = docread.extract(d / "long.sqlite").split("| city |")[0]
    assert top.endswith("## Table: orders (1,000 rows)\nRows 1 to 50 of 1,000 are shown. This is only a part: read the file again with start 51 and "
                        "end 100 (read_file) or pages \"51-100\" (read_document) for the next rows.\nAll 1,000 rows together: total: sum 497500, "
                        "average 497.5, lowest -2, highest 997. Use these for a total or an average, not the rows below.\n\n")


def _refusals(d, monkeypatch, tmp_path) -> list:
    """What each door to a file answers when there is no file, or none that may be shown: (key, the exception)."""
    from meshpool_harness.ui import desktop as D

    def no_manager(_p, why=FileNotFoundError(2, "No such file or directory")):
        raise why
    r, out = str(d), []
    if not (d / "way out.txt").is_symlink():
        (tmp_path / "secret.txt").write_text("x")
        (d / "way out.txt").symlink_to(tmp_path / "secret.txt")
    asks = [("read.gone", ask, (r, n)) for ask in (P.meta, FA.read, W.read_file) for n in ("gone.docx", "gone.txt", "gone.png", "gone.pdf")]
    asks += [("read.gone", P.page_png, (r, "gone.pdf", 0)), ("read.gone", FA.reveal, ({"root": r, "path": "gone.txt"},)),
             ("read.gone", FA.open_in_office, ({"root": r, "path": "gone.xlsx"},)), ("read.no_folder", FA.list_dir, (r, "gone")),
             ("read.no_folder", W.list_dir, (r, "gone"))]
    asks += [(k, ask, a) for ask in (P.meta, FA.read, W.read_file)
             for k, a in (("read.off_project", (r, "../secret.txt")), ("read.off_project", (r, "way out.txt")), ("read.not_project", (str(tmp_path), "x.txt")))]
    asks += [("read.not_delivered", FA.reveal, ({"abs": str(tmp_path / "secret.txt")},))]
    for key, ask, args in asks:
        with pytest.raises(ValueError) as e:
            ask(*args)
        out.append((key, e.value))
    (tmp_path / "book.xlsx").write_bytes(b"x")
    for key, why in (("read.no_manager", FileNotFoundError(2, "No such file or directory")), ("read.manager_failed", OSError(5, "I/O error"))):
        monkeypatch.setattr(D, "show_in_folder", lambda p, why=why: no_manager(p, why))
        monkeypatch.setattr(FA, "_deliverable", lambda _b: tmp_path / "book.xlsx")
        with pytest.raises(ValueError) as e:
            FA.reveal({})
        out.append((key, e.value))
    return out


def test_a_file_that_is_gone_or_may_not_be_shown_says_so_in_arabic(folder, monkeypatch, tmp_path):
    """Clicking a link to a file that was since deleted, moved or renamed said "That file is gone." in Arabic too."""
    monkeypatch.setattr(W, "known_roots", lambda: [folder[0]])
    try:
        got = _refusals(folder[0], monkeypatch, tmp_path)
    finally:
        (folder[0] / "way out.txt").unlink(missing_ok=True)
    for key, e in got:
        r = error(e)
        assert _keys(r.get("error_say")) == {key}, (key, r)
        assert shown([r["error_say"]], "en") == [r["error"]]
        ar = re.sub("[\u2066\u2068][^\u2069]*\u2069", "", shown([r["error_say"]], "ar")[0])
        assert re.search("[\u0600-\u06ff]", ar) and not [w for w in re.findall("[A-Za-z]{2,}", ar) if w not in NAMES], ar


def test_no_refusal_about_a_file_is_raised_as_bare_english():
    """Every sentence these two modules refuse with has a key, so a new one cannot reach the Arabic page in English."""
    import ast
    # sent by the page's own code or asked for as a picture (<img>): no person reads these
    unread = {"Choose a folder first.", "Nothing to save.", "Still converting. Try again in a moment.", "This file has no pages.", "No such page."}
    for mod in (P, FA):
        for n in ast.walk(ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
                a = n.exc.args[0]
                bare = isinstance(a, ast.JoinedStr) or (isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value not in unread)
                assert not (bare and getattr(n.exc.func, "id", "") in ("ValueError", "Conflict")), f"{mod.__name__}:{n.lineno}"


def test_a_text_and_its_parts_never_drift_apart():
    a = "# x\n" + say("read.columns", "Columns: a", names=["a"]) + "\n\nrest"
    assert isinstance(a, Said) and a == "# x\nColumns: a\n\nrest" and wire(a) == ["# x\n", ["read.columns", {"names": ["a"]}], "\n\nrest"]
    assert wire(a[4:].strip()) == [["read.columns", {"names": ["a"]}], "\n\nrest"] == wire(a.removeprefix("# x\n"))
    assert a[:8] == "# x\nColu" and wire(a[:8]) is None                              # half a sentence is not called whole
    assert wire(join("\n", ["a", a[4:14], "b"])) == ["a\n", ["read.columns", {"names": ["a"]}], "\nb"]
    assert fields("note", "plain") == {"note": "plain"} and json.loads(json.dumps(fields("note", a)))["note_say"][1][0] == "read.columns"
    u = MORE.Unread(say("read.empty", "e", name="x"))
    assert isinstance(u, docread.Unread) and wire(u) and not isinstance(u + "", docread.Unread)


# ---------- in the app -----------------------------------------------------------------------------------------------
@pytest.fixture(scope="module", params=["ar", "en"])
def app(request, tmp_path_factory, folder):
    a = App(tmp_path_factory.mktemp("app-" + request.param), 20710 if request.param == "ar" else 20712,
            20711 if request.param == "ar" else 20713, extra_env={"MH_TEST_UI_LANG": request.param})
    try:
        root = a.api("/api/projects", {"action": "add", "path": str(folder[0])})["projects"][0]["path"]
        pid = a.api("/api/pj", {"action": "create", "name": "Files"})["id"]
        import base64
        for n in ("plan.dwg", "secret.docx", "old.doc", "bad.docx"):
            a.api(f"/api/pj/{pid}", {"action": "knowledge_add", "name": n, "data": base64.b64encode((folder[0] / n).read_bytes()).decode()})
        yield request.param, a, root, pid
    finally:
        a.stop()


def test_the_preview_the_file_view_and_the_project_page_speak_the_persons_language(app):
    lang, a, root, pid = app
    want = {"plan.dwg": ("رسم AutoCAD", "AutoCAD drawing"), "bad.docx": ("مستند Word هذا", "This Word document is damaged"),
            "bomb.docx": ("120", "unpacks to 120 MB"), "long.sqlite": ("المعروض هنا هو الصفوف من 1 إلى 50", "Rows 1 to 50 of 1,000 are shown."),
            # these pass the first look and fail when LibreOffice converts them: the answer comes later, as a state
            "half.docx": ("لا يمكن معاينة مستند Word هذا هنا، لأنه تالف", "This Word document is damaged or is not what its name says"),
            "old.doc": ("لا يمكن معاينة مستند Word هذا هنا، لأنه تالف", "This Word document is damaged or is not what its name says"),
            "renamed.pptx": ("لأنه تالف", "This file is damaged or is not what its name says"),
            "unsafe.zip": ("تحذير", "Warning"), "slides.key": ("لا تظهر أثناء العرض", "skipped in the slide show")}
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, a)
        for name, words in want.items():
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, name])
            w = words[lang == "en"]
            pg.wait_for_function("w => document.querySelector('#pvStage').innerText.replace(/[\\u2066-\\u2069\\u200f]/g, '').includes(w)", arg=w, timeout=60000)
        pg.evaluate("([r, p]) => openPreview(r, p)", [root, "letter.txt"])
        pg.wait_for_function("w => document.querySelector('#edSt')?.textContent.includes(w)", arg="للقراءة فقط" if lang == "ar" else "read only here")
        assert "Déjà vu" in pg.input_value("#edTa")
        pg.evaluate("id => { closePreview(); return openProject(id); }", pid)
        pg.wait_for_selector(".klist .kwhy")
        said = " ".join(pg.locator(".klist .kwhy").all_inner_texts())
        assert ("أزل كلمة المرور" if lang == "ar" else "Remove the password") in said
        assert not re.search("Ask the user|soffice|PackageNotFound|undefined", said)
        if lang == "ar":                                             # below a line of English, the line still runs right to left
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, "slides.key"])
            pg.wait_for_selector(".pv-md h3, .pv-md h2")
            assert pg.evaluate("""() => { const w = document.createTreeWalker(document.querySelector('.pv-md'), 4); let n, at = {};
                while ((n = w.nextNode())) for (const c of ['[', ']', 's']) { const i = n.data.indexOf(c); if (!n.data.includes('say 1') || i < 0) continue;
                    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1); at[c] = r.getBoundingClientRect().left; }
                return at['s'] < at[']'] && at[']'] < at['[']; }""")
        assert pg.errors == []
        b.close()


def test_every_answer_of_the_file_routes_carries_its_key(app, folder):
    """The file view, a save and "Show in Finder" are answered by another route than the preview, which dropped the key:
    what they refused was in English whatever the language."""
    import urllib.error
    import urllib.parse
    _, a, root, _ = app
    q = urllib.parse.urlencode({"root": root, "path": "gone.txt"})
    here = {"root": root, "path": "gone.txt"}
    (folder[0] / "old.txt").write_bytes("Déjà vu".encode("latin-1"))
    asks = [("read.gone", f"/api/{x}?{q}", None) for x in ("preview", "fs/read", "file")]
    asks += [("read.gone", "/api/fs/reveal", here), ("save.gone", "/api/fs/save", here | {"text": "x"}),
             ("save.not_utf8", "/api/fs/save", {"root": root, "path": "old.txt", "text": "x"}),
             ("read.off_project", "/api/fs/read?" + urllib.parse.urlencode({"root": root, "path": "../x"}), None)]
    try:
        for key, url, body in asks:
            with pytest.raises(urllib.error.HTTPError) as e:
                a.api(url, body)
            r = json.loads(e.value.read())
            assert _keys(r.get("error_say")) == {key}, (url, r)
    finally:
        (folder[0] / "old.txt").unlink()


def test_a_link_to_a_file_that_is_gone_says_so_in_the_persons_language(app, folder):
    lang, a, root, _ = app
    words = (lambda n: f"نُقل {n} أو أُعيدت تسميته أو حُذف.") if lang == "ar" else (lambda n: f"{n} was moved, renamed or deleted.")
    plain = "s => s.replace(/[\\u2066-\\u2069\\u200f]/g, '')"
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, a)
        for n in ("gone.docx", "gone.png", "gone.txt", "gone.py"):
            (folder[0] / n).write_text("x = 1\n", encoding="utf-8")
            (folder[0] / n).unlink()
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, "letter.txt"])
            pg.wait_for_function("() => document.querySelector('#edTa')?.value.includes('Déjà vu')")
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, n])
            pg.wait_for_function(f"w => ({plain})(document.querySelector('#pvStage .pv-note.gone')?.innerText || '').includes(w)", arg=words(n), timeout=30000)
        pg.evaluate("([r, p]) => edReveal(r, p)", [root, "gone.docx"])
        pg.wait_for_function(f"w => ({plain})(document.querySelector('#toasts')?.innerText || '').includes(w)", arg=words("gone.docx"), timeout=30000)
        # deleted while it is open: the line above the text
        (folder[0] / "here.md").write_text("Total 4711\n", encoding="utf-8")
        pg.evaluate("([r, p]) => openPreview(r, p)", [root, "here.md"])
        pg.wait_for_function("() => document.querySelector('#edTa')?.value.includes('4711')")
        (folder[0] / "here.md").unlink()
        pg.evaluate("edCheckDisk()")
        gone = "لم يعد هذا الملف في المجلد" if lang == "ar" else "This file is gone from the folder."
        pg.wait_for_function("w => document.querySelector('#edWarn')?.innerText.includes(w)", arg=gone, timeout=30000)
        assert pg.errors == []
        b.close()


def test_a_deck_that_breaks_while_it_is_open_says_why_and_comes_back_when_it_is_whole(app, folder):
    """A turn that damages the open deck: the reason stands there instead of the old slides, and the slides are back once
    the file is whole again."""
    from pptx import Presentation
    lang, a, root, _ = app
    f = folder[0] / "talk.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "Total 4711"
    deck.save(f)
    whole = f.read_bytes()
    slide = "() => [...document.querySelectorAll('#pvStage .dv-s img.dv-img')].some(i => i.complete && i.naturalWidth)"
    try:
        with sync_api.sync_playwright() as pw:
            b, pg = new_page(pw, a)
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, f.name])
            pg.wait_for_function(slide, timeout=90000)
            f.write_bytes((folder[0] / "half.docx").read_bytes())
            pg.evaluate("([r, p]) => pvRefresh(r, [p])", [root, f.name])
            w = "لأنه تالف" if lang == "ar" else "This file is damaged"
            pg.wait_for_function("w => document.querySelector('#pvStage .pv-note')?.innerText.includes(w)", arg=w, timeout=60000)
            assert not pg.evaluate("document.querySelector('#pvp').classList.contains('dv-on')") and pg.locator("#pvStrip").is_hidden()
            assert not re.search(r"\d", pg.inner_text("#pvType"))                         # no number of slides beside it
            f.write_bytes(whole)
            pg.evaluate("([r, p]) => pvRefresh(r, [p])", [root, f.name])
            pg.wait_for_function(slide, timeout=90000)
            assert pg.errors == []
            b.close()
    finally:
        f.unlink()


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_without_the_converter_a_healthy_document_says_what_is_missing(lang, tmp_path):
    from docx import Document
    (tmp_path / "d").mkdir()
    doc = Document()
    doc.add_paragraph("Total 4711")
    doc.save(tmp_path / "d" / "good.docx")
    a = App(tmp_path, 20714, 20715, extra_env={"MH_TEST_UI_LANG": lang, "MH_SOFFICE": "", "MH_ALLOW_SYSTEM_SOFFICE": "0"})
    try:
        root = a.api("/api/projects", {"action": "add", "path": str(tmp_path / "d")})["projects"][0]["path"]
        with sync_api.sync_playwright() as pw:
            b, pg = new_page(pw, a)
            pg.evaluate("([r, p]) => openPreview(r, p)", [root, "good.docx"])
            pg.wait_for_selector("#pvStage .pv-note:not(.busy)")
            said = re.sub("[\u2066-\u2069\u200f]", "", pg.inner_text("#pvStage"))
            assert said.startswith("معاينة ملفات .docx تحتاج إلى LibreOffice" if lang == "ar" else "Previewing .docx files needs LibreOffice"), said
            b.close()
    finally:
        a.stop()


def test_a_conversion_that_takes_too_long_says_so(tmp_path, monkeypatch):
    import engines.forge.common as C
    from meshpool_harness import office_runtime

    def slow(*_a, **k):
        raise subprocess.TimeoutExpired("soffice", k["timeout"])
    monkeypatch.setattr(C, "soffice_convert", slow)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: "soffice")
    monkeypatch.setattr(P, "_dir", lambda: tmp_path)
    f = tmp_path / "talk.odp"
    f.write_bytes(b"x")
    P._convert_job(f, P._key(f))
    got = P._office_state(f)
    assert got["state"] == "error" and shown([got["error_say"]], "ar")[0].startswith("استغرق تحويل \u2066talk.odp\u2069 وقتًا أطول")
    assert shown([got["error_say"]], "en") == [got["error"]]
