"""Emails with files, and in old encodings (package B2)."""
import os

import pytest

from meshpool_harness import docread
from tests import bring_files as BF


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setitem(os.environ, "MH_DOC_CACHE", "0")


def test_an_email_names_its_files_with_their_size(tmp_path):
    BF.mail_with_files(tmp_path / "m.eml")
    text = docread.extract(tmp_path / "m.eml")
    assert "The offer is attached." in text
    assert "offer.pdf (2,009 bytes)" in text and "الأسعار.csv" in text and "Old terms (an email)" in text
    assert "not read here" in text


def test_an_email_in_an_unknown_encoding_is_read(tmp_path):
    p = tmp_path / "u.eml"
    p.write_bytes(b"From: a@b.example\nSubject: x\nContent-Type: text/plain; charset=unknown-8bit\nContent-Transfer-Encoding: 8bit\n\n"
                  + "السعر النهائي هو 1200 جنيه".encode("cp1256"))
    assert "السعر النهائي" in docread.extract(p)


def test_an_email_without_files_says_nothing_of_files(tmp_path):
    p = tmp_path / "p.eml"
    p.write_bytes(b"From: a@b.example\nSubject: plain\n\nHello, no files.\n")
    text = docread.extract(p)
    assert "Hello, no files." in text and "ttachment" not in text


def _msg_file(monkeypatch, streams: dict):
    """An Outlook file is an OLE container: the streams it would hold, without one being built (a stand-in)."""
    import io

    import olefile

    class Ole:
        all = streams

        def __init__(self, *_a, **_k): ...
        def __enter__(self): return self
        def __exit__(self, *_a): ...
        def close(self): ...
        def exists(self, n): return n in streams
        def openstream(self, n): return io.BytesIO(streams[n if isinstance(n, str) else "/".join(n)])
        def get_size(self, n): return len(streams[n])
        def listdir(self, streams=True, storages=False):
            names = [k.split("/") for k in self.all]
            return (names if streams else []) + ([[n] for n in sorted({x[0] for x in names if len(x) > 1})] if storages else [])
    monkeypatch.setattr(olefile, "OleFileIO", Ole)


def test_an_outlook_file_in_an_old_arabic_encoding_with_a_file(tmp_path, monkeypatch):
    a = "__attach_version1.0_#00000000"
    _msg_file(monkeypatch, {"__substg1.0_0037001E": "عرض الأسعار لشهر مارس".encode("cp1256"), "__substg1.0_1000001E": "السعر النهائي هو 1200 جنيه".encode("cp1256"),
                            f"{a}/__substg1.0_3707001F": "offer.pdf".encode("utf-16-le"), f"{a}/__substg1.0_37010102": b"x" * 2009})
    p = tmp_path / "m.msg"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    text = docread.extract(p)
    assert "السعر النهائي" in text and "عرض الأسعار" in text and "offer.pdf (2,009 bytes)" in text and "not read here" in text
