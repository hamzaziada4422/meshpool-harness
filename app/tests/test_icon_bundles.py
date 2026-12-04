"""The Lucide and Tabler icons ship as two .json.gz bundles (no loose SVG or PNG files). These tests pin that an icon
read from a bundle is the exact file that used to be loose, that every icon name the code refers to still resolves,
and that the PNG masks are drawn on first use into the cache folder."""
import gzip
import hashlib
import json
import re
from pathlib import Path

from engines import icons as IC
from engines.forge import render as R

ENGINES = Path(IC.__file__).resolve().parents[1]

# sha256 of 25 Lucide and 25 Tabler (outline) SVGs, taken from the loose files before they were deleted
SAMPLE = {
    "lucide:frame": "ba3f8aa793ca9d8b5aeae73b3c1a5ef2c3a90095073e2feb068eadbf3084c258",
    "lucide:chevron-last": "5490a447ae41ad9c9ac75b2493d398d1d11fa19b63e674166f39d0aec32cb2a9",
    "lucide:layout-dashboard": "7b965fbd9d6bdd59858233592cf1041ac95a0ee90d2d6ab5fd1cc2b218f47cbf",
    "lucide:star-half": "e37e18ecb5b7662df92762e51175460bb04e9d78260caf57c33f0ff477ead917",
    "lucide:arrow-up-z-a": "818293b98f84e55a37e2237398357ed4f1b18f7a22f7622adf8020911d4d4f7b",
    "lucide:beer": "d73e31c10c4c578104862518532a6294a6a6d79475fa6413775d1c88feb8dcd3",
    "lucide:qr-code": "598a9d9e2be1a342874dc61fa07f61f18ba25bdcad82313543dc2a179cf3adfb",
    "lucide:book-minus": "e04e0e3aa982f1d62dc32ee706d7c70c4c2ccf2207e6b231b55e4926d2d1cd12",
    "lucide:highlighter": "9000708b778382455757e99c7e03aff3deb39e9ec8a491acabd5f9921d4c371f",
    "lucide:send-horizontal": "5b8ed2125e0caf1a506ab8579638d78729365b7a1905109a865d34b3265622d8",
    "lucide:badge-info": "a7c239d075b9d3bee4b280c389700bac8dc8f7808ef8ce64ca80c0c71ce3587a",
    "lucide:pen-line": "198fffeb92c066d62c3961d3376b2a6f31e3d5259fe6050dc0f922fdfe095ad9",
    "lucide:cookie": "55cf53954752b5766713a8ed6db750720c9a2702736857657044223d22295d18",
    "lucide:arrow-down-wide-narrow": "4d8d6085c09abaae67cec347b286a51c2fd30b504a1710779db6881f1d5a002e",
    "lucide:bolt": "40914119315b0937965e4a5c0172bd46419e12d616b2d2784a5e9b7e811891e8",
    "lucide:megaphone": "bac53438015ff049c4ef4950e8e60923271ff902c3644d26e6bd5f8d789327a4",
    "lucide:logs": "f6129c56501e8b91bfd1e5e021e45a4e3e38fc6c772d70314d27ce89ef3316a8",
    "lucide:bean-off": "66113cabd3dee1f7d9fc0b0effde8dc3d51be72c987a9ef90397bc6a6613d0ea",
    "lucide:divide": "1b75063c78f7621e83f56867d978cf14937e681f0da419085a4ee795c55b27a0",
    "lucide:book-down": "3ba8b01ede5643bcd0a97e396a0537e5c2d78b9d6048945a57a615d839d00cc8",
    "lucide:refresh-ccw-dot": "24d1eab4c276855fcab698983c6dca27ecdf49835dbe3f50f789812ae659da91",
    "lucide:mailbox": "eaa0a51cba1e7e364abdc082acb03a38100f2d3f93bfb337fd181d38839cae6c",
    "lucide:badge-percent": "5b9592aeecb745c6b20bad1f4d07917b6a8688abc09832223cccd6e284388f16",
    "lucide:ruler": "074ed461fc5758670e7bbe967e278427db5046b93873d721f4215cce330bdec6",
    "lucide:calendar-plus-2": "a770ca4716367abbaa590cd4c30dcb8fb4b856697f14d6428b3013cb3b5890f3",
    "tabler:eraser-off": "0f2b060381af5125fbada47c5517ccd89fd7cf797aa5981ed27197d92550149a",
    "tabler:wood": "be1602095a5990e9c1be3c4dd3a30b9ee1617fc078037d14471db45aa3552ad7",
    "tabler:bell-pin": "1e975e50ba5c1175f4b01ed3ed7459d5611e0e0f240bcd20cfa06cc6bb6506ee",
    "tabler:wash-eco": "1a4467344d67fe85c5307f291a35635924207d5bf2297ad63e9495eccca82c93",
    "tabler:world-question": "b4dbe73aa737ec290013b47a6f88b533ecd3406151b096e511d95ab457125966",
    "tabler:number-17-small": "360c660e05605c452c4f60a62bb4bcd1ea24d3c130a76a33c84e3fe17d95d593",
    "tabler:badges": "2b2e220932bde019dd199d3f6e1c09fa3d5e1153e4418373c925e76bd98580c2",
    "tabler:egg-cracked": "a91cc9a58e4e0142d7921940fe7f4d4bb2044bbbd4cd9860949c22f76312d575",
    "tabler:baby-carriage": "c36333deb8215a834dfe0f398d9fa5426766ff48d0bb1714ac41a7899b349ef0",
    "tabler:trending-up-2": "b402002f75f1cee98256210d1b72d637567b9ea44d27a91f89f75f386af2aa39",
    "tabler:circle-letter-z": "e405aa3d2bfad7555db92a1c18f858b9493cc7b2247fa1522239716a9af4a329",
    "tabler:hexagon-letter-v": "6e589bc3f53975631fcc9fe8d4a77ff7adfdedef2301d7b73c59d5ea16839c73",
    "tabler:pencil-star": "6afa0c255beb0feb6bfdc52402f41e695ab15a94d24981301d15f448413b5e69",
    "tabler:clock-hour-4": "2a95c03583f01f2e95b2c427a10191529c095552b28e98dc41626ff7c43706e6",
    "tabler:text-direction-rtl": "22f2d1fcd9adc550bdbc2c26071e3166da791688c0ec2843b5eae69d1e1c6a5b",
    "tabler:christmas-ball": "b8d79728ffd78e246712fb0d0aacd6dc6bed0e1118224457261bbf281747a4ac",
    "tabler:viewfinder": "add2414d3a7d2b123982982b8a9b3de216c08ff0c05876ac07def889a6fb75ab",
    "tabler:ironing-steam": "607ce3322e2bb8cdeb0c478c79e0c5aa97d67b62a8eec24eff654beb8b005252",
    "tabler:u-turn-right": "091fa39346f2dc6a9fe8ea5b79921c916259ecdbf22594decf307fd38afd2d49",
    "tabler:decimal": "d49629482ceed6b9a712f1c580f2a8fb87fdaeac9995754b478aebffd498ed24",
    "tabler:cash": "85d9e39a190e1506932db92da6e1c4cb20a3436f572e0e992a7d59d5d92d904e",
    "tabler:wind-off": "8849d19f6bf58c62296afe0d3e3f0661a107a45900732cfe60c713e7f3acca4a",
    "tabler:viewport-short": "3edcc2bcbc04cd660fdfa9bd5b50325ebb127c7c98764c0e0c3e3c890d81a58f",
    "tabler:device-imac-heart": "f0f69597a108a67db6f8f85d294580a86dc3b4f021502d4b8aced5ca6a3c77e8",
    "tabler:metronome": "d7d33d81a5edea7f37b3ae73c0cc30f6b0ca15c048995410b1208bba31bfcfab",
}


def test_sample_icons_are_byte_identical_to_the_old_loose_files():
    assert len(SAMPLE) == 50
    for key, want in SAMPLE.items():
        s, name = key.split(":")
        text = IC.svg(name, s)
        assert text is not None, key
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == want, key


def test_bundles_have_the_same_layout_as_the_other_bundles():
    for fam, variant, count in (("lucide", "regular", 1539), ("tabler", "outline", 4855)):
        with gzip.open(IC.BUNDLES / f"{fam}.json.gz", "rb") as f:
            d = json.loads(f.read().decode("utf-8"))
        assert set(d) == {"family", "version", "tags", "variants"} and d["family"] == fam
        assert len(d["variants"][variant]) == count
        assert d["version"] == IC.SETS[fam]["version"]
    with gzip.open(IC.BUNDLES / "tabler-filled.json.gz", "rb") as f:
        ref = json.loads(f.read().decode("utf-8"))
    assert set(ref) >= {"family", "version", "tags", "variants"}


def test_no_loose_icon_files_remain():
    assert not (ENGINES / "slides" / "icons").exists()
    assert not (ENGINES / "slides" / "icons_png").exists()
    assert not (ENGINES / "icons" / "tabler").exists()
    loose = [p for p in ENGINES.rglob("*.svg") if "slide-library" not in str(p)]
    assert not loose, loose[:3]


def test_licences_stay_with_the_bundles():
    for name, word in (("LICENSE-lucide.txt", "ISC"), ("LICENSE-tabler.txt", "MIT")):
        assert word in (IC.BUNDLES / name).read_text(encoding="utf-8")
    for s in ("lucide", "tabler"):
        assert Path(IC.SETS[s]["license_file"]).is_file()
    notices = ENGINES.parents[1] / "THIRD_PARTY_NOTICES.md"
    if notices.is_file():
        text = notices.read_text(encoding="utf-8")
        assert "Lucide icons 0.460.0" in text and "Tabler Icons 3.51.0, outline" in text


def test_loader_reads_each_bundle_once():
    IC._bundle.cache_clear()
    IC.svg("coin", "tabler")
    IC.svg("landmark", "lucide")
    IC.svg("banknote", "lucide")
    info = IC._bundle.cache_info()
    assert info.misses == 2 and info.hits >= 1


def test_every_icon_name_the_code_refers_to_resolves():
    names = set(R.ICON_MEANINGS.values()) | set(R.ICON_ALIASES.values()) | {"circle-dot"}
    assert len(names) > 50
    missing = sorted(n for n in names if not R._has_lucide(n))
    assert not missing, missing
    for meaning in list(R.ICON_MEANINGS)[:40]:
        assert IC.svg(R.icon_name(meaning), "lucide"), meaning
    src = "".join(p.read_text(encoding="utf-8") for p in (ENGINES / "forge").glob("*.py"))
    for lit in re.findall(r'icon_name\("([a-z0-9-]+)"\)', src):
        assert R._has_lucide(R.icon_name(lit)), lit


def test_search_and_paths_work_for_both_sets(tmp_path, monkeypatch):
    monkeypatch.setattr(IC, "CACHE", tmp_path / "cache")
    for s in ("lucide", "tabler"):
        hits = IC.search("money", set=s, limit=3)
        assert hits and all(Path(h["path"]).is_file() and h["path"].endswith(".svg") for h in hits), s
        p = IC.path(hits[0]["name"], s)
        assert p.read_text(encoding="utf-8") == IC.svg(hits[0]["name"], s)
    assert len(IC.index("lucide")) == 1539 and len(IC.index("tabler")) == 4855
    assert IC.has("landmark") and not IC.has("no-such-icon") and "landmark" in IC.names("lucide")


def test_png_masks_are_drawn_on_first_use_into_the_cache(tmp_path, monkeypatch):
    import numpy as np
    from PIL import Image
    monkeypatch.setattr(R, "ICON_CACHE", tmp_path / "forge")
    R._icon_png.cache_clear()
    out = Path(R._icon_png("landmark", "0A1A2F"))
    assert out.is_file() and tmp_path in out.parents
    im = Image.open(out).convert("RGBA")
    assert im.size == (192, 192)
    solid = [tuple(px) for row in np.asarray(im) for px in row if px[3] > 200]
    assert solid and all(px[:3] == (0x0A, 0x1A, 0x2F) for px in solid)
    assert 300 < len(solid) < 12000                      # a real drawing, not blank and not a filled square
    assert not list(out.parent.glob("*.tmp"))
    assert Path(R._icon_png("landmark", "0A1A2F")) == out    # second call: from the cache
    other = Path(R._icon_png("landmark", "FF0000"))
    assert other != out and other.is_file()


def test_unknown_name_falls_back_to_a_real_icon(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "ICON_CACHE", tmp_path / "forge")
    R._icon_png.cache_clear()
    p = R._icon_png("zzzz qqqq", "000000")
    assert p and Path(p).is_file()
