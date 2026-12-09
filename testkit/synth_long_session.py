"""Write a synthetic long Code chat (about 60 user turns, 860 messages, 940 tool rows, like the longest real one) into a
MESHPOOL_HOME, for measuring how the chat view behaves when it opens. Usage: synth_long_session.py HOME [turns=58]"""
import json, os, sys, time
home, turns = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 58
sid = "20261202-153914-0128"
d = os.path.join(home, "runs/sessions", sid); os.makedirs(d, exist_ok=True)
ev, t = [], time.time() - 90000
n = 0
for k in range(turns):
    ev.append({"type": "user", "text": f"Step {k}: please continue the release work and report what changed in the repo.", "images": [], "plan": False, "t": t})
    for j in range(15):
        n += 1; cid = f"call_{k}_{j}"
        ev.append({"type": "assistant", "text": f"Checking item {n}: reading the file and running the build to see what the output says.", "streamed": True, "has_tools": True, "t": t})
        ev.append({"type": "tool_start", "id": cid, "name": "bash", "summary": f"git status && ls -la src/{n}", "mcp": False, "diff": "", "t": t})
        ev.append({"type": "tool_end", "id": cid, "name": "bash", "ok": True, "denied": False, "output": "On branch main\nnothing to commit\n" + "file.txt\n" * 12, "t": t})
    ev.append({"type": "assistant", "text": ("## Summary\n\nDone with step %d.\n\n- changed the footer\n- fixed the build\n\n```\nnpm run build\n```\n" % k) * 3, "streamed": True, "has_tools": False, "t": t})
    ev.append({"type": "turn_end", "turn": {"in": 1000, "cached": 900, "out": 80, "calls": 4}, "session": {"in": 1000, "cached": 900, "out": 80, "calls": 4}, "context": None, "t": t})
    t += 1500
s = {"id": sid, "workdir": os.path.join(home, "work"), "title": "HANDOFF", "created": ev[0]["t"], "updated": t, "harness": "meshpool-code", "kind": "code", "usage": {"in": 1, "cached": 0, "out": 1, "calls": 1}, "events": ev, "messages": []}
os.makedirs(s["workdir"], exist_ok=True)
json.dump(s, open(os.path.join(d, "session.json"), "w"))
with open(os.path.join(d, "transcript.jsonl"), "w") as f:         # the chat view reads its events from here
    for e in ev:
        f.write(json.dumps(e) + "\n")
json.dump({"running": False}, open(os.path.join(d, "transcript.state.json"), "w"))
json.dump({"kind": "code", "mode": "auto", "model": "deepseek-v4.1-flash", "plan": False, "unread": False, "scratch": False}, open(os.path.join(d, "meta.json"), "w"))
print("events", len(ev), "tool rows", n)
