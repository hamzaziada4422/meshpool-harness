"""Usage and spending limits for recordings read by the model service."""
from __future__ import annotations

import concurrent.futures as cf
import contextlib
import gc
import http.client
import json
import os
import threading
import time
import urllib.error
import weakref
from io import BytesIO, StringIO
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
    monkeypatch.setitem(TX._BUSY, "until", 0.0)
    monkeypatch.setattr(TX, "_endpoint", lambda: (_BASE, _KEY))
    yield
    TX.set_transport()
    usage.flush()


def _reply(text, **counts):
    return {"choices": [{"message": {"content": text}}], "usage": counts}


def _sound(monkeypatch, tmp_path, count=1, *, part=b"sound"):
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(TX, "duration", lambda *a: count * 2.0)
    monkeypatch.setattr(TX, "loudest", lambda *a: 0.0)

    def pieces(path, out, seconds, exe):
        got = [out / f"p{i:04d}.mp3" for i in range(count)]
        for p in got:
            p.write_bytes(part)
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
    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None, monotonic=time.monotonic))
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

    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None, monotonic=time.monotonic))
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
    with usage.bind(usage.start_task("board-chat", budget_usd=0.05)), pytest.raises(RuntimeError, match="What was read is in"):
        TX.write_transcript(path)
    assert dest.read_text(encoding="utf-8") == whole
    part = dest.with_name(dest.stem + ".incomplete" + dest.suffix).read_text(encoding="utf-8")
    assert part.startswith(TX.LIMIT_MARK) and part.count("Part words.") == 1


def test_a_part_never_replaces_another_file_of_that_name(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2)
    monkeypatch.setattr(TX, "WORKERS", 1)
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=60_000))
    own = path.with_name(path.stem + ".transcript.incomplete.md")
    own.write_text("My own notes.\n", encoding="utf-8")
    for n, words in ((2, "First words."), (2, "First words."), (3, "Other words.")):      # the same text needs no second file
        TX.set_transport(chat=lambda body, words=words: _reply(words, prompt_tokens=60_000))
        with usage.bind(usage.start_task("board-chat", budget_usd=0.05)):
            with pytest.raises(RuntimeError, match=rf"What was read is in .*\.transcript\.incomplete \({n}\)\.md"):
                TX.write_transcript(path)
    assert own.read_text(encoding="utf-8") == "My own notes.\n" and len(list(tmp_path.glob("*.incomplete*"))) == 3


@pytest.mark.parametrize("figures, counted", [
    ({"total_tokens": 60_000}, (60_000, 0)), ({"total_tokens": 60_000.0}, (60_000, 0)),
    ({"total_tokens": 60_000, "completion_tokens": 1000}, (59_000, 1000)),
    ({"total_tokens": 60_000, "prompt_tokens": 60_000, "completion_tokens": 0}, (60_000, 0))])
def test_a_total_counts_toward_the_limit(monkeypatch, tmp_path, figures, counted):
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setattr(TX, "WORKERS", 1)
    calls = []
    TX.set_transport(chat=lambda body: calls.append(body) or _reply("Part words.", **figures))
    with usage.bind(usage.start_task("board-chat", budget_usd=0.05)):
        assert "2 of 3 parts could not be transcribed" in TX.transcribe(path)
    assert len(calls) == 1 and [(r["in"], r["out"]) for r in _records()] == [counted]


def test_a_total_leaves_the_cached_part_at_its_price(monkeypatch):
    TX.set_transport(chat=lambda body: _reply("Words.", input_tokens=50, output_tokens=10, total_tokens=100,
                     input_tokens_details={"cached_tokens": 40}, output_tokens_details={"reasoning_tokens": 4}))
    TX._post_chat("test-chat", b"sound")
    assert [(r["in"], r["cached"], r["out"], r["reasoning"]) for r in _records()] == [(90, 40, 10, 4)]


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


def test_dictation_is_counted_for_its_chat_and_not_refused_after_a_turn_used_its_limit(monkeypatch, tmp_path):
    from meshpool_harness.ui import files_api, server

    _sound(monkeypatch, tmp_path)
    task = usage.start_task("room", budget_usd=0.05)
    usage.record("test-chat", {"prompt_tokens": 60_000}, task=task)
    spent = task.spent()
    TX.set_transport(chat=lambda body: _reply("Book the room."))
    handler = object.__new__(server.Handler)
    handler.path, handler.command = "/api/speech/transcribe", "POST"
    handler.headers = {"X-Meshpool-Token": server.TOKEN, "X-Meshpool-Chat": "room"}
    handler._host_ok = lambda: True
    handler._body = lambda: b"sound"
    handler._send = lambda status, body, *args: (status, body)
    previous = files_api.CHAT.set("")
    try:
        status, body = handler.do_POST()
    finally:
        files_api.CHAT.reset(previous)
    assert (status, body) == (200, {"text": "Book the room."})
    rec = _records()[-1]
    assert (rec["source"], rec["chat"], rec["task"], task.spent()) == ("audio", "room", "", spent)


@pytest.mark.parametrize("prices, counts", [
    ("input", {"prompt_tokens": 3000}),
    ("budget", {"completion_tokens": 3000}),
])
def test_parallel_parts_hold_room_at_the_budget_price(monkeypatch, tmp_path, prices, counts):
    path = _sound(monkeypatch, tmp_path, count=2, part=b"x" * 120_000)
    monkeypatch.setattr(TX, "WORKERS", 2)
    if prices == "input":
        monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":10,"out":1}}')
    else:
        monkeypatch.setenv("MH_PRICES", "{}")
        monkeypatch.setenv("MH_BUDGET_PRICES", "0,0,10")
    TX.set_transport(chat=lambda body: _reply("Part words.", **counts))
    task = usage.start_task("room", budget_usd=0.05)
    with usage.bind(task):
        text = TX.transcribe(path)
    assert (text.count("Part words."), task.spent()) == (1, 0.03)


def test_a_new_turn_does_not_move_later_parts_to_another_task(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2, part=b"x" * 120_000)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":1,"out":0.1}}')
    monkeypatch.setattr(TX, "WORKERS", 1)
    first = usage.start_task("room", budget_usd=0.005)
    later = []

    def chat(body):
        later.append(usage.start_task("room", budget_usd=0.005))
        return _reply("Part words.", prompt_tokens=3000)

    with usage.bind_chat("room"):
        TX.set_transport(chat=chat)
        text = TX.transcribe(path)
    assert (text.count("Part words."), [r["task"] for r in _records()], [t.spent() for t in later]) == (1, [first.id], [0])


def test_a_turn_started_during_recording_does_not_pick_up_its_parts(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2)
    monkeypatch.setattr(TX, "WORKERS", 1)

    def chat(body):
        usage.start_task("room")
        return _reply("Part words.", prompt_tokens=10)

    with usage.bind_chat("room"):
        TX.set_transport(chat=chat)
        assert TX.transcribe(path).count("Part words.") == 2
    assert [(r["chat"], r["task"]) for r in _records()] == [("room", "")] * 2


@pytest.mark.parametrize("model", ["gpt-4o-transcribe", "gpt-4o-mini-transcribe"])
def test_openai_speech_usage_counts_toward_the_limit(monkeypatch, tmp_path, model):
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setattr(TX, "_endpoint", lambda: ("https://api.openai.com/v1", _KEY))
    monkeypatch.setattr(TX, "route", lambda: ("stt", model))
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_BUDGET_PRICES", "0,0,10")
    formats = []

    def open_reply(req, timeout):
        sent = req.data.split(b'name="response_format"\r\n\r\n')[1].split(b"\r\n")[0]
        formats.append(sent)
        answer = {"text": "Part words.", "usage": {"input_tokens": 50, "output_tokens": 3000}}
        return BytesIO(json.dumps(answer).encode() if sent == b"json" else b"Part words.")

    monkeypatch.setattr(endpoint, "urlopen", open_reply)
    task = usage.start_task("room", budget_usd=0.05)
    with usage.bind(task):
        text = TX.transcribe(path)
    assert (formats, text.count("Part words."), task.spent()) == ([b"json"], 1, 0.03)


@pytest.mark.parametrize("answer", [b'{"text": "Part wor', b'"Part words."', b"[]", b'{"text": null}'])
def test_an_answer_that_is_not_the_json_asked_for_is_no_transcript(monkeypatch, answer):
    monkeypatch.setattr(TX, "_endpoint", lambda: ("https://api.openai.com/v1", _KEY))
    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None, monotonic=time.monotonic))
    monkeypatch.setattr(endpoint, "urlopen", lambda req, timeout: BytesIO(answer))
    with pytest.raises(RuntimeError):
        TX._post_stt("gpt-4o-transcribe", b"sound")


def test_requests_that_time_out_before_headers_are_counted(monkeypatch):
    attempts = iter([TimeoutError(), TimeoutError(), _reply("Part words.", completion_tokens=10)])

    def open_reply(req, timeout):
        reply = next(attempts)
        if isinstance(reply, Exception):
            raise reply
        return BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(TX, "time", SimpleNamespace(sleep=lambda _: None, monotonic=time.monotonic))
    monkeypatch.setattr(endpoint, "urlopen", open_reply)
    assert TX._post_chat("test-chat", b"sound") == "Part words."
    assert [(r.get("failed", False), r["out"]) for r in _records()] == [(True, 0), (True, 0), (False, 10)]


def test_the_file_tool_does_not_keep_a_long_incomplete_transcript(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as OM

    path = _sound(monkeypatch, tmp_path, count=46)
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setattr(OM, "_project", lambda: tmp_path)
    monkeypatch.setattr(OM, "_MEMO", {})
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    TX.set_transport(chat=lambda body: _reply("Part words. " * 640, prompt_tokens=1430))
    key = OM._memo_key("read_document", path)
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        out = OM._read_document_now(str(path))
    assert "cut at 200000 characters" in out[0] and "Part words." in out[0]
    OM._memo_put(key, out)
    assert OM._memo_get(key) is None
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        short = docread.extract(path, max_chars=25)
    assert short.startswith("The recording is incomplete because the spending limit is reached.")
    with usage.bind(usage.start_task("room", budget_usd=1.0)):
        complete = OM._read_document_now(str(path))
    OM._memo_put(key, complete)
    assert OM._memo_get(key).endswith(complete[0])


def test_a_part_that_can_fit_after_another_finishes_is_read(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=2)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":1,"out":10}}')
    monkeypatch.setattr(TX, "WORKERS", 2)
    refused = threading.Event()
    reserve = usage.reserve

    def hold(*args, **kwargs):
        try:
            return reserve(*args, **kwargs)
        except usage.BudgetExceeded:
            refused.set()
            raise

    def chat(body):
        assert refused.wait(5)
        return _reply("Part words.", completion_tokens=100)

    monkeypatch.setattr(usage, "reserve", hold)
    TX.set_transport(chat=chat)
    task = usage.start_task("room", budget_usd=0.05)
    with usage.bind(task):
        assert TX.transcribe(path).count("Part words.") == 2
    assert task.spent() == 0.002


@pytest.mark.parametrize("argv", [[], ["--print"]])
def test_the_command_reports_an_incomplete_transcript_as_a_failure(monkeypatch, tmp_path, capsys, argv):
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setattr(TX, "WORKERS", 1)
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=60_000))
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        assert TX.main([str(path), *argv]) == 1
    out = capsys.readouterr()
    assert "Saved the transcript" not in out.out
    assert "spending limit" in out.out + out.err
    assert not path.with_suffix(".transcript.md").exists()


def test_an_error_that_comes_with_figures_is_counted_with_them(monkeypatch):
    answer = json.dumps({"error": {"message": "Stopped"}, "usage": {"prompt_tokens": 45_000, "completion_tokens": 3}}).encode()
    monkeypatch.setattr(endpoint, "urlopen", lambda req, timeout: BytesIO(answer))
    with pytest.raises(RuntimeError, match="had no transcript"):
        TX._post_chat("test-chat", b"sound")
    record, = _records()
    assert (record["in"], record["out"]) == (45_000, 3) and record["cost"] > 0


@pytest.mark.parametrize("answer", [b"[]", b'{"choices":[]}', b'{"choices":[{"message":{"content":null,"refusal":"No."}}]}'])
def test_an_answer_without_a_transcript_or_figures_is_a_failed_call(monkeypatch, answer):
    monkeypatch.setattr(endpoint, "urlopen", lambda req, timeout: BytesIO(answer))
    with contextlib.suppress(RuntimeError):
        TX._post_chat("test-chat", b"sound")
    record, = _records()
    assert record["failed"] and record["in"] == 0


@pytest.mark.parametrize("figures, counted", [({"completion_tokens": 2000}, (2000, None)), ({"type": "duration", "seconds": 12.5}, (0, 12.5))])
def test_a_server_error_that_reports_figures_is_counted_with_them(monkeypatch, figures, counted):
    def fail(req, timeout):
        raise urllib.error.HTTPError(_BASE, 400, "", {}, BytesIO(json.dumps({"error": {"message": "x"}, "usage": figures}).encode()))

    monkeypatch.setattr(endpoint, "urlopen", fail)
    with pytest.raises(RuntimeError, match="did not transcribe"):
        TX._post_chat("test-chat", b"sound")
    record, = _records()
    assert (record["out"], record.get("seconds")) == counted and not record.get("failed")


def test_figures_that_are_no_numbers_give_no_amount(monkeypatch):
    TX.set_transport(chat=lambda body: _reply("Words.", prompt_tokens="unavailable", completion_tokens=None))
    assert TX._post_chat("test-chat", b"sound") == "Words."
    record, = _records()
    assert record["cost"] is None and record["price_src"] == "unknown"


def test_the_amount_is_on_disk_when_the_text_is_given(monkeypatch):
    """Another process of the app (the chat, for an Office read) counts it from then on."""
    TX.set_transport(chat=lambda body: _reply("Words.", prompt_tokens=40, completion_tokens=8))
    TX._post_chat("test-chat", b"sound")
    assert [(r["in"], r["out"]) for r in usage.read_records()] == [(40, 8)]


def test_a_file_that_cannot_be_read_does_not_lose_an_unfinished_text(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    first, real = tmp_path / "call.transcript.incomplete.md", TX.Path.read_bytes
    first.write_text("Not yours.", encoding="utf-8")

    def read(p, *a, **k):
        if p == first:
            raise PermissionError(13, "Permission denied")
        return real(p, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(TX.Path, "read_bytes", read)
        with pytest.raises(RuntimeError, match=r"incomplete \(2\)\.md"):
            TX.write_transcript(tmp_path / "call.mp3")
    assert first.read_text(encoding="utf-8") == "Not yours."


def test_a_folder_of_that_name_does_not_lose_an_unfinished_text(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    (tmp_path / "call.transcript.incomplete.md").mkdir()
    with pytest.raises(RuntimeError, match=r"incomplete \(2\)\.md"):
        TX.write_transcript(tmp_path / "call.mp3")
    assert "Mine." in (tmp_path / "call.transcript.incomplete (2).md").read_text(encoding="utf-8")


def test_two_unfinished_texts_saved_at_once_are_both_kept(monkeypatch, tmp_path):
    ready, words = threading.Barrier(2), threading.local()

    def read(path, language=""):
        ready.wait(timeout=5)
        return TX.LIMIT_MARK + "\n" + words.said

    def save(said, path):
        words.said = said
        with pytest.raises(RuntimeError, match="What was read is in"):
            TX.write_transcript(path)

    monkeypatch.setattr(TX, "transcribe", read)
    for i in range(40):
        runs = [threading.Thread(target=save, args=(said, tmp_path / f"{i}.mp3")) for said in ("One.", "Two.")]
        for run in runs:
            run.start()
        for run in runs:
            run.join(timeout=10)
        kept = sorted(p.read_text(encoding="utf-8").split("\n")[1] for p in tmp_path.glob(f"{i}.*incomplete*"))
        assert kept == ["One.", "Two."]


@pytest.mark.parametrize("post", [TX._post_chat, TX._post_stt])
def test_a_json_error_is_counted_as_a_failed_call(monkeypatch, post):
    answer = b'{"error":{"message":"Provider rejected this recording"}}'
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(answer))
    with pytest.raises(RuntimeError, match="no transcript"):
        post("test-chat", b"sound")
    assert [(r.get("failed", False), r["cost"]) for r in _records()] == [(True, None)]


def test_an_invalid_price_does_not_block_a_recording_without_a_limit(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 10**350, "out": 1}}))
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=10))
    with usage.bind(usage.start_task("room", budget_usd=0)):
        assert "Part words." in TX.transcribe(path)


@pytest.mark.parametrize("price", ['"cache_write":20', '"cache_write":1,"cache_write_1h":20'])
def test_a_part_holds_room_at_the_price_of_a_cache_write_when_that_is_dearer(monkeypatch, tmp_path, price):
    path = _sound(monkeypatch, tmp_path, count=2, part=b"x" * 120_000)
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":1,"out":1,%s}}' % price)
    held = {"cache_creation": {"ephemeral_1h_input_tokens": 1500}} if "1h" in price else {}
    TX.set_transport(chat=lambda body: _reply("Part words.", prompt_tokens=1500, **held,
                                              prompt_tokens_details={"cache_write_tokens": 1500}))
    task = usage.start_task("room", budget_usd=0.08)
    with usage.bind(task):
        text = TX.transcribe(path)
    assert text.count("Part words.") == 1 and task.spent() == pytest.approx(0.03)


class _Short(BytesIO):
    """An answer that ends before the length it was announced with."""

    def read(self, *a):
        raise http.client.IncompleteRead(super().read(), 5)


@pytest.mark.parametrize("whole", [True, False])
def test_a_whole_answer_with_a_wrong_length_is_used_and_not_asked_for_again(monkeypatch, whole):
    data, asked = json.dumps(_reply("Good words.", prompt_tokens=40, completion_tokens=8)).encode(), []

    def urlopen(*a, **k):
        asked.append(1)
        return _Short(data if whole else data[:-9]) if len(asked) == 1 else BytesIO(data)

    monkeypatch.setattr(endpoint, "urlopen", urlopen)
    monkeypatch.setattr(TX.time, "sleep", lambda s: None)
    assert TX._post_chat("test-chat", b"sound") == "Good words."
    assert len(asked) == (1 if whole else 2)
    assert [(r["in"], bool(r.get("failed"))) for r in _records()] == ([(40, False)] if whole else [(0, True), (40, False)])


def test_the_figures_of_an_error_with_a_wrong_length_are_counted(monkeypatch):
    def refuse(req, *a, **k):
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, _Short(b'{"error":{},"usage":{"prompt_tokens":40}}'))

    monkeypatch.setattr(endpoint, "urlopen", refuse)
    with pytest.raises(RuntimeError):
        TX._post_chat("test-chat", b"sound")
    assert [r["in"] for r in _records()] == [40]


def test_a_text_in_the_place_of_a_chat_answer_is_a_failed_call(monkeypatch):
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(b'"not a chat answer"'))
    with pytest.raises(RuntimeError, match="had no transcript"):
        TX._post_chat("test-chat", b"sound")
    assert TX._post_stt("test-stt", b"sound") == '"not a chat answer"'               # there a text is the answer
    assert [bool(r.get("failed")) for r in _records()] == [True, False]


def test_the_words_do_not_wait_long_for_a_usage_file_that_is_in_use(monkeypatch):
    free, real = threading.Event(), usage.fsio.file_lock

    @contextlib.contextmanager
    def busy(path, *a, **k):
        free.wait(timeout=60)
        with real(path, *a, **k):
            yield

    monkeypatch.setattr(usage.fsio, "file_lock", busy)
    TX.set_transport(chat=lambda body: _reply("Good words.", prompt_tokens=40))
    start = time.monotonic()
    try:
        assert TX._post_chat("test-chat", b"sound") == "Good words."
        assert time.monotonic() - start < 20
    finally:
        free.set()
    assert [r["in"] for r in _records()] == [40]


@pytest.mark.parametrize("stem, out", [("n" * 240, None), ("ت" * 120, None), ("a", "a." + "x" * 248)])
def test_an_unfinished_text_is_kept_when_its_name_would_be_too_long(monkeypatch, tmp_path, stem, out):
    said = ["One.", "Two."]
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\n" + said[0])
    for _ in range(2):
        with pytest.raises(RuntimeError, match="What was read is in"):
            TX.write_transcript(tmp_path / f"{stem}.mp3", tmp_path / out if out else None)
        said.pop(0)
    kept = list(tmp_path.glob("*incomplete*"))
    assert sorted(p.read_text(encoding="utf-8").split("\n")[1] for p in kept) == ["One.", "Two."]
    assert all(len(p.name.encode()) <= 255 for p in kept)


@pytest.mark.parametrize("place", ["figures inside the error", "figures beside it"])
def test_the_figures_inside_an_error_are_counted(monkeypatch, place):
    figures = {"usage": {"prompt_tokens": 45_000, "completion_tokens": 3}}
    answer = {"error": {"message": "Stopped", **figures}} if "inside" in place else {"error": {"message": "Stopped"}, **figures}

    def refuse(req, *a, **k):
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, BytesIO(json.dumps(answer).encode()))

    monkeypatch.setattr(endpoint, "urlopen", refuse)
    with pytest.raises(RuntimeError, match="did not transcribe"):
        TX._post_chat("test-chat", b"sound")
    record, = _records()
    assert (record["in"], record["out"]) == (45_000, 3) and not record.get("failed")


@pytest.mark.parametrize("details", ["prompt_tokens_details", "input_tokens_details"])
def test_a_total_alone_leaves_the_cached_part_at_its_price(monkeypatch, details):
    TX.set_transport(chat=lambda body: _reply("Words.", total_tokens=1000, **{details: {"cached_tokens": 900}}))
    TX._post_chat("test-chat", b"sound")
    assert [(r["in"], r["cached"], r["out"]) for r in _records()] == [(1000, 900, 0)]


def test_a_part_that_was_refused_does_not_keep_its_sound():
    class Sound:
        pass

    kept = []

    def one(item):
        sound = Sound()
        kept.append(weakref.ref(sound))
        raise TX.SpendingLimit()

    with cf.ThreadPoolExecutor(1) as ex:
        got = TX._each(ex, one, range(3), (False, ""))
    gc.collect()
    assert len(got) == 3 and all(isinstance(r, TX.SpendingLimit) for r in got)
    assert len(kept) == 6 and not [r for r in kept if r()]


@pytest.mark.parametrize("figures", [{"prompt_tokens": 60_000}, {"prompt_tokens": 40}])
def test_the_text_that_was_read_is_given_when_no_copy_can_be_saved(monkeypatch, tmp_path, figures):
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setattr(TX, "WORKERS", 1)
    TX.set_transport(chat=lambda body: _reply("Part words. " * 40, **figures))

    def full(*a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(TX, "saved_copy", full)
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        text = docread.extract(path, max_chars=400)
    assert "Part words." in text and "cut at 400 characters" in text and "could not be saved" in text
    assert text.startswith(TX.LIMIT_MARK) == (figures["prompt_tokens"] == 60_000)


def test_the_printed_text_is_out_before_the_command_ends(monkeypatch, tmp_path):
    """The end of the command can wait for a usage file that is in use."""
    out = []

    class Screen(StringIO):
        def flush(self):
            out.append(self.getvalue())

    monkeypatch.setattr(TX, "transcribe", lambda path, language="": "Good words.")
    monkeypatch.setattr("sys.stdout", Screen())
    assert TX.main([str(tmp_path / "call.mp3"), "--print"]) == 0
    assert out and "Good words." in out[-1]


def test_a_text_without_choices_is_no_chat_answer(monkeypatch):
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(b'{"text": "words"}'))
    with pytest.raises(RuntimeError, match="had no transcript"):
        TX._post_chat("test-chat", b"sound")
    assert TX._post_stt("test-stt", b"sound") == "words"
    assert [bool(r.get("failed")) for r in _records()] == [True, False]


def test_a_damaged_file_is_not_taken_for_the_same_text(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nCaf\ufffd.")
    damaged = (TX.LIMIT_MARK + "\nCaf").encode() + b"\xe9.\n"
    (tmp_path / "call.transcript.incomplete.md").write_bytes(damaged)
    with pytest.raises(RuntimeError, match=r"incomplete \(2\)\.md"):
        TX.write_transcript(tmp_path / "call.mp3")
    assert (tmp_path / "call.transcript.incomplete.md").read_bytes() == damaged


@pytest.mark.parametrize("beside", [{}, {"prompt_tokens": 0}, {"total_tokens": None}])
def test_empty_figures_do_not_hide_those_inside_an_error(monkeypatch, tmp_path, beside):
    """Otherwise the next part is sent although the limit is used up."""
    path, sent = _sound(monkeypatch, tmp_path, count=3), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    answer = json.dumps({"usage": beside, "error": {"message": "x", "usage": {"input_tokens": 60_000}}}).encode()

    def refuse(req, *a, **k):
        sent.append(req)
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, BytesIO(answer))

    monkeypatch.setattr(endpoint, "urlopen", refuse)
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    with usage.bind(usage.start_task("room", budget_usd=0.05)), pytest.raises(RuntimeError):
        TX.transcribe(path)
    assert len(sent) == 1 and [r["in"] for r in _records()] == [60_000]


def test_a_transcript_whose_copy_could_not_be_saved_is_read_again(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as OM

    path = _sound(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setattr(OM, "_MEMO", {})
    TX.set_transport(chat=lambda body: _reply("Part words. " * 40, prompt_tokens=40))

    def full(*a):
        raise PermissionError(13, "Permission denied")

    with monkeypatch.context() as m:
        m.setattr(TX, "saved_copy", full)
        first = docread.extract(path, max_chars=400)
    key = OM._memo_key("read_document", path)
    OM._memo_put(key, (first, False))
    assert "could not be saved" in first and OM._memo_get(key) is None
    assert "is saved at" in docread.extract(path, max_chars=400)


@pytest.mark.parametrize("answer, text, failed", [
    (b"2026", "2026", False), (b'"Good words."', '"Good words."', False), (b"null", "null", False), (b'{"text": false}', None, True)])
def test_a_speech_answer_is_listed_as_what_it_was_given_as(monkeypatch, answer, text, failed):
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(answer))
    with pytest.raises(RuntimeError, match="no transcript") if failed else contextlib.nullcontext():
        assert TX._post_stt("test-stt", b"sound") == text
    assert [bool(r.get("failed")) for r in _records()] == [failed]


def test_a_length_beside_an_error_does_not_hide_the_tokens_inside_it(monkeypatch, tmp_path):
    path, sent = _sound(monkeypatch, tmp_path, count=3), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    answer = json.dumps({"usage": {"seconds": 300}, "error": {"message": "x", "usage": {"input_tokens": 60_000}}}).encode()

    def refuse(req, *a, **k):
        sent.append(req)
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, BytesIO(answer))

    monkeypatch.setattr(endpoint, "urlopen", refuse)
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    with usage.bind(usage.start_task("room", budget_usd=0.05)), pytest.raises(RuntimeError):
        TX.transcribe(path)
    assert len(sent) == 1 and [(r["in"], r["seconds"]) for r in _records()] == [(60_000, 300)]


def test_a_usage_file_that_is_in_use_holds_a_recording_back_once(monkeypatch, tmp_path):
    free, waits, real = threading.Event(), [], usage.fsio.file_lock

    @contextlib.contextmanager
    def busy(path, *a, **k):
        free.wait(timeout=60)
        with real(path, *a, **k):
            yield

    class Saving(threading.Thread):
        def join(self, timeout=None):
            if timeout == 5:
                waits.append(timeout)
                timeout = 0.05
            super().join(timeout)

    path = _sound(monkeypatch, tmp_path, count=6)
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setattr(usage.fsio, "file_lock", busy)
    monkeypatch.setattr(TX, "threading", SimpleNamespace(Thread=Saving))
    TX.set_transport(chat=lambda body: _reply("Good words.", prompt_tokens=40))
    try:
        assert TX.transcribe(path).count("Good words.") == 6
        assert waits == [5]
    finally:
        free.set()
    assert [r["in"] for r in _records()] == [40] * 6


def test_a_refusal_in_the_place_of_the_words_is_a_failed_call(monkeypatch):
    said = [[{"type": "refusal", "refusal": "No."}], [{"type": "text", "text": "Good"}, {"type": "text", "text": "words."}]]
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(json.dumps({"choices": [{"message": {"content": said.pop(0)}}]}).encode()))
    assert [TX._post_chat("test-chat", b"sound") for _ in range(2)] == ["", "Good words."]
    assert [bool(r.get("failed")) for r in _records()] == [True, False]


def test_an_unfinished_text_with_other_line_ends_is_saved_once(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nOne.\r\nTwo.")
    for _ in range(2):
        with pytest.raises(RuntimeError, match=r"transcript\.incomplete\.md"):
            TX.write_transcript(tmp_path / "call.mp3")
    assert len(list(tmp_path.glob("*incomplete*"))) == 1


@pytest.mark.parametrize("beside, inside", [
    ({"completion_tokens": 100}, {"input_tokens": 60_000}), ({"output_tokens": 100}, {"prompt_tokens": 60_000})])
def test_figures_of_two_kinds_are_counted_together(monkeypatch, beside, inside):
    answer = json.dumps({"usage": beside, "error": {"message": "x", "usage": inside}}).encode()

    def refuse(req, *a, **k):
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, BytesIO(answer))

    monkeypatch.setattr(endpoint, "urlopen", refuse)
    with pytest.raises(RuntimeError):
        TX._post_chat("test-chat", b"sound")
    assert [(r["in"], r["out"]) for r in _records()] == [(60_000, 100)]


@pytest.mark.parametrize("argv", [[], ["--print"]])
def test_the_command_alone_keeps_to_the_limit_of_the_settings(monkeypatch, tmp_path, argv):
    """Outside a chat the command is a task of its own, as a run of the engine is."""
    path, sent = _sound(monkeypatch, tmp_path, count=5), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_BUDGET_USD", "0.05")
    TX.set_transport(chat=lambda body: sent.append(1) or _reply("Part words.", prompt_tokens=60_000))
    assert TX.main([str(path), *argv]) == 1
    assert len(sent) == 1


def test_the_body_of_a_refusal_that_does_not_end_is_not_waited_for(monkeypatch):
    class Drip:
        def read1(self, n=-1):
            time.sleep(0.02)
            return b" "

        def read(self, *a):
            time.sleep(8)
            return b""

        def close(self):
            pass

    def refuse(req, *a, **k):
        raise urllib.error.HTTPError(req.full_url, 400, "", {}, Drip())

    monkeypatch.setattr(TX, "REFUSAL_SECONDS", 0.2, raising=False)
    monkeypatch.setattr(endpoint, "urlopen", refuse)
    began = time.monotonic()
    with pytest.raises(RuntimeError):
        TX._post_chat("test-chat", b"sound")
    assert time.monotonic() - began < 4 and [r["failed"] for r in _records()] == [True]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_pipe_of_that_name_does_not_hold_an_unfinished_text(monkeypatch, tmp_path):
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    os.mkfifo(tmp_path / "call.transcript.incomplete.md")
    said = []

    def save():
        try:
            TX.write_transcript(tmp_path / "call.mp3")
        except RuntimeError as e:
            said.append(str(e))

    t = threading.Thread(target=save, daemon=True)
    t.start()
    t.join(5)
    assert said and "incomplete (2).md" in said[0]


def test_an_answer_of_refusal_blocks_alone_is_a_failed_call(monkeypatch):
    blocks = [{"type": "refusal", "refusal": "No."}, {"type": "refusal", "refusal": "Sorry."}]
    answer = json.dumps({"choices": [{"message": {"content": blocks}}]}).encode()
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: BytesIO(answer))
    assert TX._post_chat("test-chat", b"sound") == ""
    assert [bool(r.get("failed")) for r in _records()] == [True]


def _second_part_fails(monkeypatch, tmp_path):
    """A recording of three parts whose second the service refuses until `well` is set."""
    path, state = _sound(monkeypatch, tmp_path, count=3), {"calls": 0, "well": False}
    monkeypatch.setattr(TX, "WORKERS", 1)

    def chat(body):
        state["calls"] += 1
        if state["calls"] == 2 and not state["well"]:
            raise RuntimeError("the model service did not transcribe the audio (HTTPError 400)")
        return _reply("Part words.", prompt_tokens=10)

    TX.set_transport(chat=chat)
    return path, state


def test_a_text_with_a_failed_part_never_replaces_a_whole_one(monkeypatch, tmp_path):
    path, state = _second_part_fails(monkeypatch, tmp_path)
    dest = path.with_name("call.transcript.md")
    dest.write_text("The whole text from before.\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match=r"Some parts could not be transcribed.*call\.transcript\.incomplete\.md"):
        TX.write_transcript(path)
    assert dest.read_text(encoding="utf-8") == "The whole text from before.\n"
    part = path.with_name("call.transcript.incomplete.md").read_text(encoding="utf-8")
    assert part.startswith(TX.ERROR_MARK + "\n") and part.count("Part words.") == 2 and "spending limit" not in part


def test_a_read_with_a_failed_part_is_tried_again(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as OM
    path, state = _second_part_fails(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setattr(OM, "_MEMO", {})
    key = OM._memo_key("read_document", path)
    out = OM._read_document_now(str(path))
    assert "1 of 3 parts could not be transcribed" in out[0]
    OM._memo_put(key, out)
    assert key is not None and OM._memo_get(key) is None
    state["well"] = True
    assert docread.extract(path).count("Part words.") == 3


@pytest.mark.parametrize("argv", [[], ["--print"]])
def test_the_command_reports_a_failed_part_as_a_failure(monkeypatch, tmp_path, capsys, argv):
    path, _ = _second_part_fails(monkeypatch, tmp_path)
    assert TX.main([str(path), *argv]) == 1
    out = capsys.readouterr()
    assert "Saved the transcript" not in out.out and "spending limit" not in out.out + out.err


def _cut(text, reason="length"):
    return {"choices": [{"message": {"content": text}, "finish_reason": reason}], "usage": {"prompt_tokens": 10}}


def _second_part_is_cut(monkeypatch, tmp_path, answer):
    """A recording of three parts; the answer for the second ends at the longest one the model gives."""
    path, calls = _sound(monkeypatch, tmp_path, count=3), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    TX.set_transport(chat=lambda body: calls.append(1) or (answer if len(calls) == 2 else _reply("Part words.", prompt_tokens=10)))
    return path


@pytest.mark.parametrize("reason", ["length", "max_tokens", "MAX_TOKENS"])
def test_a_part_that_was_cut_off_does_not_count_as_read(monkeypatch, tmp_path, reason):
    path = _second_part_is_cut(monkeypatch, tmp_path, _cut("The rent is", reason))
    dest = path.with_name("call.transcript.md")
    dest.write_text("The whole text from before.\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match=r"call\.transcript\.incomplete\.md"):
        TX.write_transcript(path)
    assert dest.read_text(encoding="utf-8") == "The whole text from before.\n"
    part = path.with_name("call.transcript.incomplete.md").read_text(encoding="utf-8")
    assert part.startswith(TX.ERROR_MARK + "\n") and part.count("Part words.") == 2
    assert "[05:00] The rent is [the rest of this part is missing]" in part
    assert "The end of 1 of 3 parts is missing" in part and "parts could not be transcribed (" not in part


def test_a_short_recording_that_was_cut_off_gives_the_words_it_has(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path)
    TX.set_transport(chat=lambda body: _cut(f"The key is {_KEY} and"))
    text = TX.transcribe(path)
    assert isinstance(text, TX.PartialTranscript) and text.startswith(TX.ERROR_MARK)
    assert "The key is *** and [the rest of this part is missing]" in text


def test_a_cut_off_answer_without_words_is_a_part_that_was_not_read(monkeypatch, tmp_path):
    path = _second_part_is_cut(monkeypatch, tmp_path, _cut(None))
    text = TX.transcribe(path)
    assert isinstance(text, TX.PartialTranscript)
    assert "1 of 3 parts could not be transcribed" in text and "[05:00] [this part could not be transcribed]" in text


def test_half_of_what_a_person_said_is_not_put_in_the_message_box(monkeypatch, tmp_path):
    _sound(monkeypatch, tmp_path)
    TX.set_transport(chat=lambda body: _cut("Send the offer to"))
    with pytest.raises(RuntimeError, match="longest answer"):
        TX.words(b"sound")


def test_a_request_without_figures_counts_as_what_was_held_for_it(monkeypatch, tmp_path):
    path = _sound(monkeypatch, tmp_path, count=3, part=b"x" * 120_000)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":10,"out":1}}')
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": "Part words."}}]})
    task = usage.start_task("room", budget_usd=0.05)
    with usage.bind(task):
        text = TX.transcribe(path)
    record, = _records()
    assert text.count("Part words.") == 1 and text.startswith(TX.LIMIT_MARK)
    assert 0.03 < record["budget_cost"] == task.spent() <= 0.05          # 3,000 tokens of sound, the instruction and the longest answer
    assert record["cost"] is None and record["price_src"] == "unknown"   # the list still makes up no amount


def test_a_folder_of_that_name_on_windows_does_not_lose_an_unfinished_text(monkeypatch, tmp_path):
    """Windows says "Permission denied" for a name that a folder has, other systems say that it exists."""
    def open_windows(path, mode="r", **more):
        if os.path.isdir(path):
            raise PermissionError(13, "Permission denied", str(path))
        return open(path, mode, **more)

    monkeypatch.setattr(TX, "open", open_windows, raising=False)
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    (tmp_path / "call.transcript.incomplete.md").mkdir()
    with pytest.raises(RuntimeError, match=r"incomplete \(2\)\.md"):
        TX.write_transcript(tmp_path / "call.mp3")
    assert "Mine." in (tmp_path / "call.transcript.incomplete (2).md").read_text(encoding="utf-8")


def test_a_place_that_takes_no_file_is_told_and_not_tried_for_ever(monkeypatch, tmp_path):
    tried = []

    def refused(path, *a, **k):
        tried.append(path)
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(TX, "open", refused, raising=False)
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    with pytest.raises(PermissionError):
        TX.write_transcript(tmp_path / "call.mp3")
    assert len(tried) == 1


def test_a_full_disk_is_told_and_not_taken_for_a_name_in_use(monkeypatch, tmp_path):
    made = []

    class Full:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, data):
            raise OSError(28, "No space left on device")

    def no_room(path, *a, **k):
        made.append(path)
        assert len(made) < 5, "one name after the other"
        open(path, *a, **k).close()
        return Full()

    monkeypatch.setattr(TX, "open", no_room, raising=False)
    monkeypatch.setattr(TX, "transcribe", lambda path, language="": TX.LIMIT_MARK + "\nMine.")
    with pytest.raises(OSError, match="No space left"):
        TX.write_transcript(tmp_path / "call.mp3")
    assert len(made) == 1


def test_a_refusal_that_names_no_seconds_adds_nothing_to_the_limit(monkeypatch, tmp_path):
    path, calls = _sound(monkeypatch, tmp_path, count=2, part=b"x" * 120_000), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":10,"out":1}}')

    def answer(req, *a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 400, "", {}, BytesIO(b'{"error":{"message":"no"},"duration":0}'))
        return BytesIO(json.dumps(_reply("Part words.", prompt_tokens=10)).encode())
    monkeypatch.setattr(endpoint, "urlopen", answer)
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        text = TX.transcribe(path)
    assert len(calls) == 2 and "Part words." in text and text.startswith(TX.ERROR_MARK)


def test_a_longest_answer_without_words_or_figures_counts_as_what_was_held(monkeypatch, tmp_path):
    """The model thought until the end of its answer: that was paid for, and the service gives no figures."""
    path, calls = _sound(monkeypatch, tmp_path, count=2, part=b"x" * 120_000), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_PRICES", '{"test-chat":{"in":10,"out":1}}')
    answer = json.dumps({"choices": [{"message": {"content": None}, "finish_reason": "length"}]}).encode()
    monkeypatch.setattr(endpoint, "urlopen", lambda *a, **k: calls.append(1) or BytesIO(answer))
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    with usage.bind(usage.start_task("room", budget_usd=0.05)), contextlib.suppress(RuntimeError):
        TX.transcribe(path)
    assert len(calls) == 1


def test_a_recording_that_was_cut_off_is_not_paid_for_again(monkeypatch, tmp_path):
    """It is given as the unfinished text it is: never in the place of a finished one."""
    path, calls = _sound(monkeypatch, tmp_path, count=2), []
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_DOC_CACHE", "1")

    def answer(*a, **k):
        calls.append(1)
        return BytesIO(json.dumps(_cut("The rent is") if len(calls) == 2 else _reply("Part words.", prompt_tokens=10)).encode())
    monkeypatch.setattr(endpoint, "urlopen", answer)
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    first, again = TX.transcribe(path), TX.transcribe(path)
    assert len(calls) == 2 and first == again and isinstance(again, TX.PartialTranscript)
    dest = path.with_name("call.transcript.md")
    dest.write_text("The whole text from before.\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="incomplete"):
        TX.write_transcript(path)
    assert dest.read_text(encoding="utf-8") == "The whole text from before.\n" and len(calls) == 2
