"""A PDF of slides as a deck, beyond the first cases of test_bring_pdf_deck.py: good decks of different looks raise nothing, planted
faults are caught on every look, LibreOffice's own faults too, and whatever goes wrong leaves one plain sentence and no half file."""
import errno
import hashlib
import json
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

import pytest

from meshpool_harness import convert_notes, docfigures, lo_session, office_runtime, pdf_deck
from tests import bring_files as BF

pytest.importorskip("reportlab")
needs_office = pytest.mark.skipif(not office_runtime.find_soffice(), reason="no LibreOffice")
TECH = re.compile(r"Error\b|Exception|Traceback|/tmp/|\.part|soffice|None\b|—|[A-Z]{12}")


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _pictures(p):
    from pptx import Presentation
    return [[s for s in sl.shapes if s.shape_type == 13] for sl in Presentation(str(p)).slides]


# ---------------------------------------------------------------- good decks
def _office_pdf(folder: Path, arabic: bool) -> Path:
    BF.office_deck(folder / "office.pptx", arabic)
    return pdf_deck._office(folder / "office.pptx", "pdf")


GOOD = {"dark": (BF.dark_deck, 3), "pictures only": (BF.pictures_deck, 3), "mixed sizes": (BF.mixed_deck, 5), "turned and cropped": (BF.turned_deck, 6),
        "fonts not in it": (BF.far_fonts_deck, 4), "busy": (BF.busy_deck, 3), "4:3": (lambda p: BF.deck(p, 4, (720, 540)), 4),
        "from PowerPoint": (None, 3), "Arabic": (None, 3), "a report": (lambda p: BF.contract(p, 3), 3)}


@needs_office
@pytest.mark.parametrize("look", GOOD)
def test_a_good_deck_raises_nothing(tmp_path, look):
    make, n = GOOD[look]
    if make:
        make(src := tmp_path / "deck.pdf")
    else:
        src = _office_pdf(tmp_path, look == "Arabic")
    before = _sha(src)
    made = pdf_deck.make(src, tmp_path / "out.pptx")
    assert (made.pages, made.faults, made.pictures, made.wordless, made.unsure) == (n, {}, [], [], []), look
    assert _sha(src) == before and not TECH.search(made.said), made.said
    assert made.scans == ([1, 2, 3] if look == "pictures only" else []) and ("shapes" in made.said) == (look != "pictures only")
    from pptx import Presentation
    prs = Presentation(str(tmp_path / "out.pptx"))
    assert len(prs.slides) == n and prs.slide_width > 0
    with zipfile.ZipFile(tmp_path / "out.pptx") as z:
        assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
    if look not in ("pictures only",):
        assert all(any(s.has_text_frame and s.text_frame.text.strip() for s in sl.shapes) for sl in prs.slides)
    assert not [x for x in os.listdir(tmp_path) if x.endswith(".part") or x.startswith(".")]


# ---------------------------------------------------------------- planted faults
def _words(s):
    return s.text_frame.text if s.has_text_frame else ""


def _title(sl):
    return max((s for s in sl.shapes if _words(s).strip()), key=lambda s: max(r.font.size or 0 for p in s.text_frame.paragraphs for r in p.runs))


def _drop(s):
    s._element.getparent().remove(s._element)


def _runs(s):
    return [r for p in s.text_frame.paragraphs for r in p.runs]


def _size(k):
    def go(sl):
        for r in _runs(_title(sl)):
            r.font.size = int(r.font.size * k)
    return go


def _ink(color):
    def go(sl):
        from pptx.dml.color import RGBColor
        for r in _runs(_title(sl)):
            r.font.color.rgb = RGBColor.from_string(color)
    return go


def _box(x, y, w, h, color="000000"):
    def go(sl):
        from pptx.dml.color import RGBColor
        from pptx.util import Pt
        b = sl.shapes.add_shape(1, Pt(x), Pt(y), Pt(w), Pt(h))
        b.fill.solid()
        b.fill.fore_color.rgb = RGBColor.from_string(color)
        b.line.fill.background()
    return go


def _moved(dx, dy):
    def go(sl):
        from pptx.util import Pt
        t = _title(sl)
        t.left, t.top = t.left + Pt(dx), t.top + Pt(dy)
    return go


def _digit(sl):
    r = next(r for s in sl.shapes if s.has_text_frame for r in _runs(s) if re.search(r"[1-9]", r.text))
    r.text = re.sub(r"[1-9]", lambda m: str(int(m.group()) % 9 + 1), r.text, count=1)


def _smallest_words(sl):
    _drop(min((s for s in sl.shapes if _words(s).strip()), key=lambda s: len(_words(s).strip())))


def _photo_gone(sl):
    """Whatever is drawn largest on the page, the ground aside: a photo, or the tallest bar."""
    from pptx.util import Pt
    _drop(max((s for s in sl.shapes if not _words(s).strip() and s.width < Pt(900)), key=lambda s: s.width * s.height))


FAULTS = {"the title is gone": lambda sl: _drop(_title(sl)), "a label is gone": _smallest_words, "the title is too big": _size(1.5),
          "the title is too small": _size(0.65), "a black box": _box(600, 200, 200, 100, "FF0000"), "a small box": _box(860, 60, 26, 26, "FF00FF"),
          "the title is covered": _box(30, 20, 700, 60, "777777"), "the title is moved": _moved(120, 0), "the title is lower": _moved(0, 45),
          "a figure is another": _digit, "a picture or bar is gone": _photo_gone}


def _three_looks(folder: Path) -> Path:
    """One page of each of three looks, each as often as there are faults and once more with nothing wrong."""
    from pypdf import PdfReader, PdfWriter
    w, n = PdfWriter(), len(FAULTS) + 1
    BF.deck(folder / "a.pdf", 1)
    BF.dark_deck(folder / "b.pdf")
    arabic = _office_pdf(folder, True)
    for p in (folder / "a.pdf", folder / "b.pdf", arabic):
        page = PdfReader(str(p)).pages[0]
        for _ in range(n):
            w.add_page(page)
    w.write(str(folder / "looks.pdf"))
    return folder / "looks.pdf"


@needs_office
def test_every_planted_fault_is_caught_on_three_looks_and_nothing_else(tmp_path, monkeypatch):
    from pptx import Presentation
    src, real, names = _three_looks(tmp_path), pdf_deck._import, [*FAULTS, "nothing"]

    def bad(pdf, out, *how):
        got = real(pdf, out, *how)
        prs = Presentation(str(got))
        for i, sl in enumerate(prs.slides):
            FAULTS.get(names[i % len(names)], lambda sl: None)(sl)
        prs.save(str(got))
        return got
    monkeypatch.setattr(pdf_deck, "_import", bad)
    made = pdf_deck.make(src, tmp_path / "out.pptx")
    want = [i + 1 for i in range(made.pages) if names[i % len(names)] != "nothing"]
    missed = [(i, names[(i - 1) % len(names)], ("light", "dark", "Arabic")[(i - 1) // len(names)]) for i in set(want) ^ set(made.pictures)]
    assert not missed, (missed, made.faults)
    shots = _pictures(tmp_path / "out.pptx")
    assert [len(x) for x in shots] == [int(i + 1 in want) for i in range(made.pages)] and "1-11, 13-23, 25-35" in made.said, made.said
    one = shots[0][0]
    prs = Presentation(str(tmp_path / "out.pptx"))
    assert (one.width, one.height) == (prs.slide_width, prs.slide_height) and one.image.size[0] == pdf_deck.SHARP
    assert one._element.nvPicPr.cNvPr.get("descr") == "Page 1 of looks.pdf"


@needs_office
def test_what_libreoffice_gets_wrong_by_itself_is_caught(tmp_path):
    BF.hard_deck(tmp_path / "hard.pdf")
    made = pdf_deck.make(tmp_path / "hard.pdf", tmp_path / "hard.pptx")
    assert made.pictures == [2, 3, 4], made.faults
    BF.numbered_letters(tmp_path / "numbers.pdf")
    made = pdf_deck.make(tmp_path / "numbers.pdf", tmp_path / "numbers.pptx")
    assert made.pictures == [1, 2] and set(made.faults.values()) == {"letters"} and "every slide is a picture" in made.said and "shapes" not in made.said


@needs_office
def test_a_deck_of_a_design_tool_keeps_its_curves_and_names_the_page_that_is_wrong(tmp_path):
    pytest.importorskip("fontTools")
    BF.curves_deck(tmp_path / "menu.pdf")
    made = pdf_deck.make(tmp_path / "menu.pdf", tmp_path / "menu.pptx")
    assert made.pictures == [3] and made.scans == [] and "Page 3 did not come out well" in made.said, (made.faults, made.said)
    assert made.wordless == [1] and "can't be edited as text: 1." in made.said
    assert [len(x) for x in _pictures(tmp_path / "menu.pptx")] == [0, 1, 1]


# ---------------------------------------------------------------- what can go wrong, and what is left then
@pytest.fixture
def folder(tmp_path):
    """A folder with one PDF in it, and a check that nothing else came."""
    d = tmp_path / "Deal room"
    d.mkdir()
    BF.deck(d / "deck.pdf", 3)
    return d


def _fails(folder: Path, src: str = "deck.pdf", **how) -> pdf_deck.DeckError:
    before = {x.name: _sha(x) for x in folder.iterdir()}
    with pytest.raises(pdf_deck.DeckError) as e:
        pdf_deck.make(folder / src, folder / "out.pptx", **how)
    assert {x.name: _sha(x) for x in folder.iterdir()} == before, "something was left or changed"
    assert not TECH.search(str(e.value)) and str(e.value).endswith("."), str(e.value)
    return e.value


@needs_office
def test_a_stop_ends_it_at_every_step(folder):
    """At the first check of each place in the code that asks: how often a waiting place asks depends on the machine's speed."""
    def place():
        f, out = sys._getframe(2), []
        while f:
            if f.f_code.co_filename == pdf_deck.__file__:
                out.append((f.f_code.co_name, f.f_lineno))
            f = f.f_back
        return tuple(out)
    asked = []
    pdf_deck.make(folder / "deck.pdf", folder.parent / "all.pptx", stopped=lambda: asked.append(place()))
    places = list(dict.fromkeys(asked))
    assert len(places) >= 4, places
    for at in places:
        said = _fails(folder, stopped=lambda: place() == at)
        assert said.said_key == "convert.stopped", (at, said)


def test_a_stop_does_not_wait_for_libreoffice(folder, monkeypatch):
    monkeypatch.setattr(pdf_deck, "_import", lambda *a: time.sleep(8))
    t0 = time.monotonic()
    said = _fails(folder, stopped=lambda: time.monotonic() - t0 > 0.5)
    assert said.said_key == "convert.stopped" and time.monotonic() - t0 < 4


@needs_office
@pytest.mark.parametrize("shared, kept", [("1", "0"), ("0", "1"), ("0", "0")], ids=["shared", "kept", "a run of its own"])
def test_it_works_through_each_way_libreoffice_is_run(folder, monkeypatch, shared, kept):
    monkeypatch.setenv("MH_LO_SHARED", shared)
    monkeypatch.setenv("MH_LO_RESIDENT", kept)
    runs = []
    from meshpool_harness import lo_run
    one = lo_run.run_soffice
    monkeypatch.setattr(lo_run, "run_soffice", lambda cmd, *a, **k: runs.append(cmd) or one(cmd, *a, **k))
    try:
        made = pdf_deck.make(folder / "deck.pdf", folder / "out.pptx")
    finally:
        lo_session.close_all()
    assert made.pages == 3 and not made.faults and not made.unsure
    mine = [c for c in runs if "--convert-to" in c]
    assert bool(mine) == (shared == kept == "0"), mine
    if mine:
        assert "--infilter=impress_pdf_import" in mine[0] and "--infilter=impress_pdf_import" not in mine[1]


def test_no_libreoffice_no_time_and_a_libreoffice_that_fails(folder, monkeypatch):
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: "")
    assert "LibreOffice" in str(_fails(folder)) and "Reinstall meshpool" in str(_fails(folder))
    monkeypatch.undo()
    assert _fails(folder, exe="/usr/bin/true", ends=time.monotonic() + 3).said_key == "convert.slow"
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: None)
    from types import SimpleNamespace

    from meshpool_harness import lo_run
    monkeypatch.setattr(lo_run, "run_soffice", lambda cmd, *a, **k: SimpleNamespace(returncode=77, stdout="", stderr="Error: /tmp/x source file could not be loaded"))
    said = _fails(folder, exe="/usr/bin/true")
    assert said.said_key == "convert.failed" and said.again

    def late(cmd, left, *a, **k):
        import subprocess
        raise subprocess.TimeoutExpired(cmd, left)
    monkeypatch.setattr(lo_run, "run_soffice", late)
    assert _fails(folder, exe="/usr/bin/true").said_key == "convert.slow"


def test_locked_cut_empty_and_gone_files_say_why(folder):
    BF.locked(folder / "locked.pdf")
    (folder / "half.pdf").write_bytes((b := (folder / "deck.pdf").read_bytes())[:len(b) // 2])
    (folder / "empty.pdf").write_bytes(b"")
    (folder / "noise.pdf").write_bytes(b"%PDF-1.7\n" + os.urandom(5000))
    assert "password" in str(_fails(folder, "locked.pdf"))
    for n in ("half.pdf", "empty.pdf", "noise.pdf", "gone.pdf"):
        assert n in str(_fails(folder, n)), n


@needs_office
def test_a_full_disk_or_a_folder_that_cannot_be_written_leaves_nothing(folder, monkeypatch):
    real = shutil.copyfile

    def full(a, b, **k):
        if str(b).startswith(str(folder)):
            Path(b).write_bytes(b"PK half")
            raise OSError(errno.ENOSPC, "No space left on device", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(shutil, "copyfile", full)
    assert "out.pptx" in str(e := _fails(folder)) and "disk" in str(e) and e.said_key == "convert.no_room"
    monkeypatch.setattr(shutil, "copyfile", real)
    move = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "in use", str(b))) if str(b).startswith(str(folder)) else move(a, b))
    assert "open in another program" in str(_fails(folder))


@needs_office
def test_a_file_that_was_there_stays_when_it_fails_and_is_replaced_whole_when_it_works(folder, monkeypatch):
    (folder / "out.pptx").write_bytes(b"the deck of yesterday")
    _fails(folder, stopped=lambda: True)
    pdf_deck.make(folder / "deck.pdf", folder / "out.pptx")
    assert len(_pictures(folder / "out.pptx")) == 3 and sorted(x.name for x in folder.iterdir()) == ["deck.pdf", "out.pptx"]


@needs_office
def test_pages_nobody_could_compare_are_named(folder, monkeypatch):
    monkeypatch.setattr(pdf_deck, "_drawn", lambda *a, **k: (_ for _ in ()).throw(pdf_deck.DeckError("no", again=True)))
    made = pdf_deck.make(folder / "deck.pdf", folder / "a.pptx")
    assert made.unsure == [1, 2, 3] and "could not be compared" in made.said and not made.pictures
    monkeypatch.undo()
    real, ends = pdf_deck.compare, time.monotonic() + 60

    def slow(*a):
        monkeypatch.setattr(pdf_deck.time, "monotonic", lambda: ends + 1)
        return real(*a)
    monkeypatch.setattr(pdf_deck, "compare", slow)
    made = pdf_deck.make(folder / "deck.pdf", folder / "b.pptx", ends=ends)
    assert made.unsure == [2, 3] and "no time to compare" in made.said and "2, 3" in made.said


@needs_office
def test_protected_against_changes_but_open_to_read_is_no_lock(folder):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(str(folder / "deck.pdf")))
    w.encrypt("", "owner-2026")
    w.write(str(folder / "sealed.pdf"))
    made = pdf_deck.make(folder / "sealed.pdf", folder / "out.pptx")
    assert made.pages == 3 and not made.faults and not made.unsure


# ---------------------------------------------------------------- through convert_document
@pytest.fixture
def office(folder, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_HOME", str(folder.parent / "home"))
    monkeypatch.setattr(O._CALL, "project", str(folder), raising=False)
    monkeypatch.setattr(O, "_CONVERTED", {}, raising=False)
    return O


@needs_office
def test_a_signed_a_misnamed_and_a_report_pdf_say_so(folder, office):
    BF.signed(folder / "signed.pdf")
    was = _sha(folder / "signed.pdf")
    said, failed = office.convert_document("signed.pdf", "pptx")
    assert not failed and "signature does not cover the new file" in said and _sha(folder / "signed.pdf") == was, said
    assert "signature" not in office.convert_document("deck.pdf", "pptx")[0]
    shutil.copy(folder / "deck.pdf", folder / "really a pdf.pptx")
    was = _sha(folder / "really a pdf.pptx")
    said, failed = office.convert_document("really a pdf.pptx", "pptx")
    new = Path(re.search(r"Saved: (.+\.pptx)", said)[1])
    assert not failed and new.name != "really a pdf.pptx" and len(_pictures(new)) == 3 and _sha(folder / "really a pdf.pptx") == was, said
    BF.contract(folder / "contract.pdf", 3)
    said, failed = office.convert_document("contract.pdf", "pptx")
    assert not failed and "make_deck" in said and "make_deck" not in said.split("Tell the user: ")[1].split("\n")[0], said


@needs_office
def test_asked_twice_it_replaces_its_own_deck_only(folder, office):
    for _ in range(2):
        said, failed = office.convert_document("deck.pdf", "pptx")
        assert not failed and said.startswith(f"Saved: {folder / 'deck.pptx'}"), said
    assert sorted(x.name for x in folder.iterdir()) == ["deck.pdf", "deck.pptx"]
    (folder / "deck.pptx").write_bytes(b"changed by the person")
    said, failed = office.convert_document("deck.pdf", "pptx")
    assert not failed and (folder / "deck.pptx").read_bytes() == b"changed by the person" and "deck.pptx" not in said.split("\n")[0].split("/")[-1], said


def test_other_formats_are_refused_with_what_a_pdf_can_become(folder, office):
    said, failed = office.convert_document("deck.pdf", "xlsx")
    assert failed and all(x in said for x in ("pptx", "docx", "png", "xlsx")) and sorted(x.name for x in folder.iterdir()) == ["deck.pdf"]


def test_every_sentence_is_in_both_languages_with_the_same_values():
    ui = Path(pdf_deck.__file__).parent / "ui" / "strings"
    en, ar = (json.loads((ui / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    src = "".join(Path(m.__file__).read_text(encoding="utf-8") for m in (pdf_deck, convert_notes))
    used = set(re.findall(r'"(convert\.[a-z_]+)"', src))
    assert used == {k for k in en if k.startswith("convert.")} == {k for k in ar if k.startswith("convert.")}
    for k in used:
        assert set(re.findall(r"\{\w+\}", en[k])) == set(re.findall(r"\{\w+\}", ar[k])) and "—" not in en[k] + ar[k] and re.search("[\u0600-\u06ff]", ar[k])
    made = [pdf_deck._words(*a) for a in (
        (6, [], [], [], []), (6, [2], [], [], []), (6, [2, 5], [1], [6], [3]), (6, [1, 2, 3, 4, 5, 6], [], [], []), (2, [], [1, 2], [], []), (2, [], [], [], [1, 2]))]
    for said in made:                                                      # what the model reads is what the page shows in English
        assert "".join(en[k].format(**v) if k else t for t, k, v in said.bits) == str(said)
    assert pdf_deck._pages([2, 5, 7, 8, 10, 11, 12]) == "2, 5, 7, 8, 10-12"


# ---------------------------------------------------------------- pages that lie on their head or side
@needs_office
def test_pages_on_their_head_or_side_become_upright_slides(tmp_path):
    """The slides lay as the pages did: a deck scanned or printed upside down was a deck of text boxes at 180 degrees. Page 4 lies on its
    side by the way it is drawn, not by the PDF's mark; page 5 is right and stays."""
    import io

    from pptx import Presentation
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf.generic import RectangleObject
    b = io.BytesIO()
    BF.deck(b, 5)
    w = PdfWriter(clone_from=PdfReader(b))
    for i, turn in enumerate((90, 180, 270)):
        w.pages[i].rotate(turn)
    side = w.pages[3]
    side.add_transformation(Transformation().rotate(90).translate(540, 0))
    for box in ("mediabox", "cropbox"):
        setattr(side, box, RectangleObject((0, 0, 540, 960)))
    w.write(str(src := tmp_path / "head.pdf"))
    before = _sha(src)
    made = pdf_deck.make(src, tmp_path / "out.pptx")
    assert not made.faults and _sha(src) == before
    prs = Presentation(str(tmp_path / "out.pptx"))
    assert prs.slide_width > prs.slide_height
    for sl in prs.slides:
        said = [s for s in sl.shapes if _words(s).strip()]
        assert len(said) > 3 and all(round(s.rotation) % 360 == 0 for s in said)
        assert _title(sl).top < prs.slide_height * 0.2


def test_a_page_with_words_on_its_side_is_not_turned(tmp_path):
    """An axis title, a stamp in the margin, a page with no words: they stay as they are."""
    from reportlab.pdfgen import canvas

    from meshpool_harness import pdfium_lock as PL
    c = canvas.Canvas(str(tmp_path / "axis.pdf"), pagesize=(960, 540))
    c.drawString(60, 480, "Revenue by branch, in millions of pounds, 2020 to 2025")
    c.saveState()
    c.rotate(90)
    c.drawString(100, -30, "Revenue in EGP m")
    c.restoreState()
    c.showPage()
    c.rotate(180)
    c.drawString(-300, -300, "Copy")
    c.showPage()
    c.rect(10, 10, 300, 200)
    c.save()
    before = _sha(tmp_path / "axis.pdf")
    pdf_deck._upright(tmp_path / "axis.pdf")
    assert _sha(tmp_path / "axis.pdf") == before
    with PL.document(tmp_path / "axis.pdf") as doc:
        assert [docfigures._turn(doc[i]) for i in range(3)] == [0, 0, 0]
