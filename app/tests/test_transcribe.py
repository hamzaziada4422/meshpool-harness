"""Speech to text through the model service (0.0.39, meshpool_harness/transcribe.py): no speech model in the download,
the bundled ffmpeg cuts the sound into pieces, each piece goes to the endpoint's speech route or to a chat model that
hears audio, and read_document, attachments and `meshpool transcribe` use it."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from meshpool_harness import transcribe as TX

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.delenv("MH_TRANSCRIBE_MODEL", raising=False)
    TX._MODELS.clear()
    yield
    TX.set_transport()


def _tone(path, seconds: float, video: bool = False, sound: bool = True):
    cmd = ["ffmpeg", "-loglevel", "error", "-y"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"color=c=navy:s=64x48:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    if video:
        cmd += ["-c:v", "libx264"] + (["-shortest"] if sound else [])
    subprocess.run(cmd + [str(path)], check=True)
    return path


def test_route_prefers_the_speech_route_then_an_audio_chat_model(monkeypatch):
    monkeypatch.setattr(TX, "_endpoint", lambda: ("https://api.example.com/v1", "sk-x"))
    monkeypatch.setattr(TX, "_local_ok", lambda: False)
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")     # the CI runner has none; routing is what is tested
    monkeypatch.setattr(TX, "endpoint_models", lambda b, k: ["gpt-6", "whisper-1", "gpt-4o-transcribe"])
    assert TX.route() == ("stt", "gpt-4o-transcribe")
    monkeypatch.setattr(TX, "endpoint_models", lambda b, k: ["kimi-k3", "seed-2.0-mini", "seed-2.0-lite"])
    assert TX.route() == ("chat", "seed-2.0-lite")
    monkeypatch.setattr(TX, "endpoint_models", lambda b, k: ["kimi-k3", "claude-opus-5.5"])
    assert TX.route() == ("", "")
    ok, why = TX.usable()
    assert not ok and "no model that hears audio" in why
    monkeypatch.setattr(TX, "_local_ok", lambda: True)
    assert TX.route() == ("local", "faster-whisper")


def test_a_chosen_model_wins(monkeypatch):
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", "whisper-large-v3")
    assert TX.route() == ("stt", "whisper-large-v3")
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", "gemini-3.6-flash")
    assert TX.route() == ("chat", "gemini-3.6-flash")


@needs_ffmpeg
def test_long_audio_is_cut_into_timed_pieces(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "PIECE_SECONDS", 4)
    seen = []

    def chat(body):
        part = body["messages"][1]["content"][0]
        assert part["type"] == "input_audio" and part["input_audio"]["format"] == "mp3"
        assert "verbatim" in body["messages"][0]["content"]
        seen.append(len(part["input_audio"]["data"]))
        return {"choices": [{"message": {"content": f"part {len(seen)}"}}]}

    TX.set_transport(chat=chat)
    out = TX.transcribe(_tone(tmp_path / "call.m4a", 10))
    assert out.startswith("# call.m4a\nAudio, 00:10 long, transcribed with test-chat.")
    assert len(seen) == 3
    assert "[00:00] part" in out and "[00:04] part" in out and "[00:08] part" in out
    assert "may not match across parts" in out


@needs_ffmpeg
def test_the_speech_route_and_a_failed_piece(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "PIECE_SECONDS", 4)
    calls = []

    def stt(model, mp3, language):
        calls.append(language)
        if len(calls) == 2:
            raise RuntimeError("the model service did not transcribe the audio (HTTPError 500)")
        return "Revenue grew 3.5 times."

    TX.set_transport(stt=stt)
    out = TX.transcribe(_tone(tmp_path / "board.wav", 10), language="en")
    assert calls == ["en", "en", "en"]
    assert "1 of 3 parts could not be transcribed" in out
    assert "[this part could not be transcribed]" in out
    assert out.count("Revenue grew 3.5 times.") == 2


@needs_ffmpeg
def test_a_silent_video_says_so_without_a_model_call(tmp_path):
    TX.set_transport(chat=lambda body: pytest.fail("no call for a video without sound"))
    out = TX.transcribe(_tone(tmp_path / "screen.mp4", 2, video=True, sound=False))
    assert "with no sound track" in out


@needs_ffmpeg
def test_every_piece_failing_is_an_error(tmp_path):
    def chat(body):
        raise RuntimeError("the model service did not transcribe the audio (HTTPError 400)")

    TX.set_transport(chat=chat)
    with pytest.raises(RuntimeError, match="could not be transcribed"):
        TX.transcribe(_tone(tmp_path / "x.mp3", 2))


@needs_ffmpeg
def test_read_document_transcribes_and_keeps_the_whole_of_a_long_one(monkeypatch, tmp_path):
    from meshpool_harness import docread
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": "Speaker 1: " + "word " * 400}}]})
    f = _tone(tmp_path / "meeting.mp4", 2, video=True)
    text = docread._extract(f, 500, None, None, "auto", "auto")
    assert text.startswith("# meeting.mp4\nVideo, 00:02 long")
    assert "The whole transcript is saved at" in text
    saved, = (tmp_path / "home" / "transcripts").glob("meeting-*.transcript.md")   # a name of its own (0.0.53)
    assert saved.is_file() and saved.read_text().count("word") == 400


def test_read_document_says_plainly_when_nothing_can_transcribe(monkeypatch, tmp_path):
    from meshpool_harness import docread
    monkeypatch.setattr(TX, "route", lambda: ("", ""))
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    f = tmp_path / "memo.m4a"
    f.write_bytes(b"\0" * 2048)
    text = docread._extract(f, 10_000, None, None, "auto", "auto")
    assert "could not be transcribed" in text and "attach a transcript" in text


def test_the_attachment_note_points_at_read_document():
    from meshpool_harness import attach_notes as AN
    note = AN.note("call.m4a", "/tmp/call.m4a", b"\0" * 10)
    assert "read_document" in note and "transcribes" in note


@needs_ffmpeg
def test_the_command_saves_beside_the_file(tmp_path, capsys):
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": "Hello board."}}]})
    f = _tone(tmp_path / "pitch.mp3", 2)
    assert TX.main([str(f)]) == 0
    assert (tmp_path / "pitch.transcript.md").read_text().strip().endswith("[00:00] Hello board.")
    assert TX.main([str(tmp_path / "notes.txt")]) == 2
