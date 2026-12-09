def test_a_server_exit_with_jobs_building_is_recorded(monkeypatch):
    from meshpool_harness import incidents as IN
    from meshpool_harness.agent import office_mcp_server as S
    seen = []
    monkeypatch.setattr(S, "JOBS", {})          # jobs another test left building must not count
    monkeypatch.setattr(IN, "record", lambda *a, **k: seen.append((a, k)))
    monkeypatch.setitem(S.JOBS, "j1", {"engine": "slides", "done": 0})
    S._note_exit("signal SIGTERM")
    assert seen and "j1:slides" in seen[0][1]["msg"] and "SIGTERM" in seen[0][1]["msg"]
    S.JOBS.pop("j1", None)
    seen.clear()
    S._note_exit("x")
    assert not seen
