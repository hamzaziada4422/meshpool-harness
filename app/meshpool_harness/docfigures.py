"""Figures in a PDF, Word or PowerPoint file: where they are, a note that says so, and the pages as pictures.

A chart drawn as a picture has no text, so a text reader misses it. Daniel (0.0.18, round 2) dropped a report with
three chart images and asked about "the barriers chart": the agent read only the text and said "The report has no
barriers chart". Now the reader says where the figures are, and a model that takes images gets the pages.

figures(path) -> [{"page": 3, "unit": "page", "what": "...", "head": "2. Barriers to adoption", "text": "..."}]
note(path, figs) -> the text that lists them, for every model
page_images(path, figs, cap) -> [{"page": 3, "mime": "image/png", "data": base64, "label": "..."}]
for_question(root, messages, question, see) -> (note, images) for a question that names a chart or figure
"""
from __future__ import annotations

import base64
import io
import math
import re
import tempfile
import threading
from pathlib import Path

from meshpool_harness.ui import message_files as MF


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


EXTS = {".pdf", ".docx", ".pptx"}
CAP = 6                         # page images per call
WIDTH = 1000                    # pixels across: about 120 dpi for A4, enough to read a chart's labels
SCAN_PAGES = 120                # pages looked at for figures in one file
FIG_WORDS = re.compile(r"\b(?:charts?|figures?|fig\.|graphs?|diagrams?|images?|pictures?|plots?|exhibits?|"
                       r"infographics?|visuals?|illustrations?)\b", re.I)
_MEMO: dict = {}
_LOCK = threading.Lock()


def asks_about_figures(text: str) -> bool:
    """True when a message names a chart, figure, graph, diagram or image."""
    return bool(FIG_WORDS.search(str(text or "").split("\n\n​")[0]))


def _head(text: str) -> str:
    for ln in str(text or "").splitlines():
        ln = " ".join(ln.split())
        if len(ln) >= 3:
            return ln[:60]
    return ""


# ---------- PDF -----------------------------------------------------------------------------------------------------
def _pdf_figs(p: Path, scans: bool = True) -> list[dict]:
    from meshpool_harness import drawn_charts
    from meshpool_harness import pdfium_lock as PL
    with PL.document(p) as doc:                    # the shared document of this file (docread opened it a moment ago)
        found = drawn_charts.figures(doc, SCAN_PAGES, scans)
    return [{"page": i + 1, "unit": "page", "what": what, "head": _head(text), "text": text.lower()} for i, what, text in found]


# ---------- PowerPoint and Word ---------------------------------------------------------------------------------------
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _pptx_figs(p: Path) -> list[dict]:
    from pptx import Presentation
    prs = Presentation(str(p))
    out = []
    for i, s in enumerate(prs.slides, 1):
        el = s._element
        pics = [x for x in el.iter(_P + "pic") if any(True for _ in x.iter(_A + "blip"))]
        if not pics:
            continue
        text = " ".join(t.text or "" for t in el.iter(_A + "t"))
        out.append({"page": i, "unit": "slide", "what": "a picture (a chart, diagram or photo)" if len(pics) == 1
                    else f"{len(pics)} pictures (charts, diagrams or photos)", "head": _head(text),
                    "text": text.lower()})
    return out


def _docx_figs(p: Path) -> list[dict]:
    """Pictures in a Word file. Pages are not known without laying it out: each is placed after its heading."""
    import docx
    d = docx.Document(str(p))
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    out, head, n = [], "", 0
    for para in d.element.body.iter(W + "p"):
        style = para.find(f"{W}pPr/{W}pStyle")
        t = "".join(x.text or "" for x in para.iter(W + "t")).strip()
        if t and style is not None and str(style.get(W + "val", "")).lower().startswith(("heading", "title")):
            head = t[:60]
        chart = any(True for _ in para.iter(C + "chart"))       # Word's own chart: the reader gives no text for it either
        if chart or any(True for _ in para.iter(_A + "blip")) or any(True for _ in para.iter("{urn:schemas-microsoft-com:vml}imagedata")):
            n += 1
            out.append({"page": None, "unit": "picture", "n": n, "what": "a chart" if chart else "a picture (a chart, diagram or photo)",
                        "head": head, "text": head.lower()})
    return out


def figures(path) -> list[dict]:
    """Where the figures are in a PDF, Word or PowerPoint file ([] for none, or for any other file). Remembered per
    version of the file."""
    p = Path(path)
    if p.suffix.lower() not in EXTS:
        return []
    try:
        st = p.stat()
        key = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    with _LOCK:
        if key in _MEMO:
            return [dict(f) for f in _MEMO[key]]
    try:
        fn = {".pdf": _pdf_figs, ".pptx": _pptx_figs, ".docx": _docx_figs}[p.suffix.lower()]
        figs = fn(p)
    except Exception:  # noqa: BLE001 - a reader problem means no note, never a failed read
        figs = []
    with _LOCK:
        if len(_MEMO) > 200:
            _MEMO.clear()
        _MEMO[key] = figs
    return [dict(f) for f in figs]


def in_pages(figs: list, pages: str | None) -> list:
    """The figures on the pages a read asked for ("1-3,7"); all when it named none."""
    if not pages:
        return figs
    want: set[int] = set()
    for part in str(pages).replace(" ", "").split(","):
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                want.update(range(int(a or 1), int(b or 100000) + 1))
            elif part:
                want.add(int(part))
        except ValueError:
            return figs
    return [f for f in figs if f.get("page") is None or f["page"] in want]


def _where(f: dict) -> str:
    if f.get("page") is None:
        return f"picture {f.get('n', 1)}" + (f" (after \"{f['head']}\")" if f.get("head") else "")
    return f"{f['unit']} {f['page']}" + (f" ({f['head']})" if f.get("head") else "")


def note(path, figs: list) -> str:
    """The figure note for every model, with images or without: where the figures are, and that a figure the model
    cannot see is still there."""
    if not figs:
        return ""
    name = Path(path).name
    lines = [f"[Figures] {name} has figures that are pictures, not text, so their numbers and labels may be missing "
             "from the text:"]
    lines += [f"- {_where(f)}: {f['what']}. See the page image." for f in figs[:20]]
    if len(figs) > 20:
        lines.append(f"- and {len(figs) - 20} more.")
    spots = [_where(f).split(" (")[0] for f in figs[:6]]
    where = spots[0] if len(spots) == 1 else ", ".join(spots[:-1]) + " and " + spots[-1]
    lines.append(f"When the page images are shown to you, read each figure from its image. When they are not, say "
                 f"that the file has a chart or figure on {where} that you cannot read as text. Never say that the "
                 "file has no chart or figure.")
    return "\n".join(lines)


# ---------- pictures of the pages -------------------------------------------------------------------------------------
def _turn(page) -> int:
    """How far to turn the picture of an open PDFium page clockwise so that its words are upright: 0, 90, 180 or 270. Taken
    from the way most of its letters stand, as the page is shown; 0 for a page without a text layer."""
    import ctypes

    import pypdfium2.raw as raw
    tp = page.get_textpage()
    ways = [0, 0, 0, 0]
    try:
        n, m, at = tp.count_chars(), raw.FS_MATRIX(), page.get_rotation() // 90
        for i in range(0, n, max(1, n // 400)):
            if not chr(raw.FPDFText_GetUnicode(tp.raw, i) or 32).isalnum() or not raw.FPDFText_GetMatrix(tp.raw, i, ctypes.byref(m)):
                continue
            if m.a * m.d - m.b * m.c > 0:              # a mirrored letter (some Arabic fonts are drawn so) says nothing
                ways[(round(math.degrees(math.atan2(m.b, m.a)) / 90) - at) % 4] += 1
    finally:
        tp.close()
    most = max(range(4), key=lambda i: ways[i])
    return most * 90 if ways[most] >= 12 and ways[most] >= 0.7 * sum(ways) else 0


def _page_picture(page, size: float, long_side: bool = False):
    """An open PDFium page as a picture, upright, `size` pixels wide (or along its long side). The caller holds the lock."""
    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness import pdfpages as PP
    try:
        turn = _turn(page)
    except Exception as e:  # noqa: BLE001 - then it is shown as it lies
        swallowed(e, "docfigures._turn")
        turn = 0
    w, h = page.get_size()
    if turn in (90, 270):
        w, h = h, w
    return PP.rotate_by(PL.page_image(page, scale=size / max(1.0, w, h if long_side else 0)), turn)


def _png(im, tight: bool = True) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=tight)             # tight: a tenth smaller, and three times as long
    return buf.getvalue()


def _pictures(pdf: Path, pages: list[int], width: int = WIDTH) -> dict:
    """{page number: its picture, upright}; a page that can't be drawn is left out."""
    from meshpool_harness import pdfium_lock as PL
    imgs = {}
    with PL.document(pdf) as doc:                   # PDFium under the app-wide lock; pages closed before the doc
        for n in pages:
            if not 1 <= n <= len(doc):
                continue
            try:
                pg = doc[n - 1]
                try:
                    imgs[n] = _page_picture(pg, width)
                finally:
                    pg.close()
            except Exception:  # noqa: BLE001 - one bad page does not stop the rest
                continue
    return imgs


def _render_pdf(pdf: Path, pages: list[int], width: int = WIDTH) -> dict[int, bytes]:
    return {n: _png(im) for n, im in _pictures(pdf, pages, width).items()}


def _office_pdf(p: Path, tmp: str) -> Path | None:
    """The file as a PDF, through the kept LibreOffice (engines.forge.common.soffice_convert)."""
    import sys
    app = Path(__file__).resolve().parents[1]
    if str(app) not in sys.path:
        sys.path.insert(0, str(app))
    try:
        from engines.forge.common import soffice_convert
        pdf = soffice_convert(str(p), "pdf", tmp)
        return pdf if pdf and Path(pdf).is_file() else None
    except Exception:  # noqa: BLE001 - no LibreOffice: the note alone
        return None


def page_images(path, figs: list, cap: int = CAP, width: int = WIDTH) -> list[dict]:
    """The pages that hold these figures as PNG pictures, at most `cap`, in page order. [] when they cannot be drawn
    (no PDF renderer, no LibreOffice for a Word or PowerPoint file)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in EXTS or not figs:
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="mh_fig_") as tmp:
            if ext == ".pdf":
                pdf, pages = p, sorted({f["page"] for f in figs if f.get("page")})
            else:
                pdf = _office_pdf(p, tmp)
                if pdf is None:
                    return []
                if ext == ".pptx":
                    pages = sorted({f["page"] for f in figs if f.get("page")})
                else:                         # Word: the pages are known once it is laid out
                    pages = [f["page"] for f in _pdf_figs(pdf, scans=False)]
            pages = pages[:cap]
            got = _render_pdf(pdf, pages, width)
    except Exception:  # noqa: BLE001
        return []
    unit = "slide" if ext == ".pptx" else "page"
    return [{"page": n, "mime": "image/png", "data": base64.b64encode(got[n]).decode("ascii"),
             "label": f"{p.name}, {unit} {n}:"} for n in pages if n in got]


# ---------- a question about a chart -----------------------------------------------------------------------------------
_STOP = {"chart", "charts", "figure", "figures", "graph", "graphs", "diagram", "image", "images", "picture", "looking",
         "what", "which", "where", "when", "does", "show", "shows", "this", "that", "their", "there", "they", "with",
         "from", "about", "report", "file", "document", "deck", "slide", "page", "have", "your", "into", "them"}


def _words(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z][a-z-]{3,}", str(text or "").lower()) if w not in _STOP}


_DOC_EXT = re.compile(r"\.(?:pdf|docx|pptx)\b", re.I)
_NAME_CH = re.compile(r"[\w .()\-]")
NAME_MAX = 160                  # characters before ".pdf" looked at for the name (and the words before it)
QUESTION_MAX = 8_000            # characters of a message searched for document names


def _named_docs(question: str) -> list[str]:
    """The "... name.pdf" runs in a message: each extension with the name characters just before it, at most NAME_MAX.
    Linear in the message: the old lazy pattern retried from every start and took 56 s on 80 KB."""
    own = str(question or "").split("\n\n​")[0][:QUESTION_MAX]
    out, prev = [], 0
    for m in _DOC_EXT.finditer(own):
        k = m.start()
        stop = max(prev, k - NAME_MAX)
        while k > stop and _NAME_CH.match(own[k - 1]):
            k -= 1
        if k < m.start():
            out.append(own[k:m.end()])
        prev = m.end()
    return out


def docs_in_chat(root, messages: list, question: str = "") -> list[Path]:
    """The PDF, Word and PowerPoint files this chat is about, newest first: named in the question, attached to a
    message ("Attached files (in ...): a.pdf, b.docx") or read with read_document."""
    root = Path(root or ".")
    seen: list[Path] = []

    def add(name: str):
        name = str(name or "").strip().strip("`'\"")
        if not name or Path(name).suffix.lower() not in EXTS:
            return
        q = Path(name)
        q = q if q.is_absolute() else root / q
        try:
            if q.is_file() and q.resolve() not in [x.resolve() for x in seen]:
                seen.append(q)
        except OSError:
            pass
    for m in _named_docs(MF.without_note(question)):
        words = m.split()                    # "the chart in report.pdf": the name is the shortest tail that exists
        for k in range(1, len(words) + 1):
            n = len(seen)
            add(" ".join(words[-k:]))
            if len(seen) > n:
                break
    for nm in chat_folder_files(question, root):          # and the files sent with it
        add(nm)
    if seen:
        return seen[:2]
    import json
    for m in reversed(messages or []):
        c = m.get("content")
        text = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict)) \
            if isinstance(c, list) else ""
        if m.get("role") == "user":
            for nm in MF.paths(text, root):
                add(nm)
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if str(fn.get("name", "")).endswith("read_document"):
                try:
                    add((json.loads(fn.get("arguments") or "{}") or {}).get("path", ""))
                except (ValueError, AttributeError):
                    pass
        if len(seen) >= 2:
            break
    return seen[:2]


TEXT_CAP = 30_000               # characters of an attached file's text that go with the message
TEXT_FILES = 2                  # attached files whose text goes with it; the others are named


def chat_folder_files(question: str, root=None) -> list[str]:
    """The files sent with this message, wherever they are kept: the chat's own folder, the project folder, or meshpool's
    attachments. This looked for the first of these only, so an ordinary upload never reached the model with its message."""
    return MF.paths(str(question or "").split("\n\n\u200b")[0], root)


def _sent_with_chat(p: Path, root) -> bool:
    """p is where files sent with a message are kept: the chat's folder or meshpool's attachments. A line pasted from a page
    or a mail that names another file of this computer brings nothing."""
    from meshpool_harness import config as C
    p = p.resolve()
    return any(p.is_relative_to(d.resolve()) for d in (Path(root or "."), C.runs_dir() / "_uploads"))


def _text_now(p: Path) -> str:
    """The text that goes with the message: what the file itself holds. Reading a scanned page takes a model or many
    seconds, before the message is even kept, so such pages are named and left to read_document, which shows its progress.
    "" for a file that is all pictures, or cannot be read."""
    from meshpool_harness import docread
    slow, bare = [], False
    if p.suffix.lower() == ".pdf":
        try:
            from meshpool_harness import pdfium_lock as PL
            from meshpool_harness import pdfpages as PP
            infos = PP.classify(p, list(range(min(PL.page_count(p), docread.PDF_PAGES))))
            slow = [i.index + 1 for i in infos if i.needs_reading or i.has_pictures]
            bare = not any(i.text.strip() for i in infos)
        except Exception:  # noqa: BLE001 - locked or damaged: the reader says it in words
            slow = []
    if slow and bare:
        return ""
    text = str(docread.extract(p, max_chars=TEXT_CAP, ocr="never" if slow else "auto") or "").strip()
    if text and len(text) >= TEXT_CAP:
        text += "\n[meshpool] The text above is cut here. Read the rest with read_document."
    if text and slow:
        some = ", ".join(map(str, slow[:12])) + (f" and {len(slow) - 12} more" if len(slow) > 12 else "")
        text += (f"\n[meshpool] Page{'s' if len(slow) > 1 else ''} {some} may hold more than this text, or other words: a scan, a picture, "
                 "or a text layer that looks wrong. Read them with read_document before you rely on them.")
    return text


def _meant(p: Path, words: str) -> bool:
    """The person's words name this file ("what does lease 7 say?")."""
    return p.name.lower() in words or len(p.stem) > 3 and bool(re.search(rf"(?<!\w){re.escape(p.stem.lower())}(?!\w)", words))


def for_attachments(root, question: str, see: bool, cap: int = CAP) -> tuple[str, list]:
    """The PDF, Word and PowerPoint files sent with this message reach the model as text, with the pages that hold figures as
    images (Daniel, round 3: the model saw three chart pages, no text, and asked him to paste the report). At most
    TEXT_FILES of them, those the words name first; the note says which others were not read. ("", []) when the message
    has no such file."""
    from meshpool_harness import attach_notes as AN
    docs, others = [], []
    for name in dict.fromkeys(chat_folder_files(question, root)):
        q = Path(root or ".") / name
        try:
            if q.is_file() and _sent_with_chat(q, root):
                (docs if q.suffix.lower() in EXTS else others).append(q)
        except (OSError, ValueError):
            pass
    if not docs:
        return "", []
    words = MF.without_note(question).split("\n\n\u200b")[0].lower()
    docs.sort(key=lambda p: not _meant(p, words))
    parts, read = [], []
    for d in docs[:TEXT_FILES + 2]:                     # one that cannot be read leaves its place to the next
        if len(read) == TEXT_FILES:
            break
        try:
            text = _text_now(d)
        except Exception:  # noqa: BLE001 - a file that cannot be read is left to read_document
            continue
        if text.startswith("# "):                       # what every reader puts above a file's text
            parts.append(f"[meshpool] The text of the attached file {d.name}:\n{text}")
            read.append(d)
        elif text:                                       # locked, damaged, blank: a sentence that says so
            parts.append(f"[meshpool] The attached file {d.name} was not read: {text}")
    left = [p.name for p in docs if p not in read] + [p.name for p in others if AN.kind(p.name) == "document"]
    if read and left:
        parts.append(f"[meshpool] Read at once, with the text above: {'; '.join(p.name for p in read)}. Not read yet: {'; '.join(left)}. "
                     "Read those you need with read_document before you answer about them, and say which you did not read.")
    note_, images = for_question(root, [], question, see, cap, docs=read or docs[:TEXT_FILES])
    return "\n\n".join(parts + ([note_] if note_ else [])), images


def for_question(root, messages: list, question: str, see: bool, cap: int = CAP, docs: list | None = None) -> tuple[str, list]:
    """For a message that names a chart or figure: (a note on where the figures are in this chat's documents, the
    page pictures when the model takes images). ("", []) for any other message, or when no document has figures.
    docs: the files sent with the message, which need not name a figure (for_attachments)."""
    if docs is None and not asks_about_figures(question):
        return "", []
    want = _words(question)
    notes, images = [], []
    for doc in docs_in_chat(root, messages, question) if docs is None else docs:
        figs = figures(doc)
        if not figs:
            continue
        ranked = sorted(figs, key=lambda f: (-len(want & _words(f.get("text", ""))), f.get("page") or 0))
        pick = sorted(ranked[:max(1, cap - len(images))], key=lambda f: f.get("page") or 0)
        got = page_images(doc, pick, cap=max(0, cap - len(images))) if see and len(images) < cap else []
        images += got
        n = note(doc, figs)
        if see and got:
            n += "\nThe pages with figures follow as images: " + ", ".join(g["label"].rstrip(":") for g in got) + "."
        elif see:
            n += "\nThe pages could not be drawn as pictures here, so you cannot see the figures."
        else:
            n += "\nThis model cannot see images, so you cannot see the figures."
        notes.append(n)
    if not notes:
        return "", []
    head = "The attached file has figures." if docs is not None else "The user asks about a chart or figure."
    return f"[meshpool] {head}\n" + "\n\n".join(notes), images[:cap]
