"""Market sizing (TAM, SAM, SOM) and Venn diagrams: registered like the other diagrams, every tier shows its number,
its basis line and its share of the tier above (computed from the values), one accent tier, and the slide passes
the checks a reader would run."""
import json
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

import jsonschema  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.enum.dml import MSO_THEME_COLOR as TC  # noqa: E402

from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as V  # noqa: E402
from engines.forge import visual_check as VC  # noqa: E402

SCHEMA = json.loads((Path(R.__file__).parent / "schemas" / "slide.schema.json").read_text())


def _tam(**kw):
    s = {"archetype": "market_sizing", "id": "s", "node": "1",
         "title": "Egypt's SME lending market is EGP 1.9tn; EGP 22bn is reachable by 2028",
         "subtitle": "SME credit market sizing, Egypt, 2025", "unit": "EGP bn", "title_prov": ["F1"],
         "tiers": [{"label": "TAM", "name": "Total addressable market", "value": 1900,
                    "basis": "Credit demand of all formal and informal SMEs", "prov": ["F1"]},
                   {"label": "SAM", "name": "Serviceable available market", "value": 410,
                    "basis": "Formal SMEs with a digital payments history", "prov": ["F2"]},
                   {"label": "SOM", "name": "Serviceable obtainable market", "value": 22,
                    "basis": "5% of SAM by 2028", "prov": ["F3"]}],
         "takeaway": {"text": "A digital lender can reach EGP 22bn without branches", "prov": ["F3"]},
         "bullets": [{"text": "Formal, digitally visible firms hold a fifth of demand", "prov": ["F2"]},
                     {"text": "SOM assumes a 5% share of SAM", "prov": ["F3"]}],
         "source": "Source: central bank SME survey"}
    s.update(kw)
    return s


def _render(slides, tmp_path, name="d.pptx"):
    out = tmp_path / name
    r = R.render(slides, str(out))
    return r, Presentation(str(out)), out


def _texts(sl):
    return [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]


def test_market_sizing_is_registered_and_in_the_schema():
    from engines.forge import diagrams as D
    from engines.forge.tools import suggest_layouts
    assert D.ARCHETYPES["market_sizing"] == "market_sizing" and D.ARCHETYPES["tam_sam_som"] == "market_sizing"
    assert D.ARCHETYPES["venn"] == "venn"
    jsonschema.validate(_tam(source={"text": "Source: central bank SME survey"}), SCHEMA)
    msg = "Make a slide that shows the TAM, SAM, and SOM for SME lending in Egypt"
    assert suggest_layouts(msg)[0]["archetype"] == "market_sizing"


def test_market_sizing_draws_numbers_basis_and_computed_shares(tmp_path):
    r, prs, out = _render([_tam()], tmp_path)
    assert not [e for e in r["errors"] if "malformed" in e], r["errors"]
    sl = prs.slides[0]
    text = "\n".join(_texts(sl))
    assert "EGP 1.9tn" in text and "EGP 410bn" in text and "EGP 22bn" in text
    assert "22% of TAM" in text and "5.4% of SAM" in text          # 410 / 1900, 22 / 410
    for t in ("Credit demand of all formal", "digital payments history", "5% of SAM by 2028"):
        assert t in text
    circles = [sh for sh in sl.shapes if sh.name.startswith("ov_SizingCircle")]
    assert len(circles) == 3
    fills = [(sh.fill.fore_color.theme_color, sh.fill.fore_color.brightness) for sh in circles]
    assert all(c == TC.ACCENT_1 for c, _ in fills)                       # one family: the accent and its tints
    assert [b == 0 for _, b in fills] == [False, False, True]             # one accent tier: the SOM
    assert fills[0][1] > fills[1][1] > 0                                  # lightest outside, never a gray
    assert circles[0].width > circles[1].width > circles[2].width
    assert any(sh.name == "ov_SizingScale1" for sh in sl.shapes)           # 22 of 1900 cannot be drawn to scale
    prov = json.loads((tmp_path / "d.provenance.json").read_text())
    res = V.validate(str(out), provenance=prov, render=False)
    bad = [f for f in res["failures"] if f.get("status", "fail") == "fail" and f["rule"] in ("P5", "P8", "P9", "P13")]
    assert not bad, bad
    assert not [f for f in VC.check(str(out)) if f["rule"] in ("P31", "P33")]


def test_market_sizing_to_scale_and_as_bars(tmp_path):
    tiers = [dict(t, value=v) for t, v in zip(_tam()["tiers"], (100, 45, 12))]
    r, prs, _ = _render([_tam(tiers=tiers, unit="$bn")], tmp_path)
    sl = prs.slides[0]
    c = [sh for sh in sl.shapes if sh.name.startswith("ov_SizingCircle")]
    assert abs((c[1].width / c[0].width) ** 2 - 0.45) < 0.01                # areas follow the values
    assert not any(sh.name.startswith("ov_SizingScale") for sh in sl.shapes)
    r, prs, _ = _render([_tam(form="bars")], tmp_path, "b.pptx")
    bars = [sh for sh in prs.slides[0].shapes if sh.name.startswith("ov_SizingBar")]
    assert len(bars) == 3 and bars[0].width > bars[1].width > bars[2].width


def test_market_sizing_errors_are_precise():
    bad = _tam(tiers=[{"label": "TAM", "value": 10, "basis": "x"}, {"label": "SAM", "value": 20, "basis": "y"}])
    errs = R.schema_errors(bad)
    assert any("at most the tier above" in e for e in errs)
    nob = _tam(tiers=[{"label": "TAM", "value": 10}, {"label": "SAM", "value": 5, "basis": "y"}])
    assert any("no 'basis'" in e for e in R.schema_errors(nob))


def test_venn_two_and_three_sets(tmp_path):
    for k in (2, 3):
        s = {"archetype": "venn", "id": "s", "node": "1", "title": "Banks and fintechs meet in SME credit",
             "sets": [{"title": t, "text": "Short line"} for t in ("Banks", "Fintechs", "Telcos")[:k]],
             "overlap": {"title": "Partnership lending"}, "takeaway": {"text": "Partner, do not build"},
             "bullets": [{"text": "One"}, {"text": "Two"}], "source": "Source: interviews"}
        jsonschema.validate(dict(s, source={"text": s["source"]}), SCHEMA)
        assert R.schema_errors(s) == []
        r, prs, out = _render([s], tmp_path, f"v{k}.pptx")
        sl = prs.slides[0]
        circles = [sh for sh in sl.shapes if sh.name.startswith("ov_VennSet")]
        assert len(circles) == k and all(sh.text_frame.text.startswith(t) for sh, t in
                                         zip(circles, ("Banks", "Fintechs", "Telcos")))
        assert "Partnership lending" in "\n".join(_texts(sl))
        assert not [f for f in VC.check(str(out)) if f["rule"] in ("P31", "P33")]
    four = dict(s, sets=[{"title": t} for t in "ABCD"])
    assert any("2 or 3" in e for e in R.schema_errors(four))
