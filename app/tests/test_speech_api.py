"""Talking to meshpool, the server's half (swarm item G2). The page's half is test_speech_ui.py.

The design these tests hold to:

GET  /api/speech                           {"ok": true}, or {"ok": false, "reason": "no_model" | "no_ffmpeg" |
                                           "no_answer" | "bad_key"}. The page says
                                           T("speech." + reason).
POST /api/speech/transcribe?language=ar    the recording as it is in the body; `language` is optional. Answers {"text": words}:
                                           the words alone, "" when nothing was said. A failure is a 4xx or 5xx answer with
                                           "error" in it, never words that were not spoken.

The sound goes through transcribe.py (its ffmpeg, its choice of model). transcribe() itself is made for files: it answers a
document with a heading, the length and [00:00], and keeps it on disk. Neither belongs in a message box."""
from __future__ import annotations

import json
import plistlib
import shutil
import subprocess
import tempfile
import urllib.error
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pytest

from meshpool_harness import transcribe as TX

ROOT = Path(__file__).resolve().parents[2]
STRINGS = ROOT / "app" / "meshpool_harness" / "ui" / "strings"
ARABIC = "أرسل ملف مجلس الإدارة إلى عمر قبل الساعة 5"
KEYS = ("talk", "stop", "hold", "working", "read", "read_stop", "no_model", "no_ffmpeg", "no_mic", "denied", "failed",
        "nothing_heard", "no_voice", "hold_on", "listening", "where", "kept", "open", "only_code", "mic_busy",
        "no_answer", "bad_key")
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    for name in ("MH_DOC_CACHE", "MH_TRANSCRIBE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    TX._MODELS.clear()
    yield
    TX.set_transport()


def _call(method: str, path: str, body: bytes = b""):
    from meshpool_harness.ui import routes_extra as RX
    return RX.handle(method, urlparse(path), body)[:2]


def _clip(tmp_path, kind: str = "webm") -> bytes:
    """Two seconds of sound as a window records it: WebM with Opus (Windows, Linux), MP4 with AAC (the Mac's WebKit)."""
    out = tmp_path / ("clip." + kind)
    codec = ["-c:a", "libopus"] if kind == "webm" else ["-c:a", "aac"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", *codec, str(out)],
                   check=True)
    return out.read_bytes()


def test_the_app_says_whether_speech_can_be_used_here(monkeypatch):
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(TX, "route", lambda: ("stt", "whisper-1"))
    assert _call("GET", "/api/speech") == (200, {"ok": True})
    monkeypatch.setattr(TX, "route", lambda: ("", ""))
    st, d = _call("GET", "/api/speech")
    assert st == 200 and d["ok"] is False and d["reason"] == "no_model", d
    monkeypatch.setattr(TX, "ffmpeg", lambda: None)
    st, d = _call("GET", "/api/speech")
    assert st == 200 and d["ok"] is False and d["reason"] == "no_ffmpeg", d


@pytest.fixture
def service(monkeypatch):
    """A model service at an address of its own. service["says"]: the body of its model list, or what asking for it raises."""
    from meshpool_harness.core import endpoint as EP
    sv = {"says": {"data": [{"id": "whisper-1"}]}, "key": "sk-1", "asked": 0, "base": "https://api.example.com/v1"}

    def urlopen(req, timeout=0, **k):
        sv["asked"] += 1
        if isinstance(sv["says"], Exception):
            raise sv["says"]
        return BytesIO(json.dumps(sv["says"]).encode() if not isinstance(sv["says"], bytes) else sv["says"])
    monkeypatch.setattr(EP, "urlopen", urlopen)
    monkeypatch.setattr(TX, "_endpoint", lambda: (sv["base"], sv["key"]))
    monkeypatch.setattr(TX, "_local_ok", lambda: False)
    monkeypatch.setattr(TX, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    return sv


def _http(code: int):
    return urllib.error.HTTPError("https://api.example.com/v1/models", code, "x", {}, None)


@pytest.mark.parametrize("fault, reason", [(_http(503), "no_answer"), (_http(429), "no_answer"), (_http(500), "no_answer"),
                                           (urllib.error.URLError("offline"), "no_answer"), (TimeoutError(), "no_answer"),
                                           (b"<html>Sign in to the hotel's Wi-Fi</html>", "no_answer"),
                                           ({"error": {"message": "overloaded"}}, "no_answer"),
                                           (_http(401), "bad_key"), (_http(403), "bad_key")])
def test_a_list_that_could_not_be_read_is_not_a_service_without_speech(service, fault, reason):
    """One failure used to be kept for ten minutes as "this service has no speech model"."""
    good, service["says"] = service["says"], fault
    assert _call("GET", "/api/speech") == (200, {"ok": False, "reason": reason})
    assert not TX.usable()[0] and "lists no model" not in TX.usable()[1]
    service["says"] = good
    assert _call("GET", "/api/speech") == (200, {"ok": True}), "the failure was kept"


def test_a_corrected_key_is_asked_with_at_once(service):
    """The list belongs to the key it was asked with: another key can reach other models at the same address."""
    good, service["says"] = service["says"], {"data": [{"id": "gpt-6"}]}
    assert _call("GET", "/api/speech")[1]["reason"] == "no_model"
    service.update(says=good, key="sk-2")
    assert _call("GET", "/api/speech") == (200, {"ok": True})


@pytest.mark.parametrize("says", [{"data": [{"id": "gpt-6"}]}, _http(404)])
def test_a_service_that_answers_without_a_speech_model_is_said_to_have_none(service, says):
    service["says"] = says
    for _ in range(3):
        assert _call("GET", "/api/speech")[1] == {"ok": False, "reason": "no_model"}
    assert service["asked"] == 1, "an answer is kept for ten minutes"


def test_a_list_without_a_wrapper_is_a_list(service):
    service["says"] = [{"id": "whisper-1"}]
    assert _call("GET", "/api/speech") == (200, {"ok": True})


def test_the_other_ways_to_hear_still_work_when_the_list_cannot_be_read(service, monkeypatch):
    service["says"] = _http(503)
    monkeypatch.setattr(TX, "_local_ok", lambda: True)
    assert _call("GET", "/api/speech") == (200, {"ok": True, "local": True})
    monkeypatch.setattr(TX, "_local_ok", lambda: False)
    service["base"] = "https://api.meshpool.example/v1"
    assert TX.route() == ("chat", TX.CHAT_AUDIO[0])


def test_a_sound_file_that_could_not_be_read_once_is_read_when_asked_again(service, monkeypatch, tmp_path):
    """The same failure behind the agent's file reader: it says to try again, so the same call must really try again."""
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setattr(OM, "_project", lambda: tmp_path)
    (tmp_path / ".meshpool" / "reads").mkdir(parents=True)
    f = tmp_path / "call.mp3"
    f.write_bytes(b"x" * 2000)
    service["says"] = _http(503)
    text = OM._read_document_now(str(f))[0]
    assert "did not answer" in text and "lists no" not in text, text
    key = OM._memo_key("read_document", f)
    OM._memo_put(key, (text, False))
    assert key is not None and OM._memo_get(key) is None, "the failure was kept as the file's text"


def test_the_routes_are_behind_the_apps_token():
    """server.py checks the token before it hands a path in EXTRA_PREFIXES on: another program cannot use the account."""
    from meshpool_harness.ui import routes_extra as RX
    from meshpool_harness.ui import server as S
    assert "/api/speech" in S.EXTRA_PREFIXES and any(p == "/api/speech" for p, _m in RX.AREAS)


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["webm", "mp4"])
@pytest.mark.parametrize("words", ["Send the board pack to Omar by 5.", ARABIC])
def test_a_recording_comes_back_as_the_words_alone(tmp_path, kind, words):
    TX.set_transport(stt=lambda model, mp3, language: words)
    assert _call("POST", "/api/speech/transcribe", _clip(tmp_path, kind)) == (200, {"text": words})


@needs_ffmpeg
@pytest.mark.parametrize("answer, words", [("[no speech]", ""), ("", ""), ("Speaker 1: Book the room.", "Book the room."),
                                           ("```\nBook the room.\n```", "Book the room."), ("(silence)", ""),
                                           ("Silence is golden.", "Silence is golden.")])
def test_what_a_chat_model_adds_for_files_is_not_put_in_the_message(tmp_path, answer, words):
    TX.set_transport(chat=lambda body: {"choices": [{"message": {"content": answer}}]})
    assert _call("POST", "/api/speech/transcribe", _clip(tmp_path)) == (200, {"text": words})


@needs_ffmpeg
def test_the_language_reaches_a_speech_model_and_a_chat_model(tmp_path):
    heard = []
    TX.set_transport(stt=lambda model, mp3, language: heard.append(language) or ARABIC)
    assert _call("POST", "/api/speech/transcribe?language=ar", _clip(tmp_path))[0] == 200
    assert heard == ["ar"]
    bodies = []
    TX.set_transport(chat=lambda body: bodies.append(body) or {"choices": [{"message": {"content": ARABIC}}]})
    assert _call("POST", "/api/speech/transcribe?language=ar", _clip(tmp_path))[0] == 200
    said = json.dumps([m["content"] if isinstance(m["content"], str) else [p for p in m["content"] if p.get("type") == "text"]
                       for m in bodies[0]["messages"]])
    assert "Arabic" in said, "the meshpool endpoint's own route is told nothing about the language"


@needs_ffmpeg
def test_a_service_that_fails_is_an_error_not_words(tmp_path):
    def stt(model, mp3, language):
        raise RuntimeError("the model service did not transcribe the audio (HTTPError 500)")
    TX.set_transport(stt=stt)
    st, d = _call("POST", "/api/speech/transcribe", _clip(tmp_path))
    assert st >= 500 and d.get("error") and "text" not in d, (st, d)


@needs_ffmpeg
def test_silence_is_no_words_and_no_model_is_asked(tmp_path):
    """Speech models write "Thank you for watching" for silence, and a muted microphone records nothing else."""
    TX.set_transport(stt=lambda *a: pytest.fail("silence was sent to a model"))
    out = tmp_path / "quiet.webm"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "2", "-c:a", "libopus", str(out)],
                   check=True)
    assert _call("POST", "/api/speech/transcribe", out.read_bytes()) == (200, {"text": ""})


@needs_ffmpeg
def test_a_sound_that_cannot_be_read_is_an_error():
    TX.set_transport(stt=lambda *a: "words nobody said")
    st, d = _call("POST", "/api/speech/transcribe", b"not a recording" * 200)
    assert st >= 500 and d.get("error") and "text" not in d, (st, d)


def test_an_empty_recording_is_refused_before_any_model_is_asked():
    TX.set_transport(stt=lambda *a: pytest.fail("a model was asked about nothing"))
    st, d = _call("POST", "/api/speech/transcribe", b"")
    assert st == 400 and d.get("error"), (st, d)


@needs_ffmpeg
def test_nothing_that_was_said_stays_on_the_computer(monkeypatch, tmp_path):
    """The real path, with the saved transcripts of files switched on as they are in the app."""
    monkeypatch.setattr(TX, "route", lambda: ("stt", "whisper-1"))
    monkeypatch.setattr(TX, "_post_stt", lambda model, mp3, language="": "My salary is 4200.")
    assert _call("POST", "/api/speech/transcribe", _clip(tmp_path)) == (200, {"text": "My salary is 4200."})
    assert not list((tmp_path / "tmp").rglob("*")), "the recording was left in the temporary folder"
    home = tmp_path / "home"
    kept = [p for p in home.rglob("*") if p.is_file() and b"4200" in p.read_bytes()] if home.exists() else []
    assert not kept, kept


def test_the_mac_app_may_ask_for_the_microphone():
    """Without the sentence macOS closes an app that asks for the microphone; without the entitlement the signed app
    (hardened runtime, packaging/mac/sign.sh) gets silence."""
    info = plistlib.loads((ROOT / "packaging" / "mac" / "Info.plist").read_bytes())
    assert "meshpool" in info.get("NSMicrophoneUsageDescription", ""), sorted(info)
    ent = plistlib.loads((ROOT / "packaging" / "mac" / "entitlements.plist").read_bytes())
    assert ent.get("com.apple.security.device.audio-input") is True, sorted(ent)


def test_every_sentence_is_there_in_english_and_arabic():
    en, ar = (json.loads((STRINGS / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    assert not [k for k in KEYS if not en.get("speech." + k)]
    assert not [k for k in KEYS if not any("\u0600" <= c <= "\u06ff" for c in ar.get("speech." + k, ""))]
