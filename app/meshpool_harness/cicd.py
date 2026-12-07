"""CI/CD guard rails for the built-in agents: a code review before anything ships, and a wait for GitHub Actions after.

1. Review before CI/CD. A shell command that pushes, opens or merges a pull request, starts a workflow, publishes a
   package or deploys (`ci_action`) first gets the change reviewed by Open Code Review (alibaba/open-code-review,
   Apache-2.0, the `ocr` CLI, run through npx at a pinned version, on the chat's own model endpoint and key). Findings
   at or above MH_OCR_BLOCK (default high: critical and high) stop the command, and the agent gets them to fix; lower
   ones ride along with the result. Sending the same tree again goes ahead (the agent judged the findings), and a
   review that cannot run never blocks: the result says it was not reviewed and why. MH_PRE_CI_REVIEW=0 turns it off.

2. Wait for GitHub Actions. After a push, `gh pr create` or `gh workflow run` succeeds on a GitHub repository, the
   runs it started are waited for (MH_CI_WAIT_MIN, default 30 min; MH_CI_WAIT=0 turns it off) and their results come
   back in the same tool result, with the failed jobs' failing steps and the end of their logs. The agent never polls
   with sleep, and Stop ends the wait at once. Auth: the `gh` CLI when it is signed in, else GH_TOKEN or GITHUB_TOKEN.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from meshpool_harness import bundled

OCR_PKG = "@alibaba-group/open-code-review@1.14.5"
_SEV = {"critical": 4, "blocker": 4, "high": 3, "major": 3, "error": 3, "medium": 2, "moderate": 2, "warning": 2,
        "low": 1, "minor": 1, "info": 0, "nit": 0, "suggestion": 0}

# --------------------------------------------------------------------------------------------- what counts as CI/CD
_GIT_PUSH = re.compile(r"(?:^|[\s;&|(])git(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+push\b(?![^;&|\n]*--(?:dry-run|delete)\b)"
                       r"(?![^;&|\n]*\s-n\b)")
_GH_SHIP = re.compile(r"(?:^|[\s;&|(])gh\s+(?:pr\s+(?:create|merge|ready)|workflow\s+run|release\s+create)\b")
_DEPLOY = re.compile(
    r"(?:^|[\s;&|(])(?:"
    r"(?:npm|pnpm|yarn|bun)\s+publish|cargo\s+publish|twine\s+upload|(?:poetry|uv|flit|hatch)\s+publish|gem\s+push|"
    r"docker\s+(?:image\s+)?push|podman\s+push|"
    r"vercel(?:\s+deploy|\s+--prod)|netlify\s+deploy|(?:fly|flyctl)\s+deploy|firebase\s+deploy|"
    r"wrangler\s+(?:deploy|publish)|railway\s+up|(?:serverless|sls)\s+deploy|eb\s+deploy|"
    r"kubectl\s+(?:apply|rollout|set\s+image)|helm\s+(?:install|upgrade)|terraform\s+apply|pulumi\s+up|"
    r"gcloud\s+(?:[\w-]+\s+)*deploy|aws\s+(?:[\w-]+\s+)*deploy|az\s+(?:[\w-]+\s+)*deploy|heroku\s+(?:[\w:-]+\s+)*deploy"
    r")\b", re.I)
_CI_START = re.compile(r"(?:^|[\s;&|(])gh\s+(?:pr\s+create|workflow\s+run)\b")


def ci_action(cmd: str) -> str:
    """What kind of CI/CD step the command is ("push", "pr", "deploy"), or "" for anything else."""
    c = str(cmd or "")
    if _GIT_PUSH.search(c):
        return "push"
    if _GH_SHIP.search(c):
        return "pr"
    if _DEPLOY.search(c):
        return "deploy"
    return ""


def starts_ci(cmd: str) -> bool:
    """The command starts GitHub Actions runs worth waiting for: a push, a new pull request, a workflow run."""
    c = str(cmd or "")
    return bool(_GIT_PUSH.search(c) or _CI_START.search(c))


# ------------------------------------------------------------------------------------------------------------ git
def _git(root, *args, timeout: float = 20) -> tuple[int, str]:
    try:
        r = subprocess.run([bundled.git_exe() or "git", "-C", str(root), "-c", "core.fsmonitor=false", *args],
                           capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _default_base(root) -> str:
    code, out = _git(root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if code == 0 and out:
        return out.replace("refs/remotes/", "", 1)
    for b in ("origin/main", "origin/master", "main", "master"):
        if _git(root, "rev-parse", "--verify", "--quiet", b)[0] == 0:
            return b
    return ""


_COMMITS_HERE = re.compile(r"(?:^|[\s;&|(])git\b[^;&|\n]*?\bcommit\b")


def snapshot(root) -> str:
    """A commit object of the folder as it is now (HEAD plus staged, unstaged and new files git does not ignore), made
    with a throwaway index so the user's index, files and branches stay as they are. The same code always gives the
    same hash (fixed author and dates). "" when nothing differs from HEAD or git cannot do it."""
    code, top = _git(root, "rev-parse", "--show-toplevel")
    if code != 0 or not top:
        return ""
    has_head = _git(top, "rev-parse", "--verify", "--quiet", "HEAD")[0] == 0
    fd, idx = tempfile.mkstemp(prefix="mh-ocr-index-")
    os.close(fd)
    os.unlink(idx)                                    # git makes the index itself
    env = {**os.environ, "GIT_INDEX_FILE": idx, "GIT_AUTHOR_NAME": "meshpool", "GIT_AUTHOR_EMAIL": "meshpool@local",
           "GIT_COMMITTER_NAME": "meshpool", "GIT_COMMITTER_EMAIL": "meshpool@local",
           "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z"}

    def run(*a, stdin=None):
        r = subprocess.run([bundled.git_exe() or "git", "-C", top, "-c", "core.fsmonitor=false", *a],
                           capture_output=True, timeout=60, env=env, input=stdin)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    try:
        code, real = _git(top, "rev-parse", "--git-path", "index")
        real_p = Path(real) if Path(real).is_absolute() else Path(top) / real
        if code == 0 and real and real_p.is_file():
            shutil.copyfile(real_p, idx)              # a copy of the real index: staged work, and git's file cache
        elif has_head and run("read-tree", "HEAD")[0] != 0:
            return ""
        if run("add", "-A")[0] != 0:
            return ""
        code, tree = run("write-tree")
        if code != 0 or not tree:
            return ""
        if has_head and _git(top, "rev-parse", "HEAD^{tree}")[1] == tree:
            return ""                                 # nothing uncommitted
        code, sha = run("commit-tree", tree, *(("-p", "HEAD") if has_head else ()), stdin=b"meshpool review snapshot")
        return sha if code == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""
    finally:
        try:
            os.unlink(idx)
        except OSError:
            pass


def review_range(root, cmd: str, kind: str) -> dict:
    """What to review before this step: {"from": ref} for commits not yet on the base, {"workspace": True} for
    uncommitted work (a deploy ships the folder), or {} when there is nothing new."""
    if _git(root, "rev-parse", "--is-inside-work-tree")[0] != 0:
        return {}
    base = ""
    if kind == "pr":
        m = re.search(r"(?:--base|-B)[=\s]+(\S+)", cmd)
        if m:
            b = m.group(1).strip("'\"")
            base = f"origin/{b}" if _git(root, "rev-parse", "--verify", "--quiet", f"origin/{b}")[0] == 0 else b
    if not base:
        code, up = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        base = up if code == 0 and up and kind != "pr" else ""
    base = base or _default_base(root)
    # `git add . && git commit -m x && git push`: what goes out is committed by the command itself, so it is still
    # uncommitted now. Review a snapshot of the folder as that commit will be.
    snap = snapshot(root) if kind in ("push", "pr") and _COMMITS_HERE.search(cmd) else ""
    head = snap or "HEAD"
    if base and _git(root, "rev-list", "--count", f"{base}..{head}")[1] not in ("", "0"):
        return {"from": base, "to": snap} if snap else {"from": base}
    if kind == "deploy" and _git(root, "status", "--porcelain")[1]:
        return {"workspace": True}
    if not base and (snap or _git(root, "rev-parse", "--verify", "--quiet", "HEAD")[0] == 0):
        return {"commit": head}                       # no base to compare with: the newest commit
    return {}


def tree_key(root, rng: dict) -> str:
    """One key for the exact code a review saw: base, HEAD and the uncommitted diff."""
    h = hashlib.sha256(json.dumps(rng, sort_keys=True).encode())
    for args in (("rev-parse", rng.get("from") or "HEAD"), ("rev-parse", "HEAD")):
        h.update(_git(root, *args)[1].encode())
    if rng.get("workspace"):
        h.update(_git(root, "diff", "HEAD")[1].encode("utf-8", "replace"))
        h.update(_git(root, "status", "--porcelain")[1].encode("utf-8", "replace"))
    return h.hexdigest()[:24]


# ---------------------------------------------------------------------------------------------- Open Code Review
def _npx():
    try:
        from meshpool_harness.harnesses import runner
        return runner("npx")
    except Exception:  # noqa: BLE001
        return shutil.which("npx")


def ocr_command() -> list | None:
    """argv that starts the reviewer: MH_OCR_BIN (an installed `ocr`), else npx with the pinned package."""
    own = os.environ.get("MH_OCR_BIN", "").strip()
    if own:
        return [own]
    npx = _npx()
    return [npx, "-y", OCR_PKG] if npx else None


def ocr_env(base: str, key: str, model: str) -> dict:
    """The reviewer's environment: the chat's own endpoint, key and model, its config kept in meshpool's folder."""
    from meshpool_harness import config as C
    env = dict(os.environ)
    home = Path(C.home()) / "open-code-review"
    home.mkdir(parents=True, exist_ok=True)
    b = (base or "").rstrip("/")
    anthropic = "anthropic.com" in b or b.endswith("/anthropic")
    if anthropic:
        url = b + ("/messages" if b.endswith("/v1") else "/v1/messages")
    else:
        url = b if b.endswith("/chat/completions") else b + "/chat/completions"
    env.update({"OCR_HOME": str(home), "OCR_NO_UPDATE": "1", "OCR_LLM_URL": url, "OCR_LLM_TOKEN": key or "none",
                "OCR_LLM_MODEL": os.environ.get("MH_OCR_MODEL", "").strip() or model,
                "OCR_LLM_PROTOCOL": "anthropic" if anthropic else "openai",
                "OCR_USE_ANTHROPIC": "true" if anthropic else "false"})
    return env


def findings(data) -> list[dict]:
    """The review comments in Open Code Review's JSON ({"comments": [{path, start_line, end_line, severity, category,
    content, suggestion_code}]}), worst first, duplicates (same place, same severity) once."""
    out, seen = [], set()
    for c in (data or {}).get("comments") or []:
        if not isinstance(c, dict):
            continue
        sev = str(c.get("severity") or "").lower()
        k = (c.get("path"), c.get("start_line"), c.get("end_line"), sev)
        if k in seen:
            continue
        seen.add(k)
        out.append({"path": str(c.get("path") or ""), "start": c.get("start_line") or 0, "end": c.get("end_line") or 0,
                    "severity": sev or "unknown", "category": str(c.get("category") or ""),
                    "text": re.sub(r"\s+", " ", str(c.get("content") or "")).strip(),
                    "fix": str(c.get("suggestion_code") or "")})
    return sorted(out, key=lambda f: -_SEV.get(f["severity"], 1))


def block_level() -> int:
    return _SEV.get(os.environ.get("MH_OCR_BLOCK", "high").strip().lower(), 3)


def run_review(root, rng: dict, base: str, key: str, model: str, timeout_s: float | None = None,
               popen=subprocess.Popen, should_stop=None) -> dict:
    """Run Open Code Review on rng. -> {"ok": True, "findings": [...], "summary": str} or {"ok": False, "why": str}."""
    argv = ocr_command()
    if not argv:
        return {"ok": False, "why": "Node.js (npx) is not available to run Open Code Review"}
    out = Path(tempfile.mkdtemp(prefix="mh-ocr-")) / "review.json"
    cmd = argv + ["review", "--audience", "agent", "--format", "json", "--output", str(out),
                  "--timeout", str(int(os.environ.get("MH_OCR_TIMEOUT_MIN", "10") or 10))]
    eff = os.environ.get("MH_OCR_EFFORT", "").strip().lower()
    if eff in ("low", "medium", "high"):
        cmd += ["--effort", eff]
    if rng.get("from"):
        cmd += ["--from", rng["from"]] + (["--to", rng["to"]] if rng.get("to") else [])
    elif rng.get("commit"):
        cmd += ["--commit", rng["commit"]]
    limit = timeout_s if timeout_s is not None else float(os.environ.get("MH_OCR_WAIT_MIN", "25") or 25) * 60
    from meshpool_harness import proctree
    errf = out.with_name("stderr.txt")
    try:                     # output to files, not pipes nobody reads while it runs: a full pipe would stall it
        with open(os.devnull, "wb") as devnull, open(errf, "wb") as errh:
            p = popen(cmd, cwd=str(root), env=ocr_env(base, key, model), stdout=devnull, stderr=errh,
                      stdin=subprocess.DEVNULL, **proctree.group_kw())
    except OSError as e:
        shutil.rmtree(out.parent, ignore_errors=True)
        return {"ok": False, "why": f"Open Code Review did not start ({e})"}
    t0 = time.time()
    while p.poll() is None:
        if should_stop and should_stop():
            proctree.kill_tree(p)                          # npx, node and the reviewer it started
            shutil.rmtree(out.parent, ignore_errors=True)
            return {"ok": False, "why": "stopped", "stopped": True}
        if time.time() - t0 > limit:
            proctree.kill_tree(p)
            shutil.rmtree(out.parent, ignore_errors=True)
            return {"ok": False, "why": f"Open Code Review took longer than {int(limit // 60)} min"}
        time.sleep(0.5)
    try:
        err = errf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        err = ""
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tail = " ".join(err.strip().splitlines()[-3:])[:300]
        return {"ok": False, "why": f"Open Code Review failed (exit {p.returncode})" + (f": {tail}" if tail else "")}
    finally:
        shutil.rmtree(out.parent, ignore_errors=True)
    if str(data.get("status") or "complete").lower() not in ("complete", "partial") and not data.get("comments"):
        return {"ok": False, "why": "Open Code Review did not finish: " + str(data.get("message") or data.get("status"))[:300]}
    return {"ok": True, "findings": findings(data), "summary": str(data.get("message") or "")}


def report(res: dict, blocking: bool) -> str:
    """The text the agent gets: what the review found, and what to do about it."""
    fs = res.get("findings") or []
    lvl = block_level()
    lines = []
    for f in fs[:25]:
        where = f["path"] + (f":{f['start']}" + (f"-{f['end']}" if f["end"] and f["end"] != f["start"] else "")
                             if f["start"] else "")
        lines.append(f"- [{f['severity']}{'/' + f['category'] if f['category'] else ''}] {where}: {f['text'][:600]}"
                     + (f"\n  Suggested: {f['fix'][:400]}" if f["fix"] and _SEV.get(f["severity"], 1) >= lvl else ""))
    more = f"\n- ... and {len(fs) - 25} more" if len(fs) > 25 else ""
    if blocking:
        return ("[meshpool] Not run: Open Code Review checked the change before this CI/CD step and found problems "
                "that would likely break it:\n" + "\n".join(lines) + more + "\n\nFix them, commit, and run the same "
                "command again (the review runs again on the new code). If a finding is wrong, say why in one line "
                "and send the same command again unchanged: it then goes ahead.")
    if not fs:
        return "[meshpool] Open Code Review checked the change before this step: no findings."
    return ("[meshpool] Open Code Review checked the change before this step; nothing blocking, but look at these:\n"
            + "\n".join(lines) + more)


# -------------------------------------------------------------------------------------------- GitHub Actions wait
def github_slug(root) -> str:
    """owner/repo of the origin remote when it is on github.com, else ""."""
    code, url = _git(root, "remote", "get-url", "origin")
    if code != 0:
        return ""
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


class GitHub:
    """GitHub's REST API through the gh CLI (its own sign-in), else a token from GH_TOKEN or GITHUB_TOKEN."""

    def __init__(self, run=subprocess.run, urlopen=urllib.request.urlopen, timeout: float = 60):
        self.run, self.urlopen, self.timeout = run, urlopen, timeout
        self.gh = shutil.which("gh")
        self.token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""

    def get(self, path: str, raw: bool = False):
        if self.gh:
            try:
                r = self.run([self.gh, "api", path], capture_output=True, timeout=self.timeout,
                             stdin=subprocess.DEVNULL)
                if r.returncode == 0:
                    body = r.stdout.decode("utf-8", "replace")
                    return body if raw else json.loads(body or "null")
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
        req = urllib.request.Request("https://api.github.com/" + path.lstrip("/"),
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "meshpool",
                                              **({"Authorization": "Bearer " + self.token} if self.token else {})})
        with self.urlopen(req, timeout=self.timeout) as r:
            body = r.read().decode("utf-8", "replace")
        return body if raw else json.loads(body or "null")


def _fmt_dur(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# Where a failure's own report starts, strongest first: pytest's sections, a traceback, compiler and tool errors.
_STRONG = [re.compile(p) for p in (
    r"^=+ (FAILURES|ERRORS) =+$", r"^=+ short test summary info =+$", r"^(FAILED|ERROR) \S", r"^Traceback \(most recent",
    r"^npm ERR!|^ERR_PNPM|^error(\[E\d+\])?: |^Error: |^\S+:\d+(:\d+)?: (fatal )?error\b|^--- FAIL\b|^FAIL\b|"
    r"^\s*(✗|×|✕) |^E\s{2,}\S")]


_RUNNER_ENV = re.compile(r"^(pythonLocation|PKG_CONFIG_PATH|Python\d?_ROOT_DIR|LD_LIBRARY_PATH|JAVA_HOME\w*|GOROOT|"
                         r"PNPM_HOME|RUNNER_\w+|GITHUB_\w+|ACTIONS_\w+|DOTNET_\w+|PIPX_\w+)$")


def _clean_log(text: str) -> list[str]:
    keep = []
    for ln in str(text or "").splitlines():
        ln = _ANSI.sub("", re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s?", "", ln)).rstrip()   # the timestamp on every line
        if ln.strip():
            keep.append(ln[:400])
    return keep


def failing_step(text: str) -> tuple[str, list[str]]:
    """The command of the step that failed (GitHub marks it with ##[error]) and that step's output, from a job log."""
    lines = _clean_log(text)
    e = next((i for i, ln in enumerate(lines) if ln.startswith("##[error]")), -1)
    if e < 0:
        return "", lines
    s = next((i for i in range(e - 1, -1, -1) if lines[i].startswith("##[group]Run ")), -1)
    if s < 0:
        return "", lines[:e + 1]
    end = next((i for i in range(s + 1, e) if lines[i].startswith("##[endgroup]")), s)
    cmd, env, part = [], [], "cmd"
    for ln in lines[s + 1:end]:
        if re.match(r"^(shell|with):", ln):
            part = "skip"
        elif re.match(r"^env:\s*$", ln):
            part = "env"
        elif part == "cmd":
            cmd.append(ln)
        elif part == "env" and ln.startswith("  "):
            k, _, v = ln.strip().partition(": ")
            if k and not _RUNNER_ENV.match(k):         # the step's own variables, not the runner's tool paths
                env.append(f"{k}={v}")
    cmd_s = "\n".join(cmd).strip() or lines[s][len("##[group]Run "):]
    if env:
        cmd_s += "\nStep env: " + " ".join(env)
    out = lines[end + 1:e] + [ln for ln in lines[e:e + 4] if ln.startswith("##[error]")]
    return cmd_s, out


def _log_tail(text: str, n: int = 80) -> str:
    """The part of a job log that says why it failed: the failing step's command, then its output from where the
    failure report starts (pytest's FAILURES, a traceback, a compiler error), then the step's last lines. Anchoring on
    any line with "error" in it picked a Node deprecation warning near the top of a 1,700-line pytest log."""
    cmd, body = failing_step(text)
    k = next((i for p in _STRONG for i, ln in enumerate(body) if p.search(ln)), -1)
    if k >= 0:
        head = body[k:k + n]
        rest = [x for x in body[max(k + n, len(body) - n // 3):]]
        pick = head + (["..."] if rest and k + n < len(body) - len(rest) else []) + rest
    else:
        pick = body[-n:]
    return (f"Failing step: {cmd}\n" if cmd else "") + "\n".join(pick)


def has_workflows(root) -> bool:
    """The repository has GitHub Actions workflow files: without any, a push starts nothing worth waiting for."""
    code, top = _git(root, "rev-parse", "--show-toplevel")
    wf = Path(top if code == 0 and top else str(root)) / ".github" / "workflows"
    try:
        return any(f.suffix in (".yml", ".yaml") for f in wf.iterdir() if f.is_file())
    except OSError:
        return False


# ----------------------------------------------------------------------------------- the checks CI will run
# MH_CI_PREFLIGHT: before the first push of a changed tree, the agent is told which commands the workflow files run, so
# a red build is caught locally in seconds. meshpool never runs them itself: they come from the repository, and the
# model runs them with its normal tools and permissions.
_CI_SKIP = re.compile(
    r"\$\{\{\s*secrets\.|(?:^|[\s;&|/(])(?:deploy|publish|release)\w*(?:$|[\s;&|).])|\bgh\s+release\b|"
    r"\btwine\s+upload\b|\bdocker\s+(?:image\s+)?push\b|\b(?:curl|wget)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b|"
    r"(?:^|[\s;&|(])(?:aws|gcloud|gsutil|az|doctl|heroku|flyctl|fly|vercel|netlify|firebase|wrangler|kubectl|helm|"
    r"terraform|pulumi|sls|serverless)\s", re.I)
_CI_SETUP = re.compile(
    r"(?:^|[\s;&|(])(?:(?:python3?\s+-m\s+)?pip3?\s+install|npm\s+(?:ci|install|i)\b|(?:yarn|pnpm|bun)\s+(?:install|i)\b|"
    r"(?:sudo\s+)?apt(?:-get)?\s|brew\s+install|poetry\s+install|uv\s+(?:sync|pip\s+install)|bundle\s+install|"
    r"go\s+mod\s+download|cargo\s+fetch|conda\s+install)", re.I)
_CI_CHECK = re.compile(
    r"\b(pytest|py\.test|unittest|nosetests|tox|nox|jest|vitest|mocha|karma|playwright\s+test|rspec|phpunit|ctest|"
    r"go\s+(?:test|vet|build)|cargo\s+(?:test|check|clippy|nextest|build)|(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?"
    r"(?:test|check|lint|build|typecheck)\w*|bun\s+test|deno\s+(?:test|check|lint)|make\s+(?:test|check|lint|build)\w*|"
    r"mvn\s+\S*\s*(?:test|verify|package)|gradlew?\s+\S*\s*(?:test|check|build)|dotnet\s+(?:test|build)|swift\s+test|"
    r"mix\s+test|ruff|flake8|pylint|mypy|pyright|black\s+--check|isort\s+--check|eslint|prettier\s+--check|tsc|"
    r"python3?\s+-m\s+(?:build|compileall)|tests?|checks?|lint)\b", re.I)
_CI_EXPR = re.compile(r"\$\{\{\s*(matrix|env)\.([\w.-]+)\s*\}\}")
_CI_MAX = 8


def _ci_on(wf: dict, branch) -> bool:
    """The workflow runs on a push or a pull request (a branch filter is honoured when it is a plain list)."""
    on = wf.get("on", wf.get(True))                  # YAML 1.1 reads the key `on` as True
    if isinstance(on, str):
        on = [on]
    if isinstance(on, list):
        return any(e in ("push", "pull_request") for e in on)
    if not isinstance(on, dict):
        return False
    if "pull_request" in on:
        return True
    if "push" not in on:
        return False
    push = on.get("push")
    if branch and isinstance(push, dict):
        import fnmatch
        for key, want in (("branches", True), ("branches-ignore", False)):
            pats = push.get(key)
            if isinstance(pats, list) and pats and all(isinstance(x, str) for x in pats):
                if any(fnmatch.fnmatch(branch, x) for x in pats) != want:
                    return False
    return True


def _ci_vars(job: dict, wf: dict, step: dict) -> dict:
    """matrix.* from the job's first matrix entry and env.* from the workflow, job and step, as plain strings."""
    v: dict = {}
    mx = (job.get("strategy") or {}).get("matrix") if isinstance(job.get("strategy"), dict) else None
    if isinstance(mx, dict):
        inc = mx.get("include")
        for k, val in mx.items():
            if k not in ("include", "exclude") and isinstance(val, list) and val:
                v["matrix." + k] = val[0]
        if not v and isinstance(inc, list) and inc and isinstance(inc[0], dict):
            v.update({"matrix." + k: x for k, x in inc[0].items()})
    for src in (wf.get("env"), job.get("env"), step.get("env")):
        if isinstance(src, dict):
            v.update({"env." + k: x for k, x in src.items()})
    return {k: str(x) for k, x in v.items() if isinstance(x, (str, int, float)) and not isinstance(x, bool)
            and "${{" not in str(x)}


def _ci_cwd(step: dict, job: dict, wf: dict) -> str:
    """working-directory of the step, else the job's defaults.run, else the workflow's ("" is the repository root)."""
    for d in (step, (job.get("defaults") or {}).get("run") if isinstance(job.get("defaults"), dict) else None,
              (wf.get("defaults") or {}).get("run") if isinstance(wf.get("defaults"), dict) else None):
        w = d.get("working-directory") if isinstance(d, dict) else None
        if isinstance(w, str) and w.strip():
            w = w.strip().replace("\\", "/")
            while w.startswith("./"):
                w = w[2:]
            return "" if w in (".", "") else w.rstrip("/")
    return ""


def _ci_lines(run: str) -> list[str]:
    """The command lines of a `run:` block: continuation lines joined, blanks and comments dropped."""
    out, cur = [], ""
    for ln in str(run or "").splitlines():
        ln = ln.rstrip()
        if ln.endswith("\\"):
            cur += ln[:-1] + " "
            continue
        cur += ln
        if cur.strip() and not cur.strip().startswith("#"):
            out.append(cur.strip())
        cur = ""
    return out


def ci_steps(root, branch=None) -> list[dict]:
    """The commands the repository's push / pull_request workflows run: [{"workflow", "job", "name", "run", "cwd",
    "kind"}], kind check (tests, lint, type check, build), setup (installs) or skip (secrets, deploys, publishes,
    anything with an expression that cannot be resolved). One entry per command line, identical commands
    de-duplicated, at most 8 checks. Never raises: an unreadable or malformed workflow file gives nothing."""
    try:
        import yaml
        code, top = _git(root, "rev-parse", "--show-toplevel")
        wd = Path(top if code == 0 and top else str(root)) / ".github" / "workflows"
        files = sorted(f for f in wd.iterdir() if f.is_file() and f.suffix in (".yml", ".yaml"))
    except Exception:  # noqa: BLE001
        return []
    out: list[dict] = []
    seen: set = set()
    for f in files:
        try:
            wf = yaml.safe_load(f.read_text(encoding="utf-8", errors="replace"))
            jobs = wf.get("jobs") if isinstance(wf, dict) else None
            if not isinstance(jobs, dict) or not _ci_on(wf, branch):
                continue
            for jname, job in jobs.items():
                if not isinstance(job, dict) or not isinstance(job.get("steps"), list):
                    continue
                for st in job["steps"]:
                    if not isinstance(st, dict) or not isinstance(st.get("run"), str):
                        continue
                    vars_ = _ci_vars(job, wf, st)
                    secret = "secrets." in st["run"] or "secrets." in json.dumps(st.get("env") or {}, default=str)
                    for ln in _ci_lines(st["run"]):
                        ln = _CI_EXPR.sub(lambda m: vars_.get(f"{m.group(1)}.{m.group(2)}", m.group(0)), ln)
                        if secret or "${{" in ln or _CI_SKIP.search(ln):
                            kind = "skip"
                        elif _CI_SETUP.search(ln):
                            kind = "setup"
                        elif _CI_CHECK.search(ln):
                            kind = "check"
                        else:
                            continue
                        cwd = _ci_cwd(st, job, wf)
                        if (cwd, ln) in seen:
                            continue
                        seen.add((cwd, ln))
                        out.append({"workflow": f.name, "job": str(jname), "name": str(st.get("name") or ""),
                                    "run": ln, "cwd": cwd, "kind": kind})
        except Exception:  # noqa: BLE001 - a broken workflow file is not this feature's problem
            continue
    checks, capped = 0, []
    for s in out:
        if s["kind"] == "check":
            checks += 1
            if checks > _CI_MAX:
                continue
        capped.append(s)
    return capped


def _ci_norm(cmd: str) -> str:
    """A command without what does not change what it runs: spacing, `cd X &&`, env assignments, `python -m`."""
    c = " ".join(str(cmd or "").split())
    c = re.sub(r"^(?:cd\s+\S+\s*&&\s*)+", "", c)
    c = re.sub(r"^(?:\w+=\S+\s+)+", "", c)
    c = re.sub(r"^(?:(?:uv|poetry|pipenv)\s+run\s+|npx\s+|python3?\s+-m\s+)", "", c)
    return c.strip()


def ci_ran(step: dict, cmd: str, is_test) -> bool:
    """The shell command `cmd` ran the CI step: the same command once normalised, or the same program as another test
    or check run (`pytest -q` runs the step `pytest -q tests/`). is_test: the agent's test-command check."""
    want = _ci_norm(step.get("run", ""))
    for part in re.split(r"\s*(?:&&|;|\n)\s*", str(cmd or "")):
        got = _ci_norm(part)
        if got and want and (got == want or (got.split()[0] == want.split()[0] and is_test(part)
                                             and is_test(step.get("run", "")))):
            return True
    return False


def _ci_show(step: dict) -> str:
    return (f"cd {step['cwd']} && " if step.get("cwd") else "") + step["run"]


def ci_preflight(steps: list, commands: list, edits: int, is_test) -> dict:
    """Which check steps ran locally after the last edit: {"unrun": [steps], "failed": [(step, exit code)], "setup":
    [commands]}. A step counts as run when a matching command after the last edit exists; it failed when the latest
    one did not exit 0."""
    unrun, failed = [], []
    for s in (x for x in steps if x["kind"] == "check"):
        hit = [c for c in commands if c.get("after_edit", -1) >= edits and c.get("kind") != "read"
               and ci_ran(s, str(c.get("cmd", "")), is_test)]
        if not hit:
            unrun.append(s)
        elif hit[-1].get("code") != 0:
            failed.append((s, hit[-1].get("code")))
    setup = list(dict.fromkeys(_ci_show(x) for x in steps if x["kind"] == "setup"))[:4]
    return {"unrun": unrun, "failed": failed, "setup": setup}


def ci_preflight_text(res: dict, ahead: bool = False) -> str:
    """The refusal for what ci_preflight found, or with ahead the note on a push that goes ahead anyway."""
    left = res["unrun"] + [s for s, _ in res["failed"]]
    if ahead:
        return "[meshpool] Pushed without running: " + "; ".join(_ci_show(s) for s in left) + "."
    if res["failed"]:
        s, code = res["failed"][0]
        return (f"[meshpool] Not run: {_ci_show(s)} failed locally after your last edit (exit {code}). Fix it before "
                "pushing, or say why CI will pass anyway and push again.")
    by: dict = {}
    for s in left:
        by.setdefault(s["workflow"], []).append(_ci_show(s))
    text = ("[meshpool] Not run: run the checks CI will run before pushing, so a red build is caught here in seconds "
            "instead of after the push. " + " ".join(f"From {w}: {'; '.join(c)}." for w, c in by.items()))
    if res["setup"]:
        text += " (Setup CI does first: " + "; ".join(res["setup"]) + ")"
    return text + " If one cannot run here, say why in one line and push again."


def _final(e: Exception) -> bool:
    """A GitHub answer that waiting will not change: not signed in, no access, no such repository, rate limited."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (401, 403, 404, 410, 422)
    return False


def wait_for_runs(root, sha: str = "", since: float = 0.0, event: str = "", stop=None, emit=None, sleep=time.sleep,
                  gh: GitHub | None = None, timeout_s: float | None = None, appear_s: float = 60.0) -> str:
    """Wait for the GitHub Actions runs on `sha` (or, with `event`, those of that event created after `since`) to end,
    and say how each went; a failed one with its failed jobs, steps and log ends. "" when the repository is not on
    GitHub or GitHub cannot be reached at all."""
    slug = github_slug(root)
    if not slug:
        return ""
    gh = gh or GitHub()
    limit = timeout_s if timeout_s is not None else float(os.environ.get("MH_CI_WAIT_MIN", "30") or 30) * 60
    t0, told, last, delay = time.time(), "", None, 10.0
    say = emit or (lambda _t: None)
    q = f"repos/{slug}/actions/runs?per_page=50" + (f"&head_sha={sha}" if sha else "")
    if event:
        q += f"&event={event}&created=%3E%3D" + urllib.parse.quote(time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                   time.gmtime(since - 5)))
    runs: list = []
    errors = 0
    while True:
        if stop and stop():
            return "[meshpool] Stopped waiting for GitHub Actions."
        try:
            runs = (gh.get(q) or {}).get("workflow_runs") or []
            errors = 0
        except Exception as e:  # noqa: BLE001 - a network blip: try again, a few times
            errors += 1
            if _final(e) or errors >= 5 or time.time() - t0 > limit:
                return (f"[meshpool] Could not read GitHub Actions for {slug} ({e}), so this did not wait for the "
                        "runs. Sign in with `gh auth login` or set GH_TOKEN to let meshpool wait for them.")
            sleep(min(delay, 15.0))
            continue
        waited = time.time() - t0
        if not runs and waited > appear_s:
            return (f"[meshpool] GitHub Actions: no workflow run started for {sha[:10] or 'this'} on {slug} within "
                    f"{_fmt_dur(appear_s)}; this push may not trigger any workflow.")
        live = [r for r in runs if r.get("status") != "completed"]
        if runs and not live:
            break
        if waited > limit:
            names = ", ".join(f"{r.get('name')} ({r.get('status')})" for r in live)
            return (f"[meshpool] GitHub Actions still running after {_fmt_dur(waited)}: {names}. Check again later "
                    f"with `gh run list --commit {sha}`" + (" or wait with `gh run watch`." if sha else "."))
        now = f"{len(runs) - len(live)} of {len(runs)} done" if runs else "waiting for the runs to start"
        if now != told or (last and time.time() - last > 120):
            told, last = now, time.time()
            say(f"Waiting for GitHub Actions on {slug}: {now} ({_fmt_dur(waited)}). Press Stop to end the wait.")
        sleep(delay)
        delay = min(30.0, delay + 5)
    # done: say how each went
    lines, failed = [], []
    for r in sorted(runs, key=lambda r: str(r.get("name"))):
        concl = r.get("conclusion") or "unknown"
        lines.append(f"- {r.get('name')}: {concl} ({r.get('html_url')})")
        if concl not in ("success", "skipped", "neutral"):
            failed.append(r)
    head = (f"[meshpool] GitHub Actions on {slug} for {(sha or runs[0].get('head_sha') or '')[:10]} finished after "
            f"{_fmt_dur(time.time() - t0)}: " + ("all passed." if not failed else f"{len(failed)} of {len(runs)} failed."))
    out = [head] + lines
    out += failed_detail(gh, slug, failed)
    if failed:
        out.append("\n" + REPRO)
    return "\n".join(out)


def ci_failure_sig(report: str) -> str:
    """A short hash of what failed in a wait_for_runs report: the failed runs, the failed jobs and steps, and the lines
    of each log excerpt that say what failed (agent/stuck.py picks them). "" when the report shows no failure. Run
    links, timings and numbers are left out, so the same failure on a later push has the same signature."""
    text = str(report or "")
    if not re.search(r"\b\d+ of \d+ failed\.", text):
        return ""
    from meshpool_harness.agent import stuck as ST
    runs = [re.sub(r"\s*\(https?://[^)]*\)", "", ln) for ln in text.splitlines()
            if re.match(r"- .+: (?!success|skipped|neutral)\S+", ln)]
    jobs = [ln.strip() for ln in text.splitlines() if ln.startswith("Failed job:")]
    steps = [ln.strip() for ln in text.splitlines() if ln.startswith("Failing step:")]
    key = "\n".join(sorted(runs) + jobs + steps + ST.failure_lines(text))
    return hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:16]


def ci_rounds() -> int:
    """MH_CI_ROUNDS: failed CI rounds in a row after which the agent stops pushing (default 3; 0 turns the comparison
    notes and the stop off)."""
    try:
        return max(0, int(os.environ.get("MH_CI_ROUNDS", "3") or 0))
    except ValueError:
        return 3


_OK = ("success", "skipped", "neutral")
REPRO = ("Reproduce the failing step on this machine with its command before changing code (an error you cannot "
         "reproduce here: read its log line by line, do not guess). Fix the cause, not the test or the workflow, run "
         "the step again to see it pass, then commit and push: the new runs are waited for the same way.")


def failed_detail(gh: "GitHub", slug: str, failed: list) -> list[str]:
    """Each failed run's failed jobs: the step that failed, its command and the part of its log that says why."""
    out, budget = [], int(os.environ.get("MH_CI_LOG_CHARS", "12000") or 12000)
    for r in failed[:4]:
        try:
            jobs = (gh.get(f"repos/{slug}/actions/runs/{r['id']}/jobs?per_page=50") or {}).get("jobs") or []
        except Exception:  # noqa: BLE001
            jobs = []
        for j in [j for j in jobs if j.get("conclusion") not in _OK + (None,)][:3]:
            steps = [s.get("name") for s in j.get("steps") or [] if s.get("conclusion") == "failure"]
            out.append(f"\nFailed job: {j.get('name')}" + (f" (step: {', '.join(steps)})" if steps else ""))
            try:
                log = _log_tail(gh.get(f"repos/{slug}/actions/jobs/{j['id']}/logs", raw=True))
            except Exception as e:  # noqa: BLE001
                log = f"(log not readable: {e})"
            if budget > 0:
                out.append(log[:budget])
                budget -= len(log)
    return out


LOCAL_PASS = ("[meshpool] These tests pass locally: the CI failure may be flaky or depend on CI's environment. "
              "Compare the environments before changing code.")


def local_pass_note(report: str, commands: list, edits: int, is_test) -> str:
    """The failed CI tests (named in the report's log excerpts) all passed in a local run of a whole check after the
    last edit: say so, so the model compares environments first. "" otherwise (also when no test is named)."""
    from meshpool_harness.agent import flaky as FL
    if os.environ.get("MH_FLAKE_CHECK", "1") == "0" or not re.search(r"\b\d+ of \d+ failed\.", str(report or "")):
        return ""
    ids = FL.failed_ids("", report)
    files = {i.split("::", 1)[0] for i in ids}
    if not ids:
        return ""
    for c in reversed(commands):
        cmd = str(c.get("cmd", ""))
        if c.get("kind") == FL.KIND or c.get("after_edit", -1) < edits or not is_test(cmd):
            continue
        if c.get("code") != 0 or re.search(r"::|\s-k\s|\s-m\s+(?!pytest\b)", cmd):
            return ""                                   # the latest check failed, or ran a part of the suite
        named = [w for w in cmd.split() if w.endswith(".py") or "/" in w]
        return LOCAL_PASS if all(f in cmd for f in files) or not named else ""
    return ""


# A request about CI: "why is CI failing", "fix the build", "GitHub Actions is red", "the pipeline broke".
CI_ASK = re.compile(r"\b(ci|ci/cd|github actions|gh actions|workflow runs?|pipelines?|checks? (are|is) (failing|red)|"
                    r"(the )?build (is )?(failing|broken|red)|failing (build|checks?|jobs?|runs?)|actions? (run|job)s?)\b",
                    re.I)


def ci_context(root, gh: "GitHub | None" = None) -> str:
    """How the latest GitHub Actions runs of this branch went, read before the model starts on a request about CI:
    the failed step, its command and the log lines that say why. Without it the model pushed guesses and waited 40
    minutes a round to learn what one log read would have shown. "" when there is nothing to say."""
    slug = github_slug(root)
    if not slug or not has_workflows(root):
        return ""
    gh = gh or GitHub(timeout=10)
    _, branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    _, head = _git(root, "rev-parse", "HEAD")
    runs = []
    for q in ([f"branch={urllib.parse.quote(branch)}"] if branch and branch != "HEAD" else []) + \
             ([f"head_sha={head}"] if head else []):
        try:
            runs = (gh.get(f"repos/{slug}/actions/runs?per_page=30&{q}") or {}).get("workflow_runs") or []
        except Exception:  # noqa: BLE001 - no access or offline: say nothing, the model can still run gh itself
            return ""
        if runs:
            break
    if not runs:
        return ""
    latest: dict = {}
    for r in sorted(runs, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        latest.setdefault(r.get("name") or r.get("path"), r)        # each workflow's newest run
    live = [r for r in latest.values() if r.get("status") != "completed"]
    failed = [r for r in latest.values() if r.get("status") == "completed" and r.get("conclusion") not in _OK]
    sha = str(next(iter(latest.values())).get("head_sha") or "")
    where = f"branch {branch}" if branch and branch != "HEAD" else f"commit {head[:10]}"
    out = [f"[meshpool] GitHub Actions on {slug}, {where} (latest runs, for {sha[:10]}"
           + ("" if not head or sha == head else f"; your checkout is at {head[:10]}") + "):"]
    for r in sorted(latest.values(), key=lambda r: str(r.get("name"))):
        out.append(f"- {r.get('name')}: {r.get('conclusion') or r.get('status')} ({r.get('html_url')})")
    if failed:
        out += failed_detail(gh, slug, failed)
        out.append("\n" + REPRO)
    elif live:
        out.append("Runs are still going: `gh run watch` waits for one, or push and meshpool waits for the new runs.")
    return "\n".join(out)


def ci_wait_after(root, cmd: str, started: float, stop=None, emit=None) -> str:
    """After a CI-starting command succeeded: wait for the runs it started and say how they went ("" to add nothing)."""
    if os.environ.get("MH_CI_WAIT", "1") == "0" or not starts_ci(cmd) or not has_workflows(root):
        return ""
    if re.search(r"(?:^|[\s;&|(])gh\s+workflow\s+run\b", cmd):
        return wait_for_runs(root, since=started, event="workflow_dispatch", stop=stop, emit=emit)
    code, sha = _git(root, "rev-parse", "HEAD")
    if code != 0 or not sha:
        return ""
    if _GIT_PUSH.search(cmd):                          # pushed a branch other than HEAD's: wait on that one's tip
        try:
            w = shlex.split(cmd.split("&&")[-1])
        except ValueError:
            w = []
        if "push" in w:
            refs = [a for a in w[w.index("push") + 1:] if not a.startswith("-")][1:]
            if refs and ":" not in refs[0] and refs[0] != "HEAD":
                c2, s2 = _git(root, "rev-parse", "--verify", "--quiet", refs[0])
                sha = s2 if c2 == 0 and s2 else sha
    return wait_for_runs(root, sha=sha, stop=stop, emit=emit)
