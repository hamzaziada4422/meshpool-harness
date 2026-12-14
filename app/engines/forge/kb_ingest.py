"""Add a folder of PowerPoint files (.pptx, and .potx templates split into their slides) to the slide knowledge base:
one item per slide and per large top-level group, deduplicated by structure, with a thumbnail, a heuristic category
and a quality score.

    python -m engines.forge.kb ingest FOLDER [--no-thumbs]

Everything is written inside the library folder (kb.location(): MESHPOOL_KB or the data folder's slide-library;
library/ingested/<category>/<id>.pptx, thumbs/<id>.webp and rows in library/labels.sqlite, table `ingested`), never
into the repo or the app. The original items table is not changed. Vision labels can be added later with
`python -m engines.forge.kb labels`. Files saved by tools that leave a template's content type or relationships to
slides they removed are repaired in memory first (repair_package).
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from lxml import etree
from meshpool_harness.core.swallowed import swallowed

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU = 914400

KEYWORDS = [  # (category, pattern over the item's text), first match wins
    ("agenda_toc", r"\b(agenda|contents|table of contents)\b"),
    ("risk_matrix", r"\b(likelihood|probability)\b.*\bimpact\b|\bimpact\b.*\b(likelihood|probability)\b|risk matrix"),
    ("gantt", r"\bgantt\b|\bworkstream"),
    ("timeline_roadmap", r"\b(timeline|roadmap|milestone|phase \d|q[1-4] ?20\d\d|20[1-3]\d\s*[-–]\s*20[1-3]\d)\b"),
    ("hierarchy_org", r"\b(ceo|cfo|coo|org(anisation|anization)? chart|reports to|head of)\b"),
    ("issue_tree", r"\b(issue tree|driver tree|logic tree|hypothesis tree)\b"),
    ("pyramid_funnel", r"\b(pyramid|funnel)\b"),
    ("cycle", r"\b(cycle|circular|flywheel|loop)\b"),
    ("venn_overlap", r"\bvenn\b"),
    ("matrix_framework", r"\b(swot|strengths|weaknesses|2x2|matrix|porter|bcg)\b"),
    ("process_flow", r"\b(step \d|process|stage \d|workflow)\b"),
    ("team_profile", r"\b(our team|meet the team|founder|team members)\b"),
    ("closing_contact", r"\b(thank you|contact us|questions\?)\b"),
    ("kpi_metrics", r"\b(kpi|key metrics|at a glance)\b"),
]


def struct_hash(node) -> str:
    """Hash of a shape tree's structure: geometry, nesting and fills, without ids, names, positions or text."""
    n = copy.deepcopy(node)
    for el in n.iter():
        if not isinstance(el.tag, str):
            continue
        for k in list(el.attrib):
            if k in ("id", "name", "descr", "title", "x", "y", "uniqueId") or k.startswith("{%s}" % R):
                del el.attrib[k]
        if el.tag == f"{{{A}}}t":
            el.text = ""
    return hashlib.sha1(etree.tostring(n, method="c14n")).hexdigest()[:16]


PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
SLIDE_LAYOUT_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"


def repair_package(data: bytes) -> bytes:
    """A .pptx or .potx as a package python-pptx opens: a template's main content type becomes a presentation's;
    relationships to parts that are not in the file are dropped (with the slide list entries that used them), and
    references to dropped relationships are removed. A slide that lost the link to its layout is mended by
    mend_slides (ingest_files does it); broken() says why a package still cannot be used. Bytes that are not a
    readable zip come back unchanged."""
    import posixpath
    import zipfile
    try:
        zin = zipfile.ZipFile(io.BytesIO(data))
        files = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    except (zipfile.BadZipFile, OSError, ValueError, KeyError):
        return data
    names = set(files)
    changed = False
    ct = files.get("[Content_Types].xml", b"")
    if b"presentationml.template.main+xml" in ct:
        files["[Content_Types].xml"] = ct.replace(b"presentationml.template.main+xml",
                                                  b"presentationml.presentation.main+xml")
        changed = True
    for rn in [n for n in list(files) if n.endswith(".rels")]:
        try:
            root_ = etree.fromstring(files[rn])
        except etree.XMLSyntaxError:
            continue
        base = posixpath.dirname(posixpath.dirname(rn))
        gone = []
        for rel in list(root_):
            if rel.get("TargetMode") == "External":
                continue
            t = rel.get("Target") or ""
            tp = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t))
            if tp not in names:
                root_.remove(rel)
                gone.append(rel.get("Id"))
        owner = posixpath.join(base, posixpath.basename(rn)[:-5])
        if not gone:
            continue
        changed = True
        files[rn] = etree.tostring(root_, xml_declaration=True, encoding="UTF-8", standalone=True)
        keep = {r.get("Id") for r in root_}
        if owner in files:
            try:
                doc = etree.fromstring(files[owner])
            except etree.XMLSyntaxError:
                continue
            hit = False
            for el in list(doc.iter()):
                if not isinstance(el.tag, str):
                    continue
                for k, v in list(el.attrib.items()):
                    if k.startswith(f"{{{R}}}") and v not in keep:
                        hit = True
                        if owner == "ppt/presentation.xml" and el.getparent() is not None:
                            el.getparent().remove(el)
                            break
                        del el.attrib[k]
            if hit:
                files[owner] = etree.tostring(doc, xml_declaration=True, encoding="UTF-8", standalone=True)
    if not changed:
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out.getvalue()


CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_EMBED = re.compile(rb'<a:blip\b(?![^>]*\br:(?:embed|link)=)[^>]*>|<c:chart\b(?![^>]*\br:id=)[^>]*>')


def mend_slides(data: bytes) -> tuple[bytes, bool]:
    """A (repaired) package whose slides lost the link to their layout, with each such slide pointed at the package's
    first slide layout: (bytes, partial). partial is True when a slide also lost pictures or charts (their parts are
    gone; they are left out, never rebuilt). A package with no slide layout at all cannot be mended and comes back
    unchanged. Bytes that are not a readable zip come back unchanged."""
    import posixpath
    import zipfile
    try:
        zin = zipfile.ZipFile(io.BytesIO(data))
        files = {i.filename: zin.read(i.filename) for i in zin.infolist()}
    except (zipfile.BadZipFile, OSError, ValueError, KeyError):
        return data, False
    layouts = sorted((n for n in files if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n)),
                     key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
    slides = [n for n in files if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    if not layouts or not slides:
        return data, False
    changed, partial = False, False
    for n in slides:
        if _EMBED.search(files[n]):
            partial = True
        d, b = posixpath.split(n)
        rn = posixpath.join(d, "_rels", b + ".rels")
        if rn in files:
            try:
                root_ = etree.fromstring(files[rn])
            except etree.XMLSyntaxError:
                root_ = etree.Element(f"{{{PKG_REL}}}Relationships", nsmap={None: PKG_REL})
        else:
            root_ = etree.Element(f"{{{PKG_REL}}}Relationships", nsmap={None: PKG_REL})
        if any(r_.get("Type") == SLIDE_LAYOUT_REL for r_ in root_):
            continue
        ids = {r_.get("Id") for r_ in root_}
        k = 1
        while f"rId{k}" in ids:
            k += 1
        rel = etree.SubElement(root_, f"{{{PKG_REL}}}Relationship")
        rel.set("Id", f"rId{k}")
        rel.set("Type", SLIDE_LAYOUT_REL)
        rel.set("Target", posixpath.relpath(layouts[0], d))
        files[rn] = etree.tostring(root_, xml_declaration=True, encoding="UTF-8", standalone=True)
        changed = True
    if not changed:
        return data, partial
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out.getvalue(), partial


def broken(data: bytes) -> str:
    """Why a (repaired) package cannot give usable slides, or '': a slide that has lost its own links (its layout,
    pictures and charts: a slide cut out of a template by a tool that dropped them)."""
    import posixpath
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
    except zipfile.BadZipFile:
        return "it is not a PowerPoint file"
    if "ppt/presentation.xml" not in names:
        return "it is not a PowerPoint file"
    slides = [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    if not slides:
        return "it has no slides"
    for n in slides:
        d, b = posixpath.split(n)
        rn = posixpath.join(d, "_rels", b + ".rels")
        if rn not in names or SLIDE_LAYOUT_REL.encode() not in z.read(rn):
            return "the slides in them lost their links to their layout, pictures and charts"
    return ""


def strip_meta(one: bytes) -> tuple[bytes, str]:
    """A one-slide deck without what a template carries for its own use: a "Keywords: ..." line (returned, for the
    index) and help boxes above the slide's top edge. (bytes, keywords)."""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(one))
    sl = prs.slides[0]
    kw, gone = "", 0
    for sh in list(sl.shapes):
        text = sh.text_frame.text if sh.has_text_frame else ""
        top, h = sh.top, sh.height
        meta = bool(text) and bool(keywords_of([text]))
        above = top is not None and h is not None and (top + h <= 0.05 * EMU or (text.strip() and top < 0))
        if meta or above:
            if meta and not kw:
                kw = keywords_of([text])
            sh._element.getparent().remove(sh._element)
            gone += 1
    if not gone:
        return one, kw
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue(), kw


def _one_slide(src: bytes, keep: int) -> bytes:
    """The deck with only slide `keep` (0-based): the other slides and every part only they used (notes, media,
    charts) are left out. Done on the zip, so a large template is read once per slide without building it in memory
    again (python-pptx kept a 13 MB template's every part per slide)."""
    return _Split(src).slide(keep)


class _Split:
    """A package read once, cut into one-slide packages."""

    def __init__(self, src: bytes):
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(src))
        self.files = {i.filename: z.read(i.filename) for i in z.infolist() if not i.is_dir()}
        pres = etree.fromstring(self.files["ppt/presentation.xml"])
        self.pres = pres
        lst = pres.find(f"{{{P}}}sldIdLst")
        self.sld = [] if lst is None else [el.get(f"{{{R}}}id") for el in lst]
        self.prels = etree.fromstring(self.files["ppt/_rels/presentation.xml.rels"])

    def __len__(self):
        return len(self.sld)

    @staticmethod
    def _rels_name(part):
        import posixpath
        d, b = posixpath.split(part)
        return posixpath.join(d, "_rels", b + ".rels")

    def _targets(self, part, rels_xml):
        import posixpath
        base = posixpath.dirname(part)
        out = []
        for rel in etree.fromstring(rels_xml):
            if rel.get("TargetMode") == "External":
                continue
            t = rel.get("Target") or ""
            out.append(t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t)))
        return out

    def slide(self, keep: int) -> bytes:
        import zipfile
        rid = self.sld[keep]
        pres = copy.deepcopy(self.pres)
        lst = pres.find(f"{{{P}}}sldIdLst")
        for el in list(lst):
            if el.get(f"{{{R}}}id") != rid:
                lst.remove(el)
        drop = set(self.sld) - {rid}
        prels = copy.deepcopy(self.prels)
        for rel in list(prels):
            if rel.get("Id") in drop:
                prels.remove(rel)
        files = dict(self.files)
        files["ppt/presentation.xml"] = etree.tostring(pres, xml_declaration=True, encoding="UTF-8", standalone=True)
        files["ppt/_rels/presentation.xml.rels"] = etree.tostring(prels, xml_declaration=True, encoding="UTF-8",
                                                                  standalone=True)
        reach, todo = set(), []
        for t in self._targets("", files.get("_rels/.rels", b"<Relationships/>")):
            todo.append(t)
        while todo:
            part = todo.pop()
            if part in reach or part not in files:
                continue
            reach.add(part)
            rn = self._rels_name(part)
            if rn in files:
                reach.add(rn)
                todo += self._targets(part, files[rn])
        keep_names = reach | {"[Content_Types].xml", "_rels/.rels"}
        ct = etree.fromstring(files["[Content_Types].xml"])
        for ov in list(ct):
            if etree.QName(ov).localname == "Override" and (ov.get("PartName") or "").lstrip("/") not in keep_names:
                ct.remove(ov)
        files["[Content_Types].xml"] = etree.tostring(ct, xml_declaration=True, encoding="UTF-8", standalone=True)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n in sorted(keep_names, key=lambda n: (n != "[Content_Types].xml", n)):
                if n in files:
                    z.writestr(n, files[n])
        return out.getvalue()


def _only_shape(one: bytes, shape_index: int) -> bytes:
    """A one-slide deck reduced to one top-level shape (a component)."""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(one))
    tree = prs.slides[0].shapes._spTree
    kids = [k for k in tree if etree.QName(k).localname not in ("nvGrpSpPr", "grpSpPr", "extLst")]
    for i, k in enumerate(kids):
        if i != shape_index:
            tree.remove(k)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def keywords_of(texts: list[str]) -> str:
    """The words of a "Keywords: a, b" line a template carries for its own search, or ''."""
    for t in texts:
        m = re.match(r"\s*(?:keywords?|tags?)\s*:\s*(.+)", t, re.I)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()[:200]
    return ""


def _singular(text: str) -> str:
    return " ".join(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
                    for w in re.findall(r"[A-Za-z]+", text or ""))


def describe(data: bytes, hint: str = "") -> dict:
    """Metadata of a one-slide deck: text, node count, preset geometry counts, colours, fonts, bounding box, charts and
    tables, and a heuristic category (from the title, a "Keywords:" line, the source file's name in `hint`, and the
    text)."""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    sl = prs.slides[0]
    W, H = prs.slide_width, prs.slide_height
    tree = sl.shapes._spTree
    xml = etree.tostring(tree).decode()
    texts = [t.text for t in tree.iter(f"{{{A}}}t") if t.text and t.text.strip()]
    presets: dict[str, int] = {}
    for g in tree.iter(f"{{{A}}}prstGeom"):
        presets[g.get("prst")] = presets.get(g.get("prst"), 0) + 1
    boxes = [(s.left, s.top, s.left + s.width, s.top + s.height) for s in sl.shapes
             if s.left is not None and s.width is not None]
    if boxes:
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    else:
        x0 = y0 = x1 = y1 = 0
    charts = len(re.findall(r'graphicData uri="[^"]*/chart"', xml))
    tables = xml.count("<a:tbl>") + xml.count(":tbl>") // 2
    title = next((s.text_frame.text for s in sl.shapes if s.is_placeholder and s.has_text_frame
                  and s.placeholder_format.type in (1, 3) and s.text_frame.text.strip()), "")
    text = " ".join(texts)
    keywords = keywords_of(texts)
    cat = "chart" if charts else ("table" if tables else None)
    if cat is None:
        low = " ".join([title, keywords, _singular(keywords), _singular(hint), text]).lower()
        cat = next((c for c, pat in KEYWORDS if re.search(pat, low)), None)
    if cat is None:
        if presets.get("chevron", 0) + presets.get("homePlate", 0) >= 3:
            cat = "process_flow"
        elif sum(presets.values()) <= 3 and len(texts) <= 1:
            cat = "shape_basic"
        else:
            cat = "text_layout" if len(text.split()) > 40 else "other"
    return {"title": title[:200], "text_sample": text[:400], "keywords": keywords,
            "n_nodes": sum(1 for _ in sl.shapes), "presets": presets,
            "colors": sorted(set(re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', xml)))[:12],
            "fonts": sorted(set(re.findall(r'typeface="([^"+][^"]*)"', xml)))[:6],
            "w_in": round((x1 - x0) / EMU, 3), "h_in": round((y1 - y0) / EMU, 3),
            "area_pct": round(100 * (x1 - x0) * (y1 - y0) / max(1, W * H), 1), "category": cat,
            "hash": struct_hash(tree)}


def components(data: bytes, min_area_pct: float = 6.0, min_children: int = 3) -> list[int]:
    """Top-level groups worth keeping as components: at least min_children shapes and min_area_pct of the slide."""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    W, H = prs.slide_width, prs.slide_height
    tree = prs.slides[0].shapes._spTree
    kids = [k for k in tree if etree.QName(k).localname not in ("nvGrpSpPr", "grpSpPr", "extLst")]
    out = []
    for i, k in enumerate(kids):
        if etree.QName(k).localname != "grpSp":
            continue
        n = sum(1 for c in k if etree.QName(c).localname in ("sp", "grpSp", "graphicFrame", "pic", "cxnSp"))
        ext = k.find(f"{{{P}}}grpSpPr/{{{A}}}xfrm/{{{A}}}ext")
        if ext is None or n < min_children:
            continue
        if 100 * int(ext.get("cx")) * int(ext.get("cy")) / max(1, W * H) >= min_area_pct:
            out.append(i)
    return out


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:48] or "deck"


def thumbnails(files: list[Path], out_dir: Path, width: int = 320, chunk: int = 40, timeout: int = 120,
               single_timeout: int = 40, cancel=None) -> dict[str, Path]:
    """One WebP thumbnail per one-slide deck (LibreOffice -> PDF -> pypdfium2). LibreOffice is the one the app uses
    (office_runtime: the copy bundled in the app, a system one only for developers), run the way every one-off
    conversion runs (lo_run.run_soffice: the clean environment, its own process group killed whole on a timeout) with
    a throwaway profile that carries the bundled fonts. Converts in chunks; when a chunk hangs or misses files, those
    are retried one at a time with a short timeout, so one stuck file never blocks the batch. Every file it writes is
    in out_dir or a temporary folder, never in the app. Returns {file stem: thumbnail path}."""
    from .common import _profile_fonts, find_soffice
    import pypdfium2 as pdfium
    from meshpool_harness import pdfium_lock as PL
    soffice = find_soffice()
    if not soffice or not files:
        return {}
    from meshpool_harness import lo_run
    out_dir.mkdir(parents=True, exist_ok=True)
    done: dict[str, Path] = {}

    def convert(batch, tmp, limit):
        from meshpool_harness import lo_shared          # the shared LibreOffice first: nothing new is started
        if lo_shared.run(soffice, ["--headless", "--convert-to", "pdf", "--outdir", tmp] + [str(f) for f in batch],
                         tmp, limit) and all((Path(tmp) / (Path(f).stem + ".pdf")).is_file() for f in batch):
            return
        prof = Path(tmp) / "profile"
        if not prof.exists():
            _profile_fonts(prof)
        cmd = [soffice, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore", "--convert-to", "pdf",
               "--outdir", tmp] + [str(f) for f in batch]
        try:
            lo_run.run_soffice(cmd, limit)
        except (subprocess.TimeoutExpired, OSError) as _swx:
            swallowed(_swx, "forge.kb_ingest.convert")

    for i in range(0, len(files), chunk):
        if cancel is not None and cancel():
            break
        part = files[i:i + chunk]
        tmp = tempfile.mkdtemp(prefix="meshpool-kbthumb-")
        try:
            convert(part, tmp, timeout)
            for f in part:
                pdf = Path(tmp) / (f.stem + ".pdf")
                if not pdf.exists():
                    convert([f], tmp, single_timeout)
                if not pdf.exists():
                    continue
                try:
                    with PL.LOCK:                          # PDFium is not thread-safe: the app-wide lock
                        doc = pdfium.PdfDocument(str(pdf))
                        try:
                            pg = doc[0]
                            try:
                                im = PL.page_image(pg, scale=width / pg.get_width())
                            finally:
                                pg.close()
                        finally:
                            doc.close()
                except Exception:                          # noqa: BLE001 - a broken PDF is a missing thumbnail
                    continue
                t = out_dir / (f.stem + ".webp")
                im.save(t, quality=70)
                done[f.stem] = t
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return done


def ingest(folder: str, thumbs: bool = True, tier: str = "business", with_components: bool = True) -> dict:
    """Ingest every .pptx/.potx under folder into the library (kb.location()). Returns counts."""
    from . import kb
    r = kb.location()
    if not (r / "library" / "components.db").is_file():
        return {"error": "no slide library here: set MESHPOOL_KB, or add files with `meshpool library add PATH`"}
    files = [f for f in sorted(Path(folder).rglob("*")) if f.suffix.lower() in (".pptx", ".potx")
             and not f.name.startswith("~$") and f.is_file()]
    return ingest_files(files, thumbs=thumbs, tier=tier, with_components=with_components)


def ingest_files(files: list[Path], thumbs: bool = True, tier: str = "business", with_components: bool = True,
                 grp: str = "ingested", progress=None, cancel=None) -> dict:
    """Ingest these .pptx/.potx files (a template is split into its slides) into the library at kb.location().
    progress(done, total, phase) is called as it goes; cancel() returning True stops it between files (what was
    added stays). Returns counts, with "new_ids"."""
    from . import kb
    r = kb.location()
    if not (r / "library" / "components.db").is_file():
        return {"error": "no slide library here"}
    con = kb.connect(write=True)
    try:
        seen = {row[0] for row in con.execute("SELECT hash FROM lab.ingested WHERE hash IS NOT NULL")}
        b = kb.builtin_root()                              # a slide the built-in library already has is not added again
        if b is not None and (b / "library" / "labels.sqlite").is_file():
            bc = sqlite3.connect(f"file:{b / 'library' / 'labels.sqlite'}?mode=ro", uri=True, timeout=10)
            try:
                seen |= {row[0] for row in bc.execute("SELECT hash FROM ingested WHERE hash IS NOT NULL")}
            except sqlite3.Error:
                pass
            finally:
                bc.close()
        have = {row[0] for row in con.execute("SELECT id FROM lab.ingested")}
    finally:
        con.close()
    stats = {"files": 0, "slides": 0, "items": 0, "duplicates": 0, "errors": 0, "thumbnails": 0, "broken": 0}
    new: list[dict] = []
    for fi, f in enumerate(files):
        if cancel is not None and cancel():
            break
        if progress:
            progress(fi, len(files), "slides")
        stats["files"] += 1
        try:
            src = Path(f).read_bytes()
            fixed = repair_package(src)
            why = broken(fixed)
            if why:                                        # a slide cut out of its deck: pointed at a layout again
                mended, part = mend_slides(fixed)
                if not broken(mended):
                    fixed, why = mended, ""
                    stats["mended"] = stats.get("mended", 0) + 1
                    if part:
                        stats["partial"] = stats.get("partial", 0) + 1
            if why:                                        # counted with the reason, never a failure
                stats["broken"] += 1
                stats.setdefault("broken_files", []).append(str(f))
                stats.setdefault("broken_reason", {})[str(f)] = why
                stats.setdefault("broken_why", {}).setdefault(why, 0)
                stats["broken_why"][why] += 1
                continue
            split = _Split(fixed)
            n_slides = len(split)
        except Exception:                                  # noqa: BLE001 - an unreadable file is counted, not fatal
            stats["errors"] += 1
            continue
        stem = _slug(Path(f).stem)
        hint = re.sub(r"[-_]+", " ", Path(f).stem)
        for k in range(n_slides):
            if cancel is not None and cancel():
                break
            stats["slides"] += 1
            try:
                one = split.slide(k)
                pieces = [("full_slide", None, one)]
                if with_components:
                    pieces += [("partial_slide", j, _only_shape(one, j)) for j in components(one)]
            except Exception:                              # noqa: BLE001
                stats["errors"] += 1
                continue
            for scope, j, data in pieces:
                try:
                    data, kw = strip_meta(data)
                    d = describe(data, " ".join((hint, kw)))
                    d["keywords"] = d["keywords"] or kw
                except Exception:                          # noqa: BLE001
                    stats["errors"] += 1
                    continue
                key = f"{d['hash']}:{round(d['w_in'] * 4)}:{round(d['h_in'] * 4)}"
                if key in seen:
                    stats["duplicates"] += 1
                    continue
                seen.add(key)
                iid = f"ing_{stem}_s{k + 1:03d}" + (f"_c{j:02d}" if j is not None else "")
                if iid in have:                            # another file with the same name: its own id
                    iid += "_" + hashlib.sha1(src).hexdigest()[:6]
                    if iid in have:
                        continue
                have.add(iid)
                rel = Path("library") / "ingested" / d["category"] / f"{iid}.pptx"
                (r / rel).parent.mkdir(parents=True, exist_ok=True)
                (r / rel).write_bytes(data)
                new.append({**d, "id": iid, "scope": scope, "source": stem, "source_file": Path(f).name,
                            "slide_no": k + 1, "file": rel.as_posix(), "hash": key, "tier": tier})
    def write(rows, final):
        con = kb.connect(write=True)
        try:
            for x in rows:
                thumb = f"thumbs/{x['id']}.webp" if (r / "thumbs" / f"{x['id']}.webp").is_file() else None
                con.execute("INSERT OR REPLACE INTO lab.ingested VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (x["id"], grp, x["scope"], x["category"], x.get("keywords") or "", x["source"],
                             x["source_file"], x["slide_no"], x["title"], x["text_sample"], x["n_nodes"],
                             json.dumps(x["presets"]), json.dumps(x["colors"]), json.dumps(x["fonts"]), x["w_in"],
                             x["h_in"], x["area_pct"], x["hash"], x["file"], thumb, x["tier"]))
                if "_score" not in x:
                    x["_score"] = kb.score_pptx(r / x["file"], x["tier"], x["area_pct"])
                sc = dict(x["_score"])
                if thumb is None and final:                # an item that did not render scores lower
                    sc["score"] = round(sc["score"] * 0.8, 3)
                con.execute("INSERT OR REPLACE INTO lab.scores VALUES (?,?,?)", (x["id"], sc["score"], json.dumps(sc)))
            con.commit()
        finally:
            con.close()
    write(new, not thumbs)                                 # usable at once; thumbnails follow
    if thumbs and new:
        if progress:
            progress(len(files), len(files), "thumbnails")
        got = thumbnails([r / x["file"] for x in new], r / "thumbs", cancel=cancel)
        stats["thumbnails"] = len(got)
        write(new, True)
    stats["items"] = len(new)
    stats["new_ids"] = [x["id"] for x in new]
    return stats
