"""A recording's text counts as whole only when all of its sound was read, and a text that was paid for is not lost."""
# ruff: noqa: F811 (a fixture of another file is an argument here)
import os
import time
from types import SimpleNamespace

import pytest

from meshpool_harness import docread
from meshpool_harness import transcribe as TX
from tests.test_recording_parts_kept import NO_WORDS, _left, _setup, service  # noqa: F401 (fixtures)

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


def test_a_disk_without_any_room_is_not_a_recording_without_sound(service, monkeypatch):
    path, calls, _ = service
    _ffmpeg(monkeypatch, 0, code=228, says=FULL)
    with pytest.raises(RuntimeError, match="No space left on device"):
        TX.transcribe(path)
    assert "no sound could be read" not in docread.extract(path) and calls == []


def test_half_of_what_was_said_is_not_put_in_the_message_box(service, monkeypatch):
    _, calls, _ = service
    _ffmpeg(monkeypatch, 300, code=228, says=FULL)
    with pytest.raises(RuntimeError, match="No space left on device"):
        TX.words(b"sound")
    assert calls == []


def test_a_speech_answer_without_a_text_is_a_part_that_was_not_read(service, monkeypatch):
    path, calls, answers = service
    monkeypatch.setattr(TX, "route", lambda: ("stt", "test-stt"))
    answers.update({1: {"text": "Words 1."}, 2: {"status": "ok"}, 3: {"text": ""}, 4: {"text": "Words 4."}, 5: {"text": ""}})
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
def test_the_file_reader_reads_again_with_another_model(service, monkeypatch, what):
    path, calls, _ = service
    model, base = ["model-a"], ["https://a.example.com/v1"]
    monkeypatch.setattr(TX, "route", lambda: ("chat", model[0]))
    monkeypatch.setattr(TX, "_endpoint", lambda: (base[0], "key"))
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", model[0])
    first = docread.extract(path)
    assert docread.extract(path) == first and len(calls) == 3
    model[0] = "model-b"
    if what == "model":
        monkeypatch.setenv("MH_TRANSCRIBE_MODEL", model[0])
    else:
        base[0] = "https://b.example.com/v1"
    assert "transcribed with model-b" in docread.extract(path) and len(calls) == 6


def test_another_recording_of_the_same_second_is_read(service):
    path, calls, _ = service
    os.utime(path, ns=(10**18, 10**18))
    TX.transcribe(path)
    os.utime(path, ns=(10**18, 10**18 + 5_000_000))
    TX.transcribe(path)
    assert len(calls) == 6


def test_a_text_an_older_version_kept_is_not_paid_for_again(service, folder):
    import hashlib
    path, calls, _ = service
    st = path.stat()
    key = hashlib.sha256(f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}|chat|test-chat||{TX.PROMPT}|v1".encode()).hexdigest()
    folder.mkdir(parents=True)
    (folder / f"{key[:40]}.md").write_text("# call.mp3\n\nOld words.", encoding="utf-8")
    assert "Old words." in TX.transcribe(path) and calls == []
