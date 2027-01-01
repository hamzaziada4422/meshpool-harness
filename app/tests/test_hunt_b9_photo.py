"""Found in use, 1 January 2027, ninth round: a photo from a phone (HEIC) and a scan (TIFF) in the preview. Stand-ins, no network."""
import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, TiffImagePlugin
from test_ui_bugs018 import _code_chat, app, page  # noqa: F401 - fixtures

from meshpool_harness import ocr
from meshpool_harness.ui import previews as V

NOTE = "What is this?\n\nAttached files (in this chat's folder): "


def _pic(w=400, h=200, red="red"):
    im = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(im).rectangle([0, 0, w // 2, h // 4], fill=red)
    return im


@pytest.fixture
def folder(tmp_path, monkeypatch):
    pytest.importorskip("pillow_heif")
    ocr._heif()
    monkeypatch.setattr(V, "resolve", lambda root, rel: Path(root) / rel)
    return tmp_path


def _drawn(folder, name, page=0):  # noqa: F811
    m = V.meta(str(folder), name)
    return m, Image.open(io.BytesIO(V.page_png(str(folder), name, page))).convert("RGB")


def test_a_photo_held_upright_stands_upright(folder):
    """Found in use 5.2-h13: "a binary file of a kind meshpool cannot read"."""
    turned = Image.Exif()
    turned[274] = 6
    _pic().save(folder / "IMG_2232.HEIC", format="HEIF", exif=turned.tobytes())
    _pic().save(folder / "scan.tif", exif=turned)
    for name in ("IMG_2232.HEIC", "scan.tif"):
        m, im = _drawn(folder, name)
        assert (m["kind"], m["state"], m["pages"]) == ("pages", "ready", 1) and im.size == (200, 400)
        assert im.getpixel((190, 9))[1] < 40 and im.getpixel((9, 9))[1] > 200         # the red is at the top right now
        assert V.meta(str(folder), name, thumb=True)["pages"] == 1


def test_every_page_and_every_depth_of_a_scan(folder):
    _pic().save(folder / "fax.tiff", save_all=True, append_images=[_pic(200, 400) for _ in range(70)])
    m, last = _drawn(folder, "fax.tiff", 59)
    assert (m["pages"], m["total"], last.size) == (60, 71, (200, 400))
    with pytest.raises(ValueError):
        V.page_png(str(folder), "fax.tiff", 60)
    deep = Image.new("I;16", (100, 50), 200)
    deep.paste(3000, (0, 0, 50, 50))
    deep.save(folder / "deep.tif")
    _pic().convert("CMYK").save(folder / "press.tif")
    _, im = _drawn(folder, "deep.tif")
    assert im.getpixel((5, 5)) == (255, 255, 255) and im.getpixel((95, 5)) == (0, 0, 0)
    assert _drawn(folder, "press.tif")[1].getpixel((5, 5)) == (255, 0, 0)


def test_dots_without_a_value_leave_the_picture(folder):
    """One NaN, as maps and measuring devices write "no data", made the whole picture black."""
    np = pytest.importorskip("numpy")
    ramp = np.tile(np.linspace(-2, 7, 300, dtype="float32"), (200, 1))
    named = TiffImagePlugin.ImageFileDirectory_v2()
    named[42113] = "-9999"
    for none in (None, np.nan, np.inf, -np.inf, -3.4028235e38, -9999):
        x = ramp.copy()
        if none is not None:
            x[:, :30] = none
        Image.fromarray(x).save(folder / "map.tif", tiffinfo=named)
        a = np.asarray(_drawn(folder, "map.tif")[1].convert("L")).astype(int)
        assert a[:, 35].max() < 40 and a[:, 295].min() > 245 and a[0, 150] in range(110, 140), none
        assert (a[:, :30] == 0).all() or none is None
    Image.fromarray(np.full((20, 30), np.nan, dtype="float32")).save(folder / "map.tif")
    assert _drawn(folder, "map.tif")[1].getextrema() == ((0, 0),) * 3


def test_a_large_a_damaged_and_an_unknown_photo(folder, monkeypatch):
    _pic(5000, 3000).save(folder / "big.heic", format="HEIF")
    assert _drawn(folder, "big.heic")[1].size == (V.PAGE_WIDTH, 960)
    whole = (folder / "big.heic").read_bytes()
    (folder / "cut.heic").write_bytes(whole[:len(whole) // 2])
    (folder / "words.tif").write_bytes(b"not a picture at all")
    for name in ("cut.heic", "words.tif"):
        with pytest.raises(ValueError, match="This picture is damaged or is not what its name says"):
            V.meta(str(folder), name)
    Image.new("1", (15000, 13000)).save(folder / "wall.tif", compression="group4")
    with pytest.raises(ValueError, match="too large to preview"):
        V.meta(str(folder), "wall.tif")
    monkeypatch.setattr(ocr, "_heif", lambda: None)          # a computer without the reader for these photos
    monkeypatch.delitem(Image.EXTENSION, ".heic")
    monkeypatch.delitem(Image.OPEN, "HEIF")
    monkeypatch.setattr(Image, "ID", [x for x in Image.ID if x != "HEIF"])
    _pic().save(folder / "b.tif")
    (folder / "b.heic").write_bytes(whole)
    with pytest.raises(ValueError, match="HEIC.*Save it as JPEG or PNG"):
        V.meta(str(folder), "b.heic")
    assert _drawn(folder, "b.tif")[0]["pages"] == 1


def test_a_photo_opens_and_is_one_attachment(page):  # noqa: F811
    """Found in use 5.2-h13: the picture made of it for the model stood under the message as a second file nobody attached."""
    pytest.importorskip("pillow_heif")
    ocr._heif()
    work = Path(page.app["work"]) / "alpha"
    _pic(1600, 1200).save(work / "IMG_2232.HEIC", format="HEIF")
    shown = lambda files, pics: page.evaluate("([t, p]) => { const d = document.createElement('div'); d.innerHTML = userBody(t, p); return [...d.querySelectorAll('.att')].map(x => x.textContent.trim()); }", [NOTE + files, pics])  # noqa: E731
    assert shown("IMG_2232.HEIC", ["IMG_2232.png"]) == ["IMG_2232.HEIC"]
    assert shown("IMG_2232.HEIC, scan.tif", ["IMG_2232.png", "scan.png"]) == ["IMG_2232.HEIC scan.tif"]
    assert shown("photo.heic", ["photo.png", "photo.png"]) == ["photo.heic", "photo.png"]      # both attached by the person
    assert shown("notes.pdf", ["notes.png"]) == ["notes.pdf", "notes.png"]
    assert shown("huge.tif", ["huge.jpg"]) == ["huge.tif", "huge.jpg"]                         # no picture could be made of it; this is theirs
    assert shown("logo.jpg", ["logo.png"]) == ["logo.jpg", "logo.png"] and shown("logo.jpg", ["logo.png", "logo.jpg"]) == ["logo.jpg", "logo.png"]
    assert shown("site.v2.HEIC", ["site.v2.jpg", "site.v2.png"]) == ["site.v2.HEIC", "site.v2.jpg"]
    cid = _code_chat(page, str(work))
    page.wait_for_function("id => S.cur?.id === id && S.cur.view", arg=cid)
    page.evaluate("() => openPreview(curRoot(), 'IMG_2232.HEIC')")
    page.wait_for_function("() => document.querySelector('#pvStage .pv-pg')?.naturalWidth === 1600")
    assert page.evaluate("PV_CARD_RX.test('a/IMG_2232.HEIC') && PV_THUMB_RX.test('scan.tiff') && !document.querySelector('#pvDl').hidden")
    got = page.evaluate("async () => { const r = await fetch(`/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(curRoot(), 'IMG_2232.HEIC')}&dl=1`); return [...new Uint8Array(await r.arrayBuffer())]; }")
    assert bytes(got) == (work / "IMG_2232.HEIC").read_bytes()          # a download is the photo itself, not the picture made of it
    (work / "cut.heic").write_bytes((work / "IMG_2232.HEIC").read_bytes()[:900])
    page.evaluate("() => openPreview(curRoot(), 'cut.heic')")
    page.wait_for_selector("#pvStage > .pv-note:not(.busy)")
    assert page.errors == []
