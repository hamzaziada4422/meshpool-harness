"""A recording's text counts as whole only when all of its sound was read, and a text that was paid for is not lost."""
# ruff: noqa: F811 (a fixture of another file is an argument here)
import os
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from meshpool_harness import docread
from meshpool_harness import transcribe as TX
from tests.test_recording_parts_kept import NO_WORDS, _left, _setup, service  # noqa: F401 (fixtures)
from tests.test_recordings_counted import _reply

CUT = TX.pieces                                          # the real one: the fixture puts another in its place
FULL = "[out#0/segment @ 0x40] Error writing trailer: No space left on device"


def _ffmpeg(monkeypatch, *seconds, code=0, says=""):
    """ffmpeg leaves parts of these lengths and ends with `code`. Tried with ffmpeg 7.0.2 on a full disk: 228, a last part
    that is shorter and FULL. A file that is damaged or ends early gives 0."""
    made = list(seconds)

    def run(cmd, **k):
        for i, s in enumerate(made):
            with open(cmd[-1] % i, "wb") as fh:
                fh.write(bytes([i + 1]) * (s * TX.MP3_KBPS * 125))
        return SimpleNamespace(returncode=code, stdout="", stderr=says)
    monkeypatch.setattr(TX, "pieces", CUT)
    monkeypatch.setattr(TX, "duration", lambda *a: 720.0)
    monkeypatch.setattr(TX.subprocess, "run", run)


@pytest.mark.parametrize("read", [TX.transcribe, docread.extract])
def test_sound_that_ffmpeg_did_not_finish_is_not_a_whole_text(service, monkeypatch, read):
    path, calls, _ = service
    _ffmpeg(monkeypatch, 300, 48, code=228, says=FULL)
    text = read(path)
    assert isinstance(text, TX.PartialTranscript) and text.startswith(TX.ERROR_MARK)
    assert "The sound after 05:48 could not be read (No space left on device), so the text ends there." in text
    assert "Words 1." in text and "Words 2." in text and "parts could not be transcribed" not in text.split("\n", 1)[1]
    _ffmpeg(monkeypatch, 300, 300, 120)
    whole = read(path)
    assert len(calls) == 4 and not isinstance(whole, TX.PartialTranscript) and "ends there" not in whole
    assert [w in whole for w in ("Words 1.", "Words 2.", "Words 3.", "Words 4.")] == [True, False, True, True]
    assert read(path) == whole and len(calls) == 4 and _left() == []


def test_sound_that_ffmpeg_was_stopped_in_says_so_without_a_reason(service, monkeypatch):
    path, _, _ = service
    _ffmpeg(monkeypatch, 300, code=-9)
    assert "The sound after 05:00 could not be read, so the text ends there." in TX.transcribe(path)


def test_sound_that_took_ffmpeg_too_long_is_used_as_far_as_it_came(service, monkeypatch):
    path, _, _ = service
    _ffmpeg(monkeypatch, 300)
    made = TX.subprocess.run

    def slow(cmd, **k):
        made(cmd, **k)
        raise subprocess.TimeoutExpired(cmd, k["timeout"])
    monkeypatch.setattr(TX.subprocess, "run", slow)
    text = TX.transcribe(path)
    assert "Words 1." in text and "The sound after 05:00 could not be read (it took too long), so the text ends there." in text
    assert isinstance(text, TX.PartialTranscript)


def test_a_part_the_speech_service_heard_nothing_in_is_paid_for_once(service, monkeypatch):
    path, calls, answers = service
    monkeypatch.setattr(TX, "route", lambda: ("stt", "test-stt"))
    answers.update({1: {"text": ""}, 2: {"text": "Words 2."}})
    _ffmpeg(monkeypatch, 300, 48, code=228, says=FULL)
    first = TX.transcribe(path)
    assert "No words came back for the part at 00:00" in first and TX.transcribe(path) == first and len(calls) == 2


def test_a_part_the_model_calls_silent_is_named(service):
    path, _, answers = service
    answers[1] = _reply("[no speech]", prompt_tokens=10)
    assert "No words came back for the part at 00:00: it is silent, or the model wrote nothing." in TX.transcribe(path)


def test_a_disk_without_any_room_is_not_a_recording_without_sound(service, monkeypatch):
    path, calls, _ = service
    _ffmpeg(monkeypatch, 0, code=228, says=FULL)
    with pytest.raises(RuntimeError, match="No space left on device"):
        TX.transcribe(path)
    assert "no sound could be read" not in docread.extract(path) and calls == []


def test_what_was_paid_for_on_a_full_disk_is_kept(service, monkeypatch):
    """The sound made ready for it filled the disk: there is room for a part's text once its sound is gone."""
    from meshpool_harness import fsio
    path, calls, _ = service
    _ffmpeg(monkeypatch, 300, 48, code=228, says=FULL)
    made, real, sound = TX.subprocess.run, fsio.atomic_write_json, []

    def run(cmd, **k):
        sound[:] = [cmd[-1]]
        return made(cmd, **k)

    def write(p, *a, **k):
        if os.path.exists(sound[0] % int(p.name[:4])):
            raise OSError(28, "No space left on device")
        return real(p, *a, **k)
    monkeypatch.setattr(TX.subprocess, "run", run)
    monkeypatch.setattr(fsio, "atomic_write_json", write)
    first = TX.transcribe(path)
    assert TX.transcribe(path) == first and len(calls) == 2


def test_half_of_what_was_said_is_not_put_in_the_message_box(service, monkeypatch):
    _, calls, _ = service
    _ffmpeg(monkeypatch, 300, code=228, says=FULL)
    with pytest.raises(RuntimeError, match="No space left on device"):
        TX.words(b"sound")
    assert calls == []


def test_a_speech_answer_without_a_text_is_a_part_that_was_not_read(service, monkeypatch):
    path, calls, answers = service
    monkeypatch.setattr(TX, "route", lambda: ("stt", "test-stt"))
    answers.update({1: {"text": "Words 1."}, 2: {"status": "ok"}, 3: {"text": ""}, 4: {"text": "Words 4."}})
    text = TX.transcribe(path)
    assert isinstance(text, TX.PartialTranscript) and "1 of 3 parts could not be transcribed" in text
    text = TX.transcribe(path)
    assert "Words 1." in text and "Words 4." in text and not isinstance(text, TX.PartialTranscript)
    assert "No words came back for the part at 10:00: it is silent, or the model wrote nothing." in text


def _old(folder, name="a" * 40 + ".parts", days=31):
    d = folder / name
    d.mkdir(parents=True)
    (d / f"0000-{'a' * 24}.json").write_text("{}", encoding="utf-8")
    os.utime(d, (time.time() - days * 86400,) * 2)
    return d


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "data" / "cache" / "transcripts"


def test_a_folder_that_cannot_be_listed_does_not_lose_the_text(service, monkeypatch):
    path, _, _ = service

    def broken(self, pattern):
        raise OSError(5, "Input/output error")
        yield
    monkeypatch.setattr(type(path), "glob", broken)
    assert "Words 3." in TX.transcribe(path)


@pytest.mark.parametrize("which", ["old", "own"])
def test_nothing_is_removed_through_a_link(service, folder, tmp_path, which):
    path, _, answers = service
    other = _old(tmp_path, "elsewhere")
    answers[2] = NO_WORDS
    TX.transcribe(path)
    at = folder / ("a" * 40 + ".parts")
    if which == "own":                                   # the folder of this recording itself was moved and linked
        at, = _left()
        at.rename(tmp_path / "moved")
        other = tmp_path / "moved"
    try:
        at.symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    os.utime(other, (time.time() - 31 * 86400,) * 2)
    before = sorted(other.iterdir())
    assert "Words 4." in TX.transcribe(path)
    assert before and [f for f in before if f.exists()] == before


@pytest.mark.parametrize("how", ["fails", "nothing kept", "here"])
def test_old_parts_go_with_every_read(service, folder, monkeypatch, how):
    path, _, answers = service
    old, recent = _old(folder), _old(folder, "b" * 40 + ".parts", days=29)
    if how == "fails":
        answers.update({n: NO_WORDS for n in (1, 2, 3)})
        with pytest.raises(RuntimeError):
            TX.transcribe(path)
    else:
        if how == "here":
            monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
            monkeypatch.setattr(TX, "_local", lambda *a: "Words.")
        else:
            monkeypatch.setenv("MH_DOC_CACHE", "0")
        TX.transcribe(path)
    assert not old.exists() and recent.exists()


def test_parts_of_this_recording_are_used_however_old_they_are(service):
    path, calls, answers = service
    answers[2] = NO_WORDS
    TX.transcribe(path)
    os.utime(_left()[0], (time.time() - 40 * 86400,) * 2)
    TX.transcribe(path)
    assert len(calls) == 4


def test_a_part_whose_writing_was_cut_off_goes_too(service, folder):
    path, _, answers = service
    old = _old(folder)
    (old / f".0001-{'b' * 24}.json.k3_x9ab2.tmp").write_text('{"text": "Words', encoding="utf-8")
    os.utime(old, (time.time() - 31 * 86400,) * 2)
    answers[2] = NO_WORDS
    TX.transcribe(path)
    mine, = _left()
    (mine / f".0001-{'b' * 24}.json.k3_x9ab2.tmp").write_text('{"text": "Words', encoding="utf-8")
    TX.transcribe(path)
    assert _left() == []


@pytest.mark.parametrize("what", ["model", "service"])
@pytest.mark.parametrize("where", ["file reader", "chat"])
def test_a_recording_is_read_again_with_another_model(service, monkeypatch, what, where):
    path, calls, _ = service
    read = docread.extract
    if where == "chat":
        from meshpool_harness.agent import office_mcp_server as OM
        monkeypatch.setattr(OM, "_MEMO", {})
        monkeypatch.setattr(OM, "_resolve", lambda p: path)
        monkeypatch.setattr(OM, "_readable", lambda p: True)
        monkeypatch.setattr(OM, "_project", lambda: path.parent)

        def read(p):
            text, failed = OM.read_document(str(p))
            assert not failed
            return text.removeprefix(OM.SAME_READ + "\n")
    model, base = ["model-a"], ["https://a.example.com/v1"]
    monkeypatch.setattr(TX, "route", lambda: ("chat", model[0]))
    monkeypatch.setattr(TX, "_endpoint", lambda: (base[0], "key"))
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", model[0])
    first = read(path)
    assert read(path) == first and len(calls) == 3
    model[0] = "model-b"
    if what == "model":
        monkeypatch.setenv("MH_TRANSCRIBE_MODEL", model[0])
    else:
        base[0] = "https://b.example.com/v1"
    assert "transcribed with model-b" in read(path) and len(calls) == 6


def test_a_read_that_goes_on_is_not_taken_for_one_with_another_model(monkeypatch, tmp_path):
    """The chat asked again after a change of the model, and the first read was still at work: its text was given and kept as
    the new model's."""
    from meshpool_harness.agent import office_mcp_server as OM
    path = tmp_path / "call.mp3"
    path.write_bytes(b"sound")
    model, go_on = ["model-a"], threading.Event()

    def read(p, **k):
        now = model[0]
        if now == "model-a":
            go_on.wait(30)
        return f"read with {now}", False
    for name, value in {"_MEMO": {}, "_SLOW": {}, "_resolve": lambda p: path, "_readable": lambda p: True, "_project": lambda: tmp_path,
                        "_read_document_now": read}.items():
        monkeypatch.setattr(OM, name, value)
    monkeypatch.setenv("MH_SLOW_WAIT_S", "0.5")
    monkeypatch.setattr(TX, "asked_of", lambda: ("https://a.example.com/v1", model[0]))
    try:
        assert "read with" not in OM.read_document(str(path))[0]
        model[0] = "model-b"
        assert OM.read_document(str(path))[0] == "read with model-b"
    finally:
        go_on.set()


def test_another_recording_of_the_same_second_is_read(service):
    path, calls, _ = service
    os.utime(path, ns=(10**18, 10**18))
    TX.transcribe(path)
    os.utime(path, ns=(10**18, 10**18 + 5_000_000))
    TX.transcribe(path)
    assert len(calls) == 6


@pytest.mark.parametrize("text, nothing_at", [
    ("# call.mp3\n\nOld words.", ""),
    ("# call.mp3\nAudio, 04:10 long, transcribed with m.\n\n[no speech]", ""),
    ("# call.mp3\nAudio, 10:01 long, transcribed with m.\n\n[00:00] Old words.\n\n[05:00] More.", ""),
    ("# call.mp3\nAudio, 1:04:10 long, transcribed with m.\n\n[00:00] Old words.\n\n[1:00:00] More.", ""),
    ("# call.mp3\nAudio, 10:20 long, transcribed with m.\n\n[00:00] Old words.\n\n[05:00] More.", "10:00"),      # its end is silent
    ("# film.mp4\nVideo, 12:00 long, transcribed with m.\n\n[00:00] Old words.\n\n[05:00] More.", "10:00"),     # its sound ends before it
    ("# call.mp3\nAudio, 09:30 long, transcribed with m.\n\n[00:00] Old words.", "05:00")])                       # or it was not read
def test_a_text_an_older_version_kept_is_used_and_says_when_its_end_has_no_words(service, folder, text, nothing_at):
    """It was paid for. Whether its end is silent or was not read cannot be told, so it is not read again by itself."""
    import hashlib
    path, calls, _ = service
    st = path.stat()
    key = hashlib.sha256(f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}|chat|test-chat||{TX.PROMPT}|v1".encode()).hexdigest()
    folder.mkdir(parents=True)
    (folder / f"{key[:40]}.md").write_text(text, encoding="utf-8")
    head, body = text.split("\n\n", 1)
    for _ in range(2):
        got = TX.transcribe(path)
        assert not calls and not isinstance(got, TX.PartialTranscript) and got.startswith(head) and got.endswith("\n\n" + body)
        assert (got == text) if not nothing_at else f"Nothing is written here for the part at {nothing_at}:" in got.split("\n\n", 1)[0]


@pytest.mark.parametrize("seconds", [(300, 300), (300, 300, 120)])
def test_a_text_read_now_is_given_again_as_it_was(service, monkeypatch, seconds):
    """A video of 12:00 whose sound ends at 10:00, or a silent end: this version read all of it, so nothing is added."""
    path, calls, answers = service
    answers[3] = _reply("[no speech]", prompt_tokens=10)
    _ffmpeg(monkeypatch, *seconds)
    first = TX.transcribe(path)
    assert "12:00 long" in first and "[10:00]" not in first and not isinstance(first, TX.PartialTranscript)
    assert TX.transcribe(path) == first and len(calls) == len(seconds)


def test_a_recording_is_read_on_this_computer_whatever_the_service_address_is(service, monkeypatch):
    path, _, _ = service
    monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
    monkeypatch.setattr(TX, "_local", lambda *a: "Words.")

    def broken():
        raise ValueError("Invalid IPv6 URL")
    monkeypatch.setattr(TX, "_endpoint", broken)
    assert "Words." in docread.extract(path)
