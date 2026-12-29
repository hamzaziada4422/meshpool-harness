"""A recording counts for the chat it was read in, and is refused only when the spending limit is really reached."""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness import transcribe as TX
from meshpool_harness.core import usage


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    for k in ("MH_TRANSCRIBE_MODEL", "MH_BUDGET_USD", "MH_PRICES", "MH_USAGE_TASK", "MH_CHAT_ID",
              "MESHPOOL_BASE_URL", "MESHPOOL_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    usage._CFG.update(key=None, val={}, at=0.0)
    usage.flush()
    with usage._RES_LOCK:
        usage._RES.clear()
    TX._MODELS.clear()
    yield
    TX.set_transport()
    usage.flush()
    with usage._RES_LOCK:
        usage._RES.clear()


def _stub_sound(monkeypatch, count: int = 1):
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(TX, "duration", lambda p, exe=None: float(count * 2))
    monkeypatch.setattr(TX, "has_audio", lambda p, exe=None: True)
    monkeypatch.setattr(TX, "loudest", lambda p, exe: 0.0)

    def fake_pieces(path, out, seconds, exe=None):
        got = [Path(out) / f"p{i:04d}.mp3" for i in range(count)]
        for p in got:
            p.write_bytes(b"\0" * 2048)
        return got

    monkeypatch.setattr(TX, "pieces", fake_pieces)


def _file(tmp_path, name: str = "call.mp3") -> Path:
    p = tmp_path / name
    p.write_bytes(b"\0" * 2048)
    return p


def _recs() -> list[dict]:
    usage.flush()
    return list(usage.read_records())


def _start_server(handler_cls):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


def test_speech_http_route_gets_usage_from_standard_server(monkeypatch, tmp_path):
    """A standard /audio/transcriptions server honors response_format: asking for 'text' drops JSON usage."""
    _stub_sound(monkeypatch)
    seen_formats: list[str] = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            fmt = "json"
            if b'name="response_format"\r\n\r\ntext' in raw:
                fmt = "text"
            seen_formats.append(fmt)
            if fmt == "text":
                body = b"Hello board.\n"
                ctype = "text/plain"
            else:
                body = json.dumps({
                    "text": "Hello board.",
                    "usage": {"type": "tokens", "input_tokens": 120, "output_tokens": 25},
                }).encode()
                ctype = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv, base = _start_server(H)
    try:
        monkeypatch.setenv("MH_TRANSCRIBE_MODEL", "audio-transcribe")
        monkeypatch.setattr(TX, "_endpoint", lambda: (base, "sk-test"))
        out = TX.transcribe(_file(tmp_path, "board.wav"))
    finally:
        srv.shutdown()
        srv.server_close()

    assert "Hello board." in out
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    assert (recs[0]["in"], recs[0]["out"]) == (120, 25), (
        f"server saw response_format={seen_formats}, ledger got in={recs[0]['in']} out={recs[0]['out']}"
    )


def test_bind_chat_does_not_inherit_env_chats_spending_limit(monkeypatch, tmp_path):
    """Worker threads drop usage.bind_chat(), falling back to MH_CHAT_ID and another chat's spending limit."""
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_CHAT_ID", "chat-b")
    task_b = usage.start_task("chat-b", budget_usd=0.0001)
    usage.record("expensive-model", {"input_tokens": 0, "output_tokens": 3000}, task=task_b)

    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": "Hello from chat A."}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 6},
    })
    with usage.bind_chat("chat-a"):
        text = TX.transcribe(_file(tmp_path))

    assert "Hello from chat A." in text
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1 and recs[0]["chat"] == "chat-a" and recs[0]["task"] == ""


def test_bind_chat_keeps_chat_id_on_audio_record(monkeypatch, tmp_path):
    """Calling transcribe() inside usage.bind_chat() must keep the chat id on the ledger record."""
    _stub_sound(monkeypatch)
    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": "Agenda item one."}}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 5},
    })
    with usage.bind_chat("chat-alpha"):
        TX.transcribe(_file(tmp_path))

    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    assert recs[0]["chat"] == "chat-alpha"


def test_multi_part_recording_under_budget_is_not_cut_short_by_parallel_reservations(monkeypatch, tmp_path):
    """With $0.00 spent of a $0.50 limit, a 4-part recording must not drop parts 3 and 4."""
    _stub_sound(monkeypatch, count=4)
    entered = threading.Event()
    release = threading.Event()
    active = [0]
    lock = threading.Lock()

    def chat(body):
        with lock:
            active[0] += 1
            if active[0] >= 2:
                entered.set()
        release.wait(0.3)
        return {
            "choices": [{"message": {"content": "Part words."}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 12},
        }

    TX.set_transport(chat=chat)
    task = usage.start_task("c-multi", budget_usd=0.50)

    def unblocker():
        entered.wait(0.25)
        time.sleep(0.05)
        release.set()

    threading.Thread(target=unblocker, daemon=True).start()
    with usage.bind(task, "chat"):
        text = TX.transcribe(_file(tmp_path, "meeting.mp3"))

    assert "could not be transcribed" not in text
    assert text.count("Part words.") == 4


def test_speech_route_under_budget_is_not_refused_with_nothing_spent(monkeypatch, tmp_path):
    """A 2-second speech-route read on a $0.15 limit with $0.00 spent must not be refused as over limit."""
    _stub_sound(monkeypatch)
    called = []
    TX.set_transport(stt=lambda model, mp3, language: called.append(model) or {
        "text": "Short note.",
        "usage": {"seconds": 2},
    })
    task = usage.start_task("c-stt", budget_usd=0.15)
    with usage.bind(task, "chat"):
        text = TX.transcribe(_file(tmp_path, "note.wav"))

    assert called == ["test-stt"]
    assert "Short note." in text


def test_unpriced_reply_does_not_attach_peak_hour_or_saved_fields(monkeypatch, tmp_path):
    """A reply with no usage is unpriced: it must not claim peak-hour pricing or dollar savings."""
    _stub_sound(monkeypatch)
    peak_model = next(k for k, v in usage._table().items() if isinstance(v.get("peak"), dict))
    monkeypatch.setattr(TX, "route", lambda: ("chat", peak_model))
    monkeypatch.setattr(TX, "_endpoint", lambda: ("https://api.example.com/v1", "sk-test"))
    # Tuesday 02:00 UTC falls inside the table's peak window (01:00-04:00 UTC, Mon-Fri).
    monkeypatch.setattr(usage.time, "time", lambda: 1798509600.0)
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": "No usage here."}}]})

    TX.transcribe(_file(tmp_path))
    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 1
    assert recs[0]["cost"] is None
    summary = usage.summarize(recs)
    assert summary["peak_calls"] == 0, f"unpriced call got peak_hour={recs[0].get('peak_hour')}"


def test_interrupted_call_does_not_leak_budget_reservation(monkeypatch, tmp_path):
    """An interrupted call (KeyboardInterrupt) must release its reservation so the next call can run."""
    _stub_sound(monkeypatch)
    task = usage.start_task("c-int", budget_usd=0.25)

    def interrupt(body):
        raise KeyboardInterrupt()

    TX.set_transport(chat=interrupt)
    with usage.bind(task, "chat"):
        with pytest.raises(KeyboardInterrupt):
            TX.transcribe(_file(tmp_path))

    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": "Recovered."}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 4},
    })
    with usage.bind(task, "chat"):
        text = TX.transcribe(_file(tmp_path))

    assert "Recovered." in text


def test_words_respects_bound_task_limit_and_records_under_task(monkeypatch):
    """Message-box words() records under the bound task and stops before calling when over limit."""
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 2.0}}))
    usage._CFG.update(key=None, val={}, at=0.0)
    task = usage.start_task("c-words", budget_usd=0.05)

    called = []
    TX.set_transport(chat=lambda body: called.append(body) or {
        "choices": [{"message": {"content": "Send the report."}}],
        "usage": {"prompt_tokens": 25, "completion_tokens": 5},
    })
    with usage.bind(task, "chat"):
        assert TX.words(b"\0" * 2048) == "Send the report."
    recs = [r for r in task.records() if r.get("source") == "audio"]
    assert len(recs) == 1 and recs[0]["task"] == task.id

    usage.record("test-chat", {"prompt_tokens": 60_000, "completion_tokens": 0}, task=task)
    called.clear()
    with usage.bind(task, "chat"):
        with pytest.raises(RuntimeError, match="spending limit is reached") as ei:
            TX.words(b"\0" * 2048)
    assert "recording was not read" in str(ei.value)
    assert called == []


def test_local_transcription_still_runs_when_spending_limit_is_reached(monkeypatch, tmp_path):
    """On-device transcription records nothing and is not blocked by an exhausted spending limit."""
    _stub_sound(monkeypatch)
    monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
    monkeypatch.setattr(TX, "_local", lambda p, language="": "Local words.")
    task = usage.start_task("c-local", budget_usd=0.0001)
    usage.record("test-chat", {"prompt_tokens": 10_000, "completion_tokens": 1000}, task=task)

    with usage.bind(task, "chat"):
        assert "Local words." in TX.transcribe(_file(tmp_path))
        assert TX.words(b"\0" * 2048) == "Local words."
    assert [r for r in _recs() if r.get("source") == "audio"] == []


def test_arabic_transcript_top_level_duration_and_non_dict_usage(monkeypatch, tmp_path):
    """Arabic text/filename, old top-level duration shape, and non-dict usage record cleanly."""
    _stub_sound(monkeypatch)
    arabic = "أرسل ملف مجلس الإدارة قبل الساعة 5"
    TX.set_transport(stt=lambda model, mp3, language: {
        "text": arabic,
        "duration": 9.5,
        "usage": None,
    })
    p = _file(tmp_path, "اجتماع.wav")
    out = TX.transcribe(p, language="ar")
    assert arabic in out

    TX.set_transport(chat=lambda body: {
        "choices": [{"message": {"content": arabic}}],
        "usage": "not-a-dict",
    })
    TX.transcribe(p, language="ar")

    recs = [r for r in _recs() if r.get("source") == "audio"]
    assert len(recs) == 2
    assert recs[0].get("seconds") == 9.5 and recs[0]["cost"] is None
    assert recs[1]["cost"] is None and recs[1]["est"] is False


def test_second_call_after_first_crosses_limit_is_refused(monkeypatch, tmp_path):
    """A first audio read whose own reported cost passes the limit blocks the second read."""
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_PRICES", json.dumps({"test-chat": {"in": 1.0, "out": 2.0}}))
    usage._CFG.update(key=None, val={}, at=0.0)
    task = usage.start_task("c-seq", budget_usd=0.05)

    called = []
    TX.set_transport(chat=lambda body: called.append(1) or {
        "choices": [{"message": {"content": "First clip."}}],
        "usage": {"prompt_tokens": 30_000, "completion_tokens": 15_000},
    })
    with usage.bind(task, "chat"):
        assert "First clip." in TX.transcribe(_file(tmp_path, "one.mp3"))
        with pytest.raises(RuntimeError, match="spending limit is reached"):
            TX.transcribe(_file(tmp_path, "two.mp3"))
    assert len(called) == 1
    assert task.spent() == pytest.approx(0.06)


def test_cached_second_read_records_once_and_read_only_usage_dir_keeps_transcript(monkeypatch, tmp_path):
    """Same file twice with disk cache records one call; a read-only usage folder never drops the transcript."""
    _stub_sound(monkeypatch)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    hits = [0]

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            hits[0] += 1
            body = json.dumps({
                "choices": [{"message": {"content": "Cached talk."}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 3},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv, base = _start_server(H)
    usage_dir = tmp_path / "home" / "usage"
    try:
        monkeypatch.setenv("MH_TRANSCRIBE_MODEL", "audio-chat-model")
        monkeypatch.setattr(TX, "_endpoint", lambda: (base, "sk-test"))
        p = _file(tmp_path, "same.mp3")
        assert "Cached talk." in TX.transcribe(p)
        assert "Cached talk." in TX.transcribe(p)
        assert hits[0] == 1
        recs = [r for r in _recs() if r.get("source") == "audio"]
        assert len(recs) == 1 and recs[0]["in"] == 15

        # Read-only usage folder: transcription still succeeds on a new file.
        usage_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(usage_dir, 0o555)
        p2 = _file(tmp_path, "other.mp3")
        assert "Cached talk." in TX.transcribe(p2)
    finally:
        if usage_dir.exists():
            os.chmod(usage_dir, 0o755)
        srv.shutdown()
        srv.server_close()
