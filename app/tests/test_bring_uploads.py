"""An uploaded file is handed over by a reference to the uploads folder instead of as base64 inside the message:
{name, upload, orig} in Session._save_files. Nothing outside that folder is ever taken, and the name stays the person's."""
from __future__ import annotations

import base64
import errno
import io
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bring_list import chat  # noqa: E402,F401  (a chat without a model)
from meshpool_harness import attach_notes as AN  # noqa: E402
from meshpool_harness import project_store as PS  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from meshpool_harness.ui import message_files as MF  # noqa: E402
from meshpool_harness.ui import server as S  # noqa: E402
from meshpool_harness.ui import workbench as W  # noqa: E402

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


# ---------------------------------------------------------------- an upload that goes wrong
def test_an_upload_that_is_cut_off_leaves_nothing(uploads):
    for body in (io.BytesIO(b"half"), type("Silent", (), {"read": lambda self, n: (_ for _ in ()).throw(TimeoutError())})()):
        with pytest.raises(ConnectionResetError):
            S.take_upload("deck.pptx", body, 10)
        assert list(uploads.iterdir()) == []


@pytest.mark.parametrize("err,says", [(errno.ENOSPC, "Couldn't save عقد.pdf: No space left on the disk."), (errno.EACCES, "can't write in its own folder"),
                                      (errno.EROFS, "can't write in its own folder")])
def test_a_full_disk_or_a_locked_folder_is_said_and_the_rest_is_read_away(uploads, monkeypatch, err, says):
    body, real = io.BytesIO(b"z" * (3 << 20)), open

    class Full:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, b):
            raise OSError(err, os.strerror(err))
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: Full(real(p, *a, **k)) if "_uploads" in str(p) else real(p, *a, **k))
    with pytest.raises(ValueError) as e:
        S.take_upload("عقد.pdf", body, 3 << 20)
    assert says in str(e.value) and "Errno" not in str(e.value) and str(uploads) not in str(e.value)
    assert body.read() == b"" and list(uploads.iterdir()) == []           # the page hears an answer only when all of it was read


def test_a_half_upload_of_an_app_that_was_killed_goes_at_the_next_start(uploads):
    kept = [Path(S.save_upload(n, b"ok")["path"]) for n in ("ok.txt", ".part", " coming", "coming")]
    half, running = uploads / "0badc0de", uploads / "0badc0df"
    for d in (half, running):
        d.mkdir()
        (d / S.PART).write_bytes(b"half")
    old = time.time() - 7200
    for p in (half / S.PART, *kept):
        os.utime(p, (old, old))
    S.prune_uploads()
    assert all(p.exists() for p in kept) and not half.exists() and running.exists()


@pytest.mark.parametrize("name,kept", [("50%25 off.txt", "50%25 off.txt"), ("a:b?.txt", "a_b_.txt"), ("con.txt", "_con.txt"), ("..", "file"), ("", "file"),
                                       ("../../x.txt", "x.txt"), ("نتائج الربع \U0001f4c8.xlsx", "نتائج الربع \U0001f4c8.xlsx")])
def test_only_what_a_disk_refuses_is_changed_in_a_name(uploads, name, kept):
    r = S.save_upload(name, b"1")
    assert r["name"] == Path(r["path"]).name == kept and Path(r["path"]).parent.parent == uploads
