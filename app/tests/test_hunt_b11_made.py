"""A customer's office, round 11: what counts as a file of the reply (core/deliver.py)."""
import pytest

from meshpool_harness.core import deliver as DL

LETTERS = ("Flu letter A.pdf", "Flu letter B.pdf")
ONE = "All letters.pdf has all of them to print."


def _step(name, said, output="[exit 0]", n=0):
    return [{"type": "tool_start", "id": n, "name": name, "summary": said}, {"type": "tool_end", "id": n, "name": name, "ok": True, "output": output}]


def _told(root, *then, reply=ONE, first=()):
    """The files the person hears about after two letters were made and `then` was run."""
    (root / "All letters.pdf").write_bytes(b"%PDF-1.4\n" + b"x" * 3000)
    evs = [*first, *(e for i, f in enumerate(LETTERS) for e in _step("convert_document", f[:-4] + ".docx", f"Saved: {root}/{f}", i + 1)), *then]
    good, bad = DL.verified([*DL.paths_in_events(evs, root), "All letters.pdf"], root)
    return [b["path"].rsplit("/", 1)[-1] for b in DL.still_broken(bad, evs, root, good, reply, "each their own letter, and all in one pdf to print")]


@pytest.mark.parametrize("command", [
    "rm Flu*.pdf", 'pdfunite Flu*.pdf "All letters.pdf" && rm Flu*.pdf', 'for f in Flu*.pdf; do rm "$f"; done', "find . -name 'Flu*.pdf' -delete",
    "python -c \"import glob,os; [os.remove(f) for f in glob.glob('Flu letter *.pdf')]\"", "Remove-Item Flu*.pdf", "mv Flu*.pdf /tmp/x/",
    'rm "Flu letter "*.pdf', "rm Flu\\ letter\\ {A,B}.pdf", "ls | grep Flu | xargs -d '\\n' rm", "rm -f ./*.pdf",
    "rm Flu\\ letter\\ [AB].pdf", "for i in A B; do rm \"Flu letter $i.pdf\"; done", "python - <<X\nfor i in 'AB':\n    os.remove(f'Flu letter {i}.pdf')\nX",
    "python - <<X\nfor f in os.listdir('.'):\n    if f.startswith('Flu'):\n        os.remove(f)\nX", "cmd /c del Flu*.pdf",
])
def test_files_made_on_the_way_and_removed_by_a_pattern_are_no_loss(tmp_path, command):
    assert _told(tmp_path, *_step("exec_command", command, n=9)) == []


def test_a_file_that_was_lost_is_still_told(tmp_path):
    rm = _step("exec_command", "rm Flu*.pdf", n=9)
    for other in ("mv notes.txt old.txt", "rm Draft*.pdf", "rm -rf build/*", "python -c \"df = df.rename(columns={'a': n}); os.remove('x.txt')\"", "echo rm $x",
                  'TMP=$(mktemp -d); python x.py; rm -rf "$TMP"', "rm -rf $TMPDIR/work", "python - <<X\nn = 2 * 3\ntmp = 'a.tmp'\nos.unlink(tmp)\nX",
                  "python -c 'os.replace(tmp, dest)'", "mv $a $b", "python - <<X\nfor p in made:\n    p.unlink()\nX", 'rm "$x.pdf"', 'rm -rf "$TMP"/*'):
        assert _told(tmp_path, *_step("exec_command", other, n=9)) == list(LETTERS), other      # it removed something else
    assert _told(tmp_path) == list(LETTERS)                                                     # nobody of this turn removed it
    assert _told(tmp_path, first=rm) == list(LETTERS)                                           # the folder was emptied before they were made
    assert _told(tmp_path, *rm, reply="I made Flu letter A.pdf and the rest.") == [LETTERS[0]]  # the answer promises it
    assert _told(tmp_path, *rm, reply='The letters are "Flu letter A" and "Flu_letter_B".') == list(LETTERS)


@pytest.mark.parametrize("tool", ["mcp__browser__view_output", "view_output", "mcp__meshpool_browser__view_output"])
def test_the_pages_view_output_drew_are_no_files_of_the_reply(tmp_path, tool):
    views, chat = tmp_path / "views", tmp_path / "chat"
    views.mkdir()
    chat.mkdir()
    shots = [views / "Form-2fe5b3-p01.png", views / "site-2fe5b3-p01.png"]
    for p in [*shots, chat / "chart.png"]:
        p.write_bytes(b"\x89PNG....")
    looked = [*_step(tool, "Form.pdf", f"Form.pdf: 1 page in all.\nPictures saved: {shots[0]}\n[page 1 of 1] Saved as Old form.pdf", 1),
              *_step(tool, "index.html", f"index.html: one page.\nPictures saved: {shots[1]}", 2)]
    assert DL.paths_in_events(looked, chat) == [] and DL._written_names(looked) == {}
    for e in looked:                                             # an agent whose end of a step has no name
        e.pop("name") if e["type"] == "tool_end" else None
    assert DL.paths_in_events(looked, chat) == []
    drawn = _step("exec_command", "python chart.py", "Pictures saved: chart.png", 3)            # the model's own script
    assert DL.paths_in_events([*looked, *drawn], chat) == ["chart.png"]


@pytest.mark.parametrize("command, gone", [
    ("mv notes.txt out/", False), ("python -c \"import shutil; shutil.move('notes.txt', 'out')\"", False), ("bash -lc 'mv notes.txt out/'", False),
    ("rm out/notes.txt", False), ("mkdir -p out; rm -rf \"$TMP\"", False), ("mv out old", True), ("rm -r ./out/", True), ("mv out/* old/", True),
    ("python -c \"import shutil; shutil.rmtree('out')\"", True)])
def test_what_is_moved_into_a_folder_does_not_remove_what_is_in_it(command, gone):
    assert DL._removed("out/Board memo.docx", command) is gone
