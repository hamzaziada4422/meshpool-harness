"""Every file a turn made and kept gets a card (swarm brief, B2). Three lists of file types decided it, one after the
other: core/deliver.py DELIVERABLE (the "files" event), its OUT_RX (a file saved outside the chat's folder) and the
page's own PV_CARD_RX, which left out a zip even when the event had it."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import claims as CL  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402
from meshpool_harness.core import filecards as FC  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

NAMES = ["rename.py", "app.js", "Pricing.tsx", "style.css", "run.sh", "q.sql", "analysis.ipynb", "invite.ics", "contact.vcf",
         "email.eml", "subs.srt", "subs.vtt", "folder.tar.gz", "all.7z", "config.yaml", "feed.xml", "paper.tex", "stand.stl",
         "plan.dxf", "data.parquet", "voice.m4a", "clip.webm", "scan.tiff", "Dockerfile", "Makefile", "odd.unknownkind"]
OFFICE = ["template.potx", "macros.pptm"]


def _make(root: Path, name: str) -> Path:
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix in (".potx", ".pptm", ".pptx", ".zip"):
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
    else:
        p.write_bytes(b"x" * 20)
    return p


@pytest.mark.parametrize("name", NAMES + OFFICE)
def test_a_new_file_of_any_kind_is_delivered(tmp_path, name):
    before = DL.snapshot(tmp_path)
    _make(tmp_path, name)
    good, bad = DL.verified(DL.changed_since(before, tmp_path), tmp_path)
    assert [g["path"] for g in good] == [name] and not bad


@pytest.mark.parametrize("name", ["invite.ics", "folder.tar.gz", "rename.py"])
def test_a_file_saved_outside_the_folder_is_delivered_too(tmp_path, name):
    f = _make(tmp_path / "Downloads", name)
    evs = [{"type": "tool_end", "id": "1", "ok": True, "output": f"Saved {f}"}]
    root = tmp_path / "chat"
    root.mkdir()
    good, _ = DL.verified(DL.paths_in_events(evs, root), root)
    assert [g["abs"] for g in good] == [str(f.resolve())]


def test_lock_files_caches_and_folders_the_app_keeps_are_still_no_card(tmp_path):
    before = DL.snapshot(tmp_path)
    for n in ("~$deck.pptx", ".~lock.deck.pptx#", "node_modules/a/index.js", "__pycache__/a.cpython-312.pyc",
              ".meshpool/work/t1/diag.py", ".git/config"):
        _make(tmp_path, n)
    good, bad = DL.verified(DL.changed_since(before, tmp_path), tmp_path)
    assert (good, bad) == ([], [])


def test_two_versions_made_in_one_turn_are_both_the_persons(tmp_path):
    """The look gate (agent/look.py _tidy_scratch) moves the older one out of the folder altogether, to meshpool's own
    data, when the reply names neither."""
    made = [_make(tmp_path, n) for n in ("Letter v1.docx", "Letter v2.docx")]
    assert CL.stray_files(made, "Both letters are ready.", tmp_path) == []


def _event(root: Path, before, reply="", code=False):
    """The rows of the "files" event for what is in the folder now."""
    good, _ = DL.verified(DL.changed_since(before, root), root)
    DL.mark_new(good, before, 0.0)
    return FC.grouped(DL.for_cards(good, reply, before, code), before, root)


def _write(root: Path, **files):
    for n, text in files.items():
        p = root / n.replace("__", "/").replace("_dot_", ".")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def test_a_page_and_what_it_loads_are_one_card_and_the_rest_has_its_own(tmp_path):
    _write(tmp_path, logo_dot_svg="<svg/>")                                  # the person's own, from before
    before = DL.snapshot(tmp_path)
    _write(tmp_path, index_dot_html="<title>Rana&#39;s bakery</title><link href='css/main.css'><img src=logo.svg>"
           "<a href='Menu.docx'>Menu</a><script src='./js/app.js?v=1'></script><a href=https://x.test/a.js>x</a>",
           css__main_dot_css="body{background:url(../img/a%20b.png)}", js__app_dot_js="fetch('data.json')",
           data_dot_json="[]", notes_dot_txt="hi")
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "a b.png").write_bytes(b"x")
    with zipfile.ZipFile(tmp_path / "Menu.docx", "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    rows = _event(tmp_path, before)
    page = next(r for r in rows if r.get("files"))
    assert (page["path"], page["main"], page["name"]) == ("index.html", "index.html", "index.html")
    assert set(page["files"]) == {"index.html", "css/main.css", "js/app.js", "data.json", "img/a b.png", "logo.svg", "Menu.docx"}
    assert sorted(r["path"] for r in rows) == ["Menu.docx", "index.html", "notes.txt"]
    assert {r["path"] for r in FC.each(rows)} == set(page["files"]) | {"notes.txt"}
    assert all(Path(r["abs"]).is_file() for r in FC.each(rows))
    # Download all: one folder that opens on its own, and a second copy beside the first
    out = DL.save_folder_to_downloads(tmp_path, [tmp_path / f for f in page["files"]], page["folder"], tmp_path / "dl")
    assert out["name"] == "Rana s bakery" and (tmp_path / "dl" / out["name"] / "css" / "main.css").is_file()
    assert DL.save_folder_to_downloads(tmp_path, [tmp_path / "index.html"], "Rana s bakery", tmp_path / "dl")["name"] == "Rana s bakery (2)"
    assert not list((tmp_path / "dl").glob(".meshpool*"))


def test_a_new_folder_is_one_card_when_it_is_one_thing(tmp_path):
    before = DL.snapshot(tmp_path)
    _write(tmp_path, fx____init___dot_py="", fx__main_dot_py="x=1", fx__rates_dot_py="x=1", regions__a_dot_csv="1", regions__b_dot_csv="1")
    rows = {r["path"]: r for r in _event(tmp_path, before)}
    assert set(rows) == {"fx", "regions/a.csv", "regions/b.csv"} and rows["fx"]["main"] == "fx/main.py"
    _write(tmp_path, **{f"regions__{c}_dot_csv": "1" for c in "cdefgh"})
    rows = {r["path"]: r for r in _event(tmp_path, before)}
    assert set(rows) == {"fx", "regions"} and rows["regions"]["main"] == "" and len(rows["regions"]["files"]) == 8


def test_a_document_in_a_new_folder_keeps_its_own_card(tmp_path):
    """One card for tea_deck with a deck and its build script: no preview, no "Open in PowerPoint"."""
    before = DL.snapshot(tmp_path)
    _write(tmp_path, tea_deck__build_dot_py="1", Launch__index_dot_html="<p>hi", Launch__app_dot_js="1", kit__a_dot_py="1", kit__b_dot_py="1")
    for n in ("tea_deck/Tea.pptx", "Launch/Launch.pptx", "Launch/Memo.docx", *(f"letters/c{i}.docx" for i in range(8))):
        (tmp_path / n).parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(tmp_path / n, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
    rows = {r["path"]: r for r in _event(tmp_path, before)}
    assert set(rows) == {"tea_deck/Tea.pptx", "tea_deck/build.py", "Launch", "Launch/Launch.pptx", "Launch/Memo.docx", "kit", "letters"}
    assert not rows["tea_deck/Tea.pptx"].get("files") and rows["Launch"]["main"] == "Launch/index.html"
    assert len(rows["Launch"]["files"]) == 4 and len(rows["letters"]["files"]) == 8       # Download all takes the documents too


def test_a_folder_the_person_had_is_never_one_card(tmp_path):
    _write(tmp_path, site__old_dot_html="x")
    before = DL.snapshot(tmp_path)
    _write(tmp_path, site__a_dot_py="1", site__b_dot_py="1")
    assert sorted(r["path"] for r in _event(tmp_path, before)) == ["site/a.py", "site/b.py"]


def test_a_code_chat_shows_a_few_new_files_and_leaves_edits_to_the_diff(tmp_path):
    _write(tmp_path, app_dot_py="1", util_dot_py="1")
    before = DL.snapshot(tmp_path)
    _write(tmp_path, app_dot_py="22", tool_dot_py="1", README_dot_md="hi")
    assert sorted(r["path"] for r in _event(tmp_path, before, code=True)) == ["README.md", "tool.py"]
    assert sorted(r["path"] for r in _event(tmp_path, before)) == ["README.md", "app.py", "tool.py"]
    _write(tmp_path, **{f"m{i}_dot_py": "1" for i in range(4)})
    assert [r["path"] for r in _event(tmp_path, before, code=True)] == ["README.md"]


def test_a_script_left_in_the_temporary_folder_has_a_card_only_when_the_reply_says_so(tmp_path):
    root = tmp_path / "chat"
    root.mkdir()
    f = _make(tmp_path / "t", "probe.py")
    good, _ = DL.verified([str(f), str(_make(tmp_path / "meshpool-scratch-x1", "ops.py"))], root)
    DL.mark_new(good, {}, 1.0)
    assert DL.for_cards(good) == [] and [r["name"] for r in DL.for_cards(good, f"It is at {f}")] == ["probe.py"]


def test_the_steps_words_still_find_the_office_file(tmp_path):
    f = _make(tmp_path / "a.b smith", "deck.pptx")
    evs = [{"type": "tool_end", "ok": True, "output": f"Saved e.g. the deck to {f}\nCreated notes for x.y and z"}]
    assert [g["abs"] for g in DL.verified(DL.paths_in_events(evs, tmp_path), tmp_path)[0]] == [str(f)]


def test_download_all_takes_only_files_of_the_chats_folder(tmp_path, monkeypatch):
    from meshpool_harness.ui import files_api as FA
    monkeypatch.setattr(FA, "safe", lambda root, rel: (Path(root), (Path(root) / rel).resolve()))
    monkeypatch.setenv("MH_DOWNLOADS_DIR", str(tmp_path / "dl"))
    _write(tmp_path / "chat", index_dot_html="x")
    _write(tmp_path, secret_dot_txt="x")
    got = FA.save_downloads({"root": str(tmp_path / "chat"), "files": ["index.html", "../secret.txt"], "folder": "../../up"})
    assert got["files"] == 1 and Path(got["path"]).parent == tmp_path / "dl" and DL.is_delivered(got["path"])
    with pytest.raises(ValueError, match="gone"):
        FA.save_downloads({"root": str(tmp_path / "chat"), "files": ["no.html"], "folder": "x"})


def _cards(page, files):
    _fake_chat(page, "t-everyday", view={"workdir": page.app["work"]})
    return page.evaluate("""files => {
        applyEv({type: "user", text: "Make it", i: 0});
        for (const e of [{type: "assistant", text: "Done.", i: 1}, {type: "files", files, broken: [], missing: [], i: 2},
                         {type: "turn_end", i: 3}]) applyEv(e);
        return {cards: [...document.querySelectorAll('#col .pvcard .pvcm b')].map(b => b.getAttribute('title') || b.textContent),
                text: document.querySelector('#col').innerText};
    }""", files)


def _row(name, **more):
    return {"path": name, "name": name.split("/")[-1], "size": 9, "inside": True, "abs": "/x/" + name, "new": True, **more}


@pytest.mark.parametrize("name", ["Budget.xlsx", "bundle.zip", "folder.tar.gz", "invite.ics", "rename.py", "notes.txt", "data.json", "Dockerfile"])
def test_the_page_draws_a_card_for_every_file_the_server_sent(page, name):  # noqa: F811
    got = _cards(page, [_row(name)])
    assert len(got["cards"]) == 1 and name in got["text"], got
    assert page.errors == [], page.errors


def test_the_page_draws_one_card_for_a_website_with_download_all(page):  # noqa: F811
    site = [f"site/{n}" for n in ("index.html", "style.css", "app.js", "logo.svg")]
    got = _cards(page, [_row("site", main="site/index.html", files=site)])
    assert len(got["cards"]) == 1 and "Download all" in got["text"], got
    assert page.errors == [], page.errors


def test_download_all_sends_every_file_and_a_click_opens_the_page(page):  # noqa: F811
    site = [f"site/{n}" for n in ("index.html", "style.css")]
    _cards(page, [_row("site", main="site/index.html", files=site, folder="site")])
    got = page.evaluate("""async () => {
        const sent = [], was = window.fetch, op = window.openPreview; let opened = "";
        window.fetch = async (u, o) => { sent.push([String(u).split("?")[0], JSON.parse(o.body)]);
          return new Response(JSON.stringify({ok: true, name: "site", path: "/d/site"}), {headers: {"Content-Type": "application/json"}}); };
        window.openPreview = (r, p) => { opened = p; };
        document.querySelector('#col [data-pvset]').click(); document.querySelector('#col .pvset .pvcard').click();
        await new Promise(r => setTimeout(r, 50));
        window.fetch = was; window.openPreview = op; return {sent, opened}; }""")
    assert got["sent"][0][0] == "/api/fs/save_downloads" and got["sent"][0][1]["files"] == site, got
    assert got["opened"] == "site/index.html"
    assert "index.html" in page.evaluate("() => document.querySelector('#col .pvset small').textContent")


def test_more_than_six_files_are_one_click_away(page):  # noqa: F811
    got = _cards(page, [_row(f"part{i}.ics") for i in range(9)])
    assert len(got["cards"]) == 6 and "Show 3 more" in got["text"], got
    page.evaluate("() => document.querySelector('#col .pvmore').click()")
    assert page.evaluate("() => document.querySelectorAll('#col .pvcard').length") == 9
