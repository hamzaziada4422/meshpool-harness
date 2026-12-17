"""Any file a person attaches in the app is accepted the Hermes way (attach_notes.py): saved where the agent can reach
it, with one bracketed note per file saying what it is, where it is and what to do with it. Images go to the model as
pictures (converted to PNG when a model does not take the format), at most SHOWN_IMAGES at once."""
import base64
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import attach_notes as AN  # noqa: E402
from meshpool_harness import chats  # noqa: E402
from test_om_bugs018 import _idle, home, proj, script  # noqa: E402,F401

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def _bmp() -> bytes:
    PIL = pytest.importorskip("PIL.Image")
    out = io.BytesIO()
    PIL.new("RGB", (4, 3), (200, 10, 10)).save(out, "BMP")
    return out.getvalue()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@pytest.mark.parametrize("name,data,want", [
    ("photo.JPG", b"", "image"), ("scan.heic", b"", "image"), ("call.m4a", b"", "audio"), ("demo.MOV", b"", "video"),
    ("deck.pptx", b"", "document"), ("report.pdf", b"", "document"), ("notes.md", b"", "text"),
    ("Makefile", b"all:\n\techo hi\n", "text"), ("blob", b"\x00\x01\x02\xff", "binary"),
    ("café", "café crème".encode()[:-1], "text"),      # a character cut at the end of the sample
])
def test_kind_by_name_then_bytes(name, data, want):
    assert AN.kind(name, data) == want


def test_each_kind_gets_a_note_that_says_what_to_do_and_never_unsupported():
    v = AN.note("demo.mp4", "/x/demo.mp4", b"0" * 3_000_000)
    assert "a video: 'demo.mp4' (2.9 MB)" in v and "/x/demo.mp4" in v and "read_document" in v and "ffmpeg" in v
    assert "instead of asking the user to describe it" in v
    a = AN.note("call.wav", "/x/call.wav", b"0" * 2048)
    assert "an audio file" in a and "transcribe" in a
    d = AN.note("deck.pptx", "/x/deck.pptx", b"PK")
    assert "read_document" in d and "/x/deck.pptx" in d
    b = AN.note("data.bin", "/x/data.bin", b"\x00\x01")
    assert "do not tell the user the file type is unsupported" in b
    i = AN.note("p.png", "/x/p.png", PNG, shown=True)
    assert "shown to you with this message" in i and "/x/p.png" in i
    assert "not shown" in AN.note("p.png", "/x/p.png", PNG, shown=False)
    for n in (v, a, d, b, i):
        assert n.startswith("[") and "unsupported" not in n.replace("do not tell the user the file type is unsupported", "")


def test_a_small_text_file_is_included_and_a_large_one_is_named():
    small = AN.note("a.csv", "/x/a.csv", b"a,b\n1,2\n")
    assert "included below" in small and "```\na,b\n1,2\n```" in small
    fence = AN.note("r.md", "/x/r.md", b"```py\nx\n```")
    assert fence.count("```") == 2                                # the file's own fences cannot close the note's
    big = AN.note("big.log", "/x/big.log", b"x" * (AN.INLINE_TEXT + 1))
    assert "not inlined" in big and "xxxx" not in big


def test_an_image_in_a_format_models_do_not_take_is_shown_as_png():
    assert AN.shown_image("p.png", PNG) == {"name": "p.png", "mime": "image/png", "data": _b64(PNG)}
    img = AN.shown_image("scan.bmp", _bmp())
    assert img["name"] == "scan.png" and img["mime"] == "image/png"
    assert base64.b64decode(img["data"]).startswith(b"\x89PNG")
    assert AN.shown_image("broken.tiff", b"not a tiff") is None   # named in the note instead
    assert AN.shown_image("a.mp4", b"") is None


def test_send_saves_every_file_and_the_model_gets_notes_and_pictures(home, proj, monkeypatch):  # noqa: F811
    seen = script(monkeypatch, "Got them.")
    v = chats.create({"workdir": str(proj), "no_mcp": True})
    s = chats.get(v["id"])
    files = [{"name": "clip.mp4", "data": _b64(b"\x00\x00\x00\x18ftypmp42")},
             {"name": "scan.bmp", "data": _b64(_bmp())},
             {"name": "rates.csv", "data": _b64(b"year,rate\n2026,4.1\n")},
             {"name": "dump.bin", "data": _b64(b"\x00\xff" * 10)}]
    s.send("look at these", images=[{"name": "shot.png", "mime": "image/png", "data": _b64(PNG)}], files=files)
    _idle(s)
    box = s.attachments_dir()
    for n in ("clip.mp4", "scan.bmp", "rates.csv", "dump.bin", "shot.png"):
        assert (box / n).exists(), n
    user = [m for m in seen[0] if m["role"] == "user"][-1]
    parts = user["content"] if isinstance(user["content"], list) else [{"type": "text", "text": user["content"]}]
    text = "\n".join(p.get("text", "") for p in parts if p.get("type") == "text")
    assert text.startswith("look at these")
    hidden = text.split("\n\n​", 1)[1]                        # the app hides everything after this mark
    assert f"a video: 'clip.mp4'" in hidden and str(box / "clip.mp4") in hidden
    assert "'scan.bmp'. It is shown to you" in hidden and "'shot.png'. It is shown to you" in hidden
    assert "2026,4.1" in hidden and "do not tell the user the file type is unsupported" in hidden
    pics = [p for p in parts if p.get("type") in ("image", "image_url")]
    assert len(pics) == 2                                          # the composer's PNG and the BMP as PNG


def test_images_past_the_limit_are_named_not_dropped_without_a_word(home, proj, monkeypatch):  # noqa: F811
    script(monkeypatch, "ok")
    v = chats.create({"workdir": str(proj), "no_mcp": True})
    s = chats.get(v["id"])
    shots = [{"name": f"s{i}.png", "mime": "image/png", "data": _b64(PNG)} for i in range(AN.SHOWN_IMAGES)]
    out = s._save_images("see", shots)
    assert out.count("It is shown to you") == AN.SHOWN_IMAGES
    more = s._save_files("and this", [{"name": "late.png", "data": _b64(PNG)}], shown_before=AN.SHOWN_IMAGES)
    assert s._file_images == [] and "'late.png' (1 KB). It is saved at:" in more and "not shown" in more
