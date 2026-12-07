"""A ChatGPT or Claude export in a few clicks: the whole history becomes searchable threads and a short list of facts for
the review tray, with progress, no duplicates when run twice, and one-step undo. No network, no model (a stub stands in)."""
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mp"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "mp" / "runs"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    (tmp_path / "user").mkdir()
    (tmp_path / "mp").mkdir()
    return tmp_path


def _node(nid, parent, role, text):
    return {"id": nid, "parent": parent, "children": [], "message": {
        "author": {"role": role}, "recipient": "all", "content": {"content_type": "text", "parts": [text]}, "metadata": {}}}


def _gpt_conv(i, said):
    mapping = {"root": {"id": "root", "parent": None, "children": [], "message": None}}
    prev = "root"
    for j, t in enumerate(said):
        mapping[f"u{j}"] = _node(f"u{j}", prev, "user", t)
        mapping[f"a{j}"] = _node(f"a{j}", f"u{j}", "assistant", "Sure.")
        prev = f"a{j}"
    return {"title": f"Chat {i}", "create_time": 1700000000.0 + i, "update_time": 1700000100.0 + i,
            "conversation_id": f"c-{i}", "current_node": prev, "mapping": mapping}


def gpt_zip(path, extra=None):
    convs = [_gpt_conv(1, ["My name is Dana Reyes. I work at Northwind Traders.", "Please always cite sources for numbers."]),
             _gpt_conv(2, ["I'm a product manager and I live in Lisbon.", "Always cite sources for numbers, please."]),
             _gpt_conv(3, ["How do I boil an egg?"])]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("conversations.json", json.dumps(convs))
        z.writestr("user.json", "{}")
        z.writestr("chat.html", "<html></html>")
        for n, body in (extra or {}).items():
            z.writestr(n, body)
    return str(path)


def claude_zip(path):
    conv = {"uuid": "u-1", "name": "Memo", "created_at": "2026-03-01T10:00:00Z", "updated_at": "2026-03-02T10:00:00Z",
            "chat_messages": [{"sender": "human", "text": "I'm a data scientist.", "content": []},
                              {"sender": "assistant", "text": "", "content": [{"type": "text", "text": "Ok."}]}]}
    proj = {"name": "Research", "prompt_template": "Be brief and cite sources.", "docs": []}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("conversations.json", json.dumps([conv]))
        z.writestr("projects.json", json.dumps([proj]))
        z.writestr("users.json", "[]")
        z.writestr("memories.json", json.dumps(["Prefers metric units", "Works in finance"]))
    return str(path)


def test_deterministic_facts_use_the_whole_history(home):
    from meshpool_harness import chat_import as CI
    from meshpool_harness import memory_distill as MD
    z = zipfile.ZipFile(gpt_zip(home / "g.zip"))
    convs = CI.parse_chatgpt(CI._all_json(z, r"conversations(-\d+)?\.json"))
    facts = MD.deterministic_facts(convs)
    low = " | ".join(facts).lower()
    assert "dana reyes" in low and "northwind traders" in low and "lisbon" in low and "product manager" in low
    assert sum("cite sources" in f.lower() for f in facts) == 1        # said in two chats: kept once
    assert not any("egg" in f.lower() for f in facts)


def test_one_off_preference_and_questions_are_not_facts(home):
    from meshpool_harness import memory_distill as MD
    convs = [{"messages": [{"role": "user", "content": "Always use bullet points here? What is my name is not asked."},
                           {"role": "user", "content": "Never mind that."}]}]
    assert MD.deterministic_facts(convs) == []


def test_run_imports_threads_facts_and_memory_file_with_progress(home):
    from meshpool_harness import chat_import as CI
    from meshpool_harness import import_job as IJ
    from meshpool_harness import memstore as MS
    seen = []
    orig = IJ.set_status
    IJ.set_status = lambda *a, **k: (seen.append(a[:2]), orig(*a, **k))[1]
    try:
        r = IJ.run(claude_zip(home / "c.zip"), use_model=False, remove=False)
    finally:
        IJ.set_status = orig
    assert r["kind"] == "claude" and r["counts"]["imported"] == 1 and r["counts"]["memory_file"] == 2
    assert r["skills"] and r["counts"]["skills"] == 1
    assert {"reading", "chats", "projects", "memory", "done"} <= {p for _, p in seen if p} | {a for a, _ in seen}
    texts = [f["text"] for f in MS.facts()]
    assert "Prefers metric units" in texts and any("data scientist" in t for t in texts)
    assert all(f["status"] == "pending" for f in MS.facts())
    assert CI.context_status()["state"] == "done" and IJ.history()[0]["id"] == r["id"]


def test_importing_twice_adds_nothing(home):
    from meshpool_harness import import_job as IJ
    from meshpool_harness import memstore as MS
    p = gpt_zip(home / "g.zip")
    a = IJ.run(p, use_model=False, remove=False)
    n = len(MS.facts())
    b = IJ.run(p, use_model=False, remove=False)
    assert a["counts"]["imported"] == 3 and b["counts"]["imported"] == 0 and b["counts"]["skipped"] == 3
    assert len(MS.facts()) == n and b["counts"]["memory"] == 0


def test_model_pass_reads_every_batch_and_a_failure_keeps_the_rest(home, monkeypatch):
    from meshpool_harness import import_job as IJ
    from meshpool_harness import memory_distill as MD
    calls = []

    class Client:
        def chat(self, **kw):
            calls.append(kw["messages"][1]["content"])
            if len(calls) == 2:
                raise RuntimeError("boom")
            return {"choices": [{"message": {"content": f"## About me\n- Runs the {len(calls)}th bakery in Porto\n"}}]}
    monkeypatch.setattr(MD, "BATCH_CHARS", 120)                 # force several batches from a small export
    r = IJ.run(gpt_zip(home / "g.zip"), use_model=True, client=Client(), remove=False)
    assert len(calls) == 3 and r["counts"]["model_calls"] == 2 and r["counts"]["notes"] == 1
    assert any("bakery" in c for c in [f["text"] for f in __import__("meshpool_harness.memstore", fromlist=["x"]).facts()])
    assert "Chat 3" in "".join(calls) and "Chat 1" in "".join(calls)        # the whole history was offered


def test_undo_removes_threads_pending_facts_and_skills(home):
    from meshpool_harness import chat_import as CI
    from meshpool_harness import import_job as IJ
    from meshpool_harness import memstore as MS
    from meshpool_harness import skills as SK
    r = IJ.run(claude_zip(home / "c.zip"), use_model=False, remove=False)
    keep = MS.get(r["memory"][0])
    MS.confirm(keep["id"])                                              # the person confirmed one: undo leaves it
    out = IJ.undo(r["id"])
    assert out["chats"] == 1 and out["skills"] == 1 and out["kept"] == 1 and out["memory"] == len(r["memory"]) - 1
    assert not CI._existing() and MS.get(keep["id"]) and IJ.history() == []
    assert not (SK.folder() / r["skills"][0]).exists()
    with pytest.raises(ValueError):
        IJ.undo(r["id"])


def test_start_refuses_a_wrong_file_and_cleans_up(home):
    from meshpool_harness import import_job as IJ
    bad = home / "x.zip"
    bad.write_bytes(b"nope")
    with pytest.raises(ValueError, match="not a .zip"):
        IJ.start(str(bad))
    assert not bad.exists()
    z = home / "y.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("readme.txt", "x")
    with pytest.raises(ValueError, match="does not look like"):
        IJ.start(str(z))
    assert not z.exists()


def test_start_runs_in_the_background_and_reports_done(home, monkeypatch):
    from meshpool_harness import chat_import as CI
    from meshpool_harness import import_job as IJ
    monkeypatch.setattr(IJ, "run", lambda path, use_model=True, job="": (CI.context_status(), IJ.set_status("done", "done", 1, 1, job=job)))
    r = IJ.start(gpt_zip(home / "g.zip"))
    assert r["started"] and r["kind"] == "chatgpt"
    for _ in range(100):
        if CI.context_status().get("state") == "done":
            break
        time.sleep(0.05)
    assert CI.context_status()["state"] == "done"


def _web(home, monkeypatch):
    import json as _j
    import threading
    import urllib.error
    import urllib.request

    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import server as SV
    monkeypatch.setattr(A, "SESSIONS", home / "mp" / "runs" / "sessions")
    httpd = SV._Server(("127.0.0.1", 0), SV.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None, raw=None):
        data = raw if raw is not None else (None if body is None else _j.dumps(body).encode())
        req = urllib.request.Request(base + path, data=data, headers={
            "X-Meshpool-Token": SV.TOKEN, "Content-Type": "application/zip" if raw is not None else "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, _j.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _j.loads(e.read())
    return httpd, call


def test_server_job_upload_progress_history_and_undo(home, monkeypatch):
    httpd, web = _web(home, monkeypatch)
    try:
        st, r = web("/api/import-file?job=1&model=0", raw=open(gpt_zip(home / "g.zip"), "rb").read())
        assert st == 200 and r["started"] and r["kind"] == "chatgpt"
        for _ in range(200):
            _, s = web("/api/import-status")
            if s.get("state") in ("done", "failed"):
                break
            time.sleep(0.05)
        assert s["state"] == "done" and s["counts"]["imported"] == 3 and s["memory"] >= 4
        _, h = web("/api/import-history")
        assert h["imports"][0]["id"] == s["job"]
        _, sess = web("/api/agent?limit=50")
        assert len(sess["sessions"]) == 3                      # the sidebar sees them at once
        st, u = web("/api/import-undo", {"id": s["job"]})
        assert st == 200 and u["chats"] == 3
        _, sess = web("/api/agent?limit=50")
        assert sess["sessions"] == []
        st, _ = web("/api/import-file?job=1", raw=b"not a zip")
        assert st >= 400
    finally:
        httpd.shutdown()
