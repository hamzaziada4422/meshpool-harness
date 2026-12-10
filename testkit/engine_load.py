"""Load ramp through the real engines that run LibreOffice, to find where a weak laptop crashes or hangs.

    python testkit/engine_load.py --decks DIR --levels 1,2,4,8 --rounds 3 [--cgroup weak] [--out DIR]

Each level starts that many worker processes at once; each worker runs `--rounds` jobs, alternating
  deck: forge check_deck with rendering (LibreOffice draws every slide) on a real deck from --decks
  dcf:  the DCF builder (engines/sheets/scanned.build_dcf) on a full statement set, then its recalculation
No model is called. A watchdog flags a job past --hang seconds (a loop or a hang). After each level it reports the
jobs that crashed, failed, hung, the peak LibreOffice processes and memory, and any soffice.bin still alive after the
level ended (a leak). With --cgroup NAME (Linux cgroup v1, cpu and memory) the whole run is held to that group's
limits, as on a 2-core 4 GB laptop."""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


CGROUP = ""                  # with --cgroup, only LibreOffice inside it is this run's (a live app run may have its own)
BEFORE: set = set()          # LibreOffice already running when the run started (an idle shared one) is not this run's


def _soffice_procs() -> list[tuple[int, int]]:
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            if open(f"/proc/{d}/comm").read().strip() != "soffice.bin":
                continue
            if CGROUP and f"/{CGROUP}" not in open(f"/proc/{d}/cgroup").read():
                continue
            if int(d) in BEFORE:
                continue
            rss = int(open(f"/proc/{d}/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
            out.append((int(d), rss))
        except OSError:
            continue
    return out


def _deck_job(deck: str, work: Path) -> dict:
    from engines.forge.tools import check_deck
    p = work / f"d{os.getpid()}_{time.time_ns()}.pptx"
    shutil.copy(deck, p)
    text, ok = check_deck(str(p), render=True)
    notrun = [x for x in text.split() if x.endswith("=not_run")]
    return {"ok": True, "detail": f"rules ok={ok} not_run={len(notrun)}", "text": text[:300]}


def _forge_job(work: Path) -> dict:
    """A deck the slides engine builds from a plan (a fixture deck), checked with rendering twice, as a build and one
    repair round do."""
    import random
    from engines.forge.render import render
    from engines.forge.tools import check_deck
    plans = sorted((APP / "tests" / "fixtures" / "forge_kb_briefs").glob("*/slides.json"))
    plan = random.choice(plans)
    p = work / f"f{os.getpid()}_{time.time_ns()}.pptx"
    r = render(json.loads(plan.read_text()), str(p), carry=False, density="balanced")
    if r.get("errors"):
        raise RuntimeError(f"render errors on {plan.parent.name}: {r['errors'][:3]}")
    oks = [check_deck(str(p), render=True)[1] for _ in range(2)]
    return {"ok": True, "detail": f"{plan.parent.name} checks ok={oks}"}


def _dcf_job(work: Path) -> dict:
    sys.path.insert(0, str(APP / "tests"))
    import test_market_check as TM                      # the full ORWE statement set the DCF tests build from
    from engines.sheets import qa
    from engines.sheets import scanned as SN
    d = work / f"dcf{os.getpid()}_{time.time_ns()}"
    d.mkdir()
    res = SN.build_dcf(TM._orwe_full(), d / "dcf.xlsx", market=dict(TM.MKT))
    wb = qa.recalc_values(res["path"])
    return {"ok": True, "detail": f"built, {len(wb.sheetnames)} tabs"}


def worker(i: int, rounds: int, decks: list[str], work: str, q, hang: float):
    os.chdir(str(APP))
    sys.path.insert(0, str(APP))
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    w = Path(work)
    for r in range(rounds):
        kind = ("forge", "dcf", "deck")[(i + r) % 3]
        t0 = time.time()
        try:
            out = (_deck_job(decks[(i + r) % len(decks)], w) if kind == "deck" else
                   _forge_job(w) if kind == "forge" else _dcf_job(w))
            q.put({"w": i, "r": r, "kind": kind, "s": round(time.time() - t0, 1), **out})
        except BaseException as e:  # noqa: BLE001 - every failure is the finding
            q.put({"w": i, "r": r, "kind": kind, "s": round(time.time() - t0, 1), "ok": False,
                   "detail": f"{type(e).__name__}: {e}"[:400], "tb": traceback.format_exc()[-1500:]})


def _cg_mem() -> dict:
    """The memory cgroup's peak use and how often it hit the limit (and whether the kernel killed for it)."""
    if not CGROUP:
        return {}
    b = Path(f"/sys/fs/cgroup/memory/{CGROUP}")
    try:
        out = {"peak_mb": int((b / "memory.max_usage_in_bytes").read_text()) // 2**20,
               "limit_hits": int((b / "memory.failcnt").read_text()),
               "oom": (b / "memory.oom_control").read_text().replace("\n", " ").strip()}
        (b / "memory.max_usage_in_bytes").write_text("0")
        (b / "memory.failcnt").write_text("0")
        return out
    except OSError as e:
        return {"error": str(e)}


def level(n: int, rounds: int, decks: list[str], hang: float, out: Path) -> dict:
    work = Path(tempfile.mkdtemp(prefix=f"load{n}_", dir=out))
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=worker, args=(i, rounds, decks, str(work), q, hang)) for i in range(n)]
    peak = {"procs": 0, "rss": 0}
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            ps = _soffice_procs()
            peak["procs"] = max(peak["procs"], len(ps))
            peak["rss"] = max(peak["rss"], sum(r for _, r in ps))
            time.sleep(0.25)
    th = threading.Thread(target=sample, daemon=True)
    th.start()
    t0 = time.time()
    for p in procs:
        p.start()
    results, hung = [], []
    deadline = t0 + hang * rounds + 60
    while len(results) < n * rounds and time.time() < deadline:
        try:
            results.append(q.get(timeout=5))
        except Exception:  # noqa: BLE001, S112 - queue.Empty: keep waiting until the deadline
            if not any(p.is_alive() for p in procs):
                break
    for p in procs:
        p.join(5)
        if p.is_alive():
            hung.append(p.pid)
            p.kill()
    stop.set()
    th.join()
    time.sleep(2)
    left = _soffice_procs()
    slow = [r for r in results if r["s"] > hang]
    rep = {"level": n, "seconds": round(time.time() - t0, 1), "jobs": len(results), "expected": n * rounds,
           "failed": [r for r in results if not r["ok"]], "slow": slow, "hung_workers": hung,
           "peak_soffice": peak["procs"], "peak_soffice_mb": round(peak["rss"] / 2**20),
           "leftover_soffice": [pid for pid, _ in left],
           "per_kind_s": {k: sorted(r["s"] for r in results if r["kind"] == k) for k in ("forge", "deck", "dcf")},
           "cgroup": _cg_mem()}
    shutil.rmtree(work, ignore_errors=True)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decks", nargs="+", required=True)
    ap.add_argument("--levels", default="1,2,4,8")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--hang", type=float, default=300.0, help="a job slower than this is flagged as hung or looping")
    ap.add_argument("--cgroup", default="")
    ap.add_argument("--platform", choices=("mac", "linux"), default="mac",
                    help="mac: LibreOffice as on a Mac or Windows (one-off runs, gated); linux: kept sessions")
    ap.add_argument("--out", default=tempfile.gettempdir())
    a = ap.parse_args()
    if a.cgroup:
        for ctl in ("cpu", "memory"):
            Path(f"/sys/fs/cgroup/{ctl}/{a.cgroup}/cgroup.procs").write_text(str(os.getpid()))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    decks = sorted(str(f.resolve()) for d in a.decks for f in ([Path(d)] if Path(d).is_file() else Path(d).glob("*.pptx")))
    if not decks:
        sys.exit("no .pptx in --decks")
    global CGROUP
    CGROUP = a.cgroup
    BEFORE.update(pid for pid, _ in _soffice_procs())
    if a.platform == "mac":      # as on a Mac or Windows: no kept or shared LibreOffice, every run a gated one-off
        os.environ["MH_LO_RESIDENT"] = "0"
        os.environ["MH_LO_SHARED"] = "0"
    print(f"platform {a.platform}, {len(decks)} decks, LibreOffice slots "
          f"{os.environ.get('MH_LO_SLOTS') or 'by memory'}", flush=True)
    reps = []
    for n in [int(x) for x in a.levels.split(",")]:
        rep = level(n, a.rounds, decks, a.hang, out)
        reps.append(rep)
        bad = len(rep["failed"]) + len(rep["hung_workers"]) + len(rep["leftover_soffice"]) + (rep["jobs"] < rep["expected"])
        print(f"level {n}: {rep['jobs']}/{rep['expected']} jobs in {rep['seconds']}s, failed {len(rep['failed'])}, "
              f"slow {len(rep['slow'])}, hung {len(rep['hung_workers'])}, peak soffice {rep['peak_soffice']} "
              f"({rep['peak_soffice_mb']} MB), leftover {len(rep['leftover_soffice'])}, cgroup {rep['cgroup']}  "
              f"{'FAIL' if bad else 'ok'}",
              flush=True)
        print("   " + "; ".join(f"{k} n={len(v)} median {v[len(v)//2]}s max {v[-1]}s"
                                for k, v in rep["per_kind_s"].items() if v), flush=True)
        for f in rep["failed"][:6]:
            print(f"   {f['kind']} w{f['w']}: {f['detail'][:300]}", flush=True)
        (out / "engine_load.json").write_text(json.dumps(reps, indent=1))
    sys.exit(1 if any(r["failed"] or r["hung_workers"] or r["leftover_soffice"] for r in reps) else 0)


if __name__ == "__main__":
    main()
