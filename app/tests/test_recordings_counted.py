"""Usage and spending limits for recordings read by the model service."""
from __future__ import annotations

import http.client
import json
import threading
import urllib.error
from io import BytesIO
from types import SimpleNamespace

import pytest

from meshpool_harness import docread
from meshpool_harness import transcribe as TX
from meshpool_harness.core import endpoint, swallowed, usage

_KEY = "zq7-Kd93mmAx81_tt04"
_BASE = "https://api.example.com/v1"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_USAGE_LEDGER", "1")
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 2.0}}))
    for name in ("MH_BUDGET_USD", "MH_BUDGET_PRICES", "MH_USAGE_TASK", "MH_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(usage._CFG, "at", 0.0)
    monkeypatch.setattr(TX, "_endpoint", lambda: (_BASE, _KEY))
    yield
    TX.set_transport()
    usage.flush()


def _reply(text, **counts):
    return {"choices": [{"message": {"content": text}}], "usage": counts}


def _sound(monkeypatch, tmp_path, count=1):
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(TX, "duration", lambda *a: count * 2.0)
    monkeypatch.setattr(TX, "loudest", lambda *a: 0.0)

    def pieces(path, out, seconds, exe):
        got = [out / f"p{i:04d}.mp3" for i in range(count)]
        for p in got:
            p.write_bytes(b"sound")
        return got

    monkeypatch.setattr(TX, "pieces", pieces)
    path = tmp_path / "call.mp3"
    path.write_bytes(b"sound")
    return path


def _records():
    usage.flush()
    return list(usage.read_records())


def test_parallel_recording_parts_keep_their_chat_and_task(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2)
    monkeypatch.setattr(TX, "WORKERS", 2)
    ready = threading.Barrier(2)

    def chat(body):
        ready.wait(timeout=5)
        return _reply("Hello board.", prompt_tokens=40, completion_tokens=8)

    TX.set_transport(chat=chat)
    task = usage.start_task("board-chat", budget_usd=0.5)
    with usage.bind_chat("board-chat"):
        assert TX.transcribe(path).count("Hello board.") == 2
    assert [(r["source"], r["chat"], r["task"], r["in"], r["out"]) for r in _records()] == [
        ("audio", "board-chat", task.id, 40, 8),
        ("audio", "board-chat", task.id, 40, 8),
    ]


@pytest.mark.parametrize("figures, expected", [
    (None, (0, 0, None, None)),
    ({"input_tokens": 120, "output_tokens": 25, "seconds": 2}, (120, 25, None, 2)),
    ({"type": "duration", "seconds": 2}, (0, 0, None, 2)),
])
def test_speech_requests_text_and_records_figures_when_present(monkeypatch, figures, expected):
    words = "Hello, board.\nThe meeting starts now."
    answer = ("  " + words + "  \n").encode() if figures is None else json.dumps({"text": words, "usage": figures}).encode()

    def open_reply(req, timeout):
        assert b'name="response_format"\r\n\r\ntext\r\n' in req.data
        return BytesIO(answer)

    monkeypatch.setattr(endpoint, "urlopen", open_reply)
    assert TX._post_stt("test-chat" if expected[0] == 0 else "test-stt", b"sound") == words
    rec, = _records()
    assert (rec["in"], rec["out"], rec["cost"], rec.get("seconds")) == expected
    assert rec["source"] == "audio"
    assert rec["est"] is False


@pytest.mark.parametrize("route", ["chat", "speech"])
def test_service_key_is_hidden_in_the_transcript(monkeypatch, route):
    prefix = "a" * 190 + " "
    text = prefix + _KEY + ". The meeting starts now."
    answer = _reply(text) if route == "chat" else {"text": text}
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(json.dumps(answer).encode()))
    post = TX._post_chat if route == "chat" else TX._post_stt
    assert post("audio-model", b"sound") == prefix + "***. The meeting starts now."


def test_limit_before_first_part_is_one_sentence(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path)
    called = []
    TX.set_transport(chat=lambda body: called.append(body) or _reply("Hello board."))
    task = usage.start_task("board-chat", budget_usd=0.05)
    usage.record("test-chat", {"prompt_tokens": 60_000}, task=task)
    with usage.bind(task):
        assert docread.extract(path) == "The spending limit is reached, so the recording was not read."
        with pytest.raises(RuntimeError, match=r"^The spending limit is reached, so the recording was not read\.$"):
            TX.words(b"sound")
    assert called == []


def test_partial_transcript_is_read_again_after_the_limit_is_raised(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setattr(TX, "WORKERS", 1)
    calls = []

    def chat(body):
        calls.append(body)
        return _reply("Part words.", prompt_tokens=60_000)

    TX.set_transport(chat=chat)
    task = usage.start_task("board-chat", budget_usd=0.05)
    with usage.bind(task):
        partial = docread.extract(path, max_chars=300)
    assert "2 of 3 parts could not be transcribed" in partial
    assert "the spending limit is reached" in partial
    assert "Part words." in partial
    assert "[... cut at 300 characters" in partial
    assert len(calls) == 1
    with usage.bind(usage.start_task("board-chat", budget_usd=1.0)):
        complete = docread.extract(path, max_chars=300)
    assert complete.count("Part words.") == 3
    assert docread.extract(path, max_chars=300) == complete
    assert len(calls) == 4


def test_message_box_recording_uses_the_bound_chat(monkeypatch, tmp_path):
    _sound(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_CHAT_ID", "other-chat")
    other = usage.start_task("other-chat", budget_usd=0.05)
    usage.record("test-chat", {"prompt_tokens": 60_000}, task=other)
    TX.set_transport(chat=lambda body: _reply("Book the room.", prompt_tokens=12, completion_tokens=4))
    with usage.bind_chat("board-chat"):
        assert TX.words(b"sound") == "Book the room."
    _, rec = _records()
    assert (rec["source"], rec["chat"], rec["task"], rec["in"], rec["out"]) == ("audio", "board-chat", "", 12, 4)


@pytest.mark.parametrize("error", [KeyboardInterrupt, RuntimeError])
def test_a_transport_exception_releases_the_reservation(monkeypatch, error):
    task = usage.start_task("board-chat", budget_usd=0.05)
    reservations = []
    reserve = usage.reserve

    def hold(*args, **kwargs):
        res = reserve(*args, **kwargs)
        reservations.append(res)
        return res

    def chat(body):
        raise error("stopped")

    monkeypatch.setattr(usage, "reserve", hold)
    TX.set_transport(chat=chat)
    with usage.bind(task), pytest.raises(error, match="stopped"):
        TX._post_chat("test-chat", b"sound")
    assert len(reservations) == 1 and reservations[0]._closed
    assert _records() == []


def test_unreadable_chat_answers_are_counted_on_each_attempt(monkeypatch):
    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None))
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(b"unreadable reply"))
    task = usage.start_task("board-chat", budget_usd=0.05)
    with usage.bind(task), pytest.raises(RuntimeError, match=r"the model service did not transcribe the audio \(JSONDecodeError\)"):
        TX._post_chat("test-chat", b"sound")
    recs = _records()
    assert [(r["source"], r["cost"], r["failed"]) for r in recs] == [("audio", None, True)] * 3
    assert task.id not in usage._RES


@pytest.mark.parametrize("error, counted", [
    (urllib.error.HTTPError(_BASE, 429, "busy", {}, None), 3),      # the service answered, with a refusal, each time
    (urllib.error.HTTPError(_BASE, 401, "no", {}, None), 1),        # not worth a second try
    (http.client.RemoteDisconnected("closed"), 3),                  # sent, then closed without an answer
    (urllib.error.URLError("no route"), 0),                         # nothing reached the service
])
def test_a_refused_request_is_counted_and_one_that_never_arrived_is_not(monkeypatch, error, counted):
    def refuse(*args, **kwargs):
        raise error

    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None))
    monkeypatch.setattr(endpoint, "urlopen", refuse)
    task = usage.start_task("board-chat", budget_usd=0.05)
    with usage.bind(task), pytest.raises(RuntimeError, match="did not transcribe the audio"):
        TX._post_chat("test-chat", b"sound")
    assert [(r["source"], r["cost"], r["failed"]) for r in _records()] == [("audio", None, True)] * counted
    assert task.id not in usage._RES


def test_accounting_failure_keeps_the_transcript_and_releases_the_reservation(monkeypatch):
    task = usage.start_task("board-chat", budget_usd=0.05)
    notes = []
    monkeypatch.setattr(swallowed, "swallowed", lambda exc, where: notes.append(str(exc)))

    def record(*args, **kwargs):
        raise OSError("Could not write usage for " + _KEY)

    monkeypatch.setattr(usage, "record", record)
    TX.set_transport(chat=lambda body: _reply("Hello board.", completion_tokens=5))
    with usage.bind(task):
        assert TX._post_chat("test-chat", b"sound") == "Hello board."
    assert len(notes) == 1 and _KEY not in notes[0]
    assert task.id not in usage._RES


def test_local_transcription_ignores_the_spending_limit(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path)
    monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
    monkeypatch.setattr(TX, "_local", lambda p, language: "Local words.")
    task = usage.start_task("board-chat", budget_usd=0.05)
    usage.record("test-chat", {"prompt_tokens": 60_000}, task=task)
    with usage.bind(task):
        assert "Local words." in TX.transcribe(path)
        assert TX.words(b"sound") == "Local words."
    assert [r for r in _records() if r["source"] == "audio"] == []


@pytest.mark.parametrize("parts, said", [(1, "The spending limit is reached"), (3, "2 of 3 parts could not be transcribed")])
def test_the_file_tool_reads_again_after_the_limit_is_raised(monkeypatch, tmp_path, parts, said):
    from meshpool_harness.agent import office_mcp_server as OM
    path = _sound(monkeypatch, tmp_path, count=parts)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setattr(OM, "_MEMO", {})
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=60_000))
    task = usage.start_task("board-chat", budget_usd=0.05)
    if parts == 1:
        usage.record("test-chat", {"prompt_tokens": 60_000}, task=task)
    key = OM._memo_key("read_document", path)
    with usage.bind(task):
        out = OM._read_document_now(str(path))
    assert said in out[0]
    OM._memo_put(key, out)
    assert key is not None and OM._memo_get(key) is None
    with usage.bind(usage.start_task("board-chat", budget_usd=1.0)):
        out = OM._read_document_now(str(path))
    assert out[0].count("Part words.") == parts
    OM._memo_put(key, out)
    assert OM._memo_get(key).endswith(out[0])


def test_the_usage_page_has_a_group_for_recordings():
    from pathlib import Path
    page = (Path(TX.__file__).parent / "ui" / "app.js").read_text(encoding="utf-8")
    assert '["Recordings", /^audio$/]' in page


def test_parts_read_at_once_stay_within_the_limit_and_none_is_left_out_that_still_fits(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=5)
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 10.0}}))
    monkeypatch.setattr(TX, "WORKERS", 4)
    words = {"out": 3000}
    TX.set_transport(chat=lambda body: _reply("Part words.", completion_tokens=words["out"]))
    task = usage.start_task("board-chat", budget_usd=0.05)
    with usage.bind(task):
        TX.transcribe(path)
    assert 0 < task.spent() <= 0.05
    words["out"] = 100
    short = usage.start_task("board-chat", budget_usd=0.05)
    with usage.bind(short):
        assert TX.transcribe(path).count("Part words.") == 5


def test_a_part_of_a_transcript_never_replaces_a_whole_one(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2)
    monkeypatch.setattr(TX, "WORKERS", 1)
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=60_000))
    dest = TX.write_transcript(path)
    whole = dest.read_text(encoding="utf-8")
    assert whole.count("Part words.") == 2
    with usage.bind(usage.start_task("board-chat", budget_usd=0.05)), pytest.raises(RuntimeError, match="left as it is"):
        TX.write_transcript(path)
    assert dest.read_text(encoding="utf-8") == whole


def test_a_request_is_counted_for_the_task_that_sent_it_at_the_price_of_the_model_that_answered(monkeypatch):
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 2.0}, "dear-chat": {"in": 10.0, "out": 20.0}}))
    first = usage.start_task("board-chat", budget_usd=1.0)

    def chat(body):
        usage.start_task("board-chat", budget_usd=1.0)            # the next turn begins before the answer is here
        return {**_reply("Hello board.", prompt_tokens=6000), "model": "dear-chat"}

    TX.set_transport(chat=chat)
    with usage.bind_chat("board-chat"):
        TX._post_chat("test-chat", b"sound")
    rec, = _records()
    assert rec["task"] == first.id
    assert first.spent() == pytest.approx(0.06)


def test_a_recording_without_figures_is_not_called_estimated(monkeypatch):
    TX.set_transport(stt=lambda *a: "Hello board.")
    TX._post_stt("test-stt", b"sound")
    total = usage.summarize(_records())
    total = total.get("total", total)
    assert (total["calls"], total["unpriced_calls"], total["unreported_calls"]) == (1, 1, 0)


def test_words_about_a_limit_in_a_recording_are_kept_like_any_other(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as OM
    path = _sound(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setattr(OM, "_MEMO", {})
    TX.set_transport(chat=lambda body: _reply("If the spending limit is reached, let me know."))
    key, out = OM._memo_key("read_document", path), OM._read_document_now(str(path))
    OM._memo_put(key, out)
    assert OM._memo_get(key).endswith(out[0])
