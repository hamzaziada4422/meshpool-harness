"""Pictures are allowed in a generated deck (Hamza, 9 Dec 2026): the package must stay sound with them."""
import os
import posixpath
import re
import shutil
import subprocess
import zipfile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches


def _deck(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    photo, chart = tmp_path / "photo.jpg", tmp_path / "chart.png"
    Image.new("RGB", (60, 40), "red").save(photo)
    Image.new("RGB", (80, 50), "blue").save(chart)
    prs = K.new_prs()
    K.cover(prs, "Pictures", "allowed", logo=str(chart))
    for i in (2, 3):
        sl = K.frame(prs, "A page with a photo, a PNG chart and a native icon on it, all in one valid package", "Source: user", i, i)
        sl.shapes.add_picture(str(photo), Inches(0.6), Inches(1.6), Inches(3), Inches(2))      # the same photo on two pages
        sl.shapes.add_picture(str(chart), Inches(4.2), Inches(1.6), Inches(3), Inches(2))
        K.icon(sl, "water", 8, 2, 0.6)
    out = tmp_path / "p.pptx"
    prs.save(str(out))
    return out


def test_a_deck_with_pictures_is_a_sound_package(tmp_path):
    out = _deck(tmp_path)
    assert len(Presentation(str(out)).slides) == 3
    z = zipfile.ZipFile(out)
    assert z.testzip() is None
    names = set(z.namelist())
    ct = z.read("[Content_Types].xml").decode()
    assert 'Extension="png"' in ct and re.search(r'Extension="jpe?g"', ct)
    referenced = set()
    for n in names:
        if not n.endswith(".rels"):
            continue
        base = posixpath.dirname(posixpath.dirname(n))
        for m in re.finditer(r'<Relationship [^>]*>', z.read(n).decode()):
            tag = m.group(0)
            if 'TargetMode="External"' in tag:
                continue
            t = re.search(r'Target="([^"]+)"', tag).group(1)
            full = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t))
            assert full in names, f"{n} points at a missing part {full}"
            referenced.add(full)
    media = {n for n in names if n.startswith("ppt/media/")}
    assert media and media <= referenced                         # nothing orphaned
    assert len(media) == len({z.read(n) for n in media})           # nothing duplicated (the same photo twice is one part)


def test_structure_checks_pass_and_only_the_picture_rule_is_gone(tmp_path):
    from engines.forge.validate_pptx import load_rules, validate
    out = _deck(tmp_path)
    rules = load_rules()
    assert rules["pptx"]["images"]["allow_pictures"] is True
    fails = validate(str(out), rules, render=False)["failures"]
    assert not [f for f in fails if f["rule"] == "P9" and f["check"] == "pictures"]
    assert not [f for f in fails if f["rule"] in ("P17",) or "corrupt" in str(f.get("check", "")) or "xml" in str(f.get("check", "")).lower()]


@pytest.mark.skipif(not (shutil.which("soffice") or os.environ.get("MH_SOFFICE")), reason="LibreOffice is not installed")
def test_libreoffice_opens_it_without_repair(tmp_path):
    out = _deck(tmp_path)
    soffice = os.environ.get("MH_SOFFICE") or shutil.which("soffice")
    r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path / "o"), str(out)],
                       capture_output=True, timeout=180, env=dict(os.environ, HOME=str(tmp_path)))
    pdf = tmp_path / "o" / "p.pdf"
    assert pdf.exists() and pdf.stat().st_size > 2000, r.stderr[-300:]
