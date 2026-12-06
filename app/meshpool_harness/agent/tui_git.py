"""/git, /pr and /ci in the terminal app: the desktop app's Git, pull request and CI panels as slash commands.

Each command calls the same function the desktop panel's route calls (ui/workbench.py: git_status, git_action,
pr_list, pr_detail, pr_action, git_ci, git_ci_action), so the two cannot drift apart. The terminal's folder is the one
the user started meshpool in, so it is let through the panel's project check for this process (workbench.allow_root).
Merging keeps the panel's rule: only an open, non-draft pull request whose checks pass and that GitHub says can merge.
"""
from __future__ import annotations

GIT_USAGE = ("/git                      status, changed files, recent commits\n"
             "/git stage PATH...|all    stage files          /git unstage PATH...|all\n"
             "/git commit [--staged] MESSAGE  commit everything (or only what is staged)\n"
             "/git push | pull          push this branch / pull (fast-forward only)\n"
             "/git switch BRANCH        switch branch        /git branch NAME  create and switch")
PR_USAGE = ("/pr                       open pull requests, with their checks\n"
            "/pr N                     one pull request: checks, reviews, files\n"
            "/pr open [--draft] [TITLE]  push this branch and open a pull request\n"
            "/pr merge N [squash|merge|rebase]   only when checks pass and GitHub can merge\n"
            "/pr ready N | /pr comment N TEXT | /pr diff N [PATH]")
CI_USAGE = ("/ci                       this branch's pull request, checks and workflow runs\n"
            "/ci rerun [RUN_ID]        rerun the failed jobs (of the newest failed run when no id)")

_MARK = {"success": "ok", "passing": "ok", "failure": "x", "failing": "x", "timed_out": "x", "cancelled": "x",
         "action_required": "!", "running": "..", "in_progress": "..", "queued": "..", "none": "-", "skipped": "-",
         "neutral": "-"}


def _wb():
    from meshpool_harness.ui import workbench as W
    return W


class GitCommands:
    """Mixed into tui.Session. Needs self.term and self.agent (its .root is the folder)."""

    # ---------- helpers ----------
    def _git_root(self) -> str:
        root = str(getattr(self.agent, "root", "") or self.term.cwd)
        _wb().allow_root(root)
        return root

    def _paint(self, state: str, text: str) -> str:
        st = self.term.st
        m = _MARK.get(state or "", "?")
        if m == "ok":
            return st.green(f"[ok] {text}")
        if m in ("x", "!"):
            return st.red(f"[{m}] {text}")
        if m == "..":
            return st.amber(f"[..] {text}")
        return st.dim(f"[{m}] {text}")

    def _usage(self, text: str):
        self.term.scroll(["  " + self.term.st.dim(x) for x in text.splitlines()])

    def _show_status(self, s: dict):
        t, st = self.term, self.term.st
        if not s.get("git", True):
            return t.p(st.amber("  Git is not installed on this computer."))
        if not s.get("repo"):
            return t.p(st.dim("  This folder is not a Git repository. /git init makes one."))
        track = (f"{s['ahead']} ahead, {s['behind']} behind" if s.get("upstream") else "not pushed yet")
        rows = ["", "  " + st.bold(s.get("branch", "")) + st.dim(f"  {track}" + (f"  {s['github']}" if s.get("github") else ""))]
        files = s.get("files") or []
        if files:
            rows.append("  " + st.dim(f"{len(files)} changed, {s.get('staged', 0)} staged"))
            for f in files[:40]:
                mark = st.green("S") if f.get("staged") else " "
                rows.append(f"   {mark} {st.amber(f['status'] or '?'):>4} {f['path']}")
            if len(files) > 40:
                rows.append("  " + st.dim(f"... and {len(files) - 40} more"))
        else:
            rows.append("  " + st.dim("Nothing to commit."))
        log = s.get("log") or []
        if log:
            rows.append("")
            rows += [f"  {st.code(c['hash'])} {c['subject'][:90]} " + st.dim(f"({c['when']})") for c in log[:5]]
        if s.get("pr"):
            rows += ["", "  Pull request: " + st.accent(s["pr"])]
        if s.get("note"):
            rows.append("  " + st.dim(s["note"]))
        t.scroll(rows + [""])

    # ---------- /git ----------
    def cmd_git(self, arg):
        W, t, st = _wb(), self.term, self.term.st
        root = self._git_root()
        sub, _, rest = arg.strip().partition(" ")
        sub, rest = sub.lower(), rest.strip()
        if sub in ("", "status"):
            return self._show_status(W.git_status(root, fresh=True))
        if sub in ("help", "-h", "--help"):
            return self._usage(GIT_USAGE)
        if sub == "init":
            return self._show_status(W.git_action(root, {"action": "init"}))
        if sub in ("stage", "add", "unstage"):
            act = "unstage" if sub == "unstage" else "stage"
            if rest in ("", "all", "."):
                paths = [f["path"] for f in W.git_status(root, fresh=True).get("files") or []
                         if (f.get("staged") if act == "unstage" else f.get("unstaged"))]
                if not paths:
                    return t.p(st.dim("  Nothing to " + act + "."))
            else:
                import shlex
                paths = shlex.split(rest)
            return self._show_status(W.git_action(root, {"action": act, "paths": paths}))
        if sub == "commit":
            staged = rest.startswith("--staged")
            msg = rest[len("--staged"):].strip() if staged else rest
            if msg[:1] in ("'", '"') and msg[-1:] == msg[:1]:
                msg = msg[1:-1]
            if not msg:
                return t.p(st.amber("  Write a message: /git commit fix the login check"))
            s = W.git_action(root, {"action": "commit", "message": msg, "staged_only": staged})
            t.p(st.green(f"  Committed: {msg[:80]}"))
            return self._show_status(s)
        if sub in ("push", "pull"):
            t.p(st.dim(f"  {sub.title()}ing..."))
            return self._show_status(W.git_action(root, {"action": sub}))
        if sub in ("switch", "checkout", "branch"):
            if not rest:
                br = W.git_status(root, fresh=True).get("branches") or []
                cur = W.git_status(root).get("branch")
                return t.scroll([""] + [("  * " + st.bold(b)) if b == cur else "    " + b for b in br] + [""])
            return self._show_status(W.git_action(root, {"action": "checkout", "branch": rest,
                                                         "create": sub == "branch"}))
        return self._usage(GIT_USAGE)

    # ---------- /pr ----------
    def cmd_pr(self, arg):
        W, t, st = _wb(), self.term, self.term.st
        root = self._git_root()
        parts = arg.strip().split(None, 2)
        sub = parts[0].lower() if parts else ""
        if sub in ("help", "-h", "--help"):
            return self._usage(PR_USAGE)
        if sub in ("", "list"):
            d = W.pr_list(root)
            if not d.get("connected"):
                t.p(st.dim("  GitHub is not connected (/connect github): public repositories only, and nothing can change."))
            rows = [""]
            for p in d.get("prs") or []:
                if p["state"] != "open":
                    continue
                cur = st.accent(" (this branch)") if p["number"] == d.get("current") else ""
                draft = st.dim(" draft") if p.get("draft") else ""
                rows.append("  " + self._paint(p.get("checks", "none"), f"#{p['number']}") + f" {p['title'][:80]}"
                            + draft + cur + st.dim(f"  {p['head']} -> {p['base']}"))
            if len(rows) == 1:
                rows.append("  " + st.dim("No open pull requests."))
            return t.scroll(rows + [""])
        if sub.lstrip("#").isdigit():
            return self._show_pr(W.pr_detail(root, int(sub.lstrip("#"))))
        if sub == "open":
            rest = arg.strip()[4:].strip()
            draft = rest.startswith("--draft")
            title = rest[len("--draft"):].strip() if draft else rest
            s = W.git_action(root, {"action": "pr", "title": title, "draft": draft})
            t.p(st.green("  Pull request: ") + st.accent(s.get("pr", "")))
            if s.get("note"):
                t.p(st.dim("  " + s["note"]))
            return None
        if sub in ("merge", "ready", "comment", "diff"):
            if len(parts) < 2 or not parts[1].lstrip("#").isdigit():
                return t.p(st.amber(f"  Give the pull request number: /pr {sub} 12"))
            n = int(parts[1].lstrip("#"))
            extra = parts[2] if len(parts) > 2 else ""
            if sub == "diff":
                return self._show_pr_diff(W.pr_detail(root, n), extra.strip())
            body = {"action": sub, "pr": n}
            if sub == "merge":
                if extra and extra.strip() not in ("squash", "merge", "rebase"):
                    return t.p(st.amber("  Merge method: squash, merge or rebase."))
                body["method"] = extra.strip() or "squash"
            if sub == "comment":
                if not extra.strip():
                    return t.p(st.amber("  Write the comment: /pr comment 12 looks good"))
                body["body"] = extra
            d = W.pr_action(root, body)
            t.p(st.green({"merge": f"  Merged #{n}.", "ready": f"  #{n} is ready for review.",
                          "comment": f"  Commented on #{n}."}[sub]))
            return self._show_pr(d)
        return self._usage(PR_USAGE)

    def _show_pr(self, d: dict):
        t, st = self.term, self.term.st
        state = d["state"] + (" draft" if d.get("draft") else "")
        rows = ["", "  " + st.bold(f"#{d['number']} {d['title']}"),
                "  " + st.dim(f"{state}  {d['head']} -> {d['base']}  by {d.get('author', '')}  "
                              f"+{d.get('additions', 0)} -{d.get('deletions', 0)} in {d.get('changed_files', 0)} files"),
                "  " + st.accent(d.get("url", ""))]
        rows += ["", "  Checks: " + self._paint(d.get("verdict", "none"), d.get("verdict", "none"))]
        for c in d.get("checks") or []:
            rows.append("    " + self._paint(c.get("conclusion") or c.get("status"), c["name"]))
        if d.get("reviews"):
            rows += ["", "  Reviews: " + ", ".join(f"{r['user']} {r['state'].replace('_', ' ')}" for r in d["reviews"])]
        files = d.get("files") or []
        if files:
            rows.append("")
            rows += [f"    {st.green('+' + str(f['added'])):>6} {st.red('-' + str(f['removed'])):>6}  {f['path']}"
                     for f in files[:30]]
            if len(files) > 30:
                rows.append("  " + st.dim(f"... and {len(files) - 30} more"))
        rows += ["", "  " + (st.green("Can merge: /pr merge " + str(d["number"])) if d.get("can_merge")
                             else st.dim("Not mergeable from here yet (needs: open, not a draft, checks passing, "
                                         "GitHub says it can merge, GitHub connected)."))]
        t.scroll(rows + [""])

    def _show_pr_diff(self, d: dict, path: str):
        t, st = self.term, self.term.st
        files = [f for f in d.get("files") or [] if not path or f["path"] == path]
        if not files:
            return t.p(st.amber(f"  #{d['number']} does not change {path}."))
        for f in files[:20]:
            t.p("  " + st.bold(f["path"]) + st.dim(f"  {f['status']}"))
            if f.get("binary"):
                t.p(st.dim("  (binary)"))
                continue
            self._show_patch(f.get("patch") or "")

    # ---------- /ci ----------
    def cmd_ci(self, arg):
        W, t, st = _wb(), self.term, self.term.st
        root = self._git_root()
        sub, _, rest = arg.strip().partition(" ")
        sub = sub.lower()
        if sub in ("help", "-h", "--help"):
            return self._usage(CI_USAGE)
        if sub == "rerun":
            d = W.git_ci(root)
            run = rest.strip()
            if not run:
                bad = [r for r in d.get("runs") or [] if r.get("conclusion") in ("failure", "timed_out", "cancelled")]
                if not bad:
                    return t.p(st.dim("  No failed workflow run on this branch."))
                run = str(bad[0]["id"])
            if not run.isdigit():
                return t.p(st.amber("  Give the run id: /ci rerun 123456"))
            d = W.git_ci_action(root, {"action": "rerun", "run": int(run)})
            t.p(st.green(f"  Rerunning the failed jobs of run {run}."))
            return self._show_ci(d)
        if sub in ("", "status"):
            return self._show_ci(W.git_ci(root))
        return self._usage(CI_USAGE)

    def _show_ci(self, d: dict):
        t, st = self.term, self.term.st
        if not d.get("available"):
            return t.p(st.dim("  " + d.get("note", "No checks here.")))
        rows = ["", "  " + st.bold(d["branch"]) + st.dim(f"  {d['slug']}  {d.get('sha', '')}")]
        if not d.get("connected"):
            rows.append("  " + st.dim("GitHub is not connected (/connect github): what a public repository shows only."))
        if d.get("error"):
            rows.append("  " + st.amber(d["error"]))
        p = d.get("pr")
        rows.append("  Pull request: " + (f"#{p['number']} {p['title'][:70]} " + st.dim(f"({p['state']})") if p
                                          else st.dim("none for this branch (/pr open)")))
        rows.append("  Checks: " + self._paint(d.get("summary", "none"), d.get("summary", "none")))
        for c in d.get("checks") or []:
            rows.append("    " + self._paint(c.get("conclusion") or c.get("status"), c["name"]))
        if d.get("runs"):
            rows += ["", "  Workflow runs:"]
            rows += ["    " + self._paint(r.get("conclusion") or r.get("status"), f"{r['name']}") + st.dim(f"  {r['id']}")
                     for r in d["runs"]]
        if d.get("deployments"):
            rows += ["", "  Deployments:"]
            rows += ["    " + self._paint({"success": "success", "failure": "failure", "error": "failure"}.get(
                x.get("state"), "none"), f"{x.get('environment')}") + st.dim(f"  {x.get('url', '')}")
                for x in d["deployments"]]
        t.scroll(rows + [""])
