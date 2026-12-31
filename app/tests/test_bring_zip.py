"""A zip in a zip: listed inside, within limits (package B2)."""
import io
import os
import zipfile

import pytest

from meshpool_harness import docread, docread_more
from tests import bring_files as BF


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setitem(os.environ, "MH_DOC_CACHE", "0")


def test_a_zip_in_a_zip_is_listed_inside(tmp_path):
    BF.zip_in_zip(tmp_path / "z.zip")
    text = docread.extract(tmp_path / "z.zip")
    assert "  - accounts/march.xlsx" in text and "    - 2024/ledger.csv" in text


def test_an_inner_zip_that_is_too_big_or_broken_stays_shut(tmp_path, monkeypatch):
    monkeypatch.setattr(docread_more, "INNER_BYTES", 300)
    BF.zip_in_zip(tmp_path / "z.zip")
    text = docread.extract(tmp_path / "z.zip")
    assert "march.xlsx" not in text and "was not looked at" in text
    monkeypatch.undo()
    with zipfile.ZipFile(tmp_path / "b.zip", "w") as z:
        z.writestr("broken.zip", b"PK\x03\x04 and then nothing")
    assert "was not looked at" in docread.extract(tmp_path / "b.zip")


def test_an_inner_zip_that_climbs_out_is_called_out(tmp_path):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("../../etc/evil.txt", "x")
    with zipfile.ZipFile(tmp_path / "e.zip", "w") as z:
        z.writestr("in.zip", inner.getvalue())
    assert "Warning: 1 of these would land outside" in docread.extract(tmp_path / "e.zip")
