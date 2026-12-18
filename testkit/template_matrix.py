"""Build one reference deck on many slide masters and check each result.

    python testkit/template_matrix.py [out_dir] [--png] [--masters a.pptx b.potx ...]

With no --masters, the masters come from testkit/masters/make_matrix_masters.py (generated into out_dir/masters:
word marks, title bands, footer text, left stripes, 4:3, 16:10, a small 16:9) plus testkit/masters/hrc_master.pptx
(a designed master, followed exactly). For each master the deck goes through the product path: brand.learn on the
master, then render(**brand.render_kwargs(profile)). Then:

  mode       how the master was taken: "master" (its layouts and artwork kept), "strict" (followed exactly) or
             "forge" (refused: the deck uses the forge layout with the master's colours and fonts; "why" says why)
  validate   failed rules from validate_pptx
  spacing    spacing.audit findings (S1-S7)
  bounds     shapes that leave the page
  artwork    forge shapes that sit on the master's own artwork (a word mark, a band, footer text)
  title      content-slide titles that are not white on a master's title band (band masters only)
  layout     content slides drawn on a layout made for one purpose (a disclaimer, a quote, a picture)
  strict     master_check findings (designed masters with MH_FIRM_TEMPLATE_MODE=strict only; the default native
             mode draws the forge page on the firm's master and is checked like the others)

The report is out_dir/report.json; --png also renders every deck and writes out_dir/<master>/sheet.png and one
contact sheet of every master's pages at out_dir/matrix.png. Exit code 1 when any deck has a bounds or artwork
finding, or a master the generator meant to be accepted falls back to forge.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "testkit" / "masters"))

EMU = 914400
DECK = ROOT / "testkit" / "masters" / "matrix_deck.json"


def _boxes(shapes):
    for sh in shapes:
        if sh.left is None or sh.width is None:
            continue
        yield sh, (sh.left / EMU, sh.top / EMU, (sh.left + sh.width) / EMU, (sh.top + sh.height) / EMU)


def _overlap(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def artwork(prs) -> list[tuple[str, tuple]]:
    """The master's own artwork on content pages: non-placeholder shapes of the first master and its Title Only
    layout, without a full-page background."""
    from engines.forge.brand import find_layout
    W, H = prs.slide_width / EMU, prs.slide_height / EMU
    out = []
    try:
        lay = find_layout(prs, "Title Only")
    except KeyError:
        lay = None
    for holder in [prs.slide_masters[0]] + ([lay] if lay is not None else []):
        for sh, b in _boxes(holder.shapes):
            if sh.is_placeholder or (b[2] - b[0]) * (b[3] - b[1]) > W * H * 0.85:
                continue
            out.append((sh.name, b))
    return out


def check_deck(deck: str, prof: dict, band: float | None) -> dict:
    from engines.forge import spacing as SP
    from engines.forge import validate_pptx as V
    from pptx import Presentation
    prs = Presentation(deck)
    W, H = prs.slide_width / EMU, prs.slide_height / EMU
    art = artwork(prs) if prof.get("template_mode") == "master" else []
    bounds, hits, titles = [], [], []
    for n, sl in enumerate(prs.slides, 1):
        for sh, b in _boxes(sl.shapes):
            if b[0] < -0.01 or b[1] < -0.01 or b[2] > W + 0.01 or b[3] > H + 0.01:
                bounds.append(f"slide {n}: {sh.name} leaves the page {tuple(round(v, 2) for v in b)}")
            if n == 1 or sh.is_placeholder:
                continue                                         # the cover has its own layout; titles sit in bands
            for name, a in art:
                if band and a[1] <= 0.05 and a[3] <= band + 0.08 and b[1] >= a[3] - 0.01:
                    continue
                ov = _overlap(a, b)
                if ov > 0.02:
                    hits.append(f"slide {n}: {sh.name} sits on the master's {name} ({ov:.2f} sq in)")
        if band and n > 1 and sl.shapes.title is not None:
            t = sl.shapes.title
            runs = [r for p in t.text_frame.paragraphs for r in p.runs if r.text.strip()]
            cols = {str(r.font.color.theme_color) if r.font.color and r.font.color.type is not None else "inherit"
                    for r in runs}
            tb = (t.left / EMU, t.top / EMU, (t.left + t.width) / EMU, (t.top + t.height) / EMU)
            if tb[3] > band + 0.05 or not cols <= {"BACKGROUND_1 (14)", "ACCENT_3 (7)", "inherit"}:
                titles.append(f"slide {n}: title {tuple(round(v, 2) for v in tb)} colours {sorted(cols)}")
    res = V.validate(deck)
    fails = [f"{f.get('rule')}: {str(f.get('detail') or f.get('message') or '')[:120]}"
             for f in res.get("failures", []) if f.get("status", "fail") == "fail"
             and f.get("rule") not in ("P12", "P15")]          # no outline, and a test deck of grids: not the master's
    sp = [f"slide {r['n']}: {f.get('code')} {str(f.get('detail') or f.get('msg') or '')[:100]}"
          for r in SP.audit(deck) for f in r["findings"]]
    from engines.forge.brand import _special_layout
    from engines.forge.render import firm_mode
    lays = [sl.slide_layout.name for sl in prs.slides]
    odd = [f"slide {n}: drawn on the master's '{nm}' layout" for n, nm in enumerate(lays, 1)
           if n > 1 and prof.get("template_mode") == "master" and _special_layout(nm, set()) == 2]
    out = {"validate": fails, "spacing": sp, "bounds": bounds, "artwork": hits, "title": titles,
           "layouts": lays, "layout": odd}
    if prof.get("strict_master") and firm_mode() == "strict":
        from engines.forge import master_check as MCK
        r = MCK.check(deck, prof.get("template"), {"text": prof.get("rules_text") or ""})
        out["strict"] = [str(f)[:160] for f in r.get("findings", [])]
    return out


def png(deck: Path, dst: Path) -> list[Path]:
    from engines.forge.common import find_soffice
    so = find_soffice()
    if not so or not shutil.which("pdftoppm"):
        return []
    dst.mkdir(parents=True, exist_ok=True)
    subprocess.run([so, "--headless", "--convert-to", "pdf", "--outdir", str(dst), str(deck)],
                   capture_output=True, timeout=300, check=False)
    pdf = dst / (deck.stem + ".pdf")
    if not pdf.exists():
        return []
    subprocess.run(["pdftoppm", "-r", "50", "-png", str(pdf), str(dst / "p")], capture_output=True, timeout=300, check=False)
    return sorted(dst.glob("p-*.png"))


def sheet(rows: list[tuple[str, list[Path]]], out: Path) -> None:
    from PIL import Image, ImageDraw
    rows = [(n, ps) for n, ps in rows if ps]
    if not rows:
        return
    ims = [[Image.open(p).convert("RGB") for p in ps] for _, ps in rows]
    w = max(i.width for r in ims for i in r)
    h = max(i.height for r in ims for i in r)
    cols = max(len(r) for r in ims)
    lab = 160
    canvas = Image.new("RGB", (lab + cols * (w + 8), len(rows) * (h + 8)), "#9a9a9a")
    d = ImageDraw.Draw(canvas)
    for r, ((name, _), row) in enumerate(zip(rows, ims)):
        d.text((8, r * (h + 8) + 8), name, fill="black")
        for c, im in enumerate(row):
            canvas.paste(im, (lab + c * (w + 8), r * (h + 8)))
    canvas.save(out)


def run(out: Path, masters: list[Path] | None = None, pictures: bool = False) -> dict:
    from engines.forge import brand as B
    from engines.forge import render as R
    out.mkdir(parents=True, exist_ok=True)
    expect: dict[str, str | None] = {}
    if not masters:
        import make_matrix_masters as MM
        mdir = out / "masters"
        MM.build_all(str(mdir))
        masters = sorted(mdir.glob("*.pptx")) + [ROOT / "testkit" / "masters" / "hrc_master.pptx"]
        expect = {k: v.get("expect") for k, v in MM.SPECS.items()}
        expect["hrc_master"] = "strict"
    slides = json.loads(DECK.read_text(encoding="utf-8"))
    report, rows = {}, []
    for m in masters:
        name = Path(m).stem
        d = out / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        prof = B.learn([str(m)], name=name, folder=str(d / "profile"))
        kw = B.render_kwargs(prof)
        deck = d / "deck.pptx"
        res = R.render(json.loads(json.dumps(slides)), str(deck), **kw)
        mode = "strict" if prof.get("strict_master") else prof.get("template_mode")
        entry = {"mode": mode, "why": prof.get("master_note") or "", "band": prof.get("master_band"),
                 "render_errors": res.get("errors", []), **check_deck(str(deck), prof, prof.get("master_band"))}
        want = expect.get(name)
        entry["expected_mode"] = want
        entry["mode_ok"] = want is None or want == mode
        report[name] = entry
        if pictures:
            ps = png(deck, d / "r")
            sheet([(name, ps)], d / "sheet.png")
            rows.append((name, ps))
    if pictures:
        sheet(rows, out / "matrix.png")
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def failed(report: dict) -> list[str]:
    bad = []
    for name, e in report.items():
        if not e["mode_ok"]:
            bad.append(f"{name}: taken as {e['mode']}, expected {e['expected_mode']} ({e['why']})")
        for k in ("bounds", "artwork", "title", "layout", "render_errors"):
            bad += [f"{name}: {x}" for x in e.get(k, [])]
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", nargs="?", default=str(ROOT / "testkit" / "out" / "template_matrix"))
    ap.add_argument("--png", action="store_true", help="render pages and contact sheets (needs LibreOffice)")
    ap.add_argument("--masters", nargs="*", help="master or deck files to test instead of the generated set")
    a = ap.parse_args(argv)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    rep = run(Path(a.out), [Path(p) for p in a.masters] if a.masters else None, a.png)
    for name, e in rep.items():
        print(f"{name:16s} {e['mode']:7s} validate={len(e['validate']):2d} spacing={len(e['spacing']):2d} "
              f"bounds={len(e['bounds'])} artwork={len(e['artwork'])} title={len(e['title'])} layout={len(e['layout'])}"
              + (f" strict={len(e['strict'])}" if "strict" in e else "") + (f"  ({e['why']})" if e["why"] else ""))
    bad = failed(rep)
    for b in bad:
        print("FAIL", b)
    print(f"report: {Path(a.out) / 'report.json'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
