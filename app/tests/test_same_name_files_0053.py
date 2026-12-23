"""Two documents that share a name stay two documents: their kept full texts (H1), their PDFs (H4)."""
import re

import docx
import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def proj(tmp_path, monkeypatch):
    p = tmp_path / "proj"
    p.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(p), raising=False)
    monkeypatch.setattr(O, "_MEMO", {})
    return p


def _doc(p, word):
    p.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document()
    for i in range(300):
        d.add_paragraph(f"{word} clause {i}: the rent is due on day {i % 28 + 1}.")
    d.save(str(p))


def _whole(out):
    f = re.search(r"whole text is in \S.*? in this chat's folder \((.+?\.md)\)", out).group(1)
    return f, open(f, encoding="utf-8").read()


# ---------- H1: the kept full text ------------------------------------------------------------------------------------
@pytest.mark.parametrize("one,two", [("2025/report.docx", "2026/report.docx"),
                                     ("عقد الإيجار القديم.docx", "عقد الإيجار الجديد.docx"),
                                     ("a b.docx", "a_b.docx")])
def test_each_long_document_keeps_its_own_full_text(proj, one, two):
    _doc(proj / one, "ALPHA")
    _doc(proj / two, "BRAVO")
    first, _ = O.read_document(one)
    second, _ = O.read_document(two)
    again, _ = O.read_document(one)
    assert again.startswith(O.SAME_READ)
    for out, word, other in ((first, "ALPHA", "BRAVO"), (second, "BRAVO", "ALPHA"), (again, "ALPHA", "BRAVO")):
        text = _whole(out)[1]
        assert f"{word} clause 299" in text and other not in text
    stem = re.split(r"[ _.]", one.rsplit("/", 1)[-1])[0]
    assert stem in _whole(first)[0].rsplit("reads", 1)[1]                  # the name still says which document it is


def test_two_ways_of_reading_one_file_do_not_share_a_copy(proj):
    a = O._overflow_file(proj / "scan.pdf", "", "text layer")
    assert a != O._overflow_file(proj / "scan.pdf", "", "read from the picture")
    assert a != O._overflow_file(proj / "scan.pdf", "1-3", "text layer")
    assert a == O._overflow_file(proj / "scan.pdf", "", "text layer")
    assert len(O._overflow_file(proj / ("عقد" * 60 + ".pdf"), "", "x").name.encode()) <= 200


def test_a_kept_read_that_points_to_an_old_name_is_read_again(proj):
    _doc(proj / "report.docx", "ALPHA")
    old = proj / ".meshpool" / "reads" / "report.md"                       # what an earlier version saved: any report's
    old.parent.mkdir(parents=True)
    old.write_text("BRAVO", encoding="utf-8")
    key = O._memo_key("read_document", proj / "report.docx")
    O._memo_put(key, (f"ALPHA\nThe whole text is in {old} in this chat's folder ({old}): read it", False))
    out, _ = O.read_document("report.docx")
    assert not out.startswith(O.SAME_READ) and "BRAVO" not in _whole(out)[1]


def test_working_copies_of_transcripts_and_deck_profiles_are_not_shared_either(proj, monkeypatch):
    from engines.office_kits import tools as KT
    from meshpool_harness import transcribe as TX
    a, b = TX.saved_copy("2025/meeting.mp3", "ALPHA"), TX.saved_copy("2026/meeting.mp3", "BRAVO")
    assert (a.read_text().strip(), b.read_text().strip()) == ("ALPHA", "BRAVO") and a.name.startswith("meeting-")
    outs = []
    monkeypatch.setitem(KT.TOOLS, "deck_profile", (lambda path, output=None: (outs.append(output) or "ok", False),)
                        + tuple(KT.TOOLS["deck_profile"][1:]))
    for year in ("2025", "2026"):
        (proj / year).mkdir()
        (proj / year / "Board.pptx").write_bytes(b"PK")
        O._kit_tool("deck_profile")(path=f"{year}/Board.pptx")
    assert len(set(outs)) == 2 and all("Board" in x for x in outs)
