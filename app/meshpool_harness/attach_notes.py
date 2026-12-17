"""What the agent is told about each file a person attaches in the app, by kind (0.0.35).

The approach is Hermes Agent's (Nous Research, MIT; gateway/run_inbound.py and agent/context_references.py in 0.21.2):
every file is saved where the agent can reach it, and the message carries one bracketed note per file saying what it
is, where it is and what to do with it, so the model never answers "I can't open that kind of file":

- an image goes to a vision model as the picture itself, and the note names where it is saved, so the agent can also
  put it in a deck or a document; an image in a format models do not take (BMP, TIFF, HEIC, AVIF...) is converted to PNG;
- a small text file (100 KB or less) is included in the message; a larger one is named, to be read in parts;
- a PDF, Office or other document is named with the tool that reads it (read_document), not pasted;
- audio and video are named with read_document, which transcribes their speech (0.0.39); never ask the person to describe them;
- anything else is named as a binary file to work on with the tools, never called unsupported.

The notes are written fresh here (Hermes's wording, adapted to meshpool's tools); no Hermes code is used.
"""
from __future__ import annotations

import base64
import io
from pathlib import Path

INLINE_TEXT = 100 * 1024        # Hermes: text files up to 100 KB go in the message (gateway _TEXT_INJECT limit)
SHOWN_IMAGES = 6                # images a message shows the model at once (agent/core.py _image_part list)

NATIVE_IMAGE = {"image/png", "image/jpeg", "image/gif", "image/webp"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico", ".jfif"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wma", ".aif", ".aiff", ".amr", ".mid", ".midi"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".wmv", ".flv", ".mpeg", ".mpg", ".3gp", ".mts", ".m2ts"}
DOC_EXT = {".pdf", ".docx", ".docm", ".doc", ".dotx", ".rtf", ".odt", ".xlsx", ".xlsm", ".xls", ".xlsb", ".ods",
           ".pptx", ".pptm", ".ppt", ".ppsx", ".odp", ".epub", ".msg", ".eml", ".pbix", ".pbit", ".pages", ".numbers",
           ".key", ".zip"}
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg",
            ".conf", ".xml", ".html", ".htm", ".css", ".log", ".sql", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".java",
            ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".sh", ".bat", ".ps1", ".r",
            ".tex", ".srt", ".vtt", ".svg", ".ipynb", ".env.example", ".gitignore", ".dockerfile"}


def kind(name: str, data: bytes = b"") -> str:
    """image, audio, video, text, document or binary, by the name first and the bytes second."""
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in VIDEO_EXT:
        return "video"
    if ext in DOC_EXT:
        return "document"
    if ext in TEXT_EXT:
        return "text"
    head = data[:8192]
    if head and b"\x00" not in head:
        try:
            head.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            pass                         # a multi-byte character cut at the end of the sample is still text
        try:
            head[:-4].decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            return "binary"
    return "binary"


def _size(n: int) -> str:
    return f"{n / 1_048_576:.1f} MB" if n >= 1_048_576 else f"{max(1, n // 1024)} KB"


def _text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def note(name: str, path: str, data: bytes, shown: bool = False) -> str:
    """The bracketed note for one attached file. shown: an image the model sees in this message."""
    k, size = kind(name, data), _size(len(data))
    if k == "image":
        if shown:
            return f"[The user attached an image: '{name}'. It is shown to you with this message and saved at: {path}]"
        return (f"[The user attached an image: '{name}' ({size}). It is saved at: {path}. It is not shown with this "
                "message. Read it with read_document (it reads the text in it and describes it) or work on it with your "
                "tools, instead of asking the user to describe it.]")
    if k in ("audio", "video"):
        what = "an audio file" if k == "audio" else "a video"
        return (f"[The user sent {what}: '{name}' ({size}). It is saved at: {path}. Its content is not inlined here. If "
                f"the user's request involves what is said in it, read it with read_document, which transcribes the "
                f"speech with times and speakers, instead of asking the user to describe it. For anything else in the {k} "
                "(cutting, converting, stills) use the tools you have, for example ffmpeg in a command where commands "
                "are allowed. If the transcript cannot be made, say exactly why and what would work (a transcript "
                "file). Only ask what to do with it if their intent is genuinely unclear.]")
    if k == "document":
        return (f"[The user sent a document: '{name}' ({size}). It is saved at: {path}. Its text is not inlined here (it is "
                "a binary format such as PDF, Word, Excel or PowerPoint). Read it with read_document, which extracts the "
                "text, tables and slides of these files, before answering, instead of asking the user to paste the "
                "contents.]")
    if k == "text":
        if len(data) <= INLINE_TEXT:
            body = _text(data).replace("```", "``​`")
            return (f"[The user sent a text file: '{name}'. Its content is included below. The file is also saved at: "
                    f"{path}]\n```\n{body.rstrip()}\n```")
        return (f"[The user sent a text file: '{name}' ({size}). It is saved at: {path}. Its content is not inlined here "
                "because it is long. Read the parts you need yourself before answering when the request involves it.]")
    return (f"[The user sent a file: '{name}' ({size}). It is saved at: {path}. It is a binary file, not inlined as "
            "text. Use your tools to work with it (read or convert it, extract its text, or view it as needed); do not "
            "tell the user the file type is unsupported.]")


def as_png(data: bytes) -> bytes | None:
    """An image in a format vision models do not take (BMP, TIFF, HEIC, AVIF, ICO) as PNG; None when it cannot be
    read here. Large ones are shrunk later with every attached image (agent/core.py _image_part)."""
    try:
        from PIL import Image
    except ImportError:
        return None
    import contextlib
    with contextlib.suppress(Exception):  # HEIC and AVIF readers, when pillow-heif is installed
        from meshpool_harness import ocr
        ocr._heif()
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.seek(0)
            rgb = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            out = io.BytesIO()
            rgb.save(out, "PNG")
            return out.getvalue()
    except Exception:  # noqa: BLE001 - not an image Pillow reads: the note says where it is
        return None


def shown_image(name: str, data: bytes) -> dict | None:
    """{"name", "mime", "data"} for an attached image file a vision model can be shown, converted when needed."""
    if kind(name) != "image":
        return None
    ext = Path(name).suffix.lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".jfif": "image/jpeg",
            ".gif": "image/gif", ".webp": "image/webp"}.get(ext)
    if mime:
        return {"name": name, "mime": mime, "data": base64.b64encode(data).decode()}
    png = as_png(data)
    return {"name": Path(name).stem + ".png", "mime": "image/png", "data": base64.b64encode(png).decode()} if png else None
