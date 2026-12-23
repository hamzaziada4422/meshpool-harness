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
BARS = [("all", lambda s: True, 45),
        ("English", lambda s: s["lang"] == "en", 22),
        ("Arabic", lambda s: s["lang"] == "ar", 17),
        ("other forms and spellings", lambda s: s["kind"] == "form", 7),
        ("other words for the same thing", lambda s: s["kind"] == "meaning", 19),
        ("asked in one language, answered in the other", lambda s: s["kind"] == "across", 5),
        ("the answer is inside a file", lambda s: s["want"][0].startswith(("x-", "k-")), 10),
        ("held back while building", lambda s: s["split"] == "held", 20)]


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
    other chat."""
    from meshpool_harness import assistant as AS
    _chat("c-private", "Private", "A private note.", "The violet heron nests in Ashgrove lane.", incognito=True)
    assert "heron nests" not in AS.search_chats("violet heron")


def test_an_incognito_chat_is_never_found_by_the_person_either(seeded):
    """Not by its words, its name, the files it made or the word for word search, and not listed under Recents."""
    from meshpool_harness.finder import index as I
    d = seeded / "work" / "c-private"
    d.mkdir()
    (d / "zeppelin.md").write_text("Marmalade for the aardvark.\n", encoding="utf-8")
    _chat("c-private", "Zeppelin plans", "A private note.", "The violet heron nests in Ashgrove lane.", incognito=True)
    f = A.SESSIONS / "c-private" / "session.json"
    data = json.loads(f.read_text(encoding="utf-8")) | {"workdir": str(d)}
    data["messages"][1:1] = [{"role": "assistant", "content": "", "tool_calls": [{"id": "w", "type": "function", "function":
                              {"name": "write_file", "arguments": json.dumps({"path": "zeppelin.md"})}}]},
                             {"role": "tool", "tool_call_id": "w", "content": "Saved"}]
    f.write_text(json.dumps(data), encoding="utf-8")
    A.list_dirty()
    assert any(a["name"] == "zeppelin.md" for a in HUB.artifacts()["artifacts"])       # it does make a file
    for q in ("violet heron", "zeppelin", "marmalade", "zep", ""):
        assert not [i for i in _items(q) if "c-private" in (i["id"], i.get("session_id")) or i["title"] == "zeppelin.md"], q
    assert A.search("violet heron") == []
    assert b"heron" not in I.file().read_bytes()


def test_the_chat_that_asks_is_not_its_own_answer(seeded):
    """The question just typed is saved in the chat that asks, and matched itself better than any earlier chat."""
    from meshpool_harness import assistant as AS
    _chat("c-now", "What did we say about the office rent?", "What did we say about the office rent, the monthly rent of the office?")
    assert "c-now" in [i["id"] for i in _items("monthly rent of the office")]
    text = AS.search_chats("monthly rent of the office", this_chat="c-now")
    assert "What did we say" not in text and "18 ألف" in text, text


def test_a_weak_model_calls_the_tool_wrongly_and_still_gets_an_answer(seeded):
    """The real tool process: the words under a wrong name, no words, the words as a list, the same call twice. Each is
    answered with the chat or with one sentence that shows the right call, never with a crash."""
    import subprocess
    calls = [{"query": "office rent"}, {"q": "office rent"}, {}, {"query": ["office", "rent"]}, {"query": "office rent"}, {"query": "?"},
             {"query": "guitar lessons"}]
    ask = [{"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "search_chats", "arguments": a}} for i, a in enumerate(calls)]
    env = dict(__import__("os").environ, MH_RUNS_DIR=str(seeded), PYTHONPATH=str(Path(A.__file__).resolve().parents[2]))
    with subprocess.Popen([sys.executable, "-m", "meshpool_harness.agent.assistant_mcp_server"], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding="utf-8") as p:
        got = {}
        for m in ask:
            p.stdin.write(json.dumps(m) + "\n")
            p.stdin.flush()
            r = json.loads(p.stdout.readline())
            got[r["id"]] = r["result"]
        p.stdin.close()
    said = [got[i]["content"][0]["text"] for i in range(len(calls))]
    for i in (0, 4):
        assert "Office move notes" in said[i] and not got[i].get("isError"), said[i]
    for i in (1, 2, 5):
        assert '{"query": "office rent"}' in said[i] and got[i]["isError"], said[i]
    assert "must be text" in said[3] and got[3]["isError"], said[3]
    assert said[6].startswith("No earlier chats matched."), said[6]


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


def test_a_deleted_project_takes_its_words_along(seeded):
    from meshpool_harness import project_store as PS
    from meshpool_harness.finder import index as I
    assert _items("guest wifi password")
    PS.delete(PS.list_projects()[0]["id"])
    assert b"guest wifi password" not in I.file().read_bytes()
    assert not [i for i in _items("guest wifi password") if i["title"] == "desk.txt"]


def test_a_damaged_index_is_made_again(seeded):
    from meshpool_harness.finder import index as I
    assert _items("wireguard port")
    I.file().write_bytes(b"not a database " * 4000)
    assert [i["id"] for i in _items("wireguard port")][:1] == ["c-wg"]


def test_without_an_index_the_search_goes_word_by_word(seeded, monkeypatch):
    """A full or read only disk, or a Python without fts5."""
    import sqlite3
    from meshpool_harness import assistant as AS
    from meshpool_harness.finder import index as I

    def broken():
        raise sqlite3.OperationalError("no such module: fts5")
    monkeypatch.setattr(I, "_open", broken)
    assert [i["id"] for i in _items("wireguard port")] == ["c-wg"]
    assert "51820" in AS.search_chats("wireguard port")


def test_a_first_search_over_many_chats_answers_soon_and_the_rest_follows(seeded):
    """The first search after an update: the newest chats at once, how many are left, and the older ones in the
    background."""
    from meshpool_harness.finder import index as I
    now = time.time()
    for i in range(150):
        _chat(f"c-many{i:03}", f"Diary {i}", "Write my diary.", ("We walked by the canal and fed the ducks. " * 30 + "\n\n") * 6, updated=now - 10 ** 6 - i)
    _chat("c-old", "Old one", "Note this.", "The pelican statue stands in Mill Street.", updated=now - 10 ** 7)
    I.listing()
    t0 = time.monotonic()
    left = I.refresh(I.listing(), A.SESSIONS, 0.05)
    assert left > 0 and time.monotonic() - t0 < 3
    end = time.monotonic() + 60
    while HUB.search("pelican statue")["left"] and time.monotonic() < end:
        time.sleep(0.2)
    assert [i["id"] for i in _items("pelican statue")] == ["c-old"]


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


def test_one_word_of_a_chat_does_not_answer_two_of_the_search(seeded):
    """"why are clients leaving us" put every chat with the word client first, because "client" counted for both."""
    got = [i["id"] for i in _items("why are clients leaving us") if i["kind"] == "chat"]
    assert "c-churn" in got[:3] and "c-rain" not in got[:3], got


def test_a_search_for_one_city_is_not_a_search_for_its_country(seeded):
    chats = [i["id"] for i in _items("hotel in Aswan") if i["kind"] == "chat"]
    assert chats[:1] == ["a-aswan"], chats
    assert "c-istanbul" in [i["id"] for i in _items("hotel in Turkey")]


def test_the_first_letters_already_find_a_name(seeded):
    for q, sid in (("tr", "c-istanbul"), ("invo", "c-inv"), ("خط", "a-ramadan")):
        assert sid in [i["id"] for i in _items(q)], q


def test_thirty_fresh_searches(seeded):
    """Written after the word lists were done (see set.yaml): the honest number. Raise it when it does better."""
    rows = [bench.score_one(s, HUB.search(s["q"]), DATA) for s in DATA["fresh"]]
    assert sum(r["shown"] for r in rows) >= 21, [r["q"] for r in rows if not r["shown"]]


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


def test_a_project_file_opens_from_search_and_an_edit_reaches_the_project(seeded):
    """Its folder was not one the page may open. Text opens in the editor, so what is saved there must also be what the
    project's chats are given."""
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui import files_api as FA
    from meshpool_harness.ui import workbench as W
    it = next(i for i in _items("guest wifi password") if i["title"] == "desk.txt")
    assert it["where"] == "Nile Homes" and W.check_root(it["root"]).is_dir()
    text = FA.read(it["root"], it["path"])
    FA.save({"root": it["root"], "path": it["path"], "text": "The guest wifi password is on the blue card.", "sha": text["sha"]})
    assert "blue card" in PS.knowledge_context(it["project_id"], "wifi")
    assert [i for i in _items("blue card") if i["title"] == "desk.txt"]
    for bad in (Path(it["root"]).parent, PS.root()):
        with pytest.raises(ValueError):
            W.check_root(str(bad))
