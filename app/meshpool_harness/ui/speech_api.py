"""Talking to meshpool: the message box's microphone (speech.js) asks here whether speech can be used, and gives the
recording here to get the words back. The work is in transcribe.py. Nothing of a recording is kept.

GET  /api/speech                           {"ok": true} (with "local": true when the sound stays on this computer), or
                                           {"ok": false, "reason": "no_model" | "no_ffmpeg" | "no_answer" | "bad_key"}
POST /api/speech/transcribe?language=ar    the recording as it is; answers {"text": words}, or a status of 400 or more"""
from __future__ import annotations

import re
from urllib.parse import parse_qs

from meshpool_harness import transcribe as TX


def handle(method: str, u, body: bytes = b""):
    if method == "GET" and u.path == "/api/speech":
        if not TX.ffmpeg():
            return 200, {"ok": False, "reason": "no_ffmpeg"}
        try:
            how = TX.route()[0]
        except TX.NoList as e:
            return 200, {"ok": False, "reason": "bad_key" if e.bad_key else "no_answer"}
        if not how:
            return 200, {"ok": False, "reason": "no_model"}
        return 200, {"ok": True, **({"local": True} if how == "local" else {})}
    if method == "POST" and u.path == "/api/speech/transcribe":
        if not body:
            return 400, {"error": "The recording is empty."}
        language = (parse_qs(u.query).get("language") or [""])[0].lower()
        try:
            return 200, {"text": TX.words(body, language if re.fullmatch(r"[a-z]{2,3}", language) else "")}
        except RuntimeError as e:
            return 502, {"error": str(e)}
    return 404, {"error": "not found"}
