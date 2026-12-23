"""The quality bar: reference profile, grading thresholds, storage under the meshpool home, the model path (nothing is
sent when the model cannot read images) and the deck view's per-slide status endpoint."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
from PIL import Image, ImageDraw  # noqa: E402

from engines.forge import integrity, refbar as RB  # noqa: E402
from engines.forge import review as RV  # noqa: E402

W, H = 800, 450


def _blank():
    return Image.new("RGB", (W, H), "white")


def _empty_numbers():
    """The owner's "useless slide": two numbers on an otherwise empty page."""
    im = _blank()
    d = ImageDraw.Draw(im)
    d.rectangle((40, 30, 700, 60), fill=(20, 30, 60))
    d.text((60, 200), "38 bp 2021", fill="black")
    d.text((60, 260), "36 bp 2025", fill="black")
    return im


def _panels(n=4):
    """A full page: titled panels with header bands and tiles."""
    im = _blank()
    d = ImageDraw.Draw(im)
    d.rectangle((40, 30, 700, 60), fill=(20, 30, 60))
    cols = [(40, 420), (420, 760)]
    rows = [(90, 260), (270, 420)]
    for (x0, x1) in cols:
        for (y0, y1) in rows:
            d.rectangle((x0 + 4, y0, x1 - 4, y1), fill=(236, 241, 250), outline=(20, 30, 60))
            d.rectangle((x0 + 4, y0, x1 - 4, y0 + 24), fill=(20, 30, 60))
            d.rectangle((x0 + 20, y0 + 40, x0 + 120, y0 + 110), fill=(30, 91, 216))
            d.text((x0 + 140, y0 + 50), "Revenue grew 18% a year", fill="black")
            d.text((x0 + 140, y0 + 70), "Margin up four points", fill="black")
    return im


def _bar():
    pages = [RB.profile_page(_panels()) for _ in range(3)]
    return RB.bar_profile(pages)


# ------------------------------------------------------------------ profile
def test_profile_separates_an_empty_slide_from_a_full_one():
    e, f = RB.profile_page(_empty_numbers()), RB.profile_page(_panels())
    assert e["fill"] < 0.2 < 0.6 < f["fill"]
    assert e["containers"] < 0.1 < 0.5 < f["containers"]
    assert f["elements"] >= 4 > e["elements"]
    assert 0 < f["text"] and f["palette"] and f["palette"][0]["hex"]
    assert RB.profile_page(_panels()) == f                       # deterministic


def test_bar_profile_is_a_band_with_palette_and_fonts():
    a, b = RB.profile_page(_panels()), RB.profile_page(_panels())
    a["fonts"] = ["Georgia"]
    b["fonts"] = ["Georgia", "Arial"]
    bar = RB.bar_profile([a, b, RB.profile_page(_empty_numbers())])    # the near-empty page is not in the band
    assert bar["n"] == 2 and bar["pages_seen"] == 3
    for m in RB.METRICS:
        assert bar[m]["lo"] <= bar[m]["median"] <= bar[m]["hi"]
    assert bar["fonts"][0] == "Georgia" and bar["palette"]


# ------------------------------------------------------------------ thresholds
def test_grade_marks_the_empty_slide_not_ready_in_banker_words():
    g = RB.grade_page(RB.profile_page(_empty_numbers()), _bar())
    assert not g["ok"] and g["score"] < RB.READY
    assert any("empty" in p for p in g["problems"])
    assert g["fixes"]


def test_grade_accepts_a_slide_like_the_references():
    g = RB.grade_page(RB.profile_page(_panels()), _bar())
    assert g["ok"] and g["score"] >= 90 and g["problems"] == []


def test_text_on_the_page_without_panels_is_not_ready_even_when_full():
    im = _blank()
    d = ImageDraw.Draw(im)
    for y in range(80, 420, 14):
        d.text((40, y), "A bullet of plain text that runs across the page " * 2, fill="black")
    p = RB.profile_page(im)
    g = RB.grade_page(p, _bar())
    assert p["containers"] < RB.CONTAINER_FLOOR and not g["ok"]
    assert any("panel" in x for x in g["problems"])


def test_more_than_the_references_is_never_a_fault():
    bar = _bar()
    rich = dict(RB.profile_page(_panels()), fill=0.99, containers=0.95, elements=60, text=bar["text"]["lo"] / 2)
    assert RB.grade_page(rich, bar)["ok"]


def test_nearest_returns_the_closest_body_pages():
    pages = [{"profile": RB.profile_page(_panels()), "n": 1}, {"profile": RB.profile_page(_empty_numbers()), "n": 2}]
    got = RB.nearest(RB.profile_page(_panels()), pages, 3)
    assert [g["n"] for g in got] == [1]                           # the empty page is not offered as a reference


def test_default_bar_ships_with_the_engine_and_is_synthetic():
    pages = RB.default_pages()
    assert len(pages) >= 6 and all(Path(p["png"]).is_file() for p in pages)
    ab = RB.active_bar()
    assert ab["source"] == "default" or RB.references()
    assert "Synthetic" in (RB.DEFAULT_DIR / "README.txt").read_text()
    # the exemplars themselves meet their own bar
    bar = RB.bar_profile([p["profile"] for p in pages])
    assert sum(RB.grade_page(p["profile"], bar)["ok"] for p in pages) >= len(pages) - 1


# ------------------------------------------------------------------ storage
def _pdf(tmp_path, n=3):
    f = tmp_path / "bar deck.pdf"
    ims = [_panels() for _ in range(n)]
    ims[0].save(f, save_all=True, append_images=ims[1:])
    return f


def test_a_reference_is_stored_under_the_meshpool_home_and_removed(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    rec = RB.add_reference(str(_pdf(tmp_path)), "Our standard")
    d = home / "refbar" / "refs" / rec["id"]
    assert d.is_dir() and (d / "source.pdf").is_file() and (d / "meta.json").is_file()
    assert len(list((d / "pages").glob("p*.png"))) == 3 and rec["pages"] == 3
    assert [r["name"] for r in RB.references()] == ["Our standard"]
    ab = RB.active_bar()
    assert ab["source"] == "user" and len(ab["pages"]) == 3 and ab["refs"] == ["Our standard"]
    assert RB.remove_reference(rec["id"]) and not d.exists()
    assert RB.active_bar()["source"] == "default"
    assert not RB.remove_reference("../../etc")


def test_only_pptx_and_pdf_are_references(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    f = tmp_path / "x.docx"
    f.write_bytes(b"x")
    with pytest.raises(ValueError):
        RB.add_reference(str(f))
    assert not (tmp_path / "home" / "refbar").exists() or RB.references() == []


# ------------------------------------------------------------------ the model path
class Stub:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": self.reply}}]}


def _pngs(tmp_path):
    out = []
    for n, im in enumerate([_panels(), _empty_numbers(), _panels()], 1):
        p = tmp_path / f"slide_{n:02d}.png"
        im.save(p)
        out.append((n, p))
    return out


SLIDES = [{"archetype": "grid", "title": "a"}, {"archetype": "grid", "title": "b"}, {"archetype": "cover", "title": "c"}]


def test_nothing_is_sent_when_the_model_cannot_read_images(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(RV, "chain", lambda model=None: [])        # no reviewer model that reads images
    stub = Stub('{"score": 1, "gap": "x"}')
    res = RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path))
    assert stub.calls == [] and res["vision"] is False and res["sent"] == 0
    assert res["status"] == "ok"
    by = {s["n"]: s for s in res["slides"]}
    assert by[2]["ok"] is False and by[2]["problems"]               # the deterministic grade still works
    assert by[3]["skipped"] and by[3]["ok"]                          # a cover is not graded
    assert res["ready"] is False


def test_the_switches_keep_pages_from_the_model(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(RV, "chain", lambda model=None: ["vision-model"])
    stub = Stub('{"score": 9, "gap": ""}')
    monkeypatch.setenv("MH_REVIEW", "0")
    assert not RV.model_allowed({})
    RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path))
    monkeypatch.delenv("MH_REVIEW")
    monkeypatch.setenv("MH_REFBAR_MODEL", "0")
    RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path))
    monkeypatch.delenv("MH_REFBAR_MODEL")
    RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path), rules={"review": {"enabled": False}})
    RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path), use_model=False)
    assert stub.calls == []


def test_model_judges_the_slide_against_nearest_reference_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(RV, "chain", lambda model=None: ["vision-model"])
    stub = Stub('{"score": 4, "gap": "The left column is bullets under icons; build it as a framed matrix."}')
    res = RV.grade_deck("deck.pptx", slides=SLIDES, client=stub, pngs=_pngs(tmp_path))
    assert res["vision"] and res["model"] == "vision-model"
    assert len(stub.calls) == 2                                      # the two content slides; the cover is not sent
    content = stub.calls[0]["messages"][1]["content"]
    imgs = [c for c in content if c["type"] == "image_url"]
    assert 3 <= len(imgs) <= 4                                       # the slide and up to three reference pages
    by = {s["n"]: s for s in res["slides"]}
    assert by[1]["model_score"] == 4 and by[1]["ok"] is False        # the profile is fine, the model says no
    assert by[1]["problems"][-1].startswith("The left column")
    assert res["sent"] >= 6


def test_a_model_that_meets_the_bar_keeps_a_good_slide_ready(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(RV, "chain", lambda model=None: ["vision-model"])
    res = RV.grade_deck("deck.pptx", slides=SLIDES[:1], client=Stub('{"score": 8, "gap": ""}'),
                        pngs=_pngs(tmp_path)[:1])
    assert res["ready"] and res["slides"][0]["model_score"] == 8


def test_an_unusable_model_reply_leaves_the_deterministic_grade(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(RV, "chain", lambda model=None: ["vision-model"])
    res = RV.grade_deck("deck.pptx", slides=SLIDES[:1], client=Stub("no json here"), pngs=_pngs(tmp_path)[:1])
    assert res["slides"][0]["model_score"] is None and res["slides"][0]["ok"]


# ------------------------------------------------------------------ the deck view endpoint
def _deck(tmp_path, monkeypatch, quality=None):
    from meshpool_harness.ui import previews as PV
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    out = tmp_path / "Meshpool outputs" / "job1"
    out.mkdir(parents=True)
    deck = out / "deck.pptx"
    deck.write_bytes(b"pk")
    (out / "slides.json").write_text(json.dumps(SLIDES))
    if quality is not None:
        (out / "qa.json").write_text(json.dumps({"quality": quality}))
        integrity.sign(out / "qa.json", deck)               # as every build signs its own (engines/forge/integrity.sealing)
    monkeypatch.setattr(PV, "resolve", lambda root, rel: deck)
    return deck


def _get(path):
    from urllib.parse import urlparse
    from meshpool_harness.ui import deckbar_api as DB
    return DB.handle("GET", urlparse(path), b"")


def _post(path, body):
    from urllib.parse import urlparse
    from meshpool_harness.ui import deckbar_api as DB
    return DB.handle("POST", urlparse(path), json.dumps(body).encode())


def test_endpoint_reads_the_builds_quality_field(tmp_path, monkeypatch):
    q = {"ready": False, "slides": [{"n": 1, "ok": True, "problems": []},
                                    {"n": 2, "ok": False, "problems": ["Half the page is empty.", "No exhibit."]}]}
    _deck(tmp_path, monkeypatch, q)
    st, r = _get("/api/deckbar/grade?root=r&path=deck.pptx")
    assert st == 200 and r["state"] == "ready" and r["ready"] is False and r["source"] == "build"
    assert r["slides"][0] == {"n": 1, "ok": True, "problems": [], "reason": ""}
    assert r["slides"][1]["reason"] == "Half the page is empty." and r["slides"][1]["ok"] is False


def test_endpoint_falls_back_to_its_own_grade_when_the_build_has_none(tmp_path, monkeypatch):
    import time
    from meshpool_harness.ui import deckbar_api as DB
    _deck(tmp_path, monkeypatch)
    calls = []

    def fake(pptx, **kw):
        calls.append(pptx)
        return {"status": "ok", "ready": False, "source": "default", "vision": False, "refs": ["built-in bar"],
                "slides": [{"n": 1, "ok": False, "problems": ["The page is 70% empty: fill it."]},
                           {"n": 2, "ok": True, "problems": []}]}
    monkeypatch.setattr(RV, "grade_deck", fake)
    st, r = _get("/api/deckbar/grade?root=r&path=deck.pptx")
    assert r["state"] in ("working", "ready")
    for _ in range(50):
        if r["state"] == "ready":
            break
        time.sleep(0.1)
        st, r = _get("/api/deckbar/grade?root=r&path=deck.pptx")
    assert r["state"] == "ready" and r["ready"] is False
    assert r["slides"][0]["reason"].startswith("The page is 70% empty")
    _get("/api/deckbar/grade?root=r&path=deck.pptx")
    assert len(calls) == 1                                          # graded once per file version
    assert any((Path(tmp_path) / "home" / "refbar" / "grades").glob("*.json"))
    assert DB.view_of({"slides": []})["ready"] is None


def test_a_stale_build_grade_is_not_used_after_the_deck_changed(tmp_path, monkeypatch):
    import os
    deck = _deck(tmp_path, monkeypatch, {"ready": True, "slides": [{"n": 1, "ok": True, "problems": []}]})
    old = deck.stat().st_mtime - 100
    os.utime(deck.parent / "qa.json", (old, old))
    from meshpool_harness.ui import deckbar_api as DB
    assert DB._engine_quality(deck) is None


def test_a_deck_the_engine_did_not_build_has_no_status(tmp_path, monkeypatch):
    from meshpool_harness.ui import previews as PV
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    f = tmp_path / "plain.pptx"
    f.write_bytes(b"pk")
    monkeypatch.setattr(PV, "resolve", lambda root, rel: f)
    assert _get("/api/deckbar/grade?root=r&path=plain.pptx") == (200, {"state": "none"})


def test_rework_prompt_names_the_slide_and_its_gap_and_routes_to_the_deck_engine(tmp_path, monkeypatch):
    from meshpool_harness.office_intent import deck_followup
    deck = _deck(tmp_path, monkeypatch, {"ready": False, "slides": [{"n": 2, "ok": False, "problems": ["Nothing sits in a panel."]}]})
    st, r = _post("/api/deckbar/rework", {"root": "r", "path": "deck.pptx", "slide": 2})
    assert "slide 2" in r["prompt"] and "deck.pptx" in r["prompt"] and "Nothing sits in a panel." in r["prompt"]
    assert deck_followup(r["prompt"], str(deck))
    with pytest.raises(ValueError):
        _post("/api/deckbar/rework", {"root": "r", "path": "deck.pptx", "slide": "x"})


def test_reference_endpoints_add_list_and_remove(tmp_path, monkeypatch):
    from meshpool_harness.ui import server as S
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    up = S.UPLOADS / "t-refbar"
    up.mkdir(parents=True, exist_ok=True)
    f = up / "bar.pdf"
    f.write_bytes(_pdf(tmp_path).read_bytes())
    try:
        st, r = _post("/api/deckbar/add", {"paths": [str(f)], "name": "House"})
        assert st == 200 and r["source"] == "user" and r["refs"][0]["name"] == "House" and r["added"]
        st, r2 = _get("/api/deckbar")
        assert r2["refs"][0]["pages"] == 3 and set(r2["bar"]) == set(RB.METRICS)
        with pytest.raises(ValueError):
            _post("/api/deckbar/add", {"paths": [str(tmp_path / "not-an-upload.pdf")]})
        st, r3 = _post("/api/deckbar/remove", {"id": r["refs"][0]["id"]})
        assert r3["source"] == "default" and r3["refs"] == []
    finally:
        import shutil
        shutil.rmtree(up, ignore_errors=True)


def test_the_route_is_registered():
    from meshpool_harness.ui import routes_extra as RX, server as S
    assert ("/api/deckbar", "deckbar_api") in RX.AREAS and "/api/deckbar" in S.EXTRA_PREFIXES


def test_the_deck_bar_finds_the_grade_of_a_real_build(tmp_path, monkeypatch):
    """Only a grade signed by the build counts: a build whose qa.json was changed after signing would never show one."""
    import shutil
    from test_phase2_routes import ASK, FACTS, Writer
    from engines.forge import engine as E
    from meshpool_harness.ui import deckbar_api as DB
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "0")
    job = tmp_path / "job"
    job.mkdir()
    deck = Path(E.solve(ASK + FACTS, workdir=str(job), task_id="t", client=Writer(), files=[])["artifacts"][0])
    q = json.loads((job / "qa.json").read_text())
    assert "quality" in q and DB._engine_quality(deck) is not None
    (job / "qa.json").write_text(json.dumps({"quality": {"ready": True, "slides": [{"n": 1, "ok": True}]}}))
    assert DB._engine_quality(deck) is None
    shutil.rmtree(job)
