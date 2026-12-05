"""The deck check and the picture step do the same work once: rules.yaml is parsed once, a picture or a page that
looks the same as before is not encoded or measured again, and the results are the same as when everything is done
fresh. The counters (RULES_PARSES, PNG_ENCODES, PAGES_ANALYSED) are what the saved work is measured with."""
import json
import os
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")

import yaml  # noqa: E402

from engines.forge import common as C  # noqa: E402
from engines.forge import render_qa as RQ  # noqa: E402
from engines.forge import review as RV  # noqa: E402


def _office() -> bool:
    try:
        return bool(C.find_soffice())
    except Exception:  # noqa: BLE001
        return False


needs_office = pytest.mark.skipif(not _office(), reason="LibreOffice is not installed")


# ------------------------------------------------------------------ rules.yaml
def test_rules_are_parsed_once_and_equal_a_fresh_parse():
    C.load_rules()
    before = C.RULES_PARSES[0]
    for _ in range(12):
        got = C.load_rules()
    assert C.RULES_PARSES[0] == before
    assert got == yaml.safe_load((C.HERE / "rules.yaml").read_text())


def test_rules_callers_cannot_change_what_the_next_caller_gets():
    a = C.load_rules()
    a["pptx"]["text_fit"] = "changed"
    a["extra"] = 1
    b = C.load_rules()
    assert b["pptx"]["text_fit"] != "changed" and "extra" not in b


def test_rules_override_is_merged_over_the_cached_file():
    base = C.load_rules()
    got = C.load_rules({"pptx": {"text_fit": {"marker": 7}}})
    assert got["pptx"]["text_fit"]["marker"] == 7
    assert C.load_rules() == base


def test_rules_are_read_again_when_the_file_changes(tmp_path, monkeypatch):
    (tmp_path / "rules.yaml").write_text("a: 1\n")
    monkeypatch.setattr(C, "HERE", tmp_path)
    assert C.load_rules() == {"a": 1}
    st = (tmp_path / "rules.yaml").stat()
    (tmp_path / "rules.yaml").write_text("a: 22\n")
    os.utime(tmp_path / "rules.yaml", ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    assert C.load_rules() == {"a": 22}


# ------------------------------------------------------------------ pictures and pages
def _pdf(path: Path, labels: list[str]) -> Path:
    """One page per label: a coloured panel with the label on it and a thin line across the label."""
    from reportlab.lib.colors import Color
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(960, 540))
    for lab in labels:
        c.setFillColor(Color(0.84, 0.89, 0.97))
        c.rect(100, 200, 400, 120, stroke=0, fill=1)
        c.setFillColor(Color(1, 1, 1))
        c.setFont("Helvetica", 28)
        c.drawString(130, 250, lab)
        c.setStrokeColor(Color(0, 0, 0))
        c.setLineWidth(1.5)
        c.line(180, 150, 180, 400)
        c.showPage()
    c.save()
    return path


def _fresh_png_bytes(png: Path) -> bytes:
    return png.read_bytes()


def test_unchanged_pictures_are_not_encoded_again_and_the_bytes_are_the_same(tmp_path):
    import pypdfium2 as pdfium
    pdf = _pdf(tmp_path / "a.pdf", ["one", "two", "three"])
    RV._PNGS.clear()
    n0 = RV.PNG_ENCODES[0]
    first = RV.render_pngs("x.pptx", str(tmp_path / "p1"), width_px=800, pdf_path=str(pdf))
    assert RV.PNG_ENCODES[0] - n0 == 3
    second = RV.render_pngs("x.pptx", str(tmp_path / "p2"), width_px=800, pdf_path=str(pdf))
    assert RV.PNG_ENCODES[0] - n0 == 3                         # nothing was encoded for the second set
    for (i, a), (j, b) in zip(first, second):
        assert i == j and a.read_bytes() == b.read_bytes()
    # the same bytes a plain encode of the same picture gives
    doc = pdfium.PdfDocument(str(pdf))
    page = doc[0]
    img = page.render(scale=800 / page.get_width()).to_pil().convert("RGB")
    plain = tmp_path / "plain.png"
    img.save(plain, optimize=True)
    doc.close()
    assert first[0][1].read_bytes() == plain.read_bytes()


def test_only_the_changed_picture_is_encoded_in_a_revise_round(tmp_path):
    RV._PNGS.clear()
    RV.render_pngs("x.pptx", str(tmp_path / "p1"), width_px=800, pdf_path=str(_pdf(tmp_path / "a.pdf", ["a", "b", "c", "d"])))
    n0 = RV.PNG_ENCODES[0]
    got = RV.render_pngs("x.pptx", str(tmp_path / "p2"), width_px=800,
                         pdf_path=str(_pdf(tmp_path / "b.pdf", ["a", "b", "CHANGED", "d"])))
    assert RV.PNG_ENCODES[0] - n0 == 1
    old = {p.name: p.read_bytes() for p in (tmp_path / "p1").glob("*.png")}
    assert [p.read_bytes() == old[p.name] for _, p in got] == [True, True, False, True]


def test_unchanged_pages_are_not_measured_again_and_findings_are_the_same(tmp_path):
    labels = ["one", "two", "three", "four"]
    pdf = _pdf(tmp_path / "a.pdf", labels)
    RQ._PAGES.clear()
    n0 = RQ.PAGES_ANALYSED[0]
    first = RQ.analyse(str(pdf))
    assert RQ.PAGES_ANALYSED[0] - n0 == 4
    assert first, "the white label on a pale panel with a line across it should give findings"
    again = RQ.analyse(str(pdf))
    assert RQ.PAGES_ANALYSED[0] - n0 == 4
    assert again == first
    RQ._PAGES.clear()
    assert RQ.analyse(str(pdf)) == first                        # a fresh measure gives what the kept one gave
    n1 = RQ.PAGES_ANALYSED[0]
    changed = RQ.analyse(str(_pdf(tmp_path / "b.pdf", ["one", "two", "THREE CHANGED", "four"])))
    assert RQ.PAGES_ANALYSED[0] - n1 == 1
    keep = lambda fs: [f for f in fs if f["slide"] != 3]  # noqa: E731
    assert keep(changed) == keep(first)


def test_the_kept_findings_carry_the_slide_number_of_the_page_they_are_on(tmp_path):
    a = RQ.analyse(str(_pdf(tmp_path / "a.pdf", ["same", "same"])))
    assert {f["slide"] for f in a} == {1, 2}
    assert all(f["message"].startswith(f"Slide {f['slide']}: ") for f in a)
    b = RQ.analyse(str(_pdf(tmp_path / "b.pdf", ["same"])))       # the page seen before, now alone on a deck
    assert [f for f in a if f["slide"] == 1] == b


# ------------------------------------------------------------------ the real check
@needs_office
def test_a_revise_round_gives_the_same_report_and_pictures_with_less_work(tmp_path):
    """The check report and the pictures of a deck after one slide changed are the same as with nothing kept, and the
    unchanged slides were neither measured nor encoded again."""
    from engines.forge import tools
    from engines.forge.render import render
    fx = ROOT / "tests" / "fixtures" / "daniel019" / "slides.json"
    slides = json.loads(fx.read_text(encoding="utf-8"))[:6]
    deck = tmp_path / "deck.pptx"

    def round_(k, label):
        s2 = json.loads(json.dumps(slides))
        s2[2]["title"] = str(s2[2].get("title", "")) + f" revised {k}"
        render(s2, str(deck))
        txt, _ = tools.check_deck(str(deck), slide_count=len(s2))
        files = RV.render_pngs(str(deck), str(tmp_path / label), width_px=900)
        return txt, [p.read_bytes() for _, p in files]

    render(slides, str(deck))
    tools.check_deck(str(deck), slide_count=len(slides))
    RV.render_pngs(str(deck), str(tmp_path / "first"), width_px=900)
    p0, e0 = RQ.PAGES_ANALYSED[0], RV.PNG_ENCODES[0]
    kept_txt, kept_png = round_(1, "kept")
    measured, encoded = RQ.PAGES_ANALYSED[0] - p0, RV.PNG_ENCODES[0] - e0
    assert measured < len(slides) and encoded < len(slides)
    RQ._PAGES.clear()
    RV._PNGS.clear()
    fresh_txt, fresh_png = round_(1, "fresh")
    assert kept_txt == fresh_txt
    assert kept_png == fresh_png
