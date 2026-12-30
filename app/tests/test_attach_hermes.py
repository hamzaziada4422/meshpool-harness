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


def test_a_pasted_photo_is_shown_upright_and_kept_as_it_came(home, proj, monkeypatch):  # noqa: F811
    from PIL import Image
    im, raw = Image.new("RGB", (400, 300), "white"), io.BytesIO()
    ex = im.getexif()
    ex[274] = 6                                                    # the camera's own mark: turn it a quarter
    im.save(raw, "JPEG", exif=ex)
    script(monkeypatch, "ok")
    s = chats.get(chats.create({"workdir": str(proj), "no_mcp": True})["id"])
    shot = {"name": "receipt.jpg", "mime": "image/jpeg", "data": _b64(raw.getvalue())}
    s._save_images("what is this", [shot])
    assert Image.open(io.BytesIO(base64.b64decode(shot["data"]))).size == (300, 400)
    assert Path(shot["kept"]).read_bytes() == raw.getvalue()


def test_images_past_the_limit_are_named_not_dropped_without_a_word(home, proj, monkeypatch):  # noqa: F811
    script(monkeypatch, "ok")
    v = chats.create({"workdir": str(proj), "no_mcp": True})
    s = chats.get(v["id"])
    shots = [{"name": f"s{i}.png", "mime": "image/png", "data": _b64(PNG)} for i in range(AN.SHOWN_IMAGES)]
    out = s._save_images("see", shots)
    assert out.count("It is shown to you") == AN.SHOWN_IMAGES
    more = s._save_files("and this", [{"name": "late.png", "data": _b64(PNG)}], shown_before=AN.SHOWN_IMAGES)
    assert s._file_images == [] and "'late.png' (1 KB). It is saved at:" in more and "not shown" in more


# ---------------------------------------------------------------- the text of the files goes with their message
def _docx(text: str) -> bytes:
    import docx
    d, out = docx.Document(), io.BytesIO()
    d.add_paragraph(text)
    d.save(out)
    return out.getvalue()


def _pdf(tmp, text: str) -> bytes:
    from tests import bring_files as BF
    BF.contract(tmp / "made.pdf", 1, text=text)
    return (tmp / "made.pdf").read_bytes()


def _asked(messages) -> str:
    c = [m for m in messages if m["role"] == "user"][-1]["content"]
    return c if isinstance(c, str) else "\n".join(p.get("text", "") for p in c if p.get("type") == "text")


@pytest.mark.parametrize("where", ["chat", "project"])
def test_a_document_sent_to_a_chat_is_read_with_its_message(home, proj, monkeypatch, where):  # noqa: F811
    """In the app, from send() to the request: nothing but the name of an ordinary upload reached the model."""
    seen = script(monkeypatch, "Read.", "Still here.")
    s = chats.get(chats.create({"workdir": str(proj) if where == "project" else "", "no_mcp": True})["id"])
    s.send("What is the notice period?", files=[{"name": "terms v1.2, final.docx", "data": _b64(_docx("Notice is ninety days."))}],
           images=[{"name": "shot.png", "mime": "image/png", "data": _b64(PNG)}])
    _idle(s)
    first = _asked(seen[0])
    assert "The text of the attached file terms v1.2, final.docx:" in first and "Notice is ninety days." in first
    s.send("thanks")
    _idle(s)
    assert "The text of the attached file" not in _asked(seen[1])                  # once, with its own message


def test_after_a_restart_a_follow_up_still_knows_the_file(home, proj, monkeypatch):  # noqa: F811
    from meshpool_harness import docfigures as DF
    from meshpool_harness.ui import agent_api as A
    script(monkeypatch, "Read.")
    s = chats.get(chats.create({"workdir": str(proj), "no_mcp": True})["id"])
    s.send("Read it", files=[{"name": "report v1.2, final.pdf", "data": _b64(_pdf(home, "Rent is EGP 900 a month."))}])
    _idle(s)
    sid = s.id
    s.close()
    A.LIVE.clear()
    back = A.Session(resume_id=sid)
    try:
        assert [p.name for p in DF.docs_in_chat(back.agent.root, back.agent.messages, "and the chart in it?")] == ["report v1.2, final.pdf"]
        from meshpool_harness.agent import honesty
        assert [p.name for p in honesty.attached(back.agent.messages)] == ["report v1.2, final.pdf"]
    finally:
        back.close()


def test_a_name_with_brackets_is_one_of_the_files_the_person_sent(tmp_path):
    from meshpool_harness.agent import honesty
    f = tmp_path / "Q3 [draft], v2.csv"
    f.write_text("a,b\n1,2\n")
    said = f"Look\n\nAttached files (in meshpool's attachments for this chat): {f}\n\n\u200b" + AN.note(f.name, str(f), f.read_bytes())
    assert honesty.attached([{"role": "user", "content": said}]) == [f]


def test_the_latest_message_gives_the_template_and_all_its_tables(tmp_path, monkeypatch):
    """Two messages with a template each: the older one was used. A table in the folder and one kept with the chat are two lines."""
    from meshpool_harness.agent import office_mcp_server as M
    for n in ("Old template.pptx", "New, 2026 template.pptx", "a.xlsx", "Sites, v1.2.csv", "before.csv"):
        (tmp_path / n).write_bytes(b"x")
    kept = "Attached files (in meshpool's attachments for this chat): "
    monkeypatch.setattr(M._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(M._CALL, "asked", f"Latest message:\nUse this template\n\nAttached files (in the project folder): a.xlsx\n\n{kept}"
                        f"{tmp_path / 'New, 2026 template.pptx'}, {tmp_path / 'Sites, v1.2.csv'}\n\nEarlier messages:\nUse this template\n\n{kept}"
                        f"{tmp_path / 'Old template.pptx'}, {tmp_path / 'before.csv'}", raising=False)
    assert M._with_attached_template(None) == [str(tmp_path / "New, 2026 template.pptx")]
    assert M._with_attached_data(None) == ["a.xlsx", str(tmp_path / "Sites, v1.2.csv")]
