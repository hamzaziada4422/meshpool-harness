"""structure: keep, reorder and repeat the slides of a .pptx (the structure step before filling).

    structure.py SRC.pptx --order 1,2,5,5,11 -o OUT.pptx

The slides are listed by their position in SRC (1 = first). A number listed twice is duplicated (add_slide.py does the
package bookkeeping, so the copy has its own slide part and no shared speaker notes). Slides not listed are dropped,
hidden slides that are kept are shown, and clean.py removes the parts nothing uses. Masters, layouts and the theme are
untouched. Pure Python: no zip program needed, so it works on Windows.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "third_party" / "pptx" / "scripts"


def _sld_ids(xml: str) -> list[str]:
    return re.findall(r"<p:sldId [^>]*/>", xml)


def _slide_part(tmp: str, sld_id: str) -> str:
    rid = re.search(r'r:id="([^"]+)"', sld_id).group(1)
    rels = Path(tmp, "ppt", "_rels", "presentation.xml.rels").read_text(encoding="utf8")
    m = (re.search(rf'<Relationship [^>]*Id="{rid}"[^>]*Target="([^"]+)"', rels)
         or re.search(rf'<Relationship [^>]*Target="([^"]+)"[^>]*Id="{rid}"', rels))
    return m.group(1).split("/")[-1] if m else ""


def _run(cmd: list) -> None:
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit((p.stderr or p.stdout).strip() or f"{Path(str(cmd[1])).name} failed")


def _zip(src_dir: str, out: str) -> None:
    out_p = Path(out)
    if out_p.exists():
        out_p.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        first = Path(src_dir, "[Content_Types].xml")
        z.write(first, "[Content_Types].xml")                 # Office wants the content types part first
        for root, _dirs, files in os.walk(src_dir):
            for f in sorted(files):
                full = Path(root, f)
                rel = full.relative_to(src_dir).as_posix()
                if rel != "[Content_Types].xml":
                    z.write(full, rel)


def restructure(src: str, order: list[int], out: str) -> list[int]:
    tmp = tempfile.mkdtemp(prefix="structure.")
    try:
        with zipfile.ZipFile(src) as z:
            z.extractall(tmp)
        pres = Path(tmp, "ppt", "presentation.xml")
        ids = _sld_ids(pres.read_text(encoding="utf8"))
        bad = [n for n in order if n < 1 or n > len(ids)]
        if bad:
            sys.exit(f"{Path(src).name} has {len(ids)} slides; not found: {bad}")
        if not order:
            sys.exit("order is empty: list at least one slide")
        chosen: list[str] = []
        used: set[int] = set()
        for n in order:
            if n not in used:
                used.add(n)
                chosen.append(ids[n - 1])
                continue
            part = _slide_part(tmp, ids[n - 1])
            before = _sld_ids(pres.read_text(encoding="utf8"))
            _run([sys.executable, SCRIPTS / "add_slide.py", tmp, part])
            after = _sld_ids(pres.read_text(encoding="utf8"))
            new = [s for s in after if s not in before]
            if not new:
                sys.exit(f"could not duplicate slide {n}")
            chosen.append(new[-1])
        x = pres.read_text(encoding="utf8")
        x = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>", lambda m: "<p:sldIdLst>" + "".join(chosen) + "</p:sldIdLst>", x, flags=re.S)
        pres.write_text(x, encoding="utf8")
        for sid in chosen:                                    # a kept slide is shown
            sp = Path(tmp, "ppt", "slides", _slide_part(tmp, sid))
            s = sp.read_text(encoding="utf8")
            s2 = re.sub(r'(<p:sld\b[^>]*?) show="0"', r"\1", s, count=1)
            if s2 != s:
                sp.write_text(s2, encoding="utf8")
        _run([sys.executable, SCRIPTS / "clean.py", tmp])
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        _zip(tmp, out)
        return order
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("--order", required=True, help="slide numbers in the wanted order, e.g. 1,2,5,5,11")
    ap.add_argument("-o", required=True)
    a = ap.parse_args()
    try:
        order = [int(x) for x in a.order.split(",") if x.strip()]
    except ValueError:
        sys.exit("--order is a comma list of slide numbers, e.g. 1,2,5,5,11")
    if Path(a.o).resolve() == Path(a.src).resolve():
        sys.exit("-o is the source file; write a new file. The original is never changed.")
    restructure(a.src, order, a.o)
    print(f"{a.o}: {len(order)} slides in the order {','.join(map(str, order))}")


if __name__ == "__main__":
    main()
