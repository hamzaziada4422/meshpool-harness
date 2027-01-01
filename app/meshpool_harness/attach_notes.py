"""What the agent is told about each file a person attaches in the app, by kind (0.0.35).

The approach is Hermes Agent's (Nous Research, MIT; gateway/run_inbound.py and agent/context_references.py in 0.21.2):
every file is saved where the agent can reach it, and the message carries one bracketed note per file saying what it
is, where it is and what to do with it, so the model never answers "I can't open that kind of file":

- an image goes to a vision model as the picture itself, and the note names where it is saved, so the agent can also
  put it in a deck or a document; an image in a format models do not take (BMP, TIFF, HEIC, AVIF...) is converted to PNG;
- a small text file (100 KB or less) is included in the message; a larger one is named, to be read in parts;
- a PDF, Office or other document is named with the tool that reads it (read_document), not pasted;
- audio and video are named with read_document, which transcribes their speech (0.0.39); never ask the person to describe them;
- anything else is named as a binary file with read_document, which reads it or says what to save it as.

The notes are written fresh here (Hermes's wording, adapted to meshpool's tools); no Hermes code is used.
"""
from __future__ import annotations

import base64
import io
import re
from pathlib import Path

INLINE_TEXT = 100 * 1024        # Hermes: text files up to 100 KB go in the message (gateway _TEXT_INJECT limit)
SHOWN_IMAGES = 6                # images a message shows the model at once (agent/core.py _image_part list)

NATIVE_IMAGE = {"image/png", "image/jpeg", "image/gif", "image/webp"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico", ".jfif", ".psd"}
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
    from meshpool_harness.docread_more import IWORK, is_binary
    if ext in IWORK and data and not is_binary(data[:8192], name):
        return "text"                                  # an answer key named .key is no Keynote file
    if ext in DOC_EXT:
        return "document"
    if ext in TEXT_EXT:
        return "text"
    return "text" if data and not is_binary(data[:8192], name) else "binary"


def _size(n: int) -> str:
    return f"{n / 1_048_576:.1f} MB" if n >= 1_048_576 else f"{max(1, n // 1024)} KB"


def _text(data: bytes, name: str = "") -> str:
    """The file's words, whatever encoding it was saved in; a calendar's folded lines joined, a contact's encoded
    name decoded."""
    from meshpool_harness import docread, docread_more
    if Path(name).suffix.lower() in (".ics", ".vcf"):
        return docread_more.card_text(data)
    return docread.decode_text(data).replace("\0", "")


MANY_ROWS = 50                  # rows of a table that nobody adds up by reading them
BY_COMMAND = "Work out sums, counts and averages over it with a command on the saved file, not by reading the lines."
NO_COMMAND = "A sum, count or average over it has to take in every row: say so when you could not work it out."


def _long_table(name: str, data: bytes) -> bool:
    """Whether a CSV or tab file has more than MANY_ROWS lines with something in them. A line break inside a cell makes no new one. How
    many rows there are isn't said: lines above the heading, totals and a second table can't be told from rows for certain."""
    if Path(name).suffix.lower() not in (".csv", ".tsv"):
        return False
    if len(data) > 20 << 20:                           # too long to count in front of a message
        return True
    import csv

    from meshpool_harness import csv_shape
    text = _text(data, name)
    sep = csv_shape.separator(text)[0]
    text = csv_shape.without_sep_line(text)
    try:
        csv.field_size_limit(2**31 - 1)
        return sum(any(c.strip() for c in r) for r in csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)) > MANY_ROWS
    except csv.Error:                                  # a stray quote: the lines are counted
        return sum(bool(x.strip(f" {sep}\"")) for x in text.splitlines()) > MANY_ROWS


LONG_PASTE = 20_000             # characters of a pasted or typed text that is kept as a file too
_PASTE = re.compile(r"(?:^|\n\n)\[(Pasted text \d+) \((\d+) lines?\)\]\n```\n")


def long_texts(text: str) -> list[tuple[str, str]]:
    """[(file name, text)] of the long texts in a message: each pasted one as it was pasted (its label says how many lines it has, so
    a ``` inside it does not end it), and the person's own words."""
    out, rest, at, pos = [], [], 0, 0
    while m := _PASTE.search(text, pos):
        pos = i = m.end()
        for _ in range(int(m[2]) - 1):
            i = text.find("\n", i) + 1
            if not i:
                break
        end = text.find("\n", i) if i else -1
        if end < 0 or text[end:end + 5] not in ("\n```", "\n```\n"):
            continue                                   # not the page's own label
        if end - m.end() > LONG_PASTE:
            out.append((m[1] + ".txt", text[m.end():end]))
        rest.append(text[at:m.start()])
        at = pos = end + 4
    rest = "".join([*rest, text[at:]]).strip()
    return [*([("Message.txt", rest)] if len(rest) > LONG_PASTE else []), *out]


def text_note(name: str, path: str) -> str:
    what = "The user's message" if name == "Message.txt" else f"The text the user pasted as '{Path(name).stem}'"
    return f"[{what} is long, so it is saved as a file too: {path}. {BY_COMMAND}]"


def without_command(text: str) -> str:
    """The notes for a chat that has no command tool."""
    return text.replace(BY_COMMAND, NO_COMMAND)


def note(name: str, path: str, data: bytes, shown: bool = False) -> str:
    """The bracketed note for one attached file. shown: an image the model sees in this message."""
    if not data:
        return (f"[The user sent a file: '{name}', saved at: {path}. It is empty (0 bytes): its download or copy may not have "
                "finished, or it is still only in the cloud. Say so, and ask for it to be downloaded or copied again and attached.]")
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
        table = _long_table(name, data)
        if len(data) <= INLINE_TEXT:
            body = _text(data, name).replace("```", "``​`")
            return (f"[The user sent a text file: '{name}'. Its content is included below. {f'It is a long table. {BY_COMMAND} ' if table else ''}The file is also saved at: "
                    f"{path}]\n```\n{body.rstrip()}\n```")
        return (f"[The user sent a text file: '{name}' ({size}). It is saved at: {path}. Its content is not inlined here "
                "because it is long. Read the parts you need yourself before answering when the request involves it."
                + (f" It is a long table. {BY_COMMAND}]" if table else "]"))
    return (f"[The user sent a file: '{name}' ({size}). It is saved at: {path}. It is a binary file, not inlined as "
            "text. Read it with read_document first: it reads databases, Parquet files, archives and more, and for a kind it "
            "cannot read it says in one sentence what to save the file as. Or work on it with your other tools; do not "
            "tell the user the file type is unsupported: give them what you read, or that sentence.]")


# What the notes say about read_document -> what they say in a chat that does not offer it (an ordinary Work chat about
# an office file has its command tool only; the note named a tool that was not there, hunt X11).
_WITHOUT = (
    ("Read it with read_document (it reads the text in it and describes it) or work on it with your tools, instead",
     "Work on it with your tools, instead"),
    ("read it with read_document, which transcribes the speech with times and speakers, instead",
     "transcribe it with what this computer has (ffmpeg, a speech-to-text package), instead"),
    ("Read it with read_document, which extracts the text, tables and slides of these files, before",
     "Read it with a short Python script (openpyxl, python-docx, python-pptx, pypdf) before"),
    ("Read it with read_document first: it reads databases, Parquet files, archives and more, and for a kind it cannot read "
     "it says in one sentence what to save the file as. Or work on it with your other tools; do not tell the user the file "
     "type is unsupported: give them what you read, or that sentence.",
     "Look into it with a short Python script; do not tell the user the file type is unsupported: give them what you read, "
     "or say in one sentence what to save the file as."))


def without_reader(text: str) -> str:
    """The notes for a chat that does not offer read_document."""
    for a, b in _WITHOUT:
        text = text.replace(a, b)
    return text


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
