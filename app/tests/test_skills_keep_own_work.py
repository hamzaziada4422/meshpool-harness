"""The skills folder is the person's: what they wrote or changed there is not replaced or removed by an upload or an update of the app
(31 Dec 2026: a skill added under a name that was taken wrote over the person's own one without a word)."""
import hashlib
import io
import os
import time
import zipfile

import pytest

from meshpool_harness import skills as SK


@pytest.fixture()
def place(tmp_path, monkeypatch):
    dst = tmp_path / "skills"
    dst.mkdir()
    monkeypatch.setattr(SK, "folder", lambda: dst)
    monkeypatch.setattr(SK, "ensure_defaults", lambda: None)
    return dst


def _skill(words, name="Rent check"):
    return f"---\nname: {name}\ndescription: Checks a rent roll\n---\n{words}\n".encode()


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return out.getvalue()


UPLOADS = pytest.mark.parametrize("upload", [
    lambda t: [("SKILL.md", _skill(t))], lambda t: [("rent-check.md", _skill(t))], lambda t: [("rent/SKILL.md", _skill(t)), ("rent/list.txt", t.encode())],
    lambda t: [("rent.zip", _zip({"rent/SKILL.md": _skill(t), "rent/list.txt": t}))]], ids=["a SKILL.md", "a text", "a folder", "a zip"])


def _names(place):
    return sorted(p.name for p in place.iterdir() if not p.name.startswith("."))


def _files(place):
    return {p: p.read_bytes() for p in place.rglob("*") if p.is_file() and not p.name.startswith(".")}


@UPLOADS
def test_an_upload_takes_a_free_name_beside_a_skill_the_person_wrote(upload, place):
    SK.create("Rent check", "Checks a rent roll", "my own words")
    kept = _files(place)
    got = SK.add_files(upload("the words of someone else"))
    assert [s["id"] for s in got] == ["rent-check-2"] and "someone else" in (place / "rent-check-2" / "SKILL.md").read_text()
    assert SK.get("rent-check-2")["name"] == "rent-check-2" and {p: p.read_bytes() for p in kept} == kept
    assert _names(place) == ["rent-check", "rent-check-2"]
    assert [s["id"] for s in SK.add_files(upload("someone else, corrected"))] == ["rent-check-2"]        # and that one is an upload, so its new version replaces it
    assert "corrected" in (place / "rent-check-2" / "SKILL.md").read_text() and _names(place) == ["rent-check", "rent-check-2"]


@UPLOADS
def test_a_corrected_version_of_an_uploaded_skill_replaces_it(upload, place):
    """31 Dec 2026: the second upload of a person's own skill was put beside the first as "name-2", and the old one went on being used."""
    for words in ("the first version", "the first version", "the second version", "the third version"):
        assert [s["id"] for s in SK.add_files(upload(words))] == ["rent-check"]
        assert all(words in d.decode() for d in _files(place).values())
    assert _names(place) == ["rent-check"]


@UPLOADS
def test_an_uploaded_skill_that_was_changed_here_stays(upload, place):
    SK.add_files(upload("the first version"))
    SK.update("rent-check", _skill("changed by hand").decode())
    kept = _files(place)
    assert [s["id"] for s in SK.add_files(upload("the second version"))] == ["rent-check-2"]
    assert {p: p.read_bytes() for p in kept} == kept


def test_what_was_put_beside_an_uploaded_skill_stays(place):
    SK.add_files([("rent/SKILL.md", _skill("one")), ("rent/tool.py", b"one")])
    (place / "rent-check" / "rates.txt").write_text("our rates")
    assert [s["id"] for s in SK.add_files([("SKILL.md", _skill("two"))])] == ["rent-check"]                # only the text was corrected
    assert (place / "rent-check" / "rates.txt").read_text() == "our rates" and (place / "rent-check" / "tool.py").read_text() == "one"
    got = SK.add_files([("rent/SKILL.md", _skill("three")), ("rent/rates.txt", b"rates of someone else")])
    assert [s["id"] for s in got] == ["rent-check-2"] and (place / "rent-check" / "rates.txt").read_text() == "our rates"


def test_two_skills_of_one_name_in_one_upload_both_come_in(place):
    got = SK.add_files([("a.zip", _zip({"x/SKILL.md": _skill("one"), "y/SKILL.md": _skill("two")}))])
    assert [s["id"] for s in got] == ["rent-check", "rent-check-2"]


def test_a_removed_upload_leaves_no_claim_on_a_skill_written_later(place):
    SK.add_files([("SKILL.md", _skill("uploaded"))])
    SK.remove("rent-check")
    SK.create("Rent check", "Checks a rent roll", "written here")
    assert [s["id"] for s in SK.add_files([("SKILL.md", _skill("uploaded again"))])] == ["rent-check-2"]


def _shipped(tmp_path, monkeypatch, text="the new guide"):
    src = tmp_path / "shipped"
    (src / "guide").mkdir(parents=True)
    (src / "guide" / "SKILL.md").write_text(text)
    (src / "guide" / "tool.py").write_text("new")
    monkeypatch.setattr(SK, "REFRESHED_DEFAULTS", {"guide": {hashlib.sha256(b"the old guide").hexdigest()}})
    monkeypatch.setattr(SK, "RETIRED_DEFAULTS", {"guide": {hashlib.sha256(b"the old guide").hexdigest()}})
    return src


def _old(place, later=()):
    (place / "guide").mkdir()
    for n, t in (("SKILL.md", "the old guide"), ("tool.py", "old"), *later):
        (place / "guide" / n).write_text(t)
    past = time.time() - 9000
    for n in ("SKILL.md", "tool.py"):
        os.utime(place / "guide" / n, (past, past))


def test_an_update_keeps_what_the_person_put_beside_a_guide(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place, [("rates.txt", "our rates")])
    SK._refresh_unedited_defaults(src, place)
    g = place / "guide"
    assert (g / "SKILL.md").read_text() == "the new guide" and (g / "tool.py").read_text() == "new" and (g / "rates.txt").read_text() == "our rates"
    assert sorted(p.name for p in g.iterdir()) == ["SKILL.md", "rates.txt", "tool.py"]


def test_an_update_keeps_a_script_that_was_changed_since(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place)
    (place / "guide" / "tool.py").write_text("my own way")
    SK._refresh_unedited_defaults(src, place)
    assert (place / "guide" / "tool.py").read_text() == "new" and (place / "guide" / "tool (2).py").read_text() == "my own way"


def test_an_update_that_fails_half_way_leaves_the_old_guide(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place)
    real = os.replace

    def locked(a, b):
        if str(a).endswith(".new"):
            raise PermissionError("in use")
        return real(a, b)
    monkeypatch.setattr(SK.os, "replace", locked)
    SK._refresh_unedited_defaults(src, place)
    assert (place / "guide" / "SKILL.md").read_text() == "the old guide" and [p.name for p in place.iterdir()] == ["guide"]


def test_a_guide_that_is_no_longer_shipped_goes_and_their_files_stay(place, tmp_path, monkeypatch):
    _shipped(tmp_path, monkeypatch)
    _old(place)
    SK._remove_unedited_retired(place)
    assert not (place / "guide").exists()
    _old(place, [("rates.txt", "our rates")])
    SK._remove_unedited_retired(place)
    assert [p.name for p in (place / "guide").iterdir()] == ["rates.txt"]
