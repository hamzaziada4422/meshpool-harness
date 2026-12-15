"""Deck icons and the picture cascade (engines/forge/assets/icons.py, pictures.py). Offline: the cache is a temp
folder and every network call is replaced."""
import io
import json
import re

import pytest
from PIL import Image

from engines.forge import kb
from engines.forge.assets import icons as AI
from engines.forge.assets import pictures as P


@pytest.fixture(autouse=True)
def _cache(monkeypatch, tmp_path):
    monkeypatch.setattr(kb, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("UNSPLASH_ACCESS_KEY", raising=False)
    monkeypatch.delenv("MH_PICTURE_MODEL", raising=False)

    def no_net(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(P, "_http_get", no_net)
    monkeypatch.setattr(P, "_image_client", no_net)
    return tmp_path / "cache"


def _photo(w=1200, h=600, exif=True, subject_x=0.8) -> bytes:
    """A flat picture with one busy square (the subject) at subject_x of the width, saved as JPEG with EXIF."""
    im = Image.new("RGB", (w, h), (200, 210, 220))
    px = im.load()
    cx = int(w * subject_x)
    for x in range(max(0, cx - 60), min(w, cx + 60)):
        for y in range(h // 2 - 60, h // 2 + 60):
            px[x, y] = (0, 0, 0) if (x // 6 + y // 6) % 2 else (255, 255, 255)
    buf = io.BytesIO()
    kw = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "TestCamera"                       # Make
        ex[0x0131] = "secret-software"                  # Software
        kw["exif"] = ex.tobytes()
    im.save(buf, "JPEG", quality=95, **kw)
    return buf.getvalue()


# ------------------------------------------------------------------ icons
def test_normalize_makes_current_color_and_drops_size():
    raw = ('<?xml version="1.0"?><!-- made by hand --><svg xmlns="http://www.w3.org/2000/svg" width="48" '
           'height="48" id="logo"><metadata>x</metadata><script>alert(1)</script>'
           '<rect id="r" fill="#FF0000" stroke="red" style="fill:#00ff00;stroke-width:2" width="10" height="10"/>'
           '<path fill="none" d="M0 0h1"/></svg>')
    out = AI.normalize(raw)
    root_tag = out[:out.index(">")]
    assert not re.search(r"\s(width|height)=", root_tag)
    assert 'viewBox="0 0 48 48"' in out
    assert "#FF0000" not in out and "red" not in out and "#00ff00" not in out
    assert out.count("currentColor") >= 3 and 'fill="none"' in out
    for gone in ("<!--", "metadata", "script", "id=", "<?xml"):
        assert gone not in out


def test_normalize_keeps_ids_a_clip_path_uses():
    raw = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g clip-path="url(#c1)"><path d="M0 0h4"/>'
           '</g><defs><clipPath id="c1"><rect width="24" height="24" fill="white"/></clipPath></defs></svg>')
    out = AI.normalize(raw)
    assert 'id="c1"' in out and "white" not in out


def test_bundled_icon_normalizes_without_width():
    out = AI.normalize(AI._IC().svg("lucide:wallet"))
    assert "currentColor" in out and not re.search(r"\swidth=", out[:out.index(">")])


def test_get_caches_and_second_call_hits(_cache):
    a = AI.get("lucide:wallet", color_hex="1f4e79", px=64)
    assert a and a["icon_id"] == "lucide:wallet" and a["set"] == "lucide" and a["name"] == "wallet"
    assert a["license"] == "ISC" and not a["cached"]
    assert a["path"].is_file() and str(a["path"]).startswith(str(_cache / "icons"))
    assert "#1F4E79" in a["svg"] and "currentColor" not in a["svg"]
    assert a["png"] and Image.open(a["png"]).size == (64, 64)
    b = AI.get("lucide:wallet", color_hex="#1F4E79", px=64)
    assert b["cached"] and b["path"] == a["path"] and b["svg"] == a["svg"]
    c = AI.get("lucide:wallet", px=64)                  # another colour is another file
    assert c["path"] != a["path"] and "currentColor" in c["svg"]


def test_get_by_words_in_a_set():
    hit = AI.get("money", set_name="tabler")
    assert hit and hit["set"] == "tabler" and hit["icon_id"].startswith("tabler:") and hit["license"] == "MIT"
    assert AI.get("lucide:no-such-icon-anywhere") is None
    assert AI.get("money", set_name="no-such-set") is None


def test_deck_set_is_deterministic():
    words = ["revenue", "customers", "supply chain", "risk"]
    a = AI.deck_set(words)
    assert a == AI.deck_set(list(words)) == AI.deck_set([w.upper() for w in words] + ["risk"])
    assert a in AI._IC().SETS
    f = AI.deck_set(words, style="filled")
    assert AI._IC().SETS[f]["kind"] == "filled"
    assert AI.deck_set([]) == AI._IC().DEFAULT_SET


def test_one_set_ok():
    assert AI.one_set_ok(["lucide:wallet", "lucide:bank"])
    assert not AI.one_set_ok(["lucide:wallet", "tabler:coin"])
    assert not AI.one_set_ok(["wallet"])
    assert AI.one_set_ok([])


def test_license_falls_back():
    assert AI.license_of("material") == "Apache-2.0"
    assert AI.license_of("nope") == "see set"


# ------------------------------------------------------------------ budget
def test_budget_refuses_over_cap():
    b = P.Budget(cap_usd=1.0, per_image_usd=0.6)
    assert b.can(0.5) and not b.can(0.7)                 # over the per image cap
    b.add(0.5, "one")
    assert b.can(0.5)
    b.add(0.5, "two")
    assert b.spent == pytest.approx(1.0) and not b.can(0.01)
    assert [e["what"] for e in b.log] == ["one", "two"]


def test_budget_has_no_cap_by_default():
    """Owner decision for 0.0.36: no dollar limit on pictures. 0 means no limit; the spend is still counted."""
    b = P.Budget()
    assert P.DEFAULTS["cap_usd"] == 0 and P.DEFAULTS["per_image_usd"] == 0
    assert P.settings()["cap_usd"] == 0 and P.settings()["per_image_usd"] == 0       # rules.yaml says the same
    for i in range(20):
        assert b.can(2.5)
        b.add(2.5, f"p{i}")
    assert b.spent == pytest.approx(50.0) and not b.can(-1)
    assert P.Budget(cap_usd=0, per_image_usd=0.6).can(0.5) and not P.Budget(per_image_usd=0.6).can(0.7)


class _FakeClient:
    calls: list = []

    def __init__(self, model, timeout):
        self.model = model

    def generate(self, prompt):
        _FakeClient.calls.append(prompt)
        return {"status": "ok", "png": _photo(1536, 864, exif=False), "model": self.model}


def test_generated_step_spends_and_stops_at_cap(monkeypatch):
    _FakeClient.calls = []
    monkeypatch.setattr(P, "_image_client", _FakeClient)
    monkeypatch.setattr(P, "settings", lambda: {**P.DEFAULTS, "models": ["m1"], "prices": {"m1": 0.4, "default": 1}})
    b = P.Budget(cap_usd=1.0)
    r1 = P.get("harbour cranes at dawn", 6, 4, budget=b, steps=(4,))
    assert r1 and r1["source"] == "generated" and r1["step"] == 4 and r1["cost_usd"] == 0.4
    assert "no text, no letters, no logos" in _FakeClient.calls[0]
    r2 = P.get("wind farm on a hill", 6, 4, budget=b, steps=(4,))
    assert r2 and b.spent == pytest.approx(0.8)
    assert P.get("city skyline at night", 6, 4, budget=b, steps=(4,)) is None    # 0.4 more would pass 1.0
    assert len(_FakeClient.calls) == 2 and b.spent == pytest.approx(0.8)
    assert any("over budget" in e["what"] for e in b.log)


# ------------------------------------------------------------------ stock, cache, library
def test_stock_step_skipped_without_keys():
    assert P.get("mountain lake", 6, 4, steps=(3,)) is None      # _http_get raises if it is ever called


def test_stock_step_uses_pexels_with_a_key(monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", "k")
    data = _photo(1200, 800)
    seen = []

    def fake(url, headers=None, timeout=60):
        seen.append(url)
        if "api.pexels.com" in url:
            assert headers["Authorization"] == "k"
            return 200, json.dumps({"photos": [{"width": 1200, "height": 800, "photographer": "Ann",
                                                "url": "https://pexels.example/p/1",
                                                "src": {"large2x": "https://images.pexels.com/1.jpg"}}]}).encode()
        return 200, data
    monkeypatch.setattr(P, "_http_get", fake)
    r = P.get("mountain lake", 6, 4, steps=(3,))
    assert r["source"] == "pexels" and r["credit"] == "Photo by Ann on Pexels" and r["cost_usd"] == 0
    assert len(seen) == 2


def test_cache_hit_for_near_identical_query(monkeypatch, _cache):
    monkeypatch.setattr(P, "_image_client", _FakeClient)
    first = P.get("team meeting in a modern office", 6, 4, steps=(1, 4))
    assert first["source"] == "generated"
    again = P.get("team meeting in a modern office", 6, 4, steps=(1, 4))
    assert again["source"] == "cache" and again["cost_usd"] == 0 and again["path"] == first["path"]
    near = P.get("Team meetings in modern office!", 6, 4, steps=(1,))
    assert near and near["source"] == "cache" and near["cosine"] >= 0.9
    assert P.get("deep sea fishing boat", 6, 4, steps=(1,)) is None
    for r in (first, again, near):
        assert str(r["path"]).startswith(str(_cache / "pictures"))


def test_library_step_returns_the_file_in_place(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "factory_floor_workers.jpg").write_bytes(_photo())
    (lib / "ocean.jpg").write_bytes(_photo())
    r = P.get("workers on a factory floor", 6, 4, steps=(2,), library_paths=[str(lib / "ocean.jpg"),
                                                                          lib / "factory_floor_workers.jpg"])
    assert r["source"] == "library" and r["path"] == lib / "factory_floor_workers.jpg"
    assert r["license"] == "library-internal"
    r2 = P.get("blue water", 6, 4, steps=(2,), library_paths=[{"path": lib / "ocean.jpg", "alt": "blue water waves",
                                                                "license": "CC0"}])
    assert r2["license"] == "CC0"
    assert P.get("x", 6, 4, steps=(0, 1, 2)) is None


# ------------------------------------------------------------------ finish
def test_finish_crops_to_aspect_strips_exif_and_doubles_size(tmp_path, _cache):
    src = tmp_path / "wide.jpg"
    src.write_bytes(_photo(1200, 600, subject_x=0.8))
    assert Image.open(src).getexif().get(0x010F) == "TestCamera"
    out = P.finish(src, 3.0, 2.0)
    assert str(out).startswith(str(_cache / "pictures")) and out.suffix == ".jpg"
    im = Image.open(out)
    assert im.size == (576, 384)                        # 2 x 96 dpi x 3 in by 2 in
    assert not im.getexif() and "exif" not in im.info
    # the crop follows the busy square on the right: the right half of the result holds the most edge energy
    g = im.convert("L")
    w, h = g.size
    left = sum(abs(g.getpixel((x + 1, h // 2)) - g.getpixel((x, h // 2))) for x in range(0, w // 2 - 1))
    right = sum(abs(g.getpixel((x + 1, h // 2)) - g.getpixel((x, h // 2))) for x in range(w // 2, w - 1))
    assert right > left
    assert P.finish(src, 3.0, 2.0) == out              # written once


def test_finish_keeps_alpha_as_png_and_caps_width(tmp_path):
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste((255, 0, 0, 255), (100, 100, 300, 300))
    src = tmp_path / "logo.png"
    im.save(src)
    out = P.finish(src, 20.0, 5.0)
    got = Image.open(out)
    assert out.suffix == ".png" and got.mode == "RGBA" and got.size[0] == 2400
    assert got.size[0] / got.size[1] == pytest.approx(4.0, rel=0.01)
