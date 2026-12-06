"""L2: slides cut out of their deck are mended (kb_ingest.mend_slides) and the library's rejected files are
classified by testkit/library_recover.py without opening them."""
from __future__ import annotations

import importlib.util
import io
import re
import sqlite3
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from engines.forge import kb, kb_ingest

ROOT = Path(__file__).resolve().parents[2]


def _recover_mod():
    spec = importlib.util.spec_from_file_location("library_recover", ROOT / "testkit" / "library_recover.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _cut_slide(picture: bool = False) -> bytes:
    """A one-slide deck whose slide lost the link to its layout, as an outside tool leaves it."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for i in range(3):
        tb = s.shapes.add_textbox(Inches(1 + 2.8 * i), Inches(2), Inches(2.5), Inches(1.5))
        tb.text_frame.text = f"Step {i + 1} text"
    buf = io.BytesIO()
    prs.save(buf)
    zin = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in zin.namelist():
            b = zin.read(n)
            if n == "ppt/slides/_rels/slide1.xml.rels":
                b = re.sub(rb'<Relationship [^>]*slideLayout"[^>]*/>', b"", b)
            if picture and n == "ppt/slides/slide1.xml":
                b = b.replace(b"</p:spTree>", b'<p:pic><p:nvPicPr><p:cNvPr id="99" name="p"/><p:cNvPicPr/><p:nvPr/>'
                              b'</p:nvPicPr><p:blipFill><a:blip/></p:blipFill><p:spPr/></p:pic></p:spTree>')
            z.writestr(n, b)
    return out.getvalue()


def test_a_cut_slide_is_broken_then_mended():
    data = kb_ingest.repair_package(_cut_slide())
    assert kb_ingest.broken(data)
    mended, partial = kb_ingest.mend_slides(data)
    assert kb_ingest.broken(mended) == "" and partial is False
    prs = Presentation(io.BytesIO(mended))
    assert prs.slides[0].slide_layout is not None


def test_a_slide_that_lost_its_pictures_is_partial():
    mended, partial = kb_ingest.mend_slides(kb_ingest.repair_package(_cut_slide(picture=True)))
    assert kb_ingest.broken(mended) == "" and partial is True


def test_mend_leaves_a_package_without_layouts_and_non_zip_bytes_alone():
    assert kb_ingest.mend_slides(b"not a zip") == (b"not a zip", False)
    good = _cut_slide()
    zin = zipfile.ZipFile(io.BytesIO(good))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in zin.namelist():
            if not n.startswith("ppt/slideLayouts/"):
                z.writestr(n, zin.read(n))
    data = out.getvalue()
    assert kb_ingest.mend_slides(data) == (data, False)


def test_ingest_takes_a_mended_slide(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "lib"))
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    kb.create(tmp_path / "lib")
    f = tmp_path / "cut-slide01.pptx"
    f.write_bytes(_cut_slide())
    res = kb_ingest.ingest_files([f], thumbs=False, with_components=False)
    assert res["broken"] == 0 and res.get("mended") == 1 and res["items"] == 1


def _db(tmp_path) -> Path:
    db = tmp_path / "labels.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE sources(sha TEXT PRIMARY KEY, name TEXT, kind TEXT, added REAL, items INT)")
    con.execute("CREATE TABLE ingested(id TEXT PRIMARY KEY, source_file TEXT)")
    con.execute("CREATE TABLE unused(sha TEXT PRIMARY KEY, name TEXT, why TEXT)")
    con.executemany("INSERT INTO sources VALUES (?,?,?,0,0)", [
        ("t1", "01-x-template-Deck-A-Deck-A.potx", "template"), ("t2", "01-x-template-Deck-B-Long-Name.potx",
                                                                  "template"),
        ("t3", "01-x-template-Deck-C.potx", "template")])
    con.executemany("INSERT INTO ingested VALUES (?,?)", [("i1", "01-x-template-Deck-A-Deck-A.potx"),
                                                          ("i2", "01-x-template-Deck-B-Long-Name.potx")])
    con.executemany("INSERT INTO unused VALUES (?,?,'lost links')", [
        ("u1", "02-x-slide-Deck-A-Deck-A-slide01.pptx"), ("u2", "02-x-slide-Deck-A-Deck-A-slide02.pptx"),
        ("u3", "02-x-slide-Deck-B-Long-sl-4.pptx"), ("u4", "02-x-slide-Deck-C-slide01.pptx"),
        ("u5", "02-x-slide-Unknown-slide01.pptx"), ("u6", "charts.json")])
    con.commit()
    con.close()
    return db


def test_classify_marks_slides_of_ingested_decks_redundant(tmp_path):
    m = _recover_mod()
    rows = {r["sha"]: r["status"] for r in m.classify(_db(tmp_path))}
    assert rows == {"u1": "redundant", "u2": "redundant", "u3": "redundant", "u4": "broken", "u5": "broken",
                    "u6": "not_a_slide"}


def test_write_status_adds_the_column(tmp_path):
    m = _recover_mod()
    db = _db(tmp_path)
    m.write_status(db, m.classify(db))
    con = sqlite3.connect(db)
    got = dict(con.execute("SELECT sha, status FROM unused"))
    con.close()
    assert got["u1"] == "redundant" and got["u6"] == "not_a_slide"


def test_the_built_in_library_has_no_unrecoverable_slide_files():
    """Every per-slide file the built-in library rejected comes from a deck it already holds."""
    m = _recover_mod()
    rows = m.classify(m.DB)
    assert rows and sum(1 for r in rows if r["status"] == "broken") == 0
