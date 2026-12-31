"""G12: search by meaning over chats and files, on this computer, with the matching passage shown.

The searches, their right answers and the scoring are in testkit/search_bench (set.yaml, search_set.py). At 73fb768e the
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
import search_set as bench  # noqa: E402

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
    r, end = HUB.search(q), time.monotonic() + 60
    while r.get("left") and time.monotonic() < end:         # a busy computer reads the chats in more than one go; the window asks again too
        time.sleep(0.2)
        r = HUB.search(q)
    return [it for g in r["groups"] for it in g["items"]]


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


@pytest.mark.parametrize("q", ["coffe suplier", "Nestle suplier", "best suplier"])
def test_a_misspelt_word_beside_one_nobody_wrote_is_still_the_word(seeded, q):
    assert any(i["title"].startswith("suppliers") for i in _items(q)), q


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
    answered with the chat or, when there are no words, with one sentence that shows the right call, never with a crash."""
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
    for i in (0, 1, 3, 4):
        assert "Office move notes" in said[i] and not got[i].get("isError"), said[i]
    for i in (2, 5):
        assert '{"query": "office rent"}' in said[i] and got[i]["isError"], said[i]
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


# ---------- words as people type them ---------------------------------------------------------------------------------
@pytest.mark.parametrize("q,sid", [
    ("landlord's deposit", "c-lease"), ("landlord’s deposit", "c-lease"), ("landlord＇s deposit", "c-lease"), ("what's the landlord deposit", "c-lease"),
    ("don't tell O'Brien", "c-apo"), ("o'brien", "c-apo"), ("obrien", "c-apo"), ("brien", "c-apo"), ("manager’s salary", "c-apo"),
    ("orléans", "c-apo"), ("d'Orléans", "c-apo")])
def test_an_apostrophe_does_not_turn_the_search_off(seeded, monkeypatch, q, sid):
    """fts5 cut "landlord's" in two and refused the query, so the old word search answered, or nothing did."""
    from meshpool_harness.finder import index as I
    failed = []
    monkeypatch.setattr(I, "swallowed", lambda e, where: failed.append((where, e)))
    _chat("c-apo", "Salaries", "What does the manager earn?", "Do not say it: don't tell O'Brien. The manager's salary is 9,000. Then we visit l'Orléans.")
    assert sid in [i["id"] for i in _items(q)][:3], [i["title"] for i in _items(q)]
    assert not failed, failed


def test_the_assistant_finds_a_chat_by_a_word_with_an_apostrophe(seeded):
    from meshpool_harness import assistant as AS
    assert "Office move notes" in AS.search_chats("the landlord's deposit")


def test_no_letter_makes_the_database_refuse_the_search(seeded):
    """Letters the database's own word cutter does not know (New Tai Lue, Vedic), apostrophes, signs that unfold to several words."""
    from meshpool_harness.finder import index as I
    from meshpool_harness.finder import search as FS
    HUB.search("rent")
    odd = "'’＇ʼ\"*^:(){}-+.½Ⅳﷺ²ªßıİ\u19b0\u19c8\u1cf5\u1ce9\ue000\u200d\u0301ᾳ가が"
    with I.database() as db:
        for c in odd:
            for q in (c, f"ab{c}cd", f"{c}ab", f"ab{c}", f"ab {c} cd"):
                FS.passages(q, "cf", db)


UNSPACED = [("c-zh", "合同审查", "请帮我检查这份租赁合同的付款条款", ["租赁合同", "付款", "合同", "款", "租赁合同 付款"]),
            ("c-ja", "旅行の計画", "京都では金閣寺を訪れましょう", ["京都", "金閣寺", "寺", "訪れましょう"]),
            ("c-th", "ไทย", "นี่คือจดหมายลาออกของคุณ", ["ลาออก", "จดหมาย", "ออก", "คุณ"]),
            ("c-ko", "계약", "임대차계약서를 확인해 주세요", ["계약서", "임대차"]),
            ("c-hi", "अनुबंध", "मुझे किराया समझौता चाहिए", ["किराया", "समझौता"])]


@pytest.mark.parametrize("sid,title,text,asks", UNSPACED, ids=[u[0] for u in UNSPACED])
def test_words_inside_a_sentence_without_spaces_are_found(seeded, sid, title, text, asks):
    """The whole sentence was kept as one word, so only its beginning could be found."""
    from meshpool_harness import assistant as AS
    _chat(sid, title, "Note this.", text)
    for q in asks:
        hit = next((i for i in _items(q) if i["id"] == sid), None)
        assert hit and text in hit["snippet"] and "".join(hit["marks"]), (q, hit)
        assert text in AS.search_chats(q), q
    assert [i["marks"] for i in _items("租赁合同") if i["id"] == sid] in ([], [["租赁合同"]])


def test_other_words_in_the_same_script_are_not_an_answer(seeded):
    _chat("c-zh", "公司", "讨论", "我们讨论了公司的年假政策和办公室搬迁的时间表。员工每年有二十四天的带薪休假，经理需要提前两周批准。")
    _chat("c-th", "งาน", "x", "พนักงานทุกคนมีวันหยุดประจำปีสิบวันและต้องแจ้งผู้จัดการล่วงหน้าสองสัปดาห์ก่อนลาพักร้อน")
    assert [i["id"] for i in _items("员工带薪休假")] == ["c-zh"]                  # not word for word, and found
    for q in ("离婚协议", "机票价格", "ค่าเช่าบ้าน", "ตั๋วเครื่องบิน"):
        assert _items(q) == [], q


def test_a_word_where_a_long_line_without_spaces_is_cut_is_found_and_shown(seeded):
    from meshpool_harness.finder import index as I
    _chat("c-line", "长", "x", "春夏秋冬" * 129 + "春租赁合同" + "东南西北" * 200 + " end")
    hit = next(i for i in _items("租赁合同") if i["id"] == "c-line")
    assert "租赁合同" in hit["snippet"] and len(hit["snippet"]) < 260, hit
    assert all(len(t) <= 3 * I.PASSAGE for _, t in I.cut([("user", "字" * 5000)]))


@pytest.mark.parametrize("q", ["4090", "CD34", "5678", "username", "user", "service", "contractor", "guardkey", "haltestelle", "C++", "c#", "50%", "🎉", "½"])
def test_text_inside_a_longer_word_and_signs_are_found(seeded, q):
    """All of these were found before the search by meaning; "Nothing matches" was untrue."""
    from meshpool_harness import assistant as AS
    text = ("SKU AB12CD34 with an RTX4090Ti, phone 01012345678. Call getUserName in C++ or C#. The microservice of the subcontractor uses "
            "wireguardkey123 at the Straßenbahnhaltestelle 🎉 for 50% and ½ cup.")
    _chat("c-in", "Mixed", "Note this.", text)
    assert "c-in" in [i["id"] for i in _items(q)], q
    if q not in ("🎉",):                                     # the assistant's tool wants a letter or a digit
        assert "Mixed" in AS.search_chats(q), q


def test_a_joined_file_name_is_found_by_each_of_its_words(seeded):
    (seeded / "work" / "f-c" / "myPhotoAlbum.md").write_text("x\n", encoding="utf-8")
    f = A.SESSIONS / "c-photo"
    _chat("c-photo", "Pictures", "Make it.", "Done.")
    d = json.loads((f / "session.json").read_text(encoding="utf-8")) | {"workdir": str(seeded / "work" / "f-c")}
    d["messages"][1:1] = [{"role": "assistant", "content": "", "tool_calls": [{"id": "w", "type": "function", "function":
                           {"name": "write_file", "arguments": json.dumps({"path": "myPhotoAlbum.md"})}}]},
                          {"role": "tool", "tool_call_id": "w", "content": "Saved"}]
    (f / "session.json").write_text(json.dumps(d), encoding="utf-8")
    A.list_dirty()
    for q in ("photo", "album", "photo album", "photoalbum"):
        assert "myPhotoAlbum.md" in [i["title"] for i in _items(q)], q


def test_a_word_of_its_own_comes_before_the_same_letters_inside_another(seeded):
    now = time.time()
    _chat("c-sub", "Hall", "x", "The subcontractor painted the hall.", updated=now + 50)
    _chat("c-con", "Roof", "x", "The contractor fixed the roof.", updated=now - 5000)
    got = [i["id"] for i in _items("contractor") if i["kind"] == "chat"]
    assert got.index("c-con") < got.index("c-sub"), got
    _chat("c-cur", "Tide", "x", "The current is strong today.")
    assert "c-cur" not in [i["id"] for i in _items("rent")]              # short, and others wrote the word itself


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


def test_a_recording_is_never_sent_off_and_a_sentence_about_a_file_is_not_its_text(tmp_path, monkeypatch):
    """The reader sends sound and video to the model service, and answers "save it as .docx" for a file it cannot read:
    search asks for neither."""
    from meshpool_harness import docread, transcribe
    from meshpool_harness.finder import index as FI
    asked, read = [], {}
    monkeypatch.setattr(transcribe, "transcribe", lambda p, **k: asked.append(p.name) or "the words that were said")
    for name in ("call.mp3", "meeting.mp4", "photo.webp", "old.doc"):
        (tmp_path / name).write_bytes(b"\xd0\xcf\x11\xe0 not really one")
        read[name] = FI._file_text(tmp_path / name)
    assert not asked and not any(read.values()), (asked, read)
    assert isinstance(docread._extract(tmp_path / "old.doc", 1000, None, None, "auto", "never"), docread.Unread)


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


# ---- a long chat that was shortened ----------------------------------------------------------------------------------
def _shortened(sid: str, *more: str, **meta) -> None:
    """A chat whose saved conversation holds a summary of its beginning, while its page still shows all of it."""
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent import compaction as K
    said = ["Track the towel orders.", "Noted.", "The quarry in Penhallow quotes 3700 for slate.", "Kept.",
            "محجر الرخام في أسوان طلب ١٢٥٠٠ جنيه", "Noted, 12,500.", "Go on.", "All done."]
    _chat(sid, "Orders", said[0], said[1], *said[-2:], *more, **meta)
    f = A.SESSIONS / sid / "session.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["messages"][2:2] = [{"role": "user", "content": K.MARK + " to save space.]\nSome sums about a xylophone.\n[End of summary.]"}]
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    SS.TranscriptLog(f.parent).append([{"type": "assistant" if i % 2 else "user", "text": t} for i, t in enumerate(said)])
    A.list_dirty()


def test_what_the_page_of_a_shortened_chat_still_shows_is_found(seeded, monkeypatch):
    import sqlite3
    from meshpool_harness import assistant as AS
    from meshpool_harness import session_store as SS
    from meshpool_harness.finder import index as I
    _shortened("c-short", "And the gazebo?", "Ordered in the terminal.")         # the last two were said in the terminal
    _shortened("c-hidden", incognito=True)
    _shortened("sub-1")

    def look(asks: tuple) -> None:
        for q in asks:
            assert [i["id"] for i in _items(q) if i["id"][:2] in ("c-", "su")] == ["c-short"], q
        assert not [i for i in _items("xylophone") if i.get("id") == "c-short"]        # meshpool's own summary is nobody's words
        assert "Penhallow" in AS.search_chats("Penhallow slate") and "xylophone" not in AS.search_chats("Penhallow slate")
    look(("Penhallow slate", "محجر أسوان", "gazebo"))
    assert b"Penhallow" in I.file().read_bytes()
    SS.TranscriptLog(A.SESSIONS / "c-short").append([{"type": "user", "text": "A periwinkle door, please."}])
    look(("periwinkle", "Penhallow slate"))                                    # the page alone went on

    def broken():
        raise sqlite3.OperationalError("no such module: fts5")
    monkeypatch.setattr(I, "_open", broken)
    look(("Penhallow slate", "periwinkle door", "gazebo"))                     # and word for word, without an index


def test_a_chat_too_long_for_its_page_keeps_its_first_messages_in_the_search(seeded):
    from meshpool_harness import session_store as SS
    from meshpool_harness.finder import index as I
    _chat("c-long", "Long", "The first rule is teal.", "Yes.", "More.", "Fine.")
    SS.TranscriptLog(A.SESSIONS / "c-long").append([{"type": "user", "text": "More."}, {"type": "assistant", "text": "Fine."}])
    d = A.SESSIONS / "c-long"
    assert [t for _, t in I.chat_parts(d, SS.read(d))] == ["The first rule is teal.", "Yes.", "More.", "Fine."]


def test_what_was_said_in_the_terminal_between_two_messages_of_the_page_stays_in_the_search(seeded):
    from meshpool_harness import session_store as SS
    from meshpool_harness.finder import index as I
    _chat("c-mid", "Mixed", "Page one.", "Ok.", "The terminal says kumquat.", "Ok.", "Page two.", "Done.", "Persimmon too.", "Ok.")
    d = A.SESSIONS / "c-mid"
    SS.TranscriptLog(d).append([{"type": t, "text": x} for t, x in (("user", "Page one."), ("assistant", "Ok."), ("user", "Page two."), ("assistant", "Done."))])
    A.list_dirty()
    assert [t for _, t in I.chat_parts(d, SS.read(d))] == ["Page one.", "Ok.", "The terminal says kumquat.", "Page two.", "Done.", "Persimmon too."]
    for q in ("kumquat", "persimmon"):
        assert [h["id"] for h in A.search(q)] == ["c-mid"]
