"""The two records of a chat, written as docs/plan/finance/shape.md gives them: the job sheet and the figure book.

    write_job(mh, chat, files=[file("f1", "document", "Credit memo", limit=2)], decisions=[decision("d1", "Lend the $40m?")])
    write_book(mh, chat, figures=[figure("Inputs!C4", "Interest rate", 0.08, "8%")], used=[...], change={...})

mh is the app's own folder (rig.mh). A second call changes the record that is there."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

UNIT = {"deck": "slide", "document": "page", "pdf": "page", "email": "word"}


def _path(mh, chat, name: str) -> Path:
    d = Path(mh) / "runs" / "sessions" / chat
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def _write(path: Path, new: dict, start: dict) -> dict:
    d = json.loads(path.read_text("utf-8")) if path.exists() else start
    d.update(new)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)
    return d


def file(fid: str, kind: str, what: str, **more) -> dict:
    return {"id": fid, "kind": kind, "what": what, "limit": None, "unit": UNIT.get(kind, ""), "hard": True, "reader": "", "lang": "", "path": "",
            "state": "asked", "quote": "", "source": "message", **more}


def decision(did: str, question: str, **more) -> dict:
    return {"id": did, "question": question, "options": [], "answer": "", "reasons": [], "worst": "", "first": [], "quote": question, "source": "message", **more}


def figure(fid: str, name: str, value, unit: str = "", **more) -> dict:
    sheet, cell = fid.split("!")
    return {"id": fid, "file": "Model.xlsx", "name": name, "case": "", "date": "", "value": value, "unit": unit, "format": "", "from": "worked out", "source": "",
            "sheet": sheet, "cell": cell, "made_from": [], **more}


def write_job(mh, chat: str, **new) -> dict:
    start = {"v": 1, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "from": "model", "files": [], "decisions": [], "tasks": [], "terms": [], "assumed": [],
             "outline": [], "dropped": []}
    return _write(_path(mh, chat, "job.json"), new, start)


def read_job(mh, chat: str) -> dict:
    return json.loads(_path(mh, chat, "job.json").read_text("utf-8"))


def write_book(mh, chat: str, **new) -> dict:
    return _write(_path(mh, chat, "book.json"), new, {"v": 1, "files": {}, "figures": [], "used": []})
