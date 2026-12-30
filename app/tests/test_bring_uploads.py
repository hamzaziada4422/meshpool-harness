"""An uploaded file is handed over by a reference to the uploads folder instead of as base64 inside the message:
{name, upload, orig} in Session._save_files. Nothing outside that folder is ever taken, and the name stays the person's."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bring_list import chat  # noqa: E402,F401  (a chat without a model)
from meshpool_harness.ui import message_files as MF  # noqa: E402
from meshpool_harness.ui import server as S  # noqa: E402

NAMES = ["Budget 2025.xlsx", "ميزانية الفرع.xlsx", "\U0001f680 launch.pptx", "report v1.2, final.pdf"]


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "UPLOADS", tmp_path / "home" / "runs" / "_uploads")
    return S.UPLOADS


@pytest.mark.parametrize("name", NAMES + ["م" * 200 + ".pdf"], ids=["plain", "arabic", "emoji", "comma", "long"])
def test_an_upload_keeps_the_name_the_person_gave_it(uploads, name):
    r = S.save_upload(name, b"x")
    p = Path(r["path"])
    assert p.read_bytes() == b"x" and p.suffix == Path(name).suffix
    assert p.stem and Path(name).stem.startswith(p.stem[:40]), p.name


@pytest.mark.parametrize("name", NAMES, ids=["plain", "arabic", "emoji", "comma"])
def test_a_reference_becomes_the_chats_attachment(chat, uploads, name):  # noqa: F811
    s = chat()
    up = S.save_upload(name, b"the bytes of the file")
    text = s._save_files("Read it", [{"name": name, "upload": up["path"]}])
    got = [Path(p) for p in MF.paths(text)]
    assert [p.name for p in got] == [name] and got[0].read_bytes() == b"the bytes of the file"
    assert got[0].parent == s.attachments_dir()


def test_a_reference_outside_the_uploads_folder_is_never_read(chat, uploads, tmp_path):  # noqa: F811
    secret = tmp_path / "secret.txt"
    secret.write_text("the salary list")
    up = Path(S.save_upload("ok.txt", b"ok")["path"])
    link = up.parent / "link.txt"
    link.symlink_to(secret)
    for ref in (str(secret), str(up.parent / ".." / ".." / ".." / ".." / "secret.txt"), str(link), "secret.txt", ""):
        s = chat()
        try:
            text = s._save_files("Read it", [{"name": "a.txt", "upload": ref}])
        except ValueError as e:
            assert str(tmp_path) not in str(e)
            continue
        assert "salary" not in text and not MF.paths(text), ref
    assert secret.read_text() == "the salary list"


def test_files_sent_inside_the_message_still_work(chat, uploads):  # noqa: F811
    s = chat()
    text = s._save_files("Read it", [{"name": "a.txt", "data": base64.b64encode(b"hello").decode()}])
    assert Path(MF.paths(text)[0]).read_bytes() == b"hello"
