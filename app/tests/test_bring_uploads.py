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


# ---------------------------------------------------------------- more references that are not this page's own upload
def test_a_reference_to_another_chats_file_is_refused(chat, uploads):  # noqa: F811
    theirs = uploads / "chat-other" / "salaries.xlsx"
    theirs.parent.mkdir(parents=True)
    theirs.write_text("the salary list")
    (uploads / "loose.txt").write_text("in no folder of its own")
    inner = uploads / "chat-other" / "sub" / "deep.txt"
    inner.parent.mkdir()
    inner.write_text("deep")
    for ref in (theirs, inner, uploads / "loose.txt", uploads / "chat-other", uploads, "a\0b", None, 7, ["x"]):
        with pytest.raises(ValueError) as e:
            chat()._save_files("Read it", [{"name": "a.txt", "upload": ref}])
        assert "attach it again" in str(e.value) and "a.txt" in str(e.value) and str(uploads) not in str(e.value)
        W.forget_upload(ref)
    assert theirs.exists() and inner.exists() and (uploads / "loose.txt").exists()


def test_the_uploads_folder_may_itself_be_a_link(chat, uploads, tmp_path):  # noqa: F811
    """A person keeps meshpool's data on another disk through a link: their own uploads are still theirs."""
    (tmp_path / "disk").mkdir()
    uploads.parent.mkdir(parents=True)
    uploads.symlink_to(tmp_path / "disk", target_is_directory=True)
    up = S.save_upload("a.txt", b"a")["path"]
    s = chat()
    assert Path(MF.paths(s._save_files("Read it", [{"name": "a.txt", "upload": up}]))[0]).read_bytes() == b"a"


# ---------------------------------------------------------------- what happens to the upload afterwards
class _Chat:
    """session_action over a chat whose send can fail after its files were saved."""

    def __init__(self, s, monkeypatch):
        self.s, self.fail, self.text = s, False, ""
        s.agent, s.view = None, lambda since: {}
        s.send = self._send
        monkeypatch.setattr(A, "get", lambda sid: s)

    def _send(self, text, images=None, interrupt=False, files=None):
        self.text = self.s._save_files(text, files)
        if self.fail:
            raise ValueError("the chat could not start")
        return {"queued": False}


def test_after_a_send_that_failed_the_same_files_go_again_as_one_copy(chat, uploads, monkeypatch):  # noqa: F811
    c = _Chat(chat(), monkeypatch)
    files = [{"name": n, "upload": S.save_upload(n, n.encode())["path"]} for n in ("a.txt", "b.pdf")]
    c.fail = True
    with pytest.raises(ValueError):
        A.session_action("x", "send", {"text": "Read", "files": files})
    assert all(Path(f["upload"]).is_file() for f in files)
    c.fail = False
    A.session_action("x", "send", {"text": "Read", "files": files})
    assert sorted(p.name for p in c.s.attachments_dir().iterdir()) == ["a.txt", "b.pdf"] and MF.names(c.text) == ["a.txt", "b.pdf"]
    assert [d.name for d in uploads.iterdir()] == [c.s.attachments_dir().name]      # taken over: nothing else is left


def test_one_missing_reference_saves_none_of_the_files(chat, uploads):  # noqa: F811
    s, good = chat(), S.save_upload("good.txt", b"g")["path"]
    with pytest.raises(ValueError, match="gone.pdf"):
        s._save_files("Read", [{"name": "good.txt", "upload": good}, {"name": "gone.pdf", "upload": str(uploads / "12ab" / "gone.pdf")}])
    assert not s.attachments_dir().exists() and Path(good).exists()


@pytest.mark.parametrize("how", ["upload", "data"])
def test_the_same_file_twice_is_one_copy_and_a_different_one_is_kept_beside_it(chat, uploads, how):  # noqa: F811
    s = chat()

    def f(body, name="lease.txt"):
        return {"name": name, **({"upload": S.save_upload(name, body)["path"]} if how == "upload" else {"data": base64.b64encode(body).decode()})}
    first = s._save_files("Read", [f(b"one"), f(b"one")])
    again = s._save_files("And again", [f(b"one")])
    other = s._save_files("The newer one", [f(b"two")])
    assert MF.names(first) == MF.names(again) == ["lease.txt"] and MF.names(other) == ["lease (2).txt"]
    assert first.count("The user sent a text file") == 1
    assert sorted(p.name for p in s.attachments_dir().iterdir()) == ["lease (2).txt", "lease.txt"]


def test_a_disk_without_links_gets_a_copy(chat, uploads, monkeypatch):  # noqa: F811
    def no(*a, **k):
        raise OSError(errno.EPERM, "Operation not permitted")
    monkeypatch.setattr(os, "link", no)
    s, up = chat(), S.save_upload("a.bin", b"\0\1" * 700_000)["path"]
    got = Path(MF.paths(s._save_files("Read", [{"name": "a.bin", "upload": up}]))[0])
    assert got.read_bytes() == b"\0\1" * 700_000 and Path(up).exists()


# ---------------------------------------------------------------- nothing is held in memory
def test_a_long_file_is_never_read_whole(chat, uploads, monkeypatch, tmp_path):  # noqa: F811
    big = 40 * 1024 * 1024

    class Body(io.RawIOBase):
        most = 0

        def read(self, n=-1):
            Body.most = max(Body.most, n)
            return b"x" * n
    up = S.take_upload("long.bin", Body(), big)
    assert Body.most <= 1 << 20 and Path(up["path"]).stat().st_size == big
    s = chat(tmp_path / "Deal")
    (tmp_path / "Deal").mkdir()
    (tmp_path / "Deal" / "long.bin").write_bytes(b"x" * (big - 1) + b"y")           # same name and size: compared, not the same
    import tracemalloc
    tracemalloc.start()
    s._save_files("Read", [{"name": "long.bin", "upload": up["path"]}])
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 8 * 1024 * 1024, peak


@pytest.mark.parametrize("name,body", [("a.csv", b"a,b\n1,2\n"), ("big.log", b"x" * 200_000), ("edge.txt", b"y" * AN.INLINE_TEXT),
                                       ("scan.pdf", b"%PDF-1.7 " + b"0" * 3_000_000), ("empty.docx", b""), ("answers.key", b"1: b\n2: c\n"),
                                       ("raw.dat", b"\0\1\2" * 60_000), ("p.png", b"\x89PNG"), ("call.mp3", b"ID3" * 9),
                                       ("arabic.txt", "تقرير".encode("cp1256") * 30_000)])
def test_the_note_from_a_file_is_the_note_from_its_bytes(tmp_path, name, body):
    p = tmp_path / name
    p.write_bytes(body)
    assert AN.note(name, "/x/" + name, p) == AN.note(name, "/x/" + name, body)
    assert AN.shown_image(name, p) == AN.shown_image(name, body)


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


# ---------------------------------------------------------------- projects
def test_a_project_takes_an_upload_and_refuses_a_path(chat, uploads, tmp_path):  # noqa: F811
    pid = PS.create("Deal")["id"]
    up = S.save_upload("ميزانية.txt", "الميزانية 2025".encode())["path"]
    d = PS.api_action(pid, {"action": "knowledge_add", "name": "ميزانية.txt", "upload": up})
    assert [k["name"] for k in d["knowledge"]] == ["ميزانية.txt"] and not Path(up).exists()
    secret = tmp_path / "secret.txt"
    secret.write_text("the salary list")
    with pytest.raises(ValueError, match="attach it again"):
        PS.api_action(pid, {"action": "knowledge_add", "name": "s.txt", "upload": str(secret)})
    big = S.save_upload("big.bin", b"0")["path"]
    os.truncate(big, PS.FILE_MAX + 1)
    with pytest.raises(ValueError, match="up to 25 MB"):
        PS.api_action(pid, {"action": "knowledge_add", "name": "big.bin", "upload": big})
    PS.api_action(pid, {"action": "knowledge_add", "name": "old.txt", "data": base64.b64encode(b"old caller").decode()})
    assert sorted(k["name"] for k in PS.detail(pid)["knowledge"]) == ["old.txt", "ميزانية.txt"] and secret.exists()


def test_a_picture_sent_as_a_file_is_shown_to_the_model(chat, uploads):  # noqa: F811
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(out, "PNG")
    s = chat()
    said = s._save_files("What is it", [{"name": "plan.png", "upload": S.save_upload("plan.png", out.getvalue())["path"]}])
    assert "It is shown to you with this message" in said and len(s._file_images) == 1
