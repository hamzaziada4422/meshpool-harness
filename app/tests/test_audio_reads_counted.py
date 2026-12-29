"""Speech and video reads through the model service are counted in the usage ledger, like other direct calls."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from meshpool_harness import transcribe as TX
from meshpool_harness.core import usage


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.delenv("MH_TRANSCRIBE_MODEL", raising=False)
    monkeypatch.delenv("MH_BUDGET_USD", raising=False)
    monkeypatch.delenv("MH_PRICES", raising=False)
    monkeypatch.delenv("MH_USAGE_TASK", raising=False)
    monkeypatch.delenv("MH_CHAT_ID", raising=False)
    usage._CFG.update(key=None, val={}, at=0.0)
    usage.flush()
    TX._MODELS.clear()
    yield
    TX.set_transport()
    usage.flush()


def _stub_sound(monkeypatch):
    """ffmpeg is not on this machine: transcribe() still runs, with one fake piece of sound."""
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(TX, "duration", lambda p, exe=None: 2.0)
    monkeypatch.setattr(TX, "has_audio", lambda p, exe=None: True)
    monkeypatch.setattr(TX, "loudest", lambda p, exe: 0.0)

    def fake_pieces(path, out, seconds, exe=None):
        p = Path(out) / "p0000.mp3"
        p.write_bytes(b"\0" * 2048)
        return [p]

    monkeypatch.setattr(TX, "pieces", fake_pieces)


def _file(tmp_path, name="call.mp3"):
    p = tmp_path / name
    p.write_bytes(b"\0" * 2048)
    return p


def _recs():
    usage.flush()
    return list(usage.read_records())


def test_a_chat_read_records_the_tokens_the_reply_states(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": "Hello board."}}],
        "usage": {"prompt_tokens": 40, "completion_tokens": 8}})
    TX.transcribe(_file(tmp_path))
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    r = recs[0]
    assert r["model"] == "test-chat"
    assert (r["in"], r["out"], r["reported"], r["est"]) == (40, 8, True, False)


def test_a_speech_route_read_records_the_seconds_the_reply_states(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)

    def stt(model, mp3, language):
        return {"text": "Hello board.", "usage": {"seconds": 12}}

    TX.set_transport(stt=stt)
    TX.transcribe(_file(tmp_path, "board.wav"))
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    assert recs[0]["model"] == "test-stt"
    assert recs[0].get("seconds") == 12


def test_a_reply_without_usage_is_a_call_without_a_price(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 2.0}}))
    usage._CFG.update(key=None, val={}, at=0.0)
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": "word " * 400}}]})
    TX.transcribe(_file(tmp_path))
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    r = recs[0]
    assert r["cost"] is None
    assert r["est"] is False
    assert (r["in"], r["out"]) == (0, 0)


def test_the_limit_stops_the_read_before_the_service_is_called(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    called = []
    TX.set_transport(chat=lambda body: called.append(body) or {
        "choices": [{"message": {"content": "Hello board."}}]})
    task = usage.start_task("c1", budget_usd=0.0001)
    usage.record("claude-opus-5-5", {"input_tokens": 0, "output_tokens": 3000}, task=task)
    with usage.bind(task, "chat"):
        with pytest.raises(RuntimeError, match="spending limit is reached") as ei:
            TX.transcribe(_file(tmp_path))
    assert "recording was not read" in str(ei.value)
    assert called == []


def test_a_message_box_recording_is_counted_too(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": "Book the room."}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 4}})
    assert TX.words(b"\0" * 2048) == "Book the room."
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1 and recs[0]["in"] == 12 and recs[0]["out"] == 4


def test_on_device_transcription_records_nothing(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
    monkeypatch.setattr(TX, "_local", lambda p, language="": "Hello from this computer.")
    TX.transcribe(_file(tmp_path))
    assert _recs() == []


def test_a_limit_reached_part_way_keeps_the_parts_that_were_read(monkeypatch, tmp_path):
    """The first part was read and paid for: it is given, and the transcript says why the rest is missing."""
    _stub_sound(monkeypatch)

    def three(path, out, seconds, exe=None):
        got = [Path(out) / f"p000{i}.mp3" for i in range(3)]
        for p in got:
            p.write_bytes(b"\0" * 2048)
        return got

    monkeypatch.setattr(TX, "pieces", three)
    monkeypatch.setattr(TX, "WORKERS", 1)
    task = usage.start_task("c1", budget_usd=0.5)

    def chat(body):
        usage.record("claude-opus-5-5", {"input_tokens": 0, "output_tokens": 90000}, task=task)   # past the limit now
        return {"choices": [{"message": {"content": "Hello board."}}]}

    TX.set_transport(chat=chat)
    with usage.bind(task, "chat"):
        text = TX.transcribe(_file(tmp_path))
    assert "Hello board." in text
    assert "2 of 3 parts could not be transcribed" in text and "spending limit is reached" in text
    assert "recording was not read" not in text


def test_only_a_number_of_seconds_reaches_the_ledger(monkeypatch, tmp_path):
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", "whisper-1")
    TX.set_transport(stt=lambda *a, **k: {"text": "Hello board.", "duration": "mp-plain-words-987654"})
    TX.transcribe(_file(tmp_path))
    assert _recs() and "987654" not in json.dumps(_recs())
