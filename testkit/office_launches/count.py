import sys, re, collections
f = sys.argv[1] + "/procs.new"
blocks = open(f).read().split("NEW ")[1:]
launch = collections.OrderedDict()
for b in blocks:
    lines = b.splitlines(); pid = lines[0].split()[0]
    anc = [l.strip()[2:] for l in lines[1:]]
    lp = anc[0].split()[0] if anc and ("oosplash" in anc[0] or "soffice" in anc[0]) else "self:" + pid
    caller = next((re.sub(r"\s+", " ", a.split(" ", 1)[1])[:90] for a in anc if " python" in " " + a.split(" ", 1)[1][:12]), "?")
    launch.setdefault(lp, {"bins": 0, "caller": caller, "args": lines[0][:200]})
    launch[lp]["bins"] += 1
by = collections.Counter(v["caller"] for v in launch.values())
print(f"launches={len(launch)} soffice_bin={sum(v['bins'] for v in launch.values())}")
for k, v in by.most_common(): print(f"  {v:3d}  {k}")
