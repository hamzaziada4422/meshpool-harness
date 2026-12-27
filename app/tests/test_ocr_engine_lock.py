"""The shared RapidOCR engines are run by one thread at a time each (A2): pages are read by up to six threads, and an
engine run from several threads at once can crash in native code. Different engines still run side by side."""
from __future__ import annotations

import threading
import time
import types

from meshpool_harness import ocr, ocrtable


class _Engine:
    def __init__(self, seen):
        self.now, self.most, self.seen = 0, 0, seen
        self.guard = threading.Lock()

    def __call__(self, img):
        with self.guard:
            self.now += 1
            self.most = max(self.most, self.now)
        with self.seen["guard"]:
            self.seen["now"] += 1
            self.seen["most"] = max(self.seen["most"], self.seen["now"])
        time.sleep(0.05)
        with self.seen["guard"]:
            self.seen["now"] -= 1
        with self.guard:
            self.now -= 1
        return types.SimpleNamespace(txts=["x"], scores=[0.9], boxes=[[(0, 0), (10, 0), (10, 10), (0, 10)]])


def _fake_engines(monkeypatch, slots=1):
    seen = {"guard": threading.Lock(), "now": 0, "most": 0}
    engines = {}
    monkeypatch.setenv("MH_OCR_SLOTS", str(slots))

    def engine(script, cls=True, slot=0):
        return engines.setdefault((script, cls) if slots == 1 else (script, cls, slot), _Engine(seen))
    monkeypatch.setattr(ocr, "_engine", engine)
    monkeypatch.setattr(ocr, "_RUN_LOCKS", {})
    return engines, seen


def _many(fn, n=6):
    ths = [threading.Thread(target=fn) for _ in range(n)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(20)


def test_one_engine_is_never_run_by_two_threads_at_once(monkeypatch):
    engines, _ = _fake_engines(monkeypatch)
    _many(lambda: ocr._run("multi", "page"))
    _many(lambda: ocrtable._run("multi", "page"))                   # the table reader shares the same engines
    _many(lambda: ocrtable._run("multi", "page", cls=False))
    assert engines[("multi", True)].most == 1
    assert engines[("multi", False)].most == 1


def test_different_engines_still_run_side_by_side(monkeypatch):
    engines, seen = _fake_engines(monkeypatch)
    _many(lambda: ocrtable.items("page"), n=4)                     # the multi and arabic readers of four pages
    assert engines[("multi", True)].most == 1 and engines[("arabic", True)].most == 1
    assert seen["most"] == 2


def test_copies_of_one_engine_read_side_by_side_each_by_one_thread(monkeypatch):
    engines, seen = _fake_engines(monkeypatch, slots=3)
    _many(lambda: ocr._run("multi", "page"), n=6)
    assert len(engines) == 3 and all(e.most == 1 for e in engines.values())
    assert seen["most"] >= 2


def test_a_missing_model_is_still_skipped_by_the_table_reader(monkeypatch):
    def engine(script, cls=True, slot=0):
        raise FileNotFoundError("the arabic OCR model is not in this install")
    monkeypatch.setattr(ocr, "_engine", engine)
    assert ocrtable._run("arabic", "page") == []


def test_an_arabic_photo_is_read_at_two_sizes_and_shows_where_they_differ(monkeypatch):
    """At the size of a phone photo the Arabic reader dropped many of the zeros, which are dots, and enlarged it made 61,500
    into 6,500. Neither may stand alone (27 Dec 2026)."""
    import pytest
    np = pytest.importorskip("numpy")
    from PIL import Image
    seen = []

    def at(x, y, k=1.0, kx=None):
        return [(x * (kx or k), y * k), ((x + 90) * (kx or k), y * k), ((x + 90) * (kx or k), (y + 20) * k), (x * (kx or k), (y + 20) * k)]

    def run(script, img):
        seen.append((script, img.shape[:2]))
        if script == "multi":
            return ["1,2E.", "r"], 0.6, [at(0, 0), at(0, 40)]
        if len(seen) == 2:                                             # enlarged: 2 times as wide, 1.5 times as high
            return (["ل لي ي ي", "٦،٥٠٠", "٣٣،٩٠٥", "٨٠٣"], 0.9,
                    [at(800, 0, 1.5, 2), at(100, 0, 1.5, 2), at(100, 40, 1.5, 2), at(100, 80, 1.5, 2)])
        return (["مستحق من أطراف", "٦١،٥٠٠", "٣٣،٩٠", "٨،٠٣٠", "٤٧،٦٣٠"], 0.9,
                [at(800, 0), at(100, 0), at(100, 40), at(100, 80), at(100, 120)])
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "_run", run)
    got = ocr.read_image(Image.new("RGB", (1000, 1400), "white"))
    assert seen == [("multi", (1400, 1000)), ("arabic", (2100, 2000)), ("arabic", (1400, 1000))]     # and no pass for Cyrillic
    lines = got["text"].splitlines()
    assert lines[0].split("  ") == ["[٦،٥٠٠ or ٦١،٥٠٠]", "مستحق من أطراف"]          # both figures, and the label that is words
    assert lines[1:] == ["٣٣،٩٠٥", "٨،٠٣٠", "٤٧،٦٣٠"]            # a figure with a hole in it gives way, a missed one is added
    assert ocr._enlarged(np.zeros((4000, 3990, 3), "uint8")).shape == (4000, 3990, 3)          # a large scan stays as it is


def test_photos_of_one_message_are_read_side_by_side_and_keep_their_order(monkeypatch):
    import base64
    import threading
    import time
    from meshpool_harness.ui import agent_api
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "slots", lambda: 2)
    both = threading.Barrier(2, timeout=20)

    def read(data, lang="auto"):
        both.wait()                                                    # only passes when two are read at once
        time.sleep(0.05 if data == b"one" else 0)
        return {"text": data.decode(), "script": "multi", "confidence": 1.0}
    monkeypatch.setattr(ocr, "read_image", read)
    got = agent_api._image_text([{"name": n, "data": base64.b64encode(d).decode()} for n, d in (("a.jpg", b"one"), ("b.jpg", b"two"))])
    assert got.index("a.jpg (OCR)]\none") < got.index("b.jpg (OCR)]\ntwo")
