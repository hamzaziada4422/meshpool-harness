"""The kinds of trouble of test_bring_reader.py on other files: every one gets one plain sentence with a next step, every
file with the wrong ending is read for what it is, and odd files that are right say nothing."""
from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path

import pytest

from tests import bring_files as BF
from tests.test_bring_reader import BROKEN, DO, TECH
from meshpool_harness import docread
from meshpool_harness import docread_more as MORE


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _one(tmp_path, table, case) -> Path:
    name, make, *_ = table[case]
    make(tmp_path / name)
    return tmp_path / name


# ---------------------------------------------------------------- what the person hears (for_person)
@pytest.mark.parametrize("case", BF.MORE_BROKEN)
def test_the_person_hears_one_sentence_with_a_next_step(tmp_path, case):
    p = _one(tmp_path, BF.MORE_BROKEN, case)
    said = MORE.for_person(p, False)
    if case == "word with only a picture":                                 # known only when the whole file is read
        assert said == []
        return
    assert len(said) == 1 and p.name in said[0] and DO.search(said[0]) and not TECH.search(said[0]) and str(tmp_path) not in said[0], said


@pytest.mark.parametrize("case", BF.MORE_MISNAMED)
def test_the_person_hears_what_a_misnamed_file_really_is(tmp_path, case):
    p = _one(tmp_path, BF.MORE_MISNAMED, case)
    said = MORE.for_person(p)
    assert len(said) == 1 and p.name in said[0] and BF.MORE_MISNAMED[case][2] in said[0] and not TECH.search(said[0]), said


def test_the_person_hears_nothing_about_odd_files_that_are_right(tmp_path):
    for n, p in BF.more_right(tmp_path / "right").items():
        assert MORE.misnamed(p) == "" and MORE.for_person(p, True) == [] and MORE.for_person(p, False) == [], n


def test_a_long_scan_says_both_and_a_mixed_one_says_some(tmp_path, monkeypatch):
    from pypdf import PdfReader, PdfWriter
    from meshpool_harness import ocr
    BF.scan(tmp_path / "s.pdf")
    BF.contract(tmp_path / "c.pdf", 4)
    page, text = PdfReader(str(tmp_path / "s.pdf")).pages[0], PdfReader(str(tmp_path / "c.pdf")).pages
    for name, pages in (("long scan.pdf", [page] * 90), ("mixed.pdf", [*text, page, page])):
        w = PdfWriter()
        for x in pages:
            w.add_page(x)
        w.write(str(tmp_path / name))
    monkeypatch.setattr(ocr, "installed", lambda: False)
    said = MORE.for_person(tmp_path / "long scan.pdf", False)
    assert len(said) == 2 and "90 pages" in said[0] and "Choose a model" in said[1]
    assert "some scanned pages" in MORE.for_person(tmp_path / "mixed.pdf", False)[0] and MORE.for_person(tmp_path / "mixed.pdf") == []
    monkeypatch.setattr(ocr, "installed", lambda: True)                     # read here without the model: less sure, not unread
    assert "may be read wrong" in MORE.for_person(tmp_path / "mixed.pdf", False)[0]


def test_it_never_raises_and_a_big_pdf_takes_under_a_second(tmp_path):
    (tmp_path / "folder.pdf").mkdir()
    assert MORE.for_person(tmp_path / "folder.pdf") == MORE.for_person(tmp_path / "gone.pdf") == MORE.for_person("") == []
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(BF._contract_bytes(30))))
    w.add_attachment("film.bin", b"\0" * (150 * 1024 * 1024))
    w.write(str(tmp_path / "good.pdf"))
    (tmp_path / "noise.pdf").write_bytes(b"%PDF-1.7\n" + b"\0" * (150 * 1024 * 1024))
    for name, n in (("good.pdf", 0), ("noise.pdf", 1)):
        t0 = time.perf_counter()
        said = MORE.for_person(tmp_path / name, False)
        assert len(said) == n and time.perf_counter() - t0 < 1, (name, said, time.perf_counter() - t0)


def test_every_new_sentence_is_in_both_languages_word_for_word(tmp_path):
    strings = Path(docread.__file__).parent / "ui" / "strings"
    en, ar = (json.loads((strings / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))

    def fill(v):
        if getattr(v, "bits", None):
            return "".join(en[k].format(**{a: fill(b) for a, b in vals.items()}) if k in en else t for t, k, vals in v.bits)
        return str(v)
    seen = set()
    for table in (BF.MORE_BROKEN, BF.MORE_MISNAMED, BROKEN):
        for case in table:
            for s in MORE.for_person(_one(tmp_path, table, case), False):
                keys = {k for _, k, _ in s.bits if k}
                seen |= keys
                assert keys and keys <= set(en) and keys <= set(ar) and not re.search("—|the user", en[next(iter(keys))])
                if not keys & {"read.damaged", "read.office_locked", "read.office_renamed", "read.office_old"}:       # the model's words differ
                    assert fill(s) == str(s)
    assert {"read.cut", "read.pdf_locked", "read.file_locked", "read.no_text", "read.really"} <= seen
    assert all(MORE._name_of(k).bits[0][1] in en and MORE._name_of(k).bits[0][1] in ar for k in MORE.IS)
