"""Order for testkit/heavy.sh, which has none: only the waiters next in line may try for a slot, the rest are paused.
Jobs inside a job that holds a slot go first (they would deadlock), then merges, then anything that has waited
45 minutes, then the items in the order of bin/prio, then the longest wait. Every waiter is resumed when this ends."""
import atexit, os, re, signal, sys, time
from pathlib import Path
H, S = Path("/tmp/mp-heavy"), Path(__file__).parent; SLOTS = 2; paused = set(); HZ = os.sysconf("SC_CLK_TCK")
def info(p):
    try:
        a = Path(f"/proc/{p}/cmdline").read_bytes().split(b"\0"); st = Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()
        return a, int(st[1]), int(st[19]) / HZ, st[0], os.readlink(f"/proc/{p}/cwd")
    except OSError: return None
def send(p, s):
    try: os.kill(p, s)
    except OSError: pass
def resume(*_):
    for p in list(paused): send(p, signal.SIGCONT)
atexit.register(resume)
for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(s, lambda *_: sys.exit(0))
while True:
    up = float(Path("/proc/uptime").read_text().split()[0]); held = set()
    for i in range(1, SLOTS + 1):
        try: held.add(int((H / str(i) / "pid").read_text()))
        except (OSError, ValueError): pass
    all_ = {int(p): x for p in os.listdir("/proc") if p.isdigit() and (x := info(p))}
    wait = [p for p, x in all_.items() if len(x[0]) > 1 and x[0][0].endswith(b"bash") and x[0][1].endswith(b"heavy.sh") and p not in held]
    first = (S / "prio").read_text().split()
    def up_from(p):
        for _ in range(4):
            p = all_[p][1] if p in all_ else 0
            yield p
    def key(p):
        a, pp, t0, _, cwd = all_[p]; q = pp; inside = False
        while q in all_:
            if q in held: inside = True; break
            q = all_[q][1]
        m = re.search(r"/(?:wt|tmp)/([A-Za-z0-9]+)", cwd) or re.search(r"/(?:wt|tmp)/([A-Za-z0-9]+)", b" ".join(a).decode("utf8", "replace"))
        merging = any(b"/item" in b" ".join(all_[r][0]) and b" merge " in b" ".join(all_[r][0]) + b" " for r in up_from(p) if r in all_)
        rank = first.index(m[1]) if m and m[1] in first else len(first)
        return (not inside, not merging, rank if up - t0 < 2700 else -1, t0)
    wait.sort(key=key)
    for p in held:
        send(p, signal.SIGCONT); paused.discard(p)
    for n, p in enumerate(wait):
        if n < SLOTS: send(p, signal.SIGCONT); paused.discard(p)
        else: send(p, signal.SIGSTOP); paused.add(p)
    paused &= set(all_)
    (S / "queue.txt").write_text("".join(f"{(up-all_[p][2])/60:5.0f}m {all_[p][4][-60:]} {b' '.join(all_[p][0][2:])[:110].decode('utf8','replace')}\n" for p in wait))
    time.sleep(1)
