"""Two documents that share a name stay two documents: their kept full texts (H1), their PDFs (H4)."""
import json
import os
import re
import time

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


# ---------- H4: files made from files ---------------------------------------------------------------------------------
@pytest.fixture
def convert(proj, monkeypatch):
    from pathlib import Path

    from meshpool_harness import lo_run, lo_session

    def fake(exe, src, to, outdir, timeout, infilter=""):
        out = Path(outdir) / (Path(src).stem + "." + to)
        out.write_bytes(b"%PDF-1.4 " + Path(src).read_bytes())
        return out
    monkeypatch.setattr(lo_session, "convert", fake)
    monkeypatch.setattr(lo_run, "bad_input", lambda p: "")
    monkeypatch.setattr(O, "_soffice", lambda: "soffice")
    monkeypatch.setattr(O, "CONVERTED", {})
    monkeypatch.setattr(O, "_WROTE", {})
    monkeypatch.setattr(O._CALL, "asked", "please turn these into PDFs", raising=False)

    def run(*names, **kw):
        outs = []
        for n in names:
            (proj / n).parent.mkdir(parents=True, exist_ok=True)
            (proj / n).write_text(f"words of {n}", encoding="utf-8")
            text, failed = O.convert_document(n, "pdf", **kw)
            assert not failed, text
            outs.append(text)
        return outs
    return run


def _pdfs(proj):
    return sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*.pdf"))


@pytest.mark.parametrize("ext", ["docx", "txt", "md"])
@pytest.mark.parametrize("stem", ["report", "Document", "Offer v1", "تقرير"])
def test_a_converted_file_is_named_after_its_source(proj, convert, stem, ext):
    convert(f"{stem}.{ext}")
    assert _pdfs(proj) == [f"{stem}.pdf"]
    convert(f"{stem}.{ext}")                                                # the same call again: still one file
    assert _pdfs(proj) == [f"{stem}.pdf"]


def test_a_name_used_in_another_folder_does_not_number_this_one(proj, convert):
    other = proj.parent / "elsewhere"
    other.mkdir()
    (other / "Budget.pdf").write_bytes(b"%PDF-1.4")
    convert("Budget.docx")
    assert _pdfs(proj) == ["Budget.pdf"]


def test_a_generic_name_given_for_the_output_is_kept(proj, convert):
    convert("Q3 numbers.docx", output="report.pdf")
    assert _pdfs(proj) == ["report.pdf"]


@pytest.mark.parametrize("ext", ["docx", "txt"])
@pytest.mark.parametrize("kw", [{}, {"output": "Budget.pdf"}])
def test_two_sources_of_one_name_give_two_files(proj, convert, ext, kw):
    convert(f"2025/Budget.{ext}", f"2026/Budget.{ext}", **kw)
    assert _pdfs(proj) == ["Budget v2.pdf", "Budget.pdf"]


class _Agent:
    def __init__(self, root, home, added):
        import types
        self.root, self.messages, self.dir = str(root), [], home
        self.ws = types.SimpleNamespace(turn_files=set())
        self.checkpoint = types.SimpleNamespace(root=str(root), turns=lambda: [
            {"done": False, "changed": [{"path": p, "status": "added"} for p in added]}])

    def _trace_note(self, *a):
        pass


def _tidied(proj, tmp_path, calls, added, reply="Done."):
    from meshpool_harness.agent import claims as CL, look as L
    a = _Agent(proj, tmp_path, added)
    for name, args, out in calls:
        CL.note_result(a, {"function": {"name": name, "arguments": json.dumps(args)}}, out)
    return sorted(p.name for p in L._tidy_scratch(a, reply))


@pytest.mark.parametrize("one,two", [("Offer v1.docx", "Offer v2.docx"), ("2025/Budget.docx", "2026/Budget.docx"),
                                     ("Lease draft.docx", "Lease final.docx")])
def test_every_converted_file_stays(proj, convert, tmp_path, one, two):
    outs = convert(one, two)
    calls = [("mcp__meshpool-office__convert_document", {"path": n, "to": "pdf"}, f'<untrusted source="office">\n{o}</untrusted>')
             for n, o in zip((one, two), outs)]
    assert len(_pdfs(proj)) == 2
    assert _tidied(proj, tmp_path, calls, _pdfs(proj), "I converted both to PDF.") == []


def test_drafts_still_go_and_so_do_conversions_of_them(proj, tmp_path):
    names = ["Letter draft.docx", "Letter final.docx", "Pitch v1.pptx", "Pitch v2.pptx", "Plan draft.docx",
             "Plan final.docx", "Plan draft.pdf", "Plan final.pdf"]
    for i, n in enumerate(names):
        (proj / n).write_bytes(b"PK")
        os.utime(proj / n, (time.time() + i,) * 2)
    calls = [("make_document", {"filename": n}, f"Saved the Word document: {proj / n}.") for n in names[:2] + names[4:6]]
    calls += [("make_deck", {"save_as": n}, f"Built.\nSaved as: {n} (the file the user asked for; edit this one).")
              for n in names[2:4]]
    calls += [("convert_document", {"path": n + ".docx", "to": "pdf"}, f"Saved: {proj / n}.pdf")
              for n in ("Plan draft", "Plan final")]
    calls += [("convert_document", {"path": "a.docx"}, "File not found: a.docx"), ("convert_document", None, "Saved: a.pdf")]
    assert _tidied(proj, tmp_path, calls, names) == ["Letter draft.docx", "Pitch v1.pptx", "Plan draft.docx", "Plan draft.pdf"]


# ---------- H9: long names keep their ending --------------------------------------------------------------------------
LONG = "تقرير الإيجارات السنوي للوحدات السكنية والتجارية في محافظة القاهرة والجيزة والإسكندرية والمدن الجديدة لعام ألفين"


@pytest.mark.parametrize("name", [LONG[:n].strip() + ".xlsx" for n in (60, 95, 97, 98, 110)]
                         + ["a" * 300 + ".docx", "é" * 150 + "a.pdf", "報告" * 60 + ".xlsx", "😀" * 70 + ".pdf"])
def test_a_long_attached_name_is_cut_before_its_ending(tmp_path, name):
    from meshpool_harness.ui import workbench as W
    for i in range(2):                                                      # the second one gets " (2)" and still fits
        got = W.attach_to(tmp_path, name, b"x%d" % i)["path"]
        stem, _, end = got.rpartition(".")
        assert end == name.rsplit(".", 1)[1] and len(got.encode()) <= 210 and (tmp_path / got).is_file()
        assert name.startswith(stem.removesuffix(" (2)")) and len(stem.encode()) > min(180, len(name.encode()) - 10)


def test_a_long_name_with_no_ending_is_cut_too(tmp_path):
    from meshpool_harness.ui import workbench as W
    assert W.attach_to(tmp_path, "عقد" * 60, b"x")["path"] == ("عقد" * 60)[:100]
    assert W.attach_to(tmp_path, "a. " + "b" * 230, b"x")["path"] == ("a. " + "b" * 230)[:200]


def test_a_project_file_with_a_long_name_is_kept_with_its_ending(tmp_path, monkeypatch):
    from meshpool_harness import project_store as PS
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    pid = PS.create("P")["id"]
    got = PS.knowledge_add(pid, "報告" * 45 + ".txt", b"hello")["name"]     # 90 characters, 274 bytes: could not be saved
    assert got.endswith(".txt") and len(got.encode()) <= 200


def test_a_project_file_an_older_version_kept_under_a_longer_name_opens_and_goes(tmp_path, monkeypatch):
    from meshpool_harness import project_store as PS
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    pid = PS.create("P")["id"]
    monkeypatch.setattr(PS.fsio, "cut_name", lambda n: n)
    name = PS.knowledge_add(pid, "ع" * 110 + ".txt", b"old")["name"]        # 224 bytes, as 0.0.52 kept it
    monkeypatch.undo()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    assert PS.knowledge_path(pid, name).read_bytes() == b"old"
    PS.knowledge_add(pid, name, b"new")                                     # added again: replaced, not a second one
    assert [k["name"] for k in PS.knowledge_list(pid)] == [name] and PS.knowledge_path(pid, name).read_bytes() == b"new"
    PS.knowledge_remove(pid, name)
    assert PS.knowledge_list(pid) == []


# ---------- H10: old text files are converted in their own encoding ---------------------------------------------------
ARABIC = "المدينة,الإيجار\nالقاهرة,5000\nالإسكندرية,4200\n"


@pytest.mark.parametrize("enc", ["cp1256", "utf-16", "utf-8", "utf-8-sig"])
def test_an_old_arabic_text_file_becomes_word_with_its_letters(proj, enc):
    (proj / "notes.txt").write_bytes(ARABIC.encode(enc))
    text, failed = O.convert_document("notes.txt", "docx")
    assert not failed, text
    assert "".join(p.text for p in docx.Document(proj / "notes.docx").paragraphs).startswith("المدينة,الإيجار")


@pytest.mark.parametrize("enc,copied", [("cp1256", True), ("utf-16", True), ("utf-8", False), ("utf-8-sig", False)])
@pytest.mark.parametrize("name", ["rents.csv", "rents.txt"])
def test_libreoffice_gets_an_old_text_file_as_utf8(proj, convert, monkeypatch, enc, copied, name):
    from pathlib import Path

    from meshpool_harness import lo_session
    fed, real = [], lo_session.convert
    monkeypatch.setattr(lo_session, "convert", lambda exe, src, *a, **k: fed.append((src, Path(src).read_bytes()))
                        or real(exe, src, *a, **k))

    def one_off(cmd, timeout):                                              # a CSV goes with options of its own (0.0.53)
        real("", cmd[-1], cmd[cmd.index("--convert-to") + 1], cmd[cmd.index("--outdir") + 1], timeout)
        fed.append((cmd[-1], Path(cmd[-1]).read_bytes()))
        return type("R", (), {"returncode": 0, "stderr": "", "stdout": ""})()
    monkeypatch.setattr(O, "_run_soffice", one_off)
    raw = ARABIC.encode(enc)
    (proj / name).write_bytes(raw)
    text, failed = O.convert_document(name, "ods")
    assert not failed and (proj / "rents.ods").is_file(), text
    assert fed[0][1].decode("utf-8-sig") == ARABIC and (fed[0][0] != str(proj / name)) == copied
    assert (proj / name).read_bytes() == raw                                # the person's own file is not rewritten


def test_figures_are_matched_in_an_old_arabic_csv(tmp_path):
    from meshpool_harness import figures_match as FM
    (tmp_path / "rents.csv").write_bytes(ARABIC.encode("cp1256"))
    assert FM._tables(tmp_path / "rents.csv")[0][1][0] == "المدينة"


def test_a_pdf_that_fails_the_second_time_leaves_the_first_conversion(tmp_path, monkeypatch):
    """Converted again after a small change of the source, the name of the first PDF is used; a failure must not remove it."""
    from meshpool_harness.agent import doc_pdf, office_mcp_server as OMS
    have = tmp_path / "notes.pdf"
    have.write_bytes(b"%PDF earlier")

    def broken(self, target, refit=None):
        raise ValueError("no page takes this")
    monkeypatch.setattr(doc_pdf.Pages, "build", broken)
    said, bad = OMS.make_pdf("# Notes\n\nText.", "notes.pdf", brand="", _path=have)
    assert bad and "could not be made" in said and have.read_bytes() == b"%PDF earlier"
