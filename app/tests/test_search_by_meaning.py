"""G12: search by meaning over chats and files, on this computer, with the matching passage shown.

The searches, their right answers and the scoring are in testkit/search_bench (set.yaml, bench.py). At 73fb768e the
search window answers 7 of the 50 with the passage shown: a chat must hold every word as typed, a file is matched by
its name only and a project's own files are not searched at all. No model and no network here: see _no_network."""
from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit" / "search_bench"))
import bench  # noqa: E402

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from meshpool_harness.ui import hub as HUB  # noqa: E402

DATA = bench.load()


def _home(mp, tmp: Path) -> Path:
    from meshpool_harness.agent import core
    mp.setenv("MESHPOOL_HOME", str(tmp / "home"))
    mp.setenv("MH_LEARN", "0")
    mp.setattr(A, "SESSIONS", tmp / "sessions")
    mp.setattr(core, "SESSIONS", tmp / "sessions")
    for name in ("LIVE", "_METAS", "_ROWS", "_RAW"):
        mp.setattr(A, name, {})
    mp.setattr(HUB, "_ART", {})
    C.ensure_home()
    A.list_dirty()
    return tmp


def _no_network(mp) -> list:
    tried = []

    def connect(self, address, *a):
        tried.append(address)
        raise OSError("the search must not use the network")
    mp.setattr(socket.socket, "connect", connect)
    return tried


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    """Every search of the set, asked once: {rows, nothing, agent, tried}."""
    from meshpool_harness import assistant as AS
    with pytest.MonkeyPatch.context() as mp:
        tmp = _home(mp, tmp_path_factory.mktemp("meaning"))
        bench.seed(A.SESSIONS, tmp / "work", DATA)
        A.list_dirty()
        tried = _no_network(mp)
        rows = bench.score(HUB.search, DATA)
        nothing = {q: bench.answers(HUB.search(q), DATA) for q in DATA["nothing"]}
        agent = {}
        for s in DATA["searches"]:
            if s["want"][0].startswith(("c-", "a-")):
                text = AS.search_chats(s["q"])
                agent[s["q"]] = any(bench.plain(p) in bench.plain(text) for p in s["passage"])
        yield {"rows": rows, "nothing": nothing, "agent": agent, "tried": tried}
    A.list_dirty()


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    _home(monkeypatch, tmp_path)
    bench.seed(A.SESSIONS, tmp_path / "work", DATA)
    A.list_dirty()
    yield tmp_path
    A.list_dirty()


def _chat(sid: str, title: str, *turns: str, updated: float | None = None, **meta) -> None:
    d = A.SESSIONS / sid
    d.mkdir(parents=True)
    msgs = [{"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(turns)]
    (d / "session.json").write_text(json.dumps(
        {"id": sid, "title": title, "workdir": str(d), "updated": updated or time.time(), "kind": "cowork",
         "harness": "meshpool-work", "model": "m", "messages": msgs}, ensure_ascii=False), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"kind": "cowork", "title": title, **meta}), encoding="utf-8")
    A.list_dirty()


def _items(q: str) -> list[dict]:
    return [it for g in HUB.search(q)["groups"] for it in g["items"]]


# ---------- the set itself ---------------------------------------------------------------------------------------------
def test_the_set_is_fair():
    """50 different searches, both languages, and each passage really is in its right answer."""
    ss = DATA["searches"]
    assert len(ss) == 50 and len({s["q"] for s in ss}) == 50
    assert sum(s["lang"] == "ar" for s in ss) >= 20 and sum(s["split"] == "held" for s in ss) >= 25
    text = {c["id"]: " ".join([c["title"], *c["turns"]]) for c in DATA["chats"]}
    text |= {f["id"]: " ".join(" ".join(map(str, t)) if isinstance(t, list) else t for t in f["text"]) for f in DATA["files"]}
    for s in ss:
        for p in s["passage"]:
            assert any(bench.plain(p) in bench.plain(text[w]) for w in s["want"]), (s["q"], p)


# ---------- the score --------------------------------------------------------------------------------------------------
# The least each part must reach, counted as "right answer in the first three of its group, with its passage shown".
# They leave room for what a small local method cannot know. Raise them when it does better; never lower one.
BARS = [("all", lambda s: True, 40),
        ("English", lambda s: s["lang"] == "en", 22),
        ("Arabic", lambda s: s["lang"] == "ar", 17),
        ("other forms and spellings", lambda s: s["kind"] == "form", 7),
        ("other words for the same thing", lambda s: s["kind"] == "meaning", 19),
        ("asked in one language, answered in the other", lambda s: s["kind"] == "across", 5),
        ("the answer is inside a file", lambda s: s["want"][0].startswith(("x-", "k-")), 10),
        ("held back while building", lambda s: s["split"] == "held", 17)]


@pytest.mark.parametrize("name,part,least", BARS, ids=[b[0] for b in BARS])
def test_searches_by_meaning_find_the_answer_and_show_it(scored, name, part, least):
    rows = [r for r in scored["rows"] if part(r)]
    good = [r for r in rows if r["shown"]]
    missed = "\n".join(f"  {r['q']} -> {r['want'][0]} (rank {r['rank']}, shows {r['snippet'][:60]!r})" for r in rows if not r["shown"])
    assert len(good) >= least, f"{name}: {len(good)} of {len(rows)}, needs {least}. Missed:\n{missed}"


def test_the_assistant_finds_earlier_chats_by_meaning_too(scored):
    """search_chats, the tool the assistant uses for "what did we decide about ...", has its own word matching."""
    got = scored["agent"]
    assert sum(got.values()) >= 29, f"{sum(got.values())} of {len(got)}. Missed: {[q for q, ok in got.items() if not ok]}"


def test_the_assistant_is_not_told_about_an_incognito_chat(seeded):
    """The window says "meshpool does not remember anything from this chat", but search_chats gave its text to any
    other chat. The person's own search window may still list it."""
    from meshpool_harness import assistant as AS
    _chat("c-private", "Private", "A private note.", "The violet heron nests in Ashgrove lane.", incognito=True)
    assert "heron nests" not in AS.search_chats("violet heron")


# ---------- what the word search does well must stay (these pass today) ----------------------------------------------
def test_the_exact_words_still_find_their_chat(scored):
    bad = [r["q"] for r in scored["rows"] if r["kind"] == "word" and r["want"][0].startswith(("c-", "a-")) and not r["shown"]]
    assert not bad, bad


def test_a_search_with_no_answer_says_so(scored):
    assert not {q: [a["id"] for a in got] for q, got in scored["nothing"].items() if got}


def test_searching_stays_on_this_computer(scored):
    assert scored["tried"] == []


def test_a_deleted_chat_and_a_removed_file_leave_no_text_behind(seeded):
    """Whatever the search keeps on disk forgets a deleted chat and a removed project file; a private (incognito)
    chat's words are never in it."""
    from meshpool_harness import project_store as PS
    _chat("c-private", "Private", "A private note.", "The violet heron nests in Ashgrove lane.", incognito=True)
    for q in ("paid annual leave", "gather in the car park", "violet heron"):
        HUB.search(q)
    A._purge("c-leave", force=True)
    pid = PS.list_projects()[0]["id"]
    PS.knowledge_remove(pid, "page-7.txt")
    A.list_dirty()
    assert not [i for i in _items("paid annual leave") if i["id"] == "c-leave"]
    assert not [i for i in _items("gather in the car park") if i["title"] == "page-7.txt"]
    kept = [p for p in (seeded / "home").rglob("*") if p.is_file()]
    for words in (b"24 days of paid annual leave", b"gather in the car park", b"violet heron nests"):
        assert not [str(p) for p in kept if words in p.read_bytes()], words


# ---------- order and noise --------------------------------------------------------------------------------------------
def test_a_small_word_in_a_summary_is_not_a_match(seeded):
    """"the landlord deposit" listed a dozen chats, newest first, because their one-line summaries hold "the"."""
    got = [i["id"] for i in _items("the landlord deposit") if i["kind"] == "chat"]
    assert got[:1] == ["c-lease"] and len(got) <= 4, got


def test_the_best_chat_comes_first_and_is_never_cut_by_newer_ones(seeded):
    """Results were in date order and cut at twelve, so the chat that is about the thing disappeared behind newer
    chats that only mention the words."""
    now = time.time()
    for i in range(14):
        _chat(f"c-noise{i:02}", f"Week {i + 1}", "Sum up the week.",
              f"Item {i}: the boiler was repaired and the painter came twice, on Monday and on Wednesday, for the hall. "
              "Someone also asked about the warranty for the lift.", updated=now - i * 60)
    _chat("c-boiler", "Boiler warranty", "How long is the boiler warranty?",
          "The boiler warranty runs for seven years and covers parts and labour.", updated=now - 86400 * 300)
    got = [i["id"] for i in _items("boiler warranty") if i["kind"] == "chat"]
    assert got[:1] == ["c-boiler"], got


# ---------- files ------------------------------------------------------------------------------------------------------
def test_a_file_is_found_by_a_word_inside_it(seeded):
    """Not even the exact words found a file: only its name was looked at, and a project's files not at all."""
    for q, name in (("sixty days written notice", "draft-v3.docx"), ("dark mode", "answers.csv"), ("unopened goods", "page-2.pdf"),
                    ("three rivals", "deck-final.pptx"), ("Hossam Adel", "suppliers.xlsx"), ("نقص المخزون", "تقرير.docx"),
                    ("handover", "handover.docx")):
        hit = next((i for i in _items(q) if i["title"] == name), None)
        assert hit, f"{q!r} did not find {name}: {[i['title'] for i in _items(q)]}"
        if name != "handover.docx":                         # the last one is found by its name
            assert bench.plain(q.split()[0]) in bench.plain(hit.get("snippet")), hit


def test_a_changed_file_is_found_by_its_new_words(seeded):
    f = seeded / "work" / "f-c" / "list.md"
    HUB.search("passport")
    f.write_text("# Before we leave\n\nSunscreen, swimsuit, snorkel.\n", encoding="utf-8")
    assert [i for i in _items("snorkel") if i["title"] == "list.md"]
    assert not [i for i in _items("adapter") if i["title"] == "list.md"]
