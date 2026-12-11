"""Count LibreOffice starts while a command runs, broken down by caller.

    python testkit/lo_launches.py TRACE.jsonl <command ...>

Sets MH_LO_TRACE (meshpool_harness/lo_run.py: every one-off run, per-process session start and shared start writes
one line; its exit lines are left out here) for the command and everything it starts, samples /proc for soffice.bin
processes (Linux), then prints the totals and the starts per (kind, process role, caller)."""
import collections, json, os, subprocess, sys, threading, time
trace = sys.argv[1]; cmd = sys.argv[2:]
open(trace, "w").close()
cmds = {}; seen = {}; peak = [0]; stop = threading.Event()
def sample():
    while not stop.is_set():
        live = 0
        for d in os.listdir("/proc"):
            if not d.isdigit(): continue
            try:
                comm = open(f"/proc/{d}/comm").read().strip()
                st = open(f"/proc/{d}/stat").read().split()[21]
            except OSError: continue
            if comm in ("soffice.bin", "oosplash"):
                seen.setdefault((d, st), comm); cmds.setdefault(d, open(f"/proc/{d}/cmdline").read().replace("\0"," ")[:160]); live += comm == "soffice.bin"
        peak[0] = max(peak[0], sum(1 for d in os.listdir("/proc") if d.isdigit() and "soffice.bin" in cmds.get(d, "") and os.path.exists(f"/proc/{d}"))); time.sleep(0.02)
th = threading.Thread(target=sample, daemon=True); th.start()
env = dict(os.environ, MH_LO_TRACE=trace)
t = time.time(); r = subprocess.run(cmd, env=env); el = time.time() - t
time.sleep(0.5); stop.set(); th.join()
recs = [r for r in (json.loads(l) for l in open(trace) if l.strip()) if r["kind"] in ("oneoff", "session", "shared")]
bins = sum(1 for (pid, _), v in seen.items() if "soffice.bin" in cmds.get(pid, ""))
print(f"\n== exit {r.returncode}, {el:.1f}s; launches recorded {len(recs)} "
      f"(session {sum(r['kind']=='session' for r in recs)}, one-off {sum(r['kind']=='oneoff' for r in recs)}); "
      f"soffice.bin processes seen {bins}, peak at once {peak[0]}")
c = collections.Counter((r["kind"], r["role"][:30], r["caller"]) for r in recs)
for (k, role, caller), n in c.most_common():
    print(f"{n:4d}  {k:8s} {role:30s} {caller}")

