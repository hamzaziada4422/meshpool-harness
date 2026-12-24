"""Documents and data analysis failure modes (docs/dev/FAILURE_MODES_0032.md D4-D8, A3-A12) and their light resume
(docs/dev/RESUME_DESIGN.md). Stubs only: no model, no network, no LibreOffice."""
from __future__ import annotations

import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import rtl as RTL  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402

AR = "# تقرير المبيعات\n\nنما الطلب بنسبة 12.5% في 2024.\n\n| المنطقة | المبيعات |\n|---|---|\n| الرياض | 100 |\n"


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setenv("MH_CLARITY", "0")
    monkeypatch.setenv("MH_DOC_MD", "0")
    return tmp_path


def _xml(p: Path) -> str:
    return zipfile.ZipFile(p).read("word/document.xml").decode("utf-8")


# ---------- D4: right-to-left text ------------------------------------------------------------------------------------

def test_rtl_lines_are_joined_and_put_in_visual_order():
    assert RTL.is_rtl("تقرير Q3 عن المبيعات") and not RTL.is_rtl("The word سلام means peace")
    assert RTL.shape("لا") == "\ufefb"                       # lam-alef ligature
    assert RTL.shape("سلام") == "\ufeb3\ufefc\ufee1"         # initial seen, final lam-alef, isolated meem
    v = RTL._reorder(RTL.shape("النمو 12.5% في 2024"), True)
    assert v.startswith("2024 ") and "12.5%" in v            # numbers keep their own order
    assert RTL._reorder("שלום (עולם)", True) == "(םלוע) םולש"  # brackets mirrored
    assert RTL._reorder("The word סלם here", False) == "The word םלס here"


def test_rtl_wrap_breaks_lines_in_reading_order():
    lines = RTL.wrap("אחת שתיים שלוש ארבע", lambda t: len(t), 10)
    assert lines == [RTL.visual("אחת שתיים"), RTL.visual("שלוש ארבע")]


def test_an_arabic_document_reads_from_the_right(proj):
    msg, err = O.make_document(AR + "\n- **نقطة** أولى\n", "ar.docx")
    assert not err, msg
    x = _xml(proj / "ar.docx")
    assert x.count("<w:bidi/>") >= 3 and "<w:rtl/>" in x and "<w:bidiVisual/>" in x and "<w:bCs/>" in x
    from docx import Document
    d = Document(str(proj / "ar.docx"))
    assert d.paragraphs[0].style.name.startswith("Heading")
    assert d.paragraphs[0]._p.pPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bidi") is not None


def test_an_english_document_gets_no_rtl_marks(proj):
    msg, err = O.make_document("# Plan\n\nThe word سلام means peace.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", "en.docx")
    assert not err, msg
    x = _xml(proj / "en.docx")
    assert "<w:bidi/>" not in x and "bidiVisual" not in x
    assert "<w:rtl/>" in x                                    # only the run with the Arabic word


def test_an_arabic_pdf_draws_joined_letters_right_to_left(proj):
    msg, err = O.make_pdf(AR, "ar.pdf")
    assert not err, msg
    from pypdf import PdfReader
    raw = PdfReader(str(proj / "ar.pdf")).pages[0].extract_text()
    assert any("\ufb50" <= c <= "\ufeff" for c in raw), raw       # drawn in joined shapes, not loose letters
    import pypdfium2
    text = pypdfium2.PdfDocument(str(proj / "ar.pdf"))[0].get_textpage().get_text_range()
    # a reader that puts the drawn line back in reading order gets the sentence as written: drawn left to right in
    # logical order it would come back reversed
    assert "نما الطلب بنسبة 12.5% في" in text and "2024" in text and "تقرير المبيعات" in text, text


def test_the_arabic_pdf_font_has_the_joined_shapes(monkeypatch):
    monkeypatch.setattr(O, "_PDF_FONTS", {})
    reg, _ = O._pdf_font("مرحبا")
    from reportlab.pdfbase import pdfmetrics
    f = pdfmetrics.getFont(reg)
    assert all(c in f.face.charToGlyph for c in (0xFE8E, 0xFEFB)), reg


# ---------- D5: pictures in Word ---------------------------------------------------------------------------------------

def test_markdown_pictures_are_embedded_and_missing_ones_said(proj):
    from PIL import Image
    Image.new("RGB", (3000, 600), "navy").save(proj / "chart.png")
    (proj / "img").mkdir()
    Image.new("RGB", (100, 100), "red").save(proj / "img" / "logo.webp")
    md = "# Sales\n\n![Revenue](chart.png)\n\n![Logo](img/logo.webp)\n\n![Gone](missing.png)\n\nText after.\n"
    msg, err = O.make_document(md, "pics.docx")
    assert not err, msg
    assert "missing.png (not found)" in msg and "chart.png" not in msg and "logo.webp" not in msg
    from docx import Document
    d = Document(str(proj / "pics.docx"))
    assert len(d.inline_shapes) == 2
    assert d.inline_shapes[0].width <= d.sections[0].page_width - d.sections[0].left_margin - d.sections[0].right_margin
    assert 'descr="Revenue"' in _xml(proj / "pics.docx")
    assert "Text after." in [p.text for p in d.paragraphs]


def test_a_picture_outside_the_project_is_left_out(proj, tmp_path_factory):
    from PIL import Image
    other = tmp_path_factory.mktemp("other")
    Image.new("RGB", (40, 40), "red").save(other / "x.png")
    msg, err = O.make_document(f"# A\n\n![x]({other / 'x.png'})\n\nBody.\n", "out.docx")
    assert not err and "outside the project folder" in msg


# ---------- D6: make_pdf failures in plain words, and one retry ------------------------------------------------------

def test_a_link_with_a_quote_in_it_is_a_link_not_a_failure(proj):
    """Its paragraph used to lose its formatting ("plain text"), as the ' ended the address inside the markup."""
    msg, err = O.make_pdf("# T\n\nSee [the page](https://a.com/it's) now.\n", "f.pdf")
    assert not err, msg
    assert "plain text" not in msg and "paraparser" not in msg
    from pypdf import PdfReader
    page = PdfReader(str(proj / "f.pdf")).pages[0]
    assert "See the page now." in page.extract_text()
    assert [a.get_object()["/A"]["/URI"] for a in page["/Annots"]] == ["https://a.com/it's"]


def test_a_part_too_large_for_a_page_is_left_out_on_the_retry(proj):
    big = "| a | b |\n|---|---|\n| " + "word " * 3000 + " | x |\n"
    msg, err = O.make_pdf("# Big\n\nKept paragraph.\n\n" + big, "big.pdf")
    assert not err, msg
    assert "too large to fit on one page" in msg and "1 part left out" in msg and "LayoutError" not in msg
    from pypdf import PdfReader
    assert "Kept paragraph." in "".join(p.extract_text() for p in PdfReader(str(proj / "big.pdf")).pages)


def test_a_pdf_that_fails_twice_says_why_and_saves_nothing(proj, monkeypatch):
    monkeypatch.setattr(O, "_pdf_fit", lambda flow, aw, ah, style: (flow, 0))
    big = "| a | b |\n|---|---|\n| " + "word " * 3000 + " | x |\n"
    msg, err = O.make_pdf(big, "big.pdf")
    assert err and "could not be made: a table or picture is too large" in msg and "Nothing was saved" in msg
    assert not list(proj.glob("*.pdf"))


def test_a_tall_picture_is_scaled_to_the_page(proj):
    from PIL import Image
    Image.new("RGB", (200, 4000), "red").save(proj / "tall.png")
    msg, err = O.make_pdf("# Tall\n\n![t](tall.png)\n", "tall.pdf")
    assert not err and "left out" not in msg, msg


# ---------- D7: the MD's gate sends a document back at most twice ----------------------------------------------------

def test_the_md_gate_stops_after_two_rounds(proj, monkeypatch):
    monkeypatch.setenv("MH_DOC_MD", "1")
    from engines.review import doc_md
    monkeypatch.setattr(doc_md, "grade", lambda p, **kw: {"fails": [{"rule": "W5"}]})
    monkeypatch.setattr(doc_md, "fix_text", lambda res: "- W5: give a source for 12%")
    monkeypatch.setattr(O._CALL, "asked", "write the memo", raising=False)
    monkeypatch.setattr(O, "_MD_ROUNDS", {})
    notes = [O.make_document("# Memo\n\nSales grew 12%.\n", "memo.docx")[0] for _ in range(3)]
    assert "save again with make_document" in notes[0] and "save again with make_document" in notes[1]
    assert "after 2 rounds" in notes[2] and "Do not save" in notes[2] and "save again with make_document" not in notes[2]
    assert len(list(proj.glob("*.docx"))) == 1                  # each round replaced its own file


# ---------- D8: convert_document answers within one deadline --------------------------------------------------------

def test_convert_document_shares_one_deadline_between_its_attempts(proj, monkeypatch):
    from docx import Document
    from meshpool_harness import lo_session
    Document().save(str(proj / "a.docx"))
    monkeypatch.setattr(O, "_soffice", lambda: "/no/soffice")
    monkeypatch.setattr(O, "CONVERT_TIMEOUT", 2)
    monkeypatch.setattr(O, "CONVERT_MIN_TRY", 1)
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: time.sleep(1.5))   # the kept LibreOffice hangs
    ran = []
    monkeypatch.setattr(O, "_run_soffice", lambda cmd, timeout: ran.append(timeout))
    msg, err = O.convert_document("a.docx", "pdf")
    assert err and "took longer than 2 seconds" in msg and not ran           # no second full-length try
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: time.sleep(0.2))
    import subprocess

    def one_off(cmd, timeout):
        ran.append(timeout)
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(O, "_run_soffice", one_off)
    msg, err = O.convert_document("a.docx", "pdf")
    assert err and ran and ran[0] <= 1.85                                    # only the time that is left


def test_the_shared_and_kept_libreoffice_share_the_deadline(monkeypatch, tmp_path):
    from meshpool_harness import lo_session, lo_shared
    monkeypatch.setattr(lo_shared, "enabled", lambda: True)
    monkeypatch.setattr(lo_shared, "convert", lambda *a, **k: time.sleep(0.5))
    monkeypatch.setattr(lo_session, "enabled", lambda: True)
    got = []

    class S:
        def convert(self, *a):
            got.append(a[-1])
    monkeypatch.setattr(lo_session, "session", lambda exe: S())
    lo_session.convert("soffice", str(tmp_path / "a.docx"), "pdf", str(tmp_path), timeout=10)
    assert got and got[0] <= 9.55


# ---------- the clarity call is kept, so a repeated call skips it ----------------------------------------------------

def test_make_documents_proofreading_is_read_back_on_a_repeated_call(proj, monkeypatch):
    monkeypatch.setenv("MH_CLARITY", "1")
    calls = []

    def review(md, client, main_model=None, task_id="", typos=True):
        calls.append(md)
        return md.replace("teh", "the"), {"model": "small", "changed": True, "edits": [{"fixes": [["teh", "the"]]}]}
    import engines.forge.clarity as CL
    monkeypatch.setattr(CL, "review_markdown", review)
    monkeypatch.setattr("meshpool_harness.core.client.LiveClient", lambda *a, **k: object())
    m1, _ = O.make_document("# Memo\n\nteh plan is ready.\n", "memo.docx")
    m2, _ = O.make_document("# Memo\n\nteh plan is ready.\n", "memo2.docx")
    assert len(calls) == 1 and "teh to the" in m1 and "teh to the" in m2
    from docx import Document
    assert "the plan is ready." in [p.text for p in Document(str(proj / "memo2.docx")).paragraphs]
    O.make_document("# Memo\n\nAnother text.\n", "memo3.docx")
    assert len(calls) == 2                                                   # another text is proofread


def test_a_failed_proofreading_is_not_kept(proj, monkeypatch):
    monkeypatch.setenv("MH_CLARITY", "1")
    calls = []
    import engines.forge.clarity as CL
    monkeypatch.setattr(CL, "review_markdown", lambda md, c, **k: (calls.append(1), (md, {}))[1])
    monkeypatch.setattr("meshpool_harness.core.client.LiveClient", lambda *a, **k: object())
    O.make_document("# A\n\nSame.\n", "a.docx")
    O.make_document("# A\n\nSame.\n", "b.docx")
    assert len(calls) == 2


# ---------- data analysis --------------------------------------------------------------------------------------------

from engines.data import chartfont as CF  # noqa: E402
from engines.data import engine as DE  # noqa: E402
from engines.data import sources as SRC  # noqa: E402
from engines.data.checks import without_quotes  # noqa: E402


class _WS:
    def __init__(self, log=""):
        self.log = log

    def all_output(self):
        return self.log


def test_quoted_words_are_not_held_to_the_readability_rule():
    quote = "we basically had to leverage a holistic and robust paradigm across every single store in the region"
    src = {"i1.txt": f"P3: {quote} last year."}
    ans = f'Stores struggled. One manager said "{quote}". Sales fell.'
    assert DE.make_check(src)(ans, [], _WS()) is None
    assert "a quote" in without_quotes(ans) and "leverage" not in without_quotes(ans)
    bad = DE.make_check(src)("We must leverage a holistic plan.", [], _WS())
    assert bad and "jargon" in bad                                           # the analyst's own words still are


def test_an_arabic_question_mark_ends_a_sentence():
    from meshpool_harness.core.readability import sentences
    s = sentences("هل نما الطلب في السوق؟ نعم نما الطلب بسرعة كبيرة. ما السبب الرئيسي لذلك؟ الأسعار المنخفضة جدا هنا")
    assert s[0] == "هل نما الطلب في السوق؟" and len(s) == 4
    assert len(sentences("قال المدير ذلك أمس ۔ ثم غادر المكتب مبكرا")) == 2


def test_utf16_and_cp1252_text_sources_are_decoded(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes("\ufeffThe café was busy every day.".encode("utf-16-le"))
    b.write_bytes("Price rose to €5 – a “big” change.".encode("cp1252"))
    got = SRC.load_sources([str(a), str(b)])
    assert got["a.txt"].strip() == "The café was busy every day."
    assert got["b.txt"] == "Price rose to €5 – a “big” change."
    from engines.data.checks import check_quotes
    assert not check_quotes('She said "the café was busy every day".', got)


def test_long_documents_are_read_in_parts_not_cut(tmp_path, monkeypatch):
    pdf = tmp_path / "long.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    from meshpool_harness import docread as DR
    asked = []

    def extract(p, max_chars=DR.MAX, pages=None, ocr="auto", **k):
        asked.append((pages, ocr, max_chars))
        return f"# long.pdf\npart {pages}"
    monkeypatch.setattr(DR, "extract", extract)
    monkeypatch.setattr(SRC, "_pdf_pages", lambda p: 130)
    text = SRC.load_source(pdf)
    assert [a[0] for a in asked] == ["1-40", "41-80", "81-120", "121-130"]
    assert all(o == "auto" and m > DR.MAX for _, o, m in asked)             # OCR on, nothing cut at 200k
    assert "part 121-130" in text


def test_scanned_and_picture_sources_are_read_with_ocr(tmp_path, monkeypatch):
    from PIL import Image
    img = tmp_path / "note.png"
    Image.new("RGB", (20, 20)).save(img)
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    from meshpool_harness import docread as DR
    seen = []
    monkeypatch.setattr(DR, "extract", lambda p, **k: (seen.append((Path(p).name, k.get("ocr"))), "Text in the image")[1])
    monkeypatch.setattr(SRC, "_pdf_pages", lambda p: 3)
    got = SRC.load_sources([str(img), str(pdf)])
    assert set(got) == {"note.png", "scan.pdf"} and seen == [("note.png", "auto"), ("scan.pdf", "auto")]
    monkeypatch.setattr(DR, "extract", lambda p, **k: "Could not read scan.pdf: broken")
    assert SRC.load_sources([str(pdf)]) == {}


def test_the_loaded_sources_are_a_checkpoint_step(tmp_path, monkeypatch):
    f = tmp_path / "i.txt"
    f.write_text("P1: it was fine.", encoding="utf-8")
    n = []
    real = SRC.load_sources
    monkeypatch.setattr(SRC, "load_sources", lambda files: (n.append(1), real(files))[1])
    monkeypatch.delenv("MH_RESUME", raising=False)
    first = DE._sources(str(tmp_path), [str(f)])
    monkeypatch.setenv("MH_RESUME", "1")
    again = DE._sources(str(tmp_path), [str(f)])
    assert first == again == {"i.txt": "P1: it was fine."} and len(n) == 1  # the resumed run read the step back
    f.write_text("P1: it changed.", encoding="utf-8")
    os.utime(f, ns=(time.time_ns() + 10**9,) * 2)
    assert DE._sources(str(tmp_path), [str(f)]) == {"i.txt": "P1: it changed."} and len(n) == 2
    steps = (tmp_path / ".checkpoint" / "steps.jsonl").read_text().splitlines()
    assert json.loads(steps[0])["step"] == "sources"


def test_python_runs_on_meshpools_own_interpreter_on_windows(monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "find_bash", lambda: "C:/Program Files/Git/bin/bash.exe")
    exe = sys.executable.replace("\\", "/")
    out = DE.own_python("cd x && python analysis.py; py -3 b.py | python3 -c 'print(1)'", windows=True)
    assert out.count(exe) == 3 and out.startswith(f"cd x && {exe} analysis.py; {exe} b.py | {exe} -c")
    assert DE.own_python("python analysis.py", windows=False) == "python analysis.py"
    assert DE.own_python("pythonista run.py", windows=True) == "pythonista run.py"
    monkeypatch.setattr(C, "find_bash", lambda: None)
    assert DE.own_python("python a.py", windows=True) == f"& '{sys.executable}' a.py"


def test_the_data_workspace_rewrites_the_commands_it_runs(tmp_path, monkeypatch):
    got = []
    monkeypatch.setattr(DE, "own_python", lambda c: (got.append(c), "echo rewritten")[1])
    ws = DE.DataWorkspace(str(tmp_path), str(tmp_path / ".run"))
    out = ws.bash("python analysis.py")
    assert got == ["python analysis.py"] and "rewritten" in out


def test_chart_labels_drawn_as_boxes_reject_the_answer():
    warn = ("analysis.py:12: UserWarning: Glyph 20013 (\\N{CJK UNIFIED IDEOGRAPH-4E2D}) missing from font(s) "
            "DejaVu Sans.\n  fig.savefig('c.png')\n")
    log = f"\n$ python analysis.py\n[exit 0]\n{warn}\n$ python other.py\n[exit 0]\nok\n"
    assert CF.missing_glyphs(log) == ["python analysis.py"]
    res = DE.make_check({})("Done.", [], _WS(log))
    assert res and "chart_font" in res and "chartfont import setup" in res
    fixed = log + "\n$ python analysis.py\n[exit 0]\nsaved c.png\n"
    assert CF.missing_glyphs(fixed) == [] and DE.make_check({})("Done.", [], _WS(fixed)) is None


def test_chart_font_setup_adds_fallbacks_behind_the_default(monkeypatch, tmp_path):
    pytest.importorskip("matplotlib")
    own = Path(DE.ROOT) / "engines" / "forge" / "fonts" / "NotoSansArabic-Regular.ttf"
    monkeypatch.setattr(CF, "CANDIDATES", [own, tmp_path / "missing.ttc"])
    fams = CF.setup()
    from matplotlib import rcParams
    assert fams[0] == "DejaVu Sans" and len(fams) == 2 and rcParams["font.sans-serif"][:2] == fams
    assert rcParams["font.family"] == fams                                  # named, so each glyph falls back


def test_a_cjk_data_file_asks_for_the_chart_font(tmp_path):
    f = tmp_path / "regions.csv"
    f.write_text("region,sales\n华东,10\n", encoding="utf-8")
    assert DE._data_needs_fallback([str(f)]) and not DE._data_needs_fallback([str(tmp_path / "none.csv")])
    assert CF.needs_fallback("销售") and not CF.needs_fallback("مبيعات")


# ---------- A12: a retry of a failed analysis runs again -------------------------------------------------------------

@pytest.fixture()
def jobs():
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    yield OJ.JOBS
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def _finished(engine, root, ok, scope):
    jid = OJ.new_job(engine, "Analyse sales.csv", [], root, scope=scope)
    j = OJ.JOBS[jid]
    chart = Path(root) / f"chart-{jid}.png"
    chart.write_bytes(b"png")
    j.update(done=time.time(), result={"ok": ok, "steps": [{"ok": ok, "answer": "x"}]}, delivered=[str(chart)])
    OJ._write_record(jid)
    return jid


def test_a_failed_analysis_is_built_again_not_handed_back(tmp_path, jobs):
    bad = _finished("data", tmp_path, False, "chat-a12")
    jid, how = OJ.start("data", "Analyse sales.csv", [], tmp_path, scope="chat-a12")
    assert jid != bad and how == ""
    good = _finished("data", tmp_path, True, "chat-a12b")
    assert OJ.start("data", "Analyse sales.csv", [], tmp_path, scope="chat-a12b") == (good, "done")
    deck = _finished("slides", tmp_path, False, "chat-a12c")              # decks keep their old rule
    assert OJ.start("slides", "Analyse sales.csv", [], tmp_path, scope="chat-a12c") == (deck, "done")


def test_a_failed_analysis_read_back_by_a_new_server_is_not_finished(tmp_path, jobs):
    bad = _finished("data", tmp_path, False, "chat-a12d")
    OJ.JOBS.pop(bad)                                                        # another server's job: only its record
    st, rec = OJ.disk_job("chat-a12d", engine="data", request="Analyse sales.csv", paths=[])
    assert st == "ended" and rec["id"] == bad
