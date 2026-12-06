"""Drive meshpool's office MCP server over stdio, the way an outside harness (Hermes) does."""
import json, subprocess, sys, time, os
calls = json.loads(sys.argv[1])
p = subprocess.Popen([sys.executable, "-m", "meshpool_harness.agent.office_mcp_server"], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, text=True, bufsize=1)
def rpc(i, method, params=None):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n"); p.stdin.flush()
    while True:
        ln = p.stdout.readline()
        if not ln: raise SystemExit("server closed")
        m = json.loads(ln)
        if m.get("id") == i: return m
rpc(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "hermes-sim", "version": "0"}})
p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"); p.stdin.flush()
for n, (tool, args) in enumerate(calls, 2):
    t = time.time(); r = rpc(n, "tools/call", {"name": tool, "arguments": args})
    txt = "".join(c.get("text", "") for c in (r.get("result") or {}).get("content", [])) or json.dumps(r.get("error"))
    print(f"--- {tool} {time.time()-t:.1f}s\n{txt[:1500]}", flush=True)
p.stdin.close(); p.wait(timeout=60)
