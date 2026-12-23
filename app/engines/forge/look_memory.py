"""The looks of the decks this user made last, so that two in a row do not open and end alike.

deck_look() reads a look from the words of a cover, and a few designs suit each subject: two finance papers one after the other could
share all of it. begin() tells the renderer the look of the deck before this one, and gives a deck with a cover seen before the look
it had. keep() notes the look once the deck is made. Only a checksum of the cover's words is written, never the words.
"""
from __future__ import annotations

import json
import os
import re
import zlib
from pathlib import Path

KEEP = 60                                                   # decks


def _file() -> Path:
    from .integrity import _data_dir
    return _data_dir() / "deck-looks.json"


def _read() -> list[dict]:
    try:
        got = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in got if isinstance(x, dict) and isinstance(x.get("look"), dict)] if isinstance(got, list) else []


def _cover(slides):
    return next((s for s in slides or [] if isinstance(s, dict) and s.get("archetype") == "cover"), None)


def _key(cover: dict) -> int:
    return zlib.crc32(" ".join(re.findall(r"\w+", f"{cover.get('title')} {cover.get('subtitle')}".lower())).encode())


def begin(slides, past: list | None = None) -> None:
    """Before a deck is drawn. `past`: a list to use in place of the user's own record."""
    cover = _cover(slides)
    if cover is None or cover.get("_look") or cover.get("_last_look"):
        return
    past = _read() if past is None else past
    same = next((x for x in reversed(past) if x.get("key") == _key(cover)), None)
    if same:
        cover["_look"] = dict(same["look"])
    elif past:
        cover["_last_look"] = dict(past[-1]["look"])


def keep(slides, past: list | None = None) -> None:
    """After a deck was made."""
    cover = _cover(slides)
    if cover is None or not isinstance(cover.get("_look"), dict):
        return
    cover.pop("_last_look", None)
    own = past if past is not None else _read()
    own[:] = [x for x in own if x.get("key") != _key(cover)][1 - KEEP:] + [{"key": _key(cover), "look": dict(cover["_look"])}]
    if past is not None:
        return
    f = _file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        new = f.with_name(f"{f.name}.{os.getpid()}")
        new.write_text(json.dumps(own), encoding="utf-8")
        os.replace(new, f)
    except OSError as e:                                    # a full disk or a locked file: the next deck may look like this one
        from .chrome import swallowed
        swallowed(e, "forge.look_memory")
